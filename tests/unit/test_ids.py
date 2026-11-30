'''IDs of the user's own items: one export item per name and description.'''
import pytest

from MaRDMO.export.items import unique_items
from MaRDMO.export.relations import collect_items_without_section
from MaRDMO.core.values import basic_dict, extract_parts
from MaRDMO.core.ids import is_item_id, is_own_item, is_portal_item, publication_identifier, without_tag
from MaRDMO.export.items import item_key


def language(identifier):
    return {'ID': identifier, 'Name': 'Lang', 'Description': 'a language'}


def test_own_items_are_user_ids_and_not_found():
    assert is_own_item('user:1') and is_own_item('not found')
    assert not is_own_item('mardi:Q1') and not is_own_item('wikidata:Q1') and not is_own_item('')
    assert is_item_id('user:1') and is_item_id('mardi:Q1') and not is_item_id('not found')


def test_own_items_with_the_same_name_and_description_are_one_item():
    assert item_key('user:1', 'Lang', 'd') == item_key('user:2', 'Lang', 'd') == item_key('not found', 'Lang', 'd')
    assert item_key('user:1', 'Lang', 'd') != item_key('mardi:Q1', 'Lang', 'd')


def test_the_same_new_language_on_two_software_pages_is_one_item():
    data = {'software': {0: {'programminglanguage': {0: language('user:1')}},
                         1: {'programminglanguage': {0: language('user:2')}}}}
    assert list(collect_items_without_section(data, 'software', 'programminglanguage').values()) == [
        language('user:1')]


def test_own_items_with_the_same_name_are_one_export_item_with_all_their_ids():
    '''All IDs get the portal ID after the export (ids.replace_ids).'''
    data = {'quantity': {0: language('user:1'), 1: {'relation': {0: language('user:1')}}},
            'software': {0: {'programminglanguage': {0: language('user:2')}}}}
    items, _ = unique_items(data)
    assert list(items.values()) == [{**language('user:1'), 'orcid': '', 'zbmath': '', 'issn': '',
                                     'user_ids': ['user:1', 'user:2']}]


def test_portal_items_are_mardi_and_wikidata_ids():
    assert is_portal_item('mardi:Q1') and is_portal_item('wikidata:Q1')
    assert not any(is_portal_item(identifier) for identifier in ('user:1', 'not found', '', None, 'mardi'))


@pytest.mark.parametrize('text, parts', [
    # With the source tag (#226): the description is read from the end
    ('Euler method (numerical method) [mardi]', ('Euler method', 'numerical method', 'mardi')),
    ('Heat equation (No Description Provided!) [wikidata]', ('Heat equation', 'No Description Provided!', 'wikidata')),
    ('Euler method [mardi]', ('Euler method', '', 'mardi')),
    ('Navier–Stokes (incompressible) (PDE) [mardi]', ('Navier–Stokes (incompressible)', 'PDE', 'mardi')),
    ('SIR (model (epidemics)) [wikidata]', ('SIR', 'model (epidemics)', 'wikidata')),
    ('quantity (measured in ampere (A)) [mardi]', ('quantity', 'measured in ampere (A)', 'mardi')),
    ('f(x) [mardi]', ('f(x)', '', 'mardi')),
    # An item of the project: its page's name and description (#101), or the label as typed (#129)
    ('abc (my description) [project]', ('abc', 'my description', 'project')),
    ('reaction rate [project]', ('reaction rate', '', 'project')),
    # () where the label ends with a bracket itself and has no description
    ('Navier-Stokes (incompressible) () [project]', ('Navier-Stokes (incompressible)', '', 'project')),
    # Any brackets in the label: only the description's are counted
    ('reaction rate (rate (fast) [project]', ('reaction rate (rate', 'fast', 'project')),
    ('doi:10.1175/1520-0469(1963)020<0130:DNF>2.0.CO;2 [project]',
     ('doi:10.1175/1520-0469(1963)020<0130:DNF>2.0.CO;2', '', 'project')),
    ('doi:10.1002/(SICI)1097-4636(199907) () [project]', ('doi:10.1002/(SICI)1097-4636(199907)', '', 'project')),
    ('Array [1] (data structure) [mardi]', ('Array [1]', 'data structure', 'mardi')),
    # Without tag (saved before #226)
    ('reaction rate (rate of a reaction)', ('reaction rate', 'rate of a reaction', '')),
    ('reaction rate', ('reaction rate', '', '')),     # label of a new item
    ('f(x)', ('f(x)', '', '')),
    ('(x)', ('(x)', '', '')),
    ('not found', ('not found', '', '')),
    ('', ('', '', '')),
    # A tag of another form, saved before #103
    ('Euler method (algorithm) [user]', ('Euler method', 'algorithm', 'user')),
])
def test_text_parts(text, parts):
    assert extract_parts(text) == parts


@pytest.mark.parametrize('text, rest', [
    ('doi:10.1/x [project]', 'doi:10.1/x'), ('Euler method (numerical method) [mardi]', 'Euler method (numerical method)'),
    ('reaction rate', 'reaction rate'), ('Array [1]', 'Array [1]'), ('x [user]', 'x [user]'), ('', ''),
])
def test_without_tag(text, rest):
    assert without_tag(text) == rest


def test_the_identifier_of_a_new_publication_is_read_without_its_tag():
    assert publication_identifier('doi:10.1000/x [project]') == ('doi', '10.1000/x')
    assert publication_identifier('zbmath:1406.35106 [project]') == ('zbmath', '1406.35106')


@pytest.mark.parametrize('external_id, text, parts', [
    ('mardi:Q1', 'Euler method (numerical method) [mardi]', ('Euler method', 'numerical method')),
    ('user:1', 'abc (my description) [project]', ('abc', 'my description')),
    ('user:1', 'Navier-Stokes (incompressible) () [project]', ('Navier-Stokes (incompressible)', '')),
    ('user:1', 'rate (fast)', ('rate (fast)', '')),      # saved before #226: the label as typed (#129)
    ('mardi:Q1', 'Euler method (numerical method)', ('Euler method', 'numerical method')),
])
def test_the_basic_entry_of_an_item_answer(external_id, text, parts):
    from types import SimpleNamespace  # noqa: PLC0415
    entry = basic_dict(SimpleNamespace(external_id=external_id, text=text))
    assert (entry['Name'], entry['Description']) == parts and entry['ID'] == external_id
