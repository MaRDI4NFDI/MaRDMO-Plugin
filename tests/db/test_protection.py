'''The protection of what MaRDMO loaded from the MaRDI Portal (#241, step 3): the server side.

A portal item selected (the recording of the SI model, tests/db/test_hydration.py)
has a baseline.  Its loaded answers carry RDMO's ``disabled`` (RDMO's
questionnaire greys them out), and through the questionnaire's value API they
cannot be changed or deleted while curating is off, and nothing can be added
(#468, tests/db/test_locked_tabs.py); the page's item can be changed, and the page deleted.  The switch (the views
``mardmo_curate`` and ``mardmo_stop_curating``) unlocks them; switching off
after changes needs the baseline restored.

A refused deletion rolls back the deletion's own transaction; in the test,
whose transaction wraps everything, each request runs in a savepoint of its
own (:func:`request`), as it runs in a transaction of its own in production.
'''
import json

import pytest
from django.core.management import call_command
from django.db import transaction
from django.urls import reverse
from rdmo.domain.models import Attribute
from rdmo.options.models import Option
from rdmo.projects.imports.copy import copy_project
from rdmo.projects.models import Membership, Value
from rdmo.questions.models import Page

from MaRDMO.core.constants import BASE_URI
from MaRDMO.export.duplicates import Duplicate, reuse
from MaRDMO.project.baseline import ATTRIBUTE
from MaRDMO.project.protection import MESSAGE, is_locked
from MaRDMO.project.writes import value_editor
from tests.db.conftest import answer, save
from tests.db.test_baseline import model_page, selected


@pytest.fixture
def interview(project, portal, client, django_user_model):
    '''The SI model selected in a project of an owner who is logged in.'''
    documentation = selected(project, portal, 'si_model')
    user = django_user_model.objects.create_user('owner', password='owner')
    Membership.objects.create(project=documentation, user=user, role='owner')
    client.force_login(user)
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
            'option': value.option.pk if value.option else None, 'value_type': 'text', 'disabled': value.disabled,
            **changes}
    return request(client.put, values_url(documentation, value), json.dumps(data), content_type='application/json')


def model_answer(documentation, field, **place):
    return documentation.values.get(attribute__uri=f'{BASE_URI}domain/model/{field}',
                                    **{'set_prefix': '0', 'set_index': 0, 'collection_index': 0, **place})


def switch(client, documentation, on, section='model', page=0, **form):
    name = 'mardmo_curate' if on else 'mardmo_stop_curating'
    return request(client.post, reverse(name, args=[documentation.pk, section, page]), form)


def curated(documentation):
    return model_page(documentation)[1].curate


# --- Locked while curating is off

def test_the_loaded_answers_are_disabled_the_tab_and_its_id_are_not(interview):
    documentation, _ = interview
    assert model_answer(documentation, 'description').disabled
    assert model_answer(documentation, 'model-relation').disabled
    assert model_answer(documentation, 'formulation-relatant', set_prefix='0|0').disabled
    assert not documentation.values.get(attribute__uri=f'{BASE_URI}domain/model', set_prefix='').disabled
    assert not documentation.values.get(attribute__uri=f'{BASE_URI}domain/model/id', set_prefix='').disabled
    assert not Value.objects.get(project=documentation, attribute__uri=ATTRIBUTE, external_id='baseline:model:0').disabled


def test_a_loaded_answer_cannot_be_changed(interview):
    documentation, client = interview
    description = model_answer(documentation, 'description')
    response = put(client, documentation, description, text='changed by the user')
    assert response.status_code == 400 and str(MESSAGE) in response.json()['text']
    assert model_answer(documentation, 'description').text == description.text


def test_saving_a_loaded_answer_unchanged_passes(interview):
    documentation, client = interview
    assert put(client, documentation, model_answer(documentation, 'description')).status_code == 200
    assert model_answer(documentation, 'description').disabled


def test_the_type_of_a_loaded_relation_cannot_be_changed(interview):
    documentation, client = interview
    relation = model_answer(documentation, 'model-relation')
    other = Option.objects.get(uri=relation.option.uri.replace('discretized-by', 'linearized-by'))
    assert put(client, documentation, relation, option=other.pk).status_code == 400
    assert model_answer(documentation, 'model-relation').option == relation.option


def test_a_loaded_answer_cannot_be_deleted(interview):
    documentation, client = interview
    relatant = model_answer(documentation, 'model-relatant')
    response = request(client.delete, values_url(documentation, relatant))
    assert response.status_code == 400 and str(MESSAGE) in response.json()['text']
    assert Value.objects.filter(pk=relatant.pk).exists()


