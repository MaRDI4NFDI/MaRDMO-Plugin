'''A documentation as a document of the exchange format, and back (#319).

:func:`read_document` writes a project as a ``mardmo-documentation/1``
document, :func:`write_document` writes a document into an empty project
of its catalog, and :func:`check_document` says what keeps a document from
being written.  The layout of both is the catalog's
(:mod:`MaRDMO.exchange.layout`); the format is described in
``docs/concepts/exchange-format.md``.

A document holds what MaRDMO reads of a project: answers that MaRDMO does
not read (no text and no option, a gap's leftovers) are not in it; the
pages are numbered anew and get their tab names (:func:`~MaRDMO.core.tabs.tab_name`).
'''
from itertools import count, takewhile

from django.db import transaction
from django.utils import timezone
from rdmo.domain.models import Attribute
from rdmo.options.models import Option
from rdmo.projects.models import Value

from .. import QUESTIONNAIRE
from ..core.catalogs import catalog_of
from ..core.ids import (NEW_ITEM, TAG_RE, is_item_id, is_portal_item, is_user_id, item_text, new_publication,
                        new_user_id, source_tag)
from ..core.tabs import tab_name
from ..project.provenance import Provenance, provenance_of, record, recorded_pages
from ..project.records import section_of
from .layout import joined, layout
from .provenance import ID_KEY, PROVENANCE, check_provenance

FORMAT = 'mardmo-documentation/1'
'''The name and version of the format.'''

VERSION = 'questionnaire'
'''The key of the questionnaire series a document was written for (optional, #358).'''

ID, SECTION, ANSWERS, BLOCKS = 'id', 'section', 'answers', 'blocks'

PUBLICATION, NAME, DESCRIPTION, REFERENCES = 'publication', 'name', 'description', 'references'
'''The names of the section and the answers that MaRDMO itself reads in a document.'''


class DocumentError(ValueError):
    '''A document that cannot be written; :attr:`problems` says why.'''

    def __init__(self, problems):
        super().__init__('; '.join(problems))
        self.problems = problems


# Reading

def _entry(item, value):
    '''The entry of the stored *value* of the field *item* in a document.'''
    if item.option_text:
        return {'option': item.slug(value.option_uri), 'text': value.text or ''}
    if item.external_id:
        return {'id': value.external_id, 'text': value.text or ''}
    if value.option_id:
        return item.slug(value.option_uri)
    return value.text


def _ordered(entries):
    '''The entries ``{index: entry}`` as a list in the order of their indices.'''
    return [entries[index] for index in sorted(entries)]


def read_document(project):
    '''The project *project* (of a MaRDMO catalog) as a document of the exchange format.

    With the claims of the provenance that still hold (:func:`_kept_claims`).
    '''
    read = list(_read_pages(project))
    document = {'format': FORMAT, 'catalog': catalog_of(project.catalog).name, VERSION: QUESTIONNAIRE,
                'items': [item for __, __, item in read]}
    provenance = _kept_claims(project, read)
    if provenance:
        document[PROVENANCE] = provenance
    return document


def _read_pages(project):
    '''Every ``(section, page index, item)`` of *project*, the sections in the catalog's order, the pages in theirs.'''
    sections = layout(project.catalog)
    values = {}
    for value in project.values.filter(snapshot=None).select_related('attribute', 'option'):
        if value.attribute is not None:
            values.setdefault(value.attribute.uri, []).append(value)
    for section in sections.values():
        pages = _pages(section, values)
        for index in sorted(pages):
            yield section, index, _item(section, pages[index])


