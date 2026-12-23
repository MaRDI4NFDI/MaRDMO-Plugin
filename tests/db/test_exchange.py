'''A documentation in the exchange format, and back (#319).

The documentations of tests/data/projects are read as documents
(:func:`~MaRDMO.exchange.document.read_document`), written into an empty
project (:func:`~MaRDMO.exchange.document.write_document`) and read again:
both documents are the same (but for the source tags write_document adds to
reference texts saved before the tag), they match the JSON Schema of their catalog,
and the copy exports as the documentation (tests/data/golden).  A document
written by hand, as a program would write it, uses names of its own as IDs
and leaves out the texts of its references.
'''
import json
import os

import jsonschema
import pytest
from rdmo.questions.models import Catalog

from MaRDMO.core.catalogs import catalog_of
from MaRDMO.core.constants import BASE_URI
from MaRDMO.core.ids import is_user_id
from MaRDMO import QUESTIONNAIRE
from MaRDMO.exchange.document import (
    FORMAT, VERSION, DocumentError, check_document, provenance_hints, read_document, version_hint, write_document,
)
from MaRDMO.exchange.provenance import PROVENANCE
from MaRDMO.exchange.layout import layout
from MaRDMO.exchange.schema import json_schema
from tests.db.test_export import DOCUMENTATIONS, compare, export, imported
from tests.support.contract import tagged


@pytest.mark.parametrize('name', DOCUMENTATIONS)
def test_a_documentation_goes_into_the_format_and_back(project, name):
    documentation = imported(project, name)
    document = read_document(documentation)
    if os.environ.get('EXCHANGE_OUT'):
        with open(os.path.join(os.environ['EXCHANGE_OUT'], f'{name}.json'), 'w', encoding='utf-8') as file:
            json.dump(document, file, indent=1, ensure_ascii=False)
    jsonschema.validate(document, json_schema(documentation.catalog))
    assert check_document(document, documentation.catalog) == []
    copy = project(document['catalog'])
    write_document(copy, document)
    assert read_document(copy) == tagged(document)


@pytest.mark.parametrize('name', DOCUMENTATIONS)
def test_the_ids_of_the_pages_have_the_texts_of_the_interview(project, name):
    '''"new item" for an item of the project's own, a publication's identifier for one selected by it.

    The items of the project's own: the texts of the portal's items differ
    in projects exported before the source tags (#226).
    '''
    def page_ids(documentation):
        uris = {section.id_field.uri for section in layout(documentation.catalog).values()}
        return {(uri, identifier): text for uri, identifier, text in documentation.values.filter(
            attribute__uri__in=uris, set_prefix='', snapshot=None, external_id__startswith='user:',
        ).values_list('attribute__uri', 'external_id', 'text')}
    documentation = imported(project, name)
    copy = project(catalog_of(documentation.catalog).name)
    write_document(copy, read_document(documentation))
    original, written = page_ids(documentation), page_ids(copy)
    assert original.keys() == written.keys()
    # "not found": stored before #226
    assert {key: text for key, text in written.items() if original[key] != 'not found'} == {
        key: text for key, text in original.items() if text != 'not found'}


@pytest.mark.parametrize('name', DOCUMENTATIONS)
def test_the_copy_exports_as_the_documentation(project, portal, name):
    '''MaRDMO reads the same from the written document: the export is the stored one.'''
    portal(f'export_{name}')
    copy = project(catalog_of(imported(project, name).catalog).name)
    write_document(copy, read_document(imported(project, name)))
    compare(name, export(copy))


