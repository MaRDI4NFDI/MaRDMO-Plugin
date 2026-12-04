"""MaRDMO's Wikidata queries on the old (Blazegraph, v1) and the new query service (QLever, v2).

Wikidata's query service moves to QLever: query-next.wikidata.org (main graph) and
query-scholarly-next.wikidata.org (scholarly articles); Blazegraph may degrade from
February 2027 and is to be switched off around June 2027.  This runs MaRDMO's own
queries, filled in as MaRDMO fills them in, against both and compares the rows.  Read-only,
a pause of 2 s before every request.  Run in the plugin's test environment:

    cd ~/Work/MaRDMO-Plugin
    QUESTIONNAIRE=~/Work/MaRDMO-Questionnaire/catalog \\
        pytest dev-tests/wdqs_v2.py --force-enable-socket -p no:cacheprovider -q -s

The samples are wdqs_v2.json (wdqs_v2_samples.py).  Parts (environment PARTS, default all):

- ``fill``: the 19 Wikidata queries of the fill-in, each with 20 items of its kind;
- ``publication``: the DOI lookup (``full_doi_wikidata``, which reaches the scholarly graph
  by federation: v1 ``SERVICE wdsubgraph:scholarly_articles``, v2 the scholarly endpoint's
  address, the only form v2 allows) for 50 DOIs; for those found, the author and journal
  queries; for those not found, whether Wikidata's main graph has the DOI;
- ``citations``: the citation rows of publications selected from Wikidata (``doi_from_wikidata``,
  ``_query_citations``): the 50 sample publications by their QIDs, in one batch as MaRDMO sends it;
- ``classes``: the dropdowns' class check (#170) for the Wikidata hits of 10 search terms per
  kind: QLever's public instance (qlever.dev), v2, v1 (with its hint); the noise check of
  research problems in both variants on v2 (the main graph does not have scholarly articles).

This is the spike of #228: it ran on MaRDMO's queries of before the move (results/
wdqs-v2*.json).  Since #228 MaRDMO's queries are the v2 ones (labels without the
label service, both graphs in the publication queries); the publication part, which
fills full_doi_wikidata.sparql with a DOI only, needs that version (git show
764c735:MaRDMO/components/publication/queries/full_doi_wikidata.sparql).

Findings: errors, rows only in one of them, and the times.  Writes results/wdqs-v2.json and
prints a table per part.
"""
import json
import os
import time
from collections import Counter
from pathlib import Path

import pytest
import requests

import dataclasses
import importlib

from MaRDMO.components.fill.base import _values_clause
from MaRDMO.components.publication.entities import Publication
from MaRDMO.core.config import get_items, get_properties, get_url
from MaRDMO.core.constants import WIKIDATA
from MaRDMO.core.searches import WIKIDATA_NOISE, WIKIDATA_ROOTS
from MaRDMO.components.dropdowns import WIKIDATA_FILTERED_HITS
from MaRDMO.sources.sparql import get_sparql_query, get_sparql_query_optional
from MaRDMO.sources.wikibase import query_api
from MaRDMO.sources.wikidata import PREFIXES, query_noise, query_roots

HERE = Path(__file__).parent
SAMPLES = json.loads((HERE / 'wdqs_v2.json').read_text(encoding='utf-8'))
OUT = HERE / 'results' / os.environ.get('OUT', 'wdqs-v2.json')
AGENT = 'MaRDMO-tests (https://github.com/MaRDI4NFDI/MaRDMO-Plugin)'
PAUSE = 2
V1 = 'https://query-main.wikidata.org/sparql'     # Blazegraph, until mid-2027
V2 = 'https://query-next.wikidata.org/sparql'
V2_SCHOLARLY = 'https://query-scholarly-next.wikidata.org/sparql'
QLEVER = WIKIDATA['qlever']
PARTS = os.environ.get('PARTS', 'fill,publication,citations,classes').split(',')
REQUESTS = Counter()


def for_v2(query):
    '''*query* as it would be sent to v2: the scholarly graph by its endpoint's address.'''
    return query.replace('wdsubgraph:scholarly_articles', f'<{V2_SCHOLARLY}>')


