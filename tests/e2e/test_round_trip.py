'''The round trip against a local MaRDI Wikibase (#242, step 2): export, export again, nothing more.

Each synthetic documentation (every question, option and relation of its
catalog) is exported to the local Wikibase as the export does it: the checks
and the export's own checks (export.pipeline.run), then the upload with the
OAuth 2 token (export.upload.Upload.run), which writes the new IDs back into
the project.  Exported again, nothing may be created and every statement
must be there already.

The documentations' items of the MaRDI Portal are not on the local Wikibase:
they become new items of the documentation first (:func:`as_new`), so the
first export creates everything, and the second exports what MaRDMO itself
created as portal items.  Wikidata and the citation services are answered
from recordings (``e2e_<name>``, after those of the other tests).
'''
import pytest
from django.db.models import Q
from django.test import RequestFactory

from MaRDMO import main
from MaRDMO.core.catalogs import catalog_of
from MaRDMO.core.ids import new_user_id, retag
from MaRDMO.export import pipeline
from MaRDMO.export.ordering import topological_order
from MaRDMO.export.store import _progress_store
from MaRDMO.export.upload import Upload
from tests.db.test_export import imported

SYNTHETIC = ['synthetic_model', 'synthetic_model_basics', 'synthetic_algorithm', 'synthetic_workflow']


def as_new(documentation):
    '''The documentation's MaRDI Portal items become new items of it, consistently in every answer.

    The IDs of the portal's authors and journals in the hidden citation data
    of publications are left out: the export takes them as new ones.
    '''
    ids = {}
    for value in documentation.values.filter(external_id__startswith='mardi:'):
        new = ids.setdefault(value.external_id, new_user_id())
        type(value).objects.filter(pk=value.pk).update(external_id=new, text=retag(value.text, new))
    documentation.values.filter(Q(attribute__uri__endswith='/publication/author/id') |
                                Q(attribute__uri__endswith='/publication/journal/id'),
                                text__startswith='mardi:').update(text='')
    return ids


def gate(documentation):
    '''What the export finds before posting (the checks, the payload), as the export runs it.'''
    provider = main.MaRDMOExportProvider('wikibase', 'x', 'MaRDMO.main.MaRDMOExportProvider')
    provider.project, provider.snapshot = documentation, None
    answers, _ = provider.get_post_data()
    entry = catalog_of(str(documentation.catalog))
    return pipeline.run(documentation, answers, entry.prepare_class, entry.checks_class)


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
    assert as_new(documentation)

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
