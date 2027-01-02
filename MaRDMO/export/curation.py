'''Curating portal items at the export: what changes on the MaRDI Portal (#241).

A page of a MaRDI Portal item whose curating the user switched on
(:func:`~MaRDMO.project.baseline.curated_pages`) sends the user's changes to
the item.  The export is built twice: from the answers as MaRDMO loaded them
(the baseline, :func:`~MaRDMO.project.baseline.as_loaded`) and from the
answers as they are now.  Both go through the same export, so the item comes
out in the portal's terms in both:

- a statement of the curated item in the export as loaded but no longer in
  the export now was removed by the user; one only in the export now is new
  and is posted as every statement is (one the portal has is left out);
- label and description are compared as the pages have them;
- an alias as loaded but no longer there was removed.

At the export the item is read from the portal once more (:func:`plan`), and
the baseline (*B*), the answers now (*A*) and the portal now (*P*) are
compared: a removed statement is deleted by its statement ID if *P* still has
it exactly (with no qualifiers or references MaRDMO does not show); a label
or description is set if *P* is *B*; whatever someone else changed on the
portal since loading that the user changed too is a **conflict**: nothing is
overwritten and the export waits until the user resolves it (restores the
answer, or selects the item again).  Items are never deleted.

A statement removed and one added that differ only in what MaRDMO can
replace on the portal statement are one change (#241, PR 5): the same item,
property and value with other qualifiers (an assumption added or removed, a
symbol that stands for another quantity now, or gets its quantity), or a
new defining formula (one per item).  The portal statement is replaced
(``PUT``) instead of deleted, and the new statement is not posted
(:attr:`Plan.settled`).  A quantity that becomes a quantity kind (or the
other way round) gets its class replaced; its relations and QUDT IDs follow
the answers as every statement does.  Otherwise curating never removes a
marker (class, community, profile type): the export gives an item the
markers of its sections, which can change with the answers of other tabs
(a software implements an algorithm only while one links to it), and a
marker is no answer of the user.

A curated tab owns the statements of its answers, whichever item the portal
stores them on (their origin, #241 PR 4): "model A specializes model C"
removed on A's tab is deleted as "C specialized by A" on C, with the same
checks.  A locked tab of C that still gives it loses the row once the
deletion went through (:func:`finish`); a curated tab, or a tab not loaded
from the portal, that still gives it stops the export (a problem: the tabs
contradict each other).

Not only curated tabs: a statement of a tab loaded from the portal that the
portal no longer has, while the tab still gives it as loaded, was removed on
the portal since loading (by someone else, perhaps in another project).  The
export does not post it again; a hint says so (:func:`removed_since_loading`).
The export as loaded is built for this only when such a statement is posted
(:func:`missing_loaded`).  The same holds for an alias
(:func:`aliases_removed_since_loading`).

The edits are entries ``EDIT<n>`` of the payload, posted after the
statements and aliases (:class:`~MaRDMO.export.upload.Upload`); the payload's
``CURATED`` lists the curated pages, which get a new baseline and are locked
again once the export is through (:func:`finish`).
'''
import copy
import json
import logging
import re
from dataclasses import dataclass, field

import requests
from django.utils.translation import gettext as _

from ..core.config import get_options, get_properties
from ..core.constants import BASE_URI
from ..core.markers import MARKER_PROPERTIES, SECTION_MARKERS
from ..core.properties import get_mathmoddb
from ..core.values import provided
from ..project.baseline import LoadedAnswer, baseline_of, record
from ..project.pages import PageRef
from ..project.protection import align_row, portal_pages, remove_reference, remove_row, set_value
from ..sources.http import check_deadline, check_waits
from ..sources.wikibase import ENTITIES_PER_REQUEST, get_entities
from .payload.bodies import clean_text, statement_url
from .payload.claims import SHARED_VALUES, merge_qualifiers
from .payload.errors import PortalUnavailable
from .problems import Problem

_logger = logging.getLogger(__name__)

# The edits of the payload and the list of its curated pages
EDIT = 'EDIT'
CURATED = 'CURATED'
# The summary of every edit on the portal
SUMMARY = 'Curated with MaRDMO'
# Properties an item has one statement of: a new value replaces the old one
SINGLE_PROPERTIES = ('defining formula',)
# The kinds of a quantity tab: {option key in mathmoddb: section of the markers}
QUANTITY_KINDS = {'Quantity': 'quantity', 'QuantityKind': 'quantity kind'}
# The QUDT ID of each kind: {property: option key of the tab's reference}
QUDT_REFERENCES = {'QUDT quantity kind ID': 'qudt_quantitykind_id', 'QUDT constant ID': 'qudt_constant_id'}

# What the portal lacks of a statement: all of it, or some of its qualifiers
MISSING = ('false', 'partial')

_ITEM_KEY = re.compile(r'^Item\d+$')


@dataclass
class Plan:
    '''What curating changes on the portal.

    Attributes:
        edits:    The ``EDIT<n>`` entries of the payload.
        items:    Per changed item, what the preview shows: ``qid``, ``label``,
                  ``tab``, ``section`` and ``changes`` (``kind``: label,
                  description, alias, removed, added; ``old``, ``new``; ``via``:
                  the curated tab, for a change on another item).
        problems: Conflicts and what cannot be curated yet; they stop the export.
        hints:    Statements and aliases of tabs loaded from the portal that were removed there since loading: ignored.
        pages:    ``[section, page, qid]`` of the curated pages.
        ignored:  Keys of the ``RELATION`` and ``ALIAS`` entries the export leaves out: loaded from the portal
                  and removed there since loading (:func:`removed_since_loading`,
                  :func:`aliases_removed_since_loading`).
        settled:  Keys of the ``RELATION`` entries an edit replaces a portal statement with: not posted.
    '''
    edits: dict = field(default_factory=dict)
    items: list = field(default_factory=list)
    problems: list = field(default_factory=list)
    hints: list = field(default_factory=list)
    pages: list = field(default_factory=list)
    ignored: list = field(default_factory=list)
    settled: list = field(default_factory=list)


