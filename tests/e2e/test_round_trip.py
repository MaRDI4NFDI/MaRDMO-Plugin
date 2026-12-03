'''The round trip against a local MaRDI Wikibase (#242, step 2): export, export again, nothing more.

Each synthetic documentation (every question, option and relation of its
catalog) is exported to the local Wikibase as the export does it: the checks
and the export's own checks (export.pipeline.run), then the upload with the
OAuth 2 token (export.upload.Upload.run), which writes the new IDs back into
the project.  Exported again, nothing may be created and every statement
must be there already.

The documentations' items of the MaRDI Portal are not on the local Wikibase:
the test creates minimal copies of them there first, from what the
documentation knows (:func:`~tests.e2e.portal_copies.copy_portal_items`),
and the documentation refers to them.  They stay portal items, so the
first export adds statements to them, as to the portal's, and creates the
new and Wikidata items.  Wikidata and the citation services are answered
from recordings (``e2e_<name>``, after those of the other tests).
'''
import copy

import pytest
from django.test import RequestFactory

from MaRDMO import main
from MaRDMO.core.catalogs import catalog_of
from MaRDMO.core.config import get_url
from MaRDMO.export import pipeline
from MaRDMO.export.ordering import topological_order
from MaRDMO.export.store import _progress_store
from MaRDMO.export.upload import Upload
from tests.db.test_export import imported

from .portal_copies import copy_portal_items

SYNTHETIC = ['synthetic_model', 'synthetic_model_basics', 'synthetic_algorithm', 'synthetic_workflow']


def gate(documentation):
    '''What the export finds before posting (the checks, the payload), as the export runs it.'''
    provider = main.MaRDMOExportProvider('wikibase', 'x', 'MaRDMO.main.MaRDMOExportProvider')
    provider.project, provider.snapshot = documentation, None
    answers, _ = provider.get_post_data()
    entry = catalog_of(str(documentation.catalog))
    found = pipeline.run(documentation, answers, entry.prepare_class, entry.checks_class)
    if found.internal:
        # pipeline.run keeps only the message of MaRDMO's own error: the payload once more,
        # without it, so that the test shows where it happened
        entry.prepare_class().export(copy.deepcopy(answers), get_url('mardi', 'uri'))
    return found


def describe(found):
    '''What prevents the export, readable in a failure.'''
    return {'problems': [str(problem) for problem in found.problems][:20], 'unreachable': found.unreachable,
            'duplicates': found.duplicates, 'internal': found.internal}


def to_post(payload):
    '''The entries the upload would post: new items, statements not there yet, aliases.'''
    return {'items': sorted(key for key, entry in payload.items() if key.startswith('Item') and not entry.get('id')),
            'statements': sorted(key for key, entry in payload.items()
                                 if key.startswith('RELATION') and entry.get('exists') != 'true'),
            'aliases': sorted(key for key in payload if key.startswith('ALIAS'))}


def upload(documentation, found, headers):
    '''Post the payload as the export does; the job's result (``phase``, ``counts``, ``error``).'''
    job = f'mardmo-e2e-{documentation.pk}'
    Upload(job, headers).run(RequestFactory().get('/'), found.payload, topological_order(found.dependency),
                             documentation)
    return _progress_store[job]


@pytest.mark.django_db
@pytest.mark.parametrize('name', SYNTHETIC)
def test_export_and_export_again(name, project, recorded, headers):
    recorded(f'preview_{name}', f'export_{name}', f'e2e_{name}')
    documentation = imported(project, name)
    assert copy_portal_items(documentation, headers)

    first = gate(documentation)
    assert first.clear, describe(first)
    result = upload(documentation, first, headers)
    assert result['phase'] == 'done', result.get('error')
    counts = result['counts']
    assert counts['items_created'] == counts['items_planned'] > 0, counts
    assert counts['relations_created'] == counts['relations_planned'], counts

    second = gate(documentation)
    assert second.clear, describe(second)
    assert to_post(second.payload) == {'items': [], 'statements': [], 'aliases': []}
