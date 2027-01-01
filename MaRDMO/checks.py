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
- ``MaRDMO.W004`` was the import of a MaRDMO document missing from
  ``PROJECT_IMPORTS_LIST``, which RDMO 3 no longer has (#403).
- ``MaRDMO.W005`` (:func:`check_provenance_attribute`): the attribute of the
  provenance is missing.  MaRDMO then does not keep where the answers of an
  imported document come from (#359, :mod:`MaRDMO.project.provenance`).
- ``MaRDMO.W006`` (:func:`check_symbols_attribute`): the attribute of the
  confirmed symbols is missing.  The preview then only reports the symbols
  without a quantity, and nobody can confirm them (#367,
  :mod:`MaRDMO.project.confirmed_symbols`).

Without a database (e.g. a check while an image is built) they say nothing;
those on an attribute also where the settings offer none of MaRDMO's
questionnaires (:func:`~MaRDMO.core.config.documents_with_mardmo`).
(``MaRDMO.W001``, the interview's scripts, is in :mod:`MaRDMO.middleware`.)
'''
from django.core.checks import Warning as CheckWarning
from django.db import DEFAULT_DB_ALIAS, DatabaseError, connections

from .core.config import documents_with_mardmo
from .project.baseline import ATTRIBUTE
from .project.confirmed_symbols import ATTRIBUTE as SYMBOLS_ATTRIBUTE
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
    if not documents_with_mardmo():
        return []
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


def check_symbols_attribute(app_configs=None, **kwargs):
    '''Warn when the attribute of the confirmed symbols is missing.'''
    return _missing(SYMBOLS_ATTRIBUTE, 'nobody can confirm that a symbol of a formula stands for no quantity, so the '
                    'preview only reports such symbols.', 'MaRDMO.W006')
