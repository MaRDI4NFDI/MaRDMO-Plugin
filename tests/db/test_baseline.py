'''The baseline of the MaRDI Portal items a project loaded (#241, step 2), as answers of the project (#350).

Selecting a portal item (the recordings of tests/db/test_hydration.py) records,
for every page the fill-in filled from the portal, the answers MaRDMO wrote.
Selecting again replaces them; MaRDMO's own later writes keep them current;
a page that gets another item, or is deleted, loses them; the user's answers
are never part of them.  They are answers of the hidden attribute of the
baseline, one per page: snapshots and copies carry them, deleting the
project deletes them, and deleting a project's row works without MaRDMO
(nothing refers to it).  Nothing else changes: the export is the same
(tests/db/test_export.py).
'''
import json

import pytest
from django.db import connection
from rdmo.domain.models import Attribute
from rdmo.projects.models import Snapshot, Value
from rdmo.projects.utils import copy_project

from MaRDMO.core.constants import BASE_URI
from MaRDMO.project.baseline import ATTRIBUTE, Baseline, baseline_of, loaded_rows, page_answers
from MaRDMO.project.writes import value_editor
from tests.db.conftest import answer, save, select
from tests.db.test_hydration import CASES, PAGES


def selected(project, portal, name):
    portal(name)
    catalog, qkey, page, external_id, label, description = CASES[name]
    documentation = project(catalog)
    select(documentation, qkey, page, external_id, f'{label} ({description}) [{external_id.split(":")[0]}]')
    return documentation


def baselines(documentation, snapshot=None):
    '''The recorded baselines of the project: ``{(section, page): Baseline}``.'''
    found = {}
    for entry in Value.objects.filter(project=documentation, snapshot=snapshot, attribute__uri=ATTRIBUTE):
        _, section, page = entry.external_id.split(':')
        found[(section, int(page))] = Baseline.loads(entry.text)
    return found


def recorded(baseline):
    return sorted(baseline.answers)


def current(documentation, section, page):
    return sorted((value.attribute.uri, value.set_prefix, value.set_index, value.collection_index, value.text or '',
                   value.option.uri if value.option else '', value.external_id or '')
                  for value in page_answers(documentation, section, page))


def model_page(documentation):
    [(page, baseline)] = [(page, baseline) for (section, page), baseline in baselines(documentation).items()
                          if section == 'model']
    return page, baseline


@pytest.mark.parametrize('name', ['si_model', 'thomas_algorithm', 'publication'])
def test_every_portal_page_the_selection_fills_gets_its_baseline(project, portal, name):
    documentation = selected(project, portal, name)
    found = baselines(documentation)
    expected = {(section, identifier) for section, identifiers in PAGES[name].items() for identifier in identifiers
                if identifier.startswith('mardi:')}
    assert {(section, f'mardi:{baseline.qid}') for (section, _), baseline in found.items()} == expected
    for (section, page), baseline in found.items():
        assert recorded(baseline) == current(documentation, section, page), (section, page)
        assert baseline_of(documentation, section, page) == baseline
        assert not baseline.curate
    # One answer per page, each at a place of its own (RDMO's import tells answers apart by their place)
    places = Value.objects.filter(project=documentation, attribute__uri=ATTRIBUTE).values_list(
        'set_prefix', 'set_index', 'collection_index')
    assert len(set(places)) == len(places) == len(found)


def test_a_wikidata_item_has_no_baseline(project, portal):
    assert not baselines(selected(project, portal, 'wikidata_quantity'))


def test_selecting_again_replaces_the_baseline(project, portal):
    documentation = selected(project, portal, 'si_model')
    before = {key: recorded(baseline) for key, baseline in baselines(documentation).items()}
    count = Value.objects.filter(project=documentation, attribute__uri=ATTRIBUTE).count()
    catalog, qkey, page, external_id, label, description = CASES['si_model']
    select(documentation, qkey, page, external_id, f'{label} ({description}) [mardi]')
    assert {key: recorded(baseline) for key, baseline in baselines(documentation).items()} == before
    assert Value.objects.filter(project=documentation, attribute__uri=ATTRIBUTE).count() == count


def test_the_users_answer_is_not_part_of_the_baseline(project, portal):
    documentation = selected(project, portal, 'si_model')
    page, before = model_page(documentation)
    # An alias the user adds on the portal item's page, as the interview saves it (no internal write)
    Value.objects.create(project=documentation, attribute=answer('model/alias').attribute, text='alias of the user',
                         set_prefix=str(page), set_index=0, collection_index=0)
    assert model_page(documentation) == (page, before)


def test_mardmos_own_later_write_is_part_of_the_baseline(project, portal):
    documentation = selected(project, portal, 'si_model')
    page, _ = model_page(documentation)
    value_editor(project=documentation, uri=f'{BASE_URI}domain/model/description',
                 info={'text': 'written by MaRDMO later', 'set_prefix': str(page), 'set_index': 0})
    _, baseline = model_page(documentation)
    texts = [entry[4] for entry in baseline.answers if entry[0] == f'{BASE_URI}domain/model/description']
    assert texts == ['written by MaRDMO later']
    assert recorded(baseline) == current(documentation, 'model', page)


