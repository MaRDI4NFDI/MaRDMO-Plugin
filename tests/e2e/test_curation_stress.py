'''The big curation test against a local MaRDI Wikibase (#241): every answer changed, exported, restored.

Not part of the round trip: it runs only with ``MARDMO_STRESS=1``, in batches,
for one documentation at a time, and writes what it finds to files instead of
stopping at the first failure.  Settings (environment)::

    MARDMO_STRESS_DIR    where the state, the snapshots and the results go
    MARDMO_STRESS_DOC    the documentation, e.g. synthetic_model (tests/data/projects)
    MARDMO_STRESS_BATCH  setup | level1 | swap | pairs | sets
    MARDMO_STRESS_CASES  the cases of the batch, as a range: 0:100 (default: all)
    MARDMO_STRESS_RESELECT  every how many cases the items are selected again (default: 20)

**setup** exports the documentation to the Wikibase as the round trip does
(tests/e2e/test_round_trip.py: portal copies, "Use this item", export) and keeps
its main items (``state.json``) and the snapshot of every item it refers to
(``snapshot-<doc>.json``: labels, descriptions, aliases and statements, without
statement IDs).  Run it once per documentation.

Every other batch selects the main items again in a new project A, as a user
does, and first compares the Wikibase with the snapshot: a difference left by
an earlier batch is reported (``drift``) and the Wikibase as it is becomes the
snapshot of this batch.

**level1**: every answer of every tab loaded from the Wikibase (publications
left out: a user cannot change them), one case each for deleting it and for
changing it (a text gets a suffix, a number the next one, a reference another ID, a formula ``+ 0``, a choice another option of
the question, a selected item another item of the same question in the
project; the ID of the tab and the symbols are not changed).  A case:

1. curating the tab switched on, the answer changed, the export as the user runs
   it (``pipeline.run`` with the curated pages);
2. refused by the checks or the plan: ``refused`` with the problems; the answer
   restored, the Wikibase unchanged;
3. otherwise uploaded: every edit done, nothing left to export, the tab locked
   again, the Wikibase changed only on the item of the tab and the items its
   answers refer to; every 20th case also selected again in a new project, whose
   tab must have the answers of A's tab;
4. restored and exported again: the Wikibase equals the snapshot, nothing left.

**pairs** (level 2): two answers changed in one export, each of which went through
alone in level 1 (``MARDMO_STRESS_SINGLES``): in one row of a relation, on one tab,
on the tabs of two items one of which refers to the other, and there with the
relation between them changed (:func:`pairs`).  The checks are those of level 1;
the result also names what the plan has beyond, or without, the plans of the two.

**sets** (level 3): many answers changed in one export, drawn with a fixed seed from those
that went through alone: 3 to 6 on neighbouring tabs (an item and what it refers to), and
8 to 15 anywhere (:func:`sets`).  An answer that cannot be changed any more after the
changes before it is left out (``left out``).

A case's result is one line of ``results-<doc>.jsonl`` (its ID, ``ok``,
``refused``, ``no effect`` or ``failed``, what was found, the time); a batch
skips the cases already there, so it can be run again after an interruption.
'''
import json
import os
import random
import re
import time
import traceback
from collections import Counter
from pathlib import Path

import pytest
import requests
from rdmo.options.models import Option
from rdmo.projects.models import Value

from MaRDMO.core.config import get_url
from MaRDMO.core.constants import BASE_URI
from MaRDMO.core.values import provided
from MaRDMO.project.baseline import baseline_of, loaded_pages
from MaRDMO.project.identity import relation_rows, sync_text
from MaRDMO.project.protection import curate
from MaRDMO.project.records import page_answers, page_of, section_of
from tests.db.conftest import select
from tests.db.test_export import imported

from .conftest import eventually
from .curation import curated_gate
from .portal_copies import catalog_key, copy_portal_items
from .test_round_trip import (MAIN, NOTHING, answers_of, gate, query_service_is_current, recordings, to_post,
                              upload, use_portal_items)

pytestmark = pytest.mark.skipif(os.environ.get('MARDMO_STRESS') != '1',
                                reason='the big curation test runs on demand (MARDMO_STRESS=1)')

