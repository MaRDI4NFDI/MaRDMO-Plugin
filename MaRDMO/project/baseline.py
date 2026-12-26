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
- MaRDMO's own later writes to such a page keep the baseline current, so
  they do not look like the user's changes
  (:func:`~MaRDMO.project.records.follow_internal_write`).
- A page switched to another item, or deleted, loses its baseline
  (:func:`~MaRDMO.project.records.forget_page`); :func:`baseline_of` checks
  that the page still has the item.
- A copied tab of a portal item, within the project or taken over from
  another one, gets the baseline of its original, its answers on the
  copy's page, with curating off: two tabs of one item are not both
  curated without the user's decision
  (:func:`~MaRDMO.project.records.copy_records`, #361).
- Only items of the MaRDI Portal: a Wikidata item becomes a new item at the
  export.

**Storage.**  MaRDMO has no tables of its own (#350: they tied MaRDMO to
RDMO's project table, which broke deleting projects in a multisite
deployment without MaRDMO).  The baseline of a page is a record of
:mod:`MaRDMO.project.records`: one answer of the project for the attribute
:data:`ATTRIBUTE`, which no question asks, its text the baseline as JSON
(:class:`Baseline`), its external ID ``baseline:<section>:<page>``.  So it
lives and dies with the project, and RDMO's interview never shows it.

The baseline never breaks the fill-in (:meth:`~MaRDMO.project.records.PageRecords.safely`).
Without the attribute (the questionnaire of MaRDMO 0.8.1 is not imported)
nothing is recorded, which is logged once (``manage.py check`` warns,
:func:`MaRDMO.checks.check_baseline_attribute`); a baseline that cannot be
read counts as none.  An item without baseline is only protected, never
curated.
'''
import json
import re
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field

from rdmo.projects.models import Value

from ..core.constants import BASE_URI
from .records import DOMAIN, PageRecords, page_answers, page_of, section_of

__all__ = ['ATTRIBUTE', 'Baseline', 'DOMAIN', 'LoadedRows', 'baseline_of', 'filled_page', 'loaded_rows',
           'page_answers', 'page_of', 'record', 'recording', 'section_of']

# The pages filled while the router's handler runs: {(project ID, section, page): QID}
_FILLED = ContextVar('mardmo_baseline_filled', default=None)

# The attribute of the baseline's answers (in the questionnaire's attributes.xml, no question)
ATTRIBUTE = f'{BASE_URI}domain/mardmo-baseline'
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
        STORE.safely(record, project_id, section, page, qid)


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
    entry = STORE.entry(project_id, section, page)
    if entry is None and STORE.attribute() is None:
        return None
    answers = [_copy(value) for value in page_answers(project_id, section, page).select_related('attribute', 'option')]
    baseline = Baseline(qid=qid, answers=sorted(answers, key=_place))
    STORE.save(project_id, section, page, baseline.dumps(), entry)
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
    return STORE.safely(_baseline_of, project, section, page)


def _baseline_of(project, section, page):
    entry = STORE.entry(getattr(project, 'pk', project), section, page)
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
    return STORE.safely(_loaded_rows, project, section, page)


def _loaded_rows(project, section, page):
    baseline = _baseline_of(project, section, page)
    if baseline is None:
        return None
    current = page_answers(project, section, page).values_list(
        'attribute__uri', 'set_prefix', 'set_index', 'option__uri', 'external_id', 'text')
    recorded = [(attribute, set_prefix, set_index, option, external_id, text)
                for attribute, set_prefix, set_index, _, text, option, external_id in baseline.answers]
    return LoadedRows(_rows(current, page), _rows(recorded, page))


class _BaselineRecords(PageRecords):
    '''The baselines of the pages: what a page loses, and how MaRDMO's own writes keep them current.'''

    def forget(self, entry, value, deleted):
        # A page that still holds the item keeps its baseline
        identifier = value.external_id or ''
        baseline = Baseline.loads(entry.text)
        return deleted or not (identifier.startswith('mardi:') and baseline
                               and baseline.qid == identifier.split(':', 1)[1])

    def follow(self, entry, value):
        if _FILLED.get() is not None:
            # While a page is filled, the baseline is copied at the end
            return
        baseline = Baseline.loads(entry.text)
        if baseline is None:
            return
        answer = _copy(value)
        baseline.answers = sorted([kept for kept in baseline.answers if _place(kept) != _place(answer)] + [answer],
                                  key=_place)
        entry.text = baseline.dumps()
        entry.save()

    def copied(self, text, original, page, item):
        # A copy of a portal item keeps its ID: the same item, its answers on the copy's page, not curated
        baseline = Baseline.loads(text)
        if baseline is None or original != f'mardi:{baseline.qid}' or item != original:
            return None
        answers = [_on_page(answer, page) for answer in baseline.answers]
        return Baseline(qid=baseline.qid, answers=sorted(answers, key=_place)).dumps()


def _on_page(answer, page):
    '''The baseline answer *answer* moved to the page *page* (the first number of its place).'''
    attribute, set_prefix, set_index, *rest = answer
    if set_prefix:
        set_prefix = '|'.join([str(page), *set_prefix.split('|')[1:]])
    else:
        set_index = page
    return (attribute, set_prefix, set_index, *rest)


STORE = _BaselineRecords(ATTRIBUTE, 'baseline', 'what it loads from the MaRDI Portal')
'''The records of the baselines (:mod:`MaRDMO.project.records`).'''
