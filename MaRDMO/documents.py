'''RDMO plugins for documents of the exchange format (#360): "MaRDMO document (JSON)".

- :class:`DocumentExport` — the project as a document of the exchange format
  (:func:`MaRDMO.services.read`), as a download (RDMO 3: ``download()``).
- :class:`DocumentImport` — a document into an existing project whose
  questionnaire is empty, in RDMO's export and import area of the project:
  dropped on RDMO's upload (``check()``, ``upload()``) or chosen in MaRDMO's
  own form, then MaRDMO's summary shown in RDMO's import step (HTML of a
  :class:`~rdmo.core.plugins.PluginResponse`), then the writing as a job with
  MaRDMO's progress page (:func:`run_import`), which leads back to the
  project, or first to :func:`show_import_result` when items could not be
  filled in.
- :func:`offer` — the same summary and import for a document another tool
  made (MaRDMO-LLM's import of a paper), instead of an upload.

The instance enables both in ``PROJECT_EXPORTS`` and ``PROJECT_IMPORTS``
(README).  In the project list the import only shows the way in: a document
goes into an existing project.
'''
import json
import logging
import threading
import warnings
from pathlib import Path

from django import forms
from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection
from django.db.models import Q
from django.http import Http404
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import translation
from django.utils.crypto import get_random_string
from django.utils.translation import gettext_lazy as _, gettext
from django.views.decorators.http import require_GET

from rdmo.core.imports import handle_fetched_file, handle_uploaded_file
from rdmo.core.plugins import PluginResponse
from rdmo.projects.exports import Export
from rdmo.projects.imports import Import
from rdmo.projects.models import Project
from rest_framework.exceptions import ValidationError as UploadError

from . import services
from .core.catalogs import catalog_of
from .core.ids import is_portal_item, new_publication
from .exchange.document import (
    FORMAT, ID, SECTION, DocumentError, check_document, provenance_hints, version_hint,
)
from .exchange.preview import CLASSES, document_graph, document_preview
from .export.success import graph_texts
from .export.store import _job_belongs_to_session, _progress_store, _register_job_for_session
from .export.upload import in_language
from .signals import document_imported

logger = logging.getLogger(__name__)

# The label of the entries in the instance's settings (README): written here as
# well, so that MaRDMO's catalog translates it
LABEL = _('MaRDMO document (JSON)')

MAX_SIZE = 5 * 1024 * 1024
'''The largest document the import takes, in bytes (``MARDMO_IMPORT_MAX_SIZE`` sets another).'''

SESSION_KEY = 'mardmo_import'
'''The session's uploaded document between the summary and the import: ``{'project', 'file', …, 'source'}``.'''

WAY_IN = _('A MaRDMO document is imported into an existing project whose questionnaire is still empty: create a '
           'project of the document\'s catalog, open it and drop the document under "Export / Import".')


def _documenting(project):
    '''The MaRDMO catalog of *project* if it documents items, else ``None``.'''
    catalog = catalog_of(project) if project is not None else None
    return catalog if catalog and catalog.documents else None


def _error(request, *errors, title=None):
    request = getattr(request, '_request', request)  # RDMO 3 hands plugins the request of its API
    return render(request, 'core/error.html', {'title': title or _('Import error'), 'errors': list(errors)},
                  status=200)


class DocumentExport(Export):
    '''"MaRDMO document (JSON)": the project as a document of the exchange format, as a download.

    Only a project of a catalog that documents items (model, model basics,
    algorithm, workflow) has a document; any other gets RDMO's error page.
    The file is named after the project, as RDMO names its own exports.
    '''

    label = _('MaRDMO document (JSON)')
    description = _('Export the documentation of the project as a MaRDMO document, which can be imported '
                    'into another project.')

    export_format = 'json'

    def download(self):
        if _documenting(self.project) is None:
            return _error(self.request, _('Only a project of a MaRDMO documentation catalog (model, model basics, '
                                          'algorithm or workflow) can be exported as a MaRDMO document.'),
                          title=_('Catalog Error'))
        document = services.read(self.project)
        return PluginResponse(self).http(json.dumps(document, ensure_ascii=False, indent=2) + '\n',
                                         content_type='application/json; charset=utf-8',
                                         filename=f'{self.project.title}.json')


