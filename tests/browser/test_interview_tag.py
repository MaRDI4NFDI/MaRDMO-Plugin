'''MaRDMO's interview scripts from a theme's template tag instead of the middleware, in a real browser (#349).

A theme's project page (``projects/project_detail.html``, RDMO 3's React app
with the questionnaire, #406) adds the scripts with
``{% mardmo_interview_scripts project %}`` in RDMO's block ``js``.  Without the middleware the formula preview
works as with it; with both, the scripts come once.  The settings are set
before the live server starts, which builds its middleware from them.
'''
import pytest
from playwright.sync_api import expect

from MaRDMO.middleware import MARKER, PATH
from tests.browser.test_math_preview import formula_field, formula_page  # noqa: F401 (fixture)

THEME_PAGE = ("{% extends 'projects/project_detail.html' %}{% load mardmo_tags %}"
              "{% block js %}{{ block.super }}{% mardmo_interview_scripts project %}{% endblock %}")


def use_theme(settings, tmp_path):
    folder = tmp_path / 'projects'
    folder.mkdir(exist_ok=True)
    (folder / 'project_detail.html').write_text(THEME_PAGE)
    settings.TEMPLATES = [{**settings.TEMPLATES[0], 'DIRS': [tmp_path, *settings.TEMPLATES[0].get('DIRS', [])]}]


@pytest.fixture
def theme_only(settings, tmp_path):
    '''A theme with the tag, and no middleware.'''
    use_theme(settings, tmp_path)
    settings.MIDDLEWARE = [entry for entry in settings.MIDDLEWARE if entry != PATH]


@pytest.fixture
def theme_and_middleware(settings, tmp_path):
    '''A theme with the tag, and the middleware as well.'''
    use_theme(settings, tmp_path)
    assert PATH in settings.MIDDLEWARE


def open_formula_page(formula_page, interview_as):  # noqa: F811 (the fixture's value)
    user, url = formula_page
    page = interview_as(user)
    page.goto(url)
    return page


def test_the_tag_without_the_middleware_renders_formulas(theme_only, formula_page, interview_as):  # noqa: F811
    page = open_formula_page(formula_page, interview_as)
    _, field, preview = formula_field(page)
    field.fill(r'F = m \cdot a')
    expect(preview.locator('mjx-container')).to_have_count(1, timeout=30000)
    expect(page.locator(f'link[{MARKER}]')).to_have_count(1)
    expect(page.locator('script[src*="MaRDMO/js/math-preview.js"]')).to_have_count(1)


def test_the_tag_and_the_middleware_add_the_scripts_once(theme_and_middleware, formula_page, interview_as):  # noqa: F811
    page = open_formula_page(formula_page, interview_as)
    _, field, preview = formula_field(page)
    field.fill(r'E = m c^2')
    expect(preview.locator('mjx-container')).to_have_count(1, timeout=30000)
    expect(page.locator(f'link[{MARKER}]')).to_have_count(1)
    expect(page.locator('script[src*="MaRDMO/js/math-preview.js"]')).to_have_count(1)
    expect(page.locator('script[src*="MaRDMO/js/selected-layout.js"]')).to_have_count(1)
