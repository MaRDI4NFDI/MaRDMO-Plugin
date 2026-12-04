'''The source of an option: a badge in its help (#142), and a tag at the end of its text (#226).

The tag is the ID's; the interview draws the badge of a filled dropdown from
it.  Names and descriptions of pages never have one.
'''
from types import SimpleNamespace

import pytest

import MaRDMO.components.dropdowns as dropdowns
from MaRDMO.components.fill.adders import add_entities
from MaRDMO.core.constants import BASE_URI
from MaRDMO.components.fill.adders import relation_exists
from MaRDMO.components.dropdowns import option_help
from MaRDMO.core.entities import Relatant
from MaRDMO.providers import MaRDMOProvider
from tests.db.conftest import answer, save


def tag(identifier, text):
    '''The help of the option *identifier* with *text* (its layout, see tests/unit/test_option_help.py).'''
    return option_help(identifier, text)


MARDI = [{'id': 'mardi:Q1', 'text': 'alpha (first) [mardi]'}]
WIKIDATA = [{'id': 'Q2', 'display': {'label': {'value': 'alpha'}, 'description': {'value': 'second'}}}]


@pytest.fixture
def portal(monkeypatch):
    '''The MaRDI Portal and Wikidata each find one "alpha"; returns what the searches gave.'''
    found = {'mardi': MARDI, 'wikidata': WIKIDATA}
    monkeypatch.setattr(dropdowns, '_cached_search', lambda source, *args: found[source])
    return found


def test_portal_and_wikidata_options_carry_their_source_in_text_and_help(portal):
    assert dropdowns.query_sources('alpha', 'Q1') == [
        {'id': 'not found', 'text': 'new item'},
        {'id': 'mardi:Q1', 'text': 'alpha (first) [mardi]', 'help': tag('mardi:Q1', 'alpha (first) [mardi]')},
        {'id': 'wikidata:Q2', 'text': 'alpha (second) [wikidata]',
         'help': tag('wikidata:Q2', 'alpha (second) [wikidata]')}]


def test_the_cached_search_results_stay_as_they_are(portal):
    dropdowns.query_sources('alpha', 'Q1')
    assert MARDI == [{'id': 'mardi:Q1', 'text': 'alpha (first) [mardi]'}]


@pytest.fixture
def model(project):
    '''A model project with an own quantity and a Wikidata quantity of the same name and description.'''
    documentation = project('mardmo-model-catalog')
    save(documentation,
         answer('quantity/id', 'new item', external_id='user:a', set_index=0),
         answer('quantity/name', 'alpha', set_prefix='0'),
         answer('quantity/description', 'second', set_prefix='0'),
         answer('quantity/id', 'alpha (second)', external_id='wikidata:Q2', set_index=1))
    return documentation


def options(project, key, search, monkeypatch):
    monkeypatch.setattr(dropdowns, 'query_sources', lambda **kwargs: [])
    return MaRDMOProvider(key, key, 'MaRDMO.providers.MaRDMOProvider').get_options(project, search=search)


def test_the_projects_items_are_offered_with_their_own_id_and_source(model, monkeypatch):
    '''Both items are offered, each with its own ID and tag (also for a text saved without tag).'''
    assert options(model, 'RelatedQuantityWithoutCreation', 'alpha', monkeypatch) == [
        {'id': 'user:a', 'text': 'alpha (second) [project]', 'help': tag('user:a', 'alpha (second) [project]')},
        {'id': 'wikidata:Q2', 'text': 'alpha (second) [wikidata]',
         'help': tag('wikidata:Q2', 'alpha (second) [wikidata]')}]


def test_typing_the_tag_does_not_find_every_item_of_the_project(model, monkeypatch):
    assert options(model, 'RelatedQuantityWithoutCreation', 'proj', monkeypatch) == []


def test_a_new_item_in_a_relation_is_tagged_new(model, monkeypatch):
    assert options(model, 'RelatedQuantityOrQuantityKindWithCreation', 'gamma', monkeypatch) == [
        {'id': 'not found', 'text': 'gamma', 'help': tag('not found', 'gamma')}]


def test_a_page_made_for_a_portal_item_has_the_tag_in_its_id(project):
    '''Its name and description are written from that text without the tag (add_basics, extract_parts).'''
    model = project('mardmo-model-catalog')
    add_entities(model, f'{BASE_URI}domain/quantity', [Relatant.from_triple('mardi:Q1', 'alpha', 'first')],
                 'QQK')
    assert model.values.get(attribute__uri=f'{BASE_URI}domain/quantity/id').text == 'alpha (first) [mardi]'


def test_a_relation_is_the_same_by_its_id_only():
    '''An own item with the label and description of a portal item is another item.'''
    info = {'value_ids': ['user:a'], 'set_prefix_ids': [0]}
    portal_item = SimpleNamespace(id='mardi:Q1', label='alpha', description='first')
    assert not relation_exists(portal_item, 0, info)
    assert relation_exists(SimpleNamespace(id='user:a', label='', description=''), 0, info)
