"""The names and descriptions of the pages: from the batch queries (#229) and from the selected text.

Since #229 the page of an item filled from the MaRDI Portal or Wikidata gets its name and
description from the batch query of its item (``?item_label``, ``?item_description``, in
English, else "mul"); before, they were split from the selected text, "Label (Description)
[source]".  This compares both with the item's own label and description, as the API gives
them (``wbgetentities``, English, else "mul"):

- ``query``: the first part of the batch query (the part that selects them; the other parts
  of a split portal query do not), filled in as MaRDMO fills it in, for 20 items of its kind;
- ``split``: the old way, the text MaRDMO builds from label and description
  (``item_text``), split again (``extract_parts``);
- ``written``: what MaRDMO writes since #229 (``name_pages``): the query's, else the
  fallback (here the split).

Items: on the portal 20 per query, drawn (seeded) from the items of its class, and one extra
sample of 20 items whose label ends with ")" (the case the text split must get right); on
Wikidata the 20 items of wdqs_v2.json per query; for quantities, whose sample there is of
lexemes (no labels), 20 quantities of physics (QUANTITIES).  Read-only: no project, no database; a pause
of 2 s before every request, the test user agent.  Run in the plugin's test environment:

    cd ~/Work/MaRDMO-Plugin
    QUESTIONNAIRE=~/Work/MaRDMO-Questionnaire/catalog \\
        pytest dev-tests/labels_from_queries.py --force-enable-socket -p no:cacheprovider -q -s

Writes results/labels-from-queries.json (OUT) and prints a table per query: items, rows,
query, split and written each equal to the API in label and description, and the differences.

Findings (2026-12-02, 37 samples, 685 items, 93 requests in 4 min): written equal to the API
for every item, in label and description; the query equal for every item it has a label for,
on the portal also for the 20 labels ending with ")".  Wikidata's main graph has no label for 9
of the 20 process-step samples (NIOSH methods): the graph split put them into the scholarly graph
(query-scholarly-next has them), so the fallback is written; the process-step dropdown searches
the portal only (NO_WIKIDATA).  The split equal everywhere (the "()" marker of #226).
"""
import json
import os
import random
import time
from collections import Counter
from pathlib import Path

import pytest
import requests

from MaRDMO.core.config import get_items, get_properties, get_url
from MaRDMO.core.ids import item_text
from MaRDMO.core.values import extract_parts
from MaRDMO.sources.sparql import get_sparql_query, get_sparql_query_optional, get_sparql_query_parts

HERE = Path(__file__).parent
SAMPLES = json.loads((HERE / 'wdqs_v2.json').read_text(encoding='utf-8'))['fill']
OUT = HERE / 'results' / os.environ.get('OUT', 'labels-from-queries.json')
AGENT = 'MaRDMO-tests (https://github.com/MaRDI4NFDI/MaRDMO-Plugin)'
PAUSE = 2
PER_QUERY = 20
REQUESTS = Counter()
random.seed(2026)

