# Run and Update the Tests

The tests run offline: the network is blocked (pytest-socket), and the
answers of the MaRDI Portal, Wikidata and the citation services come from
recordings in `tests/data/recorded`.  CI runs exactly the same tests.

## Run the tests

```bash
pip install -e ".[test]"
QUESTIONNAIRE=../MaRDMO-Questionnaire/catalog pytest
```

`QUESTIONNAIRE` is the `catalog` folder of a MaRDMO-Questionnaire checkout.
The tests in `tests/db` import it into the test database once per run, as an
admin would import it; other tests compare the plugin with it.  Without
`QUESTIONNAIRE`, these tests are skipped locally (in CI they fail instead).

| Folder | What it tests |
|---|---|
| `tests/static` | files only: data files, SPARQL queries, templates, workflows, README, questionnaire |
| `tests/unit` | single functions, without database |
| `tests/db` | with a database and the questionnaire: providers, handlers, hydration, preview, export |
| `tests/browser` | pages in a real browser (opt-in locally, see [Browser tests](#browser-tests-pages-in-a-real-browser)) |
| `tests/live` | the recordings against the real portal (opt-in, see [Live check](#live-check-does-the-portal-still-answer-as-recorded)) |
| `tests/support` | helpers, no tests: reading pages (`html.py`), recordings, the providers' calls, the tables of the shared code |
| `tests/samples` | no tests: an example module for material samples, see [The neutral base](#the-neutral-base-tables-words-and-a-module-of-its-own) |

Every test starts in English with an empty cache (`tests/conftest.py`), so
a test does not depend on the language or the answers of the tests before.

### Reading a page in a test

A test checks what the user sees, not the exact markup, so a change of the
look does not break it.  `tests/support/html.py` parses a page and finds its
parts by ID, class or tag:

```python
from tests.support.html import element, export_button, links, preview_page, text

page = preview_page(client, documentation)          # the export's HTML (RDMO's API, GET); language='de'
assert export_button(page) == 'disabled'
problems = element(page, id='export-problems')
assert 'Missing Short Description' in text(problems)
assert ('To interview', f'/projects/{documentation.pk}/questionnaire/12/') in links(problems)
```

`rendered_preview(project)` renders the catalog's template without request
and checks.  Compare HTML literally only where the markup itself is tested
(e.g. `PageRef` in `tests/unit/test_pages.py`).

## Run them on PostgreSQL or MariaDB

SQLite in memory is the default.  `TEST_DB=postgresql` or `TEST_DB=mysql`
(MySQL or MariaDB) runs the tests on a local server, reached by its Unix
socket as the user running the tests.  pytest-django creates the test
database `test_mardmo_tests` and drops it afterwards.

```bash
TEST_DB=postgresql QUESTIONNAIRE=../MaRDMO-Questionnaire/catalog pytest
TEST_DB=mysql QUESTIONNAIRE=../MaRDMO-Questionnaire/catalog pytest
```

The drivers are those of RDMO's extras (`pip install "rdmo[postgres]"` or
`"rdmo[mysql]"`); for MariaDB, PyMySQL works too and needs no compiler.  The
user needs, once:

- **PostgreSQL:** permission to create databases:
  `sudo -u postgres createuser --createdb <user>`
- **MariaDB:** a login by socket and rights on the test database:

  ```bash
  sudo mariadb -e "CREATE USER IF NOT EXISTS '<user>'@'localhost' IDENTIFIED VIA unix_socket;
    GRANT ALL PRIVILEGES ON \`test_mardmo_tests\`.* TO '<user>'@'localhost';"
  ```

`TEST_DB_USER`, `TEST_DB_PASSWORD`, `TEST_DB_HOST` and `TEST_DB_PORT` connect
to another server; a server reached by TCP must be allowed with
`--allow-hosts` (CI does this for its database containers).

## What runs in CI

`tests.yml` runs ruff, the layers (`lint-imports`), the tests with coverage,
and builds the package.  The
tests use the MaRDMO-Questionnaire branch with the same name as the plugin
branch; without one, the questionnaire branch of the integration branch the
plugin branch shares commits with that `main` has not (e.g. `0.8.0`; also
when the branch goes on after its pull request was merged), else `main`.  A plugin change that
needs a questionnaire change gets a questionnaire branch of the same name.

| Event | Combinations |
|---|---|
| Push to any branch | Python 3.14, RDMO 3.0.0rc1, SQLite |
| Pull request to `main` or the integration branch, release | Python 3.11, 3.13, 3.14 × RDMO 3.0.0rc1 on SQLite; Python 3.14, RDMO 3.0.0rc1 on PostgreSQL 16 and on MariaDB 11; the browser tests on Python 3.14, RDMO 3.0.0rc1, SQLite |

A test of the database jobs fails if the tests did not run on the database
asked for, so a database job cannot pass on SQLite unnoticed.

### While MaRDMO is ported to RDMO 3

Until the port is done (#398), the tests that still fail on RDMO 3 are listed
in `tests/rdmo3_pending.txt`, each with the issue that makes it pass (since
#404 and #405 only #406, the questionnaire).  `tests/conftest.py` marks them
as expected to fail, strictly: a listed test that passes fails the run, so the
pull request that fixes it also removes its line.  The browser tests are off
in CI until #406: RDMO 3's project page sends many requests at once, and on
the live server of the browser tests some of them lose the login (an empty
page, or RDMO's error "Templates: Unauthorized"); they open the export with
`open_export` (tests/browser/conftest.py), which waits for the preview.  When the list is empty,
remove it and the hook of `tests/conftest.py`.

Every job fails if the coverage falls below `fail_under` in `pyproject.toml`
(91 %; every job reached 93–94 %).  Raise the floor when the coverage rises; never
lower it to make a pull request pass.  Locally:
`coverage run -m pytest && coverage report`.

After a push to `main`, `tests.yml` keeps the total as the artifact
`coverage-total`, and `coverage-badge.yml` (started by the finished test run)
writes it as `coverage.json` to the branch `badges`, which the coverage badge
of the README reads (shields.io).  `coverage-badge.yml` is the only workflow
that writes; `tests.yml` must stay read-only, since the release calls it with
read permissions and GitHub refuses to start it otherwise.

Besides, `live-check.yml` checks the MaRDI Portal and Wikidata every night
(see [Live check](#live-check-does-the-portal-still-answer-as-recorded)), and
`e2e-local-wikibase.yml` runs the end-to-end tests against a local MaRDI
Wikibase (see [End-to-end tests](#end-to-end-tests-a-local-mardi-wikibase)).

## The layers: when lint-imports fails

```bash
lint-imports
```

checks the layers of MaRDMO (contracts in `pyproject.toml`, see
[Architecture](../../concepts/architecture.md#what-is-checked)).  A broken
contract names the import, with file and line:

```
MaRDMO.components is not allowed to import MaRDMO.export:

- MaRDMO.components.validators -> MaRDMO.export.items (l.619)
```

Move the code to the layer it belongs to — what the lower layer needs goes
down, not the import up — instead of naming the import as another exception.
A new folder or module at the top level of `MaRDMO/` must be put into a layer
of the contract (it is exhaustive); a new catalog goes into the catalog layer.

## The neutral base: tables, words and a module of its own

The shared code (everything but the catalogs' packages `model`, `algorithm`,
`workflow` and `search`) is to know no single catalog, so that others can
write a module of their own.  Three tests keep the way there safe:

| Test | What it says |
|---|---|
| `tests/unit/test_tables.py` | The tables of the shared code (searches, item types, markers, tab names, relations, …) are those of `tests/data/tables.json`.  Moving a table to a catalog changes only where `tests/support/tables.py` reads it, never the file. |
| `tests/static/test_neutral_base.py` | How often each shared file names sections or item classes of a single catalog (`KNOWN`).  A number may only get smaller. |
| `tests/db/test_own_module.py` | A module for material samples (`tests/samples`), written as somebody else would: search, fill-in, curating, checks, preview, export, JSON documents.  What does not work yet is marked with the step that will make it work; the mark is strict and has to go then. |

A change that is meant to change a table, such as a new dropdown, writes the
file again; its difference belongs to the pull request:

```bash
TABLES=1 pytest tests/unit/test_tables.py
```

## Golden files: when the export changes

`tests/db/test_export.py` builds the export of fixed projects, as it would be
handed to the upload, and compares the check messages, the payload and the
written items with `tests/data/golden/<project>.json`.  A failing test lists
what changed, e.g.
`/payload/Item0000000058/description: '' -> 'No Description Provided!'`.

After an intended change of the export, write the files again and review
their diff in the pull request like code:

```bash
GOLDEN=1 QUESTIONNAIRE=../MaRDMO-Questionnaire/catalog pytest tests/db/test_export.py
```

The order of the writes is not stored: items that do not need each other come
in any order.  The test checks instead that every item comes after the items
it needs.

To review a golden file (or its change), read it as text: every item the
export creates with its statements, the statements it adds to portal items,
and the aliases:

```bash
python -m tools.synthetic.summary synthetic_model > synthetic_model.md
```

## Cycles of new items: the order of creation

The export creates new items after the items they refer to and breaks cycles
(see the export pipeline, *Order of Creation*).  Three kinds of tests check it:

| Test | Checks |
|---|---|
| `tests/unit/test_cycles.py` | hand-made cases and seeded random graphs of up to 1000 items and 10000 references: no cycle left, every item after the items it refers to, every statement arrives exactly once (in its item or afterwards), only statements that closed a cycle come afterwards, the same result for every order of the items, and the time |
| `tests/db/test_upload.py` | for every project of `tests/data/projects`: every reference of a new item (also in qualifiers) is a dependency, and the real upload (`Upload.run`) against a fake portal that rejects any `Item…` placeholder left writes every statement |
| `tests/unit/test_cycles_real.py` | the checks of `test_cycles` on the relation graphs of real portal models, algorithms and the workflow, every item made new (`tests/data/cycles`, written by `dev-tests/cycles_real.py`, which hydrates them read-only from the portal) |

## Red marks: the preview shows the problems of the checks

`tests/db/test_marks.py` deletes (and blanks) one answer of every question of a
project of each catalog, one at a time, and renders the preview: every problem
of the checks must be red on its page, and nothing else may be red.  It fails
when a template marks something itself (only `{% marks %}` and
`{% remaining_marks %}` may), or when a check problem cannot be shown.  A
failure names the answer, the page and the message, e.g.
`delete quantity/name: page-quantity-1: not shown: Missing Name`.  With the
[synthetic documentations](#synthetic-documentations-every-question-option-and-relation)
every question of each catalog is deleted once.  white_2006 runs once more in
German; there a problem whose section has no German name fails as well (see [How to Translate MaRDMO](translate.md)).

## Synthetic documentations: every question, option and relation

`tests/data/projects/synthetic_*.xml` are one documentation per catalog
(model, model basics, algorithm, workflow) that use everything the catalog
has: every question, every fixed option (relation types, properties,
reproducibility, data set sizes, ...), options with their text, and in every
dropdown of items an item of each source it offers: own new items, items of
the MaRDI Portal, of Wikidata, and new items typed into a relation (MaRDMO
gives them a page).  Each section has two or more new items, a portal item
and a Wikidata item as page items (MaRDMO fills their pages and adds the
pages of their relations), and new publications whose citation the preview
looks up (Crossref, DataCite, ORCID, zbMATH).

`synthetic_publications` (model catalog, `tools/synthetic/publications.py`)
uses instead every way a publication gets into MaRDMO: new ones from
Crossref (journal article, chapter, conference paper, monograph, preprint),
from DataCite (Zenodo by its DOI and by `zenodo:`, arXiv by `arxiv:`), from
the MaRDI Portal (by DOI, zbMATH DE and Zbl number, the Zenodo importer's item
by a version's DOI) and from Wikidata (the subclasses of MaRDI's classes,
edited volume, book review, authors ordered by their series ordinals), with
authors and journals of every source.  `test_synthetic.py` checks that it has
each of them (`COMPLETE` names the four that use every question).

`synthetic_large_model`, `synthetic_large_algorithm` and
`synthetic_large_workflow` (`tools/synthetic/large_*.py`) are about size:
fifty new main items each (models, algorithms, workflows) with what they
need.  The models each have a formula of their own, with tasks, research
problems, academic disciplines, quantities and quantity kinds; the
algorithms have algorithmic tasks, software and benchmarks; the workflows
have process steps (computational and experimental), data sets, hardware,
software and algorithms.  Cycles run through all main items and further
sections (formulas, tasks, quantities, software dependencies, the data sets
the steps read and write); specializations, subclasses and definitions form
chains; every symbol stands for one quantity in the whole documentation.
The preview and the export check them as the others; the end-to-end round
trip exports them at night only (and on pushes to `feature/e2e-large*`
branches), as they take long.

They are made by a generator, not by hand: `tools/synthetic/<catalog>.py`
describes the documentation, `tools/synthetic/writer.py` writes it as the
interview does (each answer where the interview puts it, validated, saved,
announced with RDMO's `value_created`, so MaRDMO's handlers run; items are
selected from the options their dropdown offers).  Then the preview runs as
the user opens it: items on the portal already are reused ("Use this item"),
and nothing may be left that prevents the export.  `tools/synthetic/complete.py`
answers what MaRDMO asks of the pages of created items it filled (Wikidata
items with name and description only, items typed into a relation) before
that; pages of portal items keep their gaps, which are hints (#167).

| Test | What it checks |
|---|---|
| `tests/static/test_synthetic.py` | every question answered, every option chosen, options with text used with a text, every source of every dropdown (exceptions with reason in `UNAVAILABLE`); every relation of the documentation is a statement of the export, in the direction MaRDMO's `get_relations()` gives |
| `tests/db/test_export.py` | the export as stored (golden files), as for every project in `tests/data/projects` |
| `tests/db/test_synthetic_preview.py` | the preview as the user opens it: every page shown, the citations of the new publications looked up (recorded `preview_synthetic_*`), nothing that prevents the export |
| `tests/db/test_hints_of_curated_items.py` | the preview shows the hints of curated items and of tabs without baseline, and only counts locked items (#442) |
| `tests/db/test_locked_tabs.py` | a locked tab takes nothing new, publications included; additions of an import or an earlier version are kept, listed and can be removed, and the export waits (#468) |
| `tests/db/test_import_additions.py` | portal items an imported document describes: loaded from the portal and locked, what the document says beyond the portal kept as additions, its claims too; unchanged if the portal does not answer (#468) |
| `tests/db/test_switched_tab.py` | a tab switched from one portal item to another (SI to SIR model): what the first loaded goes, also after clearing the tab, the user's own answers and links stay, papers keep what the portal says (#468) |
| `tests/db/test_marks.py` | the red marks and the blue hints, for every question |

### Build them again

When the questionnaire gets a question or option, `test_synthetic.py` names
it: add it to the description and build again.  The build asks the MaRDI
Portal, Wikidata and the citation services (read-only, a pause before each
request; a few hundred requests per documentation):

```bash
BUILD=1 QUESTIONNAIRE=../MaRDMO-Questionnaire/catalog \
    pytest tests/db/test_synthetic_build.py --force-enable-socket -s -k synthetic_model
RECORD=1 GOLDEN=1 QUESTIONNAIRE=../MaRDMO-Questionnaire/catalog \
    pytest tests/db/test_export.py tests/db/test_synthetic_preview.py --force-enable-socket -k synthetic_model
```

The new items get IDs from the documentation's name and a counter, and the
answers one fixed time (`BUILD_TIME`), so the same description and portal data
give the same XML: a rebuild's diff shows only what changed.  A build stops with what
is wrong: an item the dropdown does not offer (the error lists what it
offers), an answer stored twice, a check problem (`BUILD_PAGES=1` lists the
pages of the sections concerned), an item on the portal that cannot be
reused, or an internal error of the export.  Things learned:

- New items may need each other both ways: the export breaks such cycles
  (#164).  The synthetic documentations have some on purpose (formulas,
  quantities, tasks, models, algorithms); relations stored on the other item
  ("approximates" is stored as "approximated by" there, see `get_relations()`)
  close them.
- An approximation needs an assumption (#283), also between quantities: give
  each one a formula, otherwise the build stops at the checks.  The
  assumptions of the quantities in the model documentation use an item of
  each source (`tests/static/test_synthetic.py`).
- Choose Wikidata items without a twin on the portal and without a long chain
  of defining formulas (MaRDMO adds a page for every quantity of a Wikidata
  formula, recursively).
- New publications need DOIs that are on neither the portal nor Wikidata
  (recent ones); otherwise the dropdown offers that item.  The descriptions
  select publications by their DOI (`Doi('10.…', 'mardi:Q…')`, or without an
  item for a new one), as the user types it.

## Recordings: when the requests change

A test that sends a request that is not recorded fails, also where MaRDMO
catches the error.  Every test starts with an empty cache, so it sends (and
records) all its requests itself, whichever tests ran before.  Record again when a test is new, when MaRDMO sends other
requests, or when the portal data changed.  Recording only reads, with a
pause before every request:

```bash
RECORD=1 QUESTIONNAIRE=../MaRDMO-Questionnaire/catalog pytest --force-enable-socket tests/db/test_hydration.py
RECORD=1 GOLDEN=1 QUESTIONNAIRE=../MaRDMO-Questionnaire/catalog pytest --force-enable-socket tests/db/test_export.py
```

Recording replaces the recordings the tests use.  `RECORD=missing` (with
`--force-enable-socket`) replays instead and sends only the requests a
recording does not have, adding them to it (the last recording a test
names): for a change that asks a little more, without recording everything
again.  When portal data changed,
also check the expected pages in `tests/db/test_hydration.py` (`PAGES`) and
the diff of the golden files: they show what changed on the portal.

A test can combine recordings, e.g. `portal('si_model', 'export_portal_si_model')`:
it is answered from all of them, and recording stores only the requests the
earlier ones do not have, in the last one.  So the export of a portal item
reuses the requests of its hydration.

## Live check: does the portal still answer as recorded?

Every night, `.github/workflows/live-check.yml` sends every recorded request
again to the MaRDI Portal and Wikidata (one per second, about four minutes)
and runs the dropdown searches live (`tests/live/test_portal.py`).  It
compares the answers by structure, not by value, so ordinary edits on the
portal do not count: the same status code, the keys of every recorded
object, lists with entries (search hits, SPARQL rows) that still have
entries, the same SPARQL result variables and the same TeX check results.
Only reading requests are sent (searches, SPARQL queries, TeX checks); a
recording keeps each request as sent for this.

The live check is not required for pull requests.  A failed request is
often a short outage of zbMATH, Wikidata or the DOI service, so the tests
that failed run once more after 15 minutes (`--last-failed`); only what
fails twice fails the check, and the first pass is shown in the run's
summary.  A failure opens an issue
"Live check failed" with what changed, or comments on the open one; a
recorded error that now succeeds (the portal fixed it) is a note in the
run's summary.  When the data changed, record again (above); when the API
changed, adapt MaRDMO.  To run it locally:

```bash
LIVE=1 pytest tests/live --force-enable-socket
```

Scheduled workflows run on the default branch only; GitHub turns the
schedule off after 60 days without commits (it says so by email), and a run
started by hand ("Run workflow") turns it on again.

## End-to-end tests: a local MaRDI Wikibase

The other tests replay recorded answers; the end-to-end tests (`tests/e2e`,
#242) run MaRDMO against a real MaRDI Wikibase that CI starts for them
(`.github/workflows/e2e-local-wikibase.yml`).  The action
`.github/actions/local-wikibase` starts the Wikibase stack of MaRDI's
`portal-compose` (its dev setup, at a pinned commit, public images only) and
makes it ready with `tools/local_wikibase/bootstrap.py`:

- the search indices, with a higher field limit than MaRDI's 5000, which a
  new index exceeds;
- an owner-only OAuth 2 consumer with `client_credentials` and its token,
  so the tests edit as the export does, without the browser (the token
  expires after an hour; the stress test gets a new one with the consumer's
  key and secret before each case);
- MaRDMO's vocabulary, created from `tests/data/local_wikibase/vocabulary.json`
  (labels, descriptions, datatypes as on the MaRDI Portal); the local IDs as
  `items_local.json` and `properties_local.json`;
- a job runner, which keeps the search index up to date;
- the query service's prefixes for the local concept URI, so MaRDMO's
  queries with bare `wd:` and `wdt:` work.

`tests/settings_e2e.py` points MaRDMO to the local Wikibase: its API, query
service, TeX check and vocabulary.  New items are found by the search and the
query service after a few seconds, so the tests wait for them (`eventually`).

- `test_local_wikibase.py`: a publication created as the export creates
  items, found by its DOI, label and class.
- `test_round_trip.py`: each synthetic documentation exported to the local
  Wikibase as the export does it (`export.pipeline.run`, then
  `export.upload.Upload.run` with the token, which writes the new IDs into
  the project), then exported again: nothing may be created and every
  statement must be there.  Then its main items (models, algorithms,
  workflows) are selected again in a new project, as in the interview: MaRDMO
  fills in their pages from the local Wikibase, and exporting that project
  posts nothing either, so what the fill-in writes is what the export finds
  on the portal.  That project is then downloaded as a MaRDMO document and
  imported into a new empty project through RDMO's "Export / Import" area:
  the copy's document is the one downloaded, the import asks the Wikibase
  nothing, and exporting the copy posts nothing (`json_round_trip` of
  `tests/db/test_documents.py`, which does the same for every documentation
  of `tests/data/projects` without a Wikibase).  Then a user's additions are made to that project
  (`tests/e2e/additions.py`: new items, relations between existing ones, an
  alias, a publication selected by its DOI), and the export must post
  exactly them, compared by name (labels, MaRDMO's property names); exported
  again, and selected again once more, nothing.  New items' markers are left
  out of the comparison: the round trip checks them.  Between the first export
  and the second, someone else edits the first main item
  (`tests/e2e/foreign.py`: a statement of a property MaRDMO does not know,
  with a qualifier and a reference; a German label and description; an
  alias; on a model a *similar to* another model, with a reference); after
  everything, all of it must be on the Wikibase as they left it.  Last,
  synthetic_model's model A is selected again and curated
  (`tests/e2e/curation.py`, #241): label and description changed, the
  alias and the governing equation of the additions removed, and
  "specializes model C" removed, which the Wikibase states on model C: it is
  deleted there, and model C's locked tab loses the row (#241, PR 4).  The
  Wikibase must then have exactly these changes, someone else's edits stay,
  the pages are locked again, and nothing is left to export, also selected
  again; a description changed by someone else after
  loading and by the user too is refused, and the Wikibase keeps theirs.  The documentations'
  MaRDI Portal items are not on the local
  Wikibase: the test creates minimal copies of them from what the
  documentation knows (`tests/e2e/portal_copies.py`), and the documentations
  use the items earlier ones created, as the preview's "Use this item" does.

Only the local Wikibase is asked; Wikidata and the citation services are
answered from recordings (`e2e_<name>.json` after those of the other tests;
the live check sends their requests for real).  Pull requests reach nothing
but the local Wikibase (`--allow-hosts`).  A push to a branch named
`feature/e2e-*` records the requests not recorded yet (`RECORD=missing`) and
hands the recordings over as the artifact `e2e-recordings`: commit them, and
the pull request finds them all.

Every night (02:30 UTC) the workflow tests `main` and every integration
branch (`X.Y.Z`) that changed: whose commit, or the commit of its
questionnaire branch, has no successful nightly run yet.  A successful run
leaves an entry in the Actions cache (`e2e-nightly-<branch>-<commit>-<questionnaire
commit>`); GitHub removes entries unused for seven days, so an unchanged
branch is tested about once a week.  A branch without the end-to-end tests is
skipped.  At night Wikidata and the citation services are asked for real
(`RECORD=1`), so a change of their answers shows; the new recordings come as
the artifact `e2e-recordings-<branch>`.  A schedule runs from the workflow
file of the default branch only, so the nightly run starts once the workflow
is on `main`; a push to the branch `feature/e2e-nightly` runs as the nightly
run does, to try it.  The nightly run also exports the
`synthetic_large_*` documentations (`MARDMO_E2E_LARGE`), as does a push to a
branch named `feature/e2e-large*`.

### The stress test of the curation

Curating (#241) is also tested on a large scale against the local Wikibase:
thousands of changes, each exported, compared with the Wikibase and undone.
This takes hours to days, so it runs on demand only (`MARDMO_STRESS=1`),
never in CI, and writes what it finds to files instead of stopping at the
first failure.  `tests/e2e/test_curation_stress.py` has three levels:

1. `level1` (and `swap`): every answer loaded from the Wikibase is changed
   and deleted, one at a time;
2. `pairs`: two changes in one export;
3. `sets`: 3 to 15 changes in one export.

`tests/e2e/test_curation_two_projects.py` is level 4: two projects that
loaded the same items change them one after the other, and the second one
must not undo what the first one did.

Each documentation is exported once (`setup`); the levels 2 to 4 draw, with a
fixed seed, from the changes that went through alone.  For example:

```bash
export MARDMO_E2E=1 MARDMO_E2E_OUT=<dir> MARDMO_STRESS=1 MARDMO_STRESS_DIR=<results>
export MARDMO_STRESS_DOC=synthetic_algorithm
run() { pytest "tests/e2e/$1" --ds=tests.settings_e2e --allow-hosts=127.0.0.1,::1 -s; }
MARDMO_STRESS_BATCH=setup run test_curation_stress.py
MARDMO_STRESS_BATCH=level1 run test_curation_stress.py
export MARDMO_STRESS_SINGLES=<results>/results-synthetic_algorithm.jsonl
MARDMO_STRESS_DIR=<results>/pairs MARDMO_STRESS_BATCH=pairs run test_curation_stress.py
MARDMO_STRESS_DIR=<results>/two run test_curation_two_projects.py
```

The folders of the levels 2 to 4 need copies of `state.json` and
`snapshot-<doc>.json` of the setup.  A batch started again goes on where it
stopped.  Run one batch at a time: the documentations share items.  The
settings are described at the top of the two files.

When MaRDMO's vocabulary changes (`MaRDMO/data/properties.json`,
`items.json`), make the snapshot again (read-only, about six requests to
the portal); `tests/static/test_local_wikibase.py` fails until then:

```bash
python -m tools.local_wikibase.snapshot
```

The workflow runs for pull requests to `main` and the integration branch, as
`tests.yml`, and by hand ("Run workflow", from the default branch).  The tests are
skipped without `MARDMO_E2E=1`; to run them against a Wikibase of your own
(started as the action does):

```bash
MARDMO_E2E=1 MARDMO_E2E_OUT=<dir> pytest tests/e2e --ds=tests.settings_e2e --allow-hosts=127.0.0.1,::1
```

## Browser tests: pages in a real browser

`tests/browser` opens MaRDMO's pages in Chromium (Playwright): what only a
browser shows, i.e. what CSS and JavaScript do.

| File | Page |
|---|---|
| `test_dropdown.py` | a dropdown of RDMO's interview: source badge, label and description in the open list, not the plain text (fails if RDMO stops rendering an option's help as HTML); the stored answer with its source tag, and the same layout in the filled field (#226: a project item with `()`, an open bracket in a label, no layout without tag) |
| `test_duplicates.py` | the preview's box "Before you export": the items already on the MaRDI Portal, the decision ("Use this item", "Redefine", the **i**), "Apply" |
| `test_fill_indicator.py` | the spinner over the interview while MaRDMO fills in a selected portal or Wikidata item (`fill-indicator.js`): shown for a slow fill-in until the page is reloaded, not for a quick save or a new item |
| `test_formulas.py` | formulas in the preview rendered by MathJax; one it cannot render shown as TeX |
| `test_hints.py` | the preview's hints for portal items (#167): blue, not a warning, the export stays possible; a locked item is only counted (#442) |
| `test_math_preview.py` | the formula and symbol questions of RDMO's interview: the TeX typed rendered below the field (also with a TeX extension MathJax loads on demand), the portal's verdict (answered by the browser): its message, the checker's form for a shorthand such as `\R`, nothing without a verdict; MathJax's message for TeX it cannot render; no error while typing, the error after a pause or on leaving the field, no request per key; nothing for other questions |
| `test_protection.py` | the answers loaded from the MaRDI Portal read-only in the questionnaire (#241): RDMO's `disabled` look, a refused change shown at the question |
| `test_progress.py` | the progress page following an upload (`progress.js`, also in German, errors as text), an upload that stopped partway (its reason, then the result page with what was created), one without result page, a failing status request; the result page and its graph (cytoscape: nodes, filters, fullscreen), someone else's job |
| `test_review.py` | the review of imported answers in the questionnaire (`review.js`, #361): the bar below the tab bar, one badge per claim ("stated", "inferred", grey once confirmed) with quote and page, the mark of an inferred relation along its block row, the dot at the tab; confirming and undoing; a changed answer drops out after its save; in German; nothing for a documentation without imported answers |
| `test_curation_bar.py` | the portal line of a portal item's tab (`curation.js`, #241): grey with the QID's link and "Unlock …", locked answers without "Remove block"; curating (blue), the count of changes, "Stop curating" asking "Restore" or "Keep", the restored answers; the notice in RDMO's "Delete tab" dialog; below the review's line on a tab with imported answers, without the two scripts redrawing each other; nothing can be added to a locked tab, additions can be removed (#468) |
| `test_tabs.py` | new and copied tabs made at once with MaRDMO's name, without RDMO's form (`tabs.js`), also when RDMO empties the form or ignores a submit; the interview shown again when RDMO opens no form, the form shown when RDMO keeps it open |

The pages come from a live server on the test database; the portal and the
upload are faked (the progress tests write what the upload's thread writes).
RDMO's interview sends several requests at once, which would share the
test's database connection in parallel threads: interview tests use
`interview_as`, whose server (`OneRequestAtATime`) answers one request after
another and closes each connection.
Locally they are opt-in:

```bash
pip install -e ".[test,browser]" && playwright install chromium
BROWSER=1 pytest tests/browser --allow-hosts=127.0.0.1,::1,localhost
```

`--allow-hosts` lets the tests reach the local test server, nothing else.
`SCREENSHOTS=<folder>` saves pictures of what the tests look at.  In CI they
run for every pull request and release (see [What runs in CI](#what-runs-in-ci)),
and the pictures are uploaded as the artifact *screenshots* of the run, to
look at the pages of a pull request without running it.  The result graph
is reachable for the tests as `window.mardmoGraph`.

## Add a documentation as a test project

An RDMO project export (XML) of a documentation made with MaRDMO becomes a
golden test.  Add one when it covers something the others do not (another
catalog, other kinds of formulas, conditions or relations); similar projects
add test time and data, but no coverage.

1. Copy the XML to `tests/data/projects/<name>.xml`.  A documentation made with
   a MaRDMO before 0.8.0 has `not found` as the ID of its new items: convert its
   copy to item IDs first (relations then name the ID of their item's page):
   `PYTHONPATH=. python dev-tests/convert_old_project.py ../MaRDMO-Questionnaire/catalog tests/data/projects/<name>.xml`.
2. Record its export requests and write its golden file:
   `RECORD=1 GOLDEN=1 QUESTIONNAIRE=../MaRDMO-Questionnaire/catalog pytest --force-enable-socket tests/db/test_export.py -k <name>`
3. Review `tests/data/golden/<name>.json`: the check messages should be empty
   and the new items and statements as documented.
4. Commit the XML, `tests/data/recorded/export_<name>.json` and the golden file.

The copy is frozen: a later change of the documentation reaches the test only
when the XML is copied again and the golden file written again.
