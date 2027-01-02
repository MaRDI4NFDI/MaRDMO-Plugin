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
from MaRDMO.benchmark import _formula_likeness, counts, formula_similarity, lines, similarity
from MaRDMO.core.ids import is_user_id
from MaRDMO.model.symbols import canonical
from MaRDMO.sources.portal import PortalItems
from tests.db.test_export import imported
from tests.db.test_symbols_once import DOCUMENTATIONS


LOOK_UP = services._known  # before the fixture below replaces it


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    '''No portal: no twins, no names (tests that want some set them, :func:`known`).'''
    monkeypatch.setattr('MaRDMO.services._known', lambda documents: ({}, {}, False))


def known(monkeypatch, twins=None, names=None):
    '''The portal answers *twins* and *names* to :func:`MaRDMO.services.score`.'''
    monkeypatch.setattr('MaRDMO.services._known', lambda documents: (twins or {}, names or {}, False))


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
    rows = [(item, row) for item in document['items'] for row in (item.get('blocks') or {}).get('symbols', [])]
    meanings = {}
    for _, row in rows:
        meanings.setdefault(canonical(row['symbol']), set()).add(str(row['quantity']))
    seen = set()
    for item, row in rows:
        symbol = canonical(row['symbol'])
        if len(meanings[symbol]) == 1 and symbol in seen:
            item['blocks']['symbols'].remove(row)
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
    assert sum(len(item.get('blocks', {}).get('symbols', [])) for item in reduced['items']) < sum(
        len(item.get('blocks', {}).get('symbols', [])) for item in document['items'])
    assert services.score(reduced, document)['symbols']['f1'] == 1.0


def test_a_missing_item(truth):
    document = truth('white_2006')
    extraction = copy.deepcopy(document)
    gone = next(item for item in extraction['items'] if item['section'] == 'quantity' and is_user_id(item['id']))
    extraction['items'].remove(gone)
    result = services.score(extraction, document)
    assert result['missing'] == [gone['id']] and result['extra'] == []
    quantities = result['items']['sections']['quantity']
    assert (quantities['correct'], quantities['extracted'], quantities['expected']) == (
        quantities['expected'] - 1, quantities['expected'] - 1, quantities['expected'])
    # Its facts are missing too; the references to it (and the symbols that stand for it) are still right
    assert result['facts']['total']['recall'] < 1.0 and result['facts']['total']['precision'] == 1.0
    assert result['symbols']['f1'] == 1.0


def test_a_wrong_property(truth):
    document = truth('white_2006')
    extraction = copy.deepcopy(document)
    model = next(item for item in extraction['items'] if item['section'] == 'mathematical-model')
    model['answers']['properties'] = ['is-stochastic' if value == 'is-deterministic' else value
                                      for value in model['answers']['properties']]
    properties = services.score(extraction, document)['facts']['keys']['properties']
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
    model = next(item for item in extraction['items'] if item['section'] == 'mathematical-model')
    row = model['blocks']['model-to-formula'][0]
    row['relation'] = 'contains-boundary-condition'
    relations = services.score(extraction, document)['facts']['keys']['model-to-formula']
    assert relations['expected'] - relations['correct'] == len(row['items'])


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
    return any(str(row.get('quantity')).find(identifier) >= 0
               for item in document['items'] for row in (item.get('blocks') or {}).get('symbols', []))


def renamed_quantity(document):
    '''The truth, an extraction with one of its quantities under another ID and name, and that quantity's ID.'''
    quantity = next(item for item in document['items'] if item['section'] == 'quantity'
                    and is_user_id(item['id']) and stands_for(document, item['id']))
    extraction = json.loads(json.dumps(document).replace(json.dumps(quantity['id']), json.dumps('my quantity')))
    next(item for item in extraction['items'] if item['id'] == 'my quantity')['answers']['name'] = 'xyz'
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


# The rules of the hand judgment (2026-12-12)

def test_a_wikidata_item_is_its_portal_twin(truth, monkeypatch):
    document = truth('white_2006')
    extraction = json.loads(json.dumps(document).replace('"mardi:Q6673795"', '"wikidata:Q1"'))
    known(monkeypatch, twins={'wikidata:Q1': 'mardi:Q6673795'})
    result = services.score(extraction, document)
    assert next(match for match in result['matches'] if match['truth'] == 'mardi:Q6673795')['by'] == 'twin'
    assert perfect(result) and result['reuse']['reused'] == result['reuse']['portal']