# The batch queries of the pages: (portal file, Wikidata file, the classes of its items on the portal)
QUERIES = [
    ('model/queries/model_mardi.sparql', 'model/queries/model_wikidata.sparql', ['mathematical model']),
    ('model/queries/model-basics_mardi.sparql', 'model/queries/model-basics_wikidata.sparql', ['mathematical model']),
    ('model/queries/formulation_mardi.sparql', 'model/queries/formulation_wikidata.sparql', ['formula']),
    ('model/queries/formulation-basics_mardi.sparql', 'model/queries/formulation-basics_wikidata.sparql',
     ['formula']),
    ('model/queries/quantity_mardi.sparql', 'model/queries/quantity_wikidata.sparql',
     ['quantity', 'kind of quantity']),
    ('model/queries/field_mardi.sparql', 'model/queries/field_wikidata.sparql', ['academic discipline']),
    ('model/queries/task_mardi.sparql', 'model/queries/task_wikidata.sparql', ['computational task']),
    ('model/queries/task-basics_mardi.sparql', 'model/queries/task-basics_wikidata.sparql', ['computational task']),
    ('model/queries/problem_mardi.sparql', 'model/queries/problem_wikidata.sparql', ['research problem']),
    ('model/queries/problem-basics_mardi.sparql', 'model/queries/problem-basics_wikidata.sparql',
     ['research problem']),
    ('algorithm/queries/problem_mardi.sparql', 'algorithm/queries/problem_wikidata.sparql', ['algorithmic task']),
    ('algorithm/queries/benchmark_mardi.sparql', 'algorithm/queries/benchmark_wikidata.sparql', ['benchmark']),
    ('components/fill/queries/algorithm_mardi.sparql', 'components/fill/queries/algorithm_wikidata.sparql',
     ['algorithm']),
    ('components/fill/queries/software_mardi.sparql', 'components/fill/queries/software_wikidata.sparql',
     ['software']),
    ('workflow/queries/workflow_mardi.sparql', 'workflow/queries/workflow_wikidata.sparql', ['research workflow']),
    ('workflow/queries/process_step_mardi.sparql', 'workflow/queries/process_step_wikidata.sparql',
     ['process step']),
    ('workflow/queries/data_set_mardi.sparql', 'workflow/queries/data_set_wikidata.sparql', ['data set']),
    ('workflow/queries/hardware_mardi.sparql', 'workflow/queries/hardware_wikidata.sparql', ['computer hardware']),
]
# Wikidata quantities (wdqs_v2.json has lexemes for them)
QUANTITIES = ['Q11379', 'Q11423', 'Q11465', 'Q11466', 'Q39552', 'Q11402', 'Q1111', 'Q11471', 'Q36253', 'Q11376',
              'Q41273', 'Q25342', 'Q29539', 'Q11652', 'Q29996', 'Q25428', 'Q45003', 'Q128709', 'Q161254', 'Q41364']
# The extra sample of labels ending with ")": the classes of MathModDB, asked with the model query
BRACKET_CLASSES = ['mathematical model', 'formula', 'quantity', 'kind of quantity', 'computational task',
                   'research problem', 'academic discipline']


def ask(endpoint, query):
    '''``(rows or None, seconds, error)`` of *query* at *endpoint*, sent as MaRDMO sends it (POST).'''
    time.sleep(PAUSE)
    REQUESTS[endpoint] += 1
    start = time.monotonic()
    try:
        response = requests.post(endpoint, data=query.encode('utf-8'), timeout=120, headers={
            'User-Agent': AGENT, 'Content-Type': 'application/sparql-query; charset=UTF-8',
            'Accept': 'application/sparql-results+json'})
        seconds = time.monotonic() - start
        if response.status_code != 200:
            return None, seconds, f'HTTP {response.status_code}: {response.text[:300]}'
        return response.json()['results']['bindings'], seconds, None
    except (requests.exceptions.RequestException, ValueError, KeyError) as error:
        return None, time.monotonic() - start, f'{type(error).__name__}: {str(error)[:300]}'


def own(source, qids):
    '''``{qid: (label, description)}`` from the API: English, else "mul"; ``''`` where there is none.'''
    found = {}
    for start in range(0, len(qids), 50):
        time.sleep(PAUSE)
        REQUESTS[get_url(source, 'api')] += 1
        response = requests.get(get_url(source, 'api'), timeout=60, headers={'User-Agent': AGENT}, params={
            'action': 'wbgetentities', 'ids': '|'.join(qids[start:start + 50]), 'props': 'labels|descriptions',
            'languages': 'en|mul', 'format': 'json'})
        response.raise_for_status()
        for qid, entity in response.json().get('entities', {}).items():
            def text(kind):
                values = entity.get(kind, {})
                return (values.get('en') or values.get('mul') or {}).get('value', '')
            found[qid] = (text('labels'), text('descriptions'))
    return found


def first_part(path, source):
    '''The query that selects the label and description: the first part of a split portal query, else the query.'''
    if source == 'mardi':
        parts = get_sparql_query_parts(path)
        return parts[0] if parts else get_sparql_query(path)
    return get_sparql_query_optional(path)


def portal_sample(classes, brackets=False):
    '''20 portal items of *classes* (seeded); with *brackets* only those whose label ends with ")".'''
    items, props = get_items(), get_properties()
    values = ' '.join(f'wd:{items[name]}' for name in classes)
    label = ('?item rdfs:label ?label . FILTER(LANG(?label) = "en" && STRENDS(?label, ")"))' if brackets else '')
    query = (f'SELECT DISTINCT ?item WHERE {{ VALUES ?class {{ {values} }} '
             f'?item wdt:{props["instance of"]} ?class . {label} }} LIMIT 2000')
    rows, _, error = ask(get_url('mardi', 'sparql'), query)
    assert rows is not None, error
    qids = sorted({row['item']['value'].rsplit('/', 1)[1] for row in rows})
    return sorted(random.sample(qids, min(PER_QUERY, len(qids))))


