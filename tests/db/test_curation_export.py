'''Curating a MaRDI Portal item: what the export changes on the portal (#241, MaRDMO.export.curation).

The SI model is selected (recorded portal answers, as tests/db/test_export.py),
curating is switched on, and its answers are changed as the user does.  The
export as loaded and the export now are compared, the item on the portal
(recorded, or changed by someone else in a copy) decides on conflicts.
'''
import copy
import json

import pytest
from rdmo.options.models import Option
from rdmo.projects.models import Membership, Value

from MaRDMO import main
from MaRDMO.core.catalogs import catalog_of
from MaRDMO.core.config import get_properties
from MaRDMO.core.constants import BASE_URI
from MaRDMO.core.markers import SECTION_MARKERS
from MaRDMO.core.values import NO_DESCRIPTION
from MaRDMO.export import curation, pipeline
from MaRDMO.export.payload import claims
from MaRDMO.project.baseline import baseline_of
from MaRDMO.project.protection import curate
from MaRDMO.sources.portal import PortalItems
from tests.db.test_curation_today import model_answer, selected
from tests.support.html import answered, element, export_button, export_page, preview_page, text


@pytest.fixture
def si_model(project, portal, monkeypatch):
    '''The SI model selected, curating switched on: ``(documentation, qid)``.'''
    documentation, qid = selected(project, portal, 'si_model')
    curate(documentation, 'model', 0, True)
    return documentation, qid


def run(documentation):
    '''The gate of the export, as the export runs it (with the curated pages).'''
    provider = main.MaRDMOExportProvider('wikibase', 'x', 'MaRDMO.main.MaRDMOExportProvider')
    provider.project, provider.snapshot = documentation, None
    answers, _ = provider.get_post_data()
    entry = catalog_of(str(documentation.catalog))
    curated, loaded = main.curated_answers(documentation)
    return pipeline.run(documentation, answers, entry.prepare_class, entry.checks_class, curated=curated,
                        loaded=loaded)


def edits(gate):
    return [entry for key, entry in gate.payload.items() if key.startswith(curation.EDIT)]


def change(answer, **fields):
    type(answer).objects.filter(pk=answer.pk).update(**fields)


def test_each_statement_on_a_portal_item_names_the_tab_it_comes_from(si_model):
    '''The origin of a statement (#241, PR 4): the tab and, for a relation, the row of its answers.'''
    documentation, qid = si_model
    payload = run(documentation).payload
    relations = {key: entry for key, entry in payload.items() if key.startswith('RELATION')}
    assert relations and all(entry['origin'] for entry in relations.values())
    discretized = get_properties()['discretized by']
    [entry] = [entry for entry in relations.values() if entry['payload']['statement']['property']['id'] == discretized
               and payload[entry['url'].split('/')[-2]].get('id') == qid]
    assert entry['origin'] == [{'tab': ['model', 0], 'row': {'field': 'IntraClassElement',
                                                            'relation': 'IntraClassRelation', 'set': 0, 'item': 0,
                                                            'qualifiers': ['assumption']}}]


def test_nothing_changed_nothing_to_edit(si_model):
    documentation, qid = si_model
    gate = run(documentation)
    assert gate.clear, gate.problems
    assert edits(gate) == [] and gate.curation == []
    assert gate.payload[curation.CURATED] == [['model', 0, qid]]


@pytest.fixture
def someone_else(monkeypatch):
    '''Change the curated item on the portal "since loading": *edit* gets the entity as the portal has it.'''
    read = curation._portal

    def use(edit):
        def changed(qids, api_url, deadline):
            entities = copy.deepcopy(read(qids, api_url, deadline))
            for entity in entities.values():
                edit(entity)
            return entities
        monkeypatch.setattr(curation, '_portal', changed)
    return use


def test_a_changed_label_and_description_are_set(si_model):
    documentation, qid = si_model
    change(model_answer(documentation, 'name'), text='SI model, curated')
    change(model_answer(documentation, 'description'), text='a description curated in MaRDMO')
    gate = run(documentation)
    assert gate.clear, gate.problems
    found = {entry['kind']: entry for entry in edits(gate)}
    assert found['label']['method'] == 'put' and found['label']['url'].endswith(f'/entities/items/{qid}/labels/en')
    assert found['label']['payload'] == {'label': 'SI model, curated', 'comment': curation.SUMMARY}
    assert found['description']['payload']['description'] == 'a description curated in MaRDMO'
    assert [change['kind'] for change in gate.curation[0]['changes']] == ['label', 'description']
    assert gate.curation[0]['qid'] == qid


def test_a_description_is_added_to_an_item_without_one(si_model, monkeypatch):
    '''The tab shows a placeholder where the portal has none: no change on the portal since loading.'''
    from MaRDMO.project.baseline import record  # noqa: PLC0415
    documentation, qid = si_model
    description = documentation.values.get(attribute__uri=f'{BASE_URI}domain/model/description', set_prefix='0')
    change(description, text=NO_DESCRIPTION)
    record(documentation.pk, 'model', 0, qid)
    curate(documentation, 'model', 0, True)
    read = curation._portal

    def without(qids, api_url, deadline):
        entities = copy.deepcopy(read(qids, api_url, deadline))
        entities[qid]['descriptions'] = {}
        return entities
    monkeypatch.setattr(curation, '_portal', without)
    gate = run(documentation)
    assert gate.clear and edits(gate) == [], gate.problems
    change(description, text='model of an infection')
    gate = run(documentation)
    assert gate.clear, gate.problems
    [edit] = edits(gate)
    assert edit['method'] == 'put' and edit['url'].endswith('/descriptions/en')
    assert edit['payload']['description'] == 'model of an infection'
    assert gate.curation[0]['changes'] == [{'kind': 'description', 'old': '', 'new': 'model of an infection'}]


def test_a_deleted_relation_is_removed_by_its_statement_id(si_model):
    documentation, qid = si_model
    for field in ('model-relation', 'model-relatant'):
        model_answer(documentation, field).delete()
    gate = run(documentation)
    assert gate.clear, gate.problems
    [removal] = edits(gate)
    assert removal['method'] == 'delete' and f'/entities/items/{qid}/statements/{qid}$' in removal['url']
    assert removal['old'].startswith('discretized by: ')
    assert [change['kind'] for change in gate.curation[0]['changes']] == ['removed']


