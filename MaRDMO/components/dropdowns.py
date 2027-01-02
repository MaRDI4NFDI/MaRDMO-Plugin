'''The options of MaRDMO's dropdowns: the knowledge-graph search of the interview (#198).

A dropdown offers the items of the MaRDI Portal, Wikidata and the project
that fit its classes:

- :func:`query_sources_with_user_additions` — the options for a search: the
  portal's and Wikidata's hits (:func:`query_sources`), the project's own
  items (:func:`query_user_entries`) and "new item";
- :func:`item_by_id` — an item typed by its ID (``mardi:Q…``, ``wikidata:Q…``);
- :func:`publication_options` — publications by their DOI (#158);
- :func:`option_help` — the layout of an option (badge, label, description).

The requests to the portal and Wikidata: :mod:`MaRDMO.sources`.
'''
import hashlib
import html
import json
import logging
import re
from itertools import zip_longest
from multiprocessing.pool import ThreadPool

import requests
from django.core.cache import cache
from django.utils.translation import gettext_lazy
from rdmo.domain.models import Attribute

from ..core.constants import BASE_URI
from ..core.properties import get_mathmoddb
from ..core.config import get_properties, get_url
from ..sources.portal import portal_doi_forms, query_api_per_class, query_api_per_profile
from ..sources.wikibase import (
    WIKIDATA_HITS,
    entities_of,
    entity_classes,
    get_entities,
    query_api,
    search_by_statement,
)
from ..sources.citations import zbmath_de_number
from ..sources.wikidata import WIKIDATA_ARXIV, WIKIDATA_DOI, WIKIDATA_ZBL, WIKIDATA_ZENODO, wikidata_matches
from ..sources.http import (
    SEARCH_RETRY_WAIT,
    SEARCH_TIMEOUT,
    search_deadline,
)
from ..core.values import extract_parts
from ..core.ids import (
    NEW_ITEM,
    NOT_FOUND,
    arxiv_doi,
    identifier_text,
    is_item_id,
    is_user_id,
    item_text,
    new_publication_id,
    publication_identifier,
    without_tag,
    zbmath_kind,
    zenodo_record,
)
from .validators import identifier_problem
from .publication.classes import publication_entrytypes
from .publication.types import not_publication

logger = logging.getLogger(__name__)

# Search results of the MaRDI Portal and Wikidata are reused for this long
SEARCH_CACHE_TIMEOUT = 5 * 60
WIKIDATA_FILTERED_HITS = 50


def _cached_search(source, search, item_class, func, failed=None):
    '''Return ``func(search)`` for *source*, reusing results from the last five minutes.

    Repeated searches — while typing, or for the same entity type on another
    page — then do not query the portal again.  The results do not depend on
    the project, so they cannot become outdated by the user's own answers.
    *func* must raise on request errors; a failed search returns no options
    and is not cached, so the next search tries again.  It adds *source* to
    the list *failed*, for the notice of the dropdown (:func:`with_notice`).
    '''
    classes = [item_class] if isinstance(item_class, str) else list(item_class or [])
    key = 'mardmo_search_' + hashlib.sha1(
        json.dumps([source, search, classes]).encode('utf-8')
    ).hexdigest()
    results = cache.get(key)
    if results is None:
        try:
            results = func(search)
        except (requests.exceptions.RequestException, ValueError) as error:
            logger.warning('Search of %s for %r failed: %s', source, search, error)
            if failed is not None:
                failed.append(source)
            return []
        cache.set(key, results, SEARCH_CACHE_TIMEOUT)
    return results


# The notice of a dropdown whose search of a source failed (#223), by the sources that failed
_NOTICES = {
    ('mardi',): gettext_lazy('The MaRDI Portal did not answer in time, so items may be missing here. '
                             'Try again in a moment.'),
    ('wikidata',): gettext_lazy('Wikidata did not answer in time, so items may be missing here. Try again in a moment.'),
    ('mardi', 'wikidata'): gettext_lazy('The MaRDI Portal and Wikidata did not answer in time, so items may be '
                                        'missing here. Try again in a moment.'),
}


