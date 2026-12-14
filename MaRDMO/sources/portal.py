'''The MaRDI Portal: its items, their markers and twins, its search, its publications (#198).

- :func:`find_portal_items`, :func:`portal_markers`, :func:`portal_labels` —
  duplicates, Wikidata twins and markers of items on the portal (#141; the
  state of known items from the API, #278);
- :func:`query_api_per_class`, :func:`query_api_per_profile` — the portal's
  search for the items of classes or MaRDI profiles (#170);
- :func:`find_publications_by_identifiers`, :func:`find_publications_by_doi`,
  :func:`portal_identifiers` — publications on the portal by their DOI,
  arXiv ID or zbMATH number (#158, #219).
'''
import hashlib
import json
import logging
import re
from dataclasses import dataclass, field

import requests
from django.core.cache import cache

from ..core.config import get_profile_namespace, get_properties, get_url
from ..core.ids import clean_arxiv_id, item_text
from .http import SEARCH_RETRY_WAIT, SEARCH_TIMEOUT, request_with_retry, search_deadline
from .sparql import query_sparql
from .wikibase import (
    USER_AGENT,
    TWIN_TIMEOUT,
    claim_values,
    entities_of,
    entity_classes,
    get_entities,
    search_by_statement,
)

logger = logging.getLogger(__name__)


# Results of find_portal_items are reused for this long: the preview looks
# them up, the export takes them from there (#141)
PORTAL_LOOKUP_TIMEOUT = 15 * 60


# Pairs and IDs per SPARQL query of find_portal_items
PORTAL_LOOKUP_CHUNK = 50
# The site of the MaRDI Portal's pages in the sitelinks of its items
PORTAL_SITE = 'mardi'
# The page of an item of its own: "Item:Q42"
_ITEM_PAGE_RE = re.compile(r'[^:]+:(Q[0-9]+)')


@dataclass
class PortalItems:
    '''What :func:`find_portal_items` found on the MaRDI Portal.

    ``by_label``: ``{(label, description): QID or None}``; ``by_wikidata``:
    ``{Wikidata QID: QID or None}``; ``markers``: ``{QID: {'class': set,
    'community': set, 'profile': set}}``.  A lookup that could not be
    completed leaves its keys out and sets its flag (``label_failed`` ...).
    '''
    by_label: dict = field(default_factory=dict)
    by_wikidata: dict = field(default_factory=dict)
    markers: dict = field(default_factory=dict)
    label_failed: bool = False
    wikidata_failed: bool = False
    markers_failed: bool = False
    # Publications by their identifiers (#158, #219, duplicates.look_up):
    # {(property name, value in upper case): (QID, label, description)}
    by_identifier: dict = field(default_factory=dict)
    doi_failed: bool = False


def _sparql_literal(text):
    '''*text* as an English SPARQL string literal.'''
    return json.dumps(text, ensure_ascii=False) + '@en'


def _cached_lookup(kind, keys, fetch, chunk_size=PORTAL_LOOKUP_CHUNK):
    '''Look up *keys* (see :func:`find_portal_items`), reusing results of the last minutes.

    *fetch* looks up a chunk of keys and returns ``{key: [QID, …]}``, or
    ``None`` if the portal did not answer.  Returns ``({key: QID or None}, failed)``.
    '''
    cache_key = lambda key: f'mardmo_portal_{kind}_' + hashlib.sha1(json.dumps(key).encode('utf-8')).hexdigest()
    found, missing = {}, []
    for key in keys:
        cached = cache.get(cache_key(key))
        if cached is None:
            missing.append(key)
        else:
            found[key] = cached or None
    failed = False
    for start in range(0, len(missing), chunk_size):
        chunk = missing[start:start + chunk_size]
        matches = fetch(chunk)
        if matches is None:
            failed = True
            continue
        for key in chunk:
            # Several portal items: the lowest QID, the same each time
            qids = sorted(matches.get(key, ()), key=lambda qid: int(qid[1:]))
            found[key] = qids[0] if qids else None
            cache.set(cache_key(key), found[key] or '', PORTAL_LOOKUP_TIMEOUT)
    return found, failed


