"""Real DOIs through everything #158 does with a publication: dropdown, citation, duplicates, twins.

Run with pytest in the plugin's test environment (read-only, a pause before
every request; nothing is posted, no project is made):

    cd ~/Work/MaRDMO-Plugin
    QUESTIONNAIRE=~/Work/MaRDMO-Questionnaire/catalog \\
        pytest dev-tests/publication_dois.py --force-enable-socket -p no:cacheprovider -q -s

Per entry of items.json "publication_dois" (``typed`` is what the user types):

1. the dropdown (``publication_options``), with the dropdown's own timeout:
   what it offers, and how long it took;
2. the citation (``get_citation``): the sources that know the DOI, the one
   used, what it lacks (title, date, journal, authors);
3. the duplicate check before the export (``find_publications_by_doi``);
4. for a DOI Wikidata knows: the Wikidata publication's portal item
   (``publication_twins``), as when a page is filled.

Findings are contradictions between them (the dropdown offers a new or a
Wikidata publication the portal has; the citation is from the portal, the
dropdown did not offer it; ...), slow or failed searches, and citations
without title or authors.  Writes results/publication-dois.json; prints a
table and the findings.  Environment: LIMIT, ONLY (comma-separated numbers).
"""
import json
import os
import time
from pathlib import Path

import pytest
from django.core.cache import cache

from MaRDMO.components import dropdowns as queries
from MaRDMO.components.fill.base import publication_twins
from MaRDMO.components.publication.utils import get_citation
from MaRDMO.components.publication.worker import CITATION_SOURCES, best_citation
from MaRDMO.core.ids import NEW_DOI, arxiv_doi, publication_identifier
from MaRDMO.core.entities import Relatant
from MaRDMO.sources.portal import find_publications_by_doi
from tests.conftest import questionnaire  # noqa: F401
from tests.db.conftest import django_db_setup  # noqa: F401
from tools.synthetic.writer import SENT, polite

HERE = Path(__file__).parent


def publication_doi(text):
    '''The DOI of the identifier *text* (an arXiv ID's DOI, a Zenodo record's), or ``None``.

    Was ``MaRDMO.core.ids.publication_doi``, which the package no longer uses (#219).
    '''
    identifier = publication_identifier(text)
    if identifier is None or identifier[0] in ('zbmath', 'zenodo'):
        return None
    return arxiv_doi(identifier[1]) if identifier[0] == 'arxiv' else identifier[1]
OUT = HERE / 'results' / 'publication-dois.json'
SLOW = 3  # seconds: a dropdown search slower than this is reported


def entries():
    items = json.loads((HERE / 'items.json').read_text(encoding='utf-8'))['publication_dois']
    only = {int(number) for number in os.environ.get('ONLY', '').split(',') if number}
    chosen = [(number, entry) for number, entry in enumerate(items, 1) if not only or number in only]
    return chosen[:int(os.environ['LIMIT'])] if os.environ.get('LIMIT') else chosen


def dropdown(typed):
    '''``(options, seconds, failed sources)`` of the dropdown for *typed*, searched afresh.'''
    cache.clear()
    failed = []
    real = queries._items_with_statement

    def watched(source, statement):
        try:
            return real(source, statement)
        except Exception as error:
            failed.append(f'{source}: {type(error).__name__}')
            raise
    queries._items_with_statement = watched
    try:
        start = time.monotonic()
        options = queries.publication_options(typed)
        return options, time.monotonic() - start, failed
    finally:
        queries._items_with_statement = real


def lacks(citation):
    if citation is None:
        return ['citation']
    missing = [name for name in ('title', 'date') if not getattr(citation, name)]
    if not citation.journal:
        missing.append('journal')
    if not citation.authors:
        missing.append('authors')
    return missing


