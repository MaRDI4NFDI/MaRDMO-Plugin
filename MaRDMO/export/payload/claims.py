'''The statements of the payload against each other and against those on the MaRDI Portal.

Each statement once (:func:`merge_identical`); which statements the portal
has already (:func:`exists_in_claims`), which only add qualifiers to one of
them (:func:`merge_qualifiers`), which symbols stand for another
quantity there (:func:`check_symbols`), and which CPU has another number of
cores there (:func:`check_shared_values`).  The claims of the portal items are
fetched by :func:`fetch_claims`.
'''
import json
import logging
import re
from contextlib import contextmanager
from contextvars import ContextVar

import requests
from django.utils.translation import gettext as _

from ...core.config import get_properties
from ...sources.http import check_waits
from ...sources.wikibase import ENTITIES_PER_REQUEST, get_entities
from .errors import DocumentationProblem, PortalUnavailable

_logger = logging.getLogger(__name__)

# The claims fetched inside :func:`sharing`: the export and the export as loaded (#241) read the same items
_SHARED = ContextVar('mardmo_shared_claims', default=None)
_DEFER = ContextVar('mardmo_defer_symbol_conflicts', default=False)
# The curated tabs and the locked tabs loaded from the portal ({(section, page)} each), see :func:`preferring`
_PREFER = ContextVar('mardmo_prefer_curated_tabs', default=None)


@contextmanager
def sharing():
    '''Inside this block every export takes the claims of portal items fetched by an earlier one.'''
    token = _SHARED.set({})
    try:
        yield
    finally:
        _SHARED.reset(token)


@contextmanager
def deferring_symbols():
    '''Inside this block :func:`check_symbols` marks a symbol that stands for another quantity on the portal
    (``symbol_conflict``, the message) instead of stopping the export: curating the item may replace the
    portal's statement (#241, PR 5).  Whoever defers reports what is left (:func:`symbol_conflicts`).'''
    token = _DEFER.set(True)
    try:
        yield
    finally:
        _DEFER.reset(token)


@contextmanager
def preferring(curated, locked):
    '''Inside this block :func:`merge_identical` takes the qualifiers of a statement from the *curated* tabs
    alone where *locked* tabs (loaded from the portal, not curated) give it too (#241).

    A relation between two loaded items is on both their tabs ("C specializes B" on C, "B specialized by
    C" on B), with its assumptions.  A locked tab shows the portal, so where the user changed the
    assumptions on a curated tab, the locked tab's (the old ones) must not join them.  Two curated tabs
    that give the statement with other qualifiers are marked (``qualifier_conflict``): the plan stops
    the export (:func:`MaRDMO.export.curation.plan`).
    '''
    token = _PREFER.set((frozenset(curated), frozenset(locked)))
    try:
        yield
    finally:
        _PREFER.reset(token)


def _tabs_kind(entry):
    '''``'curated'`` or ``'locked'`` if every origin of the RELATION *entry* is such a tab (:func:`preferring`).'''
    prefer = _PREFER.get()
    tabs = {tuple(origin['tab']) for origin in entry.get('origin') or []}
    if not (prefer and tabs):
        return None
    curated, locked = prefer
    if tabs <= curated:
        return 'curated'
    if tabs <= locked:
        return 'locked'
    return None


def value_conflicts(dictionary, ignored=()):
    '''The messages of the ``value_conflict`` marks in *dictionary* (:func:`check_shared_values`), each once.

    *ignored*: ``RELATION`` keys the export leaves out (removed on the portal since loading).
    '''
    return list(dict.fromkeys(entry['value_conflict'] for key, entry in dictionary.items()
                              if key not in ignored and entry.get('value_conflict')))


def symbol_conflicts(dictionary, ignored=()):
    '''The messages of the ``symbol_conflict`` marks left in *dictionary* (:func:`deferring_symbols`).

    *ignored*: ``RELATION`` keys the export leaves out (changed on the portal since loading).
    '''
    return [entry['symbol_conflict'] for key, entry in dictionary.items()
            if key.startswith('RELATION') and key not in ignored and entry.get('symbol_conflict')]


