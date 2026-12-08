'''The questionnaire releases of the series this MaRDMO works with (#294).

The series is ``[tool.mardmo] questionnaire`` in pyproject.toml (e.g. "2.5");
its releases are the published releases of MaRDI4NFDI/MaRDMO-Questionnaire
tagged ``v2.5.<n>``.  Writes to $GITHUB_OUTPUT:

- ``series``: the series;
- ``tag``: its latest release ('' if there is none: tests.yml then takes the
  questionnaire branch of the same name, or of the integration branch);
- ``releases``: all its releases, as a JSON list, oldest first.

With REQUIRE=true (the release) a series without release is an error.
Runs on the runner's Python (3.11 or later, for tomllib).
'''
import json
import os
import re
import sys
import urllib.request

REPOSITORY = 'MaRDI4NFDI/MaRDMO-Questionnaire'


def series_of(pyproject):
    '''The questionnaire series of the pyproject.toml text *pyproject*.'''
    import tomllib  # Python 3.11 or later; the static tests import this module on 3.10 too
    series = tomllib.loads(pyproject)['tool']['mardmo']['questionnaire']
    assert re.fullmatch(r'\d+\.\d+', series), f'[tool.mardmo] questionnaire must be "X.Y", not {series!r}'
    return series


def releases_of(series, releases):
    '''The tags of the published *releases* (GitHub's release objects) in *series*, oldest first.'''
    pattern = re.compile(rf'v{re.escape(series)}\.(\d+)')
    found = [(int(match[1]), release['tag_name']) for release in releases
             if not release.get('draft') and not release.get('prerelease')
             and (match := pattern.fullmatch(release['tag_name']))]
    return [tag for _, tag in sorted(found)]


def published_releases():
    '''All releases of the questionnaire (GitHub API, 100 per page).'''
    releases, page = [], 1
    while True:
        request = urllib.request.Request(
            f'https://api.github.com/repos/{REPOSITORY}/releases?per_page=100&page={page}',
            headers={'Accept': 'application/vnd.github+json',
                     **({'Authorization': f'Bearer {os.environ["GH_TOKEN"]}'} if os.environ.get('GH_TOKEN') else {})})
        with urllib.request.urlopen(request, timeout=30) as answer:
            batch = json.load(answer)
        releases += batch
        if len(batch) < 100:
            return releases
        page += 1


def main():
    with open('pyproject.toml', encoding='utf-8') as file:
        series = series_of(file.read())
    tags = releases_of(series, published_releases())
    print(f'questionnaire series {series}: {", ".join(tags) or "no release"}')
    if not tags and os.environ.get('REQUIRE') == 'true':
        print(f'::error::No release of MaRDMO-Questionnaire {series}.x: release the questionnaire first')
        return 1
    with open(os.environ['GITHUB_OUTPUT'], 'a', encoding='utf-8') as output:
        output.write(f'series={series}\ntag={tags[-1] if tags else ""}\nreleases={json.dumps(tags)}\n')
    return 0


if __name__ == '__main__':
    sys.exit(main())
