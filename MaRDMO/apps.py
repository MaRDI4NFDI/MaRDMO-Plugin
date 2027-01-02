'''Django application configuration for the MaRDMO plugin.

Defines :class:`MaRDMOConfig`, which loads all static JSON data (questions,
ontology mappings, options, items, and properties) into app-config attributes
during the ``ready()`` phase and registers the signal router.
'''

from django.apps import AppConfig


class MaRDMOConfig(AppConfig):
    '''MaRDMO Configuration'''

    name = 'MaRDMO'
    label = 'MaRDMO'
    verbose_name = 'MaRDMO Plugin'

    def __init__(self, app_name, app_module):
        '''Initialise MaRDMO app config, declaring all lazy data attributes as None.

        Concrete values are populated in :meth:`ready` once the Django app
        registry is fully loaded.
        '''
        super().__init__(app_name, app_module)
        self.questions = None
        self.mathmoddb = None
        self.mathalgodb = None
        self.publication_mapping = None
        self.options = None
        self.items = None
        self.properties = None

    def load_questions(self):
        '''The questions of the publication and of every registered catalog, by question set.

        The publication's questions belong to every catalog; the others are the
        catalogs' own (``questions`` of their declarations,
        :func:`~MaRDMO.core.catalogs.registrations`).
        '''
        from .core.catalogs import registrations
        from .core.config import get_data

        questions = {'publication': get_data('components/publication/data/questions.json')}
        for registration in registrations():
            questions.update({key: get_data(path) for key, path in registration.questions.items()})
        return questions

    def ready(self):
        '''Load static JSON data into app-config attributes and register signal handlers.

        Called automatically by Django after all apps are loaded.  Populates
        ``questions``, ``mathmoddb``, ``mathalgodb``, ``options``, ``items``,
        and ``properties`` so that they are available as fast in-process
        lookups throughout the plugin.
        '''

        from .core.config import get_data, get_id_file

        self.questions = self.load_questions()
        self.mathmoddb          = get_data('data/mathmoddb.json')
        self.mathalgodb         = get_data('data/mathalgodb.json')
        self.publication_mapping = get_data('components/publication/data/mapping.json')
        self.options = get_data('data/options.json')
        self.items = get_id_file('items')
        self.properties = get_id_file('properties')

        from . import router  # noqa: F401  (registers the signal receivers)
        from .components import embed  # noqa: F401  (the receiver of the search in other templates)
        from django.core import checks
        from .checks import (check_baseline_attribute, check_components, check_moved_answers, check_old_tables,
                             check_provenance_attribute, check_symbols_attribute)
        from .middleware import check_middleware
        # manage.py check warns when nothing adds the interview's scripts, when the tables of
        # MaRDMO 0.8.0 are still there, and when the attribute of the baseline (#350), of the provenance (#359)
        # or of the confirmed symbols (#367) is missing, when the search in another template is not set up right,
        # or when answers wait to be moved to their new question (#440)
        checks.register(check_middleware)
        checks.register(check_old_tables)
        checks.register(check_baseline_attribute)
        checks.register(check_provenance_attribute)
        checks.register(check_symbols_attribute)
        checks.register(check_components)
        checks.register(check_moved_answers)
