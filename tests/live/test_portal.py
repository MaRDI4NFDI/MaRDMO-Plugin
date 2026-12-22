'''Read-only check of the MaRDI Portal and Wikidata: do they still answer as recorded? (#93)

The recordings (tests/support/recordings.py) hold the requests MaRDMO sends: entity
searches, SPARQL queries, TeX checks, the citation services.  Each is sent again, with a pause
before it (PAUSES: longer for the SPARQL services, which limit their rate), and its answer is
compared with the recorded one by structure, not by value, so that ordinary edits on the portal
do not count:

- the same status code;
- the keys of every recorded object are still there, except in maps whose keys are data
  (search hits by page ID, statements by property ID): there a map with entries still has entries;
- a list with entries (search hits, SPARQL rows) still has entries;
- the same SPARQL result variables, and the same result of a TeX check.

A recorded error that now succeeds is not a failure but a note: record
again.  An answer "too many requests", "unavailable" or a timeout
(RETRY_STATUS), and a request without any answer (a read timeout, a broken
connection: NoAnswer), is sent again after the service's Retry-After or
WAITS; if it stays, the request is not checked but noted.  Only a service
that answers none of its requests that way fails
(test_every_service_answered).
The dropdown searches, which the tests replace, are run live too.
Only reading requests are sent (READ_ONLY)::

    LIVE=1 pytest tests/live --force-enable-socket

LIVE_REPORT=<file> writes what changed as Markdown (the nightly workflow
puts it in the run's summary and its issue; it runs the failed tests once
more after a pause and reports only what fails twice).
'''
import json
import os
import time

import pytest
import requests

import MaRDMO.sources.portal as portal_api
import MaRDMO.sources.wikibase as wikibase
from MaRDMO.core.constants import TEX_CHECK_URL, WIKIDATA
from MaRDMO.core.config import get_items, get_url
from tests.support.recordings import FOLDER, REAL_REQUEST

pytestmark = pytest.mark.skipif(os.environ.get('LIVE') != '1', reason='live check: LIVE=1 (see module docstring)')

# Seconds before each request, by host; the SPARQL services limit their rate
PAUSE = 1
PAUSES = {'qlever.dev': 10, 'query.portal.mardi4nfdi.de': 2, 'query-next.wikidata.org': 2}
# Answers sent again after a pause (or the answer's Retry-After, at most MAX_WAIT): WAITS.
# 500: Wikidata's answer to a query that ran into its time limit (a broken query gets 400)
RETRY_STATUS = (429, 500, 502, 503, 504)
WAITS = (30, 120)
MAX_WAIT = 300
# Keys of these maps are data (page IDs of search hits, property IDs of statements)
DATA_KEYS = ('/query/pages', '/claims')
API_ACTIONS = {'wbsearchentities', 'wbgetentities', 'query'}
# Problems and notes of this run, for LIVE_REPORT (tests/live/conftest.py)
REPORT = {'problems': [], 'notes': []}
# Per host: requests answered and requests not checked (RETRY_STATUS to the end)
ANSWERED, UNCHECKED = {}, {}


def recorded():
    '''Every recorded request once: [(recording, entry)].'''
    entries = {}
    for path in sorted(FOLDER.glob('*.json')):
        for entry in json.loads(path.read_text(encoding='utf-8')):
            entries.setdefault(entry['key'], (path.stem, entry))
    return list(entries.values())


def read_only(url, request):
    '''Whether *request* to *url* only reads: searches, SPARQL queries, TeX checks, citation services.

    The wiki APIs (``api.php``) only with reading actions; other GET requests
    (Crossref, DataCite, doi.org, zbMATH, ORCID) read; POST only to SPARQL
    (including QLever's Wikidata endpoint, which has no ``/sparql``) and the
    TeX check.
    '''
    if request['method'] == 'GET':
        if url.endswith('/api.php'):
            return request['params'].get('action') in API_ACTIONS
        return '/rest.php/wikibase/' not in url
    return url.endswith('/sparql') or url in (TEX_CHECK_URL, WIKIDATA['qlever'])


def host(url):
    return url.split('/')[2]


class NoAnswer:
    '''What :func:`send` returns for a request without answer: a timeout or a broken connection.'''
    status_code = None
    headers = {}

    def __init__(self, error):
        self.error = error


def again(response):
    '''Whether *response* is sent again (and, at the end, not checked): RETRY_STATUS or no answer at all.'''
    return isinstance(response, NoAnswer) or response.status_code in RETRY_STATUS


def send(request, url):
    '''Send *request* again; an answer with RETRY_STATUS, or none, once more after each of WAITS.'''
    data = request['data'].encode('utf-8') if isinstance(request['data'], str) else request['data']
    for wait in (*WAITS, None):
        try:
            response = REAL_REQUEST(requests.Session(), request['method'], url, params=request['params'] or None,
                                    data=data, headers=request.get('headers') or {}, timeout=60)
        except (requests.Timeout, requests.ConnectionError) as error:
            response = NoAnswer(error)
        if wait is None or not again(response):
            return response
        retry_after = response.headers.get('Retry-After', '')
        time.sleep(min(max(wait, int(retry_after) if retry_after.isdigit() else 0), MAX_WAIT))
    return response


