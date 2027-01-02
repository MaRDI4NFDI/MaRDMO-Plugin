'''Utility functions for fetching and normalizing publication metadata.

Combines the answers of the citation services (:mod:`MaRDMO.sources.citations`:
Crossref, DataCite, zbMATH, ORCID, the DOI resolver), parses them, and maps the results to the internal
:class:`~MaRDMO.components.publication.entities.Author`, :class:`~MaRDMO.components.publication.entities.Journal`,
and :class:`~MaRDMO.components.publication.entities.Publication` dataclasses.

Provides:

- ``get_citation``            — primary entry point: fetch full citation data for a DOI
- ``graph_citations``, ``service_citations``, ``add_orcid_ids``, ``match_authors_and_journal`` — its steps
- ``extract_authors``         — parse author list from API response
- ``extract_journals``        — parse journal info from API response
- ``match_portal_items``      — give authors and journals the ID of the portal or Wikidata item with their identifier
- ``assign_orcid``            — attach ORCID identifiers to author dicts
- ``clean_background_data``   — remove stale pre-existing answers before filling new ones
- ``additional_queries``      — run supplementary SPARQL queries for linked entities
'''

import hashlib
import json
import logging
import re
from multiprocessing.pool import ThreadPool

import requests
from django.core.cache import cache
from rdmo.projects.models import Value
from rdmo.domain.models import Attribute

from .entities import Author, Journal, Publication

from ...core.constants import BASE_URI, WIKIDATA
from ...core.config import get_items, get_options, get_properties, get_url
from ...sources.sparql import get_sparql_query
from ...sources.citations import (
    get_crossref_data,
    get_datacite_data,
    get_doi_data,
    get_orcids,
    get_zbmath_data,
    get_zbmath_document,
)
from ...core.ids import arxiv_doi
from ...sources.sparql import query_sparql, query_sparql_pool

logger = logging.getLogger(__name__)


# Citation data of a DOI is reused for this long (preview runs the lookup on
# every click); failed lookups are not kept
CITATION_CACHE_TIMEOUT = 60 * 60

# The names of the citation sources in messages (#277)
SOURCE_NAMES = {'mardi': 'MaRDI Portal', 'wikidata': 'Wikidata', 'crossref': 'Crossref', 'datacite': 'DataCite',
                'zbmath': 'zbMATH Open', 'doi': 'doi.org'}


def answered(response):
    '''Whether a source answered with *response* (also "not found"); not: a network error, overload, a server error.

    The sources' functions give an error status as the caught
    :class:`requests.HTTPError`, which has the response.
    '''
    if isinstance(response, requests.exceptions.RequestException):
        response = response.response
    status = getattr(response, 'status_code', None)
    return status is not None and status < 500 and status != 429


def _unanswered_key(scheme, identifier):
    return 'mardmo_citation_unanswered_' + hashlib.sha1(f'{scheme}:{identifier}'.upper().encode('utf-8')).hexdigest()


def note_unanswered(scheme, identifier, sources):
    '''Remember which *sources* (keys of :data:`SOURCE_NAMES`) did not answer the last lookup of the identifier (#277).'''
    cache.set(_unanswered_key(scheme, identifier), sorted(sources), CITATION_CACHE_TIMEOUT)


def unanswered_sources(scheme, identifier):
    '''The sources that did not answer the last lookup of the identifier: a list (empty: all answered), ``None`` if unknown.'''
    return cache.get(_unanswered_key(scheme, identifier))