def find_portal_items(pairs=(), wikidata_qids=(), marker_qids=(), waits=(), deadline=None):
    '''Look up items on the MaRDI Portal: duplicates, Wikidata twins, and their markers (#141).

    - *pairs* ``(label, description)``: the portal item with exactly this
      English label and description, the rule the portal itself enforces
      (no case variants, no aliases).  Pairs without description are left
      out (new items need one anyway).
    - *wikidata_qids*: the portal item with this Wikidata QID (P12).
    - *marker_qids*: the ``instance of``, ``community`` and ``MaRDI profile
      type`` of these portal items (and of the items found).

    The state of known items comes from the API, which is always current
    (#278): the twins by the portal's search (``haswbstatement``, updated
    within seconds) and their statements, the markers from the items
    (``wbgetentities``).  The SPARQL endpoint may lag behind; only the label
    and description search, which the API cannot do, still uses it.  The
    duplicates and twins are cached for :data:`PORTAL_LOOKUP_TIMEOUT`
    seconds, also when nothing was found.

    Returns:
        :class:`PortalItems`.
    '''
    result = PortalItems()
    pairs = sorted({pair for pair in pairs
                    if pair[0] and pair[1] and pair[1] != 'No Description Provided!'})
    if pairs:
        result.by_label, result.label_failed = _cached_lookup(
            'label', pairs, lambda chunk: _items_by_label(chunk, waits, deadline))
    qids = sorted({qid.split(':', 1)[-1] for qid in wikidata_qids})
    if qids:
        result.by_wikidata, result.wikidata_failed = _cached_lookup(
            'wikidata', qids, lambda chunk: _items_by_wikidata_qid(chunk, waits, deadline), TWINS_PER_SEARCH)

    # Markers of the given items and of the items found
    wanted = _by_qid({qid.split(':', 1)[-1] for qid in marker_qids}
                     | {qid for qid in (*result.by_label.values(), *result.by_wikidata.values()) if qid})
    if wanted:
        markers = portal_markers(wanted, waits, deadline)
        if markers is None:
            result.markers_failed = True
        else:
            result.markers = markers
    return result


# Wikidata QIDs per search of the portal's twins (one search with alternatives)
TWINS_PER_SEARCH = 20


def _items_by_label(chunk, waits, deadline):
    '''``{(label, description): [QID, …]}`` of the portal items with these English labels and descriptions; ``None`` on failure.

    SPARQL: the API has no exact lookup by label and description.  The portal
    refuses to save an exact duplicate itself, so an item the endpoint does
    not know yet stops the upload, it is not created twice.
    '''
    values = ' '.join(f'({_sparql_literal(label)} {_sparql_literal(description)})' for label, description in chunk)
    sparql = (f'SELECT ?item ?label ?description WHERE {{ VALUES (?label ?description) {{ {values} }} '
              f'?item rdfs:label ?label ; schema:description ?description . }}')
    rows = query_sparql(sparql, get_url('mardi', 'sparql'), strict=True, waits=waits, deadline=deadline)
    if rows is None:
        return None
    matches = {}
    for row in rows:
        key = (row['label']['value'], row['description']['value'])
        matches.setdefault(key, []).append(row['item']['value'].rsplit('/', 1)[1])
    return matches


def _items_by_wikidata_qid(chunk, waits, deadline):
    '''``{Wikidata QID: [QID, …]}`` of the portal items with these Wikidata QIDs (P12); ``None`` on failure (#278).

    One search (``haswbstatement`` with alternatives), then the statements of
    the items found: the search finds candidates, the items say which QID
    each one has.
    '''
    prop = get_properties()['Wikidata QID']
    try:
        hits = search_by_statement(get_url('mardi', 'api'), '|'.join(f'{prop}={qid}' for qid in chunk),
                                   PORTAL_NAMESPACE, limit=50, waits=waits, deadline=deadline, timeout=TWIN_TIMEOUT)
        entities = entities_of('mardi', _by_qid(set(hits)), 'claims', waits, deadline) if hits else {}
    except (requests.exceptions.RequestException, ValueError) as error:
        logger.warning('Could not look up the portal twins of Wikidata items: %s', error)
        return None
    wanted = set(chunk)
    matches = {}
    for qid, entity in entities.items():
        for value in claim_values(entity, prop):
            if value in wanted:
                matches.setdefault(value, []).append(entity.get('id', qid))
    return matches


# The namespace of the MaRDI Portal's items
PORTAL_NAMESPACE = 120


def _item_ids(entity, prop):
    '''The QIDs of the item values of the statements *prop* of a ``wbgetentities`` *entity*.'''
    return {claim['mainsnak']['datavalue']['value']['id'] for claim in entity.get('claims', {}).get(prop, [])
            if claim.get('mainsnak', {}).get('snaktype') == 'value'
            and isinstance(claim['mainsnak'].get('datavalue', {}).get('value'), dict)
            and claim['mainsnak']['datavalue']['value'].get('id')}


