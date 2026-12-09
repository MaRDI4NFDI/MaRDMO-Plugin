'''MaRDMO changes the answers of the documentation it works on, and of nothing else.

A documentation (tsoularis_2001) goes through every way MaRDMO writes
answers: the export's payload, the interview's renames (#101), a tab that
gets another item and a deleted tab (#186), the IDs of copied tabs, the new
IDs after an export.  Next to it, in the same database, are bystanders that
share as much with it as they can:

- a project of a catalog that is not MaRDMO's but uses MaRDMO's attributes,
  with the same answers (the same IDs, set indexes and texts);
- a second MaRDMO project with the same answers (the same XML imported twice);
- a snapshot of the documentation itself.

None of their answers may change, not even in their time.  And an answer of
the foreign catalog's project, saved through the interview, is left to RDMO:
MaRDMO changes nothing there either.
'''
import pytest
from rdmo.domain.models import Attribute
from rdmo.projects.models import Membership, Project, Snapshot, Value
from rdmo.questions.models import Catalog
from django.contrib.sites.models import Site

from MaRDMO.core.catalogs import catalog_of
from MaRDMO.core.constants import BASE_URI
from MaRDMO.export.items import replace_ids
from MaRDMO.project.identity import give_copies_their_ids
from tests.db.test_export import export, imported

NAME = 'tsoularis_2001'
FIELDS = ('attribute__uri', 'set_prefix', 'set_index', 'set_collection', 'collection_index', 'text', 'option__uri',
          'external_id', 'value_type', 'unit', 'updated')


def fingerprint(project, snapshot=None):
    '''Every answer of *project* (of its *snapshot*), with every field MaRDMO could change.'''
    return sorted(Value.objects.filter(project=project, snapshot=snapshot).values_list(*FIELDS), key=str)


def copy_answers(source, target):
    '''The answers of *source* again, as answers of *target*.'''
    for value in source.values.filter(snapshot=None):
        value.pk, value.project = None, target
        Value.objects.bulk_create([value])


@pytest.fixture
def scene(project, portal, client, django_user_model):
    '''The documentation, the bystanders and an owner of all of them, logged in.'''
    portal(f'export_{NAME}')
    documentation = imported(project, NAME)
    foreign_catalog = Catalog.objects.create(uri_prefix='https://example.org/terms', uri_path='foreign-catalog')
    assert catalog_of(foreign_catalog.uri) is None
    foreign = Project.objects.create(title='foreign', catalog=foreign_catalog, site=Site.objects.get_current())
    copy_answers(documentation, foreign)
    twin = project('mardmo-model-catalog')
    copy_answers(documentation, twin)
    snapshot = Snapshot.objects.create(project=documentation, title='before')
    user = django_user_model.objects.create_user('owner', password='owner')
    for each in (documentation, foreign, twin):
        Membership.objects.create(project=each, user=user, role='owner')
    client.force_login(user)
    bystanders = {'foreign': (foreign, None), 'twin': (twin, None), 'snapshot': (documentation, snapshot)}
    return documentation, bystanders


def put(client, project, path, text, external_id=None, **index):
    '''Save an answer of *project* as the interview does (RDMO's value API, MaRDMO's signals).'''
    value = project.values.get(snapshot=None, attribute__uri=f'{BASE_URI}domain/{path}', **index)
    response = client.put(f'/api/v1/projects/projects/{project.pk}/values/{value.pk}/', {
        'attribute': Attribute.objects.get(uri=f'{BASE_URI}domain/{path}').pk,
        'set_prefix': value.set_prefix, 'set_index': value.set_index, 'collection_index': value.collection_index,
        'text': text, 'value_type': 'text',
        'external_id': value.external_id if external_id is None else external_id}, content_type='application/json')
    assert response.status_code == 200, response.content
    return value


def page_id(project, section, name):
    '''The ID of the page of *section* named *name*.'''
    index = project.values.get(snapshot=None, attribute__uri=f'{BASE_URI}domain/{section}/name', text=name).set_prefix
    return project.values.get(snapshot=None, attribute__uri=f'{BASE_URI}domain/{section}/id', set_prefix='',
                              set_index=int(index))


