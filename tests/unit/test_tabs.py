'''The name of a tab: its section's prefix and its number (MaRDMO.core.tabs).'''
import re
from pathlib import Path

import pytest

from MaRDMO.core.catalogs import catalog_of, registration_of
from MaRDMO.core.constants import BASE_URI
from MaRDMO.core.tabs import TAB_PREFIXES, tab_name

PACKAGE = Path(__file__).parents[2] / 'MaRDMO'


@pytest.mark.parametrize('catalog, section, set_index, name', [
    ('mardmo-model-catalog', 'model', 0, 'MM1'),
    ('mardmo-model-basics-catalog', 'formulation', 3, 'F4'),
    ('mardmo-model-catalog', 'quantity', 11, 'QQK12'),
    ('mardmo-model-catalog', 'problem', 0, 'RP1'),          # research problem in the model catalogs ...
    ('mardmo-algorithm-catalog', 'problem', 0, 'AT1'),      # ... algorithmic task in the algorithm catalog
    ('mardmo-interdisciplinary-workflow-catalog', 'workflow', 1, 'IW2'),
    ('mardmo-interdisciplinary-workflow-catalog', 'processstep', 0, 'PS1'),
    ('mardmo-algorithm-catalog', 'publication', 4, 'P5'),
])
def test_a_tab_is_called_by_its_prefix_and_number(catalog, section, set_index, name):
    assert tab_name(catalog, f'{BASE_URI}domain/{section}', '', set_index) == name


@pytest.mark.parametrize('catalog, attribute, set_prefix, set_index', [
    ('mardmo-model-catalog', 'domain/model/id', '', 0),          # the ID of a page, not its tab
    ('mardmo-model-catalog', 'domain/model', '0', 0),            # in a set of the page
    ('mardmo-model-catalog', 'domain/benchmark', '', 0),         # not a section of the catalog
    ('mardmo-search-catalog', 'domain/model', '', 0),            # the search has no tabs
    ('another-catalog', 'domain/model', '', 0),                  # not MaRDMO's
    ('mardmo-model-catalog', 'domain/model', '', None),
])
def test_other_answers_have_no_tab_name(catalog, attribute, set_prefix, set_index):
    assert tab_name(catalog, f'{BASE_URI}{attribute}', set_prefix, set_index) is None


@pytest.mark.parametrize('catalog', sorted(TAB_PREFIXES))
def test_the_relation_targets_use_the_prefixes_of_the_tabs(catalog):
    '''A related item MaRDMO adds a page for gets the prefix the tab will have.'''
    targets = registration_of(catalog_of(catalog)).relation_targets()
    found = {target['question_set'].rsplit('/domain/', 1)[1]: target['prefix'] for target in targets.values()}
    assert found and all(TAB_PREFIXES[catalog][section] == prefix for section, prefix in found.items())


def test_the_fill_in_uses_the_prefixes_of_the_tabs():
    '''Every prefix the fill-in writes is one of a section in the table (core.tabs is what counts).'''
    used = set()
    for path in PACKAGE.rglob('*.py'):
        used |= set(re.findall(r"prefix='([A-Z]+)'", path.read_text(encoding='utf-8')))
    used.add('P')                           # publications: f'P{next_idx + 1}'
    known = {prefix for sections in TAB_PREFIXES.values() for prefix in sections.values()}
    assert used and used <= known
