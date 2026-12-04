'''What Wikidata's query service v2 (QLever) answers differently, read as before (#228).'''
from MaRDMO.components.publication.handlers import _has_data
from MaRDMO.workflow.entities import Cpu


def test_a_count_is_a_whole_number():
    rows = [{'qid': {'value': 'wikidata:Q1'}, 'cores': {'value': '6.0'}},
            {'qid': {'value': 'wikidata:Q2'}, 'cores': {'value': '8'}},
            {'qid': {'value': 'wikidata:Q3'}, 'cores': {'value': '2.5'}},
            {'qid': {'value': 'wikidata:Q4'}}]
    assert {key: cpu.cores for key, cpu in Cpu.from_query_batch(rows).items()} == {
        'wikidata:Q1': '6', 'wikidata:Q2': '8', 'wikidata:Q3': '2.5', 'wikidata:Q4': None}


def test_the_citation_row_with_the_publication_counts():
    '''Both graphs give a row for a selected publication; the one without it has no DOI and no label.'''
    empty = {'publication': {'value': 'x'}, 'label': {'value': 'No Label Provided!'}}
    assert not _has_data(empty)
    assert _has_data({**empty, 'doi': {'value': '10.1000/X'}})
    assert _has_data({'publication': {'value': 'x'}, 'label': {'value': 'A chapter'}})
