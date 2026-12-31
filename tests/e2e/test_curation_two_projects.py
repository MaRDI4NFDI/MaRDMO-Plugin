'''Level 4 of the curation stress test (#241): two projects change the same items of the local MaRDI Wikibase.

Projects A and B select the same items.  A changes answers and exports them; B, which still has the items as they
were, exports afterwards.  Nothing A changed may be undone without a word: B's export keeps it or is refused.

Settings as for tests/e2e/test_curation_stress.py (``MARDMO_STRESS_DIR``, ``_DOC``, ``_ONLY``, ``_SINGLES``,
``_RESELECT``), and ``MARDMO_STRESS_TWO``: how many cases of each kind (default 10).  The kinds:

- ``same <A's change>/<B's change>``: both the same answer, B in the same way, in another way (``other``), or one
  of them deletes it; drawn over the questions, so that a rare one is not left out;
- ``row``, ``tab``, ``tabs``, ``relation``: the pairs of level 2, one change by each;
- ``mixed``: 8 to 15 changes anywhere, every other one by B.

A case:

1. A's changes are exported (refused: ``skipped``);
2. B, which changed nothing, has nothing to export (``old``): a locked tab never writes what A removed or replaced;
3. B's changes are exported.  Refused: the Wikibase is as A left it.  Otherwise every change of A is still there,
   every change B's answers make alone is there too (``without``: not in B's plan), nothing is left to export;
4. now and then the items are selected again in a new project, which has nothing to export;
5. the Wikibase is put back through its REST API, as it was before the case.

B is the project A was before its changes: the test rolls the database back to it.  So both have loaded the same
Wikibase, and B knows nothing of A.  The results are lines of ``results-<doc>.jsonl``, as for the other levels.
'''
import json
import os
import random
import re
import time
import traceback

import pytest
import requests
from django.db import transaction
from rdmo.projects.models import Value

from MaRDMO.project.identity import sync_text
from MaRDMO.project.protection import curate

from .conftest import eventually
from .curation import curated_gate
from .foreign import rest
from .test_curation_stress import (DIR, DOC, ONLY, RESELECT_EVERY, SINGLES, SUFFIX, Case, cases, change_of, differences,
                                   doubled, entities, export, nothing_left, offered, pairs, referred, selected, sets,
                                   state, value_at)
from .test_round_trip import NOTHING, answers_of, query_service_is_current, recordings, to_post

pytestmark = pytest.mark.skipif(os.environ.get('MARDMO_STRESS') != '1',
                                reason='the big curation test runs on demand (MARDMO_STRESS=1)')

EACH = int(os.environ.get('MARDMO_STRESS_TWO', '10'))
SAME = (('change', 'change'), ('change', 'other'), ('change', 'delete'), ('delete', 'change'), ('delete', 'delete'))


# The Wikibase, put back

def raw(qids, headers):
    '''``{qid: item}`` as the REST API has it.'''
    found = {}
    for qid in qids:
        answer = requests.get(rest(f'entities/items/{qid}'), headers=headers, timeout=60)
        assert answer.status_code == 200, f'{qid}: {answer.status_code}'
        found[qid] = answer.json()
    return found


def put_back(kept, qids, headers):
    '''The items *qids* as they are in *kept* (:func:`raw`); a statement deleted since gets a new ID.'''
    for qid in qids:
        now = raw([qid], headers)[qid]
        ids = {statement['id'] for group in now['statements'].values() for statement in group}
        wanted = {prop: [statement if statement['id'] in ids else {
            name: part for name, part in statement.items() if name != 'id'} for statement in group]
            for prop, group in kept[qid]['statements'].items()}
        patch = [{'op': 'replace', 'path': f'/{name}', 'value': kept[qid][name] or {}}
                 for name in ('labels', 'descriptions', 'aliases')]
        patch.append({'op': 'replace', 'path': '/statements', 'value': wanted})
        for _ in range(3):
            answer = requests.patch(rest(f'entities/items/{qid}'), headers=headers, timeout=120,
                                    json={'patch': patch, 'comment': 'put back (MaRDMO stress test)'})
            if answer.status_code < 500:
                break
            time.sleep(3)
        assert answer.status_code == 200, f'{qid}: {answer.status_code} {answer.text[:500]}'
        kept[qid] = raw([qid], headers)[qid]
    assert eventually(query_service_is_current, limit=180)


def undone(before, first, second):
    '''What A changed (*before* to *first*) and is not there any more (*second*): ``[[qid, what, A's, now]]``.'''
    found = []
    for qid, changes in differences(before, first).items():
        now = second.get(qid, {})
        for name, change in changes.items():
            if name in ('label', 'description', 'missing'):
                if now.get(name) != change[1]:
                    found.append([qid, name, change[1], now.get(name)])
                continue
            if name == 'aliases':
                gone, came, there = set(change[0]) - set(change[1]), set(change[1]) - set(change[0]), now[name]
            else:
                gone, came, there = change['removed'], change['added'], now['claims'].get(name, [])
            found.extend([qid, name, 'removed', item] for item in gone if item in there)
            found.extend([qid, name, 'added', item] for item in came if item not in there)
    return found


