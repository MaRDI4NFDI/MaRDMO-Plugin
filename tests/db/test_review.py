'''The review of imported answers before an export (#361): which pages need it, confirming them, the endpoints.

A page needs a review while it has stated or inferred claims whose answers
still have their value at the import (:mod:`MaRDMO.exchange.review`).  The
user confirms it (:func:`MaRDMO.project.provenance.confirm`); the record
says who and when, and the confirmation can be taken back.
'''
import json

import pytest
from django.test import Client
from django.urls import reverse
from rdmo.projects.models import Membership, Value
from rdmo.questions.models import Page

from MaRDMO.core.constants import BASE_URI

from MaRDMO.exchange.layout import layout
from MaRDMO.exchange.review import _places, pending, review
from MaRDMO.project import provenance as store
from MaRDMO.project.provenance import Provenance, confirm, provenance_of, unconfirm
from MaRDMO.project.records import page_answers
from tests.db.test_provenance_record import answer, written

WHEN = '2026-12-26T12:00:00+00:00'


def places(pages):
    return [(page['section'], page['page']) for page in pages]


# Which pages need a review

def test_the_pages_with_stated_or_inferred_claims_need_a_review(project):
    documentation, renamed = written(project)
    pages = review(documentation)
    assert places(pages) == [('model', 0), ('formulation', 0)]
    model = pages[0]
    assert model['item'] == renamed['model']
    assert model['producer'] == {'name': 'test', 'version': '1', 'guide': '0.5.0'}
    assert model['date'] == '2026-12-23T18:30:00Z'
    assert model['confirmed'] is None
    # The claims as the user reads them: no item, no "verified" of the producer
    assert [{key: value for key, value in claim.items() if key != 'places'} for claim in model['claims']] == [
        {'key': 'Name', 'basis': 'stated', 'evidence': {'page': 1, 'locator': 'Section 2', 'quote': 'the logistic model'}},
        {'key': 'model-to-formulation', 'row': 1, 'basis': 'inferred', 'reason': 'solved'},
    ]
    assert model['name'] == answer(documentation, 'model', set_prefix='', set_index=0).text
    assert places(pending(documentation)) == places(pages)


def question(documentation, path):
    '''The IDs of the questions of the catalog that ask the attribute *path*.'''
    uri = f'{BASE_URI}domain/{path}'
    return [entry.id for entry in documentation.catalog.questions if entry.attribute and entry.attribute.uri == uri]


def test_each_claim_names_where_rdmos_questionnaire_shows_it(project):
    '''RDMO 3's element question-help-<set>-[<questionset>-]<question>: the question and the set.'''
    documentation, __ = written(project)
    model, formulation = review(documentation)
    name, relation = model['claims']
    assert name['places'] == [{'question': q, 'set': '0-0'} for q in question(documentation, 'model/name')]
    # A block's row: its questions in the row's set
    assert {place['set'] for place in relation['places']} == {'0-0-0'}
    assert {place['question'] for place in relation['places']} == {
        *question(documentation, 'model/formulation-relation'), *question(documentation, 'model/formulation-relatant')}
    element = formulation['claims'][0]
    assert element['row'] == 2 and {place['set'] for place in element['places']} == {'0-0-0-1'}
    # The page of RDMO that shows the section
    page = Page.objects.get(attribute__uri=f'{BASE_URI}domain/model', sections__catalogs=documentation.catalog)
    assert model['rdmo_page'] == page.id


def test_a_claim_on_a_row_beyond_the_last_has_no_place(project):
    section = next(entry for entry in layout(project('mardmo-model-catalog').catalog).values()
                   if entry.uri.endswith('/formulation'))
    assert _places(section, 0, {'key': 'element', 'row': 9}, [], {}) == []
    assert _places(section, 0, {'key': 'no such key'}, [], {}) == []


def test_external_claims_need_none(project):
    documentation, __ = written(project, [{'item': 'model', 'key': 'Name', 'basis': 'external'}])
    assert store.recorded_pages(documentation) == {('model', 0)}
    assert review(documentation) == []


def test_a_project_without_records_needs_none(project):
    assert review(project('mardmo-model-catalog')) == []


def test_changed_answers_need_none(project):
    documentation, __ = written(project)
    name = answer(documentation, 'model/name')
    name.text = 'my own name'
    name.save()
    assert [claim['key'] for claim in review(documentation)[0]['claims']] == ['model-to-formulation']
    relation = answer(documentation, 'model/formulation-relation', set_prefix='0|0', set_index=0)
    relation.delete()
    # Every claim of the page changed: the page is the user's own
    assert places(review(documentation)) == [('formulation', 0)]


def test_a_copied_tab_needs_none(project):
    documentation, __ = written(project)
    # RDMO copies a tab with the answers of the catalog's questions, not the record
    for value in page_answers(documentation, 'model', 0):
        value.pk = None
        if value.set_prefix:
            value.set_prefix = '1' + value.set_prefix[1:]
        else:
            value.set_index = 1
        value.save()
    assert places(review(documentation)) == [('model', 0), ('formulation', 0)]


# Confirming

def test_a_confirmed_page_is_no_longer_pending(project):
    documentation, __ = written(project)
    assert confirm(documentation, 'model', 0, 'someone', WHEN)
    assert provenance_of(documentation, 'model', 0).confirmed == {'user': 'someone', 'date': WHEN}
    assert review(documentation)[0]['confirmed'] == {'user': 'someone', 'date': WHEN}
    assert places(pending(documentation)) == [('formulation', 0)]
    # The claims stay, and the document carries no confirmation
    assert len(review(documentation)[0]['claims']) == 2