# The statements of an export

def _resolve(payload, value):
    '''*value* of *payload* with an item placeholder (``Item<n>``) replaced by its QID or what makes it new.'''
    if isinstance(value, str) and _ITEM_KEY.match(value):
        item = payload.get(value) or {}
        return item.get('id') or f"new:{item.get('label', '')}|{item.get('description', '')}"
    return value


def _decoded(value):
    '''A value of a :class:`Statement` as the export wrote it: a dictionary or list back from JSON, a text as it is.

    A text can start like JSON too: an empty symbol, a formula such as ``[A]`` or ``{}^{14}C``.
    '''
    if isinstance(value, str) and value[:1] in ('{', '['):
        try:
            return json.loads(value)
        except ValueError:
            return value
    return value


def _hashable(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False) if isinstance(value, (dict, list)) else value


@dataclass(frozen=True)
class Statement:
    '''A statement of an export on an existing item, its items resolved: comparable between two exports.'''
    subject: str
    property: str
    data_type: str
    value: object
    qualifiers: frozenset

    @property
    def content(self):
        return _decoded(self.value)


def statement_of(payload, entry):
    '''The :class:`Statement` of the ``RELATION`` *entry* of *payload*.'''
    subject = _resolve(payload, entry['url'].split('/')[-2])
    statement = entry['payload']['statement']
    qualifiers = frozenset(
        (qualifier['property']['id'], qualifier['property']['data_type'],
         _hashable(_resolve(payload, qualifier['value']['content'])))
        for qualifier in statement.get('qualifiers', []))
    return Statement(subject, statement['property']['id'], statement['property']['data_type'],
                     _hashable(_resolve(payload, statement['value']['content'])), qualifiers)


def statements(payload):
    '''``{subject QID: {Statement}}`` of the statements of *payload* on existing items (its ``RELATION`` entries).'''
    found = {}
    for key, entry in payload.items():
        if key.startswith('RELATION'):
            statement = statement_of(payload, entry)
            found.setdefault(statement.subject, set()).add(statement)
    return found


def origins(payload):
    '''``{Statement: [origin]}``: the tabs and rows the statements of *payload* on existing items come from.'''
    found = {}
    for key, entry in payload.items():
        if key.startswith('RELATION'):
            known = found.setdefault(statement_of(payload, entry), [])
            known.extend(origin for origin in entry.get('origin') or [] if origin not in known)
    return found


# Statements removed on the portal since loading

def _from_loaded_tabs(entry, pages):
    '''Whether every origin of the ``RELATION`` *entry* is a tab loaded from the portal (*pages*).'''
    return bool(entry.get('origin')) and all(tuple(origin['tab']) in pages for origin in entry['origin'])


def missing_loaded(payload, pages):
    '''Whether *payload* posts a statement or alias of tabs loaded from the portal that the portal does not have.

    Only then the export as loaded is needed for :func:`removed_since_loading`.
    '''
    return bool(aliases_removed_since_loading(payload, pages)) or any(
        key.startswith('RELATION') and entry.get('exists') in MISSING and _from_loaded_tabs(entry, pages)
        for key, entry in payload.items())


def removed_since_loading(payload, loaded_payload, pages):
    '''``[(key, Statement, origin)]``: the ``RELATION`` entries of *payload* that were loaded and are gone.

    A statement the portal does not have (``exists`` ``'false'``), whose every
    origin is a row of a tab loaded from the portal (*pages*) that gave it
    already as loaded (*loaded_payload*), was removed on the portal since
    loading, by someone else: the export does not post it again.  The same
    holds for a statement the portal has without some of its qualifiers
    (``'partial'``: an assumption removed there); they are not added again.
    A statement of a row the user added is posted.
    '''
    known = origins(loaded_payload)
    found = []
    for key, entry in payload.items():
        if not (key.startswith('RELATION') and entry.get('exists') in MISSING and _from_loaded_tabs(entry, pages)):
            continue
        statement = statement_of(payload, entry)
        if all(origin in known.get(statement, []) for origin in entry['origin']):
            found.append((key, statement, entry['origin'][0]))
    return found


def aliases_removed_since_loading(payload, pages):
    '''``[(key, alias, (section, page))]``: the ``ALIAS`` entries of *payload* that were loaded and are gone.

    An alias the portal item does not have (``exists`` ``'false'``), which a
    tab of the item had when it was loaded (*pages*, ``{(section, page):
    Baseline}``), was removed or changed on the portal since, by someone
    else: the export does not post it again.
    '''
    loaded = {}
    for place, baseline in sorted(pages.items()):
        for answer in baseline.answers:
            if answer[0] == f'{BASE_URI}domain/{place[0]}/alias':
                loaded.setdefault((baseline.qid, clean_text(LoadedAnswer(*answer).text)), place)
    found = []
    for key, entry in payload.items():
        if not (key.startswith('ALIAS') and entry.get('exists') == 'false'):
            continue
        subject = _resolve(payload, entry['url'].split('/')[-3])
        found.extend((key, alias, loaded[(subject, alias)]) for alias in entry['payload'].get('aliases', [])
                     if (subject, alias) in loaded)
    return found