def formulas(documentation):
    '''The relatants of the SI model's row "contains": selected, all formulas of one relation type share it.'''
    found = list(documentation.values.filter(attribute__uri__endswith='/domain/model/formulation-relatant',
                                             set_prefix='0|0', set_index=0).order_by('collection_index'))
    assert len(found) == 2, found
    return found


@pytest.mark.parametrize('position', [0, 1])
def test_one_formula_removed_from_a_shared_row_removes_only_its_statement(si_model, position):
    documentation, qid = si_model
    removed, kept = (formulas(documentation)[i] for i in (position, 1 - position))
    removed.delete()
    gate = run(documentation)
    assert gate.clear, gate.problems
    [removal] = edits(gate)
    assert removal['method'] == 'delete' and removal['old'].startswith('contains: ')
    assert removed.external_id.split(':', 1)[1] in removal['old']
    assert kept.external_id.split(':', 1)[1] not in removal['old']
    assert [change['kind'] for change in gate.curation[0]['changes']] == ['removed']


def test_the_curation_step_of_the_round_trip(si_model):
    '''As tests/e2e/curation.py curates model A, offline: label, description and one formula of a shared row
    (the recorded SI model has no alias); exactly these changes.'''
    documentation, qid = si_model
    change(model_answer(documentation, 'name'), text='SI model, curated')
    change(model_answer(documentation, 'description'), text='a description curated in MaRDMO')
    formulas(documentation)[1].delete()
    gate = run(documentation)
    assert gate.clear, gate.problems
    assert sorted(change['kind'] for entry in gate.curation for change in entry['changes']) == [
        'description', 'label', 'removed']
    assert sorted(entry['kind'] for entry in edits(gate)) == ['description', 'label', 'removed']


def test_a_shared_row_removed_removes_all_its_statements(si_model):
    documentation, qid = si_model
    removed = formulas(documentation)
    documentation.values.filter(attribute__uri__endswith='/domain/model/formulation-relation', set_prefix='0|0',
                                set_index=0).delete()
    for answer in removed:
        answer.delete()
    gate = run(documentation)
    assert gate.clear, gate.problems
    olds = sorted(entry['old'] for entry in edits(gate))
    assert len(olds) == 2 and all(old.startswith('contains: ') for old in olds)
    for answer in removed:
        assert any(answer.external_id.split(':', 1)[1] in old for old in olds)


def entry_id(gate, qid):
    '''The statement ID of the SI model's "discretized by" on the portal (recorded).'''
    return f'{qid}$A08F9009-35FC-4BDF-B0F2-BAECC5D9C708'


def test_an_assumption_added_to_a_relation_is_added_to_its_statement(si_model):
    '''The statement gets the qualifier (the export adds it, ``partial``): the plan must not delete it.'''
    documentation, qid = si_model
    relation = model_answer(documentation, 'model-relation')
    formula = formulas(documentation)[0]
    Value.objects.create(project=documentation, snapshot=None, attribute=type(formula.attribute).objects.get(
        uri=f'{BASE_URI}domain/model/model-assumption'), set_prefix=relation.set_prefix,
        set_index=relation.set_index, collection_index=0, text=formula.text, external_id=formula.external_id)
    gate = run(documentation)
    assert gate.clear, gate.problems
    discretized = get_properties()['discretized by']
    found = [entry for key, entry in gate.payload.items() if key.startswith('RELATION')
             and entry['payload']['statement']['property']['id'] == discretized
             and gate.payload[entry['url'].split('/')[-2]].get('id') == qid]
    [entry] = found
    # Not posted: the edit replaces the portal statement with it, qualifier included
    assert entry['exists'] == 'true' and 'add_qualifiers' not in entry
    [replaced] = edits(gate)
    assert replaced['method'] == 'put' and replaced['url'].endswith(f'/items/{qid}/statements/{entry_id(gate, qid)}')
    assert replaced['payload']['statement'] == entry['payload']['statement']
    assert [change['kind'] for change in gate.curation[0]['changes']] == ['changed']
    assert replaced['new'] == replaced['old'] + f'; assumes: {formula.text.split(" (")[0]} ({formula.external_id[6:]})'


def test_a_relation_of_another_type_replaces_the_old_one(si_model):
    documentation, qid = si_model
    relation = model_answer(documentation, 'model-relation')
    change(relation, option=Option.objects.get(uri=relation.option.uri.replace('discretized-by', 'linearized-by')))
    gate = run(documentation)
    assert gate.clear, gate.problems
    properties = get_properties()
    [removal] = edits(gate)
    assert removal['old'].startswith('discretized by: ')
    # The new statement is posted as every new statement is
    new = [entry for key, entry in gate.payload.items() if key.startswith('RELATION')
           and entry['payload']['statement']['property']['id'] == properties['linearized by']]
    assert new and new[0]['exists'] != 'true'
    kinds = sorted(change['kind'] for change in gate.curation[0]['changes'])
    assert kinds == ['added', 'removed']


@pytest.mark.parametrize('curated', [True, False])
def test_a_model_related_to_itself_stops_the_export(si_model, curated):
    '''Before, "discretized by: SI" was added to SI (#435); also as a new row of the locked tab.'''
    documentation, qid = si_model
    relatant = model_answer(documentation, 'model-relatant')
    if curated:
        change(relatant, external_id=f'mardi:{qid}', text='susceptible infectious model')
    else:
        curate(documentation, 'model', 0, False)
        for value in (model_answer(documentation, 'model-relation'), relatant):
            value.pk, value.set_index = None, 7
            if value.external_id:
                value.external_id, value.text = f'mardi:{qid}', 'susceptible infectious model'
            value.save()
    gate = run(documentation)
    assert not gate.clear and not gate.internal
    [problem] = gate.problems
    assert problem.message == 'An item cannot be related to itself (Mathematical Model)'
    assert problem.page.tab == 'MM1' and problem.field == 'RelationMM'


