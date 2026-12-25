'''Django signal router that dispatches RDMO value saves and deletes to MaRDMO handlers.

On every ``value_created`` or ``value_updated`` signal the post-save router checks
whether the project's catalog is a MaRDMO catalog and, if so, looks up the
saved attribute URI in ``HANDLER_MAP`` to call the matching handler method; a
page's saved name or description also goes to the answers that refer to its
item (:func:`~MaRDMO.project.identity.sync_text`), and when a tab gets another item, the
answers that referred to the old one follow it (:func:`~MaRDMO.project.identity.follow_tab`).  Only the interview sends these signals,
so hydration and imports are not synced (their texts come with them).

On every Django ``post_delete`` signal on ``Value`` the post-delete router does the
same lookup in ``DELETE_HANDLER_MAP``; a deleted page's ID answer also removes
the answers that refer to its item (:func:`~MaRDMO.project.identity.remove_references`).
Using ``post_delete`` (rather than RDMO's custom ``value_deleted``) ensures the
handler fires for both individual REST deletions and set deletions via RDMO's
``delete_set``, which calls ``value.delete()`` directly.

Both maps are assembled once at startup via
:func:`~MaRDMO.builders.build_post_save_handler_set` and
:func:`~MaRDMO.builders.build_post_delete_handler_set`.

Before a ``Value`` is saved through the interview, the pre-save router looks up
the attribute URI in ``PRESAVE_VALIDATOR_MAP`` and calls the matching validator,
which may raise ``ValidationError`` to reject the value and surface an error in
the UI.  Saves from anywhere else (project import, management commands,
MaRDMO's own writes) are not validated there; preview, checks and export
check all values.  ``PRESAVE_VALIDATOR_MAP`` is assembled explicitly by
:func:`~MaRDMO.builders.build_presave_validator_map`.

Before an answer is saved, from anywhere, the pre-save router gives the item
it holds a real ID (:func:`~MaRDMO.project.identity.assign_id`): "not found" (the option
"new item") becomes ``user:<uuid>``.

All maps are assembled once at startup.

Provides:

- ``HANDLER_MAP``           — ``{catalog: {uri: handler}}`` dispatch dict for saves
- ``DELETE_HANDLER_MAP``    — ``{catalog: {uri: handler}}`` dispatch dict for deletes
- ``PRESAVE_VALIDATOR_MAP`` — ``{catalog: {uri: validator}}`` dispatch dict for pre-save validation
- ``mardmo_router_post_save``   — receiver wired to ``value_created`` and ``value_updated``
- ``mardmo_router_post_delete`` — receiver wired to Django's ``post_delete`` on ``Value``
- ``mardmo_router_pre_save``    — receiver wired to Django's ``pre_save`` on ``Value``
'''

from contextvars import ContextVar

from django.conf import settings
from django.core.signals import request_finished, request_started
from django.db.models.signals import post_delete, pre_save
from django.dispatch import receiver
from django.urls import Resolver404, resolve
from rdmo.projects.models import Project, Value
from rdmo.projects.signals import value_created, value_updated
from .core.catalogs import catalog_of
from .project.baseline import recording
from .project.records import forget_page
from .project import provenance  # noqa: F401 (its records follow the pages, records.forget_page)
from .core.tabs import tab_name
from .project.writes import batched_writes, is_internal_write
from .project.identity import (
    assign_id,
    follow_tab,
    give_copies_their_ids,
    id_attributes,
    is_tab_id,
    remove_references,
    sync_text,
)
from .builders import (
    build_post_save_handler_set,
    build_post_delete_handler_set,
    build_presave_validator_map,
)

HANDLER_MAP           = build_post_save_handler_set()
DELETE_HANDLER_MAP    = build_post_delete_handler_set()
PRESAVE_VALIDATOR_MAP = build_presave_validator_map()


def _catalog_name(instance):
    '''Return the name of *instance*'s catalog if it is a documenting MaRDMO catalog, else ``None``.'''
    catalog = catalog_of(instance.project)
    return catalog.name if catalog and catalog.documents else None


# Path of the request handled in the current context, set by request_started
_request_path = ContextVar('mardmo_request_path', default=None)

# The interview saves answers through RDMO's project value API (create, update)
_INTERVIEW_VALUE_VIEWS = {
    'v1-projects:project-value-list',
    'v1-projects:project-value-detail',
}


