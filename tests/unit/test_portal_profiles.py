'''The portal is searched by the MaRDI profiles of a dropdown's classes (#170).

Most software on the portal has only the software profile, no class; the
portal's faceted search finds such items, as the portal's own search does.
Classes without a profile are searched by class; a profile several classes
share (tasks, quantities) leaves out the items of the classes a dropdown
does not search.
'''
import json
from pathlib import Path

import pytest
import requests

import MaRDMO
import MaRDMO.components.dropdowns as dropdowns
import MaRDMO.sources.portal as portal_api
import MaRDMO.sources.wikibase as wikibase
from MaRDMO.core.config import get_items, get_properties
from MaRDMO.core.searches import PROFILES, PROVIDERS, Search

DATA = Path(MaRDMO.__file__).parent / 'data'


def test_every_class_and_profile_is_known_on_the_portal():
    items = json.loads((DATA / 'items.json').read_text(encoding='utf-8'))
    assert not [key for pair in PROFILES.items() for key in pair if key not in items]
    assert 'MaRDI profile type' in json.loads((DATA / 'properties.json').read_text(encoding='utf-8'))


def test_a_shared_profile_leaves_out_the_other_class():
    assert PROVIDERS['AlgorithmicProblem'].profiles == ['MaRDI task profile']
    assert PROVIDERS['AlgorithmicProblem'].excluded_classes == ['computational task']
    assert PROVIDERS['Task'].excluded_classes == ['algorithmic task']
    # Quantities and quantity kinds together leave out nothing; one of them the other
    assert PROVIDERS['QuantityOrQuantityKind'].excluded_classes == []
    assert PROVIDERS['RelatedQuantityKindWithoutCreation'].excluded_classes == ['quantity']


def test_classes_without_a_profile_are_searched_by_class():
    assert Search('hardware', 'computer hardware').profiles == []
    assert Search('hardware', 'computer hardware').classes_without_profile == ['computer hardware']
    both = Search('both', ['software', 'benchmark'])
    assert (both.profiles, both.classes_without_profile) == (['MaRDI software profile'], ['benchmark'])
    assert Search('software', 'software').classes_without_profile == []


class Portal:
    '''Answers the portal's API: a profile search (pages), wbgetentities by ID and by sitelink (*sitelinks*).'''

    def __init__(self, monkeypatch, pages, entities, sitelinks=None, fail_titles=False):
        self.pages, self.entities, self.params = pages, entities, []
        self.sitelinks, self.fail_titles = sitelinks or {}, fail_titles
        monkeypatch.setattr(portal_api, 'request_with_retry', self)    # the profile search, the items of pages
        monkeypatch.setattr(wikibase, 'request_with_retry', self)    # wbgetentities

    def __call__(self, method, url, **kwargs):
        params = kwargs['params']
        self.params.append(params)
        if params.get('titles') and self.fail_titles:
            raise requests.exceptions.ConnectionError('the portal did not answer')
        response = requests.Response()
        response.status_code = 200
        if params.get('generator') == 'search':
            body = {'query': {'pages': self.pages}}
        elif params.get('titles'):
            body = {'entities': {
                self.sitelinks.get(title, f'-{number}'): (
                    {'id': self.sitelinks[title], 'sitelinks': {'mardi': {'site': 'mardi', 'title': title}}}
                    if title in self.sitelinks else {'site': 'mardi', 'title': title, 'missing': ''})
                for number, title in enumerate(params['titles'].split('|'), 1)}}
        else:
            body = {'entities': {qid: self.entities[qid] for qid in params['ids'].split('|')}}
        response._content = json.dumps(body).encode()
        return response


def entity(label, *classes):
    instance_of = get_properties()['instance of']
    return {'labels': {'en': {'value': label}}, 'descriptions': {'en': {'value': f'{label} item'}},
            'claims': {instance_of: [{'mainsnak': {'datavalue': {'value': {'id': qid}}}} for qid in classes]}}