def _notice(text):
    '''*text* as a notice in the help of an option.'''
    return f'<br><span class="mardmo-notice" style="color:#8a5300;font-size:90%">{html.escape(str(text))}</span>'


def with_notice(options, failed):
    '''*options* with a notice in the help of the first one if the search of a source in *failed* failed (#223).

    A source that does not answer finds nothing, so the dropdown may lack an
    item it has, and offer it as new.  The options stay as they are (the
    user may still create a new item, as on the portal itself); the notice
    tells why one may be missing.  It is in the help, which RDMO shows in
    the open dropdown only, never stored.  The searches of the portal by
    class and by profile are one source.  Without options there is no place
    for it.
    '''
    sources = tuple(source for source in ('mardi', 'wikidata')
                    if source in {name.split('-', 1)[0] for name in failed or []})
    if not sources or not options:
        return options
    first = options[0]
    return [{**first, 'help': (first.get('help') or '') + _notice(_NOTICES[sources])}] + options[1:]


def _items_with_statement(source, statement):
    '''Options ``{id, text}`` of the items of *source* (``mardi``, ``wikidata``) with *statement* (``P27=10.…``).

    A search for the statement (``haswbstatement``, which ignores the case of
    a DOI), then the items' English labels and descriptions.  Raises on
    request errors (:func:`_cached_search` does not keep a failed search).
    '''
    api_url = get_url(source, 'api')
    qids = search_by_statement(api_url, statement, 120 if source == 'mardi' else 0, waits=(SEARCH_RETRY_WAIT,),
                               deadline=search_deadline(), timeout=SEARCH_TIMEOUT)
    if not qids:
        return []
    entities = get_entities(api_url, qids, 'labels|descriptions', languages='en', waits=(SEARCH_RETRY_WAIT,),
                            deadline=search_deadline(), timeout=SEARCH_TIMEOUT)
    return [{'id': f'{source}:{qid}',
             'text': item_text(entities.get(qid, {}).get('labels', {}).get('en', {}).get('value', qid),
                               entities.get(qid, {}).get('descriptions', {}).get('en', {}).get(
                                   'value', 'No Description Provided!'), f'{source}:{qid}')}
            for qid in qids]


def publication_statements(scheme, identifier):
    '''The statements of the publications with *identifier* (*scheme* ``doi``, ``arxiv``, ``zbmath``, #219).

    ``{source: statement or None}`` for the MaRDI Portal and Wikidata, as
    ``haswbstatement`` takes them (alternatives with ``|``): a DOI in both
    forms the portal may have it in; an arXiv paper by its arXiv ID or its
    DOI; a Zbl number on both, a DE number on the portal only.  A Zenodo DOI
    also by its record ID ("Zenodo ID", #225): the Zenodo importer gives an
    item the concept DOI and the record IDs of its versions, so a version's
    DOI finds it this way.
    '''
    properties = get_properties()
    if scheme == 'arxiv':
        return {'mardi': f"{properties['arXiv ID']}={identifier}|{properties['DOI']}={arxiv_doi(identifier).upper()}",
                'wikidata': f'{WIKIDATA_ARXIV}={identifier}'}
    if scheme == 'zbmath' and zbmath_kind(identifier) == 'zbl':
        return {'mardi': f"{properties['zbMATH Open document ID']}={identifier}",
                'wikidata': f'{WIKIDATA_ZBL}={identifier}'}
    if scheme == 'zbmath':
        return {'mardi': f"{properties['zbMATH DE Number']}={identifier}", 'wikidata': None}
    mardi = [f"{properties['DOI']}={form}" for form in portal_doi_forms(identifier)]
    wikidata = [f'{WIKIDATA_DOI}={identifier.upper()}']
    record = zenodo_record(identifier)
    if record:
        mardi.append(f"{properties['Zenodo ID']}={record}")
        wikidata.append(f'{WIKIDATA_ZENODO}={record}')
    return {'mardi': '|'.join(mardi), 'wikidata': '|'.join(wikidata)}


