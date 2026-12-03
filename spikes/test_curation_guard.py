'''Spike #241, step 1: can MaRDMO refuse changes and deletions of answers cleanly in RDMO 2.5.2?

A ``pre_delete`` receiver (and a ``pre_save`` one) raising DRF's ValidationError
for "protected" answers, against RDMO's value API.  Copy to tests/db and run
each case on its own (transactional tests flush the database, the
questionnaire with it)::

    for k in single relation_row set_with change; do
        pytest tests/db/test_curation_guard.py -s -k $k; done

Results (2026-12-03):
- a single DELETE of a protected answer: 400 with the message, nothing deleted;
- a change refused in pre_save: 400 with the message at the field (as the DOI check);
- a relation row deleted answer by answer (the interview's "Remove block"):
  only the protected answers stay ([204, 400]: half a row if not all are
  protected);
- delete_set of a question set with its own answer (quantity relations):
  filter_set finds no members (it looks only at pages and questions), RDMO
  deletes the set answer alone; the interview never does this (Remove block
  deletes answer by answer, only pages use delete_set).
In autocommit (production, no ATOMIC_REQUESTS) the refused deletion is rolled
back cleanly; in a test transaction it breaks the transaction.
'''
import pytest
from django.db.models.signals import pre_delete
from rdmo.domain.models import Attribute
from rdmo.projects.models import Membership, Value
from rest_framework.exceptions import ValidationError

from MaRDMO.core.constants import BASE_URI
from tests.db.test_export import imported

PROTECTED = 'protected'
# As in production: autocommit, each request's deletion its own transaction
pytestmark = pytest.mark.django_db(transaction=True)


def guard(sender, instance=None, **kwargs):
    if instance.text.startswith(PROTECTED) or (instance.attribute and instance.attribute.uri.endswith('/quantity/quantity-to-quantity')
                                               and Value.objects.all().filter_set(instance).filter(text__startswith=PROTECTED).exists()):
        raise ValidationError({'text': ['This answer comes from the MaRDI Portal; switch on curating to change it.']})


@pytest.fixture
def client_project(project, client, django_user_model, portal, django_db_setup, django_db_blocker):
    user = django_user_model.objects.create_user('owner', password='owner')
    client.force_login(user)
    documentation = imported(project, 'synthetic_model')
    Membership.objects.create(project=documentation, user=user, role='owner')
    pre_delete.connect(guard, sender=Value, dispatch_uid='spike')
    yield documentation, client
    pre_delete.disconnect(sender=Value, dispatch_uid='spike')


def url(documentation, value=None, suffix=''):
    base = f'/api/v1/projects/projects/{documentation.pk}/values/'
    return base + (f'{value.pk}/' if value else '') + suffix


def test_a_single_delete_is_refused_and_nothing_is_deleted(client_project):
    documentation, client = client_project
    value = documentation.values.filter(attribute__uri__endswith='/model/alias').first()
    Value.objects.filter(pk=value.pk).update(text=PROTECTED + ' alias')
    response = client.delete(url(documentation, value))
    print('SINGLE', response.status_code, response.content[:300])
    assert Value.objects.filter(pk=value.pk).exists()


def test_a_relation_row_deleted_value_by_value_is_half_deleted_if_only_one_is_protected(client_project):
    documentation, client = client_project
    relation = documentation.values.get(attribute__uri__endswith='/model/model-relation', set_prefix='0', set_index=0)
    relatant = documentation.values.get(attribute__uri__endswith='/model/model-relatant', set_prefix='0', set_index=0)
    Value.objects.filter(pk=relatant.pk).update(text=PROTECTED + ' relatant')
    codes = [client.delete(url(documentation, v)).status_code for v in (relation, relatant)]
    print('ROW', codes, Value.objects.filter(pk=relation.pk).exists(), Value.objects.filter(pk=relatant.pk).exists())


def test_a_set_with_its_own_answer_is_refused_at_its_first_delete(client_project):
    documentation, client = client_project
    member = documentation.values.get(attribute__uri__endswith='/quantity/quantity-to-quantity/relatant', set_prefix='0',
                                      set_index=0)
    set_value = Value.objects.create(project=documentation, attribute=Attribute.objects.get(
        uri=f'{BASE_URI}domain/quantity/quantity-to-quantity'), set_prefix='0', set_index=0, text='')
    print('MEMBERS', [v.attribute.uri.split('/domain/')[1] for v in Value.objects.all().filter_set(set_value)])
    Value.objects.filter(pk=member.pk).update(text=PROTECTED + ' member')
    response = client.delete(url(documentation, set_value, 'set/'))
    print('SET', response.status_code, response.content[:200], 'set answer kept:', Value.objects.filter(pk=set_value.pk).exists(),
          'member kept:', Value.objects.filter(pk=member.pk).exists())


def test_a_change_refused_in_pre_save_comes_back_at_the_field(client_project, monkeypatch):
    documentation, client = client_project
    value = documentation.values.filter(attribute__uri__endswith='/model/long-description').first()
    from django.db.models.signals import pre_save

    def refuse(sender, instance=None, **kwargs):
        if instance.pk == value.pk:
            raise ValidationError({'text': ['This answer comes from the MaRDI Portal; switch on curating to change it.']})
    pre_save.connect(refuse, sender=Value, dispatch_uid='spike-save')
    try:
        response = client.put(url(documentation, value), {
            'attribute': value.attribute.pk, 'set_prefix': value.set_prefix, 'set_index': value.set_index,
            'collection_index': value.collection_index, 'text': 'changed', 'value_type': 'text'},
            content_type='application/json')
    finally:
        pre_save.disconnect(sender=Value, dispatch_uid='spike-save')
    print('CHANGE', response.status_code, response.content[:300], Value.objects.get(pk=value.pk).text[:40])