def ask(endpoint, query):
    '''``(rows or None, seconds, error)`` of *query* at *endpoint*, sent as MaRDMO sends it (POST).'''
    time.sleep(PAUSE)
    REQUESTS[endpoint] += 1
    start = time.monotonic()
    try:
        response = requests.post(endpoint, data={'query': query, 'format': 'json'}, timeout=60,
                                 headers={'User-Agent': AGENT, 'Accept': 'application/sparql-results+json'})
        seconds = time.monotonic() - start
        if response.status_code != 200:
            return None, seconds, f'HTTP {response.status_code}: {response.text[:300]}'
        return response.json()['results']['bindings'], seconds, None
    except (requests.exceptions.RequestException, ValueError, KeyError) as error:
        return None, time.monotonic() - start, f'{type(error).__name__}: {str(error)[:300]}'


def _value(text):
    '''A value as compared: the parts of a concatenation (" || ") in any order.'''
    return ' || '.join(sorted(text.split(' || '))) if ' || ' in text else text


def row_set(rows):
    '''The rows as a multiset of their values (variable, value, datatype, language), order ignored.

    An empty value counts as missing: v1 binds an empty aggregate as "", v2 leaves it out.
    '''
    return Counter(frozenset((name, _value(cell.get('value')), cell.get('datatype'), cell.get('xml:lang'))
                             for name, cell in row.items() if cell.get('value') != '') for row in rows or [])


def compare(v1, v2):
    '''``{same, only_v1, only_v2, examples}`` of two row lists.'''
    first, second = row_set(v1), row_set(v2)
    only_v1, only_v2 = first - second, second - first
    def show(rows):
        return [dict(sorted((name, value) for name, value, *_ in row)) for row in list(rows)[:2]]
    return {'same': not only_v1 and not only_v2, 'rows': [sum(first.values()), sum(second.values())],
            'only_v1': sum(only_v1.values()), 'only_v2': sum(only_v2.values()),
            'examples': {'v1': show(only_v1), 'v2': show(only_v2)}}


def both(query, v2_query=None):
    '''The query on v1 and on v2, compared.'''
    rows_1, seconds_1, error_1 = ask(V1, query)
    rows_2, seconds_2, error_2 = ask(V2, v2_query or query)
    result = {'seconds': [round(seconds_1, 1), round(seconds_2, 1)], 'errors': [error_1, error_2]}
    if rows_1 is not None and rows_2 is not None:
        result.update(compare(rows_1, rows_2))
    return result, rows_1, rows_2


# --- The fill-in -----------------------------------------------------------------------------

# The class that reads each query's rows (from_query_batch), as the handlers pass it
MODELS = {
    'model_wikidata': 'MaRDMO.model.entities.MathematicalModel',
    'model-basics_wikidata': 'MaRDMO.model.entities.MathematicalModel',
    'formulation_wikidata': 'MaRDMO.model.entities.MathematicalFormulation',
    'formulation-basics_wikidata': 'MaRDMO.model.entities.MathematicalFormulation',
    'quantity_wikidata': 'MaRDMO.model.entities.QuantityOrQuantityKind',
    'field_wikidata': 'MaRDMO.model.entities.ResearchField',
    'task_wikidata': 'MaRDMO.model.entities.Task',
    'task-basics_wikidata': 'MaRDMO.model.entities.Task',
    'model/queries/problem_wikidata': 'MaRDMO.model.entities.ResearchProblem',
    'problem-basics_wikidata': 'MaRDMO.model.entities.ResearchProblem',
    'algorithm/queries/problem_wikidata': 'MaRDMO.algorithm.entities.Problem',
    'benchmark_wikidata': 'MaRDMO.algorithm.entities.Benchmark',
    'algorithm_wikidata': 'MaRDMO.core.entities.Algorithm',
    'software_wikidata': 'MaRDMO.core.entities.Software',
    'cpu_wikidata': 'MaRDMO.workflow.entities.Cpu',
    'hardware_wikidata': 'MaRDMO.workflow.entities.Hardware',
    'data_set_wikidata': 'MaRDMO.workflow.entities.DataSet',
    'process_step_wikidata': 'MaRDMO.workflow.entities.ProcessStep',
    'workflow_wikidata': 'MaRDMO.workflow.entities.Workflow',
}