# The import

IMPORT_CLASS = 'MaRDMO.documents.DocumentImport'


def import_key():
    '''The key of :class:`DocumentImport` in the instance's ``PROJECT_IMPORTS`` (a dictionary), or ``None``.'''
    return next((key for key, path in getattr(settings, 'PROJECT_IMPORTS', {}).items() if path == IMPORT_CLASS), None)


def has_answers(project):
    '''Whether *project* holds an answer: a text, an option, an item or a file, or a snapshot.

    Opening the interview creates empty values (the tabs of a page); they
    are no answer, and :func:`clear` removes them before the import.
    '''
    answered = (~(Q(text='') | Q(text__isnull=True)) | Q(option__isnull=False)
                | ~(Q(external_id='') | Q(external_id__isnull=True)) | ~(Q(file='') | Q(file__isnull=True)))
    return project.snapshots.exists() or project.values.filter(answered).exists()


def clear(project):
    '''Remove the empty values of *project* (one without answers, :func:`has_answers`), as the import needs it.'''
    project.values.filter(snapshot=None).delete()


def is_document(data):
    '''Whether *data* (parsed JSON) is a document of the exchange format, of any version.'''
    return isinstance(data, dict) and str(data.get('format', '')).startswith(FORMAT.split('/')[0] + '/')


def summary(document):
    '''The items of *document* by section: ``[(section, new, MaRDI Portal, Wikidata)]``, in the document's order.'''
    rows = {}
    for entry in document.get('items', []):
        counts = rows.setdefault(entry.get(SECTION), [0, 0, 0])
        identifier = entry.get(ID) or ''
        if is_portal_item(identifier):
            counts[1 if identifier.startswith('mardi:') else 2] += 1
        else:
            counts[0] += 1
    return [(section, *counts) for section, counts in rows.items()]


def refusal(project):
    '''Why a document cannot be imported into *project* (a list of texts, empty if it can).'''
    if project is None:
        return [WAY_IN]
    if _documenting(project) is None:
        return [_('A MaRDMO document can only be imported into a project of a MaRDMO '
                  'documentation catalog (model, model basics, algorithm or workflow).')]
    if has_answers(project):
        return [_('This project has answers already. A MaRDMO document is imported only '
                  'into a project whose questionnaire is still empty.')]
    return []


def forget(request):
    '''Remove the session's document waiting for the import, and its file.'''
    stored = request.session.pop(SESSION_KEY, None)
    if stored:
        Path(stored['file']).unlink(missing_ok=True)


def _keep(request, project, file, name, hints=(), notes=None, source=None):
    '''Keep the checked document (in *file*) in the session for the import, with what its summary shows.'''
    forget(request)
    request.session[SESSION_KEY] = {'project': project.id, 'file': file, 'name': name,
                                    'hints': [str(hint) for hint in hints], 'notes': list(notes or []),
                                    'source': source}
    return request.session[SESSION_KEY]


def waiting(request, project):
    '''``(document, stored)`` of the session's document waiting for the import into *project*, or ``None``.'''
    stored = request.session.get(SESSION_KEY)
    if not stored or stored.get('project') != project.id:
        return None
    try:
        return json.loads(Path(stored['file']).read_text(encoding='utf-8')), stored
    except (OSError, ValueError):
        return None