def test_a_changed_long_description_replaces_the_old_one(project, portal):
    documentation, qid = selected(project, portal, 'action_potential_model')
    curate(documentation, 'model', 0, True)
    change(model_answer(documentation, 'long-description'), text='A long description changed in MaRDMO.')
    gate = run(documentation)
    assert gate.clear, gate.problems
    [removal] = edits(gate)
    assert removal['old'].startswith('description: ') and removal['method'] == 'delete'
    added = [change for change in gate.curation[0]['changes'] if change['kind'] == 'added']
    assert added == [{'kind': 'added', 'old': '', 'new': 'description: A long description changed in MaRDMO.'}]


def test_a_label_changed_on_the_portal_since_loading_is_a_conflict(si_model, someone_else):
    documentation, qid = si_model
    someone_else(lambda entity: entity['labels'].update({'en': {'language': 'en', 'value': 'their label'}}))
    change(model_answer(documentation, 'name'), text='SI model, curated')
    gate = run(documentation)
    assert not gate.clear and gate.payload is None
    [problem] = gate.problems
    assert '"their label"' in problem.message and problem.page.section == 'model'


def test_a_label_changed_on_the_portal_alike_is_no_edit(si_model, someone_else):
    documentation, qid = si_model
    someone_else(lambda entity: entity['labels'].update({'en': {'language': 'en', 'value': 'SI model, curated'}}))
    change(model_answer(documentation, 'name'), text='SI model, curated')
    gate = run(documentation)
    assert gate.clear and edits(gate) == []


def test_a_relation_changed_on_the_portal_since_loading_is_a_conflict(si_model, someone_else):
    documentation, qid = si_model
    discretized = get_properties()['discretized by']

    def replaced(entity):
        for claim in entity['claims'][discretized]:
            claim['mainsnak']['datavalue']['value'] = {'entity-type': 'item', 'id': 'Q1', 'numeric-id': 1}
    someone_else(replaced)
    for field in ('model-relation', 'model-relatant'):
        model_answer(documentation, field).delete()
    gate = run(documentation)
    assert not gate.clear
    assert 'was changed on the MaRDI Portal' in gate.problems[0].message


def test_a_relation_with_more_on_the_portal_is_not_removed(si_model, someone_else):
    documentation, qid = si_model
    discretized = get_properties()['discretized by']

    def referenced(entity):
        for claim in entity['claims'][discretized]:
            claim['references'] = [{'snaks': {}}]
    someone_else(referenced)
    for field in ('model-relation', 'model-relatant'):
        model_answer(documentation, field).delete()
    gate = run(documentation)
    assert not gate.clear
    assert 'qualifiers or references' in gate.problems[0].message


def test_a_relation_removed_on_the_portal_already_needs_no_edit(si_model, someone_else):
    documentation, qid = si_model
    discretized = get_properties()['discretized by']
    someone_else(lambda entity: entity['claims'].pop(discretized, None))
    for field in ('model-relation', 'model-relatant'):
        model_answer(documentation, field).delete()
    gate = run(documentation)
    assert gate.clear and edits(gate) == []


def test_without_curating_nothing_is_edited(si_model):
    documentation, qid = si_model
    curate(documentation, 'model', 0, False)
    gate = run(documentation)
    assert gate.clear and edits(gate) == [] and curation.CURATED not in gate.payload


def test_after_the_export_the_page_gets_a_new_baseline_and_is_locked(si_model):
    documentation, qid = si_model
    change(model_answer(documentation, 'description'), text='a description curated in MaRDMO')
    gate = run(documentation)
    payload = json.loads(json.dumps(gate.payload))
    for key in payload:
        if key.startswith(curation.EDIT):
            payload[key]['done'] = True
    curation.finish(documentation, payload)
    baseline = baseline_of(documentation, 'model', 0)
    assert not baseline.curate
    assert ['a description curated in MaRDMO'] == [answer[4] for answer in baseline.answers
                                                   if answer[0].endswith('/domain/model/description')]
    assert model_answer(documentation, 'description').disabled


def test_a_failed_edit_keeps_the_page_curated(si_model):
    documentation, qid = si_model
    change(model_answer(documentation, 'description'), text='a description curated in MaRDMO')
    gate = run(documentation)
    curation.finish(documentation, json.loads(json.dumps(gate.payload)))
    assert baseline_of(documentation, 'model', 0).curate


# The preview's box and the confirmation

@pytest.fixture
def owner(si_model, client, django_user_model, monkeypatch):
    '''The curated SI model of an owner who is logged in; the preview offline, as tests/db/conftest.white.'''
    documentation, qid = si_model
    monkeypatch.setattr('MaRDMO.components.tex_check.check_formulas', lambda formulas: {})
    monkeypatch.setattr('MaRDMO.model.checks.check_formulas', lambda formulas: {})
    monkeypatch.setattr('MaRDMO.components.publication.worker.PublicationRetriever.get_information',
                        lambda self, project, snapshot, answers: answers)
    monkeypatch.setattr('MaRDMO.export.duplicates.find_portal_items', lambda **kwargs: PortalItems())
    user = django_user_model.objects.create_user('owner', password='owner')
    Membership.objects.create(project=documentation, user=user, role='owner')
    client.force_login(user)
    change(model_answer(documentation, 'description'), text='a description curated in MaRDMO')
    return documentation, qid


def test_the_preview_lists_the_changes_and_asks_for_the_confirmation(owner, client):
    documentation, qid = owner
    html = preview_page(client, documentation)
    box = element(html, id='curation-changes')
    assert box is not None and 'Changes on the MaRDI Portal' in text(box)
    assert qid in text(box) and 'a description curated in MaRDMO' in text(box)
    assert 'I want to change these items on the MaRDI Portal' in text(html)
    assert export_button(html) == 'enabled'


def test_the_export_needs_the_confirmation(owner, client):
    documentation, qid = owner
    html = answered(export_page(client, documentation))
    assert 'Changes on the MaRDI Portal not confirmed' in text(html)
    assert not any(key.endswith('.export') for key in client.session.keys())
    response = export_page(client, documentation, export='export', curate='1')
    assert 'redirect_url' in response.json()
    waiting = next(value for key, value in client.session.items() if key.endswith('.export'))
    assert [entry['kind'] for key, entry in waiting['payload'].items() if key.startswith(curation.EDIT)] == [
        'description']


