'''The checks of a documentation before the export: what they share (#198).

:class:`ChecksBase` holds the shared checks; each catalog has its own
subclass (``model/checks.py``, ``algorithm/checks.py``,
``workflow/checks.py``), which its :class:`~MaRDMO.core.catalogs.Catalog`
names.  They return what they find as :class:`~MaRDMO.export.problems.Problem`
(see :mod:`MaRDMO.export.pipeline`).

Three kinds of findings (#167): what a page lacks (:meth:`ChecksBase._missing`),
an invalid value (:meth:`ChecksBase._invalid`) and a broken structure
(:meth:`ChecksBase._error`: a relation without type or target, an item
without page, the same item twice).  The export creates own items and
Wikidata items: every finding of theirs prevents it.  A MaRDI Portal item
is not created: what it lacks, and an invalid value it has already, are
hints the preview offers to complete; only what MaRDMO would write must be
valid, and the structure always.  What a row of a block lacks (an
assumption, the quantity of a symbol, the software of an algorithm) is a
hint only if MaRDMO loaded the row from the portal (its baseline): a row the
user added is written and must be complete (#283).  An option without its
value is never loaded: always a problem (:meth:`ChecksBase._incomplete`).

The messages are translated when the checks run (the language of the
request); sections and class names stay English in the problems and are
marked with ``N_`` so that the catalog has them (see :mod:`MaRDMO.export.problems`).
'''
from django.utils.translation import gettext as _, gettext_noop as N_

from ..core.properties import get_mathalgodb, get_mathmoddb
from ..core.config import get_options, get_properties, get_url
from ..core.properties import find_reference
from ..core.constants import BASE_URI, BENCHMARK_REFERENCES, SOFTWARE_REFERENCES
from ..core.ids import NOT_FOUND, is_item_id, is_own_item
from ..project.baseline import loaded_rows
from ..project.pages import PageRef, add_tab_names, page_ref
from ..core.patterns import LINE_BREAK_RE
from .problems import Problem
from ..components.publication.worker import IDENTIFIER_PROPERTIES, identifiers_of, lookup_identifier
from ..components.publication.types import not_publication
from ..components.publication.utils import SOURCE_NAMES, unanswered_sources
from ..components.validators import (
    IDENTIFIER_NAMES,
    doi_problem,
    identifier_problem,
    short_description_problem,
    swmath_problem,
    url_problem,
    url_schemes,
)
from .payload import PortalUnavailable
from .payload.claims import fetch_claims
from ..sources.http import check_deadline

# The scheme of each identifier of a publication (its option key, #219)
PUBLICATION_SCHEMES_OF = {'DOI': 'doi', 'ARXIV': 'arxiv', 'ZBMATH_DE': 'zbmath', 'ZBMATH_ZBL': 'zbmath'}

# An item without a real ID: the project was made before MaRDMO 0.8.0, which
# gives every item one (see ids.py); such projects are not supported
OLD_PROJECT = N_('Made with MaRDMO before 0.8.0, not supported (enter it in a new project)')


def without_page(values):
    '''Return ``True`` if one of the resolved relations *values* is an own item without page.

    The preview resolves a relation to the page with its ID (a
    :class:`~MaRDMO.project.pages.PageRef`); one that keeps a ``user:`` ID refers to
    an own item whose page is not there (deleted, or not in this section).
    '''
    return any(isinstance(value, str) and is_own_item(value) for value in values)


# IDs of answers saved before 0.8.0: own items, and new authors and journals of
# publications (#118)
_OLD_IDS = (NOT_FOUND, 'no author found', 'no journal found')


def has_old_id(entry):
    '''Return ``True`` if *entry* or an answer in it has an ID of before 0.8.0 ("not found").'''
    if not isinstance(entry, dict):
        return False
    return entry.get('ID') in _OLD_IDS or any(has_old_id(value) for value in entry.values())


