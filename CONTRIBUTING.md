# Contributing to MaRDMO

MaRDMO is developed by the [Mathematical Research Data Initiative (MaRDI)](https://www.mardi4nfdi.de)
on GitHub.  Questions, bug reports, ideas and pull requests are welcome.

<!-- --8<-- [start:contribute] -->
## Get MaRDMO

- **Install:** `pip install MaRDMO` from [PyPI](https://pypi.org/project/MaRDMO/), then follow the
  [installation guide](https://mardi4nfdi.github.io/MaRDMO-Plugin/).  MaRDMO needs the
  [MaRDMO-Questionnaire](https://github.com/MaRDI4NFDI/MaRDMO-Questionnaire/releases/latest) of its release series.
- **Source:** `git clone https://github.com/MaRDI4NFDI/MaRDMO-Plugin.git`.
- **Releases:** [GitHub releases](https://github.com/MaRDI4NFDI/MaRDMO-Plugin/releases), each archived on
  [Zenodo](https://doi.org/10.5281/zenodo.13765510).

## Report a bug or suggest an enhancement

Open an [issue](https://github.com/MaRDI4NFDI/MaRDMO-Plugin/issues), in English or German:

- **Bug:** what you did, what you expected and what happened instead; the MaRDMO, questionnaire and RDMO
  versions; if possible, the item on the MaRDI Portal or an export of the RDMO project (without personal data).
- **Enhancement:** what you want to document or export, and why the current questionnaire does not allow it.

Problems of the questions or help texts themselves go to the
[questionnaire's issues](https://github.com/MaRDI4NFDI/MaRDMO-Questionnaire/issues).
**Security problems** are not reported in public issues; see the
[security policy](https://github.com/MaRDI4NFDI/MaRDMO-Plugin/security/policy).

## Contribute a change

All changes go through pull requests; nothing is pushed directly to `main`.

1. **Discuss first** in an issue for anything larger than a small fix, so that the change fits the plan
   of the next release.
2. **Branch:** fork the repository (or, as a member, create a branch) from `main`, or from the
   integration branch of the next release when one exists (named by its version, e.g. `0.9.0`).
3. **Change:** code, tests and documentation together (see below).
4. **Pull request** into the branch you started from.  Say which issue it addresses (`Fixes #n`).  The
   checks must pass; a maintainer reviews and merges.  A change of the questions needs a pull request in
   the [MaRDMO-Questionnaire](https://github.com/MaRDI4NFDI/MaRDMO-Questionnaire) with a branch of the
   same name: the checks of both repositories test the pair.

## Requirements for a change

A pull request is merged when:

- **Tests:** the tests pass (`pip install -e ".[test]"`, then
  `QUESTIONNAIRE=../MaRDMO-Questionnaire/catalog pytest`; see
  [Run and Update the Tests](https://mardi4nfdi.github.io/MaRDMO-Plugin/how-to/mardmo/tests/)), and new
  behaviour or a fixed bug comes with a test.  Coverage must not fall below the limit in `pyproject.toml`.
- **Code style:** `ruff check MaRDMO tests docs_hooks` passes (rules in `pyproject.toml`, PEP 8 based), and
  `lint-imports` passes: each layer of MaRDMO uses only the layers below it
  ([Architecture](https://mardi4nfdi.github.io/MaRDMO-Plugin/concepts/architecture/)).
  `pre-commit install` (once, `pip install pre-commit`) runs Ruff and the checks of whitespace and file
  formats before each commit; pre-commit.ci runs the same on every pull request and fixes what it can.
- **Python and RDMO:** the change works with every supported Python and RDMO version (the README names
  them; CI tests them).
- **Documentation:** user-visible changes are described in the documentation (`docs/`, built with
  `mkdocs build --strict`); modules and functions have docstrings saying what they do and why.
- **Texts:** texts shown to users are translatable (English and German, see
  [Translate MaRDMO](https://mardi4nfdi.github.io/MaRDMO-Plugin/how-to/mardmo/translate/)).
- **Commit messages:** a short summary line, then what changed and why.
- **No secrets:** credentials (e.g. the OAuth2 client of the MaRDI Portal) never go into the repository.

Contributions are licensed under the project's [Apache License 2.0](https://github.com/MaRDI4NFDI/MaRDMO-Plugin/blob/main/LICENSE.md).
<!-- --8<-- [end:contribute] -->
