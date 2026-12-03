'''Settings of the end-to-end tests against a local MaRDI Wikibase (#242).

MaRDMO reads its vocabulary when it starts, so the local one needs settings of
its own.  ``MARDMO_E2E_OUT`` is the directory ``tools/local_wikibase/bootstrap.py``
wrote the local vocabulary, the token and the concept URI to.  Used with
``pytest --ds=tests.settings_e2e`` (see tests/e2e).
'''
import os
from pathlib import Path

from tests.settings import *  # noqa: F401,F403

OUT = Path(os.environ.get('MARDMO_E2E_OUT', '/nonexistent'))
WIKI = 'http://localhost:8080'
_concept = OUT / 'concept_uri'
ENTITY_URI = (_concept.read_text().strip()[:-len('/entity/')] if _concept.exists() else 'http://apache-wikibase')

MARDMO_PROVIDER = {
    'mardi': {
        'items': str(OUT / 'items_local.json'),
        'properties': str(OUT / 'properties_local.json'),
        'api': f'{WIKI}/w/api.php',
        'sparql': 'http://localhost:8989/bigdata/namespace/wdq/sparql',
        'uri': WIKI,
        'entity_uri': ENTITY_URI,
        'tex_check': f'{WIKI}/w/rest.php/math/v0/check/tex',
        'oauth2_client_id': 'mardmo-e2e',
        'oauth2_client_secret': 'mardmo-e2e',
    },
}
