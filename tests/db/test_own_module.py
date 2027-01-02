'''A module that is not MaRDMO's (tests/samples) with MaRDMO's shared code: what works, and what it still has to learn.

Each test is one thing a module of somebody else must be able to do.  Those
marked :func:`step` cannot pass yet: the shared code has the table or the
rule for MaRDMO's own catalogs only.  They are strict: once a step towards
the neutral base makes one pass, its mark has to go.

Until a module can be registered by a setting (step 5), :func:`samples`
registers it by hand, with its portal IDs and its preview template.
'''
import json
import sys
from copy import deepcopy

import pytest
import requests
from django.apps import apps
from django.template.loader import render_to_string
from rdmo.core.xml import parse_xml_to_elements
from rdmo.management.imports import import_elements
from rdmo.projects.models import Value
from rdmo.projects.signals import value_created
from rdmo.questions.models import Catalog

from MaRDMO import main, router
from MaRDMO.builders import build_post_delete_handler_set, build_post_save_handler_set, build_presave_validator_map
from MaRDMO.core import catalogs as registry
from MaRDMO.core.catalogs import catalog_of, catalogs, registrations
from MaRDMO.core.config import get_url
from MaRDMO.core.constants import BASE_URI
from MaRDMO.core.tabs import tab_name
from MaRDMO.exchange.document import FORMAT
from MaRDMO.exchange.preview import document_graph, document_preview
from MaRDMO.exchange.schema import json_schema
from MaRDMO.project.baseline import loaded_pages, recording
from MaRDMO.project.protection import curate
from MaRDMO.project.writes import value_editor
from MaRDMO.providers import MaRDMOProvider
from MaRDMO.sources.portal import PortalItems
from tests import samples as module
from tests.db.conftest import answer, save, select
from tests.db.test_curation_export import run
from tests.samples import catalog as declaration
from tests.samples.constants import ITEMS, PROPERTIES

QUESTIONNAIRE = declaration.HERE / 'data' / 'samples.xml'
ROCK = ('user:rock', 'rock', 'block of granite from the Harz')
SLICE = ('user:slice', 'slice 1', 'thin slice of a granite block')


def step(number, reason):
    '''The mark of a test that passes only after step *number* of the neutral base.'''
    return pytest.mark.xfail(strict=True, reason=f'step {number}: {reason}')


@pytest.fixture
def questionnaire_of_samples(db):
    elements, errors = parse_xml_to_elements(xml_file=str(QUESTIONNAIRE))
    assert not errors
    wrong = {element['uri']: (element['errors'], element['warnings']) for element in import_elements(elements)
             if element['errors'] or element['warnings']}
    assert not wrong
    return Catalog.objects.get(uri=f'{BASE_URI}questions/{declaration.CATALOG}')


@pytest.fixture
def samples(monkeypatch, questionnaire_of_samples, project, settings):
    '''The module registered beside MaRDMO's own catalogs, and an empty project of its catalog.'''
    config = apps.get_app_config('MaRDMO')
    monkeypatch.setitem(sys.modules, 'MaRDMO.samples', module)
    monkeypatch.setitem(sys.modules, 'MaRDMO.samples.catalog', declaration)
    monkeypatch.setattr(registry, 'CATALOG_PACKAGES', (*registry.CATALOG_PACKAGES, 'samples'))
    registrations.cache_clear()
    monkeypatch.setattr(config, 'items', {**config.items, **ITEMS})
    monkeypatch.setattr(config, 'properties', {**config.properties, **PROPERTIES})
    monkeypatch.setattr(config, 'questions', config.load_questions())
    monkeypatch.setattr(router, 'HANDLER_MAP', build_post_save_handler_set())
    monkeypatch.setattr(router, 'DELETE_HANDLER_MAP', build_post_delete_handler_set())
    monkeypatch.setattr(router, 'PRESAVE_VALIDATOR_MAP', build_presave_validator_map())
    # An installed app's templates are found by Django; the tests do not install the module
    templates = deepcopy(settings.TEMPLATES)
    templates[0]['DIRS'] = [*templates[0].get('DIRS', []), str(declaration.HERE / 'templates')]
    settings.TEMPLATES = templates
    # Nothing of it is on the portal yet
    monkeypatch.setattr('MaRDMO.export.duplicates.find_portal_items', lambda **kwargs: PortalItems())
    yield project(declaration.CATALOG)
    registrations.cache_clear()


