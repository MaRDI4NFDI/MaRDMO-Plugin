"""Spike (#170): which Wikidata root classes keep the right items in each dropdown, and what they drop.

Read-only, with pauses (SPARQL at least PAUSE seconds apart, 429 respected).  Local only.

    python dev-tests/spikes/wikidata_roots.py            # writes dev-tests/results/wikidata-roots.{json,md}

Per dropdown (portal classes -> candidate Wikidata roots):

1. Inventory of what is used for the class (not a gold standard): the Wikidata twins (P12) of the MaRDI
   Portal's items of the class (a seeded sample of at most SAMPLE); for the quantity dropdowns also the
   elements of Wikidata's defining formulas (P2534 qualified by P7235), which include operators.
2. For each item: the candidate roots it reaches (instance of / subclass of*, or subclass of+ for classes) and its
   own classes (P31; for a class without one, its superclasses as 'sub:Q…');
   the misses grouped by class, for a decision per group.
3. Noise: Wikidata's label search (50 hits) for typical terms; what the roots keep and drop, by class.
4. Questionable twins: portal items whose twin reaches none of the roots.
"""
import json
import random
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

import requests

HERE = Path(__file__).parent
OUT = HERE.parent / 'results'
UA = 'MaRDMO-tests (https://github.com/MaRDI4NFDI/MaRDMO-Plugin)'
WD_SPARQL = 'https://query.wikidata.org/sparql'
WD_API = 'https://www.wikidata.org/w/api.php'
PORTAL_SPARQL = 'https://query.portal.mardi4nfdi.de/sparql'
PAUSE = 10         # seconds between SPARQL queries
API_PAUSE = 2
BATCH = 150
SAMPLE = 300
ITEMS = json.loads((HERE.parent.parent / 'MaRDMO' / 'data' / 'items.json').read_text())

# dropdown: (portal classes (items.json), {root QID: label}, search terms)
DROPDOWNS = {
    'mathematical model': (['mathematical model'], {'Q486902': 'mathematical model'},
                           ['SIR model', 'predator prey', 'Black Scholes']),
    'formula': (['formula'], {'Q976981': 'formula', 'Q6498784': 'mathematical expression', 'Q11345': 'equation',
                              'Q214070': 'physical law', 'Q408891': 'scientific law'},
                ["Ohm's law", 'Navier Stokes', 'Maxwell equations']),
    'computational task': (['computational task'], {'Q140136486': 'computational task'},
                           ['parameter estimation', 'simulation', 'prediction']),
    'research problem': (['research problem'], {'Q123578571': 'research problem', 'Q1321906': 'open problem',
                                                'Q319141': 'conjecture'},
                         ['microbial growth', 'travelling salesman', 'turbulence']),
    'research field': (['academic discipline'], {'Q1047113': 'field of study', 'Q11862829': 'academic discipline'},
                       ['epidemiology', 'ecology', 'numerical analysis']),
    'quantity': (['quantity', 'kind of quantity'], {'Q309314': 'quantity', 'Q110653654': 'kind of quantity',
                                                    'Q131030': 'operator', 'Q1058681': 'differential operator',
                                                    'Q186509': 'mathematical constant', 'Q719375': 'operand'},
                 ['velocity', 'temperature', 'nabla', 'Laplace operator', 'pi']),
    'algorithm': (['algorithm'], {'Q8366': 'algorithm'}, ['quicksort', 'Gaussian elimination', 'Dijkstra']),
    'algorithmic task': (['algorithmic task'], {'Q3435924': 'computational problem'},
                         ['sorting', 'shortest path', 'linear system']),
    'benchmark': (['benchmark'], {'Q816747': 'benchmark', 'Q1172284': 'data set'}, ['MNIST', 'LINPACK', 'MIPLIB']),
    'software': (['software'], {'Q7397': 'software'}, ['Python', 'LAPACK', 'MATLAB']),
    'programming language': (['programming language'], {'Q9143': 'programming language'}, ['Python', 'Fortran', 'C']),
    'hardware': (['computer hardware'], {'Q3966': 'computer hardware'}, ['Raspberry Pi', 'GPU', 'supercomputer']),
    'CPU model': (['CPU model'], {'Q122967152': 'CPU model', 'Q5297': 'microprocessor'}, ['Intel Core', 'Xeon', 'Ryzen']),
    'data set': (['data set'], {'Q1172284': 'data set'}, ['MNIST', 'ImageNet', 'census']),
    'method': (['method'], {'Q1924397': 'measurement technique', 'Q4751159': 'analytical chemical technique',
                            'Q3247516': 'lab technique', 'Q3331334': 'experimentation', 'Q1799072': 'method',
                            'Q2695280': 'technique'},
               ['microscopy', 'spectroscopy', 'mass spectrometry', 'PCR']),
    'research tool': (['research tool'], {'Q110994345': 'research tool', 'Q3099911': 'scientific instrument',
                                          'Q2041172': 'measuring instrument'}, ['microscope', 'telescope', 'spectrometer']),
    'research workflow': (['research workflow'], {'Q115682347': 'research workflow'}, ['workflow', 'pipeline']),
}

