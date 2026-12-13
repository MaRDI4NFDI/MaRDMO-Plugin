'''The release workflow publishes nothing before the tests pass, and the release only after PyPI.

Zenodo archives every published GitHub release, so the release must be the
last step.  A tag push is a "push" event, so tests.yml is told explicitly to
run every combination.
'''
import re
from pathlib import Path

import pytest
import yaml

WORKFLOWS = Path(__file__).parents[2] / '.github' / 'workflows'
UPSTREAM = "github.repository == 'MaRDI4NFDI/MaRDMO-Plugin'"


def load(name):
    workflow = yaml.safe_load((WORKFLOWS / name).read_text(encoding='utf-8'))
    # YAML 1.1 reads the key "on" as True
    workflow['on'] = workflow.pop(True, workflow.get('on'))
    return workflow


@pytest.fixture(scope='module')
def publish():
    return load('pypi-publish.yml')


def needs(job):
    value = job.get('needs', [])
    return {value} if isinstance(value, str) else set(value)


def test_started_by_a_version_tag_or_by_hand(publish):
    assert publish['on'].keys() == {'push', 'workflow_dispatch'}
    assert publish['on']['push'] == {'tags': ['v*']}


def test_tests_run_every_combination_against_the_questionnaire_release(publish):
    tests = publish['jobs']['tests']
    assert tests['uses'] == './.github/workflows/tests.yml'
    assert needs(tests) >= {'check', 'questionnaire'}
    assert tests['with'] == {'full_matrix': True, 'questionnaire_ref': '${{ needs.questionnaire.outputs.tag }}'}


def test_pypi_after_the_tests_only_for_tags_with_trusted_publishing(publish):
    pypi = publish['jobs']['pypi']
    assert needs(pypi) >= {'check', 'tests'}
    assert pypi['if'] == f"github.event_name == 'push' && {UPSTREAM}"
    assert pypi['environment'] == 'pypi'
    assert pypi['permissions'] == {'id-token': 'write'}
    upload = pypi['steps'][-1]['uses']
    assert re.fullmatch(r'pypa/gh-action-pypi-publish@[0-9a-f]{40}', upload)
    assert 'secrets.' not in (WORKFLOWS / 'pypi-publish.yml').read_text(encoding='utf-8')


def test_only_this_repository_releases(publish):
    '''A tag pushed to a fork (rdmorganiser/rdmo-plugins-mardmo) starts nothing; a dry run there publishes nothing.'''
    jobs = publish['jobs']
    for name in ('check', 'questionnaire'):
        assert jobs[name]['if'] == f"{UPSTREAM} || github.event_name == 'workflow_dispatch'"
    # every other job needs one of them, so it is skipped with them
    assert all(needs(job) & {'check', 'questionnaire'} or name == 'release' for name, job in jobs.items()
               if name not in ('check', 'questionnaire'))
    assert needs(jobs['release']) == {'pypi'} and jobs['release']['if'] == UPSTREAM
    assert UPSTREAM in jobs['pypi']['if']


def test_release_is_published_last(publish):
    release = publish['jobs']['release']
    assert needs(release) == {'pypi'}
    # jobs that publish anything: only pypi and release, and release waits for pypi
    writes = {name for name, job in publish['jobs'].items()
              if job.get('permissions', {}).get('contents') == 'write' or 'environment' in job}
    assert writes == {'pypi', 'release'}


def test_tests_take_the_inputs_of_the_release():
    tests = load('tests.yml')
    inputs = tests['on']['workflow_call']['inputs']
    assert inputs['full_matrix'] == {'type': 'boolean', 'default': False}
    assert inputs['questionnaire_ref'] == {'type': 'string', 'default': ''}
    matrix = tests['jobs']['tests']['strategy']['matrix']
    assert all('!inputs.full_matrix' in matrix[key] for key in ('python', 'rdmo'))
    step = next(s for s in tests['jobs']['tests']['steps'] if s.get('id') == 'questionnaire')
    assert step['env']['QUESTIONNAIRE_REF'] == '${{ inputs.questionnaire_ref }}'
    assert '$QUESTIONNAIRE_REF' in step['run']


def test_actions_are_kept_up_to_date():
    '''An outdated action (pypi-publish 1.12.4) once carried a critical security alert.'''
    config = yaml.safe_load((WORKFLOWS.parent / 'dependabot.yml').read_text(encoding='utf-8'))
    assert {'package-ecosystem': 'github-actions', 'directory': '/'}.items() <= config['updates'][0].items()


def test_actions_are_pinned_by_their_commit():
    '''A tag can be moved to other code; a commit hash cannot (Scorecard: pinned dependencies).
    The comment after the hash names the version, so Dependabot updates both.'''
    files = [*WORKFLOWS.glob('*.yml'), *(WORKFLOWS.parent / 'actions').rglob('*.yml')]
    lines = [line.strip() for path in files for line in path.read_text(encoding='utf-8').splitlines()]
    uses = [line.removeprefix('- ').removeprefix('uses: ') for line in lines
            if line.removeprefix('- ').startswith('uses: ') and './' not in line]
    assert uses
    assert all(re.fullmatch(r'[\w.-]+/[\w./-]+@[0-9a-f]{40} # v\d+\.\d+\.\d+', use) for use in uses), uses


