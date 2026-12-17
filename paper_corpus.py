'''A fixed corpus of about 1500 publication identifiers, 300 per way into MaRDMO.

Read-only, a pause before every request (3 s for arXiv, as arXiv asks), about
30 requests.  Run once (``--force`` to make it again)::

    python3 dev-tests/paper_corpus.py

Writes paper_corpus.json: ``[{"typed": what the user types, "source": ..., "group": ...}]``.

- crossref: Crossref's random sample, 200 journal articles, 50 book chapters,
  50 proceedings articles
- datacite: DataCite's random listing of text-like resources (journal articles,
  preprints, reports, books, theses, ...), neither Zenodo nor arXiv
- arxiv: ``arxiv:<ID>``, 30 from each of ten categories, from a random place of
  the category's list
- zbmath: 150 by DE number (``zbmath:<DE>``), 150 by Zbl number
  (``zbmath:Zbl <number>``), from random pages of zbMATH Open
- zenodo: publications of Zenodo (DataCite's random listing), 150 by DOI,
  150 by ``zenodo:<record>``

Most zbMATH documents are on the portal already, some DOIs on Wikidata, the
rest are new: the lookup check (paper_check.py) covers all three ways.
'''
import json
import random
import re
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path

import requests

HERE = Path(__file__).parent
OUT = HERE / 'paper_corpus.json'
AGENT = 'MaRDMO-tests (https://github.com/MaRDI4NFDI/MaRDMO-Plugin)'
ATOM = '{http://www.w3.org/2005/Atom}'
SEED = 20261205
# Per resource type, as DataCite's random listing gives one type only for a query of several
DATACITE_TYPES = {'JournalArticle': 70, 'Preprint': 50, 'Text': 50, 'Report': 30, 'Book': 20, 'BookChapter': 20,
                  'Dissertation': 30, 'ConferencePaper': 30}
ZENODO_TYPES = {'JournalArticle': 50, 'Preprint': 25, 'Text': 25, 'ConferencePaper': 20, 'Report': 15,
                'BookChapter': 15}
ARXIV_CATEGORIES = ('math.NA', 'math.AP', 'math.OC', 'math.PR', 'math.CO', 'cs.LG', 'cs.DS', 'stat.ML',
                    'physics.comp-ph', 'q-bio.PE')

rng = random.Random(SEED)


def get(url, pause=1.0, **params):
    time.sleep(pause)
    response = requests.get(url, params=params, headers={'User-Agent': AGENT}, timeout=120)
    response.raise_for_status()
    return response


def crossref():
    found = []
    for kind, count in (('journal-article', 200), ('book-chapter', 50), ('proceedings-article', 50)):
        while sum(1 for entry in found if entry['group'] == kind) < count:
            needed = min(100, count - sum(1 for entry in found if entry['group'] == kind))
            items = get('https://api.crossref.org/works', filter=f'type:{kind}', sample=needed,
                        select='DOI').json()['message']['items']
            seen = {entry['typed'] for entry in found}
            found += [{'typed': f"doi:{item['DOI']}", 'source': 'crossref', 'group': kind}
                      for item in items if f"doi:{item['DOI']}" not in seen]
    return found


def datacite(query, count, source, typed):
    found, seen = [], set()
    while len(found) < count:
        data = get('https://api.datacite.org/dois', query=query, random='true',
                   **{'page[size]': min(100, count - len(found))}).json()['data']
        for item in data:
            if item['id'] in seen:
                continue
            seen.add(item['id'])
            kind = (item['attributes'].get('types') or {}).get('resourceTypeGeneral') or '?'
            found.append({'typed': typed(item['id']), 'source': source, 'group': kind})
    return found[:count]


def arxiv():
    found = []
    for category in ARXIV_CATEGORIES:
        start = rng.randrange(0, 5000)
        feed = ET.fromstring(get('https://export.arxiv.org/api/query', pause=3, search_query=f'cat:{category}',
                                 start=start, max_results=30, sortBy='submittedDate', sortOrder='descending').text)
        for entry in feed.findall(f'{ATOM}entry'):
            arxiv_id = entry.find(f'{ATOM}id').text.rsplit('/abs/', 1)[1]
            found.append({'typed': f"arxiv:{re.sub(r'v[0-9]+$', '', arxiv_id)}",
                          'source': 'arxiv', 'group': category})
    return found


def zbmath():
    found, seen = [], set()
    while len(found) < 300:
        # A random year and page (deep pages of one search are not served)
        year, page = rng.randrange(1950, 2026), rng.randrange(0, 50)
        result = get('https://api.zbmath.org/v1/document/_search', search_string=f'py:{year}', page=page,
                     results_per_page=100).json().get('result') or []
        for document in result:
            de, zbl = document.get('id'), document.get('identifier')
            if not de or de in seen:
                continue
            seen.add(de)
            # A preprint record's identifier is its arXiv ID ("arXiv:2103.01068"), not a Zbl number
            by_zbl = len(found) % 2 == 1 and zbl and re.fullmatch(r'\d{4}\.\d{5}', zbl)
            found.append({'typed': f'zbmath:Zbl {zbl}' if by_zbl else f'zbmath:{de}', 'source': 'zbmath',
                          'group': 'Zbl number' if by_zbl else 'DE number'})
            if len(found) >= 300:
                break
    return found


def by_types(types, condition, source, typed, factor=1):
    found = []
    for kind, count in types.items():
        found += datacite(f'types.resourceTypeGeneral:{kind} AND {condition}', count * factor, source, typed)
    return found


def zenodo():
    records = by_types(ZENODO_TYPES, 'prefix:10.5281', 'zenodo', lambda doi: doi, factor=2)
    for number, entry in enumerate(records):
        record = entry['typed'].rsplit('zenodo.', 1)[-1]
        entry['typed'], entry['group'] = ((f'zenodo:{record}', f"{entry['group']}, by record") if number % 2
                                          else (f"doi:{entry['typed']}", f"{entry['group']}, by DOI"))
    return records


if __name__ == '__main__':
    if OUT.exists() and '--force' not in sys.argv:
        sys.exit(f'{OUT} exists (--force to make it again)')
    corpus = crossref()
    corpus += by_types(DATACITE_TYPES, 'NOT prefix:10.5281 AND NOT prefix:10.48550', 'datacite',
                       lambda doi: f'doi:{doi}')
    corpus += arxiv()
    corpus += zbmath()
    corpus += zenodo()
    OUT.write_text(json.dumps(corpus, indent=1, ensure_ascii=False) + '\n', encoding='utf-8')
    counts = {}
    for entry in corpus:
        counts.setdefault(entry['source'], {}).setdefault(entry['group'], 0)
        counts[entry['source']][entry['group']] += 1
    print(len(corpus), '->', OUT)
    for source, groups in counts.items():
        print(f'  {source} {sum(groups.values())}: {groups}')