def _pages(section, values):
    '''``{page index: page}`` of *section* in the stored *values* (``{attribute URI: [values]}``).

    A page has the item's ``id`` and its answers by place: ``fields``,
    ``groups`` and ``blocks``, lists as ``{index: entry}``.
    '''
    pages = {}

    def page(index):
        return pages.setdefault(index, {'fields': {}, 'blocks': {}, 'groups': {}})

    for value in values.get(section.uri, []):
        if not value.set_prefix:
            page(value.set_index)
    for item in section.fields:
        for value in values.get(item.uri, []):
            if not (value.option_id or value.text):
                continue                    # MaRDMO does not read it (answers.get_answers)
            index, block, position = item.position(value)
            if index is None:
                continue
            if item.is_id:
                page(index)['id'] = value.external_id
                continue
            entry = _entry(item, value)
            if item.block:
                target = page(index)['blocks'].setdefault(item.block, {}).setdefault(block, {})
                key = item.name
            elif item.group:
                target = page(index)['groups'].setdefault(item.group, {}).setdefault(position, {})
                key, position = item.name, None
            else:
                target, key = page(index)['fields'], item.name
            if position is None:
                target[key] = entry
            else:
                target.setdefault(key, {})[(item.part or 0, position)] = entry
    return pages


def _item(section, page):
    '''The item of a page read by :func:`read_document`.'''
    def plain(entries):
        return {key: _ordered(entry) if isinstance(entry, dict) and _indexed(entry) else entry
                for key, entry in entries.items()}

    answers = plain(_asked(section, page['fields']))
    for group, rows in page['groups'].items():
        answers[group] = _ordered(rows)
    blocks = {name: [plain(row) for row in _ordered(rows)] for name, rows in page['blocks'].items()}
    item = {ID: page.get('id'), SECTION: section.name}
    if answers:
        item[ANSWERS] = answers
    if blocks:
        item[BLOCKS] = blocks
    return item


def _indexed(entry):
    '''Whether *entry* is a list as :func:`_pages` reads it: ``{(part, position): entry}``.'''
    return all(isinstance(key, tuple) for key in entry)


def _asked(section, entries):
    '''*entries* (the answers of a page, by name) without those of a part that RDMO does not ask on it.

    Nobody sees them in the interview, and the document could not be written again (:func:`check_document`).
    '''
    kept = dict(entries)
    for item in section.fields:
        if item.part is None or item.name not in kept or _fits(section, item, entries):
            continue
        left = {place: entry for place, entry in kept.pop(item.name).items() if place[0] != item.part}
        if left:
            kept[item.name] = left
    return kept


def _fits(section, part, answers):
    '''Whether *answers* (of an item of *section*, by name) let RDMO ask the question *part* of a joined answer.

    Also while the answer it depends on is missing: that is for the checks to report.
    '''
    names = {item.uri: item for item in section.fields}
    given = [(names[uri].slug(option), answers[names[uri].name]) for uri, option in part.conditions
             if uri in names and answers.get(names[uri].name)]
    return not given or any(wanted == answer for wanted, answer in given)


# Checking

def fields_of(section):
    '''``(answers, groups, blocks)`` of *section*: ``{name: field}``, ``{group: {name: field}}``, ``{block: {name: field}}``.'''
    answers, groups, blocks = {}, {}, {}
    for item in section.fields:
        if item.is_id:
            continue
        if item.block:
            blocks.setdefault(item.block, {})[item.name] = item
        elif item.group:
            groups.setdefault(item.group, {})[item.name] = item
        elif item.part is None:
            answers[item.name] = item
        else:
            answers[item.name] = joined([*(answers[item.name].parts if item.name in answers else ()), item])
    return answers, groups, blocks


def _references(item, entry):
    '''The item IDs *entry* (of the field *item*) refers to.'''
    if not item.external_id:
        return []
    entries = entry if isinstance(entry, list) else [entry]
    return [e if isinstance(e, str) else (e or {}).get('id') for e in entries]


def _walk(document, sections):
    '''Every ``(item, field, entry)`` of *document* whose section and keys the catalog has.'''
    for item in document.get('items', []):
        section = sections.get(item.get(SECTION))
        if section is None:
            continue
        answers, groups, blocks = fields_of(section)
        for key, entry in (item.get(ANSWERS) or {}).items():
            if key in answers:
                yield item, answers[key], entry
            elif key in groups:
                for row in entry or []:
                    for key3, value in (row or {}).items():
                        if key3 in groups[key]:
                            yield item, groups[key][key3], value
        for name, rows in (item.get(BLOCKS) or {}).items():
            for row in rows or []:
                for key, entry in (row or {}).items():
                    if key in blocks.get(name, {}):
                        yield item, blocks[name][key], entry