def aliases(payload):
    '''``{subject QID: {alias}}`` of the aliases of *payload* added to existing items (its ``ALIAS`` entries).'''
    found = {}
    for key, entry in payload.items():
        if key.startswith('ALIAS'):
            subject = _resolve(payload, entry['url'].split('/')[-3])
            found.setdefault(subject, set()).update(entry['payload'].get('aliases', []))
    return found


# The portal now

def _portal(qids, api_url, deadline):
    '''``{qid: entity}`` (labels, descriptions, aliases and claims) of the curated items on the portal now.'''
    entities = {}
    qids = sorted(qids)
    for start in range(0, len(qids), ENTITIES_PER_REQUEST):
        try:
            entities.update(get_entities(api_url, qids[start:start + ENTITIES_PER_REQUEST],
                                         'labels|descriptions|aliases|claims', languages='en',
                                         waits=check_waits(), deadline=deadline))
        except (requests.exceptions.RequestException, ValueError) as error:
            _logger.warning('The curated items could not be read: %s', error)
            raise PortalUnavailable(_('Could not read the unlocked items on the MaRDI Portal (API not reachable). '
                                      'Nothing was exported; please try again later.')) from error
    return entities


def _text(entity, kind):
    return ((entity.get(kind) or {}).get('en') or {}).get('value') or ''


def _snak_value(snak):
    '''The value of a portal snak as the payload writes it, or ``None`` (no value).'''
    value = (snak.get('datavalue') or {}).get('value')
    if isinstance(value, dict) and value.get('entity-type') == 'item':
        return value.get('id')
    if isinstance(value, dict) and 'amount' in value:
        return {'amount': str(value['amount']).lstrip('+'), 'unit': str(value.get('unit', '1')).rsplit('/', 1)[-1]}
    if isinstance(value, dict) and 'time' in value:
        return {'time': value['time'], 'precision': value.get('precision')}
    return value


def _same(statement_value, data_type, snak):
    '''Whether the portal *snak* holds the statement's value.'''
    wanted = _decoded(statement_value)
    if not isinstance(wanted, dict):
        wanted = statement_value        # a text that happens to be JSON (a formula "[1]") stays a text
    portal = _snak_value(snak)
    if portal is None:
        return False
    if data_type == 'quantity' and isinstance(wanted, dict):
        return portal == {'amount': str(wanted.get('amount', '')).lstrip('+'),
                          'unit': str(wanted.get('unit', '1')).rsplit('/', 1)[-1]}
    if data_type == 'time' and isinstance(wanted, dict):
        return portal['time'] == wanted.get('time') and wanted.get('precision', portal['precision']) == \
            portal['precision']
    if data_type == 'monolingualtext':
        text, language = (wanted.get('text'), wanted.get('language', 'en')) if isinstance(wanted, dict) \
            else (wanted, 'en')
        return isinstance(portal, dict) and portal.get('text') == text and portal.get('language') == language
    return portal == wanted


def _qualifiers_of(claim):
    return [(prop, snak) for prop, snaks in (claim.get('qualifiers') or {}).items() for snak in snaks]


def _matches(claim, statement):
    '''``'exact'``, ``'more'`` (the portal's statement has more: qualifiers or references) or ``None``.'''
    if not _same(statement.value, statement.data_type, claim.get('mainsnak', {})):
        return None
    portal = _qualifiers_of(claim)
    if not all(any(prop == q_prop and _same(q_value, q_type, snak) for prop, snak in portal)
               for q_prop, q_type, q_value in statement.qualifiers):
        return None
    if len(portal) > len(statement.qualifiers) or claim.get('references'):
        return 'more'
    return 'exact'


# The plan

