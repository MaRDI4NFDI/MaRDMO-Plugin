"""Spike: "a tab is an item" -- what RDMO 2.5.2 does on copy, import, switch, clear and delete.

Local only (dev-tests is not committed); MaRDMO is not changed.  Run:

    cd ~/Work/MaRDMO-Plugin
    QUESTIONNAIRE=~/Work/MaRDMO-Questionnaire/catalog \\
        pytest dev-tests/spikes/test_tab_identity.py -p no:cacheprovider -q -s
"""
import pytest
from django.core.signals import request_finished
from django.db.models.signals import post_delete, pre_save
from django.urls import resolve
from rdmo.domain.models import Attribute
from rdmo.projects.models import Membership, Value
from rdmo.projects.signals import value_created, value_updated

from MaRDMO import router
from MaRDMO.constants import BASE_URI
from tests.conftest import questionnaire  # noqa: F401
from tests.db.conftest import answer, django_db_setup, project, save  # noqa: F401

API = '/api/v1/projects/projects/{}/values/'


def uri(path):
    return f'{BASE_URI}domain/{path}'


@pytest.fixture
def doc(project, client, django_user_model):  # noqa: F811
    '''Two quantity tabs (Q1 own, Q2 portal) and a task whose relation points to Q1.'''
    documentation = project('mardmo-model-catalog')
    user = django_user_model.objects.create_user('owner', password='owner')
    Membership.objects.create(project=documentation, user=user, role='owner')
    client.force_login(user)
    save(documentation,
         answer('quantity', 'Q1', set_index=0),
         answer('quantity/id', 'new item', external_id='user:mass', set_index=0),
         answer('quantity/name', 'mass', set_prefix='0'),
         answer('quantity/description', 'physical quantity', set_prefix='0'),
         answer('quantity', 'Q2', set_index=1),
         answer('quantity/id', 'velocity (a quantity)', external_id='mardi:Q5', set_index=1),
         answer('task', 'T1', set_index=0),
         answer('task/id', 'new item', external_id='user:task', set_index=0),
         answer('task/quantity-relatant', 'mass (physical quantity)', external_id='user:mass', set_prefix='0|0'),
         answer('task/quantity-relatant', 'velocity (a quantity)', external_id='mardi:Q5', set_prefix='0|0',
                collection_index=1))
    return documentation


@pytest.fixture
def signals():
    '''Which signals fire, for which attribute, during a request: [(signal, attribute path, external_id)].'''
    seen = []

    def note(name):
        def receiver(sender, instance=None, **kwargs):
            seen.append((name, instance.attribute.uri.rsplit('/domain/', 1)[-1], instance.external_id,
                         instance.set_index))
        return receiver
    receivers = {'pre_save': note('pre_save'), 'value_created': note('value_created'),
                 'value_updated': note('value_updated'), 'post_delete': note('post_delete')}
    pre_save.connect(receivers['pre_save'], sender=Value)
    value_created.connect(receivers['value_created'], sender=Value)
    value_updated.connect(receivers['value_updated'], sender=Value)
    post_delete.connect(receivers['post_delete'], sender=Value)
    yield seen
    pre_save.disconnect(receivers['pre_save'], sender=Value)
    value_created.disconnect(receivers['value_created'], sender=Value)
    value_updated.disconnect(receivers['value_updated'], sender=Value)
    post_delete.disconnect(receivers['post_delete'], sender=Value)


def ids(documentation, section='quantity'):
    return list(documentation.values.filter(snapshot=None, attribute__uri=uri(f'{section}/id'))
                .order_by('set_index').values_list('set_index', 'external_id', 'text'))


def tab_value(documentation, section, index):
    return documentation.values.get(snapshot=None, attribute__uri=uri(section), set_prefix='', set_index=index)


