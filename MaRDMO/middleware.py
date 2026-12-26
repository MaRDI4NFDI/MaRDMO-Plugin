'''MaRDMO's scripts in RDMO's project page: by a middleware, or by a template tag of the operator's theme (#349).

The formula and symbol questions show the TeX typed rendered below their
field (MaRDMO/js/math-preview.js, #190); a filled dropdown of MaRDMO shows the
layout of its option, badge, label and description, as the open dropdown does
(MaRDMO/js/selected-layout.js, #226); while MaRDMO fills the documentation from
the MaRDI Portal or Wikidata, a spinner covers the interview
(MaRDMO/js/fill-indicator.js).

In RDMO 3 the project page is one React app (#406): ``ProjectDetailView``
answers every address below ``/projects/<id>/``, and the questionnaire, the
overview and the export are routes of the browser, reached without a new
request.  So the scripts come with every page of that view (:data:`PROJECT_PAGES`),
whichever the user opens first, and wait for the questionnaire: they watch the
page (MutationObserver) and do nothing elsewhere.  They come into the page in
one of two ways:

- **The middleware** (:class:`MaRDMOInterview`), the default: it adds them
  before the page's ``</body>``, as the Django Debug Toolbar adds its own.
  MaRDMO replaces no template of RDMO, so it does not depend on the order of
  ``INSTALLED_APPS``, and another plugin may replace the project page's
  template.  Every other response stays as it is.  The settings name it::

      MIDDLEWARE += ['MaRDMO.middleware.MaRDMOInterview']

- **The template tag** ``mardmo_interview_scripts`` (:mod:`MaRDMO.templatetags.mardmo_tags`),
  for an operator with an RDMO theme of their own: the theme's
  ``projects/project_detail.html`` puts it into RDMO's block ``js``::

      {% extends 'projects/project_detail.html' %}{% load mardmo_tags %}
      {% block js %}{{ block.super }}{% mardmo_interview_scripts project %}{% endblock %}

  No response is changed, and no query is made: the page has its
  project.  A page that already has the scripts (:data:`MARKER`) is left as
  it is by the middleware, so both may be used.

With neither, ``manage.py check`` warns (:func:`check_middleware`).

Only the page of a project of a MaRDMO catalog gets them
(:func:`catalog_name`): the page of every other project stays
exactly as RDMO sends it.
'''
import json

from django.conf import settings
from django.core.checks import Warning as CheckWarning
from django.template import TemplateDoesNotExist, TemplateSyntaxError, engines
from django.template.loader import render_to_string
from django.template.loader_tags import ExtendsNode

from . import VERSION
from .components.dropdowns import BADGES
from .core.catalogs import catalog_of
from .core.tabs import TAB_PREFIXES

PATH = 'MaRDMO.middleware.MaRDMOInterview'
# The addresses of RDMO's project page, the React app with the questionnaire (rdmo.projects.urls, ProjectDetailView)
PROJECT_PAGES = frozenset({'project', 'project_export', 'project_import', 'project_snapshot_export'})
PROJECT_TEMPLATE = 'projects/project_detail.html'
SCRIPTS = 'MaRDMO/partials/_interview_scripts.html'
# The attribute of the scripts' first tag (in SCRIPTS): a page with it has them already
MARKER = 'data-mardmo-interview'
# The template tag of a theme (MaRDMO.templatetags.mardmo_tags)
TAG = 'mardmo_interview_scripts'
_BODY_END = b'</body>'
_MARKER = MARKER.encode()


def interview_scripts(catalog, request=None):
    '''MaRDMO's scripts for the interview of a project of the MaRDMO catalog *catalog* (its name), as HTML.'''
    context = {'badges': json.dumps(BADGES), 'tab_names': catalog in TAB_PREFIXES, 'mardmo_version': VERSION}
    return render_to_string(SCRIPTS, context, request=request)


def catalog_name(uri):
    '''The name of the MaRDMO catalog with the URI *uri* (any, also the search), or ``None``.'''
    catalog = catalog_of(uri) if uri else None
    return catalog.name if catalog else None


class MaRDMOInterview:
    '''Add MaRDMO's scripts to RDMO's project page of MaRDMO projects (see the module).'''

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        catalog = mardmo_catalog(request.resolver_match.kwargs.get('pk')) if self.applies(request, response) else None
        if catalog:
            position = response.content.rfind(_BODY_END)
            scripts = interview_scripts(catalog, request).encode(response.charset)
            response.content = response.content[:position] + scripts + response.content[position:]
            if response.has_header('Content-Length'):
                response['Content-Length'] = str(len(response.content))
        return response

    @staticmethod
    def applies(request, response):
        '''Whether *response* is RDMO's project page as HTML, unchanged so far and without the scripts (the tag's).'''
        match = getattr(request, 'resolver_match', None)
        return (match is not None and match.url_name in PROJECT_PAGES and request.method == 'GET'
                and response.status_code == 200 and not response.streaming
                and not response.has_header('Content-Encoding')
                and response.get('Content-Type', '').startswith('text/html')
                and _BODY_END in response.content and _MARKER not in response.content)


def mardmo_catalog(pk):
    '''The name of the MaRDMO catalog of the project *pk* (any, also the search), or ``None``: only its page gets MaRDMO's scripts.'''
    from rdmo.projects.models import Project  # noqa: PLC0415 (the app registry is ready only when a request comes)
    if pk is None:
        return None
    return catalog_name(Project.objects.filter(pk=pk).values_list('catalog__uri', flat=True).first())


def interview_uses_tag(name=PROJECT_TEMPLATE):
    '''Whether the project page's template *name*, or a template it extends, uses the template tag (:data:`TAG`).

    The template of the operator's theme comes first; one that extends a
    template of the same name (RDMO's) is followed to it.
    '''
    engine = engines['django'].engine
    origins = []
    while name:
        try:
            template, origin = engine.find_template(name, skip=origins)
        except (TemplateDoesNotExist, TemplateSyntaxError):
            return False
        if TAG in getattr(template, 'source', ''):
            return True
        origins.append(origin)
        extends = next((node for node in template.nodelist if isinstance(node, ExtendsNode)), None)
        parent = getattr(extends.parent_name, 'var', None) if extends else None
        name = parent if isinstance(parent, str) else None
    return False


def check_middleware(app_configs=None, **kwargs):
    '''Warn when neither the middleware nor the template tag adds the scripts: the questionnaire would not render LaTeX.'''
    if PATH in getattr(settings, 'MIDDLEWARE', []) or interview_uses_tag():
        return []
    return [CheckWarning(
        'MaRDMO\'s scripts are not added to the questionnaire (neither its middleware is in MIDDLEWARE nor the '
        f'project page\'s template uses the tag {TAG}): the LaTeX of formulas and symbols is not rendered, a filled '
        'dropdown shows its text without layout, and no spinner shows while MaRDMO fills pages.',
        hint=f"Add MIDDLEWARE += ['{PATH}'] to the settings (config/settings/local.py), or put "
             f"{{% {TAG} project %}} into the block js of your theme's projects/project_detail.html.",
        id='MaRDMO.W001',
    )]
