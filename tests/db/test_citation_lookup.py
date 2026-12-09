'''The citation of a DOI, from the first source that knows it (#158).

The background lookup of a new publication and the preview ask the MaRDI
Portal and Wikidata first, then Crossref, DataCite, zbMATH and doi.org, and
complete the authors with ORCID; the first source that knows the
publication gives its citation (``best_citation``).  The answers of all
sources were recorded (``citation_lookup``).
'''
import pytest
import requests
from django.core.cache import cache

import MaRDMO.components.publication.utils as utils
from MaRDMO.components.publication.utils import get_citation, unanswered_sources
from MaRDMO.components.publication.worker import best_citation

DIJKSTRA = '10.1007/BF01386390'                 # on the portal and on Wikidata
SEG1D = '10.21105/JOSS.02404'                   # on Wikidata, not on the portal
NEW = '10.21105/JOSS.08200'                     # a JOSS article of 2025: only Crossref and doi.org
NOWHERE = '10.9999/MARDMO.TESTS.NOWHERE'
# A chapter on Wikidata (Q104436429), in its main graph, not in the graph of scholarly articles (#228)
CHAPTER = '10.2973/ODP.PROC.SR.199.202.2005'
# On Wikidata with two authors as names only (Q40923322)
HEROIN_REVISITED = '10.1093/OXFORDJOURNALS.EPIREV.A036186'


@pytest.fixture(autouse=True)
def recorded(portal):
    cache.clear()
    portal('citation_lookup')
    yield
    cache.clear()


def known(citations):
    return sorted(source for source, publication in citations.items() if publication and source != 'orcid')


def test_a_publication_on_the_portal():
    citations = get_citation(DIJKSTRA)
    # Both are asked at once; the portal's citation is the one used
    assert known(citations) == ['mardi', 'wikidata']
    assert best_citation(citations).id == 'mardi:Q78129'


def test_a_publication_on_wikidata():
    citations = get_citation(SEG1D)
    assert known(citations) == ['wikidata']
    assert best_citation(citations).id == 'wikidata:Q106245557'


@pytest.mark.parametrize('doi, authors', [
    (SEG1D, ['Mathew Schwartz', 'Todd C. Pataky', 'Cyril Donnelly']),
    (HEROIN_REVISITED, ['Hughes PH', 'Rieche O']),
])
def test_the_authors_of_a_wikidata_publication_are_in_the_order_of_their_series_ordinals(doi, authors):
    '''Items and names alike; as Crossref and the publication have them (#264).'''
    assert [author.label for author in get_citation(doi)['wikidata'].authors] == authors


def test_a_publication_in_wikidatas_main_graph():
    citations = get_citation(CHAPTER)
    assert 'wikidata' in known(citations)
    citation = citations['wikidata']
    assert citation.id == 'wikidata:Q104436429' and citation.entrytype == 'chapter'
    assert citation.label.startswith('Silicoflagellates Recovered from the Deep Sea')


def test_wikidatas_labels_are_read_without_the_label_service():
    '''Entry type and journal have their labels (#228: the label service gave none on v2).'''
    citation = get_citation(SEG1D)['wikidata']
    assert citation.entrytype == 'scholarly article'
    assert [journal.label for journal in citation.journal] == ['Journal of Open Source Software']


def test_a_publication_only_crossref_and_doi_org_know():
    citations = get_citation(NEW)
    assert known(citations) == ['crossref', 'doi']
    citation = best_citation(citations)
    assert citation is citations['crossref'] and citation.title and citation.authors


def test_a_doi_no_source_knows():
    citations = get_citation(NOWHERE)
    assert known(citations) == [] and best_citation(citations) is None
    # Every source answered: the check can say that none knows it (#277)
    assert unanswered_sources('doi', NOWHERE) == []


def test_sources_that_did_not_answer_are_remembered(monkeypatch):
    '''As during the DataCite outages of the paper check (#277): nothing found, and not cached.'''
    down = lambda doi: requests.exceptions.ConnectionError('down')  # noqa: E731
    monkeypatch.setattr(utils, 'get_datacite_data', down)
    monkeypatch.setattr(utils, 'get_doi_data', down)
    citations = get_citation(NOWHERE)
    assert best_citation(citations) is None
    assert unanswered_sources('doi', NOWHERE) == ['datacite', 'doi']


def test_a_doi_with_a_quotation_mark_is_a_valid_sparql_string(monkeypatch):
    class Asked(Exception):
        pass
    queries = []

    def ask(sources):
        queries.extend(query for query, _, _ in sources.values())
        raise Asked
    monkeypatch.setattr('MaRDMO.components.publication.utils.query_sparql_pool', ask)
    with pytest.raises(Asked):
        get_citation('10.1000/A"B\\C')
    assert len(queries) == 2 and all('"10.1000/A\\"B\\\\C"' in query for query in queries)
