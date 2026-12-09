'''The JSON data files in MaRDMO/**/data: they load, and the ID files agree.'''
import json
import re
from pathlib import Path

import pytest

PACKAGE = Path(__file__).parents[2] / 'MaRDMO'
DATA_FILES = sorted(PACKAGE.glob('**/data/*.json'))
# The relation mappings: the ontologies MathModDB and MathAlgoDB (shared by the
# catalogs) and the publication's roles
MAPPINGS = {
    'model': PACKAGE / 'data' / 'mathmoddb.json',
    'algorithm': PACKAGE / 'data' / 'mathalgodb.json',
    'publication': PACKAGE / 'components' / 'publication' / 'data' / 'mapping.json',
}


@pytest.mark.parametrize('path', DATA_FILES, ids=lambda p: str(p.relative_to(PACKAGE)))
def test_data_file_is_valid_json(path):
    with open(path, encoding='utf-8') as file:
        assert json.load(file)


def load(name):
    with open(PACKAGE / 'data' / name, encoding='utf-8') as file:
        return json.load(file)


@pytest.mark.parametrize('name, pattern', [
    ('items', r'Q\d+'),
    ('properties', r'P\d+'),
])
def test_ids_are_wikibase_ids_without_duplicates(name, pattern):
    ids = load(f'{name}.json')
    malformed = {key: value for key, value in ids.items() if not re.fullmatch(pattern, value)}
    assert not malformed
    seen = {}
    duplicates = {value: (seen[value], key) for key, value in ids.items() if seen.setdefault(value, key) != key}
    assert not duplicates


@pytest.mark.parametrize('path', MAPPINGS.values(), ids=MAPPINGS.keys())
def test_relation_mapping_keys_are_unique(path):
    '''URLs may repeat: contains_model, contains_task, ... are all "contains".'''
    with open(path, encoding='utf-8') as file:
        mapping = json.load(file)
    keys = [entry['key'] for entry in mapping]
    assert len(keys) == len(set(keys))
