'''Every publication of paper_corpus.json, selected by its identifier and previewed as the user does.

Per publication: a documentation of the model catalog on the test database
(nothing reaches a real RDMO database) with a small portal model (Non-negative
Matrix Factorization, Q115288) and the publication, which documents it.  The
publication is typed into its dropdown as the user types it; what the dropdown
offers is recorded and its first option chosen.  Then the preview as the user
opens it (the citation lookup, duplicates, checks, the export's own checks;
tests/db/test_synthetic_build.py).  Nothing is posted.

Read-only towards the portal, Wikidata and the citation services, with a
pause before each request and the test user agent.  Run from the plugin's
repository root::

    S=<scratchpad>; PYTHONPATH=$S/plugins QUESTIONNAIRE=~/Work/MaRDMO-Questionnaire/catalog PAPERS=1 \\
        pytest dev-tests/paper_check.py --force-enable-socket -p ua_swap -s -p no:cacheprovider

Environment:

- PAPERS=1: run (else skipped)
- SOURCE: only the corpus entries of this source (crossref, datacite, arxiv,
  zbmath, zenodo)
- START, STOP: the slice of the corpus (default all); publications with a
  result already are skipped
- NUMBERS: only these corpus entries (comma-separated places), e.g. for a trial
- RETRY=1: check again those whose result has an error or an unreachable service
- OUT: the results folder (default dev-tests/results/paper-check)

Results: ``<OUT>/<number>.json`` per corpus entry (its place in the corpus);
``paper_check_report.py`` sums them up.
'''
import json
import os
import time
import traceback
from pathlib import Path

import pytest
from django.contrib.sites.models import Site
from django.core.cache import cache
from rdmo.projects.models import Project, Value
from rdmo.questions.models import Catalog as RDMOCatalog

from tests.conftest import empty_cache, english, questionnaire  # noqa: F401  (fixtures)
from tests.db.conftest import django_db_setup  # noqa: F401  (fixture)
from tests.db.test_synthetic_build import preview
from tools.synthetic.catalog import DOMAIN, Catalog
from tools.synthetic.writer import SENT, Documentation, Portal, Tab, polite

pytestmark = pytest.mark.skipif(os.environ.get('PAPERS') != '1', reason='set PAPERS=1 (see the module)')

HERE = Path(__file__).parent
CORPUS = HERE / 'paper_corpus.json'
OUT = Path(os.environ.get('OUT') or HERE / 'results' / 'paper-check')
CATALOG = 'mardmo-model-catalog'
MODEL = Portal('Q115288', 'Non-negative Matrix Factorization')


class NotOffered(Exception):
    '''The dropdown offers nothing for the typed identifier.'''


class Picked:
    '''A publication typed into its dropdown; the first option is chosen.'''

    def __init__(self, typed):
        self.typed = typed
        self.options = None


_choose = Tab._selection  # pylint: disable=protected-access


def selection(self, question, item):
    '''The writer's selection; for a :class:`Picked` publication the first option offered.'''
    if not isinstance(item, Picked):
        return _choose(self, question, item)
    options = self.doc.options(question, item.typed)
    item.options = [{'id': option['id'], 'text': option['text']} for option in options[:10]]
    if not options:
        raise NotOffered(item.typed)
    return {'text': options[0]['text'], 'external_id': options[0]['id']}


def page_answers(project, section, index):
    '''``{attribute: [text or external ID]}`` of the page *index* of *section*.'''
    found = {}
    values = Value.objects.filter(project=project, snapshot=None, attribute__uri__startswith=f'{DOMAIN}{section}/'
                                  ).select_related('attribute', 'option').order_by('set_prefix', 'set_index',
                                                                                  'collection_index')
    for value in values:
        if not (value.set_prefix == str(index) or value.set_prefix.startswith(f'{index}|')
                or (value.set_prefix == '' and value.set_index == index)):
            continue
        key = value.attribute.uri.split(f'/domain/{section}/', 1)[-1]
        shown = value.external_id or value.text or (value.option.uri.rsplit('/', 1)[-1] if value.option else '')
        if value.external_id and value.text:
            shown = f'{value.text} <{value.external_id}>'
        found.setdefault(key, []).append(shown)
    return found