def test_the_profile_search_finds_the_items_of_the_profile_pages_in_their_order(monkeypatch):
    items, properties = get_items(), get_properties()
    portal = Portal(monkeypatch, {
        '7': {'title': 'Lme4qtl', 'index': 2, 'pageprops': {'wikibase_item': 'Q2'}},
        '5': {'title': 'Lme4', 'index': 1, 'pageprops': {'wikibase_item': 'Q1'}},
        '9': {'title': 'A page without item', 'index': 3}}, {'Q1': entity('lme4'), 'Q2': entity('lme4qtl')})
    options = portal_api.query_api_per_profile('lme4', [items['MaRDI software profile'], items['MaRDI algorithm profile']])
    assert options == [{'id': 'mardi:Q1', 'text': 'lme4 (lme4 item) [mardi]'},
                       {'id': 'mardi:Q2', 'text': 'lme4qtl (lme4qtl item) [mardi]'}]
    search, titles, labels = portal.params
    # The page without item property is looked up by its title: no item has it
    assert titles['titles'] == 'A page without item' and titles['sites'] == 'mardi'
    # Several profiles: facets separated by a space (alternatives); the pages are in namespace 0
    profile = properties['MaRDI profile type']
    assert search['gsrsearch'] == (f'lme4* haswbfacet:{profile}={items["MaRDI software profile"]} '
                                   f'haswbfacet:{profile}={items["MaRDI algorithm profile"]}')
    assert (search['gsrnamespace'], search['ppprop']) == (0, 'wikibase_item')
    # Without a class to leave out, the classes are not fetched
    assert labels['props'] == 'labels|descriptions'


def test_a_wikibase_whose_items_carry_the_profile_searches_their_namespace(monkeypatch, settings):
    '''MARDMO_PROVIDER names the namespace; the hits are the items' own pages ("Item:Q…").'''
    settings.MARDMO_PROVIDER = {'mardi': {**settings.MARDMO_PROVIDER['mardi'], 'profile_namespace': 120}}
    items = get_items()
    portal = Portal(monkeypatch, {
        '3': {'ns': 120, 'title': 'Item:Q2', 'index': 2},
        '1': {'ns': 120, 'title': 'Item:Q1', 'index': 1}}, {'Q1': entity('lme4'), 'Q2': entity('lme4qtl')})
    options = portal_api.query_api_per_profile('lme4', [items['MaRDI software profile']])
    assert [option['id'] for option in options] == ['mardi:Q1', 'mardi:Q2']
    search, labels = portal.params                 # no lookup of pages by title
    assert search['gsrnamespace'] == 120 and labels['ids'] == 'Q1|Q2'


def test_a_page_of_the_main_namespace_named_like_an_item_is_no_item(monkeypatch):
    items = get_items()
    Portal(monkeypatch, {'1': {'ns': 0, 'title': 'Note:Q7', 'index': 1}}, {}, fail_titles=True)
    assert portal_api.query_api_per_profile('note', [items['MaRDI software profile']]) == []


def test_a_shared_profile_leaves_out_the_items_of_the_other_class(monkeypatch):
    items = get_items()
    computational, algorithmic = items['computational task'], items['algorithmic task']
    portal = Portal(monkeypatch, {
        '1': {'index': 1, 'pageprops': {'wikibase_item': 'Q1'}},
        '2': {'index': 2, 'pageprops': {'wikibase_item': 'Q2'}},
        '3': {'index': 3, 'pageprops': {'wikibase_item': 'Q3'}}},
        {'Q1': entity('sorting', algorithmic), 'Q2': entity('simulation', computational), 'Q3': entity('no class')})
    options = portal_api.query_api_per_profile('s', [items['MaRDI task profile']], exclude=[computational])
    assert [option['id'] for option in options] == ['mardi:Q1', 'mardi:Q3']
    assert portal.params[1]['props'] == 'labels|descriptions|claims'


def test_a_page_without_its_item_property_is_found_by_its_title(monkeypatch, caplog):
    '''The portal lost the page property of some profile pages; the item's sitelink still names the page.'''
    items = get_items()
    Portal(monkeypatch, {
        '5': {'title': 'Epidemiology', 'index': 1, 'pageprops': {'unexpectedUnconnectedPage': '0'}},
        '7': {'title': 'Epidemiology of plague', 'index': 2, 'pageprops': {'wikibase_item': 'Q2'}}},
        {'Q1': entity('epidemiology'), 'Q2': entity('epidemiology of plague')}, sitelinks={'Epidemiology': 'Q1'})
    options = portal_api.query_api_per_profile('epidemiology', [items['MaRDI research field profile']])
    assert [option['id'] for option in options] == ['mardi:Q1', 'mardi:Q2']           # in the order of the search
    assert 'without their item property, found by their title: Epidemiology (Q1)' in caplog.text


