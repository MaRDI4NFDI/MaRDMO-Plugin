"""Spike (#170): positive property filters per dropdown, and whether the label search is still needed.

Read-only, with pauses.  Local only.

    python dev-tests/spikes/wikidata_properties.py            # writes dev-tests/results/wikidata-properties.json

Per dropdown (roots as decided on 2026-11-20):

1. Build set: the Wikidata twins of the portal's items of the class, and the hits of typical searches
   (label search 50 + full-text search 500) that reach the roots; noise: the hits of the same searches
   that do not.
2. Properties: how many build items and how many noise items have each property (QLever); a greedy
   choice of up to MAX_PROPERTIES properties that separate the two (precision >= MIN_PRECISION),
   and the share of build items that have at least one of them.
3. Evaluation on other terms: label search (50) vs. full-text search with the chosen properties (500),
   both checked against the roots: which label hits the property search covers, what only one finds.
"""
import json
import random
import time
from collections import defaultdict
from pathlib import Path

import requests

HERE = Path(__file__).parent
OUT = HERE.parent / 'results'
UA = 'MaRDMO-tests (https://github.com/MaRDI4NFDI/MaRDMO-Plugin)'
API = 'https://www.wikidata.org/w/api.php'
QLEVER = 'https://qlever.dev/api/wikidata'
PORTAL_SPARQL = 'https://query.portal.mardi4nfdi.de/sparql'
ITEMS = json.loads((HERE.parent.parent / 'MaRDMO' / 'data' / 'items.json').read_text())
API_PAUSE, QLEVER_PAUSE, PORTAL_PAUSE = 1.5, 1.0, 5.0
MAX_PROPERTIES, MIN_PRECISION, MIN_COVERAGE = 15, 0.7, 0.03
SAMPLE = 400
IGNORED = {'P31', 'P279'}
PREFIXES = '''PREFIX wd: <http://www.wikidata.org/entity/>
PREFIX wdt: <http://www.wikidata.org/prop/direct/>
PREFIX wikibase: <http://wikiba.se/ontology#>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
'''

QUANTITY = ['Q309314', 'Q110653654', 'Q131030', 'Q1058681', 'Q186509', 'Q719375', 'Q200726', 'Q11348']
# dropdown: (portal classes, roots, build terms, evaluation terms)
DROPDOWNS = {
    'mathematical model': (['mathematical model'], ['Q486902'],
                           ['SIR model', 'predator prey', 'Black Scholes', 'Ising model', 'logistic growth'],
                           ['Lotka', 'epidemic', 'Navier', 'neural network', 'Kuramoto']),
    'formula': (['formula'], ['Q976981', 'Q6498784', 'Q11345', 'Q214070', 'Q408891', 'Q18382796', 'Q1339342'],
                ["Ohm's law", 'Navier Stokes', 'Maxwell equations', 'heat equation', 'Poisson'],
                ['Schrödinger', 'Fourier', 'continuity equation', 'Euler', 'Dirichlet']),
    'quantity': (['quantity', 'kind of quantity'], QUANTITY,
                 ['velocity', 'temperature', 'nabla', 'Laplace operator', 'pi', 'mass'],
                 ['entropy', 'pressure', 'energy', 'gamma function', 'normal distribution', 'viscosity']),
    'research field': (['academic discipline'], ['Q1047113'],
                       ['epidemiology', 'ecology', 'numerical analysis', 'optimization'],
                       ['topology', 'fluid dynamics', 'statistics', 'bioinformatics']),
    'algorithm': (['algorithm'], ['Q8366'], ['quicksort', 'Gaussian elimination', 'Dijkstra', 'Runge Kutta'],
                  ['Monte Carlo', 'Newton', 'conjugate gradient', 'multigrid', 'simulated annealing']),
    'algorithmic task': (['algorithmic task'], ['Q3435924'], ['sorting', 'shortest path', 'linear system'],
                         ['eigenvalue', 'matrix multiplication', 'integer factorization', 'satisfiability']),
    'benchmark': (['benchmark'], ['Q816747'], ['MNIST', 'LINPACK', 'MIPLIB'], ['SPEC', 'TPC', 'HPCG', 'GLUE']),
    'software': (['software'], ['Q7397'], ['MATLAB', 'LAPACK', 'Python', 'solver'],
                 ['finite element', 'FEniCS', 'mesh generator', 'GROMACS', 'Octave']),
    'programming language': (['programming language'], ['Q9143'], ['Python', 'Fortran', 'C'],
                             ['Julia', 'Rust', 'Haskell', 'Modelica']),
    'hardware': (['computer hardware'], ['Q3966', 'Q68'], ['Raspberry Pi', 'GPU', 'supercomputer'],
                 ['FPGA', 'TPU', 'cluster', 'workstation']),
    'CPU model': (['CPU model'], ['Q122967152', 'Q5297'], ['Intel Core', 'Xeon', 'Ryzen'],
                  ['EPYC', 'ARM Cortex', 'POWER9', 'Itanium']),
    'data set': (['data set'], ['Q1172284'], ['MNIST', 'ImageNet', 'census'], ['CIFAR', 'UCI', 'climate', 'COCO']),
    'method': (['method'], ['Q1924397', 'Q4751159', 'Q3247516', 'Q3331334', 'Q2695280'],
               ['microscopy', 'spectroscopy', 'mass spectrometry', 'PCR'],
               ['chromatography', 'X-ray crystallography', 'NMR', 'flow cytometry']),
    'research tool': (['research tool'], ['Q110994345', 'Q3099911', 'Q2041172', 'Q1751850'],
                      ['microscope', 'telescope', 'spectrometer'], ['oscilloscope', 'centrifuge', 'thermometer', 'laser']),
}