def test_an_item_entered_by_its_id_has_its_name_from_the_portal(truth, monkeypatch):
    document = truth('mendez_2022')
    publication = next(item for item in document['items'] if item['section'] == 'publication')
    extraction = copy.deepcopy(document)
    for item in extraction['items']:
        if item['id'] == publication['id']:
            item['id'], item['answers'] = 'mardi:Q1', {}   # the preprint of the article, by its ID only
    extraction = json.loads(json.dumps(extraction).replace(json.dumps(publication['id']), '"mardi:Q1"'))
    known(monkeypatch, names={'mardi:Q1': publication['answers']['name']})
    result = services.score(extraction, document)
    assert next(match for match in result['matches'] if match['truth'] == publication['id'])['by'] == 'name'
    assert result['items']['total']['f1'] == 1.0


def optional(result):
    return {match['truth'] for match in result['matches'] if match['optional']}


@pytest.mark.parametrize('name', ['mendez_2022', 'tsoularis_2001'])
def test_optional_items_count_for_nothing(truth, name):
    document = truth(name)
    left_out = optional(services.score(document, document))
    assert left_out, 'the documentation has optional items'
    extraction = {**document, 'items': [item for item in document['items'] if item['id'] not in left_out]}
    result = services.score(extraction, document)
    assert result['items']['total']['f1'] == 1.0 and result['facts']['total']['f1'] == 1.0
    assert result['optional'] == {'expected': len(left_out), 'found': 0} and result['missing'] == []


def test_a_model_of_another_name_is_matched_by_its_links(truth):
    document = truth('white_2006')
    extraction = copy.deepcopy(document)
    model = next(item for item in extraction['items'] if item['section'] == 'mathematical-model')
    model['answers']['name'], model['id'] = 'xyz', 'my model'
    extraction = json.loads(json.dumps(extraction).replace(json.dumps(model['id']), '"my model"'))
    extraction = json.loads(json.dumps(extraction).replace(
        json.dumps(next(item['id'] for item in document['items'] if item['section'] == 'mathematical-model')),
        '"my model"'))
    result = services.score(extraction, document)
    assert next(match for match in result['matches'] if match['extraction'] == 'my model')['by'] == 'link'
    assert result['items']['total']['f1'] == 1.0


def formula(item):
    '''The (first) formula of *item*.'''
    entry = item['answers']['defining-formulas']
    return entry[0] if isinstance(entry, list) else entry


def test_formulations_written_as_one_are_found_by_their_parts(truth):
    document = truth('mendez_2022')
    first, second = (item for item in document['items'] if item['section'] == 'formula'
                     and 'initial' in item['answers']['name'])
    extraction = copy.deepcopy(document)
    merged = next(item for item in extraction['items'] if item['id'] == first['id'])
    merged['answers']['defining-formulas'] = f"{formula(first)}, \\quad {formula(second)}"
    extraction['items'] = [item for item in extraction['items'] if item['id'] != second['id']]
    extraction = json.loads(json.dumps(extraction).replace(json.dumps(second['id']), json.dumps(first['id'])))
    result = services.score(extraction, document)
    assert next(match for match in result['matches'] if match['truth'] == second['id'])['by'] == 'part'
    assert result['items']['total']['recall'] == 1.0 and result['items']['total']['precision'] == 1.0


def test_a_definition_may_stand_in_a_formulation(truth):
    document = truth('tsoularis_2001')
    quantity = next(item for item in document['items'] if item['section'] == 'quantity'
                    and item['answers'].get('defining-formulas'))
    extraction = copy.deepcopy(document)
    mine = next(item for item in extraction['items'] if item['id'] == quantity['id'])
    defining = formula(mine)
    del mine['answers']['defining-formulas']
    mine.get('blocks', {}).pop('symbols', None)
    extraction['items'].append({'id': 'my definition', 'section': 'formula',
                                'answers': {'name': 'definition', 'defining-formulas': defining.replace('\\equiv', '=')}})
    result = services.score(extraction, document)
    assert result['neutral']['my definition'] == 'definition'
    assert result['items']['total']['f1'] == 1.0 and result['symbols']['f1'] == 1.0


def test_only_properties_the_truth_has_or_contradicts_count(truth):
    document = truth('white_2006')
    extraction = copy.deepcopy(document)
    model = next(item for item in extraction['items'] if item['section'] == 'mathematical-model')
    model['answers']['properties'] = []
    # A property of which the truth says nothing, neither it nor its opposite
    other = next(item for item in extraction['items'] if item is not model and item['answers'].get('properties')
                 and not {'is-space-continuous', 'is-space-discrete'} & set(item['answers']['properties']))
    other['answers']['properties'] = [*other['answers']['properties'], 'is-space-continuous']
    result = services.score(extraction, document)
    assert 'properties' not in result['facts']['keys'] or result['facts']['keys']['properties']['f1'] == 1.0
    assert result['facts']['total']['f1'] == 1.0


