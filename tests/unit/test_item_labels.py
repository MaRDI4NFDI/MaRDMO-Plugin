'''Every item filled from a batch query has its own label and description from the query (#229).

The batch queries of the pages (36 of them: the MaRDI Portal's and Wikidata's)
select ``?item_label`` and ``?item_description``, in English, else "mul";
QueryBatch hands them to the instance.  The page of every item is named once,
from them (name_pages; a publication after its citation query); its fallback
(the related item's data, or the selected text) only where they are missing.
'''
import re
from pathlib import Path

import pytest

from MaRDMO.algorithm.entities import Benchmark
from MaRDMO.model.entities import MathematicalModel

PACKAGE = Path(__file__).parents[2] / 'MaRDMO'
# The questions of the page name_pages names (its tab attribute marks the page filled, #241)
TASK = {'Task': {'uri': 'domain/task'}}
# The batch queries of the pages: the first part of a split portal query, every other one whole
PAGES = ['model', 'model-basics', 'formulation', 'formulation-basics', 'task', 'task-basics', 'quantity']
QUERIES = sorted(
    [PACKAGE / 'model' / 'queries' / 'split' / f'{name}_mardi_1.sparql' for name in PAGES]
    + [PACKAGE / 'model' / 'queries' / f'{name}_wikidata.sparql' for name in PAGES]
    + [PACKAGE / folder / 'queries' / f'{name}_{source}.sparql'
       for folder, names in (('model', ['field', 'problem', 'problem-basics']), ('algorithm', ['benchmark', 'problem']),
                             ('components/fill', ['algorithm', 'software']),
                             ('workflow', ['workflow', 'process_step', 'data_set', 'hardware']))
       for name in names for source in ('mardi', 'wikidata')])


@pytest.mark.parametrize('path', QUERIES, ids=lambda path: str(path.relative_to(PACKAGE)))
def test_the_batch_queries_of_the_pages_select_the_items_label_and_description(path):
    text = path.read_text(encoding='utf-8')
    assert 'AS ?item_label)' in text and 'AS ?item_description)' in text
    assert re.search(r'\?id rdfs:label \?itemLabelEn \. FILTER\(LANG\(\?itemLabelEn\) = "en"\)', text)
    assert re.search(r'\?id schema:description \?itemDescriptionMul', text)


def test_the_instances_get_the_label_and_description_of_their_row():
    rows = [{'qid': {'value': 'mardi:Q1'}, 'item_label': {'value': 'heat equation'},
             'item_description': {'value': 'partial differential equation'}},
            {'qid': {'value': 'mardi:Q2'}}]
    models = MathematicalModel.from_query_batch(rows)
    assert (models['mardi:Q1'].item_label, models['mardi:Q1'].item_description) == (
        'heat equation', 'partial differential equation')
    assert (models['mardi:Q2'].item_label, models['mardi:Q2'].item_description) == (None, None)
    assert Benchmark.from_query_batch([{'qid': {'value': 'wikidata:Q3'}, 'item_label': {'value': 'LINPACK'}}])[
        'wikidata:Q3'].item_label == 'LINPACK'


class _Data:
    def __init__(self, label=None, description=None):
        self.item_label, self.item_description = label, description


@pytest.fixture
def written(monkeypatch):
    '''The ``(label, description, item_type, index)`` that add_basics is called with, in order.'''
    calls = []

    def add_basics(project, label, description, questions, item_type, index=(None, None)):
        calls.append((label, description, item_type, index))
    monkeypatch.setattr('MaRDMO.components.fill.base.add_basics', add_basics)
    monkeypatch.setattr('MaRDMO.components.publication.handlers.add_basics', add_basics)
    return calls


def test_a_page_is_named_once_from_the_query_else_from_its_fallback(written):
    from MaRDMO.components.fill.base import name_pages
    items = [(('old', 'old text'), 'mardi:Q1', 0), (('old', 'old text'), 'mardi:Q2', 1),
             (('old', 'old text'), 'mardi:Q3', 2)]
    data_by_id = {'mardi:Q1': _Data('heat equation', 'PDE'), 'mardi:Q2': _Data('wave equation')}
    name_pages(None, TASK, items, data_by_id, 'Task')
    assert written == [('heat equation', 'PDE', 'Task', (0, 0)), ('wave equation', 'old text', 'Task', (0, 1)),
                       ('old', 'old text', 'Task', (0, 2))]


def test_a_failed_query_names_every_page_from_its_fallback(written):
    from MaRDMO.components.fill.base import name_pages
    name_pages(None, TASK, [(('a', 'b'), 'mardi:Q1', 3)], {}, 'Task')
    assert written == [('a', 'b', 'Task', (0, 3))]


def test_the_fallback_of_a_selected_text_are_its_parts():
    from MaRDMO.components.fill.base import _fallback
    assert _fallback('Navier-Stokes (incompressible) () [mardi]') == ('Navier-Stokes (incompressible)', '')
    assert _fallback('Euler method (numerical method) [wikidata]') == ('Euler method', 'numerical method')


@pytest.mark.parametrize('row, label, description', [
    ({'label': {'value': 'On graphs'}, 'description': {'value': 'scientific article'}}, 'On graphs', 'scientific article'),
    ({'label': {'value': 'No Label Provided!'}, 'description': {'value': 'No Description Provided!'}}, None, None),
    ({}, None, None),
])
def test_the_placeholders_of_the_citation_query_are_no_values(row, label, description):
    from MaRDMO.components.publication.handlers import _row_value
    assert (_row_value(row, 'label'), _row_value(row, 'description')) == (label, description)


@pytest.mark.parametrize('rows, expected', [
    ({'mardi:Q1': {'publication': {'value': 'x/Q1'}, 'label': {'value': 'On graphs'},
                   'description': {'value': 'No Description Provided!'}}}, ('On graphs', 'article')),
    ({}, ('Graphs', 'article')),
])
def test_a_publication_is_named_once_after_its_citation_query(monkeypatch, written, rows, expected):
    from MaRDMO.components.publication import handlers
    monkeypatch.setattr(handlers, 'clean_background_data', lambda **kwargs: None)
    monkeypatch.setattr(handlers, '_query_citations', lambda source, ids: rows)
    monkeypatch.setattr(handlers, 'publication_entrytypes', lambda ids: {})
    monkeypatch.setattr(handlers.Information, '_write_citation', lambda *args: None)
    information = handlers.Information.__new__(handlers.Information)
    information.questions = {'Publication': {'uri': 'domain/publication'}}
    information.fill_citation(None, 'Graphs (article) [mardi]', 'mardi:Q1', 4)
    assert written == [(*expected, 'Publication', (4, ''))]


def test_an_own_publication_is_not_named_by_the_citation(monkeypatch, written):
    from MaRDMO.components.publication import handlers
    monkeypatch.setattr(handlers, 'clean_background_data', lambda **kwargs: None)
    information = handlers.Information.__new__(handlers.Information)
    information.questions = {'Publication': {'uri': 'domain/publication'}}
    information.fill_citation(None, 'My paper [project]', 'user:abc', 0)
    information.fill_citation(None, '', 'mardi:Q1', 1)
    assert written == []
