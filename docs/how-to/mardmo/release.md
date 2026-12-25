# Make a Release

A release puts a new MaRDMO version on PyPI and archives it on Zenodo.  It
starts with pushing a tag; the workflow `pypi-publish.yml` does the rest and
publishes the GitHub release last, so Zenodo (which archives every published
release) never archives a version that did not reach PyPI.

## Before the release

- **Manual checks:** the scripts of the `dev-tests` branch (see its README),
  read-only against the MaRDI Portal.
- **Questionnaire:** see [Versions of MaRDMO and the questionnaire](#versions-of-mardmo-and-the-questionnaire).
  A new series of MaRDMO needs a release of its questionnaire series first;
  the release workflow stops before anything is published if the series has
  no release.  A bug fix of MaRDMO (0.8.1) needs no questionnaire release.

## Release

1. **Version bump:** a pull request that changes only `__version__` in
   `MaRDMO/__init__.py` (`pyproject.toml` reads it from there); merge it when
   the tests pass.
2. **Update the local main:** `git checkout main && git pull`, so the tag lands
   on the merge commit with the new version.
3. **Draft release** on GitHub: *Draft a new release*, tag `vX.Y.Z` ("create
   new tag on publish"), title and release notes, then *Save draft*.  A draft
   creates no tag and Zenodo ignores it.
4. **Push the tag:** `git tag vX.Y.Z && git push origin vX.Y.Z`.

The workflow then runs these jobs, each only if the ones before passed:

| Job | What it does |
|---|---|
| Tag and version | the tag must be `v` plus the package version; the README names the series of the version (`MaRDMO 0.8.x works with MaRDMO-Questionnaire 2.5.x`) |
| Questionnaire releases of the series | the published questionnaire releases of the series in `[tool.mardmo]`; none: the release stops |
| Tests | every supported Python and RDMO version, against the latest release of the series, and the documentation |
| Questionnaire vX.Y.Z | one combination (Python 3.14, RDMO 3.0.0rc1, SQLite) against each release of the series |
| Upload to PyPI | builds the package and uploads it (Trusted Publishing, environment `pypi`) |
| Publish the release | publishes the draft; without a draft it creates a release with generated notes |

**Dry run:** *Actions → Publish to PyPI → Run workflow* on any branch runs the
jobs up to the tests (without the tag and README checks): nothing is uploaded or
published.  While the series has no questionnaire release, the dry run tests
against the questionnaire branch of the same name, or of the integration
branch, as every push does.

## If something fails

| What failed | What to do |
|---|---|
| Tag and version | nothing was published: delete the tag (`git push --delete origin vX.Y.Z`, `git tag -d vX.Y.Z`), fix the version with a pull request, push the tag again |
| Tests | nothing was published: fix the cause (or release the questionnaire), delete and push the tag again |
| Upload to PyPI | nothing was published; if the version is on PyPI already, it cannot be uploaded again: the next version is needed |
| Publish the release | the package is on PyPI: run only the failed job again (*Re-run failed jobs*, or `gh run rerun <run> --failed`) |

## What runs when

| Event | Tests | Documentation |
|---|---|---|
| Push to any branch | one combination (Python 3.14, RDMO 3.0.0rc1) | built |
| Pull request to `main` or the integration branch | every combination, also on PostgreSQL and MariaDB | built |
| Merge into `main` | one combination; besides, one combination against each questionnaire release of the series (`series.yml`) | built and published |
| Release (tag push) | every combination, against the latest questionnaire release of the series; one combination against each of its other releases | built |

See [Run and Update the Tests](tests.md) for the combinations and for
running the tests locally.

## Requirements

- **PyPI:** a trusted publisher for the project (owner `MaRDI4NFDI`, repository
  `MaRDMO-Plugin`, workflow `pypi-publish.yml`, environment `pypi`); renaming
  the workflow needs the entry to be updated.
- **GitHub environment `pypi`:** deployments only from tags `v*`.
- **Zenodo:** the repository's webhook for releases (*Settings → Webhooks*).
- **Rulesets:** "Protect main and release branch": `main` and the
  integration branches (`x.y.z`) need pull requests and the tests, and cannot
  be deleted; repository admins bypass it only for pull requests.  "Protect
  release tags": tags `v*` may only be created, moved or deleted by repository
  admins.
- **Forks:** the workflow releases only from `MaRDI4NFDI/MaRDMO-Plugin`.  In a
  fork, such as `rdmorganiser/rdmo-plugins-mardmo`, a pushed tag starts
  nothing, and a manual dry run never uploads or publishes.  A fork's sync
  does not copy tags: push them to the fork
  (`git push <fork URL> refs/tags/vX.Y.Z`).

## Versions of MaRDMO and the questionnaire

From MaRDMO 0.8.0 and MaRDMO-Questionnaire 2.5.0 on, a series of MaRDMO works
with a series of the questionnaire: every release of the one with every
release of the other.  Nothing is checked inside RDMO; the READMEs say which
series belong together, and the tests show it.

| MaRDMO | MaRDMO-Questionnaire |
|---|---|
| 0.8.x | 2.5.x |

**Which version a change needs:**

| Change | Questionnaire | MaRDMO |
|---|---|---|
| Wording, help texts, translations of the questionnaire | patch (2.5.1), no MaRDMO release | — |
| New questions or URIs MaRDMO uses, renamed or removed URIs | minor (2.6.0) | new series (0.9.0), released together |
| A bug fix of MaRDMO that needs no questionnaire change | — | patch (0.8.1); works with every 2.5.x |

**Where the pair is written:** `[tool.mardmo] questionnaire` in `pyproject.toml`
(the questionnaire series of this MaRDMO series) is the source; `QUESTIONNAIRE`
in `MaRDMO/__init__.py` repeats it for the documents of the exchange format (a
static test compares them); the README says
`MaRDMO 0.8.x works with MaRDMO-Questionnaire 2.5.x` (a static test compares it
with `pyproject.toml`, the release with the version); the questionnaire's
`ci/series.json` and README say the same from its side; the release notes of
both name the other series.  A new series adds a row to the table above.

**What is tested:** the release and every merge into `main` test against every
questionnaire release of the series (the latest with every combination, each
with one); the questionnaire's checks on `main` test against every MaRDMO
release of its series, besides the MaRDMO branch.  Whether an old release of a
series still works with a newer one of the other is promised by the rule, and
tested where it is a release of the questionnaire.

**Order of a new series** (e.g. MaRDMO 0.9.0 with MaRDMO-Questionnaire 2.6.0):

1. Both repositories develop on their integration branches; `pyproject.toml`
   names the new questionnaire series (`"2.6"`), `ci/series.json` of the
   questionnaire both series.  The checks pair the branches by name.
2. **Questionnaire first:** merge its integration branch into `main`, release
   2.6.0.  Its checks on `main` test against the MaRDMO branch of its series
   (the integration branch `0.9.0` while MaRDMO's `main` is still 0.8.x).
3. **MaRDMO:** the version bump on the integration branch, then its merge into
   `main`, then the release from `main` (it tests against 2.6.0).  GitHub
   closes issues only by pull requests into `main`, so the body of this pull
   request lists `Fixes #n` for every issue of the milestone.
4. **Delete the integration branches** of both repositories.  The ruleset
   forbids it even to admins: in *Settings → Rules → Rulesets → Protect main
   and release branch*, set the bypass of *Repository admin* to *Always*,
   delete the branch (`git push origin --delete 0.9.0`), and set the bypass
   back to *For pull requests only*.
