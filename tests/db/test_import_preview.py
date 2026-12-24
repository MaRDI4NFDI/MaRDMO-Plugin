'''The summary of the import shows what a document holds and how its items connect, before anything is written.

The preview (exchange/preview.py) lists the items per section with source,
label and short description, their formulas, properties and symbols, and
their relations with the items they point to; items of the MaRDI Portal
and Wikidata without a name get their labels looked up (here: replaced).
The claims of the document's provenance (#359), or a tool's notes on its
statements (deprecated, documents.offer), are shown at their items: found in
the paper, not found, or inferred.
'''
import copy
import json
import re

import pytest
from django.urls import include, path
from rdmo.projects.models import Project
from rdmo.questions.models import Catalog

from MaRDMO import documents
from MaRDMO.exchange import preview as preview_module
from MaRDMO.exchange.preview import anchor, claim_notes, document_graph, document_preview
from MaRDMO.exchange.provenance import PROVENANCE
from tests.db.test_documents import page, reference, upload


@pytest.fixture
def owner(client, django_user_model):
    user = django_user_model.objects.create_user('owner', password='owner')
    client.force_login(user)

    def own(project):
        from rdmo.projects.models import Membership
        Membership.objects.create(project=project, user=user, role='owner')
        return project
    return own


@pytest.fixture
def model_catalog(db):
    return Catalog.objects.get(uri__endswith='mardmo-model-catalog')


def entries(parts, key):
    return next(part for part in parts if part.key == key).entries


def bare(document):
    '''*document* as a language model writes it: items of the portal and Wikidata with their IDs only.'''
    document = copy.deepcopy(document)
    for item in document['items']:
        if item['id'].startswith(('mardi:', 'wikidata:')):
            item.pop('answers', None)
            item.pop('blocks', None)

    def strip(value):
        if isinstance(value, dict):
            if set(value) == {'id', 'text'}:
                return value['id']
            return {key: strip(entry) for key, entry in value.items()}
        if isinstance(value, list):
            return [strip(entry) for entry in value]
        return value
    return strip(document)


def test_the_preview_follows_the_export_preview(model_catalog):
    parts = document_preview(reference('white_2006'), model_catalog, lookup=False)
    assert [part.heading for part in parts] == ['Mathematical Models', 'Formulas', 'Quantities / Quantity Kinds',
                                                'Research Problems', 'Academic Disciplines', 'Publications']
    [model] = entries(parts, 'model')
    assert model.item.label == 'opiate-using career ODE model' and model.item.source == 'new'
    assert model.item.anchor == anchor(model.item.id)
    assert 'is deterministic' in ' '.join(model.properties).lower()
    relations = {relation.label: relation for relation in model.relations}
    for text in [*relations, *model.properties]:         # the questionnaire's links to the portal are dropped
        assert not any(mark in text for mark in ('<', '&#', '\u2197')), text
    assert any(label.lower() == 'contains governing equation' for label in relations)
    governing = next(relation for label, relation in relations.items() if 'governing' in label.lower())
    assert [target.label for target in governing.targets] == ['opiate-using career ODE system']
    assert governing.targets[0].anchor                       # a link to the formula on the same page
    problem = next(relation for label, relation in relations.items() if 'research problem' in label.lower())
    assert problem.targets[0].source == 'wikidata' and problem.targets[0].url.endswith('Q3378593')
    assert problem.targets[0].label == 'substance dependence'


def test_formulas_show_their_symbols_and_quantities(model_catalog):
    formulas = entries(document_preview(reference('white_2006'), model_catalog, lookup=False), 'formulation')
    susceptibles = next(entry for entry in formulas if entry.item.label.startswith('susceptibles'))
    assert susceptibles.formulas == ['\\frac{dS}{dt} = \\Lambda - \\frac{\\beta_1 U_1 S}{N} - \\mu S']
    symbols = dict(susceptibles.elements)
    assert symbols['S'].label == 'number of susceptible individuals' and symbols['S'].source == 'mardi'


def test_items_without_a_name_get_their_labels(model_catalog):
    asked = []

    def lookup(identifiers):
        asked.extend(identifiers)
        return {'wikidata:Q3378593': ('substance dependence', 'need for a drug')}
    [model] = entries(document_preview(bare(reference('white_2006')), model_catalog, lookup=lookup), 'model')
    target = next(relation for relation in model.relations if 'research problem' in relation.label.lower()).targets[0]
    assert target.label == 'substance dependence' and target.description == 'need for a drug'
    assert 'wikidata:Q3378593' in asked and not any(identifier.startswith('user:') for identifier in asked)


