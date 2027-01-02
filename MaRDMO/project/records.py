'''Records MaRDMO keeps per page of a project, stored as answers of the project (#350, #359).

The baseline of a portal item's page (:mod:`MaRDMO.project.baseline`, #241)
is such a record, the provenance of imported answers (:mod:`MaRDMO.project.provenance`, #359) another.
A record is one answer of the project for an attribute that no question asks
(:class:`PageRecords`): its text is the record (JSON, the store's business),
its external ID names the page (``<key>:<section>:<page>``), and each page
has a ``collection_index`` of its own (RDMO's import tells answers apart by
their place).  So it lives and dies with the project: snapshots, copies and
RDMO's export and import of a project carry it, and deleting a project
deletes it.  RDMO's interview never shows it, and deleting or copying a tab
does not touch it (RDMO's set operations take only the attributes of the
catalog's questions): the router tells the stores (:func:`forget_page`,
:func:`copy_records`).

- :func:`forget_page`: a page whose ID answer was deleted, or now holds
  another item, loses what each store says it loses
  (:meth:`PageRecords.forget`).
- :func:`follow_internal_write`: MaRDMO's own later write to a page, which
  each store may take in (:meth:`PageRecords.follow`), so that it does not
  look like the user's change.
- :func:`copy_records`: a tab RDMO copied, within the project or from
  another one, gets the records of its original as each store makes them
  over to the copy (:meth:`PageRecords.copied`, #361).  The router finds
  original and copy (:func:`copied_tab`).

A record never breaks what MaRDMO does (:meth:`PageRecords.safely`): each
access runs in a savepoint of its own, and a database error is logged once
and otherwise ignored.  Without the attribute (the questionnaire of this
MaRDMO is not imported) nothing is recorded, which is logged once.
'''
import logging

from django.db import DatabaseError, transaction
from django.db.models import Max, Q
from rdmo.domain.models import Attribute
from rdmo.projects.models import Value

from ..core.constants import BASE_URI

logger = logging.getLogger(__name__)

DOMAIN = f'{BASE_URI}domain/'

# An error is logged once per process, not at every write
_LOGGED = set()

# The stores the router tells about pages and internal writes, in the order they were made: each
# store registers itself when its module is imported (the baseline's by the router, at start-up)
_STORES = []


def _log_once(key, message, *args):
    if key not in _LOGGED:
        _LOGGED.add(key)
        logger.error(message, *args)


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


class PageRecords:
    '''The records of one kind, one answer per page, for the attribute *attribute* (a URI).

    *key* starts the external IDs of the records (``<key>:<section>:<page>``);
    *what* says in the log what is not recorded ("what it loads from the MaRDI
    Portal").  A store that subclasses this says which records a page loses
    (:meth:`forget`) and how MaRDMO's own writes change them (:meth:`follow`).
    '''

    def __init__(self, attribute, key, what):
        self.attribute_uri = attribute
        self.key = key
        self.what = what
        _STORES.append(self)

    def safely(self, action, *args):
        '''Run *action* in a savepoint of its own; on a database error log it (once) and go on without it.'''
        try:
            with transaction.atomic():
                return action(*args)
        except DatabaseError as error:
            _log_once(type(error).__name__, 'MaRDMO could not record %s: %s', self.what, error)
            return None

    def attribute(self):
        '''The attribute of the records, or ``None`` (logged once) if the questionnaire lacks it.'''
        attribute = Attribute.objects.filter(uri=self.attribute_uri).first()
        if attribute is None:
            _log_once(f'attribute:{self.attribute_uri}', 'MaRDMO does not record %s: the attribute %s is missing '
                      '(import the questionnaire of this MaRDMO version).', self.what, self.attribute_uri)
        return attribute

    def external_id(self, section, page):
        return f'{self.key}:{section}:{page}'

    def entries(self, project_id):
        '''The answers holding the records of the project's pages (not those of snapshots).'''
        return Value.objects.filter(project_id=project_id, snapshot=None, attribute__uri=self.attribute_uri)

    def entry(self, project_id, section, page):
        '''The answer holding the record of the page, or ``None``.'''
        return self.entries(project_id).filter(external_id=self.external_id(section, page)).first()

    def save(self, project_id, section, page, text, entry=None):
        '''Store *text* as the record of the page, replacing an earlier one; ``False`` without the attribute.

        *entry* is the page's answer if the caller has read it already.
        '''
        entry = entry or self.entry(project_id, section, page)
        if entry is None:
            attribute = self.attribute()
            if attribute is None:
                return False
            last = self.entries(project_id).aggregate(last=Max('collection_index'))['last']
            entry = Value(project_id=project_id, snapshot=None, attribute=attribute, set_prefix='', set_index=0,
                          collection_index=0 if last is None else last + 1,
                          external_id=self.external_id(section, page))
        entry.text = text
        entry.save()
        return True

    def forget(self, entry, value, deleted):
        '''Whether the record *entry* goes, now that the ID answer *value* of its page changed or was *deleted*.'''
        return True

    def follow(self, entry, value, created=False):
        '''Take MaRDMO's own write of *value* (a new answer if *created*) into the record *entry* of its page.

        By default nothing.
        '''

    def copied(self, text, original, page, item):
        '''The record *text* of a page with the ID *original*, made over to its copy on *page* with the ID *item*.

        ``None`` copies nothing, the default.
        '''
        return None


