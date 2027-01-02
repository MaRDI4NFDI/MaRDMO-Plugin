'''Curating portal items: the rules of the plan on made-up exports, and the upload of its edits (#241).

The database tests (tests/db/test_curation_export.py) run the real export of
a portal item; here the payloads, the portal's items and the tabs are made up,
for what the real ones do not show: aliases, relations stored on another item
(#241, PR 4), replaced statements (#241, PR 5), and how the upload sends the edits.
'''
from json import dumps

import pytest
import requests

import MaRDMO.export.upload as upload
from MaRDMO.core.config import get_properties
from MaRDMO.core.constants import BASE_URI
from MaRDMO.export import curation
from MaRDMO.export.upload import Upload
from MaRDMO.project.baseline import Baseline

URL = 'https://portal.example.org'
ENTITY = f'{URL}/w/rest.php/wikibase/v1/entities/items'


ROW = {'field': 'IntraClassElement', 'relation': 'IntraClassRelation', 'set': 0, 'item': 0, 'qualifiers': []}


def relation(subject, prop, value, data_type='wikibase-item', qualifiers=(), tabs=(('model', 0),)):
    '''A RELATION entry from the tabs *tabs* (its origin).'''
    return {'id': '', 'url': f'{ENTITY}/{subject}/statements', 'payload': {'statement': {
        'property': {'id': prop, 'data_type': data_type}, 'value': {'type': 'value', 'content': value},
        'qualifiers': [{'property': {'id': q_prop, 'data_type': 'wikibase-item'},
                        'value': {'type': 'value', 'content': q_value}} for q_prop, q_value in qualifiers]}},
        'origin': [{'tab': list(tab), 'row': ROW} for tab in tabs]}


def alias(subject, text):
    return {'id': '', 'url': f'{ENTITY}/{subject}/aliases/en', 'payload': {'aliases': [text]}}


def claim(statement_id, prop, value, qualifiers=()):
    return {'id': statement_id, 'mainsnak': {'property': prop, 'datavalue': {'value': {
        'entity-type': 'item', 'id': value}}},
        'qualifiers': {q_prop: [{'datavalue': {'value': {'entity-type': 'item', 'id': q_value}}}]
                       for q_prop, q_value in qualifiers}}


@pytest.fixture
def items(monkeypatch):
    '''The items Q10 (the curated tab MM1) and Q20 (model C, tab MM2) on the portal; the tests change them.'''
    entities = {'Q10': {'labels': {'en': {'value': 'model'}}, 'descriptions': {'en': {'value': 'a model'}},
                        'aliases': {'en': [{'value': 'first'}, {'value': 'second'}]}, 'claims': {}},
                'Q20': {'labels': {'en': {'value': 'model C'}}, 'claims': {}}}
    asked = []

    def read(qids, api_url, deadline):
        asked.append(set(qids))
        return {qid: entities[qid] for qid in qids if qid in entities}
    monkeypatch.setattr(curation, '_portal', read)
    monkeypatch.setattr(curation, '_tabs', lambda project: {('model', 0): ('MM1', 'model'),
                                                             ('model', 1): ('MM2', 'model C'),
                                                             ('model', 2): ('MM3', 'model D')})
    entities['asked'] = asked
    return entities


@pytest.fixture
def portal(items):
    '''The curated item Q10 on the portal.'''
    return items['Q10']


def plan(before, now, section='model', loaded=None, answers=None, others=None):
    '''The plan with the tab MM1 of Q10 curated; *others*: more tabs loaded from the portal.'''
    pages = {(section, 0): Baseline(qid='Q10', curate=True)}
    loaded_tabs = {**pages, **(others or {})}
    pages = {place: baseline for place, baseline in loaded_tabs.items() if baseline.curate}
    texts = {section: {0: {'Name': 'model', 'Description': 'a model'}}}
    return curation.plan(None, pages, before, now, loaded or texts, answers or texts, URL, f'{URL}/w/api.php',
                         deadline=1, loaded_tabs=loaded_tabs)


def test_a_removed_alias_is_an_edit_without_its_place(portal):
    found = plan({'ALIAS1': alias('Q10', 'first'), 'ALIAS2': alias('Q10', 'second')},
                 {'ALIAS1': alias('Q10', 'first')})
    [edit] = found.edits.values()
    assert edit['method'] == 'patch' and edit['url'] == f'{ENTITY}/Q10/aliases'
    assert edit['payload'] == {'comment': curation.SUMMARY} and edit['old'] == 'second'
    assert found.items[0]['changes'] == [{'kind': 'alias', 'old': 'second', 'new': ''}]