def find_publications(scheme, identifier, failed=None, portal_only=False):
    '''The publications with *identifier*: ``(on the MaRDI Portal, on Wikidata)``, each a list of options.

    Both are searched at once (:func:`publication_statements`); results are
    reused for five minutes (:func:`_cached_search`).  A source that does not
    answer finds nothing, and is added to the list *failed*.  A Zbl number the portal does not have is searched
    again by the document's DE number (zbMATH gives newer documents their Zbl
    number after the portal has them).  Several portal items come lowest QID
    first, the one the duplicate check before the export takes.  With
    *portal_only*, Wikidata is not asked.
    '''
    statements = publication_statements(scheme, identifier)
    sources = [source for source in (('mardi',) if portal_only else ('mardi', 'wikidata')) if statements[source]]
    text = identifier_text(scheme, identifier)
    with ThreadPool(processes=len(sources)) as pool:
        found = dict(zip(sources, pool.map(
            lambda source: _cached_search(source, text, scheme,
                                          lambda _: _items_with_statement(source, statements[source]), failed),
            sources), strict=True))
    mardi = found.get('mardi', [])
    if not mardi and scheme == 'zbmath' and zbmath_kind(identifier) == 'zbl' and 'mardi' not in (failed or []):
        mardi = _cached_search('mardi', f'{text} (DE number)', scheme, lambda _: _items_by_de_number(identifier),
                               failed)
    return sorted(mardi, key=lambda option: int(option['id'].rsplit(':Q', 1)[-1])), found.get('wikidata', [])


def _items_by_de_number(zbl):
    '''The portal's options for the zbMATH document with the Zbl number *zbl*, found by its DE number.'''
    de_number = zbmath_de_number(zbl)
    if de_number is None:
        return []
    return _items_with_statement('mardi', publication_statements('zbmath', de_number)['mardi'])


def publication_options(search, failed=None, for_template=False):
    '''The options of the publication dropdown for *search*, the identifier with its prefix (#158, #219).

    Only an identifier is searched for (``doi:10.1000/x``, ``arxiv:2301.01234``,
    ``zbmath:1406.35106``), no title.  A publication on the MaRDI Portal is
    offered as the portal item only (the Wikidata item would be a
    duplicate), one only on Wikidata as the Wikidata item; one found nowhere
    as a new publication: the option is the identifier itself (ID
    ``new:<scheme>:…``, tagged "new").  An identifier that is not valid is
    offered too, without asking anyone: saving it is refused with the reason
    (the pre-save validator), which the user would not learn from an empty
    dropdown.  If the portal or Wikidata did not answer, the first option
    says so (:func:`with_notice`, #223); with *failed*, a list, the sources
    whose search failed are added to it instead.

    With *for_template* the options are for a template of one's own
    (:mod:`MaRDMO.components.embed`): only the portal is searched and the
    classes are not checked (neither Wikidata nor SPARQL is asked), and an
    identifier that is not valid says why in the dropdown, since nothing
    refuses it there.  The text of every option is the identifier: it is
    stored, and says by which of its identifiers a portal item was found (a
    preprint may have the DOI of its journal article, too).
    '''
    identifier = publication_identifier(search)
    if not identifier or not identifier[1]:
        return []
    scheme, value = identifier
    text = identifier_text(scheme, value)
    new_id = new_publication_id(scheme, value)
    new = [{'id': new_id, 'text': text, 'help': option_help(new_id, text, typed=True)}]
    problem = identifier_problem(scheme, value)
    if problem:
        return [{**new[0], 'help': new[0]['help'] + _notice(problem)}] if for_template else new
    notice = failed is None
    failed = [] if failed is None else failed
    mardi, wikidata = find_publications(scheme, value, failed, portal_only=for_template)
    found, other = (mardi, None) if for_template else only_publications(mardi or wikidata)
    if found and for_template:
        options = [{'id': option['id'], 'text': text, 'help': option_help(option['id'], option['text'])}
                   for option in found]
    elif found:
        options = [{**option, 'help': option_help(option['id'], option['text'])} for option in found]
    elif other:
        # Only what is not a publication has it (#224): offered as new, with what it is
        options = [{**new[0], 'help': new[0]['help'] + _not_publication_notice(*other)}]
    else:
        options = new
    return with_notice(options, failed) if notice else options


