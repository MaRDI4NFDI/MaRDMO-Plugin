# MaRDMO dev tests

Manual checks before a release.  This folder is a git worktree of the orphan
branch `dev-tests`, which holds only these scripts; the code branches ignore it
through `.git/info/exclude` (it was set up with
`git worktree add --orphan -b dev-tests dev-tests`).  Results go to `results/`,
which is not committed.

The scripts check the code in the main worktree (`../MaRDMO`), whichever
branch is checked out there.

Rules for every script:

- Read-only towards the MaRDI Portal and Wikidata: no script posts anything.
- Temporary RDMO projects are created with a `TEMP` title and deleted at the end.
- Paths come from environment variables, with the local paths as defaults.
- `common.py` stops every script if MaRDMO is not configured for the MaRDI Portal
  (`MARDMO_PROVIDER` in the RDMO settings), since the test items are portal items.

| Script | Checks | Needs |
|---|---|---|
| `static_attributes.py` | attribute and option URIs used by the code exist in the questionnaire XML (`QUESTIONNAIRE`, default `~/Work/MaRDMO-Questionnaire/catalog`) | nothing |
| `idempotence.py` | selecting an item twice changes nothing; a relatant deleted by hand comes back on re-selection; filling items in reverse order gives the same content (items from `items.json`; `TYPES`, `LIMIT`, `CASES`, `GROUPS`, `OUT`) | RDMO app, portal read access |
| `deletion.py` | deleting one set per section the way RDMO's `delete_set` does removes exactly that set (sections with 12+ sets lose set 1, so sets 10-19 show collateral loss); checks, export and preview still run; re-selecting the main item brings the items back (`ITEMS`, e.g. `model_all` for every model in `items.json`; `QUICK=1`; `RDMO_FILTER_SET=fixed` to patch RDMO's prefix bug in-process; `OUT`) | RDMO app, portal read access |
| `roundtrip_collect.py` | round trip portal item → project → export payload: saves answers, check messages and the payload (built also when the checks fail, nothing is posted) per item for offline comparison; an unchanged item should give no new items and only statements that already exist (`TYPE`, `ITEMS`, e.g. `model_all` or `algorithm_all`; `QIDS`; `LIMIT`; `OUT`) | RDMO app, portal read access |
| `preview_payload.py` | renders the preview as on the export page, then builds the export payload of the same project (nothing is posted); saves both per item for `preview_compare.py` (`TYPE`, `ITEMS`, `QIDS`, `LIMIT`, `MOCK=1` for the workflow with the mock usages of `workflow_mock.py`, `OUT`) | RDMO app, portal read access |
| `preview_compare.py` | offline: parses the saved previews and compares them with the payloads in both directions — items, relations (with the expected property, direction and role per relation label), assumptions, formulas, formula elements, aliases, literals and qualifiers (`python3 preview_compare.py results/preview-model ...`) | nothing |
| `preview_edits.py` | preview against payload after typical interview entries on a portal item (new items of the user's own, formulas with elements, relations with roles and assumptions, alias, publication by DOI); saves like `preview_payload.py`, compared with `preview_compare.py` (`CASES`, `OUT`) | RDMO app, portal read access |
| `unchanged_export.py` | offline: what the export of an unchanged import would write, from the payloads of `preview_payload.py` or `roundtrip_collect.py` — statements not on the portal (new or extended with qualifiers) and new items, per item; should be none (`python3 unchanged_export.py results/roundtrip-model-all ...`; exit status 1 otherwise) | nothing |
| `qualifier_merge.py` | how the export classifies statements whose qualifiers were changed (exists / partial / new) in cases on real portal items: contains with and without role, assumptions on specializations, parameters and platforms of workflow usages, publication roles; prints the expected result per case (`OUT`) | RDMO app, portal read access |
| `publication_sources.py` | each DOI of a list in `items.json` (`publication_sources`, `publication_sources_2`, `publication_sources_3`: 32 DOIs each, the third from other journals and publishers — on the portal, only on Wikidata, new via Crossref, DataCite, preprints, books) through every citation source: once as in the interview and once per source with the others switched off in the test process; saves preview and payload per run (`ITEMS`, `CONFIGS`, `ONLY`, `LIMIT`, `OUT`) | RDMO app, portal read access |
| `publication_report.py` | offline evaluation of `publication_sources.py`: fields per source, matching of authors and journals against identifiers looked up directly on the portal and Wikidata, `preview_compare.py` per run (`python3 publication_report.py results/publication-sources`) | portal and Wikidata read access |
| `duplicates_dois.py` | publications by DOI against the duplicate rules (#141): for every DOI of the four publication lists in `items.json` (`publication_duplicates`: 50 DOIs not on the portal, chosen for Wikidata authors with and without ORCID iD, journals without ISSN, recent papers, preprints, software, many authors) the real preview and export (no author or journal in the preview section or stopping the export; preview and export use the same marker sections), then faked portal entries per author/journal rule and a faked HTTP 422 at upload (first item, middle, an author/journal); runs with **pytest in the plugin's test environment**, not the RDMO app: `QUESTIONNAIRE=... pytest dev-tests/duplicates_dois.py --force-enable-socket -p no:cacheprovider` (`ITEMS`, `ONLY`, `LIMIT`, `OUT`) | portal, Wikidata and citation sources read access |
| `publication_dois.py` | real DOIs through everything #158 does with a publication: dropdown (with its own timeout), citation (sources, the one used, what it lacks), duplicate check, the portal twin of a Wikidata publication; per entry of `items.json` `publication_dois` (49, with `expect`); runs with **pytest in the plugin's test environment**, like `duplicates_dois.py` (`ONLY`, `LIMIT`) | portal, Wikidata and citation sources read access |
| `publication_ids.py` | real DOIs, arXiv IDs and zbMATH numbers through everything #219 does with a publication (clean-up and check, dropdown, lookup of a new publication with the identifiers the sources add, what the export writes, the duplicate check); samples in `publication_ids.json` (about 100 per source, deliberately with odd ones; made by `publication_ids_samples.py`, read-only; round 2 `publication_ids_2.json`: 50 per period old, middle, new and source, none used before, `SAMPLES=publication_ids_2.json`); findings are contradictions between the steps; runs with **pytest in the plugin's test environment**, like `duplicates_dois.py` (`SOURCES`, `ONLY`, `LIMIT`) | portal, Wikidata, arXiv, zbMATH and citation sources read access |
| `labels_from_queries.py` | the check of #229: the name and description of the pages from the batch queries (`?item_label`, `?item_description`, the first part of a split query), the old text split and what MaRDMO writes now (query, else fallback), each against the API's (`wbgetentities`, en, else mul); the 18 batch queries on the portal (20 items of their class, seeded, and 20 labels ending with ")") and on Wikidata (the samples of `wdqs_v2.json`, 20 quantities of physics); no project; runs with **pytest in the plugin's test environment** (`OUT`) | portal and Wikidata read access |
| `wdqs_v2.py` | the spike of #228: MaRDMO's Wikidata queries (the 19 of the fill-in, the DOI lookup and the citation rows of selected publications, the class check of the dropdowns) on Wikidata's old query service (Blazegraph) and on v2 (QLever), rows compared and parsed as MaRDMO reads them, with the times; samples in `wdqs_v2.json` (20 items per query, 50 DOIs, 150 search terms; made by `wdqs_v2_samples.py` from qlever.dev); ran on the queries of before #228 (see the module); runs with **pytest in the plugin's test environment** (`PARTS`, `OUT`) | Wikidata query services and qlever.dev read access |
| `workflow_mock.py` | workflow Q6032641 with mock algorithm and method usages added to its process steps: selecting twice, a usage gained on the portal, a usage set deleted by hand, order of process steps; every usage set must hold exactly one usage | RDMO app, portal read access |
| `cycles_real.py` | the relation graphs of real portal items as new items, for the cycle breaking of the export (#164): per item of `items.json` (default the lists `model`, `algorithm`, `workflow`) it hydrates the item into a TEMP project of the plugin's test database, builds the export payload without the checks against the portal, makes every item new and writes the graph to `tests/data/cycles/` (for `tests/unit/test_cycles_real.py`) and the project to `results/cycles/`; prints items, references, cycles, statements added afterwards and time.  **pytest in the plugin's test environment**, like `duplicates_dois.py` (`ITEMS`, `ONLY`, `LIMIT`) | portal read access |
| `convert_old_project.py` | offline: converts a project export of a MaRDMO before 0.8.0 to item IDs (pages get `user:` IDs, relations the ID of their item's page), e.g. a hand-made documentation before it becomes a test project; changes the file in place | nothing |

`spikes/` holds the scripts of design spikes, kept with their decisions: the
Wikidata filters of the dropdowns (#170: `wikidata_roots.py`, `wikidata_negative.py`,
`wikidata_noise.py`, `wikidata_properties.py`), what RDMO does with tabs on copy,
import and delete (`test_tab_identity.py`), and the layout of the dropdown options
(#142: `test_option_layout_browser.py`, `option-layout.patch`).  Read-only towards
the portal and Wikidata, like the scripts above.

`common.py` holds the helpers the scripts share (selecting an item the way the
interview does, dumping values, comparing content without set numbers).

`items.json` holds the test items per type: MaRDI models and algorithms and
Wikidata models, picked evenly by number of statements, every model and every
algorithm on the portal (`model_all`, `algorithm_all`; items with the MaRDI
model or algorithm profile), and the one MaRDMO workflow on the portal (Q6032641; the other items with the workflow profile are
script-based workflows created elsewhere), and `multirole`: models whose tasks or formulas hold
"contains" statements with several roles (e.g. initial value of an ODE and parameter).

Run Django scripts with the RDMO app, e.g.

    cd ~/Work/test/rdmorganiser/rdmo-app
    env/bin/python manage.py shell < ~/Work/MaRDMO-Plugin/dev-tests/<script>.py