def test_a_confirmation_can_be_taken_back(project):
    documentation, __ = written(project)
    confirm(documentation, 'model', 0, 'someone', WHEN)
    assert unconfirm(documentation, 'model', 0)
    assert provenance_of(documentation, 'model', 0).confirmed is None
    assert places(pending(documentation)) == [('model', 0), ('formulation', 0)]


def test_a_page_without_record_cannot_be_confirmed(project):
    documentation, __ = written(project)
    assert not confirm(documentation, 'model', 5, 'someone', WHEN)
    assert not unconfirm(documentation, 'quantity', 0)


def test_a_new_import_needs_a_new_confirmation(project):
    documentation, __ = written(project)
    confirm(documentation, 'model', 0, 'someone', WHEN)
    record = provenance_of(documentation, 'model', 0)
    store.record(documentation.pk, 'model', 0, Provenance(item=record.item, producer=record.producer,
                                                          date=record.date, claims=record.claims))
    assert review(documentation)[0]['confirmed'] is None


def test_the_confirmation_reads_back_as_written():
    provenance = Provenance(item='mardi:Q1', claims=[], confirmed={'user': 'someone', 'date': WHEN})
    assert Provenance.loads(provenance.dumps()) == provenance
    assert 'confirmed' not in Provenance(item='mardi:Q1').dumps()


@pytest.mark.parametrize('confirmed', [{'user': 'someone'}, {'user': '', 'date': WHEN}, 'someone',
                                       {'user': 'someone', 'date': WHEN, 'more': 1}])
def test_a_confirmation_of_another_shape_counts_as_no_record(confirmed):
    text = Provenance(item='mardi:Q1').dumps()[:-1] + f', "confirmed": {json.dumps(confirmed)}}}'
    assert Provenance.loads(text) is None


# The endpoints

@pytest.fixture
def member(django_user_model):
    '''A user with *role* in the project: ``member(documentation, 'author')``.'''
    def create(documentation, role):
        user = django_user_model.objects.create_user(role, password=role)
        Membership.objects.create(project=documentation, user=user, role=role)
        return user
    return create


def urls(documentation, section='model', page=0):
    return (reverse('mardmo_review', args=[documentation.pk]),
            reverse('mardmo_confirm_page', args=[documentation.pk, section, page]),
            reverse('mardmo_unconfirm_page', args=[documentation.pk, section, page]))


def test_the_urls_are_under_maRDMOs_prefix(project):
    documentation = project('mardmo-model-catalog')
    assert urls(documentation) == (f'/services/review/{documentation.pk}/',
                                   f'/services/review/{documentation.pk}/model/0/confirm/',
                                   f'/services/review/{documentation.pk}/model/0/undo/')


def test_an_author_reads_confirms_and_takes_back(project, member, client):
    documentation, __ = written(project)
    client.force_login(member(documentation, 'author'))
    show, confirm_url, undo_url = urls(documentation)
    assert client.post(show).status_code == 405
    state = client.get(show).json()
    assert state['pending'] == 2 and places(state['pages']) == [('model', 0), ('formulation', 0)]

    page = client.post(confirm_url).json()
    assert page['confirmed']['user'] == 'author' and page['confirmed']['date']
    assert client.get(show).json()['pending'] == 1

    assert client.post(undo_url).json()['confirmed'] is None
    assert client.get(show).json()['pending'] == 2


def test_a_guest_reads_but_cannot_confirm(project, member, client):
    documentation, __ = written(project)
    client.force_login(member(documentation, 'guest'))
    show, confirm_url, undo_url = urls(documentation)
    assert client.get(show).json()['pending'] == 2
    assert client.post(confirm_url).status_code == 404
    assert client.post(undo_url).status_code == 404
    assert provenance_of(documentation, 'model', 0).confirmed is None


def test_others_see_nothing(project, django_user_model, client):
    documentation, __ = written(project)
    client.force_login(django_user_model.objects.create_user('stranger', password='stranger'))
    show, confirm_url, __ = urls(documentation)
    assert client.get(show).status_code == 404
    assert client.post(confirm_url).status_code == 404
    assert client.get(reverse('mardmo_review', args=[999999])).status_code == 404


def test_without_login_to_the_login(project, client):
    documentation, __ = written(project)
    response = client.get(urls(documentation)[0])
    assert response.status_code == 302 and 'login' in response['Location']


def test_a_page_without_review_cannot_be_confirmed(project, member, client):
    documentation, __ = written(project)
    client.force_login(member(documentation, 'owner'))
    assert client.post(urls(documentation, 'quantity', 0)[1]).status_code == 404
    name = answer(documentation, 'model/name')
    name.text = 'my own name'
    name.save()
    answer(documentation, 'model/formulation-relation', set_prefix='0|0', set_index=0).delete()
    assert client.post(urls(documentation)[1]).status_code == 404


def test_confirming_only_by_post_and_with_the_csrf_token(project, member):
    documentation, __ = written(project)
    client = Client(enforce_csrf_checks=True)
    client.force_login(member(documentation, 'owner'))
    __, confirm_url, __ = urls(documentation)
    assert client.get(confirm_url).status_code == 405
    assert client.post(confirm_url).status_code == 403
    assert provenance_of(documentation, 'model', 0).confirmed is None


def test_values_untouched(project, member, client):
    documentation, __ = written(project)
    before = list(Value.objects.filter(project=documentation).exclude(attribute__uri=store.ATTRIBUTE)
                  .values_list('pk', 'text', 'updated'))
    client.force_login(member(documentation, 'owner'))
    client.post(urls(documentation)[1])
    after = list(Value.objects.filter(project=documentation).exclude(attribute__uri=store.ATTRIBUTE)
                 .values_list('pk', 'text', 'updated'))
    assert after == before
