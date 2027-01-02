'''Where the answers of a catalog are stored: the layout of the exchange format (#319).

MaRDMO reads a documentation with the questions of ``questions.json``
(:mod:`MaRDMO.project.answers`); their flags say which RDMO indices of a
value are the page, the block and the position in a list.  How deep a
value lies (its set prefix ``"3|0"``) is the questionnaire's: the
questionsets between the page and the question.  :func:`layout` joins both
into a :class:`Section` per section of the catalog with a :class:`Field` per
question, from which :mod:`MaRDMO.exchange.document` reads and writes
documents and :mod:`MaRDMO.exchange.schema` makes the JSON Schema.  New
questions need no code: their ``questions.json`` entry is enough.

A document calls everything by the ``name`` of ``questions.json``
(``"name": "defining-formulas"``), not by the title, which is MaRDMO's own
key: a title can change, a name is part of the format.  The rules for names
are in ``docs/concepts/exchange-format.md``.
'''
import re
from dataclasses import dataclass, field, replace

from django.utils import translation
from django.utils.html import strip_tags
from rdmo.options.models import Option
from rdmo.questions.models import QuestionSet

from ..components.publication.constants import routing
from ..core.catalogs import catalog_of
from ..core.config import catalog_questions, get_questions
from ..core.constants import BASE_URI
from ..project.rules import flags


@dataclass(frozen=True)
class Field:
    '''A question of a section, as the exchange format has it.

    Attributes:
        name:       Its name in the document (``"name"``, ``"items"``): ``name`` of ``questions.json``.
        title:      Its title in ``questions.json`` (``"Name"``, ``"MFRelatant"``), the key in MaRDMO.
        uri:        Its attribute's URI.
        set_prefix, set_index, collection_index, external_id, option_text: Its flags.
        depth:      The questionsets between page and question (0: in the page itself).
        block:      The block it is repeated in (``"formula-to-formula"``), or ``None``: ``block`` of
                    ``questions.json``, else the name of the collection questionset in the catalog.
        group:      The group it belongs to (``"authors"``, ``"journal"``), or ``None``: ``group`` of
                    ``questions.json``, else ``key2`` of a question with ``key3``.
        text:       The text of its question in English (``''`` for answers stored without a question).
        checkbox:   Its question is a checkbox: RDMO stores each option at its position (collection index).
        part:       Its number among the answers of the same name, ``None`` if it is the only one:
                    they are one answer in the document (the ``references`` of a quantity and of a quantity
                    kind), and the option of an entry says which question it belongs to (:func:`joined`).
        conditions: When RDMO asks it, for a part: ``((attribute URI, option URI), …)``, one of them holds.
        parts:      The questions of a joined answer, each a :class:`Field` (``()`` for any other).
        options:    ``{slug: option URI}`` of its options (none for search dropdowns).  The slug is the
                    last part of the option's URI (``"is-deterministic"``); answers stored without a
                    question (a publication's references) take every option of MaRDMO, by the
                    path of its URI (``"doi"``, ``"mathmoddb/is-deterministic"``).
    '''
    name: str
    title: str
    uri: str
    set_prefix: bool
    set_index: bool
    collection_index: bool
    external_id: bool
    option_text: bool
    depth: int
    block: str | None
    group: str | None = None
    options: dict = field(default_factory=dict, compare=False)
    checkbox: bool = False
    text: str = field(default='', compare=False)
    part: int | None = None
    conditions: tuple = ()
    parts: tuple = ()

    def slug(self, uri):
        '''The slug of the option *uri* (``None`` for none).'''
        if not uri:
            return None
        return next((slug for slug, option in self.options.items() if option == uri), uri.rsplit('/', 1)[1])

    @property
    def is_id(self):
        '''The ID of the page: the item itself.'''
        return self.external_id and self.set_index and not (self.set_prefix or self.collection_index)

    def index_of(self, position, slug):
        '''The collection index of the *position*-th answer, the option *slug*, of the list.'''
        if self.checkbox and slug in self.options:
            return list(self.options).index(slug)
        return position

    def part_of(self, slug):
        '''The question of a joined answer that has the option *slug*; itself without parts.'''
        return next((part for part in self.parts if slug in part.options), None) if self.parts else self

    def storage(self, page, block=0):
        '''The ``(set_prefix, set_index, set_collection)`` of its value on *page* (in *block*).'''
        if not self.depth:
            return '', page, True
        prefix = '|'.join([str(page)] + ['0'] * (self.depth - 1))
        return prefix, block if self.block else 0, bool(self.block)

    def position(self, value):
        '''The ``(page, block, index)`` of the stored *value*, read as MaRDMO reads it (:func:`~MaRDMO.project.rules.route`).'''
        if self.set_prefix and value.set_prefix:
            page = int(value.set_prefix.split('|')[0])
        elif self.set_prefix:
            page = None                         # no page: MaRDMO does not read it either
        else:
            page = value.set_index
        block = value.set_index if self.block else None
        index = value.collection_index if self.collection_index else None
        return page, block, index


