'''The questionnaire releases of the series (.github/scripts/questionnaire_series.py, #294).'''
import importlib.util
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parents[2] / '.github' / 'scripts' / 'questionnaire_series.py'
spec = importlib.util.spec_from_file_location('questionnaire_series', SCRIPT)
series = importlib.util.module_from_spec(spec)
spec.loader.exec_module(series)


def release(tag, draft=False, prerelease=False):
    return {'tag_name': tag, 'draft': draft, 'prerelease': prerelease}


def test_the_published_releases_of_the_series_oldest_first():
    releases = [release('v2.5.10'), release('v2.4.0'), release('v2.5.2'), release('v2.5.0'),
                release('v2.5.3', draft=True), release('v2.5.4', prerelease=True), release('v2.50.0'),
                release('v2.5.1-rc1'), release('v12.5.0')]
    assert series.releases_of('2.5', releases) == ['v2.5.0', 'v2.5.2', 'v2.5.10']


def test_a_series_without_release():
    assert series.releases_of('2.6', [release('v2.5.0')]) == []


@pytest.mark.skipif(sys.version_info < (3, 11), reason='tomllib (the workflow runs on the runner\'s Python)')
def test_the_series_of_the_pyproject():
    assert series.series_of('[tool.mardmo]\nquestionnaire = "2.5"\n') == '2.5'
    with pytest.raises(AssertionError):
        series.series_of('[tool.mardmo]\nquestionnaire = "2.5.0"\n')
    assert series.series_of((SCRIPT.parents[2] / 'pyproject.toml').read_text(encoding='utf-8'))
