'''MaRDMO's scripts come into RDMO's project page of a MaRDMO project by a middleware or a template tag (#349).

The rendering of LaTeX (#190) and the layout of filled dropdowns (#226);
every other response stays as it is.  In RDMO 3 the questionnaire is a
route of the project page (#406).  The tag in RDMO's real page:
tests/db/test_interview_page.py.
'''
import html
import json
import re
from types import SimpleNamespace

import pytest
from django.http import HttpResponse, HttpResponseRedirect, JsonResponse, StreamingHttpResponse
from django.template import Context, Template
from django.test import override_settings
from django.urls import NoReverseMatch
from django.utils import translation

from MaRDMO.components.dropdowns import BADGES
from MaRDMO.core.constants import BASE_URI
from MaRDMO.middleware import MARKER, PATH, TAG, MaRDMOInterview, check_middleware, interview_scripts, interview_uses_tag

PAGE = b'<html><head></head><body><div id="interview"></div></body></html>'


@pytest.fixture(autouse=True)
def mardmo_project(monkeypatch):
    '''Project 1 has a catalog of MaRDMO; the lookup itself: tests/db/test_middleware_projects.py.'''
    monkeypatch.setattr('MaRDMO.middleware.mardmo_catalog', lambda pk: 'mardmo-model-catalog' if pk == 1 else None)


def respond(rf, response, url_name='project', method='get', pk=1):
    request = getattr(rf, method)(f'/projects/{pk}/questionnaire/')
    request.resolver_match = SimpleNamespace(url_name=url_name, kwargs={'pk': pk}) if url_name else None
    return MaRDMOInterview(lambda request: response)(request)


def test_the_scripts_come_before_the_end_of_the_interview_page(rf):
    response = HttpResponse(PAGE)
    response['Content-Length'] = str(len(PAGE))
    page = respond(rf, response).content
    assert page.count(b'math-preview.js') == 1
    assert page.index(b'math-preview.js') < page.index(b'</body>')
    assert page.startswith(PAGE[:-len(b'</body></html>')]) and page.endswith(b'</body></html>')
    assert b'data-csrf="' in page and b'data-tex-check="/services/tex-check/"' in page
    assert response['Content-Length'] == str(len(page))


def test_the_layout_of_filled_dropdowns_gets_the_colours_of_the_badges(rf):
    page = respond(rf, HttpResponse(PAGE)).content.decode()
    assert page.count('selected-layout.js') == 1 and page.index('selected-layout.js') < page.index('</body>')
    badges = re.search(r'selected-layout\.js[^"]*" data-badges="([^"]*)"', page).group(1)
    assert {tag: list(colours) for tag, colours in BADGES.items()} == json.loads(html.unescape(badges))


def test_the_spinner_of_the_fill_in_gets_its_texts(rf):
    page = respond(rf, HttpResponse(PAGE)).content.decode()
    assert page.count('fill-indicator.js') == 1 and page.index('fill-indicator.js') < page.index('</body>')
    assert 'data-text-mardi="MaRDMO is filling in the documentation from the MaRDI Portal…"' in page
    assert 'data-text-wikidata="MaRDMO is filling in the documentation from Wikidata…"' in page


def review_script(page):
    '''The data-url and the texts of the review's script in *page*, or ``None`` without it.'''
    found = re.search(r'review\.js[^"]*" data-url="([^"]*)" data-texts="([^"]*)"', page)
    return (found.group(1), json.loads(html.unescape(found.group(2)))) if found else None


def test_the_review_of_imported_answers_gets_the_projects_url_and_its_texts(rf):
    url, texts = review_script(respond(rf, HttpResponse(PAGE)).content.decode())
    assert url == '/services/review/1/'
    assert texts['confirm'] == 'I checked this tab' and texts['source'] == 'Source'
    assert '{stated}' in texts['pending'] and '{inferred}' in texts['pending']


