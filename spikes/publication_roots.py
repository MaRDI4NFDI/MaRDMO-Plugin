"""Spike (#224): which Wikidata root classes let real publications pass and stop software, data sets and journals.

A publication selected from Wikidata must be an instance of a subclass of a publication root (the
positive check decided for #224); its own classes are open-ended (review article, doctoral thesis, ...),
and Wikidata's class tree is messy (#170).  This measures candidate roots on items with a DOI:

- should pass: per publication class, SAMPLE items with a DOI (P356);
- should not:  items with a DOI that are an instance of a subclass of software, data set or
  scientific journal.

Per item: the candidate roots it reaches (P31/P279*, on QLever's full Wikidata), its own classes, and
whether the main graph of Wikidata's query service v2 knows it (publications are mostly in the
scholarly graph, where the class tree is not: the fallback of the check cannot place them).

Read-only, a pause of PAUSE s before every request, the test user agent.  Local only:

    python dev-tests/spikes/publication_roots.py     # writes dev-tests/results/publication-roots.json

Environment: SAMPLE / NEGATIVE_SAMPLE (items per group, default 10 / 40), SEED (default 2026), EXCLUDE (a
results file whose items are left out, for a fresh sample), OUT (file name in results/).

The rule decided for #224: a publication reaches a root of ROOTS_PUBLICATION and none of EXCLUDED.

Findings (2026-12-02).  The roots alone do not separate: on Wikidata data sets and journals are below
"publication" (40/40 each), software below "written work" (40/40).  With the exclusions:
- run 1 (results/publication-roots.json, 10 per class, 40 per exclusion): 150/150 publications pass,
  120/120 stopped;
- run 2 (publication-roots-2.json, SAMPLE=200 NEGATIVE_SAMPLE=200 SEED=2027 EXCLUDE=publication-roots.json):
  2491/2492 publications pass (the one stopped, Q120720904, is also a data set, bibliography and blog post),
  600/600 stopped.  Wikidata has fewer items with a DOI for review article (37), book (53), poster (3).
The main graph of v2 has none of the articles, theses, preprints, conference papers and editorials (they
are in the scholarly graph): the check needs QLever's full graph; its fallback cannot place them.
"""
import os
import json
import random
import time
from collections import Counter, defaultdict
from pathlib import Path

import requests

HERE = Path(__file__).parent
OUT = HERE.parent / 'results' / os.environ.get('OUT', 'publication-roots.json')
UA = 'MaRDMO-tests (https://github.com/MaRDI4NFDI/MaRDMO-Plugin)'
QLEVER = 'https://qlever.dev/api/wikidata'
V2_MAIN = 'https://query-next.wikidata.org/sparql'
PAUSE = 3
SAMPLE = int(os.environ.get('SAMPLE', 10))
NEGATIVE_SAMPLE = int(os.environ.get('NEGATIVE_SAMPLE', 40))
POOL = 20000   # items a sample is drawn from
random.seed(int(os.environ.get('SEED', 2026)))
PREFIXES = ('PREFIX wd: <http://www.wikidata.org/entity/>\nPREFIX wdt: <http://www.wikidata.org/prop/direct/>\n'
            'PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>\nPREFIX schema: <http://schema.org/>\n')

ROOTS = {
    'Q732577': 'publication', 'Q55915575': 'scholarly work', 'Q47461344': 'written work',
    'Q604733': 'presentation', 'Q429785': 'poster',
    # the exclusions of the rule
    'Q7397': 'software', 'Q1172284': 'data set', 'Q1002697': 'periodical',
}
ROOTS_PUBLICATION = {'Q732577', 'Q604733', 'Q429785'}
EXCLUDED = {'Q7397', 'Q1172284', 'Q1002697'}
# Should pass: items of these classes (direct P31) with a DOI
POSITIVE = {
    'Q13442814': 'scholarly article', 'Q7318358': 'review article', 'Q187685': 'doctoral thesis',
    'Q1907875': "master's thesis", 'Q1266946': 'thesis', 'Q571': 'book', 'Q1980247': 'chapter',
    'Q23927052': 'conference paper', 'Q580922': 'preprint', 'Q10870555': 'report', 'Q193495': 'monograph',
    'Q1143604': 'proceedings', 'Q429785': 'poster', 'Q604733': 'presentation', 'Q871232': 'editorial',
}
# Should not pass: items with a DOI that are an instance of a subclass of these
NEGATIVE = {'Q7397': 'software', 'Q1172284': 'data set', 'Q5633421': 'scientific journal'}
REQUESTS = Counter()


def ask(endpoint, query):
    '''The rows of *query* at *endpoint*, or ``None`` (the error is printed).'''
    time.sleep(PAUSE)
    REQUESTS[endpoint] += 1
    try:
        response = requests.post(endpoint, data=(PREFIXES + query).encode('utf-8'), timeout=120, headers={
            'User-Agent': UA, 'Content-Type': 'application/sparql-query; charset=UTF-8',
            'Accept': 'application/sparql-results+json'})
        if response.status_code != 200:
            print(f'  {endpoint}: HTTP {response.status_code} {response.text[:200]}')
            return None
        return response.json()['results']['bindings']
    except (requests.exceptions.RequestException, ValueError, KeyError) as error:
        print(f'  {endpoint}: {type(error).__name__} {str(error)[:200]}')
        return None