def version_hint(document):
    '''A sentence if *document* was written for another questionnaire series than this MaRDMO's, else ``None``.

    Not a problem: the keys of the catalog stay within a format version, and a
    key the catalog no longer has is a problem of :func:`check_document`.  A
    document without the series is not questioned.
    '''
    series = document.get(VERSION)
    if series is None or series == QUESTIONNAIRE:
        return None
    return (f'The document was written for MaRDMO-Questionnaire {series}.x, this MaRDMO works with '
            f'{QUESTIONNAIRE}.x: answers to questions that changed between them may be missing or differ.')


def check_document(document, catalog):
    '''What keeps *document* from being written into a project of *catalog* (an RDMO catalog).

    Returns:
        List of problems, as sentences; empty if it can be written.
    '''
    problems = []
    if document.get('format') != FORMAT:
        problems.append(f'format is {document.get("format")!r}, not {FORMAT!r}')
    if document.get('catalog') != catalog_of(catalog).name:
        problems.append(f'catalog is {document.get("catalog")!r}, not {catalog_of(catalog).name!r}')
    sections = layout(catalog)
    ids = {}
    for number, item in enumerate(document.get('items', []), 1):
        where = f'item {number} ({item.get(ID)})'
        section = sections.get(item.get(SECTION))
        if section is None:
            problems.append(f'{where}: no section {item.get(SECTION)!r} in the catalog')
            continue
        if item.get(ID) is not None:
            if item[ID] in ids:
                problems.append(f'{where}: ID {item[ID]!r} also has item {ids[item[ID]]}')
            ids.setdefault(item[ID], number)
        answers, groups, blocks = fields_of(section)
        for key in item.get(ANSWERS) or {}:
            if key not in answers and key not in groups:
                problems.append(f'{where}: {section.name} has no question {key!r}')
            elif key in groups:
                for row in item[ANSWERS][key] or []:
                    for key3 in set(row or {}) - set(groups[key]):
                        problems.append(f'{where}: {key} has no field {key3!r}')
        for name, rows in (item.get(BLOCKS) or {}).items():
            if name not in blocks:
                problems.append(f'{where}: {section.name} has no block {name!r}')
                continue
            for row in rows or []:
                for key in set(row or {}) - set(blocks[name]):
                    problems.append(f'{where}: block {name} has no question {key!r}')
    for item, question, entry in _walk(document, sections):
        where = f'item {item.get(ID)}, {question.name}'
        if isinstance(entry, list) and not question.collection_index:
            problems.append(f'{where}: one answer, not a list')
            continue
        entries = entry if isinstance(entry, list) else [entry]
        for single in entries:
            if question.option_text or (question.options and not question.external_id):
                slug = single.get('option') if isinstance(single, dict) else single
                if slug not in question.options:
                    problems.append(f'{where}: no option {slug!r}')
                elif question.parts and not _fits(sections[item[SECTION]], question.part_of(slug), item[ANSWERS]):
                    problems.append(f'{where}: {slug!r} does not fit {_depends(sections[item[SECTION]], question, slug, item)}')
            if question.external_id:
                identifier = single if isinstance(single, str) else (single or {}).get('id')
                if not identifier:
                    problems.append(f'{where}: a reference without ID')
                elif identifier not in ids and not is_item_id(identifier):
                    problems.append(f'{where}: {identifier!r} is no item of the document')
                elif identifier not in ids and not (isinstance(single, dict) and single.get('text')):
                    problems.append(f'{where}: {identifier!r} is no item of the document and has no text')
    return problems + check_provenance(document)


def _depends(section, question, slug, item):
    '''The answer of *item* that the option *slug* of the joined *question* does not fit: ``kind 'quantity'``.'''
    sources = {uri for uri, __ in question.part_of(slug).conditions}
    return ', '.join(f'{source.name} {item[ANSWERS].get(source.name)!r}' for source in section.fields
                     if source.uri in sources)


