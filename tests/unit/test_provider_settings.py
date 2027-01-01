'''MARDMO_PROVIDER: the MaRDI Portal needs none, another Wikibase all of its addresses; who needs the checks.'''
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from django.core.exceptions import ImproperlyConfigured

from MaRDMO.checks import check_baseline_attribute, check_provenance_attribute, check_symbols_attribute
from MaRDMO.core.config import documents_with_mardmo, get_id_file, get_item_url, get_profile_namespace, get_url
from MaRDMO.core.constants import MARDI_PORTAL
from MaRDMO.export.oauth2 import credentials
from MaRDMO.middleware import check_middleware

ROOT = Path(__file__).parents[2]
OTHER = {'api': 'https://wikibase.example.org/w/api.php', 'sparql': 'https://query.example.org/sparql',
         'uri': 'https://wikibase.example.org', 'entity_uri': 'http://wikibase.example.org',
         'items': 'data/items.json', 'properties': 'data/properties.json'}


@pytest.mark.parametrize('provider', [None, {}, {'mardi': {}}, {'mardi': {'oauth2_client_id': 'a'}}, {'mardi': MARDI_PORTAL}])
def test_the_mardi_portal_needs_no_addresses(settings, provider):
    settings.MARDMO_PROVIDER = provider
    assert get_url('mardi', 'api') == 'https://portal.mardi4nfdi.de/w/api.php'
    assert get_item_url('mardi') == 'https://portal.mardi4nfdi.de/wiki/Item:'
    assert get_url('mardi', 'tex_check').startswith('https://portal.mardi4nfdi.de/')
    assert get_profile_namespace('mardi') == 0
    assert get_id_file('items')['algorithm'] and get_id_file('properties')['instance of']
    assert not all(credentials())


def test_the_credentials_alone_are_enough(settings):
    settings.MARDMO_PROVIDER = {'mardi': {'oauth2_client_id': 'id', 'oauth2_client_secret': 'secret'}}
    assert credentials() == ('id', 'secret') and get_url('mardi', 'uri') == MARDI_PORTAL['uri']


def test_the_id_files_alone_are_replaced(settings):
    settings.MARDMO_PROVIDER = {'mardi': {'items': 'data/properties.json'}}
    assert 'instance of' in get_id_file('items') and get_url('mardi', 'api') == MARDI_PORTAL['api']


def test_another_wikibase_is_never_mixed_with_the_mardi_portal(settings):
    settings.MARDMO_PROVIDER = {'mardi': OTHER}
    assert all(get_url('mardi', key) == OTHER[key] for key in ('api', 'sparql', 'uri', 'entity_uri'))
    for key in ('api', 'sparql', 'uri', 'entity_uri'):
        settings.MARDMO_PROVIDER = {'mardi': {name: value for name, value in OTHER.items() if name != key}}
        with pytest.raises(ImproperlyConfigured, match=key):
            get_url('mardi', key)
    settings.MARDMO_PROVIDER = {'mardi': {name: value for name, value in OTHER.items() if name != 'items'}}
    with pytest.raises(ImproperlyConfigured, match='items'):
        get_id_file('items')


def test_django_starts_without_any_setting_of_mardmo(tmp_path):
    '''An instance with MaRDMO installed and nothing else set (a process of its own: the apps load once).'''
    (tmp_path / 'only_the_app.py').write_text(
        'from tests.settings import *\n'
        'from rdmo.core import settings as rdmo\n'
        'del MARDMO_PROVIDER\n'
        'MIDDLEWARE, OPTIONSET_PROVIDERS = rdmo.MIDDLEWARE, {}\n'
        'PROJECT_EXPORTS, PROJECT_IMPORTS = rdmo.PROJECT_EXPORTS, rdmo.PROJECT_IMPORTS\n'
        'ROOT_URLCONF = "config_urls"\n')
    (tmp_path / 'config_urls.py').write_text('from tests.urls import *\n')
    code = ('import django, json; django.setup(); from django.core import checks; from MaRDMO.core.config import get_items; '
            'print(json.dumps([len(get_items()), [w.id for w in checks.run_checks() if str(w.id).startswith("MaRDMO")]]))')
    result = subprocess.run([sys.executable, '-c', code], cwd=ROOT, capture_output=True, text=True, check=False, timeout=120,
                            env={**os.environ, 'DJANGO_SETTINGS_MODULE': 'only_the_app',
                                 'PYTHONPATH': f'{tmp_path}{os.pathsep}{ROOT}'})
    assert result.returncode == 0, result.stderr[-2000:]
    items, warnings = json.loads(result.stdout.splitlines()[-1])
    assert items and warnings == []


def test_the_checks_ask_for_the_questionnaires_only_where_they_are_offered(settings, db):
    from rdmo.domain.models import Attribute
    Attribute.objects.all().delete()
    settings.MIDDLEWARE = ['django.middleware.common.CommonMiddleware']
    every = (check_middleware, check_baseline_attribute, check_provenance_attribute, check_symbols_attribute)
    assert documents_with_mardmo() and all(check() for check in every)
    # The export alone, and the searches alone, are enough
    exports, searches = settings.PROJECT_EXPORTS, settings.OPTIONSET_PROVIDERS
    settings.PROJECT_EXPORTS = {}
    assert documents_with_mardmo()
    settings.PROJECT_EXPORTS, settings.OPTIONSET_PROVIDERS = exports, {}
    assert documents_with_mardmo()
    settings.PROJECT_EXPORTS = {'xml': 'rdmo.projects.exports.XMLExport'}
    settings.OPTIONSET_PROVIDERS = {'orcid': 'rdmo_orcid.providers.OrcidProvider'}
    assert not documents_with_mardmo() and not any(check() for check in every)
    assert searches