DIR = Path(os.environ.get('MARDMO_STRESS_DIR', '/nonexistent'))
DOC = os.environ.get('MARDMO_STRESS_DOC', '')
BATCH = os.environ.get('MARDMO_STRESS_BATCH', '')
CASES = os.environ.get('MARDMO_STRESS_CASES', ':')
# Only the cases whose ID matches this pattern
ONLY = os.environ.get('MARDMO_STRESS_ONLY', '')
# Not curated: a user cannot change a publication, only add an ID
LEFT_OUT = ('publication',)
SUFFIX = ' (stress)'
ARCHIVE_YEAR = '2040'
# Every how many cases the items are selected again in a new project (step 3)
# The batch pairs: the results of level 1 it draws from, and how many pairs of each kind
SINGLES = Path(os.environ.get('MARDMO_STRESS_SINGLES', '/nonexistent'))
PAIRS = int(os.environ.get('MARDMO_STRESS_PAIRS', '40'))
SETS = int(os.environ.get('MARDMO_STRESS_SETS', '30'))       # of each kind
RESELECT_EVERY = int(os.environ.get('MARDMO_STRESS_RESELECT', '20'))


# The Wikibase

def entities(qids):
    '''``{qid: item}`` as the snapshot compares them: labels, descriptions, aliases, statements without IDs.'''
    found = {}
    qids = sorted(qids)
    for start in range(0, len(qids), 50):
        answer = requests.get(get_url('mardi', 'api'), timeout=120, params={
            'action': 'wbgetentities', 'ids': '|'.join(qids[start:start + 50]),
            'props': 'labels|descriptions|aliases|claims', 'languages': 'en', 'format': 'json'}).json()
        for qid, entity in answer.get('entities', {}).items():
            found[qid] = normalized(entity)
    return found


def _snak(snak):
    return json.dumps(snak.get('datavalue') or snak.get('snaktype'), sort_keys=True)


def normalized(entity):
    if 'missing' in entity:
        return {'missing': True}
    claims = {}
    for prop, statements in sorted((entity.get('claims') or {}).items()):
        claims[prop] = sorted(json.dumps([
            _snak(statement['mainsnak']),
            {q_prop: sorted(_snak(snak) for snak in snaks)
             for q_prop, snaks in sorted((statement.get('qualifiers') or {}).items())},
            len(statement.get('references') or [])], sort_keys=True) for statement in statements)
    return {'label': ((entity.get('labels') or {}).get('en') or {}).get('value', ''),
            'description': ((entity.get('descriptions') or {}).get('en') or {}).get('value', ''),
            'aliases': sorted(alias['value'] for alias in (entity.get('aliases') or {}).get('en', [])),
            'claims': claims}


def differences(before, after):
    '''``{qid: what changed}`` between two snapshots.'''
    found = {}
    for qid in sorted(set(before) | set(after)):
        old, new = before.get(qid, {}), after.get(qid, {})
        if old == new:
            continue
        changed = {key: [old.get(key), new.get(key)] for key in ('label', 'description', 'aliases', 'missing')
                   if old.get(key) != new.get(key)}
        for prop in sorted(set(old.get('claims', {})) | set(new.get('claims', {}))):
            gone = sorted(set(old.get('claims', {}).get(prop, [])) - set(new.get('claims', {}).get(prop, [])))
            came = sorted(set(new.get('claims', {}).get(prop, [])) - set(old.get('claims', {}).get(prop, [])))
            if gone or came:
                changed[prop] = {'removed': gone, 'added': came}
        found[qid] = changed
    return found


def referred(project):
    '''The QIDs of the Wikibase items the project refers to.'''
    return {value.split(':', 1)[1] for value in project.values.filter(
        external_id__startswith='mardi:Q').values_list('external_id', flat=True)}


# The documentation and its projects

def state():
    path = DIR / 'state.json'
    return json.loads(path.read_text()) if path.exists() else {}


def save_state(data):
    DIR.mkdir(parents=True, exist_ok=True)
    (DIR / 'state.json').write_text(json.dumps(data, indent=1, sort_keys=True))


def selected(project, catalog, mains):
    '''A new project of *catalog* with the main items *mains* (``[[external_id, text]]``) selected, as a user does.'''
    assert eventually(query_service_is_current, limit=180)
    documentation = project(catalog)
    qkey, item_type = next(names for key, names in MAIN.items() if key in catalog)
    for index, (external_id, text) in enumerate(mains):
        select(documentation, qkey, item_type, external_id, text, index)
    return documentation