def check(number, entry):
    typed = entry['typed']
    doi = publication_doi(typed)
    result = {'number': number, 'typed': typed, 'group': entry['group'], 'doi': doi, 'findings': []}
    findings = result['findings']
    options, seconds, failed = dropdown(typed)
    result.update(offered=[(option['id'], option['text'][:70]) for option in options],
                  seconds=round(seconds, 2), failed=failed)
    if failed:
        findings.append(f'search failed ({", ".join(failed)})')
    if seconds > SLOW:
        findings.append(f'dropdown took {seconds:.1f} s')
    expected = entry.get('expect')
    if not doi:
        if options:
            findings.append('offered something without an identifier')
        return result
    offered = options[0]['id'] if options else None
    kind = ('new' if (offered or '').startswith(NEW_DOI) else (offered or 'nothing').split(':')[0])
    result['kind'] = kind
    if expected and expected != kind:
        findings.append(f'expected {expected}, offered {kind}')
    if len(options) > 1:
        findings.append(f'{len(options)} options')
    if entry.get('invalid'):
        return result

    citations = get_citation(doi.upper())
    known = [source for source in CITATION_SOURCES if citations.get(source)]
    citation = best_citation(citations)
    result.update(known=known, used=known[0] if known else None, lacks=lacks(citation),
                  title=(citation.title or citation.label or '')[:70] if citation else '')
    if citations.get('mardi') and kind != 'mardi':
        findings.append(f'the portal has its citation ({citations["mardi"].id}), the dropdown offered {kind}')
    if citations.get('wikidata') and kind == 'new':
        findings.append(f'Wikidata has its citation ({citations["wikidata"].id}), the dropdown offered new')
    if kind == 'mardi' and citations.get('mardi') and citations['mardi'].id != offered:
        findings.append(f'dropdown {offered}, citation {citations["mardi"].id}')
    if not known:
        findings.append('no source knows it')
    elif {'title', 'authors'} & set(result['lacks']):
        findings.append(f'citation ({known[0]}) without {", ".join(sorted({"title", "authors"} & set(result["lacks"])))}')

    try:
        duplicate = find_publications_by_doi([doi]).get(doi.upper())
    except Exception as error:
        duplicate = f'failed: {type(error).__name__}'
        findings.append(f'duplicate check {duplicate}')
    result['duplicate'] = duplicate[0] if isinstance(duplicate, tuple) else duplicate
    if isinstance(duplicate, tuple) and kind != 'mardi':
        findings.append(f'the duplicate check finds {duplicate[0]}, the dropdown offered {kind}')
    if kind == 'mardi' and duplicate is None:
        findings.append('offered from the portal, the duplicate check does not find it')
    if isinstance(duplicate, tuple) and kind == 'mardi' and f'mardi:{duplicate[0]}' != offered:
        findings.append(f'dropdown {offered}, duplicate check mardi:{duplicate[0]} (several on the portal?)')

    _, on_wikidata = queries.find_publications('doi', doi)
    if on_wikidata:
        wikidata = on_wikidata[0]['id']
        twin, = publication_twins([Relatant(wikidata, 'x', 'y')])
        result['twin'] = (wikidata, twin.id)
        if kind == 'mardi' and twin.id != offered:
            findings.append(f'Wikidata {wikidata} becomes {twin.id}, the dropdown offered {offered}')
        if kind != 'mardi' and twin.id.startswith('mardi:'):
            findings.append(f'Wikidata {wikidata} becomes {twin.id}, the dropdown offered {kind}')
    return result


@pytest.mark.django_db
def test_publication_dois(monkeypatch):
    polite(monkeypatch)
    SENT.clear()
    results = []
    for number, entry in entries():
        try:
            results.append(check(number, entry))
        except Exception as error:  # noqa: BLE001 (report and go on)
            results.append({'number': number, 'typed': entry['typed'], 'group': entry['group'],
                            'findings': [f'error: {type(error).__name__}: {error}'[:300]]})
        row = results[-1]
        print(f"{row['number']:>3} {row['group'][:18]:<18} {row['typed'][:44]:<44} "
              f"{row.get('kind', '-'):<8} {row.get('seconds', '-'):>5} {row.get('used') or '-':<9} "
              f"{','.join(row.get('lacks') or []) or '-'}")
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(results, indent=1, ensure_ascii=False, default=str) + '\n', encoding='utf-8')
    print(f'\n{len(results)} DOIs, {len(SENT)} requests; findings:')
    for row in results:
        for finding in row['findings']:
            print(f"  {row['number']:>3} {row['typed'][:50]}: {finding}")
