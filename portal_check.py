'''Every model, algorithm and workflow of the MaRDI Portal, selected and previewed as the user does.

Per item: a project of its catalog on the test database (nothing reaches a
real RDMO database), the item selected on its page (MaRDMO fills the page and
the pages of its relations), then the preview as the user opens it (citations,
duplicates, checks, the export's own checks; tests/db/test_synthetic_build.py).
Nothing is posted.  An item selected and left unchanged must export nothing.

Read-only towards the portal, Wikidata and the citation services, with a
pause before each request and the test user agent.  Run from the plugin's
repository root (the tests' fixtures and settings)::

    S=<scratchpad>; TYPE=model PYTHONPATH=$S/plugins QUESTIONNAIRE=~/Work/MaRDMO-Questionnaire/catalog \\
        pytest dev-tests/portal_check.py --force-enable-socket -p ua_swap -s -p no:cacheprovider

Environment:

- TYPE: model, algorithm or workflow (required)
- START, STOP: the slice of the item list (default all); items with a
  result already are skipped, so a run can be stopped and started again
- RETRY=1: check again the items whose result has an error or an
  unreachable service
- REFRESH=1: ask the portal for the item list again (else the saved one)
- OUT: the results folder (default dev-tests/results/portal-check)

Results: ``<OUT>/<type>-items.json`` (the list) and ``<OUT>/<type>/<qid>.json``
per item; ``portal_check_report.py`` sums them up.
'''
import json
import os
import time
import traceback
from pathlib import Path

import pytest
import requests
from django.contrib.sites.models import Site
from django.core.cache import cache
from rdmo.projects.models import Project
from rdmo.questions.models import Catalog as RDMOCatalog

from tests.conftest import empty_cache, english, questionnaire  # noqa: F401  (fixtures)
from tests.db.conftest import django_db_setup, select  # noqa: F401  (fixture)
from tests.db.test_synthetic_build import preview
from tools.synthetic.writer import SENT, polite

pytestmark = pytest.mark.skipif(not os.environ.get('TYPE'), reason='set TYPE (see the module)')

AGENT = 'MaRDMO-tests (https://github.com/MaRDI4NFDI/MaRDMO-Plugin)'
QLEVER = 'https://qlever.portal.mardi4nfdi.de/sparql'
TYPES = {  # type: (MaRDI profile, catalog, questions key, item type)
    'model': ('Q6534270', 'mardmo-model-catalog', 'model', 'Mathematical Model'),
    'algorithm': ('Q6503323', 'mardmo-algorithm-catalog', 'algorithm', 'Algorithm'),
    'workflow': ('Q6534216', 'mardmo-interdisciplinary-workflow-catalog', 'workflow', 'Workflow'),
}
OUT = Path(os.environ.get('OUT') or Path(__file__).parent / 'results' / 'portal-check')


def items(kind):
    '''``[(qid, label, description)]`` of the portal's items with the MaRDI profile of *kind*, sorted by QID.'''
    path = OUT / f'{kind}-items.json'
    if path.exists() and not os.environ.get('REFRESH'):
        return json.loads(path.read_text())
    query = ('PREFIX wdt: <https://portal.mardi4nfdi.de/prop/direct/> '
             'PREFIX wd: <https://portal.mardi4nfdi.de/entity/> '
             'PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#> PREFIX schema: <http://schema.org/> '
             'SELECT ?item (SAMPLE(?l) AS ?label) (SAMPLE(?d) AS ?description) WHERE { '
             f'?item wdt:P1460 wd:{TYPES[kind][0]} . '
             'OPTIONAL { ?item rdfs:label ?l FILTER(LANG(?l) = "en") } '
             'OPTIONAL { ?item schema:description ?d FILTER(LANG(?d) = "en") } } GROUP BY ?item')
    rows = requests.post(QLEVER, data={'query': query}, timeout=120,
                         headers={'Accept': 'application/sparql-results+json', 'User-Agent': AGENT}
                         ).json()['results']['bindings']
    found = sorted(((row['item']['value'].rsplit('/', 1)[1], row.get('label', {}).get('value', ''),
                     row.get('description', {}).get('value', '')) for row in rows),
                   key=lambda entry: int(entry[0][1:]))
    OUT.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(found, indent=1, ensure_ascii=False))
    return found


