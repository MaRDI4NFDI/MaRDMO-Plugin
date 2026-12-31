'''The round trip against a local MaRDI Wikibase (#242, steps 2 and 3): export, export again, select again, add.

Someone else's edits of an exported item stay as they are (``tests/e2e/foreign.py``).

Each synthetic documentation (every question, option and relation of its
catalog) and each documentation of a paper (tests/data/projects, made by hand
in the interview) is exported to the local Wikibase as the export does it: the checks
and the export's own checks (export.pipeline.run), then the upload with the
OAuth 2 token (export.upload.Upload.run), which writes the new IDs back into
the project.  Exported again, nothing may be created and every statement
must be there already.

The documentations' items of the MaRDI Portal are not on the local Wikibase:
the test creates minimal copies of them there first, from what the
documentation knows (:func:`~tests.e2e.portal_copies.copy_portal_items`),
and the documentation refers to them.  They stay portal items, so the
first export adds statements to them, as to the portal's, and creates the
new and Wikidata items.  All documentations share one Wikibase, and some of
their items: what an earlier one created is on the portal for the next,
which uses it, as a user does with the preview's "Use this item"
(:func:`use_portal_items`).

Then the exported main items (models, algorithms, workflows) are selected again
in a new project, as in the interview: MaRDMO fills in their pages from the
local Wikibase, and exporting that project posts nothing either
(:func:`select_again`): what the fill-in writes is what the export finds on
the portal.  What a user adds to it (``tests/e2e/additions.py``: new items,
relations between existing ones, an alias, a publication by its DOI) is
exactly what the export posts, by name; afterwards, and selected again once
more, nothing.  Before the additions, the project selected again is
downloaded as a MaRDMO document and imported into a new empty project
through RDMO's menus (:func:`json_round_trip`, #360): the copy is the same
document, downloaded again too, and exporting it posts nothing.  At the end no item holds a statement twice (:func:`twice`,
#284).  Last, synthetic_model's model A is curated (``tests/e2e/curation.py``, #241): the export changes exactly
what the user changed, and refuses a conflict.  Wikidata and the citation services are answered
from recordings (``e2e_<name>``, after those of the other tests).
'''
import copy
import json
import os
from pathlib import Path
from types import SimpleNamespace

import pytest
import requests
from django.test import RequestFactory

from MaRDMO import main
from MaRDMO.core.catalogs import catalog_of
from MaRDMO.core.config import get_url
from MaRDMO.export import pipeline
from MaRDMO.export.duplicates import preview_duplicates, reuse
from MaRDMO.export.ordering import topological_order
from MaRDMO.export.store import _progress_store
from MaRDMO.export.upload import Upload
from MaRDMO.core.constants import BASE_URI
from MaRDMO.sources.sparql import query_sparql
from tests.db.conftest import select
from tests.db.test_documents import json_round_trip
from tests.db.test_export import imported

from .additions import ADDITIONS, in_order, named
from .curation import curate_model
from .conftest import eventually
from .foreign import FOREIGN, edit_as_someone_else, unchanged
from .portal_copies import catalog_key, copy_portal_items

# The main section of each catalog: (questions key, item type)
MAIN = {'model': ('model', 'Mathematical Model'), 'algorithm': ('algorithm', 'Algorithm'),
        'workflow': ('workflow', 'Workflow')}
NOTHING = {'items': [], 'statements': [], 'aliases': []}

SYNTHETIC = ['synthetic_model', 'synthetic_model_basics', 'synthetic_algorithm', 'synthetic_workflow',
             'synthetic_publications', 'synthetic_publications_wide']
# The large documentations (fifty main items each) take long: at night only (MARDMO_E2E_LARGE, set by the workflow)
if os.environ.get('MARDMO_E2E_LARGE') == 'true':
    SYNTHETIC += ['synthetic_large_model', 'synthetic_large_algorithm', 'synthetic_large_workflow']
# Documentations of papers, made by hand in the interview: real formulas, assumptions of approximations and
# specializations, Wikidata items the portal has, items they share (time, population size)
PAPERS = ['chattopadhyay_1997', 'chowdhury_2020', 'mendez_2022', 'white_2006', 'tsoularis_2001']
RECORDED = Path(__file__).parents[1] / 'data' / 'recorded'


def recordings(name):
    '''The recordings of *name*: those of the other tests that it has, and its own of the round trip, last.'''
    return [*(f'{kind}_{name}' for kind in ('preview', 'export') if (RECORDED / f'{kind}_{name}.json').exists()),
            f'e2e_{name}']