def setup(project, headers):
    '''Export the documentation to the Wikibase once; keep its main items and the snapshot.'''
    headers.refresh()
    documentation = imported(project, DOC)
    assert copy_portal_items(documentation, headers)
    use_portal_items(documentation)
    first = gate(documentation)
    headers.refresh()
    assert first.clear, [str(problem) for problem in first.problems][:20]
    result = upload(documentation, first, headers)
    assert result['phase'] == 'done', result.get('error')
    qkey, _ = MAIN[catalog_key(documentation)]
    mains = [[value.external_id, value.text] for value in documentation.values.filter(
        attribute__uri=f'{BASE_URI}domain/{qkey}/id', set_prefix='', external_id__startswith='mardi:').order_by(
        'set_index')]
    catalog = documentation.catalog.uri.rsplit('/', 1)[-1]
    again = selected(project, catalog, mains)
    assert to_post(gate(again).payload) == NOTHING
    data = state()
    data[DOC] = {'catalog': catalog, 'mains': mains}
    save_state(data)
    snapshot = entities(referred(again))
    (DIR / f'snapshot-{DOC}.json').write_text(json.dumps(snapshot, sort_keys=True))
    return len(snapshot)


# The cases of level 1

def tabs(project):
    '''``[(section, page, qid)]`` of the tabs loaded from the Wikibase, publications left out.'''
    return sorted((section, page, baseline.qid) for (section, page), baseline in loaded_pages(project).items()
                  if section not in LEFT_OUT)


def answers(project, section, page):
    '''The answers of the tab that a case changes: all but its ID and empty ones.'''
    found = []
    for value in page_answers(project, section, page).select_related('attribute', 'option').order_by(
            'attribute__uri', 'set_prefix', 'set_index', 'collection_index'):
        if value.set_prefix == '' and value.attribute.uri in (f'{BASE_URI}domain/{section}',
                                                              f'{BASE_URI}domain/{section}/id'):
            continue        # the tab itself (its name) and its item
        if not (value.text or value.option_id or value.external_id):
            continue
        found.append(value)
    return found


def place(value, page):
    '''The place of *value* within its tab, the same in every project: attribute and the rest of its row.'''
    rest = value.set_prefix.split('|', 1)[1] if '|' in value.set_prefix else ''
    return f"{value.attribute.uri[len(BASE_URI) + len('domain/'):]}[{rest}/{value.set_index}/{value.collection_index}]"


def doubled(value, **change):
    '''Whether *value*, changed so, gives its tab a relation that another row has already.

    The portal keeps a statement once: such a change only removes the old statement.
    '''
    uri = value.attribute.uri
    relatants, others = next(((relatants, others) for relatants, others in relation_rows().values()
                              if uri in relatants or uri in others), (frozenset(), frozenset()))
    if not relatants:
        return False
    rows = {}
    for answer in Value.objects.filter(project=value.project, snapshot=None, set_prefix=value.set_prefix,
                                       attribute__uri__in=relatants | others).select_related('attribute'):
        option, item = answer.option_id, answer.external_id
        if answer.pk == value.pk:
            option, item = change.get('option_id', option), change.get('external_id', item)
        if not (option or item or answer.text):
            continue
        targets, rest = rows.setdefault(answer.set_index, (set(), set()))
        (targets if answer.attribute.uri in relatants else rest).add(
            (answer.attribute.uri, option, item, '' if option or item else answer.text))
    mine = rows.pop(value.set_index, (set(), set()))
    return any(rest == mine[1] and targets & mine[0] for targets, rest in rows.values())


def offered(value):
    '''The options the catalog of the project offers for *value*, in the order of the questionnaire.

    Catalogs share attributes: the relation types of a research problem and of an algorithmic task differ.
    '''
    catalog = value.project.catalog
    key = (catalog.pk, value.attribute_id)
    if key not in _OFFERED:
        optionsets = [optionset for question in catalog.questions if question.attribute_id == value.attribute_id
                      for optionset in question.optionsets.all()]
        _OFFERED[key] = list(dict.fromkeys(option for optionset in optionsets for option in Option.objects.filter(
            option_optionsets__optionset=optionset).order_by('option_optionsets__order')))
    return _OFFERED[key]


_OFFERED = {}


def next_type(value):
    '''The next relation type for the swap cases, or ``None``: a role becomes another role, a type without an
    assumption another one without (level 1 always takes the first type, often "assumes" or "approximated by").
    '''
    uri = value.attribute.uri
    others = next((others for _, others in relation_rows().values() if uri in others), None)
    if others is None or not value.option_id:
        return None

    def kind(option):
        name = option.uri.rsplit('/', 1)[-1]
        if any('assumption' in other for other in others) and name.startswith(('approximat', 'speciali')):
            return None
        return 'role' if name.startswith('contains-') else 'type'
    options = offered(value)
    here = options.index(value.option)
    if kind(value.option) is None:
        return None
    after = options[here + 1:] + options[:here]
    if value.option.uri.endswith('/contains-boundary-condition'):
        after.sort(key=lambda option: not option.uri.endswith('/contains-final-condition'))
    return next((option for option in after
                 if kind(option) == kind(value.option) and not doubled(value, option_id=option.pk)), None)