# The notice of a publication dropdown whose identifier only an item that is not a publication has (#224)
_NOT_PUBLICATION_NOTICES = {
    'MaRDI Portal': gettext_lazy('The MaRDI Portal has this as "{kind}", not as a publication: document software '
                                 'and data sets on their own pages.'),
    'Wikidata': gettext_lazy('Wikidata has this as "{kind}", not as a publication: document software and data sets '
                             'on their own pages.'),
}


def _not_publication_notice(kind, source):
    '''The notice that the item with the identifier is *kind* in *source* (as :func:`with_notice`).'''
    text = str(_NOT_PUBLICATION_NOTICES.get(source, _NOT_PUBLICATION_NOTICES['MaRDI Portal'])).format(kind=kind)
    return _notice(text)


def only_publications(options):
    '''``(the options that are publications, (kind, source) of the first that is not one, or None)`` (#224).

    The classes of the portal and Wikidata items (:func:`~MaRDMO.components.publication.classes.publication_entrytypes`),
    within a search's deadline; an item whose class cannot be told now is
    kept, as the other dropdowns keep their hits if the class check fails.
    '''
    if not options:
        return [], None
    entrytypes = publication_entrytypes([option['id'] for option in options], deadline=search_deadline())
    kept, other = [], None
    for option in options:
        what = not_publication(entrytypes.get(option['id']))
        if what:
            other = other or what
        else:
            kept.append(option)
    return kept, other


def _label_description(option):
    '''Return ``(label, description)`` of an option, to offer a Wikidata hit only once.

    The label is compared case-insensitively, the description exactly.
    Options without a description give ``None``: a matching label alone
    does not make two items the same.
    '''
    label, description, _ = extract_parts(option['text'])
    if not description or description == 'No Description Provided!':
        return None
    return label.strip().lower(), description.strip()


def wikidata_hits(hits, roots, noise=None):
    '''The Wikidata search *hits* that are at or below *roots*, in their order (#170).

    With *noise* instead of *roots*, those that are not an instance of one of
    its classes.  Without either, or if the check of their classes fails,
    the first :data:`WIKIDATA_HITS` hits, unfiltered, as before the check.
    '''
    if roots is None and noise is None:
        return hits[:WIKIDATA_HITS]
    matches = wikidata_matches([hit['id'] for hit in hits if 'id' in hit], roots=roots,
                               noise=None if roots is not None else noise)
    if matches is None:
        return hits[:WIKIDATA_HITS]
    return [hit for hit in hits if matches.get(hit.get('id'))]


