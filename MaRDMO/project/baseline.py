'''The baseline of the MaRDI Portal items a project loaded (#241), stored as answers of the project (#350).

When MaRDMO fills in the page of a MaRDI Portal item, it records the answers
it wrote for that page.  Curating portal items compares them with the
project's answers and the portal at the export, so that only what the user
changed is changed on the portal; the export's checks already read them
(:func:`loaded_rows`, #283).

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
  export.

**Storage.**  MaRDMO has no tables of its own (#350: they tied MaRDMO to
RDMO's project table, which broke deleting projects in a multisite
deployment without MaRDMO).  The baseline of a page is one answer of the
project for the attribute :data:`ATTRIBUTE`, which no question asks: its
text is the baseline as JSON (:class:`Baseline`), its external ID names the
page (``baseline:<section>:<page>``), and each page has a
``collection_index`` of its own (RDMO's import tells answers apart by their
place).  So it lives and dies with the project: snapshots, copies and RDMO's
export and import of a project carry it, and deleting a project deletes it.
RDMO's interview never shows it, and deleting or copying a tab does not touch
it (RDMO's set operations take only the attributes of the catalog's
questions): :func:`forget_page` follows the tabs.

The baseline never breaks the fill-in (:func:`_safely`): each access runs in
a savepoint of its own, and a database error is logged and otherwise
ignored.  Without the attribute (the questionnaire of MaRDMO 0.8.1 is not
imported) nothing is recorded, which is logged once (``manage.py check``
warns, :func:`MaRDMO.checks.check_baseline_attribute`); a baseline that
cannot be read counts as none.  An item without baseline is only protected,
never curated.
'''
import json
import logging
import re
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field

from django.db import DatabaseError, transaction
from django.db.models import Max, Q
from rdmo.domain.models import Attribute
from rdmo.projects.models import Value

from ..core.constants import BASE_URI

logger = logging.getLogger(__name__)

# The pages filled while the router's handler runs: {(project ID, section, page): QID}
_FILLED = ContextVar('mardmo_baseline_filled', default=None)

DOMAIN = f'{BASE_URI}domain/'
# The attribute of the baseline's answers (in the questionnaire's attributes.xml, no question)
ATTRIBUTE = f'{DOMAIN}mardmo-baseline'
# The external ID of the answer of a page's baseline: baseline:<section>:<page>
_KEY = 'baseline:{}:{}'
# An error is logged once per process, not at every write
_LOGGED = set()
# What a baseline's JSON holds: the item's QID and RDMO's set prefixes (numbers joined by |)
_QID = re.compile(r'Q[0-9]+')
_SET_PREFIX = re.compile(r'(?:[0-9]+(?:\|[0-9]+)*)?')


@dataclass
class Baseline:
    '''The baseline of a page: the item's QID, the answers as MaRDMO wrote them, and the switch for curating.

    *answers* are ``(attribute, set_prefix, set_index, collection_index,
    text, option, external_id)``; *curate* unlocks curating the item on the
    portal (#241; off until the user switches it on).
    '''

    qid: str
    answers: list = field(default_factory=list)
    curate: bool = False

    def dumps(self):
        return json.dumps({'qid': self.qid, 'curate': self.curate, 'answers': self.answers}, ensure_ascii=False)

    @classmethod
    def loads(cls, text):
        '''The baseline of the JSON *text*, or ``None`` if it cannot be read.

        The baseline is an ordinary answer, so RDMO's XML import or its API
        can bring in any text: whatever does not have the shape MaRDMO writes
        (:func:`_copy`) counts as no baseline, so that no reader of the
        baseline breaks on it.
        '''
        try:
            data = json.loads(text or '')
        except (ValueError, TypeError):
            return None
        if not isinstance(data, dict):
            return None
        qid, curate, answers = data.get('qid'), data.get('curate', False), data.get('answers')
        if not (isinstance(qid, str) and _QID.fullmatch(qid) and isinstance(curate, bool)
                and isinstance(answers, list) and all(map(_valid_answer, answers))):
            return None
        return cls(qid=qid, curate=curate, answers=[tuple(answer) for answer in answers])


def _valid_answer(answer):
    '''Whether *answer* (from JSON) has the shape of :func:`_copy`.'''
    if not isinstance(answer, list) or len(answer) != 7:
        return False
    attribute, set_prefix, set_index, collection_index, text, option, external_id = answer
    return (all(isinstance(part, str) for part in (attribute, set_prefix, text, option, external_id))
            and _SET_PREFIX.fullmatch(set_prefix) is not None
            and all(type(index) is int for index in (set_index, collection_index)))