def test_a_source_that_does_not_answer_leaves_the_ids(model_catalog, monkeypatch):
    def fails(*args, **kwargs):
        raise OSError('no network')
    monkeypatch.setattr('MaRDMO.sources.wikibase.entities_of', fails)
    [model] = entries(document_preview(bare(reference('white_2006')), model_catalog), 'model')
    target = next(relation for relation in model.relations if 'research problem' in relation.label.lower()).targets[0]
    assert target.label == 'wikidata:Q3378593' and target.url.endswith('Q3378593')


def test_labels_are_asked_once_and_kept(monkeypatch, db):
    calls = []

    def entities_of(source, qids, props, waits=()):
        calls.append((source, sorted(qids)))
        return {qid: {'labels': {'en': {'value': f'label {qid}'}}, 'descriptions': {}} for qid in qids}
    monkeypatch.setattr('MaRDMO.sources.wikibase.entities_of', entities_of)
    first = preview_module.labels(['mardi:Q1', 'wikidata:Q2', 'user:x'])
    second = preview_module.labels(['mardi:Q1'])
    assert first == {'mardi:Q1': ('label Q1', ''), 'wikidata:Q2': ('label Q2', '')} and second['mardi:Q1']
    assert sorted(calls) == [('mardi', ['Q1']), ('wikidata', ['Q2'])]


def test_the_summary_of_an_upload_shows_the_preview(project, owner, client):
    empty = owner(project('mardmo-model-catalog'))
    text = page(upload(client, empty, reference('white_2006')))
    assert 'What the document holds' in text
    assert 'opiate-using career ODE system' in text and 'mardmo-document-entry' in text
    assert f'href="#{anchor("user:05752fd0-e021-5707-b679-b60a1726ed32")}"' in text
    assert 'MathJax-script' in text
    assert 'id="graph-data"' in text and 'result_graph.js' in text and 'id="tab-graph-btn"' in text


def test_the_graph_connects_the_items_as_the_result_page_does(model_catalog):
    graph = document_graph(document_preview(reference('white_2006'), model_catalog, lookup=False))
    nodes = {node['id']: node for node in graph['nodes']}
    model = next(node for node in nodes.values() if node['label'] == 'opiate-using career ODE model')
    assert model['node_type'] == 'new' and model['cls'] == 'Mathematical Model' and not model['url']
    problem = nodes['wikidata:Q3378593']
    assert problem['node_type'] == 'item' and problem['url'].endswith('Q3378593') and not problem['cls']
    edges = {(edge['source'], edge['target']): edge for edge in graph['edges']}
    # the statements the export writes: the problem is "modelled by" the model (backward) ...
    assert edges[('wikidata:Q3378593', model['id'])]['label'] == 'modelled by'
    # ... the model "contains" its system with the role as qualifier
    system = next(node for node in nodes.values() if node['label'] == 'opiate-using career ODE system')
    contains = edges[(model['id'], system['id'])]
    assert system['cls'] == 'Formula' and contains['label'] == 'contains'
    [role] = contains['qualifiers']
    assert role['prop'] == 'object has role' and role['obj'] == 'governing equation' and role['obj_url']
    # formulas and symbols are math nodes; a symbol's quantity is its qualifier
    defining = [edge for edge in graph['edges'] if edge['label'] == 'defining formula']
    assert defining and all(nodes[edge['target']]['label'].startswith('\\(') for edge in defining)
    symbols = [edge for edge in graph['edges'] if edge['label'] == 'in defining formula']
    assert symbols and all(nodes[edge['target']]['node_type'] == 'literal' for edge in symbols)
    represents = [qualifier for edge in symbols for qualifier in edge['qualifiers']]
    assert {qualifier['prop'] for qualifier in represents} == {'symbol represents'}
    assert any(qualifier['obj'] == 'number of susceptible individuals' and qualifier['obj_url']
               for qualifier in represents)                  # a quantity of the portal, with its link
    assert {edge['source'] for edge in graph['edges']} | {edge['target'] for edge in graph['edges']} <= set(nodes)


def test_the_graph_s_statements_are_properties_of_the_portal():
    from MaRDMO.core.config import get_properties
    from MaRDMO.exchange.preview import SINGLE_RELATIONS, portal_relations
    known = set(get_properties())
    assert {prop for prop, __ in SINGLE_RELATIONS.values()} <= known
    assert {prop for prop, *__ in portal_relations().values()} <= known
    assert {'defining formula', 'in defining formula', 'symbol represents', 'object has role', 'assumes'} <= known


# A tool's notes on its statements (documents.offer)