def with_aliases(*texts):
    return Baseline(qid='Q10', curate=False, answers=[
        [f'{BASE_URI}domain/model/alias', '0', 0, index, text, '', ''] for index, text in enumerate(texts)])


def test_an_alias_removed_on_the_portal_since_loading_is_not_posted_again():
    gone, new = ({**alias('Q10', text), 'exists': 'false'} for text in ('gone', 'new'))
    there = {**alias('Q10', 'there'), 'exists': 'true'}
    payload = {'ALIAS1': gone, 'ALIAS2': new, 'ALIAS3': there}
    pages = {('model', 0): with_aliases(' gone', 'there')}
    assert curation.aliases_removed_since_loading(payload, pages) == [('ALIAS1', 'gone', ('model', 0))]
    assert curation.missing_loaded(payload, pages)
    assert not curation.missing_loaded({'ALIAS2': new, 'ALIAS3': there}, pages)


def test_the_plan_ignores_it_and_says_so(items):
    payload = {'ALIAS1': {**alias('Q10', 'gone'), 'exists': 'false'}}
    found = curation.plan(None, {}, payload, payload, {}, {}, URL, f'{URL}/w/api.php', deadline=1,
                          loaded_tabs={('model', 0): with_aliases('gone')})
    assert found.ignored == ['ALIAS1'] and found.edits == {}
    [hint] = found.hints
    assert '"gone"' in hint.message and '(Q10)' in hint.message


@pytest.mark.parametrize('on_portal, conflicts', [('Q3', 0), ('Q4', 1)])
def test_the_same_change_of_someone_else_is_no_conflict(portal, on_portal, conflicts):
    portal['claims'] = {'P1': [claim('Q10$a', 'P1', on_portal)]}
    found = plan({'RELATION1': relation('Q10', 'P1', 'Q2')}, {'RELATION1': relation('Q10', 'P1', 'Q3')})
    assert len(found.problems) == conflicts and found.edits == {}


@pytest.mark.parametrize('loaded, ignored', [(['Q5', 'Q6'], ['RELATION1']), (['Q5'], [])])
def test_an_assumption_removed_on_the_portal_since_loading_is_not_added_again(items, loaded, ignored):
    '''The portal has the statement without the assumption Q6; one the user added (not loaded) is added.'''
    now = {'RELATION1': {**relation('Q10', 'P1', 'Q2', qualifiers=[('P9', 'Q5'), ('P9', 'Q6')]), 'exists': 'partial'}}
    before = {'RELATION1': relation('Q10', 'P1', 'Q2', qualifiers=[('P9', qid) for qid in loaded])}
    tabs = {('model', 0): with_aliases()}
    assert curation.missing_loaded(now, tabs)
    found = curation.plan(None, {}, before, now, {}, {}, URL, f'{URL}/w/api.php', deadline=1, loaded_tabs=tabs)
    assert found.ignored == ignored and len(found.hints) == len(ignored)
    assert all('assumptions' in hint.message for hint in found.hints)


def test_a_statement_with_a_meaning_qualifier_is_removed_only_with_it(portal):
    portal['claims'] = {'P1': [claim('Q10$a', 'P1', 'Q2', [('P5', 'Q7')]), claim('Q10$b', 'P1', 'Q2', [('P5', 'Q8')])]}
    found = plan({'RELATION1': relation('Q10', 'P1', 'Q2', qualifiers=[('P5', 'Q8')])}, {})
    [edit] = found.edits.values()
    assert edit['url'] == f'{ENTITY}/Q10/statements/Q10$b' and edit['method'] == 'delete'


# Relations stored on another item (#241, PR 4): the curated tab owns them

def test_a_relation_stored_on_another_item_is_deleted_there(items):
    '''"model specializes model C" removed on MM1: deleted as "C specialized by model" on Q20.'''
    items['Q20']['claims'] = {'P1': [claim('Q20$s', 'P1', 'Q10')]}
    found = plan({'RELATION1': relation('Q20', 'P1', 'Q10')}, {})
    assert found.problems == [] and found.hints == []
    [edit] = found.edits.values()
    assert edit['url'] == f'{ENTITY}/Q20/statements/Q20$s' and edit['method'] == 'delete'
    assert edit['owner'] == ['model', 0] and edit['rows'] == []
    assert {'Q10', 'Q20'} <= items['asked'][0]
    [item] = found.items
    assert item['qid'] == 'Q20' and item['label'] == 'Q20'
    assert item['changes'] == [{'kind': 'removed', 'old': 'P1: Q10', 'new': '', 'via': 'MM1'}]


