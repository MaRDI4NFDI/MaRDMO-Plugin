'''Records per page of a project (:mod:`MaRDMO.project.records`, #359).

A store of its own, beside the baseline, gets the same storage: one answer
per page, its own external IDs, and the router's calls when a page is
deleted or switched and when MaRDMO itself writes to a page.  The baseline's
behaviour is tested in test_baseline.py.
'''
import pytest
from rdmo.projects.models import Value

from MaRDMO.core.constants import BASE_URI
from MaRDMO.project import records
from MaRDMO.project.baseline import ATTRIBUTE
from MaRDMO.project.writes import value_editor
from tests.db.conftest import answer, save


class Notes(records.PageRecords):
    '''A store that keeps the texts MaRDMO wrote, and goes when its page holds another item.'''

    def forget(self, entry, value, deleted):
        return deleted or value.external_id != 'user:a'

    def follow(self, entry, value, created=False):
        entry.text = f'{entry.text}+{value.text}'
        entry.save()


@pytest.fixture
def notes(monkeypatch):
    monkeypatch.setattr(records, '_STORES', list(records._STORES))
    return Notes(ATTRIBUTE, 'notes', 'notes')


def page(documentation, index, identifier):
    save(documentation, answer('model', f'MM{index + 1}', set_index=index),
         answer('model/id', 'x', external_id=identifier, set_index=index))
    return Value.objects.get(project=documentation, attribute__uri=f'{BASE_URI}domain/model/id', set_index=index)


def test_a_store_keeps_one_answer_per_page(project, notes):
    documentation = project('mardmo-model-catalog')
    assert notes.save(documentation.pk, 'model', 0, 'first')
    assert notes.save(documentation.pk, 'model', 1, 'second')
    assert notes.save(documentation.pk, 'model', 0, 'again')
    entries = notes.entries(documentation.pk).order_by('collection_index')
    assert [(entry.external_id, entry.text, entry.collection_index) for entry in entries] == [
        ('notes:model:0', 'again', 0), ('notes:model:1', 'second', 1)]
    assert notes.entry(documentation.pk, 'model', 2) is None


def test_a_page_with_another_item_or_deleted_loses_its_record(project, notes):
    documentation = project('mardmo-model-catalog')
    kept, switched = page(documentation, 0, 'user:a'), page(documentation, 1, 'user:b')
    notes.save(documentation.pk, 'model', 0, 'a')
    notes.save(documentation.pk, 'model', 1, 'b')
    records.forget_page(kept)
    records.forget_page(switched)
    assert [entry.external_id for entry in notes.entries(documentation.pk)] == ['notes:model:0']
    records.forget_page(kept, deleted=True)
    assert not notes.entries(documentation.pk).exists()


def test_mardmo_s_own_writes_reach_the_record_of_their_page(project, notes):
    documentation = project('mardmo-model-catalog')
    page(documentation, 0, 'user:a')
    notes.save(documentation.pk, 'model', 0, 'start')
    value_editor(project=documentation, uri=f'{BASE_URI}domain/model/description',
                 info={'text': 'written', 'set_index': 0})
    assert notes.entry(documentation.pk, 'model', 0).text == 'start+written'


def test_without_the_attribute_nothing_is_recorded(project, monkeypatch):
    monkeypatch.setattr(records, '_STORES', list(records._STORES))
    monkeypatch.setattr(records, '_LOGGED', set())
    missing = Notes(f'{BASE_URI}domain/mardmo-nothing', 'nothing', 'nothing')
    documentation = project('mardmo-model-catalog')
    assert missing.save(documentation.pk, 'model', 0, 'text') is False
    assert not Value.objects.filter(project=documentation, external_id__startswith='nothing:').exists()
