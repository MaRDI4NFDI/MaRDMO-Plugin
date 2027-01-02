'''What a document holds, as the summary of the import shows it before anything is written.

:func:`document_preview` reads a document of the exchange format with the
layout of its catalog (:mod:`MaRDMO.exchange.layout`): per section its
items with source, label and short description, their formulas and
properties, and how they connect to each other: the relations of their
blocks ("contains governing equation", with the assumptions), the symbols
of their formulas and the quantities they stand for, and the items their
answers refer to.  The look follows the preview of the export, so that
what is checked before the import is what the preview shows after it.

Items of the MaRDI Portal and Wikidata that come without a name (a tool's
document often holds only their IDs) get their labels and short
descriptions from the portal and Wikidata (:func:`labels`); where neither
answers, the ID stays, with its link.

The claims of the document's provenance (#359, :func:`claim_notes`) are
shown at their items (:class:`Note`): taken from the source and found in
its text, or inferred.  Claims of what the portal or Wikidata say (basis
``external``) are no statements of the source and are not shown.  A tool
that hands over a document without provenance may still give *notes* in the
same shape (deprecated, for MaRDMO 0.9.0 only).

Names of answers are short (:data:`LABELS`: "Alias", not "Alias of the
research problem"; the item's class is the heading above it), and a note
names the answer or the row of a block it is about in the page's language
("Symbol \\(U_1\\)", "contains governing equation: …"), not by the key of
the document.
'''
import html
import logging
import re
from dataclasses import dataclass, field
from functools import lru_cache

from django.core.cache import cache
from django.utils.html import strip_tags
from django.utils.translation import gettext as _
from django.utils.translation import gettext_noop as N_

from ..core.catalogs import catalog_of
from ..core.config import get_item_url, get_items, get_properties
from ..core.ids import is_portal_item
from ..core.values import extract_parts
from .document import ANSWERS, BLOCKS, DESCRIPTION, ID, NAME, SECTION, fields_of
from .provenance import PROVENANCE, check_provenance
from .layout import _questions, layout

logger = logging.getLogger(__name__)

HEADINGS = {
    'model': 'Mathematical Models', 'formulation': 'Formulas', 'quantity': 'Quantities / Quantity Kinds',
    'task': 'Computational Tasks', 'problem': 'Research Problems', 'field': 'Academic Disciplines',
    'publication': 'Publications',
}
'''The headings of the export's preview, by section key; other sections keep their titles.'''

ORDER = ('model', 'formulation', 'quantity', 'task', 'problem', 'field', 'publication')
'''The order of the sections in the preview of a model documentation; others follow in the catalog's order.'''

CLASSES = {
    'mathematical-model': 'Mathematical Model', 'formula': 'Formula', 'quantity': 'Quantity',
    'computational-task': 'Computational Task', 'research-problem': 'Research Problem',
    'academic-discipline': 'Academic Discipline', 'publication': 'Publication', 'algorithm': 'Algorithm',
    'algorithmic-task': 'Algorithmic Task', 'software': 'Software', 'benchmark': 'Benchmark',
    'workflow': 'Workflow', 'process-step': 'Process Step', 'hardware': 'Hardware', 'data-set': 'Dataset',
}
'''The classes of the result page's graph (export/success.py: CLASS_ORDER, its colours), by section name.'''

SINGLE_RELATIONS = {
    ('research-problem', 'academic-disciplines'): ('contains', True),
    ('mathematical-model', 'research-problems'): ('modelled by', True),
    ('mathematical-model', 'computational-tasks'): ('used by', False),
    ('algorithm', 'algorithmic-tasks'): ('solved by', True),
    ('algorithm', 'software'): ('implemented by', False),
    ('software', 'benchmarks'): ('tested by', True),
    ('algorithmic-task', 'benchmarks'): ('manifestation of', True),
    ('workflow', 'process-steps'): ('contains', False),
    ('process-step', 'inputs'): ('input data set', False),
    ('process-step', 'outputs'): ('output data set', False),
    ('process-step', 'academic-disciplines'): ('field of work', False),
}
'''The statements the export writes for answers that name items, by section and answer:
``(property, backward)``, as the workers' ``add_single_relation`` (model, algorithm, workflow
and export/worker.py).  Others keep the question's text in the graph.'''

