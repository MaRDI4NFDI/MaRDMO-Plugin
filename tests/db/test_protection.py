'''The protection of what MaRDMO loaded from the MaRDI Portal (#241, step 3): the server side.

A portal item selected (the recording of the SI model, tests/db/test_hydration.py)
has a baseline; through the interview's value API its loaded answers cannot be
changed or deleted while curating is off, new answers can be added, the page's
item can be changed, and the page deleted.  The switch (the view ``curation``)
unlocks them; switching off after changes asks to restore the baseline.

A refused deletion rolls back the deletion's own transaction; in the test,
whose transaction wraps everything, each request runs in a savepoint of its
own (:func:`request`), as it runs in a transaction of its own in production.
'''
import json

import pytest
from django.db import transaction
from django.urls import reverse
from rdmo.domain.models import Attribute
from rdmo.options.models import Option
from rdmo.projects.models import Membership, Value

from MaRDMO.core.constants import BASE_URI
from MaRDMO.export.duplicates import Duplicate, reuse
from MaRDMO.models import PortalItem
from MaRDMO.project.protection import MESSAGE, is_locked
from MaRDMO.project.writes import value_editor
from tests.db.conftest import answer, save, select
from tests.db.test_hydration import CASES


@pytest.fixture
def interview(project, portal, client, django_user_model):
    '''The SI model selected in a project of an owner who is logged in.'''
    portal('si_model')
    catalog, qkey, page, external_id, label, description = CASES['si_model']
    documentation = project(catalog)
    user = django_user_model.objects.create_user('owner', password='owner')
    Membership.objects.create(project=documentation, user=user, role='owner')
    client.force_login(user)
    select(documentation, qkey, page, external_id, f'{label} ({description}) [mardi]')
    return documentation, client


def request(call, *args, **kwargs):
    '''A request in a savepoint of its own (as in production, a request's own transaction).'''
    with transaction.atomic():
        return call(*args, **kwargs)


def values_url(documentation, value=None, suffix=''):
    return f'/api/v1/projects/projects/{documentation.pk}/values/' + (f'{value.pk}/' if value else '') + suffix


def put(client, documentation, value, **changes):
    data = {'attribute': value.attribute.pk, 'set_prefix': value.set_prefix, 'set_index': value.set_index,
            'collection_index': value.collection_index, 'text': value.text, 'external_id': value.external_id or '',
            'option': value.option.pk if value.option else None, 'value_type': 'text', **changes}
    return request(client.put, values_url(documentation, value), json.dumps(data), content_type='application/json')


def model_answer(documentation, field, **place):
    return documentation.values.get(attribute__uri=f'{BASE_URI}domain/model/{field}',
                                    **{'set_prefix': '0', 'set_index': 0, 'collection_index': 0, **place})


def switch(client, documentation, curate, **more):
    return request(client.post, reverse('curation', args=[documentation.pk]),
                   json.dumps({'section': 'model', 'page': 0, 'curate': curate, **more}),
                   content_type='application/json')


# --- Protected while curating is off

def test_a_loaded_answer_cannot_be_changed(interview):
    documentation, client = interview
    description = model_answer(documentation, 'description')
    response = put(client, documentation, description, text='changed by the user')
    assert response.status_code == 400 and str(MESSAGE) in response.json()['text']
    assert model_answer(documentation, 'description').text == description.text


def test_saving_a_loaded_answer_unchanged_passes(interview):
    documentation, client = interview
    description = model_answer(documentation, 'description')
    assert put(client, documentation, description).status_code == 200


def test_the_type_of_a_loaded_relation_cannot_be_changed(interview):
    documentation, client = interview
    relation = model_answer(documentation, 'model-relation')
    other = Option.objects.get(uri=relation.option.uri.replace('discretized-by', 'linearized-by'))
    response = put(client, documentation, relation, option=other.pk)
    assert response.status_code == 400
    assert model_answer(documentation, 'model-relation').option == relation.option


def test_a_loaded_answer_cannot_be_deleted(interview):
    documentation, client = interview
    relatant = model_answer(documentation, 'model-relatant')
    response = request(client.delete, values_url(documentation, relatant))
    assert response.status_code == 400 and str(MESSAGE) in response.json()['text']
    assert Value.objects.filter(pk=relatant.pk).exists()


def test_a_new_answer_on_a_protected_page_is_free(interview):
    documentation, client = interview
    response = request(client.post, values_url(documentation), json.dumps({
        'attribute': Attribute.objects.get(uri=f'{BASE_URI}domain/model/alias').pk, 'set_prefix': '0',
        'set_index': 0, 'collection_index': 0, 'text': 'an alias of the user', 'value_type': 'text'}),
        content_type='application/json')
    assert response.status_code == 201
    added = Value.objects.get(pk=response.json()['id'])
    assert not is_locked(added)
    assert request(client.delete, values_url(documentation, added)).status_code == 204


