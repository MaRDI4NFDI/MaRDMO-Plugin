'''The QUDT IDs of quantities and quantity kinds: a question for each, shown only for its kind (#440).

Filled in, an ID goes to its own question, also one that does not fit the
item's kind (the portal has some); only the kind's question is read.
Choosing the other kind removes the ID of the one before.  The answers of the
one question of earlier versions are moved, with the baselines; a document
keeps both as one list, ``references``.
'''
import json
from io import StringIO

import pytest
from django.core.management import call_command
from django.urls import reverse
from rdmo.domain.models import Attribute
from rdmo.options.models import Option
from rdmo.projects.models import Membership, Snapshot, Value
from rdmo.projects.signals import value_updated

from MaRDMO.checks import check_moved_answers
from MaRDMO.core.constants import BASE_URI
from MaRDMO.exchange.document import DocumentError, check_document, read_document, write_document
from MaRDMO.model.entities import QuantityOrQuantityKind
from MaRDMO.project.baseline import ATTRIBUTE, baseline_of, lock
from MaRDMO.project.moved import move_all, moved_baseline
from tests.db.conftest import answer, save, select
from tests.db.test_approximation_assumptions import own_page, preview_answers
from tests.db.test_baseline import selected
from tests.db.test_curation_export import curate, edits, run, si_model  # noqa: F401
from tests.db.test_export import imported
from tests.db.test_protection import put, request
from tests.db.test_rows_of_portal_pages import offline, portal_items  # noqa: F401

OLD, KIND, CONSTANT = (f'{BASE_URI}domain/quantity/{name}' for name in
                       ('reference', 'reference-quantity-kind', 'reference-quantity'))
QUDT = {KIND: f'{BASE_URI}options/mathmoddb/qudt-quantitykind-id', CONSTANT: f'{BASE_URI}options/mathmoddb/qudt-constant-id'}
CATALOG = 'mardmo-model-catalog'


def old(option, text, page=0, index=0, **fields):
    '''An answer of the question of earlier versions.'''
    return answer('quantity/reference', text, option=f'mathmoddb/{option}', set_prefix=str(page),
                  collection_index=index, **fields)


def kind_answer(name, page=0):
    return answer('quantity/is-quantity-or-quantity-kind', option=f'mathmoddb/{name}', set_index=page)


def references(documentation, snapshot=None):
    '''``{(question, page): ID}`` of the project.'''
    values = Value.objects.filter(project=documentation, snapshot=snapshot, attribute__uri__in=(OLD, KIND, CONSTANT))
    return {(value.attribute.uri, int(value.set_prefix)): value.text for value in values}


def choose(documentation, name, page=0):
    '''The user chooses the kind *name* in the interview.'''
    value = documentation.values.get(attribute__uri__endswith='/is-quantity-or-quantity-kind', snapshot=None,
                                     set_index=page)
    value.option = Option.objects.get(uri=f'{BASE_URI}options/mathmoddb/{name}')
    value.save()
    value_updated.send(sender=Value, instance=value)


# --- Filled in

@pytest.mark.parametrize('qclass', ['Quantity', 'QuantityKind', None])
def test_a_loaded_id_goes_to_its_own_question_and_only_the_kinds_is_read(project, portal_items, offline, qclass):  # noqa: F811
    loaded = {0: [QUDT[KIND], 'ElectricPotential'], 1: [QUDT[CONSTANT], 'ElementaryCharge']}
    portal_items['mardi:Q910'] = QuantityOrQuantityKind(qclass=qclass, reference=loaded)
    documentation = project(CATALOG)
    select(documentation, 'model', 'Quantity', 'mardi:Q910', 'electric potential')
    assert references(documentation) == {(KIND, 0): 'ElectricPotential', (CONSTANT, 0): 'ElementaryCharge'}
    assert set(documentation.values.filter(attribute__uri__in=(KIND, CONSTANT))
               .values_list('collection_index', flat=True)) == {0}
    [quantity] = preview_answers(documentation)['quantity'].values()
    read = [key for key in ('referenceQuantityKind', 'referenceQuantity') if quantity.get(key)]
    assert read == {'Quantity': ['referenceQuantity'], 'QuantityKind': ['referenceQuantityKind'],
                    None: ['referenceQuantityKind', 'referenceQuantity']}[qclass]


# --- Another kind

@pytest.mark.parametrize('before, after, left', [('quantity-kind', 'quantity', CONSTANT),
                                                 ('quantity', 'quantity-kind', KIND)])
