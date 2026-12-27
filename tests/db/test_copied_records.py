'''A copied tab gets the records of its original: provenance and baseline (#361).

RDMO copies a tab with the answers of the catalog's questions only, so the
records MaRDMO keeps as answers no question asks (:mod:`MaRDMO.project.records`)
stayed behind: a copy of an imported page escaped the review, a copy of a
portal item lost curating.  At the end of RDMO's copy request MaRDMO gives
the copy the records of its original, from the request's body: "Copy tab",
a new tab from another project, and a tab taken over into an existing one.

- provenance: the claims, with the copy's item, not confirmed;
- baseline: the answers on the copy's page, curating off.
'''
import pytest
from rdmo.domain.models import Attribute
from rdmo.projects.models import Membership

from MaRDMO.core.constants import BASE_URI
from MaRDMO.exchange.review import review
from MaRDMO.project import baseline as baselines
from MaRDMO.project.baseline import Baseline, baseline_of
from MaRDMO.project.provenance import confirm, provenance_of
from tests.db.conftest import answer, save
from tests.db.test_provenance_record import written

WHEN = '2026-12-26T12:00:00+00:00'


@pytest.fixture
def owner(django_user_model, client):
    '''Log in a user who owns the given projects: ``owner(project, ...)``.'''
    user = django_user_model.objects.create_user('owner', password='owner')
    client.force_login(user)

    def own(*projects):
        for documentation in projects:
            Membership.objects.create(project=documentation, user=user, role='owner')
    return own


def tab(documentation, section, page):
    return documentation.values.get(snapshot=None, attribute__uri=f'{BASE_URI}domain/{section}', set_prefix='',
                                    set_index=page)


def tab_id(documentation, section, page):
    return documentation.values.get(snapshot=None, attribute__uri=f'{BASE_URI}domain/{section}/id', set_prefix='',
                                    set_index=page).external_id


def copy_tab(client, documentation, source, section, page, status=201):
    '''"Copy tab" (or a new tab from another project): RDMO's copy endpoint with a new tab.'''
    response = client.post(f'/api/v1/projects/projects/{documentation.pk}/values/set/', {
        'copy_set_value': source.pk, 'attribute': Attribute.objects.get(uri=f'{BASE_URI}domain/{section}').pk,
        'set_prefix': '', 'set_index': page, 'collection_index': 0, 'text': f'copy {page}', 'value_type': 'text',
    }, content_type='application/json')
    assert response.status_code == status, response.content


def take_over(client, documentation, source, target):
    '''"Import" of a tab: RDMO's copy endpoint with the tab to fill.'''
    response = client.post(f'/api/v1/projects/projects/{documentation.pk}/values/set/', {
        'id': target.pk, 'attribute': target.attribute_id, 'set_prefix': '', 'set_index': target.set_index,
        'text': target.text, 'copy_set_value': source.pk}, content_type='application/json')
    assert response.status_code == 201, response.content


# Provenance

def test_a_copied_tab_of_an_imported_page_needs_a_review(project, owner, client):
    documentation, __ = written(project)
    owner(documentation)
    confirm(documentation, 'model', 0, 'owner', WHEN)
    copy_tab(client, documentation, tab(documentation, 'model', 0), 'model', 1)
    # The copy is a new item (#186) and carries the claims with its own ID
    copy = provenance_of(documentation, 'model', 1)
    assert copy is not None and copy.item == tab_id(documentation, 'model', 1) != tab_id(documentation, 'model', 0)
    assert copy.claims == provenance_of(documentation, 'model', 0).claims
    # Not confirmed: the original's confirmation stays with the original
    assert copy.confirmed is None
    assert {(page['page'], bool(page['confirmed'])) for page in review(documentation)
            if page['section'] == 'model'} == {(0, True), (1, False)}


def test_a_tab_taken_over_from_another_project_brings_its_claims(project, owner, client):
    source, __ = written(project)
    target = project('mardmo-model-catalog')
    owner(source, target)
    save(target, answer('model', 'MM1', set_index=0))
    take_over(client, target, tab(source, 'model', 0), tab(target, 'model', 0))
    copied = provenance_of(target, 'model', 0)
    assert copied is not None and copied.item == tab_id(target, 'model', 0)
    assert [page['section'] for page in review(target)] == ['model']


def test_a_new_tab_from_another_project_brings_its_claims(project, owner, client):
    source, __ = written(project)
    target = project('mardmo-model-catalog')
    owner(source, target)
    copy_tab(client, target, tab(source, 'model', 0), 'model', 0)
    assert provenance_of(target, 'model', 0) is not None


def test_a_tab_taken_over_into_another_item_brings_nothing(project, owner, client):
    source, __ = written(project)
    target = project('mardmo-model-catalog')
    owner(source, target)
    save(target, answer('model', 'MM1', set_index=0),
         answer('model/id', 'not found', external_id='user:mine', set_index=0))
    take_over(client, target, tab(source, 'model', 0), tab(target, 'model', 0))
    # RDMO keeps the tab's own item: the claims are not about it
    assert tab_id(target, 'model', 0) == 'user:mine'
    assert provenance_of(target, 'model', 0) is None and review(target) == []