def test_a_locked_tab_that_still_gives_it_loses_its_row(items):
    items['Q20']['claims'] = {'P1': [claim('Q20$s', 'P1', 'Q10')]}
    found = plan({'RELATION1': relation('Q20', 'P1', 'Q10', tabs=(('model', 0), ('model', 1)))},
                 {'RELATION1': relation('Q20', 'P1', 'Q10', tabs=(('model', 1),))},
                 others={('model', 1): Baseline(qid='Q20')})
    assert found.problems == []
    [edit] = found.edits.values()
    assert edit['rows'] == [{'tab': ['model', 1], 'qid': 'Q20', 'row': ROW, 'item': 'mardi:Q10'}]
    [item] = found.items
    assert item['qid'] == 'Q20' and item['tab'] == 'MM2' and item['changes'][0]['via'] == 'MM1'


def test_a_curated_tab_that_still_gives_it_stops_the_export(items):
    items['Q20']['claims'] = {'P1': [claim('Q20$s', 'P1', 'Q10')]}
    found = plan({'RELATION1': relation('Q20', 'P1', 'Q10', tabs=(('model', 0), ('model', 1)))},
                 {'RELATION1': relation('Q20', 'P1', 'Q10', tabs=(('model', 1),))},
                 others={('model', 1): Baseline(qid='Q20', curate=True)})
    assert found.edits == {} and found.items == []
    [problem] = found.problems
    assert 'still given on the tab "MM2"' in problem.message and problem.page.tab == 'MM1'


def test_a_tab_not_loaded_from_the_portal_that_still_gives_it_stops_the_export(items):
    items['Q20']['claims'] = {'P1': [claim('Q20$s', 'P1', 'Q10')]}
    found = plan({'RELATION1': relation('Q20', 'P1', 'Q10', tabs=(('model', 0), ('model', 2)))},
                 {'RELATION1': relation('Q20', 'P1', 'Q10', tabs=(('model', 2),))})
    assert found.edits == {}
    assert 'still given on the tab "MM3"' in found.problems[0].message


def test_a_conflict_on_the_other_item_drops_every_edit_of_the_tab(items):
    items['Q20']['claims'] = {'P1': [{**claim('Q20$s', 'P1', 'Q10'), 'references': [{'snaks': {}}]}]}
    answers = {'model': {0: {'Name': 'renamed', 'Description': 'a model'}}}
    found = plan({'RELATION1': relation('Q20', 'P1', 'Q10')}, {}, answers=answers)
    assert found.edits == {} and found.items == []
    assert 'qualifiers or references' in found.problems[0].message


@pytest.mark.parametrize('data_type, value, on_portal, found', [
    ('quantity', {'amount': '+5', 'unit': '1'}, {'amount': '+5', 'unit': '1'}, True),
    ('quantity', {'amount': '+5', 'unit': 'Q7'}, {'amount': '5', 'unit': 'https://portal.example.org/entity/Q7'}, True),
    ('quantity', {'amount': '+5', 'unit': '1'}, {'amount': '+6', 'unit': '1'}, False),
    ('time', {'time': '+2020-01-01T00:00:00Z', 'precision': 11}, {'time': '+2020-01-01T00:00:00Z', 'precision': 11},
     True),
    ('time', {'time': '+2020-01-01T00:00:00Z', 'precision': 11}, {'time': '+2020-01-01T00:00:00Z', 'precision': 9},
     False),
    ('monolingualtext', {'text': 'a text', 'language': 'en'}, {'text': 'a text', 'language': 'en'}, True),
    ('monolingualtext', 'a text', {'text': 'a text', 'language': 'en'}, True),
    ('monolingualtext', {'text': 'a text', 'language': 'en'}, {'text': 'a text', 'language': 'de'}, False),
], ids=['quantity', 'unit as URL', 'other amount', 'time', 'other precision', 'monolingual', 'text only',
        'other language'])