def plan(project, pages, loaded_payload, payload, loaded, answers, url, api_url, deadline=None, names=None,
         loaded_tabs=None):
    '''What curating the pages *pages* changes on the portal: a :class:`Plan`.

    Args:
        project:        The project.
        pages:          ``{(section, page): Baseline}`` of the curated pages.
        loaded_payload: The payload of the export as loaded.
        payload:        The payload of the export now.
        loaded:         The answers as loaded.
        answers:        The answers now.
        url:            The portal's URL (the REST API's endpoints).
        api_url:        The portal's action API (the items now).
        deadline:       :func:`time.monotonic` value after which no retry starts.
        names:          ``{section: title}`` as the preview names the sections.
        loaded_tabs:    ``{(section, page): Baseline}`` of all tabs loaded from the portal (default: *pages*);
                        the statements of their rows that were removed on the portal since loading are
                        ignored (:func:`removed_since_loading`).
    '''
    result = Plan()
    names = names or {}
    tabs = _tabs(project)
    properties = get_properties()
    pid_names = {pid: name for name, pid in properties.items()}
    labels = _item_labels(loaded_payload, payload)

    for key, statement, origin in removed_since_loading(payload, loaded_payload, loaded_tabs or pages):
        result.ignored.append(key)
        section, page = origin['tab']
        tab, label = tabs.get((section, page), ('', ''))
        item = labels.get(statement.subject)
        message = _('"{statement}" of item {item} was removed from the MaRDI Portal since loading; ignored in the '
                    'export.') if payload[key]['exists'] == 'false' else _(
            'Qualifiers (assumptions) of "{statement}" of item {item} were removed from the MaRDI Portal since '
            'loading; ignored in the export.')
        result.hints.append(Problem(names.get(section, section), PageRef(
            section, page, label or statement.subject, tab or str(page + 1), f'mardi:{statement.subject}'),
            message.format(statement=_shown(statement, pid_names, labels),
                           item=f'{item} ({statement.subject})' if item else statement.subject), hint=True))
    for key, alias, (section, page) in aliases_removed_since_loading(payload, loaded_tabs or pages):
        result.ignored.append(key)
        qid = (loaded_tabs or pages)[(section, page)].qid
        tab, label = tabs.get((section, page), ('', ''))
        result.hints.append(Problem(names.get(section, section), PageRef(
            section, page, label or qid, tab or str(page + 1), f'mardi:{qid}'), _(
            'The alias "{alias}" of item {item} was removed from the MaRDI Portal since loading; ignored in the '
            'export.').format(alias=alias, item=f'{label} ({qid})' if label else qid), hint=True))
    if not pages:
        return result

    single = {properties.get(name) for name in SINGLE_PROPERTIES} - {None}
    shared = {properties.get(name) for name in SHARED_VALUES} - {None}
    markers = _markers(properties)
    keys_now = _keys(payload)
    loaded_tabs = loaded_tabs or pages
    before, now = statements(loaded_payload), statements(payload)
    given_before, given_now = origins(loaded_payload), origins(payload)
    aliases_before, aliases_now = aliases(loaded_payload), aliases(payload)
    owned = {place: (_owned(given_before, place), _owned(given_now, place)) for place in pages}
    curated = {baseline.qid for baseline in pages.values()}
    # The curated items, and the other items a removed statement is stored on
    others = {statement.subject for old, new in owned.values() for statement in old - new
              if isinstance(statement.subject, str) and statement.subject.startswith('Q')}
    portal = _portal(curated | others, api_url, deadline or check_deadline())
    elsewhere = {}  # qid of another item -> [change]: shown under that item
    posted = set()  # the statements added that are posted, not put by an edit

    for (section, page), baseline in sorted(pages.items()):
        qid = baseline.qid
        tab, label = tabs.get((section, page), ('', ''))
        ref = PageRef(section, page, label or qid, tab or str(page + 1), f'mardi:{qid}')
        title = names.get(section, section)
        result.pages.append([section, page, qid])
        changes, changes_elsewhere = [], []
        entity = portal.get(qid) or {}
        old, new = owned[(section, page)]
        removed = sorted((statement for statement in old - new if (statement.property, statement.value) not in markers),
                         key=repr)
        added = sorted(new - old, key=repr)
        owner = [section, page]
        classes = _kind_change(qid, section, page, loaded, answers, properties)
        if classes:
            # The class markers: replaced as one change (_replace_kind), not removed and added
            removed = [statement for statement in removed if statement not in classes]
            added = [statement for statement in added if statement not in classes]
        locked = {place for place in loaded_tabs if place not in pages}
        pairs, removed, added = _pairs(removed, added, single | shared, given_now, owner, shared, locked)
        # The CPU was replaced or removed on the tab: its number of cores stays a fact about it (#447)
        removed = [statement for statement in removed if statement.property not in shared
                   or any(new.subject == statement.subject and new.property == statement.property for new in added)]

        def problem(message, title=title, ref=ref):
            result.problems.append(Problem(title, ref, message))

        def listed(subject, change, changes=changes, changes_elsewhere=changes_elsewhere, qid=qid,
                   via=tab or label or qid):
            # Under the item the statement is stored on: the item of the tab, or another one
            if subject == qid:
                changes.append(change)
            else:
                changes_elsewhere.append((subject, {**change, 'via': via}))

        conflicts = len(result.problems)
        for kind in ('label', 'description'):
            key = 'Name' if kind == 'label' else 'Description'
            text_old, text_new = (_page_text(loaded, section, page, key), _page_text(answers, section, page, key))
            if text_old == text_new:
                continue
            on_portal = _text(entity, f'{kind}s')
            if on_portal == text_new:
                continue
            if on_portal != text_old:
                problem((_('The label of the item was changed on the MaRDI Portal since it was loaded ("{portal}"); '
                           'MaRDMO overwrites nothing: restore your answer, or select the item again') if kind == 'label'
                         else _('The description of the item was changed on the MaRDI Portal since it was loaded '
                                '("{portal}"); MaRDMO overwrites nothing: restore your answer, or select the item '
                                'again')).format(portal=on_portal))
                continue
            if kind == 'label' and not text_new:
                problem(_('A portal item needs a label'))
                continue
            changes.append({'kind': kind, 'old': text_old, 'new': text_new})
            _edit(result, url, qid, 'put' if text_new else 'delete', f'{kind}s/en',
                  {kind: text_new, 'comment': SUMMARY} if text_new else {'comment': SUMMARY}, kind, text_old,
                  text_new, owner)

        for statement in sorted(new, key=repr):
            # Two curated tabs give the relation with other qualifiers (claims.preferring): which is meant?
            if not any(payload[key].get('qualifier_conflict') for key in keys_now.get(statement, [])):
                continue
            others = sorted({tuple(origin['tab']) for origin in given_now.get(statement, [])
                             if tuple(origin['tab']) != (section, page) and tuple(origin['tab']) in pages})
            if others:
                other_tab, other_label = tabs.get(others[0], ('', ''))
                problem(_('"{statement}" has other qualifiers (assumptions) on the tab "{tab}" ({section}): make '
                          'them the same on both tabs').format(
                              statement=_shown(statement, pid_names, labels),
                              tab=other_tab or other_label or others[0][1] + 1,
                              section=names.get(others[0][0], others[0][0])))
        for statement in removed:
            shown = _shown(statement, pid_names, labels)
            # Another tab that still gives it: a locked one loses the row, any other one keeps it
            givers = [origin for origin in given_now.get(statement, []) if origin['tab'] != owner]
            keeping = sorted({tuple(origin['tab']) for origin in givers
                              if tuple(origin['tab']) in pages or tuple(origin['tab']) not in loaded_tabs})
            if keeping:
                other_tab, other_label = tabs.get(keeping[0], ('', ''))
                problem(_('"{statement}" is still given on the tab "{tab}" ({section}): remove it there as well, or '
                          'restore it here').format(statement=shown, tab=other_tab or other_label or keeping[0][1] + 1,
                                                    section=names.get(keeping[0][0], keeping[0][0])))
                continue
            subject = statement.subject
            claims = (portal.get(subject) or {}).get('claims') or {}
            candidates = [(claim, _matches(claim, statement)) for claim in claims.get(statement.property, [])]
            exact = [claim for claim, match in candidates if match == 'exact']
            if exact:
                rows = [_row_of(origin, statement, loaded_tabs) for origin in givers]
                listed(subject, {'kind': 'removed', 'old': shown, 'new': ''})
                # The kind changed: its QUDT ID leaves the portal, and then the tab
                reference = _qudt_reference(statement, properties) if classes and subject == qid else None
                for claim in exact:
                    _edit(result, url, subject, 'delete', f"statements/{claim['id']}", {'comment': SUMMARY},
                          'removed', shown, '', owner, rows=rows, reference=reference)
            elif any(match == 'more' for _claim, match in candidates):
                problem(_('"{statement}" has qualifiers or references on the MaRDI Portal that MaRDMO does not show: '
                          'remove it on the portal, or restore your answer').format(statement=shown))
            elif _changed_elsewhere(statement, claims, before.get(subject, ()), now.get(subject, ())):
                problem(_('"{statement}" was changed on the MaRDI Portal since the item was loaded; MaRDMO '
                          'overwrites nothing: restore your answer, or select the item again').format(
                              statement=shown))
        for statement, replacement in pairs:
            shown, shown_new = _shown(statement, pid_names, labels), _shown(replacement, pid_names, labels)
            subject = statement.subject
            claims = (portal.get(subject) or {}).get('claims') or {}
            there = any(_matches(claim, replacement) == 'exact' for claim in claims.get(statement.property, []))
            if there and statement.property not in shared:
                continue        # changed on the portal alike: the new statement is there (not posted)
            candidates = [(claim, _matches(claim, statement)) for claim in claims.get(statement.property, [])]
            exact = [claim for claim, match in candidates if match == 'exact']
            if exact:
                listed(subject, {'kind': 'changed', 'old': shown, 'new': shown_new})
                rows = _valued_rows(statement, replacement, given_now, locked, loaded_tabs) \
                    if statement.property in shared \
                    else _aligned_rows(replacement, given_now, owner, pages, loaded_tabs)
                if there:
                    # The portal has both numbers: the old one goes
                    _edit(result, url, subject, 'delete', f"statements/{exact[0]['id']}", {'comment': SUMMARY},
                          'removed', shown, '', owner, rows=rows)
                else:
                    body = {'statement': copy.deepcopy(payload[keys_now[replacement][0]]['payload']['statement']),
                            'comment': SUMMARY}
                    _edit(result, url, subject, 'put', f"statements/{exact[0]['id']}", body, 'changed', shown,
                          shown_new, owner, settles=keys_now[replacement], rows=rows)
                for claim in exact[1:]:     # the same statement twice on the portal
                    _edit(result, url, subject, 'delete', f"statements/{claim['id']}", {'comment': SUMMARY},
                          'removed', shown, '', owner)
            elif any(match == 'more' for _claim, match in candidates):
                problem(_('"{statement}" has qualifiers or references on the MaRDI Portal that MaRDMO does not show: '
                          'remove it on the portal, or restore your answer').format(statement=shown))
            elif there:
                continue        # changed on the portal alike
            elif _changed_elsewhere(statement, claims, before.get(subject, ()), now.get(subject, ())):
                problem(_('"{statement}" was changed on the MaRDI Portal since the item was loaded; MaRDMO '
                          'overwrites nothing: restore your answer, or select the item again').format(
                              statement=shown))
            else:
                # Removed on the portal already: the new statement is posted
                listed(subject, {'kind': 'added', 'old': '', 'new': shown_new})
        if classes:
            _replace_kind(result, url, entity, owner, problem, changes, pid_names, labels, *classes,
                          settles=keys_now.get(classes[1]))
        posted.update(added)
        for statement in added:
            listed(statement.subject, {'kind': 'added', 'old': '', 'new': _shown(statement, pid_names, labels)})

        portal_aliases = [entry.get('value') for entry in ((entity.get('aliases') or {}).get('en') or [])]
        for alias in sorted(aliases_before.get(qid, set()) - aliases_now.get(qid, set())):
            if alias in portal_aliases:
                changes.append({'kind': 'alias', 'old': alias, 'new': ''})
                _edit(result, url, qid, 'patch', 'aliases',
                      {'comment': SUMMARY}, 'alias', alias, '', owner)
        for alias in sorted(aliases_now.get(qid, set()) - aliases_before.get(qid, set())):
            changes.append({'kind': 'alias', 'old': '', 'new': alias})

        if len(result.problems) > conflicts:
            # A conflict stops the whole tab: nothing of it is shown as a change, also on other items
            result.edits = {key: edit for key, edit in result.edits.items() if edit['owner'] != owner}
            continue
        if changes:
            result.items.append({'qid': qid, 'label': label or qid, 'tab': tab, 'section': title,
                                 'changes': changes})
        for subject, change in changes_elsewhere:
            elsewhere.setdefault(subject, []).append(change)

    # Changes on other items: under the item, after those of the curated items
    by_qid = {item['qid']: item for item in result.items}
    other_tabs = {baseline.qid: place for place, baseline in loaded_tabs.items()}
    for subject, changes in sorted(elsewhere.items()):
        if subject in by_qid:
            by_qid[subject]['changes'].extend(changes)
            continue
        place = other_tabs.get(subject)
        tab, label = tabs.get(place, ('', '')) if place else ('', '')
        result.items.append({'qid': subject, 'label': labels.get(subject) or label or subject, 'tab': tab,
                             'section': names.get(place[0], place[0]) if place else _('MaRDI Portal'),
                             'changes': changes})
    result.settled = [key for edit in result.edits.values() for key in edit.pop('settles', [])]
    _without_edited(payload, result, [key for statement in posted for key in keys_now.get(statement, [])], portal,
                    properties)
    return result


