# Handlers

When a user selects an existing item from the MaRDI Portal or Wikidata in a questionnaire field, MaRDMO automatically retrieves and fills in all associated metadata — labels, descriptions, relations, and linked sub-entities — without any manual copying.  This is the job of the *handlers*.

## Signal Wiring

RDMO emits a `value_created` or `value_updated` signal every time a questionnaire answer is saved by the user.  MaRDMO registers signal receivers in `router.py`.

At startup, `build_handler_map()` constructs a nested lookup table:

```
{ catalog_uri: { attribute_uri: handler_method } }
```

On each incoming signal the router checks the active catalog and the URI of the saved attribute, and dispatches to the matching handler method.  A separate `DELETE_HANDLER_MAP` handles cleanup when a value is removed: it deletes all dependent answers that were previously filled in for that entity.

## Why Not Django Signals for the Cascade?

`value_editor()` — the helper that writes answers back into the project — saves values directly to the database.  If these writes triggered Django signals, every programmatic fill would re-activate handlers, creating runaway cascades.

More critically, during an RDMO project import all values are written to the database in bulk while Django signals are already active.  Using signals for the fill cascade would cause handlers to fire out of order against a partially-loaded project, producing incomplete or corrupt results.  MaRDMO therefore uses **direct function calls** for all handler-to-handler cascading, ensuring that fills only happen in response to genuine user interactions.

## Handler Flow

The sequence when a user picks a *Mathematical Model* from the portal:

1. RDMO emits `value_created` / `value_updated` for the model ID field.
2. The router dispatches to `Information.model(instance)`.
3. `model()` calls `_entry()`, which collects the selected QID and calls `_fill_model_batch()`.
4. `_fetch_by_source()` fires a SPARQL query (against MaRDI Portal, and optionally Wikidata) to retrieve the model's metadata; for the large MaRDI queries it runs the query in parts (see [Split Queries](#split-queries)).
5. `_fill_model_batch()` writes labels, descriptions, aliases, properties, and relations into the appropriate questionnaire pages via `value_editor()`.
6. For each related sub-entity type (Research Problems, Mathematical Formulations, Computational Tasks, …), `_fill_model_batch()` calls `_hydrate_relatants()`, which in turn calls the corresponding `_fill_*_batch()` method **directly** — no signal is emitted.
7. Each `_fill_*_batch()` call batches its SPARQL query across **all** entities of that type at once.  For example, if the selected model contains ten Mathematical Formulations, all ten are fetched in a single query and then distributed across the ten questionnaire pages.  The same applies to linked Research Problems, Computational Tasks, and so on.  Linked publications are fetched the same way, with one query per source (MaRDI Portal, Wikidata) for up to 50 publications.
   The fill-in goes **level by level** (`components.fill.base.level_batch`): while a batch method fills its items, the pages of their relatives are made in the same order as before, but their batches are only collected, one per kind, and sent after the last item, at most 50 items each.  So the quantities of all ten formulas are fetched in one batch, not in ten.  For the free fall model (vacuum) this takes the selection from 160 requests to 71 (about 11 s to 7 s, with the same answers); the tabs of a section get their numbers level by level (the items of a level before the items they lead to).
8. A `visited` set is passed through the entire call tree to prevent infinite loops when entities reference each other cyclically.