def handwritten():
    '''A model with a formulation and a quantity of its own, and a portal quantity, as a program writes it.'''
    return {
        'format': FORMAT,
        'catalog': 'mardmo-model-catalog',
        'items': [
            {'id': 'model', 'section': 'Mathematical Model',
             'answers': {'Name': 'logistic growth model', 'Description': 'model of a growing population',
                         'Properties': ['is-deterministic']},
             'blocks': {'model-to-formulation': [
                 {'MM2MF': 'contains-governing-equation', 'MFRelatant': ['equation']}]}},
            {'id': 'equation', 'section': 'Mathematical Formulation',
             'answers': {'Name': 'logistic equation', 'Description': 'growth limited by a capacity',
                         'Formula': [r'\frac{dN}{dt} = r N \left(1 - \frac{N}{K}\right)']},
             'blocks': {'element': [
                 {'Element Symbol': 'N',
                  'Element Quantity': {'id': 'mardi:Q6673795', 'text': 'total population size (countable quantity)'}},
                 {'Element Symbol': 'K', 'Element Quantity': 'capacity'}]}},
            {'id': 'capacity', 'section': 'Quantity',
             'answers': {'Name': 'carrying capacity', 'Description': 'largest population the environment holds',
                         'QorQK': 'quantity'}},
        ],
    }


def test_a_handwritten_document_gets_ids_and_texts(project):
    documentation = project('mardmo-model-catalog')
    document = handwritten()
    jsonschema.validate(document, json_schema(documentation.catalog))
    renamed = write_document(documentation, document)
    assert set(renamed) == {'model', 'equation', 'capacity'} and all(map(is_user_id, renamed.values()))
    model, equation, _ = read_document(documentation)['items']
    # The page of an item of its own: "new item", as in the interview
    assert set(documentation.values.filter(external_id__in=renamed.values(), attribute__uri__endswith='/id',
                                           set_prefix='').values_list('text', flat=True)) == {'new item'}
    assert model['id'] == renamed['model'] and model['answers']['Properties'] == ['is-deterministic']
    # A reference without text gets the text of its item
    assert model['blocks']['model-to-formulation'][0]['MFRelatant'] == [
        {'id': renamed['equation'], 'text': 'logistic equation (growth limited by a capacity) [project]'}]
    assert [row['Element Quantity']['id'] for row in equation['blocks']['element']] == [
        'mardi:Q6673795', renamed['capacity']]
    # The tabs get their names
    tabs = documentation.values.filter(attribute__uri=f'{BASE_URI}domain/quantity', set_prefix='')
    assert list(tabs.values_list('text', flat=True)) == ['QQK1']


def test_what_keeps_a_document_from_being_written(project):
    documentation = project('mardmo-model-catalog')
    document = handwritten()
    model, equation = document['items'][0], document['items'][1]
    model['answers'].update({'Name': ['one', 'two'], 'Colour': 'blue', 'Properties': ['is-blue']})
    model['blocks']['model-to-formulation'][0]['MFRelatant'] = ['nowhere']
    equation['blocks']['element'][0]['Element Quantity'] = 'mardi:Q6673795'
    document['items'].append({'id': 'capacity', 'section': 'Algorithm'})
    assert check_document(document, documentation.catalog) == [
        "item 1 (model): Mathematical Model has no question 'Colour'",
        "item 4 (capacity): no section 'Algorithm' in the catalog",
        'item model, Name: one answer, not a list',
        "item model, Properties: no option 'is-blue'",
        "item model, MFRelatant: 'nowhere' is no item of the document",
        "item equation, Element Quantity: 'mardi:Q6673795' is no item of the document and has no text",
    ]
    with pytest.raises(DocumentError):
        write_document(documentation, document)
    assert not documentation.values.exists()


def test_a_document_says_its_questionnaire_series_and_another_one_is_a_hint(project):
    '''Read: the series of this MaRDMO; written: any series, a hint only where it differs (#358).'''
    documentation = project('mardmo-model-catalog')
    document = handwritten()
    assert version_hint(document) is None
    assert version_hint({**document, VERSION: QUESTIONNAIRE}) is None
    older = {**document, VERSION: '1.9'}
    assert version_hint(older).startswith('The document was written for MaRDMO-Questionnaire 1.9.x')
    jsonschema.validate(older, json_schema(documentation.catalog))
    assert check_document(older, documentation.catalog) == []
    write_document(documentation, older)
    assert read_document(documentation)[VERSION] == QUESTIONNAIRE
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate({**document, VERSION: 'two'}, json_schema(documentation.catalog))


