'''What the shared code still knows of single catalogs: words of their sections and item classes, counted per file.

The shared code (all but the catalogs' packages) is to become neutral: what
is special about models, algorithms or workflows belongs to the declarations
and code of their packages.  :data:`KNOWN` is how often each file still names
them, and may only get smaller: a new use in the shared code fails, and so
does a number that is too high after a move (write the smaller one here).

Counted are texts (``'quantity'``, ``'mathematical model'``, the paths of
their attributes), the names of functions, classes and constants, and the
uses of the two ontologies; not comments, docstrings and local variables.
Publications are shared by all catalogs and not counted.
'''
import ast
import re
from pathlib import Path

import pytest

import MaRDMO
from MaRDMO.core.catalogs import CATALOG_PACKAGES

PACKAGE = Path(MaRDMO.__file__).parent

SECTIONS = {
    'model', 'task', 'formulation', 'quantity', 'quantity kind', 'quantitykind', 'problem', 'algorithm', 'software',
    'benchmark', 'workflow', 'processstep', 'dataset', 'hardware', 'cpu', 'instrument', 'programminglanguage',
    'algorithmictask', 'academicdiscipline',
}
CLASSES = {
    'mathematical model', 'computational task', 'formula', 'kind of quantity', 'academic discipline',
    'research problem', 'research field', 'mathematical formulation', 'algorithmic task', 'research workflow',
    'process step', 'computer hardware', 'cpu model', 'data set', 'research tool', 'programming language',
    'experimental method', 'experimental equipment', 'mathmoddb', 'mathalgodb',
}
# A section's path: "domain/quantity/…", "quantity/element/symbol"
PATH = re.compile(rf'(?:^|domain/)(?:{"|".join(sorted(SECTIONS - {"quantity kind"}))})(?:/|$)')
# In the name of a function, class or constant
NAMES = ('algorithm', 'software', 'benchmark', 'quantity', 'quantitykind', 'hardware', 'workflow', 'formula_sections',
         'formulation', 'mathmoddb', 'mathalgodb')
# Files with "quantity" only as Wikibase's datatype, not as a section (curation.py has both: counted)
DATATYPE = {'export/payload/claims.py', 'export/payload/statements.py', 'export/payload/validation.py',
            'export/upload.py'}

KNOWN = {
    'benchmark.py': 12,
    'components/dropdowns.py': 3,
    'components/embed.py': 2,
    'components/fill/adders.py': 3,
    'components/fill/base.py': 33,
    'components/tex_check.py': 4,
    'components/validators.py': 2,
    'core/catalogs.py': 6,
    'core/constants.py': 20,
    'core/entities.py': 4,
    'core/markers.py': 81,
    'core/properties.py': 2,
    'core/searches.py': 143,
    'core/tabs.py': 17,
    'exchange/preview.py': 55,
    'export/checks.py': 47,
    'export/curation.py': 11,
    'export/success.py': 18,
    'export/worker.py': 25,
    'project/pages.py': 14,
}


def _docstrings(tree):
    '''The nodes of the texts that are a statement of their own: docstrings, also of constants.'''
    return {id(node.value) for node in ast.walk(tree) if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant)}


def words(source, datatype=False):
    '''``[(line, word)]``: the words of single catalogs in the Python code *source*.'''
    tree = ast.parse(source)
    left_out = _docstrings(tree)
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in left_out:
            text = node.value.lower()
            if datatype and text == 'quantity':
                continue
            # A name of the exchange format (``mathematical-model``) is the same word
            if text in SECTIONS | CLASSES or text.replace('-', ' ') in CLASSES or PATH.search(text):
                found.append((node.lineno, node.value))
        named = []
        if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
            named = [node.name]
        elif isinstance(node, ast.Assign):
            named = [target.id for target in node.targets if isinstance(target, ast.Name) and target.id.isupper()]
        elif isinstance(node, ast.Call):
            called = getattr(node.func, 'id', '')
            named = [called] if called in ('get_mathmoddb', 'get_mathalgodb') else []
        found += [(node.lineno, name) for name in named
                  if any(word in name.lower().replace('quantity_amount', '') for word in NAMES)]
    return sorted(found)


def shared_files():
    '''``{path in the package: source}`` of the shared code.'''
    files = {path.relative_to(PACKAGE): path for path in sorted(PACKAGE.rglob('*.py'))}
    return {str(name): path.read_text(encoding='utf-8') for name, path in files.items()
            if name.parts[0] not in (*CATALOG_PACKAGES, 'migrations')}


def test_the_shared_code_names_single_catalogs_no_more_than_before():
    found = {name: words(source, name in DATATYPE) for name, source in shared_files().items()}
    more = {name: hits for name, hits in found.items() if len(hits) > KNOWN.get(name, 0)}
    assert not more, f'words of a catalog in the shared code; they belong to its package: {more}'


def test_the_numbers_are_lowered_after_a_move():
    found = {name: len(words(source, name in DATATYPE)) for name, source in shared_files().items()}
    lower = {name: found.get(name, 0) for name, number in KNOWN.items() if found.get(name, 0) < number}
    assert not lower, f'KNOWN is too high; the numbers now: {lower}'


@pytest.mark.parametrize('source, number', [
    ("x = 'quantity'", 1),
    ("x = f'{BASE}domain/quantity/is-quantity-or-quantity-kind'", 1),
    ("x = {'Mathematical Model': 1}", 1),
    ("def _quantity_kind(): pass", 1),
    ("x = get_mathmoddb().get(key='approximates')", 1),
    ("ALGORITHM_PROPS = {}", 1),
    ("'''The quantity'''\n# model\nquantity = 1", 0),
    ("x = 'publication'", 0),
    ("x = 'The model of the page'", 0),
])
def test_what_is_counted(source, number):
    assert len(words(source)) == number
