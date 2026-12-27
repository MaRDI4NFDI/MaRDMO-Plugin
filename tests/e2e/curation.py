'''Curating a portal item against the local Wikibase (#241, PR 3): the round trip's last step.

After the round trip (tests/e2e/test_round_trip.py) model A of
synthetic_model is on the Wikibase with the additions of
tests/e2e/additions.py and someone else's edits (tests/e2e/foreign.py).  It
is selected again in a new project and curated: its label and description
are changed, the alias and the governing equation the additions gave it are
removed, and so is "specializes model C", which the Wikibase states on model
C ("specialized by"): it is deleted there, and model C's locked tab loses the
row (#241, PR 4).  The export changes exactly that on the Wikibase; someone
else's edits stay; the pages are locked again with a new baseline, and
selected again once more nothing is left to export.  Then a
conflict: someone else changes the description on the Wikibase after the
item was loaded, the user changes it too, and the export refuses: the
Wikibase keeps the other description.
'''
import requests

from MaRDMO import main
from MaRDMO.core.config import get_properties
from MaRDMO.export import curation, pipeline
from MaRDMO.core.catalogs import catalog_of
from MaRDMO.project.baseline import baseline_of
from MaRDMO.project.protection import curate

from .additions import ADDED, find, values
from .foreign import post, rest

CURATED = ' (curated)'


def curated_gate(documentation, answers_of):
    '''What the export finds, with the curated pages (as the export runs it).'''
    entry = catalog_of(str(documentation.catalog))
    curated, loaded = main.curated_answers(documentation)
    return pipeline.run(documentation, answers_of(documentation), entry.prepare_class, entry.checks_class,
                        curated=curated, loaded=loaded)


def item(qid, headers):
    '''The item *qid* as the Wikibase's REST API has it.'''
    return requests.get(rest(f'entities/items/{qid}'), headers=headers, timeout=60).json()


def objects(entity, prop):
    return {statement['value'].get('content') for statement in entity.get('statements', {}).get(prop, [])}


def unrelate(project, page, relation, option, to, prefix):
    '''Remove the page *to* from the block *relation* (``model-relation``) of *page* with the relation *option*
    (``mathmoddb/specializes``), as a user does: selected again, relatants of one relation type share a row
    (MaRDMO/components/fill/adders.py), so only the relatant goes, and the relation with it once the row is empty.'''
    relatant = relation.replace('-relation', '-relatant')
    rows = [value.set_index for value in values(project, f'{page.section}/{relation}', set_prefix=prefix,
                                                option__uri__endswith=option)
            if values(project, f'{page.section}/{relatant}', set_prefix=prefix, set_index=value.set_index,
                      external_id=to.external_id).exists()]
    assert len(rows) == 1, (relation, option, to.name, rows)
    row = {'set_prefix': prefix, 'set_index': rows[0]}
    values(project, f'{page.section}/{relatant}', external_id=to.external_id, **row).delete()
    if not values(project, f'{page.section}/{relatant}', **row).exists():
        values(project, f'{page.section}/{relation}', **row).delete()


def rows_to(project, page, option, to):
    '''The sets of the rows of *page*'s block ``model-relation`` with the relation *option* to the page *to*.'''
    prefix = str(page.index)
    return [value.set_index for value in values(project, f'{page.section}/model-relation', set_prefix=prefix,
                                                option__uri__endswith=option)
            if values(project, f'{page.section}/model-relatant', set_prefix=prefix, set_index=value.set_index,
                      external_id=to.external_id).exists()]