def other_option(value):
    '''Another option of the question: not chosen in the same row already, no relation of another row.'''
    chosen = Value.objects.filter(project=value.project, attribute=value.attribute, set_prefix=value.set_prefix,
                                  set_index=value.set_index).exclude(option=None).values_list('option_id', flat=True)
    taken = {value.option_id, *chosen}
    options = sorted((option for option in offered(value) if option.pk not in taken), key=lambda option: option.uri)
    return next((option for option in options if not doubled(value, option_id=option.pk)), None)


def other_item(project, value):
    '''Another item of the same question in the project: ``(text, external_id)``, or ``None``.

    Not one the row or, with the same relation, another row has already (the portal keeps a statement once),
    and not the item of the tab itself.
    '''
    page = page_of(value)
    taken = set(project.values.filter(attribute=value.attribute, set_prefix=value.set_prefix,
                                      set_index=value.set_index).values_list('external_id', flat=True))
    taken |= set(project.values.filter(attribute__uri=f'{BASE_URI}domain/{section_of(value.attribute.uri)}/id',
                                       set_prefix='', set_index=page).values_list('external_id', flat=True))
    others = project.values.filter(attribute=value.attribute).exclude(external_id='').exclude(
        external_id__in=taken).order_by('external_id')
    other = next((other for other in others if not doubled(value, external_id=other.external_id)), None)
    return (other.text, other.external_id) if other else None


def change_of(project, value, mutation='change'):
    '''How the case changes *value*: the fields to update, or ``None`` (not changed).'''
    if mutation == 'swap':
        option = next_type(value)
        return {'option': option} if option else None
    uri = value.attribute.uri
    if value.external_id:
        other = other_item(project, value)
        return {'text': other[0], 'external_id': other[1]} if other else None
    if value.text.isdigit() and (not value.option_id or uri.endswith('/reference')):
        # a number stays one: cores, nodes, a swMATH ID; not the year of a choice
        return {'text': str(int(value.text) + 1)}
    if uri.endswith(('/reference', '-documentation')):
        return {'text': f'{value.text}X'}       # the option has its place in the list: a user cannot swap it alone
    if value.option_id:
        option = other_option(value)
        if option and uri.endswith('/to-archive') and option.uri.endswith('/yes') and not value.text:
            return {'option': option, 'text': ARCHIVE_YEAR}     # "yes" needs its year
        if option and uri.endswith('/to-archive') and option.uri.endswith('/no'):
            return {'option': option, 'text': ''}               # the interview clears the year with "no"
        if option and not option.additional_input:
            return {'option': option, 'text': ''}               # so does every choice without a text of its own
        return {'option': option} if option else None
    if uri.endswith('/element/symbol'):
        return None
    if uri.endswith('/formula'):
        return {'text': f'{value.text} + 0'}
    return {'text': value.text + SUFFIX}


def cases(project):
    '''``[(case ID, section, page, qid, place, mutation)]`` of level 1 or of the batch ``swap``, in a fixed order.'''
    found = []
    for section, page, qid in tabs(project):
        for value in answers(project, section, page):
            where = place(value, page)
            if BATCH in ('swap', 'list'):
                if change_of(project, value, 'swap') is not None:
                    found.append((f'{section}:{qid}:{where}:swap', section, page, qid, where, 'swap'))
                continue
            found.append((f'{section}:{qid}:{where}:delete', section, page, qid, where, 'delete'))
            if change_of(project, value) is not None:
                found.append((f'{section}:{qid}:{where}:change', section, page, qid, where, 'change'))
    return found


def value_at(project, section, page, where):
    for value in answers(project, section, page):
        if place(value, page) == where:
            return value
    return None


FIELDS = ('attribute_id', 'set_prefix', 'set_index', 'collection_index', 'text', 'option_id', 'external_id',
          'value_type', 'unit')


def mutate(project, value, mutation):
    '''Change *value* as the case says; what restores it: the answer, and the others of the tab.

    The export can take a further answer off the tab: a quantity's QUDT ID when its kind changed.
    '''
    kept = {name: getattr(value, name) for name in FIELDS}
    section, page = section_of(value.attribute.uri), page_of(value)
    kept['others'] = [{name: getattr(other, name) for name in FIELDS} for other in answers(project, section, page)
                      if other.pk != value.pk]
    if mutation == 'delete':
        value.delete()
    else:
        Value.objects.filter(pk=value.pk).update(**change_of(project, value, mutation))
    sync_text(value)        # as the interview: the links to a renamed item get its new name
    return kept