def test_the_live_check_runs_at_night_or_by_hand_and_writes_only_issues():
    '''It sends requests to the portal: never for pushes or pull requests (#93).'''
    live = load('live-check.yml')
    assert live['on'].keys() == {'schedule', 'workflow_dispatch'}
    assert live['permissions'] == {'contents': 'read', 'issues': 'write'}
    assert any('LIVE' in step.get('env', {}) for step in live['jobs']['live']['steps'])


def test_the_tests_stay_read_only_for_the_release():
    """The release calls tests.yml with read permissions; GitHub refuses to start it if a job
    of tests.yml asks for more, even one that would be skipped (#292, found in a dry run)."""
    tests = load('tests.yml')
    assert tests['permissions'] == {'contents': 'read'}
    assert all('permissions' not in job for job in tests['jobs'].values())
    total = next(step for step in tests['jobs']['tests']['steps'] if step.get('name') == 'Keep the total for the badge')
    assert total['if'] == "github.event_name == 'push' && github.ref == 'refs/heads/main' && !inputs.questionnaire_ref"
    assert 'badges' in tests['on']['push']['branches-ignore']


# Expressions a stranger can choose: the name of a pull request's branch, the
# inputs of a call, the event's texts.  In the text of a script they would be
# run as shell code ("script injection"); scripts read them from env instead.
UNTRUSTED = ('github.head_ref', 'github.ref_name', 'github.event.', 'inputs.', 'matrix.target.ref')


@pytest.mark.parametrize('name', sorted(path.name for path in WORKFLOWS.glob('*.yml')))
def test_scripts_take_no_untrusted_expression_into_their_text(name):
    for job_name, job in load(name)['jobs'].items():
        for step in job.get('steps', []):
            script = step.get('run', '')
            for expression in script.split('${{')[1:]:
                expression = expression.split('}}')[0]
                assert not any(untrusted in expression for untrusted in UNTRUSTED), \
                    f'{name}, job {job_name}, step {step.get("name")}: ${{{{{expression}}}}} in run, use env'


@pytest.mark.parametrize('name', sorted(path.name for path in WORKFLOWS.glob('*.yml')))
def test_every_workflow_reads_only_unless_a_job_asks_for_more(name):
    """Write permissions only in the job that needs them (OpenSSF Scorecard, Token-Permissions)."""
    permissions = load(name).get('permissions')
    assert permissions is not None, f'{name} declares no permissions'
    assert permissions.get('contents') in ('read', None), f'{name} writes contents for every job'


def test_scorecard_may_publish_its_results():
    '''api.scorecard.dev publishes (README badge) only for a job of allowed actions without run steps.'''
    scorecard = load('scorecard.yml')
    assert scorecard['permissions'] == {'contents': 'read'}
    steps = scorecard['jobs']['analysis']['steps']
    assert not any('run' in step for step in steps)
    assert {step['uses'].split('@')[0] for step in steps} <= {
        'actions/checkout', 'ossf/scorecard-action', 'github/codeql-action/upload-sarif', 'actions/upload-artifact'}
    assert next(step for step in steps if step['uses'].startswith('ossf/'))['with']['publish_results'] is True


def test_only_the_coverage_badge_writes_and_only_after_tests_of_a_push_to_main():
    """The badge of the README (branch "badges"), from the total of the test run."""
    badge = load('coverage-badge.yml')
    assert badge['on'] == {'workflow_run': {'workflows': ['Tests'], 'types': ['completed'], 'branches': ['main']}}
    assert badge['permissions'] == {'contents': 'read'}
    job = badge['jobs']['badge']
    assert job['permissions'] == {'contents': 'write', 'actions': 'read'}
    assert "workflow_run.event == 'push'" in job['if'] and "conclusion == 'success'" in job['if']
    assert not any('uses' in step for step in job['steps'])


def test_the_release_tests_every_questionnaire_release_of_the_series(publish):
    """The full matrix against the latest release of the series, one quick combination
    against each of its releases; PyPI waits for both (#294)."""
    questionnaire = publish['jobs']['questionnaire']
    step = questionnaire['steps'][-1]
    assert step['run'] == 'python3 .github/scripts/questionnaire_series.py'
    assert step['env']['REQUIRE'] == "${{ github.event_name == 'push' }}"
    series = publish['jobs']['series']
    assert series['uses'] == './.github/workflows/tests.yml'
    assert series['strategy']['matrix'] == {'tag': '${{ fromJSON(needs.questionnaire.outputs.releases) }}'}
    assert series['with'] == {'quick': True, 'questionnaire_ref': '${{ matrix.tag }}'}
    assert needs(publish['jobs']['pypi']) >= {'tests', 'series'}


def test_every_merge_into_main_tests_the_questionnaire_series():
    series = load('series.yml')
    assert series['on'] == {'push': {'branches': ['main']}, 'workflow_dispatch': None}
    assert series['permissions'] == {'contents': 'read'}
    tests = series['jobs']['tests']
    assert tests['with'] == {'quick': True, 'questionnaire_ref': '${{ matrix.tag }}'}
    # A call per release: groups of their own, so that they do not cancel each other
    assert 'inputs.questionnaire_ref' in load('tests.yml')['concurrency']['group']


def test_quick_is_one_combination():
    matrix = load('tests.yml')['jobs']['tests']['strategy']['matrix']
    assert all(matrix[key].startswith('${{ (inputs.quick ||') for key in ('python', 'rdmo', 'include'))