def shared_claims(own):
    '''The claims cache to use: the one of :func:`sharing`, or *own* outside it.'''
    shared = _SHARED.get()
    return own if shared is None else shared


QID_RE = re.compile(r'^Q\d+$')

# Properties of an item without a tab of its own, answered on the tabs that use it, of which an item has one
# value: the number of cores of a CPU, answered on every hardware with this CPU (#447)
SHARED_VALUES = ('number of processor cores',)

# Qualifiers that give a statement its meaning: the same subject, property and
# object with another (or no) value of these is a statement of its own.  All
# other qualifiers add information and are added to an existing statement.
MEANING_QUALIFIERS = ('object has role', 'symbol represents', 'platform')
# Item-valued properties MaRDMO writes with a meaning qualifier ("contains"
# and "described by source" with a role, "uses" with a platform).  The existence
# check also finds a portal statement with such a qualifier for one without,
# so found statements of these are checked again.  Formulas ("in defining
# formula") have their own check that compares the qualifiers.
MEANING_PROPERTIES = ('contains', 'described by source', 'uses')


def fetch_claims(qids, api_url, deadline, what, cache=None):
    '''Return ``{qid: claims}`` of portal items, fetched with wbgetentities in chunks of 50.

    Items in *cache* (``{qid: claims}``, extended) are not fetched again.

    Raises:
        PortalUnavailable: If the claims cannot be fetched; *what* names the
            checked statements in the message (e.g. ``'formulas'``).
    '''
    claims_by_item = cache if cache is not None else {}
    qids = [qid for qid in qids if qid not in claims_by_item]
    for i in range(0, len(qids), ENTITIES_PER_REQUEST):
        try:
            entities = get_entities(api_url, qids[i:i + ENTITIES_PER_REQUEST], 'claims',
                                    waits=check_waits(), deadline=deadline)
        except (requests.exceptions.RequestException, ValueError) as exc:
            _logger.warning("Claims check via API failed: %s", exc)
            raise PortalUnavailable({
                'statements': _('Could not check which statements already exist on the MaRDI Portal '
                                '(API not reachable). Nothing was exported; please try again later.'),
                'formulas': _('Could not check which formulas already exist on the MaRDI Portal '
                              '(API not reachable). Nothing was exported; please try again later.'),
            }[what]) from exc
        for qid, entity in entities.items():
            claims_by_item[qid] = entity.get('claims', {})
    return claims_by_item


def fetch_aliases(qids, api_url, deadline):
    '''Return ``{qid: English aliases}`` of portal items, fetched with wbgetentities in chunks of 50.

    Raises:
        PortalUnavailable: If the aliases cannot be fetched.
    '''
    aliases_by_item = {}
    for i in range(0, len(qids), ENTITIES_PER_REQUEST):
        try:
            entities = get_entities(api_url, qids[i:i + ENTITIES_PER_REQUEST], 'aliases', languages='en',
                                    waits=check_waits(), deadline=deadline)
        except (requests.exceptions.RequestException, ValueError) as exc:
            _logger.warning("Aliases check via API failed: %s", exc)
            raise PortalUnavailable(_('Could not check which aliases already exist on the MaRDI Portal '
                                      '(API not reachable). Nothing was exported; please try again later.')) from exc
        for qid, entity in entities.items():
            aliases_by_item[qid] = {alias.get('value') for alias in entity.get('aliases', {}).get('en', [])}
    return aliases_by_item


def alias_exists(dictionary, entry, aliases_by_item):
    '''``'true'`` if the portal item of the ALIAS *entry* has its alias already, else ``'false'``.'''
    item = resolve_item_reference(dictionary, entry['url'].split('/')[-3])
    wanted = entry.get('payload', {}).get('aliases', [])
    return 'true' if wanted and set(wanted) <= aliases_by_item.get(item, set()) else 'false'


