'''The form of a document's provenance (#359): what check_provenance and the schema accept.

The schema and :func:`~MaRDMO.exchange.provenance.check_provenance` say the
same: every provenance the check accepts matches the schema, every one it
refuses does not.
'''
import copy

import jsonschema
import pytest

from MaRDMO.exchange.provenance import PROVENANCE, QUOTE_LIMIT, check_provenance, provenance_schema


def provenance():
    return {
        'producer': {'name': 'mardmo-llm', 'version': '0.3.0', 'model': 'zib/konrad-1x', 'guide': '0.5.0'},
        'date': '2026-12-23T18:30:00Z',
        'claims': [
            {'item': 'm1', 'key': 'Name', 'basis': 'stated',
             'evidence': {'page': 1, 'locator': 'Abstract', 'quote': 'a logistic model'}, 'verified': True},
            {'item': 'm1', 'key': 'model-to-formulation', 'row': 1, 'basis': 'inferred',
             'reason': 'the paper solves this equation for the model'},
            {'item': 'q1', 'key': 'id', 'basis': 'external'},
        ],
    }


def checked(value):
    '''The problems of *value* as the provenance of a document, after asserting that the schema agrees.'''
    problems = check_provenance({PROVENANCE: value})
    valid = jsonschema.Draft202012Validator(provenance_schema()).is_valid(value)
    assert valid == (not problems), (problems, valid)
    return problems


def test_a_document_without_provenance_has_no_problems():
    assert check_provenance({'items': []}) == []


def test_a_complete_provenance_and_a_minimal_one_are_right():
    assert checked(provenance()) == []
    assert checked({'producer': {'name': 'script', 'version': '1'}}) == []


def change(path, value=None, remove=False):
    '''The example provenance with the key at *path* set to *value* (or removed).'''
    data = copy.deepcopy(provenance())
    target = data
    for key in path[:-1]:
        target = target[key]
    if remove:
        del target[path[-1]]
    else:
        target[path[-1]] = value
    return data


@pytest.mark.parametrize('data, problem', [
    ('everything', 'provenance: not an object'),
    (change(['producer'], remove=True), 'provenance: no producer'),
    (change(['producer', 'version'], remove=True), 'provenance: the producer has no version'),
    (change(['producer', 'model'], 3), "provenance: the producer's model is not a text"),
    (change(['date'], '2026-12-23'), "provenance: date '2026-12-23' is no ISO 8601 date with time"),
    (change(['colour'], 'blue'), "provenance: unknown key 'colour'"),
    (change(['claims'], {}), 'provenance: claims is not a list'),
    (change(['claims', 0, 'basis'], 'guessed'),
     "provenance, claim 1: basis 'guessed' is not one of stated, inferred, external"),
    (change(['claims', 0, 'evidence'], remove=True),
     'provenance, claim 1: a stated claim needs evidence (page, locator, quote)'),
    (change(['claims', 0, 'evidence', 'page'], 0), 'provenance, claim 1: evidence: page 0 is no number from 1'),
    (change(['claims', 0, 'evidence', 'quote'], 'x' * (QUOTE_LIMIT + 1)),
     f'provenance, claim 1: evidence: the quote is longer than {QUOTE_LIMIT} characters'),
    (change(['claims', 0, 'verified'], 'yes'), 'provenance, claim 1: verified is not true or false'),
    (change(['claims', 0, 'confidence'], 0.9), "provenance, claim 1: unknown key 'confidence'"),
    (change(['claims', 1, 'reason'], remove=True), 'provenance, claim 2: an inferred claim needs a reason'),
    (change(['claims', 1, 'row'], 0), 'provenance, claim 2: row 0 is no number from 1'),
    (change(['claims', 2, 'item'], remove=True), 'provenance, claim 3: no item'),
])
def test_what_is_wrong_with_a_provenance(data, problem):
    assert checked(data) == [problem]
