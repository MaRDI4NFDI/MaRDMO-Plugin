'''Curating the portal items of every catalog offline (#241): each answer of each curated tab deleted, the plan.

The recorded portal items of tests/db/test_hydration.py are selected, every
tab loaded from the portal (publications left out: a user cannot change
them) is curated, and each of their answers is deleted one at a time.  The
export as the user runs it (``pipeline.run`` with the curated pages) must
not break, must not report a conflict (the recorded portal did not change
since loading), and must change only the item of the tab and the items its
answers refer to.  Nothing is uploaded: the big test against a local
Wikibase (tests/e2e/test_curation_stress.py) does that.
'''
import collections

import pytest

from MaRDMO.core.config import get_properties
from MaRDMO.core.markers import MARKER_PROPERTIES, SECTION_MARKERS
from MaRDMO.project.baseline import loaded_pages
from MaRDMO.project.protection import curate
from MaRDMO.project.records import page_answers
from MaRDMO.core.constants import BASE_URI
from tests.db.test_curation_export import run
from tests.db.test_curation_today import selected

LEFT_OUT = ('publication',)


def tabs(documentation):
    return sorted((section, page, baseline.qid) for (section, page), baseline in loaded_pages(documentation).items()
                  if section not in LEFT_OUT)


def answers(documentation, section, page):
    return [value for value in page_answers(documentation, section, page).select_related('attribute').order_by(
        'attribute__uri', 'set_prefix', 'set_index', 'collection_index')
        if not (value.set_prefix == '' and value.attribute.uri in (f'{BASE_URI}domain/{section}',
                                                                  f'{BASE_URI}domain/{section}/id'))
        and (value.text or value.option_id or value.external_id)]


def sweep(documentation):
    found = collections.Counter()
    notes = []
    for section, page, _qid in tabs(documentation):
        curate(documentation, section, page, True)
    assert run(documentation).curation == []
    for section, page, qid in tabs(documentation):
        for value in answers(documentation, section, page):
            where = f'{section}:{qid}:{value.attribute.uri.rsplit("/domain/", 1)[1]}[{value.set_prefix}/{value.set_index}/{value.collection_index}]'
            kept = {name: getattr(value, name) for name in ('attribute_id', 'set_prefix', 'set_index',
                                                            'collection_index', 'text', 'option_id', 'external_id')}
            value.delete()
            try:
                gate = run(documentation)
                if gate.internal:
                    kind = 'internal'
                elif gate.clear:
                    kind = 'changes' if gate.curation else 'no effect'
                else:
                    kind = 'refused'
                details = [str(problem)[:200] for problem in gate.problems][:3] if not gate.clear else [
                    f"{item['qid']} {change['kind']} {str(change.get('old'))[:80]} -> {str(change.get('new'))[:60]}"
                    for item in gate.curation for change in item['changes']][:4]
            except Exception as error:  # noqa: BLE001
                kind, details = 'exception', [repr(error)[:300]]
            found[kind] += 1
            notes.append((kind, where, details))
            type(value).objects.create(project=documentation, snapshot=None, **kept)
    return found, notes


# Every tab is curated: one that still gives a statement another removed stops the export, as it should
CONFLICTS = ('since it was loaded', 'since the item was loaded')


def marker_texts():
    '''The beginnings of the preview's text of a removed marker: "community: Q…", "instance of: Q…".'''
    properties = get_properties()
    found = set()
    for sections in SECTION_MARKERS.values():
        for markers in sections.values():
            for kind, qid in markers.qids().items():
                if qid and properties.get(MARKER_PROPERTIES[kind]):
                    found.add(f'{MARKER_PROPERTIES[kind]}: {qid}')
    return found


@pytest.mark.parametrize('name', ['thomas_algorithm', 'workflow', 'si_model', 'free_fall_task'])
def test_every_answer_deleted(name, project, portal):
    documentation, qid = selected(project, portal, name)
    found, notes = sweep(documentation)
    print(f'\n{name}: {dict(found)}')
    broken = [(kind, where, details) for kind, where, details in notes if kind in ('internal', 'exception')]
    assert broken == []
    conflicts = [(where, details) for kind, where, details in notes
                 if kind == 'refused' and any(text in detail for detail in details for text in CONFLICTS)]
    assert conflicts == []
    markers = marker_texts()
    removed = [(where, detail) for kind, where, details in notes if kind == 'changes' for detail in details
               if ' removed ' in detail and any(detail.split(' removed ', 1)[1].startswith(text) for text in markers)]
    assert removed == []