def model_of(path):
    stem = path.removesuffix('.sparql')
    # Two files share the name problem_wikidata: those are keyed by their path
    name = MODELS.get(stem) or MODELS[stem.rsplit('/', 1)[1]]
    module, cls = name.rsplit('.', 1)
    return getattr(importlib.import_module(module), cls)


def parsed(model, rows):
    '''What MaRDMO reads from *rows*: ``{id: fields}``, or the error.'''
    try:
        return {key: dataclasses.asdict(value) if dataclasses.is_dataclass(value) else repr(value)
                for key, value in model.from_query_batch(rows).items()}
    except Exception as error:  # noqa: BLE001 (reported)
        return f'{type(error).__name__}: {error}'

def fill_samples():
    return [pytest.param(path, sample, id=path.rsplit('/', 1)[1]) for path, sample in SAMPLES['fill'].items()]


@pytest.mark.skipif('fill' not in PARTS, reason='PARTS')
@pytest.mark.parametrize('path, sample', fill_samples())
def test_fill(path, sample, report):
    items = [('', f'wikidata:{qid}', index) for index, qid in enumerate(sample['qids'])]
    query = get_sparql_query_optional(path).format(_values_clause(items), **get_items(), **get_properties())
    result, rows_1, rows_2 = both(query)
    if rows_1 is not None and rows_2 is not None:
        model = model_of(path)
        read_1, read_2 = parsed(model, rows_1), parsed(model, rows_2)
        result['parsed_same'] = read_1 == read_2
        if read_1 != read_2:
            if isinstance(read_1, str) or isinstance(read_2, str):
                result['parsed'] = [read_1 if isinstance(read_1, str) else 'ok', read_2 if isinstance(read_2, str) else 'ok']
            else:
                keys = sorted(key for key in set(read_1) | set(read_2) if read_1.get(key) != read_2.get(key))
                result['parsed'] = {'differing items': len(keys), 'example': {
                    key: {field: [read_1.get(key, {}).get(field), read_2.get(key, {}).get(field)]
                          for field in (set(read_1.get(key, {})) | set(read_2.get(key, {})))
                          if read_1.get(key, {}).get(field) != read_2.get(key, {}).get(field)}
                    for key in keys[:2]}}
    report['fill'].append({'query': path, 'kind': sample['kind'], 'items': len(items), **result})


# --- The publication lookup -------------------------------------------------------------------

def author_and_journal_queries(publication):
    '''The author and journal queries of the lookup for *publication* (as utils.get_citation builds them).'''
    queries = {}
    authors = publication.authors or []
    if authors:
        def ids(attribute):
            return ' '.join(f'"{getattr(author, attribute)}"' if getattr(author, attribute)
                            and getattr(author, attribute) != 'None' else '""' for author in authors)
        queries['authors'] = get_sparql_query('components/publication/queries/authors.sparql').format(
            ids('orcid_id'), ids('zbmath_id'), 'P496', 'P1556', '', ids('wikidata_id'))
    if publication.journal:
        journal = publication.journal[0]
        journal_id = f'"{journal.issn}"' if journal.issn else ''
        wikidata_id = f'"{journal.id.split(":")[1]}"' if journal.id and 'wikidata' in journal.id else ''
        if journal_id or wikidata_id:
            queries['journal'] = get_sparql_query('components/publication/queries/journal.sparql').format(
                journal_id, 'P236', '', wikidata_id)
    return queries


@pytest.mark.skipif('publication' not in PARTS, reason='PARTS')
@pytest.mark.parametrize('sample', SAMPLES['dois'], ids=lambda sample: sample['doi'][:40])
def test_publication(sample, report):
    doi = sample['doi'].upper()
    query = get_sparql_query('components/publication/queries/full_doi_wikidata.sparql').format(json.dumps(doi))
    result, rows_1, rows_2 = both(query, for_v2(query))
    entry = {**sample, 'lookup': result, 'found': [bool(rows_1), bool(rows_2)]}
    if not rows_1 and not rows_2:
        # The lookup searches the scholarly graph only: is the DOI in the main graph?
        rows, _, error = ask(V2, f'SELECT ?item WHERE {{ ?item wdt:P356 {json.dumps(doi)} }}')
        entry['main_graph'] = [row['item']['value'].rsplit('/', 1)[1] for row in rows or []] if not error else error
    elif rows_1:
        try:
            publication = Publication.from_query(rows_1)
        except Exception as error:  # noqa: BLE001 (reported)
            entry['parse_error'] = f'{type(error).__name__}: {error}'
        else:
            for name, sub_query in author_and_journal_queries(publication).items():
                entry[name], _, _ = both(sub_query)
    report['publication'].append(entry)