def portal_markers(qids, waits=(), deadline=None):
    '''``{QID: {'class': set, 'community': set, 'profile': set}}`` of the portal items *qids*; ``None`` on failure.

    The ``instance of``, ``community`` and ``MaRDI profile type`` statements,
    read from the items themselves (``wbgetentities``, #278), not from the
    SPARQL endpoint, which may lag behind.  An item the portal does not have
    (any more) has none.
    '''
    properties = get_properties()
    qids = _by_qid(set(qids))
    try:
        entities = entities_of('mardi', qids, 'claims', waits, deadline)
    except (requests.exceptions.RequestException, ValueError) as error:
        logger.warning('Could not read the markers of portal items: %s', error)
        return None
    markers = {qid: {'class': set(), 'community': set(), 'profile': set()} for qid in qids}
    for key, entity in entities.items():
        # A redirect (merged item) answers with the item it points to
        qid = (entity.get('redirects') or {}).get('from') or key
        if qid not in markers:
            continue
        for kind, name in (('class', 'instance of'), ('community', 'community'), ('profile', 'MaRDI profile type')):
            markers[qid][kind] = _item_ids(entity, properties[name])
    return markers


def portal_labels(qids, waits=(), deadline=None):
    '''``{QID: (label, description)}`` (English) of the portal items *qids*; ``None`` if the lookup failed.

    For the preview of duplicates (#141): a Wikidata item found by its QID
    may have another label or description on the portal.  From the items
    themselves (``wbgetentities``, #278); a label only in "mul" counts as
    English.
    '''
    qids = _by_qid(set(qids))
    try:
        entities = entities_of('mardi', qids, 'labels|descriptions', waits, deadline) if qids else {}
    except (requests.exceptions.RequestException, ValueError) as error:
        logger.warning('Could not read the labels of portal items: %s', error)
        return None
    labels = {}
    for key, entity in entities.items():
        if 'missing' in entity:
            continue
        qid = (entity.get('redirects') or {}).get('from') or key
        labels[qid] = ((entity.get('labels') or {}).get('en', {}).get('value', ''),
                       (entity.get('descriptions') or {}).get('en', {}).get('value', ''))
    return labels


# The MaRDI Portal has some DOIs with "<" and ">" percent-encoded, as imported
# (10.1175/1520-0469(1963)020%3C0130:DNF%3E2.0.CO;2); it is searched for both
# forms.  "#" (the check character of old DOIs, "…3.0.CO;2-#") is encoded in
# links as well
_PORTAL_ENCODED = (('<', '%3C'), ('>', '%3E'), ('#', '%23'))


def portal_doi_forms(doi):
    '''The forms in which the MaRDI Portal may have *doi*: as it is, and percent-encoded if that differs.'''
    encoded = doi
    for character, code in _PORTAL_ENCODED:
        encoded = encoded.replace(character, code)
    return [doi] if encoded == doi else [doi, encoded]


def _portal_doi(stored):
    '''A DOI as the MaRDI Portal has it, in upper case and decoded (:func:`portal_doi_forms`).'''
    stored = stored.upper()
    for character, code in _PORTAL_ENCODED:
        stored = stored.replace(code, character)
    return stored


DOIS_PER_SEARCH = 20


def _by_qid(qids):
    '''*qids* (``Q1``) in the order of their numbers.'''
    return sorted(qids, key=lambda qid: int(qid[1:]))


# The identifiers of a publication on the portal, by the names of their properties (#219)
PUBLICATION_IDENTIFIERS = ('DOI', 'arXiv ID', 'zbMATH DE Number', 'zbMATH Open document ID', 'Zenodo ID')


def publication_identifier_form(name, value):
    '''The identifier *value* of the property *name* as two publications that have it compare: upper case.

    A DOI also decoded (:func:`portal_doi_forms`), an arXiv ID without
    version and prefix (the portal has some with ``v1``, one with ``ARXIV:``).
    '''
    if name == 'DOI':
        return _portal_doi(value)
    if name == 'arXiv ID':
        return clean_arxiv_id(value).upper()
    return value.strip().upper()


