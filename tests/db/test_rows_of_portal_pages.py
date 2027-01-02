'''On the page of a portal item, what a row lacks is a hint only if MaRDMO loaded the row (#283).

A row the user added (or changed) is written to the portal and must be
complete: what it lacks is a problem, as on the user's own pages.  Without
baseline (copied or imported projects) a portal page keeps its hints.  An
option without its value is never loaded from the portal: always a problem.
'''
import pytest

from MaRDMO import main
from MaRDMO.core.constants import BASE_URI
from MaRDMO.core.entities import RelatantWithQualifier
from MaRDMO.model.checks import ModelChecks
from MaRDMO.model.entities import MathematicalFormulation, QuantityOrQuantityKind
from MaRDMO.project.baseline import ATTRIBUTE, baseline_of
from MaRDMO.project.baseline import LoadedRows, record
from tests.db.conftest import answer, django_db_setup, save, select  # noqa: F401 (fixture)
from tests.db.test_approximation_assumptions import portal_items  # noqa: F401 (fixture)

GENERAL = ('mardi:Q910', 'general formula', 'a general formula')
SPECIAL = ('mardi:Q911', 'special formula', 'a special formula')
OTHER = ('mardi:Q912', 'other formula', 'another special formula')
ASSUMPTION = 'Missing Assumption (Formula Approximation)'


@pytest.fixture
def offline(monkeypatch):
    monkeypatch.setattr('MaRDMO.model.worker.annotate_formulas', lambda answers: None)
    monkeypatch.setattr('MaRDMO.model.checks.check_formulas', lambda formulas: {})


def findings(documentation, message):
    '''The findings *message* of the checks: ``[(page tab, hint)]``.'''
    provider = main.MaRDMOExportProvider('wikibase', 'x', 'MaRDMO.main.MaRDMOExportProvider')
    provider.project, provider.snapshot = documentation, None
    answers, _ = provider.get_post_data()
    return [(problem.page.tab, problem.hint) for problem in
            ModelChecks().run(project=documentation, data=answers, catalog=str(documentation.catalog))
            if problem.message == message]


def relation(documentation, option, external_id, text, set_index):
    '''A relation row of the formula on page 0, as the user adds it.'''
    save(documentation,
         answer('formulation/formulation-relation', option=f'mathmoddb/{option}', set_prefix='0', set_index=set_index),
         answer('formulation/formulation-relatant', text, external_id=external_id, set_prefix='0',
                set_index=set_index))


@pytest.fixture
def general(project, portal_items, offline):  # noqa: F811
    '''The portal formula GENERAL, approximated by SPECIAL without assumption, selected on page 0.'''
    portal_items[GENERAL[0]] = MathematicalFormulation(approximated_by=[RelatantWithQualifier(*SPECIAL, '')])
    documentation = project('mardmo-model-catalog')
    select(documentation, 'model', 'Mathematical Formulation', GENERAL[0], GENERAL[1])
    assert baseline_of(documentation, 'formulation', 0) is not None
    return documentation


def test_a_loaded_row_without_assumption_is_a_hint(general):
    assert findings(general, ASSUMPTION) == [('F1', True)]


def test_a_row_the_user_added_without_assumption_is_a_problem(general):
    relation(general, 'approximated-by', OTHER[0], OTHER[1], 5)
    assert findings(general, ASSUMPTION) == [('F1', False)]


def test_a_relatant_the_user_added_to_a_loaded_row_is_a_problem(general):
    row = general.values.get(attribute__uri=f'{BASE_URI}domain/formulation/formulation-relatant', set_prefix='0')
    save(general, answer('formulation/formulation-relatant', OTHER[1], external_id=OTHER[0], set_prefix='0',
                         set_index=row.set_index, collection_index=1))
    assert findings(general, ASSUMPTION) == [('F1', False)]


def test_a_loaded_row_the_user_moved_stays_a_hint(general):
    general.values.filter(attribute__uri__startswith=f'{BASE_URI}domain/formulation/formulation-rel',
                          set_prefix='0').update(set_index=7)
    assert findings(general, ASSUMPTION) == [('F1', True)]


def test_without_baseline_a_portal_page_keeps_its_hints(general):
    relation(general, 'approximated-by', OTHER[0], OTHER[1], 5)
    general.values.filter(attribute__uri=ATTRIBUTE).delete()
    assert findings(general, ASSUMPTION) == [('F1', True)]


def test_rows_of_another_block_with_the_same_number_do_not_count(general):
    # A symbol row 0 the user added: the relation row 0 is still as loaded
    save(general, answer('formulation/element/symbol', 'x', set_prefix='0', set_index=0))
    assert findings(general, ASSUMPTION) == [('F1', True)]


def test_a_symbol_row_the_user_added_without_quantity_is_a_problem(general):
    save(general, answer('formulation/element/symbol', 'x', set_prefix='0', set_index=0))
    # As if the portal had the symbol without quantity (#179): loaded
    record(general.pk, 'formulation', 0, GENERAL[0].split(':')[1])
    assert findings(general, 'Missing Formula Quantity') == [('F1', True)]
    save(general, answer('formulation/element/symbol', 'y', set_prefix='0', set_index=1))
    assert findings(general, 'Missing Formula Quantity') == [('F1', False)]


def test_an_option_without_its_value_is_a_problem_on_a_portal_page(project, portal_items, offline):  # noqa: F811
    portal_items[GENERAL[0]] = QuantityOrQuantityKind(qclass='QuantityKind')
    documentation = project('mardmo-model-catalog')
    select(documentation, 'model', 'Quantity', GENERAL[0], GENERAL[1])
    save(documentation, answer('quantity/reference-quantity-kind', option='mathmoddb/qudt-quantitykind-id',
                               set_prefix='0', collection_index=0))
    assert findings(documentation, 'QUDT Quantity Kind ID selected, but no ID provided!') == [('QQK1', False)]


def test_loaded_rows():
    attributes = ['relation', 'relatant']
    recorded = {0: {('relation', 'specializes', '', ''), ('relatant', '', 'mardi:Q1', ''),
                    ('assumption', '', 'mardi:Q9', '')}}
    current = {3: {('relation', 'specializes', '', ''), ('relatant', '', 'mardi:Q1', '')},
               4: {('relation', 'approximates', '', ''), ('relatant', '', 'mardi:Q1', '')},
               5: set()}
    loaded = LoadedRows(current, recorded)
    assert loaded(3, attributes)
    assert not loaded(4, attributes)
    assert loaded(5, attributes)


def test_the_blocks_name_attributes_of_the_questionnaire(db, django_db_setup):  # noqa: F811
    from rdmo.domain.models import Attribute
    from MaRDMO.export.checks import ROW_BLOCKS
    paths = {path for block in ROW_BLOCKS.values() for path in block}
    known = set(Attribute.objects.filter(uri__in=[f'{BASE_URI}domain/{path}' for path in paths])
                .values_list('uri', flat=True))
    assert {path for path in paths if f'{BASE_URI}domain/{path}' not in known} == set()
