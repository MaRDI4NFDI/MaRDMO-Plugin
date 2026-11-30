"""The samples of publication_ids.py: 100 arXiv IDs, 100 zbMATH numbers, 100 DOIs, deliberately with odd ones (#219).

Read-only, a pause before every request (3 s for arXiv, as arXiv asks).  Run once:

    cd ~/Work/MaRDMO-Plugin/dev-tests && python3 publication_ids_samples.py

Round 2 (``--periods``, in the plugin's environment, which cleans up the identifiers):
50 per period (old, middle, new) and source, none of round 1 or of items.json, into
publication_ids_2.json; DOIs from Crossref's and DataCite's random samples.  Round 3
(``--periods --round 3``): 10 per period and source (3 of them from the portal), none of
rounds 1 and 2, into publication_ids_3.json.

Writes publication_ids.json: ``{"arxiv": [...], "zbmath": [...], "doi": [...]}``, each entry
``{"typed": what the user types, "group": why it was chosen}``.

- arXiv: 50 from the MaRDI Portal (plain, old style, with version, with "ARXIV:", arXiv DOIs
  without arXiv ID, preprints that carry their journal DOI, as links) and 50 from arXiv
  (recent, 2007-2014 with four digits, the 1990s, cross-listed, other fields, withdrawn), plus
  typed oddities (invalid, unknown, subject class).
- zbMATH: from zbMATH Open (articles with and without DOI by DE and Zbl number, books,
  collection articles, JFM, unreviewed ones without Zbl number), from the portal, and typed
  oddities (links, "Zbl", "an:", zeros, invalid).
- DOI: the DOIs of the publication lists in items.json (portal, Wikidata, Crossref, DataCite,
  preprints, books, odd characters).
"""
import json
import random
import re
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path

import requests

HERE = Path(__file__).parent
OUT = HERE / 'publication_ids.json'
AGENT = 'MaRDMO-tests (https://github.com/MaRDI4NFDI/MaRDMO-Plugin)'
SPARQL = 'https://query.portal.mardi4nfdi.de/sparql'
PREFIXES = 'PREFIX wdt: <https://portal.mardi4nfdi.de/prop/direct/>\n'
ATOM = '{http://www.w3.org/2005/Atom}'
random.seed(219)


def get(url, pause=1.0, **params):
    time.sleep(pause)
    response = requests.get(url, params=params, headers={'User-Agent': AGENT}, timeout=120)
    response.raise_for_status()
    return response


def portal(query):
    time.sleep(2)
    response = requests.post(SPARQL, data={'query': PREFIXES + query}, timeout=180,
                             headers={'User-Agent': AGENT, 'Accept': 'application/sparql-results+json'})
    response.raise_for_status()
    return [{key: value['value'] for key, value in row.items()} for row in response.json()['results']['bindings']]


def arxiv_ids(search, count, sort='submittedDate', order='descending', start=0):
    feed = ET.fromstring(get('https://export.arxiv.org/api/query', pause=3, search_query=search, start=start,
                             max_results=count, sortBy=sort, sortOrder=order).text)
    return [entry.find(f'{ATOM}id').text.rsplit('/abs/', 1)[1] for entry in feed.findall(f'{ATOM}entry')]


def zbmath(search, count, page=0):
    '''Documents of a zbMATH search; a page beyond the results (zbMATH: 404) gives the first page.'''
    try:
        result = get('https://api.zbmath.org/v1/document/_search', search_string=search, page=page,
                     results_per_page=count).json().get('result') or []
    except requests.exceptions.HTTPError as error:
        if error.response is None or error.response.status_code != 404:
            raise
        return zbmath(search, count) if page else []
    return [document for document in result if document.get('id')]


def has_doi(document):
    return any(link.get('type') == 'doi' for link in document.get('links') or [])