def query_sources(search, item_class=None, sources=None, not_found=True, roots=None, noise=None, profiles=None,
                  exclude=None, failed=None):
    '''Query one or more knowledge-graph sources for items matching *search*.

    Queries the requested sources in parallel (results are cached for five
    minutes, see :func:`_cached_search`), merges the results, and sorts them by
    relevance to *search* using :func:`rank_by_search_term`.
    A Wikidata result with the same label and description as a MaRDI result
    is left out: it is the same item, and the export would ask the user to
    select the MaRDI one.

    Args:
        search:     Free-text search string.
        item_class: QID string or list of QID strings used for class-filtered
                    search on MaRDI (e.g. ``"Q42"`` or ``["Q42", "Q43"]``);
                    the classes without a MaRDI profile, where *profiles* is given.
        sources:    List of source keys to query; defaults to
                    ``["mardi", "wikidata"]``.
        not_found:  If ``True`` (default), prepends the option ``{"id": "not found",
                    "text": "new item"}`` to the option list.
        roots:      Wikidata classes the Wikidata hits must be at or below
                    (:func:`wikidata_hits`); ``None``: Wikidata is searched by
                    label only, as before.
        noise:      Instead of *roots* (where no class fits): Wikidata classes
                    the Wikidata hits must not be instances of.
        profiles:   QIDs of MaRDI profiles whose items are searched on the
                    portal (:func:`query_api_per_profile`), in parallel with
                    the class search of *item_class* if there is one.
        exclude:    QIDs of classes whose items the profile search leaves out.
        failed:     A list the sources whose search failed are added to; the
                    caller then adds the notice (:func:`with_notice`).  Without
                    it, the options get the notice here.

    Returns:
        List of ``{"id": …, "text": "Label (Description)", "help": source tag}``
        option dicts, sorted by relevance; "new item" has no help (but the
        notice, if it is the first option and a search failed).
    '''
    notice = failed is None
    failed = [] if failed is None else failed
    if sources is None:
        sources = ['mardi', 'wikidata']

    source_functions = {}
    if 'mardi' in sources:
        if item_class or not profiles:
            source_functions['mardi'] = lambda s: _cached_search(
                'mardi', s, item_class, lambda t: query_api_per_class(t, item_class, raise_errors=True), failed)
        if profiles:
            # The items with a profile (most have no class), in parallel (#170);
            # the cached results depend on the classes left out, too
            scope = list(profiles) + [f'not:{qid}' for qid in exclude or []]
            source_functions['mardi-profiles'] = lambda s: _cached_search(
                'mardi-profiles', s, scope, lambda t: query_api_per_profile(t, profiles, exclude, raise_errors=True),
                failed)
    if 'wikidata' in sources:
        # One search for all dropdowns (its first hits are those of a shorter
        # one); each filters them by its classes, in parallel with the portal
        source_functions['wikidata'] = lambda s: wikidata_hits(_cached_search(
            'wikidata', s, None, lambda t: query_api(get_url('wikidata', 'api'), t, raise_errors=True,
                                                     waits=(SEARCH_RETRY_WAIT,), deadline=search_deadline(),
                                                     limit=WIKIDATA_FILTERED_HITS), failed), roots, noise)

    # Runs on every autocomplete search; close the pool so threads do not pile up
    with ThreadPool(processes=len(source_functions)) as pool:
        results = pool.map(lambda func: func(search), source_functions.values())
    results_dict = dict(zip(source_functions.keys(), results, strict=True))
    if 'mardi-profiles' in results_dict:
        # Taken in turns, so that hits of both searches that match equally well alternate
        merged = {}
        for pair in zip_longest(results_dict.get('mardi', []), results_dict.pop('mardi-profiles')):
            merged.update({option['id']: option for option in pair if option and option['id'] not in merged})
        results_dict['mardi'] = list(merged.values())

    options = []
    for source in sources:
        if source not in results_dict:
            continue
        raw = results_dict[source]
        if source == 'wikidata':
            # query_api returns raw Wikibase search dicts; format them here
            display_key = 'display'
            raw = [
                {
                    'id':   f"wikidata:{r['id']}",
                    'text': item_text(r[display_key].get('label', {}).get('value', 'No Label Provided!'),
                                      r[display_key].get('description', {}).get('value', 'No Description Provided!'),
                                      f"wikidata:{r['id']}"),
                }
                for r in raw
                if display_key in r
            ]
        # The 25 that match the text best, of all hits (up to 50): the order of the search
        # itself buries an exact label behind 25 others (search spike of 2026-12-14); the sort
        # is stable, so the search's order still decides among equally good matches
        options += sorted(raw, key=lambda opt: rank_by_search_term(opt, search))[:25]

    # A Wikidata item with the label and description of a MaRDI item is that
    # item; offer only the MaRDI one, the export would ask to select it anyway
    mardi_items = {_label_description(opt) for opt in options if opt['id'].startswith('mardi:')}
    mardi_items.discard(None)
    options = [opt for opt in options
               if not (opt['id'].startswith('wikidata:') and _label_description(opt) in mardi_items)]

    options.sort(key=lambda opt: rank_by_search_term(opt, search))
    # The source is shown grey in the open dropdown, not stored (#103)
    options = [{**option, 'help': option_help(option['id'], option['text'])} for option in options]

    if not_found:
        options = [{'id': NOT_FOUND, 'text': NEW_ITEM}] + options

    return with_notice(options, failed) if notice else options


