'''An item related to itself (#435): a problem, or a hint if its MaRDI Portal item has the relation already.

Every relation between items of the same kind, in every catalog.  Two tabs of
one item are the same item: the IDs are compared, not the tabs.
'''
import pytest

from MaRDMO.algorithm.checks import AlgorithmChecks
from MaRDMO.core.properties import get_mathmoddb
from MaRDMO.model.catalog import CATALOG_MODEL
from MaRDMO.model.checks import ModelChecks
from MaRDMO.project.pages import PageRef
from MaRDMO.workflow.checks import WorkflowChecks

PORTAL, OWN, OTHER = 'mardi:Q5', 'user:0b5c1e8a-7d1c-4d7e-9d2a-1f3a6c9e2b10', 'mardi:Q6'

# (checks, method, section, relation, further answers of the page, static relation)
RELATIONS = [
    (ModelChecks, 'model', 'model', 'RelationMM', {}, False),
    (ModelChecks, 'task', 'task', 'RelationT', {}, False),
    (ModelChecks, 'formulation', 'formulation', 'RelationMF', {}, False),
    (ModelChecks, 'quantity', 'quantity', 'RelationQQ', {'QorQK': 'Quantity'}, False),
    (ModelChecks, 'quantity', 'quantity', 'RelationQKQK', {'QorQK': 'QuantityKind'}, False),
    (ModelChecks, 'model_problem', 'problem', 'RelationRP', {}, False),
    (ModelChecks, 'field', 'field', 'RelationRF', {}, False),
    (AlgorithmChecks, 'algorithm', 'algorithm', 'RelationA', {}, False),
    (AlgorithmChecks, 'algo_problem', 'problem', 'RelationP', {}, False),
    (AlgorithmChecks, 'software', 'software', 'RelationS', {}, True),
    (WorkflowChecks, 'workflow', 'workflow', 'RelationWF', {}, False),
    (WorkflowChecks, 'workflow_software', 'software', 'RelationS', {}, True),
]


@pytest.fixture
def on_portal(monkeypatch):
    '''The items the statements of the portal item Q5 name; the items asked for.'''
    items, asked = [], []

    def fetch(qids, api_url, deadline, what, cache=None):
        asked.extend(qids)
        return {'Q5': {'P1': [{'mainsnak': {'datavalue': {'value': {'id': item}}}} for item in items]}}
    monkeypatch.setattr('MaRDMO.export.checks.fetch_claims', fetch)
    return items, asked


def found(case, item, target):
    '''The findings on the relation of the page with *item* (tab 1) to *target* (a page reference).'''
    checks_class, method, section, relation, answers, static = case
    answers = {key: get_mathmoddb().get(key=value)['label'] for key, value in answers.items()}
    entry = target if static else {'relation': {'url': 'P9'}, 'relatant': target}
    data = {section: {0: {'ID': item, 'Name': 'a', 'Tab': '1', **answers, relation: {0: entry}}}}
    checks = checks_class()
    getattr(checks, method)(None, data, *([CATALOG_MODEL] if checks_class is ModelChecks else []))
    return [(problem.page.tab, problem.field, problem.hint) for problem in checks.err
            if 'related to itself' in problem.message]


@pytest.mark.parametrize('case', RELATIONS, ids=lambda case: f'{case[0].__name__}-{case[3]}')
class TestEveryRelation:

    def test_an_own_item_related_to_itself_is_a_problem(self, case, on_portal):
        assert found(case, OWN, PageRef(case[2], 0, 'a', '1', OWN)) == [('1', case[3], False)]
        assert on_portal[1] == []

    def test_a_portal_item_the_user_relates_to_itself_is_a_problem(self, case, on_portal):
        assert found(case, PORTAL, PageRef(case[2], 0, 'a', '1', PORTAL)) == [('1', case[3], False)]

    def test_a_relation_the_portal_item_has_is_a_hint(self, case, on_portal):
        on_portal[0].append('Q5')
        assert found(case, PORTAL, PageRef(case[2], 0, 'a', '1', PORTAL)) == [('1', case[3], True)]

    def test_another_tab_of_the_item_is_the_item(self, case, on_portal):
        assert found(case, OWN, PageRef(case[2], 1, 'b', '2', OWN)) == [('1', case[3], False)]

    def test_another_item_is_none(self, case, on_portal):
        assert found(case, OWN, PageRef(case[2], 1, 'a', '2', OTHER)) == []
        assert found(case, PORTAL, OTHER) == []
        assert on_portal[1] == []


def test_items_without_id_are_not_compared(on_portal):
    '''Two tabs without item: nothing says that they are one.'''
    assert found(RELATIONS[0], '', PageRef('model', 1, 'b', '2', '')) == []


@pytest.mark.parametrize('item', [OWN, PORTAL])
def test_a_quantity_may_be_a_symbol_of_its_own_definition(monkeypatch, item):
    '''The symbol table is no relation: the defined quantity itself is one of its symbols.'''
    monkeypatch.setattr('MaRDMO.model.checks.has_equivalence_sign', lambda formula: True)
    this = PageRef('quantity', 0, 'v', '1', item)
    checks = ModelChecks()
    checks.quantity(None, {'quantity': {0: {
        'ID': item, 'Name': 'v', 'Tab': '1', 'QorQK': get_mathmoddb().get(key='Quantity')['label'],
        'Formula': {0: r'v \equiv s / t'}, 'element': {0: {'symbol': 'v', 'quantity': this}}}}}, CATALOG_MODEL)
    assert not [problem for problem in checks.err if 'related to itself' in problem.message]


@pytest.mark.parametrize('case', RELATIONS[3:5], ids=lambda case: case[3])
def test_the_symbol_of_the_definition_does_not_excuse_a_relation(monkeypatch, case):
    '''On the portal the quantity stands for a symbol of its own definition (a qualifier): no relation to itself.'''
    monkeypatch.setattr('MaRDMO.export.checks.fetch_claims', lambda *args, **kwargs: {'Q5': {'P983': [{
        'mainsnak': {'datavalue': {'value': 'v'}},
        'qualifiers': {'P984': [{'datavalue': {'value': {'id': 'Q5'}}}]}}]}})
    assert found(case, PORTAL, PageRef('quantity', 0, 'v', '1', PORTAL)) == [('1', case[3], False)]