# The changes

def another(project, value):
    '''Another change of *value* than :func:`~tests.e2e.test_curation_stress.change_of` makes, or ``None``.'''
    first = change_of(project, value)
    if first is None:
        return None
    if 'external_id' in first:
        taken = set(project.values.filter(set_prefix=value.set_prefix, set_index=value.set_index,
                                          attribute=value.attribute).values_list('external_id', flat=True))
        own = set(project.values.filter(set_prefix='', set_index=int(value.set_prefix.split('|')[0] or value.set_index)
                                        ).values_list('external_id', flat=True))
        others = project.values.filter(attribute=value.attribute).exclude(external_id='').exclude(
            external_id__in=taken | own | {first['external_id']}).order_by('external_id')
        other = next((other for other in others if not doubled(value, external_id=other.external_id)), None)
        return {'text': other.text, 'external_id': other.external_id} if other else None
    if 'option' in first:
        option = next((option for option in sorted(offered(value), key=lambda option: option.uri)
                       if option.pk not in (value.option_id, first['option'].pk) and not option.additional_input
                       and not doubled(value, option_id=option.pk)), None)
        return {'option': option, 'text': ''} if option else None
    if first['text'].isdigit():
        return {'text': str(int(first['text']) + 1)}
    if first['text'] == value.text + SUFFIX:
        return {'text': f'{value.text} (B)'}
    if value.attribute.uri.endswith('/formula'):
        return {'text': f'0 + {value.text}'}
    return {'text': f'{first["text"]}Y'}


def listed_cases(project, singles):
    '''``[(case ID, kind, A's steps, B's steps)]``, drawn with a fixed seed from the cases level 1 found ``ok``.'''
    dice, found = random.Random(f'{DOC} two'), []
    by_place = {}
    for case in cases(project):
        if singles.get(case[0], {}).get('status') == 'ok':
            by_place.setdefault((case[1:3], case[4]), {})[case[5]] = case
    for one, two in SAME:
        by_question = {}
        for (tab, where), known in by_place.items():
            if one in known and (two in known or two == 'other' and another(project, value_at(project, *tab, where))):
                by_question.setdefault(where.split('[')[0], []).append(known)
        questions = sorted(by_question)
        dice.shuffle(questions)
        chosen = []
        while questions and len(chosen) < EACH:
            for question in list(questions):
                known = by_question[question].pop(dice.randrange(len(by_question[question])))
                chosen.append(known)
                if not by_question[question]:
                    questions.remove(question)
        for known in chosen[:EACH]:
            second = (*known['change'][:5], 'other') if two == 'other' else known[two]
            found.append((f'same {one}/{two} {known[one][0].rsplit(":", 1)[0]}', f'same {one}/{two}',
                          [known[one]], [second]))
    counts = {}
    for _, kind, (one, two) in pairs(project, singles):
        counts[kind] = counts.get(kind, 0) + 1
        if counts[kind] <= EACH:
            steps = [one, two] if counts[kind] % 2 else [two, one]
            found.append((f'{kind} {steps[0][0]} + {steps[1][0]}', kind, steps[:1], steps[1:]))
    wide = [steps for _, kind, steps in sets(project, singles) if kind == 'wide']
    found.extend((f'mixed {number}', 'mixed', steps[::2], steps[1::2]) for number, steps in enumerate(wide[:EACH]))
    return found


def changed(project, steps):
    '''Curate the tabs of *steps* and change their answers; the steps that could not be made.'''
    left_out = []
    for section, page in dict.fromkeys(step[1:3] for step in steps):
        curate(project, section, page, True)
    for _, section, page, _, where, mutation in steps:
        value = value_at(project, section, page, where)
        change = None
        if value is not None and mutation != 'delete':
            change = another(project, value) if mutation == 'other' else change_of(project, value)
        if value is None or (mutation != 'delete' and change is None):
            left_out.append(f'{section}:{page}:{where}:{mutation}')
            continue
        if mutation == 'delete':
            value.delete()
        else:
            Value.objects.filter(pk=value.pk).update(**change)
        sync_text(value)
    return left_out


def planned(found):
    return [[item['qid'], change['kind'], str(change.get('old'))[:120], str(change.get('new'))[:120]]
            for item in (found.curation or []) for change in item['changes']]