# Statements removed on the portal since loading (#241, PR 4): not posted again

@pytest.fixture
def removed_on_the_portal(monkeypatch):
    '''Someone removed "discretized by" from the item *qid* on the portal after it was loaded.'''
    fetch = claims.fetch_claims

    def use(qid):
        discretized = get_properties()['discretized by']

        def without(qids, api_url, deadline, what, cache=None):
            found = fetch(qids, api_url, deadline, what, cache)
            if qid in found:
                found[qid] = {prop: claims_ for prop, claims_ in found[qid].items() if prop != discretized}
            return found
        monkeypatch.setattr(claims, 'fetch_claims', without)
        return discretized
    return use


def posted(gate, qid, prop):
    return [entry for key, entry in gate.payload.items() if key.startswith('RELATION')
            and entry['payload']['statement']['property']['id'] == prop
            and gate.payload[entry['url'].split('/')[-2]].get('id') == qid]


IGNORED = 'was removed from the MaRDI Portal since loading; ignored in the export'


def test_a_statement_removed_on_the_portal_since_loading_is_not_posted_again(project, portal,
                                                                           removed_on_the_portal):
    documentation, qid = selected(project, portal, 'si_model')
    discretized = removed_on_the_portal(qid)
    gate = run(documentation)
    assert gate.clear, gate.problems
    assert posted(gate, qid, discretized) == []
    [hint] = [hint for hint in gate.hints if IGNORED in hint.message]
    assert hint.message.startswith('"discretized by: ') and f'({qid})' in hint.message
    assert hint.page.section == 'model'


def test_on_a_curated_tab_too(si_model, removed_on_the_portal):
    documentation, qid = si_model
    discretized = removed_on_the_portal(qid)
    gate = run(documentation)
    assert gate.clear, gate.problems
    assert posted(gate, qid, discretized) == [] and edits(gate) == []
    assert any(IGNORED in hint.message for hint in gate.hints)


def test_a_row_the_user_added_is_posted(project, portal, removed_on_the_portal):
    documentation, qid = selected(project, portal, 'si_model')
    discretized = removed_on_the_portal(qid)
    # The same relation in a new row: the user gives it, it is posted
    for field in ('model-relation', 'model-relatant'):
        answer = model_answer(documentation, field)
        answer.pk, answer.set_index = None, 1
        answer.save()
    gate = run(documentation)
    assert gate.clear, gate.problems
    [entry] = posted(gate, qid, discretized)
    assert entry['exists'] == 'false' and len(entry['origin']) == 2
    assert not any(IGNORED in hint.message for hint in gate.hints)


def test_without_a_missing_statement_the_export_is_built_once(project, portal, monkeypatch):
    documentation, qid = selected(project, portal, 'si_model')
    prepare = catalog_of(str(documentation.catalog)).prepare_class
    calls, export = [], prepare.export

    def counted(self, *args, **kwargs):
        calls.append(1)
        return export(self, *args, **kwargs)
    monkeypatch.setattr(prepare, 'export', counted)
    gate = run(documentation)
    assert gate.clear, gate.problems
    assert len(calls) == 1


# A relation stored on another item that has a locked tab of its own (#241, PR 4)

DISCRETE = 'Q6675231'


def tab_of_the_other_item(documentation, qid):
    '''A second model tab (page 1) of the discrete SI model, loaded from the portal and locked: "discretizes SI".

    Written as answers with a baseline, as a selection leaves them (the item itself is not loaded from the
    portal: no recording).
    '''
    from rdmo.domain.models import Attribute  # noqa: PLC0415
    from MaRDMO.project.baseline import record  # noqa: PLC0415

    def put(path, set_prefix='', set_index=0, **fields):
        Value.objects.create(project=documentation, snapshot=None, set_prefix=set_prefix, set_index=set_index,
                             attribute=Attribute.objects.get(uri=f'{BASE_URI}domain/{path}'), **fields)
    put('model', set_index=1, text='MM2')
    put('model/id', set_index=1, external_id=f'mardi:{DISCRETE}', text='discrete susceptible infectious model')
    put('model/name', set_prefix='1', text='discrete susceptible infectious model')
    put('model/description', set_prefix='1', text='discrete-time model of the SI model')
    put('model/model-relation', set_prefix='1', option=Option.objects.get(uri__endswith='mathmoddb/discretizes'))
    put('model/model-relatant', set_prefix='1', external_id=f'mardi:{qid}', text='susceptible infectious model')
    record(documentation.pk, 'model', 1, DISCRETE)
    assert baseline_of(documentation, 'model', 1) and not baseline_of(documentation, 'model', 1).curate


def other_row(documentation):
    return documentation.values.filter(set_prefix='1', attribute__uri__regex=r'/domain/model/model-relat(ion|ant)$')


def test_a_relation_removed_on_the_curated_tab_also_leaves_the_locked_tab_of_the_other_item(si_model):
    documentation, qid = si_model
    tab_of_the_other_item(documentation, qid)
    for field in ('model-relation', 'model-relatant'):
        model_answer(documentation, field).delete()
    gate = run(documentation)
    assert gate.clear, gate.problems
    [removal] = edits(gate)
    assert removal['old'].startswith('discretized by: ') and removal['owner'] == ['model', 0]
    assert removal['rows'] == [{'tab': ['model', 1], 'qid': DISCRETE, 'item': f'mardi:{qid}', 'row': {
        'field': 'IntraClassElement', 'relation': 'IntraClassRelation', 'set': 0, 'item': 0,
        'qualifiers': ['assumption']}}]
    # After the export: the row is gone from the other tab, which shows the portal again (new baseline, locked)
    payload = json.loads(json.dumps(gate.payload))
    for key in payload:
        if key.startswith(curation.EDIT):
            payload[key]['done'] = True
    assert other_row(documentation).count() == 2
    curation.finish(documentation, payload)
    assert other_row(documentation).count() == 0
    other = baseline_of(documentation, 'model', 1)
    assert other.qid == DISCRETE and not other.curate
    assert not [answer for answer in other.answers if answer[0].endswith('/model-relatant')]
    assert not baseline_of(documentation, 'model', 0).curate


