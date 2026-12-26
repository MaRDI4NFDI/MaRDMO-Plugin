'''RDMO's project page with MaRDMO: RDMO's own template, MaRDMO's scripts added by its middleware or a theme's tag.

In RDMO 3 the questionnaire is a route of the project page, one React app
(#406): every address below /projects/<id>/ is that page, and each brings the
scripts, whichever the user opens first.  MaRDMO replaces no template of
RDMO, so another plugin may replace the page's template and MaRDMO's
rendering of LaTeX still comes.  A theme may add the scripts with the tag
instead (#349); with the middleware as well, they come once.
'''
import pytest
from django.template.loader import get_template
from django.test import override_settings
from django.urls import reverse
from rdmo.projects.models import Membership
from rdmo.questions.models import Catalog

from MaRDMO.middleware import MARKER, PATH

PLUGIN_PAGE = '<html><body><p>The project page of another plugin</p></body></html>'


THEME_PAGE = ("{% extends 'projects/project_detail.html' %}{% load mardmo_tags %}"
              "{% block js %}{{ block.super }}{% mardmo_interview_scripts project %}{% endblock %}")


@pytest.fixture
def owner(client, django_user_model):
    user = django_user_model.objects.create_user('owner', password='owner')
    client.force_login(user)
    return user


@pytest.fixture
def interview(project, owner):
    documentation = project('mardmo-model-catalog')
    Membership.objects.create(project=documentation, user=owner, role='owner')
    return reverse('project', args=[documentation.pk])


def themed(settings, tmp_path, source=THEME_PAGE):
    '''The settings of a theme with its own project page template *source*.'''
    folder = tmp_path / 'projects'
    folder.mkdir(exist_ok=True)
    (folder / 'project_detail.html').write_text(source)
    return override_settings(TEMPLATES=[{**settings.TEMPLATES[0],
                                         'DIRS': [tmp_path, *settings.TEMPLATES[0].get('DIRS', [])]}])


def test_the_interview_is_rdmos_with_mardmos_scripts(interview, client):
    assert '/rdmo/' in get_template('projects/project_detail.html').origin.name
    page = client.get(interview).content.decode()
    assert page.count('MaRDMO/js/math-preview.js') == 1


@pytest.mark.parametrize('route', ['questionnaire/', 'questionnaire/5/', 'transfer/', 'transfer/exports/wikibase/',
                                   'transfer/imports/json/', 'snapshots/'])
def test_every_address_of_the_project_page_has_the_scripts(interview, client, route):
    # The user may open any route first; the app then changes routes without loading the page
    page = client.get(interview + route).content.decode()
    assert page.count('MaRDMO/js/math-preview.js') == 1 and page.count(MARKER) == 1


def test_another_plugins_interview_template_keeps_mardmos_scripts(interview, client, settings, tmp_path):
    with themed(settings, tmp_path, PLUGIN_PAGE):
        page = client.get(interview).content.decode()
    assert 'The project page of another plugin' in page and 'MaRDMO/js/math-preview.js' in page


def test_a_theme_adds_the_scripts_with_the_tag_without_the_middleware(interview, client, settings, tmp_path):
    without = [entry for entry in settings.MIDDLEWARE if entry != PATH]
    with themed(settings, tmp_path), override_settings(MIDDLEWARE=without):
        page = client.get(interview).content.decode()
    assert page.count('MaRDMO/js/math-preview.js') == 1 and page.count(MARKER) == 1
    assert page.index('MaRDMO/js/math-preview.js') < page.index('</body>')


def test_the_tag_and_the_middleware_together_add_the_scripts_once(interview, client, settings, tmp_path):
    assert PATH in settings.MIDDLEWARE
    with themed(settings, tmp_path):
        page = client.get(interview).content.decode()
    assert page.count('MaRDMO/js/math-preview.js') == 1 and page.count(MARKER) == 1


def test_the_tag_adds_nothing_to_the_interview_of_another_catalog(project, owner, client, settings, tmp_path):
    other = project('mardmo-model-catalog')
    other.catalog = Catalog.objects.create(uri_prefix='https://example.org', uri_path='another-catalog')
    other.save()
    Membership.objects.create(project=other, user=owner, role='owner')
    without = [entry for entry in settings.MIDDLEWARE if entry != PATH]
    with themed(settings, tmp_path), override_settings(MIDDLEWARE=without):
        page = client.get(reverse('project', args=[other.pk])).content.decode()
    assert 'MaRDMO/js/math-preview.js' not in page and MARKER not in page
