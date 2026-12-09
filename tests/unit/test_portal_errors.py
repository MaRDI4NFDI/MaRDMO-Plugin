'''What the user reads when the MaRDI Portal rejects a request of the export (``export.portal_errors``).'''
import json

import pytest
import requests

from MaRDMO.core.config import get_properties
from MaRDMO.export.portal_errors import (
    DuplicateOnPortal,
    describe_entry,
    explain_error,
    extract_error_message,
    handle_policy_violation,
    item_label,
    short_value,
)


def prop(name):
    return get_properties()[name]


def response(status, body=None, text=None):
    '''A response of the portal: *body* as JSON, or *text* as it is.'''
    result = requests.Response()
    result.status_code = status
    result._content = (text if body is None else json.dumps(body)).encode()
    return result


@pytest.fixture
def jsons():
    '''A payload: a new item with a statement and a qualifier, an existing one with a new statement.'''
    return {
        'Item0': {'label': 'sso1', 'id': 'Q900', 'class': 'Software', 'payload': {'item': {
            'labels': {'en': 'sso1'}, 'descriptions': {'en': 'a software'},
            'statements': {prop('DOI'): [{
                'property': {'id': prop('DOI')}, 'value': {'content': '10.1000/x y'},
                'qualifiers': [{'property': {'id': prop('URL')}, 'value': {'content': 'https://exa mple.org'}}],
            }]},
        }}},
        'RELATION0': {'url': 'https://portal/w/rest.php/wikibase/v1/entities/items/Q42/statements',
                      'payload': {'statement': {'property': {'id': prop('uses')}, 'value': {'content': 'Item0'}}}},
        'ALIAS0': {'url': 'https://portal/w/rest.php/wikibase/v1/entities/items/Item0/aliases/en',
                   'payload': {'aliases': ['s1', 's2']}},
        'Q42': {'label': 'heat equation'},
    }


def invalid(path):
    return RuntimeError(f"Invalid value at '{path}'")


# --- explain_error ---------------------------------------------------------------------------

def test_a_rejected_statement_of_a_new_item_is_named(jsons):
    message = str(explain_error('Item0', jsons, invalid(f'/item/statements/{prop("DOI")}/0/value/content')))
    assert "the value '10.1000/x y' for \"DOI\" of the new item 'sso1'" in message


def test_a_rejected_qualifier_is_named_with_its_statement(jsons):
    path = f'/item/statements/{prop("DOI")}/0/qualifiers/0/value/content'
    message = str(explain_error('Item0', jsons, invalid(path)))
    assert "for \"DOI, qualifier URL\" of the new item 'sso1'" in message
    assert "'https://exa mple.org'" in message


@pytest.mark.parametrize('part, field', [('labels', 'label'), ('descriptions', 'description')])
def test_a_rejected_label_or_description_is_named(jsons, part, field):
    message = str(explain_error('Item0', jsons, invalid(f'/item/{part}/en')))
    assert f'for "{field}" of the new item' in message


def test_a_rejected_statement_on_an_existing_item_names_that_item(jsons):
    message = str(explain_error('RELATION0', jsons, invalid('/statement/value/content')))
    # The value is the new item, named by its label
    assert "the value 'sso1' for \"uses\" of the existing item 'heat equation'" in message


def test_an_empty_value_is_left_out(jsons):
    jsons['Item0']['payload']['item']['statements'][prop('DOI')][0]['value']['content'] = ''
    message = str(explain_error('Item0', jsons, invalid(f'/item/statements/{prop("DOI")}/0/value/content')))
    assert message.startswith('The MaRDI Portal rejected the value for "DOI"')


@pytest.mark.parametrize('key, path', [
    ('Item0', '/item/sitelinks/enwiki'),            # a part MaRDMO does not send
    ('Item0', '/item/statements/P1/0/value/content'),  # a statement the payload does not have
    ('RELATION0', '/item/labels/en'),               # a path of another kind of request
])
def test_a_path_that_does_not_fit_gives_the_portal_message(jsons, key, path):
    message = str(explain_error(key, jsons, invalid(path)))
    assert message.endswith(f"Invalid value at '{path}'")
    assert message.startswith('Error ')


def test_another_error_is_described_with_the_portal_message(jsons):
    assert str(explain_error('Item0', jsons, RuntimeError('timeout'))) == "Error creating item 'sso1': timeout"