def test_a_removed_value_of_another_type_is_deleted_if_the_portal_has_it(portal, data_type, value, on_portal, found):
    portal['claims'] = {'P1': [{'id': 'Q10$v', 'mainsnak': {'property': 'P1', 'datavalue': {'value': on_portal}}}]}
    result = plan({'RELATION1': relation('Q10', 'P1', value, data_type)}, {})
    assert [edit['url'] for edit in result.edits.values()] == ([f'{ENTITY}/Q10/statements/Q10$v'] if found else [])


def test_the_portal_not_answering_stops_the_export(monkeypatch):
    import requests  # noqa: PLC0415

    def unreachable(*args, **kwargs):
        raise requests.ConnectionError('down')
    monkeypatch.setattr(curation, 'get_entities', unreachable)
    monkeypatch.setattr(curation, '_tabs', lambda project: {})
    with pytest.raises(curation.PortalUnavailable, match='Could not read the unlocked items'):
        plan({}, {})


# One change instead of a removed and an added statement (#241, PR 5)

def math_claim(statement_id, prop, value, qualifiers=()):
    found = claim(statement_id, prop, 'Q0', qualifiers)
    found['mainsnak'] = {'property': prop, 'datavalue': {'value': value}}
    return found


def test_an_assumption_removed_replaces_the_statement(portal):
    portal['claims'] = {'P1': [claim('Q10$a', 'P1', 'Q2', [('P9', 'Q5')])]}
    found = plan({'RELATION1': relation('Q10', 'P1', 'Q2', qualifiers=[('P9', 'Q5')])},
                 {'RELATION1': relation('Q10', 'P1', 'Q2')})
    [edit] = found.edits.values()
    assert edit['method'] == 'put' and edit['url'] == f'{ENTITY}/Q10/statements/Q10$a'
    assert edit['payload']['statement']['qualifiers'] == []
    assert found.settled == ['RELATION1'] and 'settles' not in edit
    assert [change['kind'] for change in found.items[0]['changes']] == ['changed']


def test_a_new_defining_formula_replaces_the_old_one(portal):
    formula = get_properties()['defining formula']
    portal['claims'] = {formula: [math_claim('Q10$f', formula, 'x = 1')]}
    found = plan({'RELATION1': relation('Q10', formula, 'x = 1', 'math')},
                 {'RELATION7': relation('Q10', formula, 'x = 2', 'math')})
    [edit] = found.edits.values()
    assert edit['method'] == 'put' and edit['url'].endswith('/statements/Q10$f')
    assert edit['payload']['statement']['value']['content'] == 'x = 2'
    assert found.settled == ['RELATION7']
    assert found.items[0]['changes'] == [{'kind': 'changed', 'old': r'defining formula: \(x = 1\)',
                                          'new': r'defining formula: \(x = 2\)'}]


@pytest.mark.parametrize('before', [[('P9', 'Q5')], []], ids=['another quantity', 'no quantity yet'])
def test_a_symbol_that_stands_for_another_quantity_replaces_the_statement(portal, before):
    symbol = get_properties()['in defining formula']
    portal['claims'] = {symbol: [math_claim('Q10$s', symbol, 'x', before)]}
    found = plan({'RELATION1': relation('Q10', symbol, 'x', 'math', qualifiers=before)},
                 {'RELATION1': relation('Q10', symbol, 'x', 'math', qualifiers=[('P9', 'Q6')])})
    [edit] = found.edits.values()
    assert edit['method'] == 'put' and edit['url'].endswith('/statements/Q10$s')
    assert found.settled == ['RELATION1']


def test_two_formulas_of_one_property_are_no_pair(portal):
    '''Only a property of one statement per item pairs other values: two removed, one added stay as they are.'''
    portal['claims'] = {'P1': [claim('Q10$a', 'P1', 'Q2'), claim('Q10$b', 'P1', 'Q3')]}
    found = plan({'RELATION1': relation('Q10', 'P1', 'Q2'), 'RELATION2': relation('Q10', 'P1', 'Q3')},
                 {'RELATION3': relation('Q10', 'P1', 'Q4')})
    assert sorted(edit['method'] for edit in found.edits.values()) == ['delete', 'delete'] and found.settled == []


@pytest.mark.parametrize('first', [[('P9', 'Q5'), ('P8', 'Q6'), ('P7', 'Q7')], [('P9', 'Q5')]],
                         ids=['adds a qualifier', 'has one less'])