def answers_of(documentation):
    '''The answers of the documentation, as the export reads them.'''
    provider = main.MaRDMOExportProvider('wikibase', 'x', 'MaRDMO.main.MaRDMOExportProvider')
    provider.project, provider.snapshot = documentation, None
    answers, _ = provider.get_post_data()
    return answers


def use_portal_items(documentation):
    '''Use the portal item for each item of the documentation that is on the portal already.

    As the user does with the preview's "Use this item" (export.duplicates.reuse):
    the items earlier documentations created.  An item the preview would not
    offer to reuse (its markers contradict) fails the test.
    '''
    entry = catalog_of(str(documentation.catalog))
    report = preview_duplicates(documentation, answers_of(documentation), entry.prepare_class())
    assert not report.failed
    assert [(row.name, row.action, [str(reason) for reason in row.reasons])
            for row in report.rows if row.action != 'reuse'] == []
    for row in report.rows:
        reuse(documentation, row.duplicate, row.portal_label, row.portal_description)
    return len(report.rows)


def query_service_is_current():
    '''Whether the query service has the wiki's latest edit (the fill-in reads through it).'''
    change = requests.get(get_url('mardi', 'api'), timeout=30, params={
        'action': 'query', 'list': 'recentchanges', 'rclimit': 1, 'rcprop': 'title|ids',
        'rcnamespace': 120, 'format': 'json'}).json()['query']['recentchanges']
    if not change:
        return True
    # The revision, not the time: two edits of one second have the same time
    qid, revision = change[0]['title'].split(':', 1)[-1], change[0]['revid']
    rows = query_sparql(f'SELECT ?version WHERE {{ wd:{qid} schema:version ?version }}', get_url('mardi', 'sparql'))
    return bool(rows) and max(int(row['version']['value']) for row in rows) >= revision


def first_main_item(documentation):
    '''The QID of the documentation's first main item (e.g. model A), once exported.'''
    qkey, _ = MAIN[catalog_key(documentation)]
    value = documentation.values.get(attribute__uri=f'{BASE_URI}domain/{qkey}/id', set_prefix='', set_index=0)
    assert value.external_id.startswith('mardi:'), value.external_id
    return value.external_id.split(':', 1)[1]


def twice(*documentations):
    '''Statements an item of the *documentations* holds more than once (#284): ``[(qid, property, value)]``.

    The same property, value and qualifiers (references and statement IDs
    left out); the items are those with a page or a relation in them.  The
    notes of someone else are left out: documentations share portal copies,
    and each round trip leaves its note on the first main item.
    '''
    qids = sorted({value.external_id.split(':', 1)[1] for documentation in documentations
                   for value in documentation.values.filter(external_id__startswith='mardi:Q')})
    found = []
    for start in range(0, len(qids), 50):
        entities = requests.get(get_url('mardi', 'api'), timeout=60, params={
            'action': 'wbgetentities', 'ids': '|'.join(qids[start:start + 50]), 'props': 'claims',
            'format': 'json'}).json()['entities']
        for qid, entity in sorted(entities.items()):
            seen = set()
            for prop, claims in sorted((entity.get('claims') or {}).items()):
                if prop == FOREIGN.get('id'):
                    continue
                for claim in claims:
                    value = json.dumps(claim['mainsnak'].get('datavalue'), sort_keys=True)
                    qualifiers = json.dumps({q_prop: sorted(json.dumps(snak.get('datavalue'), sort_keys=True)
                                                            for snak in snaks)
                                             for q_prop, snaks in (claim.get('qualifiers') or {}).items()},
                                            sort_keys=True)
                    if (prop, value, qualifiers) in seen:
                        found.append((qid, prop, value[:120]))
                    seen.add((prop, value, qualifiers))
    return found


def select_again(documentation, project):
    '''A new project of the catalog with the documentation's main items selected again, as in the interview.'''
    assert eventually(query_service_is_current, limit=180)
    qkey, item_type = MAIN[catalog_key(documentation)]
    again = project(documentation.catalog.uri.rsplit('/', 1)[-1])
    mains = documentation.values.filter(attribute__uri=f'{BASE_URI}domain/{qkey}/id', set_prefix='',
                                        external_id__startswith='mardi:').order_by('set_index')
    for index, value in enumerate(mains):
        select(again, qkey, item_type, value.external_id, value.text, index)
    assert mains
    return again


