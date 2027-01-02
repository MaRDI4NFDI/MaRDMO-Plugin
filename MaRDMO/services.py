'''MaRDMO's service API (#319): what a tool needs to write documentations, without MaRDMO's insides.

Every service takes and returns plain data (strings, lists, dicts) that
can be written as JSON; a documentation is a document of the exchange
format (:mod:`MaRDMO.exchange`, ``docs/concepts/exchange-format.md``).
Catalogs are named as in a document: ``mardmo-model-catalog``,
``mardmo-model-basics-catalog``, ``mardmo-algorithm-catalog``,
``mardmo-interdisciplinary-workflow-catalog``.

- :func:`search`: the options of a section's dropdown for a text
- :func:`item`: what the interview fills in for an item of the MaRDI Portal or Wikidata
- :func:`publication`: a publication by its identifier (DOI, arXiv ID, zbMATH number, Zenodo record)
- :func:`check`: what the preview finds in a document
- :func:`check_tex`: the TeX check of a formula
- :func:`score`: how well a document matches a ground truth (the benchmark, :mod:`MaRDMO.benchmark`)
- :func:`read`, :func:`write`, :func:`schema`: a project as a document, a
  document into a project (with the fill-in), the JSON Schema of a catalog

:func:`item`, :func:`publication` and :func:`check` work on a temporary
project of the catalog, which is deleted when they return: they run what
the interview and the preview run, without a project of the user's.
'''
import time
from contextlib import contextmanager, nullcontext

import requests

from django.contrib.sites.models import Site
from rdmo.options.models import OptionSet
from rdmo.projects.models import Project
from rdmo.questions.models import Catalog as RDMOCatalog

from .benchmark import score as score_documents
from .components.publication.handlers import look_up_citation
from .components.publication.worker import typed_identifiers, write_identifiers
from .components.tex_check import check_formula
from .core.catalogs import catalog_of, catalogs
from .core.ids import NOT_FOUND, is_portal_item, item_text, new_publication, publication_identifier
from .core.searches import PROVIDERS
from .core.values import extract_parts
from .exchange import additions
from .exchange.document import (
    ANSWERS, BLOCKS, DESCRIPTION, FORMAT, ID, NAME, PUBLICATION, REFERENCES, SECTION, DocumentError, check_document,
    fields_of, provenance_hints, read_document, record_provenance, renew_claims, version_hint,
    write_document,
)
from .exchange.layout import layout
from .exchange.schema import json_schema
from .export import pipeline
from .export.duplicates import item_ids, preview_duplicates
from .main import documentation_answers
from .project.baseline import places, recording
from .project.records import section_of
from .project.writes import batched_writes
from .providers import search_options
from .router import HANDLER_MAP
from .sources.portal import find_portal_items, portal_labels

__all__ = ['DocumentError', 'check', 'check_tex', 'item', 'publication', 'read', 'schema', 'score', 'search', 'write']

SCRATCH_TITLE = 'MaRDMO service (temporary)'
'''The title of the temporary projects of :func:`item`, :func:`publication` and :func:`check`.'''

FILL_WAITS = (5, 15)
'''Seconds to wait before each new attempt of a fill-in that the MaRDI Portal or Wikidata did not answer.'''


def _catalog(name):
    '''The RDMO catalog of MaRDMO's documenting catalog *name*.

    Raises:
        ValueError: If *name* is not one of them, or not in the database.
    '''
    entry = catalogs().get(name)
    if entry is None or not entry.documents:
        names = ', '.join(sorted(key for key, value in catalogs().items() if value.documents))
        raise ValueError(f'no catalog {name!r}; the catalogs are {names}')
    catalog = RDMOCatalog.objects.filter(uri=entry.uri).first()
    if catalog is None:
        raise ValueError(f'the catalog {name!r} is not imported')
    return catalog


def _section(catalog, section):
    '''The :class:`~MaRDMO.exchange.layout.Section` *section* of the RDMO catalog *catalog*.'''
    sections = layout(catalog)
    if section not in sections:
        raise ValueError(f'no section {section!r}; the sections are {", ".join(sections)}')
    return sections[section]


