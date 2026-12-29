# Export Pipeline

Opening "Export to MaRDI Portal" in the "Export / Import" area of an RDMO project
starts a two-phase pipeline.  RDMO 3 shows the export's HTML in its own page and posts
every form in it to the export's `submit()`, with the name of the button clicked
(`MaRDMO.main.MaRDMOExportProvider`, answers as `rdmo.core.plugins.PluginResponse`).
**Opening** the export renders a documentation preview; the **export button** at the
bottom of the preview performs the authenticated upload.  This page walks through
every step in order.

---

## Phase 1 — Preview (opening the export)

### 1. Catalog Check

`render()` looks up the active project catalog in the template map.  If the catalog
is not one of the MaRDMO catalogs, an error is shown immediately.

### 2. Collecting Answers

`get_post_data('preview')` reads all RDMO project values and assembles them into a
nested answers dict via `project.answers.process_question_dict()`, organised by entity type (e.g.
`{"model": {...}, "formulation": {...}, "publication": {...}}`).  In preview mode,
publication metadata is fetched and merged in, and `prepare.preview()` turns the data
into display-ready structures for the template (e.g. paired algorithm–software entries,
model–task pairs).

Publications from Wikidata, and new ones (selected by their identifier) that have no
citation yet, are looked up by their DOI, else their arXiv ID or zbMATH number (MaRDI
Portal, Wikidata, Crossref, DataCite, zbMATH, doi.org, ORCID).  A new publication
usually has its citation already, from the lookup in the background when it was
selected (see [Handlers](handlers.md#database-writes-and-network-requests)).  The
preview changes no ID: a publication on the portal is offered in the box "Items
already on the MaRDI Portal" instead.  Up to three publications are looked up at the
same time, and a result is kept in Django's cache for an hour — only if the MaRDI
Portal and Wikidata answered and some source knows the publication.

### 3. Preview

The answers dict is passed to the catalog's Django template, which renders an **HTML
documentation preview** of everything the user has entered.  What the checks find
(missing fields, invalid URLs, DOIs, swMATH IDs, numbers, …) is marked in red at the
field it belongs to (see [Validation](validation.md)).  In model catalogs every
formula is checked with the MaRDI Portal's TeX checker; a rejected formula is shown as
raw TeX with the check's explanation.  A second "Export to MaRDI Portal" button at the
bottom of the preview starts the export.

Publications are shown as the export writes them: a citation line from the parts that
are known (authors, year, title, journal, volume, issue, pages), what the export
creates on the MaRDI Portal (the publication, its journal, new authors), and, in a
collapsible *Authors and journal* section, every author and the journal with its
status (on the MaRDI Portal, new, or name only) and its identifiers.

#### Before you export

The preview runs everything the export checks (`MaRDMO.export.pipeline.run`): the
[validation checks](#5-validation-checks) and, when they find nothing, the export
itself on a copy of the answers, without posting ([payload
construction](#6-payload-construction) with its checks against the MaRDI Portal, and
the [order of creation](#7-order-of-creation)).

What it finds is shown at the top, in the box **Before you export**
(`partials/_before_export.html`):

- **Items already on the MaRDI Portal** (below);
- **Imported answers to check** (#361): the tabs whose answers were imported from a
  source (stated in it, or inferred from it) and that nobody has confirmed yet
  (`MaRDMO.exchange.review.pending`). Each tab is listed with its number of imported
  answers and a link to its page in the questionnaire. The user confirms the tab
  there with "I checked this tab" (see
  [Exchange Format](exchange-format.md#provenance));
- **Symbols without a quantity** (#367): the formulas and quantity definitions of the
  user's own items with symbols that no symbol table defines (below);
- **Errors, inconsistencies and incomplete documentation**: the problems
  (`MaRDMO.export.problems.Problem`) by section and page, each page linked to its
  place in the preview and to its page in the questionnaire
  (`MaRDMO.project.pages.interview_urls`; RDMO opens a page, not a tab, so the tab is
  named).  The export's own problems have no page and are listed under *Export*;
- **Portal items you could complete** (optional, below).

The first four prevent the export: its button stays on the page but is disabled, and
its hover text says why:

| Case | The preview says |
|---|---|
| problems | fix the points under *Before you export*, then open the preview again |
| items on the MaRDI Portal already | decide on them first |
| imported answers not confirmed | check them and confirm each tab in the questionnaire |
| symbols without a quantity | decide on them first |
| the MaRDI Portal did not answer (duplicate lookup, TeX check, statements of existing items) | the portal is not reachable at the moment; **Check again** opens the preview again |

The export button runs the same checks again, because a tab may have been changed
or its confirmation undone since the preview. Unconfirmed tabs then end the export
with "Imported answers not checked" and the list of tabs. The export provider
(`main.py`) reads the review and hands it to the pipeline as `unconfirmed`, because
the `export` layer does not use `exchange`.

The portal requests of the preview give up sooner than those of the export: one retry
after 2 seconds, 30 seconds per check (`MaRDMO.sources.http.check_limits`).

#### Symbols without a quantity

A letter of a formula that no symbol table defines may be a quantity the user forgot,
or an index, a function or an integration variable: MaRDMO cannot tell, so the user
decides.  The box lists each formula with its symbols: the user adds them to a symbol
table in the questionnaire, or clicks **Confirm**, which posts to the export's
`submit()`.  It reads the formula again and confirms only the symbols the user saw that
the formula still has.

A confirmation holds per formula and symbol (`MaRDMO.project.confirmed_symbols`): a
symbol that comes into the formula later is asked for again, and the next confirmation
forgets those the formula no longer has.  The formula's page in the preview shows the
confirmed symbols, with **Undo**.  They are kept as an answer of the project, for the
attribute `mardmo-confirmed-symbols`, which no question asks for.  Without the attribute
(an older questionnaire) the symbols are listed, but do not prevent the export.

`services.check` lists them among the hints.  Formulas of MaRDI Portal items are not
asked about, also not as hints on a curated tab: their symbol tables stay as the portal
has them, and 392 of the 875 MathModDB formulas on the portal have letters without a
row (2026-12-29), in a sample mostly indices, a differential or another spelling of a
symbol of the table.

#### Portal items you could complete

The export creates own items and Wikidata items, so what their pages lack, or an
invalid value on them, prevents it.  A MaRDI Portal item is not created.  What it
lacks (a reference, a short description, the size of a data set, …) is a **hint**
(`Problem.hint`, `ChecksBase._missing`): listed in the blue part of the box and marked
in blue at its field.  An invalid value is a hint only if the portal item has it
already (`ChecksBase._invalid` looks up the item's statements): MaRDMO does not write
it.  Where the user chooses the kind of the value, it must be of the same kind there: a
URL of the item is not its DOI (#445).  One the user added is written, so it is a problem.  A broken structure (a
relation without type or target, an item without page, the same item twice) is a
problem everywhere.

The preview shows hints only where the user can act on them (#442): on the tabs of
items the user curates (see [Curation](curation.md)), and on tabs of portal items without
a baseline, which are not locked.  The hints of **locked tabs** (loaded from the portal,
not curated; `Gate.locked_hints`) are only counted: a grey line below the box says how
many portal items could be completed, and that curating them shows what is missing.
`services.check` lists the hints of all portal items.

Hints never disable the export: with hints only, the box is blue and says *Nothing
prevents the export*.  What the user completes in the questionnaire is added to the
portal item; on a curated tab a value can be corrected as well.

#### Items already on the MaRDI Portal

Before the template, `MaRDMO.export.duplicates.preview_duplicates` looks up the items
the export would create, with the same rules as the export (see [Payload
Construction](#6-payload-construction); the results are cached, so the export reuses
them).  Each item found is listed with where it is entered (page and tab, linked to
the questionnaire), the portal item to check (its QID, linked), and a decision between
**Use this item** and **Redefine**.  Choosing shows one button, **Apply** or **To the
questionnaire**, so no click on the switch changes answers.  When "Use this item" is not
possible, it is greyed out, and an **i** explains why and what to do:

| Case (`row.action`) | Use this item | Redefine |
|---|---|---|
| `reuse`: none of the markers the export would give the item (`SECTION_MARKERS`, see below) contradicts the portal item's | **Apply** | rename it on its page |
| `rename`: an own item, the portal item is another kind of item | greyed out | rename it on its page |
| `replace`: a Wikidata item whose portal twin is another kind of item | greyed out | choose another item or make it a new item (a new name would not change its Wikidata QID) |
| `rename`, rule `documentation`: an own item with the label and description of a Wikidata item of the same documentation (the portal takes only one) | greyed out | rename it, or select the Wikidata item |
| `unknown`: the portal item's markers could not be looked up | greyed out | rename it, or open the preview again later |

An item no question asks for has no **Redefine**: MaRDMO filled it in, and the row says so.

Authors, journals and languages of publications are not listed: MaRDMO takes them from the
citation, and the export decides for them (see [Payload
Construction](#6-payload-construction)).  If the lookup failed, the section says so,
and the export waits until the portal answers.

**Apply** posts `reuse` with the item and the portal item to the export's `submit()`
(RDMO checks the CSRF token; MaRDMO RDMO's permission `projects.change_value_object`).
The export trusts nothing of the request: it looks the duplicate up again and refuses
unless the preview would offer this action for exactly this item and portal item.  Then
`MaRDMO.export.duplicates.reuse` gives every answer with the item's ID(s) the portal
item's `mardi:` ID and text, and its page the portal item's label and description (see
[Item IDs](ids.md#using-a-portal-item-instead)), and the preview is shown again, with
its checks run again.  The export then adds what the documentation says to the portal item, with the
markers it lacks.

---

## Phase 2 — Export (the export button)

### 4. Credential Check

`submit()` checks that `oauth2_client_id` and `oauth2_client_secret` are present in
the Django settings.  If either is missing, an error is shown before any data
is processed.  The other buttons of the preview do not export: *Cancel* goes back to
the project, *Check again* (when the portal did not answer) shows the preview again,
as does *Back to the preview* of an error.

### 5. Validation Checks

`get_post_data()` collects the answers again (without publication retrieval), and
`MaRDMO.export.pipeline.run` runs what the preview ran.  The catalog's checks
(`ModelChecks.run()` …) validate the answers for completeness and consistency,
including the value formats of [Validation](validation.md) and, in the detailed model
catalog, the formula check with the TeX checker.  A formula the TeX checker does not
answer stops the export (the portal is not reachable); one the checker fails on passes
as not verified (see [Formula check](validation.md#formula-check)).

The preview offered the export only when it found nothing, so whatever the export
finds now changed in between, in the documentation or on the MaRDI Portal: the error
page says "Something changed since the preview", lists it, and nothing is exported.

### 6. Payload Construction

`PrepareX().export()` translates the answers dict into a Wikibase-ready payload
(`MaRDMO.export.payload.GeneratePayload`) and a dependency graph.

**Items.**  `unique_items()` deduplicates all entities referenced across the
questionnaire, and `process_items()` assigns each one to one of two tracks:

- items already on the MaRDI Portal (`mardi:` prefix) are registered with their QID;
- all others (from Wikidata, or newly defined) are registered as new, with an empty
  QID and their identifier statements (Wikidata QID, ORCID iD, zbMATH author ID, or
  ISSN).

Before, all items are looked up on the MaRDI Portal at once
(`MaRDMO.sources.portal.find_portal_items`; results are reused for 15 minutes).  The
state of known items comes from the portal's API, which is always current: the twins
by its search (`haswbstatement`), their statements and markers by `wbgetentities`.
Only the label and description search, which the API cannot do, uses the SPARQL
endpoint:

| Rule | Items | Stops the export | If the lookup fails |
|---|---|---|---|
| exactly the same English label and description (the portal's own rule: no case variants, no aliases) | new and Wikidata items with a description | yes | continue: the portal rejects exact duplicates itself |
| the same Wikidata QID (P12): the portal item is that Wikidata item, whatever its label | Wikidata items | yes | stop (`PortalUnavailable`): the portal would accept a second item with the same Wikidata QID |
| the same DOI, arXiv ID, zbMATH number or Zenodo ID | publications | yes | stop (`PortalUnavailable`) |

The same label and description as a Wikidata item of the same documentation stops the
export too (the portal takes only one).  All duplicates are listed at once.

Authors, journals and languages of publications never stop the export
(`MaRDMO.export.duplicates._resolve_parts`, in this order):

1. a portal item with their Wikidata QID is theirs;
2. so is one with their label and MaRDMO's description with their own identifier
   ("scientist (ORCID iD …)", "scientific journal (ISSN …)");
3. a portal item with only the same label and description does not say who it is:
   the export creates the author or journal with its first identifier in the
   description ("researcher (Wikidata QID Q1)"), or uses exactly that item if it
   exists;
4. a journal without any identifier uses the portal item with its title and
   description, unless that is another kind of item: then the publication is exported
   without it.

A language is simpler: the portal item with its Wikidata QID, or with its label and
description, is that language.

A portal item used for them gets the identifiers and markers it lacks.

**Markers** (`MaRDMO.core.markers`).  Every section sets its items' class (`instance
of`), and some their `community` and `MaRDI profile type`, as the table
`SECTION_MARKERS` says per catalog and section; the workers read them from there, and
the preview decides with the same table whether a portal item may be used instead.  An
item that exists on the portal gets only the markers it lacks and that do not
contradict its own: never a second MaRDMO class of another family, community or
profile type.  Classes MaRDMO does not use (e.g. *open source software*) do not count.
If the markers could not be looked up, an existing item gets none.

**Statements.**  `add_answer()` collects them: for a new item, in its payload, created
with the item in one request; for an existing item, as a `RELATION<n>` entry, posted
on its own.  Values are normalised on the way (see
[Validation](validation.md#normalisation-on-export)), and every DOI goes to the portal
in uppercase (`_portal_form`), while the answers in the project keep their text.  A
new publication gets every identifier it has: its DOI, its arXiv ID (bare: no
version, no prefix), its zbMATH numbers, and for a Zenodo DOI the record ID as "Zenodo
ID" (see [Publications](publication.md#identifiers)).  One whose citation has no title
gets no label, only its description with its identifier.

**Each statement once.**  The same statement can come from several places: a relation
entered on both pages ("A specialized by B" on A, "B specializes A" on B), the same
relation twice on a page, a new item reached from two places, the same value from two
rows.  `payload.claims.merge_identical()` (called by `add_item_payload()`) keeps one
statement of an item per property, value and meaning qualifiers (see [Qualifier
Merge](#qualifier-merge)), for new items and `RELATION` entries alike; the first one
keeps its place and gets the additive qualifiers of the others, each once.

**Checks against the portal.**  `final_checks()` reports the problems of all of them
at once, before anything is posted:

- `check_existing_relations()` fetches the statements of the existing items the
  `RELATION` entries belong to (`wbgetentities`, 50 items per request) and marks every
  entry whose statement, with the same value and all its qualifiers, is there already
  (`payload.claims.exists_in_claims()`).  Values are compared by datatype: items by
  QID, text and formulas as stored, monolingual text with its language, quantities by
  amount and unit, dates by time and precision, DOIs without regard to case.  If the
  statements cannot be fetched, the export stops: posting without the check could
  duplicate statements.
- `merge_qualifiers()` and `check_symbols()` then decide what happens with each
  `RELATION` entry ([below](#qualifier-merge)).
- `check_existing_aliases()` marks the aliases the existing items have already.
- `validate_identifiers()` checks every URL, DOI, swMATH ID, date and quantity amount
  that is written; a value the portal would reject stops the export.

All requests of these checks are retried twice on a timeout, a connection error, or
the answers 429, 502, 503 and 504, after 2 and 5 seconds or the portal's `Retry-After`
(at most 10 seconds); other answers, such as 400, are not retried.  Each check gives
up after 2 minutes in total (`sources.http.request_with_retry()`, see
[Handlers](handlers.md#database-writes-and-network-requests)).

#### Qualifier Merge

Qualifiers are of two kinds:

- **Meaning qualifiers** make a statement what it is: *object has role* (e.g. a
  formula contained as initial condition), *symbol represents* (the quantity of a
  symbol in a defining formula) and *platform* (the software and hardware of a
  workflow usage).  The same subject, property and object with another value of
  these, or without any, is a statement of its own.
- **Additive qualifiers** add information to a statement: assumptions (*assumes*,
  e.g. of an approximation), comments, documentation, parameters, years, numbers, and
  all others.

A `RELATION` entry is the same as a statement on the MaRDI Portal if subject,
property, object and meaning agree.  Then:

| Portal statement | Result |
|---|---|
| has all qualifiers of the entry | skipped (`exists`) |
| lacks some additive qualifiers | only these qualifiers are added to it (`partial`) |
| has another meaning, or none exists | a new statement is written |

Meaning is compared as follows:

- No role matches no role only: a plain *contains F* is written next to *contains F
  as initial condition*.
- A role of the entry that is among the roles of a portal statement matches it: a
  statement *as initial value and parameter* is also the one *as parameter*.  MaRDMO
  writes one role per statement and imports such a statement as one relation for each
  role the questionnaire offers.
- *Platform* and *symbol represents* must be the same: software and hardware together
  describe one usage, and its parameters belong to that usage.

Symbols of formulas (*in defining formula*) are compared with the statements of the
same formula or quantity on the MaRDI Portal (`check_symbols()`), since a symbol
stands for exactly one quantity:

| Same symbol on the portal | Result |
|---|---|
| with the same quantity | skipped (`exists`) |
| with another quantity | the export stops: MaRDMO cannot change what the symbol stands for |
| without a quantity (no *symbol represents*) | the quantity is added to it (`partial`) |
| none | a new statement is written |

Several entries adding to the same statement share it; each qualifier is added once.

### 7. Order of Creation

New items are created with their statements, so each one after the items its
statements refer to, in the value or in a qualifier (the formula an assumption names,
the quantity a symbol stands for, the software of an algorithm in a process step).
`GeneratePayload.order_items()` (called by `add_item_payload()`, before the final
checks) builds these dependencies from the statements of the new items.

New items that refer to each other in a cycle cannot be ordered, and such cycles are
common: relations are stored on the other item ("approximates" is "approximated by"
there, "contained in" is "contains").  The cycles are the strongly connected groups of
the graph (`ordering.cycle_groups`).  Of each group, the item with the fewest
statements to the other items of the group (ties: the lower key) gets these
statements afterwards, as `RELATION` entries on the item key, qualifiers included,
posted after all items.  What is left of the group is searched for cycles again, until
none is left.  A statement of an item about itself (a quantity whose defining formula
has a symbol for it) is added afterwards too.

A documentation without cycles keeps all its statements in its items.  The choice is
deterministic, so the payload of a documentation is always the same.  Should a cycle
remain (a bug), `pipeline.run()` stops with an internal error that names its items.

### 8. OAuth2 Authentication

The export stores the payload, the item order and the project in its part of the
session (`rdmo.core.plugins.PluginSession`) and answers with the MaRDI Portal's OAuth2
authorisation page, where RDMO's page sends the browser.  The login runs with RDMO's
`rdmo.services.client.OauthClient` (`MaRDMO.export.oauth2.PortalClient`, which sends
what the portal's consumer expects: no `redirect_uri`, the consumer has its callback
registered).  After the user approves the access, the portal calls RDMO's callback
(`/services/oauth/wikibase/callback/`): the client checks the state, exchanges the
code for an access token and calls the export's `start_upload()`.  That checks that
the user may still export the project, starts the background upload (`upload.Upload`)
and leads to the progress page.  The token is used for this upload only and leaves the
session: every export asks the portal again (the portal answers at once when the
access was granted before).

### 9. Background Upload

The upload (`upload.Upload.run()`) runs in a **daemon thread**, so the browser shows a
progress page at once.  Progress and results are kept in Django's cache, so the
progress page works whichever server process answers it; a job the cache no longer
has (expired, or the server restarted) is reported as *Upload status unknown*.

**Phase 1 — New items** (in dependency order): each new item is posted to the
Wikibase REST API in one request with its label, description, aliases, and **all** its
statements.  Once the portal assigns its QID, every `Item<n>` placeholder of it in the
payload is replaced, so the items that depend on it refer to the QID.

**Phase 2 — Relations**: `RELATION<n>` and `ALIAS<n>` entries are posted one per
request.  Those found existing in step 6 are skipped; for those that only lack
qualifiers, the missing qualifiers are added to the existing statement (a `PATCH` of
its qualifiers).

#### Error Handling

The messages are in `export.portal_errors`:

| Condition | Behaviour |
|---|---|
| Timeout / connection error | Retry with exponential back-off (5 attempts in total) |
| HTTP 429 (rate limit) | Wait for the `Retry-After` duration (seconds or HTTP date, at most 60 seconds), then retry |
| HTTP 403 / 5xx | Retry with exponential back-off (5 attempts in total); the portal sometimes answers 403 when it is merely unstable |
| HTTP 422 `item-label-description-duplicate` | Stop the upload (`DuplicateOnPortal`): the item was probably created on the portal after the check.  The message names it and the portal item and says what to do; the item is never linked silently |
| Any other HTTP 422 | Stop the upload with a plain-language reason (e.g. label and description are identical) |
| Any other HTTP error | Stop the upload with the item or relation concerned and the portal's message |

If the upload stops after something has been created, everything created so far is
still written back to the RDMO project (step 10), and the result page shows an
**Upload incomplete** banner.  Exporting again continues from there instead of
creating the same items twice.

### 10. Success Page and Catalog Update

After the upload, `compare_items()` compares the payload before and after the upload
to find every created item, and `replace_ids()` updates the matching values of the
project:

- **Wikidata items**: `wikidata:<QID>` becomes `mardi:<QID>`, and the text the
  exported item's "Label (Description) [mardi]".
- **User-defined items** (`user:<uuid>`, see [Item IDs](ids.md)), including new
  publications: every value holding one of the item's `user:` IDs (pages, relations,
  inline items) gets `mardi:<QID>` and the text "Label (Description) [mardi]".  The
  payload entry of the item carries these IDs (`user_ids`); only its `payload` is
  sent.
- **Authors and journals of publications**: their ID in the publication's citation
  data (`publication/author/id`, `publication/journal/id`) becomes `mardi:<QID>`
  too, so exporting the documentation again does not create them again.

The result page then shows the exported data in two views.

#### List View

The new MaRDI Portal items, grouped by class (Mathematical Model, Research Problem,
Formula, …, Publication, Author, Journal) in a fixed order, each with every statement
written to the portal as `property → value` lines:

- **Portal items** are links to their portal page.
- **External identifiers and URLs** (Wikidata QID, DOI, ORCID, swMATH work ID, MORwiki
  ID, zbMATH author ID, ISSN, QUDT quantity kind / constant, plain URLs) are links to
  their canonical address.  A URL the user entered only becomes a link with `http` or
  `https`; other schemes (e.g. `git://`) are shown as text.
- **Quantity values** are shown as the amount followed by the unit, a link if the unit
  is a portal item; the dimensionless unit `1` is left out.
- **Formulas** are typeset with [MathJax](https://www.mathjax.org/) (Apache 2.0).
- **Qualifiers** are indented below their statement.
- **Statements on existing items** follow in a section of their own.  A statement that
  was on the portal already and only got qualifiers is marked *(existing statement,
  qualifiers added:)* with only the added qualifiers.

#### Graph View

An interactive network diagram built with [Cytoscape.js](https://js.cytoscape.org/)
(MIT):

| Shape | Colour | Meaning |
|---|---|---|
| Circle | one colour per class | new MaRDI Portal item |
| Circle | grey | existing MaRDI Portal item (referenced, not created) |
| Rectangle | light grey | literal value (text, number, URL, …); a formula as its rendered image |

Clicking a node with a portal page or URL opens it in a new tab.  Edges are directed
and labelled with the property; a quantity is connected to its unit by a `unit` edge.
Clicking an edge shows its qualifiers.  Buttons zoom, fit all nodes, and show the
graph in fullscreen.

The legend lists the classes and node types: clicking an entry hides or shows its
nodes.  The collapsible **Filters** panel has checkboxes for the node types *Literal
values* and *Existing items* and for each property.  The filters combine; a literal
that has no visible edge left is hidden too.
