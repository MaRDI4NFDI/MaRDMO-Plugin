'''Django views for the MaRDMO plugin.

Provides the endpoints used by the questionnaire and by the pages of the
export to the MaRDI Portal (the preview itself is shown by the export,
:class:`MaRDMO.main.MaRDMOExportProvider`).

Provides:

- ``get_progress``   — JSON endpoint that returns current task progress for polling
- ``show_progress``  — HTML view that renders a live progress page for a running task
- ``show_success``   — HTML view that renders the completed-task result page
- ``check_tex``      — POST endpoint: the portal's verdict on a formula typed into the interview (#190)
- ``show_review``    — JSON: the pages of a project whose imported answers need checking (#361)
- ``confirm_page``   — POST endpoint: confirm a page, or take the confirmation back (#361)

Success page (``show_success``)
--------------------------------
After a successful portal export the success page presents two views of the
exported data (built by :mod:`MaRDMO.export.success`), switchable via tab buttons:

**List view** — every newly created MaRDI Portal item, grouped by class, with
all its statements shown as ``property → value`` lines.  Values that are
external identifiers (DOI, ORCID, swMATH ID, …) or URLs are rendered as
clickable links.  Qualifier statements are shown indented beneath their parent.
Mathematical expressions (``math`` datatype) are typeset via
`MathJax <https://www.mathjax.org/>`_ (Apache 2.0).

**Graph view** — an interactive network graph built with
`Cytoscape.js <https://js.cytoscape.org/>`_ (MIT) showing items as labelled
circles and literal values as rectangles, connected by directed, labelled
edges.  Features include zoom/pan controls, click-to-open portal links on
nodes, a qualifier tooltip on edge click, and a filter panel that lets the user
toggle individual node classes, literal/existing-item layers, and individual
edge properties.
'''

from django.contrib.auth.decorators import login_required
from django.http import JsonResponse, Http404
from django.shortcuts import get_object_or_404, render
from django.utils import timezone
from django.utils.translation import gettext as _
from django.views.decorators.http import require_GET, require_POST
from rdmo.projects.models import Project

from .core.config import get_item_url
from .export.success import graph_texts, group_by_class, result_graph, split_statements
from .export.store import (
    _progress_store,
    clear_progress,
    _unregister_job_for_session,
    _job_belongs_to_session,
)
from .components.tex_check import check_formula
from .exchange.review import page_review, review
from .project.provenance import confirm, unconfirm
from .project.baseline import baseline_of, loaded_pages, locked_places
from .project.protection import changes, curate, restore


@login_required
def get_progress(request, job_id):
    """Return the current progress data for *job_id* as a JSON response.

    Args:
        request: Django HTTP request; the user must own the job (checked via
                 the session).  Raises :exc:`~django.http.Http404` otherwise.
        job_id:  Unique job identifier string.

    Returns:
        :class:`~django.http.JsonResponse` with keys ``progress`` (int 0–100)
        and ``done`` (bool), and the ``phase``.  The export writes the job
        (phase ``starting``) before it starts the upload, so a job of the
        session without data was lost (e.g. the cache expired or the server
        was restarted): phase ``lost``, done, and the page says so instead of
        waiting.
    """
    if not _job_belongs_to_session(request, job_id):
        raise Http404()

    data = _progress_store.get(job_id, None)
    if data is None:
        return JsonResponse({"progress": 0, "done": True, "phase": "lost"})
    return JsonResponse(data)


@login_required
@require_GET
def show_progress(request, job_id):
    """Render the progress-bar page for the given job.

    Args:
        request: Django HTTP request; the user must own the job (checked via
                 the session).  Raises :exc:`~django.http.Http404` otherwise.
        job_id:  Unique job identifier string passed to the template.

    Returns:
        Rendered ``MaRDMO/progress.html`` response with context ``job_id``
        and ``kind`` (``export``, or
        ``import`` for a document's import, :mod:`MaRDMO.documents`), which
        chooses the texts.
    """
    if not _job_belongs_to_session(request, job_id):
        raise Http404()

    job = _progress_store.get(job_id, None) or {}
    return render(
        request,
        "MaRDMO/progress.html",
        {"job_id": job_id, "kind": job.get("kind", "export")},
    )


@login_required
@require_GET
def show_success(request, job_id):
    """Render the export-success page and clean up the job's progress entry.

    Args:
        request: Django HTTP request; the user must own the job (checked via
                 the session).  Raises :exc:`~django.http.Http404` otherwise.
        job_id:  Unique job identifier string; the associated progress data is
                 cleared from the cache after being read.

    Returns:
        Rendered ``MaRDMO/export_result.html`` with the exported item IDs,
        or an error page if the job data is missing.
    """
    if not _job_belongs_to_session(request, job_id):
        raise Http404()

    job_data = _progress_store.get(job_id)
    if not job_data or "ids" not in job_data:
        return render(
            request,
            "core/error.html",
            {
                "title": _("Not ready"),
                "errors": [_("Job not found.")],
            },
        )

    # Once the success page is shown we can drop the progress entry
    clear_progress(job_id)
    _unregister_job_for_session(request, job_id)

    created_qids = {qid for cls, name, qid in job_data["ids"]}
    by_item, relation_stmts, standard_added = split_statements(job_data, created_qids)
    grouped_ids = group_by_class(job_data["ids"], by_item)
    mardi_uri = get_item_url('mardi')
    graph_data = result_graph(grouped_ids, relation_stmts, mardi_uri)

    return render(
        request,
        "MaRDMO/export_result.html",
        {
            "grouped_ids": grouped_ids,
            "relation_stmts": relation_stmts,
            "standard_added": standard_added,
            # Set when the export failed after some entities were created
            "export_error": job_data.get("error"),
            "counts": job_data.get("counts", {}),
            "mardi_uri": mardi_uri,
            "graph_data": graph_data,
            # The graph's texts, for its script
            "graph_texts": graph_texts(),
        },
    )