# The answers of a row of each block that the checks report rows of, by the page's section and the
# answers' field: attribute paths under .../domain/ (#283).  Rows are read within their block, as
# the blocks of a page number their sets alike (MaRDMO.project.baseline.LoadedRows).
ROW_BLOCKS = {
    ('model', 'RelationMM'): ('model/model-relation', 'model/model-relatant', 'model/model-assumption'),
    ('task', 'RelationT'): ('task/task-relation', 'task/task-relatant', 'task/task-assumption'),
    ('formulation', 'RelationMF'): ('formulation/formulation-relation', 'formulation/formulation-relatant',
                                    'formulation/formulation-assumption'),
    ('quantity', 'RelationQQ'): ('quantity/quantity-to-quantity/relation', 'quantity/quantity-to-quantity/relatant',
                                 'quantity/quantity-to-quantity/assumption'),
    ('formulation', 'element'): ('formulation/element/symbol', 'formulation/element/quantity'),
    ('quantity', 'element'): ('quantity/element/symbol', 'quantity/element/quantity'),
    ('workflow', 'model_task_pairs'): ('workflow/model', 'workflow/task'),
    ('processstep', 'algorithm_software_pairs'): (
        'processstep/algorithm-relatant', 'processstep/algorithm-parameter', 'processstep/software-relatant',
        'processstep/software-documentation', 'processstep/hardware-relatant'),
    ('processstep', 'method_instrument_pairs'): (
        'processstep/method-relatant', 'processstep/method-parameter', 'processstep/method-documentation',
        'processstep/instrument-relatant'),
    ('hardware', 'cpu_entries'): ('hardware/cpu', 'hardware/number-of-cpu', 'hardware/cores'),
}


def row_of(key):
    '''The row (set index) of the answers key *key* of a block: ``3`` or ``"3|0"`` (set|collection).'''
    return int(str(key).split('|', 1)[0])


# Reference answers to check: (option key, label in messages, noun for "no ... provided")
SOFTWARE_REFERENCE_CHECKS = (
    ('DOI',             'DOI',             'ID'),
    ('SWMATH',          N_('swMATH ID'),       'ID'),
    ('DESCRIPTION_URL', N_('Description URL'), 'URL'),
    ('SOURCECODE_URL',  N_('Repository URL'),  'URL'),
)
BENCHMARK_REFERENCE_CHECKS = (
    ('DOI',             'DOI',             'ID'),
    ('MORWIKI',         N_('MORwiki ID'),      'ID'),
    ('DESCRIPTION_URL', N_('Description URL'), 'URL'),
    ('SOURCECODE_URL',  N_('Repository URL'),  'URL'),
)

# The portal property of each reference option
REFERENCE_PROPERTIES = {option: name for option, name, _type in (*SOFTWARE_REFERENCES, *BENCHMARK_REFERENCES)}


def _normalized(value):
    '''*value* as the statements of the portal have it: text without surrounding spaces and leading "+".'''
    return str(value).strip().lstrip('+')


def _snak_texts(snak):
    '''The texts of a portal snak's value: string, monolingual text, amount, time (and its year), item.'''
    value = (snak.get('datavalue') or {}).get('value')
    if isinstance(value, str):
        return {_normalized(value)}
    if not isinstance(value, dict):
        return set()
    if 'text' in value:
        return {_normalized(value['text'])}
    if 'amount' in value:
        return {_normalized(value['amount'])}
    if 'time' in value:
        time = _normalized(value['time'])
        return {time, time.split('-', 1)[0]}
    if 'id' in value:
        return {value['id']}
    return set()


def _no_citation_message(scheme, value):
    '''Why the publication with the identifier *value* (*scheme*) has no citation, from its last lookup (#277).

    Sources that did not answer are named: the identifier may well be right.
    If all answered, none knows it.  Without a record of the lookup (another
    process, or long ago) the message leaves both open.
    '''
    name = _(IDENTIFIER_NAMES[scheme])
    unanswered = unanswered_sources(scheme, value)
    if unanswered:
        return _('No citation found for the {identifier} {value}: {sources} did not answer. Open the preview again '
                 'later').format(identifier=name, value=value,
                                 sources=', '.join(SOURCE_NAMES[source] for source in unanswered))
    if unanswered == []:
        return _('No source knows the {identifier} {value}: check the {identifier}').format(identifier=name,
                                                                                          value=value)
    return _('No citation found for the {identifier} {value}: check the {identifier}, or open the preview again '
             'later').format(identifier=name, value=value)