def test_the_flag_is_mardmos_through_the_api(interview):
    '''RDMO's value API does not guard "disabled"; in a MaRDMO catalog MaRDMO keeps it as it set it.'''
    documentation, client = interview
    description = model_answer(documentation, 'description')
    assert put(client, documentation, description, disabled=False).status_code == 200
    assert model_answer(documentation, 'description').disabled
    switch(client, documentation, True)
    response = request(client.post, values_url(documentation), json.dumps({
        'attribute': Attribute.objects.get(uri=f'{BASE_URI}domain/model/alias').pk, 'set_prefix': '0',
        'set_index': 0, 'collection_index': 0, 'text': 'an alias of the user', 'value_type': 'text',
        'disabled': True}), content_type='application/json')
    assert response.status_code == 201
    added = Value.objects.get(pk=response.json()['id'])
    assert not added.disabled and not is_locked(added)
    assert request(client.delete, values_url(documentation, added)).status_code == 204


def test_a_new_row_on_a_curated_page_is_the_users(interview):
    '''A new row is the user's, also what MaRDMO itself writes into it later (only the baseline's places follow).'''
    documentation, client = interview
    switch(client, documentation, True)
    response = request(client.post, values_url(documentation), json.dumps({
        'attribute': Attribute.objects.get(uri=f'{BASE_URI}domain/model/model-relatant').pk, 'set_prefix': '0',
        'set_index': 1, 'collection_index': 0, 'text': 'another model', 'external_id': 'mardi:Q6675231',
        'value_type': 'text'}), content_type='application/json')
    assert response.status_code == 201
    value_editor(project=documentation, uri=f'{BASE_URI}domain/model/model-relation',
                 info={'option': f'{BASE_URI}options/mathmoddb/discretized-by', 'set_prefix': '0', 'set_index': 1})
    row = documentation.values.filter(set_prefix='0', set_index=1, attribute__uri__startswith=f'{BASE_URI}domain/model/')
    assert row.count() == 2 and not row.filter(disabled=True).exists()
    _, baseline = model_page(documentation)
    assert not [entry for entry in baseline.answers if entry[1:3] == ('0', 1)]


def test_the_page_can_become_a_new_item_and_is_free_then(interview):
    documentation, client = interview
    identifier = documentation.values.get(attribute__uri=f'{BASE_URI}domain/model/id', set_prefix='', set_index=0)
    # A portal item as the template of a new one: its page gets a new item
    assert put(client, documentation, identifier, external_id='not found', text='new item').status_code == 200
    assert not documentation.values.filter(attribute__uri__startswith=f'{BASE_URI}domain/model/',
                                           disabled=True).exists()
    assert put(client, documentation, model_answer(documentation, 'description'),
               text='the description of the new item').status_code == 200


def test_mardmos_own_writes_and_other_deletions_pass(interview):
    documentation, _ = interview
    value_editor(project=documentation, uri=f'{BASE_URI}domain/model/description',
                 info={'text': 'written by MaRDMO', 'set_prefix': '0', 'set_index': 0})
    assert model_answer(documentation, 'description').text == 'written by MaRDMO'
    assert model_answer(documentation, 'description').disabled
    # Not through the questionnaire (a management command, an import): not refused
    model_answer(documentation, 'model-relatant').delete()


def test_deleting_the_tab_of_an_item_keeps_the_relations_to_it_on_loaded_pages(interview):
    documentation, client = interview
    problem = 'mardi:Q6684648'
    tab = documentation.values.get(attribute__uri=f'{BASE_URI}domain/problem', set_prefix='')
    assert request(client.delete, values_url(documentation, tab, 'set/')).status_code == 204
    assert not documentation.values.filter(attribute__uri=f'{BASE_URI}domain/problem/id').exists()
    assert documentation.values.filter(attribute__uri=f'{BASE_URI}domain/model/problem-relatant',
                                       external_id=problem).exists()


# --- The switch