@contextmanager
def _scratch(catalog):
    '''A new project of *catalog* (a name), deleted at the end of the block.'''
    project = Project.objects.create(title=SCRATCH_TITLE, catalog=_catalog(catalog), site=Site.objects.get_current())
    try:
        yield project
    finally:
        project.delete()


def _sources(failed):
    '''The sources whose search failed (``mardi``, ``wikidata``), from the names of :func:`query_sources`.'''
    return sorted({name.split('-', 1)[0] for name in failed})


# Search

def _provider(catalog, uri):
    '''The key of the search of the ID question *uri* in *catalog* (an RDMO catalog), ``None`` if it has none.

    The question of *catalog*, not another one of the attribute: catalogs
    share attributes (a research problem's and an algorithmic problem's ID)
    with other searches.
    '''
    questions = [question for question in catalog.questions
                 if question.attribute is not None and question.attribute.uri == uri]
    return OptionSet.objects.filter(questions__in=questions, provider_key__in=list(PROVIDERS)) \
        .order_by('provider_key').values_list('provider_key', flat=True).first()


def search(catalog, section, text, project=None):
    '''The options of the dropdown of *section*'s pages for *text*, as the interview offers them.

    The MaRDI Portal (by the section's classes and profile types) and
    Wikidata, as the section searches them; ``mardi:Q…`` or ``wikidata:Q…``
    finds that item, if it fits.  Publications are searched by identifier
    with its prefix (``doi:10.…``, ``arxiv:…``, ``zbmath:…``, ``zenodo:…``):
    the portal or Wikidata item, else the new publication (ID ``new:doi:…``).

    Args:
        catalog: The catalog's name (``mardmo-model-catalog``).
        section: The section (``mathematical-model``).
        text:    The search text.
        project: An RDMO project whose items of its own are offered too,
                 where the dropdown offers them (``None``: none).

    Returns:
        ``{'items': [{'id', 'label', 'description', 'source'}], 'failed': [source]}``,
        sorted by relevance; *source* is the ID's prefix (``mardi``,
        ``wikidata``, ``user``, ``new``); *failed* the sources that did not
        answer (an item may be missing then).

    Raises:
        ValueError: An unknown catalog or section.
    '''
    rdmo_catalog = _catalog(catalog)
    key = _provider(rdmo_catalog, _section(rdmo_catalog, section).id_field.uri)
    if key is None:
        raise ValueError(f'{section!r} has no search')
    failed = []
    items = []
    for option in search_options(PROVIDERS[key], text, project, failed):
        if option['id'] == NOT_FOUND:
            continue
        label, description, _ = extract_parts(option['text'])
        items.append({'id': option['id'], 'label': label, 'description': description,
                      'source': option['id'].split(':', 1)[0]})
    return {'items': items, 'failed': _sources(failed)}


# Items

def _attempts(work, failed, entry):
    '''Run *work*; a request to a source that fails is tried again after each wait of :data:`FILL_WAITS`.

    With the list *failed*, *entry* is added to it when the last attempt
    fails too, and the write goes on; without it, the error is raised.
    '''
    for wait in (*FILL_WAITS, None):
        try:
            return work()
        except requests.RequestException:
            if wait is None:
                if failed is None:
                    raise
                failed.append(entry)
                return None
            time.sleep(wait)


