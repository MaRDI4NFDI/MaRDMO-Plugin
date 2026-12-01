"""The samples of wdqs_v2.py: Wikidata items per fill-in query, DOIs, search terms (Wikidata query service v2).

Read-only, a pause of 2 s before every request; the items are drawn from QLever's Wikidata
(qlever.dev, the full graph, fast).  Run once, in the plugin's environment:

    cd ~/Work/MaRDMO-Plugin
    python dev-tests/wdqs_v2_samples.py

Writes wdqs_v2.json:

- ``fill``: per Wikidata query file of the fill-in, 20 items of its kind (below the
  dropdown's Wikidata classes, ``WIKIDATA_ROOTS``; kinds without Wikidata items take a
  neighbouring kind, noted as ``kind``);
- ``dois``: 50 DOIs of Wikidata publications: 35 the #219 rounds found on Wikidata only
  (results/publication-ids*.json), 15 books, chapters and theses with a DOI;
- ``terms``: per dropdown kind, 10 search terms (first words of the labels of its items),
  for the class check.
"""
import json
import random
import sys
import time
from pathlib import Path

import requests

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parent))
from MaRDMO.core.searches import WIKIDATA_ROOTS  # noqa: E402

OUT = HERE / 'wdqs_v2.json'
AGENT = 'MaRDMO-tests (https://github.com/MaRDI4NFDI/MaRDMO-Plugin)'
QLEVER = 'https://qlever.dev/api/wikidata'
PREFIXES = ('PREFIX wd: <http://www.wikidata.org/entity/>\nPREFIX wdt: <http://www.wikidata.org/prop/direct/>\n'
            'PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>\n')
PER_QUERY, DOIS_FOUND, DOIS_OTHER, TERMS = 20, 35, 15, 10
random.seed(2026)

# The Wikidata query files of the fill-in and the kind of item each one is asked for
# (WIKIDATA_ROOTS); the first kind with items on Wikidata is taken
FILL = {
    'model/queries/model_wikidata.sparql': ['mathematical model'],
    'model/queries/model-basics_wikidata.sparql': ['mathematical model'],
    'model/queries/formulation_wikidata.sparql': ['formula'],
    'model/queries/formulation-basics_wikidata.sparql': ['formula'],
    'model/queries/quantity_wikidata.sparql': ['quantity'],
    'model/queries/field_wikidata.sparql': ['academic discipline'],
    # No Wikidata items below the computational-task root (#170): computational problems instead
    'model/queries/task_wikidata.sparql': ['computational task', 'algorithmic task'],
    'model/queries/task-basics_wikidata.sparql': ['computational task', 'algorithmic task'],
    # Research problems have no root (noise filter only): computational problems instead
    'model/queries/problem_wikidata.sparql': ['algorithmic task'],
    'model/queries/problem-basics_wikidata.sparql': ['algorithmic task'],
    'algorithm/queries/problem_wikidata.sparql': ['algorithmic task'],
    'algorithm/queries/benchmark_wikidata.sparql': ['benchmark'],
    'components/fill/queries/algorithm_wikidata.sparql': ['algorithm'],
    'components/fill/queries/software_wikidata.sparql': ['software'],
    'workflow/queries/cpu_wikidata.sparql': ['CPU model'],
    'workflow/queries/hardware_wikidata.sparql': ['computer hardware'],
    'workflow/queries/data_set_wikidata.sparql': ['data set'],
    'workflow/queries/process_step_wikidata.sparql': ['method'],
    'workflow/queries/workflow_wikidata.sparql': ['research workflow', 'software'],
}
# Publications with a DOI that are not scholarly articles: book, chapter, doctoral thesis, thesis
OTHER_PUBLICATIONS = ['Q571', 'Q1980247', 'Q187685', 'Q1266946']


def qlever(query, pause=2):
    time.sleep(pause)
    response = requests.get(QLEVER, params={'query': PREFIXES + query}, timeout=60,
                            headers={'User-Agent': AGENT, 'Accept': 'application/sparql-results+json'})
    response.raise_for_status()
    return response.json()['results']['bindings']