def curate_model(documentation, project, headers, helpers):
    '''The curation of model A of synthetic_model, *documentation* selected again after the additions.

    *helpers*: ``answers_of``, ``select_again``, ``upload``, ``to_post`` and ``nothing`` of the round trip.
    '''
    properties = get_properties()
    again = helpers.select_again(documentation, project)
    model_a = find(again, 'model', 'MaRDMO synthetic mathematical model A')
    model_c = find(again, 'model', 'MaRDMO synthetic mathematical model C')
    formula = find(again, 'formulation', f'{ADDED} formula')
    qid, qid_c, qid_formula = (page.external_id.split(':', 1)[1] for page in (model_a, model_c, formula))
    before = item(qid, headers)
    assert qid_formula in objects(before, properties['contains'])
    assert f'{ADDED} model alias' in before['aliases']['en']
    assert qid in objects(item(qid_c, headers), properties['specialized by'])
    # Model C's tab, loaded from the Wikibase, gives the relation too
    assert rows_to(again, model_c, 'mathmoddb/specialized-by', model_a)

    curate(again, 'model', model_a.index, True)
    index = str(model_a.index)
    values(again, 'model/name', set_prefix=index).update(text=model_a.name + CURATED)
    values(again, 'model/description', set_prefix=index).update(text=model_a.description + CURATED)
    values(again, 'model/alias', set_prefix=index, text=f'{ADDED} model alias').delete()
    unrelate(again, model_a, 'formulation-relation', 'mathmoddb/contains-governing-equation', formula,
             f'{index}|0')
    unrelate(again, model_a, 'model-relation', 'mathmoddb/specializes', model_c, index)

    found = curated_gate(again, helpers.answers_of)
    assert found.clear, [str(problem) for problem in found.problems]
    kinds = sorted(change['kind'] for entry in found.curation for change in entry['changes'])
    assert kinds == ['alias', 'description', 'label', 'removed', 'removed'], found.curation
    # The relation is deleted on model C: listed under C, removed on A's tab
    [on_c] = [entry for entry in found.curation if entry['qid'] == qid_c]
    assert on_c['changes'][0]['old'].startswith('specialized by: ') and on_c['changes'][0]['via']
    result = helpers.upload(again, found, headers)
    assert result['phase'] == 'done', result.get('error')
    assert result['counts']['edits_done'] == result['counts']['edits_planned'] == 5, result['counts']

    after = item(qid, headers)
    assert after['labels']['en'] == model_a.name + CURATED
    assert after['descriptions']['en'] == model_a.description + CURATED
    assert f'{ADDED} model alias' not in after['aliases'].get('en', [])
    assert qid_formula not in objects(after, properties['contains'])
    assert qid not in objects(item(qid_c, headers), properties['specialized by'])
    # Model C's tab no longer has the row "specialized by A" (its other relations to A stay) and shows the
    # Wikibase again: locked, with a new baseline
    assert rows_to(again, model_c, 'mathmoddb/specialized-by', model_a) == [], {
        'rows planned': [entry.get('rows') for key, entry in found.payload.items() if key.startswith(curation.EDIT)],
        'rows of C': list(values(again, 'model/model-relation', set_prefix=str(model_c.index)).values_list(
            'set_index', 'option__uri'))}
    assert not baseline_of(again, 'model', model_c.index).curate
    # Locked again, with the answers now as its baseline; nothing more to export, also selected again
    assert not baseline_of(again, 'model', model_a.index).curate
    assert helpers.to_post(curated_gate(again, helpers.answers_of).payload) == helpers.nothing
    last = helpers.select_again(again, project)
    assert helpers.to_post(curated_gate(last, helpers.answers_of).payload) == helpers.nothing

    # A conflict: someone else changes the description after the item was loaded
    model_a = find(last, 'model', model_a.name + CURATED)
    curate(last, 'model', model_a.index, True)
    values(last, 'model/description', set_prefix=str(model_a.index)).update(text='the description of the user')
    post(headers, f'entities/items/{qid}/descriptions/en', {'description': 'the description of someone else'},
         method='put')
    refused = curated_gate(last, helpers.answers_of)
    assert not refused.clear and refused.payload is None
    assert any('the description of someone else' in problem.message for problem in refused.problems)
    assert item(qid, headers)['descriptions']['en'] == 'the description of someone else'
    return again


__all__ = ['CURATED', 'curate_model', 'curated_gate', 'curation']