def test_without_a_project_or_mardmos_urls_there_is_no_review(monkeypatch):
    assert review_script(interview_scripts('mardmo-model-catalog')) is None
    monkeypatch.setattr('MaRDMO.middleware.reverse', lambda *args, **kwargs: (_ for _ in ()).throw(NoReverseMatch()))
    assert review_script(interview_scripts('mardmo-model-catalog', project=1)) is None


def test_the_review_speaks_the_language_of_the_request():
    with translation.override('de'):
        assert review_script(interview_scripts('mardmo-model-catalog', project=7))[1]['confirm'] == \
            'Ich habe diesen Tab geprüft'


@pytest.mark.parametrize('url_name', ['project', 'project_export', 'project_import', 'project_snapshot_export'])
def test_every_address_of_rdmos_project_page_gets_the_scripts(rf, url_name):
    # RDMO 3: one React app answers them all, the questionnaire is one of its routes (#406)
    assert respond(rf, HttpResponse(PAGE), url_name).content.count(b'math-preview.js') == 1


@pytest.mark.parametrize('response, url_name, method', [
    pytest.param(HttpResponse(PAGE), 'projects', 'get', id='another page'),
    pytest.param(HttpResponse(PAGE), None, 'get', id='no view'),
    pytest.param(HttpResponse(PAGE), 'project', 'post', id='a POST'),
    pytest.param(HttpResponse(PAGE, status=404), 'project', 'get', id='an error'),
    pytest.param(HttpResponseRedirect('/projects/1/'), 'project', 'get', id='a redirect'),
    pytest.param(JsonResponse({'html': '</body>'}), 'project', 'get', id='JSON'),
    pytest.param(HttpResponse(b'<p>no end</p>'), 'project', 'get', id='no end of body'),
])
def test_every_other_response_stays_as_it_is(rf, response, url_name, method):
    before = response.content
    assert respond(rf, response, url_name, method).content == before


def test_the_tab_script_is_active_only_in_catalogs_with_tab_names(rf, monkeypatch):
    def active(page):
        return re.search(r'tabs\.js[^"]*" data-active="(\w+)"', page).group(1)
    assert active(respond(rf, HttpResponse(PAGE)).content.decode()) == 'true'
    monkeypatch.setattr('MaRDMO.middleware.mardmo_catalog', lambda pk: 'mardmo-search-catalog')
    assert active(respond(rf, HttpResponse(PAGE)).content.decode()) == 'false'


def test_the_interview_of_a_project_without_a_catalog_of_mardmo_stays_as_it_is(rf):
    assert respond(rf, HttpResponse(PAGE), pk=2).content == PAGE


def test_a_compressed_or_streamed_page_stays_as_it_is(rf):
    compressed = HttpResponse(b'\x1f\x8b compressed </body>')
    compressed['Content-Encoding'] = 'gzip'
    assert respond(rf, compressed).content == b'\x1f\x8b compressed </body>'
    streamed = StreamingHttpResponse(iter([PAGE]))
    assert b''.join(respond(rf, streamed).streaming_content) == PAGE


def test_the_check_warns_without_the_middleware():
    with override_settings(MIDDLEWARE=['django.middleware.common.CommonMiddleware']):
        [warning] = check_middleware()
    assert warning.id == 'MaRDMO.W001' and PATH in warning.hint
    with override_settings(MIDDLEWARE=['django.middleware.common.CommonMiddleware', PATH]):
        assert check_middleware() == []


def test_the_scripts_carry_the_marker():
    assert interview_scripts('mardmo-model-catalog').count(MARKER) == 1


def test_a_page_that_has_the_scripts_already_stays_as_it_is(rf):
    page = PAGE.replace(b'</body>', interview_scripts('mardmo-model-catalog').encode() + b'</body>')
    assert respond(rf, HttpResponse(page)).content == page


def render_tag(project):
    return Template(f'{{% load mardmo_tags %}}{{% {TAG} project %}}').render(Context({'project': project}))