def items_of(kind, count):
    '''Up to *count* random items below the roots of *kind*, with their English labels.'''
    roots = ' '.join(f'wd:{root}' for root in WIKIDATA_ROOTS[kind])
    rows = qlever(f'SELECT DISTINCT ?item ?label WHERE {{ VALUES ?root {{ {roots} }} '
                  f'?item wdt:P31/wdt:P279* ?root . ?item rdfs:label ?label FILTER(LANG(?label) = "en") }} '
                  f'LIMIT 5000')
    found = {row['item']['value'].rsplit('/', 1)[1]: row['label']['value'] for row in rows}
    chosen = random.sample(sorted(found), min(count, len(found)))
    return {qid: found[qid] for qid in chosen}


def fill_samples():
    samples, by_kind = {}, {}
    for path, kinds in FILL.items():
        for kind in kinds:
            if kind not in by_kind:
                by_kind[kind] = items_of(kind, 60)
                print(f'{kind}: {len(by_kind[kind])} items', flush=True)
            if by_kind[kind]:
                qids = random.sample(sorted(by_kind[kind]), min(PER_QUERY, len(by_kind[kind])))
                samples[path] = {'kind': kind, 'qids': qids}
                break
    return samples, by_kind


def doi_samples():
    found = []
    for name in ('publication-ids.json', 'publication-ids-2.json', 'publication-ids-3.json'):
        path = HERE / 'results' / name
        if not path.exists():
            continue
        for row in json.loads(path.read_text(encoding='utf-8')):
            options = (row.get('dropdown') or {}).get('options') or []
            if row.get('identifier') and row['identifier'][0] == 'doi' and options \
                    and options[0][0].startswith('wikidata:'):
                found.append({'doi': row['identifier'][1], 'qid': options[0][0].split(':', 1)[1],
                              'group': f"#219 {row['source']} {row.get('period') or ''}".strip(),
                              'citation': (row.get('citation') or {}).get('used')})
    unique = list({entry['doi'].upper(): entry for entry in found}.values())
    chosen = random.sample(unique, min(DOIS_FOUND, len(unique)))
    others = []
    for kind in OTHER_PUBLICATIONS:
        rows = qlever(f'SELECT ?item ?doi WHERE {{ ?item wdt:P31 wd:{kind} ; wdt:P356 ?doi }} '
                      f'OFFSET {random.randint(0, 2000)} LIMIT 40')
        others += [{'doi': row['doi']['value'], 'qid': row['item']['value'].rsplit('/', 1)[1],
                    'group': f'other publication {kind}'} for row in rows]
    unique_others = [entry for entry in {e['doi'].upper(): e for e in others}.values()
                     if entry['doi'].upper() not in {e['doi'].upper() for e in chosen}]
    return chosen + random.sample(unique_others, min(DOIS_OTHER, len(unique_others)))


def term_samples(by_kind):
    '''Per kind with roots, TERMS search terms: the first word of item labels, as a user starts typing.'''
    terms = {}
    for kind in WIKIDATA_ROOTS:
        labels = by_kind.get(kind) or items_of(kind, 60)
        words = sorted({label.split()[0].strip('(),.') for label in labels.values() if label.split()})
        words = [word for word in words if len(word) >= 3]
        terms[kind] = random.sample(words, min(TERMS, len(words)))
    return terms


if __name__ == '__main__':
    fill, by_kind = fill_samples()
    samples = {'fill': fill, 'dois': doi_samples(), 'terms': term_samples(by_kind)}
    OUT.write_text(json.dumps(samples, indent=1, ensure_ascii=False) + '\n', encoding='utf-8')
    print({'fill': len(samples['fill']), 'dois': len(samples['dois']),
           'terms': sum(len(t) for t in samples['terms'].values())}, '->', OUT)
