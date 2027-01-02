'''RDMO option set provider of MaRDMO: one class, its searches in :mod:`MaRDMO.core.searches`.

:class:`MaRDMOProvider` looks up its search by the provider key RDMO gives
it (see :mod:`MaRDMO.core.searches`).  Up to 0.6, every key had a class of its
own (``MaRDMO.model.providers.MathematicalModel`` and so on); settings that
still list those must be replaced by :data:`MaRDMO.optionsets.OPTIONSET_PROVIDERS`.

RDMO 3 takes a plugin's label from its class; one class serves every key
here, so each provider sets the label of its search when it is created.

:class:`ComponentProvider` is the search of the MaRDI Portal for templates
that are not MaRDMO's (beta), see :mod:`MaRDMO.components.embed`.
'''
from django.utils.translation import gettext_lazy as _
from rdmo.options.providers import Provider

from .core.config import get_items
from .core.ids import without_tag

from .core.searches import PROVIDERS
from .components import embed
from .components.dropdowns import (
    item_by_id, publication_options, query_sources, query_sources_with_user_additions, typed_item_id,
)


class MaRDMOProvider(Provider):
    '''Searches the MaRDI Portal (and Wikidata) as its row in :data:`~MaRDMO.core.searches.PROVIDERS` says.'''

    search = True

    def __init__(self, key, plugin_type, request=None):
        super().__init__(key, plugin_type, request)
        self.config = PROVIDERS[key]
        self.label = _(self.config.label)
        self.refresh = self.config.refresh

    def get_options(self, project, search=None, user=None, site=None):
        '''Return the options for *search* (``{"id": …, "text": …}`` dicts, sorted by relevance).

        Args:
            project: RDMO project instance (its items of the user's own are offered).
            search:  Search text; nothing is searched below the row's ``min_search`` characters.
                     ``mardi:Q…`` or ``wikidata:Q…`` offers that item, if it fits.
            user:    Requesting user (unused).
            site:    Current site (unused).
        '''
        return search_options(self.config, search, project)


class ComponentProvider(Provider):
    '''Searches the MaRDI Portal in a template of one's own, as its entry of ``MARDMO_COMPONENTS`` says (beta).

    Without a valid entry for its key it finds nothing (``manage.py check``
    says why); what it fills in: :mod:`MaRDMO.components.embed`.
    '''

    label = 'MaRDI Portal'
    search = True

    def __init__(self, key, plugin_type, request=None):
        super().__init__(key, plugin_type, request)
        self.component = embed.components().get(key)
        # RDMO reloads the answers of the page, which now has those filled in
        self.refresh = bool(self.component and self.component.fill)

    def get_options(self, project, search=None, user=None, site=None):
        '''Return the portal's items for *search*; none where the component is not switched on for *project*.'''
        if self.component is None or not self.component.serves(project):
            return []
        # An answer of mardi-portal-request, "Label [Algorithm]": its label is searched
        for name in self.component.search:
            search = (search or '').removesuffix(f' [{embed.type_name(name)}]')
        if self.component.is_publication:
            return publication_options(without_tag(search), for_template=True)
        return search_options(self.component.config, search)


def search_options(config, search, project=None, failed=None):
    '''The options of the search *config* (a row of :data:`~MaRDMO.core.searches.PROVIDERS`) for *search*.

    What :meth:`MaRDMOProvider.get_options` returns; also used by
    :func:`MaRDMO.services.search`, without a project.

    Args:
        config:  The :class:`~MaRDMO.core.searches.Search`.
        search:  Search text, as typed.
        project: RDMO project whose own items are offered too (``None``: none).
        failed:  A list the sources whose search failed are added to; the
                 options then have no notice (:func:`~MaRDMO.components.dropdowns.with_notice`).
    '''
    # Opening a filled dropdown searches its stored text: without its source tag (#226)
    search = without_tag(search)
    if not search or len(search) < config.min_search:
        return []
    if config.by_identifier:
        return publication_options(search, failed)

    items = get_items()
    # On the portal, the classes with a MaRDI profile are searched by it
    # (most software has no class), the others by class (#170)
    without_profile = config.classes_without_profile
    item_class = ([items[name] for name in without_profile] if isinstance(config.item_class, list)
                  else items[without_profile[0]]) if without_profile else None
    profiles = [items[name] for name in config.profiles] or None
    exclude = [items[name] for name in config.excluded_classes] or None
    sources = config.search_sources
    # The Wikidata hits must be at or below these classes, or not of these (#170)
    on_wikidata = 'wikidata' in (sources or ['wikidata'])
    roots = config.wikidata_roots if on_wikidata else None
    noise = config.wikidata_noise if on_wikidata else None
    # mardi:Q… or wikidata:Q…: that item, if it fits the dropdown (#170)
    typed = typed_item_id(search)
    if typed:
        source, qid = typed
        if source not in (sources or ['mardi', 'wikidata']):
            return []
        return item_by_id(source, qid, classes=[items[name] for name in config.classes], profiles=profiles,
                          exclude=exclude, roots=roots, noise=noise)
    if config.with_answers:
        return query_sources_with_user_additions(
            search = search,
            project = project,
            setup = define_setup(
                query_attributes = config.answers,
                creation = config.creation,
                sources = sources,
                item_class = item_class,
                answer_class = config.answer_class,
                roots = roots,
                noise = noise,
                profiles = profiles,
                exclude = exclude,
            ),
            failed = failed,
        )
    return query_sources(
        search = search,
        item_class = item_class,
        sources = sources,
        not_found = config.not_found,
        roots = roots,
        noise = noise,
        profiles = profiles,
        exclude = exclude,
        failed = failed,
    )


def define_setup(query_attributes, creation=False, query_id='', sources=None, item_class=None,
                 answer_class=None, roots=None, noise=None, profiles=None, exclude=None):
    """Build a query-setup dict used by provider ``get_options`` methods.

    Args:
        query_attributes: List of questionnaire attribute keys whose existing
                          values are surfaced as user-defined options.
        creation:         If ``True``, a "create new" option is prepended when
                          the search term is not found.
        query_id:         Identifier passed through to the query (optional).
        sources:          List of external sources to search (e.g.
                          ``['mardi', 'wikidata']``).  ``None`` defaults to
                          both sources inside the query helper.
        item_class:       Wikibase QID string or list of QID strings used to
                          restrict the MaRDI class-based search.
        answer_class:     MathModDB class key (``Quantity`` or ``QuantityKind``)
                          the user's own quantities must have (optional).
        roots:            Wikidata classes the Wikidata hits must be at or
                          below (``None``: not filtered, #170).
        noise:            Wikidata classes the Wikidata hits must not be
                          instances of, where no roots fit (``None``: none).
        profiles:         QIDs of MaRDI profiles whose items the portal
                          search finds too (``None``: none).
        exclude:          QIDs of classes whose items the portal search
                          leaves out (``None``: none).

    Returns:
        Dict consumed by :func:`~MaRDMO.components.dropdowns.query_sources_with_user_additions`.
    """
    return {
        'creation': creation,
        'query_attributes': query_attributes,
        'query_id': query_id,
        'sources': sources,
        'item_class': item_class,
        'answer_class': answer_class,
        'roots': roots,
        'noise': noise,
        'profiles': profiles,
        'exclude': exclude,
    }