def page(index, item, mass='12.5', taken_from=None):
    '''The answers of the sample *item* ``(ID, name, description)`` on the page *index*.'''
    identifier, name, description = item
    found = [answer('sample', f'MS{index + 1}', set_index=index),
             answer('sample/id', f'{name} ({description}) [project]', external_id=identifier, set_index=index),
             answer('sample/name', name, set_prefix=str(index)),
             answer('sample/description', description, set_prefix=str(index))]
    if mass:
        found.append(answer('sample/mass', mass, set_prefix=str(index)))
    if taken_from:
        found.append(answer('sample/taken-from', f'{taken_from[1]} ({taken_from[2]}) [project]',
                            external_id=taken_from[0], set_prefix=str(index)))
    return found


@pytest.fixture
def documented(samples):
    '''Two new samples: a slice taken from a rock.'''
    save(samples, *page(0, ROCK, '2500'), *page(1, SLICE, '12.5', taken_from=ROCK))
    return samples


def checked(project):
    answers, _ = main.documentation_answers(project)
    return [str(problem) for problem in catalog_of(project).checks_class().run(project=project, data=answers)]


def exported(project):
    answers, _ = main.documentation_answers(project)
    payload, _ = catalog_of(project).prepare_class().export(answers, 'https://portal.mardi4nfdi.de')
    return {entry['payload']['item']['labels']['en']: entry['payload']['item'] for entry in payload.values()
            if 'item' in entry.get('payload', {})}


# The questionnaire and the interview

def test_the_module_is_known(samples):
    assert catalog_of(samples) is catalogs()[declaration.CATALOG]
    assert router.HANDLER_MAP[declaration.CATALOG] and router.PRESAVE_VALIDATOR_MAP[declaration.CATALOG]


@step(1, 'the prefixes of the tabs are in core/tabs.py')
def test_its_tabs_are_named(samples):
    assert tab_name(declaration.CATALOG, f'{BASE_URI}domain/sample', '', 1) == 'MS2'


@step(1, 'the prefixes of the tabs are in core/tabs.py')
def test_a_new_tab_gets_its_name(samples):
    value, _ = value_editor(project=samples, uri=f'{BASE_URI}domain/sample', info={'text': 'sample', 'set_index': 0})
    value_created.send(sender=Value, instance=value)
    value.refresh_from_db()
    assert value.text == 'MS1'


def test_a_new_related_sample_gets_a_page(samples):
    save(samples, *page(0, SLICE))
    value, _ = value_editor(project=samples, uri=f'{BASE_URI}domain/sample/taken-from', info={
        'text': 'rock', 'external_id': 'user:rock', 'set_prefix': 0, 'collection_index': 0})
    value_created.send(sender=Value, instance=value)
    pages = samples.values.filter(attribute__uri=f'{BASE_URI}domain/sample/id').order_by('set_index')
    assert [value.external_id for value in pages] == ['user:slice', 'user:rock']


# Searching the portal and filling in what it knows

@step(2, 'the searches and item types are in core/searches.py')
def test_its_dropdown_searches_its_type(samples, monkeypatch):
    asked = []
    monkeypatch.setattr('MaRDMO.components.dropdowns.query_sources', lambda **setup: asked.append(setup) or [])
    monkeypatch.setattr('MaRDMO.providers.query_sources', lambda **setup: asked.append(setup) or [])
    MaRDMOProvider('MaterialSample', 'optionset').get_options(samples, 'granite')
    assert asked[0]['profiles'] == [ITEMS['material sample profile']]


