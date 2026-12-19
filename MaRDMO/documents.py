'''RDMO plugins for documents of the exchange format (#360): "MaRDMO document (JSON)".

- :class:`DocumentExport` — the project as a document of the exchange format
  (:func:`MaRDMO.services.read`), as a download from the project's export
  menu.

The instance enables it in ``PROJECT_EXPORTS`` (README, Configuration).
'''
import json

from django.conf import settings
from django.http import HttpResponse
from django.shortcuts import render
from django.utils.http import content_disposition_header
from django.utils.translation import gettext_lazy as _

from rdmo.projects.exports import Export

from . import services
from .core.catalogs import catalog_of

# The label of the entries in the instance's settings (README): written here as
# well, so that MaRDMO's catalog translates it
LABEL = _('MaRDMO document (JSON)')


class DocumentExport(Export):
    '''"MaRDMO document (JSON)": the project as a document of the exchange format, as a download.

    Only a project of a catalog that documents items (model, model basics,
    algorithm, workflow) has a document; any other gets RDMO's error page.
    The file is named after the project, as RDMO names its own exports.
    '''

    def render(self):
        catalog = catalog_of(self.project) if self.project is not None else None
        if catalog is None or not catalog.documents:
            return render(self.request, 'core/error.html', {
                'title': _('Catalog Error'),
                'errors': [_('Only a project of a MaRDMO documentation catalog (model, model basics, algorithm or '
                             'workflow) can be exported as a MaRDMO document.')],
            }, status=200)
        document = services.read(self.project)
        response = HttpResponse(json.dumps(document, ensure_ascii=False, indent=2) + '\n',
                                content_type='application/json; charset=utf-8')
        if settings.EXPORT_CONTENT_DISPOSITION == 'attachment':
            response['Content-Disposition'] = content_disposition_header(True, f'{self.project.title}.json')
        return response

    def submit(self):
        '''The export has no form: a POST gets the document as well.'''
        return self.render()