def to_post(payload):
    '''What the upload would post (as tests/e2e/test_round_trip.py): new items, statements and aliases not there.'''
    return {'items': sorted((entry.get('label'), entry.get('description'))
                            for key, entry in payload.items() if key.startswith('Item') and not entry.get('id')),
            'statements': sorted((entry['url'].split('/entities/items/', 1)[-1], json.dumps(entry['payload'])[:300])
                                 for key, entry in payload.items()
                                 if key.startswith('RELATION') and entry.get('exists') != 'true'),
            'aliases': sorted((entry['url'].split('/entities/items/', 1)[-1], str(entry['payload']))
                              for key, entry in payload.items()
                              if key.startswith('ALIAS') and entry.get('exists') != 'true')}


def check(kind, qid, label, description):
    '''The result of selecting and previewing the portal item *qid*.'''
    _, catalog, qkey, item_type = TYPES[kind]
    result = {'qid': qid, 'label': label, 'description': description, 'time': time.strftime('%Y-%m-%dT%H:%M:%S')}
    start, sent = time.monotonic(), len(SENT)
    project = Project.objects.create(title=f'portal check {qid}', site=Site.objects.get_current(),
                                     catalog=RDMOCatalog.objects.get(uri__endswith=catalog))
    try:
        cache.clear()
        text = f'{label} ({description}) [mardi]' if description else f'{label} [mardi]'
        select(project, qkey, item_type, f'mardi:{qid}', text)
        result['answers'] = project.values.count()
        found, gate = preview(project)
        result['duplicates'] = [{'name': row.duplicate.item.get('Name'), 'qid': row.duplicate.qid,
                                 'action': row.action, 'reasons': [str(reason) for reason in row.reasons]}
                                for row in found.rows]
        result['problems'] = [str(problem) for problem in gate.problems]
        result['hints'] = [str(hint) for hint in gate.hints]
        result['unreachable'] = str(gate.unreachable) if gate.unreachable else None
        result['internal'] = gate.internal
        if gate.payload is not None:
            result['to_post'] = to_post(gate.payload)
    except Exception:  # pylint: disable=broad-exception-caught
        result['error'] = traceback.format_exc()
    finally:
        project.delete()
    result['seconds'] = round(time.monotonic() - start, 1)
    result['requests'] = len(SENT) - sent
    return result


def done(path):
    if not path.exists():
        return False
    if not os.environ.get('RETRY'):
        return True
    result = json.loads(path.read_text())
    return not (result.get('error') or result.get('unreachable'))


def test_portal_items(db, monkeypatch, django_db_setup):  # noqa: F811
    kind = os.environ['TYPE']
    assert kind in TYPES, f'TYPE is one of {", ".join(TYPES)}'
    polite(monkeypatch)
    listed = items(kind)
    start, stop = int(os.environ.get('START', 0)), int(os.environ.get('STOP', len(listed)))
    folder = OUT / kind
    folder.mkdir(parents=True, exist_ok=True)
    print(f'\n{kind}: {len(listed)} items on the portal, checking {start}:{stop} -> {folder}')
    for number, (qid, label, description) in enumerate(listed[start:stop], start + 1):
        path = folder / f'{qid}.json'
        if done(path):
            continue
        result = check(kind, qid, label, description)
        path.write_text(json.dumps(result, indent=1, ensure_ascii=False, default=str))
        posted = result.get('to_post') or {}
        print(f"{number:5}/{len(listed)} {qid:11} {result['seconds']:6}s {result['requests']:4} req  "
              f"problems {len(result.get('problems') or []):2}  hints {len(result.get('hints') or []):2}  "
              f"dupl {len(result.get('duplicates') or []):2}  "
              f"post {sum(len(value) for value in posted.values()) if 'to_post' in result else '-':>3}"
              f"{'  UNREACHABLE' if result.get('unreachable') else ''}"
              f"{'  ERROR ' + result['error'].strip().splitlines()[-1][:120] if result.get('error') else ''}",
              flush=True)
