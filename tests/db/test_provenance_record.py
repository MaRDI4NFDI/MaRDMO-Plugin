'''The provenance of imported answers, kept per page of the project (#359).

A document with a provenance block is written into a project
(:func:`~MaRDMO.services.write`): each page with claims gets a record
(:mod:`MaRDMO.project.provenance`), and reading the project
(:func:`~MaRDMO.services.read`) gives the block back with the claims whose
answers still have their value at the import, in the project's IDs.  The
record follows the page as the baseline does: deleting or switching the page
drops it; snapshots, copies and RDMO's export and import of the project
carry it.
'''
import xml.etree.ElementTree as ET

import jsonschema
import pytest
from rdmo.core.xml import get_ns_map
from rdmo.domain.models import Attribute
from rdmo.options.models import Option
from rdmo.projects.imports import XMLImport
from rdmo.projects.models import Snapshot, Value
from rdmo.projects.renderers import XMLRenderer
from rdmo.projects.serializers.exports import ProjectSerializer
from rdmo.projects.signals import value_updated
from rdmo.projects.imports.copy import copy_project

from MaRDMO import services
from MaRDMO.core.constants import BASE_URI
from MaRDMO.exchange.document import check_document
from MaRDMO.exchange.provenance import PROVENANCE
from MaRDMO.exchange.schema import json_schema
from MaRDMO.project import provenance as store
from MaRDMO.project import records
from MaRDMO.project.provenance import ATTRIBUTE, Provenance, provenance_of
from tests.db.test_exchange import handwritten

CLAIMS = [
    {'item': 'model', 'key': 'name', 'basis': 'stated',
     'evidence': {'page': 1, 'locator': 'Section 2', 'quote': 'the logistic model'}, 'verified': True},
    {'item': 'model', 'key': 'model-to-formula', 'row': 1, 'basis': 'inferred', 'reason': 'solved'},
    {'item': 'equation', 'key': 'symbols', 'row': 2, 'basis': 'stated', 'evidence': {'locator': 'Eq. (1)'}},
    {'item': 'equation', 'key': 'defining-formulas', 'basis': 'stated', 'evidence': {'page': 2, 'locator': 'Eq. (1)'}},
]


def document(claims=CLAIMS):
    return {**handwritten(), PROVENANCE: {'producer': {'name': 'test', 'version': '1', 'guide': '0.5.0'},
                                          'date': '2026-12-23T18:30:00Z', 'claims': claims}}


def written(project, claims=CLAIMS):
    '''A project of the model catalog with the handwritten document and *claims*, and its renamed IDs.'''
    documentation = project('mardmo-model-catalog')
    renamed = services.write(documentation, document(claims), fill=False)
    return documentation, renamed


def entries(documentation, snapshot=None):
    return sorted(Value.objects.filter(project=documentation, snapshot=snapshot, attribute__uri=ATTRIBUTE)
                  .values_list('external_id', flat=True))


def claims_of(documentation):
    return services.read(documentation).get(PROVENANCE, {}).get('claims', [])


def own(claims, renamed):
    '''*claims* with the project's IDs of their items.'''
    return [{**claim, 'item': renamed.get(claim['item'], claim['item'])} for claim in claims]


def test_the_claims_come_back_with_the_ids_of_the_project(project):
    documentation, renamed = written(project)
    assert entries(documentation) == ['provenance:formulation:0', 'provenance:model:0']
    read = services.read(documentation)
    jsonschema.validate(read, json_schema(documentation.catalog))
    assert check_document(read, documentation.catalog) == []
    assert read[PROVENANCE]['producer'] == {'name': 'test', 'version': '1', 'guide': '0.5.0'}
    assert read[PROVENANCE]['date'] == '2026-12-23T18:30:00Z'
    assert read[PROVENANCE]['claims'] == own(CLAIMS, renamed)


def test_a_record_holds_the_value_at_the_import_and_the_item_as_guard(project):
    documentation, renamed = written(project)
    record = provenance_of(documentation, 'model', 0)
    assert record.item == renamed['model']
    assert [claim['value'] for claim in record.claims] == [
        'logistic growth model',
        {'relation': 'contains-governing-equation', 'items': [{'id': renamed['equation']}]}]


def test_a_document_without_provenance_leaves_no_record(project):
    documentation = project('mardmo-model-catalog')
    services.write(documentation, handwritten(), fill=False)
    assert entries(documentation) == []
    assert PROVENANCE not in services.read(documentation)


def test_claims_that_name_no_answer_are_not_kept(project):
    documentation, renamed = written(project, [
        {'item': 'nowhere', 'key': 'name', 'basis': 'external'},
        {'item': 'model', 'key': 'colour', 'basis': 'external'},
        {'item': 'capacity', 'key': 'defining-formulas', 'basis': 'external'},
        {'item': 'equation', 'key': 'symbols', 'row': 3, 'basis': 'external'},
        {'item': 'capacity', 'key': 'id', 'basis': 'external'},
    ])
    assert entries(documentation) == ['provenance:quantity:0']
    assert claims_of(documentation) == [{'item': renamed['capacity'], 'key': 'id', 'basis': 'external'}]


def answer(documentation, uri, **where):
    return documentation.values.get(snapshot=None, attribute__uri=f'{BASE_URI}domain/{uri}', **where)


def test_an_answer_the_user_changed_loses_its_claim(project):
    documentation, renamed = written(project)
    name = answer(documentation, 'model/name')
    name.text = 'my own name'
    name.save()
    assert claims_of(documentation) == own(CLAIMS[1:], renamed)
    # Changed back, the claim holds again
    name.text = 'logistic growth model'
    name.save()
    assert claims_of(documentation) == own(CLAIMS, renamed)