def test_relations_of_one_kind_count_where_both_have_them(truth):
    document = truth('tsoularis_2001')
    extraction = copy.deepcopy(document)
    for item in extraction['items']:
        item.get('blocks', {}).pop('model-to-model', None)
    extraction['items'].append(copy.deepcopy(next(item for item in extraction['items']
                                                  if item['section'] == 'mathematical-model')))
    result = services.score(extraction, document)
    assert result['facts']['total']['f1'] == 1.0


def test_a_portal_item_for_an_own_item_of_the_truth_is_doubtful(truth):
    document = truth('white_2006')
    extraction, identifier = renamed_quantity(document)
    extraction = json.loads(json.dumps(extraction).replace('"my quantity"', '"mardi:Q1"'))
    result = services.score(extraction, document)
    assert result['reuse']['doubtful'] == [{'truth': identifier, 'extraction': 'mardi:Q1', 'by': 'symbol'}]


def test_short_lines_of_formulas():
    assert lines(r'\begin{align} a &= b \\ c &= d \end{align}') == ['a = b', 'c = d']
    assert lines(r'T(0) = T_0, \quad C(0) = C_0') == ['T(0) = T_0', 'C(0) = C_0']
    assert lines(r'\beta(t) \equiv \begin{cases} a, & t < 1 \\ b, & t \geq 1 \end{cases}') == [
        r'\beta(t) = \begin{cases} a, t < 1 \\ b, t \geq 1 \end{cases}']


def test_the_portal_is_asked_for_twins_and_names(monkeypatch):
    asked = {}

    def find(wikidata_qids=()):
        asked['twins'] = list(wikidata_qids)
        return PortalItems(by_wikidata={'Q1': 'Q78652', 'Q2': None})

    def labels(qids):
        asked['names'] = sorted(qids)
        return {'Q78652': ('climatology', 'study of climate'), 'Q5': ('A paper', '')}

    monkeypatch.setattr('MaRDMO.services.find_portal_items', find)
    monkeypatch.setattr('MaRDMO.services.portal_labels', labels)
    documents = ({'items': [{'id': 'wikidata:Q1', 'section': 'academic-discipline'},
                            {'id': 'mardi:Q5', 'section': 'publication', 'answers': {}}]},
                 {'items': [{'id': 'wikidata:Q2', 'section': 'academic-discipline', 'answers': {'name': 'x'}},
                            {'id': 'user:a', 'section': 'computational-task', 'blocks': {'b': [{'r': 'wikidata:Q3'}]}}]})
    twins, names, failed = LOOK_UP(documents)
    assert asked == {'twins': ['wikidata:Q1', 'wikidata:Q2', 'wikidata:Q3'], 'names': ['Q5', 'Q78652']}
    assert twins == {'wikidata:Q1': 'mardi:Q78652'} and not failed
    assert names == {'mardi:Q78652': 'climatology', 'mardi:Q5': 'A paper'}


def test_a_formula_goes_before_a_name(truth):
    '''An equation named like the solution of the truth is still the equation (formulas before names).'''
    document = truth('tsoularis_2001')
    extraction = renamed(document)
    ode, solution = (next(number for number, item in enumerate(document['items'])
                          if item['answers'].get('name') == name)
                     for name in ('Richards growth ODE', 'Richards growth equation'))
    mine = extraction['items'][ode]
    mine['answers']['name'] = 'Richards growth equation'
    mine['answers']['defining-formulas'] = [f'{formula(mine)} \\quad t > 0']
    extraction['items'][solution]['answers']['name'] = 'solution of the Richards equation'
    result = services.score(extraction, document)
    pairs = {match['truth']: (match['extraction'], match['by']) for match in result['matches']}
    assert pairs[document['items'][ode]['id']] == (mine['id'], 'formula')
    assert pairs[document['items'][solution]['id']] == (extraction['items'][solution]['id'], 'formula')


def test_short_formulas_are_alike_only_when_nearly_the_same():
    assert _formula_likeness('a > 0', 'r > 0') == 0.0 and _formula_likeness('a > 0', 'a>0') == 1.0
    assert 0.6 < _formula_likeness('\\frac{dN}{dt} = r N', '\\frac{dN}{dt} = r N (1 - N)') < 0.85
    assert _formula_likeness('s + i = k', '\\begin{cases} r \\to \\infty \\\\ s + i = k \\end{cases}') > 0.6