def additional_queries(publication, choice, key, parameter, function):
    '''Run supplemental Wikidata and MaRDI Portal SPARQL queries for a sub-entity type.

    Queries first Wikidata, then MaRDI Portal, using the results of the first
    to refine the second.  Calls *function* to parse raw SPARQL results into
    model instances, then calls :func:`match_portal_items` to back-fill any missing IDs
    on ``publication[choice].<key>``.

    Args:
        publication: Dict mapping source keys to :class:`~MaRDMO.components.publication.entities.Publication`
                     instances (mutated in place).
        choice:      Active source key (e.g. ``"crossref"``).
        key:         Sub-entity attribute name and query file stem
                     (``"authors"`` or ``"journal"``).
        parameter:   Dict with ``"wikidata"`` and ``"mardi"`` lists of format
                     arguments for the SPARQL query template.
        function:    Callable that parses raw SPARQL results into a ``{index:
                     entity}`` dict (e.g. :func:`extract_authors`).
    '''

    # Get & Extract Information from  Wikidata
    wikidata_query = get_sparql_query(
        f"components/publication/queries/{key}.sparql"
    ).format(
        *parameter['wikidata']
    )
    wikidata_results = query_sparql(
        wikidata_query,
        get_url('wikidata', 'sparql')
    )
    wikidata_info = function(wikidata_results)

    # Get & Extract Information from MaRDI Portal
    wikidata_id = ' '.join(
        f'"{entity.id}"' if entity.id else '""'
        for entity in wikidata_info.values()
    )

    if wikidata_id:
        parameter['mardi'][-1] = wikidata_id

    mardi_query = get_sparql_query(
        f"components/publication/queries/{key}.sparql"
    ).format(
        *parameter['mardi']
    )
    mardi_results = query_sparql(
        mardi_query,
        get_url('mardi', 'sparql')
    )
    mardi_info = function(mardi_results)

    # Add (missing) MaRDI Portal / Wikidata IDs, per entity the portal first
    match_portal_items(getattr(publication[choice], key), mardi_info, wikidata_info)


# Identifiers that make two authors or journals the same, in the order they
# decide when they point to different items
_AUTHOR_IDENTIFIERS = ('orcid', 'zbmath', 'wikidata')
_JOURNAL_IDENTIFIERS = ('issn', 'wikidata')


def _identifiers(entity, own_qid=None):
    """``{(kind, value)}`` of an author or journal: ORCID, zbMATH ID, ISSN, Wikidata QID.

    *own_qid* is the entity's own QID for items found on Wikidata; otherwise
    the Wikidata QID comes from the entity's ID (``wikidata:Q…``) or its
    ``wikidata_id`` (the Wikidata QID statement of a MaRDI Portal item).
    """
    found = set()
    for kind, attribute in (('orcid', 'orcid_id'), ('zbmath', 'zbmath_id'), ('issn', 'issn')):
        value = getattr(entity, attribute, None)
        # "None" is no identifier (some MaRDI Portal items carry it as text)
        if value and value != 'None':
            found.add((kind, value.upper() if kind == 'issn' else value))
    qid = own_qid or getattr(entity, 'wikidata_id', None)
    if not qid and (entity.id or '').startswith('wikidata:'):
        qid = entity.id.split(':', 1)[1]
    if qid:
        found.add(('wikidata', qid.removeprefix('wikidata:')))
    return found


def match_portal_items(entities, mardi_info, wikidata_info):
    '''Give authors or journals the ID of the MaRDI Portal or Wikidata item with the same identifier.

    Two entities are the same if they share an identifier (ORCID, zbMATH
    author ID or Wikidata QID for authors, ISSN or Wikidata QID for
    journals); names are not compared, so an author without any identifier
    stays a name.  A Wikidata item found by an identifier adds its QID to
    the entity's identifiers, so the MaRDI Portal item holding that QID
    matches too.  The MaRDI Portal is preferred over Wikidata, per entity;
    if identifiers point to different items, the first identifier kind
    decides (ORCID, zbMATH ID, Wikidata QID; ISSN, Wikidata QID).  An item
    is not given to a second entity.

    Only entities without a MaRDI Portal ID are changed; the ID, label and
    description of the item replace theirs.

    Args:
        entities:      Iterable of :class:`~MaRDMO.components.publication.entities.Author` or
                       :class:`~MaRDMO.components.publication.entities.Journal` instances to update.
        mardi_info:    Dict of entities found on the MaRDI Portal.
        wikidata_info: Dict of entities found on Wikidata.
    '''
    entities = list(entities)
    kinds = _JOURNAL_IDENTIFIERS if any(hasattr(e, 'issn') for e in entities) else _AUTHOR_IDENTIFIERS
    candidates = (
        [('mardi', c, _identifiers(c)) for c in mardi_info.values()]
        + [('wikidata', c, _identifiers(c, own_qid=c.id)) for c in wikidata_info.values()]
    )
    used = {e.id for e in entities if e.id}
    for entity in entities:
        if (entity.id or '').startswith('mardi:'):
            continue
        mine = _identifiers(entity)
        mine |= {('wikidata', c.id) for prefix, c, ids in candidates if prefix == 'wikidata' and ids & mine}
        match = next(
            (
                (prefix, candidate)
                for source in ('mardi', 'wikidata')
                for kind in kinds
                for prefix, candidate, ids in candidates
                if prefix == source and f'{prefix}:{candidate.id}' not in used
                and any(k == kind for k, _ in ids & mine)
            ),
            None,
        )
        if match:
            prefix, candidate = match
            used.discard(entity.id)
            entity.id = f'{prefix}:{candidate.id}'
            entity.label = candidate.label
            entity.description = candidate.description
            used.add(entity.id)