NOTES = [
    {'item': 'user:9161c805-5eaa-5c56-8b77-e98679172bde', 'field': 'Formula', 'basis': 'stated', 'page': 3,
     'locator': 'Eq. (1)', 'quote': 'dS/dt = Λ − β1 U1 S/N − μS', 'verified': True},
    {'item': 'user:9161c805-5eaa-5c56-8b77-e98679172bde', 'field': 'Description', 'basis': 'stated', 'page': 4,
     'locator': '', 'quote': 'susceptibles leave at rate mu', 'verified': False},
    {'item': 'user:d5953f06-0c6f-53d7-b8ff-9c6f4f665212', 'field': 'Properties', 'basis': 'inferred',
     'reason': 'The equations are ordinary differential equations in time.'},
]


def a_tool(request, pk):
    return documents.offer(request, Project.objects.get(pk=pk), json.loads(request.body), 'paper.pdf',
                           notes=NOTES)


def a_tool_with_provenance(request, pk):
    return documents.offer(request, Project.objects.get(pk=pk), json.loads(request.body), 'paper.pdf')


urlpatterns = [path('tool/<int:pk>/', a_tool), path('tool-with-provenance/<int:pk>/', a_tool_with_provenance),
               path('', include('tests.urls'))]


def claims(notes):
    '''*notes* as the claims of a provenance block (#359): the same statements, in the document.'''
    found = []
    for note in notes:
        key, __, row = note['field'].partition(' #')
        claim = {'item': note['item'], 'key': key, 'basis': note['basis']}
        if row:
            claim['row'] = int(row)
        if note['basis'] == 'stated':
            claim['evidence'] = {'page': note['page'], 'locator': note['locator'], 'quote': note['quote']}
            claim['verified'] = note['verified']
        else:
            claim['reason'] = note['reason']
        found.append(claim)
    return found


def with_provenance(document, notes, external=()):
    return {**document, PROVENANCE: {'producer': {'name': 'a tool', 'version': '1'},
                                     'claims': claims(notes) + list(external)}}


def test_the_claims_of_the_provenance_are_the_notes(model_catalog):
    external = [{'item': MODEL, 'key': 'id', 'basis': 'external'}]
    document = with_provenance(reference('white_2006'), NOTES + ROW_NOTES, external)
    assert claim_notes(document) == [{'locator': '', 'quote': '', 'reason': '', 'page': None, 'verified': None,
                                      **note} for note in NOTES + ROW_NOTES]
    # The claims, not notes given besides them
    given = document_preview(document, model_catalog, notes=[NOTES[0]], lookup=False)
    shown = document_preview(reference('white_2006'), model_catalog, notes=NOTES + ROW_NOTES, lookup=False)
    assert ([entry.notes for part in given for entry in part.entries]
            == [entry.notes for part in shown for entry in part.entries])
    assert claim_notes(reference('white_2006')) == []
    assert claim_notes({**document, PROVENANCE: {'claims': []}}) == []


def test_notes_are_shown_at_their_items(model_catalog):
    formulas = entries(document_preview(reference('white_2006'), model_catalog, notes=NOTES, lookup=False),
                       'formulation')
    susceptibles = next(entry for entry in formulas if entry.item.label.startswith('susceptibles'))
    assert [note.kind for note in susceptibles.notes] == ['found', 'not-found']
    assert [note.field for note in susceptibles.flagged] == ['Description']


@pytest.mark.urls(__name__)
@pytest.mark.parametrize('tool', ['tool', 'tool-with-provenance'])
def test_a_tool_s_claims_are_in_the_summary(project, owner, client, tool):
    empty = owner(project('mardmo-model-catalog'))
    document = reference('white_2006')
    if tool == 'tool':
        with pytest.warns(DeprecationWarning, match='provenance'):
            response = client.post(f'/tool/{empty.pk}/', json.dumps(document), content_type='application/json',
                                   follow=True)
    else:
        response = client.post(f'/tool-with-provenance/{empty.pk}/', json.dumps(with_provenance(document, NOTES)),
                               content_type='application/json', follow=True)
    text = page(response)
    assert 'mardmo-statement--not-found' in text and 'susceptibles leave at rate mu' in text
    assert "1 statement found in the paper's text" in text and 'Eq. (1)' in text
    assert 'mardmo-statement--inferred' in text and 'ordinary differential equations in time' in text
    assert "the quote was not found in the paper&#x27;s text" in text or "the quote was not found" in text


