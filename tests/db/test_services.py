'''MaRDMO's service API (#319): search, item, publication, check, check_tex, and writing with the fill-in.

The services run what the interview and the preview run; the answers of
the portal and the other services are recorded (si_model as in
tests/db/test_hydration.py, the publications as in
tests/db/test_publication_dropdown.py and tests/db/test_citation_lookup.py,
the rest in ``services``).  The temporary projects of item, publication and
check are gone afterwards.
'''
import jsonschema
import pytest
import requests
from django.core.cache import cache
from rdmo.projects.models import Project
from rdmo.questions.models import Catalog

from MaRDMO import services
from MaRDMO.core.ids import is_user_id
from MaRDMO.core.searches import PROVIDERS
from MaRDMO.exchange.document import FORMAT, check_document, read_document
from MaRDMO.exchange.layout import layout
from MaRDMO.exchange.schema import json_schema
from MaRDMO.export.duplicates import Duplicate, Report, Row
from MaRDMO.project.baseline import baseline_of
from MaRDMO.sources.portal import PortalItems
from tests.db.conftest import select
from tests.db.test_exchange import handwritten
from tests.db.test_export import imported
from tests.db.test_hydration import CASES
from tests.support.contract import tagged

MODEL = 'mardmo-model-catalog'
DIJKSTRA = '10.1007/BF01386390'           # on the portal (Q78129)
NOWHERE = '10.9999/mardmo.tests.nowhere'  # nowhere
JOSS = '10.21105/JOSS.08200'               # only Crossref and doi.org know it
SI_MODEL = 'mardi:Q6675167'


@pytest.fixture(autouse=True)
def no_projects_left(db):
    '''No temporary project stays.'''
    cache.clear()
    yield
    cache.clear()
    assert not Project.objects.filter(title=services.SCRATCH_TITLE).exists()


def valid(document, catalog=MODEL):
    '''*document* matches the schema of its catalog and can be written.'''
    rdmo_catalog = Catalog.objects.get(uri__endswith=catalog)
    jsonschema.validate(document, json_schema(rdmo_catalog))
    assert check_document(document, rdmo_catalog) == []
    return document


# item, write

def test_an_item_is_what_the_interview_fills_in(project, portal):
    portal('si_model')
    document = valid(services.item(MODEL, 'Mathematical Model', SI_MODEL))
    catalog, qkey, page, external_id, label, description = CASES['si_model']
    selected = project(catalog)
    select(selected, qkey, page, external_id, f'{label} ({description}) [mardi]')
    assert document == read_document(selected)
    model = next(entry for entry in document['items'] if entry['section'] == 'Mathematical Model')
    assert model['id'] == SI_MODEL and model['answers']['Name'] == label
    assert {entry['section'] for entry in document['items']} == {
        'Mathematical Model', 'Research Field', 'Research Problem', 'Mathematical Formulation', 'Quantity',
        'Publication'}


def test_writing_fills_in_portal_items_without_answers(project, portal):
    portal('si_model')
    document = {'format': FORMAT, 'catalog': MODEL, 'items': [{'id': SI_MODEL, 'section': 'Mathematical Model'}]}
    filled, plain = project(MODEL), project(MODEL)
    services.write(filled, document)
    services.write(plain, document, fill=False)
    assert len(services.read(filled)['items']) == 13  # tests/db/test_hydration.py's PAGES
    assert services.read(plain)['items'] == [{'id': SI_MODEL, 'section': 'Mathematical Model'}]
    # The ID answer as the dropdown stores it, so the interview draws it as a filled dropdown (#226)
    __, __, __, __, label, description = CASES['si_model']
    id_texts = {p.pk: p.values.get(snapshot=None, set_prefix='', set_index=0, external_id=SI_MODEL,
                                   attribute__uri__endswith='/id').text for p in (filled, plain)}
    assert id_texts == {filled.pk: f'{label} ({description}) [mardi]', plain.pk: f'{SI_MODEL} [mardi]'}