def test_a_failed_deletion_leaves_the_other_tab_as_it_was(si_model):
    documentation, qid = si_model
    tab_of_the_other_item(documentation, qid)
    for field in ('model-relation', 'model-relatant'):
        model_answer(documentation, field).delete()
    gate = run(documentation)
    curation.finish(documentation, json.loads(json.dumps(gate.payload)))
    assert other_row(documentation).count() == 2
    assert baseline_of(documentation, 'model', 0).curate


def test_the_preview_names_the_curated_tab_of_a_change_on_another_item():
    '''The box of the preview (its partial): a change on another item says on which tab it was made.'''
    from types import SimpleNamespace  # noqa: PLC0415
    from django.template.loader import render_to_string  # noqa: PLC0415

    gate = SimpleNamespace(curation=[{'qid': 'Q20', 'label': 'model C', 'tab': 'MM2', 'section': 'Mathematical Model',
                                      'changes': [{'kind': 'removed', 'old': 'specialized by: model A (Q10)',
                                                   'new': '', 'via': 'MM1'},
                                                  {'kind': 'added', 'old': '', 'new': 'discretized by: model A (Q10)',
                                                   'via': 'MM1'}]}])
    shown = text(element(render_to_string('MaRDMO/partials/_curation_changes.html', {'gate': gate}),
                         id='curation-changes'))
    assert 'model C' in shown and 'specialized by: model A (Q10)' in shown and 'removed on the tab MM1' in shown
    assert 'discretized by: model A (Q10)' in shown and 'added on the tab MM1' in shown


def turned_around(documentation):
    '''"discretized by" of the curated tab becomes "discretizes": the portal stores it on the other model.'''
    change(model_answer(documentation, 'model-relation'),
           option=Option.objects.get(uri__endswith='mathmoddb/discretizes'))


def test_the_preview_shows_an_added_statement_under_the_item_it_is_stored_on(si_model):
    '''Before, "discretized by: SI" was listed under SI itself, as if it were discretized by itself.'''
    documentation, qid = si_model
    tab_of_the_other_item(documentation, qid)
    other_row(documentation).delete()
    turned_around(documentation)
    gate = run(documentation)
    assert gate.clear, gate.problems
    shown = {item['qid']: item for item in gate.curation}
    assert [change['kind'] for change in shown[qid]['changes']] == ['removed']
    [added] = shown[DISCRETE]['changes']
    assert added['kind'] == 'added' and added['new'].endswith(f'({qid})')
    assert added['via'] == 'MM1' and shown[DISCRETE]['tab'] == 'MM2'


# Formulas, symbols and quantities (#241, PR 5): the SI model's formula Q6674290 (tab formulation 0) and
# its quantities (tabs quantity 0-4)

FORMULA = 'Q6674290'


def formula_answers(documentation, field, set_prefix='0|0|0'):
    '''The answers of *field* (formula, element-symbol, element-quantity) of the formula tab, by row.'''
    path = {'formula': 'formulation/formula', 'symbol': 'formulation/element/symbol',
            'quantity': 'formulation/element/quantity'}[field]
    return list(documentation.values.filter(attribute__uri__endswith=f'/domain/{path}',
                                            set_prefix__startswith=set_prefix).order_by('set_index'))


def curated_formula(si_model):
    documentation, qid = si_model
    curate(documentation, 'formulation', 0, True)
    return documentation


def test_a_curated_formula_tab_left_as_loaded_changes_nothing(si_model):
    '''The formula and the symbols as loaded are the portal's exactly: no edit.'''
    documentation = curated_formula(si_model)
    for page in range(5):
        curate(documentation, 'quantity', page, True)
    gate = run(documentation)
    assert gate.clear, gate.problems
    assert edits(gate) == [] and gate.curation == []


def test_a_changed_formula_replaces_the_portal_statement(si_model):
    documentation = curated_formula(si_model)
    [formula] = formula_answers(documentation, 'formula', '0|0')
    change(formula, text=formula.text + ' + 0')
    gate = run(documentation)
    assert gate.clear, gate.problems
    [replaced] = edits(gate)
    assert replaced['method'] == 'put' and f'/items/{FORMULA}/statements/{FORMULA}$' in replaced['url']
    assert replaced['payload']['statement']['value']['content'] == formula.text + ' + 0'
    assert replaced['old'] == f'defining formula: \\({formula.text}\\)'
    [changed] = [entry for entry in gate.curation if entry['qid'] == FORMULA]
    assert [change['kind'] for change in changed['changes']] == ['changed']
    defining = get_properties()['defining formula']
    new = [entry for key, entry in gate.payload.items() if key.startswith('RELATION')
           and entry['payload']['statement']['property']['id'] == defining
           and gate.payload[entry['url'].split('/')[-2]].get('id') == FORMULA]
    assert [(entry['exists'], entry['payload']['statement']['value']['content']) for entry in new] == [
        ('true', formula.text + ' + 0')]


def test_symbols_that_swap_their_quantities_replace_their_statements(si_model):
    '''N and S swap quantities: on the portal they stand for others, curating replaces both statements.'''
    documentation = curated_formula(si_model)
    symbols = [answer.text for answer in formula_answers(documentation, 'symbol')]
    quantities = formula_answers(documentation, 'quantity')
    n, s = quantities[symbols.index('N')], quantities[symbols.index('S')]
    (n_text, n_id), (s_text, s_id) = (n.text, n.external_id), (s.text, s.external_id)
    change(n, text=s_text, external_id=s_id)
    change(s, text=n_text, external_id=n_id)
    gate = run(documentation)
    assert gate.clear, gate.problems
    found = edits(gate)
    assert sorted(entry['method'] for entry in found) == ['put', 'put']
    assert sorted(entry['old'].split(';')[0] for entry in found) == [r'in defining formula: \(N\)', r'in defining formula: \(S\)']


