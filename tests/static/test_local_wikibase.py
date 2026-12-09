'''The vocabulary snapshot of the local MaRDI Wikibase matches MaRDMO's vocabulary (#242).

The end-to-end tests create MaRDMO's properties and items in a local Wikibase
from tests/data/local_wikibase/vocabulary.json.  A property or item added to
MaRDMO/data/properties.json or items.json needs it there too: run
``python -m tools.local_wikibase.snapshot``.
'''
import json
from pathlib import Path

ROOT = Path(__file__).parents[2]
SNAPSHOT = json.loads((ROOT / 'tests' / 'data' / 'local_wikibase' / 'vocabulary.json').read_text(encoding='utf-8'))


def names(file):
    return set(json.loads((ROOT / 'MaRDMO' / 'data' / file).read_text(encoding='utf-8')))


def test_the_snapshot_has_every_property_and_item():
    assert set(SNAPSHOT['properties']) == names('properties.json')
    assert set(SNAPSHOT['items']) == names('items.json')


def test_every_property_has_a_datatype_and_every_entry_a_label():
    assert all(entry['datatype'] for entry in SNAPSHOT['properties'].values())
    assert all(entry['label'] for kind in ('properties', 'items') for entry in SNAPSHOT[kind].values())


def test_labels_and_descriptions_are_unique_as_wikibase_wants():
    # A property's label is unique; an item's label and description together
    labels = [entry['label'] for entry in SNAPSHOT['properties'].values()]
    pairs = [(entry['label'], entry['description']) for entry in SNAPSHOT['items'].values()]
    assert len(labels) == len(set(labels)) and len(pairs) == len(set(pairs))
