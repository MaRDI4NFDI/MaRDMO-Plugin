'''The steps of the citation lookup: who is asked, in which order, and what is kept.

The MaRDI Portal and Wikidata are asked first, the services (Crossref,
DataCite, zbMATH, doi.org) only if neither has the publication; then ORCID
completes the authors, and the portal and Wikidata are asked for the authors
and the journal.  The sources are replaced here by prepared answers, so that
each way through the lookup is tried; :mod:`tests.db.test_citation_lookup`
has recorded ones.
'''
import copy
from types import SimpleNamespace

import pytest
import requests
from django.core.cache import cache

from MaRDMO.components.publication import utils
from MaRDMO.components.publication.entities import Author, Journal, Publication
from MaRDMO.core.config import get_options, get_url

DOI = '10.1000/STEPS'
GRAPHS = ('mardi', 'wikidata')
SERVICES = ('crossref', 'datacite', 'zbmath', 'doi')
SOURCES = GRAPHS + SERVICES
DOWN = requests.exceptions.ConnectionError('down')
UNKNOWN = SimpleNamespace(status_code=404)
UNREADABLE = SimpleNamespace(status_code=200, publication=None)


def author(label='Ada Lovelace', orcid=None, **more):
    return Author(**{'id': None, 'label': label, 'description': None, 'orcid_id': orcid, 'zbmath_id': None,
                     'wikidata_id': None, **more})


def journal(label='Journal of Steps', issn='1234-5678', identifier=None):
    return Journal(id=identifier, issn=issn, label=label, description='scientific journal')


def paper(label='A paper', authors=None, journals=None, reference=None):
    return Publication(label=label, title=label, reference=reference or {0: ['doi', DOI]},
                       authors=[author()] if authors is None else authors, journal=journals or [])


def has(publication):
    return SimpleNamespace(status_code=200, publication=publication)


class Sources:
    '''The answers of all sources, and the requests in their order (``asked``).

    ``mardi`` and ``wikidata``: a publication, ``[]`` (not known) or ``None``
    (did not answer).  The services: :func:`has`, ``UNKNOWN``, ``UNREADABLE``
    or ``DOWN``.  ``orcid``: ``{label: ORCID iD}``.  ``items``: the authors or
    journals found by a later request, ``{('authors', 'mardi'): text}``.
    '''

    def __init__(self, monkeypatch):
        self.asked, self.dois, self.queries, self.items, self.orcid = [], [], {}, {}, {}
        self.answers = {'mardi': [], 'wikidata': [], **dict.fromkeys(SERVICES, UNKNOWN)}
        self.urls = {get_url(graph, 'sparql'): graph for graph in GRAPHS}
        monkeypatch.setattr(utils, 'query_sparql_pool', self.graphs)
        monkeypatch.setattr(utils, 'query_sparql', self.graph)
        monkeypatch.setattr(utils, 'get_orcids', self.orcids)
        for source in SERVICES:
            monkeypatch.setattr(utils, f'get_{source}_data', lambda doi, source=source: self.service(source, doi))
            monkeypatch.setattr(Publication, f'from_{source}', lambda response: self.read(response))
        monkeypatch.setattr(Publication, 'from_query', lambda rows: self.read(rows[0]))

    @staticmethod
    def read(response):
        if response.publication is None:
            raise ValueError('not the expected answer')
        return copy.deepcopy(response.publication)

    def graphs(self, queries):
        assert all(strict is True for _query, _url, strict in queries.values())
        assert {source: self.urls[url] for source, (_query, url, _strict) in queries.items()} == {
            'mardi': 'mardi', 'wikidata': 'wikidata'}
        self.asked.append('graphs')
        return {source: self.answers[source] for source in queries}

    def service(self, source, doi):
        self.asked.append(source)
        self.dois.append(doi)
        return self.answers[source]

    def orcids(self, doi):
        self.asked.append('orcid')
        self.dois.append(doi)
        if isinstance(self.orcid, Exception):
            raise self.orcid
        entries = [{'given-names': name.split()[0], 'family-names': name.split()[1], 'credit-name': name,
                    'orcid-id': orcid} for name, orcid in self.orcid.items()]
        return SimpleNamespace(status_code=200, json=lambda: {'expanded-result': entries})

    def graph(self, query, url):
        kind = 'authors' if 'author_info' in query else 'journal'
        asked = (kind, self.urls[url])
        self.asked.append(asked)
        self.queries[asked] = query
        found = self.items.get(asked)
        if isinstance(found, Exception):
            raise found
        return [{('author_info' if kind == 'authors' else 'journal_info'): {'value': found}}] if found else []

    def steps(self):
        '''The requests in their order, those to the services (asked at the same time) as one.'''
        steps = []
        for asked in self.asked:
            step = 'services' if asked in SERVICES else asked
            if step != 'services' or step not in steps:
                steps.append(step)
        return steps


AUTHORS = [('authors', 'wikidata'), ('authors', 'mardi')]
JOURNAL = [('journal', 'wikidata'), ('journal', 'mardi')]