def test_the_page_can_become_a_new_item_and_is_free_then(interview):
    documentation, client = interview
    identifier = documentation.values.get(attribute__uri=f'{BASE_URI}domain/model/id', set_prefix='', set_index=0)
    # A portal item as the template of a new one: its page gets a new item
    assert put(client, documentation, identifier, external_id='not found', text='new item').status_code == 200
    assert put(client, documentation, model_answer(documentation, 'description'),
               text='the description of the new item').status_code == 200


def test_mardmos_own_writes_and_other_deletions_pass(interview):
    documentation, _ = interview
    value_editor(project=documentation, uri=f'{BASE_URI}domain/model/description',
                 info={'text': 'written by MaRDMO', 'set_prefix': '0', 'set_index': 0})
    assert model_answer(documentation, 'description').text == 'written by MaRDMO'
    # Not through the interview (a management command, an import): not refused
    model_answer(documentation, 'model-relatant').delete()


def test_deleting_the_page_of_an_item_keeps_the_relations_to_it_on_loaded_pages(interview):
    documentation, client = interview
    problem = 'mardi:Q6684648'
    tab = documentation.values.get(attribute__uri=f'{BASE_URI}domain/problem', set_prefix='')
    # The model's relation to the research problem, on the model's (loaded) page
    assert documentation.values.filter(attribute__uri=f'{BASE_URI}domain/model/problem-relatant',
                                       external_id=problem).exists()
    assert request(client.delete, values_url(documentation, tab, 'set/')).status_code == 204
    assert not documentation.values.filter(attribute__uri=f'{BASE_URI}domain/problem/id').exists()
    assert documentation.values.filter(attribute__uri=f'{BASE_URI}domain/model/problem-relatant',
                                       external_id=problem).exists()


# --- The switch

def test_curating_unlocks_and_switching_off_asks_to_restore(interview):
    documentation, client = interview
    description = model_answer(documentation, 'description')
    assert switch(client, documentation, True).json()['curate'] is True
    assert put(client, documentation, description, text='curated by the user').status_code == 200

    response = switch(client, documentation, False)
    assert response.status_code == 409
    assert [f'{BASE_URI}domain/model/description', '0', 0, 0] in response.json()['changes']
    assert PortalItem.objects.get(project=documentation, section='model').curate

    response = switch(client, documentation, False, restore=True)
    assert response.status_code == 200 and response.json()['curate'] is False
    assert model_answer(documentation, 'description').text == description.text


def test_the_pages_and_their_locked_places_for_the_script(interview):
    documentation, client = interview
    pages = client.get(reverse('curation', args=[documentation.pk])).json()['pages']
    model = next(page for page in pages if page['section'] == 'model')
    assert model['qid'] == 'Q6675167' and model['curate'] is False
    assert [f'{BASE_URI}domain/model/description', '0', 0, 0] in model['locked']
    # The page's own tab and ID stay free
    assert not [place for place in model['locked'] if place[0] in (f'{BASE_URI}domain/model',
                                                                   f'{BASE_URI}domain/model/id')]


def test_only_who_may_answer_switches(interview, django_user_model, client):
    documentation, _ = interview
    guest = django_user_model.objects.create_user('guest', password='guest')
    Membership.objects.create(project=documentation, user=guest, role='guest')
    client.force_login(guest)
    assert client.get(reverse('curation', args=[documentation.pk])).status_code == 200
    assert switch(client, documentation, True).status_code == 403
    stranger = django_user_model.objects.create_user('stranger', password='stranger')
    client.force_login(stranger)
    assert client.get(reverse('curation', args=[documentation.pk])).status_code == 403


def test_a_page_without_portal_item_has_no_switch(interview):
    documentation, client = interview
    response = request(client.post, reverse('curation', args=[documentation.pk]),
                       json.dumps({'section': 'task', 'page': 0, 'curate': True}), content_type='application/json')
    assert response.status_code == 404


# --- "Use this item" gives no baseline

def test_use_this_item_gives_no_baseline(project):
    documentation = project('mardmo-model-catalog')
    save(documentation, answer('model', 'MM1'), answer('model/id', 'new item', external_id='user:mine'),
         answer('model/name', 'my model', set_prefix='0'), answer('model/description', 'mine', set_prefix='0'))
    reuse(documentation, Duplicate(item={'ID': 'user:mine'}, source='mardi', qid='Q6675167', rule='label'),
          'susceptible infectious model', 'continuous-time model')
    assert documentation.values.get(attribute__uri=f'{BASE_URI}domain/model/id').external_id == 'mardi:Q6675167'
    assert not PortalItem.objects.filter(project=documentation).exists()