def run_case(project, headers, case, steps, before, qids, singles, fresh):
    '''One case; the Wikibase after it (to be put back).'''
    ours, theirs = steps
    result = case.result
    # A, undone in the database only
    start = transaction.savepoint()
    try:
        result['left out A'] = changed(project, ours)
        found, uploaded = export(project, headers, case, 'A')
        result['plan A'] = planned(found)
    finally:
        transaction.savepoint_rollback(start)
    if uploaded is None:
        result['status'] = 'skipped'
        result['problems'] = [str(problem)[:300] for problem in found.problems][:5]
        return before
    assert eventually(query_service_is_current, limit=180)
    first = case.timed('snapshot', entities, qids)
    result['changed A'] = sorted(differences(before, first))

    # B, unchanged: nothing of its locked tabs undoes A
    old = case.timed('gate', curated_gate, project, answers_of)
    result['hints old'] = [str(hint)[:200] for hint in old.hints if 'removed from' in str(hint)][:5]
    if not old.clear:
        result['old refused'] = [str(problem)[:300] for problem in old.problems][:5]
    elif to_post(old.payload) != NOTHING:
        case.fail('old: B would write to the Wikibase, unchanged', left=to_post(old.payload))

    start = transaction.savepoint()
    try:
        result['left out B'] = changed(project, theirs)
        found, uploaded = export(project, headers, case, 'B')
        result['plan B'] = planned(found)
        if uploaded is None:
            result['problems'] = [str(problem)[:300] for problem in found.problems][:5]
        else:
            assert eventually(query_service_is_current, limit=180)
            nothing_left(project, case, 'B')
    finally:
        transaction.savepoint_rollback(start)
    second = case.timed('snapshot', entities, qids)
    if uploaded is None:
        if differences(first, second):
            case.fail('B refused but the Wikibase changed', changes=differences(first, second))
        elif result['status'] == 'ok':
            result['status'] = 'refused'
        return second
    result['changed B'] = sorted(differences(first, second))
    lost = undone(before, first, second)
    if lost:
        case.fail("B undid A's changes", undone=lost)
    alone = {tuple(change) for step in theirs for change in singles.get(step[0], {}).get('plan', [])}
    result['without'] = sorted(alone - {tuple(change) for change in result['plan B']})
    if not result['changed B'] and result['status'] == 'ok':
        result['status'] = 'no effect'

    if result['number'] % RESELECT_EVERY == 0:
        start = transaction.savepoint()
        try:
            again = case.timed('gate', curated_gate, case.timed('select again', fresh), answers_of)
            if not again.clear:
                case.fail('selected again: not clear', problems=[str(problem) for problem in again.problems][:5])
            elif to_post(again.payload) != NOTHING:
                case.fail('selected again: left to export', left=to_post(again.payload))
        finally:
            transaction.savepoint_rollback(start)
    return second


@pytest.mark.django_db
def test_two_projects(project, recorded, headers):
    assert DOC, 'MARDMO_STRESS_DOC'
    recorded(*recordings(DOC))
    data = state()[DOC]
    keep, results = DIR / f'raw-{DOC}.json', DIR / f'results-{DOC}.jsonl'
    headers.refresh()
    if keep.exists():         # an interrupted run: the Wikibase as it was before it
        known = json.loads(keep.read_text())
        put_back(known['raw'], sorted(differences(known['items'], entities(known['items']))), headers)
        assert not differences(known['items'], entities(known['items'])), 'the Wikibase is not as before the last run'

    def fresh():
        return selected(project, data['catalog'], data['mains'])
    documentation = fresh()
    qids = sorted(set(json.loads((DIR / f'snapshot-{DOC}.json').read_text())) | referred(documentation))
    before, kept = entities(qids), raw(qids, headers)
    keep.write_text(json.dumps({'items': before, 'raw': kept}))
    assert to_post(curated_gate(documentation, answers_of).payload) == NOTHING
    singles = {row['case']: row for row in map(json.loads, SINGLES.read_text().splitlines())}
    done = {json.loads(line)['case'] for line in results.read_text().splitlines()} if results.exists() else set()
    counts = {}
    for number, (case_id, kind, *steps) in enumerate(listed_cases(documentation, singles)):
        if case_id in done or not re.search(ONLY, case_id):
            continue
        headers.refresh()
        case = Case(case_id)
        case.result.update(number=number, kind=kind, cases=[[step[0] for step in part] for part in steps])
        outer = transaction.savepoint()
        try:
            run_case(documentation, headers, case, steps, before, qids, singles, fresh)
        except Exception as error:  # noqa: BLE001 - a case that breaks is a finding, the batch goes on
            case.fail('exception', error=repr(error), trace=traceback.format_exc()[-3000:])
        finally:
            transaction.savepoint_rollback(outer)
        now = entities(qids)
        case.timed('put back', put_back, kept, sorted(differences(before, now)), headers)
        left = differences(before, entities(qids))
        case.write(results)
        assert not left, f'{case_id}: not put back: {json.dumps(left)[:2000]}'
        counts[case.result['status']] = counts.get(case.result['status'], 0) + 1
    print(f'{DOC}: {counts}')
