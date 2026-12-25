'''The installation instructions in the README agree with the package and the questionnaire.

docs/index.md includes these sections of the README (pymdownx.snippets), so
the documentation is checked with them.  The versions come from the package
metadata (pyproject.toml), which works without tomllib on Python 3.10.
'''
import importlib
import re
from importlib.metadata import metadata, requires
from pathlib import Path

import pytest

README = (Path(__file__).parents[2] / 'README.md').read_text(encoding='utf-8')


def section(name):
    '''A README section between the snippet markers <!-- --8<-- [start:name] --> and [end:name].'''
    match = re.search(rf'<!-- --8<-- \[start:{name}\] -->(.*?)<!-- --8<-- \[end:{name}\] -->', README, re.S)
    assert match, f'README section {name!r} is missing'
    return match.group(1)


def minimum(specifier):
    match = re.fullmatch(r'>=\s*([\d.]+(?:rc\d+)?)', specifier.strip())
    assert match, f'expected a minimum version (>=x.y), got {specifier!r}'
    return match.group(1)


def bounds(specifier):
    '''(minimum, upper bound or None) of a specifier such as ``>=3.0.0rc1,<4`` (in any order).'''
    parts = [part.strip() for part in specifier.split(',')]
    upper = [part[1:].strip() for part in parts if part.startswith('<')]
    [low] = [part for part in parts if part.startswith('>=')]
    assert len(parts) == 1 + len(upper) and len(upper) <= 1, f'expected >=x.y and at most <z, got {specifier!r}'
    return minimum(low), (upper[0] if upper else None)


def test_python_version():
    version = minimum(metadata('MaRDMO')['Requires-Python'])
    assert f'Python {version} or later' in section('requirements')


def test_rdmo_version():
    [rdmo] = [r for r in requires('MaRDMO') if re.match(r'rdmo\b', r, re.I) and 'extra' not in r]
    version, upper = bounds(re.sub(r'^rdmo', '', rdmo, flags=re.I))
    assert f'RDMO {version} or later' in section('requirements')
    if upper:
        assert f'not RDMO {upper}' in section('requirements')
    # and in the badge
    assert f'RDMO-%E2%89%A5%20{version}-blue' in README


def classes(text):
    '''(key, dotted path) of the entries of PROJECT_EXPORTS and PROJECT_IMPORTS (dictionaries since RDMO 3).'''
    return re.findall(r"'([\w-]+)':\s*'(MaRDMO\.[\w.]+)'", text)


@pytest.mark.parametrize('key, path', classes(section('install')), ids=lambda value: value)
def test_class_exists(key, path):
    module, name = path.rsplit('.', 1)
    assert hasattr(importlib.import_module(module), name), f'{path} ({key}) does not exist'


def test_the_export_providers_are_listed():
    assert {key for key, _ in classes(section('install'))} >= {'wikibase', 'wikibase-search', 'mardmo-document'}


def test_the_import_is_listed():
    '''The import of a MaRDMO document is in PROJECT_IMPORTS (RDMO 3 has no PROJECT_IMPORTS_LIST).'''
    install = section('install')
    assert "PROJECT_IMPORTS.update({\n    'mardmo-document': 'MaRDMO.documents.DocumentImport'," in install
    assert 'PROJECT_IMPORTS_LIST' not in install


def test_option_set_providers_come_from_mardmo():
    install = section('install')
    assert 'from MaRDMO.optionsets import OPTIONSET_PROVIDERS as MARDMO_OPTIONSET_PROVIDERS' in install
    assert 'OPTIONSET_PROVIDERS.update(MARDMO_OPTIONSET_PROVIDERS)' in install


def test_the_middleware_of_the_interview_is_named():
    install = section('install')
    assert "MIDDLEWARE += ['MaRDMO.middleware.MaRDMOInterview']" in install
    # The alternative for a theme (#349)
    assert '{% mardmo_interview_scripts project %}' in install
    assert hasattr(importlib.import_module('MaRDMO.middleware'), 'MaRDMOInterview')


def test_questionnaire_files_are_imported(questionnaire):
    imported = re.findall(r'catalog/([\w-]+\.xml)', section('questionnaire'))
    assert len(imported) == len(set(imported))
    assert sorted(imported) == sorted(path.name for path in questionnaire.path.glob('*.xml'))


def test_the_badges_show_workflows_that_exist():
    '''Every workflow badge of the README names a workflow of the repository.

    The nightly checks (e2e, live check) have no badge: the live check fails now
    and then because a service does not answer, and reports through its issue.
    '''
    workflows = Path(__file__).parents[2] / '.github' / 'workflows'
    named = set(re.findall(r'actions/workflow/status/MaRDI4NFDI/MaRDMO-Plugin/([\w-]+\.yml)\?', README))
    assert named == {'tests.yml', 'docs.yml', 'codeql.yml'}
    assert all((workflows / name).exists() for name in named)
    assert 'MaRDMO-Plugin%2Fbadges%2Fcoverage.json' in README
    # pre-commit.ci runs the hooks of the repository's config
    assert 'results.pre-commit.ci/badge/github/MaRDI4NFDI/MaRDMO-Plugin/main.svg' in README
    assert (workflows.parents[1] / '.pre-commit-config.yaml').exists()


ROOT = Path(__file__).parents[2]


def questionnaire_series():
    '''[tool.mardmo] questionnaire of pyproject.toml (a regular expression: no tomllib on Python 3.10).'''
    match = re.search(r'^\[tool\.mardmo\][^\[]*?^questionnaire\s*=\s*"(\d+\.\d+)"',
                      (ROOT / 'pyproject.toml').read_text(encoding='utf-8'), re.M | re.S)
    assert match, '[tool.mardmo] questionnaire = "X.Y" is missing in pyproject.toml'
    return match.group(1)


def test_mardmo_knows_its_questionnaire_series():
    '''MaRDMO.QUESTIONNAIRE, written into every document of the exchange format, is the series of pyproject.toml (#358).'''
    import MaRDMO
    assert MaRDMO.QUESTIONNAIRE == questionnaire_series()


def test_the_readme_names_the_questionnaire_series():
    """The series of MaRDMO and of the questionnaire that work together (#294).

    The MaRDMO series may be ahead of __version__, which is raised at the
    release; the release checks that they agree (pypi-publish.yml).
    """
    questionnaire = questionnaire_series()
    assert re.search(rf'MaRDMO \d+\.\d+\.x works with MaRDMO-Questionnaire {re.escape(questionnaire)}\.x',
                     section('requirements'))
    assert f'download its latest {questionnaire}.x release' in section('questionnaire')