# Longer texts are no formulas typed into the interview; they are not sent to the portal
TEX_CHECK_MAX_LENGTH = 4000


@login_required
@require_POST
def check_tex(request):
    """The MaRDI Portal's verdict on a formula typed into the interview (#190).

    The interview's script (``MaRDMO/js/math-preview.js``) posts ``tex``
    after a pause in typing.  The verdict comes from the portal's TeX check,
    as for the checks and the export, and with their cache
    (:func:`~MaRDMO.components.tex_check.check_formula`).  Only for logged-in users and
    with Django's CSRF token: the interview has both; the URL is not a way
    to the portal's checker for anyone else.

    Returns:
        JSON ``{"state": "valid" | "invalid" | "unverified", "message": …,
        "checked": …}``; HTTP 400 without a formula or for a text too long.
    """
    tex = request.POST.get('tex', '')
    if not tex.strip() or len(tex) > TEX_CHECK_MAX_LENGTH:
        return JsonResponse({'error': 'tex'}, status=400)
    return JsonResponse(check_formula(tex))


def _project(request, project_id, permission):
    '''The project *project_id* if the user may see its answers and has *permission* on it; else 404.'''
    project = get_object_or_404(Project, pk=project_id)
    if not (request.user.has_perm('projects.view_value_object', project)
            and request.user.has_perm(permission, project)):
        raise Http404()
    return project


@login_required
@require_GET
def show_review(request, project_id):
    '''The review of the imported answers of the project (#361).

    For those who may see the project's answers.  The scripts of the
    questionnaire mark the claims with it, the export lists the pages to
    confirm.

    Returns:
        JSON ``{"pages": [...], "pending": n}``: the pages as
        :func:`MaRDMO.exchange.review.review` lists them, and how many of
        them nobody confirmed yet.
    '''
    project = _project(request, project_id, 'projects.view_value_object')
    pages = review(project)
    return JsonResponse({'pages': pages, 'pending': sum(not page['confirmed'] for page in pages)})


@login_required
@require_POST
def confirm_page(request, project_id, section, page, undo=False):
    '''Confirm that the user checked the imported answers of a page, or take that back (*undo*) (#361).

    For those who may change the project's answers, with Django's CSRF
    token.  The record says who confirmed and when
    (:func:`MaRDMO.project.provenance.confirm`).

    Returns:
        JSON: the page as :func:`MaRDMO.exchange.review.review` lists it;
        404 for a page that needs no review.
    '''
    project = _project(request, project_id, 'projects.change_value_object')
    if page_review(project, section, page) is None:
        raise Http404()
    if undo:
        unconfirm(project, section, page)
    else:
        confirm(project, section, page, request.user.get_username(), timezone.now().isoformat(timespec='seconds'))
    return JsonResponse(page_review(project, section, page))


def _portal_page(project, section, page, baseline):
    '''The state of the page of a portal item, as the questionnaire's script reads it (#241).'''
    return {'section': section, 'page': page, 'qid': baseline.qid, 'curate': baseline.curate,
            'locked': len(locked_places(baseline, section)), 'changes': len(changes(project, section, page))}


@login_required
@require_GET
def show_curation(request, project_id):
    '''The pages of the project's MaRDI Portal items, and whether each one is curated (#241).

    For those who may see the project's answers; the questionnaire's script
    draws the portal line of the tab bar with it.

    Returns:
        JSON ``{"pages": [{"section", "page", "qid", "curate", "locked", "changes"}]}``:
        how many answers are locked, and how many of the loaded ones were changed.
    '''
    project = _project(request, project_id, 'projects.view_value_object')
    pages = [_portal_page(project, section, page, baseline)
             for (section, page), baseline in sorted(loaded_pages(project).items())]
    return JsonResponse({'pages': pages})


@login_required
@require_POST
def switch_curation(request, project_id, section, page, on):
    '''Switch "Curate this item on the MaRDI Portal" on or off for a page (#241).

    For those who may change the project's answers, with Django's CSRF
    token.  Switching off after changes needs ``restore`` (form field): the
    loaded answers get what the portal said again; without it the answer is
    409 with the changed places (the user may keep curating instead).

    Returns:
        JSON: the page as :func:`show_curation` lists it; 404 for a page
        without portal item; 409 with ``changes`` (see above).
    '''
    project = _project(request, project_id, 'projects.change_value_object')
    if baseline_of(project, section, page) is None:
        raise Http404()
    if not on:
        changed = changes(project, section, page)
        if changed and not request.POST.get('restore'):
            return JsonResponse({'error': _('The answers of this item were changed.'),
                                 'changes': [list(place) for place in changed]}, status=409)
        if changed:
            restore(project, section, page)
    baseline = curate(project, section, page, on)
    return JsonResponse(_portal_page(project, section, page, baseline))