def test_a_statement_like_one_the_export_deletes_is_posted(portal, first):
    '''Two new uses of an item for an old one: the old one is deleted, so none of them may count as being in it.'''
    old = [('P9', 'Q5'), ('P8', 'Q6')]
    portal['claims'] = {'P1': [claim('Q10$a', 'P1', 'Q2', old)]}
    now = {'RELATION1': relation('Q10', 'P1', 'Q2', qualifiers=first),
           'RELATION2': {**relation('Q10', 'P1', 'Q2', qualifiers=[('P9', 'Q8')]), 'exists': 'false'}}
    now['RELATION1'].update({'exists': 'partial', 'statement_id': 'Q10$a', 'add_qualifiers': [{}]} if len(first) > 1
                            else {'exists': 'true'})
    found = plan({'RELATION1': relation('Q10', 'P1', 'Q2', qualifiers=old)}, now)
    assert [edit['method'] for edit in found.edits.values()] == ['delete']
    assert [now[key]['exists'] for key in now] == ['false', 'false']
    assert 'statement_id' not in now['RELATION1'] and 'add_qualifiers' not in now['RELATION1']


def test_a_statement_found_in_one_the_export_keeps_stays_there(portal):
    old = [('P9', 'Q5'), ('P8', 'Q6')]
    portal['claims'] = {'P1': [claim('Q10$a', 'P1', 'Q2', old), claim('Q10$b', 'P1', 'Q2', [('P9', 'Q7')])]}
    now = {'RELATION1': {**relation('Q10', 'P1', 'Q2', qualifiers=[('P9', 'Q7')]), 'exists': 'true'},
           'RELATION2': {**relation('Q10', 'P1', 'Q2', qualifiers=[('P9', 'Q8')]), 'exists': 'false'}}
    found = plan({'RELATION1': relation('Q10', 'P1', 'Q2', qualifiers=old)}, now)
    assert [edit['url'][-5:] for edit in found.edits.values()] == ['Q10$a']
    assert now['RELATION1']['exists'] == 'true'


def test_a_change_made_on_the_portal_alike_needs_no_edit(portal):
    portal['claims'] = {'P1': [claim('Q10$a', 'P1', 'Q2', [('P9', 'Q5')])]}
    found = plan({'RELATION1': relation('Q10', 'P1', 'Q2')},
                 {'RELATION1': relation('Q10', 'P1', 'Q2', qualifiers=[('P9', 'Q5')])})
    assert found.edits == {} and found.problems == []


def test_a_replaced_statement_with_more_on_the_portal_is_a_problem(portal):
    portal['claims'] = {'P1': [claim('Q10$a', 'P1', 'Q2', [('P9', 'Q5'), ('P8', 'Q1')])]}
    found = plan({'RELATION1': relation('Q10', 'P1', 'Q2', qualifiers=[('P9', 'Q5')])},
                 {'RELATION1': relation('Q10', 'P1', 'Q2')})
    assert found.edits == {} and 'qualifiers or references' in found.problems[0].message


def test_a_conflict_drops_what_the_edits_settle(portal):
    portal['labels']['en']['value'] = 'their label'
    portal['claims'] = {'P1': [claim('Q10$a', 'P1', 'Q2', [('P9', 'Q5')])]}
    answers = {'model': {0: {'Name': 'mine', 'Description': 'a model'}}}
    found = plan({'RELATION1': relation('Q10', 'P1', 'Q2', qualifiers=[('P9', 'Q5')])},
                 {'RELATION1': relation('Q10', 'P1', 'Q2')}, answers=answers)
    assert found.edits == {} and found.settled == [] and len(found.problems) == 1


def test_a_replaced_statement_on_another_item_is_listed_there(items):
    items['Q20']['claims'] = {'P1': [claim('Q20$s', 'P1', 'Q10', [('P9', 'Q5')])]}
    found = plan({'RELATION1': relation('Q20', 'P1', 'Q10', qualifiers=[('P9', 'Q5')])},
                 {'RELATION1': relation('Q20', 'P1', 'Q10')})
    [edit] = found.edits.values()
    assert edit['method'] == 'put' and edit['url'].endswith('/Q20/statements/Q20$s')
    [on_c] = [item for item in found.items if item['qid'] == 'Q20']
    assert on_c['changes'][0]['kind'] == 'changed' and on_c['changes'][0]['via'] == 'MM1'