def restore(project, kept):
    others = kept.pop('others')
    for other in others:
        where = {name: other[name] for name in ('attribute_id', 'set_prefix', 'set_index', 'collection_index')}
        if not Value.objects.filter(project=project, snapshot=None, **where).exists():
            Value.objects.create(project=project, snapshot=None, **other)
    Value.objects.filter(project=project, snapshot=None, attribute_id=kept['attribute_id'],
                         set_prefix=kept['set_prefix'], set_index=kept['set_index'],
                         collection_index=kept['collection_index']).delete()
    sync_text(Value.objects.create(project=project, snapshot=None, **kept))


def hidden_blocks(project, section, page):
    '''The attributes a quantity tab hides: the relations of the other kind, which stay in the project unasked.

    A quantity that became a quantity kind keeps its answers about relations of quantities; the interview does not
    show them and the export leaves them out.
    '''
    if section != 'quantity':
        return ()
    kind = next((value.option.uri.rsplit('/', 1)[1] for value in answers(project, section, page)
                 if value.option and value.attribute.uri.endswith('/is-quantity-or-quantity-kind')), None)
    start = f'{BASE_URI}domain/quantity/'
    return {'quantity': (f'{start}quantity-kind-to-',), 'quantity-kind': (f'{start}quantity-to-',)}.get(kind, ())


def counterparts(project, section, qid, content):
    '''*content* without the relations that another tab of *project* gives from its side ("B specialized by A").

    A relation changed to an item with a tab of its own is on the Wikibase for both: selected again, the other tab
    shows it too.
    '''
    left = Counter()
    for key, count in content.items():
        target = key[0][3] if len(key) == 2 and key[0] else ''
        page = next((page for section_, page, qid_ in tabs(project) if f'mardi:{qid_}' == target
                     and section_ == section), None)
        if page is None or not any(value.external_id == f'mardi:{qid}' for value in page_answers(
                project, section, page) if value.attribute.uri != f'{BASE_URI}domain/{section}/id'):
            left[key] = count
    return left


def loads(section, value):
    '''Whether the answer *value* of another tab loads the tab of its item: relations within a section do not,
    but for formulas.'''
    return section == 'formulation' or not value.attribute.uri.startswith(f'{BASE_URI}domain/{section}/')


def tab_content(project, section, qid):
    '''The answers of the tab of *qid* in *project*, without their places: a multiset (``Counter``).

    A relation counts as one answer, with its type and its assumptions: selected again, relations of one
    type and with the same assumptions share a row, while a row the user changed stays a row of its own.
    A placeholder ("No Description Provided!", written where the item has none) counts as no answer, and so does
    "not relevant", which the export leaves out.
    '''
    for (key, page), baseline in loaded_pages(project).items():
        if key != section or baseline.qid != qid:
            continue
        found, rows = Counter(), {}
        hidden = hidden_blocks(project, section, page)
        for value in answers(project, section, page):
            uri = value.attribute.uri
            if uri.startswith(hidden):
                continue
            content = (uri, provided(value.text), value.option.uri if value.option else '', value.external_id or '')
            if not any(content[1:]) or content[2].endswith('/not_relevant'):    # the Wikibase stores nothing for it
                continue
            block = next((relatants for relatants, others in relation_rows().values()
                          if uri in relatants or uri in others), None)
            if block is None:
                found[content] += 1
            else:
                targets, others = rows.setdefault((block, value.set_prefix, value.set_index), ([], []))
                (targets if uri in block else others).append(content)
        for targets, others in rows.values():
            for target in targets or [()]:
                found[(target, tuple(sorted(others)))] += 1
        return found
    return None


def joined(content):
    '''The answers of *content* (:func:`tab_content`), relations of one type to one item as one, with all assumptions.

    A change can give a tab a relation it has already in another row, with other assumptions: the portal keeps
    one statement with the assumptions of both, the tab two rows until the item is selected again.
    '''
    found = {}
    for key in content or ():
        if len(key) != 2:
            found.setdefault(key, set())
            continue
        target, others = key
        relation = tuple(other for other in others if other[2])
        found.setdefault((target, relation), set()).update(other for other in others if not other[2])
    return found


class Case:
    '''One case of a batch: what it found, written as one line of the results.'''

    def __init__(self, case_id):
        self.result = {'case': case_id, 'status': 'ok', 'found': [], 'steps': {}}
        self.started = time.monotonic()

    def timed(self, step, function, *args):
        '''*function* (*args*), its time added to the step *step*.'''
        started = time.monotonic()
        try:
            return function(*args)
        finally:
            steps = self.result['steps']
            steps[step] = round(steps.get(step, 0) + time.monotonic() - started, 1)

    def fail(self, what, **details):
        self.result['status'] = 'failed'
        self.result['found'].append({'what': what, **details})

    def write(self, path):
        self.result['seconds'] = round(time.monotonic() - self.started, 1)
        with path.open('a') as out:
            out.write(json.dumps(self.result, sort_keys=True, default=str) + '\n')