def provenance_hints(document, catalog):
    '''Claims of the provenance of *document* that name no item or answer of it, as sentences.

    Not a problem: such a claim takes nothing from the answers, and the
    answers are written without it.  A document whose provenance has the
    wrong form has its problems instead (:func:`check_document`).
    '''
    provenance = document.get(PROVENANCE)
    if not isinstance(provenance, dict) or check_provenance(document):
        return []
    sections = layout(catalog)
    items = {item.get(ID): item for item in document.get('items', []) if item.get(ID) is not None}
    hints = []
    for number, claim in enumerate(provenance.get('claims', []), 1):
        where = f'Claim {number} of the provenance ({claim["item"]}, {claim["key"]})'
        item = items.get(claim['item'])
        if item is None:
            hints.append(f'{where} is about no item of the document.')
            continue
        problem = _claim_place(claim, item, sections.get(item.get(SECTION)))
        if problem:
            hints.append(f'{where}: {problem}.')
    return hints


def _claim_place(claim, item, section):
    '''Why *claim* names no answer of *item* (of *section*), or ``None``.'''
    key, row = claim['key'], claim.get('row')
    if key == ID_KEY:
        return 'a row of the ID' if row is not None else None
    answers, groups, blocks = fields_of(section)
    if key in answers:
        return f'{key} has no rows' if row is not None else None
    if key in groups:
        rows = (item.get(ANSWERS) or {}).get(key) or []
    elif key in blocks:
        rows = (item.get(BLOCKS) or {}).get(key) or []
    else:
        return f'{section.name} has no question or block {key!r}'
    if row is None:
        return f'which row of {key} is not said'
    if row > len(rows):
        return f'{key} has {len(rows)} rows, not {row}'
    return None


# Provenance (#359): the claims of a document are kept per page of the project
# (MaRDMO.project.provenance), each with the value of its answer at the import

# The fields of a claim kept besides its item and its value
_KEPT = ('key', 'row', 'basis', 'evidence', 'reason', 'verified')
# No answer for a claim
_NOTHING = object()


def record_provenance(project, document):
    '''Keep the claims of the provenance of *document*, just written into *project*, per page; the pages recorded.

    Each claim gets the value of its answer as the project holds it now
    (read back, so with the project's IDs and texts); a claim that names no
    answer of the document is not kept (:func:`provenance_hints`).  A
    document without provenance leaves no record.
    '''
    provenance = document.get(PROVENANCE)
    if not isinstance(provenance, dict) or check_provenance(document) or not provenance.get('claims'):
        return 0
    read = {(section.name, index): (section, index, item) for section, index, item in _read_pages(project)}
    places, counters = {}, {}
    for entry in document.get('items', []):
        page = counters.get(entry.get(SECTION), 0)
        counters[entry.get(SECTION)] = page + 1
        if entry.get(ID) is not None and (entry.get(SECTION), page) in read:
            places.setdefault(entry[ID], read[(entry[SECTION], page)])
    pages = {}
    for claim in provenance['claims']:
        if claim['item'] not in places:
            continue
        section, page, item = places[claim['item']]
        value = _claimed(claim['key'], claim.get('row'), item, section)
        if value is _NOTHING:
            continue
        kept = {key: claim[key] for key in _KEPT if key in claim}
        pages.setdefault((section, page, item[ID]), []).append({**kept, 'value': value})
    recorded = 0
    for (section, page, own), claims in pages.items():
        recorded += record(project.pk, section_of(section.uri), page,
                           Provenance(own, provenance['producer'], provenance.get('date', ''), claims))
    return recorded


def renew_claims(project, section, page):
    '''Keep the claims on the page whose answers grew when the portal's joined them (#468).

    A claim on a list has the whole list as its value (:func:`_claimed`),
    and the list holds the portal's entries too now; a row may be the
    portal's, which says the same and more.
    '''
    key = section_of(section.uri)
    provenance = provenance_of(project, key, page)
    if provenance is None:
        return
    item = next((item for found, index, item in _read_pages(project) if found.uri == section.uri and index == page), None)
    renewed = False
    for claim in provenance.claims:
        if item is None or _still(claim, item, section) is not False:
            continue
        rows = [None] if claim.get('row') is None else count(1)
        for now in takewhile(lambda now: now is not _NOTHING,
                             (_claimed(claim['key'], row, item, section) for row in rows)):
            if _includes(now, claim['value']):
                claim['value'], renewed = now, True
                break
    if renewed:
        record(project.pk, key, page, provenance)


