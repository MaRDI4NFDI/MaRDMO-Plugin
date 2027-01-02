'''Everything that has to pass before the export, run by the preview and again by the export (#152).

:func:`run` runs the checks and, when they find nothing, the export's own
checks on the payload (invalid values, statements and symbols on the MaRDI
Portal, the order of the items).  Imported answers nobody confirmed yet
stop the export too (#361).  The preview shows what it finds and
offers the export only when nothing is left; the export runs it once more,
since the documentation or the portal may have changed in between.
'''
import copy
import logging
from contextlib import nullcontext
from dataclasses import dataclass, field

from django.utils.translation import gettext as _, gettext_noop as N_

from . import curation
from .duplicates import PREVIEW_DEADLINE, PREVIEW_RETRY_WAITS
from ..core.config import get_url
from .ordering import cycle_groups, is_cyclic
from .payload import DocumentationProblem, PortalUnavailable
from .payload.claims import deferring_symbols, preferring, sharing, symbol_conflicts, value_conflicts
from .problems import Problem
from ..project.confirmed_symbols import available
from ..sources.http import check_limits

_logger = logging.getLogger(__name__)

# The section of the problems the export's own checks find (they have no page)
EXPORT_SECTION = N_('Export')


@dataclass
class Gate:
    '''What :func:`run` found.

    Attributes:
        problems:    :class:`~MaRDMO.export.problems.Problem` of the checks or, when
                     these found nothing, of the export's own checks.
        hints:       What portal items of the documentation could have
                     (:attr:`~MaRDMO.export.problems.Problem.hint`, #167); they do
                     not prevent the export.  Not those of locked tabs.
        locked_hints: The hints of locked tabs: loaded from the portal, the item
                     not curated (#442).  The preview only counts the items
                     (:attr:`locked_items`).
        unreachable: The MaRDI Portal did not answer a check (duplicates, TeX
                     check, the statements of existing items); the message.
        duplicates:  Items of the documentation are on the portal already
                     (the preview's list); the export's checks were not run.
        unconfirmed: The tabs whose imported answers nobody confirmed yet
                     (:func:`MaRDMO.exchange.review.pending`, #361); the
                     export's checks were not run.
        additions:   The locked tabs of portal items with additions
                     (:func:`MaRDMO.project.protection.added_pages`, #468): the
                     user curates the item or removes them; the export's checks
                     were not run.
        symbols:     The formulas with symbols that no symbol table defines and
                     nobody confirmed (:class:`~MaRDMO.export.problems.Problem`
                     with ``symbols``, #367).
        ask_symbols: They wait for the user's decision; the export's checks
                     were not run.  Not if the confirmation cannot be stored
                     (:func:`MaRDMO.project.confirmed_symbols.available`).
        internal:    The export failed for a reason that is MaRDMO's, not the
                     documentation's (shown as a problem too).
        payload:     The payload and the write order, when nothing was found.
        curation:    What curating changes on the portal, per curated item
                     (:attr:`MaRDMO.export.curation.Plan.items`, #241): the
                     preview's box, and the export asks for a confirmation.
    '''
    problems: list = field(default_factory=list)
    hints: list = field(default_factory=list)
    locked_hints: list = field(default_factory=list)
    unreachable: str | None = None
    duplicates: bool = False
    unconfirmed: list = field(default_factory=list)
    additions: list = field(default_factory=list)
    symbols: list = field(default_factory=list)
    ask_symbols: bool = False
    internal: bool = False
    payload: dict | None = None
    dependency: dict | None = None
    curation: list = field(default_factory=list)

    @property
    def clear(self):
        '''Nothing prevents the export (hints do not).'''
        return not (self.problems or self.unreachable or self.duplicates or self.unconfirmed
                    or self.additions or self.ask_symbols)

    @property
    def groups(self):
        '''The problems by section and page, in their order: ``[(section, page, [messages])]``.

        *page* is the :class:`~MaRDMO.project.pages.PageRef` (``None`` for the
        export's own checks); the preview links it to the page.
        '''
        return _groups(self.problems)

    @property
    def hint_groups(self):
        '''The hints by section and page, as :attr:`groups`.'''
        return _groups(self.hints)

    @property
    def hint_items(self):
        '''The number of portal items with hints.'''
        return len(_items(self.hints))

    @property
    def locked_items(self):
        '''The number of portal items only :attr:`locked_hints` are about: curating them shows what they lack.'''
        return len(_items(self.locked_hints) - _items(self.hints))


