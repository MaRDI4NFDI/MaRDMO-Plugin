'''System checks of MaRDMO's deployment (``python manage.py check``).

- ``MaRDMO.W002`` (:func:`check_migrations`): MaRDMO's tables are missing or not
  up to date (``python manage.py migrate`` was not run after an update).  MaRDMO
  then works without its baseline (#241): what it loaded from the MaRDI Portal
  is not recorded, so nothing can be curated.

(``MaRDMO.W001``, the middleware, is in :mod:`MaRDMO.middleware`.)
'''
from django.core.checks import Warning as CheckWarning
from django.db import DEFAULT_DB_ALIAS, DatabaseError, connections
from django.db.migrations.executor import MigrationExecutor


def check_migrations(app_configs=None, **kwargs):
    '''Warn when MaRDMO's migrations are not all applied; say nothing without a database.'''
    try:
        executor = MigrationExecutor(connections[DEFAULT_DB_ALIAS])
        targets = [node for node in executor.loader.graph.leaf_nodes() if node[0] == 'MaRDMO']
        missing = executor.migration_plan(targets)
    except DatabaseError:
        # No database to ask (e.g. a check while an image is built): nothing to tell
        return []
    if not missing:
        return []
    return [CheckWarning(
        'MaRDMO\'s tables are missing or not up to date: MaRDMO does not record what it loads from the MaRDI '
        'Portal, so portal items cannot be curated.',
        hint='Run "python manage.py migrate" (after every update of MaRDMO).',
        id='MaRDMO.W002',
    )]