def assign_orcid(publication, source, id_type = 'orcid'):
    '''Back-fill missing ORCID iDs on authors from the *orcid* lookup result.

    Args:
        publication: Dict mapping source keys to :class:`~MaRDMO.components.publication.entities.Publication`
                     instances (mutated in place).
        source:      Key of the publication entry whose authors are updated.
        id_type:     Key for the ORCID lookup result dict (default ``"orcid"``).
    '''
    for author in publication[source].authors:
        if not author.orcid_id:
            for id_author in publication[id_type].values():
                if author.label == id_author.label:
                    author.orcid_id = id_author.orcid_id


def clean_background_data(key_dict, questions, project, snapshot, set_index):
    '''Delete questionnaire values that were temporarily saved during background processing.

    Args:
        key_dict:  Iterable of question-dict keys to delete.
        questions: Questions dict mapping keys to attribute URI fragments.
        project:   RDMO project instance.
        snapshot:  RDMO snapshot (``None`` for the current working snapshot).
        set_index: Set-index of the entries to delete.
    '''
    for key in key_dict:
        Value.objects.filter(
            attribute_id = Attribute.objects.get(
                uri = f'{BASE_URI}{questions[key]["uri"]}'
            ),
            set_index = set_index,
            project = project,
            snapshot = snapshot
        ).delete()


def extract_authors(data):
    '''Parse SPARQL result rows into a dict of :class:`~MaRDMO.components.publication.entities.Author` instances.

    Expects ``data[0]["author_info"]["value"]`` as a ``" || "``-delimited
    string of author records.

    Args:
        data: Raw SPARQL result list (may be empty).

    Returns:
        Dict ``{index: Author}`` for each non-empty record; empty dict if
        *data* is falsy.
    '''
    authors = {}
    if data:
        for idx, entry in enumerate(data[0].get('author_info', {}).get('value', '').split(" || ")):
            if entry:
                authors[idx] = Author.from_query(entry)
    return authors


def extract_journals(data):
    '''Parse SPARQL result rows into a dict of :class:`~MaRDMO.components.publication.entities.Journal` instances.

    Expects ``data[0]["journal_info"]["value"]`` as a ``" || "``-delimited
    string of journal records.

    Args:
        data: Raw SPARQL result list (may be empty).

    Returns:
        Dict ``{index: Journal}`` for each non-empty record; empty dict if
        *data* is falsy.
    '''
    journals = {}
    if data:
        for idx, entry in enumerate(data[0].get('journal_info', {}).get('value', '').split(" || ")):
            if entry:
                journals[idx] = Journal.from_query(entry)
    return journals


# The sources of a citation (worker.CITATION_SOURCES has them in the order they are trusted)
CITATION_SOURCE_KEYS = ('mardi', 'wikidata', 'crossref', 'datacite', 'zbmath', 'doi')


def citation_of(scheme, identifier):
    '''The citations of the publication with the identifier *identifier* (*scheme* ``doi``, ``arxiv``, ``zbmath``, #219).

    A DOI as :func:`get_citation`; an arXiv ID by its DOI (DataCite has
    every arXiv paper, with its arXiv ID); a zbMATH number by
    :func:`zbmath_citation`.
    '''
    if scheme == 'arxiv':
        citations = get_citation(arxiv_doi(identifier).upper())
        unanswered = unanswered_sources('doi', arxiv_doi(identifier))
        if unanswered is not None:
            note_unanswered('arxiv', identifier, unanswered)
        return citations
    if scheme == 'zbmath':
        return zbmath_citation(identifier)
    return get_citation(identifier.upper())