def query_sources_with_user_additions(search, project, setup, failed=None):
    '''Fetch KG options, prepend matching user-defined entries, and optionally allow creation.

    Combines external source results (via :func:`query_sources`) with entries
    the user has already added to the questionnaire.  These are read from the
    database on every call, so entries saved a moment ago are offered too.
    Optionally inserts a creation option for new entries.

    Args:
        search:  Free-text search string entered by the user.
        project: RDMO project instance used to look up existing user entries.
        setup:   Configuration dict with keys:

                 * ``sources``          – list of source keys (default
                   ``["mardi", "wikidata"]`` when ``None``)
                 * ``item_class``       – QID or list of QIDs for class filtering
                 * ``query_attributes`` – list of attribute URI fragments to
                   query for user-defined entries
                 * ``creation``         – bool; if ``True``, prepend an option
                   that lets users create a new entry with the search text
                 * ``answer_class``     – MathModDB class key (``Quantity`` or
                   ``QuantityKind``) the user's own quantities must have;
                   quantities without a class yet are offered too
                 * ``roots``            – Wikidata classes the Wikidata hits
                   must be at or below (``None``: not filtered)
                 * ``noise``            – instead of roots: Wikidata classes
                   the Wikidata hits must not be instances of
                 * ``profiles``, ``exclude`` – MaRDI profiles whose items the
                   portal search finds too, classes whose items it leaves out

        failed:  A list the sources whose search failed are added to; the
                 caller then adds the notice.  Without it, the options get
                 the notice here.

    Returns:
        List of ``{"id": …, "text": …}`` option dicts; if the search of a
        source failed, the first one says so (:func:`with_notice`, #223).
    '''
    if setup['sources'] is None:
        setup['sources'] = ['mardi', 'wikidata']

    # Query external sources
    notice = failed is None
    failed = [] if failed is None else failed
    try:
        options = query_sources(
            search=search,
            item_class=setup['item_class'],
            sources=setup['sources'],
            not_found=False,
            roots=setup.get('roots'),
            noise=setup.get('noise'),
            profiles=setup.get('profiles'),
            exclude=setup.get('exclude'),
            failed=failed,
        )
    except requests.exceptions.RequestException as e:
        # A source that does not answer: expected now and then, no traceback
        logger.error("Query sources failed: %s", e)
        options = []
        failed += setup['sources']
    except (KeyError, ValueError, TypeError):
        # An answer MaRDMO does not understand, or a mistake of its own: with the traceback
        logger.exception("Query sources failed")
        options = []
        failed += setup['sources']

    # Without a project (the service API) there are no items of its own
    if setup.get('query_attributes') and project is not None:
        try:
            options_user = query_user_entries(project, setup)
        except Exception:
            logger.exception("User entries query failed")
            options_user = []

        # Filter and merge options
        # Matched without the source tag: "proj" does not find every item of the project (#226)
        options = [option for option in options_user if search.lower() in without_tag(option['text']).lower()] + options

    # Add creation option if needed
    if setup['creation']:
        if not any(option['id'] == NOT_FOUND and option['text'] == search for option in options):
            options.insert(0, {'id': NOT_FOUND, 'text': search, 'help': option_help(NOT_FOUND, search, typed=True)})

    return with_notice(options, failed) if notice else options