def export(project, headers, case, step):
    '''The curated export as the user runs it; the gate, uploaded if clear (``None`` if refused).'''
    found = case.timed('gate', curated_gate, project, answers_of)
    if not found.clear:
        return found, None
    result = case.timed('upload', upload, project, found, headers)
    if result['phase'] != 'done':
        case.fail(f'{step}: upload', error=str(result.get('error')), counts=result.get('counts'))
    elif result['counts'].get('edits_done') != result['counts'].get('edits_planned'):
        case.fail(f'{step}: edits', counts=result['counts'])
    return found, result


def nothing_left(project, case, step):
    after = case.timed('gate', curated_gate, project, answers_of)
    if not after.clear:
        case.fail(f'{step}: not clear afterwards', problems=[str(problem) for problem in after.problems][:5])
    elif to_post(after.payload) != NOTHING:
        case.fail(f'{step}: left to export', left=to_post(after.payload))


def contents(project):
    '''``{(section, qid): tab content}`` of the tabs loaded from the Wikibase (:func:`tab_content`).'''
    return {(section, qid): tab_content(project, section, qid) for section, page, qid in tabs(project)}


def pairs(project, singles):
    '''``[(case ID, steps)]``: pairs of the cases in *singles* that level 1 found ``ok``, drawn with a fixed seed.'''
    single = [case for case in cases(project) if singles.get(case[0], {}).get('status') == 'ok']
    blocks = [relatants | others for relatants, others in relation_rows().values()]
    items = {(section, page): {value.external_id for value in page_answers(project, section, page)}
             for section, page, _ in tabs(project)}

    def row(case):
        uri, rest = case[4].split('[')
        block = next((number for number, block in enumerate(blocks) if f'{BASE_URI}domain/{uri}' in block), None)
        return block, rest.rsplit('/', 1)[0]

    def refers(case, other):
        return f'mardi:{other[3]}' in items[case[1], case[2]]

    def between(case, other):
        value = value_at(project, case[1], case[2], case[4])
        return value is not None and value.external_id == f'mardi:{other[3]}'

    kinds = {'row': [], 'tab': [], 'tabs': [], 'relation': []}
    for number, one in enumerate(single):
        for two in single[number + 1:]:
            if one[1:3] == two[1:3]:
                if one[4] != two[4]:
                    kinds['row' if row(one)[0] is not None and row(one) == row(two) else 'tab'].append((one, two))
            elif refers(one, two) or refers(two, one):
                kinds['tabs'].append((one, two))
    dice = random.Random(DOC)
    kinds['relation'] = [pair for pair in dice.sample(kinds['tabs'], min(len(kinds['tabs']), 40 * PAIRS))
                         if between(*pair) or between(*pair[::-1])]
    found = {}
    for kind, chosen in kinds.items():
        for one, two in dice.sample(chosen, min(len(chosen), PAIRS)):
            found.setdefault(f'{one[0]} + {two[0]}', (kind, [one, two]))
    return [(case_id, kind, steps) for case_id, (kind, steps) in found.items()]


def sets(project, singles):
    '''``[(case ID, kind, steps)]``: larger sets of the cases in *singles* that level 1 found ``ok``, with a fixed seed.'''
    single = [case for case in cases(project) if singles.get(case[0], {}).get('status') == 'ok']
    by_tab = {}
    for case in single:
        by_tab.setdefault(case[1:4], []).append(case)
    items = {tab: {value.external_id for value in page_answers(project, *tab[:2])} for tab in by_tab}
    near = {tab: [other for other in by_tab if other == tab or f'mardi:{other[2]}' in items[tab]
                  or f'mardi:{tab[2]}' in items[other]] for tab in by_tab}
    dice, found = random.Random(f'{DOC} sets'), []

    def drawn(tabs_, size):
        chosen, places = [], set()
        for tab in dice.choices(tabs_, k=4 * size):         # a tab first: a long tab is not drawn more often
            case = dice.choice(by_tab[tab])
            if (case[1:3], case[4]) not in places and len(chosen) < size:
                places.add((case[1:3], case[4]))
                chosen.append(case)
        return chosen

    for number in range(SETS):
        middle = dice.choice([tab for tab in by_tab if len(near[tab]) > 1] or list(by_tab))
        found.append((f'near {number}', 'near', drawn(near[middle], dice.randint(3, 6))))
        found.append((f'wide {number}', 'wide', drawn(list(by_tab), dice.randint(8, 15))))
    return found