def zbmath_citation(number):
    '''The citations of the zbMATH document with the zbMATH *number* (DE or Zbl number, #219).

    zbMATH's citation, with its DOI and numbers; with a DOI also those of
    the other sources (:func:`get_citation`), zbMATH's replacing the one
    found by the DOI.  A document without title is a citation too (the
    export gives it no label), unless another source has the title.  The
    result is cached as that of :func:`get_citation`; ``{}`` if zbMATH did
    not answer or has no such document (not cached).
    '''
    key = 'mardmo_citation_zbmath_' + hashlib.sha1(number.encode('utf-8')).hexdigest()
    publication = cache.get(key)
    if publication is not None:
        return publication
    response = get_zbmath_document(number)
    note_unanswered('zbmath', number, [] if answered(response) else ['zbmath'])
    if getattr(response, 'status_code', None) != 200:
        return {}
    try:
        parsed = Publication.from_zbmath(response)
    except Exception:  # pylint: disable=broad-exception-caught
        logger.exception('Could not read the zbMATH document %s', number)
        return {}
    if not parsed.label and not parsed.reference:
        return {}
    options = get_options()
    doi = next((text for option, text in parsed.reference.values() if option == options['DOI']), None)
    if doi:
        publication = dict(get_citation(doi.upper()))
        unanswered = unanswered_sources('doi', doi)
        if unanswered is not None:
            note_unanswered('zbmath', number, unanswered)
        if publication:
            # zbMATH's citation replaces the one found by the DOI; without title
            # it is used only if no other source has one (best_citation's order)
            if parsed.label or not any(publication.get(source) for source in CITATION_SOURCE_KEYS):
                publication['zbmath'] = parsed
            return publication
    publication = dict.fromkeys(CITATION_SOURCE_KEYS)
    publication['zbmath'] = parsed
    _enrich(publication)
    cache.set(key, publication, CITATION_CACHE_TIMEOUT)
    return publication


def get_citation(doi):
    '''Retrieve full citation metadata for a DOI from multiple sources.

    Queries MaRDI Portal and Wikidata via SPARQL in parallel.  If neither
    yields a result, falls back to CrossRef, DataCite, zbMath, and the DOI
    metadata service.  Then enriches authors with ORCID iDs and runs
    supplemental author/journal queries against MaRDI Portal and Wikidata.

    The result is cached per DOI for :data:`CITATION_CACHE_TIMEOUT` seconds
    if the MaRDI Portal and Wikidata answered and some source knows the
    publication.  Otherwise the next call looks it up again.

    Args:
        doi: DOI string (e.g. ``"10.1000/xyz123"``).

    Returns:
        Dict mapping source keys (``"mardi"``, ``"wikidata"``, ``"crossref"``,
        etc.) to :class:`~MaRDMO.components.publication.entities.Publication` instances or ``None``; empty
        dict if *doi* does not match the expected format.
    '''
    if not re.match(r'10.\d{4,9}/[-._;()/:a-z0-9A-Z]+', doi):
        return {}

    key = 'mardmo_citation_' + hashlib.sha1(doi.encode('utf-8')).hexdigest()
    publication = cache.get(key)
    if publication is None:
        publication, complete, unanswered = _lookup_citation(doi)
        if complete:
            cache.set(key, publication, CITATION_CACHE_TIMEOUT)
        note_unanswered('doi', doi, unanswered)
    return publication


def _lookup_citation(doi):
    '''Look up *doi* in all sources (see :func:`get_citation`).

    The steps, in this order: :func:`graph_citations`, :func:`service_citations`
    (if neither the MaRDI Portal nor Wikidata has the publication),
    :func:`add_orcid_ids` and :func:`match_authors_and_journal`.  A
    publication on the MaRDI Portal needs only the first.

    Returns:
        Tuple ``(publication, complete, unanswered)``; *complete* is ``True``
        if the MaRDI Portal and Wikidata answered and some source knows the
        publication; *unanswered* lists the sources that did not answer
        (keys of :data:`SOURCE_NAMES`, #277).
    '''
    publication, unanswered = graph_citations(doi)
    graphs_answered = not unanswered

    if publication['mardi']:
        return publication, graphs_answered, unanswered

    if not publication['wikidata']:
        citations, silent = service_citations(doi)
        publication.update(citations)
        unanswered += silent

    _enrich(publication, doi)

    return publication, graphs_answered and trusted_source(publication) is not None, unanswered


