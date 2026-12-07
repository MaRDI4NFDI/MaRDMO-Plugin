'''The baseline of the MaRDI Portal items a project loaded (#241).

When MaRDMO fills in the page of a MaRDI Portal item, it records the answers
it wrote for that page (:class:`~MaRDMO.models.PortalItem`,
:class:`~MaRDMO.models.BaselineAnswer`).  Curating portal items compares them
with the project's answers and the portal at the export, so that only what
the user changed is changed on the portal.

- :func:`recording`: the router records the pages its handler filled; the
  fill-in reports them (:func:`filled_page`), and at the end of the
  outermost block their answers are copied.  Only pages that were filled,
  not every page written to: an answer the user adds to a portal page is not
  the portal's.
- Selecting an item again replaces its page's baseline.
- MaRDMO's own later writes to such a page (:func:`follow_internal_write`)
  keep the baseline current, so they do not look like the user's changes.
- A page switched to another item, or deleted, loses its baseline
  (:func:`forget_page`); :func:`baseline_of` checks that the page still has
  the item.
- Only items of the MaRDI Portal: a Wikidata item becomes a new item at the
  export.  Copied, imported and older projects have no baseline (safe by
  default).

The baseline never breaks the fill-in (:func:`_safely`): each access to its
tables runs in a savepoint of its own, and a database error (e.g. the tables
are missing because ``migrate`` was not run) is logged and otherwise ignored.
An item without baseline is only protected, never curated.
'''
import logging
from contextlib import contextmanager
from contextvars import ContextVar

from django.db import DatabaseError, transaction
from django.db.models import Q
from rdmo.projects.models import Value

from ..core.constants import BASE_URI
from ..models import BaselineAnswer, PortalItem

logger = logging.getLogger(__name__)

# The pages filled while the router's handler runs: {(project ID, section, page): QID}
_FILLED = ContextVar('mardmo_baseline_filled', default=None)

DOMAIN = f'{BASE_URI}domain/'
# A missing table is logged once per process, not at every write
_LOGGED = set()


def _safely(action, *args):
    '''Run *action* in a savepoint of its own; on a database error log it (once) and go on without a baseline.'''
    try:
        with transaction.atomic():
            return action(*args)
    except DatabaseError as error:
        if type(error).__name__ not in _LOGGED:
            _LOGGED.add(type(error).__name__)
            logger.error('MaRDMO could not record what it loaded from the MaRDI Portal (has '
                         '"python manage.py migrate" been run?): %s', error)
        return None


def section_of(uri):
    '''The section of the attribute *uri* (``…/domain/model/name`` → ``model``), or ``None``.'''
    if not uri or not uri.startswith(DOMAIN):
        return None
    return uri[len(DOMAIN):].split('/', 1)[0]


def page_of(value):
    '''The index of the page the answer *value* is on.'''
    if not value.set_prefix:
        return value.set_index
    return int(value.set_prefix.split('|', 1)[0])


def page_answers(project, section, page):
    '''The answers of the page *page* of *section* (the current ones, not those of snapshots).'''
    tab = f'{DOMAIN}{section}'
    return Value.objects.filter(project=project, snapshot=None).filter(
        Q(attribute__uri=tab) | Q(attribute__uri__startswith=f'{tab}/')).filter(
        Q(set_prefix='', set_index=page) | Q(set_prefix=str(page)) | Q(set_prefix__startswith=f'{page}|'))


@contextmanager
def recording():
    '''Record the baseline of the portal pages filled inside this block (the outermost one records).'''
    if _FILLED.get() is not None:
        yield
        return
    filled = {}
    token = _FILLED.set(filled)
    try:
        yield
    finally:
        _FILLED.reset(token)
    for (project_id, section, page), qid in filled.items():
        _safely(record, project_id, section, page, qid)


def filled_page(project, page_uri, page, external_id):
    '''Report that the fill-in filled the page *page* (of the tab attribute *page_uri*) for *external_id*.'''
    filled = _FILLED.get()
    if filled is None or not page_uri or not (external_id or '').startswith('mardi:'):
        return
    section = section_of(page_uri if page_uri.startswith(BASE_URI) else f'{BASE_URI}{page_uri}')
    if section:
        filled[(project.pk, section, page)] = external_id.split(':', 1)[1]


def record(project_id, section, page, qid):
    '''Copy the answers of the page into its baseline, replacing an earlier one.'''
    PortalItem.objects.filter(project_id=project_id, section=section, page=page).delete()
    item = PortalItem.objects.create(project_id=project_id, section=section, page=page, qid=qid)
    BaselineAnswer.objects.bulk_create([_copy(item, value) for value in
                                        page_answers(project_id, section, page).select_related('attribute', 'option')])
    return item