def test_choosing_the_other_kind_removes_the_id_of_the_one_before(project, before, after, left):
    documentation = project(CATALOG)
    for page in (0, 1):
        save(documentation, kind_answer(before, page),
             answer('quantity/reference-quantity-kind', 'Mass', option='mathmoddb/qudt-quantitykind-id', set_prefix=str(page)),
             answer('quantity/reference-quantity', 'Planck', option='mathmoddb/qudt-constant-id', set_prefix=str(page)))
    choose(documentation, after)
    assert {key for key in references(documentation) if key[1] == 0} == {(left, 0)}
    assert {key for key in references(documentation) if key[1] == 1} == {(KIND, 1), (CONSTANT, 1)}


def test_the_id_of_a_curated_tab_leaves_the_portal_too_and_comes_back_with_the_baseline(
        si_model, client, django_user_model):  # noqa: F811
    documentation, _ = si_model
    user = django_user_model.objects.create_user('owner', password='owner')
    Membership.objects.create(project=documentation, user=user, role='owner')
    client.force_login(user)
    (_, page), text = next(item for item in sorted(references(documentation).items()) if item[0][0] == KIND)
    curate(documentation, 'quantity', page, True)
    value = documentation.values.get(attribute__uri__endswith='/is-quantity-or-quantity-kind', set_index=page)
    quantity = Option.objects.get(uri=f'{BASE_URI}options/mathmoddb/quantity')
    assert put(client, documentation, value, option=quantity.pk).status_code == 200
    assert (KIND, page) not in references(documentation)
    gate = run(documentation)
    assert gate.clear, gate.problems
    assert [(edit['method'], edit['old']) for edit in edits(gate) if 'QUDT' in edit['old']] == [
        ('delete', f'QUDT quantity kind ID: {text}')]
    response = request(client.post, reverse('mardmo_stop_curating', args=[documentation.pk, 'quantity', page]),
                       {'restore': '1'})
    assert response.status_code == 200, response.content
    assert references(documentation)[(KIND, page)] == text


# --- Projects of earlier versions

@pytest.mark.parametrize('name', ['mendez_2022', 'chowdhury_2020'])
def test_an_imported_project_has_its_ids_at_the_new_questions(project, name):
    documentation = imported(project, name)
    found = references(documentation)
    assert found and not [key for key in found if key[0] == OLD]
    for value in documentation.values.filter(attribute__uri__in=(KIND, CONSTANT)):
        assert (value.option.uri, value.collection_index) == (QUDT[value.attribute.uri], 0)


def test_an_imported_answer_replaces_the_one_there(project):
    documentation = project(CATALOG)
    save(documentation, answer('quantity/reference-quantity', 'Before', option='mathmoddb/qudt-constant-id', set_prefix='0'))
    value = old('qudt-constant-id', 'Planck', index=1)
    value.project = documentation
    value.save()
    assert references(documentation) == {(CONSTANT, 0): 'Planck'}


def earlier(documentation):
    '''The project *documentation* as MaRDMO 0.8 left it: the IDs and the baselines at the old question.'''
    for new, (index, uri) in {KIND: (0, OLD), CONSTANT: (1, OLD)}.items():
        documentation.values.filter(attribute__uri=new).update(
            attribute=Attribute.objects.get(uri=uri), collection_index=index)
    for entry in documentation.values.filter(attribute__uri=ATTRIBUTE):
        data = json.loads(entry.text)
        data['answers'] = [[OLD, *row[1:3], 0 if row[0] == KIND else 1, *row[4:]] if row[0] in (KIND, CONSTANT) else row
                           for row in data['answers']]
        Value.objects.filter(pk=entry.pk).update(text=json.dumps(data, ensure_ascii=False))


def test_the_command_moves_the_answers_and_the_baselines(project, portal):
    documentation = selected(project, portal, 'si_model')
    before = {value.pk: (value.attribute.uri, value.collection_index, value.text, value.disabled, value.updated)
              for value in documentation.values.all()}
    pages = [page for (_, page) in references(documentation)]
    assert pages and check_moved_answers() == []
    earlier(documentation)
    assert OLD in {key[0] for key in references(documentation)}
    assert [warning.id for warning in check_moved_answers()] == ['MaRDMO.W008']
    call_command('mardmo_lock', stdout=(out := StringIO()))
    assert f'{len(pages)} answers moved' in out.getvalue()
    after = {value.pk: (value.attribute.uri, value.collection_index, value.text, value.disabled, value.updated)
             for value in documentation.values.all()}
    # The baselines too: the same JSON, so the tabs are locked as before
    assert after == before and check_moved_answers() == []
    assert not [row for page in pages for row in baseline_of(documentation, 'quantity', page).answers if row[0] == OLD]
    call_command('mardmo_lock', stdout=(out := StringIO()))
    assert 'moved' not in out.getvalue()


