'''The snapshot of MaRDMO's vocabulary for a local MaRDI Wikibase (#242).

The labels, descriptions and datatypes of the properties and items of
``MaRDMO/data/properties.json`` and ``items.json``, as the MaRDI Portal has
them, so that the end-to-end tests create the vocabulary without asking the
portal.  Read-only, about 6 requests.  Run again when the vocabulary
changes (``tests/static/test_local_wikibase.py`` says so)::

    python -m tools.local_wikibase.snapshot

Writes ``tests/data/local_wikibase/vocabulary.json``:
``{"properties": {name: {"label", "description", "datatype"}}, "items": {name: {"label", "description"}}}``.
'''
import json
import time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / 'MaRDMO' / 'data'
SNAPSHOT = ROOT / 'tests' / 'data' / 'local_wikibase' / 'vocabulary.json'
PORTAL_API = 'https://portal.mardi4nfdi.de/w/api.php'
AGENT = 'MaRDMO-tests (https://github.com/MaRDI4NFDI/MaRDMO-Plugin)'


def entities(ids, props):
    '''``{ID: entity}`` of the portal's entities *ids*, 50 per request.'''
    found = {}
    for start in range(0, len(ids), 50):
        time.sleep(1)
        answer = requests.get(PORTAL_API, timeout=60, headers={'User-Agent': AGENT}, params={
            'action': 'wbgetentities', 'ids': '|'.join(ids[start:start + 50]), 'props': props,
            'languages': 'en', 'format': 'json'})
        answer.raise_for_status()
        found.update(answer.json()['entities'])
    return found


def text(entity, kind):
    return entity.get(kind, {}).get('en', {}).get('value', '')


def snapshot():
    '''The vocabulary as the portal has it.'''
    properties = json.loads((DATA / 'properties.json').read_text(encoding='utf-8'))
    items = json.loads((DATA / 'items.json').read_text(encoding='utf-8'))
    portal_properties = entities(sorted(set(properties.values())), 'labels|descriptions|datatype')
    portal_items = entities(sorted(set(items.values())), 'labels|descriptions')
    return {
        'properties': {name: {'label': text(portal_properties[pid], 'labels') or name,
                              'description': text(portal_properties[pid], 'descriptions'),
                              'datatype': portal_properties[pid]['datatype']}
                       for name, pid in sorted(properties.items())},
        'items': {name: {'label': text(portal_items[qid], 'labels') or name,
                         'description': text(portal_items[qid], 'descriptions')}
                  for name, qid in sorted(items.items())},
    }


def main():
    SNAPSHOT.parent.mkdir(parents=True, exist_ok=True)
    SNAPSHOT.write_text(json.dumps(snapshot(), indent=1, ensure_ascii=False) + '\n', encoding='utf-8')
    print(f'wrote {SNAPSHOT.relative_to(ROOT)}')


if __name__ == '__main__':
    main()
