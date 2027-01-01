'''The declaration of the samples module.

:data:`REGISTRATION` is what a module can declare today; :data:`WANTED` what
the shared code has in tables of its own and this module would like to
declare as well.  A step towards the neutral base moves the entries it makes
possible to the registration.
'''
from pathlib import Path

from MaRDMO.components.validators import validate_short_description
from MaRDMO.core.catalogs import Catalog, Registration

HERE = Path(__file__).parent
CATALOG = 'samples-catalog'

REGISTRATION = Registration(
    catalogs=(Catalog(CATALOG, 'samples', 'samples', 'samples/preview.html',
                      'tests.samples.worker.PrepareSamples', 'tests.samples.checks.SampleChecks'),),
    questions={'samples': str(HERE / 'data' / 'questions.json')},
    information='tests.samples.handlers.Information',
    handlers={('Sample', 'ID'): 'sample'},
    relations=(('Sample', 'taken-from'),),
    validators={validate_short_description: [('Sample', 'Description')]},
    targets='tests.samples.constants.get_uri_prefix_map',
    fills={'MS': ('Sample', '_fill_sample_batch')},
)

WANTED = {
    'tabs': {'sample': 'MS'},
    'markers': {'sample': {'cls': 'material sample', 'profile': 'material sample profile'}},
    'types': {'material sample': {'profile': 'material sample profile', 'wikidata': ['Q1324888']}},
    'searches': {
        'MaterialSample': {'label': 'Options for Material Samples', 'item_class': 'material sample', 'refresh': True},
        'RelatedMaterialSampleWithCreation': {
            'label': 'Options for related Material Samples with Creation', 'item_class': 'material sample',
            'answers': ['sample'], 'creation': True},
    },
    'import preview': {'heading': 'Material Samples', 'class': 'Material Sample'},
    'single relations': {('Sample', 'taken-from'): ('taken from', False)},
}