def test_a_replaced_statement_changed_on_the_portal_since_loading_is_a_conflict(portal):
    portal['claims'] = {'P1': [claim('Q10$a', 'P1', 'Q2', [('P9', 'Q7')])]}
    found = plan({'RELATION1': relation('Q10', 'P1', 'Q2', qualifiers=[('P9', 'Q5')])},
                 {'RELATION1': relation('Q10', 'P1', 'Q2')})
    assert found.edits == {} and 'changed on the MaRDI Portal' in found.problems[0].message


def test_a_replaced_statement_removed_on_the_portal_already_is_posted(portal):
    found = plan({'RELATION1': relation('Q10', 'P1', 'Q2', qualifiers=[('P9', 'Q5')])},
                 {'RELATION1': relation('Q10', 'P1', 'Q2')})
    assert found.edits == {} and found.settled == [] and found.problems == []
    assert [change['kind'] for change in found.items[0]['changes']] == ['added']


def test_a_marker_is_never_removed(portal):
    '''A software implements an algorithm only while one links to it: its community goes with the link.'''
    from MaRDMO.core.markers import SECTION_MARKERS  # noqa: PLC0415
    community = get_properties()['community']
    qid = SECTION_MARKERS['algorithm']['implementing software'].qids()['community']
    portal['claims'] = {community: [claim('Q10$m', community, qid)]}
    found = plan({'RELATION1': relation('Q10', community, qid)}, {})
    assert found.edits == {} and found.items == [] and found.problems == []


# A quantity that becomes a quantity kind

def kinds(old, new):
    from MaRDMO.core.properties import get_mathmoddb  # noqa: PLC0415
    texts = {'Name': 'model', 'Description': 'a model'}
    return ({'quantity': {0: {**texts, 'QorQK': get_mathmoddb().get(key=old)['url']}}},
            {'quantity': {0: {**texts, 'QorQK': get_mathmoddb().get(key=new)['url']}}})


@pytest.mark.parametrize('old, new', [('Quantity', 'QuantityKind'), ('QuantityKind', 'Quantity')])
def test_a_quantity_that_becomes_a_quantity_kind_gets_its_class_replaced(portal, old, new):
    from MaRDMO.core.markers import SECTION_MARKERS  # noqa: PLC0415
    markers = SECTION_MARKERS['model']
    sections = {'Quantity': 'quantity', 'QuantityKind': 'quantity kind'}
    old_class, new_class = (markers[sections[kind]].qids()['class'] for kind in (old, new))
    instance = get_properties()['instance of']
    portal['claims'] = {instance: [claim('Q10$c', instance, old_class), claim('Q10$d', instance, 'Q99')]}
    loaded, answers = kinds(old, new)
    found = plan({}, {}, section='quantity', loaded=loaded, answers=answers)
    [edit] = found.edits.values()
    assert edit['method'] == 'put' and edit['url'].endswith('/statements/Q10$c')
    assert edit['payload']['statement']['value']['content'] == new_class
    assert found.items[0]['changes'] == [{'kind': 'changed', 'old': f'instance of: {markers[sections[old]].cls} '
                                          f'({old_class})', 'new': f'instance of: {markers[sections[new]].cls} '
                                          f'({new_class})'}]


def test_a_quantity_kind_without_its_class_on_the_portal_gets_the_new_one(portal):
    loaded, answers = kinds('Quantity', 'QuantityKind')
    found = plan({}, {}, section='quantity', loaded=loaded, answers=answers)
    [edit] = found.edits.values()
    assert edit['method'] == 'post' and edit['url'] == f'{ENTITY}/Q10/statements'


def test_a_class_with_more_on_the_portal_is_a_problem(portal):
    from MaRDMO.core.markers import SECTION_MARKERS  # noqa: PLC0415
    instance = get_properties()['instance of']
    portal['claims'] = {instance: [claim('Q10$c', instance, SECTION_MARKERS['model']['quantity'].qids()['class'],
                                         [('P8', 'Q1')])]}
    loaded, answers = kinds('Quantity', 'QuantityKind')
    found = plan({}, {}, section='quantity', loaded=loaded, answers=answers)
    assert found.edits == {} and 'qualifiers or references' in found.problems[0].message


def test_the_same_kind_changes_no_class(portal):
    loaded, answers = kinds('Quantity', 'Quantity')
    assert plan({}, {}, section='quantity', loaded=loaded, answers=answers).edits == {}