def resolve_item_reference(dictionary, value):
    '''Replace an ``Item<n>`` placeholder of the payload *dictionary* by its QID.

    Returns the QID, *value* unchanged when it is not a placeholder, or
    ``''`` when the placeholder refers to an item that does not exist yet.
    '''
    if isinstance(value, str) and value in dictionary:
        return dictionary[value].get('id', '')
    return value


def meaning_qualifiers(properties):
    '''Property IDs (of *properties*, ``{name: PID}``) of the qualifiers that give a statement its meaning.'''
    return {properties[name] for name in MEANING_QUALIFIERS if name in properties}


def merge_identical(dictionary, properties):
    '''Write every statement of the export once (#284).

    The same statement can come from several places: a relation entered on
    both pages ("A specialized by B" on A, "B specializes A" on B), the same
    relation twice on a page, a new item reached from two places, the same
    value from two rows.  Statements of one item with the same property,
    value and meaning qualifiers (role, symbol represents, platform, see
    :data:`MEANING_QUALIFIERS`) are one statement: the first keeps its place
    and gets the other qualifiers of the others (e.g. both assumptions of an
    approximation entered with another one on each page), each once.  This
    holds for the statements of new items and for the RELATION entries of
    existing ones; the later RELATION entries are removed.  Statements with
    another meaning stay apart, as on the portal (:func:`merge_qualifiers`).

    Args:
        dictionary: The payload dictionary, before :meth:`~MaRDMO.export.payload.GeneratePayload.order_items`.
        properties: ``{name: PID}`` of the portal.
    '''
    meaning = meaning_qualifiers(properties)

    def identity(prop_id, data_type, value, qualifiers):
        return (prop_id, data_type, json.dumps(value, sort_keys=True),
                frozenset(json.dumps(q, sort_keys=True) for q in qualifiers if q['property']['id'] in meaning))

    def joined(kept, qualifiers):
        '''*kept* and the qualifiers of *qualifiers* it lacks, as a new list (lists may be shared).'''
        result, seen = list(kept), {json.dumps(q, sort_keys=True) for q in kept}
        for qualifier in qualifiers:
            text = json.dumps(qualifier, sort_keys=True)
            if text not in seen:
                seen.add(text)
                result.append(qualifier)
        return result

    for key, entry in dictionary.items():
        if not key.startswith('Item') or not entry.get('statements'):
            continue
        kept, index = [], {}
        for statement in entry['statements']:
            qualifiers = statement[3] if len(statement) > 3 else []
            same = identity(statement[0], statement[1], statement[2], qualifiers)
            if same not in index:
                index[same] = len(kept)
                kept.append(list(statement))
            elif qualifiers:
                first = kept[index[same]]
                merged = joined(first[3] if len(first) > 3 else [], qualifiers)
                first[3:] = [merged]
        entry['statements'] = kept

    def texts(qualifiers):
        return {json.dumps(q, sort_keys=True) for q in qualifiers or []}

    index, kinds = {}, {}
    for key in [key for key in dictionary if key.startswith('RELATION')]:
        entry = dictionary[key]
        statement = entry['payload']['statement']
        same = (entry['url'],) + identity(statement['property']['id'], statement['property']['data_type'],
                                          statement['value']['content'], statement.get('qualifiers', []))
        if same not in index:
            index[same] = key
            kinds[key] = _tabs_kind(entry)
            continue
        kept = dictionary[index[same]]
        first = kept['payload']['statement']
        # A curated tab's qualifiers are the statement's, not joined with a locked tab's (#241, preferring)
        kind_kept, kind_new = kinds[index[same]], _tabs_kind(entry)
        if kind_kept == 'locked' and kind_new == 'curated':
            first['qualifiers'] = list(statement.get('qualifiers', []))
            kinds[index[same]] = 'curated'
        elif kind_kept == 'curated' and kind_new == 'locked':
            pass
        else:
            if kind_kept == kind_new == 'curated' and texts(first.get('qualifiers')) != texts(
                    statement.get('qualifiers')):
                kept['qualifier_conflict'] = True
            if statement.get('qualifiers'):
                first['qualifiers'] = joined(first.get('qualifiers', []), statement['qualifiers'])
        # The statement comes from the tabs of both (#241)
        kept['origin'] = (kept.get('origin') or []) + [
            origin for origin in entry.get('origin') or [] if origin not in (kept.get('origin') or [])]
        del dictionary[key]