def test_a_copy_from_a_project_the_user_cannot_see_brings_nothing(project, owner, client):
    source, __ = written(project)
    target = project('mardmo-model-catalog')
    owner(target)
    copy_tab(client, target, tab(source, 'model', 0), 'model', 0, status=404)
    assert review(target) == []


# Baseline

@pytest.fixture
def portal_page(project):
    '''A project with the page of the MaRDI Portal quantity Q42, and its baseline.'''
    documentation = project('mardmo-model-catalog')
    save(documentation, answer('quantity', 'QQK1', set_index=0),
         answer('quantity/id', 'energy', external_id='mardi:Q42', set_index=0),
         answer('quantity/name', 'energy', set_prefix='0'),
         answer('quantity/description', 'a physical quantity', set_prefix='0'))
    baselines.record(documentation.pk, 'quantity', 0, 'Q42')
    entry = baselines.STORE.entry(documentation.pk, 'quantity', 0)
    curated = Baseline.loads(entry.text)
    curated.curate = True
    entry.text = curated.dumps()
    entry.save()
    return documentation


def test_a_copied_tab_of_a_portal_item_keeps_its_baseline_without_curating(portal_page, owner, client):
    owner(portal_page)
    copy_tab(client, portal_page, tab(portal_page, 'quantity', 0), 'quantity', 1)
    assert tab_id(portal_page, 'quantity', 1) == 'mardi:Q42'
    original, copy = baseline_of(portal_page, 'quantity', 0), baseline_of(portal_page, 'quantity', 1)
    assert copy is not None and copy.qid == 'Q42' and original.curate and not copy.curate
    # The answers on the copy's page, as the copy holds them
    assert copy.answers == baselines.record(portal_page.pk, 'quantity', 1, 'Q42').answers
    assert {answer[1] or str(answer[2]) for answer in copy.answers} == {'1'}


def test_a_tab_that_has_records_keeps_them(portal_page, owner, client, project):
    other = project('mardmo-model-catalog')
    owner(portal_page, other)
    save(other, answer('quantity', 'QQK1', set_index=0),
         answer('quantity/id', 'energy', external_id='mardi:Q42', set_index=0),
         answer('quantity/name', 'my energy', set_prefix='0'))
    own = baselines.record(other.pk, 'quantity', 0, 'Q42')
    take_over(client, other, tab(portal_page, 'quantity', 0), tab(other, 'quantity', 0))
    assert baseline_of(other, 'quantity', 0).answers == own.answers


def test_a_copy_of_an_own_item_gets_no_baseline(project, owner, client):
    documentation = project('mardmo-model-catalog')
    owner(documentation)
    save(documentation, answer('quantity', 'QQK1', set_index=0),
         answer('quantity/id', 'not found', external_id='user:aaa', set_index=0),
         answer('quantity/name', 'rate', set_prefix='0'))
    copy_tab(client, documentation, tab(documentation, 'quantity', 0), 'quantity', 1)
    assert baselines.STORE.entry(documentation.pk, 'quantity', 1) is None


# The flag "disabled" (#241): RDMO copies it with the answers

def disabled(documentation, page):
    return {value.attribute.uri.rsplit('/', 1)[1] for value in documentation.values.filter(
        snapshot=None, disabled=True, set_prefix=str(page), attribute__uri__startswith=f'{BASE_URI}domain/quantity/')}


def test_a_copied_tab_of_a_portal_item_is_locked_as_its_baseline_says(portal_page, owner, client):
    owner(portal_page)
    copy_tab(client, portal_page, tab(portal_page, 'quantity', 0), 'quantity', 1)
    # The original is curated (unlocked), the copy is not curated (locked)
    assert disabled(portal_page, 0) == set() and disabled(portal_page, 1) == {'name', 'description'}


def test_a_copy_that_gets_no_baseline_is_not_greyed_out(portal_page, owner, client, monkeypatch):
    '''A copy MaRDMO cannot read (e.g. under ASGI) gets no baseline; the flag RDMO copied goes.'''
    owner(portal_page)
    entry = baselines.STORE.entry(portal_page.pk, 'quantity', 0)
    locked = Baseline.loads(entry.text)
    locked.curate = False
    baselines.STORE.save(portal_page.pk, 'quantity', 0, locked.dumps(), entry)
    assert disabled(portal_page, 0) == {'name', 'description'}
    monkeypatch.setattr('MaRDMO.router._copied_tab', lambda project_id, data: None)
    copy_tab(client, portal_page, tab(portal_page, 'quantity', 0), 'quantity', 1)
    assert baselines.STORE.entry(portal_page.pk, 'quantity', 1) is None
    assert disabled(portal_page, 1) == set() and disabled(portal_page, 0) == {'name', 'description'}