def query_user_entries(project, setup):
    '''Return the options of the items the user has already added to the questionnaire.

    Reads the ID, Name, and Description values of all attributes listed in
    ``setup["query_attributes"]`` with two database queries, aligns them by
    ``set_index``/``set_prefix``, and returns only entries whose source is not
    in ``setup["sources"]`` (i.e. not already covered by KG results).  With
    ``setup["answer_class"]``, quantities of the other class are left out.

    Args:
        project: RDMO project instance.
        setup:   Configuration dict (see :func:`query_sources_with_user_additions`).

    Returns:
        List of ``{"id": …, "text": "Label (Description)", "help": source tag}``
        options (:func:`option_help`).
    '''
    uris = {
        f'{BASE_URI}domain/{query_attribute}/{question}': (query_attribute, question)
        for query_attribute in setup['query_attributes']
        for question in ('id', 'name', 'description')
    }
    wanted_class = None
    if setup.get('answer_class'):
        uris[f'{BASE_URI}domain/quantity/is-quantity-or-quantity-kind'] = ('quantity', 'class')
        wanted_class = get_mathmoddb().get(key=setup['answer_class'])['url']
    attributes = {
        attribute.id: uris[attribute.uri]
        for attribute in Attribute.objects.filter(uri__in=uris)
    }

    # Align id/name/description per entity type and entity index
    entries = {}
    for value in project.values.filter(snapshot=None, attribute_id__in=attributes).select_related('option'):
        query_attribute, question = attributes[value.attribute_id]
        idx = value.set_index if question in ('id', 'class') else int(value.set_prefix)
        entries.setdefault((setup['query_attributes'].index(query_attribute), idx), {})[question] = value

    options = []
    for _, entry in sorted(entries.items()):
        if 'id' not in entry or not entry['id'].text:
            continue
        # Quantity of the other class; without a class yet it is offered
        if entry.get('class') and entry['class'].option and entry['class'].option.uri != wanted_class:
            continue
        if not is_item_id(entry['id'].external_id):
            # No real ID (made before MaRDMO 0.8.0): reported by the checks
            continue
        # Offered with the ID, name and description of its page (as preview
        # and export show it); a portal page not filled yet by its ID's text
        name, description = entry.get('name'), entry.get('description')
        name, description = (name.text if name else ''), (description.text if description else '')
        if not name and not is_user_id(entry['id'].external_id):
            name, description, _ = extract_parts(entry['id'].text)
        label = name or "No Label Provided!"
        description = description or "No Description Provided!"
        item_id = entry['id'].external_id
        # Only the sources the dropdown does not search
        if item_id.split(':', 1)[0] not in setup['sources']:
            text = item_text(label, description, item_id)
            options.append({'id': item_id, 'text': text, 'help': option_help(item_id, text)})
    return options


# A search text that names an item, ``mardi:Q123`` or ``wikidata:Q42``; the
# prefix in any case, spaces around the colon allowed (#170)
TYPED_ITEM_ID = re.compile(r'\s*(mardi|wikidata)\s*:\s*(q[1-9][0-9]*)\s*', re.IGNORECASE)


def typed_item_id(search):
    '''``(source, QID)`` if *search* names an item (:data:`TYPED_ITEM_ID`), else ``None``.'''
    match = TYPED_ITEM_ID.fullmatch(search or '')
    return (match[1].lower(), match[2].upper()) if match else None


def item_by_id(source, qid, classes=None, profiles=None, exclude=None, roots=None, noise=None):
    '''The option of the item *qid* of *source* named in a dropdown, if it fits it; ``[]`` otherwise (#170).

    The item fits as a search hit would: on the portal if it is of one of
    *classes* or has one of *profiles* and is not of a class of *exclude*; on
    Wikidata if it is at or below *roots* or not of a class of *noise*
    (:mod:`~MaRDMO.sources.wikidata`; if the check fails, as unfiltered hits do).
    A merged item is offered as the item it was merged into; an item that
    does not exist is not offered.

    Args:
        source:   ``'mardi'`` or ``'wikidata'``.
        qid:      The item's QID.
        classes:  QIDs of the dropdown's portal classes (all of them).
        profiles: QIDs of the MaRDI profiles of its classes.
        exclude:  QIDs of classes whose items it leaves out.
        roots:    Wikidata classes its Wikidata hits must be at or below.
        noise:    Instead of *roots*: Wikidata classes they must not be instances of.

    Returns:
        ``[option]`` or ``[]``.
    '''
    try:
        entities = entities_of(source, [qid], 'labels|descriptions|claims' if source == 'mardi'
                             else 'labels|descriptions', deadline=search_deadline())
    except (requests.exceptions.RequestException, ValueError) as e:
        logger.error("Lookup of %s:%s failed: %s", source, qid, e)
        return []
    entity = entities.get(qid) or next(iter(entities.values()), {})
    if not entity or 'missing' in entity:
        return []
    # wbgetentities answers a merged item with the one it was merged into
    target = entity.get('id', qid)

    if source == 'mardi':
        properties = get_properties()
        found = entity_classes(entity, properties['instance of'])
        if not (found & set(classes or []) or entity_classes(entity, properties['MaRDI profile type']) & set(profiles or [])):
            return []
        if found & set(exclude or []):
            return []
    elif roots is not None or noise is not None:
        matches = wikidata_matches([target], roots=roots, noise=None if roots is not None else noise)
        if matches is not None and not matches.get(target):
            return []

    label = entity.get('labels', {}).get('en', {}).get('value', target)
    description = entity.get('descriptions', {}).get('en', {}).get('value', 'No Description Provided!')
    item_id = f'{source}:{target}'
    text = item_text(label, description, item_id)
    return [{'id': item_id, 'text': text, 'help': option_help(item_id, text)}]


