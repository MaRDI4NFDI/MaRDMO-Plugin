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
- ``MaRDMO.W007`` (:func:`check_components`): MaRDMO's search in a template
  of one's own (``MARDMO_COMPONENTS``, :mod:`MaRDMO.components.embed`) has a
  mistake in its setting, or the template has nowhere to fill something in.

- ``MaRDMO.W008`` (:func:`check_moved_answers`): projects still have answers
  of a question that was replaced (#440, :mod:`MaRDMO.project.moved`); nobody
  sees them until ``manage.py mardmo_lock`` moved them.

Without a database (e.g. a check while an image is built) they say nothing;
those on an attribute also where the settings offer none of MaRDMO's
questionnaires (:func:`~MaRDMO.core.config.documents_with_mardmo`).
(``MaRDMO.W001``, the interview's scripts, is in :mod:`MaRDMO.middleware`.)
'''
from django.conf import settings
from django.core.checks import Warning as CheckWarning
from django.db import DEFAULT_DB_ALIAS, DatabaseError, connections

from .components import embed
from .core.config import documents_with_mardmo
from .project.baseline import ATTRIBUTE
from .project.confirmed_symbols import ATTRIBUTE as SYMBOLS_ATTRIBUTE
from .project.moved import waiting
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


def check_moved_answers(app_configs=None, **kwargs):
    '''Warn while projects have answers of a question that was replaced.'''
    try:
        left = waiting()
    except DatabaseError:
        return []
    if not left:
        return []
    return [CheckWarning(
        f'{left} answers of earlier MaRDMO versions belong to a question that was replaced: they are neither shown '
        'nor exported.',
        hint='Import the questionnaire of this MaRDMO version, then run "python manage.py mardmo_lock".',
        id='MaRDMO.W008',
    )]


COMPONENT_PROVIDER = 'MaRDMO.providers.ComponentProvider'


def check_components(app_configs=None, **kwargs):
    '''Warn about mistakes in ``MARDMO_COMPONENTS`` and about templates a component cannot fill in.'''
    from rdmo.questions.models import Catalog  # noqa: PLC0415 (the app registry is ready only when checks run)
    entries = getattr(settings, 'MARDMO_COMPONENTS', None) or {}
    providers = getattr(settings, 'OPTIONSET_PROVIDERS', None)
    providers = providers if isinstance(providers, dict) else {}
    found = embed.setting_problems()
    found += [f'MARDMO_COMPONENTS[{key!r}] is not used: OPTIONSET_PROVIDERS[{key!r}] must be {COMPONENT_PROVIDER!r}.'
              for key in entries if providers.get(key) != COMPONENT_PROVIDER]
    found += [f'OPTIONSET_PROVIDERS[{key!r}] finds nothing: it has no entry in MARDMO_COMPONENTS.'
              for key, path in providers.items() if path == COMPONENT_PROVIDER and key not in entries]
    if entries and any(app.split('.')[0] == 'mardi_portal_request' for app in settings.INSTALLED_APPS):
        found.append('mardi_portal_request and MARDMO_COMPONENTS are both installed, and both would fill in the same '
                     'answers: remove mardi_portal_request.')
    if embed.components():
        try:
            found += embed.template_problems(Catalog.objects.all())
        except DatabaseError:
            return [_component_warning(problem) for problem in found]
    return [_component_warning(problem) for problem in found]


def _component_warning(problem):
    return CheckWarning(problem, hint='See "Search in your own template" in the configuration of MaRDMO.',
                        id='MaRDMO.W007')