def arxiv_samples():
    samples = []

    def add(group, typed):
        samples.append({'typed': typed, 'group': group})
    for row in portal('SELECT ?v WHERE { ?i wdt:P21 ?v FILTER(REGEX(?v, "^[0-9]{4}[.][0-9]{4,5}$")) } '
                      f'OFFSET {random.randint(0, 300000)} LIMIT 15'):
        add('portal', f"arxiv:{row['v']}")
    for row in portal('SELECT ?v WHERE { ?i wdt:P21 ?v FILTER(CONTAINS(?v, "/")) } '
                      f'OFFSET {random.randint(0, 2000)} LIMIT 8'):
        add('portal, old style', f"arxiv:{row['v']}")
    for row in portal('SELECT ?v WHERE { ?i wdt:P21 ?v FILTER(REGEX(?v, "v[0-9]+$")) } LIMIT 5'):
        add('portal, stored with version', f"arxiv:{row['v']}")
    for row in portal('SELECT ?v WHERE { ?i wdt:P21 ?v FILTER(STRSTARTS(LCASE(?v), "arxiv")) } LIMIT 2'):
        add('portal, stored with prefix', f"arxiv:{row['v'].split(':', 1)[1]}")
    for row in portal('SELECT ?d WHERE { ?i wdt:P27 ?d FILTER(STRSTARTS(?d, "10.48550/")) '
                      'FILTER NOT EXISTS { ?i wdt:P21 ?x } } LIMIT 7'):
        add('portal, arXiv DOI without arXiv ID', f"doi:{row['d']}")
    for row in portal('SELECT ?v ?d WHERE { ?i wdt:P21 ?v ; wdt:P27 ?d FILTER(!STRSTARTS(?d, "10.48550/")) } '
                      f'OFFSET {random.randint(0, 2000)} LIMIT 8'):
        add('portal, preprint with journal DOI', f"arxiv:{row['v']}")
    for row in portal('SELECT ?v WHERE { ?i wdt:P21 ?v FILTER(REGEX(?v, "^[0-9]{4}[.][0-9]{5}$")) } '
                      f'OFFSET {random.randint(0, 100000)} LIMIT 5'):
        add('portal, as link', f"arxiv:https://arxiv.org/abs/{row['v']}v1")
    for arxiv_id in arxiv_ids('cat:math.NA', 10):
        add('arXiv, recent', f'arxiv:{arxiv_id}')
    for arxiv_id in arxiv_ids('cat:math.OC AND submittedDate:[200801010000 TO 201412312359]', 8):
        add('arXiv, four digits (2007-2014)', f'arxiv:{arxiv_id}')
    for arxiv_id in arxiv_ids('cat:hep-th', 8, order='ascending'):
        add('arXiv, the 1990s', f'arxiv:{arxiv_id}')
    for arxiv_id in arxiv_ids('cat:stat.ML AND cat:cs.LG', 8):
        add('arXiv, cross-listed', f'arxiv:{arxiv_id}')
    for arxiv_id in arxiv_ids('cat:q-bio.PE', 6):
        add('arXiv, another field', f'arxiv:{arxiv_id}')
    for arxiv_id in arxiv_ids('co:withdrawn', 5):
        add('arXiv, withdrawn', f'arxiv:{arxiv_id}')
    for typed in ('arxiv:2301.123', 'arxiv:2312.99999', 'arxiv:math.GT/0309136', 'arxiv:arXiv: 1706.03762',
                  'doi:10.48550/arXiv.1706.03762v5', 'arxiv:https://arxiv.org/pdf/1706.03762v7.pdf'):
        add('typed oddity', typed)
    return samples


