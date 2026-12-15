"""Spike (3.2): portal search by wbsearchentities + a class/profile filter, against today's dropdown search.

Read-only.  Every MathModDB and MathAlgoDB item of a dropdown's classes on the MaRDI Portal is a target;
for each, the texts a person would type (prefixes, a distinctive word, two words, the full label,
aliases) are searched

- today: MaRDMO's own dropdown search (providers.search_options of the row, portal only: the
  profile facet search, or the class search for rows without a profile), and
- new: wbsearchentities (up to MAX_PAGES pages of 50), filtered by the classes and profiles of the
  hits (MaRDI's QLever), in the variants
    A  row class or row profile, no MaRDMO class of another family, no other profile
    B  A, or no class and no profile at all (bare items)            <- the rule decided 2026-12-14
    C  B, bare items after the others
    R1 B, plus items with only classes MaRDMO does not use (reading 1, for the clutter count)
  each sorted as the dropdowns sort (rank_by_search_term), the first 25 offered.

Every answer is cached (sqlite), the run is resumable and can be stopped any time; the report is
made from the cache.  Requests are spaced (PAUSE per worker, two workers) and name MaRDMO-tests.

Run in the RDMO app (Django for MaRDMO's own search and class families):

    cd ~/Work/test/rdmorganiser/rdmo-app
    env/bin/python ~/Work/MaRDMO-Plugin/dev-tests/spikes/portal_search.py targets
    env/bin/python ~/Work/MaRDMO-Plugin/dev-tests/spikes/portal_search.py run [--limit N]
    env/bin/python ~/Work/MaRDMO-Plugin/dev-tests/spikes/portal_search.py report
"""
import json
import os
import random
import re
import sqlite3
import statistics
import sys
import threading
import time
from collections import Counter, defaultdict
from itertools import zip_longest
from dataclasses import replace
from functools import cache
from pathlib import Path

import requests

APP = Path.home() / 'Work/test/rdmorganiser/rdmo-app'
sys.path.insert(0, str(APP))
os.chdir(APP)
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')

UA = 'MaRDMO-tests (https://github.com/MaRDI4NFDI/MaRDMO-Plugin)'
_original_request = requests.sessions.Session.request


def _request(self, method, url, **kwargs):
    '''Every request of this process names MaRDMO-tests, also those of MaRDMO's own code.'''
    headers = dict(kwargs.pop('headers', None) or {})
    headers['User-Agent'] = UA
    return _original_request(self, method, url, headers=headers, **kwargs)


requests.sessions.Session.request = _request

import django  # noqa: E402

django.setup()

from MaRDMO.components.dropdowns import rank_by_search_term  # noqa: E402
from MaRDMO.core.config import get_items  # noqa: E402
from MaRDMO.core.markers import class_contradicts, class_families  # noqa: E402
from MaRDMO.core.searches import PROFILES, PROVIDERS  # noqa: E402
from MaRDMO.providers import search_options  # noqa: E402

CACHE = Path.home() / '.cache' / 'mardmo-search-spike'
CACHE.mkdir(parents=True, exist_ok=True)
DB = CACHE / 'cache.sqlite'
REPORT = CACHE / 'report.md'
API = 'https://portal.mardi4nfdi.de/w/api.php'
QLEVER = 'https://qlever.portal.mardi4nfdi.de/sparql'
PREFIXES = '''PREFIX wd: <https://portal.mardi4nfdi.de/entity/>
PREFIX wdt: <https://portal.mardi4nfdi.de/prop/direct/>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
PREFIX skos: <http://www.w3.org/2004/02/skos/core#>
'''
PAUSE = 0.5          # seconds between two requests of one worker
MAX_PAGES = 3        # pages of 50 of wbsearchentities
OFFERED = 25         # options a dropdown shows per source
GETENT_EVERY = 20    # time a wbgetentities of the hits for every n-th search (the new search's second request)
SEED = 20261214

