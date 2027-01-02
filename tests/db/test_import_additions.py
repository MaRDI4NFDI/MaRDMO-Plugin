'''Portal items an imported document describes: the portal's answers are the baseline, the rest additions (#468).

``services.write(…, compare=True)``, as the import does it: the item is loaded
from the portal (recorded) as when it is selected, its tab is locked, and
what the document says beyond the portal stays and is listed.
'''
import copy

import pytest
import requests
from rdmo.questions.models import Catalog

from MaRDMO import services
from MaRDMO.exchange.document import held_claims
from MaRDMO.project.baseline import baseline_of
from MaRDMO.project.protection import added_pages, restore
from tests.db.test_services import MODEL, SI_MODEL
from tests.support.contract import tagged


@pytest.fixture
def document(project, portal):
    '''What the interview fills in for the SI model, with its related items.'''
    portal('si_model')
    return services.item(MODEL, 'mathematical-model', SI_MODEL)


def only_model(document):
    '''The document with the SI model alone, described.'''
    return {**document, 'items': [copy.deepcopy(next(entry for entry in document['items'] if entry['id'] == SI_MODEL))]}


def the_model_of(document):
    return next(entry for entry in document['items'] if entry['id'] == SI_MODEL)


def the_model(project):
    return next(entry for entry in services.read(project)['items'] if entry['id'] == SI_MODEL)


def test_what_the_portal_says_too_is_locked_and_no_addition(project, document):
    written = project(MODEL)
    services.write(written, only_model(document), compare=True)
    assert the_model(written) == the_model_of(document)
    assert baseline_of(written, 'model', 0).answers
    # as when the item is selected: its related items come with it
    assert len(services.read(written)['items']) == len(document['items'])
    assert added_pages(written) == []


def test_what_the_document_says_beyond_the_portal_stays_as_an_addition(project, document):
    described = only_model(document)
    model = described['items'][0]
    model['answers'] = {'name': model['answers']['name'], 'description': 'what the paper says',
                        'aliases': ['an alias of the paper']}
    blocks = model['blocks']
    name, rows = next((name, rows) for name, rows in blocks.items() if rows)
    other = copy.deepcopy(rows[0])
    other['items'] = [{'id': 'user:mine', 'text': 'mine [project]'}]
    model['blocks'] = {name: [rows[0], other]}
    written = project(MODEL)
    services.write(written, described, compare=True)
    now, portal_has = the_model(written), the_model_of(document)
    assert now['answers']['description'] == 'what the paper says'
    assert now['answers']['aliases'] == [*portal_has['answers'].get('aliases', []), 'an alias of the paper']
    assert now['blocks'][name] == [*portal_has['blocks'][name], other]
    assert {key: rows for key, rows in now['blocks'].items() if key != name} == {
        key: rows for key, rows in portal_has['blocks'].items() if key != name}
    page, = added_pages(written)
    assert 'what the paper says' in str(page) and 'an alias of the paper' in str(page) and 'mine' in str(page)
    # The portal's state is what the baseline keeps
    restore(written, 'model', 0)
    assert the_model(written) == portal_has and added_pages(written) == []


def test_without_the_portal_the_answers_stay_as_they_are(project, document, monkeypatch):
    def unreachable(value):
        raise requests.ConnectionError('portal down')
    monkeypatch.setattr(services, 'FILL_WAITS', (0, 0))
    monkeypatch.setitem(services.HANDLER_MAP, MODEL, dict.fromkeys(services.HANDLER_MAP[MODEL], unreachable))
    written, failed = project(MODEL), []
    services.write(written, document, compare=True, failed=failed)
    assert services.read(written) == tagged(document)
    assert {entry['id'] for entry in failed} == {entry['id'] for entry in document['items']
                                                 if entry['id'].startswith('mardi:')}
    assert baseline_of(written, 'model', 0) is None


def test_the_claims_of_the_document_stay(project, document):
    described = only_model(document)
    model = described['items'][0]
    name, rows = next((name, rows) for name, rows in model['blocks'].items() if len(rows) > 1)
    model['answers']['aliases'] = ['an alias of the paper']
    model['blocks'] = {name: [rows[-1]]}
    claim = {'item': SI_MODEL, 'basis': 'inferred', 'reason': 'read'}
    described['provenance'] = {'producer': {'name': 'a tool', 'version': '1'}, 'claims': [
        {**claim, 'key': 'aliases'}, {**claim, 'key': name, 'row': 1}]}
    written = project(MODEL)
    assert services.provenance_hints(described, Catalog.objects.get(uri__endswith=MODEL)) == []
    services.write(written, described, compare=True)
    kept = [(held['key'], held.get('row')) for *_, claims in held_claims(written) for held in claims]
    assert kept == [('aliases', None), (name, len(rows))]


def test_a_described_publication_keeps_a_reference_the_portal_lacks(project, portal):
    portal('publication_dropdown', 'services')
    document = services.publication('doi:10.1007/BF01386390')['document']
    publication, = (entry for entry in document['items'] if entry['section'] == 'publication')
    portal_has = copy.deepcopy(publication)
    other = {'option': 'url', 'text': 'https://example.org/paper'}
    publication['answers']['references'] = [other]
    written = project(MODEL)
    services.write(written, {**document, 'items': [publication]}, compare=True)
    now, = (entry for entry in services.read(written)['items'] if entry['section'] == 'publication')
    assert now['answers'] == {**portal_has['answers'], 'references': [*portal_has['answers']['references'], other]}
    page, = added_pages(written)
    assert page['added'] == 1 and 'https://example.org/paper' in str(page['rows'])