def zbmath_samples():
    samples = []

    def add(group, typed):
        samples.append({'typed': typed, 'group': group})
    with_doi = [document for document in zbmath('dt:j py:2015-2020', 60, page=random.randint(0, 50))
                if has_doi(document) and document.get('identifier')]
    for document in with_doi[:12]:
        add('article with DOI, DE number', f"zbmath:{document['id']}")
    for document in with_doi[12:24]:
        add('article with DOI, Zbl number', f"zbmath:{document['identifier']}")
    without_doi = [document for document in zbmath('dt:j py:1965-1975', 60, page=random.randint(0, 50))
                   if not has_doi(document)]
    for document in without_doi[:10]:
        add('article without DOI', f"zbmath:{document['identifier'] or document['id']}")
    for document in zbmath('dt:b', 10, page=random.randint(0, 200)):
        add('book', f"zbmath:{document['id']}")
    for document in zbmath('dt:a', 10, page=random.randint(0, 200)):
        add('collection article', f"zbmath:{document['identifier'] or document['id']}")
    for document in zbmath('py:1900', 8, page=random.randint(0, 20)):
        add('JFM', f"zbmath:{document['identifier'] or document['id']}")
    unreviewed = [document for document in zbmath('py:2026', 40) if not document.get('identifier')]
    for document in unreviewed[:6]:
        add('unreviewed, without Zbl number', f"zbmath:{document['id']}")
    for document in unreviewed[6:9]:
        add('unreviewed, as zbMATH shows it', f"zbmath:Zbl {document['id']:08d}")
    for row in portal('SELECT ?de ?zbl WHERE { ?i wdt:P1451 ?de ; wdt:P225 ?zbl FILTER(CONTAINS(?zbl, ".")) } '
                      f'OFFSET {random.randint(0, 500000)} LIMIT 10'):
        add('portal', f"zbmath:{row['de'] if random.random() < 0.5 else row['zbl']}")
    for document in with_doi[24:29]:
        add('as link', f"zbmath:https://zbmath.org/?q=an:{document['identifier']}")
    for document in with_doi[29:33]:
        add('with "Zbl"', f"zbmath:Zbl {document['identifier']}")
    for typed in ('zbmath:1332.6005', 'zbmath:0', 'zbmath:arXiv:2607.28872', 'zbmath:an:1406.35106',
                  'zbmath:99999999', 'zbmath:900039260'):
        add('typed oddity', typed)
    return samples


def doi_samples():
    items = json.loads((HERE / 'items.json').read_text(encoding='utf-8'))
    seen, samples = set(), []
    for key in ('publication_dois', 'publication_sources', 'publication_sources_2', 'publication_sources_3',
                'publication_duplicates'):
        for entry in items.get(key, []):
            typed = entry.get('typed') or f"doi:{entry['doi']}"
            if typed.lower() not in seen:
                seen.add(typed.lower())
                samples.append({'typed': typed, 'group': f"{key}: {entry.get('group', '')}"})
    return samples[:100]


# --- Round 2: 50 per period and source, none used before ------------------------------------

PERIODS = ('old', 'middle', 'new')
PER_PERIOD = 50
PORTAL = 10   # per period and source from the MaRDI Portal
EACH = None   # samples per arXiv category, zbMATH search and Crossref prefix (None: as many as fit)
EXTRAS = 1.0  # share of the DataCite, preprint and JOSS samples of the new DOIs
ARXIV_PERIODS = {  # (from, to, categories); old-style IDs end in April 2007
    'old': ('199101010000', '200703312359', ['hep-th', 'math.AG', 'cond-mat.stat-mech', 'quant-ph', 'math.NA',
                                             'nlin.CD', 'astro-ph', 'cs.DS']),
    'middle': ('200704010000', '201412312359', ['math.OC', 'math.PR', 'cs.DS', 'physics.flu-dyn', 'stat.ME',
                                                'q-bio.PE', 'math.AP', 'cs.IT']),
    'new': ('201501010000', '202612312359', ['cs.LG', 'math.NA', 'eess.SP', 'astro-ph.CO', 'econ.EM', 'q-fin.MF',
                                             'math.CO', 'physics.comp-ph']),
}
ARXIV_PORTAL = {  # portal arXiv IDs of the period: old style, four digits, five digits
    'old': 'CONTAINS(?v, "/")',
    'middle': 'REGEX(?v, "^[0-9]{4}[.][0-9]{4}(v[0-9]+)?$")',
    'new': 'REGEX(?v, "^[0-9]{4}[.][0-9]{5}(v[0-9]+)?$")',
}
ZBMATH_PERIODS = {'old': ['py:1868-1900', 'py:1901-1930', 'py:1931-1959'],
                  'middle': ['py:1960-1975', 'py:1976-1990', 'py:1991-2000'],
                  'new': ['py:2001-2012', 'py:2013-2022', 'py:2023-2026']}