SESSION = requests.Session()
SESSION.headers['User-Agent'] = UA
_last_sparql = [0.0]


def log(*args):
    print(time.strftime('%H:%M:%S'), *args, flush=True)


def sparql(endpoint, query):
    for attempt in range(6):
        wait = PAUSE - (time.monotonic() - _last_sparql[0])
        if wait > 0:
            time.sleep(wait)
        _last_sparql[0] = time.monotonic()
        try:
            response = SESSION.post(endpoint, data={'query': query}, timeout=90,
                                    headers={'Accept': 'application/sparql-results+json'})
        except requests.ConnectionError as error:
            log(f'  {endpoint.split("/")[2]} dropped the connection ({error.__class__.__name__}); waiting 120 s')
            time.sleep(120)
            continue
        if response.status_code == 429 or response.status_code >= 500:
            pause = int(response.headers.get('Retry-After', 0) or 0) or 60 * (attempt + 1)
            log(f'  {endpoint.split("/")[2]} answered {response.status_code}; waiting {pause} s')
            time.sleep(pause)
            continue
        response.raise_for_status()
        return response.json()['results']['bindings']
    raise RuntimeError(f'{endpoint} keeps failing')


def api(params):
    time.sleep(API_PAUSE)
    response = SESSION.get(WD_API, params={**params, 'format': 'json'}, timeout=30)
    response.raise_for_status()
    return response.json()


def qid(binding):
    return binding['value'].rsplit('/', 1)[-1]


def check(items, roots):
    '''{item: (reached roots, own classes)} of Wikidata *items* against *roots*.'''
    result = {}
    values_roots = ' '.join(f'wd:{root}' for root in roots)
    for start in range(0, len(items), BATCH):
        chunk = items[start:start + BATCH]
        rows = sparql(WD_SPARQL, f'''
SELECT ?item (GROUP_CONCAT(DISTINCT ?c) AS ?classes) (GROUP_CONCAT(DISTINCT ?s) AS ?supers)
       (GROUP_CONCAT(DISTINCT ?r) AS ?roots) WHERE {{
  VALUES ?item {{ {' '.join(f'wd:{item}' for item in chunk)} }}
  OPTIONAL {{ ?item wdt:P31 ?c . }}
  OPTIONAL {{ ?item wdt:P279 ?s . }}
  OPTIONAL {{ VALUES ?r {{ {values_roots} }} ?item (wdt:P31/wdt:P279*)|wdt:P279+ ?r . }}
}} GROUP BY ?item''')
        for row in rows:
            # Own classes (instance of); for a class without one its superclasses, marked 'sub:'
            classes = {value.rsplit('/', 1)[-1] for value in row['classes']['value'].split()} or \
                {'sub:' + value.rsplit('/', 1)[-1] for value in row['supers']['value'].split()}
            reached = {value.rsplit('/', 1)[-1] for value in row['roots']['value'].split()}
            result[qid(row['item'])] = (sorted(reached), sorted(classes))
    return result


LABELS = {}


