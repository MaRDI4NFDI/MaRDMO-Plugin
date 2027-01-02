'''What a document says about a portal item beyond what the MaRDI Portal has (#468).

A document may describe an item of the MaRDI Portal with answers of its own.
The import loads the item from the portal too (:func:`MaRDMO.services.write`),
so that its tab has a baseline and is locked as any other tab of a portal
item (:mod:`MaRDMO.project.protection`), and then puts back what the document
says beyond it.  Nothing of the document is lost: what the portal does not
have is an addition, which the preview asks the user about.

:func:`kept` takes the answers of the page out of the project while the
item's handler fills it in, as when the item is selected.  Then it puts back
what the page does not have: another value of a single answer takes its
place, an entry of a list or a row of a block that the portal does not have
goes to the end of it.  If the portal does not answer, the page gets its
answers again as they were.

Selecting an item in the questionnaire does the same (:func:`selected`): what
the page loaded for another item goes, what the user gave stays.

They write without signals, as :func:`~MaRDMO.exchange.document.write_document`.
'''
from contextlib import contextmanager, nullcontext

from rdmo.projects.models import Value

from ..core.ids import is_portal_item
from ..project.baseline import is_own
from ..project.records import page_answers, section_of
from .layout import layout


def _others(project, section, page):
    '''The answers of the page but its own tab and ID answers.'''
    key = section_of(section.uri)
    return [value for value in page_answers(project, key, page).select_related('attribute', 'option')
            if not is_own(value.attribute.uri, value.set_prefix, key)]


def _delete(values):
    Value.objects.filter(pk__in=[value.pk for value in values])._raw_delete('default')


def _create(values):
    '''Store *values*, taken out by :func:`_delete`, again, with their IDs: an open questionnaire can save them.'''
    Value.objects.bulk_create(values)


@contextmanager
def kept(project, section, page, before=None, portal_first=False):
    '''Fill in the page from the portal inside this block, and keep what it says beyond the portal.

    Its tab and its ID stay throughout.  What the page loaded for another item
    (its baseline *before*) is not kept.  Where the portal has another value
    of a single answer, the page's takes its place, or with *portal_first*
    the portal's stays.
    '''
    values = _others(project, section, page)
    if not values:
        yield
        return
    own = _not_loaded(values, before, section) if before else values
    _delete(values)
    try:
        yield
    except BaseException:
        _delete(_others(project, section, page))
        _create(own)
        raise
    _put_back(project, section, page, own, portal_first)


def selected(value, before):
    '''The block in which the handler of the ID answer *value*, just saved in the questionnaire, fills in its page.

    *before* is the last baseline of the page (:func:`~MaRDMO.project.baseline.last_baseline`).
    Of an item selected again nothing is taken away: what the portal no
    longer says is an addition then.
    '''
    if not is_portal_item(value.external_id):
        return nullcontext()
    tab = value.attribute.uri[:-len('/id')]
    section = next((section for section in layout(value.project.catalog).values() if section.uri == tab), None)
    if section is None:
        return nullcontext()
    if before is not None and value.external_id == f'mardi:{before.qid}':
        before = None
    return kept(value.project, section, value.set_index, before, portal_first=True)


def _not_loaded(values, baseline, section):
    '''Those of *values* that *baseline* does not have, as they are and where they are.

    A row the user added something to keeps its other answers (its relation
    type), but not the other loaded entries of its lists.
    '''
    fields = {item.uri: item for item in section.fields}
    loaded = {(*answer[:4], answer[5], answer[6], '' if answer[6] else answer[4].strip())
              for answer in baseline.answers}

    def is_loaded(value):
        uri, *says = _says(value)
        return (uri, value.set_prefix, value.set_index, value.collection_index, *says) in loaded

    singles, lists, rows = _grouped(values, fields)
    own = [value for value in singles.values() if not is_loaded(value)]
    own += [value for entries in lists.values() for value in entries if not is_loaded(value)]
    for (_, _, block), found in rows.items():
        for row in found.values():
            if all(map(is_loaded, row)):
                continue
            own += [value for value in row if not (block and fields[value.attribute.uri].collection_index
                                                   and is_loaded(value))]
    return own


def _says(value):
    '''What an answer says: an option (with its text), an item by its ID, or a text.'''
    return (value.attribute.uri, value.option.uri if value.option else '', value.external_id or '',
            '' if value.external_id else (value.text or '').strip())


def _grouped(values, fields):
    '''*values* by what they belong to: ``(single answers, entries of lists, rows)``.

    ``{attribute: value}``, ``{(attribute, prefix, set): [value]}`` and
    ``{(block or group, prefix, is a block): {row: [value]}}``.  Answers that
    are no question of the section count as entries of a list.
    '''
    singles, lists, rows = {}, {}, {}
    for value in values:
        item = fields.get(value.attribute.uri)
        if item is not None and item.block:
            rows.setdefault((item.block, value.set_prefix, True), {}).setdefault(value.set_index, []).append(value)
        elif item is not None and item.group:
            rows.setdefault((item.group, value.set_prefix, False), {}).setdefault(value.collection_index, []).append(value)
        elif item is None or item.collection_index:
            lists.setdefault((value.attribute.uri, value.set_prefix, value.set_index), []).append(value)
        else:
            singles[value.attribute.uri] = value
    return singles, lists, rows


def _put_back(project, section, page, values, portal_first=False):
    '''Add those of *values* to the page that say something it does not have now.'''
    fields = {item.uri: item for item in section.fields}
    singles, lists, rows = _grouped([value for value in values if value.text or value.option_id or value.external_id],
                                    fields)
    loaded_singles, loaded_lists, loaded_rows = _grouped(_others(project, section, page), fields)
    new = []
    for uri, value in singles.items():
        loaded = loaded_singles.get(uri)
        if loaded is None:
            new.append(value)
        elif not portal_first and _says(loaded) != _says(value):
            # The document's value is shown, the baseline keeps the portal's
            Value.objects.filter(pk=loaded.pk).update(text=value.text, option=value.option,
                                                      external_id=value.external_id)
    for key, entries in lists.items():
        known = loaded_lists.get(key, [])
        checkbox = key[0] in fields and fields[key[0]].checkbox
        said = {_says(value) for value in known}
        taken = {value.collection_index for value in known}
        for value in entries:
            if _says(value) in said:
                continue
            # A checkbox keeps the place of its option, if it is free
            if (known and not checkbox) or value.collection_index in taken:
                value.collection_index = max(taken, default=-1) + 1
            taken.add(value.collection_index)
            new.append(value)
    for key, own in rows.items():
        known = loaded_rows.get(key, {})
        said = [{_says(value) for value in row} for row in known.values()]
        taken = max(known, default=-1)
        for _, row in sorted(own.items()):
            if any({_says(value) for value in row} <= held for held in said):
                continue
            taken += 1
            for value in row:
                if key[2]:
                    value.set_index = taken
                else:
                    value.collection_index = taken
            new.extend(row)
    for value in new:
        value.disabled = False
    _create(new)