def _items(hints):
    '''The items *hints* are about: two tabs of one item are one.'''
    return {(hint.page.item or hint.page) if hint.page is not None else hint.section for hint in hints}


def _groups(problems):
    '''*problems* by section and page, in their order: ``[(section, page, [messages])]``.'''
    groups = []
    for problem in problems:
        if groups and groups[-1][:2] == (problem.section, problem.page):
            groups[-1][2].append(problem.message)
        else:
            groups.append((problem.section, problem.page, [problem.message]))
    return groups


def run(project, answers, prepare_class, checks_class, preview=False, duplicates=None, unconfirmed=(),
        curated=None, loaded=None, ask_symbols=True, additions=()):
    '''Run the checks and, if they pass, the export's own checks on a copy of *answers*.

    Args:
        project:       The RDMO project.
        answers:       The answers of ``get_post_data`` (not changed).
        prepare_class: The catalog's worker (``PrepareModel`` ...).
        checks_class:  Its checks (``ModelChecks`` ...).
        preview:       Use the preview's shorter limits for the portal requests.
        duplicates:    The preview's :class:`~MaRDMO.export.duplicates.Report`; with
                       rows, the export's checks are not run.
        unconfirmed:   The tabs whose imported answers wait for a confirmation
                       (:func:`MaRDMO.exchange.review.pending`, read by the caller:
                       ``export`` does not use ``exchange``); with any, the
                       export's checks are not run.
        curated:       ``{(section, page): Baseline}`` of the pages whose item the user curates (#241).
        loaded:        The documentation as MaRDMO loaded it, or ``None`` without tabs of portal items
                       (:class:`MaRDMO.main.LoadedDocumentation`): ``pages``, every tab loaded from the
                       portal, and ``answers``, the answers with these tabs as loaded (read only when
                       needed, :func:`_curate`).
        ask_symbols:   Symbols without a quantity stop the export until the user decides (#367);
                       ``False`` only reports them (a document that is only checked).
        additions:     The locked tabs of portal items with additions
                       (:func:`MaRDMO.project.protection.added_pages`); with any, the
                       export's checks are not run (#468).

    Returns:
        :class:`Gate`.
    '''
    checks = checks_class()
    checks.curated, checks.as_loaded = curated or {}, loaded
    # The statements of portal items with an invalid value are looked up (#167)
    with check_limits(PREVIEW_RETRY_WAITS, PREVIEW_DEADLINE) if preview else nullcontext():
        found = list(checks.run(project=project, data=answers, catalog=str(project.catalog)))
    # The tabs MaRDMO loaded from the portal whose items the user does not curate (#241)
    locked = set(loaded.pages) - set(curated or {}) if loaded is not None else set()
    gate = Gate(problems=[problem for problem in found if not (problem.hint or problem.symbols)],
                hints=[problem for problem in found if problem.hint and not _on(locked, problem)],
                locked_hints=[problem for problem in found if problem.hint and _on(locked, problem)],
                symbols=[problem for problem in found if problem.symbols])
    gate.ask_symbols = bool(ask_symbols and gate.symbols and available())
    if checks.unreachable:
        gate.unreachable = checks.unreachable
    if duplicates is not None:
        gate.duplicates = bool(duplicates.rows)
        if duplicates.failed and not gate.unreachable:
            gate.unreachable = _('Could not check which items are on the MaRDI Portal already.')
    gate.unconfirmed = list(unconfirmed)
    gate.additions = list(additions)
    if not gate.clear:
        return gate

    limits = check_limits(PREVIEW_RETRY_WAITS, PREVIEW_DEADLINE) if preview else nullcontext()
    found = None
    try:
        # Where a curated tab and a locked one give a relation, the curated tab's qualifiers count (#241)
        with limits, sharing(), deferring_symbols(), preferring(set(curated or {}), locked):
            payload, dependency = prepare_class().export(copy.deepcopy(answers), get_url('mardi', 'uri'))
            if loaded is not None:
                found = _curate(project, payload, answers, prepare_class, checks_class, curated or {}, loaded)
        _settle(payload, found.settled if found is not None else [])
        # A problem of a curated tab drops its edits, also the one of a symbol: the problem is what the user needs
        # A symbol of a loaded tab that got another quantity on the portal since is ignored, not a conflict
        conflicts = symbol_conflicts(payload, found.ignored if found is not None else ())
        if conflicts and not (found is not None and found.problems):
            raise DocumentationProblem(*conflicts)
    except DocumentationProblem as problem:
        gate.problems = [Problem(EXPORT_SECTION, None, str(message)) for message in problem.args]
        return gate
    except PortalUnavailable as problem:
        gate.unreachable = str(problem.args[0]) if problem.args else _('The MaRDI Portal did not answer.')
        return gate
    except (ValueError, KeyError) as error:
        gate.internal = True
        gate.problems = [Problem(EXPORT_SECTION, None, str(message)) for message in (error.args or [error])]
        return gate
    if is_cyclic(dependency):
        # The export breaks every cycle (payload.order_items, #164): one left is a bug
        gate.internal = True
        items = [' -> '.join(payload.get(key, {}).get('label') or key for key in group)
                 for group in cycle_groups({key: set(deps) for key, deps in dependency.items()})]
        gate.problems = [Problem(EXPORT_SECTION, None, _(
            'The new items could not be put in an order of creation ({items}); nothing was exported, '
            'please report this to the MaRDMO developers').format(items='; '.join(items) or '?'))]
        return gate
    if found is not None:
        gate.hints += found.hints
        if found.problems:
            gate.problems = found.problems
            return gate
    conflicts = value_conflicts(payload, found.ignored if found is not None else ())
    if conflicts:
        gate.problems = [Problem(EXPORT_SECTION, None, message) for message in conflicts]
        return gate
    if found is not None:
        for key in found.ignored:
            payload.pop(key, None)
        payload.update(found.edits)
        if found.pages:
            payload[curation.CURATED] = found.pages
        gate.curation = found.items
    gate.payload, gate.dependency = payload, dependency
    return gate