def find_publications_by_identifiers(identifiers, waits=(SEARCH_RETRY_WAIT,), deadline=None):
    '''``{(name, value): (QID, label, description)}`` of the MaRDI Portal's publications with *identifiers* (#219).

    *identifiers* are ``(property name, value)`` pairs of
    :data:`PUBLICATION_IDENTIFIERS`; the keys have the value as
    :func:`publication_identifier_form` gives it.  One search
    (``haswbstatement`` with alternatives, which ignores the case; a DOI in
    both forms of :func:`portal_doi_forms`) per :data:`DOIS_PER_SEARCH`
    identifiers, then the items found, whose identifiers say which each one
    has.  Of several items with an identifier the one with the lowest QID;
    an item without English label has the label ``''`` (zbMATH documents
    imported without title).

    Raises:
        requests.exceptions.RequestException, ValueError: if the portal did
            not answer (the duplicate check must know).
    '''
    wanted = sorted({(name, publication_identifier_form(name, value)) for name, value in identifiers if value})
    if not wanted:
        return {}
    properties = get_properties()
    qids = set()
    for start in range(0, len(wanted), DOIS_PER_SEARCH):
        statements = '|'.join(f'{properties[name]}={form}' for name, value in wanted[start:start + DOIS_PER_SEARCH]
                              for form in (portal_doi_forms(value) if name == 'DOI' else [value]))
        response = request_with_retry(
            'get', get_url('mardi', 'api'), waits=waits, deadline=deadline, timeout=TWIN_TIMEOUT,
            headers={'User-Agent': USER_AGENT},
            params={'action': 'query', 'list': 'search', 'srsearch': f'haswbstatement:{statements}',
                    'srnamespace': 120, 'srlimit': 50, 'srprop': '', 'format': 'json'})
        response.raise_for_status()
        qids |= {hit['title'].rsplit(':', 1)[-1] for hit in response.json().get('query', {}).get('search', [])}
    entities = entities_of('mardi', _by_qid(qids), 'claims|labels|descriptions', waits, deadline) if qids else {}
    names = {name for name, _ in wanted}
    found = {}
    for qid in _by_qid(entities):
        entity = entities[qid]
        label = entity.get('labels', {}).get('en', {}).get('value') or ''
        description = entity.get('descriptions', {}).get('en', {}).get('value', 'No Description Provided!')
        for name in names:
            for value in claim_values(entity, properties[name]):
                key = (name, publication_identifier_form(name, value))
                if key in wanted:
                    found.setdefault(key, (qid, label, description))
    return found


def find_publications_by_doi(dois, waits=(SEARCH_RETRY_WAIT,), deadline=None):
    '''``{DOI in upper case: (QID, label, description)}`` of the MaRDI Portal's publications with *dois*.

    :func:`find_publications_by_identifiers` with DOIs only.

    Raises:
        requests.exceptions.RequestException, ValueError: if the portal did
            not answer (the duplicate check must know).
    '''
    found = find_publications_by_identifiers([('DOI', doi) for doi in dois], waits, deadline)
    return {value: item for (_, value), item in found.items()}


def portal_publications_by_doi(dois):
    ''':func:`find_publications_by_doi`, but a lookup that fails finds nothing (filling pages, #158).'''
    try:
        return find_publications_by_doi(dois)
    except (requests.exceptions.RequestException, ValueError) as error:
        logger.warning('Could not look up publications on the MaRDI Portal by DOI: %s', error)
        return {}


def portal_identifiers(qids, waits=(SEARCH_RETRY_WAIT,), deadline=None):
    '''``{QID: {(name, value)}}`` of the identifiers of the MaRDI Portal items *qids* (:data:`PUBLICATION_IDENTIFIERS`).

    The values as :func:`publication_identifier_form` gives them; raises if
    the portal did not answer.
    '''
    qids = _by_qid(set(qids))
    if not qids:
        return {}
    properties = get_properties()
    entities = entities_of('mardi', qids, 'claims', waits, deadline)
    return {qid: {(name, publication_identifier_form(name, value)) for name in PUBLICATION_IDENTIFIERS
                  for value in claim_values(entities.get(qid, {}), properties[name])} for qid in qids}


# Characters of CirrusSearch's query syntax; and punctuation at the edge of a word.  Right before
# the appended ``*`` both empty the result: "linear rotor (polar)*", "SIR model.*", "r-*"
_SEARCH_SYNTAX = re.compile(r'[()\[\]{}<>"~^!?*:\\/|&+=]')
_WORD_EDGES = re.compile(r'^\W+|\W+$')


