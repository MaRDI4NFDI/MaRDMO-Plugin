'''Wikibase REST API payload builder for MaRDMO exports.

Provides :class:`GeneratePayload`, which transforms a prepared answers dict
into a fully structured payload dict ready for posting to the MaRDI Portal:

- Builds ``Item*`` entries for every unique entity (labels, descriptions,
  aliases, statements, qualifiers).
- Builds ``RELATION_*`` entries for cross-item statements that reference
  other items by their temporary ``Item<n>`` placeholder.
- Builds ``ALIAS_*`` entries for alias additions to existing portal items.

:class:`GeneratePayload` holds the state and the current subject; its
methods come from three parts:

- :mod:`~MaRDMO.export.payload.statements`: statements, qualifiers, relations and aliases.
- :mod:`~MaRDMO.export.payload.creation`: the items, looked up on the portal, and the order of their creation.
- :mod:`~MaRDMO.export.payload.verify`: the finished payload against the portal and its rules.

The helpers they use:

- :mod:`~MaRDMO.export.payload.bodies`: texts and values cleaned for the portal,
  request bodies and URLs.
- :mod:`~MaRDMO.export.payload.claims`: the statements against those on the portal.
- :mod:`~MaRDMO.export.payload.validation`: values the portal would reject.
- :mod:`~MaRDMO.export.payload.errors`: :exc:`DocumentationProblem`, :exc:`PortalUnavailable`.

Key methods: :meth:`~GeneratePayload.add_data_properties`,
:meth:`~GeneratePayload.add_aliases`,
:meth:`~GeneratePayload.check_existing_relations`.
'''

from dataclasses import dataclass, field

from django.utils.translation import gettext as _

from ..items import item_key
from ...core.values import provided
from .creation import CreationMixin
from .errors import DocumentationProblem, PortalUnavailable
from .statements import StatementsMixin
from .verify import VerifyMixin

__all__ = ['DocumentationProblem', 'GeneratePayload', 'PayloadState', 'PortalUnavailable', 'tab_index']


def tab_index(data):
    '''``{id(answers of a page): (section, page)}`` of the answers dict *data* (``get_post_data``).

    The payload records with each statement on an existing item the tab whose
    answers it comes from (its ``origin``, #241): the curation of a tab owns
    the statements of its answers, whichever item the portal stores them on.
    '''
    tabs = {}
    for section, pages in data.items():
        if isinstance(pages, dict):
            for page, entry in pages.items():
                if isinstance(entry, dict):
                    tabs[id(entry)] = (section, page)
    return tabs


@dataclass
class PayloadState:
    '''Data Class to store the current state of the Payload.'''
    counter: int = 0
    dictionary: dict = field(default_factory=dict)
    subject: dict = field(default_factory=dict)
    subject_item: str | None = None
    # (section, page) of the tab whose answers the current subject comes from, or None (#241)
    tab: tuple | None = None