def test_a_portal_item_with_answers_is_written_as_it_is(project, monkeypatch):
    '''A document read from a project has the answers of its portal items: nothing is asked.'''
    monkeypatch.setattr('MaRDMO.model.handlers.Information.model', lambda self, value: pytest.fail('filled'))
    documentation = imported(project, 'white_2006')
    copy = project(MODEL)
    services.write(copy, services.read(documentation))
    assert services.read(copy) == tagged(services.read(documentation))  # tags of old answers added (#226)


def test_only_portal_items_are_items(db):
    with pytest.raises(ValueError, match='no item of the MaRDI Portal'):
        services.item(MODEL, 'Mathematical Model', 'user:1')
    with pytest.raises(ValueError, match='no section'):
        services.item(MODEL, 'Algorithm', SI_MODEL)
    with pytest.raises(ValueError, match='no catalog'):
        services.item('model', 'Mathematical Model', SI_MODEL)


def test_the_temporary_project_goes_when_the_fill_in_fails(monkeypatch):
    class Failing(dict):
        def get(self, key, default=None):
            def fail(value):
                raise RuntimeError('portal')
            return fail
    monkeypatch.setattr(services, 'HANDLER_MAP', {MODEL: Failing()})
    with pytest.raises(RuntimeError, match='portal'):
        services.item(MODEL, 'Mathematical Model', SI_MODEL)


# search, publication

def test_the_search_of_a_section(portal):
    portal('services')
    found = services.search(MODEL, 'Mathematical Model', 'susceptible infectious model')
    assert found['failed'] == []
    first = found['items'][0]
    assert first == {'id': SI_MODEL, 'label': 'susceptible infectious model', 'source': 'mardi',
                     'description': CASES['si_model'][5]}
    assert all(set(entry) == {'id', 'label', 'description', 'source'} for entry in found['items'])


def test_a_typed_id_is_that_item(portal):
    portal('services')
    assert [entry['id'] for entry in services.search(MODEL, 'Mathematical Model', SI_MODEL)['items']] == [SI_MODEL]


def test_a_source_that_does_not_answer_is_named(monkeypatch):
    def fails(*args, **kwargs):
        raise requests.ConnectionError('down')
    monkeypatch.setattr('MaRDMO.components.dropdowns.query_api_per_profile', fails)
    monkeypatch.setattr('MaRDMO.components.dropdowns.query_api_per_class', fails)
    monkeypatch.setattr('MaRDMO.components.dropdowns.query_api', fails)
    found = services.search(MODEL, 'Mathematical Model', 'susceptible')
    assert found == {'items': [], 'failed': ['mardi', 'wikidata']}


@pytest.mark.parametrize(('catalog', 'section', 'key'), [
    (MODEL, 'Research Problem', 'ResearchProblem'),
    ('mardmo-model-basics-catalog', 'Research Problem', 'ResearchProblem'),
    ('mardmo-algorithm-catalog', 'Problem', 'AlgorithmicProblem'),
])
def test_a_section_is_searched_as_in_its_catalog(db, catalog, section, key):
    '''Research and algorithmic problems share the ID attribute, not the search.'''
    rdmo_catalog = services._catalog(catalog)
    assert services._provider(rdmo_catalog, services._section(rdmo_catalog, section).id_field.uri) == key


@pytest.mark.parametrize(('catalog', 'section', 'key'), [
    (MODEL, 'Research Problem', 'ResearchProblem'),
    ('mardmo-algorithm-catalog', 'Problem', 'AlgorithmicProblem'),
])
def test_problems_are_searched_as_in_the_interview(db, monkeypatch, catalog, section, key):
    '''Research problems not with the algorithmic problems' Wikidata roots, which leave out
    "climate change", nor the other way round: the two share the ID attribute.'''
    used = []
    monkeypatch.setattr(services, 'search_options', lambda config, *args: used.append(config) or [])
    services.search(catalog, section, 'climate change')
    assert used == [PROVIDERS[key]]