def _without_edited(payload, result, keys, portal, properties):
    '''Look again for the statements *keys* of *payload* on the portal, without those the edits delete or replace.

    A statement the user adds can look like one the same export deletes: a
    process step uses an algorithm with another parameter, and a second row
    now uses the algorithm too.  The two new uses and the old one are no
    pair (:func:`_pairs`), so the old one is deleted; a use that only adds a
    qualifier to it, or is found in it, would be deleted with it.
    '''
    edited = {}
    for edit in result.edits.values():
        if '/statements/' in edit['url']:
            edited.setdefault(edit['qid'], set()).add(edit['url'].rsplit('/statements/', 1)[1])
    again = {}
    for key in keys:
        statement, entry = statement_of(payload, payload[key]), payload[key]
        if key in result.settled or statement.subject not in edited or entry.get('exists') not in ('true', 'partial'):
            continue
        claims = [claim for claim in portal[statement.subject]['claims'].get(statement.property, [])
                  if _same(statement.value, statement.data_type, claim.get('mainsnak', {}))]
        kept = [claim for claim in claims if claim['id'] not in edited[statement.subject]]
        if len(kept) == len(claims):
            continue
        for name in ('statement_id', 'add_qualifiers'):
            entry.pop(name, None)
        entry['exists'] = 'true' if any(_matches(claim, statement) for claim in kept) else 'false'
        again[key] = entry
    if not again:
        return

    def remaining(qids):
        return {qid: {prop: [claim for claim in claims if claim['id'] not in edited.get(qid, ())]
                      for prop, claims in ((portal.get(qid) or {}).get('claims') or {}).items()} for qid in qids}
    items = {key: entry for key, entry in payload.items() if key.startswith('Item')}
    merge_qualifiers({**items, **again}, properties, remaining)