def test_curating_unlocks_and_stopping_needs_the_baseline_restored(interview):
    documentation, client = interview
    description = model_answer(documentation, 'description')
    response = switch(client, documentation, True)
    assert response.status_code == 200 and response.json()['curate'] is True
    assert not documentation.values.filter(attribute__uri__startswith=f'{BASE_URI}domain/model/',
                                           disabled=True).exists()
    assert put(client, documentation, model_answer(documentation, 'description'),
               text='curated by the user').status_code == 200
    assert request(client.delete, values_url(documentation, model_answer(documentation, 'model-relatant'))
                   ).status_code == 204

    response = switch(client, documentation, False)
    assert response.status_code == 409
    assert [f'{BASE_URI}domain/model/description', '0', 0, 0] in response.json()['changes']
    assert [f'{BASE_URI}domain/model/model-relatant', '0', 0, 0] in response.json()['changes']
    assert curated(documentation)

    response = switch(client, documentation, False, restore='1')
    assert response.status_code == 200 and response.json() | {'locked': 0, 'rdmo_page': 0} == {
        'section': 'model', 'page': 0, 'qid': 'Q6675167', 'curate': False, 'locked': 0, 'changes': 0,
        'added': 0, 'name': 'MM1', 'label': 'susceptible infectious model', 'rdmo_page': 0}
    assert model_answer(documentation, 'description').text == description.text
    assert model_answer(documentation, 'model-relatant').external_id == 'mardi:Q6675231'
    assert model_answer(documentation, 'description').disabled and model_answer(documentation, 'model-relatant').disabled


def test_stopping_without_changes_needs_nothing(interview):
    documentation, client = interview
    switch(client, documentation, True)
    assert switch(client, documentation, False).json()['curate'] is False
    assert model_answer(documentation, 'description').disabled


def test_the_pages_of_the_portal_items_for_the_script(interview):
    documentation, client = interview
    pages = client.get(reverse('mardmo_curation', args=[documentation.pk])).json()['pages']
    model = next(page for page in pages if page['section'] == 'model')
    rdmo_page = Page.objects.filter(attribute__uri=f'{BASE_URI}domain/model', sections__catalogs=documentation.catalog).first()
    assert model == {'section': 'model', 'page': 0, 'qid': 'Q6675167', 'curate': False, 'locked': 12, 'changes': 0,
                     'added': 0, 'name': 'MM1', 'label': 'susceptible infectious model', 'rdmo_page': rdmo_page.pk}
    assert {page['section'] for page in pages} >= {'model', 'formulation', 'problem', 'quantity'}


def test_only_who_may_answer_switches(interview, django_user_model, client):
    documentation, _ = interview
    guest = django_user_model.objects.create_user('guest', password='guest')
    Membership.objects.create(project=documentation, user=guest, role='guest')
    client.force_login(guest)
    assert client.get(reverse('mardmo_curation', args=[documentation.pk])).status_code == 200
    assert switch(client, documentation, True).status_code == 404
    assert not curated(documentation)
    stranger = django_user_model.objects.create_user('stranger', password='stranger')
    client.force_login(stranger)
    assert client.get(reverse('mardmo_curation', args=[documentation.pk])).status_code == 404


def test_a_page_without_portal_item_has_no_switch(interview):
    documentation, client = interview
    assert switch(client, documentation, True, section='task').status_code == 404


# --- Copies and "Use this item"

def test_a_copy_of_the_project_is_locked_as_the_original(interview):
    """RDMO copies the flag with the answers, as it copies the baseline: the copy is locked alike."""
    documentation, client = interview
    copy = copy_project(documentation, documentation.site, [])
    assert model_answer(copy, 'description').disabled and is_locked(model_answer(copy, 'description'))
    switch(client, documentation, True)
    copy = copy_project(documentation, documentation.site, [])
    assert not model_answer(copy, 'description').disabled and not is_locked(model_answer(copy, 'description'))


def test_use_this_item_gives_no_baseline(project):
    documentation = project('mardmo-model-catalog')
    save(documentation, answer('model', 'MM1'), answer('model/id', 'new item', external_id='user:mine'),
         answer('model/name', 'my model', set_prefix='0'), answer('model/description', 'mine', set_prefix='0'))
    reuse(documentation, Duplicate(item={'ID': 'user:mine'}, source='mardi', qid='Q6675167', rule='label'),
          'susceptible infectious model', 'continuous-time model')
    assert documentation.values.get(attribute__uri=f'{BASE_URI}domain/model/id').external_id == 'mardi:Q6675167'
    assert not Value.objects.filter(project=documentation, attribute__uri=ATTRIBUTE).exists()
    assert not documentation.values.filter(disabled=True).exists()


def test_the_command_locks_projects_of_earlier_versions(interview):
    '''A project of 0.8.x has its baseline, but no flags: the command sets them.'''
    documentation, _ = interview
    documentation.values.update(disabled=False)
    call_command('mardmo_lock')
    assert model_answer(documentation, 'description').disabled
    assert not documentation.values.get(attribute__uri=f'{BASE_URI}domain/model/id', set_prefix='').disabled
