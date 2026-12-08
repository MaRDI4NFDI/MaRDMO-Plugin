'''A relation entered on both pages, or twice on one, is written once (#284).

"A specialized by B" on the page of A and "B specializes A" on the page of B
are the same statement on A.  Nothing of it is on the portal yet, so it is
new: the payload must hold it once, for new items (in the statements of A)
as for portal items (one RELATION entry).
'''
import pytest

from MaRDMO.core.catalogs import catalog_of
from MaRDMO.core.config import get_properties, get_url
from MaRDMO.sources.portal import PortalItems
from tests.db.conftest import answer, save
from tests.db.test_approximation_assumptions import offline, own_page, preview_answers  # noqa: F401

NEW = (('user:a', 'formula A'), ('user:b', 'formula B'))
PORTAL = (('mardi:Q990001', 'formula A'), ('mardi:Q990002', 'formula B'))
F, G = ('user:f', 'formula F'), ('user:g', 'formula G')


def relation(page, option, relatant, assumption=None, set_index=0):
    place = {'set_prefix': str(page), 'set_index': set_index}
    return [answer('formulation/formulation-relation', option=f'mathmoddb/{option}', **place),
            answer('formulation/formulation-relatant', relatant[1], external_id=relatant[0], **place),
            *([answer('formulation/formulation-assumption', assumption[1], external_id=assumption[0], **place)]
              if assumption else [])]


@pytest.fixture
def export(monkeypatch, offline):  # noqa: F811
    '''The payload of a documentation; the portal has none of its items' statements.'''
    monkeypatch.setattr('MaRDMO.export.duplicates.find_portal_items', lambda **kwargs: PortalItems())

    def no_claims(qids, api_url, deadline, what, cache=None):
        cache = {} if cache is None else cache
        cache.update({qid: {} for qid in qids})
        return cache
    monkeypatch.setattr('MaRDMO.export.payload.claims.fetch_claims', no_claims)

    def payload_of(documentation):
        answers = preview_answers(documentation)
        payload, _ = catalog_of(str(documentation.catalog)).prepare_class().export(answers, get_url('mardi', 'uri'))
        return payload
    return payload_of


def statements(payload, prop):
    '''``(subject, value, assumptions)`` of every statement of *prop*, of new items and RELATION entries.'''
    assumes = get_properties()['assumes']
    found = []
    for key, entry in payload.items():
        if key.startswith('Item'):
            found += [(key, statement[2], sorted(q['value']['content'] for q in statement[3] if
                                                 q['property']['id'] == assumes))
                      for statement in entry.get('statements') or [] if statement[0] == prop]
        elif key.startswith('RELATION'):
            statement = entry['payload']['statement']
            if statement['property']['id'] == prop:
                found.append((entry['url'].split('/')[-2], statement['value']['content'],
                              sorted(q['value']['content'] for q in statement.get('qualifiers', [])
                                     if q['property']['id'] == assumes)))
    return found


def documentation_with(project, items, *rows):
    documentation = project('mardmo-model-catalog')
    (a, b) = items
    save(documentation, *own_page('formulation', 0, *a), *own_page('formulation', 1, *b),
         *own_page('formulation', 2, *F), *own_page('formulation', 3, *G), *[value for row in rows for value in row])
    return documentation


@pytest.mark.parametrize('items', [NEW, PORTAL], ids=['new', 'portal'])
def test_a_relation_entered_on_both_pages_is_written_once(project, export, items):
    a, b = items
    payload = export(documentation_with(project, items, relation(0, 'specialized-by', b), relation(1, 'specializes', a)))
    found = statements(payload, get_properties()['specialized by'])
    assert len(found) == 1
    assert found[0][2] == []


@pytest.mark.parametrize('items', [NEW, PORTAL], ids=['new', 'portal'])
def test_both_assumptions_of_an_approximation_entered_on_both_pages(project, export, items):
    a, b = items
    payload = export(documentation_with(project, items, relation(0, 'approximated-by', b, F),
                                        relation(1, 'approximates', a, G)))
    found = statements(payload, get_properties()['approximated by'])
    assert len(found) == 1
    assert len(found[0][2]) == 2


@pytest.mark.parametrize('items', [NEW, PORTAL], ids=['new', 'portal'])
def test_a_relation_entered_twice_on_one_page_is_written_once(project, export, items):
    _, b = items
    payload = export(documentation_with(project, items, relation(0, 'similar-to', b),
                                        relation(0, 'similar-to', b, set_index=1)))
    assert len(statements(payload, get_properties()['similar to'])) == 1