@pytest.fixture
def sources(monkeypatch):
    cache.clear()
    yield Sources(monkeypatch)
    cache.clear()


def known(citations):
    return [source for source in SOURCES if citations.get(source)]


def is_kept(sources):
    '''Whether the next lookup of the DOI asks nobody.'''
    before = len(sources.asked)
    utils.get_citation(DOI)
    return len(sources.asked) == before


# Who is asked, in which order

def test_a_publication_on_the_portal_asks_nobody_else(sources):
    sources.answers.update(mardi=[has(paper(journals=[journal()]))], wikidata=[has(paper('Theirs'))],
                           crossref=has(paper()))
    citations = utils.get_citation(DOI)
    assert sources.asked == ['graphs']
    assert list(citations) == ['mardi', 'wikidata']
    assert citations['wikidata'].label == 'Theirs' and citations['mardi'].authors[0].orcid_id is None


def test_the_portal_s_publication_keeps_a_journal_without_name(sources):
    sources.answers['mardi'] = [has(paper(journals=[journal(label=None)]))]
    assert len(utils.get_citation(DOI)['mardi'].journal) == 1


def test_a_publication_on_wikidata_asks_no_service(sources):
    sources.answers.update(wikidata=[has(paper(journals=[journal()]))], crossref=has(paper()))
    citations = utils.get_citation(DOI)
    assert sources.asked == ['graphs', 'orcid', *AUTHORS, *JOURNAL]
    assert list(citations) == ['mardi', 'wikidata', 'orcid'] and citations['mardi'] is None


def test_a_publication_neither_has_asks_all_services(sources):
    sources.answers.update(crossref=has(paper(journals=[journal()])), doi=has(paper('Another')))
    citations = utils.get_citation(DOI)
    assert sources.steps() == ['graphs', 'services', 'orcid', *AUTHORS, *JOURNAL]
    assert sorted(sources.asked[1:5]) == sorted(SERVICES) and set(sources.dois) == {DOI}
    assert list(citations) == [*SOURCES, 'orcid'] and known(citations) == ['crossref', 'doi']


def test_nobody_is_asked_for_the_authors_of_nothing(sources):
    citations = utils.get_citation(DOI)
    assert sources.steps() == ['graphs', 'services', 'orcid']
    assert citations == {**dict.fromkeys(SOURCES), 'orcid': {}}


def test_without_authors_and_journal_nobody_is_asked_for_them(sources):
    sources.answers['crossref'] = has(paper(authors=[]))
    utils.get_citation(DOI)
    assert sources.steps() == ['graphs', 'services', 'orcid']


def test_a_journal_without_issn_is_looked_up_by_its_wikidata_item_only(sources):
    sources.answers['wikidata'] = [has(paper(journals=[journal(issn=None, identifier='wikidata:Q7')]))]
    utils.get_citation(DOI)
    assert sources.asked[-2:] == JOURNAL and '"Q7"' in sources.queries[JOURNAL[0]]
    cache.clear()
    sources.asked.clear()
    sources.answers['wikidata'] = [has(paper(journals=[journal(issn=None)]))]
    utils.get_citation(DOI)
    assert sources.asked == ['graphs', 'orcid', *AUTHORS]


# Which answers count

def test_a_graph_s_unreadable_answer_counts_as_not_known(sources):
    sources.answers.update(mardi=[UNREADABLE], wikidata=[UNREADABLE], crossref=has(paper()))
    citations = utils.get_citation(DOI)
    assert known(citations) == ['crossref']
    # They answered: the result is kept
    assert utils.unanswered_sources('doi', DOI) == [] and is_kept(sources)


def test_a_service_s_unreadable_answer_leaves_the_others(sources):
    sources.answers.update(crossref=UNREADABLE, datacite=has(paper('DataCite')), zbmath=UNREADABLE)
    assert known(utils.get_citation(DOI)) == ['datacite']
    assert utils.unanswered_sources('doi', DOI) == []


def test_a_source_without_title_counts_only_if_none_has_one(sources):
    sources.answers.update(crossref=has(paper(label=None)), zbmath=has(paper('zbMATH')))
    assert known(utils.get_citation(DOI)) == ['zbmath']


def test_the_first_of_the_sources_without_title_is_used(sources):
    sources.answers.update(datacite=has(paper(label=None, authors=[author('Emmy Noether')])),
                           zbmath=has(paper(label=None)))
    citations = utils.get_citation(DOI)
    assert known(citations) == ['datacite'] and citations['datacite'].authors[0].label == 'Emmy Noether'


def test_a_source_with_neither_title_nor_identifier_knows_nothing(sources):
    sources.answers['crossref'] = has(Publication(authors=[author()]))
    assert known(utils.get_citation(DOI)) == []


# What is kept, and who did not answer

