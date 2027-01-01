'''The tables of the shared code are what they were before they move to the catalogs (tests/support/tables.py).

``tests/data/tables.json`` is the photo of all tables of MaRDMO 0.9.0 before
the move.  A change that only moves tables never changes it.  A change that is
meant to change a table (a new dropdown, a new class) writes it again and
shows the difference in its pull request::

    TABLES=1 pytest tests/unit/test_tables.py
'''
import json
import os
from pathlib import Path

import pytest

from tests.support.tables import plain, tables

PHOTO = Path(__file__).parents[1] / 'data' / 'tables.json'


def differences(before, now, path=''):
    '''The places where *now* differs from *before*, one line each.'''
    if isinstance(before, dict) and isinstance(now, dict):
        return [line for key in sorted({*before, *now})
                for line in ([f'{path}/{key}: new'] if key not in before else
                             [f'{path}/{key}: gone'] if key not in now else
                             differences(before[key], now[key], f'{path}/{key}'))]
    return [] if before == now and type(before) is type(now) else [f'{path}: {before!r} -> {now!r}']


def test_the_tables_are_those_of_the_photo():
    now = tables()
    if os.environ.get('TABLES') == '1':
        PHOTO.write_text(json.dumps(now, indent=1, ensure_ascii=False, sort_keys=True) + '\n', encoding='utf-8')
    assert differences(json.loads(PHOTO.read_text(encoding='utf-8')), now) == []


def test_no_table_is_empty():
    '''An accessor that finds nothing would compare nothing.'''
    empty = [f'{area}/{table}' for area, found in tables().items() for table, content in found.items() if not content]
    assert empty == []


@pytest.mark.parametrize('now, line', [
    ({'a': {'b': [2, 1]}}, '/a/b: [1, 2] -> [2, 1]'),      # the order of a list counts
    ({'a': {}}, '/a/b: gone'),
    ({'a': {'b': [1, 2], 'c': 0}}, '/a/c: new'),
])
def test_a_difference_is_named(now, line):
    assert differences({'a': {'b': [1, 2]}}, now) == [line]


def test_an_unknown_kind_of_value_is_an_error():
    with pytest.raises(TypeError):
        plain({'a': object()})
