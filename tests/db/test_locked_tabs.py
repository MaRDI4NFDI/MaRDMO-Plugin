'''A locked tab of a MaRDI Portal item takes nothing new until the user curates the item (#468).

The SI model selected (tests/db/test_protection.py), its tab locked.  What
counts is the tab the user works on, the same for every kind of item: a
relation to a locked item can be added on the tab of a new one.  Additions an
import brings, or a project of an earlier version has, stay: the user can
remove them, and the export waits until then or until the item is curated.
'''
import json

import pytest
from rdmo.domain.models import Attribute

from MaRDMO import main
from MaRDMO.core.constants import BASE_URI
from MaRDMO.project.baseline import filled_page, recording
from MaRDMO.project.protection import ADD_MESSAGE, added_pages, curate
from MaRDMO.project.writes import value_editor
from tests.db.conftest import answer, save
from tests.db.test_curation_export import owner, si_model  # noqa: F401 (the preview, offline)
from tests.db.test_protection import (  # noqa: F401
    curated,
    interview,
    model_answer,
    put,
    request,
    switch,
    values_url,
)
from tests.support.html import answered, export_button, export_page, preview_page, text


def post(client, documentation, path, **fields):
    data = {'attribute': Attribute.objects.get(uri=f'{BASE_URI}domain/{path}').pk, 'set_prefix': '0', 'set_index': 0,
            'collection_index': 0, 'text': '', 'value_type': 'text', **fields}
    return request(client.post, values_url(documentation), json.dumps(data), content_type='application/json')


# An item of the user's own: selecting it asks the portal nothing
NEW = {'text': 'my item', 'external_id': 'user:mine'}


@pytest.mark.parametrize('path, fields', [
    ('model/model-relatant', {**NEW, 'set_index': 1}),
    ('model/formulation-relatant', {**NEW, 'set_prefix': '0|0', 'set_index': 5}),
    ('model/alias', {'text': 'an alias', 'collection_index': 5}),
    ('model/problem-relatant', {**NEW, 'collection_index': 5}),
    ('model/task-relatant', NEW),
    ('model/model-assumption', NEW),
])
def test_nothing_can_be_added_to_a_locked_tab(interview, path, fields):  # noqa: F811
    documentation, client = interview
    response = post(client, documentation, path, **fields)
    assert response.status_code == 400 and str(ADD_MESSAGE) in response.json()['text']
    switch(client, documentation, True)
    assert post(client, documentation, path, **fields).status_code == 201


def test_an_empty_answer_is_no_way_around(interview):  # noqa: F811
    documentation, client = interview
    response = post(client, documentation, 'model/alias', collection_index=5)
    assert response.status_code == 201
    empty = documentation.values.get(pk=response.json()['id'])
    assert put(client, documentation, empty, text='an alias').status_code == 400
    assert added_pages(documentation) == []


def test_every_kind_of_item_is_locked_a_publication_too(interview):  # noqa: F811
    '''A paper on the portal: to link it to another item, the user curates it as any other item.'''
    documentation, client = interview
    with recording():
        save(documentation, answer('publication', 'P8', set_index=7),
             answer('publication/id', 'a paper', set_index=7, external_id='mardi:Q1'),
             answer('publication/name', 'a paper', set_index=7))
        filled_page(documentation, 'domain/publication', 7, 'mardi:Q1')
    assert post(client, documentation, 'publication/entity-relatant', set_prefix='7', **NEW).status_code == 400
    switch(client, documentation, True, section='publication', page=7)
    assert post(client, documentation, 'publication/entity-relatant', set_prefix='7', **NEW).status_code == 201


def test_a_relation_to_a_locked_item_is_added_on_the_tab_of_a_new_one(interview):  # noqa: F811
    '''A new model of a locked research problem, and a new paper about the locked model.'''
    documentation, client = interview
    save(documentation, answer('model', 'MM2', set_index=1),
         answer('model/id', 'my model', set_index=1, external_id='user:mine'),
         answer('publication', 'P9', set_index=9),
         answer('publication/id', 'my paper', set_index=9, external_id='user:paper'))
    problem = model_answer(documentation, 'problem-relatant')
    assert post(client, documentation, 'model/problem-relatant', set_prefix='1', text=problem.text,
                external_id=problem.external_id).status_code == 201
    assert post(client, documentation, 'publication/entity-relatant', set_prefix='9', text='the locked model',
                external_id='mardi:Q6675167').status_code == 201
    assert added_pages(documentation) == []