def compare(path, source, qids):
    '''The query's and the split's label and description of *qids*, each against the API's.'''
    query = first_part(path, source).format(' '.join(f'wd:{qid}' for qid in qids), **get_items(), **get_properties())
    rows, seconds, error = ask(get_url(source, 'sparql'), query)
    truth = own(source, qids)
    result = {'path': path, 'source': source, 'items': len(qids), 'seconds': round(seconds, 1), 'error': error,
              'rows': 0, 'query': Counter(), 'split': Counter(), 'written': Counter(), 'differences': []}
    if rows is None:
        return result
    by_qid = {row['qid']['value'].split(':', 1)[1]: row for row in rows if row.get('qid', {}).get('value')}
    result['rows'] = len(by_qid)
    for qid in qids:
        label, description = truth.get(qid, ('', ''))
        row = by_qid.get(qid, {})
        query_parts = (row.get('item_label', {}).get('value', ''), row.get('item_description', {}).get('value', ''))
        split = extract_parts(item_text(label, description, f'{source}:{qid}'))[:2]
        written = (query_parts[0] or split[0], query_parts[1] or split[1])
        for name, got in (('query', query_parts), ('split', split), ('written', written)):
            same = (got[0] == label, got[1] == description)
            result[name]['label'] += same[0]
            result[name]['description'] += same[1]
            if not all(same):
                result['differences'].append({'qid': qid, 'way': name, 'own': [label, description],
                                              'got': list(got), 'row': bool(row)})
    return result


def cases():
    '''``(path, source, sample)`` per query; *sample*: portal classes, Wikidata QIDs, ``None`` for the brackets.'''
    for portal, wikidata, classes in QUERIES:
        yield pytest.param(portal, 'mardi', classes, id=portal)
        if wikidata.endswith('quantity_wikidata.sparql'):
            yield pytest.param(wikidata, 'wikidata', QUANTITIES, id=wikidata)
        elif wikidata in SAMPLES:
            yield pytest.param(wikidata, 'wikidata', SAMPLES[wikidata]['qids'][:PER_QUERY], id=wikidata)
    yield pytest.param('model/queries/model_mardi.sparql', 'mardi', None, id='brackets')


@pytest.mark.parametrize('path, source, sample', list(cases()))
def test_labels(path, source, sample, report):
    if source == 'mardi':
        qids = portal_sample(BRACKET_CLASSES if sample is None else sample, brackets=sample is None)
    else:
        qids = sample
    result = compare(path, source, qids)
    if sample is None:
        result['path'] = 'brackets: ' + path
    report.append(result)


@pytest.fixture(scope='session')
def report():
    found = []
    yield found
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps({'results': found, 'requests': dict(REQUESTS)}, indent=1, ensure_ascii=False,
                              default=dict), encoding='utf-8')
    print(f"\n{'query':58} {'items':>5} {'rows':>4} {'query l/d':>9} {'split l/d':>9} {'written':>9} {'s':>5}")
    for result in found:
        print(f"{result['path'][:50] + ' ' + result['source'][:1]:58} {result['items']:5} {result['rows']:4} "
              f"{result['query']['label']:4}/{result['query']['description']:<4} "
              f"{result['split']['label']:4}/{result['split']['description']:<4} "
              f"{result['written']['label']:4}/{result['written']['description']:<4} {result['seconds']:5}"
              + (f"  ERROR {result['error'][:60]}" if result['error'] else ''))
    differences = [(result['path'], result['source'], d) for result in found for d in result['differences']]
    print(f'\n{len(differences)} differences:')
    for path, source, difference in differences:
        print(f"  {difference['way']:5} {source}:{difference['qid']} ({path.rsplit('/', 1)[-1]}): "
              f"own {difference['own']} got {difference['got']}{'' if difference['row'] else ' (no row)'}")
    print('requests:', dict(REQUESTS))
