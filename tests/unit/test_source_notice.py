'''A dropdown tells the user when the MaRDI Portal or Wikidata did not answer (#223).

A source that does not answer finds nothing, so an item it has may be
missing, or offered as new.  The options stay as they are (nothing is
blocked); the first one gets a notice in its help, which RDMO shows in the
open dropdown only.  A failed search is not cached: the next one asks again.
'''
import re

import pytest
import requests
from django.core.cache import cache
from django.utils import translation

import MaRDMO.components.dropdowns as dropdowns
from MaRDMO.core.ids import NEW_ITEM, NOT_FOUND
from MaRDMO.components.dropdowns import publication_options, query_sources, query_sources_with_user_additions, with_notice

PORTAL = 'The MaRDI Portal did not answer in time'
WIKIDATA = 'Wikidata did not answer in time'
BOTH = 'The MaRDI Portal and Wikidata did not answer in time'
WIKIDATA_HIT = {'id': 'Q2', 'display': {'label': {'value': 'alpha'}, 'description': {'value': 'second'}}}


@pytest.fixture(autouse=True)
def empty_cache():
    cache.clear()
    yield
    cache.clear()


@pytest.fixture(autouse=True)
def publications(monkeypatch):
    '''The made-up hits are publications (#224): their classes are not asked for.'''
    monkeypatch.setattr(dropdowns, 'publication_entrytypes', lambda ids, deadline=None: {})


def notice(option):
    '''The notice in the help of *option*, as the open dropdown shows it; ``''`` without.'''
    found = re.search(r'<span class="mardmo-notice"[^>]*>(.*?)</span>', option.get('help') or '')
    return found.group(1) if found else ''


def timeout(*args, **kwargs):
    raise requests.exceptions.ReadTimeout('read timed out')


# --- The notice ---------------------------------------------------------------

@pytest.mark.parametrize('failed, text', [
    (['mardi'], PORTAL), (['mardi-profiles'], PORTAL), (['wikidata'], WIKIDATA),
    (['wikidata', 'mardi-profiles', 'mardi'], BOTH),
])
def test_the_notice_names_the_sources_that_did_not_answer(failed, text):
    options = [{'id': 'mardi:Q1', 'text': 'alpha (first)', 'help': '<b>layout</b>'}, {'id': 'mardi:Q3', 'text': 'b'}]
    noticed = with_notice(options, failed)
    assert notice(noticed[0]).startswith(text) and noticed[0]['help'].startswith('<b>layout</b>')
    assert noticed[1:] == options[1:]


def test_without_a_failure_or_without_options_nothing_changes():
    options = [{'id': 'mardi:Q1', 'text': 'alpha (first)', 'help': 'x'}]
    assert with_notice(options, []) == options and with_notice([], ['mardi']) == []


def test_the_notice_is_in_the_user_s_language():
    with translation.override('de'):
        assert notice(with_notice([{'id': NOT_FOUND, 'text': NEW_ITEM}], ['mardi'])[0]).startswith(
            'Das MaRDI Portal hat nicht rechtzeitig geantwortet')


def test_a_failed_search_is_reported_and_not_cached():
    failed = []
    assert dropdowns._cached_search('mardi', 'alpha', None, timeout, failed) == [] and failed == ['mardi']
    found = [{'id': 'mardi:Q1', 'text': 'alpha (first)'}]
    assert dropdowns._cached_search('mardi', 'alpha', None, lambda _: found, failed) == found


# --- The publication dropdown -----------------------------------------------

def test_a_publication_is_offered_as_new_with_the_notice_when_the_portal_does_not_answer(monkeypatch):
    def search(source, statement):
        if source == 'mardi':
            timeout()
        return []
    monkeypatch.setattr(dropdowns, '_items_with_statement', search)
    options = publication_options('doi:10.1000/x')
    assert [option['id'] for option in options] == ['new:doi:10.1000/x'] and notice(options[0]).startswith(PORTAL)

    # The next search asks again: the portal answers, the notice is gone
    monkeypatch.setattr(dropdowns, '_items_with_statement',
                        lambda source, statement: [{'id': 'mardi:Q1', 'text': 'x (scientific article)'}]
                        if source == 'mardi' else [])
    options = publication_options('doi:10.1000/x')
    assert [option['id'] for option in options] == ['mardi:Q1'] and notice(options[0]) == ''


def test_the_wikidata_publication_gets_the_notice_too(monkeypatch):
    monkeypatch.setattr(dropdowns, '_items_with_statement', lambda source, statement: timeout() if source == 'mardi'
                        else [{'id': 'wikidata:Q2', 'text': 'x (scholarly article)'}])
    options = publication_options('doi:10.1000/x')
    assert [option['id'] for option in options] == ['wikidata:Q2'] and notice(options[0]).startswith(PORTAL)


def test_no_zbmath_request_for_the_de_number_when_the_portal_does_not_answer(monkeypatch):
    monkeypatch.setattr(dropdowns, '_items_with_statement',
                        lambda source, statement: timeout() if source == 'mardi' else [])
    monkeypatch.setattr(dropdowns, 'zbmath_de_number', lambda zbl: pytest.fail('asked zbMATH'))
    assert notice(publication_options('zbmath:1406.35106')[0]).startswith(PORTAL)


# --- The other dropdowns ----------------------------------------------------

@pytest.fixture
def sources(monkeypatch):
    '''The portal and Wikidata of a dropdown search: each answers with a hit, or times out.'''
    def setup(portal=True, wikidata=True):
        monkeypatch.setattr(dropdowns, 'query_api_per_class', lambda *args, **kwargs:
                            [{'id': 'mardi:Q1', 'text': 'alpha (first)'}] if portal else timeout())
        monkeypatch.setattr(dropdowns, 'query_api', lambda *args, **kwargs:
                            [WIKIDATA_HIT] if wikidata else timeout())
    return setup


@pytest.mark.parametrize('portal, wikidata, text', [(False, True, PORTAL), (True, False, WIKIDATA),
                                                    (False, False, BOTH), (True, True, '')])
def test_new_item_comes_with_the_notice(sources, portal, wikidata, text):
    sources(portal=portal, wikidata=wikidata)
    options = query_sources('alpha', item_class='Q42')
    assert options[0]['id'] == NOT_FOUND and notice(options[0]).startswith(text)
    assert all(notice(option) == '' for option in options[1:])
    # The other hits are still offered
    assert {option['id'] for option in options[1:]} == ({'mardi:Q1'} if portal else set()) | ({'wikidata:Q2'} if wikidata else set())


def test_a_dropdown_without_new_item_puts_the_notice_on_its_first_hit(sources):
    sources(portal=True, wikidata=False)
    options = query_sources('alpha', item_class='Q42', not_found=False)
    assert [option['id'] for option in options] == ['mardi:Q1'] and notice(options[0]).startswith(WIKIDATA)


def test_the_typed_new_item_comes_with_the_notice(sources):
    sources(portal=False)
    setup = {'sources': None, 'item_class': 'Q42', 'query_attributes': None, 'creation': True}
    options = query_sources_with_user_additions('alpha', None, setup)
    assert options[0] == {**options[0], 'id': NOT_FOUND, 'text': 'alpha'} and notice(options[0]).startswith(PORTAL)
    assert notice(options[1]) == ''
