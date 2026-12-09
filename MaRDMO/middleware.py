'''MaRDMO's scripts in RDMO's interview, added to RDMO's page by a middleware.

The formula and symbol questions show the TeX typed rendered below their
field (MaRDMO/js/math-preview.js, #190); a filled dropdown of MaRDMO shows the
layout of its option, badge, label and description, as the open dropdown does
(MaRDMO/js/selected-layout.js, #226); while MaRDMO fills the documentation from
the MaRDI Portal or Wikidata, a spinner covers the interview
(MaRDMO/js/fill-indicator.js).  The scripts come into RDMO's
interview page here, before its ``</body>``, as the Django Debug Toolbar adds
its own: MaRDMO replaces no template of RDMO, so it does not depend on the
order of ``INSTALLED_APPS``, and another plugin may replace the interview's
template.  Every other response stays as it is.  The settings name it::

    MIDDLEWARE += ['MaRDMO.middleware.InterviewMathPreview']

Without that line ``manage.py check`` warns (:func:`check_middleware`).

Only the interview of a project of a MaRDMO catalog gets them
(:func:`mardmo_catalog`): the interview of every other project stays
exactly as RDMO sends it.
'''
import json

from django.conf import settings
from django.core.checks import Warning as CheckWarning
from django.template.loader import render_to_string

from . import VERSION
from .components.dropdowns import BADGES
from .core.catalogs import catalog_of
from .core.tabs import TAB_PREFIXES

PATH = 'MaRDMO.middleware.InterviewMathPreview'
# RDMO's interview page (rdmo.projects.urls)
INTERVIEW = 'project_interview'
SCRIPTS = 'MaRDMO/partials/_interview_scripts.html'
_BODY_END = b'</body>'


class InterviewMathPreview:
    '''Add MaRDMO's scripts to RDMO's interview page (see the module); the name is the settings'.'''

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        catalog = mardmo_catalog(request.resolver_match.kwargs.get('pk')) if self.applies(request, response) else None
        if catalog:
            position = response.content.rfind(_BODY_END)
            context = {'badges': json.dumps(BADGES), 'tab_names': catalog in TAB_PREFIXES, 'mardmo_version': VERSION}
            scripts = render_to_string(SCRIPTS, context, request=request).encode(response.charset)
            response.content = response.content[:position] + scripts + response.content[position:]
            if response.has_header('Content-Length'):
                response['Content-Length'] = str(len(response.content))
        return response

    @staticmethod
    def applies(request, response):
        '''Whether *response* is RDMO's interview page as HTML, unchanged so far.'''
        match = getattr(request, 'resolver_match', None)
        return (match is not None and match.url_name == INTERVIEW and request.method == 'GET'
                and response.status_code == 200 and not response.streaming
                and not response.has_header('Content-Encoding')
                and response.get('Content-Type', '').startswith('text/html')
                and _BODY_END in response.content)


def mardmo_catalog(pk):
    '''The name of the MaRDMO catalog of the project *pk* (any, also the search), or ``None``: only its interview gets MaRDMO's scripts.'''
    from rdmo.projects.models import Project  # noqa: PLC0415 (the app registry is ready only when a request comes)
    if pk is None:
        return None
    uri = Project.objects.filter(pk=pk).values_list('catalog__uri', flat=True).first()
    catalog = catalog_of(uri) if uri else None
    return catalog.name if catalog else None


def check_middleware(app_configs=None, **kwargs):
    '''Warn when the settings do not name the middleware: the interview would not render LaTeX.'''
    if PATH in getattr(settings, 'MIDDLEWARE', []):
        return []
    return [CheckWarning(
        'MaRDMO\'s middleware is not in MIDDLEWARE: in the interview the LaTeX of formulas and symbols is not '
        'rendered, a filled dropdown shows its text without layout, and no spinner shows while MaRDMO fills '
        'pages.',
        hint=f"Add MIDDLEWARE += ['{PATH}'] to the settings (config/settings/local.py).",
        id='MaRDMO.W001',
    )]
