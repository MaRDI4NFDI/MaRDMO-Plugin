'''A process step shows every use of an algorithm or method, also of the same one (#449).

The MaRDI Portal stores a use as a statement with its software (or
instrument), hardware, documentation and parameters as qualifiers.  Uses of
one item with other qualifiers are several statements, and several sets in
the interview.  Selecting the step again adds nothing that is there.
'''
import pytest

from MaRDMO.core.config import get_options
from MaRDMO.core.constants import BASE_URI
from MaRDMO.sources.portal import PortalItems
from MaRDMO.workflow.entities import ProcessStep, ProcessStepUsage
from tests.db.conftest import answer, save
from tests.db.test_hydration_pages import given, page_of, pages, selected

CATALOG = 'mardmo-interdisciplinary-workflow-catalog'
STEP = ('mardi:Q1', 'computing', 'a process step')
ALGORITHM, OTHER = 'mardi:Q316', 'mardi:Q318'
LAPACK, NUMPY = 'mardi:Q331', 'mardi:Q311'
LAPTOP, CLUSTER = 'mardi:Q342', 'mardi:Q399'
URL = 'https://netlib.org/lapack/'


def use(item, qualifier='', hardware='', url='', parameters=''):
    fields = [item, f'label {item}', 'text', qualifier, f'label {qualifier}', 'text',
              hardware, f'label {hardware}', 'text', '', url]
    return ProcessStepUsage.from_query(' || '.join(fields) + f' >|< {parameters}')


@pytest.fixture(autouse=True)
def the_step_only(monkeypatch):
    monkeypatch.setattr('MaRDMO.components.fill.base.find_portal_items', lambda **kwargs: PortalItems())
    given(monkeypatch, 'MaRDMO.components.fill.base', {})       # the pages of the items stay empty


@pytest.fixture
def step(project, monkeypatch):
    '''Selects the process step with the uses given, in the project of the calls before.'''
    chosen = {}

    def select(**uses):
        from MaRDMO.workflow.handlers import Information
        given(monkeypatch, 'MaRDMO.workflow.handlers', {STEP[0]: ProcessStep(**uses)})
        if not chosen:
            chosen['project'], chosen['item'] = selected(project, CATALOG, 'processstep', STEP)
        Information()._fill_process_step_batch(chosen['project'], [chosen['item']], catalog=CATALOG)
        return chosen['project']
    return select


def rows(documentation, item='algorithm', platform='software'):
    '''``{(item, software or instrument, hardware, documentation, parameters)}`` of the sets, as a sorted list.'''
    found = {}
    for part in (f'{item}-relatant', f'{platform}-relatant', 'hardware-relatant',
                 f'{"software" if item == "algorithm" else "method"}-documentation', f'{item}-parameter'):
        for value in page_of(documentation, 'processstep', STEP[0], f'processstep/{part}'):
            found.setdefault(value.set_index, {}).setdefault(part, []).append(value.external_id or value.text)
    return sorted(tuple(' + '.join(sorted(texts)) for texts in parts.values()) for parts in found.values())


USES = [use(ALGORITHM, LAPACK, LAPTOP, URL), use(ALGORITHM, NUMPY, CLUSTER), use(OTHER, NUMPY, CLUSTER)]
SHOWN = [(ALGORITHM, NUMPY, CLUSTER), (ALGORITHM, LAPACK, LAPTOP, URL), (OTHER, NUMPY, CLUSTER)]


def test_an_algorithm_with_other_software_and_hardware(step):
    documentation = step(uses_algorithm=USES)
    assert rows(documentation) == sorted(SHOWN)
    assert pages(documentation, 'algorithm') == {ALGORITHM, OTHER}      # one page each
    assert pages(documentation, 'software') == {LAPACK, NUMPY}


def test_uses_that_differ_in_the_parameters_only(step):
    documentation = step(uses_algorithm=[use(ALGORITHM, LAPACK, LAPTOP, parameters='tolerance 1e-8'),
                                         use(ALGORITHM, LAPACK, LAPTOP, parameters='tolerance 1e-4 || 100 steps')])
    assert rows(documentation) == [(ALGORITHM, LAPACK, LAPTOP, '100 steps + tolerance 1e-4'),
                                   (ALGORITHM, LAPACK, LAPTOP, 'tolerance 1e-8')]


def test_a_method_with_other_instruments(step):
    documentation = step(uses_method=[use('mardi:Q20', 'mardi:Q21'), use('mardi:Q20', 'mardi:Q22')])
    assert rows(documentation, 'method', 'instrument') == [('mardi:Q20', 'mardi:Q21'), ('mardi:Q20', 'mardi:Q22')]


@pytest.mark.parametrize('again', [USES, USES[::-1]], ids=['same order', 'other order'])
def test_selected_again_nothing_is_added(step, again):
    step(uses_algorithm=USES)
    assert rows(step(uses_algorithm=again)) == sorted(SHOWN)


def test_selected_again_a_new_use_is_added(step):
    step(uses_algorithm=USES[:1])
    assert rows(step(uses_algorithm=USES)) == sorted(SHOWN)


def test_a_row_the_user_changed_stands_for_its_use(step):
    '''The software of one row was replaced: selected again, the row stays and the old use does not come back.'''
    documentation = step(uses_algorithm=USES)
    changed = page_of(documentation, 'processstep', STEP[0], 'processstep/software-relatant').get(external_id=LAPACK)
    documentation.values.filter(pk=changed.pk).update(external_id='mardi:Q314', text='other')
    expected = sorted([(ALGORITHM, 'mardi:Q314', LAPTOP, URL), *(row for row in SHOWN if LAPACK not in row)])
    assert rows(step(uses_algorithm=USES)) == expected


def test_a_row_the_user_added_stays(step):
    '''A further use the user typed is kept and hides none of the portal's.'''
    documentation = step(uses_algorithm=USES)
    save(documentation,
         answer('processstep/algorithm-relatant', 'label', external_id=ALGORITHM, set_prefix='0|0', set_index=9),
         answer('processstep/software-relatant', 'label', external_id='mardi:Q314', set_prefix='0|0', set_index=9))
    assert rows(step(uses_algorithm=USES)) == sorted([*SHOWN, (ALGORITHM, 'mardi:Q314')])


def test_the_documentation_keeps_its_type(step):
    documentation = step(uses_algorithm=USES[:1])
    link = documentation.values.get(attribute__uri=f'{BASE_URI}domain/processstep/software-documentation')
    assert (link.text, link.option.uri) == (URL, get_options()['URL'])