def exists_in_claims(dictionary, entry, claims):
    '''``'true'`` if the portal item of the RELATION *entry* holds its statement, else ``'false'``.

    The statement is there if a claim of the item has the property, the
    value and every qualifier of *entry* (:func:`snak_matches`).  A claim
    with more qualifiers matches too; :func:`merge_qualifiers` decides
    afterwards on the qualifiers that give a statement its meaning.  A
    statement of a new item, or with a value or qualifier that is a new
    item, is new.

    Args:
        dictionary: The payload dictionary.
        entry:      RELATION entry of *dictionary*.
        claims:     ``{qid: claims}`` of the portal items (:func:`fetch_claims`).
    '''
    statement = entry['payload']['statement']
    subject = resolve_item_reference(dictionary, entry['url'].split('/')[-2])
    if not (isinstance(subject, str) and QID_RE.match(subject)):
        return 'false'
    value = resolve_item_reference(dictionary, statement['value']['content'])
    data_type = statement['property']['data_type']
    wanted = [(q['property']['id'], resolve_item_reference(dictionary, q['value']['content']),
               q['property']['data_type']) for q in statement.get('qualifiers', [])]
    if value == '' or any(q_value == '' for _, q_value, _ in wanted):
        return 'false'
    for claim in claims.get(subject, {}).get(statement['property']['id'], []):
        if not snak_matches(claim.get('mainsnak', {}), value, data_type):
            continue
        if all(any(snak_matches(snak, q_value, q_type) for snak in claim.get('qualifiers', {}).get(q_prop, []))
               for q_prop, q_value, q_type in wanted):
            return 'true'
    return 'false'


def snak_matches(snak, value, data_type):
    '''Whether a portal snak (main value or qualifier) holds *value* of *data_type*.

    *value* is a payload value with item placeholders already resolved;
    an unresolved placeholder (``''``, an item created in this export)
    never matches.
    '''
    if value == '' or 'datavalue' not in snak:
        return False
    api = snak['datavalue'].get('value')
    if data_type == 'wikibase-item':
        return isinstance(api, dict) and api.get('id') == value
    if data_type == 'monolingualtext':
        text, language = (value.get('text'), value.get('language', 'en')) \
            if isinstance(value, dict) else (value, 'en')
        return isinstance(api, dict) and api.get('text') == text and api.get('language') == language
    if data_type == 'quantity':
        if not (isinstance(api, dict) and isinstance(value, dict)):
            return False
        same_unit = str(api.get('unit', '1')).rsplit('/', 1)[-1] == \
            str(value.get('unit', '1')).rsplit('/', 1)[-1]
        return same_unit and str(api.get('amount', '')).lstrip('+') == \
            str(value.get('amount', '')).lstrip('+')
    if data_type == 'time':
        return isinstance(api, dict) and isinstance(value, dict) \
            and api.get('time') == value.get('time') \
            and api.get('precision') == value.get('precision', api.get('precision'))
    if isinstance(api, str) and isinstance(value, str) and snak.get('property') == get_properties().get('DOI'):
        # A DOI the portal has in lowercase is the same DOI (#217): no second statement in uppercase
        return api.upper() == value.upper()
    return api == value


def same_meaning(entry_meaning, claim_meaning, role):
    '''Whether a portal statement's meaning qualifiers give it the meaning of the entry.

    Both are sets of ``(property ID, value)``.  Roles (*role*, the "object
    has role" property) are contained: a portal statement "as initial
    value and parameter" is also the one "as parameter" (MaRDMO writes one
    role per statement and imports such a statement as a relation for
    each role the questionnaire offers).  No role matches no role only.
    The other meaning qualifiers (symbol represents, platform) must be
    the same.
    '''
    entry_roles = {q for q in entry_meaning if q[0] == role}
    claim_roles = {q for q in claim_meaning if q[0] == role}
    if entry_meaning - entry_roles != claim_meaning - claim_roles:
        return False
    return entry_roles == claim_roles or bool(entry_roles) and entry_roles <= claim_roles