def compare(recorded_value, live_value, path=''):
    '''What changed in the structure of *live_value* against *recorded_value*.'''
    if isinstance(recorded_value, dict):
        if not isinstance(live_value, dict):
            return [f'{path or "/"}: an object became {type(live_value).__name__}']
        if path.endswith(DATA_KEYS):
            return compare_map(recorded_value, live_value, path)
        problems = []
        for name, value in recorded_value.items():
            if name not in live_value:
                problems.append(f'{path}/{name}: missing')
            elif name == 'vars' and path == '/head':
                if value != live_value[name]:
                    problems.append(f'/head/vars: {value} -> {live_value[name]}')
            elif name == 'success':
                if value != live_value[name]:
                    problems.append(f'{path}/success: {value} -> {live_value[name]}')
            else:
                problems += compare(value, live_value[name], f'{path}/{name}')
        return problems
    if isinstance(recorded_value, list):
        if not isinstance(live_value, list):
            return [f'{path}: a list became {type(live_value).__name__}']
        if recorded_value and not live_value:
            return [f'{path}: no entries any more ({len(recorded_value)} recorded)']
    return []


def compare_map(recorded_value, live_value, path):
    '''Compare a map whose keys are data: entries still there, each like a recorded one.'''
    if recorded_value and not live_value:
        return [f'{path}: no entries any more ({len(recorded_value)} recorded)']
    pairs = [(recorded_value[name], live_value[name], name) for name in recorded_value if name in live_value]
    if not pairs and recorded_value:
        pairs = [(next(iter(recorded_value.values())), value, name) for name, value in list(live_value.items())[:1]]
    problems = []
    for recorded_entry, live_entry, name in pairs:
        problems += compare(recorded_entry, live_entry, f'{path}/{name}')
    return problems


def describe(recording, entry):
    request = entry['request']
    url = entry['url']
    what = (request['params'].get('action') or ('SPARQL' if url.endswith('/sparql') else None)
            or ('TeX check' if url == TEX_CHECK_URL else url.split('/')[2]))
    detail = (request['params'].get('search') or request['params'].get('ids') or str(request['data'] or '')[:80]
              or url.split('/', 3)[-1][:80])
    return f'{recording}: {what} {detail!r}'


@pytest.mark.parametrize('recording, entry', [pytest.param(recording, entry, id=f'{recording}-{index}')
                                              for index, (recording, entry) in enumerate(recorded())])
def test_the_portal_answers_as_recorded(recording, entry):
    assert 'request' in entry, f'{recording}: recorded without the request; record again (tests/support/recordings.py)'
    request, url = entry['request'], entry['url']
    assert read_only(url, request), f'{describe(recording, entry)}: not a reading request, not sent'
    time.sleep(PAUSES.get(host(url), PAUSE))
    response = send(request, url)
    if again(response) and response.status_code != entry['status']:
        answer = (f'no answer ({type(response.error).__name__})' if isinstance(response, NoAnswer)
                  else f'answered {response.status_code}')
        UNCHECKED[host(url)] = UNCHECKED.get(host(url), 0) + 1
        REPORT['notes'].append(f'{describe(recording, entry)}: not checked, {answer} also after {len(WAITS)} retries')
        pytest.skip(answer)
    ANSWERED[host(url)] = ANSWERED.get(host(url), 0) + 1
    if response.status_code != entry['status']:
        if entry['status'] >= 400 and response.status_code == 200:
            REPORT['notes'].append(f'{describe(recording, entry)}: now answers (was {entry["status"]}); '
                                   'record again')
            return
        problems = [f'status {entry["status"]} -> {response.status_code}']
    elif entry['status'] >= 400:
        return
    else:
        try:
            problems = compare(json.loads(entry['body']), response.json())
        except ValueError:
            problems = ['the answer is not JSON any more']
    if problems:
        REPORT['problems'].append(f'{describe(recording, entry)}: ' + '; '.join(problems))
    assert not problems, problems


def test_every_service_answered():
    '''A service that answered none of its requests (only RETRY_STATUS or no answer) is down or blocks us.'''
    silent = sorted(name for name in UNCHECKED if not ANSWERED.get(name))
    if silent:
        REPORT['problems'].append('no answer at all from ' + ', '.join(silent))
    assert not silent, silent


# The dropdown searches the provider tests replace: (search, item classes)
SEARCHES = [('concentration', ['quantity', 'kind of quantity']), ('euler', ['algorithm']), ('pyt', ['software'])]


@pytest.mark.parametrize('search, classes', SEARCHES, ids=[search for search, _ in SEARCHES])
def test_the_dropdown_searches_find_items(search, classes):
    items = get_items()
    time.sleep(PAUSE)
    mardi = portal_api.query_api_per_class(search, [items[name] for name in classes], raise_errors=True)
    time.sleep(PAUSE)
    wikidata = wikibase.query_api(get_url('wikidata', 'api'), search, raise_errors=True)
    problems = []
    if not mardi or not all(option['id'].startswith('mardi:Q') and option['text'] for option in mardi):
        problems.append(f'MaRDI Portal: {mardi[:2]}')
    if not wikidata or not all({'id', 'display'} <= hit.keys() for hit in wikidata):
        problems.append(f'Wikidata: {wikidata[:2]}')
    if problems:
        REPORT['problems'].append(f'dropdown search {search!r}: ' + '; '.join(problems))
    assert not problems, problems
