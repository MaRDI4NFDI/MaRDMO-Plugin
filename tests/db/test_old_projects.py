'''A real documentation made before 0.8.0 is refused, as it comes, not converted.

tests/data/old_projects/tsoularis_2001.xml is the RDMO export of Tsoularis
(2001) as it was documented with MaRDMO 0.7: its own items have "not found"
as ID, and its formula relations two attributes the questionnaire no longer
has (RDMO's import leaves their answers out).  The preview must say that the
project was made before 0.8.0 and offer no export; tests/data/projects has it
converted (dev-tests/convert_old_project.py).
'''
import pytest
from rdmo.core.xml import get_ns_map, get_uri, read_xml_file
from rdmo.projects.imports import RDMOXMLImport

from MaRDMO.export.checks import OLD_PROJECT
from tests.db.test_export import DATA, export


def imported_as_rdmo_does(project, path):
    '''The project export *path* imported as RDMO's import does it: answers of unknown attributes are left out.'''
    root = read_xml_file(path)
    importer = RDMOXMLImport('xml', 'xml', 'rdmo.projects.imports.RDMOXMLImport')
    importer.ns_map = get_ns_map(root)
    documentation = project(get_uri(root.find('catalog'), importer.ns_map).rsplit('/', 1)[1])
    left_out = 0
    for node in root.find('values').findall('value'):
        value = importer.get_value(node)
        if value.attribute is None:
            left_out += 1
            continue
        value.project = documentation
        value.save()
    return documentation, left_out


# RDMO's import saves each answer: MaRDMO's pre_save gives every "not found" a new user: ID,
# relations included, and the preview lists the broken relations instead (open, see the module)
@pytest.mark.xfail(strict=True, reason='an imported old project gets user: IDs; decision pending')
def test_a_documentation_made_before_0_8_0_is_refused(project, portal):
    portal('old_tsoularis_2001')
    documentation, left_out = imported_as_rdmo_does(project, DATA / 'old_projects' / 'tsoularis_2001.xml')
    assert left_out == 28   # the 14 rows of the formula relations (relation and related formula)
    assert documentation.values.filter(external_id='not found').count() > 250
    result = export(documentation)
    assert any(OLD_PROJECT in message for message in result['messages'])
    assert 'payload' not in result