def test_every_section_is_searched_by_its_own_question(db):
    for name in (MODEL, 'mardmo-model-basics-catalog', 'mardmo-algorithm-catalog',
                 'mardmo-interdisciplinary-workflow-catalog'):
        rdmo_catalog = services._catalog(name)
        for section in layout(rdmo_catalog).values():
            key = services._provider(rdmo_catalog, section.id_field.uri)
            own = {optionset.provider_key for question in rdmo_catalog.questions
                   if question.attribute is not None and question.attribute.uri == section.id_field.uri
                   for optionset in question.optionsets.all()}
            assert key is None or key in own, (name, section.title, key, own)


def test_publications_are_searched_by_identifier(portal):
    portal('publication_dropdown')
    found = services.search(MODEL, 'Publication', f'doi:{DIJKSTRA}')['items']
    assert [(entry['id'], entry['source']) for entry in found] == [('mardi:Q78129', 'mardi')]
    assert 'two problems in connexion with graphs' in found[0]['label']
    assert services.search(MODEL, 'Publication', f'doi:{NOWHERE}')['items'] == [
        {'id': f'new:doi:{NOWHERE}', 'label': f'doi:{NOWHERE}', 'description': '', 'source': 'new'}]


def test_a_publication_of_the_portal(portal):
    portal('publication_dropdown', 'services')
    found = services.publication(f'doi:{DIJKSTRA}')
    document = valid(found['document'])
    publication = document['items'][0]
    assert publication['id'] == 'mardi:Q78129' and publication['section'] == 'Publication'
    assert 'two problems in connexion with graphs' in publication['answers']['Name']


def test_a_new_publication_has_the_citation_of_its_source(portal):
    portal('citation_lookup', 'services')
    document = valid(services.publication(f'doi:{JOSS}')['document'])
    publication = document['items'][0]
    assert publication['id'] == f'new:doi:{JOSS}'
    assert publication['answers']['Name']
    assert not any(is_user_id(entry['id']) and entry['section'] == 'Publication' for entry in document['items'])


def new_publications(*answers):
    '''A document of the new publications JOSS (only Crossref and doi.org know it) and NOWHERE.'''
    return {'format': FORMAT, 'catalog': MODEL, 'items': [
        {'id': f'new:doi:{JOSS}', 'section': 'Publication', **(answers[0] if answers else {}), 'blocks': {
            'publication-to-entity': [{'P2ME': 'invents', 'ModelEntityRelatant': [{'id': 'user:model'}]}]}},
        {'id': f'new:doi:{NOWHERE}', 'section': 'Publication'},
        {'id': 'user:model', 'section': 'Mathematical Model', 'answers': {'Name': 'model', 'Description': 'a model'}}]}


def references(document):
    '''``{name or None: [(option, text)]}`` of the publications of *document*.'''
    return {entry['answers'].get('Name'): [(reference['option'], reference['text'])
                                           for reference in entry['answers'].get('Reference', [])]
            for entry in document['items'] if entry['section'] == 'Publication'}


def test_writing_gives_new_publications_their_identifier_and_citation(project, portal):
    portal('citation_lookup', 'services')
    written = project(MODEL)
    renamed = services.write(written, new_publications())
    assert set(renamed) == {f'new:doi:{JOSS}', f'new:doi:{NOWHERE}'}
    document = read_document(written)
    found = references(document)
    joss = next(name for name in found if name)
    assert joss.startswith('spike: A Tool to Drizzle') and found[joss] == [('doi', JOSS)]
    assert found[None] == [('doi', NOWHERE)]             # no source knows it: its identifier only
    relation = next(entry for entry in document['items'] if entry['answers'].get('Name') == joss)['blocks']
    assert relation['publication-to-entity'][0]['ModelEntityRelatant'][0]['id'] == 'user:model'


