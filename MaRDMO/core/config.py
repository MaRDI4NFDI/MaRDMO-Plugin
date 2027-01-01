'''MaRDMO's configuration: vocabularies, questions, URLs (#198).

Fast accessors for what :class:`~MaRDMO.apps.MaRDMOConfig` loads once when
Django starts: the Wikibase vocabulary (items, properties), the RDMO options
and the questions of the catalogs (the answers of a project:
:mod:`MaRDMO.project.answers`), and the URLs of the Wikibase providers.  The
ontology registries (MathModDB, MathAlgoDB) are in
:mod:`MaRDMO.core.properties`, the query files in :mod:`MaRDMO.sources.sparql`.
'''
import json
import os
from functools import cache

from django.apps import apps
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

from .constants import BASE_URI, MARDI_PORTAL, TEX_CHECK_URL, WIKIDATA

# The MaRDMO package: the data files' paths are relative to it
PACKAGE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def get_options():
    '''Return the RDMO options dict from the app config.

    Returns:
        Dict mapping RDMO option URIs to display strings.
    '''
    return apps.get_app_config("MaRDMO").options


def get_items():
    '''Return the Wikibase items dict from the app config.

    Returns:
        Dict mapping item label strings to Wikibase QID strings.
    '''
    return apps.get_app_config("MaRDMO").items


def get_properties():
    '''Return the Wikibase properties dict from the app config.

    Returns:
        Dict mapping property label strings to Wikibase property ID strings.
    '''
    return apps.get_app_config("MaRDMO").properties


def get_questions(question_set):
    '''Return the questions sub-dict for a given catalog question set.

    Args:
        question_set: Key identifying the question set (catalog section name).

    Returns:
        Dict mapping question names to their RDMO attribute URI fragments and
        related metadata.
    '''
    return apps.get_app_config("MaRDMO").questions[question_set]


def catalog_questions(questions, catalog, keep=('Publication',)):
    '''*questions* without the sections and questions *catalog* does not have (#168).

    The model basics catalog shares the questions of the model catalog
    (``questions.json``) but has fewer: no quantities, academic disciplines
    and formula notation.  Answers to these, e.g. written by an older
    MaRDMO, are then not read: they neither block nor reach the portal.
    The sections in *keep* stay complete (a publication's citation data is
    stored without questions).

    Args:
        questions: Questions dict (``get_questions``).
        catalog:   RDMO catalog of the project.
        keep:      Section names to keep as they are.
    '''
    attributes = {f'{element.attribute.uri}' for element in catalog.descendants
                  if getattr(element, 'attribute', None) is not None}
    result = {}
    for name, section in questions.items():
        if name in keep:
            result[name] = section
            continue
        if f'{BASE_URI}{section.get("uri", "")}' not in attributes:
            continue
        result[name] = {key: config for key, config in section.items()
                        if key == 'uri' or not isinstance(config, dict)
                        or f'{BASE_URI}{config.get("uri", "")}' in attributes}
    return result


def get_provider(source='mardi'):
    '''The settings of the Wikibase *source*: ``MARDMO_PROVIDER[source]``, for the MaRDI Portal with its defaults.

    An instance connected to the MaRDI Portal needs no ``MARDMO_PROVIDER``
    (:data:`~MaRDMO.core.constants.MARDI_PORTAL` has its addresses and ID
    files) but for the credentials of the export.  If one address is another
    Wikibase's, nothing is filled in: a forgotten address must not make
    MaRDMO ask the MaRDI Portal beside that Wikibase.

    Args:
        source: Provider key — ``"mardi"`` or another key in ``MARDMO_PROVIDER``.
    '''
    configured = (getattr(settings, 'MARDMO_PROVIDER', None) or {}).get(source) or {}
    addresses = {key: url for key, url in MARDI_PORTAL.items() if key not in ('items', 'properties')}
    if source != 'mardi' or any(configured.get(key, url) != url for key, url in addresses.items()):
        return configured
    return {**MARDI_PORTAL, **configured}