def labels(qids):
    missing = sorted({q for q in qids if q not in LABELS})
    for start in range(0, len(missing), 50):
        entities = api({'action': 'wbgetentities', 'ids': '|'.join(missing[start:start + 50]),
                        'props': 'labels|descriptions', 'languages': 'en'}).get('entities', {})
        for key, entity in entities.items():
            LABELS[key] = (entity.get('labels', {}).get('en', {}).get('value', key),
                           entity.get('descriptions', {}).get('en', {}).get('value', ''))


def main():
    OUT.mkdir(exist_ok=True)
    previous = OUT / 'wikidata-roots.json'
    report = json.loads(previous.read_text()) if previous.exists() else {}
    report = report.get('report', report)
    random.seed(170)
    log('defining-formula elements (Wikidata)')
    elements = sorted({qid(row['el']) for row in sparql(WD_SPARQL, '''
SELECT DISTINCT ?el WHERE { ?f p:P7235 ?st . ?st pq:P9758 ?el . }''')})
    log(f'  {len(elements)} elements')
    only = set(sys.argv[1:])
    for name, (classes, roots, terms) in DROPDOWNS.items():
        if (only and name not in only) or (not only and name in report):
            continue
        log(f'== {name}')
        twins = {}
        for cls in classes:
            for row in sparql(PORTAL_SPARQL, f'''
SELECT ?item ?wd WHERE {{ ?item wdt:P31 wd:{ITEMS[cls]} ; wdt:P12 ?wd . }}'''):
                twins.setdefault(row['wd']['value'], qid(row['item']))
        inventory = {'portal twins': sorted(twins)}
        if name == 'quantity':
            inventory['defining-formula elements'] = elements
        entry = {'roots': roots, 'sources': {}, 'noise': {}}
        for source, items in inventory.items():
            sample = sorted(random.sample(items, min(SAMPLE, len(items)))) if items else []
            log(f'  {source}: {len(items)} items, checking {len(sample)}')
            result = check(sample, list(roots)) if sample else {}
            per_root = Counter(root for reached, _ in result.values() for root in reached)
            misses = {item: classes for item, (reached, classes) in result.items() if not reached}
            by_class = defaultdict(list)
            for item, item_classes in misses.items():
                for cls in item_classes or ['(no class)']:
                    by_class[cls].append(item)
            entry['sources'][source] = {
                'total': len(items), 'checked': len(result), 'kept': len(result) - len(misses),
                'per root': dict(per_root), 'misses by class': {cls: sorted(items_) for cls, items_ in by_class.items()},
                'twins': {item: twins[item] for item in misses if item in twins} if source == 'portal twins' else {},
            }
        for term in terms:
            hits = [hit['id'] for hit in api({'action': 'wbsearchentities', 'search': term, 'language': 'en',
                                             'limit': 50, 'type': 'item'}).get('search', [])]
            result = check(hits, list(roots)) if hits else {}
            entry['noise'][term] = {'kept': [item for item in hits if result.get(item, ([], []))[0]],
                                    'dropped': {item: result.get(item, ([], []))[1] for item in hits
                                                if not result.get(item, ([], []))[0]}}
            log(f'  search {term!r}: {len(entry["noise"][term]["kept"])} kept of {len(hits)}')
        report[name] = entry
        (OUT / 'wikidata-roots.json').write_text(json.dumps(report, indent=1))
    # Labels of everything named in the report, for the summary
    names = set()
    for entry in report.values():
        for source in entry['sources'].values():
            names |= {cls.removeprefix('sub:') for cls in source['misses by class']}
            for items in source['misses by class'].values():
                names |= set(items[:5])
        for noise in entry['noise'].values():
            names |= set(noise['kept']) | set(noise['dropped'])
            for classes in noise['dropped'].values():
                names |= {cls.removeprefix('sub:') for cls in classes}
    labels(names - {'(no class)'})
    (OUT / 'wikidata-roots.json').write_text(json.dumps({'report': report, 'labels': LABELS}, indent=1))
    log('done')


if __name__ == '__main__':
    main()