def test_a_portal_publication_with_only_relations_is_filled_in(project, portal):
    '''A tool links the paper to its models and leaves the rest to MaRDMO; the relation stays the user's.'''
    portal('publication_dropdown', 'services')
    written = project(MODEL)
    document = new_publications()
    document['items'][0]['id'] = 'mardi:Q78129'
    del document['items'][1]
    services.write(written, document)
    publication = next(entry for entry in read_document(written)['items'] if entry['id'] == 'mardi:Q78129')
    assert 'two problems in connexion with graphs' in publication['answers']['Name']
    assert publication['answers']['Description']
    assert [(row['P2ME'], [item['id'] for item in row['ModelEntityRelatant']])
            for row in publication['blocks']['publication-to-entity']] == [('invents', ['user:model'])]
    # Loaded from the portal: its answers, not the relation (it is free, and the export posts it)
    baseline = baseline_of(written, 'publication', 0)
    assert baseline.qid == 'Q78129' and any(answer[0].endswith('/publication/name') for answer in baseline.answers)
    assert not any('user:model' in answer for answer in baseline.answers)
    assert not written.values.get(external_id='user:model', attribute__uri__contains='/publication/').disabled


def test_a_new_publication_is_named_by_its_identifier_as_in_the_interview(project, monkeypatch):
    monkeypatch.setattr(services, 'look_up_citation', lambda *args: pytest.fail('looked up'))
    written = project(MODEL)
    renamed = services.write(written, new_publications(), fill=False)
    texts = set(written.values.filter(external_id__in=[*renamed.values(), 'user:model']).values_list('text', flat=True))
    # the model's page "new item", the publication's relation to it the model's text
    assert texts == {f'doi:{JOSS} [project]', f'doi:{NOWHERE} [project]', 'new item', 'model (a model) [project]'}
    found = [entry['answers'] for entry in read_document(written)['items'] if entry['section'] == 'Publication']
    assert found == [{'Reference': [{'option': 'doi', 'text': JOSS}]},     # fill=False: no citation
                     {'Reference': [{'option': 'doi', 'text': NOWHERE}]}]


def test_a_new_publication_with_answers_is_written_as_it_is(project, monkeypatch):
    looked_up = []
    monkeypatch.setattr(services, 'look_up_citation', lambda project_id, page, typed: looked_up.append(typed))
    written = project(MODEL)
    services.write(written, new_publications({'answers': {'Name': 'as written', 'Description': 'article'}}))
    assert looked_up == [('doi', NOWHERE)]                   # the one without answers
    found = references(read_document(written))
    assert found['as written'] == [('doi', JOSS)] and found[None] == [('doi', NOWHERE)]


def test_the_references_of_a_new_publication_stay(project, monkeypatch):
    monkeypatch.setattr(services, 'look_up_citation', lambda *args: pytest.fail('looked up'))
    written = project(MODEL)
    own = [{'option': 'doi', 'text': JOSS}, {'option': 'arxiv-id', 'text': '2103.01068'}]
    services.write(written, new_publications({'answers': {'Name': 'as written', 'Reference': own}}), fill=False)
    assert references(read_document(written))['as written'] == [('doi', JOSS), ('arxiv-id', '2103.01068')]


def test_an_arxiv_paper_gets_its_doi_too(project, monkeypatch):
    monkeypatch.setattr(services, 'look_up_citation', lambda *args: pytest.fail('looked up'))
    written = project(MODEL)
    services.write(written, {'format': FORMAT, 'catalog': MODEL, 'items': [
        {'id': 'new:arxiv:2103.01068', 'section': 'Publication'}]}, fill=False)
    assert references(read_document(written)) == {
        None: [('doi', '10.48550/arXiv.2103.01068'), ('arxiv-id', '2103.01068')]}


def test_a_publication_needs_its_identifier(db):
    with pytest.raises(ValueError, match='prefix'):
        services.publication(DIJKSTRA)


# check, check_tex

@pytest.fixture
def offline(monkeypatch, portal):
    '''The preview's requests answered as tests/db/conftest.py's white fixture answers them.'''
    monkeypatch.setattr('MaRDMO.components.tex_check.check_formulas', lambda formulas: {})
    monkeypatch.setattr('MaRDMO.model.checks.check_formulas', lambda formulas: {})
    monkeypatch.setattr('MaRDMO.components.publication.worker.PublicationRetriever.get_information',
                        lambda self, project, snapshot, answers: answers)
    monkeypatch.setattr('MaRDMO.export.duplicates.find_portal_items', lambda **kwargs: PortalItems())
    portal('export_white_2006')


