'''A tab gets its name from MaRDMO, also one made in the interview (MaRDMO.router, core.tabs).'''
from rdmo.projects.models import Membership, Value

from MaRDMO.core.constants import BASE_URI
from tests.db.conftest import answer, save

API = '/api/v1/projects/projects/{}/values/'


def test_a_tab_made_in_the_interview_is_called_by_prefix_and_number(project, client, django_user_model):
    documentation = project('mardmo-model-catalog')
    user = django_user_model.objects.create_user('owner', password='owner')
    Membership.objects.create(project=documentation, user=user, role='owner')
    client.force_login(user)
    save(documentation, answer('model', 'MM1', set_index=0))
    attribute = Value.objects.get(project=documentation, attribute__uri=f'{BASE_URI}domain/model').attribute_id
    # As RDMO's "Create tab" sends it, with the name typed in its form
    response = client.post(API.format(documentation.pk), {
        'attribute': attribute, 'set_prefix': '', 'set_index': 1, 'collection_index': 0,
        'text': 'my model', 'value_type': 'text'}, content_type='application/json')
    assert response.status_code == 201, response.content
    assert response.json()['text'] == 'MM2'
    # Renamed later ("Update tab"): the name stays
    response = client.put(API.format(documentation.pk) + f"{response.json()['id']}/", {
        'attribute': attribute, 'set_prefix': '', 'set_index': 1, 'collection_index': 0,
        'text': 'renamed', 'value_type': 'text'}, content_type='application/json')
    assert response.json()['text'] == 'MM2'


def test_a_tab_of_a_project_of_another_catalog_keeps_its_name(project):
    from rdmo.questions.models import Catalog  # noqa: PLC0415
    other = project('mardmo-model-catalog')
    other.catalog = Catalog.objects.create(uri_prefix='https://example.org', uri_path='another-catalog')
    other.save()
    save(other, answer('model', 'kept', set_index=0))
    value = Value.objects.get(project=other, attribute__uri=f'{BASE_URI}domain/model')
    value.text = 'still kept'
    value.save()
    value.refresh_from_db()
    assert value.text == 'still kept'
