'''A documentation made before 0.8.0, imported with RDMO's import, is refused with its reason.

tests/data/old_projects/tsoularis_2001.xml is the RDMO export of Tsoularis
(2001) as it was documented with MaRDMO 0.7: its own items have "not found"
as ID, and its formula relations two attributes the questionnaire no longer
has.  Imported as a user does it (upload, then confirm, RDMO's import views),
its answers keep their IDs: the preview says that the project was made before
0.8.0 and offers no export, instead of listing the relations that new IDs
would break.  An export of 0.8.0 has no "not found": its import keeps its IDs
as well (tests/data/projects has tsoularis converted).
'''
import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from rdmo.projects.models import Project

from MaRDMO.export.checks import OLD_PROJECT
from tests.db.test_export import DATA, export


def import_file(client, path):
    '''Import the project export *path* as the user does: upload, then confirm every answer.

    The confirmation posts a field per answer: more than Django's default
    limit of 1000 (DATA_UPLOAD_MAX_NUMBER_FIELDS), which an RDMO with large
    projects must raise (the tests' settings do, :func:`fields`).
    '''
    upload = SimpleUploadedFile(path.name, path.read_bytes(), content_type='application/xml')
    # RDMO 3: the upload of the project list, then the preview of RDMO's XML import, then its confirmation
    response = client.post('/api/v1/projects/projects/imports/', {'uploaded_file': upload})
    assert response.status_code == 200 and response.json() == {'key': 'xml'}, response.content[:500]
    preview = client.get('/api/v1/projects/projects/imports/xml/')
    assert preview.status_code == 200, preview.content[:500]
    preview = preview.json()
    fields = ['title', 'description', 'catalog'] + [f'values.{index}' for index in range(len(preview['values']))]
    before = set(Project.objects.values_list('pk', flat=True))
    response = client.post('/api/v1/projects/projects/imports/xml/', {'token': preview['token'], 'fields': fields})
    assert response.status_code == 200 and 'redirect_url' in response.json(), response.content[:500]
    created = Project.objects.exclude(pk__in=before)
    assert created.count() == 1
    return created.get()


@pytest.fixture(autouse=True)
def fields(settings):
    settings.DATA_UPLOAD_MAX_NUMBER_FIELDS = 10000


def test_a_documentation_made_before_0_8_0_is_refused(client, django_user_model, portal, db):
    portal('old_tsoularis_2001')
    client.force_login(django_user_model.objects.create_user('owner', password='owner'))
    documentation = import_file(client, DATA / 'old_projects' / 'tsoularis_2001.xml')
    # The formula relations of 0.7 (two attributes the questionnaire no longer has) are left out by RDMO
    assert not documentation.values.filter(attribute__uri__endswith='-2').exists()
    assert documentation.values.filter(external_id='not found').count() > 250
    assert not documentation.values.filter(external_id__startswith='user:').exists()
    result = export(documentation)
    assert any(OLD_PROJECT in message for message in result['messages'])
    assert 'payload' not in result


def test_a_documentation_of_0_8_0_keeps_its_ids(client, django_user_model, portal, db):
    portal('export_tsoularis_2001')
    client.force_login(django_user_model.objects.create_user('owner', password='owner'))
    path = DATA / 'projects' / 'tsoularis_2001.xml'
    documentation = import_file(client, path)
    stored = set(documentation.values.exclude(external_id='').values_list('external_id', flat=True))
    assert 'not found' not in stored
    assert all(identifier in path.read_text(encoding='utf-8') for identifier in stored)
    assert export(documentation)['messages'] == []