def merge_qualifiers(dictionary, properties, fetch):
    '''Turn new statements that only add qualifiers into additions to the portal statement.

    For every RELATION entry not found on the portal: if its item already
    holds a statement with the same property, value and the same
    qualifiers that give it its meaning (role, symbol represents,
    platform; also when there is none; the entry's roles may be some of
    the statement's, see :func:`same_meaning`), the entry is marked ``'partial'``
    with that statement's ID and the qualifiers it lacks, so posting adds
    them to the statement instead of writing it a second time.  An entry
    whose qualifiers are all there already is marked ``'true'``.  Several
    entries adding to the same statement share it; a qualifier is planned
    only once.

    Entries the existence check found are checked again when their property
    can carry a meaning qualifier (see :data:`MEANING_PROPERTIES`): the
    portal statement it found may have one the entry lacks (a plain
    "contains" against "contains" with a role).  Without a statement of
    the same meaning they are new.

    Args:
        dictionary: The payload dictionary; its RELATION entries are marked.
        properties: ``{name: PID}`` of the portal.
        fetch:      ``fetch(qids)`` returns ``{qid: claims}`` of portal items.

    Raises:
        PortalUnavailable: If the claims of an existing item cannot be fetched.
    '''
    meaning = meaning_qualifiers(properties)
    role = properties.get('object has role')
    # Properties whose statements can carry a meaning qualifier: a statement
    # found by the existence check may have one the payload statement lacks
    # (e.g. "contains" with a role for a plain "contains"), also when no
    # statement of this export has one
    with_meaning = {properties[name] for name in MEANING_PROPERTIES if name in properties} | {
        statement[0] for entry in dictionary.values()
        for statement in entry.get('statements') or []
        if len(statement) > 3 and any(q['property']['id'] in meaning for q in statement[3])
    } | {
        entry['payload']['statement']['property']['id']
        for key, entry in dictionary.items() if key.startswith('RELATION')
        and any(q['property']['id'] in meaning for q in entry['payload']['statement'].get('qualifiers', []))
    }
    candidates = []
    for key, entry in dictionary.items():
        if not key.startswith('RELATION'):
            continue
        statement = entry['payload']['statement']
        if entry.get('exists') == 'true' and statement['property']['id'] not in with_meaning:
            continue
        subject = resolve_item_reference(dictionary, entry['url'].split('/')[-2])
        value = resolve_item_reference(dictionary, statement['value']['content'])
        if not (isinstance(subject, str) and QID_RE.match(subject)) or value == '':
            continue        # new item: the statement cannot exist yet
        qualifiers = statement.get('qualifiers', [])
        meaning_values = {
            (q['property']['id'], json.dumps(resolve_item_reference(dictionary, q['value']['content']),
                                             sort_keys=True))
            for q in qualifiers if q['property']['id'] in meaning
        }
        added = [q for q in qualifiers if q['property']['id'] not in meaning]
        if any(v == '""' for _, v in meaning_values):
            continue        # its meaning refers to a new item: a new statement
        if not added and entry.get('exists') != 'true':
            continue        # nothing to add: a new statement
        candidates.append((key, subject, statement, value, meaning_values, added))
    if not candidates:
        return

    claims_by_item = fetch(sorted({c[1] for c in candidates}))
    planned = {}    # statement ID -> qualifiers already planned for it
    for key, subject, statement, value, meaning_values, added in candidates:
        prop_id, data_type = statement['property']['id'], statement['property']['data_type']
        best = None
        for claim in claims_by_item.get(subject, {}).get(prop_id, []):
            if not snak_matches(claim.get('mainsnak', {}), value, data_type):
                continue
            claim_meaning = {
                (q_prop, json.dumps(snak['datavalue']['value'].get('id')
                                    if isinstance(snak['datavalue']['value'], dict)
                                    and 'id' in snak['datavalue']['value']
                                    else snak['datavalue']['value'], sort_keys=True))
                for q_prop, snaks in claim.get('qualifiers', {}).items() if q_prop in meaning
                for snak in snaks if 'datavalue' in snak
            }
            if not same_meaning(meaning_values, claim_meaning, role):
                continue
            missing = [
                q for q in added
                if not any(snak_matches(snak, resolve_item_reference(dictionary, q['value']['content']),
                                              q['property']['data_type'])
                           for snak in claim.get('qualifiers', {}).get(q['property']['id'], []))
                and json.dumps(q, sort_keys=True) not in planned.get(claim['id'], set())
            ]
            # Fewest qualifiers to add; of those, a statement with exactly these roles
            rank = (len(missing), claim_meaning != meaning_values)
            if best is None or rank < best[2]:
                best = (claim['id'], missing, rank)
        entry = dictionary[key]
        if best is None:
            # no statement with this meaning on the portal: a new one (also
            # when the existence check found one with another meaning)
            entry['exists'] = 'false'
            continue
        if not best[1]:
            entry['exists'] = 'true'
            continue
        entry['exists'] = 'partial'
        entry['statement_id'] = best[0]
        entry['add_qualifiers'] = best[1]
        planned.setdefault(best[0], set()).update(json.dumps(q, sort_keys=True) for q in best[1])


