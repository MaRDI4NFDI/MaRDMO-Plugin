'''The baseline of the MaRDI Portal items a project loaded (#241, step 2).

Selecting a portal item (the recordings of tests/db/test_hydration.py) records,
for every page the fill-in filled from the portal, the answers MaRDMO wrote.
Selecting again replaces them; MaRDMO's own later writes keep them current;
a page that gets another item, or is deleted, loses them; the user's answers
are never part of them.  Nothing else changes: the export is the same
(tests/db/test_export.py).
'''
import pytest
from django.core.management import call_command
from rdmo.projects.models import Value

from MaRDMO.core.constants import BASE_URI
from MaRDMO.models import BaselineAnswer, PortalItem
from MaRDMO.project.baseline import baseline_of, page_answers
from MaRDMO.project.writes import value_editor
from tests.db.conftest import answer, save, select
from tests.db.test_hydration import CASES, PAGES


def selected(project, portal, name):
    portal(name)
    catalog, qkey, page, external_id, label, description = CASES[name]
    documentation = project(catalog)
    select(documentation, qkey, page, external_id, f'{label} ({description}) [{external_id.split(":")[0]}]')
    return documentation


def baseline(item):
    return sorted((answer.attribute, answer.set_prefix, answer.set_index, answer.collection_index, answer.text,
                   answer.option, answer.external_id) for answer in item.answers.all())


def current(documentation, item):
    return sorted((value.attribute.uri, value.set_prefix, value.set_index, value.collection_index, value.text or '',
                   value.option.uri if value.option else '', value.external_id or '')
                  for value in page_answers(documentation, item.section, item.page))


@pytest.mark.parametrize('name', ['si_model', 'thomas_algorithm', 'publication'])
def test_every_portal_page_the_selection_fills_gets_its_baseline(project, portal, name):
    documentation = selected(project, portal, name)
    recorded = {(item.section, f'mardi:{item.qid}') for item in PortalItem.objects.filter(project=documentation)}
    expected = {(section, identifier) for section, identifiers in PAGES[name].items() for identifier in identifiers
                if identifier.startswith('mardi:')}
    assert recorded == expected
    for item in PortalItem.objects.filter(project=documentation):
        assert baseline(item) == current(documentation, item), item
        assert baseline_of(documentation, item.section, item.page) == item
        assert not item.curate


def test_a_wikidata_item_has_no_baseline(project, portal):
    assert not PortalItem.objects.filter(project=selected(project, portal, 'wikidata_quantity')).exists()


def test_selecting_again_replaces_the_baseline(project, portal):
    documentation = selected(project, portal, 'si_model')
    before = {(item.section, item.qid): baseline(item) for item in PortalItem.objects.filter(project=documentation)}
    catalog, qkey, page, external_id, label, description = CASES['si_model']
    select(documentation, qkey, page, external_id, f'{label} ({description}) [mardi]')
    after = {(item.section, item.qid): baseline(item) for item in PortalItem.objects.filter(project=documentation)}
    assert after == before


def test_the_users_answer_is_not_part_of_the_baseline(project, portal):
    documentation = selected(project, portal, 'si_model')
    item = PortalItem.objects.get(project=documentation, section='model')
    before = baseline(item)
    # An alias the user adds on the portal item's page, as the interview saves it (no internal write)
    Value.objects.create(project=documentation, attribute=answer('model/alias').attribute, text='alias of the user',
                         set_prefix=str(item.page), set_index=0, collection_index=0)
    assert baseline(item) == before


def test_mardmos_own_later_write_is_part_of_the_baseline(project, portal):
    documentation = selected(project, portal, 'si_model')
    item = PortalItem.objects.get(project=documentation, section='model')
    value_editor(project=documentation, uri=f'{BASE_URI}domain/model/description',
                 info={'text': 'written by MaRDMO later', 'set_prefix': str(item.page), 'set_index': 0})
    texts = [entry.text for entry in item.answers.filter(attribute=f'{BASE_URI}domain/model/description')]
    assert texts == ['written by MaRDMO later']


def test_a_page_switched_to_another_item_loses_its_baseline(project, portal):
    documentation = selected(project, portal, 'si_model')
    item = PortalItem.objects.get(project=documentation, section='model')
    identifier = documentation.values.get(attribute__uri=f'{BASE_URI}domain/model/id', set_prefix='',
                                          set_index=item.page)
    # A portal item used as a template: the page becomes a new item
    type(identifier).objects.filter(pk=identifier.pk).update(external_id='user:a-new-item', text='new item')
    assert baseline_of(documentation, 'model', item.page) is None
    from rdmo.projects.signals import value_updated
    value_updated.send(sender=Value, instance=documentation.values.get(pk=identifier.pk))
    assert not PortalItem.objects.filter(pk=item.pk).exists()


def test_a_deleted_page_loses_its_baseline_and_a_deleted_project_all(project, portal):
    documentation = selected(project, portal, 'si_model')
    item = PortalItem.objects.get(project=documentation, section='model')
    page_answers(documentation, 'model', item.page).delete()
    assert not PortalItem.objects.filter(pk=item.pk).exists()
    assert PortalItem.objects.filter(project=documentation).exists()
    documentation.delete()
    assert not PortalItem.objects.exists() and not BaselineAnswer.objects.exists()


def test_a_project_without_baseline_has_none(project):
    documentation = project('mardmo-model-catalog')
    save(documentation, answer('model', 'MM1'), answer('model/id', 'x', external_id='mardi:Q6675167'))
    assert baseline_of(documentation, 'model', 0) is None


def test_the_migrations_are_complete(db, settings):
    # The tests run without migrations (--no-migrations switches them off); this one reads MaRDMO's
    settings.MIGRATION_MODULES = {}
    call_command('makemigrations', 'MaRDMO', '--check', '--dry-run', verbosity=0)