def _on(tabs, problem):
    '''Whether the page of *problem* is one of *tabs* (``{(section, page)}``).'''
    return problem.page is not None and (problem.page.section, problem.page.index) in tabs


def _settle(payload, keys):
    '''The ``RELATION`` entries *keys* are put on the portal by an edit (a replaced statement): not posted.'''
    for key in keys:
        entry = payload.get(key)
        if entry is None:
            continue
        entry['exists'] = 'true'
        for name in ('statement_id', 'add_qualifiers', 'symbol_conflict', 'value_conflict'):
            entry.pop(name, None)


def _curate(project, payload, answers, prepare_class, checks_class, curated, loaded):
    '''What curating the pages *curated* changes on the portal (:func:`MaRDMO.export.curation.plan`).

    The export as loaded is built only when it is needed: a tab is curated,
    or the export posts a statement of a tab loaded from the portal that the
    portal does not have (removed since loading?).  Without a curated tab, an
    export as loaded that fails changes nothing: the statements are posted.
    '''
    if not (curated or curation.missing_loaded(payload, loaded.pages)):
        return curation.Plan()
    try:
        loaded_payload, __ = prepare_class().export(copy.deepcopy(loaded.answers), get_url('mardi', 'uri'))
    except DocumentationProblem:
        if curated:
            raise
        _logger.warning('The export as loaded failed; statements removed on the portal are posted again')
        return curation.Plan()
    return curation.plan(project, curated, loaded_payload, payload, loaded.answers, answers,
                         get_url('mardi', 'uri'), get_url('mardi', 'api'),
                         names=getattr(checks_class, 'section_map', None), loaded_tabs=loaded.pages)
