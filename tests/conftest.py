'''Shared fixtures.

The questionnaire tests read the catalog XML files of MaRDMO-Questionnaire
from the folder in the environment variable QUESTIONNAIRE (CI checks out
the branch of the same name, else the one of the integration branch, else
main; see tests.yml).  Without it they are skipped locally, but fail in CI,
so that they cannot be skipped there unnoticed.
'''
import os
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

import pytest

DC_URI = '{http://purl.org/dc/elements/1.1/}uri'


@dataclass
class Questionnaire:
    '''The URIs of the elements in the catalog XML files, by element type.'''
    path: Path
    uris: dict = field(default_factory=dict)

    def __getitem__(self, tag):
        return self.uris.get(tag, set())


@pytest.fixture(scope='session')
def questionnaire():
    folder = os.environ.get('QUESTIONNAIRE')
    if not folder:
        if os.environ.get('CI'):
            pytest.fail('QUESTIONNAIRE is not set: the questionnaire checks would not run')
        pytest.skip('QUESTIONNAIRE is not set (path to MaRDMO-Questionnaire/catalog)')
    path = Path(folder)
    files = sorted(path.glob('*.xml'))
    assert files, f'no catalog XML files in {path}'
    result = Questionnaire(path)
    for file in files:
        for element in ET.parse(file).getroot():
            result.uris.setdefault(element.tag, set()).add(element.get(DC_URI))
    return result


@pytest.fixture(autouse=True)
def empty_cache():
    '''Every test starts with an empty cache, so a test does not depend on the tests before.

    MaRDMO caches answers of the portal (e.g. the TeX checker's verdicts); a
    test that found them cached would not send, and not record, its requests.
    '''
    from django.core.cache import cache
    cache.clear()


@pytest.fixture(autouse=True)
def english():
    '''Every test starts in English, the language of the expected texts.

    A request in another language (``HTTP_ACCEPT_LANGUAGE``) leaves that
    language active in the test's thread: Django's test client does not
    reset it, so a later test would read German messages.
    '''
    from django.utils import translation
    translation.activate('en')
    yield
    translation.activate('en')


# Tests that fail on RDMO 3 until the port is done (#398): expected to fail,
# strictly, so that a test which passes again must leave tests/rdmo3_pending.txt
def _pending():
    lines = (Path(__file__).parent / 'rdmo3_pending.txt').read_text(encoding='utf-8').splitlines()
    return dict(line.rsplit('\t', 1) for line in lines if line and not line.startswith('#'))


def pytest_collection_modifyitems(config, items):
    pending = _pending()
    for item in items:
        if item.nodeid in pending:
            item.add_marker(pytest.mark.xfail(reason=f'RDMO 3: waits for {pending[item.nodeid]}', strict=True))