def test_the_tag_gives_the_scripts_for_a_project_of_a_mardmo_catalog():
    project = SimpleNamespace(catalog=SimpleNamespace(uri=f'{BASE_URI}questions/mardmo-model-catalog'))
    page = render_tag(project)
    assert page.count('math-preview.js') == 1 and page.count(MARKER) == 1
    assert re.search(r'tabs\.js[^"]*" data-active="true"', page)
    # A project without a primary key (not saved) has no review
    assert review_script(page) is None
    project.pk = 5
    assert review_script(render_tag(project))[0] == '/services/review/5/'


@pytest.mark.parametrize('project', [
    pytest.param(SimpleNamespace(catalog=SimpleNamespace(uri='https://example.org/questions/other')), id='another catalog'),
    pytest.param(SimpleNamespace(catalog=None), id='no catalog'),
    pytest.param(None, id='no project'),
])
def test_the_tag_gives_nothing_for_another_project(project):
    assert render_tag(project) == ''


def theme(settings, tmp_path, templates):
    """The settings of a theme whose templates (``{name: source}``) come before RDMO's."""
    for name, source in templates.items():
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text(source)
    return override_settings(TEMPLATES=[{**settings.TEMPLATES[0], 'DIRS': [tmp_path, *settings.TEMPLATES[0].get('DIRS', [])]}])


USES_TAG = f"{{% extends 'projects/project_detail.html' %}}{{% load mardmo_tags %}}" \
           f"{{% block js %}}{{{{ block.super }}}}{{% {TAG} project %}}{{% endblock %}}"


def test_rdmos_interview_does_not_use_the_tag():
    assert not interview_uses_tag()


def test_a_theme_whose_interview_uses_the_tag(settings, tmp_path):
    with theme(settings, tmp_path, {'projects/project_detail.html': USES_TAG}):
        assert interview_uses_tag()


def test_a_theme_whose_base_uses_the_tag(settings, tmp_path):
    # RDMO 3's project page extends core/base.html; the theme's base extends RDMO's
    base = "{% extends 'core/base.html' %}{% load mardmo_tags %}{% block js %}{{ block.super }}" \
           f"{{% {TAG} project %}}{{% endblock %}}"
    with theme(settings, tmp_path, {'core/base.html': base}):
        assert interview_uses_tag()


def test_a_theme_without_the_tag(settings, tmp_path):
    plain = "{% extends 'projects/project_detail.html' %}{% block js %}{{ block.super }}<script></script>{% endblock %}"
    with theme(settings, tmp_path, {'projects/project_detail.html': plain}):
        assert not interview_uses_tag()


def test_the_check_is_silent_when_the_theme_uses_the_tag(settings, tmp_path):
    with theme(settings, tmp_path, {'projects/project_detail.html': USES_TAG}), \
            override_settings(MIDDLEWARE=['django.middleware.common.CommonMiddleware']):
        assert check_middleware() == []


@pytest.mark.parametrize('debug, query', [(True, '?v={mardmo}'), (False, '?v={rdmo}&v={mardmo}')])
def test_static_urls_carry_mardmos_version_once_next_to_rdmos(settings, debug, query):
    '''RDMO 3's storage adds ?v=<rdmo version> when DEBUG is off: MaRDMO's version is joined with & (#410).'''
    from rdmo import __version__ as rdmo_version

    from MaRDMO import VERSION
    settings.DEBUG = debug
    url = Template("{% load mardmo_tags %}{% mardmo_static 'MaRDMO/js/review.js' %}").render(Context())
    url = html.unescape(url)                    # in the page: &amp;, as in every attribute
    assert url == '/static/MaRDMO/js/review.js' + query.format(rdmo=rdmo_version, mardmo=VERSION)
    # every script and stylesheet of MaRDMO's own on the project page carries MaRDMO's version
    scripts = html.unescape(interview_scripts('mardmo-model-catalog'))
    own = re.findall(r'(?:src|href)="(/static/MaRDMO/(?:js|css)/[^"]+)"', scripts)
    assert own and all(url.endswith(f'v={VERSION}') for url in own), own