def test_a_conflict_drops_every_edit_of_the_item(portal):
    portal['labels']['en']['value'] = 'their label'
    portal['claims'] = {'P1': [claim('Q10$a', 'P1', 'Q2')]}
    answers = {'model': {0: {'Name': 'mine', 'Description': 'a model'}}}
    found = plan({'RELATION1': relation('Q10', 'P1', 'Q2')}, {}, answers=answers)
    assert found.edits == {} and found.items == [] and len(found.problems) == 1


def test_an_empty_label_is_refused(portal):
    answers = {'model': {0: {'Name': '', 'Description': 'a model'}}}
    found = plan({}, {}, answers=answers)
    assert found.edits == {} and 'needs a label' in found.problems[0].message


# The upload of the edits

class Session:
    def __init__(self, status=200):
        self.requests, self.status = [], status

    def request(self, method, url, json=None, headers=None, timeout=None):
        self.requests.append((method, url, json))
        return Response(self.status)


class Response:
    def __init__(self, status):
        self.status_code = status

    def raise_for_status(self):
        if self.status_code >= 400:
            raise AssertionError('raised')


@pytest.fixture
def sender(monkeypatch):
    monkeypatch.setattr(upload.time, 'sleep', lambda seconds: None)
    return lambda status=200: Upload('job', {'Authorization': 'Bearer token'}, Session(status))


def edit(method):
    return {'qid': 'Q10', 'method': method, 'url': f'{ENTITY}/Q10/labels/en',
            'payload': {'label': 'new', 'comment': curation.SUMMARY}, 'kind': 'label', 'old': 'old', 'new': 'new',
            'done': False}


def test_an_edit_is_sent_with_its_method_and_noted_as_done(sender):
    provider = sender()
    jsons = provider.post_data('EDIT0001', {'EDIT0001': edit('put')})
    assert provider.session.requests == [('put', f'{ENTITY}/Q10/labels/en', edit('put')['payload'])]
    assert jsons['EDIT0001']['done']


def test_a_statement_deleted_on_the_portal_already_is_done(sender):
    provider = sender(404)
    jsons = provider.post_data('EDIT0001', {'EDIT0001': edit('delete')})
    assert jsons['EDIT0001']['done']


def test_an_edit_done_is_not_sent_again(sender):
    provider = sender()
    provider.post_data('EDIT0001', {'EDIT0001': {**edit('put'), 'done': True}})
    assert provider.session.requests == []


class AliasSession:
    '''The aliases of an item in the REST API; *moves*: how often someone else changes them before the request.'''
    def __init__(self, aliases, moves=0):
        self.aliases, self.moves, self.patches = aliases, moves, []

    def request(self, method, url, json=None, headers=None, timeout=None):
        if method == 'get':
            assert url == f'{ENTITY}/Q10/aliases/en'
            answer = requests.Response()
            answer.status_code = 200 if self.aliases else 404
            answer._content = dumps(self.aliases).encode()
            return answer
        if self.moves:
            self.moves -= 1
            self.aliases.insert(0, f'of someone else {self.moves}')
        self.patches.append(json['patch'])
        answer = requests.Response()
        [test, remove] = json['patch']
        place = int(test['path'].rsplit('/', 1)[1])
        assert test['op'] == 'test' and remove == {'op': 'remove', 'path': test['path']}
        answer.status_code = 200 if self.aliases[place] == test['value'] else 409
        if answer.status_code == 200:
            del self.aliases[place]
        return answer


@pytest.mark.parametrize('aliases, moves, left', [
    (['other', 'gone'], 0, ['other']),
    (['gone', 'other'], 1, ['of someone else 0', 'other']),
    (['other'], 0, ['other']),
    ([], 0, []),
])
def test_an_alias_is_removed_by_the_place_it_has_now(monkeypatch, aliases, moves, left):
    monkeypatch.setattr(upload.time, 'sleep', lambda seconds: None)
    session = AliasSession(aliases, moves)
    entry = {'qid': 'Q10', 'method': 'patch', 'url': f'{ENTITY}/Q10/aliases', 'kind': 'alias', 'old': 'gone', 'new': '',
             'payload': {'comment': curation.SUMMARY}, 'done': False}
    jsons = Upload('job', {}, session).post_data('EDIT0001', {'EDIT0001': entry})
    assert jsons['EDIT0001']['done'] and session.aliases == left
