'''The citation of a publication at once, for a template of one's own (:mod:`MaRDMO.components.embed`).

MaRDMO's own questionnaires look a publication up in the background, on the
MaRDI Portal and Wikidata first, and match its authors and journal with their
items (:func:`~MaRDMO.components.publication.utils.citation_of`).  Another
template needs the texts only, while the user waits: :func:`quick_citation`
asks just the citation services and ORCID, all at the same time, and takes at
most :data:`LOOKUP_LIMIT` seconds.  No Wikidata, no SPARQL.
'''
import hashlib
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from concurrent.futures import TimeoutError as FutureTimeoutError
from urllib.parse import quote

from django.core.cache import cache

from ...core.config import get_options
from ...core.ids import arxiv_doi, identifier_text, zenodo_record
from ...sources.citations import (
    get_crossref_data,
    get_datacite_data,
    get_doi_data,
    get_orcids,
    get_zbmath_data,
    get_zbmath_document,
)
from .utils import CITATION_CACHE_TIMEOUT, answered, assign_orcid, read_answer, read_orcid_authors
from .worker import single_line

# A whole lookup gives up after this many seconds (the user waits for it)
LOOKUP_LIMIT = 10
# Once a service has the publication, those trusted more are waited for this long: doi.org has an
# arXiv paper in 0.3 s for which DataCite may take 6 s
PATIENCE = 2
# ORCID is waited for this long once the citation is there: the names are complete without it
ORCID_WAIT = 2

_SERVICES = {'crossref': get_crossref_data, 'datacite': get_datacite_data, 'zbmath': get_zbmath_data,
             'doi': get_doi_data}
# Who is asked for a DOI, in the order they are trusted
DOI_SERVICES = ('crossref', 'datacite', 'zbmath', 'doi')
# arXiv and Zenodo register their DOIs with DataCite
DATACITE_SERVICES = ('datacite', 'doi')

# What a template can be given of a publication, those with one answer for each author or journal apart
FIELDS = ('title', 'author', 'orcid', 'journal', 'issn', 'volume', 'issue', 'pages', 'year', 'identifier', 'link', 'id')
LIST_FIELDS = frozenset({'author', 'orcid', 'journal', 'issn'})

_LINKS = {'doi': 'https://doi.org/', 'arxiv': 'https://arxiv.org/abs/', 'zbmath': 'https://zbmath.org/?q=an:'}


def lookup_deadline():
    '''The time (``time.monotonic()``) at which a lookup starting now gives up.'''
    return time.monotonic() + LOOKUP_LIMIT


def _result(future, deadline):
    '''``(finished, result)`` of *future*, waiting until *deadline* at most.'''
    try:
        return True, future.result(timeout=max(0, deadline - time.monotonic()))
    except FutureTimeoutError:
        return False, None


def _most_trusted(asked, doi, deadline):
    '''``(citation or None, complete)`` of the services *asked* (``{source: future}``, the most trusted first).

    The less trusted are not waited for once one has the publication with its
    title, the more trusted :data:`PATIENCE` seconds longer.  One that knows
    it without title counts only if none has it.  *complete*: every service
    that is trusted more answered.
    '''
    waiting, citations, silent = dict(asked), {}, set()
    while True:
        for source, future in list(waiting.items()):
            if future.done():
                del waiting[source]
                citations[source] = read_answer(source, future.result(), doi)
                if not answered(future.result()):
                    silent.add(source)
        best = next((source for source in asked if citations.get(source) and citations[source].label), None)
        before = list(asked)[:list(asked).index(best)] if best else list(asked)
        if best and waiting.keys() & set(before):
            deadline = min(deadline, time.monotonic() + PATIENCE)
        elif best:
            break
        left = deadline - time.monotonic()
        if not waiting or left <= 0:
            break
        wait(waiting.values(), timeout=left, return_when=FIRST_COMPLETED)
    complete = not (waiting.keys() | silent) & set(before)
    if best:
        return citations[best], complete
    return next((citations[source] for source in asked if citations.get(source) and citations[source].reference),
                None), complete


def _add_orcids(citation, future, doi, deadline):
    '''Give the authors of *citation* their missing ORCID iDs; whether ORCID answered, or was not needed.'''
    if all(author.orcid_id for author in citation.authors):
        return True
    _, response = _result(future, min(deadline, time.monotonic() + ORCID_WAIT))
    if response is None:
        return False
    assign_orcid({'citation': citation, 'orcid': read_orcid_authors(response, doi)}, 'citation')
    return True


