'''Every item filled from a batch query has its own label and description from the query (#229).

The batch queries of the pages (36 of them: the MaRDI Portal's and Wikidata's)
select ``?item_label`` and ``?item_description``, in English, else "mul";
QueryBatch hands them to the instance.
'''
import re
from pathlib import Path

import pytest

from MaRDMO.algorithm.models import Benchmark
from MaRDMO.model.models import MathematicalModel

PACKAGE = Path(__file__).parents[2] / 'MaRDMO'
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