@step(2, 'the searches are in core/searches.py')
def test_its_dropdown_offers_the_samples_of_the_project(documented, monkeypatch):
    monkeypatch.setattr('MaRDMO.components.dropdowns.query_sources', lambda *args, **setup: [])
    options = MaRDMOProvider('RelatedMaterialSampleWithCreation', 'optionset').get_options(documented, 'rock')
    assert 'user:rock' in [option['id'] for option in options]


@pytest.fixture
def portal_sample(samples, monkeypatch):
    '''A sample of the portal (a slice of a core, also there) selected on the first page.'''
    def item(qid, label, description, mass, taken_from=None):
        def claim(number, prop, value, kind):
            return {'id': f'{qid}${number}', 'rank': 'normal', 'type': 'statement', 'mainsnak': {
                'snaktype': 'value', 'property': prop, 'datavalue': {'value': value, 'type': kind}}}

        def entity(number, prop, target):
            return claim(number, prop, {'entity-type': 'item', 'id': target, 'numeric-id': int(target[1:])},
                         'wikibase-entityid')
        config = apps.get_app_config('MaRDMO').properties
        claims = {
            config['instance of']: [entity(1, config['instance of'], ITEMS['material sample'])],
            config['MaRDI profile type']: [entity(2, config['MaRDI profile type'], ITEMS['material sample profile'])],
            PROPERTIES['mass']: [claim(3, PROPERTIES['mass'], {
                'amount': f'+{mass}', 'unit': f'{get_url("mardi", "entity_uri")}/entity/{ITEMS["gram"]}'}, 'quantity')]}
        if taken_from:
            claims[PROPERTIES['taken from']] = [entity(4, PROPERTIES['taken from'], taken_from)]
        return {'id': qid, 'labels': {'en': {'language': 'en', 'value': label}}, 'aliases': {},
                'descriptions': {'en': {'language': 'en', 'value': description}}, 'claims': claims}
    entities = {'Q99000010': item('Q99000010', 'slice 7', 'thin slice', '3.5', 'Q99000011'),
                'Q99000011': item('Q99000011', 'core 2', 'drill core', '900')}
    rows = {'Q99000010': {'item_label': 'slice 7', 'item_description': 'thin slice', 'mass': '3.5',
                          'taken_from': 'mardi:Q99000011 || core 2 || drill core'},
            'Q99000011': {'item_label': 'core 2', 'item_description': 'drill core', 'mass': '900'}}

    def request(session, method, url, params=None, data=None, **kwargs):
        asked = params or {}
        query = data.decode() if isinstance(data, bytes) else ''      # SPARQL
        found = {'results': {'bindings': []}}
        if asked.get('action') == 'wbgetentities':
            found = {'entities': {qid: entities[qid] for qid in asked['ids'].split('|')}}
        elif f'wdt:{PROPERTIES["mass"]}' in query:
            found['results']['bindings'] = [{'qid': {'value': f'mardi:{qid}'}, **{
                key: {'value': value} for key, value in row.items()}} for qid, row in rows.items()
                if f'wd:{qid}' in query]
        answered = requests.Response()
        answered.status_code, answered._content = 200, json.dumps(found).encode()
        return answered
    monkeypatch.setattr(requests.Session, 'request', request)
    with recording():
        select(samples, 'samples', 'Sample', 'mardi:Q99000010', 'slice 7 (thin slice) [mardi]')
    return samples


def test_a_portal_item_is_filled_in(portal_sample):
    found = {(value.attribute.key, value.set_prefix or str(value.set_index)): value.text
             for value in portal_sample.values.filter(attribute__uri__startswith=f'{BASE_URI}domain/sample/')}
    assert found[('name', '0')] == 'slice 7' and found[('mass', '0')] == '3.5'
    assert found[('name', '1')] == 'core 2' and found[('mass', '1')] == '900'
    assert found[('taken-from', '0')] == 'core 2 (drill core) [mardi]'


def test_what_the_portal_has_is_locked(portal_sample):
    assert set(loaded_pages(portal_sample)) == {('sample', 0), ('sample', 1)}


