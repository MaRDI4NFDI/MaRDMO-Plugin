'''The live check compares answers by structure, and sends only reading requests (tests/live, #93).'''
from MaRDMO.core.constants import TEX_CHECK_URL, WIKIDATA
from unittest.mock import patch

import tests.live.test_portal as live
from tests.live.test_portal import compare, read_only, recorded

API = 'https://portal.mardi4nfdi.de/w/api.php'


def test_values_may_change_keys_may_not():
    recorded_answer = {'search': [{'id': 'Q1', 'label': 'alpha'}], 'success': 1}
    assert compare(recorded_answer, {'search': [{'id': 'Q2'}, {'id': 'Q3'}], 'success': 1, 'new': 0}) == []
    assert compare(recorded_answer, {'search': [{'id': 'Q2'}]}) == ['/success: missing']


def test_hits_and_rows_may_not_disappear():
    assert compare({'search': [{'id': 'Q1'}]}, {'search': []}) == ['/search: no entries any more (1 recorded)']
    assert compare({'search': []}, {'search': [{'id': 'Q1'}]}) == []


def test_keys_that_are_data_may_change():
    '''Search hits by page ID and statements by property ID change with the portal's data.'''
    pages = {'query': {'pages': {'14622595': {'title': 'Item:Q1', 'pageid': 1}}}}
    assert compare(pages, {'query': {'pages': {'7': {'title': 'Item:Q7', 'pageid': 7}}}}) == []
    assert compare(pages, {'query': {'pages': {'7': {'pageid': 7}}}}) == ['/query/pages/7/title: missing']
    assert compare(pages, {'query': {'pages': {}}}) == ['/query/pages: no entries any more (1 recorded)']
    claims = {'entities': {'Q1': {'claims': {'P1684': [{'mainsnak': {}}], 'P31': [{'mainsnak': {}}]}}}}
    assert compare(claims, {'entities': {'Q1': {'claims': {'P1655': [{'mainsnak': {}}],
                                                           'P31': [{'mainsnak': {}}]}}}}) == []
    assert compare(claims, {'entities': {'Q1': {'claims': {}}}}) == [
        '/entities/Q1/claims: no entries any more (2 recorded)']
    assert compare(claims, {'entities': {}}) == ['/entities/Q1: missing']


class Answer:
    def __init__(self, status, retry_after=None):
        self.status_code, self.headers = status, ({'Retry-After': retry_after} if retry_after else {})


def test_too_many_requests_are_sent_again():
    answers = iter([Answer(429, '45'), Answer(503), Answer(200)])
    request = {'method': 'POST', 'params': {}, 'data': 'q', 'headers': {}}
    with patch.object(live, 'REAL_REQUEST', lambda *args, **kwargs: next(answers)), \
            patch.object(live.time, 'sleep') as sleep:
        assert live.send(request, 'https://qlever.dev/api/wikidata').status_code == 200
    assert [call.args[0] for call in sleep.call_args_list] == [45, 120]


def test_sparql_variables_and_tex_results_are_compared():
    sparql = {'head': {'vars': ['id', 'qid']}, 'results': {'bindings': [{'id': {}}]}}
    assert compare(sparql, {'head': {'vars': ['id']}, 'results': {'bindings': [{'id': {}}]}}) == [
        "/head/vars: ['id', 'qid'] -> ['id']"]
    assert compare({'success': True, 'checked': 'A_{m}'}, {'success': False, 'checked': ''}) == [
        '/success: True -> False']


def test_only_reading_requests_are_sent():
    assert read_only(API, {'method': 'GET', 'params': {'action': 'wbsearchentities'}, 'data': None})
    assert read_only('https://query.portal.mardi4nfdi.de/sparql', {'method': 'POST', 'params': {}, 'data': 'q'})
    assert read_only(TEX_CHECK_URL, {'method': 'POST', 'params': {}, 'data': {'q': 'x'}})
    assert read_only(WIKIDATA['qlever'], {'method': 'POST', 'params': {}, 'data': 'q'})
    assert not read_only('https://qlever.dev/api/other', {'method': 'POST', 'params': {}, 'data': 'q'})
    assert not read_only(API, {'method': 'POST', 'params': {'action': 'wbeditentity'}, 'data': {}})
    assert not read_only(API, {'method': 'GET', 'params': {'action': 'wbeditentity'}, 'data': None})
    assert read_only('https://api.crossref.org/works/10.1/x', {'method': 'GET', 'params': {}, 'data': None})
    assert not read_only('https://api.crossref.org/works', {'method': 'POST', 'params': {}, 'data': {}})
    assert not read_only('https://portal.mardi4nfdi.de/w/rest.php/wikibase/v1/entities/items',
                         {'method': 'GET', 'params': {}, 'data': None})


def test_every_recorded_request_is_kept_and_reading():
    '''Recorded with the request as sent (tests/support/recordings.py), and nothing that writes.'''
    entries = recorded()
    assert entries and all('request' in entry and read_only(entry['url'], entry['request'])
                           for _, entry in entries)


def test_sparql_queries_are_kept_with_their_content_type():
    '''Sent without it, the query service answers 405.'''
    queries = [entry['request'] for _, entry in recorded()
               if entry['url'].endswith('/sparql') or entry['url'] == WIKIDATA['qlever']]
    assert queries and all(request['headers'].get('Content-Type', '').startswith('application/sparql-query')
                           for request in queries)