def test_a_page_switched_to_another_item_loses_its_baseline(project, portal):
    documentation = selected(project, portal, 'si_model')
    page, _ = model_page(documentation)
    identifier = documentation.values.get(attribute__uri=f'{BASE_URI}domain/model/id', set_prefix='',
                                          set_index=page)
    # A portal item used as a template: the page becomes a new item
    type(identifier).objects.filter(pk=identifier.pk).update(external_id='user:a-new-item', text='new item')
    assert baseline_of(documentation, 'model', page) is None
    from rdmo.projects.signals import value_updated
    value_updated.send(sender=Value, instance=documentation.values.get(pk=identifier.pk))
    assert ('model', page) not in baselines(documentation)


def test_a_deleted_page_loses_its_baseline_and_a_deleted_project_all(project, portal):
    documentation = selected(project, portal, 'si_model')
    page, _ = model_page(documentation)
    page_answers(documentation, 'model', page).delete()
    assert ('model', page) not in baselines(documentation)
    assert baselines(documentation)
    documentation.delete()
    assert not Value.objects.filter(attribute__uri=ATTRIBUTE).exists()


def test_an_rdmo_without_mardmo_can_delete_the_project(project, portal):
    '''Nothing refers to the project but its own answers: deleting its row as RDMO alone would works (#350).'''
    documentation = selected(project, portal, 'si_model')
    assert baselines(documentation)
    with connection.cursor() as cursor:
        # What an RDMO without MaRDMO deletes: the project's answers (RDMO's own cascade), then the project
        cursor.execute('DELETE FROM projects_value WHERE project_id = %s', [documentation.pk])
        cursor.execute('DELETE FROM projects_membership WHERE project_id = %s', [documentation.pk])
        cursor.execute('DELETE FROM projects_project WHERE id = %s', [documentation.pk])
    assert not Value.objects.filter(attribute__uri=ATTRIBUTE).exists()


def test_snapshots_and_copies_carry_the_baseline(project, portal):
    documentation = selected(project, portal, 'si_model')
    before = baselines(documentation)
    snapshot = Snapshot.objects.create(project=documentation, title='before')
    assert baselines(documentation, snapshot) == before
    # Another page switch, then the rollback: the baseline is back
    Value.objects.filter(project=documentation, snapshot=None, attribute__uri=ATTRIBUTE).delete()
    snapshot.rollback()
    assert baselines(documentation) == before
    copy = copy_project(documentation, documentation.site, [])
    assert baselines(copy) == before
    for (section, page), baseline in before.items():
        assert baseline_of(copy, section, page) == baseline


def test_a_baseline_that_cannot_be_read_counts_as_none(project, portal):
    documentation = selected(project, portal, 'si_model')
    page, _ = model_page(documentation)
    Value.objects.filter(project=documentation, attribute__uri=ATTRIBUTE,
                         external_id=f'baseline:model:{page}').update(text='{not json')
    assert baseline_of(documentation, 'model', page) is None
    assert Baseline.loads(json.dumps({'answers': []})) is None


def test_a_baseline_of_another_shape_counts_as_none(project, portal):
    # Valid JSON from RDMO's import or API that MaRDMO did not write: no reader breaks on it
    documentation = selected(project, portal, 'si_model')
    page, _ = model_page(documentation)
    Value.objects.filter(project=documentation, attribute__uri=ATTRIBUTE,
                         external_id=f'baseline:model:{page}').update(
        text=json.dumps({'qid': 'Q6675167', 'answers': [['some text']]}))
    assert baseline_of(documentation, 'model', page) is None
    assert loaded_rows(documentation, 'model', page) is None


ANSWER = ['attribute', '0|1', 0, 0, 'text', '', '']


@pytest.mark.parametrize('data', [
    None, [], {}, 'Q42',
    {'qid': 'Q42'},
    {'qid': 42, 'answers': []},
    {'qid': 'mardi:Q42', 'answers': []},
    {'qid': 'Q42', 'answers': None},
    {'qid': 'Q42', 'answers': {}},
    {'qid': 'Q42', 'answers': [['incomplete']]},
    {'qid': 'Q42', 'answers': [ANSWER + ['eighth']]},
    {'qid': 'Q42', 'answers': ['attribute']},
    {'qid': 'Q42', 'answers': [['attribute', 123, 0, 0, 'text', '', '']]},
    {'qid': 'Q42', 'answers': [['attribute', '0|invalid', 0, 0, 'text', '', '']]},
    {'qid': 'Q42', 'answers': [['attribute', '0|', 0, 0, 'text', '', '']]},
    {'qid': 'Q42', 'answers': [['attribute', '', '0', 0, 'text', '', '']]},
    {'qid': 'Q42', 'answers': [['attribute', '', 0, True, 'text', '', '']]},
    {'qid': 'Q42', 'answers': [['attribute', '', 0, 0, ['text'], '', '']]},
    {'qid': 'Q42', 'answers': [['attribute', '', 0, 0, 'text', None, '']]},
    {'qid': 'Q42', 'answers': [], 'curate': 'false'},
])
def test_a_baseline_of_another_shape_cannot_be_read(data):
    assert Baseline.loads(json.dumps(data)) is None