def prefix_query(search_term):
    '''*search_term* as a prefix query of the portal's full-text search, or ``None`` if it has no word.

    Characters of the query syntax become spaces, and every word loses the
    punctuation at its edges (``r-`` -> ``r``, ``Kadane'`` -> ``Kadane``);
    punctuation inside a word stays (``r-ghypernet``, ``Kadane's``,
    ``v0.7.0``).  The last word is searched as a prefix (``*``).
    '''
    words = [_WORD_EDGES.sub('', word) for word in _SEARCH_SYNTAX.sub(' ', search_term or '').split()]
    words = [word for word in words if word]
    return f'{" ".join(words)}*' if words else None


def query_api_per_class(search_term: str, item_class, raise_errors: bool = False) -> list[dict]:
    '''Search the MaRDI portal for items belonging to one or more Wikibase classes.

    Performs a MediaWiki full-text search filtered by
    ``haswbstatement:<instance-of>=QID`` (combined with ``|`` for multiple
    classes), then fetches English labels and descriptions for the matching
    QIDs via ``wbgetentities``.  The "instance of" property ID is read from
    the configured ``properties.json`` so it works across portals.

    Args:
        search_term: Free-text search string (as a prefix query, :func:`prefix_query`).
        item_class:  QID string or list of QID strings; e.g. ``"Q42"`` or
                     ``["Q42", "Q43"]``.
        raise_errors: Raise request errors instead of returning an empty list,
                     so callers can tell a failure from no hits.

    Returns:
        List of ``{"id": "mardi:<QID>", "text": "Label (Description)"}``
        dicts; empty list on any network error (unless *raise_errors*) or no hits.
    '''
    if isinstance(item_class, str):
        item_class = [item_class]
    query = prefix_query(search_term)
    if query is None:
        return []

    instance_of  = get_properties()['instance of']
    class_filter = '|'.join(f'{instance_of}={qid}' for qid in item_class)
    try:
        search_resp = request_with_retry(
            'get',
            get_url('mardi', 'api'),
            waits=(SEARCH_RETRY_WAIT,),
            deadline=search_deadline(),
            params={
                'action':      'query',
                'list':        'search',
                'srsearch':    f'{query} haswbstatement:{class_filter}',
                'srnamespace': 120,
                'srlimit':     50,
                'srprop':      'snippet',
                'format':      'json',
            },
            headers={'User-Agent': USER_AGENT},
            timeout=SEARCH_TIMEOUT,
        )
        search_resp.raise_for_status()
        hits = search_resp.json().get('query', {}).get('search', [])
    except requests.exceptions.RequestException as e:
        logger.error("Class-based MaRDI search failed: %s", e)
        if raise_errors:
            raise
        return []

    return _portal_options([hit['title'].removeprefix('Item:') for hit in hits], raise_errors)


def query_api_per_profile(search_term, profiles, exclude=None, raise_errors=False):
    '''Search the MaRDI portal for items with one of the MaRDI *profiles* (#170).

    The portal's faceted search (``haswbfacet:<profile type>=QID``, several
    as alternatives) finds the profile pages, also of the many items without
    a class (most software); each page names its item (page property
    ``wikibase_item``).  The values of the profile type are not indexed for
    ``haswbstatement``, so this is the portal's own way.  Items of a class of
    *exclude* (another class with the same profile) are left out.

    Args:
        search_term: Free-text search string (as a prefix query, :func:`prefix_query`).
        profiles:    QIDs of MaRDI profiles.
        exclude:     QIDs of classes whose items are left out.
        raise_errors: Raise request errors instead of returning an empty list.

    Returns:
        Option dicts as :func:`query_api_per_class` returns them.
    '''
    query = prefix_query(search_term)
    if query is None:
        return []
    profile_type = get_properties()['MaRDI profile type']
    facets = ' '.join(f'haswbfacet:{profile_type}={qid}' for qid in profiles)
    deadline = search_deadline()
    try:
        response = request_with_retry(
            'get',
            get_url('mardi', 'api'),
            waits=(SEARCH_RETRY_WAIT,),
            deadline=deadline,
            params={
                'action':       'query',
                'generator':    'search',
                'gsrsearch':    f'{query} {facets}',
                'gsrnamespace': get_profile_namespace('mardi'),
                'gsrlimit':     50,
                'prop':         'pageprops',
                'ppprop':       'wikibase_item',
                'format':       'json',
            },
            headers={'User-Agent': USER_AGENT},
            timeout=SEARCH_TIMEOUT,
        )
        response.raise_for_status()
        pages = response.json().get('query', {}).get('pages', {}).values()
    except requests.exceptions.RequestException as e:
        logger.error("Profile-based MaRDI search failed: %s", e)
        if raise_errors:
            raise
        return []

    # In the order of the search; a page whose item property is missing is
    # found by its title (the item's sitelink), else left out
    ranked = sorted(pages, key=lambda page: page.get('index', 0))
    unlinked = [page['title'] for page in ranked
                if not page.get('pageprops', {}).get('wikibase_item') and not _item_of_page(page)
                and page.get('title')]
    by_title = {}
    if unlinked:
        try:
            by_title = items_of_pages(unlinked, deadline)
        except requests.exceptions.RequestException as e:
            logger.error("MaRDI search: the items of profile pages could not be looked up: %s", e)
            if raise_errors:
                raise
        if by_title:
            logger.warning("Profile pages of the MaRDI Portal without their item property, found by their "
                           "title: %s", ', '.join(f'{title} ({qid})' for title, qid in by_title.items()))
    qids = list(dict.fromkeys(page.get('pageprops', {}).get('wikibase_item') or _item_of_page(page)
                              or by_title.get(page.get('title')) for page in ranked))
    return _portal_options([qid for qid in qids if qid], raise_errors, exclude)