def test_a_failed_lookup_of_pages_keeps_the_other_items(monkeypatch):
    items = get_items()
    Portal(monkeypatch, {
        '5': {'title': 'Epidemiology', 'index': 1},
        '7': {'title': 'Epidemiology of plague', 'index': 2, 'pageprops': {'wikibase_item': 'Q2'}}},
        {'Q2': entity('epidemiology of plague')}, fail_titles=True)
    options = portal_api.query_api_per_profile('epidemiology', [items['MaRDI research field profile']])
    assert [option['id'] for option in options] == ['mardi:Q2']
    with pytest.raises(requests.exceptions.ConnectionError):
        portal_api.query_api_per_profile('epidemiology', [items['MaRDI research field profile']], raise_errors=True)


@pytest.fixture
def searches(monkeypatch):
    calls = []

    def by_class(term, item_class, raise_errors=False):
        calls.append(('class', item_class))
        return [{'id': f'mardi:C{n}', 'text': f'class {n}'} for n in range(30)] + [{'id': 'mardi:Q0', 'text': 'both'}]

    def by_profile(term, profiles, exclude=None, raise_errors=False):
        calls.append(('profile', profiles, exclude))
        return [{'id': 'mardi:Q0', 'text': 'both'}] + [{'id': f'mardi:P{n}', 'text': f'profile {n}'} for n in range(30)]
    monkeypatch.setattr(dropdowns, 'query_api_per_class', by_class)
    monkeypatch.setattr(dropdowns, 'query_api_per_profile', by_profile)
    return calls


def test_classes_with_a_profile_are_searched_by_it_only(searches):
    dropdowns.query_sources('s', None, sources=['mardi'], not_found=False, profiles=['Q9'], exclude=['Q8'])
    assert searches == [('profile', ['Q9'], ['Q8'])]


def test_a_dropdown_of_both_kinds_searches_both_and_takes_them_in_turns(searches):
    # "l" is in the labels of both searches: they match equally well
    options = dropdowns.query_sources('l', 'Q7', sources=['mardi'], not_found=False, profiles=['Q9'])
    ids = [option['id'] for option in options]
    assert sorted(searches) == [('class', 'Q7'), ('profile', ['Q9'], None)]
    # The first 25 have hits of both searches, each once
    assert len(ids) == 25 == len(set(ids))
    assert sum(qid.startswith('mardi:C') for qid in ids) >= 12 and sum(qid.startswith('mardi:P') for qid in ids) >= 11


def test_without_profiles_the_portal_is_searched_by_class_as_before(searches):
    dropdowns.query_sources('s', 'Q7', sources=['mardi'], not_found=False)
    assert searches == [('class', 'Q7')]


def test_the_cache_keeps_searches_with_other_profiles_apart(searches):
    dropdowns.query_sources('s', None, sources=['mardi'], not_found=False, profiles=['Q9'])
    dropdowns.query_sources('s', None, sources=['mardi'], not_found=False, profiles=['Q9'], exclude=['Q8'])
    dropdowns.query_sources('s', None, sources=['mardi'], not_found=False, profiles=['Q9'])
    assert searches == [('profile', ['Q9'], None), ('profile', ['Q9'], ['Q8'])]


def test_the_best_matches_of_all_hits_are_offered_not_the_first_25(monkeypatch):
    '''The portal's order put an exact label behind 25 others; all hits are ranked before 25 are kept.'''
    hits = ([{'id': f'mardi:Q{n}', 'text': f'growth curve {n} (other)'} for n in range(1, 40)]
            + [{'id': 'mardi:Q40', 'text': 'growth (the phenomenon)'}])
    monkeypatch.setattr(dropdowns, 'query_api_per_profile', lambda term, profiles, exclude=None, raise_errors=False: hits)
    options = dropdowns.query_sources('growth', None, sources=['mardi'], not_found=False, profiles=['Q9'])
    ids = [option['id'] for option in options]
    assert len(ids) == 25
    assert ids[0] == 'mardi:Q40'
    # Equally good matches keep the portal's order
    assert ids[1:] == [f'mardi:Q{n}' for n in range(1, 25)]
