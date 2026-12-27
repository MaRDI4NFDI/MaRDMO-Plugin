'''claims.merge_identical: every statement of an export once (#284).'''
from MaRDMO.export.payload.claims import merge_identical

SPECIALIZED_BY, ASSUMES, ROLE, SYMBOL, ISSN = 'P1684', 'P1674', 'P10', 'P11', 'P24'
PROPERTIES = {'specialized by': SPECIALIZED_BY, 'assumes': ASSUMES, 'object has role': ROLE,
              'symbol represents': SYMBOL, 'ISSN': ISSN}
URL = 'https://portal.example.org/w/rest.php/wikibase/v1/entities/items/Item0000000001/statements'


def qualifier(prop, value):
    return {'property': {'id': prop, 'data_type': 'wikibase-item'}, 'value': {'type': 'value', 'content': value}}


def relation(value, *qualifiers, url=URL, prop=SPECIALIZED_BY):
    return {'id': '', 'url': url, 'payload': {'statement': {
        'property': {'id': prop, 'data_type': 'wikibase-item'}, 'value': {'type': 'value', 'content': value},
        'qualifiers': list(qualifiers)}}}


def new_item(*statements):
    return {'id': '', 'label': 'A', 'statements': [list(statement) for statement in statements]}


def test_the_same_statement_of_a_new_item_is_kept_once():
    dictionary = {'Item0000000001': new_item([SPECIALIZED_BY, 'wikibase-item', 'Item0000000002', []],
                                             [SPECIALIZED_BY, 'wikibase-item', 'Item0000000002', []],
                                             [ISSN, 'external-id', '2475-9066'],
                                             [ISSN, 'external-id', '2475-9066'])}
    merge_identical(dictionary, PROPERTIES)
    assert dictionary['Item0000000001']['statements'] == [[SPECIALIZED_BY, 'wikibase-item', 'Item0000000002', []],
                                                          [ISSN, 'external-id', '2475-9066']]


def test_other_assumptions_are_joined_in_one_statement():
    shared = [qualifier(ASSUMES, 'Item0000000003')]
    dictionary = {'Item0000000001': new_item([SPECIALIZED_BY, 'wikibase-item', 'Item0000000002', shared],
                                             [SPECIALIZED_BY, 'wikibase-item', 'Item0000000002',
                                              [qualifier(ASSUMES, 'Item0000000004'), qualifier(ASSUMES, 'Item0000000003')]])}
    merge_identical(dictionary, PROPERTIES)
    assert dictionary['Item0000000001']['statements'] == [
        [SPECIALIZED_BY, 'wikibase-item', 'Item0000000002',
         [qualifier(ASSUMES, 'Item0000000003'), qualifier(ASSUMES, 'Item0000000004')]]]
    # A qualifier list given to several statements is not changed
    assert shared == [qualifier(ASSUMES, 'Item0000000003')]


def test_another_meaning_is_another_statement():
    statements = [[SPECIALIZED_BY, 'wikibase-item', 'Item0000000002', []],
                  [SPECIALIZED_BY, 'wikibase-item', 'Item0000000002', [qualifier(ROLE, 'Q5')]],
                  [SPECIALIZED_BY, 'wikibase-item', 'Item0000000002', [qualifier(ROLE, 'Q6')]],
                  ['P5', 'math', 'p', [qualifier(SYMBOL, 'Item0000000007')]],
                  ['P5', 'math', 'p', [qualifier(SYMBOL, 'Item0000000008')]]]
    dictionary = {'Item0000000001': new_item(*statements)}
    merge_identical(dictionary, PROPERTIES)
    assert dictionary['Item0000000001']['statements'] == statements


def test_the_same_statement_on_an_existing_item_is_posted_once():
    dictionary = {'Item0000000001': {'id': 'Q1'}, 'Item0000000002': {'id': 'Q2'},
                  'RELATION0': relation('Item0000000002', qualifier(ASSUMES, 'Item0000000003')),
                  'RELATION1': relation('Item0000000002', url=URL.replace('Item0000000001', 'Item0000000002')),
                  'RELATION2': relation('Item0000000002', qualifier(ASSUMES, 'Item0000000004')),
                  'RELATION3': relation('Item0000000002', qualifier(ROLE, 'Q5'))}
    merge_identical(dictionary, PROPERTIES)
    assert sorted(key for key in dictionary if key.startswith('RELATION')) == ['RELATION0', 'RELATION1', 'RELATION3']
    assert dictionary['RELATION0']['payload']['statement']['qualifiers'] == [
        qualifier(ASSUMES, 'Item0000000003'), qualifier(ASSUMES, 'Item0000000004')]


def test_a_statement_from_two_tabs_keeps_both_origins():
    '''"A specializes C" on A's tab and "C specialized by A" on C's tab: one statement from both tabs (#241).'''
    on_a = {'tab': ['model', 0], 'row': {'field': 'IntraClassElement', 'relation': 'IntraClassRelation', 'set': 1,
                                          'item': 0, 'qualifiers': []}}
    on_c = {'tab': ['model', 2], 'row': {'field': 'IntraClassElement', 'relation': 'IntraClassRelation', 'set': 0,
                                          'item': 0, 'qualifiers': []}}
    dictionary = {'Item0000000001': {'id': 'Q1'}, 'Item0000000002': {'id': 'Q2'},
                  'RELATION0': {**relation('Item0000000002'), 'origin': [on_a]},
                  'RELATION1': {**relation('Item0000000002'), 'origin': [on_c]},
                  'RELATION2': {**relation('Item0000000002'), 'origin': [on_a]}}
    merge_identical(dictionary, PROPERTIES)
    assert [key for key in dictionary if key.startswith('RELATION')] == ['RELATION0']
    assert dictionary['RELATION0']['origin'] == [on_a, on_c]
