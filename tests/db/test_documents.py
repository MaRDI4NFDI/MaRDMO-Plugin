'''"MaRDMO document (JSON)" in RDMO's export menu (#360).

A project of a documentation catalog is downloaded as its document of the
exchange format (what ``services.read`` returns, the reference document of
tests/data/exchange for an imported documentation); any other project gets
RDMO's error page.
'''
import json
from pathlib import Path

import pytest
from rdmo.projects.models import Membership

from MaRDMO import services
from tests.db.test_export import imported

EXCHANGE = Path(__file__).resolve().parents[1] / 'data' / 'exchange'


@pytest.fixture
def owner(client, django_user_model):
    '''A logged-in user who owns the projects given to it.'''
    user = django_user_model.objects.create_user('owner', password='owner')
    client.force_login(user)

    def own(project):
        Membership.objects.create(project=project, user=user, role='owner')
        return project
    return own


def test_a_documentation_is_downloaded_as_its_document(project, owner, client):
    documentation = owner(imported(project, 'white_2006'))
    documentation.title = 'White "2006"'
    documentation.save()
    response = client.get(f'/projects/{documentation.pk}/export/mardmo-document/')
    assert response.status_code == 200
    assert response['Content-Type'] == 'application/json; charset=utf-8'
    assert response['Content-Disposition'] == 'attachment; filename="White \\"2006\\".json"'
    document = json.loads(response.content)
    assert document == services.read(documentation)
    assert document == json.loads((EXCHANGE / 'white_2006.json').read_text())


def test_an_empty_documentation_is_an_empty_document(project, owner, client):
    algorithm = owner(project('mardmo-algorithm-catalog'))
    document = json.loads(client.get(f'/projects/{algorithm.pk}/export/mardmo-document/').content)
    assert (document['catalog'], document['items']) == ('mardmo-algorithm-catalog', [])


def test_a_search_has_no_document(project, owner, client):
    search = owner(project('mardmo-search-catalog'))
    response = client.get(f'/projects/{search.pk}/export/mardmo-document/')
    assert response.status_code == 200 and response['Content-Type'].startswith('text/html')
    assert 'can be exported as a MaRDMO document' in response.content.decode()


def test_only_who_may_export_gets_the_document(project, client, django_user_model):
    documentation = project('mardmo-model-catalog')
    author = django_user_model.objects.create_user('author', password='author')
    Membership.objects.create(project=documentation, user=author, role='author')
    client.force_login(author)
    assert client.get(f'/projects/{documentation.pk}/export/mardmo-document/').status_code == 403