def _markers(properties):
    '''``{(property, QID)}`` of every marker of every catalog (:data:`~MaRDMO.core.markers.SECTION_MARKERS`).'''
    return {(properties.get(MARKER_PROPERTIES[kind]), qid) for sections in SECTION_MARKERS.values()
            for markers in sections.values() for kind, qid in markers.qids().items() if qid}


def _keys(payload):
    '''``{Statement: [key]}``: the ``RELATION`` entries of *payload* that give each statement.'''
    found = {}
    for key, entry in payload.items():
        if key.startswith('RELATION'):
            found.setdefault(statement_of(payload, entry), []).append(key)
    return found


def _pairs(removed, added, single, given_now, owner, shared=(), locked=()):
    '''``(pairs, removed, added)``: the statements removed and added that are one change (#241, PR 5).

    A removed statement and an added one are a pair if they have the same
    subject, property and value (other qualifiers), or the same subject and
    a property of *single* (a new defining formula); only one of each, and
    only for a removed statement no other tab still gives (:func:`plan`
    handles those).  A value of *shared* (the number of cores of a CPU) may
    still be given by *locked* tabs: they follow (:func:`_valued_rows`).  Returns the pairs and what is left of *removed* and
    *added*.
    '''
    alone = [statement for statement in removed
             if not any(origin['tab'] != owner and not (statement.property in shared
                                                        and tuple(origin['tab']) in locked)
                        for origin in given_now.get(statement, []))]
    pairs = []
    for same in (lambda s: (s.subject, s.property, s.value),
                 lambda s: (s.subject, s.property) if s.property in single else None):
        olds, news = {}, {}
        for statement in alone:
            olds.setdefault(same(statement), []).append(statement)
        for statement in added:
            news.setdefault(same(statement), []).append(statement)
        for key, found in olds.items():
            if key is not None and len(found) == 1 and len(news.get(key, [])) == 1:
                pairs.append((found[0], news[key][0]))
        paired = {statement for pair in pairs for statement in pair}
        alone = [statement for statement in alone if statement not in paired]
        added = [statement for statement in added if statement not in paired]
    paired = {statement for pair in pairs for statement in pair}
    return pairs, [statement for statement in removed if statement not in paired], added


def _quantity_kind(answers, section, page):
    '''``quantity`` or ``quantity kind``: the kind of the quantity tab, as the answers give it, or ``None``.'''
    value = ((answers.get(section) or {}).get(page) or {}).get('QorQK')
    mathmoddb = get_mathmoddb()
    for key, kind in QUANTITY_KINDS.items():
        option = mathmoddb.get(key=key) or {}
        if value and value in (option.get('url'), option.get('label')):
            return kind
    return None


def _kind_change(qid, section, page, loaded, answers, properties):
    '''``(old class, new class)`` as :class:`Statement` of a quantity tab whose kind changed, or ``None``.'''
    if section != 'quantity':
        return None
    old, new = _quantity_kind(loaded, section, page), _quantity_kind(answers, section, page)
    prop = properties.get('instance of')
    if not (old and new and prop) or old == new:
        return None
    markers = SECTION_MARKERS['model']
    classes = markers[old].qids()['class'], markers[new].qids()['class']
    if not all(classes):
        return None
    return tuple(Statement(qid, prop, 'wikibase-item', cls, frozenset()) for cls in classes)


