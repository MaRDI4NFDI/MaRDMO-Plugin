'''Main export entry points and RDMO provider classes for MaRDMO.

Provides:

- :class:`MaRDMOExportProvider` — "Export to MaRDI Portal" in RDMO's
  "Export / Import" area: the preview with what prevents the export, then
  the portal's login and the upload, for the model, algorithm, and workflow
  documentation catalogs.
- :class:`MaRDMOQueryProvider` — "Query MaRDI Portal": the query of the
  search catalog and its results, without login.
- :func:`preview_context` — the context of the preview of both.
'''

import json

from django.urls import reverse
from django.utils.translation import gettext, gettext_lazy as _, ngettext

from rdmo.core.plugins import PluginResponse, PluginSession
from rdmo.projects.exports import Export
from rdmo.projects.models import Project

from .core.catalogs import SEARCH, catalog_of
from .export.duplicates import preview_duplicates, reuse, same_duplicate
from .core.config import catalog_questions, get_item_url, get_options, get_questions
from .project.answers import get_answers, process_question_dict
from .export.ordering import topological_order
from .project.pages import describe_items_without_page, distinguish_publications, link_to_pages
from .project.writes import batched_writes
from .project.baseline import as_loaded, loaded_pages
from .project.protection import added_pages
from .project import confirmed_symbols
from .export.oauth2 import credentials, portal_client, start_upload
from .project.pages import add_tab_names, interview_urls
from .export.problems import attach as attach_problems, report_lines
from .export import pipeline
from .exchange.review import pending

from .search.sparql import SEARCH_LIMIT
from .search.worker import search
from .components.publication.worker import PublicationRetriever


def _documenting(project):
    '''The :class:`~MaRDMO.core.catalogs.Catalog` of *project* if it documents items, else ``None``.'''
    catalog = catalog_of(project)
    return catalog if catalog and catalog.documents else None


def documentation_answers(project, mode = 'submit'):
    '''Collect and pre-process user answers for the documentation catalogs.

    Reads all RDMO project values, names the pages by their tabs, gives
    relations the name and description of their page, applies the
    catalog's preview step, and returns the structured answers dict
    alongside the global options dict.

    Supports the model, algorithm, and workflow documentation catalogs;
    callers check the catalog beforehand.  The search catalog is handled
    by :class:`MaRDMOQueryProvider`.

    Args:
        project: The RDMO project, of a documenting catalog.
        mode: ``'preview'`` first looks up the citation data of the
              publications and stores it in the project; ``'submit'``
              (default) reads what is stored.

    Returns:
        Tuple ``(answers, options)`` where *answers* is a nested dict
        organised by entity type (e.g. ``{"field": {...}, "model": {...}}``)
        and *options* maps RDMO option URIs to their string values.
    '''
    options = get_options()

    catalog = catalog_of(project)
    questions = get_questions(catalog.questions) | get_questions('publication')
    if catalog.subset:
        # The basics catalog shares the model's questions but has fewer (#168)
        questions = catalog_questions(questions, project.catalog)
    answers = process_question_dict(
        project=project,
        questions=questions,
        get_answer=get_answers
    )

    if mode == 'preview':
        publication = PublicationRetriever()
        # MaRDMO always works on the current values, also when the export
        # was opened from a snapshot
        with batched_writes():
            answers = publication.get_information(
                project=project,
                snapshot=None,
                answers=answers,
            )
        # The export reads the citation data (title, authors, journal, ...)
        # from the project; read the answers again so the preview shows it too
        answers = process_question_dict(
            project=project,
            questions=questions,
            get_answer=get_answers
        )

    # Pages are named by their tab (#152); relations show their page's
    # name and description (IDs, #100), own items without page a generic
    # one (#129)
    add_tab_names(project, answers)
    # Publications with the name and description of another one get their DOI in it (#183)
    distinguish_publications(answers)
    link_to_pages(answers)
    describe_items_without_page(answers)

    prepare = catalog.prepare_class()
    answers = prepare.preview(answers)
    # Symbols without a quantity the user confirmed are not asked for again (#367)
    confirmed_symbols.apply(project, answers)

    return answers, options