def copy(client, documentation, section, index, new_index, text):
    '''Copy tab *index* of *section* as the interview does (PageHead.handleCopy -> ValueApi.copySet).'''
    return client.post(API.format(documentation.pk) + 'set/', {
        'attribute': Attribute.objects.get(uri=uri(section)).pk, 'set_prefix': '', 'set_index': new_index,
        'set_collection': True, 'text': text, 'value_type': 'text',
        'copy_set_value': tab_value(documentation, section, index).pk}, content_type='application/json')


# --- 1. Copy -----------------------------------------------------------------------------------

def test_1_copy_duplicates_the_id_without_signals(doc, client, signals):
    response = copy(client, doc, 'quantity', 0, 2, 'Q1 copy')
    assert response.status_code == 201
    print('\n1 signals:', signals)
    print('1 ids after copy:', ids(doc))
    returned = [value for value in response.json() if value['attribute'] == Attribute.objects.get(uri=uri('quantity/id')).pk]
    print('1 returned ID answer:', [(value['set_index'], value['external_id'], value['text']) for value in returned])
    assert [external_id for _, external_id, _ in ids(doc)] == ['user:mass', 'mardi:Q5', 'user:mass']
    # Only the new tab's own answer goes through pre_save; no interview signal for anything
    assert [(name, path) for name, path, _, _ in signals] == [('pre_save', 'quantity')]


def test_2_the_copy_request_is_known_at_its_end_and_can_be_fixed(doc, client):
    '''A request_finished receiver knows the path and can give the copy a new ID; the interview got the old one.'''
    seen = {}

    def at_end(sender, **kwargs):
        path = router._request_path.get()
        seen['path'] = path
        seen['view'] = resolve(path).view_name if path else None
        # The copy: the highest tab with an ID another tab has
        duplicates = Value.objects.filter(project=doc, snapshot=None, attribute__uri=uri('quantity/id'),
                                          external_id='user:mass').order_by('set_index')
        if duplicates.count() > 1:
            seen['updated'] = duplicates.filter(pk=duplicates.last().pk).update(external_id='user:copy')
    request_finished.connect(at_end)
    try:
        response = copy(client, doc, 'quantity', 0, 2, 'Q1 copy')
    finally:
        request_finished.disconnect(at_end)
    print('\n2 seen at the end of the request:', seen)
    returned = [value for value in response.json() if value['attribute'] == Attribute.objects.get(uri=uri('quantity/id')).pk]
    print('2 the interview gets:', [(value['set_index'], value['external_id']) for value in returned])
    print('2 database:', ids(doc))
    assert seen['view'] == 'v1-projects:project-value-copy-set' and seen.get('updated') == 1
    # The relation stays with the original
    assert doc.values.get(attribute__uri=uri('task/quantity-relatant'), collection_index=0).external_id == 'user:mass'


def test_3_a_save_on_the_copied_tab_afterwards_keeps_the_new_id(doc, client):
    '''The interview holds the old ID of the copy's ID answer; it sends the ID answer only when it changes.'''
    copy(client, doc, 'quantity', 0, 2, 'Q1 copy')
    copied = doc.values.get(attribute__uri=uri('quantity/id'), set_index=2)
    stale = {'attribute': copied.attribute_id, 'set_prefix': '', 'set_index': 2, 'collection_index': 0,
             'text': copied.text, 'external_id': copied.external_id, 'value_type': 'text'}
    Value.objects.filter(pk=copied.pk).update(external_id='user:copy')
    # The user renames the copy: its name answer is saved, not its ID answer
    name = doc.values.get(attribute__uri=uri('quantity/name'), set_prefix='2')
    response = client.put(API.format(doc.pk) + f'{name.pk}/', {
        'attribute': name.attribute_id, 'set_prefix': '2', 'set_index': 0, 'collection_index': 0,
        'text': 'momentum', 'value_type': 'text'}, content_type='application/json')
    print('\n3 rename status:', response.status_code, ids(doc))
    assert doc.values.get(pk=copied.pk).external_id == 'user:copy'
    # If it ever resent the stale ID answer, the old ID would come back
    response = client.put(API.format(doc.pk) + f'{copied.pk}/', stale, content_type='application/json')
    print('3 resending the stale ID answer:', response.status_code, doc.values.get(pk=copied.pk).external_id)


