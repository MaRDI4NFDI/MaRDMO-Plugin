'''Curating portal items: the rules of the plan on made-up exports, and the upload of its edits (#241).

The database tests (tests/db/test_curation_export.py) run the real export of
a portal item; here the payloads, the portal's items and the tabs are made up,
for what the real ones do not show: aliases, relations stored on another item
(#241, PR 4), formulas, and how the upload sends the edits.
'''
import pytest

import MaRDMO.export.upload as upload
from MaRDMO.core.config import get_properties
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


def test_a_removed_alias_is_removed_by_its_place_on_the_portal(portal):
    found = plan({'ALIAS1': alias('Q10', 'first'), 'ALIAS2': alias('Q10', 'second')},
                 {'ALIAS1': alias('Q10', 'first')})
    [edit] = found.edits.values()
    assert edit['method'] == 'patch' and edit['url'] == f'{ENTITY}/Q10/aliases'
    assert edit['payload']['patch'] == [{'op': 'remove', 'path': '/en/1'}]
    assert found.items[0]['changes'] == [{'kind': 'alias', 'old': 'second', 'new': ''}]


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
    with pytest.raises(curation.PortalUnavailable, match='Could not read the curated items'):
        plan({}, {})


def test_formulas_are_not_curated_yet(portal):
    formula = get_properties()['defining formula']
    found = plan({'RELATION1': relation('Q10', formula, 'x = 1', 'math')}, {})
    assert found.edits == {} and 'formulas' in found.problems[0].message


def test_a_formulation_page_is_not_curated_yet(portal):
    loaded = {'formulation': {0: {'Name': 'model', 'Description': 'a model', 'Formula': ['x = 1']}}}
    answers = {'formulation': {0: {'Name': 'model', 'Description': 'a model', 'Formula': ['x = 2']}}}
    found = plan({}, {}, section='formulation', loaded=loaded, answers=answers)
    assert found.edits == {} and found.problems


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