# --- The citation rows of selected Wikidata publications -----------------------------------------

@pytest.mark.skipif('citations' not in PARTS, reason='PARTS')
def test_citations(report):
    qids = sorted({sample['qid'] for sample in SAMPLES['dois']})
    query = get_sparql_query('components/publication/queries/doi_from_wikidata.sparql').format(
        ' '.join(f'wd:{qid}' for qid in qids), **get_items(), **get_properties())
    result, rows_1, rows_2 = both(query, for_v2(query))
    def found(rows):
        return sorted({row['publication']['value'].rsplit('/', 1)[-1] for row in rows or []
                       if row.get('doi') or row.get('label', {}).get('value') not in (None, 'No Label Provided!')})
    report['citations'].append({'qids': len(qids), **result, 'with_data': [len(found(rows_1)), len(found(rows_2))],
                                'without_data_v1': sorted(set(qids) - set(found(rows_1)))})


# --- The class check of the dropdowns ---------------------------------------------------------

def noise_terms():
    return [(kind, term) for kind, terms in SAMPLES['terms'].items() for term in terms]


def fitting(rows, noise=False, qids=()):
    found = {row['item']['value'].rsplit('/', 1)[-1] for row in rows or []}
    return sorted(set(qids) - found) if noise else sorted(found)


@pytest.mark.skipif('classes' not in PARTS, reason='PARTS')
@pytest.mark.parametrize('kind, term', noise_terms(), ids=lambda value: str(value)[:30])
def test_classes(kind, term, report):
    time.sleep(PAUSE)
    REQUESTS['wikidata api'] += 1
    hits = query_api(get_url('wikidata', 'api'), term, raise_errors=True, limit=WIKIDATA_FILTERED_HITS)
    qids = [hit['id'] for hit in hits if 'id' in hit]
    entry = {'kind': kind, 'term': term, 'hits': len(qids)}
    if qids:
        roots = WIKIDATA_ROOTS[kind]
        answers = {}
        for name, endpoint, query in (
                ('qlever', QLEVER, PREFIXES + query_roots(qids, roots)),
                ('v2', V2, PREFIXES + query_roots(qids, roots)),
                ('v1', V1, query_roots(qids, roots, wikidata=True))):
            rows, seconds, error = ask(endpoint, query)
            answers[name] = {'fits': fitting(rows) if error is None else None, 'seconds': round(seconds, 2),
                             'error': error}
        entry['roots'] = answers
    if kind == 'algorithmic task' and qids:
        # The noise check of research problems: v2 like QLever (all graphs known) and like v1
        # (an item the main graph does not know is noise)
        answers = {}
        for name, endpoint, query in (
                ('qlever', QLEVER, PREFIXES + query_noise(qids, WIKIDATA_NOISE)),
                ('v2 as qlever', V2, PREFIXES + query_noise(qids, WIKIDATA_NOISE)),
                ('v2 as v1', V2, query_noise(qids, WIKIDATA_NOISE, wikidata=True)),
                ('v1', V1, query_noise(qids, WIKIDATA_NOISE, wikidata=True))):
            rows, seconds, error = ask(endpoint, query)
            answers[name] = {'fits': fitting(rows, noise=True, qids=qids) if error is None else None,
                             'seconds': round(seconds, 2), 'error': error}
        entry['noise'] = answers
    report['classes'].append(entry)


# --- Report --------------------------------------------------------------------------------------