def qid(cell):
    return cell['value'].rsplit('/', 1)[1]


def sample(where, size, exclude=frozenset()):
    rows = ask(QLEVER, f'SELECT DISTINCT ?item WHERE {{ {where} }} LIMIT {POOL}') or []
    qids = sorted({qid(row['item']) for row in rows} - exclude)
    return sorted(random.sample(qids, min(size, len(qids))))


def values(name, qids):
    return f'VALUES ?{name} {{ {" ".join(f"wd:{q}" for q in qids)} }}'


def reached(qids):
    '''``{qid: {root}}``: the candidate roots each item reaches (P31/P279*).'''
    found = defaultdict(set)
    rows = ask(QLEVER, f'SELECT DISTINCT ?item ?root WHERE {{ {values("item", qids)} {values("root", ROOTS)} '
                       f'?item wdt:P31/wdt:P279* ?root . }}')
    for row in rows or []:
        found[qid(row['item'])].add(qid(row['root']))
    return found


def classes(qids):
    '''``{qid: [class label]}``: the own classes of each item.'''
    found = defaultdict(list)
    rows = ask(QLEVER, f'SELECT ?item ?class ?label WHERE {{ {values("item", qids)} ?item wdt:P31 ?class . '
                       f'OPTIONAL {{ ?class rdfs:label ?label FILTER(LANG(?label) = "en") }} }}')
    for row in rows or []:
        found[qid(row['item'])].append(row.get('label', {}).get('value') or qid(row['class']))
    return found


def in_main_graph(qids):
    '''The *qids* the main graph of v2 knows (it has their modification date).'''
    rows = ask(V2_MAIN, f'SELECT ?item WHERE {{ {values("item", qids)} ?item schema:dateModified ?m . }}')
    return None if rows is None else {qid(row['item']) for row in rows}


def publication(found):
    '''The rule of #224: a root of a publication, and no excluded class.'''
    return bool(found & ROOTS_PUBLICATION) and not found & EXCLUDED


def main():
    exclude = frozenset()
    if os.environ.get('EXCLUDE'):
        old = json.loads((HERE.parent / 'results' / os.environ['EXCLUDE']).read_text(encoding='utf-8'))
        exclude = frozenset(q for group in old['groups'] for q in group['qids'])
    groups = {}
    for class_qid, label in POSITIVE.items():
        groups[('pass', label)] = sample(f'?item wdt:P31 wd:{class_qid} ; wdt:P356 ?doi .', SAMPLE, exclude)
        print(f'pass  {label}: {len(groups[("pass", label)])}')
    for class_qid, label in NEGATIVE.items():
        groups[('stop', label)] = sample(f'?item wdt:P356 ?doi ; wdt:P31/wdt:P279* wd:{class_qid} .',
                                         NEGATIVE_SAMPLE, exclude)
        print(f'stop  {label}: {len(groups[("stop", label)])}')

    everything = sorted({q for qids in groups.values() for q in qids})
    roots, own, main_graph = defaultdict(set), defaultdict(list), set()
    for start in range(0, len(everything), 100):
        chunk = everything[start:start + 100]
        roots.update(reached(chunk))
        own.update(classes(chunk))
        known = in_main_graph(chunk)
        main_graph |= known or set()

    report = {'roots': ROOTS, 'groups': [], 'requests': dict(REQUESTS)}
    print(f"\n{'group':28} {'n':>4} " + ' '.join(f'{name[:11]:>11}' for name in ROOTS.values()) + '  rule  main')
    for (kind, label), qids in groups.items():
        per_root = {root: sum(root in roots[q] for q in qids) for root in ROOTS}
        anyone = sum(publication(roots[q]) for q in qids)
        main = sum(q in main_graph for q in qids)
        print(f'{kind + " " + label:28} {len(qids):4} ' + ' '.join(f'{per_root[r]:11}' for r in ROOTS)
              + f' {anyone:5} {main:5}')
        wrong = [q for q in qids if publication(roots[q]) != (kind == 'pass')]
        report['groups'].append({'kind': kind, 'label': label, 'qids': qids, 'per_root': per_root, 'any': anyone,
                                 'main_graph': main, 'wrong': [{'qid': q, 'roots': sorted(roots[q]),
                                                                'classes': own[q]} for q in wrong]})
    print('\nwrong by the rule (a publication stopped / a non-publication passing):')
    for group in report['groups']:
        for item in group['wrong']:
            print(f"  {group['kind']} {group['label']}: {item['qid']} roots {[ROOTS[r] for r in item['roots']]} "
                  f"classes {item['classes'][:4]}")
    print('requests:', dict(REQUESTS))
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(report, indent=1, ensure_ascii=False), encoding='utf-8')


if __name__ == '__main__':
    main()