def check_symbols(dictionary, properties, fetch):
    '''Compare new "in defining formula" statements with the symbols of the item on the portal.

    A symbol stands for exactly one quantity of its formula or quantity
    (the checks ensure this within the questionnaire).  For every such
    statement not on the portal yet, the statements of the same item
    with the same symbol decide:

    - one with another quantity: the export stops, MaRDMO cannot change
      what the symbol stands for (e.g. a symbol block of a fetched
      formula deleted and added again with another quantity);
    - one without a quantity (no "symbol represents"): it gets the
      quantity (``'partial'``) instead of a second statement;
    - none: a new statement.

    Args:
        dictionary: The payload dictionary; its RELATION entries are marked.
        properties: ``{name: PID}`` of the portal.
        fetch:      ``fetch(qids)`` returns ``{qid: claims}`` of portal items.

    Raises:
        DocumentationProblem: One argument per symbol that stands for another
            quantity on the portal.
        PortalUnavailable: If the claims cannot be fetched.
    '''
    in_formula, represents = properties.get('in defining formula'), properties.get('symbol represents')
    if not in_formula or not represents:
        return
    entries = []
    for key, entry in dictionary.items():
        if not key.startswith('RELATION') or entry.get('exists') != 'false':
            continue
        statement = entry['payload']['statement']
        if statement['property']['id'] != in_formula:
            continue
        subject = resolve_item_reference(dictionary, entry['url'].split('/')[-2])
        quantity = [q for q in statement.get('qualifiers', []) if q['property']['id'] == represents]
        if not (isinstance(subject, str) and QID_RE.match(subject)) or len(quantity) != 1:
            continue
        entries.append((key, subject, statement['value']['content'], quantity[0]))
    if not entries:
        return

    claims_by_item = fetch(sorted({e[1] for e in entries}))
    labels = {e.get('id'): e.get('label') for k, e in dictionary.items()
              if k.startswith('Item') and e.get('id')}
    conflicts, taken = [], set()
    for key, subject, symbol, qualifier in entries:
        quantity = resolve_item_reference(dictionary, qualifier['value']['content'])
        same_symbol = [
            (claim, {snak['datavalue']['value'].get('id')
                     for snak in claim.get('qualifiers', {}).get(represents, [])
                     if isinstance(snak.get('datavalue', {}).get('value'), dict)})
            for claim in claims_by_item.get(subject, {}).get(in_formula, [])
            if claim.get('mainsnak', {}).get('datavalue', {}).get('value') == symbol
        ]
        entry = dictionary[key]
        if quantity and any(quantity in found for _, found in same_symbol):
            entry['exists'] = 'true'
            continue
        other = sorted({qid for _, found in same_symbol for qid in found})
        if other:
            shown = ', '.join(f'{qid} ({labels[qid]})' if labels.get(qid) else qid for qid in other)
            message = _(
                '"{label}" ({qid}): on the MaRDI Portal the symbol {symbol} already stands for {other}. '
                'MaRDMO cannot change this: use that quantity for the symbol, unlock the item for editing, or correct it on '
                'the MaRDI Portal.'
            ).format(label=labels.get(subject) or subject, qid=subject, symbol=symbol, other=shown)
            if _DEFER.get():
                entry['symbol_conflict'] = message
            else:
                conflicts.append(message)
            continue
        incomplete = next((claim for claim, found in same_symbol
                           if not found and claim['id'] not in taken), None)
        if incomplete is not None:
            taken.add(incomplete['id'])
            entry['exists'] = 'partial'
            entry['statement_id'] = incomplete['id']
            entry['add_qualifiers'] = [qualifier]
    if conflicts:
        raise DocumentationProblem(*conflicts)


