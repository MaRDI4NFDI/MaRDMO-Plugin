'''System checks of MaRDMO's deployment (``python manage.py check``).

- ``MaRDMO.W002`` (:func:`check_old_tables`): the tables of MaRDMO 0.8.0
  (``mardmo_portal_item``, ``mardmo_baseline_answer``) are still in the
  database.  MaRDMO keeps the baseline as answers of the project since 0.8.1
  (#350); the tables refer to RDMO's projects, so a project with rows in them
  cannot be deleted by an RDMO without MaRDMO.
- ``MaRDMO.W003`` (:func:`check_baseline_attribute`): the attribute of the
  baseline is missing (the questionnaire of this MaRDMO version is not
  imported).  MaRDMO then does not record what it loads from the MaRDI
  Portal (#241, :mod:`MaRDMO.project.baseline`).
- ``MaRDMO.W004`` (:func:`check_document_import`): the import of a MaRDMO
  document is in ``PROJECT_IMPORTS`` but not in ``PROJECT_IMPORTS_LIST``.
  RDMO then offers it nowhere, and its own upload refuses such a document
  (#360, :mod:`MaRDMO.documents`).
- ``MaRDMO.W005`` (:func:`check_provenance_attribute`): the attribute of the
  provenance is missing.  MaRDMO then does not keep where the answers of an
  imported document come from (#359, :mod:`MaRDMO.project.provenance`).

Without a database (e.g. a check while an image is built) they say nothing.
(``MaRDMO.W001``, the interview's scripts, is in :mod:`MaRDMO.middleware`.)
'''
from django.conf import settings
from django.core.checks import Warning as CheckWarning
from django.db import DEFAULT_DB_ALIAS, DatabaseError, connections

from .project.baseline import ATTRIBUTE
from .project.provenance import ATTRIBUTE as PROVENANCE_ATTRIBUTE

# The tables of MaRDMO 0.8.0 (its migration 0001_baseline)
OLD_TABLES = ('mardmo_baseline_answer', 'mardmo_portal_item')


def check_old_tables(app_configs=None, **kwargs):
    '''Warn while the tables of MaRDMO 0.8.0 are in the database.'''
    try:
        found = sorted(set(OLD_TABLES) & set(connections[DEFAULT_DB_ALIAS].introspection.table_names()))
    except DatabaseError:
        return []
    if not found:
        return []
    return [CheckWarning(
        f'The tables of MaRDMO 0.8.0 are still in the database ({", ".join(found)}): MaRDMO no longer uses '
        'them, and a project with rows in them cannot be deleted by an RDMO without MaRDMO.',
        hint=f'Remove them: DROP TABLE {", ".join(found)}; and DELETE FROM django_migrations WHERE '
             "app = 'MaRDMO'; (or, before updating, run \"python manage.py migrate MaRDMO zero\" with MaRDMO 0.8.0).",
        id='MaRDMO.W002',
    )]


def _missing(uri, message, check_id):
    '''A warning *message* when the attribute *uri* is missing: the questionnaire of this version is not imported.'''
    from rdmo.domain.models import Attribute  # noqa: PLC0415 (the app registry is ready only when checks run)
    try:
        present = Attribute.objects.filter(uri=uri).exists()
    except DatabaseError:
        return []
    if present:
        return []
    return [CheckWarning(
        f'The attribute {uri} is missing: {message}',
        hint='Import the questionnaire of this MaRDMO version (its attributes.xml or the whole catalog).',
        id=check_id,
    )]


def check_baseline_attribute(app_configs=None, **kwargs):
    '''Warn when the attribute of the baseline is missing.'''
    return _missing(ATTRIBUTE, 'MaRDMO does not record what it loads from the MaRDI Portal, so the export cannot '
                    'tell the rows the user added to a portal item from those MaRDMO loaded.', 'MaRDMO.W003')


def check_provenance_attribute(app_configs=None, **kwargs):
    '''Warn when the attribute of the provenance is missing.'''
    return _missing(PROVENANCE_ATTRIBUTE, 'MaRDMO does not keep where the answers of an imported document come '
                    'from, so reading the project back gives them without their provenance.', 'MaRDMO.W005')


IMPORT_CLASS = 'MaRDMO.documents.DocumentImport'  # as in MaRDMO.documents, which the checks do not import


def check_document_import(app_configs=None, **kwargs):
    '''Warn when the import of a MaRDMO document is registered but RDMO does not list it.'''
    keys = [key for key, _label, path in getattr(settings, 'PROJECT_IMPORTS', []) if path == IMPORT_CLASS]
    unlisted = [key for key in keys if key not in getattr(settings, 'PROJECT_IMPORTS_LIST', [])]
    if not unlisted:
        return []
    return [CheckWarning(
        f'The import of a MaRDMO document ({IMPORT_CLASS}) is in PROJECT_IMPORTS but not in PROJECT_IMPORTS_LIST: '
        'RDMO offers it nowhere, and its upload of a file refuses MaRDMO documents.',
        hint=f'Add PROJECT_IMPORTS_LIST += {unlisted!r} to the settings (README).',
        id='MaRDMO.W004',
    )]