@step(1, 'the markers are in core/markers.py')
def test_a_curated_mass_is_changed_on_the_portal(portal_sample):
    curate(portal_sample, 'sample', 0, True)
    unchanged = run(portal_sample)
    assert unchanged.clear and unchanged.curation == [], unchanged.problems
    portal_sample.values.filter(attribute__uri=f'{BASE_URI}domain/sample/mass', set_prefix='0').update(text='3.4')
    gate = run(portal_sample)
    assert gate.clear, gate.problems
    [changed] = gate.curation
    assert changed['qid'] == 'Q99000010'
    assert [(change['old'], change['new']) for change in changed['changes']] == [('mass: +3.5', ''), ('', 'mass: +3.4')]


# Checks, preview and export

def test_a_complete_documentation_has_no_problems(documented):
    assert checked(documented) == []


def test_what_is_missing_is_reported_with_the_tab(samples):
    save(samples, *page(0, ROCK, mass=''))
    assert checked(samples) == ['Material Sample (Page MS1): Missing Mass']


def test_the_preview_shows_the_samples(documented):
    answers, options = main.documentation_answers(documented)
    html = render_to_string(catalog_of(documented).template, {'answers': answers, 'option': options})
    assert 'slice 1' in html and '2500 g' in html and 'taken from' in html


@step(1, 'the markers are in core/markers.py')
def test_the_export_writes_the_samples(documented):
    items = exported(documented)
    assert set(items) == {'rock', 'slice 1'}
    statements = items['rock']['statements']
    assert statements[PROPERTIES['mass']][0]['value']['content'] == {
        'amount': '+2500', 'unit': f'http://portal.mardi4nfdi.de/entity/{ITEMS["gram"]}'}
    assert PROPERTIES['taken from'] in items['slice 1']['statements']


@step(1, 'the markers are in core/markers.py')
def test_the_exported_samples_have_their_class_and_profile(documented):
    statements = exported(documented)['rock']['statements']
    values = {statement['value']['content'] for found in statements.values() for statement in found
              if isinstance(statement['value']['content'], str)}
    assert {ITEMS['material sample'], ITEMS['material sample profile']} <= values


def test_the_preview_knows_the_markers_of_the_samples(documented):
    answers, _ = main.documentation_answers(documented)
    sections = catalog_of(documented).prepare_class().marker_sections(answers)
    assert sections == {'user:rock': {'sample'}, 'user:slice': {'sample'}}


# JSON documents

def document():
    return {'format': FORMAT, 'catalog': declaration.CATALOG, 'items': [
        {'section': 'sample', 'id': 'user:rock', 'answers': {
            'name': 'rock', 'description': 'block of granite', 'mass': '2500'}},
        {'section': 'sample', 'id': 'user:slice', 'answers': {
            'name': 'slice 1', 'description': 'thin slice', 'mass': '12.5',
            'taken-from': [{'id': 'user:rock', 'text': 'rock'}]}}]}


def test_its_documents_have_a_schema(samples):
    schema = json_schema(samples.catalog)
    assert 'mass' in str(schema)


def test_a_document_is_imported(samples):
    from MaRDMO import services
    services.write(samples, document(), fill=False)
    assert samples.values.filter(attribute__uri=f'{BASE_URI}domain/sample/name').count() == 2


@step(1, 'headings and statements are in exchange/preview.py')
def test_the_summary_of_an_import_names_its_statements(samples):
    parts = document_preview(document(), samples.catalog, lookup=False)
    assert [part.heading for part in parts] == ['Material Samples']
    graph = document_graph(parts)
    assert 'taken from' in str(graph)


# What belongs to MaRDMO and its instance

@step(5, "only MaRDMO's own packages are registered")
def test_a_setting_registers_the_module(questionnaire_of_samples, settings):
    settings.MARDMO_MODULES = ['tests.samples']
    registrations.cache_clear()
    try:
        assert declaration.CATALOG in catalogs()
    finally:
        registrations.cache_clear()


@step(5, 'the portal IDs are in data/items.json')
def test_the_module_brings_its_portal_ids():
    assert set(ITEMS) <= set(apps.get_app_config('MaRDMO').items)
