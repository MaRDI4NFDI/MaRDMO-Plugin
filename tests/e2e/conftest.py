'''End-to-end tests against a local MaRDI Wikibase (#242).

Run only with ``MARDMO_E2E=1``, after the action ``.github/actions/local-wikibase``
(or the same steps locally) has started the Wikibase and written its vocabulary
and token to ``MARDMO_E2E_OUT``::

    MARDMO_E2E=1 MARDMO_E2E_OUT=<dir> pytest tests/e2e --ds=tests.settings_e2e --allow-hosts=127.0.0.1,::1

Only the local Wikibase is asked (``--allow-hosts``): nothing reaches the MaRDI Portal.
'''
import os
import time
from pathlib import Path

import pytest


def pytest_collection_modifyitems(config, items):
    if os.environ.get('MARDMO_E2E') == '1':
        return
    skip = pytest.mark.skip(reason='end-to-end tests need a local Wikibase (MARDMO_E2E=1)')
    for item in items:
        if 'tests/e2e/' in str(item.fspath).replace(os.sep, '/'):
            item.add_marker(skip)


@pytest.fixture(scope='session')
def out():
    return Path(os.environ['MARDMO_E2E_OUT'])


@pytest.fixture(scope='session')
def headers(out):
    '''The export's authorization headers, with the local OAuth 2 token.'''
    return {'Authorization': f"Bearer {(out / 'token').read_text().strip()}"}


def eventually(check, limit=90, pause=3):
    '''The first true result of *check* within *limit* seconds (the search and the query service follow edits).'''
    start = time.monotonic()
    while True:
        result = check()
        if result or time.monotonic() - start > limit:
            return result
        time.sleep(pause)