LABELS = {
    'name': N_('Name'), 'description': N_('Description'), 'aliases': N_('Alias'),
    'detailed-descriptions': N_('Detailed description'), 'reference': N_('Reference'),
    'references': N_('Reference'), 'defining-formulas': N_('Defining formula'),
    'properties': N_('Properties'), 'kind': N_('Quantity or quantity kind'),
    'research-problems': N_('Research problems'), 'computational-tasks': N_('Computational tasks'),
    'academic-disciplines': N_('Academic disciplines'), 'algorithmic-tasks': N_('Algorithmic tasks'),
    'software': N_('Software'), 'benchmarks': N_('Benchmarks'), 'inputs': N_('Input data sets'),
    'outputs': N_('Output data sets'), 'process-steps': N_('Process steps'), 'dependencies': N_('Dependencies'),
    'programming-languages': N_('Programming languages'), 'objective': N_('Research objective'),
    'file-format': N_('File format'), 'nodes': N_('Compute nodes'), 'entry-type': N_('Entry type'),
    'title': N_('Title'), 'date': N_('Date'), 'volume': N_('Volume'), 'issue': N_('Issue'), 'pages': N_('Pages'),
    'authors': N_('Authors'), 'journal': N_('Journal'), 'languages': N_('Language'),
    'symbols': N_('Symbol'), 'model-to-formula': N_('Formulas'), 'task-to-formula': N_('Formulas'),
    'task-to-quantity': N_('Quantities'), 'quantity-to-quantity-kind': N_('Quantity kinds'),
    'model-to-model': N_('Related models'), 'formula-to-formula': N_('Related formulas'),
    'quantity-to-quantity': N_('Related quantities'), 'publication-to-item': N_('Related items'),
}
'''Short names of answers, groups and blocks, by their name in the document; others keep their question's text.'''

FORMULAS, ASSUMPTIONS = 'defining-formulas', 'assumptions'
'''The answers the preview shows in a way of their own.'''

LABEL_CACHE = 60 * 60 * 24
'''Seconds a label of the portal or Wikidata is kept.'''

SHORT = 200
'''Characters of a description shown in the preview.'''


@dataclass
class Item:
    '''An item as the preview names it: in the document (with its anchor) or only referred to.'''
    id: str
    label: str
    description: str = ''
    source: str = 'new'
    url: str = ''
    anchor: str = ''


@dataclass
class Relation:
    '''A relation of an item: its name, the items it points to, and the assumptions under which it holds.

    ``portal`` is the statement the export writes for it (:func:`portal_relations`):
    ``(property, role, role QID, backward)``, or ``None``.
    '''
    label: str
    targets: list
    assumptions: list = field(default_factory=list)
    portal: tuple | None = None


@dataclass
class Note:
    '''What a tool says about a statement (an answer) of an item: from where it took it.

    ``basis`` is ``stated`` (the paper says so; ``page``, ``locator`` and
    ``quote`` say where, ``verified`` whether the quote was found in the
    paper's text) or ``inferred`` (``reason`` says why).
    '''
    field: str
    basis: str
    page: int | None = None
    locator: str = ''
    quote: str = ''
    reason: str = ''
    verified: bool | None = None
    label: str = ''

    @property
    def kind(self):
        '''``found``, ``not-found`` or ``inferred``: the mark of the preview.'''
        if self.basis != 'stated':
            return 'inferred'
        return 'found' if self.verified else 'not-found'


@dataclass
class Entry:
    '''An item of the document with what the preview shows of it.'''
    item: Item
    formulas: list = field(default_factory=list)
    properties: list = field(default_factory=list)
    texts: list = field(default_factory=list)
    relations: list = field(default_factory=list)
    elements: list = field(default_factory=list)
    notes: list = field(default_factory=list)

    def add_text(self, key, text):
        '''Add *text* to the texts ``[(key, [text, …])]`` under *key*: one key, its texts one below the other.'''
        for name, texts in self.texts:
            if name == key:
                texts.append(text)
                return
        self.texts.append((key, [text]))

    @property
    def relation_groups(self):
        '''``[(label, [relation, …])]``: the relations under their name, in the order they come.'''
        groups = {}
        for relation in self.relations:
            groups.setdefault(relation.label, []).append(relation)
        return list(groups.items())

    @property
    def found(self):
        '''The notes of statements found in the paper's text.'''
        return [note for note in self.notes if note.kind == 'found']

    @property
    def flagged(self):
        '''The notes that want a look: not found in the paper, or inferred.'''
        return [note for note in self.notes if note.kind != 'found']


