# Validation

Everything MaRDMO exports must be accepted by the MaRDI Portal; a value the
portal rejects would otherwise stop the upload halfway.  MaRDMO therefore checks
entered values in three places, which all use the same rules:

| Place | When | What happens on a problem |
|---|---|---|
| **Pre-save validation** | While the user types in the interview | The answer is not saved; the message appears below the question |
| **Documentation checks** | Preview and export, before anything is posted | The preview lists the problems and marks them in red on their pages; the export stops with a list of errors.  On pages of MaRDI Portal items, what is missing and invalid values the portal item has already are blue hints that do not stop the export; what the user added is checked like a new item (see below) |
| **Final export check** | Preview and export, after the payload is built | The same, listed under *Export*; only for the values the export writes |

The rules live in one place — `components/validators.py`, with the regular expressions in
`patterns.py` — so that pre-save validation and the checks always agree.  The
preview's red marks are the problems of the checks themselves
(`MaRDMO.export.problems.attach` and the template tags `marks` and `remaining_marks`
in `templatetags/mardmo_tags.py`): a template shows a problem where it shows
the field it belongs to, and the end of each page the rest, so the preview
marks exactly what the checks report.

---

## Pages of MaRDI Portal items

MaRDMO does not create items of the MaRDI Portal, so what such an item lacks
does not stop the export: it is a hint, blue in the preview.  On the tabs of items the
user does not curate, the preview only counts the items with hints (#442, see
[Export](export.md#portal-items-you-could-complete)).  What the user adds to it is
written to the portal, though, and must be complete and valid like a new
item.  The checks therefore tell the rows of a relation block that
MaRDMO filled in from the portal from those the user added: when MaRDMO
fills a page, it records the page's item and answers
(`project.baseline`); `loaded_rows()` compares the rows of a block with the
recorded ones, row by row within the block's own questions (the blocks of a
page share their set numbers).  A row holding anything that no recorded row
of its block holds (another relation type, another or a further item) is
the user's: what it lacks is a problem.  A row MaRDMO filled in keeps its
hint, also after it was moved or after something was removed from it.
Which questions form a row is listed in `ROW_BLOCKS` (`export/checks.py`).

An option chosen without its value is always a problem, also on portal
pages, as MaRDMO never fills one in like that: a reference type without the
reference, a QUDT ID option without the ID, a data size or archival year
without its value, a documentation entry of a process step without its
text.  A page without recorded answers (filled before MaRDMO 0.8.0, or
without MaRDMO's fill-in) keeps the hints.

### QUDT IDs

A quantity kind is asked for its QUDT quantity kind ID
(`quantity/reference-quantity-kind`), a quantity for its QUDT constant ID
(`quantity/reference-quantity`); RDMO shows the question of the kind chosen
in "Quantity or quantity kind?" (#440).

- Choosing the other kind removes the ID of the one before
  (`model/handlers.py`, `quantity_kind`): its question is hidden, so the user
  could not remove it.
- An ID filled in goes to its own question, also if it does not fit: the
  portal has quantities with a quantity kind ID.  Such an ID is not shown,
  checked or exported, and the portal keeps it (`PrepareModel.preview`).  The
  same holds for an item without kind (often from Wikidata) until its kind is
  chosen, but for the preview, which shows it.
- A document of the [exchange format](exchange-format.md) with an ID that
  does not fit the `kind` of its item cannot be imported; the message names
  the item and the ID.

### An item related to itself

No item can be related to itself, whatever the relation: the checks report
"An item cannot be related to itself" on its page, in every catalog
(`ChecksBase._check_self`).  They compare the items' IDs, so two tabs of one
item are the same item.  A relation the portal item has already is a hint,
as an invalid value of the portal item is.  The symbol table is no relation:
a quantity can be a symbol of its own definition.

### Assumptions

An approximation (*approximated by*, *approximates*) holds under
assumptions; the questionnaire asks for at least one, a formula, and the
checks report one without as "Missing Assumption (… Approximation)".  This
holds for mathematical models, computational tasks and formulas (in both
model catalogs) and for quantities related to quantities.  A specialization
may have assumptions, but does not need any.  Every assumption needs a page
of its formula ("Selected Formula not found in Section"); MaRDMO adds it
when the formula is selected.  The export writes the assumptions as
*assumes* qualifiers of the relation's statement.

---

## Typing rules and complete rules

RDMO saves an answer while the user is still typing.  Pre-save validation can
therefore only reject what can **never** become valid by typing on: `1`, `10.`
and `10.1000/` are all accepted for a DOI, because each can still become a
complete DOI.  These *typing rules* are kept separately from the *complete
rules* that the preview, the checks and the export apply, e.g. `DOI_RE`
(typing) and `DOI_STRICT_RE` (complete) in `patterns.py`.  Where every prefix
of a valid value is itself valid (a swMATH ID consists of digits only), one
rule serves all three places.

---

## Rules by field

| Field | While typing | Before the export |
|---|---|---|
| Short descriptions | At most 2000 characters | Additionally: present, and not identical to the name |
| Long descriptions and other answers exported as text | No line breaks | No line breaks |
| Data properties | No mutually exclusive pair (e.g. *linear* and *nonlinear*) | Same |
| QUDT IDs | Starts with an uppercase letter, then letters, `_` or `-` | At least two characters |
| DOIs (references, documentation, data set publication) | A beginning of `10.NNNN/suffix`; links (`https://doi.org/…`) are rejected | Complete `10.NNNN/suffix` (sub-prefixes such as `10.1000.10/` allowed) |
| Publications (selected by their identifier, `doi:10.…`, `arxiv:…`, `zbmath:…`, `zenodo:…`) | A complete `10.NNNN/suffix` after `doi:`, an arXiv ID (`YYMM.NNNNN`, `archive/YYMMNNN`) after `arxiv:`, a Zbl, JFM or DE number after `zbmath:`, a record number after `zenodo:` (a pasted link is reduced to the identifier); portal and Wikidata publications are not checked | Every identifier complete and valid (also those the sources added) |
| URLs (references, documentation) | No spaces or forbidden characters, a beginning of an allowed scheme, at most 500 characters | Additionally: an allowed scheme and a domain such as `example.org` |
| swMATH IDs | Digits only; links are rejected | Same |
| Archival year | Up to four digits | Exactly four digits |
| Counts (compute nodes, CPU occurrence, processor cores, data size in items) | Digits without a leading zero | Whole number of at least 1 |
| Data size (kilobyte to terabyte) | Digits with at most one dot; a decimal comma is rejected with a hint | Positive decimal with a dot (`12`, `1.5`) |
| Formulas and formula symbols | — | Accepted by the MaRDI Portal's TeX checker (see below); no `%` comment in multi-line formulas |
| Symbol table of a formula or quantity definition | — | Every symbol has a quantity; a symbol stands for exactly one quantity, and no symbol appears twice with the same quantity; a symbol the formula uses that stands for several quantities in the documentation has a row of its own (see below) |

The symbol table belongs to the formula or quantity: whether its one defining
formula is a single equation or a system (e.g. in an `align` environment), a
symbol stands for the same quantity in all of it.  Several symbols may stand for one quantity (`k_1`,
`k_2` for a reaction rate constant); different formulas may use the same
symbol for different quantities.  Symbols are compared as they are exported
(line breaks and outer whitespace removed).  A symbol fetched from the MaRDI
Portal without *symbol represents* comes into the questionnaire without a
quantity, so the checks and the preview ask for it.

**Symbols entered once.**  The rows of all symbol tables define the
symbols of a documentation.  A formula of the user's own items that uses a
symbol defined with exactly one quantity, without a row of its own, gets the
row derived (a MaRDI Portal item keeps its table as the portal has it)
(`MaRDMO.model.symbols`): each time the answers are read, so the checks, the
preview (*cf. page …*) and the payload see the same tables; nothing is written
to the project, and an own row always wins.  A symbol defined with several
quantities needs a row in every formula that uses it, otherwise the export is
blocked ("stands for different quantities in this documentation").  Letters of
a formula that no table defines may be quantities: the preview asks the user to confirm
them or to add them to a table ([Export](export.md#symbols-without-a-quantity)).

"Uses" means: the symbol occurs in the TeX as a whole symbol.  Every letter of
a formula is a symbol of its own (`bx` is *b* times *x*); an index, a label or
a star belongs to its symbol (`C_P`, `C^\text{f}_\text{m}`, `x^*`), a power does
not (`x^2`); `A_m`, `A_\text{m}` and `A_{\mathrm{m}}` are the same symbol, as
the MaRDI Portal and the formulas write them differently; the longest symbol
wins (`\Delta t` before `t`); the differential (`\frac{dT}{dt}`, `\, dx`) is not
the symbol `d`.  A symbol inside a longer one is used as well (the `t` of a row
`s(t)` or `\frac{dc}{dt}`, the `D` of `\frac{D}{h^2}`, and of `\partial_t`), but not
at its start, under an accent or an operator, or in a name written in letters
(`D_1` of `D_1(0)`, `\Delta t`, `\tilde{A}`, the `o` of `score_{max}`).  So `C` is never found in `C_P`, and
`t_1` is not `t`.  Upright is another symbol than italic (`\mathrm{i}`, the
imaginary unit, and the index `i`); a row that does not start with a symbol
(`^2` for "square" on the portal) defines nothing for other formulas.

Allowed URL schemes are `http` and `https`; the *source code repository URL*
additionally accepts `git`, `ssh`, `svn`, `cvs`, `bzr` and `ftp`.  Only `http`
and `https` URLs are turned into links on the export result page.

---

## Final export check

`GeneratePayload.validate_identifiers()` runs on the finished payload, with
the relation existence check (`final_checks()`, which reports the problems of
both at once) and before anything is posted; the preview runs it too.  It checks every
statement and qualifier of the following kinds and lists all problems at once:

- URL values (`url` datatype)
- DOI and swMATH work ID values
- time values (`+YYYY-MM-DDThh:mm:ssZ`)
- quantity amounts (`+8`, `+1.5`)

It also checks that every `Item<n>` placeholder in the payload belongs to an
item of the export: a placeholder is replaced by the item's QID while posting,
so one without an item would be rejected by the MaRDI Portal after other items
were created already.

This catches values that reached the payload without passing the other checks,
for example data written before a rule existed.

---

## Normalisation on export

Some differences are fixed on export instead of being reported, because they
never change the meaning of a value but would make the portal reject it:

| Values | Normalisation |
|---|---|
| Text, external IDs, URLs | Tabs become spaces; leading and trailing whitespace is removed |
| Formulas and formula symbols | Line breaks and tabs become spaces; leading and trailing whitespace is removed |
| Quantity amounts | Whitespace and leading zeros are removed (`08` → `+8`) |
| Archival year, reference and documentation texts | Leading and trailing whitespace is removed |

TeX reads a line break as a space, so a formula written over several lines keeps
its meaning; `\\` line breaks inside environments such as `cases` are
unchanged.  The one exception is a `%` comment, which runs to the end of its
line: joining the lines would hide the rest of the formula.  Multi-line formulas
containing a `%` comment are therefore reported (`\%`, a percent sign, is fine).

---

## Formula check

The portal validates formulas with its own TeX checker (texvc), which accepts
less than LaTeX, KaTeX or MathJax.  MaRDMO sends every formula and formula
symbol to that checker (`tex_check.py`) when the preview is rendered and when
the documentation checks run.  It is the production MaRDI Portal's unless
another is configured (`tex_check` in `MARDMO_PROVIDER['mardi']`, see the
installation; `core.config.get_url`), e.g. that of a local Wikibase for tests:

- Formulas are checked in parallel, with a timeout of 5 seconds, in the form in
  which they are exported (on one line).
- Verdicts are cached for a week, so unchanged formulas are not sent again;
  a verdict belongs to the checker that gave it.
- The checker answers *valid* (HTTP 200) or *invalid* with its message (HTTP 400).
  Any other answer is no verdict, and the preview notes it at the formula:
    - **The portal is not reachable** (no connection, timeout, HTTP 429, 502,
      503, 504, after one retry): the preview says so, and the export waits
      until the checker answers; nothing is cached.
    - **The checker fails on the formula** (any other answer, e.g. HTTP 500 for
      the valid `b_{\mathrm{B}}`, which the portal saves and renders):
      asking again does not help, so the formula passes unverified and does not
      block the export.  This is kept for a day.  Should the portal reject the
      formula when it is saved, the upload reports it.  The preview notes
      *the MaRDI Portal's TeX check failed on this formula; it is exported
      unchecked* instead of *not verified*, and names the known causes
      (`tex_check.failure_hint`): a font command or `\bar` with braces in a
      subscript (`T_\mathrm{init}`, `x_{\mathbb{R}}`; for upright text,
      `\text` does not fail), and the lower limit of an integral in braces
      without an upper limit (`\int_{\Omega}`; `\int_\Omega` does not fail).

**In the preview**, a rejected formula is not handed to MathJax (an unbalanced
brace would otherwise swallow the rest of the line).  It is shown as raw TeX,
the check's problem below the formulas; the browser adds MathJax's
explanation as a note, e.g. *Missing close brace*
(`partials/_mathjax_errors.html`).  Formulas that MathJax itself cannot
render are shown the same way instead of MathJax's error box.

**In the questionnaire**, the TeX of the formula and symbol questions is rendered
below their fields while it is typed (`MaRDMO/js/math-preview.js`, with
MaRDMO's MathJax).  The questionnaire marks these questions by an
empty `<span class="mardmo-math">` in their help.  MaRDMO's middleware
(`MaRDMO.middleware.MaRDMOInterview`, named in the settings), or the tag
`mardmo_interview_scripts` in the project page template of an operator's theme
(see the installation in the README), adds the
script, with the layout of filled dropdowns (`MaRDMO/js/selected-layout.js`; see [Providers](providers.md)) and a spinner while MaRDMO fills the
documentation from the MaRDI Portal or Wikidata (`MaRDMO/js/fill-indicator.js`:
a save of a `mardi:` or `wikidata:` item that takes longer than 400 ms covers the
questionnaire until the save and RDMO's reload of the page are answered) and the
tabs made at once (`MaRDMO/js/tabs.js`, see [Item IDs](ids.md)) and the review of imported answers
(`MaRDMO/js/review.js`, see [Exchange Format](exchange-format.md#provenance)), to RDMO's project page before its `</body>`,
only for a project of a MaRDMO catalog, as the Django Debug
Toolbar adds its own, and leaves every other response as it is.  In RDMO 3
the project page is one React app: every address below `/projects/<id>/`
(the overview, the questionnaire, "Export / Import") is that page, and the
app changes between them without loading the page.  So the scripts come
with each of them, whichever the user opens first, and watch the page for
the questionnaire's fields.  MaRDMO
replaces no template of RDMO: it does not depend on the order of
`INSTALLED_APPS`, and another plugin may replace the project page's template.
The tag adds the same scripts in RDMO's block `js` of
`projects/project_detail.html` without changing a response; the middleware leaves a page that has them as it is.
With neither, `manage.py check` warns (MaRDMO.W001).  The script loads MathJax only on a page with a marked
question; the field is only read.

After a pause in typing (a second), the script asks MaRDMO's view
`tex_check` (`services/tex-check/`, POST, for logged-in users with the CSRF
token of the page) for the portal's verdict.  It comes from the same check
and cache as above (`tex_check.check_formula`): a formula checked while it
is typed is not sent again by the checks, the preview or the export.

- **The portal does not accept it:** its message below the rendering, with
  the explanation of an unsupported environment.
- **It accepts it, but MathJax cannot render it as typed** (a shorthand of
  the checker such as `\R`): the checker's form of the formula is rendered
  instead (its `checked`, kept with the verdict); the field keeps what was
  typed.  Unknown commands are errors in the interview, not red text as in
  the preview, so that a typo such as `\fracc` gets a message.
- **No verdict** (the portal is not reachable, or its checker failed):
  nothing for the user; the rendering only notes it (`data-check="unverified"`),
  the server logs it.  Without a verdict, MathJax's message is shown for
  TeX it cannot render.

Errors appear only when the user stops typing (after almost two seconds)
or leaves the field; while typing, the last formula that could be rendered
stays, dimmed, so that a half-typed `\begin{align}` does not show an
error.  The script depends on how RDMO draws its fields
(`.interview-question`, `.interview-input`); a change in RDMO can make it
render nothing, but it cannot break the interview.

**Environments.**  The checker only answers *syntax error*, also for
environments it does not support, although KaTeX and MathJax render them.  When
a rejected formula contains such an environment, MaRDMO names it and lists the
supported ones.  Accepted by the MaRDI Portal (tested October 2026):

`aligned`, `alignedat`, `align`, `cases`, `array`, `matrix`, `pmatrix`,
`bmatrix`, `Bmatrix`, `vmatrix`, `Vmatrix`, `smallmatrix`

Starred variants (`align*`, `cases*`, …) are never accepted, nor are, for
example, `equation`, `gather`, `gathered`, `split`, `multline` and `eqnarray`.
The list is kept in `tex_check.SUPPORTED_ENVIRONMENTS`.

---

## Which writes are checked

Pre-save validation guards **what the user types in the interview**: it only
runs for answers saved through RDMO's project value API, which the interview
uses (the router remembers the path of the current request and checks it).
Everything else saves values without pre-save validation and is checked by the
preview, the checks and the export like all other data:

- **Project imports** — an RDMO project file may contain values written before a
  rule existed; rejecting them would make the import fail halfway.
- **MaRDMO's own writes** — values written by the handlers when an item is
  imported from the MaRDI Portal or Wikidata, and the IDs written back after an
  export.  These run inside `writes.internal_write()`, which also covers
  handler writes during an interview request.
- **Snapshots** — creating a snapshot copies values, rolling back restores them;
  both were valid when they were saved.
- **Management commands, scripts and fixture loads**, which run outside a
  request.

In addition, `adders.py` drops imported values that cannot be stored
consistently: of a mutually exclusive pair of data properties, both are dropped
(neither side can be judged correct), and QUDT IDs that do not match the
complete format are skipped.  The documentation checks report what is missing,
so the user can complete it.

To add a rule for a new field, see
[How to Validate a New Field](../how-to/mardmo/validate-field.md).