def summary_context(project, document, stored):
    '''The summary of the *document* waiting for the import (*stored*: its entry in the session).

    The summary counts the items per section (named and ordered as in the preview, in the
    page's language) and shows what the document holds and how its items connect
    (:func:`~MaRDMO.exchange.preview.document_preview`),
    with the claims of its provenance at their items (or a tool's notes, :func:`offer`), as a list
    and as the graph of the result page.
    It is shown again in the import's step while the document waits (e.g. after a
    change of the page's language).
    '''
    hint = version_hint(document)
    preview = document_preview(document, project.catalog, stored.get('notes'))
    headings = {part.title: part.heading for part in preview}
    order = list(headings)
    rows = [(headings.get(section, section), *counts) for section, *counts in
            sorted(summary(document), key=lambda row: order.index(row[0]) if row[0] in order else len(order))]
    return {
        'project': project, 'file_name': stored.get('name') or '',
        'rows': rows, 'total': len(document.get('items', [])),
        'totals': [sum(row[column] for row in rows) for column in (1, 2, 3)],
        'new_publications': sum(1 for entry in document.get('items', []) if new_publication(entry.get(ID))),
        'hints': ([hint] if hint else []) + provenance_hints(document, project.catalog)
                 + list(stored.get('hints') or []),
        'preview': preview,
        'graph_data': document_graph(preview), 'graph_texts': graph_texts(),
    }


def offer(request, project, document, name, hints=(), notes=None, source=None):
    '''The summary of MaRDMO's import for a *document* another tool made, as after an upload.

    For tools that make documents inside RDMO (MaRDMO-LLM's import of a
    paper): their view returns this response.  The document is checked as
    an uploaded one is (the user's permission to import into *project*, an
    empty interview of a documentation catalog, :func:`check_document`);
    the summary names it *name* and shows *hints* (e.g. problems the tool
    left).  The claims of the document's provenance (#359) are shown at
    their items.  *notes* are deprecated (MaRDMO 0.9.0 only): the claims of a
    tool's document without provenance, dicts with ``item``, ``field``,
    ``basis`` (``stated`` or ``inferred``), ``page``, ``locator``,
    ``quote``, ``reason`` and ``verified``
    (:class:`~MaRDMO.exchange.preview.Note`); a document with provenance
    shows its claims instead.  The answer is a
    redirect to the import's step in RDMO's export and import area, which
    shows the summary while the document waits; "Import" then goes on in
    :class:`DocumentImport`, with
    its job and its page of unfilled items. What fails here is RDMO's error page.
    *source*, a short text of the tool's choice, comes back with the signal
    :data:`~MaRDMO.signals.document_imported` once the document is imported
    (so the tool can delete what it kept for it).

    Raises:
        PermissionDenied: the user may not import into *project*.
    '''
    if not request.user.has_perm('projects.import_project_object', project):
        raise PermissionDenied
    if notes:
        warnings.warn('offer(notes=…) is deprecated: give the claims in the provenance of the document (#359)',
                      DeprecationWarning, stacklevel=2)
    if import_key() is None:
        return _error(request, _('The import of MaRDMO documents is not enabled on this instance '
                                 '(PROJECT_IMPORTS).'))
    refused = refusal(project)
    if refused:
        return _error(request, *refused)
    if not is_document(document):
        return _error(request, _('The file is no MaRDMO document (its "format" is not %(format)s).')
                      % {'format': FORMAT})
    problems = check_document(document, project.catalog)
    if problems:
        return _error(request, _('The document cannot be imported into this project:'), *problems)
    file = handle_fetched_file(json.dumps(document, ensure_ascii=False).encode('utf-8'))
    _keep(request, project, file, name, hints, notes, source)
    # The summary is the import's step (a change of the page's language reloads it there)
    return redirect('project_import', project.id, import_key())