def test_a_documentation_without_problems(project, offline):
    document = services.read(imported(project, 'white_2006'))
    assert services.check(document) == {'problems': [], 'hints': [], 'duplicates': [], 'unreachable': None}


def test_another_questionnaire_series_is_the_first_hint(project, offline):
    '''A document of another questionnaire series is checked as any other; the check says so first (#358).'''
    document = {**services.read(imported(project, 'white_2006')), 'questionnaire': '1.9'}
    result = services.check(document)
    assert result['problems'] == [] and result['hints'][0]['item'] is None
    assert result['hints'][0]['message'].startswith('The document was written for MaRDMO-Questionnaire 1.9.x')
    broken = {**handwritten(), 'questionnaire': '1.9'}
    broken['items'].append({'id': 'x', 'section': 'Algorithm'})
    result = services.check(broken)
    assert result['problems'] and 'MaRDMO-Questionnaire 1.9.x' in result['hints'][0]['message']


def test_claims_of_the_provenance_that_name_nothing_are_hints_after_the_series(project, offline):
    '''The provenance takes nothing from the answers: the check of a document with it is as without (#359).'''
    document = {**services.read(imported(project, 'white_2006')), 'questionnaire': '1.9'}
    model = next(entry['id'] for entry in document['items'] if entry['section'] == 'Mathematical Model')
    document['provenance'] = {'producer': {'name': 'test', 'version': '1'}, 'claims': [
        {'item': model, 'key': 'Name', 'basis': 'inferred', 'reason': 'its title'},
        {'item': 'nowhere', 'key': 'Name', 'basis': 'external'}]}
    result = services.check(document)
    assert result['problems'] == []
    assert [(hint['item'], hint['message'][:30]) for hint in result['hints'][:2]] == [
        (None, 'The document was written for M'), (None, 'Claim 2 of the provenance (now')]


def test_the_problems_name_their_item(project, offline):
    document = services.read(imported(project, 'white_2006'))
    number, formulation = next((number, entry) for number, entry in enumerate(document['items'], 1)
                               if entry['section'] == 'Mathematical Formulation')
    del formulation['answers']['Description']
    problems = services.check(document)['problems']
    assert problems and {(problem['item'], problem['number']) for problem in problems} == {
        (formulation['id'], number)}
    assert all(problem['message'] for problem in problems)


def test_items_without_id_are_named_by_their_number(offline):
    document = handwritten()
    model = document['items'][0]
    model['id'] = None
    del model['answers']['Description']
    problems = services.check(document, duplicates=False)['problems']
    assert (None, 1, 'Description') in {(problem['item'], problem['number'], problem['field']) for problem in problems}


def test_a_document_that_cannot_be_written(db):
    document = handwritten()
    document['items'].append({'id': 'x', 'section': 'Algorithm'})
    assert services.check(document)['problems'] == [
        {'item': None, 'number': None, 'section': None, 'field': None,
         'message': "item 4 (x): no section 'Algorithm' in the catalog"}]
    assert 'no catalog' in services.check({**document, 'catalog': 'x'})['problems'][0]['message']


def test_the_tex_check(portal):
    portal('tex_check_view')
    assert services.check_tex(r'x \in \R')['state'] == 'valid'
    invalid = services.check_tex(r'\begin{gather} a \end{gather}')
    assert invalid['state'] == 'invalid' and 'gather' in invalid['message']


def test_the_schema_of_a_catalog(db):
    jsonschema.Draft202012Validator.check_schema(services.schema(MODEL))
    with pytest.raises(ValueError):
        services.schema('mardmo-search-catalog')


def test_items_on_the_portal_already(offline, monkeypatch):
    def duplicates(project, answers, prepare):
        model = next(iter(answers['model'].values()))
        return Report(rows=[Row(duplicate=Duplicate(item={'ID': model['ID']}, source='user', qid='Q42', rule='label'),
                                action='reuse')])
    monkeypatch.setattr(services, 'preview_duplicates', duplicates)
    assert services.check(handwritten())['duplicates'] == [
        {'item': 'model', 'number': 1, 'rule': 'label', 'portal': 'mardi:Q42', 'action': 'reuse', 'reasons': []}]
