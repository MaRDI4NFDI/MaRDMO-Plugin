'''Sum up the results of portal_check.py, offline.

Plain Python, no Django and no portal::

    python3 dev-tests/portal_check_report.py [results folder] [type ...]

(default folder dev-tests/results/portal-check, default types: all checked).
Property names come from MaRDMO's data/properties.json (MARDMO, default
~/Work/MaRDMO-Plugin/MaRDMO).

Per type: how many items, errors (grouped by the exception), unreachable
services, internal failures, problems that prevent the export of the
unchanged portal item (grouped by message, names replaced), hints, duplicates,
and what the export would post although nothing was changed (by property),
with example QIDs; then times and requests.
'''
import json
import os
import re
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).parent
FOLDER = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE / 'results' / 'portal-check'
TYPES = sys.argv[2:] or [kind for kind in ('model', 'workflow', 'algorithm') if (FOLDER / kind).is_dir()]
CODE = Path(os.environ.get('MARDMO', Path.home() / 'Work' / 'MaRDMO-Plugin' / 'MaRDMO'))
PROPERTIES = {pid: name for name, pid in json.loads((CODE / 'data' / 'properties.json').read_text()).items()}
EXAMPLES = 5


def general(message):
    '''*message* with names, QIDs and numbers replaced, so that equal messages group.'''
    message = re.sub(r'"[^"]*"|“[^”]*”|\'[^\']*\'', '"…"', message)
    message = re.sub(r'\b(mardi|wikidata|user):\S+', r'\1:…', message)
    message = re.sub(r'\bQ\d+\b', 'Q…', message)
    return re.sub(r'\d+', 'N', message)


def lines(messages):
    return [str(message) for message in messages or []]


def statement_property(text):
    match = re.search(r'"property": \{"id": "(P\d+)"', text)
    return PROPERTIES.get(match.group(1), match.group(1)) if match else '?'


def show(title, counter, examples):
    if not counter:
        return
    print(f'\n  {title}:')
    for key, count in counter.most_common():
        print(f'    {count:5}  {key}')
        print(f'           e.g. {", ".join(examples[key][:EXAMPLES])}')


def report(kind):
    results = [json.loads(path.read_text()) for path in sorted((FOLDER / kind).glob('Q*.json'))]
    listed = FOLDER / f'{kind}-items.json'
    total = len(json.loads(listed.read_text())) if listed.exists() else '?'
    print(f'\n=== {kind}: {len(results)} of {total} checked')
    counters = defaultdict(Counter)
    examples = defaultdict(lambda: defaultdict(list))

    def count(group, key, qid):
        counters[group][key] += 1
        examples[group][key].append(qid)

    clean = 0
    for result in results:
        qid = result['qid']
        if result.get('error'):
            count('errors', result['error'].strip().splitlines()[-1][:160], qid)
            continue
        if result.get('unreachable'):
            count('unreachable', general(result['unreachable']), qid)
        if result.get('internal'):
            count('internal', 'internal failure of the export', qid)
        for message in set(map(general, lines(result.get('problems')))):
            count('problems', message, qid)
        for message in set(map(general, lines(result.get('hints')))):
            count('hints', message, qid)
        for row in result.get('duplicates') or []:
            count('duplicates', f"{row['action']}: {', '.join(map(general, row['reasons'])) or '-'}", qid)
        posted = result.get('to_post') or {}
        for entry in posted.get('items', []):
            count('posts', 'new item', qid)
        for _, text in posted.get('statements', []):
            count('posts', f'statement {statement_property(text)}', qid)
        for entry in posted.get('aliases', []):
            count('posts', 'alias', qid)
        if ('to_post' in result and not any(posted.values()) and not result.get('problems')
                and not result.get('unreachable')):
            clean += 1
    print(f'  clean (nothing to post, no problem): {clean}')
    print(f"  items with hints: {sum(1 for result in results if result.get('hints'))}")
    for group, title in (('errors', 'Errors'), ('internal', 'Internal failures'),
                         ('unreachable', 'Unreachable'), ('problems', 'Problems (prevent the export)'),
                         ('posts', 'Would post, although nothing was changed'), ('duplicates', 'Duplicates'),
                         ('hints', 'Hints')):
        show(title, counters[group], examples[group])
    seconds = [result['seconds'] for result in results if 'seconds' in result]
    requests = [result['requests'] for result in results if 'requests' in result]
    if seconds:
        slowest = sorted(results, key=lambda result: -result.get('seconds', 0))[:EXAMPLES]
        slow = ', '.join('{} {:.0f}s'.format(result['qid'], result['seconds']) for result in slowest)
        print(f'\n  time: total {sum(seconds) / 3600:.1f} h, median {statistics.median(seconds):.1f} s, '
              f'max {max(seconds):.0f} s ({slow})')
        print(f'  requests: total {sum(requests)}, median {statistics.median(requests):.0f}, max {max(requests)}')


for kind in TYPES:
    report(kind)