@receiver(request_started)
def _remember_request_path(sender, environ=None, scope=None, **kwargs):  # pylint: disable=unused-argument
    '''Store the path of the request that is about to be handled (WSGI or ASGI).'''
    if environ is not None:
        path = environ.get('PATH_INFO')
    elif scope is not None:
        path, root = scope.get('path', ''), scope.get('root_path', '')
        path = path[len(root):] if root and path.startswith(root) else path
    else:
        path = None
    _request_path.set(path)


# RDMO's "Copy tab" and taking over a tab from another project
_COPY_SET_VIEW = 'v1-projects:project-value-copy-set'


@receiver(request_finished)
def _forget_request_path(sender, **kwargs):  # pylint: disable=unused-argument
    '''Clear the stored request path once the response is finished.

    After RDMO copied a tab, the copies of own items first get IDs of their
    own (:func:`~MaRDMO.project.identity.give_copies_their_ids`, #186): RDMO writes the
    copy without signals, and this is the first moment MaRDMO can act.

    This signal knows neither the user nor RDMO's answer, so on an RDMO with
    several sites only projects of the current site are touched (as RDMO
    filters by site); a copy from another site's instance keeps its
    original's ID.  A signal of RDMO for copied sets would replace this.
    '''
    path = _request_path.get()
    _request_path.set(None)
    if not path:
        return
    try:
        match = resolve(path)
    except Resolver404:
        return
    if match.view_name != _COPY_SET_VIEW:
        return
    projects = Project.objects.filter(pk=match.kwargs.get('parent_lookup_project'))
    if settings.MULTISITE:
        projects = projects.filter(site_id=settings.SITE_ID)
    project = projects.select_related('catalog').first()
    if project is not None and getattr(catalog_of(project), 'documents', False):
        give_copies_their_ids(project.pk)


# RDMO's import of a project file, into a new project or an existing one: since RDMO 3 the
# confirmation of the import's preview, posted to its API (#405)
_IMPORT_VIEWS = {'v1-projects:project-create-import', 'v1-projects:project-update-import'}


def _view_name():
    '''The name of the view of the current request, or ``None`` (no request, or not one of a view).'''
    path = _request_path.get()
    if not path:
        return None
    try:
        return resolve(path).view_name
    except Resolver404:
        return None


def _is_project_import():
    '''Return ``True`` if the current request is RDMO importing a project file.

    Its answers are saved as the file has them: a project made before 0.8.0
    keeps "not found" as the ID of its own items, and the preview reports it
    (export.checks.OLD_PROJECT) instead of the relations that new IDs would
    break; a project of 0.8.0 has no "not found".
    '''
    return _view_name() in _IMPORT_VIEWS


def _is_interview_save():
    '''Return ``True`` if the current request is the interview saving an answer.

    Project imports, set copies, management commands and background threads
    save values too; those are not validated here (the values are checked by
    preview, checks and export), so an old project with values that newer
    rules reject can still be imported.
    '''
    return _view_name() in _INTERVIEW_VALUE_VIEWS


def _is_snapshot_rollback(instance):
    '''Return ``True`` if *instance* is a snapshot value being restored as a live value.

    RDMO's ``Snapshot.rollback`` re-saves each snapshot value with
    ``snapshot=None``; the stored row still carries the snapshot at that point.
    '''
    return (
        instance.pk is not None
        and Value.objects.filter(pk=instance.pk, snapshot__isnull=False).exists()
    )


@receiver(value_created, sender=Value)
@receiver(value_updated, sender=Value)
def mardmo_router_post_save(sender, instance, update_fields=None, **kwargs):  # pylint: disable=unused-argument
    """Post-save router: dispatch Value saves to the correct MaRDMO handler.

    Connected to both ``value_created`` and ``value_updated`` signals.
    Looks up the project catalog and attribute URI in ``HANDLER_MAP`` and
    calls the matching handler, if any.

    Args:
        sender:        Signal sender class (``Value``).
        instance:      The saved :class:`~rdmo.projects.models.Value` instance.
        update_fields: Fields that were updated (unused; present for signal compatibility).
        **kwargs:      Additional signal keyword arguments (unused).
    """
    if not instance or instance.snapshot_id:
        return

    catalog_name = _catalog_name(instance)
    if not catalog_name:
        return

    attr_uri = getattr(instance.attribute, "uri", None)
    if not attr_uri:
        return

    # Relations show the item's new name and description (the interview
    # saves a cleared text too, so this also covers clearing)
    if attr_uri.endswith(('/name', '/description')):
        sync_text(instance)

    # A tab is the item: its links follow when its item changes (#186); a page that
    # now holds another item loses the baseline of the one before (#241)
    if is_tab_id(instance):
        follow_tab(instance)
        forget_page(instance)

    handler = HANDLER_MAP.get(catalog_name, {}).get(attr_uri)
    if handler:
        # The pages of portal items the handler fills get their baseline (#241)
        with batched_writes(), recording():
            handler(instance)