@dataclass
class Part:
    '''A section of the preview: its heading and its entries.'''
    key: str
    heading: str
    entries: list
    cls: str = ''
    title: str = ''             # the section's name in the document


def anchor(identifier):
    '''The HTML id of the item *identifier* on the page.'''
    return 'mardmo-item-' + re.sub(r'[^A-Za-z0-9_-]', '-', identifier or '')


def source_of(identifier):
    if is_portal_item(identifier):
        return identifier.split(':', 1)[0]
    return 'new'


def url_of(identifier):
    if not is_portal_item(identifier):
        return ''
    source, qid = identifier.split(':', 1)
    return get_item_url(source) + qid


def _short(text):
    text = ' '.join(strip_tags(text or '').split())
    return text if len(text) <= SHORT else text[:SHORT - 1].rstrip() + '…'


def labels(identifiers):
    '''``{ID: (label, description)}`` of items of the MaRDI Portal and Wikidata (one request per source).

    Labels are kept in Django's cache for a day.  A source that does not
    answer leaves its items out: the preview shows their IDs.
    '''
    from ..sources.wikibase import entities_of

    found, wanted = {}, {}
    for identifier in set(identifiers):
        if not is_portal_item(identifier):
            continue
        cached = cache.get(f'mardmo:label:{identifier}')
        if cached is not None:
            found[identifier] = tuple(cached)
        else:
            source, qid = identifier.split(':', 1)
            wanted.setdefault(source, []).append(qid)
    for source, qids in wanted.items():
        try:
            entities = entities_of(source, qids, 'labels|descriptions', waits=())
        except Exception as error:              # noqa: BLE001 (the preview goes on with the IDs)
            logger.warning('No labels of %s for the import summary: %s', source, error)
            continue
        for qid, entity in entities.items():
            label = (entity.get('labels') or {}).get('en', {}).get('value', '')
            description = (entity.get('descriptions') or {}).get('en', {}).get('value', '')
            if label:
                found[f'{source}:{qid}'] = (label, description)
                cache.set(f'mardmo:label:{source}:{qid}', [label, description], LABEL_CACHE)
    return found


def _references(entry):
    '''``[(ID, text)]`` of an answer that refers to items (an ID, ``{'id', 'text'}``, or a list of them).'''
    entries = entry if isinstance(entry, list) else [entry]
    found = []
    for value in entries:
        if isinstance(value, str) and value:
            found.append((value, ''))
        elif isinstance(value, dict) and value.get('id'):
            found.append((value['id'], value.get('text') or ''))
    return found


def _texts(entry):
    entries = entry if isinstance(entry, list) else [entry]
    return [value for value in entries if isinstance(value, str) and value.strip()]


class _Names:
    '''The names of all items the document holds or refers to: its own answers, the texts of references, lookups.'''

    def __init__(self, document, sections, lookup):
        self.names, self.in_document = {}, set()
        for item in document.get('items', []):
            identifier = item.get(ID) or ''
            self.in_document.add(identifier)
            answers = item.get(ANSWERS) or {}
            if answers.get(NAME):
                self.names[identifier] = (str(answers[NAME]), str(answers.get(DESCRIPTION) or ''))
        for item in document.get('items', []):
            for identifier, text in self._referred(item, sections):
                if identifier not in self.names and text:
                    label, description, __ = extract_parts(text)
                    self.names[identifier] = (label, description)
        if lookup:
            missing = [identifier for identifier in self._all(document, sections) if identifier not in self.names]
            self.names.update(lookup(missing))

    def _referred(self, item, sections):
        section = sections.get(item.get(SECTION))
        if section is None:
            return
        answers, __, blocks = fields_of(section)
        for key, entry in (item.get(ANSWERS) or {}).items():
            if key in answers and answers[key].external_id:
                yield from _references(entry)
        for name, rows in (item.get(BLOCKS) or {}).items():
            for row in rows or []:
                for key, entry in (row or {}).items():
                    if key in blocks.get(name, {}) and blocks[name][key].external_id:
                        yield from _references(entry)

    def _all(self, document, sections):
        found = list(self.in_document)
        for item in document.get('items', []):
            found += [identifier for identifier, __ in self._referred(item, sections)]
        return found

    def item(self, identifier):
        label, description = self.names.get(identifier, ('', ''))
        return Item(id=identifier, label=label or identifier, description=_short(description),
                    source=source_of(identifier), url=url_of(identifier),
                    anchor=anchor(identifier) if identifier in self.in_document else '')


