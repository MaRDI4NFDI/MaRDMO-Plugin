'''The role "contains definition" of a formula in a model or task is gone (#394).

A definition is the defining formula of its quantity.  MaRDMO neither reads
the role from the MaRDI Portal nor offers or exports it.  A link saved
before has no relation type left, which the checks report as for any link
without one.
'''
from MaRDMO.model.constants import get_relations, props
from MaRDMO.model.entities import MODEL_FORMULA_ROLES

ROLE = 'https://rdmo.mardi4nfdi.de/terms/options/mathmoddb/contains-definition'


def test_the_role_is_neither_read_nor_offered_nor_exported():
    assert 'contains_definition' not in MODEL_FORMULA_ROLES
    assert 'contains_definition' not in props['MM2MF'] + props['T2MF']
    assert ROLE not in get_relations()