# The dropdown rows tested: the provider row of today's search and the item classes of its targets
ROWS = {
    'model': ('MathematicalModel', ['mathematical model']),
    'formula': ('MathematicalFormulation', ['formula']),
    'quantity': ('QuantityOrQuantityKind', ['quantity', 'kind of quantity']),
    'task': ('Task', ['computational task']),
    'problem': ('ResearchProblem', ['research problem']),
    'discipline': ('ResearchField', ['academic discipline']),
    'algorithm': ('Algorithm', ['algorithm']),
    'algorithmic task': ('AlgorithmicProblem', ['algorithmic task']),
    'software': ('Software', ['software']),
    'benchmark': ('Benchmark', ['benchmark']),
}
STOPWORDS = {'and', 'the', 'for', 'with', 'from', 'into', 'over', 'under', 'using', 'model', 'models', 'equation',
             'equations', 'problem', 'problems', 'method', 'methods', 'algorithm', 'of', 'in', 'on', 'to', 'a', 'an'}


# --- storage ---------------------------------------------------------------------------------------------

def db():
    connection = sqlite3.connect(DB, timeout=60, check_same_thread=False)
    connection.execute('PRAGMA journal_mode=WAL')
    connection.executescript('''
        CREATE TABLE IF NOT EXISTS targets (qid TEXT, row TEXT, label TEXT, lang TEXT, aliases TEXT,
                                            PRIMARY KEY (qid, row));
        CREATE TABLE IF NOT EXISTS queries (row TEXT, qid TEXT, kind TEXT, text TEXT, ord INTEGER,
                                            PRIMARY KEY (row, qid, kind));
        CREATE TABLE IF NOT EXISTS wbsearch (text TEXT, page INTEGER, hits TEXT, more INTEGER, ms REAL,
                                             error TEXT, PRIMARY KEY (text, page));
        CREATE TABLE IF NOT EXISTS today (row TEXT, text TEXT, options TEXT, failed TEXT, ms REAL, error TEXT,
                                          PRIMARY KEY (row, text));
        CREATE TABLE IF NOT EXISTS getent (text TEXT PRIMARY KEY, n INTEGER, ms REAL);
        CREATE TABLE IF NOT EXISTS claims (qid TEXT PRIMARY KEY, classes TEXT, profiles TEXT, twin INTEGER);
    ''')
    return connection


# --- targets and queries ------------------------------------------------------------------------------------

def sparql(query, timeout=300):
    time.sleep(1)
    response = requests.post(QLEVER, data={'query': PREFIXES + query}, timeout=timeout,
                             headers={'Accept': 'application/sparql-results+json'})
    response.raise_for_status()
    return response.json()['results']['bindings']


def qid_of(binding):
    return binding['value'].rsplit('/', 1)[-1]


def targets():
    '''Every item of the rows' classes, with its English (else mul) label and English aliases.'''
    items = get_items()
    connection = db()
    for row, (_, classes) in ROWS.items():
        values = ' '.join(f'wd:{items[name]}' for name in classes)
        rows = sparql(f'''SELECT ?item ?label ?lang WHERE {{
            VALUES ?class {{ {values} }} ?item wdt:P31 ?class .
            OPTIONAL {{ ?item rdfs:label ?label BIND(lang(?label) AS ?lang) FILTER(?lang IN ("en", "mul")) }} }}''')
        labels = defaultdict(dict)
        for binding in rows:
            labels[qid_of(binding['item'])]
            if 'label' in binding:
                labels[qid_of(binding['item'])][binding['lang']['value']] = binding['label']['value']
        aliases = defaultdict(list)
        for binding in sparql(f'''SELECT ?item ?alias WHERE {{
                VALUES ?class {{ {values} }} ?item wdt:P31 ?class .
                ?item skos:altLabel ?alias FILTER(lang(?alias) = "en") }}'''):
            aliases[qid_of(binding['item'])].append(binding['alias']['value'])
        for qid, by_lang in labels.items():
            lang = 'en' if 'en' in by_lang else ('mul' if 'mul' in by_lang else '')
            connection.execute('INSERT OR REPLACE INTO targets VALUES (?, ?, ?, ?, ?)',
                               (qid, row, by_lang.get(lang, ''), lang, json.dumps(sorted(aliases[qid]))))
        print(f'{row}: {len(labels)} items, {sum(1 for l in labels.values() if not l)} without label', flush=True)
    connection.commit()
    make_queries(connection)