SESSION = requests.Session()
SESSION.headers['User-Agent'] = UA


def log(*args):
    print(time.strftime('%H:%M:%S'), *args, flush=True)


def post(url, query, pause, timeout=60):
    for _ in range(4):
        time.sleep(pause)
        try:
            response = SESSION.post(url, data={'query': query}, timeout=timeout,
                                    headers={'Accept': 'application/sparql-results+json'})
        except requests.RequestException as error:
            log('  dropped:', type(error).__name__)
            time.sleep(30)
            continue
        if response.status_code == 429 or response.status_code >= 500:
            wait = int(response.headers.get('Retry-After', 0) or 30)
            log(f'  {url.split("/")[2]} {response.status_code}; waiting {wait} s')
            time.sleep(wait)
            continue
        response.raise_for_status()
        return response.json()['results']['bindings']
    return None


def api(params):
    for _ in range(3):
        time.sleep(API_PAUSE)
        try:
            response = SESSION.get(API, params={**params, 'format': 'json'}, timeout=30)
            response.raise_for_status()
            return response.json()
        except (requests.RequestException, ValueError) as error:
            log('  API:', type(error).__name__)
            time.sleep(20)
    return {}


def qid(binding):
    return binding['value'].rsplit('/', 1)[-1]


def label_search(term):
    return [hit['id'] for hit in api({'action': 'wbsearchentities', 'search': term, 'language': 'en',
                                      'limit': 50, 'type': 'item'}).get('search', [])]


def text_search(text):
    return [hit['title'] for hit in api({'action': 'query', 'list': 'search', 'srlimit': 500, 'srprop': '',
                                         'srsearch': text}).get('query', {}).get('search', [])
            if hit['title'].startswith('Q')]


def kept(items, roots):
    '''The *items* that are an instance or subclass of something at or below *roots* (QLever).'''
    result = set()
    items = sorted(set(items))
    for start in range(0, len(items), 400):
        rows = post(QLEVER, PREFIXES + f'''SELECT DISTINCT ?item WHERE {{
  VALUES ?item {{ {' '.join(f'wd:{i}' for i in items[start:start + 400])} }}
  {{ ?item wdt:P31 ?class . }} UNION {{ ?item wdt:P279 ?class . }}
  ?class wdt:P279* ?root . VALUES ?root {{ {' '.join(f'wd:{r}' for r in roots)} }} }}''', QLEVER_PAUSE)
        result |= {qid(row['item']) for row in rows or []}
    return result


def properties_of(items):
    '''{item: {property}} for *items* (QLever).'''
    found = defaultdict(set)
    items = sorted(set(items))
    for start in range(0, len(items), 250):
        rows = post(QLEVER, PREFIXES + f'''SELECT DISTINCT ?item ?property WHERE {{
  VALUES ?item {{ {' '.join(f'wd:{i}' for i in items[start:start + 250])} }}
  ?item ?direct ?value . ?property wikibase:directClaim ?direct . }}''', QLEVER_PAUSE, timeout=90)
        for row in rows or []:
            found[qid(row['item'])].add(qid(row['property']))
    return found