def _fill(project, document, progress=None, failed=None, compare=False):
    '''Fill in the items of the MaRDI Portal and Wikidata of *document* (written into *project*) without answers.

    As the interview does when such an item is selected: its handler
    (``router.HANDLER_MAP``) writes its answers and adds the pages of its
    related items.  Then the item's ID answer, and every answer that refers to
    it by the ID alone, get the text of the dropdowns from the name and
    description the handler wrote (:func:`_name_item`).  *progress* and
    *failed* as in :func:`write`.

    A publication is filled in also with relations of its own: a tool links
    the paper to its models and leaves the rest to MaRDMO.  They stay, as the
    user's: they are not part of what was loaded from the portal.  With
    *compare*, an item of the MaRDI Portal with answers is filled in as well,
    and keeps what it says beyond the portal (:mod:`~MaRDMO.exchange.additions`).
    '''
    handlers = HANDLER_MAP.get(catalog_of(project).name, {})
    sections = layout(project.catalog)
    items = [entry for entry in document.get('items', []) if is_portal_item(entry.get(ID))]
    bare = [entry for entry in items if not entry.get(ANSWERS)
            and (entry.get(SECTION) == PUBLICATION or not entry.get(BLOCKS))]
    described = [entry for entry in items if compare and entry not in bare and entry[ID].startswith('mardi:')]
    todo = [*((entry, False) for entry in bare), *((entry, True) for entry in described)]
    for done, (entry, keep) in enumerate(todo, 1):
        identifier = entry[ID]
        uri = sections[entry[SECTION]].id_field.uri
        handler = handlers.get(uri)
        value = project.values.filter(snapshot=None, attribute__uri=uri, set_prefix='',
                                      external_id=identifier).first()
        if handler and value:
            own = places(project, section_of(uri), value.set_index) if entry.get(BLOCKS) and not keep else ()

            def fill_in(handler=handler, value=value, section=sections[entry[SECTION]], own=own, keep=keep):
                with additions.kept(project, section, value.set_index) if keep else nullcontext():
                    with batched_writes(), recording(own):
                        handler(value)
                    _name_item(project, section, value)
                if keep:
                    renew_claims(project, section, value.set_index)
            _attempts(fill_in, failed, {ID: identifier, SECTION: entry[SECTION], 'text': value.text})
        if progress is not None:
            progress(done, len(todo))


def _name_item(project, section, value):
    '''Give the ID answer *value* of a filled-in item the text "Label (Description) [source]" of its page's answers.

    Written without signals (``update``), as :func:`write_document` writes;
    answers elsewhere that refer to the item with the same text as *value*
    (its ID alone, see :func:`~MaRDMO.exchange.document.write_document`) get
    it too.  A page without name keeps its text.
    '''
    answers, __, __ = fields_of(section)
    found = {}
    for key in (NAME, DESCRIPTION):
        question = answers.get(key)
        if question is None:
            continue
        set_prefix, set_index, __ = question.storage(value.set_index)
        stored = project.values.filter(snapshot=None, attribute__uri=question.uri, set_prefix=set_prefix,
                                       set_index=set_index).first()
        found[key] = stored.text if stored else ''
    if not found.get(NAME):
        return
    text = item_text(found[NAME], found.get(DESCRIPTION, ''), value.external_id)
    project.values.filter(snapshot=None, external_id=value.external_id, text=value.text).update(text=text)


def _publications(project, document, fill, failed=None):
    '''Give the new publications of *document* (written into *project*) their identifiers; with *fill* their citation.

    A publication of the document with the ID ``new:<scheme>:…`` (as
    :func:`search` offers it) is a new one: its identifier becomes its
    reference (an arXiv ID with its DOI), as when it is selected in the
    interview, unless the document gives references of its own.  With
    *fill*, one without answers gets the citation of the most trusted
    source that knows it, looked up now (the interview looks it up in the
    background); none knows it: no citation.  Its relations (blocks) stay.
    '''
    pages = [entry for entry in document.get('items', []) if entry.get(SECTION) == PUBLICATION]
    for page, entry in enumerate(pages):
        typed = new_publication(entry.get(ID))
        if not typed:
            continue
        answers = entry.get(ANSWERS) or {}
        with batched_writes():
            if not answers.get(REFERENCES):
                write_identifiers(project, page, typed_identifiers(*typed))
            if fill and not answers:
                _attempts(lambda page=page, typed=typed: look_up_citation(project.pk, page, typed), failed,
                          {ID: entry.get(ID), SECTION: PUBLICATION, 'text': entry.get(ID).split(':', 1)[1]})