def graph_citations(doi):
    '''The citations of *doi* on the MaRDI Portal and Wikidata, asked by SPARQL at the same time.

    Returns:
        Tuple ``(citations, unanswered)``: ``{source: Publication or None}``
        and the sources that did not answer.
    '''
    publication = {}

    # Define MaRDI Portal / Wikidata SPARQL Queries
    # The DOI as a SPARQL string: a quotation mark or backslash in it would end the string early
    literal = json.dumps(doi)
    mardi_query = get_sparql_query(
        'components/publication/queries/full_doi_mardi.sparql'
    ).format(
        literal,
        **get_items(),
        **get_properties()
    )
    # The publication in the main graph and in the graph of scholarly articles (#228)
    article = get_sparql_query('components/publication/queries/doi_article_wikidata.sparql').format(doi=literal)
    wikidata_query = get_sparql_query(
        'components/publication/queries/full_doi_wikidata.sparql'
    ).format(
        article=article,
        scholarly=WIKIDATA['scholarly'],
    )

    # Get Citation Data from MaRDI Portal / Wikidata; a failed
    # query gives None (strict), so the result is not cached
    results = query_sparql_pool(
        {
            'wikidata': (wikidata_query, get_url('wikidata', 'sparql'), True),
            'mardi':(mardi_query, get_url('mardi', 'sparql'), True),
        }
    )
    unanswered = [key for key in ('mardi', 'wikidata') if results[key] is None]

    # Structure Publication Information
    for key in ['mardi', 'wikidata']:
        publication[key] = None
        if results.get(key):
            try:
                publication[key] = Publication.from_query(results[key])
            except Exception:  # pylint: disable=broad-exception-caught
                logger.exception("Could not read publication %s from %s", doi, key)

    return publication, unanswered


def read_answer(source, response, identifier):
    '''The citation in the answer *response* of the service *source*; ``None`` without one.

    An unexpected answer counts as "not available", so that the other
    sources are still used.
    '''
    if getattr(response, 'status_code', None) != 200:
        return None
    try:
        return getattr(Publication, f'from_{source}')(response)
    except Exception:  # pylint: disable=broad-exception-caught
        logger.exception("Could not read publication %s from %s", identifier, source)
        return None


def service_citations(doi):
    '''The citations of *doi* in Crossref, DataCite, zbMATH and doi.org, asked at the same time.

    Returns:
        As :func:`graph_citations`.
    '''
    publication, unanswered = {}, []

    with ThreadPool(processes=4) as pool:
        results = pool.map(
            lambda fn: fn(doi),
            [
                get_crossref_data,
                get_datacite_data,
                get_zbmath_data,
                get_doi_data
            ]
        )

    untitled = {}
    for idx, source in enumerate(['crossref', 'datacite', 'zbmath', 'doi']):
        publication[source] = None
        if not answered(results[idx]):
            unanswered.append(source)
        parsed = read_answer(source, results[idx], doi)
        # A source with the title is preferred; one that knows the
        # publication without title is used only if none has it: the
        # export then gives it no label, as the zbMATH importer does
        if parsed and parsed.label:
            publication[source] = parsed
        elif parsed and parsed.reference:
            untitled.setdefault(source, parsed)
    if untitled and not any(publication.get(source) for source in ('crossref', 'datacite', 'zbmath', 'doi')):
        first = next(iter(untitled))
        publication[first] = untitled[first]

    return publication, unanswered


def trusted_source(publication):
    '''The most trusted source that knows the publication (a key of *publication*), or ``None``.'''
    return next((source for source in CITATION_SOURCE_KEYS if publication.get(source)), None)


def _enrich(publication, doi=None):
    '''Complete the citation of the most trusted source in *publication*: ORCID iDs, authors and journal on the portals.'''
    add_orcid_ids(publication, doi)
    match_authors_and_journal(publication)


