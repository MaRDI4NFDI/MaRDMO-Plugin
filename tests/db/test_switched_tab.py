'''A tab switched from one portal item to another: what the first one loaded goes, what the user gave stays (#468).

The SI model is selected, then the SIR model in the same tab, both as the
questionnaire does it and as the portal has them (recorded).  Before, the SI
model's formulas stayed, locked as if the portal had them for the SIR model,
and the papers about the SI model were said to be about the SIR model.
'''
import pytest
import requests
from rdmo.projects.models import Membership

from MaRDMO import router
from MaRDMO.core.constants import BASE_URI
from MaRDMO.project.baseline import baseline_of
from MaRDMO.project.protection import added_pages, curate
from tests.db.conftest import answer, save, select
from tests.db.test_tab_is_the_item import choose

MODEL = 'mardmo-model-catalog'
SI = ('mardi:Q6675167', 'susceptible infectious model (continuous-time model) [mardi]')
SIR = ('mardi:Q6675169', 'susceptible infectious removed model (continuous-time model) [mardi]')
NOTHING = ('', '')


def pick(client, documentation, item):
    return choose(client, documentation, item, section='model')


@pytest.fixture
def si(project, portal, client, django_user_model):
    '''A project with the SI model selected in its first tab, and its owner logged in.'''
    portal('si_model', 'si_then_sir')
    documentation = project(MODEL)
    user = django_user_model.objects.create_user('owner', password='owner')
    Membership.objects.create(project=documentation, user=user, role='owner')
    client.force_login(user)
    select(documentation, 'model', 'Mathematical Model', *SI)
    return documentation


def says(documentation, section, page=0):
    '''What the page says, without the places: ``{(attribute, option, item, text)}`` but its tab and ID.'''
    found = set()
    for value in documentation.values.filter(snapshot=None, attribute__uri__startswith=f'{BASE_URI}domain/{section}/'
                                             ).select_related('attribute', 'option'):
        at = int(value.set_prefix.split('|')[0]) if value.set_prefix else value.set_index
        if at == page and not value.attribute.uri.endswith(f'{section}/id'):
            found.add((value.attribute.uri.rsplit('/', 1)[1], value.option.uri if value.option else '',
                       value.external_id or '', '' if value.external_id else value.text))
    return found


@pytest.fixture
def sir(si, project):
    '''What the SIR model's page says when it is selected in an empty project.'''
    other = project(MODEL)
    select(other, 'model', 'Mathematical Model', *SIR)
    return says(other, 'model')


def publications(documentation):
    '''``{ID: page}`` of the publications.'''
    return dict(documentation.values.filter(attribute__uri=f'{BASE_URI}domain/publication/id').values_list(
        'external_id', 'set_index'))


@pytest.mark.parametrize('cleared', [False, True])
def test_the_tab_has_what_the_portal_says_of_the_new_item(si, sir, client, cleared):
    papers = {page: says(si, 'publication', page) for page in publications(si).values()}
    if cleared:
        pick(client, si, NOTHING)
        assert baseline_of(si, 'model', 0) is None
        assert not si.values.filter(attribute__uri__startswith=f'{BASE_URI}domain/model/', disabled=True).exists()
    pick(client, si, SIR)
    assert says(si, 'model') == sir
    assert baseline_of(si, 'model', 0).qid == 'Q6675169'
    # The papers about the SI model still are
    assert papers and all(says(si, 'publication', page) == said for page, said in papers.items())
    assert added_pages(si) == []


def test_what_the_user_added_stays_and_is_an_addition(si, sir, client):
    curate(si, 'model', 0, True)
    save(si, answer('model/alias', 'my alias', set_prefix='0', collection_index=7),
         answer('model/formulation-relation', option='mathmoddb/contains', set_prefix='0|0', set_index=8),
         answer('model/formulation-relatant', 'mine [project]', external_id='user:mine', set_prefix='0|0', set_index=8))
    pick(client, si, SIR)
    extra = says(si, 'model') - sir
    assert {(name, item or text) for name, _, item, text in extra} >= {('alias', 'my alias'),
                                                                       ('formulation-relatant', 'user:mine')}
    assert sir <= says(si, 'model') and not any(item.startswith('mardi:') for _, _, item, _ in extra)
    page, = added_pages(si)
    assert (page['section'], page['qid'], page['added']) == ('model', 'Q6675169', 3)


def test_the_user_s_own_links_follow_the_tab(si, client):
    save(si, answer('model', 'MM2', set_index=1),
         answer('model/id', 'new item', set_index=1, external_id='user:mine'),
         answer('model/model-relation', option='mathmoddb/specializes', set_prefix='1'),
         answer('model/model-relatant', SI[1], external_id=SI[0], set_prefix='1'))
    pick(client, si, SIR)
    assert si.values.get(attribute__uri=f'{BASE_URI}domain/model/model-relatant', set_prefix='1').external_id == SIR[0]


def test_selecting_the_same_item_again_loses_nothing(si, client):
    curate(si, 'model', 0, True)
    save(si, answer('model/alias', 'my alias', set_prefix='0', collection_index=7))
    before = says(si, 'model')
    pick(client, si, SI)
    assert says(si, 'model') == before


def test_an_item_that_cannot_be_loaded_leaves_only_the_user_s_answers(si, client, monkeypatch):
    def unreachable(value):
        raise requests.ConnectionError('portal down')
    curate(si, 'model', 0, True)
    save(si, answer('model/alias', 'my alias', set_prefix='0', collection_index=7))
    monkeypatch.setitem(router.HANDLER_MAP, MODEL, {**router.HANDLER_MAP[MODEL],
                                                    f'{BASE_URI}domain/model/id': unreachable})
    with pytest.raises(requests.ConnectionError):
        pick(client, si, SIR)
    assert says(si, 'model') == {('alias', '', '', 'my alias')}