def _copy(item, value):
    return BaselineAnswer(item=item, attribute=value.attribute.uri, set_prefix=value.set_prefix,
                          set_index=value.set_index, collection_index=value.collection_index,
                          text=value.text or '', option=value.option.uri if value.option else '',
                          external_id=value.external_id or '')


def baseline_of(project, section, page):
    '''The :class:`~MaRDMO.models.PortalItem` of the page, if the page still has its item; else ``None``.'''
    return _safely(_baseline_of, project, section, page)


def _baseline_of(project, section, page):
    item = PortalItem.objects.filter(project=project, section=section, page=page).first()
    if item is None:
        return None
    holds = Value.objects.filter(project=project, snapshot=None, attribute__uri=f'{DOMAIN}{section}/id',
                                 set_prefix='', set_index=page, external_id=f'mardi:{item.qid}').exists()
    return item if holds else None


def _content(attribute, option, external_id, text):
    '''What an answer says, without its place: an item by its ID, an option, or a text.'''
    return attribute, option or '', external_id or '', '' if external_id else (text or '').strip()


def _rows(answers, page):
    '''The answers of the nested sets (rows) of the page *page*: ``{set_index: {content}}``.

    A row is a set of a block of the page (``set_prefix`` = the page), with
    the sets nested in it (``set_prefix`` = ``"<page>|<row>|…"``).  The
    page's own answers are no row.  The blocks of a page number their sets
    alike: a row is read within its block (:class:`LoadedRows`).
    '''
    rows = {}
    for attribute, set_prefix, set_index, option, external_id, text in answers:
        if not set_prefix:
            continue
        parts = set_prefix.split('|')
        if parts[0] != str(page):
            continue
        row = set_index if len(parts) == 1 else int(parts[1])
        rows.setdefault(row, set()).add(_content(attribute, option, external_id, text))
    return rows


class LoadedRows:
    '''Which rows of a portal page are as MaRDMO loaded them (#283).

    A row of a block (its *attributes*) is loaded if everything it holds now
    is in one row of the same block in the baseline, wherever that row was:
    moving rows changes nothing; a row the user added or changed (another
    relation type, another or a further relatant) is not loaded.  A row that
    now holds less than it did is loaded.
    '''

    def __init__(self, current, recorded):
        self._current = current
        self._recorded = list(recorded.values())

    def __call__(self, row, attributes):
        attributes = set(attributes)
        content = {entry for entry in self._current.get(row, set()) if entry[0] in attributes}
        return any(content <= {entry for entry in recorded if entry[0] in attributes} for recorded in self._recorded)


def loaded_rows(project, section, page):
    '''The :class:`LoadedRows` of the page *page* of *section*, or ``None`` if it has no baseline.'''
    return _safely(_loaded_rows, project, section, page)


def _loaded_rows(project, section, page):
    item = _baseline_of(project, section, page)
    if item is None:
        return None
    current = page_answers(project, section, page).values_list(
        'attribute__uri', 'set_prefix', 'set_index', 'option__uri', 'external_id', 'text')
    recorded = item.answers.values_list('attribute', 'set_prefix', 'set_index', 'option', 'external_id', 'text')
    return LoadedRows(_rows(current, page), _rows(recorded, page))


def follow_internal_write(value):
    '''Keep the baseline of the page of *value* current: MaRDMO itself (re)wrote the answer.'''
    if _FILLED.get() is not None or value.snapshot_id:
        # While a page is filled, the baseline is copied at the end
        return
    section = section_of(value.attribute.uri)
    if section:
        _safely(_follow, value, section)


def _follow(value, section):
    item = PortalItem.objects.filter(project_id=value.project_id, section=section, page=page_of(value)).first()
    if item is None:
        return
    item.answers.filter(attribute=value.attribute.uri, set_prefix=value.set_prefix, set_index=value.set_index,
                        collection_index=value.collection_index).delete()
    _copy(item, value).save()


def forget_page(value, deleted=False):
    '''Drop the baseline of the page whose ID answer *value* was *deleted*, or now holds another item.'''
    section = section_of(value.attribute.uri)
    if not section or value.set_prefix or value.attribute.uri != f'{DOMAIN}{section}/id':
        return
    items = PortalItem.objects.filter(project_id=value.project_id, section=section, page=value.set_index)
    identifier = value.external_id or ''
    if not deleted and identifier.startswith('mardi:'):
        items = items.exclude(qid=identifier.split(':', 1)[1])
    _safely(items.delete)