def forget_page(value, deleted=False):
    '''Drop what the stores keep for the page whose ID answer *value* was *deleted*, or now holds another item.'''
    section = section_of(value.attribute.uri)
    if not section or value.set_prefix or value.attribute.uri != f'{DOMAIN}{section}/id':
        return
    for store in _STORES:
        store.safely(_forget, store, value, section, deleted)


def _forget(store, value, section, deleted):
    entry = store.entry(value.project_id, section, value.set_index)
    if entry is not None and store.forget(entry, value, deleted):
        entry.delete()


def follow_internal_write(value, created=False):
    '''Let the stores take MaRDMO's own write of *value* (a new answer if *created*) into the record of its page.'''
    if value.snapshot_id:
        return
    section = section_of(value.attribute.uri)
    if not section:
        return
    for store in _STORES:
        store.safely(_follow, store, value, section, created)


def _follow(store, value, section, created):
    entry = store.entry(value.project_id, section, page_of(value))
    if entry is not None:
        store.follow(entry, value, created)


def _tab_id(project_id, section, page):
    '''The ID of the page *page* of *section* (its ID answer's external ID), or ``''``.'''
    value = Value.objects.filter(project_id=project_id, snapshot=None, attribute__uri=f'{DOMAIN}{section}/id',
                                 set_prefix='', set_index=page).first()
    return (value.external_id or '') if value else ''


def copied_tab(project_id, source_id, target_id=None, attribute_id=None, set_index=None):
    '''Original and copy of a tab RDMO copied into project *project_id*: ``(project, section, page, ID, page)``.

    Read before MaRDMO gives the copy an ID of its own.  *source_id* is the
    tab's answer RDMO copied (its ``copy_set_value``), the target the tab's
    answer *target_id* (taken over into a tab) or the new tab of
    *attribute_id* at *set_index*.  ``None`` unless the copy holds the
    original's item: a copy RDMO refused, or a tab taken over into one that
    already had another item, gets no records.
    '''
    source = Value.objects.filter(pk=source_id, snapshot=None, set_prefix='').select_related('attribute').first()
    section = section_of(source.attribute.uri) if source and source.attribute else None
    if not section or source.attribute.uri != f'{DOMAIN}{section}':
        return None
    targets = Value.objects.filter(project_id=project_id, snapshot=None, set_prefix='', attribute=source.attribute)
    if target_id is not None:
        target = targets.filter(pk=target_id).first()
    elif attribute_id == source.attribute_id and type(set_index) is int:
        target = targets.filter(set_index=set_index).first()
    else:
        target = None
    if target is None or (source.project_id, source.set_index) == (project_id, target.set_index):
        return None
    original = _tab_id(source.project_id, section, source.set_index)
    if not original or _tab_id(project_id, section, target.set_index) != original:
        return None
    return source.project_id, section, source.set_index, original, target.set_index


def copy_records(project_id, section, copy, source_project_id, source_page, original):
    '''Give the tab *copy* of *section* in project *project_id* the records of its original.

    The original is the page *source_page* of project *source_project_id*
    with the ID *original*; the ID the page *copy* has now (MaRDMO may have
    given it one of its own) is the copy's.  A page that has a record of a store
    keeps it.  Returns the keys of the stores that copied.
    '''
    item = _tab_id(project_id, section, copy)
    return [store.key for store in _STORES
            if store.safely(_copy, store, project_id, section, copy, item, source_project_id, source_page, original)]


def _copy(store, project_id, section, page, item, source_project_id, source_page, original):
    if store.entry(project_id, section, page) is not None:
        return False
    entry = store.entry(source_project_id, section, source_page)
    text = store.copied(entry.text, original, page, item) if entry else None
    if not (text and store.save(project_id, section, page, text)):
        return False
    # The copy's own answers of the tab (its name, its ID) as the copy holds them
    copied = store.entry(project_id, section, page)
    for value in Value.objects.filter(project_id=project_id, snapshot=None, set_prefix='', set_index=page,
                                      attribute__uri__in=[f'{DOMAIN}{section}', f'{DOMAIN}{section}/id']
                                      ).select_related('attribute', 'option'):
        store.follow(copied, value)
    return True