def _plain(text):
    '''*text* of the questionnaire without markup: its links to the portal (``<a …><sup>↗</sup></a>``) are dropped.'''
    text = re.sub(r'<a\b[^>]*>.*?</a>', '', text or '', flags=re.S)
    return ' '.join(html.unescape(strip_tags(text)).split())


@lru_cache(maxsize=1)
def portal_relations():
    '''``{option URI: (property, role, role QID, backward)}``: the statements the export writes for relations.

    From the export's own tables (``get_relations`` of the catalogs): a
    relation "contains governing equation" is the statement "contains" with
    the qualifier "object has role" → "governing equation"; ``backward``
    relations point from the related item to the item.
    '''
    from importlib import import_module
    properties = {pid: name for name, pid in get_properties().items()}
    items = {qid: name for name, qid in get_items().items()}
    found = {}
    for module in ('model', 'algorithm', 'workflow'):
        for uri, (prop, *rest) in import_module(f'MaRDMO.{module}.constants').get_relations().items():
            extra = rest[0] if rest else None
            role = extra if extra not in (None, 'forward', 'backward') else None
            found[uri] = (properties.get(prop, prop), items.get(role, role) if role else None, role,
                          extra == 'backward')
    return found


def _option_labels(sections):
    '''``{option URI: text}`` of the options of *sections*, in the language of the page.'''
    from rdmo.options.models import Option
    uris = {uri for section in sections.values() for item in section.fields for uri in item.options.values()}
    return {option.uri: _plain(option.text) for option in Option.objects.filter(uri__in=uris)}


def _question_texts(catalog):
    '''``{attribute URI: question text}`` in the language of the page.'''
    return {uri: _plain(question.text) for uri, question in _questions(catalog).items()}


def label_of(key, question=''):
    '''The short name of the answer, group or block *key* (:data:`LABELS`), else *question*, else *key*.'''
    return _(LABELS[key]) if key in LABELS else (question or key)


def _note_label(key, rows):
    '''What a note on the answer *key* is about: the row of a block ("element #3") by what it says, else its name.'''
    match = re.fullmatch(r'(.+) #(\d+)', key or '')
    if match and (match.group(1), int(match.group(2))) in rows:
        return rows[(match.group(1), int(match.group(2)))]
    return label_of(match.group(1) if match else key)


def _option_label(item, slug, options):
    uri = item.options.get(slug) if isinstance(slug, str) else None
    return options.get(uri) or (slug.replace('-', ' ') if isinstance(slug, str) else '')


def _entry(item, section, names, options, questions, notes):
    answers, groups, blocks = fields_of(section)
    entry = Entry(item=names.item(item.get(ID) or ''))
    for key, value in (item.get(ANSWERS) or {}).items():
        field_ = answers.get(key)
        if field_ is None or key in (NAME, DESCRIPTION):
            continue
        if field_.external_id:
            targets = [names.item(identifier) for identifier, __ in _references(value)]
            if targets:
                single = SINGLE_RELATIONS.get((section.name, key))
                entry.relations.append(Relation(label_of(key, questions.get(field_.uri) or field_.text), targets,
                                                portal=(single[0], None, None, single[1]) if single else None))
        elif key == FORMULAS:
            entry.formulas += _texts(value)
        elif field_.options and not field_.option_text:
            values = value if isinstance(value, list) else [value]
            entry.properties += [_option_label(field_, slug, options) for slug in values if slug]
        elif field_.option_text:
            for row in value if isinstance(value, list) else [value]:
                if isinstance(row, dict) and row.get('text'):
                    entry.add_text(_option_label(field_, row.get('option'), options), row['text'])
        else:
            for text in _texts(value):
                entry.add_text(label_of(key, questions.get(field_.uri)), _short(text))
    for key, rows in (item.get(ANSWERS) or {}).items():
        if key in groups:
            name_key = next((key3 for key3 in groups[key] if key3 == NAME), next(iter(groups[key])))
            names_of_rows = [row.get(name_key, '') for row in rows or [] if isinstance(row, dict)]
            names_of_rows = [str(name) for name in names_of_rows if name]
            for name in names_of_rows:
                entry.add_text(label_of(key), name)
    rows_said = {}
    for name, rows in (item.get(BLOCKS) or {}).items():
        fields = blocks.get(name, {})
        for number, row in enumerate(rows or [], 1):
            said = _block_row(entry, row or {}, fields, names, options)
            if said:
                rows_said[(name, number)] = said
    for note in notes:
        note.label = _note_label(note.field, rows_said)
    entry.notes = list(notes)
    return entry


