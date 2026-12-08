'''Approximations are filled from the portal with their assumptions, also between quantities (#283).

The portal's answers are given (as the query rows are parsed); selecting an
item writes its relations, the assumption of each, and gives the assumption
formulas their pages.
'''
import pytest

from MaRDMO import main
from MaRDMO.core.catalogs import catalog_of
from MaRDMO.core.config import get_properties, get_url
from MaRDMO.core.constants import BASE_URI
from MaRDMO.core.entities import RelatantWithClassAndQualifier, RelatantWithQualifier
from MaRDMO.model.checks import ModelChecks
from MaRDMO.model.entities import MathematicalFormulation, MathematicalModel, QuantityOrQuantityKind, Task
from MaRDMO.sources.portal import PortalItems
from tests.db.conftest import answer, save, select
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


# Checks and export
# -----------------------------------------------------------------------------

def own_page(section, index, identifier, name, *extra):
    return [answer(section, f'{section} {index + 1}', set_index=index),
            answer(f'{section}/id', 'new item', external_id=identifier, set_index=index),
            answer(f'{section}/name', name, set_prefix=str(index)),
            answer(f'{section}/description', f'a {name}', set_prefix=str(index)), *extra]


def quantity_page(index, identifier, name):
    return own_page('quantity', index, identifier, name,
                    answer('quantity/is-quantity-or-quantity-kind', option='mathmoddb/quantity', set_prefix=str(index)))


def quantity_relation(option, relatant, assumption=None):
    '''A row of the quantity-to-quantity block of page 0.'''
    return [answer('quantity/quantity-to-quantity/relation', option=f'mathmoddb/{option}', set_prefix='0'),
            answer('quantity/quantity-to-quantity/relatant', relatant[1], external_id=relatant[0], set_prefix='0'),
            *([answer('quantity/quantity-to-quantity/assumption', assumption[1], external_id=assumption[0],
                      set_prefix='0')] if assumption else [])]


def preview_answers(documentation):
    provider = main.MaRDMOExportProvider('wikibase', 'x', 'MaRDMO.main.MaRDMOExportProvider')
    provider.project, provider.snapshot = documentation, None
    return provider.get_post_data()[0]


def assumption_findings(documentation):
    return [str(problem) for problem in ModelChecks().run(
        project=documentation, data=preview_answers(documentation), catalog=str(documentation.catalog))
        if 'Assumption' in problem.message]


@pytest.fixture
def offline(monkeypatch):
    monkeypatch.setattr('MaRDMO.model.worker.annotate_formulas', lambda answers: None)
    monkeypatch.setattr('MaRDMO.model.checks.check_formulas', lambda formulas: {})


OWN_A, OWN_B, OWN_F = ('user:a', 'speed of a body'), ('user:b', 'slow speed'), ('user:f', 'v much smaller than c')


@pytest.mark.parametrize('catalog', ['mardmo-model-catalog', 'mardmo-model-basics-catalog'])
@pytest.mark.parametrize('option, found', [
    ('approximated-by', ['Formula (Page formulation 1): Missing Assumption (Formula Approximation)']),
    ('approximates', ['Formula (Page formulation 1): Missing Assumption (Formula Approximation)']),
    ('specialized-by', []), ('specializes', []),
])
def test_an_approximation_needs_an_assumption_a_specialization_not(project, offline, catalog, option, found):
    documentation = project(catalog)
    save(documentation, *own_page('formulation', 0, OWN_A[0], OWN_A[1]), *own_page('formulation', 1, OWN_B[0], OWN_B[1]),
         answer('formulation/formulation-relation', option=f'mathmoddb/{option}', set_prefix='0'),
         answer('formulation/formulation-relatant', OWN_B[1], external_id=OWN_B[0], set_prefix='0'))
    assert assumption_findings(documentation) == found


def test_a_quantity_approximation_needs_an_assumption(project, offline):
    documentation = project('mardmo-model-catalog')
    save(documentation, *quantity_page(0, *OWN_A), *quantity_page(1, *OWN_B),
         *quantity_relation('approximated-by', OWN_B))
    assert assumption_findings(documentation) == [
        'Quantity [Kind] (Page quantity 1): Missing Assumption (Quantity Approximation)']


def test_an_assumption_without_page_is_reported_for_quantities(project, offline):
    documentation = project('mardmo-model-catalog')
    save(documentation, *quantity_page(0, *OWN_A), *quantity_page(1, *OWN_B),
         *quantity_relation('approximated-by', OWN_B, OWN_F))
    messages = [str(problem) for problem in ModelChecks().run(
        project=documentation, data=preview_answers(documentation), catalog=str(documentation.catalog))]
    assert 'Quantity [Kind] (Page quantity 1): Selected Formula not found in Section' in messages
    assert not [message for message in messages if 'Missing Assumption' in message]


def test_a_quantity_approximation_is_exported_with_its_assumption(project, offline, monkeypatch):
    # Nothing of it is on the portal already
    monkeypatch.setattr('MaRDMO.export.duplicates.find_portal_items', lambda **kwargs: PortalItems())
    documentation = project('mardmo-model-catalog')
    save(documentation, *quantity_page(0, *OWN_A), *quantity_page(1, *OWN_B), *own_page('formulation', 0, *OWN_F),
         *quantity_relation('approximated-by', OWN_B, OWN_F))
    answers = preview_answers(documentation)
    payload, _ = catalog_of(str(documentation.catalog)).prepare_class().export(answers, get_url('mardi', 'uri'))
    properties = get_properties()
    items = {entry['label']: key for key, entry in payload.items() if key.startswith('Item')}
    statements = [statement for statement in payload[items[OWN_A[1]]].get('statements') or []
                  if statement[0] == properties['approximated by']]
    assert len(statements) == 1
    assert [(qualifier['property']['id'], qualifier['value']['content']) for qualifier in statements[0][3]] == [
        (properties['assumes'], items[OWN_F[1]])]