@receiver(post_delete, sender=Value)
def mardmo_router_post_delete(sender, instance, **kwargs):  # pylint: disable=unused-argument
    """Post-delete router: dispatch Value deletions to the correct MaRDMO handler.

    Connected to Django's ``post_delete`` signal on ``Value``.  This covers both
    individual REST deletions (via ``perform_destroy``) and set deletions (via
    RDMO's ``delete_set``, which calls ``value.delete()`` directly without sending
    ``value_deleted``).
    Looks up the project catalog and attribute URI in ``DELETE_HANDLER_MAP`` and
    calls the matching handler, if any.

    Args:
        sender:   Signal sender class (``Value``).
        instance: The deleted :class:`~rdmo.projects.models.Value` instance.
        **kwargs: Additional signal keyword arguments (unused).
    """
    if not instance or instance.snapshot_id:
        return

    catalog_name = _catalog_name(instance)
    if not catalog_name:
        return

    attr_uri = getattr(instance.attribute, "uri", None)
    if not attr_uri:
        return

    # A deleted page takes the answers that refer to its item along, and its baseline (#241)
    if attr_uri in id_attributes():
        remove_references(instance)
        forget_page(instance, deleted=True)

    handler = DELETE_HANDLER_MAP.get(catalog_name, {}).get(attr_uri)
    if handler:
        with batched_writes():
            handler(instance)


@receiver(pre_save, sender=Value)
def mardmo_router_pre_save(sender, instance=None, **kwargs):  # pylint: disable=unused-argument
    """Pre-save router: give items real IDs and validate Value text before it is written.

    Connected to Django's ``pre_save`` signal on ``Value``.
    Every saved answer of a MaRDMO catalog that holds an item gets a real ID
    (:func:`~MaRDMO.project.identity.assign_id`), from the interview and
    MaRDMO's own writes, but not from RDMO's import of a project file (see
    :func:`_is_project_import`); every tab gets its name
    (:func:`~MaRDMO.core.tabs.tab_name`), whoever saves it.  Only answers saved through the interview are
    validated; skips fixture loads, snapshots, non-MaRDMO catalogs,
    attributes with no registered validator, and every other save (see
    :func:`_is_interview_save`).  Calls the matching validator from
    ``PRESAVE_VALIDATOR_MAP``, which raises ``ValidationError`` to reject
    malformed input.

    Args:
        sender:   Signal sender class (``Value``).
        instance: The ``Value`` instance about to be saved.
        **kwargs: Additional signal keyword arguments (includes ``raw`` for
                  fixture loads).
    """
    # Fixture loads are written as they are
    if kwargs.get('raw'):
        return

    # Snapshot copies and rollbacks restore values that were valid when saved
    if not instance or instance.snapshot_id:
        return

    catalog_name = _catalog_name(instance)
    if not catalog_name:
        return

    attr_uri = getattr(instance.attribute, 'uri', None)
    if not attr_uri:
        return

    if not _is_project_import():
        assign_id(instance)
    # A tab is called by its section's prefix and its number, whoever saves it (core.tabs)
    name = tab_name(catalog_name, attr_uri, instance.set_prefix, instance.set_index)
    if name:
        instance.text = name

    # MaRDMO's own writes are not validated (see below)
    if is_internal_write():
        return

    validator = PRESAVE_VALIDATOR_MAP.get(catalog_name, {}).get(attr_uri)
    # Validators check input from the interview; everything else (imports,
    # MaRDMO's own writes, snapshot rollbacks) is checked by preview, checks
    # and export
    if validator and _is_interview_save() and not _is_snapshot_rollback(instance):
        validator(instance)