class UploadForm(forms.Form):
    '''The file of the import, checked as a document of the project's catalog.'''

    uploaded_file = forms.FileField(label=_('MaRDMO document (JSON)'),
                                    widget=forms.ClearableFileInput(attrs={'accept': '.json,application/json'}))

    def __init__(self, *args, project=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.project = project
        self.document = None

    def clean_uploaded_file(self):
        uploaded = self.cleaned_data['uploaded_file']
        limit = getattr(settings, 'MARDMO_IMPORT_MAX_SIZE', MAX_SIZE)
        if uploaded.size > limit:
            raise ValidationError(_('The file is larger than %(limit)d MB.') % {'limit': max(1, limit // 2 ** 20)})
        try:
            data = json.loads(uploaded.read().decode('utf-8'))
        except (UnicodeDecodeError, ValueError):
            raise ValidationError(_('The file is no JSON document.')) from None
        if not is_document(data):
            raise ValidationError(_('The file is no MaRDMO document (its "format" is not %(format)s).')
                                  % {'format': FORMAT})
        problems = check_document(data, self.project.catalog)
        if problems:
            raise ValidationError([_('The document cannot be imported into this project:')] + problems)
        uploaded.seek(0)
        self.document = data
        return uploaded


class DocumentImport(Import):
    """"MaRDMO document (JSON)" in RDMO's export and import area of a project whose questionnaire is empty (#360).

    RDMO 3 hands it the requests of its API for the import
    (``/api/v1/projects/projects/<id>/imports/<key>/``: :meth:`render` for
    GET, :meth:`submit` for POST) and checks the permission to import into
    the project.  The answers are HTML shown in RDMO's import step
    (:class:`~rdmo.core.plugins.PluginResponse`): MaRDMO's form, its summary,
    or why the project takes no document.  A document dropped on RDMO's
    upload comes in through :meth:`check` and :meth:`upload`.  "Import"
    starts the job (:func:`run_import`) and goes on to MaRDMO's progress page.
    In the project list (no project) the import only shows the way in.
    """

    label = _('MaRDMO document (JSON)')
    description = _('Import a MaRDMO document into the project, whose questionnaire must be empty.')

    accept = {'application/json': ['.json']}

    # The summary draws its graph with scripts (Cytoscape, MathJax)
    execute_script_tags = True

    @property
    def response(self):
        return PluginResponse(self)

    def _html(self, template, context):
        return self.response.html(template, {'project': self.current_project, **context})

    def _refused(self, errors):
        return self._html('MaRDMO/import_error.html', {'errors': errors})

    # RDMO's upload of a file

    def check(self):
        """Whether RDMO's uploaded file is a MaRDMO document (any catalog: :meth:`upload` says what does not fit)."""
        try:
            return is_document(json.loads(Path(self.tmp_file_name).read_text(encoding='utf-8')))
        except (OSError, TypeError, UnicodeDecodeError, ValueError):
            return False

    def upload(self):
        """Keep RDMO's uploaded document for the summary; what cannot be imported is RDMO's error of the upload."""
        problems = list(refusal(self.current_project))
        if not problems:
            limit = getattr(settings, 'MARDMO_IMPORT_MAX_SIZE', MAX_SIZE)
            path = Path(self.tmp_file_name)
            if path.stat().st_size > limit:
                problems = [_('The file is larger than %(limit)d MB.') % {'limit': max(1, limit // 2 ** 20)}]
            else:
                document = json.loads(path.read_text(encoding='utf-8'))
                problems = check_document(document, self.current_project.catalog)
                if problems:
                    problems = [_('The document cannot be imported into this project:'), *problems]
        if problems:
            raise UploadError({'uploaded_file': [str(problem) for problem in problems]})
        _keep(self.request, self.current_project, self.tmp_file_name, self.file_name)
        return self.response.json({'key': self.key})

    # The import's step

    def _form(self, form):
        limit = getattr(settings, 'MARDMO_IMPORT_MAX_SIZE', MAX_SIZE)
        return self._html('MaRDMO/import_form.html', {'form': form, 'max_size': max(1, limit // 2 ** 20)})

    def _summary(self, document, stored):
        return self._html('MaRDMO/import_summary.html', summary_context(self.current_project, document, stored))

    def render(self):
        refused = refusal(self.current_project)
        if refused:
            return self._refused(refused)
        found = waiting(self.request, self.current_project)
        if found is not None:
            return self._summary(*found)
        return self._form(UploadForm(project=self.current_project))

    def submit(self):
        if 'cancel' in self.request.POST:
            forget(self.request)
            return self.response.cancel()
        refused = refusal(self.current_project)
        if refused:
            return self._refused(refused)
        if self.request.POST.get('step') == 'import':
            return self._import()
        form = UploadForm(self.request.POST, self.request.FILES, project=self.current_project)
        if not form.is_valid():
            return self._form(form)
        uploaded = form.cleaned_data['uploaded_file']
        stored = _keep(self.request, self.current_project, handle_uploaded_file(uploaded), uploaded.name)
        return self._summary(form.document, stored)

    def _import(self):
        found = waiting(self.request, self.current_project)
        if found is None:
            forget(self.request)
            return self._refused([_('The uploaded document could not be found any more. Please upload it again.')])
        document, stored = found
        forget(self.request)
        job_id = get_random_string(16)
        _register_job_for_session(self.request, job_id)
        _progress_store[job_id] = {'kind': 'import', 'progress': 0, 'done': False, 'phase': 'starting',
                                   'error': None}
        start(in_language(translation.get_language(), run_import), job_id, self.current_project.id, document,
              stored.get('source'))
        return self.response.redirect(reverse('show_progress', args=[job_id]))


def start(function, *args):
    '''Run *function* in a background thread, as the export does (tests run it at once).

    The thread opens its own database connection, which Django closes only
    for the threads of requests: it is closed here at the end.
    '''
    def run():
        try:
            function(*args)
        finally:
            connection.close()
    threading.Thread(target=run, daemon=True).start()


def run_import(job_id, project_id, document, source=None):
    '''Write *document* into the project *project_id*, its progress in the job *job_id* (MaRDMO's progress page).

    Phases: ``items`` while the answers are written, ``relations`` while the
    items of the MaRDI Portal and Wikidata are filled in, then ``done``
    with the page to go to: the project, or :func:`show_import_result` when
    items could not be filled in (the project keeps everything else).  A
    document that cannot be written leaves the project as it was: phase
    ``error``.  Once written, :data:`~MaRDMO.signals.document_imported` is
    sent with the project and *source* (the tag of :func:`offer`).
    '''
    def state(**data):
        _progress_store[job_id] = {'kind': 'import', 'done': False, 'error': None, **data}

    try:
        project = Project.objects.get(pk=project_id)
        if has_answers(project):
            raise DocumentError([gettext('the project has answers already')])
        state(progress=5, phase='items')
        clear(project)
        failed = []
        services.write(project, document, failed=failed, compare=True,
                       progress=lambda done, total: state(progress=10 + 90 * done // max(total, 1), phase='relations'))
    except DocumentError as error:
        state(progress=-1, phase='error', done=True,
              error=gettext('Nothing was imported: %(problems)s') % {'problems': '; '.join(error.problems)})
        return
    except Exception as error:  # noqa: BLE001 - the progress page names any failure of the job
        state(progress=-1, phase='error', done=True,
              error=gettext('The import stopped: %(error)s. What was written so far stays in the project.')
              % {'error': error})
        return
    finished = {'kind': 'import', 'progress': 100, 'phase': 'done', 'done': True, 'error': None,
                'project': project_id, 'unfilled': failed}
    finished['redirect'] = (reverse('show_import_result', args=[job_id]) if failed
                            else reverse('project', args=[project_id]))
    for receiver, answer in document_imported.send_robust(sender=DocumentImport, project=project, source=source):
        if isinstance(answer, Exception):
            logger.error('MaRDMO: %r failed on the import into project %s: %s', receiver, project_id, answer)
    _progress_store[job_id] = finished


@login_required
@require_GET
def show_import_result(request, job_id):
    '''The items of an import that could not be filled in from the MaRDI Portal or Wikidata, and the way on.'''
    if not _job_belongs_to_session(request, job_id):
        raise Http404()
    job = _progress_store.get(job_id)
    if not job or job.get('kind') != 'import' or not job.get('done'):
        raise Http404()
    project = Project.objects.filter(pk=job['project']).first()
    if project is None:
        raise Http404()
    # Named as the user knows them: a document calls the section "computational-task"
    unfilled = [{**item, 'section': gettext(CLASSES.get(item['section'], item['section']))}
                for item in job.get('unfilled', [])]
    return render(request, 'MaRDMO/import_result.html', {'project': project, 'unfilled': unfilled})
