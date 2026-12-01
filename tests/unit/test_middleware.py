'''MaRDMO's scripts come into RDMO's interview of a MaRDMO project by a middleware; every other response stays as it is.

The rendering of LaTeX (#190) and the layout of filled dropdowns (#226).
'''
import html
import json
import re
from types import SimpleNamespace

import pytest
from django.http import HttpResponse, HttpResponseRedirect, JsonResponse, StreamingHttpResponse
from django.test import override_settings

from MaRDMO.components.dropdowns import BADGES
from MaRDMO.middleware import PATH, InterviewMathPreview, check_middleware

PAGE = b'<html><head></head><body><div id="interview"></div></body></html>'


@pytest.fixture(autouse=True)
def mardmo_project(monkeypatch):
    '''Project 1 has a catalog of MaRDMO; the lookup itself: tests/db/test_middleware_projects.py.'''
    monkeypatch.setattr('MaRDMO.middleware.mardmo_catalog', lambda pk: 'mardmo-model-catalog' if pk == 1 else None)


def respond(rf, response, url_name='project_interview', method='get', pk=1):
    request = getattr(rf, method)(f'/projects/{pk}/interview/')
    request.resolver_match = SimpleNamespace(url_name=url_name, kwargs={'pk': pk}) if url_name else None
    return InterviewMathPreview(lambda request: response)(request)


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


@pytest.mark.parametrize('response, url_name, method', [
    pytest.param(HttpResponse(PAGE), 'project', 'get', id='another page'),
    pytest.param(HttpResponse(PAGE), None, 'get', id='no view'),
    pytest.param(HttpResponse(PAGE), 'project_interview', 'post', id='a POST'),
    pytest.param(HttpResponse(PAGE, status=404), 'project_interview', 'get', id='an error'),
    pytest.param(HttpResponseRedirect('/projects/1/'), 'project_interview', 'get', id='a redirect'),
    pytest.param(JsonResponse({'html': '</body>'}), 'project_interview', 'get', id='JSON'),
    pytest.param(HttpResponse(b'<p>no end</p>'), 'project_interview', 'get', id='no end of body'),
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