def _includes(now, before):
    '''Whether the plain answer *now* says all that *before* says: a list with its entries, a row with its answers.'''
    if isinstance(now, list) and isinstance(before, list):
        return all(entry in now for entry in before)
    if isinstance(now, dict) and isinstance(before, dict):
        return all(key in now and _includes(now[key], value) for key, value in before.items())
    return now == before


def _claimed(key, row, item, section):
    '''The value of the answer *key* (its row *row*, counted from 1) of *item* (of *section*), plain; or :data:`_NOTHING`.'''
    if key == ID_KEY:
        return item.get(ID) if row is None else _NOTHING
    answers, groups, blocks = fields_of(section)
    if key in blocks:
        entry = (item.get(BLOCKS) or {}).get(key, _NOTHING)
    elif key in answers or key in groups:
        entry = (item.get(ANSWERS) or {}).get(key, _NOTHING)
    else:
        return _NOTHING
    if entry is _NOTHING or (row is None) == (key in blocks or key in groups):
        return _NOTHING
    if row is not None:
        if not isinstance(entry, list) or not 1 <= row <= len(entry):
            return _NOTHING
        entry = entry[row - 1]
    return _plain(entry)


def _plain(entry):
    '''*entry* without the texts of the items it refers to: MaRDMO renames items when it fills them in.'''
    if isinstance(entry, dict):
        if 'id' in entry and set(entry) <= {'id', 'text'}:
            return {'id': entry['id']}
        return {key: _plain(value) for key, value in entry.items()}
    if isinstance(entry, list):
        return [_plain(value) for value in entry]
    return entry


def held_claims(project, read=None):
    '''Every ``(section, page, item, provenance, claims)`` of the pages of *project* that have a record.

    *section* is the section's key (``model``), *page* the page's index,
    *item* the page as the document has it, *provenance* the page's
    :class:`~MaRDMO.project.provenance.Provenance` and *claims* those of its
    claims whose answers still have their value at the import, as claims of
    the document.  A claim on a row names the row it was made on if that
    still holds the value, else the first that does: a deleted row does not
    shift the others.  An answer the user changed is the user's own and has
    no claim.  *read* are the pages as :func:`_read_pages` gives them, read
    here if not given (only if the project has records).
    '''
    recorded = recorded_pages(project)
    if not recorded:
        return
    for section, page, item in (_read_pages(project) if read is None else read):
        place = (section_of(section.uri), page)
        if place not in recorded:
            continue
        provenance = provenance_of(project, *place)
        if provenance is None:
            continue
        claims = []
        for kept in provenance.claims:
            row = _still(kept, item, section)
            if row is False:
                continue
            claim = {'item': item[ID], 'key': kept['key']}
            if row is not None:
                claim['row'] = row
            claim.update({key: kept[key] for key in _KEPT[2:] if key in kept})
            claims.append(claim)
        yield place[0], page, item, provenance, claims


def _kept_claims(project, read):
    '''The provenance block of the claims of *project* that still hold (:func:`held_claims`), or ``None``.'''
    claims, origin = [], None
    for __, __, __, provenance, held in held_claims(project, read):
        origin = origin or provenance
        claims.extend(held)
    if not claims:
        return None
    block = {'producer': origin.producer}
    if origin.date:
        block['date'] = origin.date
    block['claims'] = claims
    # A record is an ordinary answer: one that RDMO's import brought in with another form gives no block
    return None if check_provenance({PROVENANCE: block}) else block