def write(project, document, fill=True, progress=None, failed=None, compare=False):
    '''Write *document* into *project*, an empty project of its catalog, as the interview would have it.

    :func:`~MaRDMO.exchange.document.write_document`; the claims of its
    provenance are kept per page (:func:`~MaRDMO.exchange.document.record_provenance`);
    a new publication (``new:doi:…``) gets its identifier.  Then, with *fill*, every item of
    the MaRDI Portal or Wikidata without answers is filled in from there, as
    when it is selected in the interview (its answers, the pages of its
    related items), and every new publication without answers gets its
    citation (:func:`_publications`).  A request to a source that fails is
    tried again after each wait of :data:`FILL_WAITS`.

    Args:
        progress: A function ``progress(done, total)``, called after each
            item of the fill-in.
        failed:   A list: an item whose fill-in fails also in its last
            attempt is added to it (``{'id', 'section', 'text'}``) and the
            write goes on.  Without it, the error is raised.
        compare:  Load the MaRDI Portal items that have answers in the
            document, too: their tabs are locked, and what the document says
            beyond the portal is an addition the preview asks about (#468).
            For a project the user goes on with; without it, a document read
            from a project is written back without asking the portal.

    Returns:
        ``{ID in the document: ID in the project}`` of the items whose ID changed.

    Raises:
        DocumentError: If the document cannot be written (then nothing is written).
    '''
    renamed = write_document(project, document)
    record_provenance(project, document)
    _publications(project, document, fill, failed)
    if fill:
        _fill(project, document, progress, failed, compare)
    return renamed


def read(project):
    '''The project *project* as a document of the exchange format (:func:`~MaRDMO.exchange.document.read_document`).'''
    return read_document(project)


def schema(catalog):
    '''The JSON Schema of the documents of *catalog* (its name).'''
    return json_schema(_catalog(catalog))


def item(catalog, section, identifier):
    '''What the interview fills in for the item *identifier* of *section*: a document.

    The item of the MaRDI Portal or Wikidata (``mardi:Q…``, ``wikidata:Q…``)
    with its answers, and the items it refers to (a model's formulas and
    their quantities, …) with theirs, as a document of *catalog*.

    Raises:
        ValueError: An unknown catalog or section, or *identifier* is no
            item of the MaRDI Portal or Wikidata.
    '''
    _section(_catalog(catalog), section)
    if not is_portal_item(identifier):
        raise ValueError(f'{identifier!r} is no item of the MaRDI Portal or Wikidata')
    with _scratch(catalog) as project:
        write(project, {'format': FORMAT, 'catalog': catalog, 'items': [{ID: identifier, SECTION: section}]})
        return read_document(project)


def publication(identifier, catalog='mardmo-model-catalog'):
    '''The publication *identifier* with its citation: a document of one publication (and its authors, journal).

    *identifier* has its prefix, as in the publication dropdown:
    ``doi:10.1007/BF01386390``, ``arxiv:2301.01234``, ``zbmath:0092.16002``,
    ``zenodo:1234567``.  A publication of the MaRDI Portal or Wikidata is
    that item, filled in as by :func:`item`; another is a new publication
    (ID ``new:<scheme>:…``) with the citation of the most trusted source
    that knows it (Crossref, DataCite, zbMATH, doi.org), or without one.

    Returns:
        ``{'document': …, 'failed': [source]}``; *failed* are the sources
        that did not answer the search (the publication may be on the
        portal although it is new here).

    Raises:
        ValueError: *identifier* is no identifier of a publication.
    '''
    typed = publication_identifier(identifier)
    if not typed or not typed[1]:
        raise ValueError(f'{identifier!r} is no identifier with its prefix (doi:, arxiv:, zbmath:, zenodo:)')
    found = search(catalog, PUBLICATION, identifier)
    first = found['items'][0]['id'] if found['items'] else None
    if is_portal_item(first):
        return {'document': item(catalog, PUBLICATION, first), 'failed': found['failed']}
    with _scratch(catalog) as project:
        renamed = write(project, {'format': FORMAT, 'catalog': catalog, 'items': [{ID: first, SECTION: PUBLICATION}]})
        own = renamed[first]
        document = read_document(project)
    for entry in document['items']:
        if entry[ID] == own:
            entry[ID] = first
    return {'document': document, 'failed': found['failed']}