def test_the_command_moves_snapshots_and_keeps_an_answer_given_since(project):
    documentation = project(CATALOG)
    save(documentation, old('qudt-quantitykind-id', 'Mass', page=0), old('qudt-constant-id', 'Planck', page=1, index=1),
         answer('quantity/reference-quantity', 'Newer', option='mathmoddb/qudt-constant-id', set_prefix='1'))
    snapshot = Snapshot.objects.create(project=documentation, title='before')
    Value.objects.filter(project=documentation, snapshot=snapshot).delete()
    save(documentation, old('qudt-quantitykind-id', 'Length', page=0, snapshot=snapshot))
    move_all()
    assert references(documentation) == {(KIND, 0): 'Mass', (CONSTANT, 1): 'Newer'}
    assert references(documentation, snapshot) == {(KIND, 0): 'Length'}


def test_a_restored_snapshot_is_moved(project):
    documentation = project(CATALOG)
    snapshot = Snapshot.objects.create(project=documentation, title='before')
    save(documentation, old('qudt-quantitykind-id', 'Length', snapshot=snapshot))
    snapshot.rollback()
    assert references(documentation) == {(KIND, 0): 'Length'}


def test_an_imported_baseline_locks_the_moved_answer(project, portal):
    documentation = selected(project, portal, 'si_model')
    page = next(page for (_, page) in references(documentation))
    earlier(documentation)
    for value in documentation.values.filter(attribute__uri__in=(OLD, ATTRIBUTE)):
        value.save()
    documentation.values.update(disabled=False)
    lock(documentation.pk, 'quantity', page)
    assert documentation.values.get(attribute__uri__in=(KIND, CONSTANT), set_prefix=str(page)).disabled


@pytest.mark.parametrize('text', ['', None, f'no JSON "{OLD}"', json.dumps({'answers': [OLD]}), json.dumps([OLD])])
def test_what_is_no_baseline_stays_as_it_is(db, text):
    assert moved_baseline(text) == text


# --- The document

def document(kind, *options):
    answers = {'name': 'alpha', 'references': [{'option': option, 'text': 'Mass'} for option in options]}
    return {'format': 'mardmo-documentation/1', 'catalog': CATALOG,
            'items': [{'id': 'q', 'section': 'quantity', 'answers': {**answers, **({'kind': kind} if kind else {})}}]}


@pytest.mark.parametrize('kind, option, question', [
    ('quantity', 'qudt-constant-id', CONSTANT), ('quantity-kind', 'qudt-quantitykind-id', KIND),
    (None, 'qudt-constant-id', CONSTANT),
])
def test_a_document_has_one_list_and_the_option_says_the_question(project, kind, option, question):
    documentation = project(CATALOG)
    write_document(documentation, document(kind, option))
    assert references(documentation) == {(question, 0): 'Mass'}
    [item] = read_document(documentation)['items']
    assert item['answers'] == document(kind, option)['items'][0]['answers']


@pytest.mark.parametrize('kind, option', [('quantity', 'qudt-quantitykind-id'), ('quantity-kind', 'qudt-constant-id')])
def test_an_id_that_does_not_fit_the_kind_is_reported_and_nothing_written(project, kind, option):
    documentation = project(CATALOG)
    expected = f"item q, references: '{option}' does not fit kind '{kind}'"
    assert check_document(document(kind, 'qudt-constant-id', 'qudt-quantitykind-id'), documentation.catalog) == [expected]
    with pytest.raises(DocumentError):
        write_document(documentation, document(kind, option))
    assert not documentation.values.exists()


def test_an_id_nobody_sees_is_not_in_the_document(project):
    '''The portal's ID of the other kind (see above): the document can be written again.'''
    documentation = project(CATALOG)
    save(documentation, *own_page('quantity', 0, 'user:a', 'alpha'), kind_answer('quantity'),
         answer('quantity/reference-quantity-kind', 'Mass', option='mathmoddb/qudt-quantitykind-id', set_prefix='0'))
    read = read_document(documentation)
    assert 'references' not in read['items'][0]['answers']
    assert check_document(read, documentation.catalog) == []

