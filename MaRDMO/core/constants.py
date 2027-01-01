'''Package-wide constants of MaRDMO.

Defines the RDMO base URI and the shared section-name map (:data:`SECTION_MAP_BASE`);
the names of the catalogs are their packages' (``model/catalog.py`` etc.).
Where a questionnaire value goes in the answers: :mod:`MaRDMO.project.rules`.
'''

from django.utils.translation import gettext_noop as N_

#RDMO BASE URI
BASE_URI = 'https://rdmo.mardi4nfdi.de/terms/'

# The MaRDI Portal: what MARDMO_PROVIDER['mardi'] leaves out (see core.config.get_provider)
MARDI_PORTAL = {
    'items':      'data/items.json',
    'properties': 'data/properties.json',
    'api':        'https://portal.mardi4nfdi.de/w/api.php',
    'sparql':     'https://query.portal.mardi4nfdi.de/sparql',
    'uri':        'https://portal.mardi4nfdi.de',
    'entity_uri': 'http://portal.mardi4nfdi.de',
}

# Wikidata endpoint URLs (internal — not user-configurable)
WIKIDATA = {
    'uri':    'https://www.wikidata.org',
    'entity': 'https://www.wikidata.org/entity/',
    'api':    'https://www.wikidata.org/w/api.php',
    # Wikidata's query service (WDQS v2, QLever; #228): the main graph, and the graph of
    # scholarly articles, which the main graph reaches by federation with this address
    # (exactly so).  When Wikidata moves v2 to query.wikidata.org, these change.
    'sparql':     'https://query-next.wikidata.org/sparql',
    'scholarly':  'https://query-scholarly-next.wikidata.org/sparql',
    # QLever's public instance (University of Freiburg): all of Wikidata in one graph,
    # updated live; it answers the class checks of the dropdowns fastest (#170)
    'qlever': 'https://qlever.dev/api/wikidata',
}

DOI_BASE_URL             = 'https://doi.org/'
SWMATH_BASE_URL          = 'https://www.swmath.org/software/'
MORWIKI_BASE_URL         = 'https://modelreduction.org/morwiki/'
QUDT_QUANTITYKIND_URL    = 'https://qudt.org/vocab/quantitykind/'
QUDT_CONSTANT_URL        = 'https://qudt.org/vocab/constant/'
ORCID_BASE_URL           = 'https://orcid.org/'
ZBMATH_AUTHOR_BASE_URL   = 'https://zbmath.org/authors/?q=ai:'
ISSN_BASE_URL            = 'https://portal.issn.org/resource/ISSN/'   # the ISSN portal (as Wikidata); www.issn.cc is gone

# The default TeX check: the production MaRDI Portal's (same texvc as the export).  The
# check does not depend on the target portal's data; another one can be configured
# (MARDMO_PROVIDER['mardi']['tex_check'], see core.config.get_url)
TEX_CHECK_URL            = 'https://portal.mardi4nfdi.de/w/rest.php/math/v0/check/tex'

#MaRDMO Section Mapt (Base)
SECTION_MAP_BASE = {
    'model':       N_('Mathematical Model'),
    'task':        N_('Computational Task'),
    'formulation': N_('Formula'),
    'quantity':    N_('Quantity [Kind]'),
    'field':       N_('Academic Discipline'),
    'algorithm':   N_('Algorithm'),
    'software':    N_('Software'),
    'benchmark':   N_('Benchmark'),
    'publication': N_('Publication'),
}

ALGORITHM_PROPS = {
    'A2P':       ['solves'],
    'A2S':       ['implemented_by'],
    'Algorithm': ['has_component', 'component_of', 'has_subclass', 'subclass_of', 'related_to'],
}

SOFTWARE_PROPS = {
    'S2PL': ['programmed_in'],
    'S2DP': ['depends_on_software'],
    'S2B':  ['tested_by'],
}

# Export mapping of reference answers: (option key, portal property, datatype).
# Looked up by option, not by position (see properties.find_reference).
SOFTWARE_REFERENCES = (
    ('DOI',             'DOI',                        'external-id'),
    ('SWMATH',          'swMath work ID',             'external-id'),
    ('SOURCECODE_URL',  'source code repository URL', 'URL'),
    ('DESCRIPTION_URL', 'described at URL',           'URL'),
)
BENCHMARK_REFERENCES = (
    ('DOI',             'DOI',                        'external-id'),
    ('MORWIKI',         'MORwiki ID',                 'external-id'),
    ('SOURCECODE_URL',  'source code repository URL', 'URL'),
    ('DESCRIPTION_URL', 'described at URL',           'URL'),
)

# Same order as the options in the questionnaire: the list position is
# used as collection_index when imported references are stored
software_reference_ids = [
    'DOI',
    'SWMATH',
    'DESCRIPTION_URL',
    'SOURCECODE_URL',
]