def test_the_texts_mardmo_gives_the_items_change_nothing(project):
    documentation, renamed = written(project)
    documentation.values.filter(external_id=renamed['equation']).update(text='renamed by the fill-in [project]')
    assert claims_of(documentation) == own(CLAIMS, renamed)


def elements(documentation, row):
    return documentation.values.filter(snapshot=None, set_prefix='0|0|0', set_index=row,
                                       attribute__uri__startswith=f'{BASE_URI}domain/formulation/element/')


def test_a_deleted_row_does_not_shift_the_claims_of_the_others(project):
    documentation, renamed = written(project)
    # The first element of the formulation goes, the second takes its place: the claim follows it
    elements(documentation, 0).delete()
    elements(documentation, 1).update(set_index=0)
    assert claims_of(documentation) == own([*CLAIMS[:2], {**CLAIMS[2], 'row': 1}, CLAIMS[3]], renamed)


def test_a_changed_row_loses_its_claim(project):
    documentation, renamed = written(project)
    relation = answer(documentation, 'model/formulation-relation', set_prefix='0|0', set_index=0)
    relation.option = Option.objects.get(uri__endswith='/contains-initial-condition')
    relation.save()
    assert claims_of(documentation) == own([CLAIMS[0], *CLAIMS[2:]], renamed)


def test_a_deleted_page_loses_its_record(project):
    documentation, renamed = written(project)
    answer(documentation, 'model/id', set_prefix='', set_index=0).delete()
    assert entries(documentation) == ['provenance:formulation:0']
    assert [claim['item'] for claim in claims_of(documentation)] == [renamed['equation']] * 2


def test_a_page_switched_to_another_item_loses_its_record(project):
    documentation, renamed = written(project)
    identifier = answer(documentation, 'model/id', set_prefix='', set_index=0)
    Value.objects.filter(pk=identifier.pk).update(external_id='user:another-item')
    # Before the router hears of it, the guard holds the claims back
    assert provenance_of(documentation, 'model', 0) is None
    value_updated.send(sender=Value, instance=documentation.values.get(pk=identifier.pk))
    assert entries(documentation) == ['provenance:formulation:0']


def test_the_same_item_again_keeps_the_record(project):
    documentation, renamed = written(project)
    identifier = answer(documentation, 'model/id', set_prefix='', set_index=0)
    value_updated.send(sender=Value, instance=identifier)
    assert entries(documentation) == ['provenance:formulation:0', 'provenance:model:0']


def test_snapshots_and_copies_carry_the_record(project):
    documentation, renamed = written(project)
    before = claims_of(documentation)
    snapshot = Snapshot.objects.create(project=documentation, title='before')
    assert entries(documentation, snapshot) == entries(documentation)
    Value.objects.filter(project=documentation, snapshot=None, attribute__uri=ATTRIBUTE).delete()
    assert claims_of(documentation) == []
    snapshot.rollback()
    assert claims_of(documentation) == before
    copy = copy_project(documentation, documentation.site, [])
    assert claims_of(copy) == before


def test_rdmos_export_and_import_of_the_project_carry_the_record(project):
    documentation, renamed = written(project)
    root = ET.fromstring(XMLRenderer().render(ProjectSerializer(documentation).data))
    importer = XMLImport('xml', 'xml', 'rdmo.projects.imports.XMLImport')
    importer.ns_map = get_ns_map(root)
    imported = project('mardmo-model-catalog')
    for node in root.find('values').findall('value'):
        value = importer.get_value(node)
        value.project = imported
        value.save()
    assert claims_of(imported) == claims_of(documentation) == own(CLAIMS, renamed)


@pytest.mark.parametrize('text', ['', 'no json', '[]', '{"item": "", "producer": {}, "date": "", "claims": []}',
                                  '{"item": "user:a", "producer": {}, "date": "", "claims": [{"key": 1}]}'])
def test_a_record_of_another_shape_counts_as_none(text):
    assert Provenance.loads(text) is None


def test_a_record_reads_back_as_written():
    record = Provenance('user:a', {'name': 'x', 'version': '1'}, '2026-12-23T18:30',
                        [{'key': 'name', 'basis': 'external', 'value': 'a'}])
    assert Provenance.loads(record.dumps()) == record


def test_a_block_of_another_form_is_not_read(project):
    documentation, renamed = written(project)
    entry = store.STORE.entry(documentation.pk, 'model', 0)
    record = Provenance.loads(entry.text)
    record.producer = {'name': ''}
    entry.text = record.dumps()
    entry.save()
    # The formulation's record would do, but the block takes the first page's producer: no block at all
    assert PROVENANCE not in services.read(documentation)


def test_without_the_attribute_nothing_is_recorded(project, monkeypatch, caplog):
    monkeypatch.setattr(records, '_LOGGED', set())
    Attribute.objects.filter(uri=ATTRIBUTE).delete()
    documentation, renamed = written(project)
    assert entries(documentation) == []
    assert PROVENANCE not in services.read(documentation)
    assert [record.getMessage() for record in caplog.records if ATTRIBUTE in record.getMessage()] == [
        f'MaRDMO does not record where the imported answers come from: the attribute {ATTRIBUTE} is missing '
        '(import the questionnaire of this MaRDMO version).']


def test_the_check_warns_without_the_attribute(db):
    from MaRDMO.checks import check_provenance_attribute
    assert check_provenance_attribute() == []
    Attribute.objects.filter(uri=ATTRIBUTE).delete()
    [warning] = check_provenance_attribute()
    assert warning.id == 'MaRDMO.W005' and ATTRIBUTE in warning.msg
