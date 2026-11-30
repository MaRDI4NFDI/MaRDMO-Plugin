"""Real DOIs, arXiv IDs and zbMATH numbers through everything #219 does with a publication.

Run with pytest in the plugin's test environment (read-only, a pause before every
request; nothing is posted, no project is made):

    cd ~/Work/MaRDMO-Plugin
    QUESTIONNAIRE=~/Work/MaRDMO-Questionnaire/catalog \\
        pytest dev-tests/publication_ids.py --force-enable-socket -p no:cacheprovider -q -s

The samples are publication_ids.json (publication_ids_samples.py).  Per sample (``typed``
is what the user types):

1. the clean-up and check (``publication_identifier``, ``identifier_problem``);
2. the dropdown (``publication_options``), searched afresh: what it offers, how long;
3. the lookup of a new publication (``citation_of``): the sources that know it, the one
   used, what it lacks, the identifiers the sources add (``merged_identifiers``);
4. what the export writes (``exported_identifiers``) and whether each is valid;
5. the duplicate check before the export (``find_publications_by_identifiers``).

Findings are contradictions between them (the dropdown offers a new or a Wikidata
publication the duplicate check finds on the portal; two portal items), failed or slow
searches, no citation or one without title or authors, an arXiv paper without arXiv ID,
a zbMATH document without its numbers, invalid identifiers in the export.  Writes
results/publication-ids.json; prints a table per source and the findings.
Environment: SAMPLES (publication_ids_2.json: round 2, by period; results to
results/publication-ids-2.json), SOURCES (arxiv,zbmath,doi), LIMIT (per source), ONLY
(numbers, per source).
"""
import json
import os
import time
from pathlib import Path

import pytest
from django.core.cache import cache

from MaRDMO.components import dropdowns
from MaRDMO.components.publication.utils import citation_of
from MaRDMO.components.publication.worker import (
    CITATION_SOURCES,
    IDENTIFIER_PROPERTIES,
    best_citation,
    exported_identifiers,
    merged_identifiers,
    typed_identifiers,
)
from MaRDMO.components.validators import identifier_problem
from MaRDMO.core.config import get_options
from MaRDMO.core.ids import publication_identifier
from MaRDMO.sources.portal import find_publications_by_identifiers
from tools.synthetic.writer import SENT, polite

HERE = Path(__file__).parent
SAMPLES = HERE / os.environ.get('SAMPLES', 'publication_ids.json')
OUT = HERE / 'results' / f"{SAMPLES.stem.replace('_', '-')}.json"
SLOW = 3  # seconds: a dropdown search slower than this is reported
SCHEMES = {'DOI': 'doi', 'ARXIV': 'arxiv', 'ZBMATH_DE': 'zbmath', 'ZBMATH_ZBL': 'zbmath'}


def samples():
    found = json.loads(SAMPLES.read_text(encoding='utf-8'))
    sources = [source for source in os.environ.get('SOURCES', 'arxiv,zbmath,doi').split(',') if source]
    only = {int(number) for number in os.environ.get('ONLY', '').split(',') if number}
    chosen = []
    for source in sources:
        entries = [(source, number, entry) for number, entry in enumerate(found[source], 1)
                   if not only or number in only]
        chosen += entries[:int(os.environ['LIMIT'])] if os.environ.get('LIMIT') else entries
    return chosen


def dropdown(typed):
    '''``(options, seconds, failed sources)`` of the dropdown for *typed*, searched afresh.'''
    cache.clear()
    failed = []
    real = dropdowns._items_with_statement

    def watched(source, statement):
        try:
            return real(source, statement)
        except Exception as error:
            failed.append(f'{source}: {type(error).__name__}')
            raise
    dropdowns._items_with_statement = watched
    try:
        start = time.monotonic()
        options = dropdowns.publication_options(typed)
        return [(option['id'], option['text']) for option in options], time.monotonic() - start, failed
    finally:
        dropdowns._items_with_statement = real


def lacks(citation):
    if citation is None:
        return ['citation']
    missing = [name for name in ('title', 'date') if not getattr(citation, name)]
    if not citation.authors:
        missing.append('authors')
    return missing


