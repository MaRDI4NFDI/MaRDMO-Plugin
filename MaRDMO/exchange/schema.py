'''The JSON Schema of the documents of a catalog (#319).

Made from the layout of the catalog (:func:`~MaRDMO.exchange.layout.layout`):
a document of the catalog that :func:`~MaRDMO.exchange.document.check_document`
accepts matches it, and a program that writes documents (an import from
papers) can be given it.  It says what the answers look like; whether the
references of a document point to its items says
:func:`~MaRDMO.exchange.document.check_document`.
'''
from ..core.catalogs import catalog_of
from .document import ANSWERS, BLOCKS, FORMAT, ID, SECTION, VERSION, fields_of
from .layout import layout
from .provenance import PROVENANCE, provenance_schema

DIALECT = 'https://json-schema.org/draft/2020-12/schema'

PUBLISHED = 'https://mardi4nfdi.github.io/MaRDMO-Plugin/schemas'
'''Where the documentation publishes the schemas: ``<format>/<catalog>.json`` below it (docs/schemas, #358).'''

REFERENCE = {
    'description': 'An item: the ID of an item of the document, of the MaRDI Portal (mardi:Q…) or of '
                   'Wikidata (wikidata:Q…); its text as "Label (Description)".',
    'anyOf': [
        {'type': 'string'},
        {'type': 'object', 'properties': {'id': {'type': 'string'}, 'text': {'type': 'string'}},
         'required': ['id'], 'additionalProperties': False},
    ],
}


def _single(item):
    '''The schema of one answer of the field *item*.'''
    if item.option_text:
        return {'type': 'object',
                'properties': {'option': {'enum': list(item.options)}, 'text': {'type': 'string'}},
                'required': ['option'], 'additionalProperties': False}
    if item.external_id:
        return dict(REFERENCE)
    if item.options:
        return {'enum': list(item.options)}
    return {'type': 'string'}


def _answer(item):
    '''The schema of the answer of the field *item*: a list where it has several.'''
    single = _single(item)
    schema = {'type': 'array', 'items': single} if item.collection_index else single
    if item.text:
        schema = {'description': item.text, **schema}
    return schema


def _object(properties):
    return {'type': 'object', 'properties': properties, 'additionalProperties': False}


def _item(section):
    '''The schema of an item of *section*.'''
    answers, groups, blocks = fields_of(section)
    properties = {title: _answer(item) for title, item in answers.items()}
    for group, members in groups.items():
        properties[group] = {'type': 'array',
                             'items': _object({key3: _single(item) for key3, item in members.items()})}
    schema = {
        'type': 'object',
        'properties': {
            ID: {'description': 'The ID of the item: mardi:Q…, wikidata:Q…, user:<uuid>, or a name '
                                'of its own within the document', 'type': ['string', 'null']},
            SECTION: {'const': section.title},
            ANSWERS: _object(properties),
        },
        'required': [ID, SECTION],
        'additionalProperties': False,
    }
    if blocks:
        schema['properties'][BLOCKS] = _object({
            name: {'type': 'array', 'items': _object({title: _answer(item) for title, item in members.items()})}
            for name, members in blocks.items()
        })
    return schema


def json_schema(catalog):
    '''The JSON Schema of the documents of *catalog* (an RDMO catalog of MaRDMO).'''
    name = catalog_of(catalog).name
    return {
        '$schema': DIALECT,
        '$id': f'{PUBLISHED}/{FORMAT.replace("/", "-")}/{name}.json',
        'title': f'MaRDMO documentation ({name})',
        'type': 'object',
        'properties': {
            'format': {'const': FORMAT},
            'catalog': {'const': name},
            VERSION: {'description': 'The release series of the MaRDMO-Questionnaire the document was written for '
                                     '("2.5"); optional', 'type': 'string', 'pattern': r'^\d+\.\d+$'},
            'items': {'type': 'array', 'items': {'oneOf': [_item(section) for section in layout(catalog).values()]}},
            PROVENANCE: provenance_schema(),
        },
        'required': ['format', 'catalog', 'items'],
        'additionalProperties': False,
    }