def test_4_import_into_an_existing_tab(doc, client, project, signals):  # noqa: F811
    '''PageHead.handleImport: copySet(currentSet, copySetValue, currentSetValue) -> copy_set with "id".'''
    other = project('mardmo-model-catalog')
    Membership.objects.create(project=other, user=doc.memberships.first().user, role='owner')
    save(other,
         answer('quantity', 'X', set_index=0),
         answer('quantity/id', 'new item', external_id='user:other-project', set_index=0),
         answer('quantity/name', 'energy', set_prefix='0'))
    save(doc, answer('quantity', 'Q3 empty', set_index=3))
    target = tab_value(doc, 'quantity', 3)
    response = client.post(API.format(doc.pk) + 'set/', {
        'id': target.pk, 'attribute': target.attribute_id, 'set_prefix': '', 'set_index': 3, 'text': 'Q3 empty',
        'copy_set_value': tab_value(other, 'quantity', 0).pk}, content_type='application/json')
    print('\n4 import status:', response.status_code, ids(doc))
    print('4 signals:', [(name, path) for name, path, _, _ in signals])


# --- 2. Switching and clearing -------------------------------------------------------------------

def test_5_switch_and_clear_send_value_updated_with_the_old_id_known_before(doc, client, signals, monkeypatch):
    # No filling from the portal here (MaRDMO's handler for the ID)
    monkeypatch.setitem(router.HANDLER_MAP['mardmo-model-catalog'], uri('quantity/id'), lambda instance: None)
    page = doc.values.get(attribute__uri=uri('quantity/id'), set_index=0)
    old = {}

    def remember(sender, instance=None, **kwargs):
        if instance.pk and instance.attribute.uri == uri('quantity/id'):
            old[instance.external_id] = Value.objects.filter(pk=instance.pk).values_list('external_id', flat=True).first()
    pre_save.connect(remember, sender=Value)
    try:
        for external_id, text in (('wikidata:Q11423', 'mass (property of matter)'), ('', ''), ('mardi:Q7', 'mass (x)')):
            response = client.put(API.format(doc.pk) + f'{page.pk}/', {
                'attribute': page.attribute_id, 'set_prefix': '', 'set_index': 0, 'collection_index': 0,
                'text': text, 'external_id': external_id, 'value_type': 'text'}, content_type='application/json')
            assert response.status_code == 200, response.content
    finally:
        pre_save.disconnect(remember, sender=Value)
    print('\n5 old ID before each save:', old)
    print('5 signals:', [(name, path, external_id) for name, path, external_id, _ in signals if path == 'quantity/id'])
    assert old == {'wikidata:Q11423': 'user:mass', '': 'wikidata:Q11423', 'mardi:Q7': ''}


def test_6_answers_moved_with_update_can_still_be_saved_by_an_open_interview(doc, client):
    relation = doc.values.get(attribute__uri=uri('task/quantity-relatant'), collection_index=0)
    seen_by_interview = client.get(API.format(doc.pk) + f'{relation.pk}/').json()
    Value.objects.filter(pk=relation.pk).update(external_id='wikidata:Q11423', text='mass (property of matter)')
    response = client.put(API.format(doc.pk) + f'{relation.pk}/', {**seen_by_interview, 'text': 'mass (physical quantity)'},
                          content_type='application/json')
    print('\n6 save of the moved answer by an interview that had it before:', response.status_code)
    assert response.status_code == 200


# --- 3. Deleting a tab -------------------------------------------------------------------------

def test_7_delete_tab_order(doc, client, signals):
    target = tab_value(doc, 'quantity', 1)
    response = client.delete(API.format(doc.pk) + f'{target.pk}/set/')
    print('\n7 delete status:', response.status_code)
    print('7 post_delete order:', [(path, external_id, index) for name, path, external_id, index in signals
                                    if name == 'post_delete'])