def _still(kept, item, section):
    '''Whether the claim *kept* still holds on *item*: ``False``, or ``None`` (no row), or the row it is on now.'''
    row = kept.get('row')
    if row is None:
        return None if _claimed(kept['key'], None, item, section) == kept['value'] else False
    original = _claimed(kept['key'], row, item, section)
    if original == kept['value']:
        return row
    number = 1
    while (current := _claimed(kept['key'], number, item, section)) is not _NOTHING:
        if current == kept['value']:
            return number
        number += 1
    return False


# Writing

def write_document(project, document):
    '''Write *document* into *project*, an empty project of the document's catalog.

    The answers are saved as they are, without signals: MaRDMO's handlers,
    which fill in items from the portal, do not run.  IDs that are no item
    ID (:func:`~MaRDMO.core.ids.is_item_id`), and missing ones, become new
    ``user:`` IDs.  A reference without text gets the text of the item it
    refers to (:func:`~MaRDMO.core.ids.item_text`); a new publication
    (``new:doi:…``) without name is named by its identifier (``doi:…``), as
    the interview names it.  The ID of an item of the project's own has the
    text "new item", as in the interview, a new publication its identifier.

    Every text that refers to an item ends with the item's source tag, as the
    dropdowns store it, so that the interview draws it as a filled dropdown
    (``selected-layout.js``): a text without it gets it.  An item of the
    portal or Wikidata given by its ID alone has no name in the document: its
    ID stands for it until it is filled in from there
    (:func:`MaRDMO.services.write`).

    Returns:
        ``{ID in the document: ID in the project}`` of the items whose ID changed.

    Raises:
        DocumentError: If the document cannot be written (:func:`check_document`),
            or *project* has answers already.
    '''
    problems = check_document(document, project.catalog)
    if project.values.exists():
        problems.append(f'project {project.pk} has answers already')
    if problems:
        raise DocumentError(problems)
    sections = layout(project.catalog)
    catalog = catalog_of(project.catalog).name
    items = document.get('items', [])
    renamed = {}
    for item in items:
        if not is_item_id(item.get(ID)):
            renamed[item.get(ID) if item.get(ID) is not None else id(item)] = new_user_id()

    def identifier(item):
        key = item.get(ID) if item.get(ID) is not None else id(item)
        return renamed.get(key, key)

    texts = {}
    for item in items:
        answers = item.get(ANSWERS) or {}
        name = answers.get(NAME, '') or _identifier_label(item.get(ID))
        if not name and is_portal_item(item.get(ID)):
            name = item.get(ID)
        texts[item.get(ID)] = item_text(name, answers.get(DESCRIPTION, ''), identifier(item))

    attributes = {a.uri: a for a in Attribute.objects.filter(uri__in=_uris(sections))}
    options = {o.uri: o for o in Option.objects.filter(uri__in=_option_uris(sections))}
    values = []

    def add(uri, set_prefix, set_index, set_collection, collection_index=0, text='', option=None, external_id=''):
        values.append(Value(project=project, attribute=attributes[uri], set_prefix=set_prefix,
                            set_index=set_index, set_collection=set_collection, collection_index=collection_index,
                            text=text or '', option=options[option] if option else None,
                            external_id=external_id or '', value_type='text'))

    def put(question, entry, page, block=0):
        if question.parts:
            for part in question.parts:
                put(part, [single for single in (entry if isinstance(entry, list) else [entry])
                           if single.get('option') in part.options], page, block)
            return
        set_prefix, set_index, set_collection = question.storage(page, block)
        entries = entry if question.collection_index and isinstance(entry, list) else [entry]
        for position, single in enumerate(entries):
            text, option, external_id = _stored(question, single, renamed, texts)
            slug = single.get('option') if isinstance(single, dict) else single
            add(question.uri, set_prefix, set_index, set_collection, question.index_of(position, slug),
                text, option, external_id)

    counters = {}
    for item in items:
        section = sections[item[SECTION]]
        page = counters.setdefault(section.name, 0)
        counters[section.name] += 1
        add(section.uri, '', page, True, text=tab_name(catalog, section.uri, '', page))
        own = identifier(item)
        add(section.id_field.uri, '', page, True, text=_page_text(item, own, texts), external_id=own)
        answers, groups, blocks = fields_of(section)
        for key, entry in (item.get(ANSWERS) or {}).items():
            if key in answers:
                put(answers[key], entry, page)
                continue
            for position, row in enumerate(entry or []):
                for key3, single in row.items():
                    question = groups[key][key3]
                    set_prefix, set_index, set_collection = question.storage(page)
                    text, option, external_id = _stored(question, single, renamed, texts)
                    add(question.uri, set_prefix, set_index, set_collection, position, text, option, external_id)
        for name, rows in (item.get(BLOCKS) or {}).items():
            for block, row in enumerate(rows):
                for key, entry in row.items():
                    put(blocks[name][key], entry, page, block)
    now = timezone.now()
    for value in values:
        value.created = value.updated = now
    with transaction.atomic():
        Value.objects.bulk_create(values)
    return {key: value for key, value in renamed.items() if isinstance(key, str)}


