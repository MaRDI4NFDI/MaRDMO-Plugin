'''RDMO's interview page with MaRDMO: RDMO's own template, MaRDMO's scripts added by its middleware or a theme's tag.

MaRDMO replaces no template of RDMO, so another plugin may replace the
interview's template and MaRDMO's rendering of LaTeX still comes.  A theme
may add the scripts with the tag instead (#349); with the middleware as
well, they come once.
'''
import pytest
from django.template.loader import get_template
from django.test import override_settings
from django.urls import reverse
from rdmo.projects.models import Membership
from rdmo.questions.models import Catalog

from MaRDMO.middleware import MARKER, PATH

PLUGIN_PAGE = '<html><body><p>The interview of another plugin</p></body></html>'


THEME_PAGE = ("{% extends 'projects/project_interview.html' %}{% load mardmo_tags %}"
              "{% block extra_body %}{{ block.super }}{% mardmo_interview_scripts project %}{% endblock %}")


@pytest.fixture
def owner(client, django_user_model):
    user = django_user_model.objects.create_user('owner', password='owner')
    client.force_login(user)
    return user


@pytest.fixture
def interview(project, owner):
    documentation = project('mardmo-model-catalog')
    Membership.objects.create(project=documentation, user=owner, role='owner')
    return reverse('project_interview', args=[documentation.pk])


def themed(settings, tmp_path, source=THEME_PAGE):
    '''The settings of a theme with its own interview template *source*.'''
    folder = tmp_path / 'projects'
    folder.mkdir(exist_ok=True)
    (folder / 'project_interview.html').write_text(source)
    return override_settings(TEMPLATES=[{**settings.TEMPLATES[0],
                                         'DIRS': [tmp_path, *settings.TEMPLATES[0].get('DIRS', [])]}])


def test_the_interview_is_rdmos_with_mardmos_scripts(interview, client):
    assert '/rdmo/' in get_template('projects/project_interview.html').origin.name
    page = client.get(interview).content.decode()
    assert page.count('MaRDMO/js/math-preview.js') == 1


def test_another_plugins_interview_template_keeps_mardmos_scripts(interview, client, settings, tmp_path):
    with themed(settings, tmp_path, PLUGIN_PAGE):
        page = client.get(interview).content.decode()
    assert 'The interview of another plugin' in page and 'MaRDMO/js/math-preview.js' in page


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
        page = client.get(reverse('project_interview', args=[other.pk])).content.decode()
    assert 'MaRDMO/js/math-preview.js' not in page and MARKER not in page
