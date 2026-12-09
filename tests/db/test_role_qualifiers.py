'''A formula's contains relations have the role of the contained formula as qualifier, not assumptions.

The query of a formula gives the role (boundary condition, constraint, ...)
of a contained formula as the qualifier of the contains relation, a bare ID;
the relation's key (contains_boundary_condition, ...) says it already.  Only
"id || label || description" texts are assumptions.  Before, the fill-in read
the role as an assumption and failed: selecting a formula that contains
another with a role (found by the end-to-end tests, #242).
'''
from MaRDMO.components.fill.adders import add_relations_flexible
from MaRDMO.core.config import get_questions
from MaRDMO.core.constants import BASE_URI
from MaRDMO.core.entities import RelatantWithQualifier
from MaRDMO.core.properties import get_mathmoddb
from MaRDMO.core.values import is_qualifier_text
from MaRDMO.model.constants import props


class Formula:
    '''The relations of a formula as the fill-in has them; none but those given.'''

    def __init__(self, **relations):
        self.relations = relations

    def __getattr__(self, name):
        return self.relations.get(name, [])


def written(documentation, uri):
    return sorted(documentation.values.filter(attribute__uri=f'{BASE_URI}{uri}').values_list('external_id', flat=True))


def test_a_role_is_no_assumption(project):
    documentation = project('mardmo-model-catalog')
    formulation = get_questions('model')['Mathematical Formulation']
    data = Formula(
        contains_boundary_condition=[RelatantWithQualifier('mardi:Q2', 'boundary', 'a boundary condition', 'mardi:Q26')],
        assumes=[RelatantWithQualifier('mardi:Q3', 'balance', 'an assumed formula',
                                       'mardi:Q4 || continuity || a condition')],
    )
    add_relations_flexible(
        project=documentation, data=data,
        props={'keys': [*props['MF2MF'], *props['Formulation']], 'mapping': get_mathmoddb()},
        index={'set_prefix': 0},
        statement={'relation': f'{BASE_URI}{formulation["IntraClassRelation"]["uri"]}',
                   'relatant': f'{BASE_URI}{formulation["IntraClassElement"]["uri"]}',
                   'assumption': f'{BASE_URI}{formulation["Assumption"]["uri"]}'})
    assert written(documentation, formulation['IntraClassElement']['uri']) == ['mardi:Q2', 'mardi:Q3']
    # The assumption of "assumes", not the role of "contains boundary condition"
    assert written(documentation, formulation['Assumption']['uri']) == ['mardi:Q4']


def test_which_qualifiers_are_texts():
    assert is_qualifier_text('mardi:Q4 || continuity || a condition')
    assert is_qualifier_text('mardi:Q4 || a || b <<||>> mardi:Q5 || c || d')
    assert not is_qualifier_text('mardi:Q26')
    assert not is_qualifier_text('')
    assert not is_qualifier_text(None)