def _block_row(entry, row, fields, names, options):
    '''A row of a block: a relation (an option and its items) or a symbol of a formula and its quantity.

    Returns what the row says, for the notes on it ("Symbol \\(S\\)", "contains: …"), or ``''``.
    '''
    kind = next((key for key, item in fields.items() if item.options and key in row), None)
    references = [(key, item) for key, item in fields.items() if item.external_id and key in row]
    texts = [(key, item) for key, item in fields.items()
             if not item.external_id and not item.options and key in row]
    if kind is not None:
        main = [key for key, __ in references if key != ASSUMPTIONS]
        assumed = [key for key, __ in references if key == ASSUMPTIONS]
        targets = [names.item(identifier) for key in main for identifier, __ in _references(row[key])]
        assumptions = [names.item(identifier) for key in assumed for identifier, __ in _references(row[key])]
        if targets:
            uri = fields[kind].options.get(row[kind]) if isinstance(row[kind], str) else None
            relation = Relation(_option_label(fields[kind], row[kind], options), targets, assumptions,
                                portal_relations().get(uri))
            entry.relations.append(relation)
            return f'{relation.label}: ' + ', '.join(target.label for target in targets)
    elif texts and references:
        symbol = ' '.join(_texts(row[texts[0][0]]))
        quantities = [names.item(identifier) for key, __ in references for identifier, __ in _references(row[key])]
        entry.elements.append((symbol, quantities[0] if quantities else None))
        return f'{_("Symbol")} \\({symbol}\\)' if symbol else ''
    return ''


def _notes(notes):
    '''``{item ID: [Note]}`` of the notes a tool gave (dicts in the shape of :class:`Note`, with ``item``).'''
    found = {}
    for note in notes or ():
        if not isinstance(note, dict) or not note.get('item'):
            continue
        found.setdefault(note['item'], []).append(Note(
            field=str(note.get('field') or ''), basis=str(note.get('basis') or 'stated'), page=note.get('page'),
            locator=str(note.get('locator') or ''), quote=str(note.get('quote') or ''),
            reason=str(note.get('reason') or ''), verified=note.get('verified')))
    return found


def claim_notes(document):
    '''The claims of the provenance of *document* as notes (dicts for :class:`Note`, with ``item``).

    Only claims on the source (``stated`` or ``inferred``); a claim on a row
    names it as ``"<block> #<row>"``.  A provenance of the wrong form gives
    none (the check refuses such a document before it is shown).
    '''
    provenance = document.get(PROVENANCE)
    if not isinstance(provenance, dict) or check_provenance(document):
        return []
    notes = []
    for claim in provenance.get('claims', []):
        if claim['basis'] not in ('stated', 'inferred'):
            continue
        evidence = claim.get('evidence') or {}
        key = claim['key'] if claim.get('row') is None else f'{claim["key"]} #{claim["row"]}'
        notes.append({'item': claim['item'], 'field': key, 'basis': claim['basis'], 'page': evidence.get('page'),
                      'locator': evidence.get('locator', ''), 'quote': evidence.get('quote', ''),
                      'reason': claim.get('reason', ''), 'verified': claim.get('verified')})
    return notes


