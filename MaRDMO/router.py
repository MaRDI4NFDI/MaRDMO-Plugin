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

What MaRDMO loaded from the MaRDI Portal is protected until curating is
switched on (#241, :mod:`~MaRDMO.project.protection`): through the
questionnaire's value API, the pre-save router refuses changing a locked
answer and keeps RDMO's ``disabled`` as MaRDMO set it, the pre-delete router
refuses deleting one.

All maps are assembled once at startup.

Provides:

- ``HANDLER_MAP``           — ``{catalog: {uri: handler}}`` dispatch dict for saves
- ``DELETE_HANDLER_MAP``    — ``{catalog: {uri: handler}}`` dispatch dict for deletes
- ``PRESAVE_VALIDATOR_MAP`` — ``{catalog: {uri: validator}}`` dispatch dict for pre-save validation
- ``mardmo_router_post_save``   — receiver wired to ``value_created`` and ``value_updated``
- ``mardmo_router_post_delete`` — receiver wired to Django's ``post_delete`` on ``Value``
- ``mardmo_router_pre_save``    — receiver wired to Django's ``pre_save`` on ``Value``
- ``mardmo_router_pre_delete``  — receiver wired to Django's ``pre_delete`` on ``Value``
'''

import io
import json
from contextlib import nullcontext
from contextvars import ContextVar

from django.conf import settings
from django.core.signals import request_finished, request_started
from django.db import DatabaseError, transaction
from django.db.models.signals import post_delete, pre_delete, pre_save
from django.dispatch import receiver
from django.urls import Resolver404, resolve
from rdmo.projects.models import Project, Value
from rdmo.projects.signals import value_created, value_updated
from .core.catalogs import catalog_of
from .exchange.additions import selected
from .project.baseline import last_baseline, recording, relock
from .project.records import copied_tab, copy_records, forget_page, section_of
from .project import confirmed_symbols, provenance  # noqa: F401 (their records follow the pages, records.forget_page)
from .project.moved import move
from .project.protection import keep_flag, refuse_change, refuse_deletion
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

# What a copy request of RDMO names (its JSON body): the tab copied and the tab copied into
_copy_request = ContextVar('mardmo_copy_request', default=None)

# The copy request's body is small (a tab's answer); a larger one is not read
_COPY_BODY_LIMIT = 64 * 1024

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
    _copy_request.set(_read_copy_request(environ, path) if environ is not None else None)


def _read_copy_request(environ, path):
    '''The JSON body of RDMO's copy request, if this is one (WSGI); else ``None``.

    The body names the tab that is copied (``copy_set_value``) and where
    to: a tab to fill (``id``) or the new tab (``attribute``,
    ``set_index``).  Django has not read the body yet: it is read here and
    put back for the view.  Under ASGI the body is not at hand here, and a
    copied tab gets no records (#361).
    '''
    if environ.get('REQUEST_METHOD') != 'POST' or not (path or '').endswith('/values/set/'):
        return None
    try:
        length = int(environ.get('CONTENT_LENGTH') or 0)
    except ValueError:
        return None
    if not 0 < length <= _COPY_BODY_LIMIT or 'json' not in environ.get('CONTENT_TYPE', ''):
        return None
    body = environ['wsgi.input'].read(length)
    environ['wsgi.input'] = io.BytesIO(body)
    try:
        data = json.loads(body)
    except ValueError:
        return None
    return data if isinstance(data, dict) else None


# RDMO's "Copy tab" and taking over a tab from another project
_COPY_SET_VIEW = 'v1-projects:project-value-copy-set'


@receiver(request_finished)
def _forget_request_path(sender, **kwargs):  # pylint: disable=unused-argument
    '''Clear the stored request path once the response is finished.

    After RDMO copied a tab, the copies of own items first get IDs of their
    own (:func:`~MaRDMO.project.identity.give_copies_their_ids`, #186): RDMO writes the
    copy without signals, and this is the first moment MaRDMO can act.  Then
    the copy gets the records of its original (:func:`_copy_records`, #361).

    This signal knows neither the user nor RDMO's answer, so on an RDMO with
    several sites only projects of the current site are touched (as RDMO
    filters by site); a copy from another site's instance keeps its
    original's ID.  A signal of RDMO for copied sets would replace this.
    '''
    path, data = _request_path.get(), _copy_request.get()
    _request_path.set(None)
    _copy_request.set(None)
    if not path:
        return
    try:
        match = resolve(path)
    except Resolver404:
        return
    if match.view_name == _COPY_SET_VIEW:
        project = _documenting_project(match.kwargs.get('parent_lookup_project'))
        if project is not None:
            copied = _copied_tab(project.pk, data)
            give_copies_their_ids(project.pk)
            if copied:
                source_project, section, source_page, original, page = copied
                copy_records(project.pk, section, page, source_project, source_page, original)
            # RDMO copied the flag "disabled" too: it stays only where the copy got a baseline (#241)
            relock(project.pk)
    elif _is_parent_import(match):
        # Answers copied from the parent project are copies as well (#409): a tab whose own item is
        # in the project already gets an ID of its own; the links go with the first tab
        project = _documenting_project(match.kwargs.get('pk'))
        if project is not None:
            give_copies_their_ids(project.pk)
            relock(project.pk)


def _documenting_project(project_id):
    '''The project *project_id* of the current site if its catalog documents items, else ``None``.'''
    projects = Project.objects.filter(pk=project_id)
    if settings.MULTISITE:
        projects = projects.filter(site_id=settings.SITE_ID)
    project = projects.select_related('catalog').first()
    return project if project is not None and getattr(catalog_of(project), 'documents', False) else None


def _copied_tab(project_id, data):
    '''Original and copy of the tab the copy request *data* names (:func:`~MaRDMO.project.records.copied_tab`).'''
    if not data or data.get('copy_set_value') is None:
        return None
    try:
        source = int(data['copy_set_value'])
        target = int(data['id']) if data.get('id') is not None else None
        attribute = int(data['attribute']) if data.get('attribute') is not None else None
        set_index = int(data['set_index']) if data.get('set_index') is not None else None
    except (TypeError, ValueError):
        return None
    try:
        with transaction.atomic():
            return copied_tab(project_id, source, target, attribute, set_index)
    except DatabaseError:
        # The records are no reason to fail RDMO's copy
        return None


# RDMO's import of a project file, into a new project or an existing one: since RDMO 3 the
# confirmation of the import's preview, posted to its API (#405)
_IMPORT_VIEWS = {'v1-projects:project-create-import', 'v1-projects:project-update-import'}

# RDMO 3's import of answers from the parent project: not a file, but copies (#409)
_PARENT_IMPORTS = {'rdmo.projects.imports.ParentImport', 'rdmo.projects.imports.plugins.parent.ParentImport'}


def _match():
    '''The resolved URL of the current request, or ``None`` (no request, or not one of a view).'''
    path = _request_path.get()
    if not path:
        return None
    try:
        return resolve(path)
    except Resolver404:
        return None


def _view_name():
    '''The name of the view of the current request, or ``None`` (no request, or not one of a view).'''
    match = _match()
    return match.view_name if match else None


def _is_parent_import(match):
    '''Return ``True`` if *match* is RDMO's import of answers from the parent project (any key the site gives it).'''
    if match is None or match.view_name != 'v1-projects:project-update-import':
        return False
    return getattr(settings, 'PROJECT_IMPORTS', {}).get(match.kwargs.get('key')) in _PARENT_IMPORTS


def _is_project_import():
    '''Return ``True`` if the current request is RDMO importing a project file.

    Its answers are saved as the file has them: a project made before 0.8.0
    keeps "not found" as the ID of its own items, and the preview reports it
    (export.checks.OLD_PROJECT) instead of the relations that new IDs would
    break; a project of 0.8.0 has no "not found".  The import from the parent
    project is no file: its answers are copies (#409, :func:`_forget_request_path`).
    '''
    match = _match()
    return match is not None and match.view_name in _IMPORT_VIEWS and not _is_parent_import(match)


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
    filling = nullcontext()
    if is_tab_id(instance):
        follow_tab(instance)
        # What it loaded for the item before goes, what the user gave stays (#468)
        filling = selected(instance, last_baseline(instance.project, section_of(attr_uri), instance.set_index))
        forget_page(instance)

    handler = HANDLER_MAP.get(catalog_name, {}).get(attr_uri)
    if handler:
        # The pages of portal items the handler fills get their baseline (#241)
        with filling, batched_writes(), recording():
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
    :func:`_is_interview_save`).  An answer whose question was replaced since
    it was given goes to the new one first (:func:`~MaRDMO.project.moved.move`).  Calls the matching validator from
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

    # An answer of an earlier version goes to the question that asks it now, also in snapshots (#440)
    if instance:
        move(instance)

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
    if not _is_interview_save() or _is_snapshot_rollback(instance):
        # Validators check input from the interview; everything else (imports,
        # snapshot rollbacks) is checked by preview, checks and export
        return

    # What MaRDMO loaded from the MaRDI Portal is protected until curating is switched on;
    # RDMO's flag "disabled" is MaRDMO's to set in its catalogs (#241)
    stored = Value.objects.filter(pk=instance.pk).select_related('attribute').first() if instance.pk else None
    keep_flag(instance, stored)
    refuse_change(instance, stored)

    validator = PRESAVE_VALIDATOR_MAP.get(catalog_name, {}).get(attr_uri)
    if validator:
        validator(instance)


@receiver(pre_delete, sender=Value)
def mardmo_router_pre_delete(sender, instance=None, **kwargs):  # pylint: disable=unused-argument
    """Pre-delete router: refuse deleting an answer MaRDMO loaded from the MaRDI Portal while it is protected (#241).

    Only the questionnaire's deletion of one answer (RDMO's value API, also
    "Remove block", which deletes a row answer by answer); deleting a tab
    (RDMO's ``delete_set``), a project, MaRDMO's own deletions, imports and
    snapshots pass.
    """
    if not instance or instance.snapshot_id or not _is_interview_save() or is_internal_write():
        return
    if _catalog_name(instance):
        refuse_deletion(instance)