def test_the_problem_of_a_curated_formula_is_named_not_its_symbols(si_model, someone_else):
    '''A problem drops the edits of the tab, also the one of a changed symbol: the user reads the problem.'''
    documentation = curated_formula(si_model)
    symbols = [answer.text for answer in formula_answers(documentation, 'symbol')]
    quantities = formula_answers(documentation, 'quantity')
    n, s = quantities[symbols.index('N')], quantities[symbols.index('S')]
    change(n, text=s.text, external_id=s.external_id)
    s.delete()
    documentation.values.filter(set_prefix=s.set_prefix, set_index=s.set_index,
                                attribute__uri__endswith='/element/symbol').delete()
    someone_else(lambda entity: entity['labels'].update({'en': {'language': 'en', 'value': 'their label'}}))
    [name] = documentation.values.filter(attribute__uri__endswith='/domain/formulation/name', set_prefix='0')
    change(name, text='another name')
    gate = run(documentation)
    assert not gate.clear and gate.payload is None
    assert ['"their label"' in problem.message for problem in gate.problems] == [True]


def test_without_curating_a_symbol_for_another_quantity_still_stops_the_export(project, portal):
    documentation, qid = selected(project, portal, 'si_model')
    symbols = [answer.text for answer in formula_answers(documentation, 'symbol')]
    quantities = formula_answers(documentation, 'quantity')
    n, s = quantities[symbols.index('N')], quantities[symbols.index('S')]
    change(n, text=s.text, external_id=s.external_id)
    change(s, text=n.text, external_id=n.external_id)
    gate = run(documentation)
    assert not gate.clear and any('already stands for' in problem.message for problem in gate.problems)


def test_a_symbol_changed_on_the_portal_since_loading_does_not_stop_the_export(project, portal, monkeypatch):
    '''Someone else gave the symbol N another quantity (perhaps in another project): the tab, not changed by the
    user, still has the old one.  The export goes on without it.'''
    documentation, _ = selected(project, portal, 'si_model')
    properties, fetch = get_properties(), claims.fetch_claims
    in_formula, represents = properties['in defining formula'], properties['symbol represents']

    def changed(qids, api_url, deadline, what, cache=None):
        found = copy.deepcopy(fetch(qids, api_url, deadline, what, cache))
        for claim in found.get(FORMULA, {}).get(in_formula, []):
            if claim['mainsnak']['datavalue']['value'] == 'N':
                for snak in claim['qualifiers'][represents]:
                    snak['datavalue']['value']['id'] = 'Q1'
        return found
    monkeypatch.setattr(claims, 'fetch_claims', changed)
    gate = run(documentation)
    assert gate.clear, [str(problem) for problem in gate.problems]
    assert all(entry['exists'] == 'true' for entry in posted(gate, FORMULA, in_formula))
    assert any(IGNORED in hint.message and '(N' in hint.message for hint in gate.hints)


def test_a_removed_symbol_is_deleted(si_model):
    documentation = curated_formula(si_model)
    symbols = formula_answers(documentation, 'symbol')
    index = [answer.text for answer in symbols].index('N')
    symbols[index].delete()
    formula_answers(documentation, 'quantity')[index].delete()
    gate = run(documentation)
    assert gate.clear, gate.problems
    [removal] = edits(gate)
    assert removal['method'] == 'delete' and removal['old'].startswith(r'in defining formula: \(N\); symbol represents: ')


def test_a_quantity_that_becomes_a_quantity_kind(si_model):
    '''The contact rate (tab quantity 3): its class is replaced, its relation to the kind "rate" removed.'''
    documentation, qid = si_model
    curate(documentation, 'quantity', 3, True)
    kind = documentation.values.get(attribute__uri__endswith='/domain/quantity/is-quantity-or-quantity-kind',
                                    set_index=3)
    change(kind, option=Option.objects.get(uri=kind.option.uri + '-kind'))
    gate = run(documentation)
    assert gate.clear, gate.problems
    found = sorted((entry['kind'], entry['method'], entry['qid'], entry['old'], entry['new']) for entry in edits(gate))
    classes = {kind: SECTION_MARKERS['model'][kind].qids()['class'] for kind in ('quantity', 'quantity kind')}
    # "contact rate specializes rate" is stored on rate (#241, PR 4)
    assert found == [('changed', 'put', 'Q6673793', f"instance of: quantity ({classes['quantity']})",
                      f"instance of: kind of quantity ({classes['quantity kind']})"),
                     ('removed', 'delete', 'Q6673694', 'specialized by: contact rate (Q6673793)', '')]
    assert posted_classes(gate, qid='Q6673793') == []


def posted_classes(gate, qid):
    '''The values of the "instance of" statements the export posts on the portal item *qid* (besides the edits).'''
    prop = get_properties()['instance of']
    found = []
    for key, entry in gate.payload.items():
        if key.startswith('RELATION') and entry.get('exists') != 'true':
            statement = curation.statement_of(gate.payload, entry)
            if (statement.subject, statement.property) == (qid, prop):
                found.append(statement.value)
    return found


@pytest.mark.parametrize('has', ['old twice', 'both'])
def test_a_changed_kind_leaves_only_its_class(si_model, someone_else, has):
    '''The portal item has the old class twice, or both classes: after the change it has the new one, once (#241).'''
    documentation, _ = si_model
    prop = get_properties()['instance of']
    classes = [SECTION_MARKERS['model'][kind].qids()['class'] for kind in ('quantity', 'quantity kind')]

    def edit(entity):
        if entity['id'] != 'Q6673793':
            return
        [claim] = [claim for claim in entity['claims'][prop]
                   if claim['mainsnak']['datavalue']['value']['id'] == classes[0]]
        second = copy.deepcopy(claim)
        second['id'] = 'Q6673793$second'
        if has == 'both':
            second['mainsnak']['datavalue']['value']['id'] = classes[1]
        entity['claims'][prop].append(second)

    someone_else(edit)
    curate(documentation, 'quantity', 3, True)
    kind = documentation.values.get(attribute__uri__endswith='/domain/quantity/is-quantity-or-quantity-kind',
                                    set_index=3)
    change(kind, option=Option.objects.get(uri=kind.option.uri + '-kind'))
    gate = run(documentation)
    assert gate.clear, gate.problems
    found = sorted((entry['kind'], entry['method']) for entry in edits(gate) if entry['old'].startswith('instance of'))
    assert found == ([('changed', 'put'), ('removed', 'delete')] if has == 'old twice' else [('removed', 'delete')])


