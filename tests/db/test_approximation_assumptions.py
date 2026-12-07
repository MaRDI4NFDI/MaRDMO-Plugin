'''Approximations are filled from the portal with their assumptions, also between quantities (#283).

The portal's answers are given (as the query rows are parsed); selecting an
item writes its relations, the assumption of each, and gives the assumption
formulas their pages.
'''
import pytest

from MaRDMO.core.constants import BASE_URI
from MaRDMO.core.entities import RelatantWithClassAndQualifier, RelatantWithQualifier
from MaRDMO.model.entities import MathematicalFormulation, MathematicalModel, QuantityOrQuantityKind, Task
from tests.db.conftest import select
from tests.db.test_relations import page

ASSUMPTION = ('mardi:Q900', 'small velocity', 'velocity much smaller than the speed of light')
QUALIFIER = ' || '.join(ASSUMPTION)
RELATIVISTIC = ('mardi:Q901', 'relativistic kinetic energy', 'kinetic energy of special relativity')
CLASSICAL = ('mardi:Q902', 'classical kinetic energy', 'kinetic energy of Newtonian mechanics')
ENERGY = ('mardi:Q903', 'energy', 'kind of quantity')


def row(**columns):
    return {key: {'value': value} for key, value in columns.items()}


@pytest.mark.parametrize('entity', [MathematicalModel, MathematicalFormulation, Task])
def test_an_approximation_is_read_with_its_assumptions(entity):
    other = ' <<||>> '.join(['mardi:Q905 || other || second assumption', QUALIFIER])
    data = entity.from_query_single(row(
        approximated_by=f'{" || ".join(CLASSICAL)} || {other}',
        approximates=f'{" || ".join(RELATIVISTIC)} || '))
    # The assumptions sorted, so that equal ones compare equal
    assert data.approximated_by == [RelatantWithQualifier(*CLASSICAL, ' <<||>> '.join(sorted(other.split(' <<||>> '))))]
    assert data.approximates == [RelatantWithQualifier(*RELATIVISTIC, '')]


def test_relations_between_quantities_are_read_with_class_and_assumptions():
    data = QuantityOrQuantityKind.from_query_single(row(
        approximated_by=f'{" || ".join(CLASSICAL)} || Quantity || {QUALIFIER}',
        specializes=f'{" || ".join(ENERGY)} || QuantityKind || ',
        specialized_by=f'{" || ".join(CLASSICAL)} || Quantity'))
    assert data.approximated_by == [RelatantWithClassAndQualifier(*CLASSICAL, 'Quantity', QUALIFIER)]
    assert data.specializes == [RelatantWithClassAndQualifier(*ENERGY, 'QuantityKind', '')]
    # Without qualifier column (e.g. another query): no assumption
    assert data.specialized_by == [RelatantWithClassAndQualifier(*CLASSICAL, 'Quantity', '')]


@pytest.fixture
def portal_items(monkeypatch):
    '''The portal knows the items put into the returned dict ({external_id: entity}).'''
    data = {}

    def fetch(items, mardi_query, wikidata_query, entity):
        return {external_id: data[external_id] for _, external_id, _ in items if external_id in data}
    for module in ('MaRDMO.model.handlers', 'MaRDMO.components.fill.base'):
        monkeypatch.setattr(f'{module}._fetch_by_source', fetch)
    # Formulas and symbols are not part of this test
    monkeypatch.setattr('MaRDMO.model.entities.fetch_formula_data', lambda qids: {})
    return data


def answers(documentation, path):
    return sorted((value.set_prefix, value.set_index, value.external_id) for value in
                  documentation.values.filter(attribute__uri=f'{BASE_URI}domain/{path}'))


def test_a_formula_approximation_is_filled_with_its_assumption(project, portal_items):
    portal_items[RELATIVISTIC[0]] = MathematicalFormulation(
        approximated_by=[RelatantWithQualifier(*CLASSICAL, QUALIFIER)])
    documentation = project('mardmo-model-catalog')
    select(documentation, 'model', 'Mathematical Formulation', RELATIVISTIC[0], RELATIVISTIC[1])
    relatants = answers(documentation, 'formulation/formulation-relatant')
    assumptions = answers(documentation, 'formulation/formulation-assumption')
    assert [external_id for _, _, external_id in relatants] == [CLASSICAL[0]]
    # In the set of the relation
    assert [(prefix, index) for prefix, index, _ in assumptions] == [(prefix, index) for prefix, index, _ in relatants]
    assert [external_id for _, _, external_id in assumptions] == [ASSUMPTION[0]]
    assert page(documentation, 'formulation', ASSUMPTION[0]) == ASSUMPTION[1:]


def test_a_quantity_approximation_is_filled_with_its_assumption(project, portal_items):
    portal_items[RELATIVISTIC[0]] = QuantityOrQuantityKind(
        qclass='Quantity',
        approximated_by=[RelatantWithClassAndQualifier(*CLASSICAL, 'Quantity', QUALIFIER)],
        specializes=[RelatantWithClassAndQualifier(*ENERGY, 'QuantityKind', QUALIFIER)])
    documentation = project('mardmo-model-catalog')
    select(documentation, 'model', 'Quantity', RELATIVISTIC[0], RELATIVISTIC[1])
    relatants = answers(documentation, 'quantity/quantity-to-quantity/relatant')
    assumptions = answers(documentation, 'quantity/quantity-to-quantity/assumption')
    assert [external_id for _, _, external_id in relatants] == [CLASSICAL[0]]
    assert [(prefix, index) for prefix, index, _ in assumptions] == [(prefix, index) for prefix, index, _ in relatants]
    assert [external_id for _, _, external_id in assumptions] == [ASSUMPTION[0]]
    assert page(documentation, 'formulation', ASSUMPTION[0]) == ASSUMPTION[1:]
    # A kind of quantity is in its own block, without assumption
    assert [external_id for _, _, external_id in answers(documentation, 'quantity/quantity-to-quantity-kind/relatant')
            ] == [ENERGY[0]]