@pytest.mark.parametrize('answers, kept, unanswered', [
    ({'mardi': [has(paper())]}, True, []),
    ({'wikidata': [has(paper())]}, True, []),
    ({'crossref': has(paper())}, True, []),
    # Nothing found: asked again next time
    ({}, False, []),
    # A graph that did not answer may know it
    ({'mardi': None, 'crossref': has(paper())}, False, ['mardi']),
    ({'wikidata': None, 'crossref': has(paper())}, False, ['wikidata']),
    ({'mardi': [has(paper())], 'wikidata': None}, False, ['wikidata']),
    ({'mardi': None, 'wikidata': [has(paper())]}, False, ['mardi']),
    # A service that did not answer does not matter once another one knows it
    ({'crossref': has(paper()), 'zbmath': DOWN}, True, ['zbmath']),
    ({'crossref': DOWN, 'doi': SimpleNamespace(status_code=503)}, False, ['crossref', 'doi']),
    ({'datacite': None}, False, ['datacite']),
    ({'mardi': None, 'wikidata': None, 'crossref': DOWN}, False, ['crossref', 'mardi', 'wikidata']),
])
def test_what_is_kept_and_who_did_not_answer(sources, answers, kept, unanswered):
    sources.answers.update(answers)
    utils.get_citation(DOI)
    assert utils.unanswered_sources('doi', DOI) == unanswered
    assert is_kept(sources) is kept


# ORCID iDs, authors and journal

def test_orcid_completes_the_authors_of_the_source_that_is_used(sources):
    sources.answers.update(crossref=has(paper(authors=[author(), author('Emmy Noether', '0000-0000-0000-0009')])),
                           datacite=has(paper()))
    sources.orcid = {'Ada Lovelace': '0000-0000-0000-0001', 'Emmy Noether': '0000-0000-0000-0002'}
    citations = utils.get_citation(DOI)
    assert [a.orcid_id for a in citations['crossref'].authors] == ['0000-0000-0000-0001', '0000-0000-0000-0009']
    assert citations['datacite'].authors[0].orcid_id is None
    assert sorted(citations['orcid']) == [0, 1]
    # The authors are looked up by the iDs ORCID added
    assert '"0000-0000-0000-0001" "0000-0000-0000-0009"' in sources.queries[AUTHORS[0]]


def test_orcid_is_optional(sources):
    sources.answers['crossref'] = has(paper(journals=[journal()]))
    sources.orcid = ValueError('not JSON')
    citations = utils.get_citation(DOI)
    assert citations['orcid'] == {} and citations['crossref'].authors[0].label == 'Ada Lovelace'
    assert sources.steps()[-4:] == [*AUTHORS, *JOURNAL] and is_kept(sources)


def test_authors_and_journal_get_the_items_of_the_portal_or_wikidata(sources):
    sources.answers['crossref'] = has(paper(authors=[author(orcid='0000-0000-0000-0001')],
                                            journals=[journal(label=None)]))
    sources.items = {('authors', 'wikidata'): 'Q5 <|> Ada L. <|> mathematician <|> 0000-0000-0000-0001 <|>  <|> ',
                     ('authors', 'mardi'): 'Q55 <|> Ada <|> author <|>  <|>  <|> Q5',
                     ('journal', 'wikidata'): 'Q6 <|> J. Steps <|> journal <|> 1234-5678 <|> '}
    citation = utils.get_citation(DOI)['crossref']
    assert [a.id for a in citation.authors] == ['mardi:Q55']
    assert [(j.id, j.label) for j in citation.journal] == [('wikidata:Q6', 'J. Steps')]


def test_a_journal_without_name_nobody_has_is_left_out(sources):
    sources.answers['crossref'] = has(paper(journals=[journal(label=None), journal()]))
    assert [j.label for j in utils.get_citation(DOI)['crossref'].journal] == ['Journal of Steps']


def test_a_failed_request_for_the_authors_leaves_the_journal_and_the_citation(sources):
    sources.answers['crossref'] = has(paper(journals=[journal()]))
    sources.items = {AUTHORS[0]: ValueError('not the expected answer'),
                     ('journal', 'mardi'): 'Q66 <|> Steps <|> journal <|> 1234-5678 <|> '}
    citation = utils.get_citation(DOI)['crossref']
    assert citation.authors[0].label == 'Ada Lovelace' and citation.journal[0].id == 'mardi:Q66'
    assert is_kept(sources)


# A zbMATH number

def test_a_zbmath_document_without_doi_asks_for_its_authors_and_journal_not_orcid(sources, monkeypatch):
    document = paper(reference={0: [get_options()['ZBMATH_DE'], '7000289']}, journals=[journal()])
    monkeypatch.setattr(utils, 'get_zbmath_document', lambda number: has(document))
    citations = utils.zbmath_citation('7000289')
    assert sources.asked == [*AUTHORS, *JOURNAL]
    assert list(citations) == [*SOURCES, 'orcid'] and known(citations) == ['zbmath'] and citations['orcid'] == {}
    sources.asked.clear()
    assert known(utils.zbmath_citation('7000289')) == ['zbmath'] and sources.asked == []