def _page_text(item, own, texts):
    '''The text of the ID answer of *item*'s page, whose ID in the project is *own*.

    As the interview stores it: the text of an item of the portal or
    Wikidata; for a publication of the project's own the identifier it was
    selected by (``doi:… [project]``: of a new publication, else from its
    references, :func:`_selected_by`); "new item" for any other item of the
    project's own (its page has its name).
    '''
    if not is_user_id(own):
        return texts[item.get(ID)]
    label = _identifier_label(item.get(ID))
    if not label and item.get(SECTION) == PUBLICATION:
        label = _selected_by((item.get(ANSWERS) or {}).get(REFERENCES) or [])
    return item_text(label, '', own) if label else NEW_ITEM


# The schemes of a publication's references (option slugs), in the order a
# publication is most likely selected by: an arXiv paper by its arXiv ID, not
# by its DataCite DOI
_SCHEMES = {'arxiv-id': 'arxiv', 'zbmath-zbl-number': 'zbmath', 'zbmath-de-number': 'zbmath'}


def _selected_by(references):
    '''``scheme:identifier`` of the publication with *references*, as its dropdown names it, or ``''``.

    A DOI (not an arXiv paper's), else the arXiv ID, the zbMATH number, the
    arXiv paper's DOI.
    '''
    found = {}
    for reference in references:
        if isinstance(reference, dict) and reference.get('text'):
            found.setdefault(reference.get('option'), reference['text'])
    doi = found.get('doi', '')
    if doi and not doi.lower().startswith('10.48550/arxiv.'):
        return f'doi:{doi}'
    for option, scheme in _SCHEMES.items():
        if option in found:
            return f'{scheme}:{found[option]}'
    return f'doi:{doi}' if doi else ''


def _identifier_label(identifier):
    '''The label of the new publication *identifier* (``new:doi:10.1/x`` → ``doi:10.1/x``), else ``''``.'''
    typed = new_publication(identifier)
    return f'{typed[0]}:{typed[1]}' if typed else ''


def _stored(question, entry, renamed, texts):
    '''``(text, option URI, external ID)`` of *entry* of the field *question*.

    The text of an item answer: the entry's text with the item's source tag,
    else the text of the item (:func:`write_document`).
    '''
    if question.option_text:
        return entry.get('text', ''), question.options[entry['option']], ''
    if question.external_id:
        if isinstance(entry, str):
            entry = {'id': entry}
        identifier = entry['id']
        own = renamed.get(identifier, identifier)
        return _tagged(entry.get('text') or '', own) or texts.get(identifier, ''), None, own
    if question.options and entry in question.options:
        return '', question.options[entry], ''
    return entry, None, ''


def _tagged(text, identifier):
    '''*text* ("Label (Description)") with the source tag of the item *identifier*, as the dropdowns store it.'''
    tag = source_tag(identifier)
    if not text or not tag or TAG_RE.search(text):
        return text
    return f'{text} [{tag}]'


def _uris(sections):
    return {s.uri for s in sections.values()} | {f.uri for s in sections.values() for f in s.fields}


def _option_uris(sections):
    return {uri for s in sections.values() for f in s.fields for uri in f.options.values()}
