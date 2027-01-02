'''The exchange format as a contract: fixed reference documents and schemas (#358).

Programs other than MaRDMO write documents of the exchange format, so a change
of the catalog that changes the format must be a decision, never an accident.
The documents in tests/data/exchange are fixed files: each one is written into
an empty project and comes back unchanged, and the documentations of
tests/data/projects read as exactly these files.  Small documents written by
hand (``coverage_<catalog>.json``) add the answers that no documentation has.
Together they use every answer and block of every section of the catalogs, so
no part of the format goes untested.  The JSON Schemas of the catalogs are fixed files as well
(docs/schemas), published with the documentation.

A test here that fails after a change of the catalog says which keys were
removed and which were added.  Removing or renaming a key breaks the
documents of other programs (a new major version of the format, see
docs/concepts/exchange-format.md); adding one does not.  After the decision:
``GOLDEN=1 pytest tests/db/test_contract.py`` writes the files anew.
'''
import json
import os
from pathlib import Path

import jsonschema
import pytest
from rdmo.questions.models import Catalog

from MaRDMO.exchange.document import check_document, fields_of, read_document, write_document
from MaRDMO.exchange.layout import layout
from MaRDMO.exchange.schema import json_schema
from tests.db.test_export import DOCUMENTATIONS, imported
from tests.support.contract import changes, schema_path, tagged

ROOT = Path(__file__).resolve().parents[2]
REFERENCES = ROOT / 'tests' / 'data' / 'exchange'
COVERAGE = sorted(path.stem for path in REFERENCES.glob('coverage_*.json'))
'''The documents written by hand for the answers that no documentation of tests/data/projects has.'''
CATALOGS = ['mardmo-model-catalog', 'mardmo-model-basics-catalog', 'mardmo-algorithm-catalog',
            'mardmo-interdisciplinary-workflow-catalog']


def _write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=1, ensure_ascii=False) + '\n', encoding='utf-8')


def _fixed(path, found):
    '''The content of the fixed file *path*; with ``GOLDEN=1`` it is first written from *found*.'''
    if os.environ.get('GOLDEN') == '1':
        _write(path, found)
    assert path.exists(), f'{path.relative_to(ROOT)} missing: GOLDEN=1 pytest tests/db/test_contract.py'
    return json.loads(path.read_text(encoding='utf-8'))


def _reference(name):
    return json.loads((REFERENCES / f'{name}.json').read_text(encoding='utf-8'))


@pytest.mark.parametrize('name', DOCUMENTATIONS)
def test_a_documentation_reads_as_its_reference_document(project, name):
    found = read_document(imported(project, name))
    assert found == _fixed(REFERENCES / f'{name}.json', found), (
        f'{name} reads differently from tests/data/exchange/{name}.json: the format changed')


@pytest.mark.parametrize('name', DOCUMENTATIONS + COVERAGE)
def test_a_reference_document_is_written_and_comes_back_unchanged(project, name):
    document = _reference(name)
    catalog = Catalog.objects.get(uri__endswith=f'/{document["catalog"]}')
    jsonschema.validate(document, json_schema(catalog))
    assert check_document(document, catalog) == []
    copy = project(document['catalog'])
    write_document(copy, document)
    assert read_document(copy) == tagged(document)


def _keys(section):
    '''The keys of an item of *section* in a document: answers, ``group.name`` and ``block.name``.'''
    answers, groups, blocks = fields_of(section)
    return ({('answers', title) for title in answers}
            | {('answers', f'{group}.{key3}') for group, members in groups.items() for key3 in members}
            | {('blocks', f'{block}.{title}') for block, members in blocks.items() for title in members})


@pytest.mark.parametrize('name', CATALOGS)
def test_no_two_questions_of_a_section_share_a_place_in_the_document(db, name):
    for section in layout(Catalog.objects.get(uri__endswith=f'/{name}')).values():
        # The parts of a joined answer share theirs: their options tell them apart (layout.joined)
        places = [field for field in section.fields if not field.is_id and not field.part]
        assert len(_keys(section)) == len(places), section.name


def _used(item):
    '''The keys that the document item *item* answers.'''
    used = set()
    for title, answer in item.get('answers', {}).items():
        rows = answer if isinstance(answer, list) else [answer]
        if rows and all(isinstance(row, dict) and not set(row) <= {'id', 'text'} and 'option' not in row
                        for row in rows):
            used |= {('answers', f'{title}.{key3}') for row in rows for key3 in row}
        else:
            used.add(('answers', title))
    for block, rows in item.get('blocks', {}).items():
        used |= {('blocks', f'{block}.{title}') for row in rows for title in row}
    return used


@pytest.mark.parametrize('name', CATALOGS)
def test_the_reference_documents_use_every_answer_and_block_of_the_catalog(db, name):
    catalog = Catalog.objects.get(uri__endswith=f'/{name}')
    used = {}
    for document in map(_reference, DOCUMENTATIONS + COVERAGE):
        if document['catalog'] == name:
            for item in document['items']:
                used.setdefault(item['section'], set()).update(_used(item))
    unused = {section.name: sorted(f'{kind} {key}' for kind, key in _keys(section) - used.get(section.name, set()))
              for section in layout(catalog).values()}
    unused = {title: keys for title, keys in unused.items() if keys}
    assert not unused, f'{name}: no reference document uses ' + json.dumps(unused, indent=1)


@pytest.mark.parametrize('name', CATALOGS)
def test_the_published_schema_is_the_schema_of_the_catalog(db, name):
    found = json_schema(Catalog.objects.get(uri__endswith=f'/{name}'))
    path = schema_path(ROOT, name)
    fixed = _fixed(path, found)
    breaking, additive = changes(fixed, found)
    assert found == fixed, (
        f'the schema of {name} differs from {path.relative_to(ROOT)}\n'
        f'breaking (removed or changed, a new major version): {breaking or "none"}\n'
        f'additive (added): {additive or "none"}')