def to_post(payload):
    '''What the upload would post: new items (label, description), statements by property, aliases.'''
    statements = {}
    for key, entry in payload.items():
        if key.startswith('RELATION') and entry.get('exists') != 'true':
            prop = ((entry.get('payload') or {}).get('statement') or {}).get('property', {}).get('id', '?')
            statements[prop] = statements.get(prop, 0) + 1
    return {'items': sorted((entry.get('label'), entry.get('description'))
                            for key, entry in payload.items() if key.startswith('Item') and not entry.get('id')),
            'statements': statements,
            'aliases': sum(1 for key, entry in payload.items()
                           if key.startswith('ALIAS') and entry.get('exists') != 'true')}


def check(number, entry):
    result = {'number': number, **entry, 'time': time.strftime('%Y-%m-%dT%H:%M:%S')}
    start, sent = time.monotonic(), len(SENT)
    project = Project.objects.create(title=f'paper check {number}', site=Site.objects.get_current(),
                                     catalog=RDMOCatalog.objects.get(uri__endswith=CATALOG))
    picked = Picked(entry['typed'])
    try:
        cache.clear()
        doc = Documentation(project, Catalog.read(os.environ['QUESTIONNAIRE'], CATALOG))
        model = doc.tab('model', 'MM1', MODEL)
        page = doc.tab('publication', 'P1', picked)
        result['offered'] = picked.options
        result['chosen'] = picked.options[0]['id']
        page.block('publication-to-entity', {'entity-relation': 'documents', 'entity-relatant': [model]})
        result['filled'] = page_answers(project, 'publication', page.index)
        found, gate = preview(project)
        result['after preview'] = page_answers(project, 'publication', page.index)
        result['duplicates'] = [{'name': row.duplicate.item.get('Name'), 'qid': row.duplicate.qid,
                                 'action': row.action, 'reasons': [str(reason) for reason in row.reasons]}
                                for row in found.rows]
        result['problems'] = [str(problem) for problem in gate.problems]
        result['hints'] = [str(hint) for hint in gate.hints]
        result['unreachable'] = str(gate.unreachable) if gate.unreachable else None
        result['internal'] = gate.internal
        if gate.payload is not None:
            result['to_post'] = to_post(gate.payload)
    except NotOffered:
        result['offered'] = picked.options
        result['not offered'] = True
    except Exception:  # pylint: disable=broad-exception-caught
        result['offered'] = picked.options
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


def test_papers(db, monkeypatch, django_db_setup):  # noqa: F811
    polite(monkeypatch)
    monkeypatch.setattr(Tab, '_selection', selection)
    corpus = json.loads(CORPUS.read_text())
    start, stop = int(os.environ.get('START', 0)), int(os.environ.get('STOP', len(corpus)))
    OUT.mkdir(parents=True, exist_ok=True)
    print(f'\n{len(corpus)} publications in the corpus, checking {start}:{stop} -> {OUT}')
    for number, entry in enumerate(corpus[start:stop], start):
        if os.environ.get('SOURCE') and entry['source'] != os.environ['SOURCE']:
            continue
        if os.environ.get('NUMBERS') and str(number) not in os.environ['NUMBERS'].split(','):
            continue
        path = OUT / f'{number:04}.json'
        if done(path):
            continue
        result = check(number, entry)
        path.write_text(json.dumps(result, indent=1, ensure_ascii=False, default=str))
        posted = result.get('to_post') or {}
        print(f"{number:5} {entry['source']:8} {entry['typed'][:45]:45} -> {(result.get('chosen') or '-')[:28]:28} "
              f"{result['seconds']:6}s {result['requests']:4} req  problems {len(result.get('problems') or []):2}  "
              f"new {len(posted.get('items') or []) if 'to_post' in result else '-':>2}"
              f"{'  NOT OFFERED' if result.get('not offered') else ''}"
              f"{'  UNREACHABLE' if result.get('unreachable') else ''}"
              f"{'  ERROR ' + result['error'].strip().splitlines()[-1][:100] if result.get('error') else ''}",
              flush=True)