def words(text):
    return [word for word in re.split(r'[\s,;:()\[\]/]+', text) if word]


def make_queries(connection):
    '''The texts a person would type for every target, in a shuffled order that alternates the rows.'''
    rows = connection.execute('SELECT qid, row, label, aliases FROM targets WHERE label != ""').fetchall()
    frequency = Counter(word.lower() for _, _, label, _ in rows for word in set(words(label)))
    by_row = defaultdict(list)
    for qid, row, label, aliases in rows:
        texts = {}
        for n in (3, 5, 8, 12):
            if len(label) > n:
                texts[f'p{n}'] = label[:n]
        texts['full'] = label
        tokens = words(label)
        if len(tokens) >= 2:
            texts['two'] = ' '.join(tokens[:2])
        candidates = [word for word in tokens[1:] if len(word) >= 4 and word.lower() not in STOPWORDS]
        if candidates:
            texts['word'] = min(candidates, key=lambda word: (frequency[word.lower()], -len(word)))
        for index, alias in enumerate(json.loads(aliases)[:2]):
            texts[f'alias{index + 1}'] = alias
        by_row[row].append([(qid, kind, text.strip()) for kind, text in texts.items() if len(text.strip()) >= 3])
    random.seed(SEED)
    for items in by_row.values():
        random.shuffle(items)
    order = 0
    connection.execute('DELETE FROM queries')
    for position in range(max(len(items) for items in by_row.values())):
        for row, items in by_row.items():
            if position < len(items):
                for qid, kind, text in items[position]:
                    connection.execute('INSERT OR REPLACE INTO queries VALUES (?, ?, ?, ?, ?)',
                                       (row, qid, kind, text, order))
                    order += 1
    connection.commit()
    print(f'{order} queries, {connection.execute("SELECT COUNT(DISTINCT lower(text)) FROM queries").fetchone()[0]} '
          f'distinct texts', flush=True)


# --- the two searches -------------------------------------------------------------------------------------

class Pacer:
    '''At most one request per PAUSE for a worker; waits longer after an error.'''

    def __init__(self):
        self.last = 0.0

    def wait(self, extra=0.0):
        delay = self.last + PAUSE + extra - time.monotonic()
        if delay > 0:
            time.sleep(delay)
        self.last = time.monotonic()


def wbsearch_worker(connection, texts, stop):
    pacer = Pacer()
    session = requests.Session()
    done = {text for (text,) in connection.execute('SELECT DISTINCT text FROM wbsearch WHERE page = 0 AND error IS NULL')}
    count = 0
    for text in texts:
        if stop.is_set():
            return
        if text in done:
            continue
        ids = []
        for page in range(MAX_PAGES):
            errors = 0
            while True:
                pacer.wait(extra=min(60, 5 * errors * errors))
                start = time.monotonic()
                try:
                    response = session.get(API, timeout=30, params={
                        'action': 'wbsearchentities', 'search': text, 'language': 'en', 'uselang': 'en',
                        'type': 'item', 'limit': 50, 'continue': page * 50, 'format': 'json'})
                    response.raise_for_status()
                    data = response.json()
                    if 'error' in data:
                        raise ValueError(data['error'])
                    break
                except (requests.RequestException, ValueError) as error:
                    errors += 1
                    if errors > 4:
                        connection.execute('INSERT OR REPLACE INTO wbsearch VALUES (?, ?, ?, ?, ?, ?)',
                                           (text, page, '[]', 0, None, str(error)[:300]))
                        connection.commit()
                        data = None
                        break
            if data is None:
                break
            hits = [{'id': hit['id'], 'label': hit.get('label', ''), 'description': hit.get('description', ''),
                     'match': hit.get('match', {}).get('type', '')} for hit in data.get('search', [])]
            ids += [hit['id'] for hit in hits]
            more = 1 if data.get('search-continue') else 0
            connection.execute('INSERT OR REPLACE INTO wbsearch VALUES (?, ?, ?, ?, ?, ?)',
                               (text, page, json.dumps(hits), more, (time.monotonic() - start) * 1000, None))
            connection.commit()
            if not more:
                break
        count += 1
        if count % GETENT_EVERY == 0 and ids:
            # The new search's second request: the classes and profiles of the first page's hits
            pacer.wait()
            start = time.monotonic()
            try:
                session.get(API, timeout=30, params={'action': 'wbgetentities', 'ids': '|'.join(ids[:50]),
                                                     'props': 'claims', 'format': 'json'}).raise_for_status()
                connection.execute('INSERT OR REPLACE INTO getent VALUES (?, ?, ?)',
                                   (text, len(ids[:50]), (time.monotonic() - start) * 1000))
                connection.commit()
            except requests.RequestException:
                pass