def imported(documentation):
    '''What an import, or the interview of an earlier version, added to the locked model.'''
    save(documentation, answer('model/alias', 'an imported alias', set_prefix='0', set_index=0, collection_index=7),
         answer('model/model-relation', option=model_answer(documentation, 'model-relation').option.uri.removeprefix(f'{BASE_URI}options/'),
                set_prefix='0', set_index=3),
         answer('model/model-relatant', 'another model', set_prefix='0', set_index=3, external_id='mardi:Q6675231'))
    return documentation.values.get(text='an imported alias')


def test_an_addition_can_be_removed_but_not_changed(interview):  # noqa: F811
    documentation, client = interview
    alias = imported(documentation)
    assert not alias.disabled
    assert put(client, documentation, alias, text='another alias').status_code == 400
    assert put(client, documentation, alias, text='').status_code == 200
    relatant = documentation.values.get(attribute__uri=f'{BASE_URI}domain/model/model-relatant', set_index=3)
    assert request(client.delete, values_url(documentation, relatant)).status_code == 204
    [page] = added_pages(documentation)
    assert page['added'] == 1


def test_the_additions_of_a_locked_tab_are_listed_by_row(interview):  # noqa: F811
    documentation, client = interview
    imported(documentation)
    [page] = added_pages(documentation)
    assert (page['section'], page['page'], page['added'], page['qid']) == ('model', 0, 3, 'Q6675167')
    relation = model_answer(documentation, 'model-relation').option.text
    assert page['rows'] == ['an imported alias', f'{relation}, another model']
    switch(client, documentation, True)
    assert added_pages(documentation) == []


def test_a_loaded_answer_changed_in_an_earlier_version_counts_too(interview):  # noqa: F811
    '''MaRDMO 0.8.x locked nothing, and posted the change beside the old statement.'''
    documentation, client = interview
    description = model_answer(documentation, 'description')
    type(description).objects.filter(pk=description.pk).update(text='changed in 0.8')
    [page] = added_pages(documentation)
    assert page['rows'] == ['changed in 0.8']
    assert switch(client, documentation, False, restore='1').json()['added'] == 0
    assert model_answer(documentation, 'description').text == description.text


def test_stopping_after_an_addition_asks_and_removes_it(interview):  # noqa: F811
    documentation, client = interview
    switch(client, documentation, True)
    assert post(client, documentation, 'model/alias', text='an alias', collection_index=5).status_code == 201
    response = switch(client, documentation, False)
    assert response.status_code == 409
    assert response.json()['changes'] == [[f'{BASE_URI}domain/model/alias', '0', 0, 5]]
    assert curated(documentation)
    assert switch(client, documentation, False, restore='1').json()['added'] == 0
    assert not documentation.values.filter(text='an alias').exists()


def test_what_mardmo_writes_itself_is_no_addition(interview):  # noqa: F811
    '''MaRDMO's own new answer joins the baseline of a locked tab, also the class of a publication (#224).'''
    documentation, _ = interview
    value_editor(project=documentation, uri=f'{BASE_URI}domain/model/alias',
                 info={'text': 'written by MaRDMO', 'set_prefix': '0', 'set_index': 0, 'collection_index': 5})
    assert added_pages(documentation) == []


# The preview and the export

def test_the_export_waits_for_the_additions(owner, client):  # noqa: F811
    documentation, _ = owner
    imported(documentation)
    curate(documentation, 'model', 0, False)
    html = preview_page(client, documentation)
    assert 'Additions to locked portal items' in text(html) and 'an imported alias' in text(html)
    assert '1 locked portal item with additions' in text(html)
    assert export_button(html) != 'enabled'
    refused = text(answered(export_page(client, documentation, export='export')))
    assert 'Additions to locked portal items' in refused and str(main.ADDITIONS_HINT)[:40] in refused
    assert not any(key.endswith('.export') for key in client.session.keys())

    assert switch(client, documentation, False, restore='1').status_code == 200
    html = preview_page(client, documentation)
    assert 'Additions to locked portal items' not in text(html)
    assert export_button(html) == 'enabled'