def _summary(found):
    lines = []
    if found['fill']:
        lines.append('\nFill-in queries (v1 / v2 rows, seconds):')
        for row in found['fill']:
            state = 'ERROR ' + ' | '.join(e for e in row['errors'] if e) if any(row['errors']) else (
                'same' if row['same'] else f"DIFFERS: only v1 {row['only_v1']}, only v2 {row['only_v2']}")
            read = '' if row.get('parsed_same', True) else f"; READ DIFFERENTLY {json.dumps(row.get('parsed'))[:300]}"
            lines.append(f"  {row['query'].rsplit('/', 1)[1]:32} {str(row.get('rows', '')):10} "
                         f"{row['seconds']} {state}{read}")
    if found['publication']:
        rows = found['publication']
        lookups = [row['lookup'] for row in rows]
        lines.append(f"\nPublication lookup: {len(rows)} DOIs; found v1 {sum(r['found'][0] for r in rows)}, "
                     f"v2 {sum(r['found'][1] for r in rows)}; same {sum(bool(l.get('same')) for l in lookups)}; "
                     f"errors v1 {sum(bool(l['errors'][0]) for l in lookups)}, v2 {sum(bool(l['errors'][1]) for l in lookups)}; "
                     f"seconds v1 {sum(l['seconds'][0] for l in lookups):.0f}, v2 {sum(l['seconds'][1] for l in lookups):.0f}")
        for name in ('authors', 'journal'):
            subs = [row[name] for row in rows if name in row]
            if subs:
                lines.append(f"  {name}: {len(subs)}; same {sum(bool(s.get('same')) for s in subs)}; errors "
                             f"{sum(any(s['errors']) for s in subs)}")
        for row in rows:
            lookup = row['lookup']
            if any(lookup['errors']) or not lookup.get('same', True) or row['found'][0] != row['found'][1] \
                    or row.get('main_graph') or row.get('parse_error'):
                lines.append(f"  {row['doi'][:45]:45} [{row['group']}] found {row['found']} same {lookup.get('same')} "
                             f"main graph {row.get('main_graph')} {row.get('parse_error') or ''} "
                             f"{' | '.join(e[:120] for e in lookup['errors'] if e)}")
    for row in found['citations']:
        lines.append(f"\nCitation rows of selected Wikidata publications: {row['qids']} QIDs; with data v1/v2 "
                     f"{row['with_data']}; same {row.get('same')}; seconds {row['seconds']}; errors "
                     f"{[e[:150] if e else None for e in row['errors']]}; without data on v1 {row['without_data_v1']}")
    if found['classes']:
        rows = [row for row in found['classes'] if 'roots' in row]
        lines.append(f'\nClass check: {len(rows)} searches with hits')
        for name in ('qlever', 'v2', 'v1'):
            answers = [row['roots'][name] for row in rows]
            lines.append(f"  {name:7} errors {sum(bool(a['error']) for a in answers):3}  seconds total "
                         f"{sum(a['seconds'] for a in answers):6.1f}  max {max(a['seconds'] for a in answers):5.1f}")
        differ = [row for row in rows if len({json.dumps(row['roots'][name]['fits']) for name in ('qlever', 'v2', 'v1')
                                              if row['roots'][name]['fits'] is not None}) > 1]
        lines.append(f'  results differ in {len(differ)} searches')
        for row in differ[:15]:
            sets = {name: set(row['roots'][name]['fits'] or []) for name in ('qlever', 'v2', 'v1')}
            union = set().union(*sets.values())
            lines.append(f"    {row['kind']:20} {row['term'][:20]:20} " + ', '.join(
                f"{qid} in {'/'.join(n for n in sets if qid in sets[n])}" for qid in sorted(union)
                if not all(qid in s for s in sets.values()))[:200])
        noise = [row for row in found['classes'] if 'noise' in row]
        if noise:
            lines.append(f'\nNoise check (research problems): {len(noise)} searches')
            for name in ('qlever', 'v2 as qlever', 'v2 as v1', 'v1'):
                answers = [row['noise'][name] for row in noise]
                agree = sum(answer['fits'] == row['noise']['v1']['fits'] for answer, row in zip(answers, noise))
                lines.append(f"  {name:13} errors {sum(bool(a['error']) for a in answers)}  same as v1 {agree}  "
                             f"seconds {sum(a['seconds'] for a in answers):.1f}")
    return lines


@pytest.fixture(scope='session')
def report():
    found = {'fill': [], 'publication': [], 'citations': [], 'classes': []}
    yield found
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(found, indent=1, ensure_ascii=False, default=str) + '\n', encoding='utf-8')
    print('\n'.join(_summary(found)))
    print(f'\nrequests {dict(REQUESTS)}; {OUT}')