def _replace_kind(result, url, entity, owner, problem, changes, pid_names, labels, statement_old, statement_new,
                  settles=None):
    '''A quantity that became a quantity kind, or the other way round: its class is replaced.

    The two classes do not contradict each other (one family,
    :data:`~MaRDMO.core.markers.FAMILIES`), so the export posts the new one
    besides the old one.  The plan replaces the portal's statement instead
    and settles the posted ones (*settles*, :attr:`Plan.settled`).  Any
    further statement of the old class is deleted, so that the item has only
    the new class afterwards.
    '''
    qid, prop, new_class = statement_old.subject, statement_old.property, statement_new.value
    markers = SECTION_MARKERS['model']
    names = {**labels, **{markers[kind].qids()['class']: markers[kind].cls for kind in QUANTITY_KINDS.values()}}
    shown, shown_new = _shown(statement_old, pid_names, names), _shown(statement_new, pid_names, names)
    claims = ((entity.get('claims') or {}).get(prop) or [])
    there = any(_matches(claim, statement_new) for claim in claims)
    candidates = [(claim, _matches(claim, statement_old)) for claim in claims]
    exact = [claim for claim, match in candidates if match == 'exact']
    if any(match == 'more' for _claim, match in candidates):
        problem(_('"{statement}" has qualifiers or references on the MaRDI Portal that MaRDMO does not show: '
                  'remove it on the portal, or restore your answer').format(statement=shown))
        return
    if not there:
        body = {'statement': {'property': {'id': prop, 'data_type': 'wikibase-item'},
                              'value': {'type': 'value', 'content': new_class}}, 'comment': SUMMARY}
        if exact:
            changes.append({'kind': 'changed', 'old': shown, 'new': shown_new})
            _edit(result, url, qid, 'put', f"statements/{exact.pop(0)['id']}", body, 'changed', shown, shown_new,
                  owner, settles=settles)
        else:
            changes.append({'kind': 'added', 'old': '', 'new': shown_new})
            _edit(result, url, qid, 'post', 'statements', body, 'added', '', shown_new, owner, settles=settles)
    elif exact:
        changes.append({'kind': 'removed', 'old': shown, 'new': ''})
    for claim in exact:
        _edit(result, url, qid, 'delete', f"statements/{claim['id']}", {'comment': SUMMARY}, 'removed', shown, '',
              owner)


def _qudt_reference(statement, properties):
    '''``{option, text}`` of the tab's reference that gave the QUDT ID *statement*, or ``None`` (another property).'''
    for name, key in QUDT_REFERENCES.items():
        if statement.property == properties.get(name):
            return {'option': get_options()[key], 'text': statement.value}
    return None


def _owned(given, place):
    '''The statements of *given* (:func:`origins`) that come from the tab *place*: ``{Statement}``.'''
    return {statement for statement, found in given.items() if any(tuple(origin['tab']) == place for origin in found)}


def _row_of(origin, statement, loaded_tabs):
    '''What :func:`finish` removes from a locked tab that gave *statement*: its row and the other item.'''
    section, page = origin['tab']
    tab_qid = loaded_tabs[(section, page)].qid
    other = statement.value if statement.subject == tab_qid else statement.subject
    return {'tab': [section, page], 'qid': tab_qid, 'row': origin['row'], 'item': f'mardi:{other}'}


def _aligned_rows(statement, given_now, owner, pages, loaded_tabs):
    '''What :func:`finish` changes on the locked tabs that give the replaced *statement*: their row gets the
    qualifiers of the curated tab *owner*'s row (``align``), so that it shows the portal again (#241).'''
    source = next((origin for origin in given_now.get(statement, []) if origin['tab'] == owner), None)
    if source is None:
        return []
    rows = []
    for origin in given_now.get(statement, []):
        place = tuple(origin['tab'])
        if origin['tab'] == owner or place in pages or place not in loaded_tabs:
            continue
        rows.append({**_row_of(origin, statement, loaded_tabs), 'align': {'tab': list(owner), 'row': source['row']}})
    return rows


def _valued_rows(statement, replacement, given_now, locked, loaded_tabs):
    '''What :func:`finish` changes on the *locked* tabs that give *statement*, a value of an item several tabs
    show (:data:`~MaRDMO.export.payload.claims.SHARED_VALUES`): they get the value of *replacement* (#447).'''
    return [{'tab': list(origin['tab']), 'qid': loaded_tabs[tuple(origin['tab'])].qid, 'row': origin['row'],
             'value': replacement.content['amount'].lstrip('+')}
            for origin in given_now.get(statement, []) if tuple(origin['tab']) in locked]


def alias_patch(edit, current):
    '''The body that removes the alias of *edit* from the English aliases *current* of its item, or ``None`` (gone).

    The REST API removes an alias by its place.  The place is that of the
    list the REST API has right before the request (:meth:`~MaRDMO.export.upload.Upload.post_data`):
    the action API can give the aliases in another order, and someone else
    can change them after the preview.  The ``test`` makes the portal refuse
    the request (409) if another alias is there by then.
    '''
    if edit['old'] not in current:
        return None
    path = f"/en/{current.index(edit['old'])}"
    return {**edit['payload'], 'patch': [{'op': 'test', 'path': path, 'value': edit['old']},
                                         {'op': 'remove', 'path': path}]}


