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


# --- The round trip: the test database with the questionnaire, recordings for everything else

from tests.db.conftest import django_db_setup, project  # noqa: E402,F401  (the questionnaire, imported once)
from tests.db.test_documents import inline, owner  # noqa: E402,F401  (the download and import of a document)
from tests.support.recordings import record, replay  # noqa: E402

# The local Wikibase is always asked for real; Wikidata and the citation services are answered
# from recordings (the nightly live check sends those requests for real)
LOCAL = ('localhost', '127.0.0.1')


@pytest.fixture
def recorded(monkeypatch):
    '''Answers of everything but the local Wikibase from the recordings *names* (``RECORD=missing`` adds new ones).'''
    saves, missing = [], []

    def use(*names):
        if os.environ.get('RECORD') == '1':
            saves.append(record(monkeypatch, names, live=LOCAL))
        else:
            replay(monkeypatch, names, missing, live=LOCAL)
    yield use
    for save in saves:
        save()
    assert not missing, f'requests not recorded: {missing}'
