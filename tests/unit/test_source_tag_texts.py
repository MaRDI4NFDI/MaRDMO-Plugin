'''The source tag at the end of an item answer's text (#226): written from the ID, never exported.

``item_text`` writes it, ``retag`` changes it with the ID, ``extract_parts``
reads it (tests/unit/test_ids.py).  A label or description of an exported
item never has it.
'''
import json
from pathlib import Path

import pytest

from MaRDMO.core.ids import TAG_RE, item_text, retag, source_tag
from MaRDMO.export.payload.validation import tagged_texts

GOLDEN = Path(__file__).parents[1] / 'data' / 'golden'


@pytest.mark.parametrize('identifier, tag', [
    ('mardi:Q1', 'mardi'), ('wikidata:Q2', 'wikidata'), ('user:6f1c', 'project'),
    ('not found', None), ('new:doi:10.1/x', None), ('tab:quantity:0', None), ('', None), (None, None),
])
def test_the_tag_is_the_ids(identifier, tag):
    assert source_tag(identifier) == tag


@pytest.mark.parametrize('name, description, identifier, text', [
    ('Euler method', 'numerical method', 'mardi:Q1', 'Euler method (numerical method) [mardi]'),
    ('Euler method', '', 'mardi:Q1', 'Euler method [mardi]'),
    ('Navier-Stokes (incompressible)', '', 'user:1', 'Navier-Stokes (incompressible) () [project]'),
    ('Navier-Stokes (incompressible)', 'PDE', 'wikidata:Q2', 'Navier-Stokes (incompressible) (PDE) [wikidata]'),
    ('Euler method', 'numerical method', None, 'Euler method (numerical method)'),     # not stored: no tag
])
def test_item_text(name, description, identifier, text):
    assert item_text(name, description, identifier) == text


@pytest.mark.parametrize('text, identifier, retagged', [
    ('mass (property of matter) [mardi]', 'user:1', 'mass (property of matter) [project]'),
    ('alpha (first) [project]', 'mardi:Q5', 'alpha (first) [mardi]'),
    # A new item's label as typed (#129): all label, "()" where it ends with a bracket
    ('reaction rate', 'user:1', 'reaction rate [project]'),
    ('Navier-Stokes (incompressible)', 'user:1', 'Navier-Stokes (incompressible) () [project]'),
    ('doi:10.1000/x', 'user:1', 'doi:10.1000/x [project]'),
    # Saved before the tag: the tag is added
    ('alpha (first)', 'mardi:Q5', 'alpha (first) [mardi]'),
    # No item ID (a tab's placeholder): the text stays
    ('mass (physical quantity) [project]', 'tab:quantity:0', 'mass (physical quantity) [project]'),
    ('', 'user:1', ''),
])
def test_retag(text, identifier, retagged):
    assert retag(text, identifier) == retagged


def test_the_export_stops_at_a_new_item_with_a_tag_in_its_label_or_description():
    dictionary = {
        'Item0000000001': {'id': '', 'label': 'alpha [project]', 'description': 'first', 'statements': []},
        'Item0000000002': {'id': '', 'label': 'beta', 'description': 'second [mardi]', 'statements': []},
        'Item0000000003': {'id': '', 'label': 'gamma (x)', 'description': 'third', 'statements': []},
        'Item0000000004': {'id': 'Q4', 'label': 'portal item [mardi]', 'description': '', 'statements': []},
    }
    found = tagged_texts(dictionary)
    assert len(found) == 2 and '"alpha [project]": its label' in found[0] and '"beta": its description' in found[1]


def _labels(value):
    if isinstance(value, dict):
        for key, inner in value.items():
            if key in ('label', 'description', 'en') and isinstance(inner, str):
                yield inner
            yield from _labels(inner)
    elif isinstance(value, list):
        for inner in value:
            yield from _labels(inner)


@pytest.mark.parametrize('path', sorted(GOLDEN.glob('*.json')), ids=lambda path: path.stem)
def test_no_golden_export_has_a_tag_in_a_label_or_description(path):
    assert not [text for text in _labels(json.loads(path.read_text(encoding='utf-8'))) if TAG_RE.search(text)]
