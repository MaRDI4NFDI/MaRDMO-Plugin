# Exchange Format

A MaRDMO documentation can be written to and read from a JSON document,
`mardmo-documentation/1`. It holds what MaRDMO reads of the RDMO project,
but in terms of the catalog (items, answers, blocks), not of RDMO values
(attributes, set prefixes, indices). Programs that write or read
documentations use it, for example an import from papers (#319). Its
layout is derived from the catalog, so a new question needs no code.

The code is in `MaRDMO/exchange/`:

| Function | Does |
|---|---|
| `document.read_document(project)` | The project as a document. |
| `document.check_document(document, catalog)` | What keeps the document from being written, as a list of sentences. |
| `document.provenance_hints(document, catalog)` | Claims of the provenance that name no item or answer of the document. |
| `document.write_document(project, document)` | Writes the document into an empty project of its catalog. |
| `schema.json_schema(catalog)` | The JSON Schema of the documents of a catalog. |

## Document

```json
{
  "format": "mardmo-documentation/1",
  "catalog": "mardmo-model-catalog",
  "questionnaire": "2.5",
  "items": [ ... ]
}
```

`catalog` is the name of the RDMO catalog. `questionnaire` is the release
series of the MaRDMO-Questionnaire the document was written for; it is
optional. A document holds the items of every section, publications
included. It may say where its answers come from (`provenance`, optional,
see [Provenance](#provenance)).

## Items

An item is a page of a section, a tab in the interview.

```json
{
  "id": "user:05752fd0-e021-5707-b679-b60a1726ed32",
  "section": "formula",
  "answers": {
    "name": "opiate-using career ODE system",
    "description": "system of ordinary differential equations describing the opiate-using career",
    "properties": ["is-deterministic", "is-dynamic", "is-ordinary-differential-equation"],
    "defining-formulas": ["\\frac{dS}{dt} = \\Lambda - \\frac{\\beta_1 U_1 S}{N} - \\mu S"]
  },
  "blocks": {
    "symbols": [
      {"symbol": "S", "quantity": {"id": "mardi:Q6673882", "text": "number of susceptible individuals (number)"}}
    ],
    "formula-to-formula": [
      {"relation": "contains", "items": [{"id": "user:9161c805-…", "text": "susceptibles in …"}]}
    ]
  }
}
```

| Key | Meaning |
|---|---|
| `id` | `mardi:Q…`, `wikidata:Q…` or `user:<uuid>` (see [Item IDs](ids.md)). Any other string is a name of the item within the document; it gets a new `user:` ID when the document is written. |
| `section` | The section's name (`research-problem` in the model catalogs, `algorithmic-task` in the algorithm catalog). |
| `answers` | The answers of the page, by the question's name. |
| `blocks` | The answers of the questionsets that are repeated on a page, by the block's name: the relations, the symbols of a formula. |

An answer is:

| Question | Answer |
|---|---|
| text | `"…"` |
| options | the option's name, the last part of its URI: `"is-deterministic"` |
| options with text | `{"option": "doi", "text": "10.1016/J.MBS.2006.10.008"}` |
| an item | `{"id": "mardi:Q…", "text": "Label (Description)"}`, or only the ID |
| several answers | a list of these |
| the authors, journal, language of a publication | a list of objects (`id`, `name`, `description`, an author's `orcid`, `zbmath` and `wikidata`, a journal's `issn`) |

The publication's questions are shared by all catalogs, but each catalog
has only the relations of its own items: the model catalogs
`publication-to-item`; the algorithm catalog `publication-to-algorithm` and
`publication-to-benchmark-or-software`; the workflow catalog
`publication-to-algorithm`, `publication-to-hardware-or-software` and
`publication-to-other-item`.

### Names

Every section, question, block and group of answers has a name in
`questions.json`, which the documents and the schemas use (`"name"`, and for
blocks and groups `"block"` and `"group"`). MaRDMO's code keeps its own
titles. The names follow these rules:

- Lower case, words joined by hyphens: `detailed-descriptions`.
- Sections are named as in the interview: `formula`, `computational-task`.
- A list has a plural (`aliases`), a single answer a singular (`description`).
- A relation has the same columns in every block: `relation`, `items` and, where
  it can have them, `assumptions`. The block says what it relates:
  `model-to-formula`.
- An answer that links items without a kind of relation is named after the
  items: `research-problems`, `process-steps`.
- Questions of which RDMO asks only one, depending on another answer, can
  share a name: the document has one list, and the option of an entry says
  which question it belongs to (`layout.joined`). So `references` of a
  quantity holds `qudt-constant-id` for a `quantity` and
  `qudt-quantitykind-id` for a `quantity-kind`; an entry whose question is not
  asked with the item's `kind` is a problem of `check_document`.

The schemas list all names of a catalog. `tests/static/test_exchange_names.py`
holds the questions to these rules. A module of one's own may leave the names
out: its titles are then used, in lower case and with hyphens.

### References

The text of a reference to an item of the document may be left out. It
is then taken from the item's name and description. A reference to an
item that is not in the document needs its text.

The tab names are not in the document. The pages are numbered when the
document is written and get their names then (`F1`, `QQK12`).

## Provenance

A document may say who made it and, per answer, on what the answer rests
(#359). The key `provenance` stands beside `items` and leaves the items as
they are; a document without it is the same document without the claims.

```json
"provenance": {
  "producer": {"name": "mardmo-llm", "version": "0.3.0", "model": "zib/konrad-1x", "guide": "0.5.0"},
  "date": "2026-12-23T18:30:00Z",
  "claims": [
    {"item": "m1", "key": "name", "basis": "stated",
     "evidence": {"page": 1, "locator": "Abstract", "quote": "…"}, "verified": true},
    {"item": "m1", "key": "model-to-formula", "row": 2, "basis": "inferred", "reason": "…"},
    {"item": "q4", "key": "id", "basis": "external"}
  ]
}
```

| Key | Meaning |
|---|---|
| `producer` | The program or person that made the document: `name` and `version` are needed, any other key is a text of the producer's choice (the model, the guide). |
| `date` | When the document was made, ISO 8601 with time; optional. |
| `claims` | What the answers rest on; optional. |

A claim:

| Key | Meaning |
|---|---|
| `item` | The ID of the item in the document. |
| `key` | The name of an answer (`name`, `defining-formulas`); the name of a block or of a group of answers (`model-to-formula`, `authors`) with `row`; or `id` for the ID chosen for the item ("this quantity is mardi:Q…" is the producer's decision). |
| `row` | The row of the block or group, counted from 1. The whole row is one claim. |
| `basis` | `stated` in the source, with `evidence`; `inferred` from it, with a `reason`; `external`, taken from the MaRDI Portal or Wikidata. |
| `evidence` | `page` (a number from 1), `locator` (where on the page, as the source names it: "Eq. (2)", "Table 1"), `quote` (at most 300 characters). |
| `reason` | Why an inferred claim follows from the source. |
| `verified` | The producer's own check that the quote is in the source. It is no review by a person. |

There is no numeric confidence. A provenance of the wrong form (a
`basis` of its own, a stated claim without evidence, an unknown key) is a
problem of `check_document`, as for the rest of the document. A claim that
names no item or answer of the document (an item it does not have, a row
beyond the last one) is a hint of `MaRDMO.services.check` and of the import's
summary, never a reason to refuse the document: the answers are written
without it.

**In the project.** Writing a document keeps its claims per page of the
project, each with the value of its answer at the import: one answer per page
for the questionnaire's attribute `mardmo-provenance`, which no question asks
(MaRDMO-Questionnaire 2.6.0; without it nothing is kept and
`python manage.py check` warns, `MaRDMO.W005`). Reading the project
(`MaRDMO.services.read`, the download) gives the block back, with the
project's IDs, and only with the claims whose answers still have that value:
an answer the user changed is the user's own. A claim on a row follows its
row when rows before it are deleted. A page that is deleted or now holds
another item loses its claims; snapshots, copies and RDMO's export and import
of the project carry them (`MaRDMO.project.provenance`).

**The review (#361).** Before imported answers reach the MaRDI Portal, the
user checks them page by page (a page is an item, what the portal receives)
and confirms each page. A page needs this while it has `stated` or
`inferred` claims whose answers still have their value at the import
(`MaRDMO.exchange.review`). These pages need none:

- pages whose claims are all `external`, taken from the portal or Wikidata;
- pages whose claimed answers the user has all changed;
- every page of a project imported without a `provenance` block.

A copied tab gets the claims of its original, with its own item and
without the confirmation, so it is reviewed on its own. This covers "Copy
tab", a new tab from another project, and taking a tab over into an
existing one that has no item. A tab taken over into one with another item
gets no claims, because RDMO keeps that tab's item. MaRDMO reads the
original from RDMO's copy request. Under ASGI it cannot read the request at
that point, and on a site without MaRDMO no MaRDMO code runs, so in both
cases the copy gets no claims.

The review reads the answers each time instead of relying on events, so it
also holds for a project edited where MaRDMO does not run (another site of a
multisite RDMO).

The confirmation is part of the page's record: it says who confirmed and
when, and it can be taken back. A new import of the page writes a new record
without it. The download never carries it. Two views serve the
questionnaire and the export:

| View | Method, URL | What it does |
|---|---|---|
| `show_review` | GET `services/review/<project>/` | `{"pages": [...], "pending": n}`: the pages to review with their claims, the tab's name, the producer and the confirmation. For those who may see the project's answers. |
| `confirm_page` | POST `services/review/<project>/<section>/<page>/confirm/` and `…/undo/` | Confirms the page or takes the confirmation back, and returns the page. For those who may change the answers, with the CSRF token. A page that needs no review gives 404. |

Each claim of the review also names where RDMO's questionnaire shows its
answer (`places`: the question and its set). RDMO 3 gives each question an
element `question-help-<set>-[<questionset>-]<question>`, and a block's row
lies in the row's set. Each page also names the RDMO page of its section
(`rdmo_page`).

**In the questionnaire** (`MaRDMO/js/review.js`, added by MaRDMO's middleware or
template tag with the other scripts, RDMO 3 only):

- A question with an imported answer gets a **badge** beside RDMO's
  **Help**, in the style of MaRDMO's badges in the dropdowns. The badge shows
  a notebook and the basis: "stated" in MaRDI blue or "inferred" in yellow,
  and grey once the tab is confirmed. In a question narrower than the page
  it shows only the icon. A claim on several questions, such as a relation of
  a block row and its item, gets one badge, on its first question. The badge
  opens a box below the question, as RDMO's help does. The box shows the
  basis ("Stated in the source" with page, place and quote, or "Inferred
  from the source" with the reason) and the producer with its date.
- An inferred answer of a tab not yet confirmed has a yellow line at its
  side, visible without a click. For a claim on several questions of a block
  row, the line runs along the whole row.
- Below the tab bar, a bar counts the tab's stated and inferred answers, with
  **I checked this tab**. Once the tab is confirmed, the bar says who
  checked it and when, with **Undo**. The confirmed tab keeps its badges, in
  grey, but loses the yellow lines.
- In RDMO's tab bar, the tabs of the page that still need checking get a
  yellow dot.
- After the questionnaire saves an answer, the script asks for the review
  again: a changed answer is the user's own and drops out.

**At the export** (#361): the export to the MaRDI Portal waits until every tab
of the review is confirmed. The preview lists the unconfirmed tabs under
"Before you export", with links into the questionnaire, and greys out the
export button. The export button checks again (see [Export](export.md)). The
file export (the MaRDMO document) does not wait, because it sends nothing to
the portal.

The script uses RDMO's Bootstrap classes and colours (alert, link button,
help text) and gets its texts, in the request's language, from MaRDMO's
catalog. A documentation without imported answers shows nothing. The script
depends on the HTML of RDMO 3's questionnaire (the help elements, the tab bar
and the question header), so `tests/browser/test_review.py` must be run with
every RDMO update.

## Writing

- The project must be empty and of the document's catalog.
- The answers are saved as they are, without RDMO's signals. MaRDMO's
  handlers, which fill in items from the portal, do not run.
- A document that `check_document` objects to is not written.
- `MaRDMO.services.write` writes a document and then fills in every item
  of the MaRDI Portal or Wikidata that has no answers in it, as the
  interview does when the item is selected. A document read from a
  project has the answers of its portal items, so writing it back asks
  the portal nothing. With `compare=True`, as the import writes, the items of
  the MaRDI Portal with answers are loaded too, and what the document says
  beyond the portal is kept as an addition (see
  [Curation](curation.md#protection)).
- The ID question of an item's page holds what the interview stores
  there: the item's text for an item of the MaRDI Portal or Wikidata,
  "new item" for an item of the project's own, and for a publication of
  the project's own the identifier it is selected by (`doi:… [project]`,
  taken from its references). Answers that refer to an item of the
  project's own have its text, `Label (Description) [project]`.
- A new publication, with the ID `new:doi:…`, `new:arxiv:…` or `new:zbmath:…`
  as `search` offers it (a Zenodo record by its DOI), gets a `user:` ID. It is named by
  its identifier (`doi:…`) unless it has a name, and the identifier becomes
  its reference unless it has references. With the fill-in, one without
  answers gets the citation of the most trusted source that knows it, looked
  up while `write` runs (the interview looks it up in the background). Its
  relations stay as they are.
- `write(..., progress=…, failed=[])` reports the fill-in item by item and
  goes on when an item cannot be filled in: a request to the portal or
  Wikidata that fails is tried three times, then the item is added to
  `failed` (ID, section, text) and keeps only its ID. Without `failed`, the
  error stops `write`.

## Download

A project of a documentation catalog (model, model basics, algorithm,
workflow) can be downloaded as a document: **MaRDMO document (JSON)** under
**Export / Import** of the project page (RDMO 3: the export's `download()`).
It is what `services.read` returns, named after the project. The instance
enables it with the entry `'mardmo-document': 'MaRDMO.documents.DocumentExport'`
in `PROJECT_EXPORTS` (README). Projects of other catalogs get an error page.

## Import

A document is imported into a project whose questionnaire is still empty,
because the catalog decides what is documented:

1. Create a project of the document's catalog and open it.
2. Under **Export / Import** (owners and managers of the project), drop the
   file on **Upload**: RDMO 3 has one upload for the files of all imports, and
   MaRDMO recognises its document. MaRDMO's steps are shown in RDMO's import step
   (`DocumentImport`: `check()` and `upload()` for RDMO's upload, `render()`
   and `submit()` answering with the HTML of a `PluginResponse`).
3. The file is checked: at most 5 MB, JSON, a MaRDMO document whose format
   version this MaRDMO reads, of the project's catalog (`check_document`).
   A summary shows how many items of each section are new, from the MaRDI
   Portal or from Wikidata, with their total, and the new publications. It
   says when the document was written with another questionnaire version.
   Below it, "What the document holds" shows the items as the preview of
   the export does (`exchange/preview.py`): one folded section per class
   with its count; unfolded, each item with its source, label and short
   description (a link to the portal or Wikidata right after the label),
   its texts, its defining formula with the symbols and their quantities
   below it, its relations with their assumptions, and its properties last.
   Answers carry short names ("Alias", not "Alias of the research
   problem"); a link to an item of a folded section unfolds it. Items of
   the portal and Wikidata
   without a name get their labels and descriptions looked up (kept for a
   day). The tab **Graph** draws the statements the export would write
   (portal properties with the qualifiers "object has role", "assumes"
   and "symbol represents"), as the graph of the export's result page.
   The summary stays the import's step until "Import" or "Cancel", also
   after a change of the page's language.
4. **Import** writes the document with `services.write` in the background;
   the progress page is the one of the export. Items of the portal and
   Wikidata are filled in as the questionnaire fills them in, also the portal's
   items the document describes: their pages are locked, and what the document
   says beyond the portal is an addition the user decides about. An item that
   cannot be filled in (the portal does not answer three times) keeps its ID
   and the document's answers, and a page after the import names it: selecting it again in the
   questionnaire fills it in.
   A publication may have relations, but no answers: it is filled in too,
   and its relations stay the user's.

A project with answers is refused (a value without text, option or file, as
RDMO makes when a page is opened, does not count, and is removed); RDMO's
upload names why, as its error. Creating a project from a document (the
import of the project list) says how to import it instead. The instance enables the import with
its entry in `PROJECT_IMPORTS` of the README
([Configuration](../configuration.md#import-of-mardmo-documents)).

A tool that makes documents inside RDMO (MaRDMO-LLM's import of a paper)
hands its document to the same summary instead of an upload: its view
returns `MaRDMO.documents.offer(request, project, document, name, hints, source=source)`.
The document is checked as an uploaded one (permission, empty questionnaire,
catalog, `check_document`); the summary names it *name* and shows the
tool's *hints*, and "Import" goes on as above. The answer of `offer` is a
redirect to the import's step of the project
(`/projects/<id>/transfer/imports/mardmo-document/`), which shows the summary.

The summary shows the claims of the document's [provenance](#provenance) at
their items, an uploaded document's as a tool's: it marks statements not
found in the source's text and inferred ones; claims of basis `external`
are not shown. A tool's *notes* (the argument `notes` of `offer`, dicts with
`item`, `field`, `basis`, `page`, `locator`, `quote`, `reason`, `verified`)
are deprecated and work only in MaRDMO 0.9.0, for a document without
provenance.

Once a document is written into its project, MaRDMO sends the signal
`MaRDMO.signals.document_imported` with the `project` and the `source`
given to `offer` (`None` for an uploaded document), also when some items
could not be filled in; not when nothing was imported. A tool connects to
it to delete what it kept for the document (MaRDMO-LLM deletes the run of
the paper). The signal comes from the import's background thread and is
sent robustly: a receiver that fails is logged and does not stop the
import.

## Services

`MaRDMO.services` is the API for tools that write documentations
(#319). It takes and returns plain data, and documentations are
documents of this format:

| Service | Returns |
|---|---|
| `search(catalog, section, text)` | The options of the section's dropdown: ID, label, description, source |
| `item(catalog, section, id)` | A document of what the interview fills in for a portal or Wikidata item, with its related items |
| `publication(identifier)` | A document of the publication `doi:…`, `arxiv:…`, `zbmath:…` or `zenodo:…`: the portal item, or a new publication with its citation |
| `check(document)` | What the preview finds: problems, hints (with the symbols no symbol table defines) and duplicates, each with the item's ID and number in the document |
| `check_tex(latex)` | The TeX check of a formula |
| `read`, `write`, `schema` | A project as a document, a document into a project (with the fill-in), the JSON Schema |
| `score(extraction, truth)` | How well a document matches a ground truth: items, facts, symbols, texts and reuse of portal items |

`item`, `publication` and `check` run what the interview and the
preview run on a temporary project of the catalog. The project is
deleted when they return.

## Benchmark

`score` compares an extraction with a ground truth of the same catalog,
for example a documentation of `tests/data/projects`. Items are matched
per section: the same portal item, the same identifier, the same formula
or a similar name. A similar formula goes before a similar name, because
an equation and its solution may have the same name. Their facts (options, references, relation rows with
type and assumptions) and their symbols are counted with precision,
recall and F1; texts are compared by similarity. The symbols are
compared after the rule "a symbol is entered once" on both sides, so an
extraction that enters a symbol once loses nothing.

## Round Trip

Every documentation of `tests/data/projects` is read, written into an
empty project and read again; both documents are the same, and they
match the JSON Schema. The copy exports exactly as the documentation
(`tests/db/test_exchange.py`).

The same goes through RDMO's menus: every documentation is downloaded,
imported into an empty project (the MaRDI Portal not answering) and
downloaded again, unchanged (`tests/db/test_documents.py`). The end-to-end
round trip does this with a project filled in from a local Wikibase, and
exporting the copy creates nothing (`tests/e2e/test_round_trip.py`).

## Versions

The format has a major version, the number in `format`
(`mardmo-documentation/1`). Its keys are the names in `questions.json`
([Names](#names)). They stay when a question's text or its title in the
code changes, so only these changes concern the format:

- A new optional answer, block or section, or a new option, keeps the major
  version: a document that was valid stays valid.
- A key, section or option that is renamed or removed, or an answer whose
  meaning or shape changes (one answer or a list, text or item), needs a new
  major version, `mardmo-documentation/2`.
- Such changes come only with a new series of the questionnaire, and with
  it of MaRDMO ([Release](../how-to/mardmo/release.md)): a patch release of
  the questionnaire changes no key. A document says the series it was
  written for (`questionnaire`).
- MaRDMO writes documents of the current major version. When there is a
  second one, MaRDMO also reads the previous one, by an upgrade step that
  comes with the new major version.

A document of another questionnaire series is written and checked as any
other; `MaRDMO.services.check` says so in its first hint. A key that the
catalog no longer has is a problem of the check, as any unknown key.

## Changelog

| Version | MaRDMO | Change |
|---|---|---|
| `mardmo-documentation/1` | 0.9.0 | The format, its JSON Schemas per catalog and the contract (#319, #358). A catalog has only the publication relations of its own items. Documents say their questionnaire series (`questionnaire`, optional) and where their answers come from (`provenance`, optional, #359). Sections, answers and blocks have names of their own, not the titles of MaRDMO's code. |

## Contract

Other programs write documents of this format, so a change of the catalog
that changes it must be a decision (#358). `tests/db/test_contract.py`
holds it to fixed files:

- `tests/data/exchange/<name>.json`: every documentation of
  `tests/data/projects` reads as exactly this document, and the document is
  written into an empty project and comes back unchanged. The documents
  `coverage_<catalog>.json`, written by hand, add the answers that no
  documentation has; together the documents use every answer and block of
  every section.
- `docs/schemas/mardmo-documentation-1/<catalog>.json`: the JSON Schema of
  each catalog, published with this documentation at
  `https://mardi4nfdi.github.io/MaRDMO-Plugin/schemas/mardmo-documentation-1/<catalog>.json`
  (its `$id`), so that a program can check its documents without a MaRDMO
  server.

When a test fails after a change of the catalog, it says which keys were
removed and which were added (`tests/support/contract.py`, also
`python -m tests.support.contract OLD.json NEW.json`). Removing or
renaming a key, a section or an option breaks the documents of other
programs; adding one does not. After the decision,
`GOLDEN=1 pytest tests/db/test_contract.py` writes the files anew.

The published schemas are:

| Catalog | Schema |
|---|---|
| Mathematical models | [mardmo-model-catalog.json](../schemas/mardmo-documentation-1/mardmo-model-catalog.json) |
| Mathematical models, basics | [mardmo-model-basics-catalog.json](../schemas/mardmo-documentation-1/mardmo-model-basics-catalog.json) |
| Algorithms | [mardmo-algorithm-catalog.json](../schemas/mardmo-documentation-1/mardmo-algorithm-catalog.json) |
| Interdisciplinary workflows | [mardmo-interdisciplinary-workflow-catalog.json](../schemas/mardmo-documentation-1/mardmo-interdisciplinary-workflow-catalog.json) |