class GeneratePayload(StatementsMixin, CreationMixin, VerifyMixin):
    '''Class to build the Payload for an Export to a Wikibase
       with Items, Statements, Qualifiers, and Checks.'''

    def __init__(
        self,
        url: str,
        user_items: dict | None = None,
        wikibase: dict | None = None,
        dependency: dict | None = None,
        tabs: dict | None = None
    ):
        '''Initialise the payload builder.

        Args:
            url:         Base URL of the target Wikibase instance (e.g.
                         ``"https://portal.mardi4nfdi.de"``).
            user_items:  Mapping of temporary ``"Item<n>"`` keys to item
                         dicts ``{ID, Name, Description}``.  Produced by
                         :func:`~MaRDMO.export.items.unique_items`.
            wikibase:    Wikibase vocabulary dicts.  Expected keys are
                         ``items``, ``properties``, ``relations``, and
                         optionally ``data_properties``.
            dependency:  Dependency graph ``{item_key: set_of_dependencies}``
                         that controls item-creation order during export.
            tabs:        :func:`tab_index` of the answers: the origin of the
                         statements on existing items (#241).
        '''
        # Input Attributes
        self.url: str = url
        self.user_items: dict = user_items
        self.wikibase: dict =  wikibase
        self.dependency: dict= dependency
        self.tabs: dict = tabs or {}
        # Working Attributes
        self.state: PayloadState = PayloadState()
        # (name, description) → QID of an existing portal item, or None
        # Markers of the existing items on the portal (_find_on_portal)
        self.portal_markers: dict = {}
        self.markers_known = False
        # Item ID → the sections whose markers it got (markers.SECTION_MARKERS)
        self.marked: dict = {}
        # QID → claims of portal items fetched during this export
        self._claims: dict = {}

    def _find_key_by_values(self, id_value, name_value, description_value):
        '''Look up the ``"Item<n>"`` key matching the given ID, Name, and Description.

        Args:
            id_value:          ``ID`` field value to match.
            name_value:        ``Name`` field value to match.
            description_value: ``Description`` field value to match.

        Returns:
            Matching ``"Item<n>"`` key string, or ``None`` if not found.
        '''
        wanted = item_key(id_value, name_value, description_value)
        for key, values in self.user_items.items():
            if item_key(values['ID'], values['Name'], values['Description']) == wanted:
                return key
        return None

    def get_dictionary(self):
        '''Return the complete payload dictionary (items, relations, and aliases).

        The returned dict maps ``"Item<n>"``, ``"RELATION<n>"``, and
        ``"ALIAS<n>"`` keys to their respective payload entries.  This is the
        top-level structure posted to the Wikibase REST API by
        :class:`~MaRDMO.export.upload.Upload`.
        '''
        # Get Target Dictionary
        target_dictionary = self.state.dictionary
        return target_dictionary

    def subject_markers(self):
        """The portal markers of the current subject (#141, see :meth:`_find_on_portal`).

        Returns:
            ``None`` for a new item; for an existing one ``{'class': set,
            'community': set, 'profile': set}`` of QIDs, or ``False`` if its
            markers could not be looked up.
        """
        qid = self.state.dictionary.get(self.state.subject_item, {}).get('id')
        if not qid:
            return None
        markers = self.portal_markers.get(qid) if self.markers_known else None
        return markers if markers is not None else False

    def get_item_key(self, value, role='subject'):
        """Look up the ``"Item<n>"`` key for *value* and optionally set it as the current subject.

        Args:
            value: Item dict with ``ID``, ``Name``, and ``Description`` fields.
            role:  ``'subject'`` (default) stores the item as the active
                   subject for subsequent :meth:`add_answer` calls;
                   ``'object'`` just returns the key without updating state.

        Returns:
            The ``"Item<n>"`` key string for *value*.

        Raises:
            DocumentationProblem: If *value* is empty, or an item the export
                creates misses ``Name``/``Description`` (a MaRDI Portal item
                is found by its ID, it may lack them, #167).
        """
        if not value:
            raise DocumentationProblem(_("Missing Item in Statement!"))
        on_portal = str(value.get('ID') or '').startswith('mardi:')
        if str(value.get('ID') or '').startswith('wikidata:') and not provided(value.get('Name')):
            # A Wikidata item without an English or "mul" label is never posted without a name (#272)
            raise DocumentationProblem(_("The Wikidata item {qid} has no English name: add one on Wikidata "
                                         "and open the preview again").format(qid=value['ID'].split(':', 1)[1]))
        if not on_portal and not provided(value.get('Name')):
            # Name the item by what it has (#274)
            details = [text for text in (f"ISSN {value['issn']}" if value.get('issn') else '',
                                         f"ORCID iD {value['orcid']}" if value.get('orcid') else '',
                                         value.get('Description') or '') if text] or [str(value.get('ID') or '')]
            raise DocumentationProblem(_("A new item has no name ({details}): every new item needs a name and a "
                                         "description").format(details=', '.join(details)))
        if not on_portal and not value.get('Description'):
            raise DocumentationProblem(_('The new item "{name}" has no description: every new item needs a name '
                                         'and a description').format(name=value['Name']))

        item_key = self._find_key_by_values(
            value['ID'],
            value.get('Name') or '',
            value.get('Description') or '',
        )

        if role == 'subject':
            self.state.subject = value
            self.state.subject_item = item_key
            self.state.tab = self.tabs.get(id(value))

        return item_key

    def set_class(self, name: str) -> None:
        '''Tag the current subject item with an entity-class label.

        Used by ``_export_*`` worker methods so that :func:`~MaRDMO.export.items.compare_items`
        can include the class in its output for grouping on the success page.

        Args:
            name: Human-readable class label (e.g. ``'Mathematical Model'``).
        '''
        if self.state.subject_item:
            self.state.dictionary[self.state.subject_item]['class'] = name