def test_the_documentation_changes_and_nothing_else(scene, client):
    documentation, bystanders = scene
    before = {name: fingerprint(*where) for name, where in bystanders.items()}
    documentation_before = fingerprint(documentation)

    # The preview and the export read and write: checks, payload, citation data
    assert export(documentation)['messages'] == []
    # The interview renames a page: the relations to it follow (#101)
    put(client, documentation, 'formulation/name', 'Smith ODE', set_prefix='16', set_index=0)
    # A tab gets another item: its links follow (#186)
    smith_to_logistic = page_id(documentation, 'formulation', 'Smith to logistic growth assumption')
    put(client, documentation, 'formulation/id', 'not found', external_id='', set_prefix='',
        set_index=smith_to_logistic.set_index)
    # A tab is deleted: the answers that refer to its item go with it
    exponential = page_id(documentation, 'formulation', 'Smith to exponential growth assumption')
    for value in documentation.values.filter(snapshot=None, set_prefix='', set_index=exponential.set_index,
                                             attribute__uri__in=[f'{BASE_URI}domain/formulation',
                                                                 f'{BASE_URI}domain/formulation/id']):
        value.delete()
    # A copied tab gets IDs of its own
    give_copies_their_ids(documentation.pk)
    # After an export: the new items' IDs replace the own and the Wikidata IDs
    smith = page_id(documentation, 'model', 'Smith growth model')
    replace_ids(documentation, {
        'smith': {'label': 'Smith growth model', 'description': 'food-limited logistic growth model',
                  'old_id': smith.external_id, 'new_qid': 'Q90000001', 'user_ids': [smith.external_id]},
        'size': {'label': 'population size', 'description': 'number of inhabitants of a given place',
                 'old_id': 'wikidata:Q1613416', 'new_qid': 'Q90000002', 'user_ids': []}})

    # The documentation did change (the test would prove nothing otherwise) ...
    after = fingerprint(documentation)
    assert after != documentation_before
    texts = {row[5] for row in after}
    assert 'Smith ODE (ordinary differential equation describing the Smith growth) [project]' in texts
    assert not documentation.values.filter(snapshot=None, external_id=exponential.external_id).exists()
    assert documentation.values.filter(snapshot=None, external_id='mardi:Q90000002').exists()
    # ... and none of the bystanders
    assert {name: fingerprint(*where) for name, where in bystanders.items()} == before


def test_an_answer_of_a_foreign_catalog_is_left_to_rdmo(scene, client):
    '''Saved through the interview: MaRDMO neither validates, renames, gives IDs nor fills in anything.'''
    documentation, bystanders = scene
    foreign, _ = bystanders['foreign']
    others = {name: fingerprint(*where) for name, where in bystanders.items() if name != 'foreign'}
    documentation_before = fingerprint(documentation)
    rest = [row for row in fingerprint(foreign) if not (row[0].endswith('/formulation/name') and row[1] == '16')]

    saved = put(client, foreign, 'formulation/name', 'Smith ODE', set_prefix='16', set_index=0)
    tab = page_id(foreign, 'formulation', 'Smith to logistic growth assumption')
    put(client, foreign, 'formulation/id', 'not found', external_id='', set_prefix='', set_index=tab.set_index)

    changed = [row for row in fingerprint(foreign)
               if not (row[0].endswith('/formulation/name') and row[1] == '16')
               and not (row[0].endswith('/formulation/id') and row[2] == tab.set_index)]
    assert changed == [row for row in rest if not (row[0].endswith('/formulation/id') and row[2] == tab.set_index)]
    # The ID stays as RDMO saved it: no user: ID from MaRDMO
    assert foreign.values.get(pk=tab.pk).external_id == ''
    assert foreign.values.get(pk=saved.pk).text == 'Smith ODE'
    assert fingerprint(documentation) == documentation_before
    assert {name: fingerprint(*where) for name, where in bystanders.items() if name != 'foreign'} == others