def check(source, typed):
    '''What happens with *typed*, and the findings.'''
    result = {'typed': typed, 'findings': []}
    findings = result['findings']
    identifier = publication_identifier(typed)
    result['identifier'] = identifier
    if identifier is None or not identifier[1]:
        findings.append('no identifier: the dropdown offers nothing')
        return result
    scheme, value = identifier
    problem = identifier_problem(scheme, value)
    if problem:
        result['refused'] = problem
        findings.append(f'refused on save: {problem}')
        return result
    if scheme != source and not (source == 'arxiv' and scheme == 'arxiv'):
        findings.append(f'taken as {scheme}')

    options, seconds, failed = dropdown(typed)
    result['dropdown'] = {'options': options, 'seconds': round(seconds, 1), 'failed': failed}
    offered = options[0][0] if options else None
    if failed:
        findings.append(f'dropdown search failed: {", ".join(failed)}')
    if seconds > SLOW:
        findings.append(f'dropdown slow: {seconds:.1f} s')

    cache.clear()
    try:
        citations = citation_of(scheme, value) or {}
    except Exception as error:  # noqa: BLE001 (reported)
        citations = {}
        findings.append(f'lookup failed: {type(error).__name__}: {error}')
    best = best_citation(citations) if citations else None
    used = next((name for name in CITATION_SOURCES if citations.get(name)), None)
    result['citation'] = {'sources': [name for name in CITATION_SOURCES if citations.get(name)], 'used': used,
                          'title': getattr(best, 'title', None), 'lacks': lacks(best)}
    if best is None:
        findings.append('no source knows it (a new publication could not be exported)')
    elif lacks(best):
        findings.append(f'citation ({used}) lacks {", ".join(lacks(best))}')

    options_keys = {uri: key for key, uri in get_options().items()}
    merged = merged_identifiers(typed_identifiers(scheme, value), citations)
    exported = exported_identifiers({index: [get_options()[key], text] for index, (key, text) in enumerate(merged.items())})
    result['exported'] = exported
    for key, text in exported.items():
        problem = identifier_problem(SCHEMES[key], text)
        if problem:
            findings.append(f'export: invalid {key} {text!r}: {problem}')
    if scheme == 'arxiv' and 'ARXIV' not in exported:
        findings.append('arXiv paper without arXiv ID in the export')
    if citations.get('zbmath') and not {'ZBMATH_DE'} & set(exported):
        findings.append('zbMATH knows it, but the export has no DE number')
    if used == 'datacite' and scheme == 'arxiv':
        listed = [text for option, text in citations['datacite'].reference.values() if options_keys.get(option) == 'ARXIV']
        if listed and listed[0] != value:
            findings.append(f'DataCite has the arXiv ID {listed[0]}, typed {value}')

    pairs = [(IDENTIFIER_PROPERTIES[key], text) for key, text in exported.items()]
    try:
        twins = find_publications_by_identifiers(pairs)
    except Exception as error:  # noqa: BLE001 (reported)
        twins = None
        findings.append(f'duplicate check failed: {type(error).__name__}')
    if twins is not None:
        qids = sorted({qid for qid, _, _ in twins.values()}, key=lambda qid: int(qid[1:]))
        result['portal'] = {f'{name}={text}': qid for (name, text), (qid, _, _) in twins.items()}
        if len(qids) > 1:
            findings.append(f'several portal items: {", ".join(qids)}')
        if qids and (offered or '').startswith('new:'):
            findings.append(f'dropdown offers it as new, the export would stop at {qids[0]}')
        elif qids and (offered or '').startswith('wikidata:'):
            findings.append(f'dropdown offers the Wikidata item, the portal has {qids[0]}')
        elif qids and offered and offered.startswith('mardi:') and offered.split(':', 1)[1] not in qids:
            findings.append(f'dropdown offers {offered}, the duplicate check finds {", ".join(qids)}')
        elif not qids and (offered or '').startswith('mardi:'):
            findings.append(f'dropdown offers {offered}, the duplicate check finds nothing')
    return result


@pytest.fixture(scope='module')
def report():
    found = []
    yield found
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(found, indent=1, ensure_ascii=False, default=str) + '\n', encoding='utf-8')
    print(f'\n\n{len(SENT)} requests; {OUT}')
    for source in ('arxiv', 'zbmath', 'doi'):
        rows = [row for row in found if row['source'] == source]
        if not rows:
            continue
        offered = {}
        for row in rows:
            kind = ((row.get('dropdown') or {}).get('options') or [['none']])[0][0].split(':', 1)[0]
            offered[kind] = offered.get(kind, 0) + 1
        used = {}
        for row in rows:
            name = (row.get('citation') or {}).get('used') or '-'
            used[name] = used.get(name, 0) + 1
        periods = {}
        for row in rows:
            if row.get('period'):
                periods[row['period']] = periods.get(row['period'], 0) + bool(row['findings'])
        print(f'\n{source}: {len(rows)} samples; offered {offered}; citation from {used}'
              + (f'; with findings per period {periods}' if periods else ''))
        for row in rows:
            if row['findings']:
                print(f"  {row['number']:3} {row['typed'][:60]:60} [{row['group']}]")
                for finding in row['findings']:
                    print(f'        - {finding}')


@pytest.mark.parametrize('source, number, entry', samples(), ids=lambda value: str(value)[:40])
def test_identifier(source, number, entry, report, monkeypatch):
    polite(monkeypatch)
    result = check(source, entry['typed'])
    report.append({'source': source, 'number': number, 'group': entry['group'], 'period': entry.get('period'),
                   **result})