# Checks

def _place(problem, numbers):
    '''The item of the document a problem of the preview is about: ``(ID, number)``, ``(None, None)`` for none.'''
    page = problem.page
    if page is None or not page.item:
        return None, None
    return numbers.get(page.item, (page.item, None))


def _problem(problem, numbers):
    identifier, number = _place(problem, numbers)
    return {'item': identifier, 'number': number, 'section': problem.section, 'field': problem.field,
            'message': str(problem.message)}


def check(document, duplicates=True):
    '''What the preview finds in *document*: what keeps it from being exported, and the hints.

    The document is written into a temporary project of its catalog (with
    the fill-in of :func:`write`), and the preview's checks run on it:
    the checks of the catalog, the TeX check, the items on the MaRDI Portal
    already (with *duplicates*) and the export's own checks.  These ask the
    MaRDI Portal and Wikidata.

    The result is a dict with four keys.  ``problems`` is what prevents the
    export, ``[{'item', 'number', 'section', 'field', 'message'}]``: *item*
    is the item's ID in the document, *number* its place in ``items`` (from
    1), both ``None`` for a problem of the whole documentation.  ``hints``
    is what portal items of the document could have, and the symbols of its
    formulas that no symbol table defines (the export asks the user, #367),
    as ``problems``, and first, without item, whether the document was written for another
    questionnaire series (:func:`~MaRDMO.exchange.document.version_hint`)
    and which claims of its provenance name no item or answer of it
    (:func:`~MaRDMO.exchange.document.provenance_hints`).
    ``duplicates`` are the items that are on the MaRDI Portal already,
    ``[{'item', 'number', 'rule', 'portal', 'action', 'reasons'}]``: *rule*
    is the same ``wikidata`` QID, the same ``doi``, the same ``label`` and
    description, or another item of the ``documentation``; *action* is
    ``reuse``, ``rename``, ``replace`` or ``unknown``.  ``unreachable`` says
    why the MaRDI Portal could not be asked, or is ``None``.  A document
    that cannot be written has only the problems of
    :func:`~MaRDMO.exchange.document.check_document`, without item.

    Returns:
        ``{'problems', 'hints', 'duplicates', 'unreachable'}``, as above.
    '''
    try:
        catalog = _catalog(document.get('catalog'))
    except ValueError as error:
        return _result(problems=[_plain(str(error))])
    general = [_plain(hint) for hint in [version_hint(document)] if hint]
    problems = check_document(document, catalog)
    if problems:
        return _result(problems=[_plain(problem) for problem in problems], hints=general)
    general += [_plain(hint) for hint in provenance_hints(document, catalog)]
    # Items without ID get a name no other item has, so that their problems name them
    given = document.get('items', [])
    taken = {entry.get(ID) for entry in given}
    names = [entry.get(ID) if entry.get(ID) is not None else _free(f'#{number}', taken)
             for number, entry in enumerate(given, 1)]
    document = {**document, 'items': [{**entry, ID: name} for entry, name in zip(given, names, strict=True)]}
    with _scratch(document['catalog']) as project:
        renamed = write(project, document)
        numbers = {renamed.get(name, name): (entry.get(ID), number)
                   for number, (entry, name) in enumerate(zip(given, names, strict=True), 1)}
        answers, __ = documentation_answers(project, 'preview')
        declared = catalog_of(project)
        report = preview_duplicates(project, answers, declared.prepare_class()) if duplicates else None
        gate = pipeline.run(project, answers, declared.prepare_class, declared.checks_class, preview=True,
                            duplicates=report, ask_symbols=False)
    return _result(
        problems=[_problem(problem, numbers) for problem in gate.problems],
        hints=general + [_problem(problem, numbers) for problem in gate.symbols + gate.hints],
        duplicates=[_duplicate(row, numbers) for row in (report.rows if report else [])],
        unreachable=str(gate.unreachable) if gate.unreachable else None,
    )