class LoadedDocumentation:
    '''The documentation as MaRDMO loaded it from the portal (#241): what the export compares with.

    Attributes:
        pages: ``{(section, page): Baseline}`` of every tab loaded from the portal.
    '''

    def __init__(self, project, pages):
        self.project, self.pages = project, pages
        self._answers = None

    @property
    def answers(self):
        '''The answers with the tabs of :attr:`pages` as loaded; read once, when the export needs them.'''
        if self._answers is None:
            with as_loaded(self.pages):
                self._answers, __ = documentation_answers(self.project)
        return self._answers


def curated_answers(project):
    '''``(pages, loaded)``: the curated pages (#241) and the :class:`LoadedDocumentation`, or ``({}, None)``.

    The export compares the answers with those as MaRDMO loaded them
    (:func:`MaRDMO.export.curation.plan`): the changes of the curated tabs,
    and the statements of every tab loaded from the portal that were removed
    on the portal since.  ``({}, None)`` without tabs of portal items.
    '''
    pages = loaded_pages(project)
    if not pages:
        return {}, None
    return {place: baseline for place, baseline in pages.items() if baseline.curate}, LoadedDocumentation(project,
                                                                                                          pages)


def preview_context(provider, template, answers, option, submit_label, duplicates=None, gate=None, connected=True):
    """The context of the preview (``MaRDMO/preview.html``) of *provider*.

    Args:
        provider:   The export that shows it (:class:`MaRDMOExportProvider` or
                    :class:`MaRDMOQueryProvider`), with ``project``.
        template:   Template of the catalog, included in the preview.
        answers:    Prepared answers dict passed to the template context.
        option:     The options, passed to the template.
        duplicates: :class:`~MaRDMO.export.duplicates.Report` of the items that are on
                    the MaRDI Portal already; shown at the top, and while it has
                    rows the export button is disabled (#141).
        gate:       :class:`~MaRDMO.export.pipeline.Gate` of the checks; while it is
                    not clear the export button is disabled (#152).
        connected:  Whether the instance has the credentials of the export; without
                    them the preview says so and has no export button.
    """
    return {
        'include_file': template,
        'title': provider.project.title,
        'answers': answers,
        'option': option,
        'submit_label': submit_label,
        'duplicates': duplicates,
        'gate': gate,
        'connected': connected,
        # The questionnaire pages of the problems' pages, linked in "Before you export"
        'interview': interview_urls(provider.project, {problem.page.section for problem in
                                                   gate.problems + gate.symbols + gate.hints
                                                   if problem.page is not None}) if gate else {},
        'project': provider.project,
        'mardiURI': get_item_url('mardi'),
        'wikidataURI': get_item_url('wikidata'),
    }


class _Step:
    """What MaRDMO's exports share in RDMO 3's export area: the answers to the frontend.

    RDMO shows the HTML of a :class:`~rdmo.core.plugins.PluginResponse` in the
    project's "Export / Import" area and posts every form in it to ``submit()``,
    with the name of the button clicked.
    """

    @property
    def response(self):
        return PluginResponse(self)

    def html(self, template, context):
        return self.response.html(template, context)

    def error(self, title, *errors, back=False):
        """An error in the export step: *title*, *errors*, and a button back to the preview if *back*."""
        return self.html('MaRDMO/export_error.html', {'title': title, 'errors': errors, 'back': back})


# The export page names what the export finds; the preview offered the export,
# so it found nothing then (#152)
CHANGED_HINT = _('Something changed since the preview. Open the preview again, fix the points it lists, '
                 'then export.')
UNCONFIRMED_HINT = _('Answers imported from a source wait for your check. Check them in the questionnaire and '
                     'confirm each tab ("I checked this tab"), then export. Nothing was exported.')
SYMBOLS_HINT = _('Formulas have symbols that no symbol table connects to a quantity. Add them to a table in the '
                 'questionnaire or confirm them in the preview, then export. Nothing was exported.')
ADDITIONS_HINT = _('Tabs of MaRDI Portal items are locked, but something was added or changed on them. In the questionnaire, choose '
                   '"Curate this item on the MaRDI Portal" or "Restore the portal\'s state" on each of these tabs, then export. '
                   'Nothing was exported.')
CURATE_HINT = _('The export changes items of the MaRDI Portal you curate. Confirm the changes in the preview '
                '("I want to change these items on the MaRDI Portal"), then export. Nothing was exported.')
UNREACHABLE_HINT = _('The MaRDI Portal is not reachable at the moment, so the documentation could not be '
                     'checked completely. Nothing was exported; please try again shortly.')