def today_worker(connection, pairs, stop):
    pacer = Pacer()
    done = set(connection.execute('SELECT row, text FROM today WHERE error IS NULL'))
    configs = {row: replace(PROVIDERS[key], sources=['mardi'], not_found=False, answers=None, creation=False)
               for row, (key, _) in ROWS.items()}
    for row, text in pairs:
        if stop.is_set():
            return
        if (row, text) in done:
            continue
        errors = 0
        while True:
            pacer.wait(extra=min(60, 5 * errors * errors))
            failed = []
            start = time.monotonic()
            try:
                options = search_options(configs[row], text, failed=failed)
                error = 'failed: ' + ','.join(failed) if failed else None
            except Exception as exception:  # noqa: BLE001 - record and go on
                options, error = [], repr(exception)[:300]
            if error and errors < 4:
                errors += 1
                continue
            break
        connection.execute('INSERT OR REPLACE INTO today VALUES (?, ?, ?, ?, ?, ?)',
                           (row, text, json.dumps([option['id'] for option in options]), json.dumps(failed),
                            (time.monotonic() - start) * 1000, error))
        connection.commit()


def run(limit=None):
    connection = db()
    rows = connection.execute('SELECT row, text FROM queries ORDER BY ord').fetchall()
    if not rows:
        sys.exit('no queries: run "targets" first')
    if limit:
        rows = rows[:limit]
    texts = list(dict.fromkeys(text.lower() for _, text in rows))
    pairs = list(dict.fromkeys((row, text.lower()) for row, text in rows))
    print(f'{len(texts)} texts to search, {len(pairs)} row searches of today', flush=True)
    stop = threading.Event()
    workers = [threading.Thread(target=wbsearch_worker, args=(db(), texts, stop), daemon=True),
               threading.Thread(target=today_worker, args=(db(), pairs, stop), daemon=True)]
    for worker in workers:
        worker.start()
    try:
        while any(worker.is_alive() for worker in workers):
            time.sleep(60)
            searched = connection.execute('SELECT COUNT(DISTINCT text) FROM wbsearch').fetchone()[0]
            today_done = connection.execute('SELECT COUNT(*) FROM today').fetchone()[0]
            print(time.strftime('%H:%M'), f'wbsearch {searched}/{len(texts)}, today {today_done}/{len(pairs)}',
                  flush=True)
    except KeyboardInterrupt:
        stop.set()
    print('done', flush=True)


# --- classes and profiles of the hits ----------------------------------------------------------------------

def retoday(sample=None, tag='fix'):
    '''Search again, with today's search as installed now, some of its texts.

    Without *sample*: the texts that the cleaned search text changes
    (fix/search-term); the other texts send the same query as before, so their
    results stay.  With *sample*: that many row searches drawn at random (seed
    20261215), for a change that touches every search (fix/rank-before-cut).
    The cache as it was is kept as cache-before-<tag>.sqlite.
    '''
    connection = db()
    backup = Path(DB).with_name(f'cache-before-{tag}.sqlite')
    if not backup.exists():
        connection.execute(f"VACUUM INTO '{backup}'")
    pairs = connection.execute('SELECT row, text FROM today ORDER BY row, text').fetchall()
    if sample:
        pairs = random.Random(20261215).sample(pairs, sample)
    else:
        from MaRDMO.sources.portal import prefix_query
        pairs = [(row, text) for row, text in pairs if prefix_query(text) != f'{text}*']
    print(f'{len(pairs)} row searches of today to search again', flush=True)
    connection.executemany('DELETE FROM today WHERE row = ? AND text = ?', pairs)
    connection.commit()
    today_worker(connection, pairs, threading.Event())
    print('done', flush=True)