@dataclass(frozen=True)
class Section:
    '''A section of a catalog: its items are the pages (tabs) of the section.

    Attributes:
        name:   Its name in the document (``"formula"``): ``name`` of ``questions.json``.
        title:  Its title in ``questions.json`` (``"Mathematical Formulation"``), the key in MaRDMO.
        key:    Its ``key1`` (``"formulation"``).
        uri:    The attribute of its pages.
        fields: Its questions, :class:`Field`, in the order of ``questions.json``.
    '''
    name: str
    title: str
    key: str
    uri: str
    fields: tuple

    @property
    def id_field(self):
        '''The :class:`Field` that holds the item's ID.'''
        return next(item for item in self.fields if item.is_id)

    def blocks(self):
        '''``{block: [fields]}`` of the questions repeated in blocks.'''
        result = {}
        for item in self.fields:
            if item.block:
                result.setdefault(item.block, []).append(item)
        return result


def joined(fields):
    '''The questions *fields* of one name as one :class:`Field` with all their options.'''
    options = {slug: uri for item in fields for slug, uri in item.options.items()}
    texts = list(dict.fromkeys(item.text for item in fields if item.text))
    return replace(fields[0], options=options, parts=tuple(fields), part=None, conditions=(), text=' / '.join(texts))


def _with_parts(fields, asked):
    '''*fields* of a section, the answers of the same name numbered as parts of one, with their conditions.'''
    places = {}
    for item in fields:
        if not (item.is_id or item.block or item.group):
            places.setdefault(item.name, []).append(item)
    found = {}
    for same in places.values():
        if len(same) < 2:
            continue
        slugs = [slug for item in same for slug in item.options]
        if len(slugs) != len(set(slugs)) or not all(item.option_text and item.collection_index for item in same):
            raise ValueError(f'{same[0].name}: several questions of this name whose options do not tell them apart')
        for number, item in enumerate(same):
            found[item.uri] = replace(item, part=number, conditions=_conditions(asked.get(item.uri)))
    return tuple(found.get(item.uri, item) for item in fields)


def _conditions(question):
    '''The conditions of *question* on the option of another answer: ``((attribute URI, option URI), …)``.'''
    if question is None:
        return ()
    return tuple((condition.source.uri, condition.target_option.uri) for condition in question.conditions.all()
                 if condition.relation == 'eq' and condition.source and condition.target_option)


def _chains(catalog):
    '''``{attribute URI: [questionsets from page to question]}`` of *catalog* (an RDMO catalog).'''
    chains = {}

    def walk(element, chain):
        for child in element.elements:
            if isinstance(child, QuestionSet):
                walk(child, chain + [child])
            elif child.attribute is not None:
                chains.setdefault(child.attribute.uri, chain)

    for section in catalog.elements:
        for page in section.elements:
            walk(page, [])
    return chains


def _questions(catalog):
    '''``{attribute URI: question}`` of *catalog* (the first question of each attribute).'''
    result = {}
    for question in catalog.questions:
        if question.attribute is not None:
            result.setdefault(question.attribute.uri, question)
    return result


def _text(question):
    '''The English text of *question*, without markup (``''`` for none).'''
    if question is None:
        return ''
    with translation.override('en'):
        return strip_tags(question.text or '').strip()


def _options(catalog):
    '''``{attribute URI: {slug: option URI}}`` of the questions of *catalog*, see :class:`Field`.'''
    result = {}
    for question in catalog.questions:
        if question.attribute is None:
            continue
        uris = result.setdefault(question.attribute.uri, [])
        for optionset in question.optionsets.all():
            uris.extend(option.uri for option in optionset.elements if option.uri not in uris)
    return {attribute: _slugs(uris, lambda uri: uri.rsplit('/', 1)[1]) for attribute, uris in result.items()}