def _by_doi(pool, doi, services, deadline):
    '''``(citation or None, complete)`` of *doi* from *services*, with the ORCID iDs of the authors.'''
    orcids = pool.submit(get_orcids, doi)
    citation, complete = _most_trusted({source: pool.submit(_SERVICES[source], doi) for source in services}, doi,
                                       deadline)
    return citation, citation is not None and _add_orcids(citation, orcids, doi, deadline) and complete


def _doi_of(citation):
    '''The DOI among the identifiers of *citation*, or ``None``.'''
    option = get_options()['DOI']
    return next((text for known, text in (citation.reference or {}).values() if known == option), None)


def _by_zbmath_number(pool, number, deadline):
    '''As :func:`_by_doi`, for a zbMATH number: zbMATH's own citation; the other services if it may not show the title.'''
    _, response = _result(pool.submit(get_zbmath_document, number), deadline)
    citation = read_answer('zbmath', response, number)
    if citation is None or not (citation.label or citation.reference):
        return None, False
    doi = _doi_of(citation)
    if not doi:
        return citation, True
    if citation.label:
        return citation, _add_orcids(citation, pool.submit(get_orcids, doi.upper()), doi, deadline)
    found, complete = _by_doi(pool, doi.upper(), DOI_SERVICES, deadline)
    return found or citation, complete


def quick_citation(scheme, identifier, deadline):
    '''The :class:`~.entities.Publication` with the identifier (``doi``, ``arxiv``, ``zbmath``), or ``None``.

    ``None`` if no service knows it or none answered before *deadline*
    (:func:`lookup_deadline`).  A citation is kept as long as MaRDMO's own, unless a
    service that is trusted more, or ORCID, did not answer.
    '''
    key = 'mardmo_quick_citation_' + hashlib.sha1(f'{scheme}:{identifier}'.upper().encode('utf-8')).hexdigest()
    citation = cache.get(key)
    if citation is not None:
        return citation
    # Not a "with" block, which would wait for the services that are still asked
    pool = ThreadPoolExecutor(max_workers=len(DOI_SERVICES) + 1)
    try:
        if scheme == 'zbmath':
            citation, complete = _by_zbmath_number(pool, identifier, deadline)
        elif scheme == 'arxiv':
            citation, complete = _by_doi(pool, arxiv_doi(identifier).upper(), DATACITE_SERVICES, deadline)
        else:
            services = DATACITE_SERVICES if zenodo_record(identifier) else DOI_SERVICES
            citation, complete = _by_doi(pool, identifier.upper(), services, deadline)
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
    if complete:
        cache.set(key, citation, CITATION_CACHE_TIMEOUT)
    return citation


def identifier_texts(scheme, identifier, citation=None):
    '''``{'identifier': …, 'link': …}``: with its prefix, and its page.

    A DOI as the service spells it: the MaRDI Portal has it in upper case.
    '''
    if scheme == 'doi' and citation is not None:
        known = _doi_of(citation)
        identifier = known if known and known.upper() == identifier.upper() else identifier
    return {'identifier': identifier_text(scheme, identifier), 'link': _LINKS[scheme] + quote(identifier, safe='/:;()')}


def citation_texts(citation):
    '''``{field: text, or a list of texts}`` of *citation*, as they are filled in.

    ``author`` and ``orcid`` (``journal`` and ``issn``) have the same order;
    an author without ORCID iD has the text ``''`` there.  Authors and
    journals without a name are left out (a journal DataCite has by its ISSN only).
    '''
    authors = [author for author in citation.authors if author.label]
    journals = [journal for journal in citation.journal if journal.label]
    return {
        'title': single_line(citation.title or ''),
        'author': [single_line(author.label) for author in authors],
        'orcid': _unless_empty([author.orcid_id or '' for author in authors]),
        'journal': [single_line(journal.label) for journal in journals],
        'issn': _unless_empty([journal.issn or '' for journal in journals]),
        'volume': single_line(str(citation.volume or '')),
        'issue': single_line(str(citation.issue or '')),
        # DataCite's first and last page, either of which may be missing ("-", "12-")
        'pages': single_line(str(citation.page or '')).strip('-'),
        'year': (citation.date or '')[:4],
    }


def _unless_empty(texts):
    return texts if any(texts) else []