def _provider_setting(source, key):
    '''The setting *key* of the Wikibase *source* (:func:`get_provider`), which must be there.'''
    try:
        return get_provider(source)[key]
    except KeyError:
        raise ImproperlyConfigured(f"MARDMO_PROVIDER[{source!r}] has no {key!r}; a Wikibase other than the MaRDI Portal "
                                   'needs all of its addresses and ID files.') from None


def get_id_file(name):
    '''The content of the file with the portal's IDs, *name* ``"items"`` or ``"properties"``.'''
    return get_data(_provider_setting('mardi', name))


def documents_with_mardmo():
    '''Whether the settings offer MaRDMO's questionnaires: one of its exports, or the searches of its dropdowns.

    An instance may use only MaRDMO's search in a template of its own; the
    checks then do not ask for what only the questionnaires need.
    '''
    def paths(name):
        setting = getattr(settings, name, None)
        return [str(path) for path in setting.values()] if isinstance(setting, dict) else []
    return (any(path.startswith('MaRDMO.') for path in paths('PROJECT_EXPORTS'))
            or 'MaRDMO.providers.MaRDMOProvider' in paths('OPTIONSET_PROVIDERS'))


def get_url(source, url_type):
    '''Return a URL for a Wikibase provider.

    Wikidata URLs are taken from the internal :data:`~MaRDMO.core.constants.WIKIDATA`
    constant.  All other sources are read from :func:`get_provider`.
    The TeX check (``"tex_check"``) is optional there: without it, the
    production MaRDI Portal's (:data:`~MaRDMO.core.constants.TEX_CHECK_URL`).

    Args:
        source:   Provider key — ``"wikidata"`` or a key in ``MARDMO_PROVIDER``.
        url_type: URL type key — one of ``"api"``, ``"sparql"``, ``"uri"``, or
                  ``"tex_check"``.

    Returns:
        URL string for the requested source and type.
    '''
    if source == 'wikidata':
        return WIKIDATA[url_type]
    if url_type == 'tex_check':
        return get_provider(source).get('tex_check') or TEX_CHECK_URL
    return _provider_setting(source, url_type)


# The namespace of the pages the profile search finds, unless MARDMO_PROVIDER
# names another (see get_profile_namespace)
PROFILE_NAMESPACE = 0


def get_profile_namespace(source):
    '''The namespace whose pages the profile search of the Wikibase *source* searches.

    ``MARDMO_PROVIDER[source]['profile_namespace']``, optional.  On the
    MaRDI Portal (the default, ``0``) every item has a page of its own in
    the main namespace, where the profile facet is indexed.  A Wikibase
    whose items carry the facet themselves names the namespace of its items
    (usually ``120``).

    Args:
        source: Provider key — a key in ``MARDMO_PROVIDER``.
    '''
    return get_provider(source).get('profile_namespace', PROFILE_NAMESPACE)


def get_item_url(source):
    '''Return the base URL for browsing Wikibase items on a provider's wiki.

    Wikidata URI is taken from the internal :data:`~MaRDMO.core.constants.WIKIDATA`
    constant.  All other sources are read from :func:`get_provider`.

    Args:
        source: Provider key — ``"wikidata"`` or a key in ``MARDMO_PROVIDER``.

    Returns:
        URL string ending in ``"/wiki/Item:"`` for constructing full item links.
    '''
    if source == 'wikidata':
        return f"{WIKIDATA['uri']}/wiki/Item:"
    return f"{get_url(source, 'uri')}/wiki/Item:"


@cache
def get_data(file_name):
    '''Load and return JSON data from a file relative to the MaRDMO package root.

    Result is cached indefinitely after the first read.

    Args:
        file_name: Path relative to the package directory (e.g. ``"data/items.json"``).

    Returns:
        Parsed JSON value (typically a dict or list).
    '''
    path = os.path.join(PACKAGE_DIR, file_name)
    with open(path, encoding="utf-8") as json_file:
        data = json.load(json_file)
    return data