def _edit(result, url, qid, method, path, body, kind, old, new, owner, rows=None, settles=None, reference=None):
    '''An ``EDIT<n>`` entry of *result*: a change on the item *qid* for the curated tab *owner*.

    *rows*: the rows locked tabs lose once it went through (:func:`finish`).
    *reference*: the reference the curated tab itself loses then (:func:`_qudt_reference`).
    *settles*: the ``RELATION`` keys whose statement the edit puts on the portal (:attr:`Plan.settled`).
    '''
    entity = statement_url(url, qid).rsplit('/statements', 1)[0]
    edit = {'qid': qid, 'owner': owner, 'method': method, 'url': f'{entity}/{path}', 'payload': body,
            'kind': kind, 'old': old, 'new': new, 'rows': rows or [], 'done': False}
    if reference:
        edit['reference'] = reference
    if settles:
        edit['settles'] = list(settles)
    result.edits[f'{EDIT}{len(result.edits) + 1:04d}'] = edit


def _page_text(answers, section, page, key):
    # A placeholder ("No Description Provided!") is written where the portal item has none
    value = ((answers.get(section) or {}).get(page) or {}).get(key)
    return provided(value.strip()) if isinstance(value, str) else ''


def _changed_elsewhere(statement, claims, loaded, now=()):
    '''Whether the portal has a statement of the property that the export as loaded did not have: changed since.

    Not one the user gives *now* exactly so: someone else made the same change
    (perhaps in another project), and nothing is left to do.
    '''
    prop = statement.property
    return any(not any(_matches(claim, known) for known in loaded if known.property == prop)
               and not any(_matches(claim, given) == 'exact' for given in now if given.property == prop)
               for claim in claims.get(prop, []))


def _item_labels(*payloads):
    labels = {}
    for payload in payloads:
        for key, entry in payload.items():
            if key.startswith('Item') and entry.get('id') and entry.get('label'):
                labels.setdefault(entry['id'], entry['label'])
    return labels


def _shown(statement, pid_names, labels):
    '''The statement as the preview shows it: "property: value", then "; qualifier: value" for each qualifier.'''
    shown = (f"{pid_names.get(statement.property, statement.property)}: "
             f"{_shown_value(statement.content, statement.data_type, labels)}")
    for prop, data_type, value in sorted(statement.qualifiers, key=repr):
        value = _decoded(value)
        shown += f"; {pid_names.get(prop, prop)}: {_shown_value(value, data_type, labels)}"
    return shown


def _shown_value(value, data_type, labels):
    '''A value as the preview shows it: a formula as TeX that the page's MathJax renders.'''
    if data_type == 'math' and isinstance(value, str):
        return f'\\({value}\\)'
    if isinstance(value, dict):
        value = value.get('text') or value.get('amount') or value.get('time') or json.dumps(value)
    if isinstance(value, str) and value.startswith('new:'):
        return value[4:].split('|', 1)[0]
    if isinstance(value, str) and value in labels:
        return f'{labels[value]} ({value})'
    return value


def _tabs(project):
    '''``{(section, page): (tab, label)}`` of the portal pages of the project.'''
    return {(entry['section'], entry['page']): (entry['name'], entry['label']) for entry in portal_pages(project)}


# After the export

def finish(project, payload):
    '''Give the curated pages of a successful export a new baseline, locked again (#241).

    Only if every edit of the page went through, also those on other items
    (its removed relations stored there); otherwise the page stays curated,
    and the next export sends what is left.  A locked tab that gave a
    statement deleted on the portal loses its row (MaRDMO's own write,
    :func:`~MaRDMO.project.protection.remove_row`); one that gave a
    statement replaced with other qualifiers gets them in its row
    (:func:`~MaRDMO.project.protection.align_row`); one that gave the old
    number of cores of a CPU gets the new one
    (:func:`~MaRDMO.project.protection.set_value`).  Each gets a new
    baseline: it shows the portal again.  A curated quantity whose kind
    changed loses the QUDT ID deleted on the portal.
    '''
    edits = [entry for key, entry in payload.items() if key.startswith(EDIT)]
    failed = {tuple(entry.get('owner') or ()) for entry in edits if not entry.get('done')}
    failed_items = {entry['qid'] for entry in edits if not entry.get('done') and not entry.get('owner')}
    changed, references = {}, {}
    for entry in edits:
        if not entry.get('done'):
            continue
        if entry.get('reference'):
            references.setdefault(tuple(entry['owner']), []).append(entry['reference'])
        for row in entry.get('rows') or []:
            section, page = row['tab']
            if baseline_of(project, section, page) is None or baseline_of(project, section, page).qid != row['qid']:
                continue        # the tab shows another item now
            if row.get('value'):
                done = set_value(project, section, page, row['row'] or {}, row['value'])
            elif row.get('align'):
                done = align_row(project, section, page, row['row'] or {}, row['item'], row['align'])
            else:
                done = remove_row(project, section, page, row['row'] or {}, row['item'])
            if done:
                changed[(section, page)] = row['qid']
    curated = set()
    for section, page, qid in payload.get(CURATED, []):
        curated.add((section, page))
        if (section, page) not in failed and qid not in failed_items:
            for reference in references.get((section, page), []):
                remove_reference(project, section, page, reference['option'], reference['text'])
            record(project.pk, section, page, qid)
    for (section, page), qid in changed.items():
        if (section, page) not in curated:
            record(project.pk, section, page, qid)


__all__ = ['CURATED', 'EDIT', 'Plan', 'Statement', 'alias_patch', 'aliases', 'aliases_removed_since_loading', 'finish',
           'missing_loaded', 'origins', 'plan', 'removed_since_loading', 'statement_of', 'statements']
