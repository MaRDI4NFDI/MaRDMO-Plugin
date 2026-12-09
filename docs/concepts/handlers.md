# Handlers

When a user selects an existing item from the MaRDI Portal or Wikidata in a questionnaire field, MaRDMO retrieves and fills in its metadata — labels, descriptions, relations, and linked sub-entities — without any manual copying.  This is the job of the *handlers*.

## Signal Wiring

RDMO emits `value_created` or `value_updated` every time the user saves an answer, and Django's `post_delete` when a value is removed.  MaRDMO's receivers are in `router.py`; at startup it builds its maps with `builders.py`:

| Map | Built by | Content |
|---|---|---|
| `HANDLER_MAP` | `build_post_save_handler_set()` | `{catalog name: {attribute URI: handler}}`: the handlers each catalog declares, the general relation handler for its relations, and the citation lookup of the publication ID |
| `DELETE_HANDLER_MAP` | `build_post_delete_handler_set()` | one entry per catalog: deleting a publication page cleans up its citation values |
| `PRESAVE_VALIDATOR_MAP` | `build_presave_validator_map()` | the validators of [Pre-Save Validation](#pre-save-validation) |

Besides the maps, the router applies three rules to every value itself:

- a saved name or description is shown in the relations that point to its item (`sync_text`);
- a tab is the item: when its ID changes, the links to it follow (`follow_tab`, see [Item IDs](ids.md));
- a deleted page takes the answers that refer to its item along (`remove_references`).

## Why Not Django Signals for the Cascade?

`value_editor()` — the helper that writes answers back into the project — saves values directly to the database.  If these writes triggered the handlers, every programmatic fill would re-activate them, creating runaway cascades.

More critically, during an RDMO project import all values are written to the database in bulk while Django signals are already active.  Using signals for the fill cascade would make handlers fire out of order against a partially-loaded project.  MaRDMO therefore uses **direct function calls** for all handler-to-handler cascading, so that fills only happen in response to genuine user interactions.

## Handler Flow

The sequence when a user picks a *Mathematical Model* from the portal:

1. RDMO emits `value_created` / `value_updated` for the model ID field.
2. The router dispatches to `Information.model(instance)`.
3. `model()` calls `_entry()`, which collects the selected QID and calls `_fill_model_batch()`.
4. `_fetch_by_source()` sends a SPARQL query (to the MaRDI Portal, and optionally Wikidata) for the model's metadata; the large MaRDI queries run in parts (see [Split Queries](#split-queries)).
5. `_fill_model_batch()` writes labels, descriptions, aliases, properties, and relations into the questionnaire pages via `value_editor()`.
6. For each related sub-entity type (Research Problems, Mathematical Formulations, Computational Tasks, …), `_fill_model_batch()` calls `_hydrate_relatants()`, which calls the matching `_fill_*_batch()` method **directly** — no signal is emitted.
7. Each `_fill_*_batch()` call fetches **all** entities of its type in one query: ten formulas of a model are one query, not ten.  The fill-in goes **level by level** (`components.fill.base.level_batch`): while a batch method fills its items, the pages of their relatives are made, but their batches are only collected, one per kind, and sent after the last item, at most 50 items each.  The tabs of a section get their numbers in this order, the items of a level before the items they lead to.
8. A `visited` set is passed through the entire call tree, so entities that refer to each other do not loop.

So the number of queries grows with the number of entity types and levels, not with the number of entities.

### Names of the pages

Every page gets its name and description once, right after the batch query of its item (`components.fill.base.name_pages`): the item's own label and description from the query, in English, else "mul".  Every batch query selects them as `?item_label` and `?item_description` (a split portal query in its first part), and `QueryBatch.from_query_batch` hands them to the instance.  A new batch query therefore selects both, and its batch method calls `name_pages()` right after `_fetch_by_source()`.

Where the query has no name for the item, has no row for it or fails, the page gets the item's fallback: the label and description of the related item that leads to it, or the parts of the selected text.  So the item tuples of the batch methods are `(fallback, external_id, set_index)`, with the fallback `(label, description)`.  Publications are named after their citation query.

Labels and descriptions of related items, authors and journals fall back to "mul" as well, as Wikidata gives many names, of people especially, only in "mul": every lookup is `COALESCE(?en, ?mul, "No Label Provided!")`, and `wbgetentities` asks with `languagefallback`.  Only aliases, the portal's class labels and the units of a data set's size stay English, because MaRDMO compares them with its own English ones (`tests/unit/test_mul_labels.py` checks every query).  The placeholders are never taken for a name (`core.values.provided`): an author or journal without description gets the one MaRDMO makes, and a Wikidata item without a name is a problem of the export.

### Portal twins and Wikidata items

Hydration ends at Wikidata relatants.  Each `_fill_*_batch` first calls `components.fill.base.use_portal_twins()` on the fetched data: a Wikidata relatant whose twin on the MaRDI Portal (same Wikidata QID, P12) fits becomes the portal item, with the portal's label and description — for relations with a page (dependencies, quantities, formulas, …) and without one (programming languages, CPUs, research fields of process steps, the models and tasks of a workflow).  So the preview shows no Wikidata duplicate of a portal item.

- The attributes, and the sections whose markers a twin must fit, are the `TWINS` tables (`model.handlers`, `workflow.handlers`, `ALGORITHM_TWINS` and `SOFTWARE_TWINS` in `components.fill.base`; `twin_fields()` turns them into markers).  Qualifier entities are addressed as `'uses_algorithm.qualifier'`.
- A twin fits by the rule of the preview's "Use this item" (`markers.contradictions`): one with classes MaRDMO does not know fits as well, as an unknown class contradicts nothing.
- One lookup per batch (`_twin_lookup()`, cached by `sources.portal.find_portal_items`); a failed lookup keeps the Wikidata items, and the preview then lists those on the portal.  A Wikidata item already on a page (`visited`) keeps its ID.
- Publications have their own rule (`publication_twins()`): the twin with the Wikidata QID that is a publication, else the portal publication with the Wikidata item's DOI (`sources.portal.portal_publications_by_doi`).  Without DOI, or not on the portal, a Wikidata publication stays one.

`_hydrate_relatants` and `_hydrate_qualifier_entities` then give every new page the name and description of its relatant and fill portal items only: a Wikidata page is not filled, so no chain of Wikidata items follows.  A Wikidata item the user selects is filled completely (`_fill`); its relatants follow the rule above.

### What gets a page

Every related item that has a section of its own gets its page, as when the user selects it in the interview: research problems, formulas, tasks, quantities, assumptions (`_hydrate_qualifier_entities`), algorithms, software and its dependencies, benchmarks, process steps, data sets, and the software and hardware of an algorithm in a process step.  Items without a section stay answers of the relation: programming languages, CPU models, methods with their instruments, and in the workflow catalog the models and tasks of a workflow.

The **model basics catalog** shares the questions of the model catalog (`questions.json`) but has no quantities, academic disciplines and formula notation.  Its hydration uses the basics queries (`_sparql_file`) and fetches no formula data (`_fill_formulation_batch`).  The export reads only answers to the catalog's own questions (`core.config.catalog_questions()`; the citation data of publications is kept).

## Split Queries

The MaRDI Portal answers queries with many `OPTIONAL` blocks slowly: the cost grows faster than the number of blocks, and blocks with several values each (aliases, relations, publications) multiply each other's rows before they are grouped.  The MaRDI queries for models, formulations, tasks and quantities (and their basics variants) therefore exist only as parts, in `model/queries/split/` (`task_mardi_1.sparql`, `task_mardi_2.sparql`, …), each with about four blocks.  The handlers still name the query by its path (`model/queries/task_mardi.sparql`), and `_fetch_by_source()` runs its parts instead; every other query, including all Wikidata queries, is a single file.

`query_sparql_parts()` runs the parts and merges their rows:

- the first part contains the required patterns and decides which items exist and how many rows each has; it runs first, and if it finds nothing, the other parts are not run;
- every further part returns one row per item with its own columns, which are added to that item's rows; they do not depend on each other and run at the same time, at most `MaRDMO.sources.sparql.PARTS_IN_PARALLEL` (4) at once;
- if any part fails, no item of the batch is filled.

The merged rows have the shape of a single query's rows, so the parsing in `model/entities.py` does not depend on the split.  Which part requests which column, and the rules for changing the parts, are in the [README of the split queries](https://github.com/MaRDI4NFDI/MaRDMO-Plugin/blob/main/MaRDMO/model/queries/split/README.md).

## Wikidata's Query Service

MaRDMO queries Wikidata's query service in its QLever version (WDQS v2, `MaRDMO.core.constants.WIKIDATA`): `query-next.wikidata.org` for the main graph and `query-scholarly-next.wikidata.org` for the scholarly articles, which Wikidata keeps in a graph of their own.  A query of the main graph reaches them by federation, `SERVICE <https://query-scholarly-next.wikidata.org/sparql>` (the service allows only this exact address).  When Wikidata moves v2 to `query.wikidata.org`, only the constants change.

The queries are plain SPARQL 1.1:

- **Labels and descriptions** are read with `rdfs:label` and `schema:description` in English, else `mul`; Wikidata's label service is not used.
- **No query hints** (`hint:Prior …`): v2 ignores them.
- **Numbers** may come as `"6.0"`: counts are read as whole numbers (`MaRDMO.workflow.entities.Cpu`).

Unauthenticated, the service takes about 4 queries per second and 240 per minute per IP address or user agent, with a timeout of 60 seconds; a MaRDMO request sends at most three Wikidata queries at once.

## Database Writes and Network Requests

Selecting a large item writes hundreds of values.  The router therefore runs every handler inside `writes.batched_writes()`:

- On PostgreSQL and MySQL, the writes of `value_editor()` are collected in one transaction, which is committed before every request to an external service and at the end.  The database is never locked while MaRDMO waits for the network.  If a handler fails, only the writes since the last commit are rolled back.
- On SQLite, every value is committed on its own.  SQLite locks the whole database, and a longer transaction that reads before it writes fails with *database is locked* when another user saves at the same time.
- Attributes looked up by URI are remembered until the handler finishes.

All requests to external services go through `sources.http.http_session()`, which commits the pending writes and reuses one HTTP session per thread.

A handler runs inside the request that saves the answer, so a struggling portal must not hold it for minutes:

- A SPARQL query is given up after 30 seconds and retried once on a timeout, a connection error, or the answers 429, 502, 503 and 504, after the portal's `Retry-After` (at most 10 seconds) or 2 seconds.  If it fails again, the items of that query are not filled and the failure is logged.
- `wbgetentities` (`sources.wikibase.get_entities`, resilient mode) retries with backoff, caps every wait (including `Retry-After`) at 20 seconds and stops after 45 seconds per batch.  A chunk that keeps timing out is bisected to isolate one unresponsive item, and after three dead chunks in a row the portal is skipped for two minutes (circuit breaker); what resolved is filled in.
- The same rule (`sources.http.request_with_retry()`) retries the portal's TeX check once; the checks before an export retry twice (see [Export](export.md)).

A new publication, selected by its identifier, is saved at once: its handler (`publication.handlers.new_publication`) stores the identifier as the page's hidden reference (an arXiv ID with its DOI) and starts the citation lookup in a background thread once the answer is committed (`transaction.on_commit`), so the interview does not wait for the citation services.  The thread (`lookup_publication`) writes the citation and the identifiers its sources know into the page's hidden answers only if the page still has this publication and identifier, logs a failure, and closes its database connection.  What it does not find, the preview looks up again (`PublicationRetriever.get_information`).

RDMO copies a tab without signals, so a handler never sees the copy.  The router acts when the copy request has finished (`request_finished`, by the request path it remembers): copies of own items get IDs of their own (see [Item IDs](ids.md)).

The portal returns the values of a list column (relations, aliases, publications, …) in no fixed order.  `values.split_value()` sorts them, relatants by ID, so adding the same item twice fills the same pages in the same order.

## Pre-Save Validation

Before an answer is written to the database, the `pre_save` receiver looks up its attribute URI in `PRESAVE_VALIDATOR_MAP` and calls the matching validator.  A validator raises `rest_framework.exceptions.ValidationError` to reject the value; RDMO then shows the message below the question.

Only answers saved through the interview are validated.  Writes made by the handlers run inside `writes.internal_write()` and skip these validators, so importing an item never fails because of a pre-save rule; imported data is checked before the export instead.  The rules, where they apply, and their exceptions are in [Validation](validation.md).
