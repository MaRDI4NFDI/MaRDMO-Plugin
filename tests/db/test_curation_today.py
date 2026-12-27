'''What the export does with changes to a MaRDI Portal item that is not curated: it only adds (#241).

A portal item selected and then changed on its page (recorded portal answers,
as tests/db/test_export.py): a changed long description is posted as a
second one, a deleted relation stays on the portal, a relation of another
type is posted beside the old one.  The payload has no way to change or
delete a statement.  A curated item gets the user's changes instead
(tests/db/test_curation_export.py).
'''
import json

from rdmo.options.models import Option

from MaRDMO.core.config import get_properties
from tests.db.conftest import select
from tests.db.test_export import export
from tests.db.test_hydration import CASES


def selected(project, portal, name):
    '''The project with the portal item of *name* selected, as tests/db/test_export.py does.'''
    portal(name, f'export_portal_{name}')
    catalog, qkey, page, external_id, label, description = CASES[name]
    documentation = project(catalog)
    select(documentation, qkey, page, external_id, f'{label} ({description}) [mardi]')
    return documentation, external_id.split(':', 1)[1]


def statements(payload, qid):
    '''``[(property, value, exists)]`` the payload has for the portal item *qid*.'''
    key = next(key for key, entry in payload.items() if key.startswith('Item') and entry.get('id') == qid)
    found = []
    for name, entry in payload.items():
        if name.startswith('RELATION') and entry['url'].split('/items/', 1)[1].split('/', 1)[0] == key:
            statement = entry['payload']['statement']
            found.append((statement['property']['id'], json.dumps(statement['value'].get('content')),
                          entry['exists'] == 'true'))
    return found


def model_answer(documentation, field):
    return documentation.values.get(attribute__uri__endswith=f'/domain/model/{field}', set_prefix='0', set_index=0,
                                    collection_index=0)


def test_a_changed_long_description_is_posted_as_a_second_one(project, portal):
    documentation, qid = selected(project, portal, 'action_potential_model')
    answer = model_answer(documentation, 'long-description')
    old = answer.text
    type(answer).objects.filter(pk=answer.pk).update(text='A long description changed in MaRDMO.')
    found = statements(export(documentation)['payload'], qid)
    description = get_properties()['description']
    # The new one is posted; nothing in the payload could change or delete the old one
    assert (description, json.dumps('A long description changed in MaRDMO.'), False) in found
    assert not [entry for entry in found if entry[0] == description and json.loads(entry[1]) == old]


def test_a_deleted_relation_stays_on_the_portal(project, portal):
    documentation, qid = selected(project, portal, 'si_model')
    discretized = get_properties()['discretized by']
    assert [entry for entry in statements(export(documentation)['payload'], qid) if entry[0] == discretized]
    for field in ('model-relation', 'model-relatant'):
        model_answer(documentation, field).delete()
    # Not in the payload at all: the portal statement is neither posted nor deleted
    assert not [entry for entry in statements(export(documentation)['payload'], qid) if entry[0] == discretized]


def test_a_relation_of_another_type_is_posted_beside_the_old_one(project, portal):
    documentation, qid = selected(project, portal, 'si_model')
    relation = model_answer(documentation, 'model-relation')
    type(relation).objects.filter(pk=relation.pk).update(
        option=Option.objects.get(uri=relation.option.uri.replace('discretized-by', 'linearized-by')))
    found = statements(export(documentation)['payload'], qid)
    properties = get_properties()
    # The new type is posted; the old statement is not in the payload, so it stays on the portal
    assert [entry for entry in found if entry[0] == properties['linearized by'] and not entry[2]]
    assert not [entry for entry in found if entry[0] == properties['discretized by']]