def test_each_name_is_on_a_line_of_its_own_with_its_values_below(project, owner, client, model_catalog):
    '''A name once, its values below it, each on a line of its own (a definition list), not "a: x, y" in a row.'''
    all_entries = [entry for part in document_preview(reference('white_2006'), model_catalog, lookup=False)
                   for entry in part.entries]
    for entry in all_entries:
        labels = [label for label, __ in entry.relation_groups]
        assert len(labels) == len(set(labels)) and len(entry.texts) == len({key for key, __ in entry.texts})
        assert ([target for __, relations in entry.relation_groups for relation in relations
                 for target in relation.targets] == [target for relation in entry.relations for target in relation.targets])
    label, relations = next((label, relations) for entry in all_entries for label, relations in entry.relation_groups
                            if sum(len(relation.targets) for relation in relations) > 1)
    key, texts = next(text for entry in all_entries for text in entry.texts if len(text[1]) > 1)
    text = re.sub(r'\s+</dd>', '</dd>', page(upload(client, owner(project('mardmo-model-catalog')), reference('white_2006'))))
    assert 'class="mardmo-document-fields"' in text and f'<dt>{label}</dt>' in text and f'<dt>{key}</dt>' in text
    for relation in relations:
        for target in relation.targets:
            assert f'<dd><a href="#{target.anchor}">{target.label}</a></dd>' in text
    for value in texts:
        assert f'<dd>{value}</dd>' in text


# Short names: the class is the heading above the item, not part of every name

def test_answers_have_short_names(model_catalog):
    parts = document_preview(reference('white_2006'), model_catalog, lookup=False)
    names = {key for part in parts for entry in part.entries for key, __ in entry.texts}
    names |= {label for part in parts for entry in part.entries for label, __ in entry.relation_groups}
    problem = entries(parts, 'problem')[0]
    assert [key for key, __ in problem.texts] == ['Alias']
    assert 'Research problems' in names and 'Detailed description' in names
    assert not any(re.search(r' of the | by the | that ', name) for name in names), names


# A note names the answer or the row of a block it is about, in the page's language

MODEL = 'user:d5953f06-0c6f-53d7-b8ff-9c6f4f665212'
SYSTEM = 'user:05752fd0-e021-5707-b679-b60a1726ed32'
ROW_NOTES = [
    {'item': SYSTEM, 'field': 'element #1', 'basis': 'inferred', 'reason': 'S is the susceptibles.'},
    {'item': MODEL, 'field': 'model-to-formulation #1', 'basis': 'inferred', 'reason': 'Eq. (1) governs.'},
    {'item': MODEL, 'field': 'RPRelatant', 'basis': 'inferred', 'reason': 'The paper is on addiction.'},
    {'item': MODEL, 'field': 'model-to-formulation #9', 'basis': 'inferred', 'reason': 'No such row.'},
    {'item': MODEL, 'field': 'Unknown Key', 'basis': 'inferred', 'reason': 'Not of the catalog.'},
]


def test_a_note_names_its_answer_or_row(model_catalog):
    parts = document_preview(reference('white_2006'), model_catalog, notes=ROW_NOTES, lookup=False)
    system = next(entry for entry in entries(parts, 'formulation') if entry.item.id == SYSTEM)
    model = entries(parts, 'model')[0]
    symbol, first = system.elements[0]
    assert [note.label for note in system.notes] == [f'Symbol \\({symbol}\\)']
    governing = model.relations[[relation.label for relation in model.relations].index(
        next(label for label, __ in model.relation_groups if 'governing' in label.lower()))]
    assert [note.label for note in model.notes] == [
        f'{governing.label}: {governing.targets[0].label}', 'Research problems', 'Formulas', 'Unknown Key']


def test_notes_and_names_follow_the_page_s_language(model_catalog):
    from django.utils import translation
    with translation.override('de'):
        parts = document_preview(reference('white_2006'), model_catalog, notes=ROW_NOTES, lookup=False)
    model = entries(parts, 'model')[0]
    assert 'Forschungsprobleme' in [label for label, __ in model.relation_groups]
    assert [note.label for note in model.notes][1:3] == ['Forschungsprobleme', 'Formeln']
    system = next(entry for entry in entries(parts, 'formulation') if entry.item.id == SYSTEM)
    assert system.notes[0].label.startswith('Symbol \\(')


def test_the_summary_names_its_sections_in_the_page_s_language(project, owner, client):
    empty = owner(project('mardmo-model-catalog'))
    response = client.post(f'/projects/{empty.pk}/import/mardmo-document/',
                           {'step': 'upload', 'uploaded_file': _file(reference('white_2006'))},
                           HTTP_ACCEPT_LANGUAGE='de')
    rows = re.findall(r'<tr>\s*<td>([^<]+)</td>', page(response))
    assert rows[:2] == ['Mathematische Modelle', 'Formeln'] and 'Formulas' not in rows    # the list's order
    assert 'Insgesamt: 21 Items' in page(response)


def test_the_summary_leaves_out_what_the_page_before_said(project, owner, client):
    text = page(upload(client, owner(project('mardmo-model-catalog')), reference('white_2006')))
    assert 'Total: 21 items' in text
    assert 'can be imported into the project' not in text and 'preview of the export' not in text
    assert 'their links open them' not in text


def _file(document):
    from django.core.files.uploadedfile import SimpleUploadedFile
    return SimpleUploadedFile('document.json', json.dumps(document).encode(), content_type='application/json')