def _free(name, taken):
    '''*name*, or with ``#`` added until no item has it.'''
    while name in taken:
        name = f'{name}#'
    return name


def _plain(message):
    return {'item': None, 'number': None, 'section': None, 'field': None, 'message': message}


def _duplicate(row, numbers):
    duplicate = row.duplicate
    identifier, number = next((numbers[own] for own in item_ids(duplicate.item) if own in numbers),
                              (duplicate.item.get('ID'), None))
    qid = duplicate.qid
    return {'item': identifier, 'number': number, 'rule': duplicate.rule,
            'portal': f'mardi:{qid}' if qid and ':' not in qid else qid or None,
            'action': row.action, 'reasons': [str(reason) for reason in row.reasons]}


def _result(problems=(), hints=(), duplicates=(), unreachable=None):
    return {'problems': list(problems), 'hints': list(hints), 'duplicates': list(duplicates),
            'unreachable': unreachable}


def check_tex(latex):
    '''The TeX check of the MaRDI Portal for the formula *latex*, as the interview shows it.

    Returns:
        ``{'state', 'message', 'checked'}``: *state* ``valid`` (with the
        checker's form of the formula in *checked*), ``invalid`` (with the
        checker's message), or ``unverified`` (the checker could not be
        reached or failed on the formula).
    '''
    return check_formula(latex)


# Benchmark

def score(extraction, truth, lookup=True):
    '''How well the document *extraction* matches the document *truth* of the same catalog (:func:`MaRDMO.benchmark.score`).

    With *lookup*, the MaRDI Portal is asked (read only) for the portal items
    of the Wikidata items of both documents (their twins) and for the names
    of portal items entered only by their ID, so that a Wikidata item and
    its portal item, or two portal items of the same title (a preprint and
    its article), are matched.  What was looked up is in the result's
    ``lookup``: ``{'twins', 'names', 'failed'}``.

    Raises:
        ValueError: The documents are of different or unknown catalogs.
    '''
    if extraction.get('catalog') != truth.get('catalog'):
        raise ValueError(f'the extraction is of {extraction.get("catalog")!r}, the truth of {truth.get("catalog")!r}')
    twins, names, failed = _known((extraction, truth)) if lookup else ({}, {}, False)
    result = score_documents(extraction, truth, _catalog(truth.get('catalog')), twins=twins, names=names)
    result['lookup'] = {'twins': twins, 'names': names, 'failed': failed}
    return result


def _ids(value):
    '''Every string of *value* (a document's items) that is the ID of a portal or Wikidata item.'''
    if isinstance(value, str):
        return {value} if is_portal_item(value) else set()
    if isinstance(value, dict):
        return set().union(*(_ids(single) for single in value.values())) if value else set()
    if isinstance(value, list):
        return set().union(*(_ids(single) for single in value)) if value else set()
    return set()


def _known(documents):
    '''``(twins, names, failed)`` of the items of *documents* (:func:`score`); *failed* if a lookup failed.'''
    wikidata = sorted(identifier for identifier in _ids([document.get('items', []) for document in documents])
                      if identifier.startswith('wikidata:'))
    found = find_portal_items(wikidata_qids=wikidata) if wikidata else None
    twins = {f'wikidata:{qid}': f'mardi:{twin}' for qid, twin in (found.by_wikidata if found else {}).items() if twin}
    bare = sorted({twins.get(item.get('id'), item.get('id')) for document in documents
                   for item in document.get('items', [])
                   if not (item.get('answers') or {}).get(NAME)
                   and twins.get(item.get('id'), item.get('id') or '').startswith('mardi:')})
    labels = portal_labels([identifier.split(':', 1)[1] for identifier in bare]) if bare else {}
    names = {f'mardi:{qid}': label for qid, (label, _) in (labels or {}).items() if label}
    return twins, names, bool(found and found.wikidata_failed) or labels is None
