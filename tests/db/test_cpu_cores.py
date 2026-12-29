'''The number of cores of a CPU (#447): answered on the hardware tabs, stored on the item of the CPU.

The workflow is selected (recorded portal answers): its hardware (tab 0) has
one CPU with 8 cores.  The CPU has no tab of its own, so the hardware tab
owns the statement; an item has one number of cores.
'''
import copy
import json

import pytest
from rdmo.domain.models import Attribute
from rdmo.projects.models import Value

from MaRDMO.core.config import get_properties
from MaRDMO.core.constants import BASE_URI
from MaRDMO.export import curation
from MaRDMO.export.payload import claims
from MaRDMO.project.baseline import baseline_of, record
from MaRDMO.project.protection import curate
from tests.db.conftest import select
from tests.db.test_curation_export import change, edits, posted, run, someone_else  # noqa: F401
from tests.db.test_hydration import CASES

HARDWARE, CPU = 'Q6487066', 'Q6487068'


@pytest.fixture
def workflow(project, portal):
    portal('workflow', 'export_portal_workflow', 'export_portal_cpu_cores')
    catalog, qkey, page, external_id, label, description = CASES['workflow']
    documentation = project(catalog)
    select(documentation, qkey, page, external_id, f'{label} ({description}) [mardi]')
    return documentation


@pytest.fixture
def curated(workflow):
    curate(workflow, 'hardware', 0, True)
    return workflow


def cores(documentation, page=0):
    return documentation.values.get(attribute__uri=f'{BASE_URI}domain/hardware/cores', set_prefix=f'{page}|0')


def put(documentation, path, set_prefix='', set_index=0, **fields):
    Value.objects.create(project=documentation, snapshot=None, set_prefix=set_prefix, set_index=set_index,
                         attribute=Attribute.objects.get(uri=f'{BASE_URI}domain/{path}'), **fields)


def second_hardware(documentation, number, item_id='user:hw2', cpu=f'mardi:{CPU}'):
    '''A second hardware tab (page 1) with a CPU and its number of cores.'''
    put(documentation, 'hardware', set_index=1, text='HW2')
    put(documentation, 'hardware/id', set_index=1, external_id=item_id, text='Another laptop')
    put(documentation, 'hardware/name', set_prefix='1', text='Another laptop')
    put(documentation, 'hardware/description', set_prefix='1', text='laptop with the same processor')
    put(documentation, 'hardware/nodes', set_prefix='1', text='1')
    put(documentation, 'hardware/cpu', set_prefix='1|0', external_id=cpu, text='AMD Ryzen 7 4700U (a CPU) [mardi]')
    put(documentation, 'hardware/number-of-cpu', set_prefix='1|0', text='1')
    put(documentation, 'hardware/cores', set_prefix='1|0', text=number)


def after_the_export(documentation, gate):
    payload = json.loads(json.dumps(gate.payload))
    for key in payload:
        if key.startswith(curation.EDIT):
            payload[key]['done'] = True
    curation.finish(documentation, payload)


def to_post(gate):
    return [entry for entry in posted(gate, CPU, get_properties()['number of processor cores'])
            if entry['exists'] == 'false']


def test_nothing_changed_nothing_to_do(curated):
    gate = run(curated)
    assert gate.clear, gate.problems
    assert edits(gate) == [] and gate.curation == [] and to_post(gate) == []


def test_the_new_number_replaces_the_old_one_and_the_preview_shows_it(curated):
    change(cores(curated), text='9')
    gate = run(curated)
    assert gate.clear, gate.problems
    [edit] = edits(gate)
    assert (edit['qid'], edit['method'], edit['kind']) == (CPU, 'put', 'changed')
    assert edit['payload']['statement']['value']['content']['amount'] == '+9'
    # Not posted as a second number
    assert to_post(gate) == []
    [item] = gate.curation
    assert item['qid'] == CPU
    [shown] = item['changes']
    assert shown['old'].endswith('8') and shown['new'].endswith('9') and shown['via'] == 'HW1'