def contact_rate_as_kind(documentation):
    '''The contact rate (tab quantity 3) curated into a quantity kind: the gate of the export.'''
    curate(documentation, 'quantity', 3, True)
    kind = documentation.values.get(attribute__uri__endswith='/domain/quantity/is-quantity-or-quantity-kind',
                                    set_index=3)
    change(kind, option=Option.objects.get(uri=kind.option.uri + '-kind'))
    return run(documentation)


def class_claims(entity, qid='Q6673793'):
    '''The claims of the class "quantity" of the portal item *qid* (none for another *entity*).'''
    quantity = SECTION_MARKERS['model']['quantity'].qids()['class']
    return [claim for claim in entity['claims'].get(get_properties()['instance of'], [])
            if entity['id'] == qid and claim['mainsnak']['datavalue']['value']['id'] == quantity]


def test_a_kind_whose_class_has_a_qualifier_on_the_portal_is_not_replaced(si_model, someone_else):
    '''MaRDMO does not show the qualifier, so replacing the class would lose it without a word.'''
    def edit(entity):
        for claim in class_claims(entity):
            claim['qualifiers'] = {'P1': [copy.deepcopy(claim['mainsnak'])]}
    someone_else(edit)
    gate = contact_rate_as_kind(si_model[0])
    assert not gate.clear
    assert [problem.message for problem in gate.problems if 'instance of: quantity' in problem.message
            and 'has qualifiers or references on the MaRDI Portal' in problem.message]


def test_a_changed_kind_is_added_where_the_portal_lost_the_class(si_model, someone_else):
    def edit(entity):
        gone = class_claims(entity)
        if gone:
            prop = get_properties()['instance of']
            entity['claims'][prop] = [claim for claim in entity['claims'][prop] if claim not in gone]
    someone_else(edit)
    gate = contact_rate_as_kind(si_model[0])
    assert gate.clear, gate.problems
    [added] = [entry for entry in edits(gate) if 'instance of' in entry['new']]
    assert (added['kind'], added['method'], added['qid'], added['old']) == ('added', 'post', 'Q6673793', '')
    kind = SECTION_MARKERS['model']['quantity kind'].qids()['class']
    assert added['payload']['statement']['value']['content'] == kind


@pytest.mark.parametrize('through', [True, False])
def test_a_changed_kind_takes_its_qudt_id_off_the_tab(si_model, through):
    '''Before, the ID deleted on the portal stayed in the tab, which was locked again: the next export stopped (#241).'''
    documentation, _ = si_model
    references = documentation.values.filter(attribute__uri__endswith='/domain/quantity/reference-quantity-kind',
                                             option__uri__endswith='/qudt-quantitykind-id').exclude(text='')
    reference = references.order_by('set_prefix').first()
    page = int(reference.set_prefix)
    curate(documentation, 'quantity', page, True)
    kind = documentation.values.get(attribute__uri__endswith='/domain/quantity/is-quantity-or-quantity-kind',
                                    set_prefix='', set_index=page)
    change(kind, option=Option.objects.get(uri=kind.option.uri.removesuffix('-kind')))
    gate = run(documentation)
    assert gate.clear, gate.problems
    [removed] = [entry for entry in edits(gate) if entry.get('reference')]
    assert removed['method'] == 'delete' and removed['old'] == f'QUDT quantity kind ID: {reference.text}'
    payload = done(gate) if through else json.loads(json.dumps(gate.payload))
    curation.finish(documentation, payload)
    baseline = baseline_of(documentation, 'quantity', page)
    left = references.filter(set_prefix=str(page)).count()
    if through:
        assert left == 0 and not baseline.curate
        assert not [answer for answer in baseline.answers if answer[0].endswith('/quantity/reference-quantity-kind')]
    else:
        assert left == 1 and baseline.curate


@pytest.mark.parametrize('field, message', [('symbol', 'Missing Formula Symbol'),
                                             ('quantity', 'Missing Formula Quantity')])
@pytest.mark.parametrize('row', [0, 1, -1])
def test_a_symbol_or_quantity_removed_from_its_row_is_missing_on_a_curated_tab(si_model, field, message, row):
    '''Less in a loaded row is what the portal item lacks on a locked tab (a hint), the user's removal on a curated
    one: the row must be complete (#241).  Before, the export posted the symbol empty, and the plan broke on it;
    the rows after the first were not found at all (the symbol table is nested in the formula's set), and a
    symbol lost its quantity on the portal.'''
    documentation = curated_formula(si_model)
    formula_answers(documentation, field)[row].delete()
    gate = run(documentation)
    assert not gate.clear and not gate.internal
    assert [problem.message for problem in gate.problems] == [message]


# A relation on two tabs with its assumptions: the curated tab's count, the locked tab follows (#241)

def assumed(documentation, set_prefix, formula):
    '''The assumption *formula* (an answer) in the model relation row of the tab *set_prefix*.'''
    from rdmo.domain.models import Attribute  # noqa: PLC0415
    return Value.objects.create(project=documentation, snapshot=None, set_prefix=set_prefix, set_index=0,
                                collection_index=0, text=formula.text, external_id=formula.external_id,
                                attribute=Attribute.objects.get(uri=f'{BASE_URI}domain/model/model-assumption'))


def assumptions(documentation, set_prefix):
    return list(documentation.values.filter(set_prefix=set_prefix, attribute__uri__endswith='/model/model-assumption')
                .values_list('external_id', flat=True))


