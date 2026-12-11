'''The benchmark scorer (#319): an extraction against a ground truth.

The documentations of real papers are their own perfect extraction: also
with other IDs for their own items (matched by name and formula), and with
each symbol entered once (#179).  Every error made on purpose lowers just
its count.
'''
import copy
import json

import pytest

from MaRDMO import services
from MaRDMO.benchmark import counts, formula_similarity, similarity
from MaRDMO.core.ids import is_user_id
from MaRDMO.model.symbols import canonical
from tests.db.test_export import imported
from tests.db.test_symbols_once import DOCUMENTATIONS


@pytest.fixture
def truth(project):
    '''The documentation *name* as a document.'''
    return lambda name: services.read(imported(project, name))


def perfect(result):
    return all(value['f1'] == 1.0 for value in [result['items']['total'], result['facts']['total'], result['symbols']])


def renamed(document):
    '''*document* with names of its own for its own items, as a program writes them.'''
    names = {item['id']: f'item {number}' for number, item in enumerate(document['items'], 1)
             if is_user_id(item['id'])}
    text = json.dumps(document)
    for old, new in names.items():
        text = text.replace(json.dumps(old), json.dumps(new))
    return json.loads(text)


def once(document):
    '''*document* with each symbol of one quantity entered once (#179).'''
    document = copy.deepcopy(document)
    rows = [(item, row) for item in document['items'] for row in (item.get('blocks') or {}).get('element', [])]
    meanings = {}
    for _, row in rows:
        meanings.setdefault(canonical(row['Element Symbol']), set()).add(str(row['Element Quantity']))
    seen = set()
    for item, row in rows:
        symbol = canonical(row['Element Symbol'])
        if len(meanings[symbol]) == 1 and symbol in seen:
            item['blocks']['element'].remove(row)
        seen.add(symbol)
    return document


@pytest.mark.parametrize('name', DOCUMENTATIONS)
def test_a_documentation_is_its_own_perfect_extraction(truth, name):
    document = truth(name)
    result = services.score(document, document)
    assert perfect(result) and result['texts']['similarity'] == 1.0
    assert result['missing'] == result['extra'] == []
    assert result['reuse']['reused'] == result['reuse']['portal']


@pytest.mark.parametrize('name', DOCUMENTATIONS)
def test_own_items_are_matched_by_name_and_formula(truth, name):
    document = truth(name)
    result = services.score(renamed(document), document)
    assert perfect(result), {key: result[key] for key in ('items', 'symbols')}
    assert {match['by'] for match in result['matches']} <= {'id', 'identifier', 'name', 'formula'}


@pytest.mark.parametrize('name', DOCUMENTATIONS)
def test_a_symbol_entered_once_counts_everywhere(truth, name):
    document = truth(name)
    reduced = once(document)
    assert sum(len(item.get('blocks', {}).get('element', [])) for item in reduced['items']) < sum(
        len(item.get('blocks', {}).get('element', [])) for item in document['items'])
    assert services.score(reduced, document)['symbols']['f1'] == 1.0


def test_a_missing_item(truth):
    document = truth('white_2006')
    extraction = copy.deepcopy(document)
    gone = next(item for item in extraction['items'] if item['section'] == 'Quantity' and is_user_id(item['id']))
    extraction['items'].remove(gone)
    result = services.score(extraction, document)
    assert result['missing'] == [gone['id']] and result['extra'] == []
    quantities = result['items']['sections']['Quantity']
    assert (quantities['correct'], quantities['extracted'], quantities['expected']) == (
        quantities['expected'] - 1, quantities['expected'] - 1, quantities['expected'])
    # Its facts are missing too; the references to it (and the symbols that stand for it) are still right
    assert result['facts']['total']['recall'] < 1.0 and result['facts']['total']['precision'] == 1.0
    assert result['symbols']['f1'] == 1.0


def test_a_wrong_property(truth):
    document = truth('white_2006')
    extraction = copy.deepcopy(document)
    model = next(item for item in extraction['items'] if item['section'] == 'Mathematical Model')
    model['answers']['Properties'] = ['is-stochastic' if value == 'is-deterministic' else value
                                      for value in model['answers']['Properties']]
    properties = services.score(extraction, document)['facts']['keys']['Properties']
    assert properties['expected'] - properties['correct'] == 1
    assert properties['extracted'] - properties['correct'] == 1


