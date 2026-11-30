"""Spike (#170): a long negative class filter in Wikidata's search, then the SPARQL root check.

Read-only, with pauses.  Local only.

    python dev-tests/spikes/wikidata_negative.py

1. Noise list: the classes of the search results the roots dropped in wikidata_roots.py, most frequent first.
2. Safety: a class that reaches a root of any dropdown is never excluded.
3. As many classes as fit into the search request (4096 characters).
4. Evaluation on terms that were not used for the list: label search + check vs. filtered search + check.
"""
import json
import time
from collections import Counter
from pathlib import Path

import requests

HERE = Path(__file__).parent
RESULTS = HERE.parent / 'results'
UA = 'MaRDMO-tests (https://github.com/MaRDI4NFDI/MaRDMO-Plugin)'
API = 'https://www.wikidata.org/w/api.php'
SPARQL = 'https://query.wikidata.org/sparql'
MAX_QUERY = 4096
SESSION = requests.Session()
SESSION.headers['User-Agent'] = UA

QUANTITY = ['Q309314', 'Q110653654', 'Q131030', 'Q1058681', 'Q186509', 'Q719375']
FORMULA = ['Q976981', 'Q6498784', 'Q11345', 'Q214070', 'Q408891']
# New terms (not in the spike), with the roots of the dropdown they would be typed in
EVALUATION = [
    ('entropy', QUANTITY), ('mass', QUANTITY), ('energy', QUANTITY), ('pressure', QUANTITY),
    ('heat equation', FORMULA), ('Schrödinger', FORMULA), ('Fourier', FORMULA),
    ('Lotka', ['Q486902']), ('logistic', ['Q486902']),
    ('Monte Carlo', ['Q8366']), ('Newton', ['Q8366']), ('conjugate gradient', ['Q8366']),
    ('fluid dynamics', ['Q1047113']), ('topology', ['Q1047113']),
    ('Julia', ['Q9143']), ('NumPy', ['Q7397']),
]


def log(*args):
    print(time.strftime('%H:%M:%S'), *args, flush=True)


def sparql(query):
    for _ in range(5):
        time.sleep(12)
        try:
            response = SESSION.post(SPARQL, data={'query': query}, timeout=70,
                                    headers={'Accept': 'application/sparql-results+json'})
        except requests.RequestException as error:
            log('  dropped:', type(error).__name__)
            time.sleep(90)
            continue
        if response.status_code == 429 or response.status_code >= 500:
            wait = int(response.headers.get('Retry-After', 0) or 90)
            log(f'  SPARQL {response.status_code}; waiting {wait} s')
            time.sleep(wait)
            continue
        response.raise_for_status()
        return response.json()['results']['bindings']
    raise RuntimeError('SPARQL keeps failing')


def api(params):
    time.sleep(2)
    response = SESSION.get(API, params={**params, 'format': 'json'}, timeout=30)
    response.raise_for_status()
    return response.json()


def qid(binding):
    return binding['value'].rsplit('/', 1)[-1]


def kept(items, roots):
    if not items:
        return set()
    rows = sparql(f'''SELECT DISTINCT ?item WHERE {{
  VALUES ?item {{ {' '.join(f'wd:{i}' for i in items)} }} VALUES ?r {{ {' '.join(f'wd:{r}' for r in roots)} }}
  ?item (wdt:P31/wdt:P279*)|wdt:P279+ ?r . }}''')
    return {qid(row['item']) for row in rows}


def main():
    data = json.loads((RESULTS / 'wikidata-roots.json').read_text())
    report, labels = data['report'], data['labels']
    all_roots = sorted({root for entry in report.values() for root in entry['roots']})

    # 1. Noise classes, most frequent first
    counts = Counter(cls.removeprefix('sub:') for entry in report.values() for noise in entry['noise'].values()
                     for classes in noise['dropped'].values() for cls in classes if not cls.startswith('sub:'))
    candidates = [cls for cls, _ in counts.most_common()]
    log(f'{len(candidates)} candidate noise classes')

    # 2. Never exclude a class that reaches any root
    useful = set()
    for start in range(0, len(candidates), 150):
        chunk = candidates[start:start + 150]
        useful |= {qid(row['c']) for row in sparql(f'''SELECT DISTINCT ?c WHERE {{
  VALUES ?c {{ {' '.join(f'wd:{c}' for c in chunk)} }} VALUES ?r {{ {' '.join(f'wd:{r}' for r in all_roots)} }}
  ?c wdt:P279* ?r . }}''')}
    noise = [cls for cls in candidates if cls not in useful]
    log(f'{len(useful)} reach a root and stay; {len(noise)} noise classes')

    # 3. As many as fit
    excluded, text = [], ''
    for cls in noise:
        trial = '-haswbstatement:' + '|'.join(f'P31={c}' for c in excluded + [cls])
        if len(trial) + 40 > MAX_QUERY:
            break
        excluded.append(cls)
        text = trial
    log(f'{len(excluded)} classes in the filter ({len(text)} characters)')

    # 4. Evaluation
    rows = []
    for term, roots in EVALUATION:
        label_hits = [hit['id'] for hit in api({'action': 'wbsearchentities', 'search': term, 'language': 'en',
                                                 'limit': 50, 'type': 'item'}).get('search', [])]
        started = time.monotonic()
        filtered_hits = [hit['title'] for hit in api({'action': 'query', 'list': 'search', 'srlimit': 50,
                                                       'srsearch': f'{term}* {text}'})['query']['search']]
        took = time.monotonic() - started - 2
        by_label, by_filter = kept(label_hits, roots), kept(filtered_hits, roots)
        rows.append({'term': term, 'label': sorted(by_label), 'filtered': sorted(by_filter), 'seconds': round(took, 2),
                     'filtered_hits': len(filtered_hits)})
        log(f'{term!r}: label {len(by_label)}/{len(label_hits)}, filtered {len(by_filter)}/{len(filtered_hits)} '
            f'({took:.2f} s); both {len(by_label & by_filter)}')
    (RESULTS / 'wikidata-negative.json').write_text(json.dumps(
        {'excluded': excluded, 'labels': {c: labels.get(c, [c])[0] for c in excluded}, 'evaluation': rows}, indent=1))
    log('done')


if __name__ == '__main__':
    main()