ZBMATH_TYPES = ['j', 'b', 'a']
DOI_PERIODS = {'old': ('1900', '1989'), 'middle': ('1990', '2010'), 'new': ('2011', '2026')}
# Publishers of mathematics: Springer, SIAM, AMS, Elsevier, Wiley, EMS, Taylor & Francis, IOP, De Gruyter, CUP
DOI_PREFIXES = ['10.1007', '10.1137', '10.1090', '10.1016', '10.1002', '10.4171', '10.1080', '10.1088', '10.1515',
                '10.1017']


def used_before():
    '''The identifiers of the rounds so far and of the publication lists in items.json, as the plugin cleans them up.'''
    from MaRDMO.core.ids import publication_identifier  # noqa: PLC0415 (needs the plugin's environment)
    typed = [entry['typed'] for path in (OUT, HERE / 'publication_ids_2.json') if path.exists()
             for entries in json.loads(path.read_text(encoding='utf-8')).values() for entry in entries]
    typed += [entry.get('typed') or f"doi:{entry['doi']}"
              for key, entries in json.loads((HERE / 'items.json').read_text(encoding='utf-8')).items()
              if key.startswith('publication') for entry in entries]
    return {(identifier[0], identifier[1].upper()) for text in typed if (identifier := publication_identifier(text))}


class Collector:
    '''The samples of one source, without those used before or twice.'''

    def __init__(self, used):
        from MaRDMO.core.ids import publication_identifier  # noqa: PLC0415
        self.identifier, self.used, self.samples = publication_identifier, set(used), []

    def add(self, period, group, typed):
        identifier = self.identifier(typed)
        key = (identifier[0], identifier[1].upper()) if identifier else typed
        if key in self.used:
            return False
        self.used.add(key)
        self.samples.append({'typed': typed, 'group': f'{period}: {group}', 'period': period})
        return True

    def count(self, period):
        return sum(1 for sample in self.samples if sample['period'] == period)


def arxiv_periods(used):
    found = Collector(used)
    for period in PERIODS:
        start, end, categories = ARXIV_PERIODS[period]
        for row in portal(f'SELECT ?v WHERE {{ ?i wdt:P21 ?v FILTER({ARXIV_PORTAL[period]}) }} '
                          f'OFFSET {random.randint(0, 3000 if period == "old" else 60000)} LIMIT {PORTAL}'):
            found.add(period, 'portal', f"arxiv:{row['v']}")
        for category in categories:
            want = PER_PERIOD - found.count(period)
            if want <= 0:
                break
            for arxiv_id in arxiv_ids(f'cat:{category} AND submittedDate:[{start} TO {end}]', EACH or 6,
                                      order='ascending', start=random.randint(0, 400)):
                group = 'typed with version and link' if random.random() < 0.15 else category
                typed = (f'arxiv:https://arxiv.org/abs/{arxiv_id}' if group != category else
                         f"arxiv:{re.sub(r'v[0-9]+$', '', arxiv_id)}")
                found.add(period, group, typed)
                if found.count(period) >= PER_PERIOD:
                    break
    return found.samples


def zbmath_periods(used):
    found = Collector(used)
    portal_ranges = {'old': (0, 300000), 'middle': (300000, 2500000), 'new': (2500000, 4400000)}
    for period in PERIODS:
        low, high = portal_ranges[period]
        for row in portal('SELECT ?de ?zbl WHERE { ?i wdt:P1451 ?de ; wdt:P225 ?zbl FILTER(CONTAINS(?zbl, ".")) } '
                          f'OFFSET {random.randint(low, high)} LIMIT {PORTAL}'):
            found.add(period, 'portal', f"zbmath:{row['de'] if random.random() < 0.5 else row['zbl']}")
        searches = [f'{years} dt:{kind}' for years in ZBMATH_PERIODS[period] for kind in ZBMATH_TYPES]
        random.shuffle(searches)
        for search in searches * 2:
            if found.count(period) >= PER_PERIOD:
                break
            for document in zbmath(search, 20, page=random.randint(0, 30))[:EACH or 4]:
                number = document.get('identifier') if random.random() < 0.5 else None
                typed = f"zbmath:{number}" if number and '.' in number else f"zbmath:{document['id']}"
                kind = 'without Zbl number' if not document.get('identifier') else (
                    'with DOI' if has_doi(document) else 'without DOI')
                found.add(period, f"{search.split()[1]} {kind}", typed)
                if found.count(period) >= PER_PERIOD:
                    break
    return found.samples