def resolve_claims(connection):
    '''Classes, profiles and Wikidata twin (P12) of every hit not looked up yet, from MaRDI's QLever.'''
    hits = set()
    for (text,) in connection.execute('SELECT hits FROM wbsearch WHERE error IS NULL'):
        hits.update(hit['id'] for hit in json.loads(text))
    for (text,) in connection.execute('SELECT options FROM today'):
        hits.update(option.split(':', 1)[1] for option in json.loads(text) if option.startswith('mardi:'))
    hits.update(qid for (qid,) in connection.execute('SELECT DISTINCT qid FROM targets'))
    known = {qid for (qid,) in connection.execute('SELECT qid FROM claims')}
    todo = sorted(hits - known)
    print(f'claims: {len(todo)} items to look up', flush=True)
    for start in range(0, len(todo), 1500):
        chunk = todo[start:start + 1500]
        found = {qid: [set(), set(), 0] for qid in chunk}
        values = ' '.join(f'wd:{qid}' for qid in chunk)
        for binding in sparql(f'''SELECT ?item ?p ?o WHERE {{ VALUES ?item {{ {values} }}
                VALUES ?p {{ wdt:P31 wdt:P1460 wdt:P12 }} ?item ?p ?o }}'''):
            entry = found[qid_of(binding['item'])]
            prop = qid_of(binding['p'])
            if prop == 'P31':
                entry[0].add(qid_of(binding['o']))
            elif prop == 'P1460':
                entry[1].add(qid_of(binding['o']))
            else:
                entry[2] = 1
        connection.executemany('INSERT OR REPLACE INTO claims VALUES (?, ?, ?, ?)',
                               [(qid, json.dumps(sorted(c)), json.dumps(sorted(p)), t)
                                for qid, (c, p, t) in found.items()])
        connection.commit()


# --- report ----------------------------------------------------------------------------------------------------

@cache
def row_rule(row):
    items = get_items()
    classes = {items[name] for name in ROWS[row][1]}
    profiles = {items[PROFILES[name]] for name in ROWS[row][1] if name in PROFILES}
    return items[ROWS[row][1][0]], classes, profiles


def kind_of(hit_classes, hit_profiles, row):
    '''How the rule sees a hit: "ok" (A), "bare", "foreign" (only classes MaRDMO does not use), "conflict", "other".'''
    main, classes, profiles = row_rule(row)
    families = class_families()
    if class_contradicts(main, hit_classes) or (hit_profiles - profiles):
        return 'conflict'
    if hit_classes & classes or hit_profiles & profiles:
        return 'ok'
    if not hit_classes and not hit_profiles:
        return 'bare'
    if not any(qid in families for qid in hit_classes):
        return 'foreign'
    return 'other'


KINDS = {}
VARIANTS = {'A': {'ok'}, 'B': {'ok', 'bare'}, 'C': {'ok', 'bare'}, 'R1': {'ok', 'bare', 'foreign'}}


def offered(row, text, hits, claims, variant, pages):
    '''The QIDs the new search offers for *text* in *row*: the hits of the first *pages* pages, filtered and sorted.'''
    kept = []
    for hit in hits[:pages * 50]:
        kind = KINDS.get((hit['id'], row))
        if kind is None:
            kind = KINDS[(hit['id'], row)] = kind_of(*claims.get(hit['id'], (set(), set())), row)
        if kind in VARIANTS[variant]:
            option = {'id': f'mardi:{hit["id"]}', 'text': f'{hit["label"]} ({hit["description"]})', 'kind': kind}
            kept.append(option)
    kept.sort(key=lambda option: ((option['kind'] == 'bare') if variant == 'C' else 0,
                                  rank_by_search_term(option, text)))
    return [option['id'].split(':', 1)[1] for option in kept[:OFFERED]], kept[:OFFERED]


