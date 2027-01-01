'''MaRDMO's exports in RDMO 3's export step (#404): what render() and submit() answer.

RDMO shows the HTML of an export in the project's "Export / Import" area and
posts every form in it to the export's submit(), with the name of the
button clicked (tests/support/html.py: ``preview_page``, ``export_page``).
The preview itself, its checks and its duplicates are tested in
test_preview_gate, test_portal_duplicates and test_synthetic_preview; the
portal's login in test_oauth2.
'''
import pytest
from django.test import Client
from rdmo.projects.models import Membership

from tests.db.conftest import portal, white, without_description  # noqa: F401
from tests.db.test_oauth2 import CALLBACK, authorized, state_of, threads, token  # noqa: F401
from tests.support.html import answered, attribute, element, elements, export_page, preview_page, text

SEARCH_URL = '/api/v1/projects/projects/{}/exports/wikibase-search/'


def buttons(html):
    '''The names of the buttons of *html* that post (input and button elements).'''
    return {attribute(node, 'name') for node in elements(html, tag='input', type='submit')
            } | {attribute(node, 'name') for node in elements(html, tag='button', type='submit')}


def test_the_exports_show_their_html_with_its_scripts(white, client):  # noqa: F811
    '''RDMO runs the script tags of the preview (MathJax) only when the export asks for it.'''
    exports = client.get(f'/api/v1/projects/projects/{white.pk}/exports/').json()
    assert exports['wikibase']['execute_script_tags'] is True
    html = preview_page(client, white)
    # A piece of RDMO's page, not a page of its own
    assert '<html' not in html and '<body' not in html
    assert 'MathJax-script' in html and element(html, id='title')
    assert buttons(element(html, tag='form', cls='mardmo-export-form')) == {'export', 'cancel'}


def test_cancel_goes_back_to_the_project(white, client):  # noqa: F811
    assert export_page(client, white, cancel='cancel').json() == {'cancel': True}


def test_another_button_shows_the_preview_again(white, client):  # noqa: F811
    '''E.g. "Check again" (the portal did not answer) or "Back to the preview" of an error.'''
    html = answered(export_page(client, white, check='check'))
    assert element(html, id='title') and element(html, tag='form', cls='mardmo-export-form')


def test_what_the_export_finds_has_a_way_back_to_the_preview(white, client):  # noqa: F811
    without_description(white, 'formulation', 1)
    html = answered(export_page(client, white))
    assert 'Incomplete or Inconsistent Documentation' in text(html)
    assert buttons(html) == {'check', 'cancel'}


def test_without_credentials_nothing_is_exported(white, client, settings):  # noqa: F811
    settings.MARDMO_PROVIDER = {**settings.MARDMO_PROVIDER,
                                'mardi': {**settings.MARDMO_PROVIDER['mardi'], 'oauth2_client_secret': ''}}
    html = answered(export_page(client, white))
    assert 'Credentials for MaRDI Portal are missing!' in text(html)
    assert not any(key.endswith('.export') for key in client.session.keys())


def test_without_credentials_the_preview_says_so_and_has_no_export_button(white, client, settings):  # noqa: F811
    '''An instance for documenting only: everything but the export works, and the user knows before the click.'''
    assert not elements(preview_page(client, white), id='not-connected')
    del settings.MARDMO_PROVIDER
    html = preview_page(client, white)
    assert 'This RDMO instance cannot export to the MaRDI Portal' in text(element(html, id='not-connected'))
    assert buttons(element(html, tag='form', cls='mardmo-export-form')) == {'cancel'}
    # The checks are shown all the same, without the hover text of a button that is not there
    without_description(white, 'formulation', 1)
    html = preview_page(client, white)
    assert element(html, id='export-problems') and not elements(html, id='export-blocked')
    assert buttons(element(html, tag='form', cls='mardmo-export-form')) == {'cancel'}


def test_another_catalog_has_no_preview(project, client, django_user_model):
    search = project('mardmo-search-catalog')
    user = django_user_model.objects.create_user('owner', password='owner')
    Membership.objects.create(project=search, user=user, role='owner')
    client.force_login(user)
    assert 'The catalog is not supported by the MaRDMO Plugin.' in text(preview_page(client, search))


def test_the_upload_needs_the_permission_to_export_after_the_login(white, client, token, threads):  # noqa: F811
    '''Between the export button and the portal's callback the user lost the project.'''
    authorized(client, white)
    state = state_of(client)
    white.memberships.all().delete()
    response = client.get(CALLBACK, {'state': state, 'code': 'the-code'})
    assert 'You may not export this project.' in text(response.content.decode()) and threads == []
    assert not any(key.endswith(('.export', '.oauth_access_token')) for key in client.session.keys())


# --- The query of the MaRDI Portal (search catalog) ------------------------------------------------

@pytest.fixture
def search(project, django_user_model, monkeypatch):
    '''A project of the search catalog with an owner logged in; the portal finds one model.'''
    monkeypatch.setattr('MaRDMO.main.search', lambda answers, options: {
        'query': 'SELECT ?model WHERE {}', 'kind': 'Mathematical Model', 'more': False, 'search_failed': False,
        'links': [{'label': 'SIR model', 'description': 'epidemic model', 'url': 'https://example.org/Item:Q1'}]})
    documentation = project('mardmo-search-catalog')
    user = django_user_model.objects.create_user('owner', password='owner')
    Membership.objects.create(project=documentation, user=user, role='owner')
    client = Client()
    client.force_login(user)
    return documentation, client


def test_the_query_shows_its_sparql_and_runs_it(search):
    documentation, client = search
    url = SEARCH_URL.format(documentation.pk)
    html = client.get(url).json()['html']
    assert 'SELECT ?model' in text(html) and buttons(html) == {'export', 'cancel'}
    results = client.post(url, {'export': 'export'}).json()['html']
    assert '1 result in the MaRDI Portal' in text(results) and 'SIR model' in text(results)
    # Back to the query, or closed
    assert 'SELECT ?model' in text(client.post(url, {'query': 'query'}).json()['html'])
    assert client.post(url, {'cancel': 'cancel'}).json() == {'cancel': True}


def test_the_query_is_only_for_the_search_catalog(white, client):  # noqa: F811
    html = client.get(SEARCH_URL.format(white.pk)).json()['html']
    assert 'The catalog is not supported by the MaRDMO Query Plugin.' in text(html)