@pytest.fixture
def assumed_on_both(si_model, monkeypatch):
    '''"SI discretized by the discrete SI model, assuming F" on the portal and on both tabs as loaded.

    Tab 0 (SI, curated) and tab 1 (the discrete SI model, locked) give the relation with the assumption F;
    the portal's statement (on SI) has it as qualifier.  Returns ``(documentation, qid, F)``.
    '''
    from MaRDMO.project.baseline import record  # noqa: PLC0415
    documentation, qid = si_model
    tab_of_the_other_item(documentation, qid)
    formula = formulas(documentation)[0]
    assumed(documentation, '0', formula)
    assumed(documentation, '1', formula)
    record(documentation.pk, 'model', 0, qid)
    record(documentation.pk, 'model', 1, DISCRETE)
    curate(documentation, 'model', 0, True)
    properties = get_properties()
    discretized, assumes = properties['discretized by'], properties['assumes']
    f_qid = formula.external_id.split(':', 1)[1]
    snak = {'snaktype': 'value', 'property': assumes, 'datatype': 'wikibase-item', 'datavalue': {
        'type': 'wikibase-entityid', 'value': {'entity-type': 'item', 'id': f_qid, 'numeric-id': int(f_qid[1:])}}}

    def with_assumption(found):
        for claim in (found.get(qid) or {}).get(discretized, []):
            claim['qualifiers'] = {assumes: [copy.deepcopy(snak)]}
            claim['qualifiers-order'] = [assumes]
    fetch, read = claims.fetch_claims, curation._portal

    def fetched(qids, api_url, deadline, what, cache=None):
        found = copy.deepcopy(fetch(qids, api_url, deadline, what, cache))
        with_assumption(found)
        return found

    def portal(qids, api_url, deadline):
        entities = copy.deepcopy(read(qids, api_url, deadline))
        with_assumption({key: entity.get('claims') or {} for key, entity in entities.items()})
        return entities
    monkeypatch.setattr(claims, 'fetch_claims', fetched)
    monkeypatch.setattr(curation, '_portal', portal)
    return documentation, qid, formula


def done(gate):
    payload = json.loads(json.dumps(gate.payload))
    for key in payload:
        if key.startswith(curation.EDIT):
            payload[key]['done'] = True
    return payload


def test_both_tabs_as_loaded_change_nothing(assumed_on_both):
    documentation, qid, formula = assumed_on_both
    gate = run(documentation)
    assert gate.clear, gate.problems
    assert edits(gate) == []


@pytest.mark.parametrize('curated, locked', [(0, 1), (1, 0)])
def test_an_assumption_removed_on_the_curated_tab_replaces_the_statement_and_the_locked_tab_follows(
        assumed_on_both, curated, locked):
    '''Before, the locked tab's assumption joined the curated tab's statement: the change had no effect.'''
    documentation, qid, formula = assumed_on_both
    curate(documentation, 'model', 0, curated == 0)
    curate(documentation, 'model', 1, curated == 1)
    documentation.values.filter(set_prefix=str(curated), attribute__uri__endswith='/model/model-assumption').delete()
    gate = run(documentation)
    assert gate.clear, gate.problems
    [replaced] = edits(gate)
    assert replaced['method'] == 'put' and f'/items/{qid}/statements/' in replaced['url']
    assert 'qualifiers' not in replaced['payload']['statement'] or not replaced['payload']['statement']['qualifiers']
    assert replaced['owner'] == ['model', curated]
    [row] = replaced['rows']
    assert row['tab'] == ['model', locked] and row['align']['tab'] == ['model', curated]
    # After the export the locked tab shows the portal again: without the assumption, new baseline, locked
    assert assumptions(documentation, str(locked)) == [formula.external_id]
    curation.finish(documentation, done(gate))
    assert assumptions(documentation, str(locked)) == []
    other = baseline_of(documentation, 'model', locked)
    assert not other.curate and not [answer for answer in other.answers if answer[0].endswith('/model-assumption')]


def test_an_assumption_changed_on_the_curated_tab_is_the_only_one(assumed_on_both):
    '''Before, the old assumption of the locked tab stayed on the portal next to the new one.'''
    documentation, qid, formula = assumed_on_both
    other = formulas(documentation)[1]
    change(documentation.values.get(set_prefix='0', attribute__uri__endswith='/model/model-assumption'),
           external_id=other.external_id, text=other.text)
    gate = run(documentation)
    assert gate.clear, gate.problems
    [replaced] = edits(gate)
    qualifiers = replaced['payload']['statement']['qualifiers']
    contents = [qualifier['value']['content'] for qualifier in qualifiers]
    assert [gate.payload.get(content, {}).get('id') or content for content in contents] == [
        other.external_id.split(':', 1)[1]]
    curation.finish(documentation, done(gate))
    assert assumptions(documentation, '1') == [other.external_id]


def test_two_curated_tabs_with_other_assumptions_stop_the_export(assumed_on_both):
    documentation, qid, formula = assumed_on_both
    curate(documentation, 'model', 1, True)
    documentation.values.filter(set_prefix='0', attribute__uri__endswith='/model/model-assumption').delete()
    gate = run(documentation)
    assert not gate.clear and not gate.internal
    assert any('has other qualifiers (assumptions) on the tab' in problem.message for problem in gate.problems)


def test_a_row_shared_with_another_relatant_gives_the_item_a_row_of_its_own(assumed_on_both):
    '''The other relatant keeps the row and its assumption; the item moves, with the relation type.'''
    from rdmo.domain.models import Attribute  # noqa: PLC0415
    from MaRDMO.project.protection import align_row  # noqa: PLC0415
    documentation, qid, formula = assumed_on_both
    Value.objects.create(project=documentation, snapshot=None, set_prefix='1', set_index=0, collection_index=1,
                         external_id='mardi:Q1', text='another model',
                         attribute=Attribute.objects.get(uri=f'{BASE_URI}domain/model/model-relatant'))
    documentation.values.filter(set_prefix='0', attribute__uri__endswith='/model/model-assumption').delete()
    row = {'field': 'IntraClassElement', 'relation': 'IntraClassRelation', 'set': 0, 'item': 0,
           'qualifiers': ['assumption']}
    assert align_row(documentation, 'model', 1, row, f'mardi:{qid}', {'tab': ['model', 0], 'row': {
        **row, 'set': 0}}) == 1
    rows = {}
    for value in documentation.values.filter(set_prefix='1', attribute__uri__regex=r'/model/model-(relat|assum)'):
        rows.setdefault(value.set_index, set()).add((value.attribute.uri.rsplit('/', 1)[1],
                                                     value.external_id or (value.option.uri.rsplit('/', 1)[1]
                                                                           if value.option else '')))
    assert rows == {0: {('model-relation', 'discretizes'), ('model-relatant', 'mardi:Q1'),
                        ('model-assumption', formula.external_id)},
                    1: {('model-relation', 'discretizes'), ('model-relatant', f'mardi:{qid}')}}
