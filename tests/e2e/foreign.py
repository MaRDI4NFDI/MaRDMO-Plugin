'''Edits of someone else on the portal items a documentation exported (#242, step 3c).

After the first export, someone else edits the documentation's first main item
on the local Wikibase (:func:`edit_as_someone_else`): a statement of a property
MaRDMO does not know, with a qualifier and a reference; a German label and
description and an English alias; and, on a model, a relation MaRDMO knows (it
is *similar to* someone else's model), with a reference, which MaRDMO never
writes.  MaRDMO's round trip must leave all of it as it is
(:func:`unchanged`): the statements with their IDs, values, qualifiers and
references, the label, description and alias.
'''
import time

import requests

from MaRDMO.core.config import get_properties, get_url
from MaRDMO.core.markers import SECTION_MARKERS

from .portal_copies import catalog_key, create, statements

# The property MaRDMO does not know, created once per run
FOREIGN = {}


def rest(path):
    return f"{get_url('mardi', 'uri')}/w/rest.php/wikibase/v1/{path}"


def post(headers, path, body, method='post'):
    '''An edit of someone else through the REST API; once more after an error of the Wikibase itself.

    The local Wikibase now and then answers an edit with 500 "unexpected-error"
    (seen on adding an alias, 2026-12-04); a second try a moment later succeeds.
    '''
    for attempt in range(2):
        answer = requests.request(method, rest(path), json={**body, 'comment': 'someone else (MaRDMO end-to-end tests)'},
                                  headers=headers, timeout=60)
        if answer.status_code < 500 or attempt:
            break
        time.sleep(3)
    assert answer.status_code in (200, 201), f'{path}: {answer.status_code} {answer.text[:300]}'
    return answer.json()


def foreign_property(headers):
    '''A string property MaRDMO does not know (not in its vocabulary).'''
    if 'id' not in FOREIGN:
        FOREIGN['id'] = post(headers, 'entities/properties', {'property': {
            'data_type': 'string', 'labels': {'en': 'note of someone else'},
            'descriptions': {'en': 'a property MaRDMO does not know (end-to-end tests)'}}})['id']
    return FOREIGN['id']


def value(content):
    return {'type': 'value', 'content': content}


def edit_as_someone_else(documentation, qid, headers):
    '''Someone else's edits of the item *qid* of the documentation: what they left on it.

    ``{'statements': {statement ID: statement as the Wikibase has it}, 'label': German label,
    'description': German description, 'alias': English alias}``.
    '''
    note = foreign_property(headers)
    reference = {'parts': [{'property': {'id': note}, 'value': value(f'source of someone else for {qid}')}]}
    made = [post(headers, f'entities/items/{qid}/statements', {'statement': {
        'property': {'id': note}, 'value': value(f'a note of someone else on {qid}'),
        'qualifiers': [{'property': {'id': note}, 'value': value('a qualifier of someone else')}],
        'references': [reference]}})]
    if catalog_key(documentation) == 'model':
        model = create(headers, f'model of someone else {qid}', 'model added on the portal by someone else',
                       statements(SECTION_MARKERS['model']['model']))
        made.append(post(headers, f'entities/items/{qid}/statements', {'statement': {
            'property': {'id': get_properties()['similar to']}, 'value': value(model),
            'references': [reference]}}))
    edits = {'statements': {statement['id']: statement for statement in made},
             'label': f'Bezeichnung von jemand anderem ({qid})',
             'description': f'Beschreibung von jemand anderem ({qid})',
             'alias': f'alias of someone else for {qid}'}
    post(headers, f'entities/items/{qid}/labels/de', {'label': edits['label']}, method='put')
    post(headers, f'entities/items/{qid}/descriptions/de', {'description': edits['description']}, method='put')
    post(headers, f'entities/items/{qid}/aliases/en', {'aliases': [edits['alias']]})
    return edits


def unchanged(qid, edits, headers):
    '''What of someone else's *edits* of *qid* is not on the Wikibase as they left it (empty: nothing).'''
    item = requests.get(rest(f'entities/items/{qid}'), headers=headers, timeout=60).json()
    found = {statement['id']: statement for group in item.get('statements', {}).values() for statement in group}
    changed = [f'statement {sid}: {found.get(sid)} instead of {statement}'
               for sid, statement in edits['statements'].items() if found.get(sid) != statement]
    if item.get('labels', {}).get('de') != edits['label']:
        changed.append(f"German label: {item.get('labels', {}).get('de')!r}")
    if item.get('descriptions', {}).get('de') != edits['description']:
        changed.append(f"German description: {item.get('descriptions', {}).get('de')!r}")
    if edits['alias'] not in item.get('aliases', {}).get('en', []):
        changed.append(f"English aliases: {item.get('aliases', {}).get('en')!r}")
    return changed
