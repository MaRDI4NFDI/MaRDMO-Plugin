'''Selections in the workflow catalog besides the workflow itself (``workflow.handlers``).

A part of a workflow selected on its own page (software, hardware, data set,
algorithm, process step) fills that page; a CPU brings its number of cores; a
model of the workflow brings the computational tasks the MaRDI Portal says use
it.  The answers of the portal and Wikidata are recorded (``workflow`` and
``workflow_parts``).
'''
import pytest
from rdmo.projects.models import Value
from rdmo.projects.signals import value_created

from MaRDMO.core.constants import BASE_URI
from tests.db.conftest import answer, select

PENDULUM = 'mardi:Q6821405'           # mathematical pendulum model, used by two computational tasks
PENDULUM_TASKS = {'mardi:Q6821444', 'mardi:Q6821445'}
CPU = 'mardi:Q6487068'                # a CPU of the workflow recording, with 8 cores


@pytest.fixture
def workflow(project, portal):
    portal('workflow', 'workflow_parts')
    return project('mardmo-interdisciplinary-workflow-catalog')


def answers(project, path, **fields):
    return list(project.values.filter(snapshot=None, attribute__uri=f'{BASE_URI}domain/{path}', **fields)
                .order_by('collection_index'))


def saved(project, path, text, **fields):
    '''Save an answer and send RDMO's signal, as the interview does.'''
    value = answer(path, text, **fields)
    value.project = project
    value.save()
    value_created.send(sender=Value, instance=value)
    return value


@pytest.mark.parametrize('page, section, external_id', [
    ('Software', 'software', 'mardi:Q6230812'),
    ('Hardware', 'hardware', 'mardi:Q6487066'),
    ('Data Set', 'dataset', 'mardi:Q6486605'),
    ('Algorithm', 'algorithm', 'mardi:Q6032636'),
    ('Process Step', 'processstep', 'mardi:Q6486604'),
])
def test_a_part_selected_on_its_own_page_fills_the_page(workflow, page, section, external_id):
    select(workflow, 'workflow', page, external_id, f'{page} [mardi]')
    names = answers(workflow, f'{section}/name', set_prefix='0')
    assert [name.text for name in names] and names[0].text not in ('', 'No Label Provided!')
    descriptions = answers(workflow, f'{section}/description', set_prefix='0')
    assert descriptions and descriptions[0].text


def test_a_cpu_brings_its_number_of_cores(workflow):
    saved(workflow, 'hardware/cpu', 'CPU [mardi]', external_id=CPU, set_prefix='0', set_index=0)
    assert [value.text for value in answers(workflow, 'hardware/cores', set_prefix='0')] == ['8']


def test_a_new_cpu_asks_nobody(workflow):
    saved(workflow, 'hardware/cpu', 'my CPU', external_id='user:4a1f', set_prefix='0', set_index=0)
    assert answers(workflow, 'hardware/cores') == []


def test_a_model_brings_the_tasks_that_use_it(workflow):
    saved(workflow, 'workflow/model', 'mathematical pendulum model [mardi]', external_id=PENDULUM,
          set_prefix='0', set_index=0)
    tasks = answers(workflow, 'workflow/task', set_prefix='0', set_index=0)
    assert {task.external_id for task in tasks} == PENDULUM_TASKS
    assert [task.collection_index for task in tasks] == [0, 1]
    assert all(task.text.endswith('[mardi]') for task in tasks)


@pytest.mark.parametrize('external_id', ['user:4a1f', 'wikidata:Q1234567'])
def test_a_model_not_on_the_portal_asks_nobody_for_tasks(workflow, external_id):
    '''Only the MaRDI Portal knows the tasks of a model; nothing is sent for the others.'''
    saved(workflow, 'workflow/model', 'a model', external_id=external_id, set_prefix='0', set_index=0)
    assert answers(workflow, 'workflow/task') == []