def _slugs(uris, slug):
    '''``{slug: URI}`` of *uris*; where two have the same *slug*, their paths.'''
    slugs = [slug(uri) for uri in uris]
    return {(name if slugs.count(name) == 1 else _path(uri)): uri for name, uri in zip(slugs, uris, strict=True)}


def _path(uri):
    return uri.split('/options/', 1)[1]


def _all_options():
    '''``{path: option URI}`` of every option of MaRDMO, sorted by URI in Python: the databases sort by
    their own collation, which puts ``/`` and ``_`` in different orders.'''
    return {_path(uri): uri for uri in sorted(Option.objects.filter(uri__startswith=f'{BASE_URI}options/')
                                              .values_list('uri', flat=True))}


def _foreign_relations(name):
    '''The questions of the publication that relate it to the items of other catalogs, not of the catalog *name*.

    The question set of the publication is shared by all catalogs; each
    catalog asks only the relations of its own routing
    (:attr:`~MaRDMO.core.catalogs.Registration.routing`), and the others are
    neither asked nor read in it.
    '''
    rules = routing()
    titles = {rule: {r[key] for r in rules.get(rule, ()) for key in ('relation', 'relatant')} for rule in rules}
    return set().union(*titles.values()) - titles.get(name, set())


def _name(config, title):
    '''The name in the document of the section or question *config*: its ``name``, else made from its *title*.

    The questions of MaRDMO all have a name (``tests/static/test_exchange_names.py``);
    a module of one's own can do without.
    '''
    return config.get('name') or re.sub(r'[^a-z0-9]+', '-', title.lower()).strip('-')


def layout(catalog):
    '''The :class:`Section` of every section of *catalog* (an RDMO catalog of MaRDMO), by name.

    The questions are the ones MaRDMO reads the catalog with: its question
    set and the publication's; the model basics only the questions it has.
    The publication's relations to the items of other catalogs are left out
    (:func:`_foreign_relations`).

    Raises:
        ValueError: If *catalog* is not one of MaRDMO's, or a question is repeated
            in a collection that is not its last questionset (no question is).
    '''
    entry = catalog_of(catalog)
    if entry is None or not entry.questions:
        raise ValueError(f'{catalog}: not a catalog MaRDMO documents with')
    publication = get_questions('publication')
    foreign = _foreign_relations(entry.name)
    publication = {section: {title: question for title, question in config.items() if title not in foreign}
                   for section, config in publication.items()}
    questions = get_questions(entry.questions) | publication
    if entry.subset:
        questions = catalog_questions(questions, catalog)
    chains, options, asked = _chains(catalog), _options(catalog), _questions(catalog)
    sections, everything = {}, None
    for section, config in questions.items():
        fields = []
        for title, question in config.items():
            if not isinstance(question, dict) or not (question.get('key1') or question.get('key2')):
                continue
            uri = f'{BASE_URI}{question["uri"]}'
            chain, own = chains.get(uri), options.get(uri, {})
            if chain is None:
                # Stored without a question (a publication's citation data): as its flags say
                chain = [None] if question.get('set_prefix') else []
                if question.get('option_text'):
                    own = everything = everything or _all_options()
            if any(qs is not None and qs.is_collection for qs in chain[:-1]):
                raise ValueError(f'{uri}: repeated in a collection that is not its last questionset')
            last = chain[-1] if chain else None
            block = group = None
            if last is not None and last.is_collection:
                block = question.get('block') or last.uri_path.rsplit('/', 1)[1]
            elif question.get('key3'):
                group = question.get('group') or question.get('key2')
            fields.append(Field(_name(question, title), title, uri,
                                *flags(question), depth=len(chain), block=block, group=group, options=own,
                                checkbox=getattr(asked.get(uri), 'widget_type', '') == 'checkbox',
                                text=_text(asked.get(uri))))
        name = _name(config, section)
        sections[name] = Section(name, section, next(f for f in config.values() if isinstance(f, dict))['key1'],
                                 f'{BASE_URI}{config["uri"]}', _with_parts(fields, asked))
    return sections