def with_provenance(claims):
    return {**handwritten(), PROVENANCE: {'producer': {'name': 'test', 'version': '1'},
                                          'date': '2026-12-23T18:30:00+01:00', 'claims': claims}}


def test_a_document_may_say_where_its_answers_come_from(project):
    '''The provenance is optional and checked for its form; claims that name nothing are hints (#359).'''
    documentation = project('mardmo-model-catalog')
    document = with_provenance([
        {'item': 'model', 'key': 'Name', 'basis': 'stated',
         'evidence': {'page': 1, 'locator': 'Section 2', 'quote': 'the logistic model'}, 'verified': True},
        {'item': 'model', 'key': 'model-to-formulation', 'row': 1, 'basis': 'inferred', 'reason': 'solved'},
        {'item': 'equation', 'key': 'element', 'row': 2, 'basis': 'stated', 'evidence': {'locator': 'Eq. (1)'}},
        {'item': 'capacity', 'key': 'id', 'basis': 'external'},
    ])
    jsonschema.validate(document, json_schema(documentation.catalog))
    assert check_document(document, documentation.catalog) == []
    assert provenance_hints(document, documentation.catalog) == []
    assert provenance_hints(handwritten(), documentation.catalog) == []


def test_claims_that_name_no_answer_of_the_document_are_hints(project):
    documentation = project('mardmo-model-catalog')
    document = with_provenance([
        {'item': 'nowhere', 'key': 'Name', 'basis': 'external'},
        {'item': 'model', 'key': 'Colour', 'basis': 'external'},
        {'item': 'model', 'key': 'Name', 'row': 1, 'basis': 'external'},
        {'item': 'model', 'key': 'model-to-formulation', 'basis': 'external'},
        {'item': 'equation', 'key': 'element', 'row': 3, 'basis': 'external'},
        {'item': 'capacity', 'key': 'id', 'row': 1, 'basis': 'external'},
    ])
    assert check_document(document, documentation.catalog) == []
    assert provenance_hints(document, documentation.catalog) == [
        'Claim 1 of the provenance (nowhere, Name) is about no item of the document.',
        "Claim 2 of the provenance (model, Colour): Mathematical Model has no question or block 'Colour'.",
        'Claim 3 of the provenance (model, Name): Name has no rows.',
        'Claim 4 of the provenance (model, model-to-formulation): which row of model-to-formulation is not said.',
        'Claim 5 of the provenance (equation, element): element has 2 rows, not 3.',
        'Claim 6 of the provenance (capacity, id): a row of the ID.',
    ]


def test_a_provenance_of_the_wrong_form_keeps_a_document_from_being_written(project):
    documentation = project('mardmo-model-catalog')
    document = with_provenance([{'item': 'model', 'key': 'Name', 'basis': 'guessed'}])
    assert check_document(document, documentation.catalog) == [
        "provenance, claim 1: basis 'guessed' is not one of stated, inferred, external"]
    assert provenance_hints(document, documentation.catalog) == []
    with pytest.raises(DocumentError):
        write_document(documentation, document)


def test_a_document_is_written_only_into_an_empty_project_of_its_catalog(project):
    documentation = project('mardmo-model-catalog')
    write_document(documentation, handwritten())
    with pytest.raises(DocumentError, match='has answers already'):
        write_document(documentation, handwritten())
    with pytest.raises(DocumentError, match='catalog is'):
        write_document(project('mardmo-algorithm-catalog'), handwritten())


@pytest.mark.parametrize('name', ['mardmo-model-catalog', 'mardmo-model-basics-catalog',
                                  'mardmo-algorithm-catalog', 'mardmo-interdisciplinary-workflow-catalog'])
def test_every_catalog_has_a_schema(db, name):
    jsonschema.Draft202012Validator.check_schema(json_schema(Catalog.objects.get(uri__endswith=name)))