def add_orcid_ids(publication, doi=None):
    '''Give the authors of the most trusted source in *publication* their missing ORCID iDs.

    Those of the researchers who list *doi* (none without DOI), kept as
    ``publication['orcid']``.
    '''
    publication['orcid'] = _orcid_authors(doi) if doi else {}
    choice = trusted_source(publication)
    if choice:
        assign_orcid(publication, choice)


def match_authors_and_journal(publication):
    '''Give the authors and the journal of the most trusted source in *publication* their items.

    Those the MaRDI Portal or Wikidata have already, found by their
    identifiers (SPARQL); a journal without name is left out.
    '''
    choice = trusted_source(publication)
    if not choice:
        return

    # Check if Authors already in MaRDI Portal or Wikidata
    orcid_id = ' '.join(
        f'"{author.orcid_id}"' if author.orcid_id else '""'
        for author in publication[choice].authors
    )
    zbmath_id = ' '.join(
        f'"{author.zbmath_id}"' if author.zbmath_id and author.zbmath_id != 'None' else '""'
        for author in publication[choice].authors
    )
    wikidata_id = ' '.join(
        f'"{author.wikidata_id}"' if author.wikidata_id else '""'
        for author in publication[choice].authors
    )

    properties = get_properties()
    if orcid_id and zbmath_id and wikidata_id:
        _try_enrichment(
            'authors',
            additional_queries,
            publication,
            choice,
            'authors',
            {
                'mardi': [
                    orcid_id,
                    zbmath_id,
                    properties['ORCID iD'],
                    properties['zbMATH author ID'],
                    properties['Wikidata QID'],
                    wikidata_id
                ],
                'wikidata': [
                    orcid_id,
                    zbmath_id,
                    'P496',
                    'P1556',
                    '',
                    wikidata_id
                ],
            },
            extract_authors
        )

    # Check if Journal already in MaRDI Portal or Wikidata
    journal_id = wikidata_id = ""
    if publication[choice].journal:
        if publication[choice].journal[0].issn:
            journal_id = f'"{publication[choice].journal[0].issn}"'
        if (
            publication[choice].journal[0].id
            and 'wikidata' in publication[choice].journal[0].id
        ):
            wikidata_id = f'"{publication[choice].journal[0].id.split(":")[1]}"'

    if journal_id or wikidata_id:
        _try_enrichment(
            'journal',
            additional_queries,
            publication,
            choice,
            'journal',
            {
                'mardi': [
                    journal_id,
                    properties['ISSN'],
                    properties['Wikidata QID'],
                    wikidata_id
                ],
                'wikidata': [
                    journal_id,
                    'P236',
                    '',
                    wikidata_id
                ],
            },
            extract_journals
        )

    # A journal known only by its ISSN, which neither the MaRDI Portal nor Wikidata has,
    # has no name to export: the publication is documented without it (#274)
    publication[choice].journal = [journal for journal in publication[choice].journal if journal.label]


def _try_enrichment(label, function, *args):
    '''Run an optional enrichment step (author/journal IDs); log instead of failing.

    The publication data is complete without it, so an unexpected answer from
    the MaRDI Portal or Wikidata must not break the lookup.
    '''
    try:
        function(*args)
    except Exception:  # pylint: disable=broad-exception-caught
        logger.exception("Could not look up %s IDs on MaRDI Portal / Wikidata", label)


def _orcid_authors(doi):
    '''Return ``{index: Author}`` for researchers who list *doi* in their ORCID record.

    ORCID only adds missing ORCID iDs to authors from other sources, so any
    failure (service unavailable, unexpected answer) yields ``{}``.
    '''
    try:
        return read_orcid_authors(get_orcids(doi), doi)
    except Exception:  # pylint: disable=broad-exception-caught
        logger.exception("Could not look up ORCID authors for %s", doi)
        return {}


def read_orcid_authors(response, doi):
    '''The researchers in ORCID's answer *response* for *doi*, as :func:`_orcid_authors`.'''
    authors = {}
    try:
        if response is None or response.status_code != 200:
            return authors
        for idx, entry in enumerate(response.json().get('expanded-result') or []):
            authors[idx] = Author.from_orcid(entry)
    except Exception:  # pylint: disable=broad-exception-caught
        logger.exception("Could not look up ORCID authors for %s", doi)
    return authors