@pytest.mark.parametrize('curate', [False, True])
def test_a_baseline_reads_back_as_written(curate):
    baseline = Baseline(qid='Q42', answers=[tuple(ANSWER), ('attribute', '', 3, 1, '', 'option', 'mardi:Q1')],
                        curate=curate)
    assert Baseline.loads(baseline.dumps()) == baseline
    assert Baseline.loads(json.dumps({'qid': 'Q42', 'answers': []})) == Baseline(qid='Q42')


def test_a_project_without_baseline_has_none(project):
    documentation = project('mardmo-model-catalog')
    save(documentation, answer('model', 'MM1'), answer('model/id', 'x', external_id='mardi:Q6675167'))
    assert baseline_of(documentation, 'model', 0) is None


# --- Without the attribute (the questionnaire of MaRDMO 0.8.1 is not imported), or with a database error

def test_without_the_attribute_the_fill_in_works_without_baseline(project, portal, monkeypatch, caplog):
    from MaRDMO.project import records
    monkeypatch.setattr(records, '_LOGGED', set())
    Attribute.objects.filter(uri=ATTRIBUTE).delete()
    documentation = selected(project, portal, 'si_model')
    assert page_answers(documentation, 'model', 0).filter(attribute__uri=f'{BASE_URI}domain/model/name').exists()
    assert not Value.objects.filter(project=documentation, attribute__uri=ATTRIBUTE).exists()
    assert len([record for record in caplog.records if ATTRIBUTE in record.getMessage()]) == 1


def test_with_a_database_error_the_fill_in_works_without_baseline(project, portal, monkeypatch, caplog):
    from MaRDMO.project import baseline as module
    from MaRDMO.project import records

    def broken(*args):
        # A real database error (on PostgreSQL it spoils the transaction, hence the savepoint)
        with connection.cursor() as cursor:
            cursor.execute('SELECT * FROM mardmo_no_such_table')
    monkeypatch.setattr(module, 'record', broken)
    monkeypatch.setattr(records, '_LOGGED', set())
    documentation = selected(project, portal, 'si_model')
    # The pages are filled all the same, and the project can still be read
    assert page_answers(documentation, 'model', 0).filter(attribute__uri=f'{BASE_URI}domain/model/name').exists()
    assert documentation.values.count() > 0
    assert not baselines(documentation)
    assert len([record for record in caplog.records if 'could not record' in record.getMessage()]) == 1


def test_the_check_warns_without_the_attribute(db):
    from MaRDMO.checks import check_baseline_attribute
    assert check_baseline_attribute() == []
    Attribute.objects.filter(uri=ATTRIBUTE).delete()
    [warning] = check_baseline_attribute()
    assert warning.id == 'MaRDMO.W003' and ATTRIBUTE in warning.msg


def test_the_check_warns_when_the_import_is_not_listed(settings):
    from MaRDMO.checks import check_document_import
    entry = ('mardmo-document', 'MaRDMO document (JSON)', 'MaRDMO.documents.DocumentImport')
    settings.PROJECT_IMPORTS = [entry]
    settings.PROJECT_IMPORTS_LIST = ['mardmo-document']
    assert check_document_import() == []
    settings.PROJECT_IMPORTS_LIST = []
    [warning] = check_document_import()
    assert warning.id == 'MaRDMO.W004' and "['mardmo-document']" in warning.hint
    # Without the import nothing is missing
    settings.PROJECT_IMPORTS = []
    assert check_document_import() == []


def test_the_check_warns_while_the_tables_of_0_8_0_are_there(db):
    from MaRDMO.checks import check_old_tables
    assert check_old_tables() == []
    with connection.cursor() as cursor:
        cursor.execute('CREATE TABLE mardmo_portal_item (id integer PRIMARY KEY)')
    try:
        [warning] = check_old_tables()
        assert warning.id == 'MaRDMO.W002' and 'mardmo_portal_item' in warning.msg and 'DROP TABLE' in warning.hint
    finally:
        with connection.cursor() as cursor:
            cursor.execute('DROP TABLE mardmo_portal_item')


def test_the_checks_say_nothing_without_a_database(db, monkeypatch):
    from django.db import OperationalError
    from MaRDMO import checks

    def unreachable(*args, **kwargs):
        raise OperationalError('no database')
    monkeypatch.setattr(connection.introspection, 'table_names', unreachable)
    assert checks.check_old_tables() == []
    monkeypatch.setattr(Attribute.objects, 'filter', unreachable)
    assert checks.check_baseline_attribute() == []
