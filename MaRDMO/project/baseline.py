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
- Selecting an item again replaces its page's baseline.  Selecting another
  one first removes what the page loaded for the item before
  (:mod:`MaRDMO.exchange.additions`); a page whose item is cleared keeps its
  baseline for that, unlocked.
- MaRDMO's own later writes to such a page keep the baseline current, so
  they do not look like the user's changes
  (:func:`~MaRDMO.project.records.follow_internal_write`).  A new answer
  MaRDMO writes joins the baseline of a locked page, where nobody else can add
  any (#468); on a curated page it stays the user's (e.g. in a row the user
  added).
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
- The baseline locks what it holds while curating is off (#241): whenever a
  page's baseline is saved, followed or forgotten, RDMO's ``disabled`` is set
  on exactly its locked answers (:func:`lock`, :func:`locked_places`);
  :mod:`MaRDMO.project.protection` guards them.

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

from django.db.models import Q
from rdmo.projects.models import Value

from ..core.constants import BASE_URI
from .records import DOMAIN, PageRecords, page_answers, page_of, section_of

__all__ = ['ATTRIBUTE', 'Baseline', 'DOMAIN', 'LoadedRows', 'baseline_of', 'filled_page', 'is_own', 'lock',
           'locked_places', 'loaded_pages', 'loaded_places', 'loaded_rows', 'page_answers', 'page_of', 'places', 'record',
           'as_loaded', 'loaded_values', 'curated_pages', 'last_baseline', 'loaded_references',
           'recording', 'relock', 'section_of']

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
def recording(own=()):
    '''Record the baseline of the portal pages filled inside this block (the outermost one records).

    *own*: the places (:func:`places`) of answers the pages had before, which are not the portal's.
    '''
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
        STORE.safely(record, project_id, section, page, qid, own)


def filled_page(project, page_uri, page, external_id):
    '''Report that the fill-in filled the page *page* (of the tab attribute *page_uri*) for *external_id*.'''
    filled = _FILLED.get()
    if filled is None or not page_uri or not (external_id or '').startswith('mardi:'):
        return
    section = section_of(page_uri if page_uri.startswith(BASE_URI) else f'{BASE_URI}{page_uri}')
    if section:
        filled[(project.pk, section, page)] = external_id.split(':', 1)[1]


def places(project, section, page):
    '''The places of the answers of the page: ``{(attribute, set_prefix, set_index, collection_index)}``.'''
    return set(page_answers(project, section, page).values_list('attribute__uri', 'set_prefix', 'set_index',
                                                                'collection_index'))


def record(project_id, section, page, qid, own=()):
    '''Copy the answers of the page into its baseline, replacing an earlier one; ``None`` without the attribute.

    Those at the places *own* are left out: the user's, not the portal's.
    '''
    entry = STORE.entry(project_id, section, page)
    if entry is None and STORE.attribute() is None:
        return None
    answers = [_copy(value) for value in page_answers(project_id, section, page).select_related('attribute', 'option')]
    baseline = Baseline(qid=qid, answers=sorted((answer for answer in answers if _place(answer) not in own),
                                                key=_place))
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


def last_baseline(project, section, page):
    '''The :class:`Baseline` stored for the page, also if the page holds another item or none by now; else ``None``.'''
    def read():
        entry = STORE.entry(getattr(project, 'pk', project), section, page)
        return Baseline.loads(entry.text) if entry else None
    return STORE.safely(read)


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
    '''The answers of the sets (rows) of the page *page*: ``{set_index: {content}}``.

    A row is a set of a block of the page, numbered as the checks number it
    (``MaRDMO.export.checks.row_of``): by its own set index, whether the
    block is the page's (``set_prefix`` = the page: the relations) or nested
    in a set of it (``"<page>|…"``: the symbol table of a formula, the pairs
    of a process step).  The page's own answers are no row.  The blocks of a
    page number their sets alike: a row is read within its block
    (:class:`LoadedRows`).  Until #241, a nested row counted as the row of
    the set it is nested in, so the checks found no row after the first.
    '''
    rows = {}
    for attribute, set_prefix, set_index, option, external_id, text in answers:
        if not set_prefix or set_prefix.split('|')[0] != str(page):
            continue
        rows.setdefault(set_index, set()).add(_content(attribute, option, external_id, text))
    return rows


class LoadedRows:
    '''Which rows of a portal page are as MaRDMO loaded them (#283).

    A row of a block (its *attributes*) is loaded if everything it holds now
    is in one row of the same block in the baseline, wherever that row was:
    moving rows changes nothing; a row the user added or changed (another
    relation type, another or a further relatant) is not loaded.  A row that
    now holds less than it did is loaded: a locked page loses nothing, so
    what it lacks the portal item lacks.  Not on a curated page (*strict*,
    #241): there the user removed it, and the row is loaded only if it holds
    exactly what it held (a row holding nothing of the block is judged as
    before).
    '''

    def __init__(self, current, recorded, strict=False):
        self._current = current
        self._recorded = list(recorded.values())
        self._strict = strict

    def __call__(self, row, attributes):
        attributes = set(attributes)
        content = {entry for entry in self._current.get(row, set()) if entry[0] in attributes}
        for recorded in self._recorded:
            held = {entry for entry in recorded if entry[0] in attributes}
            # A row with nothing of the block left as before
            same = content == held if self._strict and content else content <= held
            if same:
                return True
        return False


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
    return LoadedRows(_rows(current, page), _rows(recorded, page), strict=baseline.curate)


class _BaselineRecords(PageRecords):
    '''The baselines of the pages: what a page loses, and how MaRDMO's own writes keep them current.'''

    def save(self, project_id, section, page, text, entry=None):
        saved = super().save(project_id, section, page, text, entry)
        if saved:
            lock(project_id, section, page)
        return saved

    def forget(self, entry, value, deleted):
        # A page that still holds the item keeps its baseline
        identifier = value.external_id or ''
        if not identifier and not deleted:
            # Cleared: nothing is locked, but the item chosen next takes the place of what this one loaded
            unlock(value.project_id, section_of(value.attribute.uri), value.set_index)
            return False
        baseline = Baseline.loads(entry.text)
        gone = deleted or not (identifier.startswith('mardi:') and baseline
                               and baseline.qid == identifier.split(':', 1)[1])
        if gone:
            unlock(value.project_id, section_of(value.attribute.uri), value.set_index)
        return gone

    def follow(self, entry, value, created=False):
        if _FILLED.get() is not None:
            # While a page is filled, the baseline is copied at the end
            return
        baseline = Baseline.loads(entry.text)
        if baseline is None:
            return
        answer = _copy(value)
        if _place(answer) not in {_place(kept) for kept in baseline.answers} and (baseline.curate or not created):
            # A place the baseline does not have: the user's (e.g. a row the user added, or an import brought)
            return
        baseline.answers = sorted([kept for kept in baseline.answers if _place(kept) != _place(answer)] + [answer],
                                  key=_place)
        entry.text = baseline.dumps()
        entry.save()
        lock(value.project_id, section_of(value.attribute.uri), page_of(value))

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


def is_own(uri, set_prefix, section):
    """Whether the answer at *uri* and *set_prefix* is the page's own tab or ID answer (never locked)."""
    return not set_prefix and uri in (f'{DOMAIN}{section}', f'{DOMAIN}{section}/id')


def locked_places(baseline, section):
    """``{(attribute, set_prefix, set_index, collection_index)}`` locked by *baseline* of a page of *section*.

    None while curating, or without baseline.  The page's own tab and ID
    answers stay free: choosing another item for the page changes no statement.
    """
    if baseline is None or baseline.curate:
        return set()
    return {_place(answer) for answer in baseline.answers if not is_own(answer[0], answer[1], section)}


def _page_filter(section, page):
    """The answers of the page *page* of *section*, as a filter (as :func:`page_answers` selects them)."""
    tab = f'{DOMAIN}{section}'
    return ((Q(attribute__uri=tab) | Q(attribute__uri__startswith=f'{tab}/'))
            & (Q(set_prefix='', set_index=page) | Q(set_prefix=str(page)) | Q(set_prefix__startswith=f'{page}|')))


def lock(project, section, page):
    """Set RDMO's ``disabled`` on the locked answers of the page, and clear it on its other answers.

    ``update()``: the answers keep their ``updated`` time (an open
    questionnaire can still save the free ones) and no signal is sent.
    """
    project_id = getattr(project, 'pk', project)
    places = locked_places(_baseline_of(project_id, section, page), section)
    answers = page_answers(project_id, section, page).values_list(
        'pk', 'attribute__uri', 'set_prefix', 'set_index', 'collection_index', 'disabled')
    locked, free = [], []
    for pk, *place, disabled in answers:
        if (tuple(place) in places) != disabled:
            (locked if not disabled else free).append(pk)
    if locked:
        Value.objects.filter(pk__in=locked).update(disabled=True)
    if free:
        Value.objects.filter(pk__in=free).update(disabled=False)


def unlock(project, section, page):
    """Clear RDMO's ``disabled`` on all answers of the page (it loses its baseline)."""
    Value.objects.filter(project=project, snapshot=None, disabled=True).filter(_page_filter(section, page)).update(
        disabled=False)


def relock(project):
    """Set RDMO's ``disabled`` anew on every page of the project that has disabled answers or a baseline.

    RDMO copies the flag with the answers it copies (a tab, the import from
    the parent project): a copy that got no baseline (an own ID, or a copy
    MaRDMO could not read) must not stay greyed out.
    """
    project_id = getattr(project, 'pk', project)
    pages = set(loaded_pages(project_id))
    for uri, set_prefix, set_index in Value.objects.filter(
            project_id=project_id, snapshot=None, disabled=True).values_list('attribute__uri', 'set_prefix',
                                                                             'set_index').distinct():
        section = section_of(uri)
        if section:
            pages.add((section, int(set_prefix.split('|', 1)[0]) if set_prefix else set_index))
    for section, page in pages:
        lock(project_id, section, page)


def loaded_pages(project):
    """``{(section, page): Baseline}`` of the project's pages that have a baseline and still hold its item."""
    pages = {}
    for external_id in STORE.entries(getattr(project, 'pk', project)).values_list('external_id', flat=True):
        _, section, page = (external_id or '::').split(':', 2)
        baseline = baseline_of(project, section, int(page)) if page.isdigit() else None
        if baseline is not None:
            pages[(section, int(page))] = baseline
    return pages


def loaded_places(project):
    """The places of all answers the project's pages loaded from the MaRDI Portal (curated or not)."""
    return {_place(answer) for (section, _), baseline in loaded_pages(project).items()
            for answer in baseline.answers if not is_own(answer[0], answer[1], section)}


def loaded_references(project, external_id):
    """The places where the project's pages loaded a reference to the item *external_id* (curated or not)."""
    return {_place(answer) for baseline in loaded_pages(project).values()
            for answer in baseline.answers if answer[6] == external_id}


def curated_pages(project):
    """``{(section, page): Baseline}`` of the pages of the project whose item is being curated (#241)."""
    return {place: baseline for place, baseline in loaded_pages(project).items() if baseline.curate}


@dataclass(frozen=True)
class LoadedAnswer:
    '''An answer of a baseline in the shape of RDMO's ``Value``, as the readers of the answers use it.'''

    attribute_uri: str
    set_prefix: str
    set_index: int
    collection_index: int
    text: str
    option_uri: str
    external_id: str

    @property
    def option(self):
        return self.option_uri or None


_AS_LOADED = ContextVar('mardmo_as_loaded', default=None)


@contextmanager
def as_loaded(pages):
    '''Inside this block the answers of *pages* (``{(section, page): Baseline}``) are read as MaRDMO loaded them.

    The export of a curated item compares the documentation as it is with
    the documentation as it was loaded (#241, :func:`loaded_values`).
    '''
    token = _AS_LOADED.set(dict(pages))
    try:
        yield
    finally:
        _AS_LOADED.reset(token)


def loaded_values(values, uri):
    '''*values*, the project's answers of the attribute *uri*, with the pages of :func:`as_loaded` as loaded.

    Outside :func:`as_loaded` *values* as they are.  Inside, the answers of
    those pages are left out and their baseline's answers of *uri* come in
    their place (:class:`LoadedAnswer`).
    '''
    pages = _AS_LOADED.get()
    section = section_of(uri)
    replaced = {page: baseline for (key, page), baseline in (pages or {}).items() if key == section}
    if not replaced:
        return values
    answers = [value for value in values if page_of(value) not in replaced]
    for baseline in replaced.values():
        answers.extend(LoadedAnswer(*answer) for answer in baseline.answers if answer[0] == uri)
    return answers


STORE = _BaselineRecords(ATTRIBUTE, 'baseline', 'what it loads from the MaRDI Portal')
'''The records of the baselines (:mod:`MaRDMO.project.records`).'''