def _item_of_page(page):
    '''The QID of a search hit that is an item's own page (``Item:Q42``, outside the main namespace), else ``None``.

    Where the profile search searches the items themselves
    (:func:`~MaRDMO.core.config.get_profile_namespace`).
    '''
    found = _ITEM_PAGE_RE.fullmatch(page.get('title') or '')
    return found.group(1) if found and page.get('ns', 0) != 0 else None


def items_of_pages(titles, deadline=None):
    '''``{page title: QID}`` of the MaRDI Portal's items whose sitelink is one of *titles*.

    A page names its item by its page property ``wikibase_item``, a copy of
    the item's sitelink to the page that the portal writes when it updates
    the page's links.  Where that copy is missing, the item is found by its
    sitelink: one request for up to 50 pages.  A page without item is left
    out.
    '''
    found = {}
    for start in range(0, len(titles), 50):
        response = request_with_retry(
            'get',
            get_url('mardi', 'api'),
            waits=(SEARCH_RETRY_WAIT,),
            deadline=deadline,
            params={
                'action':     'wbgetentities',
                'sites':      PORTAL_SITE,
                'titles':     '|'.join(titles[start:start + 50]),
                'props':      'sitelinks',
                'sitefilter': PORTAL_SITE,
                'format':     'json',
            },
            headers={'User-Agent': USER_AGENT},
            timeout=SEARCH_TIMEOUT,
        )
        response.raise_for_status()
        for qid, entity in response.json().get('entities', {}).items():
            title = (entity.get('sitelinks') or {}).get(PORTAL_SITE, {}).get('title')
            if title and 'missing' not in entity:
                found[title] = qid
    return found


def _portal_options(qids, raise_errors=False, exclude=None):
    '''The options of the portal items *qids*, with their English labels and descriptions.

    With *exclude*, their classes are fetched too, and the items of one of
    these classes are left out.
    '''
    if not qids:
        return []
    try:
        entities = get_entities(get_url('mardi', 'api'), qids,
                                'labels|descriptions|claims' if exclude else 'labels|descriptions',
                                languages='en', waits=(SEARCH_RETRY_WAIT,), deadline=search_deadline(),
                                timeout=SEARCH_TIMEOUT)
    except requests.exceptions.RequestException as e:
        logger.error("MaRDI entity fetch failed: %s", e)
        if raise_errors:
            raise
        return []

    instance_of = get_properties()['instance of']
    results = []
    for qid in qids:
        entity      = entities.get(qid, {})
        if exclude and entity_classes(entity, instance_of) & set(exclude):
            continue
        label       = entity.get('labels',       {}).get('en', {}).get('value', qid)
        description = entity.get('descriptions', {}).get('en', {}).get('value',
                                                                        'No Description Provided!')
        results.append({
            'id':   f'mardi:{qid}',
            'text': item_text(label, description, f'mardi:{qid}'),
        })

    return results


def tex_check_answer(tex, timeout):
    '''The answer of the TeX check (texvc; the MaRDI Portal's unless another is configured, see
    :func:`~MaRDMO.core.config.get_url`) for *tex*.

    The verdict is :mod:`MaRDMO.components.tex_check`'s.

    Raises:
        requests.exceptions.RequestException: If the check could not be asked.
    '''
    return request_with_retry('post', get_url('mardi', 'tex_check'), data={'q': tex}, headers={'User-Agent': USER_AGENT},
                              timeout=timeout)