def run_case(project, headers, number, case_id, steps, snapshot, qids, fresh):
    '''One case: every step (``(case ID, section, page, qid, place, mutation)``) changed, then one export.'''
    case = Case(case_id)
    before = contents(project)
    pages = list(dict.fromkeys((section, page, qid) for _, section, page, qid, _, _ in steps))
    allowed = {qid for _, _, qid in pages} | {
        answer.external_id.split(':', 1)[1] for section, page, _ in pages
        for answer in page_answers(project, section, page) if answer.external_id.startswith('mardi:Q')}
    done = []

    def put_back():
        for kept in reversed(done):
            restore(project, kept)

    for section, page, _ in pages:
        curate(project, section, page, True)
    for _, section, page, _, where, mutation in steps:
        value = value_at(project, section, page, where)
        change = change_of(project, value, mutation) if value is not None and mutation != 'delete' else None
        if BATCH == 'sets' and (value is None or (mutation != 'delete' and change is None)):
            case.result.setdefault('left out', []).append(f'{section}:{page}:{where}:{mutation}')
            continue
        if value is None or (mutation != 'delete' and change is None):
            put_back()
            for section, page, _ in pages:
                curate(project, section, page, False)
            case.result['status'] = 'skipped'
            case.result['found'].append({'what': 'the answer is not there' if value is None else
                                         'nothing else to choose'})
            return case, snapshot
        if change and str(change.get('external_id', '')).startswith('mardi:Q'):
            allowed.add(change['external_id'].split(':', 1)[1])
        case.result.setdefault('answers', []).append({
            'text': value.text[:80], 'option': value.option.uri if value.option else '',
            'external_id': value.external_id, **({'new': change['option'].uri} if change and change.get('option')
                                                 else {})})
        done.append(mutate(project, value, mutation))
    found, result = export(project, headers, case, 'change')
    case.result['plan'] = [[item['qid'], change['kind'], str(change.get('old'))[:120], str(change.get('new'))[:120]]
                           for item in (found.curation or []) for change in item['changes']]
    if result is None:
        case.result['status'] = 'refused'
        case.result['problems'] = [str(problem)[:300] for problem in found.problems][:5]
        put_back()
        for section, page, _ in pages:
            curate(project, section, page, False)
        now = case.timed('snapshot', entities, qids)
        if differences(snapshot, now):
            case.fail('refused but the Wikibase changed', changes=differences(snapshot, now))
            snapshot = now
        return case, snapshot

    nothing_left(project, case, 'change')
    for section, page, _ in pages:
        if baseline_of(project, section, page) is None or baseline_of(project, section, page).curate:
            case.fail('change: the tab is not locked again', tab=f'{section}:{page}')
    now = case.timed('snapshot', entities, qids)
    changed = differences(snapshot, now)
    case.result['changed'] = sorted(changed)
    if set(changed) - allowed:
        case.fail('change: other items changed', items=sorted(set(changed) - allowed), changes={
            qid: changed[qid] for qid in sorted(set(changed) - allowed)})
    if not changed and case.result['status'] == 'ok':
        case.result['status'] = 'no effect'
    if number % RESELECT_EVERY == 0 and case.result['status'] in ('ok', 'no effect'):
        other = case.timed('select again', fresh)
        for section, _, qid in pages:
            mine, theirs = tab_content(project, section, qid), tab_content(other, section, qid)
            if theirs is None and len(pages) > 1 and not any(
                    value.external_id == f'mardi:{qid}' and loads(section, value)
                    for section_, page_, qid_ in tabs(other) if qid_ != qid
                    for value in page_answers(other, section_, page_)):
                case.result.setdefault('not loaded', []).append(qid)    # the case took the last link that loads it
                continue
            if mine != theirs and theirs is not None and joined(mine) == joined(theirs):
                case.result.setdefault('joined', []).append(qid)    # two rows here, one statement on the Wikibase
                continue
            if mine is not None and theirs is not None and not mine - theirs and mine != theirs \
                    and not counterparts(project, section, qid, theirs - mine):
                case.result.setdefault('other side', []).append(qid)
                continue
            if mine != theirs:
                mine, theirs = mine or Counter(), theirs or Counter()
                case.fail('change: selected again, the tab differs', tab=f'{section}:{qid}', stored=now.get(qid),
                          only_here=[[str(answer), count] for answer, count in (mine - theirs).items()],
                          only_there=[[str(answer), count] for answer, count in (theirs - mine).items()])

    for section, page, _ in pages:
        curate(project, section, page, True)
    put_back()
    export(project, headers, case, 'restore')
    nothing_left(project, case, 'restore')
    now = case.timed('snapshot', entities, qids)
    left = differences(snapshot, now)
    if left:
        case.fail('restore: the Wikibase differs from the snapshot', changes=left)
        snapshot = now      # the next cases compare with the Wikibase as it is
    # Another tab that lost a row with the deletion (#241, PR 4) does not get it back with the restore: it shows
    # the Wikibase again once its item is selected again.  The next case starts from a new project.
    others = sorted(f'{key[0]}:{key[1]}' for key, content in contents(project).items()
                    if key not in {(section, qid) for section, _, qid in pages} and content != before.get(key))
    if others:
        case.result['other tabs'] = others
    return case, snapshot


