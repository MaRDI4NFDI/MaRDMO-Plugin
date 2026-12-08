# Export Pipeline

Clicking "Export to MaRDI Portal" on an RDMO project page triggers a two-phase
pipeline.  The **first click** renders a documentation preview; the **second click**
(on the button at the bottom of the preview) performs the authenticated upload.
This page walks through every step in order.

---

## Phase 1 — Preview (first click)

### 1. Catalog Check

`render()` looks up the active project catalog in the template map.  If the catalog
is not one of the supported MaRDMO catalogs, an error page is returned immediately.

### 2. Collecting Answers

`get_post_data('preview')` reads all RDMO project values and assembles them into a
nested answers dict via `project.answers.process_question_dict()`, organised by entity type (e.g.
`{"model": {...}, "formulation": {...}, "publication": {...}}`).

In preview mode, publication metadata is additionally fetched and merged into the
answers dict, and `prepare.preview()` pre-processes the data into display-ready
structures for the template (e.g. paired algorithm–software entries, model–task
pairs).

Publications taken from Wikidata or new ones (selected by their identifier) that
have no citation yet (no title) are looked up by their DOI, else their arXiv ID or
zbMATH number (MaRDI Portal, Wikidata, Crossref, DataCite, zbMATH, doi.org, ORCID);
a new publication usually has its citation already, from the lookup in the
background when it was selected (#158, #219), and gets the identifiers the sources
know with it.  The preview changes no ID: a publication on the portal is offered in
the box "Items already on the MaRDI Portal" (by its DOI, arXiv ID or zbMATH number)
instead.  Up to three
publications are looked up at the same time, and the result for a DOI is kept in
Django's cache for an hour, so clicking the preview again does not repeat the
lookups.  A result is only kept if the MaRDI Portal and Wikidata answered and some
source knows the publication; otherwise the next preview looks it up again.

### 3. Preview

The answers dict is passed to the catalog-appropriate Django template, which renders
an **HTML documentation preview** — a human-readable rendering of everything the
user has entered in the questionnaire.  What the checks find (missing fields,
invalid URLs, DOIs, swMATH IDs, numbers, …) is shown in red on its page, next to
the field it belongs to (see [Validation](validation.md)), giving the user a
chance to review and correct the documentation before committing to the export.
For model catalogs, every formula is checked with the MaRDI Portal's TeX
checker; rejected formulas are shown as raw TeX with the check's explanation.  A second "Export to MaRDI Portal" button at the bottom
of the preview page triggers the actual export.

#### Before you export

The preview runs everything the export checks (`MaRDMO.export.pipeline.run`): the
[validation checks](#5-validation-checks) and, when they find nothing, the
export itself on a copy of the answers, without posting
([payload construction](#6-payload-construction) with its checks against the
MaRDI Portal, and the [order of creation](#7-order-of-creation)).
What prevents the export is shown at the top, in the box **Before you export**
(`partials/_before_export.html`), with a summary line and its parts: the
items already on the MaRDI Portal (below), **Errors, inconsistencies and
incomplete documentation**, and the optional **Portal items you could
complete** (see below).  The first two prevent the export.  The latter lists what the
checks find (`MaRDMO.export.problems.Problem`) by section and page; each page is
linked to its place in the preview and to its page in the interview
(`MaRDMO.project.pages.interview_urls`; RDMO opens a page, not a tab, so the tab is
named).  The export's own problems have no page and are listed under
*Export*.  On the pages of the preview a problem is a red mark at its field
(template tag `marks`); an empty relation block says *NOT DOCUMENTED* only if
it has no mark (filter `has_marks`).

#### Portal items you could complete

The export creates own items and Wikidata items, so what their pages lack,
or an invalid value on them, prevents it.  A MaRDI Portal item is not
created (#167).  What it lacks (a reference, a short description, the size
of a data set, the research objective of a workflow, …) is a **hint**
(`Problem.hint`, `ChecksBase._missing`): listed in the blue part *Portal
items you could complete (optional)* and marked in blue at its field.  An
invalid value is a hint only if the portal item has it already
(`ChecksBase._invalid` looks up the item's statements, only for such a
value): MaRDMO does not write it.  One the user added is written, so it is a
problem, red.  A broken structure (a relation without type or target, an item
without page, the same item twice) is a problem everywhere.  The export
itself checks the values only of the statements it writes (the existence
check runs first) and needs name and description only of the items it
creates.

Hints never disable the export: with hints only, the box is neutral (blue
instead of red), its summary says *Nothing prevents the export*, and the
error page of the export does not list them.  What the user completes in the
interview is added to the portal item.

The export button stays on the page, but is disabled until nothing is left;
its hover text says why (on a wrapper: a disabled button gets no mouse events
in some browsers), and **To the top** next to Cancel leads back to the box:

| Case | The preview says |
|---|---|
| problems | fix the points under *Before you export*, then open the preview again |
| items on the MaRDI Portal already (see below) | decide on them first |
| the MaRDI Portal did not answer (duplicate lookup, TeX check, statements of existing items) | the portal is not reachable at the moment, please try again shortly; **Check again** opens the preview again |

The portal requests of the preview give up sooner than those of the export:
one retry after 2 seconds, 30 seconds per check
(`MaRDMO.sources.http.check_limits`).  A clean preview takes about 1.5 to 2.5
seconds for the largest documentations of the portal.

#### Items already on the MaRDI Portal

Before the template, `MaRDMO.export.duplicates.preview_duplicates` looks up the items
the export would create, with the same rules as the export (see
[Payload Construction](#6-payload-construction); the results are cached, so the
export reuses them).  If any exist on the portal, the part **Items already on
the MaRDI Portal** lists them.  Each item has two lines: the item as the
dropdowns will show it (source badge, label, description;
`partials/_item_card.html`), then where it is entered (page and tab, linked to
the interview), the portal item to check (its QID, linked; no label or
statements), and the decision.  The decision is a switch of two radio buttons,
**Use this item** and **Redefine**, with nothing chosen and what they do as
hover texts; a choice shows its one button next to the switch (CSS only),
**Apply** or **To interview** (the item's page, in a new window), so no click
on the switch changes answers.  When "Use this item" is not possible it is
greyed out, and a small **i** (a `<details>`, so it opens on tap too) shows
the reasons and what to do:

| Case (`row.action`) | Use this item | Redefine (and the **i**) |
|---|---|---|
| `reuse`: none of the markers the export would give the item (`SECTION_MARKERS`, see below) contradicts the portal item's | **Apply** | rename it on its page |
| `rename`: an own item, the portal item is another kind of item | greyed out, the reasons on hover | rename it on its page (with the reasons) |
| `replace`: a Wikidata item, its portal twin is another kind of item | greyed out | choose another item or make it a new item (a new name would not change its Wikidata QID) |
| `rename`, rule `documentation`: an own item with the label and description of a Wikidata item of the same documentation (the portal takes only one) | greyed out | rename it, or select the Wikidata item |
| `unknown`: the portal item's markers could not be looked up | greyed out | rename it, or open the preview again later |

Authors and journals of publications are not listed: MaRDMO takes them from
the citation, the user cannot change them, and the export decides for them
(see [Payload Construction](#6-payload-construction)).

While the part has items, the export button is disabled.  If the lookup
failed, the section says so, and the export waits until the portal answers.

**Apply** posts to `services/reuse/<project>/`
(`MaRDMO.views.reuse_portal_item`, POST with Django's CSRF token, RDMO's
permission `projects.change_value_object`).  The view trusts nothing of the
request: it looks the duplicate up again and refuses unless the preview would
offer this action for exactly this item and portal item.  Then
`MaRDMO.export.duplicates.reuse` gives every answer with the item's ID(s) the portal
item's `mardi:` ID and text, and its page the portal item's label and
description (see [Item IDs](ids.md#using-a-portal-item-instead)), and the
preview opens again at the box (`#before-export`), with its checks run again
on the changed answers (the item is no longer listed).  "Apply" shows "…"
while it waits, so it is not sent twice.  The export then adds what the documentation says to
the portal item, with the markers it lacks.

Publications are shown as the export writes them: a citation line built from the
parts that are known (authors, year, title, journal, volume, issue, pages), what
the export creates on the MaRDI Portal (the publication, its journal, new
authors), and, in a collapsible *Authors and journal* section, every author and
the journal with its status (on the MaRDI Portal, new, or name only) and its
identifiers (ORCiD, zbMath, Wikidata, ISSN).

---

## Phase 2 — Export (second click)

### 4. Credential Check

`submit()` checks that `oauth2_client_id` and `oauth2_client_secret` are present in
the Django settings.  If either is missing, an error page is returned before any
data processing happens.

### 5. Validation Checks

`get_post_data()` re-collects the answers dict (submit mode — without publication
retrieval), and `MaRDMO.export.pipeline.run` runs what the preview ran.
The catalog's checks (`ModelChecks.run()` …) validate the collected answers for completeness and
consistency, including the value formats described in
[Validation](validation.md) and, for the detailed model catalog, the formula
check against the MaRDI Portal's TeX checker.  A formula the TeX checker does
not answer stops the export too: the portal is not reachable, and the user
tries again shortly.  A formula the checker fails on passes as not verified
(see [Formula check](validation.md#formula-check)).

The preview offered the export only when it found nothing, so whatever the
export finds now changed in between, in the documentation or on the MaRDI
Portal: the error page says "Something changed since the preview" and lists
it, and nothing is exported.

### 6. Payload Construction

`PrepareX().export()` translates the answers dict into a Wikibase-ready payload dict
and a dependency graph.  Every DOI goes to the portal in uppercase, as a statement
or a qualifier (`GeneratePayload._portal_form`), whatever the user typed or a source
returned; the answers in the project keep their text, and a DOI the portal has in
lowercase is left as it is.  A new publication gets every identifier it has (#219):
its DOI, its arXiv ID (an arXiv paper always, bare: no version, no prefix) and its
zbMATH numbers (DE number P1451, Zbl number P225); a Zenodo DOI also its record ID as
"Zenodo ID" (P227, #225), as MaRDI's Zenodo importer gives it, and the duplicate check
finds the importer's item by it (see [Publications](publication.md#identifiers)).  One whose citation has no title
gets no label, only its description with its identifier.

- **`unique_items()`** deduplicates all entities referenced across the questionnaire.
- **`process_items()`** assigns each unique item to one of two tracks:
    - Items already on the MaRDI Portal (`mardi:` prefix) are registered with their
      real QID.
    - All other items (from Wikidata, or newly defined) are registered as new
      with an empty QID and a seed list of statements (Wikidata QID, ORCiD, zbMath
      code, or ISSN as appropriate).

    Before, all items are looked up on the MaRDI Portal at once
    (`MaRDMO.sources.portal.find_portal_items`; results are reused for 15 minutes).  The
    state of known items comes from the portal's API, which is always current (#278): the
    twins by its search (`haswbstatement`) and their statements, the markers from the items
    (`wbgetentities`).  The SPARQL endpoint may lag behind the items; only the label and
    description search, which the API cannot do, uses it:

    | Rule | Items | Stops the export | If the lookup fails |
    |---|---|---|---|
    | exactly the same English label and description (the portal's own rule: no case variants, no aliases) | new and Wikidata items with a description | yes | continue: the portal rejects exact duplicates itself, and the export links those (see below) |
    | the same Wikidata QID (P12): the portal item is that Wikidata item, whatever its label | Wikidata items | yes | stop (`PortalUnavailable`): the portal would accept a second item with the same Wikidata QID |

    The same label and description as a Wikidata item of the same documentation
    stops the export too (the portal takes only one).  All of them are listed at once.

    Authors and journals of publications never stop the export; the user
    cannot change them (`MaRDMO.export.duplicates._resolve_parts`, in this order):

    1. a portal item with their Wikidata QID is theirs;
    2. so is one with their label and MaRDMO's description with their own
       identifier ("scientist (ORCID iD …)", "scientific journal (ISSN …)");
    3. a portal item with only the same label and description does not say
       who it is ("Max Müller (researcher)"): the export creates the author or
       journal with its first identifier in the description ("researcher
       (Wikidata QID Q1)"; ORCID iD, zbMATH author ID or ISSN first), or uses
       exactly that item if it exists;
    4. a journal without any identifier uses the portal item with its title
       and description, unless that is another kind of item (another MaRDMO
       class, community or profile type): then the publication is exported
       without it.

    A portal item used for them gets the identifiers and markers it lacks.  The preview runs the
    same lookup (`MaRDMO.export.duplicates.look_up`) and lists them before the export
    (see [Items already on the MaRDI Portal](#items-already-on-the-mardi-portal)).

- **Markers of existing items** (`MaRDMO.core.markers`): every section sets its
  items' class (`instance of`), and some their `community` and `MaRDI profile
  type`, as the table `SECTION_MARKERS` says per catalog and section; the
  workers read them from there (`_add_common_metadata(payload, section)`), and
  the preview decides with the same table whether a portal item may be used
  instead (each worker's `marker_sections`; the golden tests check that it
  names the sections the export uses).  Research fields and academic
  disciplines get the same markers in every catalog.  An item that exists on the portal gets only the markers it lacks and
  that do not contradict its own: never a second MaRDMO class (of another
  family: a section's main class with its data-property classes, e.g. *linear
  model* for *mathematical model*), community or profile type.  Classes MaRDMO
  does not use (e.g. *open source software*) do not count.  If the markers
  could not be looked up, an existing item gets none.
- **`add_answer()` calls** accumulate statements:
    - For **new items**: statements are appended to the item's payload and will be
      created together with the item in a single API call.
    - For **existing items**: each statement becomes a separate `RELATION<n>` entry
      that will be posted individually.

    Values are normalised on the way: tabs and outer whitespace are removed from
    text, formulas are put on one line, and quantity amounts lose leading zeros
    (see [Validation](validation.md#normalisation-on-export)).
- **Each statement once**: the same statement can come from several places: a
  relation entered on both pages ("A specialized by B" on A, "B specializes A"
  on B are both a statement on A), the same relation twice on a page, a new
  item reached from two places (a journal of two publications), the same value
  from two rows.  Before the order of creation, `payload.claims.merge_identical()`
  (called by `add_item_payload()`) keeps one statement of an item per property,
  value and meaning qualifiers (role, *symbol represents*, *platform*), for new
  items and `RELATION` entries alike; the first one keeps its place and gets the
  additive qualifiers of the others, each once (e.g. the assumptions of an
  approximation entered with another one on each page, #284).  Statements with
  another meaning stay apart, as in the [qualifier merge](#qualifier-merge).
- **Final check**: `final_checks()` runs `validate_identifiers()`, which checks
  every URL, DOI, swMATH ID, date and quantity amount in the payload, and the
  checks against the portal below, and reports the problems of all of them at
  once.  If any value would be rejected by the MaRDI Portal, the export is
  aborted with a list of the affected values before anything is posted (the
  preview lists them too).
- **Relation existence check**: `check_existing_relations()` fetches the
  statements of the existing items the `RELATION` entries belong to
  (`wbgetentities`, 50 items per request) and marks every entry whose
  statement, with the same value and all its qualifiers, is there already
  (`payload.claims.exists_in_claims()`).  Values are compared by datatype: items by QID,
  text and formulas (LaTeX) as stored, monolingual text with its language,
  quantities by amount and unit, dates by time and precision, DOIs without
  regard to case.  If the
  statements cannot be fetched, the export is aborted, since posting without
  the check could create duplicate statements.
- **Qualifier merge**: `merge_qualifiers()` then decides, with the same
  statements, what happens with each `RELATION` entry (see
  [below](#qualifier-merge)): it exists already and is skipped, it is a new
  statement, or it exists and only gets the qualifiers it lacks.

All requests of these checks (duplicate search, statements of the existing
items) are
retried twice on a timeout, a connection error, or the answers 429, 502, 503 and
504, after 2 and 5 seconds or the portal's `Retry-After` (at most 10 seconds);
other answers, such as 400, are not retried.  Each check gives up after
2 minutes in total.  The rule is the one of `sources.http.request_with_retry()`,
which also retries SPARQL queries and the TeX check once (see
[Handlers](handlers.md#database-writes-and-network-requests)).
- **Dependency graph**: whenever a new item's statement references another new item
  (identified by an `Item<n>` placeholder), that dependency is recorded so that items
  can be created in the correct order.

#### Qualifier Merge

Qualifiers are of two kinds:

- **Meaning qualifiers** make a statement what it is: *object has role* (e.g. a
  formula contained as initial condition), *symbol represents* (the quantity of a
  symbol in a defining formula) and *platform* (the software and hardware of a
  workflow usage).  The same subject, property and object with another value of
  these, or without any, is a statement of its own.
- **Additive qualifiers** add information to a statement: assumptions (*assumes*,
  e.g. of an approximation, which needs one, #283), comments, documentation,
  parameters, years, numbers, and all others.  An assumption added to an
  approximation the MaRDI Portal has already is added to its statement.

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
  statement *as initial value and parameter* is also the one *as parameter*.
  MaRDMO writes one role per statement and imports such a statement as one
  relation for each role the questionnaire offers.
- *Platform* and *symbol represents* must be the same: software and hardware
  together describe one usage, and its parameters belong to that usage.

Symbols of formulas (*in defining formula*) are compared with the statements of
the same formula or quantity on the MaRDI Portal (`check_symbols()`), since a
symbol stands for exactly one quantity:

| Same symbol on the portal | Result |
|---|---|
| with the same quantity | skipped (`exists`) |
| with another quantity | the export stops: MaRDMO cannot change what the symbol stands for (e.g. a symbol block of a fetched formula deleted and added again with another quantity) |
| without a quantity (no *symbol represents*) | the quantity is added to it (`partial`) |
| none | a new statement is written |

The existence check also finds a portal statement with a role for an entry without
one, so entries of the properties MaRDMO writes with meaning qualifiers
(*contains*, *described by source*, *uses*) are always compared with the portal
statements again.  Several entries adding to the same statement share it; each
qualifier is added once.

### 7. Order of Creation

New items are created with their statements, so each one after the items its
statements refer to: in the value or in a qualifier (the formula an assumption names,
the quantity a symbol stands for, the software of an algorithm in a process step).
`GeneratePayload.order_items()` (called by `add_item_payload()`, before the final
checks) builds these dependencies from the statements of the new items (#164).

New items that refer to each other in a cycle cannot be ordered, and such cycles are
common: relations are stored on the other item ("approximates" is "approximated by"
there, "component of" is "has component", "contained in" is "contains").  The cycles
are the strongly connected groups of the graph (`ordering.cycle_groups`).  Of each
group, the item with the fewest statements to the other items of the group (ties: the
lower key) gets these statements afterwards: as `RELATION` entries on the item key,
qualifiers included, posted after all items like the statements on portal items.  What
is left of the group is searched for cycles again, until none is left.  A statement of
an item about itself (a quantity whose defining formula has a symbol for it) is added
afterwards too.

A documentation without cycles keeps all its statements in its items; a cycle costs
one request per statement added afterwards.  The choice is deterministic, so the
payload of a documentation is always the same.  Should a cycle remain (a bug),
`pipeline.run()` stops with an internal error that names its items.

### 8. OAuth2 Authentication

`post()` serialises the payload and the topological item order into the Django
session and redirects the user to the MaRDI Portal OAuth2 authorisation endpoint.
After the user approves the access, the portal redirects back to the MaRDMO callback
URL.  `callback()` validates the CSRF state token, exchanges the authorisation code
for an access token, and launches the background upload (`upload.Upload`).

### 9. Background Upload

The upload (`upload.Upload.run()`) runs in a **daemon thread** so the browser can display a live progress
page immediately.  Progress and results are kept in Django's cache, so the progress
page works regardless of which server process handles the request.  The upload proceeds in two phases:

**Phase 1 — New items** (in topological dependency order):
Each new item is posted to the Wikibase REST API as a single request containing its
label, description, aliases, and **all** its statements at once.  Once the MaRDI
Portal assigns a real QID, every remaining `Item<n>` placeholder in the payload is
replaced with that QID, so subsequent items that depend on it reference the correct
identifier.

**Phase 2 — Relations**:
`RELATION<n>` entries (statements targeting existing items) and `ALIAS<n>` entries
are posted **individually**, one statement per request.  Relations found existing
in step 6 are skipped; for those that only lack qualifiers, the missing
qualifiers are added to the existing statement (a `PATCH` of its qualifiers)
instead of writing it again.  Aliases the existing item has already are
skipped too: the check before the export reads the English aliases of these
items (`check_existing_aliases`, one request per 50 items, only when there
are aliases to add).

#### Error Handling

The upload layer handles MaRDI Portal communication errors gracefully (the messages: `export.portal_errors`):

| Condition | Behaviour |
|---|---|
| Timeout / connection error | Retry with exponential back-off (5 attempts in total) |
| HTTP 429 (rate limit) | Wait for the `Retry-After` duration (seconds or HTTP date, at most 60 seconds), then retry |
| HTTP 403 / 5xx | Retry with exponential back-off (5 attempts in total); the portal sometimes answers 403 when it is merely unstable |
| HTTP 422 `item-label-description-duplicate` | Stop the upload (`DuplicateOnPortal`): the item was probably created on the portal after the check.  The message names it and the portal item and says what to do: use the portal item or rename it in the preview, then export again; for an author or journal only export again (the next export decides for it).  The item is never linked silently |
| Any other HTTP 422 | Stop the upload with a plain-language reason (e.g. label and description are identical) |
| Any other HTTP error | Stop the upload with the item or relation concerned and the portal's message |

If the upload stops after something has already been created, everything created
so far is still written back to the RDMO project (step 10) and the result page is
shown with an **Upload incomplete** banner.  Exporting again continues from there
instead of creating the same items twice.

### 10. Success Page and Catalog Update

After all items and relations have been posted, `compare_items()` compares the
initial payload (before upload) with the final payload (after upload, containing real
QIDs) to identify every newly created item.  `replace_ids()` then updates all
matching RDMO project Values in place:

- **Wikidata items**: the `external_id` is updated from `wikidata:<QID>` to
  `mardi:<QID>`, and the text becomes the exported item's "Label (Description) [mardi]".
- **User-defined items** (`user:<uuid>`, see [Item IDs](ids.md)): every Value
  holding one of the item's `user:` IDs (pages, relations, inline items) gets
  `mardi:<QID>` and the text "Label (Description) [mardi]".  The payload entry
  of the item carries these IDs (`user_ids`); only its `payload` is sent.
- **New publications** (selected by their DOI): their ID question gets the new item, as
  for the other user-defined items.
- **Authors and journals of publications**: their ID is the text of the
  publication's citation data (`publication/author/id`, `publication/journal/id`);
  it becomes `mardi:<QID>` too, so exporting the documentation again does not
  create them again.

After the catalog update, a success page is rendered showing the exported data in
two switchable views.

#### List View

All newly created MaRDI Portal items are shown grouped by class (Mathematical Model,
Research Problem, Formula, …, Publication, Author, Journal) in a fixed display order.  Each item is rendered as a
collapsible section showing every statement that was written to the portal as
`property → value` lines.

- **Portal item objects** are shown as clickable blue links to the item's portal page.
- **External identifiers and URLs** (Wikidata QID, DOI, ORCID, swMath work ID,
  MORwiki ID, zbMATH author ID, ISSN, QUDT quantity kind / constant, and plain URLs)
  are resolved to their canonical base URLs and rendered as clickable links.  User-entered
  URLs only become links if they use `http` or `https`; other schemes (e.g. `git://`)
  are shown as text.
- **Quantity values** are displayed as the numeric amount followed by the unit name.
  If the unit is a named portal item it is rendered as a clickable blue link.  The
  dimensionless unit `1` is suppressed.
- **Formulas** stored with the `math` datatype are typeset inline using
  [MathJax](https://www.mathjax.org/) (Apache 2.0).
- **Qualifier statements** are shown indented below their parent statement.
- **Relations to existing items** are shown in a separate section at the bottom.
  A statement that was on the portal already and only got qualifiers is marked
  *(existing statement, qualifiers added:)* and lists only the added qualifiers.

#### Graph View

An interactive network diagram built with
[Cytoscape.js](https://js.cytoscape.org/) (MIT) provides a visual overview of the
exported data.

**Node types:**

| Shape | Colour | Meaning |
|---|---|---|
| Circle | Distinct colour per class | Newly created MaRDI Portal item |
| Circle | Grey | Existing MaRDI Portal item (referenced but not created) |
| Rectangle | Light yellow | Literal value (text, number, URL, …) |

Formulas replace their node label with a rendered MathJax image inside the node
rectangle.

Clicking any circle node opens its MaRDI Portal page in a new tab.  Clicking any
rectangle node that has an associated URL opens the external URL.

**Edges** are directed and labelled with the property name.  Quantity nodes are
connected to their unit via an additional `unit` edge.

**Qualifier tooltip**: clicking an edge opens a floating tooltip listing all qualifier
statements for that edge.

**Zoom and pan**: standard Cytoscape scroll-to-zoom and drag-to-pan apply.  The fit
button resets the viewport to show all nodes.

#### Filter Panel

A collapsible *Filter* panel on the graph view lets users reduce visual noise:

- **Legend (class toggles)**: clicking a class label dims it and hides all nodes of
  that class together with their edges.
- **Node-type toggles**: separate *Hide literal nodes* and *Hide existing items*
  checkboxes toggle those entire node layers.
- **Property checklist**: each distinct edge-label has a checkbox; unchecking a
  property hides all edges with that label.  Literal nodes that become fully
  disconnected are automatically hidden.

All filter dimensions compose: the effective visibility of any node or edge is the
intersection of all active filters.