def property_labels(properties):
    labels = {}
    properties = sorted(properties)
    for start in range(0, len(properties), 200):
        rows = post(QLEVER, PREFIXES + f'''SELECT ?p ?label WHERE {{
  VALUES ?p {{ {' '.join(f'wd:{p}' for p in properties[start:start + 200])} }}
  ?p rdfs:label ?label FILTER(lang(?label) = "en") }}''', QLEVER_PAUSE)
        labels.update({qid(row['p']): row['label']['value'] for row in rows or []})
    return labels


def choose(build_props, noise_props):
    '''Greedy: properties that add the most build items, with precision >= MIN_PRECISION.'''
    n_build = len(build_props)
    have = defaultdict(set)
    noise_count = defaultdict(int)
    for item, props in build_props.items():
        for prop in props - IGNORED:
            have[prop].add(item)
    for props in noise_props.values():
        for prop in props - IGNORED:
            noise_count[prop] += 1
    candidates = {}
    for prop, items in have.items():
        precision = len(items) / (len(items) + noise_count[prop])
        if len(items) / max(n_build, 1) >= MIN_COVERAGE and precision >= MIN_PRECISION:
            candidates[prop] = (items, precision)
    chosen, covered = [], set()
    while candidates and len(chosen) < MAX_PROPERTIES:
        prop = max(candidates, key=lambda p: (len(candidates[p][0] - covered), candidates[p][1]))
        gain = candidates[prop][0] - covered
        if not gain:
            break
        chosen.append({'property': prop, 'build items': len(candidates[prop][0]), 'noise items': noise_count[prop],
                       'precision': round(candidates[prop][1], 3), 'adds': len(gain)})
        covered |= gain
        del candidates[prop]
    return chosen, len(covered)


def portal_twins(classes):
    twins = set()
    for cls in classes:
        rows = post(PORTAL_SPARQL, f'''SELECT ?wd WHERE {{ ?item <https://portal.mardi4nfdi.de/prop/direct/P31>
  <https://portal.mardi4nfdi.de/entity/{ITEMS[cls]}> ; <https://portal.mardi4nfdi.de/prop/direct/P12> ?wd . }}''',
                    PORTAL_PAUSE, timeout=90)
        if rows is None:
            log(f'  portal unavailable for {cls}')
        twins |= {row['wd']['value'] for row in rows or []}
    return twins


def main():
    OUT.mkdir(exist_ok=True)
    random.seed(170)
    target = OUT / 'wikidata-properties.json'
    report = json.loads(target.read_text()) if target.exists() else {}
    all_props = set()
    for name, (classes, roots, build_terms, eval_terms) in DROPDOWNS.items():
        if name in report:
            continue
        log(f'== {name}')
        twins = portal_twins(classes)
        twins = set(random.sample(sorted(twins), min(SAMPLE, len(twins))))
        hits = set()
        for term in build_terms:
            hits |= set(label_search(term)) | set(text_search(f'{term}*'))
        good = kept(twins | hits, roots)
        build = good
        noise = hits - good
        log(f'  build {len(build)} ({len(twins & good)} portal twins), noise {len(noise)}')
        build_props, noise_props = properties_of(build), properties_of(noise)
        chosen, covered = choose(build_props, noise_props)
        filter_text = 'haswbstatement:' + '|'.join(entry['property'] for entry in chosen) if chosen else ''
        log(f'  {len(chosen)} properties cover {covered}/{len(build)} build items')
        evaluation = []
        for term in eval_terms:
            by_label = kept(label_search(term), roots)
            positive_hits = text_search(f'{term}* {filter_text}') if filter_text else []
            by_property = kept(positive_hits, roots)
            evaluation.append({'term': term, 'label': sorted(by_label), 'property': sorted(by_property),
                               'property hits': len(positive_hits),
                               'label only': sorted(by_label - by_property),
                               'property only': sorted(by_property - by_label)})
            log(f'  {term!r}: label {len(by_label)}, property {len(by_property)}/{len(positive_hits)}, '
                f'label hits covered {len(by_label & by_property)}/{len(by_label)}')
        report[name] = {'roots': roots, 'build': len(build), 'portal twins': len(twins & good), 'noise': len(noise),
                        'chosen': chosen, 'covered': covered, 'filter': filter_text, 'evaluation': evaluation}
        target.write_text(json.dumps(report, indent=1))
    for entry in report.values():
        all_props |= {chosen['property'] for chosen in entry['chosen']}
    labels = property_labels(all_props)
    for entry in report.values():
        for chosen in entry['chosen']:
            chosen['label'] = labels.get(chosen['property'], '')
    target.write_text(json.dumps(report, indent=1))
    log('done')


if __name__ == '__main__':
    main()