def document_preview(document, catalog=None, notes=None, lookup=True):
    '''The parts of the preview of *document*: ``[Part]``, sections in the order of the export's preview.

    Args:
        document: A document of the exchange format (checked already).
        catalog:  Its RDMO catalog (default: the one the document names).
        notes:    A tool's notes on the statements of the items (see :class:`Note`): dicts with
                  ``item``, ``field``, ``basis``, ``page``, ``locator``, ``quote``, ``reason``, ``verified``;
                  only for a document without provenance, whose claims are shown instead (:func:`claim_notes`).
        lookup:   Whether items of the portal and Wikidata without a name get their labels (:func:`labels`),
                  or a function in its place.
    '''
    from rdmo.questions.models import Catalog
    if catalog is None:
        entry = next((entry for entry in _catalogs() if entry.name == document.get('catalog')), None)
        catalog = Catalog.objects.get(uri=entry.uri) if entry else None
    if catalog is None or catalog_of(catalog) is None:
        return []
    sections = layout(catalog)
    names = _Names(document, sections, labels if lookup is True else (lookup or None))
    options, questions, notes = _option_labels(sections), _question_texts(catalog), _notes(
        claim_notes(document) if PROVENANCE in document else notes)
    parts = {}
    for item in document.get('items', []):
        section = sections.get(item.get(SECTION))
        if section is None:
            continue
        if section.key not in parts:
            parts[section.key] = Part(section.key, _(HEADINGS.get(section.key, section.title)), [],
                                      CLASSES.get(section.name, section.title), item.get(SECTION))
        parts[section.key].entries.append(_entry(item, section, names, options, questions,
                                                 notes.get(item.get(ID) or '', [])))
    keys = [key for key in ORDER if key in parts] + [key for key in parts if key not in ORDER]
    return [parts[key] for key in keys]


def document_graph(parts):
    '''The graph of the preview *parts* for the result page's script: ``{'nodes': […], 'edges': […]}``.

    Drawn as the export's result page draws what it wrote
    (:func:`MaRDMO.export.success.result_graph`): items new to the portal
    are ``'new'`` nodes of their class, items of the MaRDI Portal and
    Wikidata ``'item'`` nodes with their links, formulas and symbols
    ``'literal'`` nodes.  The edges are the statements the export writes:
    a relation of a block is its portal property with the qualifiers
    "object has role" and "assumes" (:func:`portal_relations`), a formula
    is "defining formula", a symbol "in defining formula" with the
    qualifier "symbol represents" its quantity.  Relations of other
    answers keep the question's text.
    '''
    nodes, edges = {}, []
    portal = get_item_url('mardi')

    def node(item, cls=''):
        if item.id not in nodes:
            nodes[item.id] = {'id': item.id, 'label': item.label, 'node_type': 'new' if item.source == 'new' else 'item',
                              'cls': cls if item.source == 'new' else '', 'url': item.url}
        return item.id

    def literal(tex):
        identifier = f'_lit_{len(nodes)}'
        nodes[identifier] = {'id': identifier, 'label': '\\(' + tex + '\\)', 'node_type': 'literal', 'cls': '',
                             'url': ''}
        return identifier

    def qualifier(prop, item=None, text=''):
        return {'prop': prop, 'obj': item.label if item else text, 'obj_url': item.url if item else ''}

    def edge(source, target, label, qualifiers=()):
        edges.append({'source': source, 'target': target, 'label': label, 'qualifiers': list(qualifiers)})

    entries = [(part, entry) for part in parts for entry in part.entries]
    for part, entry in entries:
        node(entry.item, part.cls)
    for __, entry in entries:
        source = entry.item.id
        for formula in entry.formulas:
            edge(source, literal(formula), 'defining formula')
        for relation in entry.relations:
            assumed = [qualifier('assumes', item) for item in relation.assumptions]
            if relation.portal is None:
                for target in relation.targets:
                    edge(source, node(target), relation.label, assumed)
                continue
            prop, role, role_qid, backward = relation.portal
            qualifiers = assumed + ([{'prop': 'object has role', 'obj': role, 'obj_url': portal + role_qid}]
                                    if role else [])
            for target in relation.targets:
                ends = (node(target), source) if backward else (source, node(target))
                edge(*ends, prop, qualifiers)
        for symbol, quantity in entry.elements:
            edge(source, literal(symbol), 'in defining formula',
                 [qualifier('symbol represents', quantity)] if quantity is not None else [])
    return {'nodes': list(nodes.values()), 'edges': edges}


def _catalogs():
    from ..core.catalogs import catalogs
    return catalogs().values()