# --- describe_entry, item_label, short_value ----------------------------------------------

def test_entries_are_described_by_labels_not_keys(jsons):
    assert str(describe_entry('ALIAS0', jsons)) == "Error adding alias 's1, s2' to 'sso1'"
    assert str(describe_entry('RELATION0', jsons)) == \
        "Error adding statement 'uses' to 'heat equation' (value: 'sso1')"


def test_an_item_is_named_by_its_key_or_its_qid(jsons):
    assert item_label({'url': '.../items/Item0/statements'}, jsons) == 'sso1'
    assert item_label({'url': '.../items/Q900/statements'}, jsons) == 'sso1'      # created: by its QID
    assert item_label({'url': '.../items/Q7/statements'}, jsons) == 'Q7'


@pytest.mark.parametrize('value, short', [
    ({'text': 'a\n  monolingual   text', 'language': 'en'}, 'a monolingual text'),
    ({'amount': '+8', 'unit': '1'}, '+8'),
    ({'time': '+2026-12-09T00:00:00Z'}, '+2026-12-09T00:00:00Z'),
    ('x' * 61, 'x' * 57 + '...'),
    ('x' * 60, 'x' * 60),
    (8, '8'),
])
def test_values_are_shown_short_and_on_one_line(jsons, value, short):
    assert short_value(value, jsons) == short


# --- extract_error_message ------------------------------------------------------------------

@pytest.mark.parametrize('body, message', [
    ({'code': 'invalid-value', 'message': "Invalid value at '/item'"}, "Invalid value at '/item'"),
    ({'error': {'code': 'badtoken', 'info': 'Invalid CSRF token.'}}, 'Invalid CSRF token.'),
    ({'error': {'code': 'badtoken'}}, 'badtoken'),
    ({'error': {}}, 'Unknown error'),
    ({'code': 'resource-not-found', 'context': {'resource_type': 'item'}},
     'resource-not-found (resource_type: item)'),
    ({'code': 'resource-not-found', 'context': 'item'}, 'resource-not-found'),
    ({'unexpected': 1}, "{'unexpected': 1}"),
])
def test_the_portal_message_is_read_from_both_apis(body, message):
    assert extract_error_message(response(400, body)) == message


@pytest.mark.parametrize('text, message', [
    ('<html>Bad Gateway</html>', '<html>Bad Gateway</html>'),
    ('', 'No error details available'),
])
def test_an_answer_that_is_no_json_is_given_as_text(text, message):
    assert extract_error_message(response(502, text=text)) == message


# --- handle_policy_violation ----------------------------------------------------------------

def test_an_item_that_exists_meanwhile_is_a_duplicate(jsons):
    body = {'code': 'data-policy-violation', 'context': {
        'violation': 'item-label-description-duplicate', 'violation_context': {'conflicting_item_id': 'Q77'}}}
    with pytest.raises(DuplicateOnPortal) as raised:
        handle_policy_violation(response(422, body), 'Item0', jsons)
    assert (raised.value.label, raised.value.qid, raised.value.part) == ('sso1', 'Q77', None)


@pytest.mark.parametrize('key, body, reason', [
    ('Item0', {'context': {'violation': 'label-description-same-value'}},
     'label and description must not be identical'),
    # A duplicate statement is no duplicate item
    ('RELATION0', {'context': {'violation': 'item-label-description-duplicate'}},
     'an item with the same label and description already exists'),
    ('Item0', {'message': 'something new', 'context': {'violation': 'unknown'}}, 'something new'),
    ('Item0', {'message': 'no context', 'context': 'text'}, 'no context'),
])
def test_other_violations_stop_with_their_reason(jsons, key, body, reason):
    with pytest.raises(RuntimeError) as raised:
        handle_policy_violation(response(422, body), key, jsons)
    assert not isinstance(raised.value, DuplicateOnPortal)
    assert str(raised.value) == f'The MaRDI Portal rejected the request (HTTP 422): {reason}'


def test_a_violation_without_json_gives_the_text(jsons):
    with pytest.raises(RuntimeError, match=r'\(HTTP 422\): Unprocessable'):
        handle_policy_violation(response(422, text='Unprocessable'), 'Item0', jsons)