def level1(project, headers):
    data = state()[DOC]
    mains = data['mains']
    documentation = selected(project, data['catalog'], mains)
    snapshot = json.loads((DIR / f'snapshot-{DOC}.json').read_text())
    qids = sorted(set(snapshot) | referred(documentation))
    results = DIR / f'results-{DOC}.jsonl'
    done = {json.loads(line)['case'] for line in results.read_text().splitlines()} if results.exists() else set()
    now = entities(qids)
    drift = differences(snapshot, now)
    if drift:
        (DIR / f'drift-{DOC}-{int(time.time())}.json').write_text(json.dumps(drift, sort_keys=True, indent=1))
        snapshot = now
    assert to_post(curated_gate(documentation, answers_of).payload) == NOTHING
    start, _, stop = CASES.partition(':')
    singles = {}
    if BATCH == 'pairs':
        singles = {row['case']: row for row in map(json.loads, SINGLES.read_text().splitlines())}
        listed = pairs(documentation, singles)
    elif BATCH == 'sets':
        singles = {row['case']: row for row in map(json.loads, SINGLES.read_text().splitlines())}
        listed = sets(documentation, singles)
    else:
        listed = [(case[0], BATCH, [case]) for case in cases(documentation)]
    chosen = list(enumerate(listed))[int(start) if start else None:int(stop) if stop else None]
    counts = {}
    for number, (case_id, kind, steps) in chosen:
        if case_id in done or not re.search(ONLY, case_id):
            continue
        headers.refresh()
        try:
            case, snapshot = run_case(documentation, headers, number, case_id, steps, snapshot, qids,
                                      lambda: selected(project, data['catalog'], mains))
            if case.result.get('other tabs'):
                documentation = selected(project, data['catalog'], mains)
        except Exception as error:  # noqa: BLE001 - a case that breaks is a finding, the batch goes on
            case = Case(case_id)
            case.fail('exception', error=repr(error), trace=traceback.format_exc()[-3000:])
            documentation = selected(project, data['catalog'], mains)
            snapshot = entities(qids)
        case.result['number'], case.result['kind'] = number, kind
        if BATCH == 'sets':
            case.result['cases'] = [step[0] for step in steps]
        if BATCH in ('pairs', 'sets') and 'plan' in case.result:
            alone = {tuple(change) for step in steps for change in singles[step[0]].get('plan', [])}
            together = {tuple(change) for change in case.result['plan']}
            case.result['beyond'], case.result['without'] = sorted(together - alone), sorted(alone - together)
        case.write(results)
        counts[case.result['status']] = counts.get(case.result['status'], 0) + 1
    return counts


@pytest.mark.django_db
def test_curation_stress(project, recorded, headers):
    assert DOC and BATCH, 'MARDMO_STRESS_DOC and MARDMO_STRESS_BATCH'
    DIR.mkdir(parents=True, exist_ok=True)
    recorded(*recordings(DOC))
    if BATCH == 'setup':
        print(f'{DOC}: {setup(project, headers)} items in the snapshot')
    elif BATCH == 'list':       # what the batch swap would change; writes nothing to the Wikibase
        data = state()[DOC]
        documentation = selected(project, data['catalog'], data['mains'])
        for number, (case_id, section, page, _, where, _) in enumerate(cases(documentation)):
            value = value_at(documentation, section, page, where)
            print(number, case_id, value.option.uri.rsplit('/', 1)[-1], '->',
                  next_type(value).uri.rsplit('/', 1)[-1])
    elif BATCH in ('level1', 'swap', 'pairs', 'sets'):
        print(f'{DOC}: {level1(project, headers)}')
    else:
        raise AssertionError(f'unknown batch {BATCH}')