**Names of the pages (#229).**  Every page gets its name and description once, right after the
batch query of its item (`components.fill.base.name_pages`): the item's own label and description
from the query, in English, else "mul".  Every batch query of a page selects them as
`?item_label` and `?item_description` (a split portal query in its first part), and
`QueryBatch.from_query_batch` hands them to the instance.  Where the query has none, has no row
for the item or fails, the page gets the item's fallback: the label and description of the
related item that leads to it, or the parts of the selected text.  So the item tuples of the
batch methods are `(fallback, external_id, set_index)`, with the fallback `(label, description)`.
A Wikidata item that is not filled further (no Wikidata chains, see below) is named with its
related item's data.  Publications are named after their citation query, from its `label` and
`description` (the query's "No Label Provided!" / "No Description Provided!" count as missing).
A new batch query of a page therefore selects `?item_label` and `?item_description`, and its
batch method calls `name_pages()` right after `_fetch_by_source()`.
The labels and descriptions of related items, authors and journals fall back to "mul" too
(#272): Wikidata gives many names, of people especially, only in "mul".  Every lookup is
`COALESCE(?en, ?mul, "No Label Provided!")`, and `wbgetentities` asks with `languagefallback`;
only aliases, the portal's class labels and the units of a data set's size stay English, because
MaRDMO compares them with its own English ones (`tests/unit/test_mul_labels.py` checks every
query).  The placeholders are never taken for a name (`core.values.provided`): an author or a
journal without description gets the one MaRDMO makes, and a Wikidata item without a name is a
problem of the export, not an item named "No Label Provided!".
Checked against the API for 685 real items of all 36 batch queries
(`dev-tests/labels_from_queries.py`): the written name and description equal the item's own
for every one.  Wikidata's main graph lacks the labels of some items that its graph split put
into the scholarly graph (e.g. NIOSH methods); those get the fallback.

**Wikidata chains (#166).**  Hydration ends at Wikidata relatants.  Each `_fill_*_batch`
first calls `components.fill.base.use_portal_twins()` on the fetched data: every Wikidata relatant of a
relation attribute whose twin on the MaRDI Portal (same Wikidata QID, P12) fits becomes the
portal item, with the portal's label and description, both for relations with a page
(dependencies, quantities, formulas, ...) and without one (programming languages, CPUs,
research fields of process steps, the models and tasks of a workflow), so the preview shows
no Wikidata duplicate of a portal item.  The attributes and the sections whose markers a twin
must fit are the `TWINS` tables (`model.handlers`, `workflow.handlers`, `ALGORITHM_TWINS` and
`SOFTWARE_TWINS` in `components.fill.base`; `twin_fields()` turns them into markers); qualifier entities
are addressed as `'uses_algorithm.qualifier'`.  A twin fits by the rule of the preview's "Use
this item" (`markers.contradictions`): one with classes MaRDMO does not know (a plain Wikidata
import, e.g. the Laplace operator Q7276420 of the heat equation) fits as well, as an unknown
class contradicts nothing.  One lookup per batch (`_twin_lookup()`, cached by
`sources.portal.find_portal_items`); a failed lookup keeps the Wikidata items, the preview then lists
those on the portal.  A Wikidata item already on a page (`visited`) keeps its ID.  Publications
have their own rule (`publication_twins()`, #158): the twin with the Wikidata
QID that is a publication, else the portal publication with the Wikidata
item's DOI (one `wbgetentities` request to Wikidata for the DOIs, one portal
search for all of them, `sources.portal.portal_publications_by_doi`); without DOI,
or not on the portal, a Wikidata publication stays one.

`_hydrate_relatants` and `_hydrate_qualifier_entities` then give every new page the name and
description of its relatant (item type: the `item_type` of `_RelatantSpec.fill_method`) and fill
portal items only; a Wikidata page is not filled, so no Wikidata chain follows.  A Wikidata item
the user selects is filled completely (`_fill`), its relatants follow the rule above.  Without
this, a Wikidata formula filled its whole formula graph (Ohm's law: 68 quantity pages, 81
requests, about two minutes; now 4 pages, 18 requests, a few seconds), and a Wikidata software
its whole dependency tree.

**The model basics catalog (#168)** shares the questions of the model catalog
(`questions.json`) but has no quantities, academic disciplines and formula notation.  Its
hydration uses the basics queries (`_sparql_file`) and fetches no formula data
(`_fill_formulation_batch`), so a selected formula brings no notation and no quantity pages.
The export reads only answers to the catalog's own questions (`core.config.catalog_questions()`,
from the catalog's pages and questions; the citation data of publications is kept): answers
an older MaRDMO wrote there neither block nor reach the portal.

Every related item that has a section of its own gets its page this way, as when the user
selects it in the interview: research problems, formulas, tasks, quantities, assumptions
(`_hydrate_qualifier_entities`), algorithms, software and its dependencies, benchmarks, process
steps, data sets, and the software and hardware of an algorithm in a process step.  Items
without a section stay answers of the relation: programming languages, CPU models, methods with
their instruments, and in the workflow catalog the models and tasks of a workflow.

The batching principle ensures that the number of SPARQL queries scales with the number of distinct *entity types* and levels in the cascade, not with the number of individual entities.

## Split Queries

The MaRDI Portal answers queries with many `OPTIONAL` blocks slowly: the cost grows faster than the
number of blocks, and blocks with several values each (aliases, relations, publications) multiply
each other's rows before they are grouped.  The MaRDI queries for models, formulations, tasks and
quantities (and their basics variants) therefore exist only as parts, in `model/queries/split/`
(`task_mardi_1.sparql`, `task_mardi_2.sparql`, …), each with about four blocks.  The handlers still
name the query by its path (`model/queries/task_mardi.sparql`), and `_fetch_by_source()` runs its parts
instead; every other query, including all Wikidata queries, is a single file as before.

`query_sparql_parts()` runs the parts and merges their rows:

- the first part contains the required patterns and decides which items exist and how many rows each
  has; it runs first, and if it finds nothing, the other parts are not run;
- every further part returns one row per item with its own columns, which are added to that item's rows;
  they do not depend on each other and run at the same time, at most four at once
  (`MaRDMO.sources.sparql.PARTS_IN_PARALLEL`): selecting the action potential model takes about 2.5 s
  instead of 4 to 6 s;
- if any part fails, no item of the batch is filled.

The merged rows have the shape of a single query's rows, so the parsing in `model/entities.py` does not
depend on the split.  Which part requests which column, and the rules for changing the parts, are
listed in the [README of the split queries](https://github.com/MaRDI4NFDI/MaRDMO-Plugin/blob/main/MaRDMO/model/queries/split/README.md).

## Wikidata's Query Service

MaRDMO queries Wikidata's query service in its QLever version (WDQS v2, #228;
`MaRDMO.core.constants.WIKIDATA`): `query-next.wikidata.org` for the main
graph and `query-scholarly-next.wikidata.org` for the scholarly articles,
which Wikidata keeps in a graph of their own.  A query of the main graph
reaches them by federation, `SERVICE <https://query-scholarly-next.wikidata.org/sparql>`
(the service allows only this exact address).  The old service (Blazegraph,
`query-main`) may slow down from February 2027 and is to be switched off by
the end of June 2027; when Wikidata moves v2 to `query.wikidata.org`, only
the constants change.

The queries are plain SPARQL 1.1:

- **Labels and descriptions** are read with `rdfs:label` and
  `schema:description` in English, else `mul` (a label without either is the
  QID, as Wikidata's label service gives it).  The label service still works
  on v2, but nested in an `OPTIONAL` it gave no labels and took many seconds.
- **No query hints** (`hint:Prior …`): v2 ignores them.
- **Numbers** may come as `"6.0"`: counts are read as whole numbers
  (`MaRDMO.workflow.entities.Cpu`).

Unauthenticated, the service takes about 4 queries per second and 240 per
minute per IP address or user agent, with a timeout of 60 seconds; a MaRDMO
request sends at most three Wikidata queries at once (the publication lookups
in the background).  `dev-tests/wdqs_v2.py` compares every Wikidata query of
MaRDMO on both services.

## Database Writes and Network Requests

Selecting a large item writes hundreds of values.  The router therefore runs every
handler inside `writes.batched_writes()`:

- On PostgreSQL and MySQL, the writes of `value_editor()` are collected in one
  transaction, which is committed before every request to an external service and
  at the end.  The database is never locked while MaRDMO waits for the network.
  If a handler fails, only the writes since the last commit are rolled back.
- On SQLite, every value is still committed on its own.  SQLite locks the whole
  database, and a longer transaction that reads before it writes fails with
  *database is locked* when another user saves at the same time.
- Attributes looked up by URI are remembered until the handler finishes.

All requests to external services go through `sources.http.http_session()`, which
commits the pending writes and reuses one HTTP session per thread, so repeated
requests to the same service keep their connection open.

A handler runs inside the request that saves the answer, so a struggling portal must not
hold it for minutes:

- A SPARQL query is given up after 30 seconds and retried once on a timeout, a
  connection error, or the answers 429, 502, 503 and 504, after the portal's
  `Retry-After` (at most 10 seconds) or 2 seconds.  If it fails again, the items of
  that query are not filled and the failure is logged.
- `wbgetentities` (`sources.wikibase.get_entities`, resilient mode) retries with
  backoff, caps every wait (including `Retry-After`) at 20 seconds and stops after
  45 seconds per batch: the timeout of each attempt is shortened to the time left.
  A chunk that keeps timing out is bisected to isolate one unresponsive item, and
  after three dead chunks in a row the portal is skipped for two minutes (circuit
  breaker); what resolved is filled in.
- The same rule (`sources.http.request_with_retry()`) retries the portal's TeX check
  once; the checks before an export retry twice (see [Export](export.md)).

A new publication (selected by its identifier, #158, #219) is saved at once:
its handler (`publication.handlers.new_publication`) stores the identifier as
the page's hidden reference (an arXiv ID with its DOI) and starts the
citation lookup in a background thread once the answer is committed
(`transaction.on_commit`), so the interview does not wait for the citation
services.  The thread (`lookup_publication`) writes the citation and the
identifiers its sources know (e.g. the DOI of a zbMATH document) into the
page's hidden answers only if the page still has this publication and
identifier, logs a failure, and closes its database connection.
What it does not find, the preview looks up again
(`PublicationRetriever.get_information`).

RDMO copies a tab without signals, so a handler never sees the copy.  The router
acts when the copy request has finished (`request_finished`, by the request path it
remembers): copies of own items get IDs of their own (see [Item IDs](ids.md)).

The portal returns the values of a list column (relations, aliases, publications, …)
in no fixed order.  `values.split_value()` sorts them, relatants thereby by ID, so
adding the same item twice fills the same pages in the same order.

## Pre-Save Validation

In addition to the post-save handler dispatch, MaRDMO registers a `pre_save`
receiver on the RDMO `Value` model.  Before an answer is written to the
database, the router looks up the attribute URI in `PRESAVE_VALIDATOR_MAP`
(assembled by `build_presave_validator_map()` in `builders.py`) and calls the
matching validator.  A validator raises `rest_framework.exceptions.ValidationError`
to reject the value; RDMO then shows the message below the question in the
interview.

Only answers saved through the interview are validated.  Writes made by the
handlers themselves run inside `writes.internal_write()` and skip these
validators, so importing an item never fails because of a pre-save rule;
imported data is checked before the export instead.  The rules, the
places where they are applied, and the exceptions are described in
[Validation](validation.md).