def rank(qid, options):
    return options.index(qid) + 1 if qid in options else None


def summary(ranks):
    n = len(ranks)
    if not n:
        return '–'
    found = lambda k: sum(1 for r in ranks if r and r <= k) / n  # noqa: E731
    return f'{found(10):.0%} ({found(25):.0%})'


def report():
    connection = db()
    resolve_claims(connection)
    claims = {qid: (set(json.loads(c)), set(json.loads(p))) for qid, c, p, _ in
              connection.execute('SELECT * FROM claims')}
    twins = {qid for qid, _, _, t in connection.execute('SELECT * FROM claims') if t}
    pages = defaultdict(list)
    for text, page, hits, more, ms, error in connection.execute('SELECT * FROM wbsearch ORDER BY text, page'):
        if error is None:
            pages[text].append((json.loads(hits), more, ms))
    today = {(row, text): json.loads(options) for row, text, options, _, _, error in
             connection.execute('SELECT * FROM today') if error is None}
    today_ms = [ms for (ms,) in connection.execute('SELECT ms FROM today WHERE error IS NULL')]
    today_errors = connection.execute('SELECT COUNT(*) FROM today WHERE error IS NOT NULL').fetchone()[0]
    queries = connection.execute('SELECT row, qid, kind, text FROM queries ORDER BY ord').fetchall()

    results = defaultdict(lambda: defaultdict(list))     # (row, kind) -> method -> ranks
    by_row = defaultdict(lambda: defaultdict(list))
    clutter = defaultdict(Counter)                       # row -> kind of the offered options (R1, 2 pages)
    gains, losses = defaultdict(list), defaultdict(list)
    done = 0
    for row, qid, kind, text in queries:
        key = text.lower()
        if key not in pages or (row, key) not in today:
            continue
        done += 1
        hits = [hit for page_hits, _, _ in pages[key] for hit in page_hits]
        ranks = {'today': rank(f'mardi:{qid}', today[(row, key)])}
        for variant in VARIANTS:
            for p in (1, 2, MAX_PAGES):
                ranks[f'{variant}{p}'] = rank(qid, offered(row, key, hits, claims, variant, p)[0])
        # H: today's options (those rule B keeps) and B2's, in turns
        old_options = [option.split(':', 1)[1] for option in today[(row, key)] if option.startswith('mardi:')]
        old_options = [q for q in old_options
                       if kind_of(*claims.get(q, (set(), set())), row) in VARIANTS['B']]
        merged = []
        for pair in zip_longest(old_options, offered(row, key, hits, claims, 'B', 2)[0]):
            merged += [q for q in pair if q and q not in merged]
        ranks['H'] = rank(qid, merged[:OFFERED])
        for method, value in ranks.items():
            results[(row, kind)][method].append(value)
            by_row[row][method].append(value)
            results[('all', kind)][method].append(value)
            by_row['all'][method].append(value)
        _, options = offered(row, key, hits, claims, 'R1', 2)
        clutter[row].update(option['kind'] for option in options)
        new = ranks['B2']
        old = ranks['today']
        if new and new <= 10 and not (old and old <= 10):
            gains[row].append((kind, text, qid, old, new))
        if old and old <= 10 and not (new and new <= 10):
            losses[row].append((kind, text, qid, old, new))

    lines = ['# Portal search spike: wbsearchentities + filter against today\'s dropdown search', '',
             f'{time.strftime("%Y-%m-%d %H:%M")}; {done} of {len(queries)} queries evaluated '
             f'({len({t for _, _, _, t in queries})} texts).', '',
             'Cells: share of queries whose target is among the first 10 options (first 25).  '
             'New search: rule and pages of 50 (B2 = rule B, 2 pages); H = today and B2 in turns.', '']
    methods = ['today', 'A1', 'B1', 'B2', f'B{MAX_PAGES}', 'C2', 'R12', 'H']
    lines += ['## By row', '', '| row | queries | ' + ' | '.join(methods) + ' |',
              '|---|---|' + '---|' * len(methods)]
    for row in [*ROWS, 'all']:
        if by_row[row]['today']:
            lines.append(f'| {row} | {len(by_row[row]["today"])} | '
                         + ' | '.join(summary(by_row[row][m]) for m in methods) + ' |')
    lines += ['', '## By kind of query (all rows)', '', '| kind | queries | ' + ' | '.join(methods) + ' |',
              '|---|---|' + '---|' * len(methods)]
    for kind in sorted({k for (r, k) in results if r == 'all'}):
        lines.append(f'| {kind} | {len(results[("all", kind)]["today"])} | '
                     + ' | '.join(summary(results[('all', kind)][m]) for m in methods) + ' |')
    lines += ['', '## What the new search offers (R1, 2 pages): kinds of the options', '',
              '| row | ok (A) | bare | foreign only (reading 1) |', '|---|---|---|---|']
    for row in ROWS:
        total = sum(clutter[row].values()) or 1
        lines.append(f'| {row} | {clutter[row]["ok"] / total:.0%} | {clutter[row]["bare"] / total:.0%} | '
                     f'{clutter[row]["foreign"] / total:.0%} |')

    # the targets: what the rule says about them (items with class, but conflicts or no profile)
    lines += ['', '## The targets under the rule', '', '| row | targets | ok | conflict | no profile | twin (P12) |',
              '|---|---|---|---|---|---|']
    for row in ROWS:
        qids = [qid for (qid,) in connection.execute('SELECT qid FROM targets WHERE row = ?', (row,))]
        _, _, profiles = row_rule(row)
        kinds = Counter(kind_of(*claims.get(qid, (set(), set())), row) for qid in qids)
        no_profile = sum(1 for qid in qids if profiles and not claims.get(qid, (set(), set()))[1] & profiles)
        lines.append(f'| {row} | {len(qids)} | {kinds["ok"]} | {kinds["conflict"]} | {no_profile} | '
                     f'{sum(1 for qid in qids if qid in twins)} |')

    # cost
    page_ms = [ms for value in pages.values() for _, _, ms in value if ms]
    pages_used = Counter(len(value) for value in pages.values())
    getent_ms = [ms for (ms,) in connection.execute('SELECT ms FROM getent')]
    lines += ['', '## Cost', '',
              f'- today: median {statistics.median(today_ms or [0]):.0f} ms per search (search + labels), '
              f'p90 {percentile(today_ms, 90):.0f} ms; {today_errors} failed',
              f'- wbsearchentities: median {statistics.median(page_ms or [0]):.0f} ms per page, '
              f'p90 {percentile(page_ms, 90):.0f} ms; pages fetched per text: '
              + ', '.join(f'{n}: {count}' for n, count in sorted(pages_used.items())),
              f'- wbgetentities (claims of 50 hits): median {statistics.median(getent_ms or [0]):.0f} ms, '
              f'p90 {percentile(getent_ms, 90):.0f} ms ({len(getent_ms)} samples)']

    for title, table in (('Found by B2 in the first 10, not by today', gains),
                         ('Found by today in the first 10, not by B2', losses)):
        lines += ['', f'## {title} (first 15 per row)', '']
        for row in ROWS:
            if table[row]:
                lines.append(f'**{row}** ({len(table[row])})')
                lines += [f'- {kind} "{text}" → {qid} (today {old}, B2 {new})'
                          for kind, text, qid, old, new in table[row][:15]]
    REPORT.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    print(f'written {REPORT}', flush=True)


def percentile(values, p):
    values = sorted(values)
    return values[min(len(values) - 1, int(len(values) * p / 100))] if values else 0


if __name__ == '__main__':
    command = sys.argv[1] if len(sys.argv) > 1 else 'report'
    if command == 'targets':
        targets()
    elif command == 'run':
        run(int(sys.argv[3]) if len(sys.argv) > 3 and sys.argv[2] == '--limit' else None)
    elif command == 'report':
        report()
    elif command == 'retoday':
        if len(sys.argv) > 3 and sys.argv[2] == '--sample':
            retoday(int(sys.argv[3]), sys.argv[4] if len(sys.argv) > 4 else 'sample')
        else:
            retoday()
    else:
        sys.exit(__doc__)