class MaRDMOExportProvider(_Step, Export):
    """The export to the MaRDI Portal of the model, algorithm and workflow documentations.

    ``render()`` shows the preview with what prevents the export (items on the
    portal already, problems of the documentation).  The buttons of the
    preview post to ``submit()``:

    - *Cancel* goes back to the project;
    - *Check again* shows the preview again;
    - *Apply* of "Use this item" makes an item the portal item it duplicates (#141);
    - the export button checks the documentation once more and sends the user
      to the portal's login (:mod:`MaRDMO.export.oauth2`); after it, RDMO's
      callback calls :meth:`start_upload`.
    """

    label = _('Export to MaRDI Portal')
    description = _('Export the documentation of the project to the MaRDI Portal, after a preview.')
    execute_script_tags = True

    @property
    def client(self):
        """The OAuth client of the portal login; RDMO's callback finds the login of this export by it."""
        return portal_client(self)

    @property
    def session(self):
        return PluginSession(self)

    def render(self):
        """The preview of the documentation, with the checks of the export at the top."""
        catalog = _documenting(self.project)
        if not catalog:
            return self.error(_('Catalog Error'), _('The catalog is not supported by the MaRDMO Plugin.'))

        answers, options = self.get_post_data('preview')
        prepare_class, checks_class = catalog.prepare_class, catalog.checks_class
        # Items that are on the MaRDI Portal already, at the top (#141)
        duplicates = preview_duplicates(self.project, answers, prepare_class())
        # Everything the export checks, so a clean preview exports (#152)
        curated, loaded = curated_answers(self.project)
        gate = pipeline.run(self.project, answers, prepare_class, checks_class,
                            preview=True, duplicates=duplicates, unconfirmed=self._unconfirmed(),
                            additions=self._additions(),
                            curated=curated, loaded=loaded)
        # The red marks of the pages are these problems (#152), the blue ones the hints (#167)
        attach_problems(answers, gate.problems + gate.hints)
        return self.html('MaRDMO/preview.html', preview_context(
            self, catalog.template, answers, options, _('Export to MaRDI Portal'),
            duplicates=duplicates, gate=gate, connected=all(credentials())))

    def submit(self):
        """The buttons of the preview (see the class)."""
        data = self.request.POST
        if 'cancel' in data:
            return self.response.cancel()

        catalog = _documenting(self.project)
        if not catalog:
            return self.error(_('Unknown catalog'), _('Cannot handle this catalog type.'))
        if 'reuse' in data:
            return self._reuse(catalog, data.get('item', ''), data.get('qid', ''))
        if 'confirm-symbols' in data or 'unconfirm-symbols' in data:
            return self._decide_symbols(data)
        if 'export' not in data:
            return self.render()
        if not all(credentials()):
            return self.error(_('Missing Credentials'), _('Credentials for MaRDI Portal are missing!'))
        return self._submit_catalog(catalog)

    def _reuse(self, catalog, item, qid):
        """Make *item* of the documentation the MaRDI Portal item *qid* it duplicates (#141).

        Nothing of the request is trusted: the duplicate is looked up again
        and must allow the reuse (:func:`~MaRDMO.export.duplicates.decide`).
        The user needs RDMO's permission to change the project's answers.
        Afterwards the preview runs its checks again: the item is no longer listed.
        """
        if not self.request.user.has_perm('projects.change_value_object', self.project):
            return self.error(_('Permission denied'), _('You may not change the answers of this project.'),
                              back=True)
        answers, _options = self.get_post_data()
        row = same_duplicate(preview_duplicates(self.project, answers, catalog.prepare_class()).rows, item, qid)
        if row is None:
            refused = _('The item is not, or no longer, a duplicate of this portal item.')
        elif row.action != 'reuse':
            refused = ' '.join(row.reasons) or _('This item cannot become the portal item.')
        elif not row.portal_label:
            refused = _('The label of the portal item could not be looked up; please try again.')
        else:
            reuse(self.project, row.duplicate, row.portal_label, row.portal_description)
            return self.render()
        return self.error(_('The portal item cannot be used'), refused, back=True)

    def _decide_symbols(self, data):
        """Confirm that symbols of a formula stand for no quantity, or take that back (#367).

        The formula is read again: only symbols the user saw that it still
        has, and that no table defines, are confirmed.  The user needs RDMO's
        permission to change the project's answers.  Afterwards the preview
        runs its checks again.
        """
        if not self.request.user.has_perm('projects.change_value_object', self.project):
            return self.error(_('Permission denied'), _('You may not change the answers of this project.'),
                              back=True)
        answers, _options = self.get_post_data()
        section, index = data.get('section', ''), data.get('page', '')
        pages = answers.get(section)
        page = pages.get(int(index)) if isinstance(pages, dict) and index.isdecimal() else None
        if not isinstance(page, dict) or not page.get('ID') or page['ID'] != data.get('item'):
            return self.error(_('Nothing changed'), _('This formula is no longer in the documentation, or its tab '
                                                      'has another item now.'), back=True)
        if 'unconfirm-symbols' in data:
            confirmed_symbols.unconfirm(self.project, section, int(index))
            return self.render()
        try:
            symbols = json.loads(data.get('symbols', ''))
        except ValueError:
            symbols = []
        if not isinstance(symbols, list) or not confirmed_symbols.confirm(self.project, section, int(index), page,
                                                                         symbols):
            return self.error(_('Nothing changed'), _('The confirmation could not be stored.'), back=True)
        return self.render()

    def _submit_catalog(self, catalog):
        """Check the documentation once more and send the user to the portal's login.

        Runs what the preview ran (:func:`~MaRDMO.export.pipeline.run`): the
        preview offers the export only when it found nothing, so whatever is
        found now changed since the preview (in the documentation or on the
        MaRDI Portal).  The payload waits in the session for :meth:`start_upload`.
        """
        answers, __ = self.get_post_data()
        curated, loaded = curated_answers(self.project)
        gate = pipeline.run(self.project, answers, catalog.prepare_class, catalog.checks_class,
                            unconfirmed=self._unconfirmed(), additions=self._additions(), curated=curated,
                            loaded=loaded)
        if gate.unconfirmed:
            return self.error(_('Imported answers not checked'), UNCONFIRMED_HINT,
                              *[f'{_(page["title"])}, {page["label"]} ({page["name"]})' if page['label']
                                else f'{_(page["title"])}, {page["name"]}' for page in gate.unconfirmed], back=True)
        if gate.additions:
            return self.error(_('Additions to locked portal items'), ADDITIONS_HINT,
                              *[f'{_(page["title"])}, {page["label"]} ({page["name"]})' if page['label']
                                else f'{_(page["title"])}, {page["name"]}' for page in gate.additions], back=True)
        if gate.ask_symbols and not (gate.unreachable or gate.problems):
            return self.error(_('Symbols without a quantity'), SYMBOLS_HINT, *map(str, gate.symbols), back=True)
        if gate.unreachable:
            return self.error(_('MaRDI Portal not reachable'), gate.unreachable, UNREACHABLE_HINT, back=True)
        if gate.internal:
            # MaRDMO's error, not the documentation's: nothing changed
            return self.error(_('Export not possible'), *[str(problem.message) for problem in gate.problems])
        if gate.problems:
            return self.error(_('Incomplete or Inconsistent Documentation'),
                              CHANGED_HINT, *report_lines(gate.problems), back=True)
        if gate.curation and not self.request.POST.get('curate'):
            # Changing portal items needs the user's word (#241)
            return self.error(_('Changes on the MaRDI Portal not confirmed'), CURATE_HINT, back=True)
        self.session.set('export', {'project': self.project.pk, 'payload': gate.payload,
                                    'dependency': list(topological_order(gate.dependency))})
        return self.client.redirect(next_method='start_upload')

    def _unconfirmed(self):
        '''The tabs of the project whose imported answers nobody confirmed yet, with the URL of their page (#361).

        Read here, not by the pipeline (``export`` does not use ``exchange``):
        :func:`MaRDMO.exchange.review.pending`.  The answers are read now, so a
        tab confirmed or changed since the preview counts as it is.
        '''
        base = reverse('project', args=[self.project.pk]) + 'questionnaire/'
        # The sections as the checks name them (the problems of the preview)
        names = getattr(_documenting(self.project).checks_class, 'section_map', {}) or {}
        return [{**page, 'title': names.get(page['section'], page['title']),
                 'url': f"{base}{page['rdmo_page']}/" if page['rdmo_page'] else ''}
                for page in pending(self.project)]

    def _additions(self):
        '''The locked tabs of portal items with additions, with the URL of their page (#468, as :meth:`_unconfirmed`).'''
        base = reverse('project', args=[self.project.pk]) + 'questionnaire/'
        names = getattr(_documenting(self.project).checks_class, 'section_map', {}) or {}
        return [{**page, 'title': names.get(page['section'], page['section']),
                 'url': f"{base}{page['rdmo_page']}/" if page['rdmo_page'] else ''}
                for page in added_pages(self.project)]

    def start_upload(self):
        """After the portal's login (called by RDMO's callback): start the upload of the waiting export.

        The export is created without project; the project is the one the
        payload was made of, and the user must still be allowed to export it.
        The token is used for this upload only: the next export asks the
        portal again.
        """
        waiting = self.session.pop('export')
        access_token = self.client.access_token
        self.client.clear_token()
        if not waiting:
            return self.client.render_error(_('OAuth authorization successful'),
                                            _('But no export is waiting any more.'))
        project = Project.objects.filter(pk=waiting['project']).first()
        if project is None or not self.request.user.has_perm('projects.export_project_object', project):
            return self.client.render_error(_('Export not possible'),
                                            _('You may not export this project.'))
        return start_upload(self.request, access_token, waiting['payload'], waiting['dependency'], project)

    def get_post_data(self, mode = 'submit'):
        """The answers of the project as the preview and the export read them (:func:`documentation_answers`)."""
        return documentation_answers(self.project, mode)