class ChecksBase:
    '''Core infrastructure: registry init, error helpers, shared checks, and publication.

    The checks of a catalog are a subclass (``model/checks.py`` etc., named by
    its :class:`~MaRDMO.core.catalogs.Catalog`) with a method ``run`` and these
    class attributes, which the shared checks read:

    - ``section_map``: section of the answers → its name in the messages;
    - ``page_sections``: the sections whose pages need ID, Name and Description;
    - ``long_text_sections``: the sections whose long texts must be single lines;
    - ``long_text_labels``: section → the name of its long description, if not
      "Detailed Description";
    - ``long_text_fields``: section → further single-line answers ``{key: name}``;

    and the method :meth:`_publication_relations`.
    '''

    section_map = {}
    page_sections = ()
    long_text_sections = ()
    long_text_labels = {}
    long_text_fields = {}

    def __init__(self):
        '''Initialise with ontology registries and an empty error list.'''
        self.mathmoddb = get_mathmoddb()
        self.mathalgodb = get_mathalgodb()
        self.err = []
        # Set when the MaRDI Portal did not answer a check (the TeX check): what it is
        self.unreachable = None
        # Statements of portal items, looked up for their invalid values (_invalid)
        self._claims = {}
        # The project checked (run) and the rows of its portal pages as MaRDMO loaded them (_missing)
        self.project = None
        self._loaded = {}
        # The curated pages ({(section, page): …}) and the answers as loaded (MaRDMO.main.LoadedDocumentation,
        # read only when needed): what the user removed on a curated page is no gap of the portal item (#241)
        self.curated = {}
        self.as_loaded = None

    # -------------------------------------------------------------------------
    # Helpers
    # -------------------------------------------------------------------------

    @staticmethod
    def _error(section, page, message, field=None):
        '''The :class:`~MaRDMO.export.problems.Problem` *message* of *page* in *section*.

        As text it reads ``"Section (Page <tab>): message"``.
        '''
        return Problem(section, page, message, field)

    def _missing(self, section, page, message, field=None, rows=None):
        '''Report what *page* lacks: a problem, or a hint on the page of a MaRDI Portal item (#167).

        The export does not create a portal item, so what it lacks does not
        prevent the export; the preview offers to complete it.  What a row of
        a block lacks (*rows*: the rows of *field* concerned) is a hint only
        if MaRDMO loaded these rows from the portal: a row the user added is
        written to the portal and must be complete (#283).  What the user
        removed on a curated page is a problem as well (#241).
        '''
        hint = bool(page is not None and page.portal)
        if hint and rows is not None:
            hint = self._rows_loaded(page, field, rows)
        elif hint and self._removed_by_curating(page, field):
            hint = False
        self.err.append(Problem(section, page, message, field, hint=hint))

    def _removed_by_curating(self, page, field):
        '''Whether the user removed *field* of the curated *page*: the page had it when MaRDMO loaded it (#241).'''
        if field is None or (page.section, page.index) not in self.curated or self.as_loaded is None:
            return False
        return bool(((self.as_loaded.answers.get(page.section) or {}).get(page.index) or {}).get(field))

    def _incomplete(self, section, page, message, field=None):
        '''Report an entry the user began and left incomplete (an option without its value): a problem.

        MaRDMO loads no such entry from the portal, so it is the user's also
        on the page of a portal item (#283).
        '''
        self.err.append(Problem(section, page, message, field))

    def _rows_loaded(self, page, field, rows):
        '''Whether MaRDMO loaded the *rows* of *field* on the portal *page* as they are (its baseline, #241).

        Without baseline (a copied or imported project, ``migrate`` not run)
        nothing is known: as before #283, what a portal page lacks is a hint.
        '''
        if self.project is None:
            return True
        key = (page.section, page.index)
        if key not in self._loaded:
            self._loaded[key] = loaded_rows(self.project, page.section, page.index)
        loaded = self._loaded[key]
        if loaded is None:
            return True
        attributes = [f'{BASE_URI}domain/{path}' for path in ROW_BLOCKS[(page.section, field)]]
        return all(loaded(row, attributes) for row in rows)

    def _invalid(self, section, page, message, field=None, values=(), stored_as=None):
        '''Report the invalid *values* of *page*: a problem, or a hint if its MaRDI Portal item has them (#167).

        MaRDMO writes to a portal item only what it does not have, so an
        invalid value of the portal item itself is not written and does not
        prevent the export; one the user added does.  The statements of the
        portal item are looked up only for such a value
        (:meth:`_portal_values`).  Where the user chooses the kind of the
        value, *stored_as* names its property (:func:`get_properties`): a
        URL of the portal item is not its DOI (#445).
        '''
        hint = False
        values = [value for value in values if value not in (None, '')]
        if page is not None and page.portal and values:
            known = self._portal_values(page.item, stored_as=stored_as)
            hint = known is None or all(_normalized(value) in known for value in values)
        self.err.append(Problem(section, page, message, field, hint=hint))

    def _portal_values(self, item, qualifiers=True, stored_as=None):
        '''The values of the statements of the portal item *item* (``mardi:Q…``) as text, or ``None``.

        Main values and, unless *qualifiers* is false, qualifiers, normalized as :func:`_normalized`; with
        *stored_as*, the name of a property, only its values.  If the portal does not answer, ``None``: the
        finding stays a hint, and :attr:`unreachable` keeps the export waiting.
        '''
        qid = item.split(':', 1)[1]
        try:
            claims = fetch_claims([qid], get_url('mardi', 'api'), check_deadline(), 'statements', self._claims)
        except PortalUnavailable as problem:
            self.unreachable = self.unreachable or str(problem.args[0])
            return None
        wanted = get_properties()[stored_as] if stored_as else None
        found = set()
        for prop, statements in claims.get(qid, {}).items():
            for statement in statements:
                snaks = [(prop, statement.get('mainsnak', {}))]
                if qualifiers:
                    snaks += [(name, snak) for name, found_snaks in statement.get('qualifiers', {}).items()
                              for snak in found_snaks]
                for name, snak in snaks:
                    if wanted in (None, name):
                        found |= _snak_texts(snak)
        return found

    def _start(self, project, data):
        '''Begin the checks of *project* (its answers *data*): keep the project, name the pages by their tabs.'''
        self.project = project
        self._loaded = {}
        self._tab_names(project, data)

    @staticmethod
    def _tab_names(project, data):
        '''Give the pages of *data* their tab names, if the answers do not have them yet.

        ``get_post_data`` writes them (:func:`~MaRDMO.project.pages.add_tab_names`);
        the checks name the pages by them.
        '''
        if any(isinstance(entry, dict) and 'Tab' not in entry
               for pages in data.values() if isinstance(pages, dict) for entry in pages.values()):
            add_tab_names(project, data)

    @staticmethod
    def _page(section, index, entry):
        '''The :class:`~MaRDMO.project.pages.PageRef` of page *index* of *section* (answers *entry*).'''
        return page_ref(section, index, entry)

    def _check_static(self, data, page_name, relation, from_class, to_class):
        '''Append an error if a mandatory single-value relation is missing or its item has no page.

        Args:
            data:       Entity answer dict.
            page_name:  Human-readable page label used in the error message.
            relation:   Key in *data* for the relation (e.g. ``"RelationRP"``).
            from_class: Display name of the source entity (for the error message).
            to_class:   Display name of the expected target entity.
        '''
        if not data.get(relation):
            self._missing(from_class, page_name, _('Missing {item}').format(item=_(to_class)), relation)
        elif without_page(data[relation].values()):
            self.err.append(
                self._error(
                    section = from_class,
                    page    = page_name,
                    message = _('Selected {item} not found in {item} Section').format(item=_(to_class)),
                    field   = relation
                )
            )
        self._check_self((data.get(relation) or {}).values(), page_name, relation, from_class, to_class)

    def _check_optional_static(self, data, page_name, relation, from_class, to_class):
        '''Append an error if an optional single-value relation is selected but its item has no page.

        Unlike :meth:`_check_static`, a missing relation is not an error.

        Args:
            data:       Entity answer dict.
            page_name:  Human-readable page label used in the error message.
            relation:   Key in *data* for the relation.
            from_class: Display name of the source entity.
            to_class:   Display name of the expected target entity.
        '''
        if data.get(relation) and without_page(data[relation].values()):
            self.err.append(
                self._error(
                    section = from_class,
                    page    = page_name,
                    message = _('Selected {item} not found in {item} Section').format(item=_(to_class)),
                    field   = relation
                )
            )
        self._check_self((data.get(relation) or {}).values(), page_name, relation, from_class, to_class)

    def _check_self(self, relatants, page, relation, from_class, to_class):
        '''Report an item related to itself (#435): a problem, or a hint if its portal item has the relation.

        *relatants* are the resolved targets of *relation*.  The item IDs are
        compared, not the pages: two tabs of one item are the same item.  A
        qualifier naming the item is no relation: a quantity can be a symbol
        of its own definition.
        '''
        if page is None or not is_item_id(page.item):
            return
        if not any((relatant.item if isinstance(relatant, PageRef) else relatant) == page.item
                   for relatant in relatants):
            return
        hint = False
        if page.portal:
            known = self._portal_values(page.item, qualifiers=False)
            hint = known is None or page.item.split(':', 1)[1] in known
        self.err.append(Problem(from_class, page, _('An item cannot be related to itself ({item})').format(
            item=_(to_class)), relation, hint=hint))

    def _check_without_section_items(self, items, parent_page, parent_class, item_class, items_field=None):
        '''Validate name and description for inline items that have no dedicated section.

        Only validates user-defined entries (``user:`` ID); portal-matched
        items are skipped.  Mirrors the checks in ``_name.html`` and
        ``_short_description.html``.

        Args:
            items:        Dict of item dicts (e.g. ``ivalue.get("programminglanguage", {})``)
            parent_page:  Human-readable page label of the parent entity.
            parent_class: Display name of the parent entity (for error section).
            item_class:   Display name of the inline item type (e.g. ``"Programming Language"``).
            items_field:  The answer the preview shows the items with (the problems' field).
        '''
        for item in items.values():
            if not is_own_item(item.get('ID')):
                continue
            name = item.get('Name', '')
            desc = item.get('Description', '')
            label = name or _('(unnamed)')
            if not name:
                self.err.append(self._error(
                    parent_class, parent_page,
                    _('Missing {item} Name ({label})').format(item=_(item_class), label=label),
                    field=items_field
                ))
            problem = short_description_problem(desc, name)
            if problem:
                message = {
                    'missing':      _('Missing {item} Short Description'),
                    'too_long':     _('{item} Short Description Too Long'),
                    'same_as_name': _('Equal {item} Name and Short Description Forbidden'),
                }[problem].format(item=_(item_class))
                self.err.append(self._error(parent_class, parent_page, f'{message} ({label})', field=items_field))

    def _check_references(self, references, section, page_name, checks):
        '''Check selected reference options: value present; DOI, swMATH ID and URLs valid.

        References are looked up by option, not by position (see
        :func:`~MaRDMO.core.properties.find_reference`).

        Args:
            references: Reference answers ``{collection_index: [option_uri, text]}``.
            section:    Section name for error messages (e.g. ``"Software"``).
            page_name:  Human-readable page label for error messages.
            checks:     Tuples ``(option key, label, noun)``, e.g.
                        :data:`SOFTWARE_REFERENCE_CHECKS`.
        '''
        options = get_options()
        for option_key, label, noun in checks:
            entry = find_reference(references, options[option_key])
            if not entry:
                continue
            if not entry[1]:
                self._incomplete(section, page_name,
                                 _('{label} selected, but no {noun} provided!').format(label=_(label), noun=noun),
                                 'reference')
            else:
                if noun == 'URL':
                    problem = url_problem(entry[1], url_schemes(options[option_key]))
                elif option_key == 'DOI':
                    problem = doi_problem(entry[1])
                elif option_key == 'SWMATH':
                    problem = swmath_problem(entry[1])
                else:
                    problem = None
                if problem:
                    self._invalid(section, page_name, _('Invalid {label}: {problem}').format(label=_(label), problem=problem),
                                  'reference', [entry[1]], REFERENCE_PROPERTIES[option_key])

    def _check_doc_entries(self, doc, options, page_name, context_label, doc_field=None):
        '''Validate that each selected doc entry has a non-empty text value.

        Args:
            doc:           Dict ``{collection_index: [option_uri, text]}``.
            options:       Options dict from :func:`~MaRDMO.core.config.get_options`.
            page_name:     Human-readable page label for error messages.
            context_label: Label prefix for the error (e.g. ``"Software Requirements"``).
            doc_field:     The answer the preview shows the entries with (the problems' field).
        '''
        for entry in doc.values():
            if not entry[1]:
                if entry[0] == options['DOI']:
                    label = 'DOI'
                elif entry[0] == options['URL']:
                    label = 'URL'
                else:
                    label = N_('Value')
                self._incomplete(N_('Process Step'), page_name,
                                 _('Missing {item} {label}').format(item=_(context_label), label=_(label)), doc_field)
            elif entry[0] == options['URL'] and url_problem(entry[1]):
                self._invalid(N_('Process Step'), page_name,
                              _('Invalid {item} URL: {problem}').format(item=_(context_label), problem=url_problem(entry[1])),
                              doc_field, [entry[1]], 'URL')
            elif entry[0] == options['DOI'] and doi_problem(entry[1]):
                self._invalid(N_('Process Step'), page_name,
                              _('Invalid {item} DOI: {problem}').format(item=_(context_label), problem=doi_problem(entry[1])),
                              doc_field, [entry[1]], 'DOI')

    def _check_flexible(
        self, data, page_name, relation, from_class, to_class=None, optional=True
    ):
        '''Append errors for a typed multi-value relation block.

        Checks for: missing block (when *optional* is ``False``), entries
        with no relation type, entries pointing to ``"MISSING OBJECT ITEM"``,
        entries pointing to own items without page, and the item itself
        (:meth:`_check_self`).

        Args:
            data:       Entity answer dict.
            page_name:  Human-readable page label for error messages.
            relation:   Key in *data* for the relation block.
            from_class: Display name of the source entity.
            to_class:   Display name of the target entity; defaults to
                        *from_class* when omitted.
            optional:   If ``False``, an empty relation block is also an error.
        '''
        to_class = to_class or from_class
        entries = data.get(relation, {})

        if not optional and not entries:
            self._missing(from_class, page_name, _('Missing {item}').format(item=_(to_class)), relation)

        if any(v['relation'] is None for v in entries.values()):
            self.err.append(
                self._error(
                    section = from_class,
                    page    = page_name,
                    message = _('Missing Relation Type ({item})').format(item=_(to_class)),
                    field   = relation
                )
            )

        if any(v['relatant'] == 'MISSING OBJECT ITEM' for v in entries.values()):
            self.err.append(
                self._error(
                    section = from_class,
                    page    = page_name,
                    message = _('Missing Object Item ({item})').format(item=_(to_class)),
                    field   = relation
                )
            )

        if without_page(v['relatant'] for v in entries.values()):
            self.err.append(
                self._error(
                    section = from_class,
                    page    = page_name,
                    message = _('Selected {item} not found in {item} Section').format(item=_(to_class)),
                    field   = relation
                )
            )

        self._check_self([v['relatant'] for v in entries.values()], page_name, relation, from_class, to_class)

    def id_name_description(self, project, data, catalog):
        '''Check that every entity page has a non-empty ID, Name, and Description.

        Also flags equal Name/Description pairs and overlong descriptions
        (rules from :func:`~MaRDMO.components.validators.short_description_problem`).
        Skips entity types not relevant to *catalog*.

        Args:
            project: RDMO project instance (used to look up page labels).
            data:    Top-level answers dict.
            catalog: Active catalog URI suffix.
        '''
        section_map, okeys = self.section_map, self.page_sections

        for okey, ovalue in data.items():
            if okey not in okeys:
                continue
            # Pages with one ID (e.g. a copied tab) are one item, and so are own
            # items with the same name and description ("new" in a relation
            # always makes another page): the export would merge them
            seen, own = {}, {}
            for ikey, ivalue in ovalue.items():
                page_name = self._page(okey, ikey, ivalue)
                if ivalue.get('ID') and seen.setdefault(ivalue['ID'], page_name) != page_name:
                    self.err.append(
                        self._error(
                            section = section_map[okey],
                            page    = page_name,
                            message = _('Same Item as Page {tab} (delete one of them)').format(tab=seen[ivalue["ID"]].tab),
                            field   = 'Name'
                        )
                    )
                elif is_own_item(ivalue.get('ID')) and ivalue.get('Name'):
                    same = own.setdefault((ivalue['Name'], ivalue.get('Description') or ''), page_name)
                    # Publications with the same name and description are one publication (other
                    # ones got their DOI in the description, pages.distinguish_publications, #183)
                    if same != page_name and okey == 'publication':
                        self.err.append(
                            self._error(
                                section = section_map[okey],
                                page    = page_name,
                                message = _('Same Publication as Page {tab} (delete one of them)').format(tab=same.tab),
                                field   = 'ID'
                            )
                        )
                    elif same != page_name:
                        self.err.append(
                            self._error(
                                section = section_map[okey],
                                page    = page_name,
                                message = _('Same Name and Short Description as Page {tab}').format(tab=same.tab),
                                field   = 'Name'
                            )
                        )
                if not ivalue.get('ID'):
                    self.err.append(
                        self._error(
                            section = section_map[okey],
                            page    = page_name,
                            message = _('Missing ID'),
                            field   = 'ID'
                        )
                    )
                if has_old_id(ivalue):
                    self.err.append(
                        self._error(
                            section = section_map[okey],
                            page    = page_name,
                            message = _(OLD_PROJECT),
                            field   = 'ID'
                        )
                    )
                # A new publication has the name and description of its
                # citation: publication() reports one without
                if okey == 'publication' and is_own_item(ivalue.get('ID')) and not ivalue.get('Name'):
                    continue
                # The export does not change the name and description of a
                # portal item: what is wrong with them is a hint there
                if not ivalue.get('Name'):
                    self._missing(section_map[okey], page_name, _('Missing Name'), 'Name')
                problem = short_description_problem(ivalue.get('Description'), ivalue.get('Name'))
                if problem:
                    self._missing(section_map[okey], page_name, {
                        'missing':      _('Missing Short Description'),
                        'too_long':     _('Short Description Too Long'),
                        'same_as_name': _('Equal Name and Short Description Forbidden'),
                    }[problem], 'Description')

    def single_line_text(self, project, data, catalog):
        '''Flag textarea answers containing line breaks, which the MaRDI Portal rejects.

        Covers the detailed descriptions (workflow: procedure), the formula
        reference, and the workflow reproducibility comments.  Values saved
        before the pre-save validator existed, imported projects, and API
        writes are only caught here.

        Args:
            project: RDMO project instance (used to look up page labels).
            data:    Top-level answers dict.
            catalog: Active catalog URI suffix.
        '''
        section_map, okeys = self.section_map, self.long_text_sections
        for okey in okeys:
            if not data.get(okey):
                continue
            for ikey, ivalue in data[okey].items():
                long_label = self.long_text_labels.get(okey, N_('Detailed Description'))
                fields = [(long_label, text, 'descriptionLong') for text in ivalue.get('descriptionLong', {}).values()]
                if isinstance(ivalue.get('reference'), str):
                    fields.append((N_('Reference'), ivalue['reference'], 'reference'))
                for key, label in self.long_text_fields.get(okey, {}).items():
                    for answer in ivalue.get(key, {}).values():
                        if answer and len(answer) > 1:
                            fields.append((label, answer[1], key))
                flagged = set()
                for label, text, line_field in fields:
                    if label in flagged or not (isinstance(text, str) and LINE_BREAK_RE.search(text)):
                        continue
                    flagged.add(label)
                    self._invalid(section_map[okey], self._page(okey, ikey, ivalue),
                                  _('Line Breaks Not Allowed in {field}').format(field=_(label)), line_field, [text])

    def _pairs(self, mapping, url_0, url_1):
        '''Return a set of the two URL strings for the given MathModDB/MathAlgoDB keys.'''
        return {
            mapping.get(key = url_0)["url"],
            mapping.get(key = url_1)["url"],
        }

    def _without_assumption(self, relations):
        '''The rows of *relations* (``{"set|collection": row}``) that need an assumption and have none.

        Approximations (#283); a row without relation type is none, ``_check_flexible`` reports it.
        '''
        pair = self._pairs(self.mathmoddb, 'approximates', 'approximated_by')
        return {row_of(key) for key, row in relations.items()
                if (row.get('relation') or {}).get('url') in pair and not row.get('assumption')}

    @staticmethod
    def _elements_without(elements, part):
        '''The rows of the symbol table *elements* without their *part* ("symbol" or "quantity").'''
        return {row_of(key) for key, element in elements.items() if not element.get(part)}

    # -------------------------------------------------------------------------
    # Publication Check (shared, behaviour differs by mode)
    # -------------------------------------------------------------------------

    def publication(self, project, data, catalog):
        '''Check Publication documentation completeness.

        Flags new publications without identifier, with an invalid one, or
        without citation (none found for the identifier); on the ID answer,
        where the identifier is given (#158, #219).  In
        algorithm mode, at least one Algorithm or Benchmark/Software link is
        required; in model mode, a Mathematical Model Entity link is mandatory.

        Args:
            project: RDMO project instance.
            data:    Top-level answers dict.
            catalog: Active catalog URI suffix.
        '''
        for ikey, ivalue in data.get('publication', {}).items():
            page_name = self._page('publication', ikey, ivalue)
            # The identifier is the publication's ID answer (doi:10.…, arxiv:…, zbmath:…;
            # #158, #219), where it is marked; the sources may have added others
            identifiers = identifiers_of(ivalue.get('reference'))
            if is_own_item(ivalue.get('ID')) and not identifiers:
                self.err.append(
                    self._error(
                        section = N_('Publication'),
                        page    = page_name,
                        message = _('Missing Publication Identifier (DOI, arXiv ID or zbMATH number)'),
                        field   = 'ID'
                    )
                )
            invalid = False
            for key, text in identifiers.items():
                scheme = PUBLICATION_SCHEMES_OF[key]
                problem = identifier_problem(scheme, text)
                if problem:
                    invalid = True
                    self._invalid(N_('Publication'), page_name,
                                  _('Invalid Publication {identifier}: {problem}').format(
                                      identifier=_(IDENTIFIER_NAMES[scheme]), problem=problem),
                                  'ID', [text], IDENTIFIER_PROPERTIES[key])
            looked_up = lookup_identifier(ivalue.get('reference'))
            # A citation without title has a description (#219): no name is fine then
            if (looked_up and not invalid and is_own_item(ivalue.get('ID')) and not ivalue.get('Name')
                    and not ivalue.get('Description')):
                self.err.append(
                    self._error(
                        section = N_('Publication'),
                        page    = page_name,
                        message = _no_citation_message(*looked_up),
                        field   = 'ID'
                    )
                )

            # Software, data sets and the like are not publications (#224): their kind as
            # the source has it, from the lookup or the selection
            other = not_publication(ivalue.get('entrytype'))
            if other:
                self.err.append(
                    self._error(
                        section = N_('Publication'),
                        page    = page_name,
                        message = _('Not a publication: {source} has it as "{kind}". Document software and data '
                                    'sets on their own pages, or remove this publication').format(
                                        source=other[1], kind=other[0]),
                        field   = 'ID'
                    )
                )

            self._publication_relations(ivalue, page_name)

    def _publication_relations(self, ivalue, page_name):
        '''Check the relations of the publication *ivalue* (page *page_name*) the catalog requires.'''
        raise NotImplementedError

    def _finalise(self):
        '''Return the problems, sorted by their text (the order of the error page).

        Returns:
            ``self.err``: a list of :class:`~MaRDMO.export.problems.Problem`, empty when
            no issues were found.  :func:`~MaRDMO.export.problems.report_lines` gives
            the error page's lines.
        '''
        self.err.sort(key=str)
        return self.err