def crossref_sample(prefix, start, end, count, kind='journal-article'):
    response = get('https://api.crossref.org/works', pause=1,
                   filter=f'prefix:{prefix},from-pub-date:{start},until-pub-date:{end},type:{kind}', sample=count,
                   select='DOI')
    return [item['DOI'] for item in response.json()['message']['items']]


def datacite_sample(query, count):
    response = get('https://api.datacite.org/dois', pause=1, query=query, random='true', **{'page[size]': count})
    return [item['id'] for item in response.json()['data']]


def doi_periods(used):
    found = Collector(used)
    for period in PERIODS:
        start, end = DOI_PERIODS[period]
        for row in portal('SELECT ?d ?t WHERE { ?i wdt:P27 ?d ; wdt:P28 ?t '
                          f'FILTER(YEAR(?t) >= {start} && YEAR(?t) <= {end} && !STRSTARTS(?d, "10.48550/")) }} '
                          f'OFFSET {random.randint(0, 20000)} LIMIT {PORTAL}'):
            found.add(period, 'portal', f"doi:{row['d']}")
        if period == 'new':
            for doi in datacite_sample('types.resourceTypeGeneral:Software AND subjects.subject:mathematics',
                                       max(1, round(4 * EXTRAS))):
                found.add(period, 'DataCite software', f'doi:{doi}')
            for doi in datacite_sample('publisher:Zenodo AND types.resourceTypeGeneral:Text', max(1, round(4 * EXTRAS))):
                found.add(period, 'DataCite, Zenodo text', f'doi:{doi}')
            preprints = ['10.21203', '10.2139', '10.1101']
            for prefix in preprints if EXTRAS >= 1 else random.sample(preprints, 1):
                for doi in crossref_sample(prefix, start, end, 2 if EXTRAS >= 1 else 1, kind='posted-content'):
                    found.add(period, f'preprint {prefix}', f'doi:{doi}')
            for doi in crossref_sample('10.21105', start, end, max(1, round(3 * EXTRAS))):
                found.add(period, 'JOSS', f'doi:{doi}')
        prefixes = list(DOI_PREFIXES)
        random.shuffle(prefixes)
        for prefix in prefixes * 3:
            if found.count(period) >= PER_PERIOD:
                break
            for doi in crossref_sample(prefix, start, end, EACH or 3):
                found.add(period, f'Crossref {prefix}', f'doi:{doi}')
                if found.count(period) >= PER_PERIOD:
                    break
        for prefix in ('10.1007', '10.1016'):
            for doi in crossref_sample(prefix, start, end, 1, kind='book-chapter'):
                found.add(period, 'book chapter', f'doi:{doi}')
    return found.samples


if __name__ == '__main__' and '--periods' in sys.argv:
    ROUND = int(sys.argv[sys.argv.index('--round') + 1]) if '--round' in sys.argv else 2
    random.seed(2190 + ROUND)
    if ROUND > 2:
        PER_PERIOD, PORTAL, EXTRAS, EACH = 10, 3, 0.25, 1
    before = used_before()
    found = {'arxiv': arxiv_periods(before), 'zbmath': zbmath_periods(before), 'doi': doi_periods(before)}
    OUT_2 = HERE / f'publication_ids_{ROUND}.json'
    OUT_2.write_text(json.dumps(found, indent=1, ensure_ascii=False) + '\n', encoding='utf-8')
    for source, samples in found.items():
        print(source, {period: sum(1 for s in samples if s['period'] == period) for period in PERIODS})
elif __name__ == '__main__':
    found = {'arxiv': arxiv_samples(), 'zbmath': zbmath_samples(), 'doi': doi_samples()}
    OUT.write_text(json.dumps(found, indent=1, ensure_ascii=False) + '\n', encoding='utf-8')
    print({source: len(samples) for source, samples in found.items()}, '->', OUT)
    for source, samples in found.items():
        groups = {}
        for sample in samples:
            groups[sample['group']] = groups.get(sample['group'], 0) + 1
        print(source, groups)