def check_shared_values(dictionary, properties, fetch):
    '''An item has one value of each property of :data:`SHARED_VALUES`: another one is a conflict (#447).

    The number of cores is a fact about the CPU, answered on each hardware
    with it.  Two numbers for one CPU in the documentation, or another number
    than the portal's, would leave the CPU with both.  A locked tab shows the
    portal as loaded and is no conflict (:func:`preferring`).  Curating the
    hardware replaces the portal's number: inside :func:`deferring_symbols`
    the entries are only marked (``value_conflict``, the message), the plan
    settles those it replaces, and whoever defers reports what is left
    (:func:`value_conflicts`).

    Raises:
        DocumentationProblem: One argument per conflict.
        PortalUnavailable: If the claims cannot be fetched.
    '''
    shared = {properties[name] for name in SHARED_VALUES if name in properties}
    given = {}      # (item key, property) -> [(entry, value)]
    for key, entry in dictionary.items():
        if key.startswith('Item'):
            for statement in entry.get('statements') or []:
                if statement[0] in shared:
                    given.setdefault((key, statement[0]), []).append((entry, statement[2]))
        elif key.startswith('RELATION') and entry['payload']['statement']['property']['id'] in shared:
            if _tabs_kind(entry) != 'locked':
                statement = entry['payload']['statement']
                given.setdefault((entry['url'].split('/')[-2], statement['property']['id']), []).append(
                    (entry, statement['value']['content']))

    def number(value):
        return str(value.get('amount', '')).lstrip('+')

    posted = {}
    for (item, prop), found in given.items():
        label = dictionary.get(item, {}).get('label') or item
        numbers = sorted({number(value) for _entry, value in found})
        if len(numbers) > 1:
            for entry, _value in found:
                entry['value_conflict'] = _(
                    '"{label}": the documentation gives different numbers of processor cores ({numbers}). '
                    'A CPU has one number of cores: enter the same everywhere.'
                ).format(label=label, numbers=', '.join(numbers))
        elif found[0][0].get('exists') == 'false':
            qid = resolve_item_reference(dictionary, item)
            if isinstance(qid, str) and QID_RE.match(qid):
                posted[(qid, prop)] = (label, *found[0])
    claims_by_item = fetch(sorted({qid for qid, _prop in posted})) if posted else {}
    for (qid, prop), (label, entry, value) in posted.items():
        portal = sorted({number(claim['mainsnak']['datavalue']['value'])
                         for claim in claims_by_item.get(qid, {}).get(prop, []) if 'datavalue' in claim['mainsnak']})
        if portal:
            entry['value_conflict'] = _(
                '"{label}" ({qid}) has {portal} processor cores on the MaRDI Portal, the documentation says '
                '{number}. A CPU has one number of cores: use the number of the portal, or correct it on the '
                'MaRDI Portal.').format(label=label, qid=qid, portal=', '.join(portal), number=number(value))
    if not _DEFER.get() and value_conflicts(dictionary):
        raise DocumentationProblem(*value_conflicts(dictionary))