def rank_by_search_term(option, term):
    '''Return a numeric sort key indicating how well *option* matches *term*.

    Lower values sort first (better match):

    * 0 – label is exact match
    * 1 – label starts with term
    * 2 – label contains term
    * 3 – description contains term
    * 4 – no match

    Args:
        option: Option dict with a ``text`` field in
                ``"Label (Description)"`` format.
        term:   Search string entered by the user.

    Returns:
        Integer rank value 0–4.
    '''
    label, desc, _ = extract_parts(option['text'])
    label_lower = label.lower()
    term_lower  = term.lower()
    if label_lower == term_lower:
        return 0
    if label_lower.startswith(term_lower):
        return 1
    if term_lower in label_lower:
        return 2
    if term_lower in desc.lower():
        return 3
    return 4


# The source of an option (#142): the word of its badge, by the prefix of its ID, with
# the badge's background and text colours (light, with the word: colour alone is not
# accessible)
_SOURCE_TAGS = {'mardi': 'mardi', 'wikidata': 'wikidata', 'user': 'project', 'new': 'new', NOT_FOUND: 'new'}
BADGES = {'mardi': ('#dbe9ff', '#1a3d7c'), 'wikidata': ('#dcf3e3', '#1e5e33'),
           'project': ('#fff1cc', '#7a5a00'), 'new': ('#ece3fb', '#4b2c83')}
# Hides the plain text of a laid-out option (RDMO 3 shows the text, then the help below it, small
# and grey: the layout is shown as text instead); a browser without :has() shows both, the text
# stays readable
_OPTION = '.project-questionnaire-select-option:has(.mardmo-option)'
_HIDE_TEXT = (f'<style>{_OPTION} > span:first-child {{display: none}}'
              f'{_OPTION} > .help-text {{font-size: inherit; color: inherit; margin-bottom: 0}}</style>')


def option_help(identifier, text, typed=False):
    '''Return the help of a dropdown option for the item *identifier* with the text *text*: its layout (#142).

    A badge with the source (``mardi``, ``wikidata``, ``project`` for an
    item of the user's own in the project, ``new`` for a new item: typed in
    a relation, ``not found``, or a new publication, ``new:doi:…``), the
    label in bold and the description in grey italics on a second line.
    RDMO renders the help of an option as HTML in the open dropdown only,
    after its text; a CSS rule hides the text there.  The text stays
    ``"Label (Description)"``: it is what RDMO stores and shows in the
    filled field, and what screen readers announce.  ``''`` for an option
    without source (e.g. "new item").

    With *typed*, *text* is what the user typed (a new item, a new
    publication's identifier): all of it is label, ``"a (b)"`` too; only a
    stored text is ``"Label (Description)"``.
    '''
    tag = _SOURCE_TAGS.get((identifier or '').split(':', 1)[0])
    if not tag or (identifier == NOT_FOUND and text == NEW_ITEM):
        return ''
    background, colour = BADGES[tag]
    label, description, _ = (text or '', '', '') if typed else extract_parts(text or '')
    layout = (f'<span class="mardmo-option"><span style="display:inline-block;background:{background};'
              f'color:{colour};border-radius:3px;padding:0 5px;margin-right:6px;font-size:80%;'
              f'vertical-align:1px">{tag}</span><span style="font-weight:600">{html.escape(label)}</span>')
    if description and description != 'No Description Provided!':
        layout += (f'<br><span style="color:#6c757d;font-style:italic;font-size:90%;margin-left:2px">'
                   f'{html.escape(description)}</span>')
    return f'{_HIDE_TEXT}{layout}</span>'
