'''Sum up the results of paper_check.py, offline.

Plain Python, no Django and no portal::

    python3 dev-tests/paper_check_report.py [results folder]

(default dev-tests/results/paper-check).  Per source of the corpus: where the
dropdown found the publication (portal, Wikidata, new, nothing), errors,
unreachable services, problems that prevent the export, what a new publication
brings along (authors with ORCID iD or portal/Wikidata ID, journals, classes,
languages), and times; with example identifiers.
'''
import json
import re
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).parent
FOLDER = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE / 'results' / 'paper-check'
EXAMPLES = 4
SOURCES = ('crossref', 'datacite', 'arxiv', 'zbmath', 'zenodo')


def general(message):
    message = re.sub(r'"[^"]*"|“[^”]*”', '"…"', message)
    message = re.sub(r'\b(mardi|wikidata|user|new):\S+', r'\1:…', message)
    return re.sub(r'\d+', 'N', message)


def where(result):
    if result.get('error'):
        return 'error'
    if result.get('not offered'):
        return 'not offered'
    return (result.get('chosen') or '?').split(':', 1)[0]


def answers(result, key):
    return (result.get('after preview') or result.get('filled') or {}).get(key, [])


def show(title, counter, examples):
    if not counter:
        return
    print(f'\n  {title}:')
    for key, count in counter.most_common(25):
        print(f'    {count:5}  {key}')
        print(f'           e.g. {", ".join(examples[key][:EXAMPLES])}')


def report(source, results):
    print(f'\n=== {source}: {len(results)} checked')
    counters, examples = defaultdict(Counter), defaultdict(lambda: defaultdict(list))

    def count(group, key, typed):
        counters[group][key] += 1
        examples[group][key].append(typed)

    for result in results:
        typed = result['typed']
        count('found', where(result), typed)
        count('group', f"{result['group']} -> {where(result)}", typed)
        if result.get('error'):
            count('errors', result['error'].strip().splitlines()[-1][:160], typed)
            continue
        if result.get('unreachable'):
            count('unreachable', general(result['unreachable']), typed)
        if result.get('internal'):
            count('internal', 'internal failure of the export', typed)
        for message in set(map(general, result.get('problems') or [])):
            count('problems', message, typed)
        for message in set(map(general, result.get('hints') or [])):
            if 'Mathematical Model' not in message:      # the model's own hints are the same every time
                count('hints', message, typed)
        for row in result.get('duplicates') or []:
            count('duplicates', f"{row['action']}: {', '.join(map(general, row['reasons'])) or '-'}", typed)
        if where(result) != 'new':
            continue
        posted = result.get('to_post') or {}
        count('new items', f"{len(posted.get('items') or [])} new items", typed)
        for label, description in posted.get('items') or []:
            if not description.startswith(('scientific', 'research', 'book', 'preprint')):
                count('new kinds', re.sub(r'\(.*', '', description).strip() or '-', typed)
            else:
                count('new kinds', re.sub(r' \(doi.*', '', description), typed)
        for key, group in (('entry-type', 'entrytype'), ('language/name', 'language')):
            for value in answers(result, key) or ['-']:
                count(group, value, typed)
        authors = answers(result, 'author/id')
        orcids = [value for value in answers(result, 'author/orcid') if value]
        count('authors', f"{len(authors)} authors" if len(authors) < 6 else '6 or more authors', typed)
        count('author IDs', f"{sum(1 for value in authors if value.startswith('mardi:'))} on the portal, "
                            f"{sum(1 for value in authors if value.startswith('wikidata:'))} on Wikidata, "
                            f"{len(orcids)} with ORCID iD", typed)
        journals = [value for value in answers(result, 'journal/id') if value]
        count('journal', journals[0].split(':', 1)[0] if journals else 'none', typed)
    for group, title in (('found', 'Found where'), ('group', 'By group'), ('errors', 'Errors'),
                         ('internal', 'Internal failures'), ('unreachable', 'Unreachable'),
                         ('problems', 'Problems (prevent the export)'), ('duplicates', 'Duplicates'),
                         ('hints', 'Hints (besides the model)'), ('new items', 'New: items created'),
                         ('new kinds', 'New: descriptions of the new items'), ('entrytype', 'New: class'),
                         ('language', 'New: language'), ('authors', 'New: authors'),
                         ('author IDs', 'New: authors found'), ('journal', 'New: journal from')):
        show(title, counters[group], examples[group])
    seconds = [result['seconds'] for result in results if 'seconds' in result]
    if seconds:
        print(f"\n  time: total {sum(seconds) / 3600:.1f} h, median {statistics.median(seconds):.1f} s, "
              f"max {max(seconds):.0f} s; requests total {sum(result.get('requests', 0) for result in results)}")


results = [json.loads(path.read_text()) for path in sorted(FOLDER.glob('[0-9]*.json'))]
for source in SOURCES:
    chosen = [result for result in results if result['source'] == source]
    if chosen:
        report(source, chosen)