def _log_once(key, message, *args):
    if key not in _LOGGED:
        _LOGGED.add(key)
        logger.error(message, *args)


def _safely(action, *args):
    '''Run *action* in a savepoint of its own; on a database error log it (once) and go on without a baseline.'''
    try:
        with transaction.atomic():
            return action(*args)
    except DatabaseError as error:
        _log_once(type(error).__name__, 'MaRDMO could not record what it loaded from the MaRDI Portal: %s', error)
        return None


def _attribute():
    '''The attribute of the baseline (:data:`ATTRIBUTE`), or ``None`` (logged once) if the questionnaire lacks it.'''
    attribute = Attribute.objects.filter(uri=ATTRIBUTE).first()
    if attribute is None:
        _log_once('attribute', 'MaRDMO does not record what it loads from the MaRDI Portal: the attribute %s is '
                  'missing (import the questionnaire of this MaRDMO version).', ATTRIBUTE)
    return attribute


def _entries(project_id):
    '''The answers holding the baselines of the project's pages (not those of snapshots).'''
    return Value.objects.filter(project_id=project_id, snapshot=None, attribute__uri=ATTRIBUTE)


def _entry(project_id, section, page):
    '''The answer holding the baseline of the page, or ``None``.'''
    return _entries(project_id).filter(external_id=_KEY.format(section, page)).first()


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
    '''Copy the answers of the page into its baseline, replacing an earlier one; ``None`` without the attribute.'''
    attribute = _attribute()
    if attribute is None:
        return None
    answers = [_copy(value) for value in page_answers(project_id, section, page).select_related('attribute', 'option')]
    baseline = Baseline(qid=qid, answers=sorted(answers, key=_place))
    entry = _entry(project_id, section, page)
    if entry is None:
        last = _entries(project_id).aggregate(last=Max('collection_index'))['last']
        entry = Value(project_id=project_id, snapshot=None, attribute=attribute, set_prefix='', set_index=0,
                      collection_index=0 if last is None else last + 1, external_id=_KEY.format(section, page))
    entry.text = baseline.dumps()
    entry.save()
    return baseline


def _copy(value):
    '''An answer of a page as the baseline holds it.'''
    return (value.attribute.uri, value.set_prefix, value.set_index, value.collection_index, value.text or '',
            value.option.uri if value.option else '', value.external_id or '')


def _place(answer):
    '''The place of a baseline answer: attribute, set_prefix, set_index, collection_index.'''
    return answer[:4]


def baseline_of(project, section, page):
    '''The :class:`Baseline` of the page, if the page still has its item; else ``None``.'''
    return _safely(_baseline_of, project, section, page)


def _baseline_of(project, section, page):
    entry = _entry(getattr(project, 'pk', project), section, page)
    baseline = Baseline.loads(entry.text) if entry else None
    if baseline is None:
        return None
    holds = Value.objects.filter(project=project, snapshot=None, attribute__uri=f'{DOMAIN}{section}/id',
                                 set_prefix='', set_index=page, external_id=f'mardi:{baseline.qid}').exists()
    return baseline if holds else None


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
    baseline = _baseline_of(project, section, page)
    if baseline is None:
        return None
    current = page_answers(project, section, page).values_list(
        'attribute__uri', 'set_prefix', 'set_index', 'option__uri', 'external_id', 'text')
    recorded = [(attribute, set_prefix, set_index, option, external_id, text)
                for attribute, set_prefix, set_index, _, text, option, external_id in baseline.answers]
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
    entry = _entry(value.project_id, section, page_of(value))
    baseline = Baseline.loads(entry.text) if entry else None
    if baseline is None:
        return
    answer = _copy(value)
    baseline.answers = sorted([kept for kept in baseline.answers if _place(kept) != _place(answer)] + [answer],
                              key=_place)
    entry.text = baseline.dumps()
    entry.save()


def forget_page(value, deleted=False):
    '''Drop the baseline of the page whose ID answer *value* was *deleted*, or now holds another item.'''
    section = section_of(value.attribute.uri)
    if not section or value.set_prefix or value.attribute.uri != f'{DOMAIN}{section}/id':
        return
    _safely(_forget, value, section, deleted)


def _forget(value, section, deleted):
    entry = _entry(value.project_id, section, value.set_index)
    if entry is None:
        return
    identifier = value.external_id or ''
    baseline = Baseline.loads(entry.text)
    if not deleted and identifier.startswith('mardi:') and baseline and baseline.qid == identifier.split(':', 1)[1]:
        return
    entry.delete()