def test_a_locked_tab_with_the_same_cpu_follows(curated):
    second_hardware(curated, '8', item_id='mardi:Q6487999')
    record(curated.pk, 'hardware', 1, 'Q6487999')
    change(cores(curated), text='9')
    gate = run(curated)
    assert gate.clear, gate.problems
    [edit] = edits(gate)
    assert edit['method'] == 'put' and to_post(gate) == []
    after_the_export(curated, gate)
    assert cores(curated, 1).text == '9'
    other = baseline_of(curated, 'hardware', 1)
    assert other.qid == 'Q6487999' and not other.curate
    assert [answer[4] for answer in other.answers if answer[0].endswith('/cores')] == ['9']
    assert not baseline_of(curated, 'hardware', 0).curate


def test_a_cpu_replaced_or_removed_on_the_tab_keeps_its_number_on_the_portal(curated):
    cpu = curated.values.get(attribute__uri=f'{BASE_URI}domain/hardware/cpu')
    change(cpu, external_id='user:cpu2', text='CPU X (another CPU)')
    change(cores(curated), text='16')
    gate = run(curated)
    assert gate.clear, gate.problems
    assert [edit['qid'] for edit in edits(gate)] == [HARDWARE]


def test_a_portal_with_both_numbers_loses_the_old_one(curated, someone_else, monkeypatch):  # noqa: F811
    prop = get_properties()['number of processor cores']

    def both(items):
        [claim] = items[CPU][prop]
        second = copy.deepcopy(claim)
        second['id'] += '-second'
        second['mainsnak']['datavalue']['value']['amount'] = '+9'
        return {**items, CPU: {**items[CPU], prop: [claim, second]}}
    fetch = claims.fetch_claims
    monkeypatch.setattr(claims, 'fetch_claims', lambda qids, *args, **kwargs: (
        lambda found: both(found) if len(found.get(CPU, {}).get(prop, [])) == 1 else found)(
            fetch(qids, *args, **kwargs)))
    someone_else(lambda entity: entity.update(claims=both({CPU: entity['claims']})[CPU])
                 if entity.get('id') == CPU else None)
    change(cores(curated), text='9')
    gate = run(curated)
    assert gate.clear, gate.problems
    [edit] = edits(gate)
    assert edit['method'] == 'delete' and edit['old'].endswith('8') and to_post(gate) == []


def test_changed_on_the_portal_since_loading_is_a_conflict(curated, someone_else):  # noqa: F811
    prop = get_properties()['number of processor cores']

    def twelve(entity):
        for claim in entity.get('claims', {}).get(prop, []):
            claim['mainsnak']['datavalue']['value']['amount'] = '+12'
    someone_else(twelve)
    change(cores(curated), text='9')
    gate = run(curated)
    assert not gate.clear and 'was changed on the MaRDI Portal' in gate.problems[0].message


def test_another_number_on_a_new_hardware_stops_the_export(workflow):
    second_hardware(workflow, '16')
    gate = run(workflow)
    [problem] = gate.problems
    assert CPU in problem.message and 'has 8 processor cores' in problem.message and 'says 16' in problem.message


def test_the_number_of_the_portal_on_a_new_hardware_is_fine(workflow):
    second_hardware(workflow, '8')
    gate = run(workflow)
    assert gate.clear, gate.problems
    assert to_post(gate) == []


def test_a_curated_and_a_new_hardware_must_agree(curated):
    second_hardware(curated, '8')
    change(cores(curated), text='9')
    gate = run(curated)
    assert not gate.clear and 'still given on the tab' in gate.problems[0].message


def test_two_numbers_for_a_new_cpu_stop_the_export(workflow):
    for page, number in ((1, '8'), (2, '16')):
        put(workflow, 'hardware', set_index=page, text=f'HW{page + 1}')
        put(workflow, 'hardware/id', set_index=page, external_id=f'user:hw{page}', text=f'Laptop {page}')
        put(workflow, 'hardware/name', set_prefix=str(page), text=f'Laptop {page}')
        put(workflow, 'hardware/description', set_prefix=str(page), text=f'laptop number {page}')
        put(workflow, 'hardware/nodes', set_prefix=str(page), text='1')
        put(workflow, 'hardware/cpu', set_prefix=f'{page}|0', external_id='user:cpu2', text='CPU X (a new CPU)')
        put(workflow, 'hardware/number-of-cpu', set_prefix=f'{page}|0', text='1')
        put(workflow, 'hardware/cores', set_prefix=f'{page}|0', text=number)
    gate = run(workflow)
    assert ['different numbers of processor cores (16, 8)' in problem.message for problem in gate.problems] == [True]