class MaRDMOQueryProvider(_Step, Export):
    """The query of the MaRDI Portal for the items the search catalog asks for.

    ``render()`` shows the query (SPARQL), ``submit()`` its results; no login,
    nothing is written to the portal.
    """

    label = _('Query MaRDI Portal')
    description = _('Search the MaRDI Portal for the items the project asks for.')

    def render(self):
        """The SPARQL query of the project, with the button that runs it."""
        if getattr(catalog_of(self.project), 'kind', None) != SEARCH:
            return self.error(_('Catalog Error'), _('The catalog is not supported by the MaRDMO Query Plugin.'))
        answers, options = self.get_post_data()
        return self.html('MaRDMO/preview.html', preview_context(
            self, 'MaRDMO/preview_search.html', answers, options, _('Query MaRDI Portal')))

    def submit(self):
        """*Cancel* goes back to the project, *Back to the query* to the query; else the results."""
        data = self.request.POST
        if 'cancel' in data:
            return self.response.cancel()
        if getattr(catalog_of(self.project), 'kind', None) != SEARCH:
            return self.error(_('Unknown catalog'), _('Cannot handle this catalog type.'))
        if 'export' not in data:
            return self.render()
        return self.submit_mardmo_search()

    def submit_mardmo_search(self):
        """Run the query on the MaRDI Portal and show the matching items.

        The headline counts the results, or says that there are more than
        :data:`~MaRDMO.search.sparql.SEARCH_LIMIT`; the class of the search
        mode stands above them, as on the result page of the export.
        """
        answers, _options = self.get_post_data()
        kind, count = answers.get('kind'), len(answers['links'])
        if answers.get('more'):
            heading = gettext('More than %(limit)s results in the MaRDI Portal') % {'limit': SEARCH_LIMIT}
        elif count:
            heading = ngettext('%(count)s result in the MaRDI Portal', '%(count)s results in the MaRDI Portal',
                               count) % {'count': count}
        else:
            heading = gettext('No results in the MaRDI Portal')

        return self.html('MaRDMO/search_results.html', {
            'heading': heading,
            'kind': gettext(kind) if kind else '',
            'links': answers['links'],
            'more': answers.get('more', False),
            'limit': SEARCH_LIMIT,
            'searchFailed': answers.get('search_failed', False),
        })

    def get_post_data(self):
        """Load and execute the search query for the search catalog.

        Reads the search configuration from RDMO project values and dispatches
        to the :func:`~MaRDMO.search.worker.search` function to retrieve
        matching items from the MaRDI Portal.  Callers check beforehand that
        the project uses the search catalog.

        Returns:
            Tuple ``(answers, options)`` where *answers* contains the search
            results and *options* maps RDMO option URIs to their string values.
        """
        options = get_options()

        answers = process_question_dict(
            project = self.project,
            questions = get_questions('search'),
            get_answer = get_answers
        )

        return search(answers, options), options
