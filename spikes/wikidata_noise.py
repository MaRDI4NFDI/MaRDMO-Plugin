"""Spike (#170): the noise filter of research problems -- which portal twins it would drop, what it keeps.

Read-only (portal SPARQL once, Wikidata's label search, QLever).  Local only.

    python dev-tests/spikes/wikidata_noise.py
"""
import json
import time
from collections import Counter
from pathlib import Path

import requests

HERE = Path(__file__).parent
ITEMS = json.loads((HERE.parent.parent / 'MaRDMO' / 'data' / 'items.json').read_text())
UA = 'MaRDMO-tests (https://github.com/MaRDI4NFDI/MaRDMO-Plugin)'
QLEVER = 'https://qlever.dev/api/wikidata'
NOISE = {
    'Q5': 'human', 'Q202444': 'given name', 'Q101352': 'family name', 'Q16521': 'taxon', 'Q7187': 'gene',
    'Q8054': 'protein', 'Q13442814': 'scholarly article', 'Q5633421': 'scientific journal',
    'Q737498': 'academic journal', 'Q571': 'book', 'Q1980247': 'chapter', 'Q3331189': 'version, edition or translation',
    'Q7725634': 'literary work', 'Q253623': 'patent', 'Q43305660': 'United States patent', 'Q11424': 'film',
    'Q5398426': 'television series', 'Q21191270': 'television series episode', 'Q482994': 'album',
    'Q134556': 'single', 'Q7366': 'song', 'Q7889': 'video game', 'Q3305213': 'painting', 'Q860861': 'sculpture',
    'Q486972': 'human settlement', 'Q79007': 'street', 'Q41176': 'building', 'Q4022': 'river', 'Q8502': 'mountain',
    'Q3863': 'asteroid', 'Q4830453': 'business', 'Q31855': 'research institute', 'Q3918': 'university',
    'Q4167410': 'Wikimedia disambiguation page', 'Q4167836': 'Wikimedia category', 'Q30612': 'clinical trial',
    'Q11446': 'ship', 'Q13406463': 'Wikimedia list article', 'Q10870555': 'report', 'Q28640': 'profession',
    'Q12737077': 'occupation', 'Q2020153': 'academic conference', 'Q41298': 'magazine', 'Q7397': 'software',
    'Q35127': 'website',
    # second round: what the first list kept
    'Q1266946': 'thesis', 'Q47461344': 'written work', 'Q212971': 'Request for Comments',
    'Q13433827': 'encyclopedia article', 'Q618779': 'award', 'Q1002697': 'periodical', 'Q2668072': 'collection',
    'Q2431196': 'audiovisual work', 'Q7302866': 'audio track', 'Q43229': 'organization', 'Q13226383': 'facility',
}
TERMS = ['microbial growth', 'travelling salesman', 'turbulence', 'heat transfer', 'protein folding',
         'climate change', 'image segmentation', 'traffic flow', 'line planning']
PREFIXES = '''PREFIX wd: <http://www.wikidata.org/entity/>
PREFIX wdt: <http://www.wikidata.org/prop/direct/>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
'''
SESSION = requests.Session()
SESSION.headers['User-Agent'] = UA


def post(url, query, timeout=90):
    time.sleep(1.5)
    response = SESSION.post(url, data={'query': query}, timeout=timeout,
                            headers={'Accept': 'application/sparql-results+json'})
    response.raise_for_status()
    return response.json()['results']['bindings']


def qid(binding):
    return binding['value'].rsplit('/', 1)[-1]


def noise_of(items):
    '''{item: {noise classes it is an instance of (or of a subclass)}} for *items*.'''
    rows = post(QLEVER, PREFIXES + f'''SELECT DISTINCT ?item ?noise WHERE {{
  VALUES ?item {{ {' '.join(f'wd:{i}' for i in sorted(set(items)))} }}
  ?item wdt:P31 ?class . ?class wdt:P279* ?noise .
  VALUES ?noise {{ {' '.join(f'wd:{n}' for n in NOISE)} }} }}''')
    found = {}
    for row in rows:
        found.setdefault(qid(row['item']), set()).add(qid(row['noise']))
    return found


def labels(items):
    found = {}
    items = sorted(set(items))
    for start in range(0, len(items), 300):
        rows = post(QLEVER, PREFIXES + f'''SELECT ?item ?label WHERE {{
  VALUES ?item {{ {' '.join(f'wd:{i}' for i in items[start:start + 300])} }}
  ?item rdfs:label ?label FILTER(lang(?label) = "en") }}''')
        found.update({qid(row['item']): row['label']['value'] for row in rows})
    return found


def main():
    twins = sorted({row['wd']['value'] for row in post('https://query.portal.mardi4nfdi.de/sparql', f'''
SELECT ?wd WHERE {{ ?item <https://portal.mardi4nfdi.de/prop/direct/P31>
  <https://portal.mardi4nfdi.de/entity/{ITEMS['research problem']}> ;
  <https://portal.mardi4nfdi.de/prop/direct/P12> ?wd . }}''')})
    dropped = noise_of(twins)
    names = labels(twins)
    print(f'{len(twins)} portal twins; dropped by the noise filter: {len(dropped)}')
    for item, classes in dropped.items():
        print(f'  DROPPED {item} {names.get(item)}: {[NOISE[c] for c in classes]}')
    for term in TERMS:
        time.sleep(1.5)
        hits = [hit['id'] for hit in SESSION.get('https://www.wikidata.org/w/api.php', params={
            'action': 'wbsearchentities', 'search': term, 'language': 'en', 'limit': 50, 'type': 'item',
            'format': 'json'}, timeout=30).json()['search']]
        noise = noise_of(hits)
        kept = [hit for hit in hits if hit not in noise]
        names = labels(hits)
        reasons = Counter(NOISE[c] for classes in noise.values() for c in classes)
        print(f'\n{term!r}: {len(hits)} hits, {len(kept)} kept; dropped as {reasons.most_common(8)}')
        print('  kept:', [names.get(item, item) for item in kept][:25])


if __name__ == '__main__':
    main()