def test_a_portal_item_entered_anew(truth):
    document = truth('white_2006')
    extraction = copy.deepcopy(document)
    quantity = next(item for item in extraction['items'] if item['id'] == 'mardi:Q6673795')
    quantity['id'] = 'new quantity'
    result = services.score(extraction, document)
    assert result['reuse']['created'] == 1 and result['reuse']['reused'] == result['reuse']['portal'] - 1
    assert next(match for match in result['matches'] if match['truth'] == 'mardi:Q6673795')['by'] == 'name'


def test_a_relation_of_another_type(truth):
    document = truth('white_2006')
    extraction = copy.deepcopy(document)
    model = next(item for item in extraction['items'] if item['section'] == 'Mathematical Model')
    row = model['blocks']['model-to-formulation'][0]
    row['MM2MF'] = 'contains-boundary-condition'
    relations = services.score(extraction, document)['facts']['keys']['model-to-formulation']
    assert relations['expected'] - relations['correct'] == len(row['MFRelatant'])


def test_an_empty_extraction(truth):
    document = truth('white_2006')
    result = services.score({**document, 'items': []}, document)
    assert result['items']['total']['recall'] == 0 and result['texts']['similarity'] == 0
    assert result['reuse']['missing'] == result['reuse']['portal']


def test_texts_and_formulas_are_alike_or_not():
    assert similarity('Logistic  equation.', 'logistic equation') == 1.0
    assert similarity('logistic equation', 'heat equation') < 0.8
    assert formula_similarity('T_{0} = x', 'T_0 = x') == 1.0
    assert formula_similarity(r'\frac{dN}{dt} = r N', r'\frac{dS}{dt} = r S') < 1.0


def test_the_counts():
    assert counts(3, 4, 6) == {'correct': 3, 'extracted': 4, 'expected': 6, 'precision': 0.75, 'recall': 0.5,
                               'f1': 0.6}
    assert counts(0, 0, 0)['f1'] == 1.0


def test_only_documents_of_one_catalog(truth):
    document = truth('white_2006')
    with pytest.raises(ValueError, match='catalog'):
        services.score({**document, 'catalog': 'mardmo-algorithm-catalog'}, document)


def stands_for(document, identifier):
    '''Whether a symbol row of a formula of *document* stands for the item *identifier*.'''
    return any(str(row.get('Element Quantity')).find(identifier) >= 0
               for item in document['items'] for row in (item.get('blocks') or {}).get('element', []))


def renamed_quantity(document):
    '''The truth, an extraction with one of its quantities under another ID and name, and that quantity's ID.'''
    quantity = next(item for item in document['items'] if item['section'] == 'Quantity'
                    and is_user_id(item['id']) and stands_for(document, item['id']))
    extraction = json.loads(json.dumps(document).replace(json.dumps(quantity['id']), json.dumps('my quantity')))
    next(item for item in extraction['items'] if item['id'] == 'my quantity')['answers']['Name'] = 'xyz'
    return extraction, quantity['id']


def test_a_quantity_of_another_name_is_matched_by_its_symbol(truth):
    document = truth('white_2006')
    extraction, identifier = renamed_quantity(document)
    result = services.score(extraction, document)
    found = next(match for match in result['matches'] if match['truth'] == identifier)
    assert (found['extraction'], found['by']) == ('my quantity', 'symbol') and found['similarity'] < 0.6
    assert result['items']['total']['f1'] == 1.0 and result['symbols']['f1'] == 1.0
    assert result['missing'] == result['extra'] == []


def test_no_symbol_match_without_a_matched_formula(truth):
    document = truth('white_2006')
    extraction, identifier = renamed_quantity(document)
    extraction['items'] = [item for item in extraction['items'] if not stands_for({'items': [item]}, 'my quantity')]
    result = services.score(extraction, document)
    assert identifier in result['missing'] and 'my quantity' in result['extra']
