'''Curating portal items: the rules of the plan on made-up exports, and the upload of its edits (#241).

The database tests (tests/db/test_curation_export.py) run the real export of
a portal item; here the payloads, the portal's item and the tabs are made up,
for what the real ones do not show: aliases, statements of items whose tab is
not curated, formulas, and how the upload sends the edits.
'''
import pytest

import MaRDMO.export.upload as upload
from MaRDMO.core.config import get_properties
from MaRDMO.export import curation
from MaRDMO.export.upload import Upload
from MaRDMO.project.baseline import Baseline

URL = 'https://portal.example.org'
ENTITY = f'{URL}/w/rest.php/wikibase/v1/entities/items'


def relation(subject, prop, value, data_type='wikibase-item', qualifiers=()):
    return {'id': '', 'url': f'{ENTITY}/{subject}/statements', 'payload': {'statement': {
        'property': {'id': prop, 'data_type': data_type}, 'value': {'type': 'value', 'content': value},
        'qualifiers': [{'property': {'id': q_prop, 'data_type': 'wikibase-item'},
                        'value': {'type': 'value', 'content': q_value}} for q_prop, q_value in qualifiers]}}}


def alias(subject, text):
    return {'id': '', 'url': f'{ENTITY}/{subject}/aliases/en', 'payload': {'aliases': [text]}}


def claim(statement_id, prop, value, qualifiers=()):
    return {'id': statement_id, 'mainsnak': {'property': prop, 'datavalue': {'value': {
        'entity-type': 'item', 'id': value}}},
        'qualifiers': {q_prop: [{'datavalue': {'value': {'entity-type': 'item', 'id': q_value}}}]
                       for q_prop, q_value in qualifiers}}


@pytest.fixture
def portal(monkeypatch):
    '''The item Q10 on the portal (*entity* is changed by the test) and the tab of its page.'''
    entity = {'labels': {'en': {'value': 'model'}}, 'descriptions': {'en': {'value': 'a model'}},
              'aliases': {'en': [{'value': 'first'}, {'value': 'second'}]}, 'claims': {}}
    monkeypatch.setattr(curation, '_portal', lambda qids, api_url, deadline: {'Q10': entity})
    monkeypatch.setattr(curation, '_tabs', lambda project: {('model', 0): ('MM1', 'model')})
    return entity


def plan(before, now, section='model', loaded=None, answers=None):
    pages = {(section, 0): Baseline(qid='Q10', curate=True)}
    texts = {section: {0: {'Name': 'model', 'Description': 'a model'}}}
    return curation.plan(None, pages, before, now, loaded or texts, answers or texts, URL, f'{URL}/w/api.php',
                         deadline=1)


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


def test_a_statement_removed_from_an_item_not_curated_stays_with_a_hint(portal):
    found = plan({'RELATION1': relation('Q20', 'P1', 'Q10')}, {})
    assert found.edits == {} and found.problems == []
    [hint] = found.hints
    assert hint.hint and 'Q20' in hint.message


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
