'''What changed between two JSON Schemas of the exchange format (#358).

:func:`changes` compares the published schema of a catalog with the schema
the catalog has now and sorts the differences: a removed section, key or
option, or a changed answer, breaks the documents that other programs write
(a new major version of the format); an added one does not.  The tests of
tests/db/test_contract.py name them when the published schema is out of date.
From the command line: ``python -m tests.support.contract OLD.json NEW.json``.
'''
import json
import sys
from pathlib import Path

FOLDER = Path('docs') / 'schemas'


def schema_path(root, catalog):
    '''Where the published schema of *catalog* lies, below the repository *root*.'''
    from MaRDMO.exchange.document import FORMAT     # needs Django: not for the command line
    return root / FOLDER / FORMAT.replace('/', '-') / f'{catalog}.json'


def _sections(schema):
    '''``{section title: item schema}`` of a document schema.'''
    return {item['properties']['section']['const']: item for item in schema['properties']['items']['items']['oneOf']}


def _leaves(item):
    '''``{key: answer schema}`` of an item schema: answers by title, block columns as ``block.title``.'''
    properties = item['properties']
    leaves = {f'answers {key}': value for key, value in properties['answers']['properties'].items()}
    for block, rows in properties.get('blocks', {}).get('properties', {}).items():
        leaves.update({f'blocks {block}.{key}': value for key, value in rows['items']['properties'].items()})
    return leaves


def _options(answer):
    '''The option names an answer schema allows.'''
    single = answer.get('items', answer)
    if 'enum' in single:
        return set(single['enum'])
    return set(single.get('properties', {}).get('option', {}).get('enum', []))


def _shape(answer):
    '''An answer schema without its descriptions and options: what a producer must write.'''
    def strip(value):
        if isinstance(value, dict):
            return {key: strip(item) for key, item in value.items() if key not in ('description', 'enum')}
        if isinstance(value, list):
            return [strip(item) for item in value]
        return value
    return strip(answer)


def changes(old, new):
    '''``(breaking, additive)``: the differences of the document schemas *old* and *new*, as sentences.'''
    breaking, additive = [], []
    for field in ('format', 'catalog'):
        if old['properties'][field] != new['properties'][field]:
            breaking.append(f'{field}: {old["properties"][field]} -> {new["properties"][field]}')
    top = {'format', 'catalog', 'items'}
    was, now = set(old['properties']) - top, set(new['properties']) - top
    breaking += [f'document: {key} removed' for key in sorted(was - now)]
    additive += [f'document: {key} added' for key in sorted(now - was)]
    breaking += [f'document: {key} changed' for key in sorted(was & now)
                 if _shape(old['properties'][key]) != _shape(new['properties'][key])]
    if set(new.get('required', ())) - set(old.get('required', ())):
        breaking.append(f'document: now required {sorted(set(new["required"]) - set(old.get("required", ())))}')
    before, after = _sections(old), _sections(new)
    breaking += [f'section {title} removed' for title in sorted(before.keys() - after.keys())]
    additive += [f'section {title} added' for title in sorted(after.keys() - before.keys())]
    for title in sorted(before.keys() & after.keys()):
        was, now = _leaves(before[title]), _leaves(after[title])
        breaking += [f'{title}: {key} removed' for key in sorted(was.keys() - now.keys())]
        additive += [f'{title}: {key} added' for key in sorted(now.keys() - was.keys())]
        for key in sorted(was.keys() & now.keys()):
            removed, added = _options(was[key]) - _options(now[key]), _options(now[key]) - _options(was[key])
            breaking += [f'{title}: {key}: option {option} removed' for option in sorted(removed)]
            additive += [f'{title}: {key}: option {option} added' for option in sorted(added)]
            if _shape(was[key]) != _shape(now[key]):
                breaking.append(f'{title}: {key}: the answer changed (one answer or a list, text, item, option)')
    return breaking, additive


if __name__ == '__main__':
    old, new = (json.loads(Path(name).read_text(encoding='utf-8')) for name in sys.argv[1:3])
    breaking, additive = changes(old, new)
    print('breaking:', *breaking or ['none'], sep='\n  ')
    print('additive:', *additive or ['none'], sep='\n  ')


def tagged(document):
    '''*document* as it comes back from a project: the texts of its references with the source tag (#226).

    write_document gives a reference text without the tag of its item (an
    answer saved before the tag, or a program's "Label (Description)") the
    tag, as the dropdowns store it; everything else comes back unchanged.
    '''
    from MaRDMO.exchange.document import _tagged

    def walk(value):
        if isinstance(value, dict):
            if 'id' in value and 'text' in value and 'section' not in value:
                return {**value, 'text': _tagged(value['text'], value['id'])}
            return {key: walk(item) for key, item in value.items()}
        if isinstance(value, list):
            return [walk(item) for item in value]
        return value
    return walk(document)