def gate(documentation):
    '''What the export finds before posting (the checks, the payload), as the export runs it.'''
    answers = answers_of(documentation)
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
    '''The entries the upload would post: new items (label, description, their IDs in the
    documentation), statements and aliases not there yet (where to).'''
    return {'items': sorted((entry.get('label'), entry.get('description'), sorted(entry.get('user_ids') or []))
                            for key, entry in payload.items() if key.startswith('Item') and not entry.get('id')),
            'statements': sorted((entry['url'].split('/entities/items/', 1)[-1], json.dumps(entry['payload'])[:200])
                                 for key, entry in payload.items()
                                 if key.startswith('RELATION') and entry.get('exists') != 'true'),
            'aliases': sorted((entry['url'].split('/entities/items/', 1)[-1], str(entry['payload']))
                              for key, entry in payload.items()
                              if key.startswith('ALIAS') and entry.get('exists') != 'true')}


@pytest.fixture(scope='session')
def by_name(out):
    ''':func:`~tests.e2e.additions.named` with the local Wikibase's labels and MaRDMO's property names.'''
    properties = {pid: name for name, pid in json.loads((out / 'properties_local.json').read_text()).items()}
    labels = {}

    def label_of(qid):
        if qid not in labels:
            entity = requests.get(get_url('mardi', 'api'), timeout=30, params={
                'action': 'wbgetentities', 'ids': qid, 'props': 'labels', 'languages': 'en',
                'format': 'json'}).json()['entities'][qid]
            labels[qid] = entity.get('labels', {}).get('en', {}).get('value', qid)
        return labels[qid]
    return lambda payload: named(payload, label_of, lambda pid: properties.get(pid, pid))


def upload(documentation, found, headers):
    '''Post the payload as the export does; the job's result (``phase``, ``counts``, ``error``).'''
    job = f'mardmo-e2e-{documentation.pk}'
    Upload(job, headers).run(RequestFactory().get('/'), found.payload, topological_order(found.dependency),
                             documentation)
    return _progress_store[job]


@pytest.mark.django_db
@pytest.mark.parametrize('name', SYNTHETIC + PAPERS)
def test_export_and_export_again(name, project, recorded, headers, by_name, client, owner, inline):
    recorded(*recordings(name))
    documentation = imported(project, name)
    assert copy_portal_items(documentation, headers)
    use_portal_items(documentation)

    first = gate(documentation)
    assert first.clear, describe(first)
    result = upload(documentation, first, headers)
    assert result['phase'] == 'done', result.get('error')
    counts = result['counts']
    assert counts['items_created'] == counts['items_planned'] > 0, counts
    assert counts['relations_created'] == counts['relations_planned'], counts

    # Someone else edits the first main item on the portal; MaRDMO must leave it as it is (step 3c)
    main_item = first_main_item(documentation)
    edits = edit_as_someone_else(documentation, main_item, headers)

    second = gate(documentation)
    assert second.clear, describe(second)
    assert to_post(second.payload) == NOTHING

    # Selected again in a new project, filled in from the local Wikibase: nothing to export
    again = select_again(documentation, project)
    found = gate(again)
    assert found.clear, describe(found)
    assert to_post(found.payload) == NOTHING

    # Downloaded as a MaRDMO document and imported into a new empty project: the same, nothing to export (#360)
    copied = gate(json_round_trip(again, project, client, owner))
    assert copied.clear, describe(copied)
    assert to_post(copied.payload) == NOTHING

    # Additions to what was selected again: exactly they are exported, then nothing more (step 3b)
    expected = in_order(ADDITIONS[name](again))
    added = gate(again)
    assert added.clear, describe(added)
    assert by_name(added.payload) == expected
    result = upload(again, added, headers)
    assert result['phase'] == 'done', result.get('error')
    after = gate(again)
    assert after.clear, describe(after)
    assert to_post(after.payload) == NOTHING

    # Selected again once more: the additions come back with the fill-in, nothing to export
    last = gate(select_again(again, project))
    assert last.clear, describe(last)
    assert to_post(last.payload) == NOTHING

    # Someone else's edits are still there, as they left them
    assert unchanged(main_item, edits, headers) == []

    # Each statement once, also where a relation was entered on both pages (#284)
    assert twice(documentation, again) == []

    # Curating model A (#241): exactly the user's changes on the Wikibase, someone else's edits stay, conflicts refused
    if name == 'synthetic_model':
        helpers = SimpleNamespace(answers_of=answers_of, select_again=select_again, upload=upload, to_post=to_post,
                                  nothing=NOTHING)
        curate_model(again, project, headers, helpers)
        assert unchanged(main_item, edits, headers) == []
