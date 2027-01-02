# Curating portal items

MaRDMO is to curate the MaRDI Portal items it documents: change and delete
their statements, within its scope (#241).  It builds on the *baseline*: what
MaRDMO loaded for an item.  The baseline also *protects* the item: its tab is
locked until the user switches curating on, also for additions (#468).  A
curated item gets the user's changes ([The export](#the-export)).  The export
itself only adds to an item that is not curated
(`tests/db/test_curation_today.py` pins this down), e.g. a relation the user
gave on the tab of a new item.

## The baseline

When MaRDMO fills in the page of a MaRDI Portal item (selected in a dropdown,
or filled in as a related item), it records the answers it wrote for that page
(`MaRDMO.project.baseline`).  The baseline of a page is one answer of the
project, for the attribute `mardmo-baseline`, which no question asks
(questionnaire 2.5.1 and later):

| Field of the answer | Holds |
|---|---|
| `external_id` | the page: `baseline:<section>:<page>` |
| `text` | the baseline as JSON: the item's QID, the switch `curate` (off), and the answers, each as attribute, `set_prefix`, `set_index`, `collection_index`, text, option, external ID |
| `collection_index` | one of its own per page (RDMO's import tells answers apart by their place) |

The storage, one answer per page with the router's calls when a page is
deleted or switched and when MaRDMO writes to it, is shared with other records
of a page (`MaRDMO.project.records`, used by the provenance of imported
answers, #359).

MaRDMO 0.8.0 kept the baseline in two tables of its own (`mardmo_portal_item`,
`mardmo_baseline_answer`).  They referred to RDMO's projects, so an RDMO
without MaRDMO that shares the database (multisite) could not delete such a
project; MaRDMO 0.8.1 has no tables (#350).

- **Which pages:** the pages the fill-in *filled*: `name_pages` and the fill-in of
  portal publications report them (`filled_page`).  The router records them
  around its handler (`recording`), after the handler.  A page the handler only
  wrote to is not recorded: an answer the user adds to a portal item's page is
  not the portal's.
- **Which answers:** all answers of the page: those with the page's index as
  prefix (`0`, `0|0`, …) and the page's own answers without prefix (tab, ID,
  quantity or quantity kind; a publication's answers).
- **Only items of the MaRDI Portal.** A Wikidata item becomes a new item at the
  export; own items (`user:`) have no portal statements.
- **Selecting again** replaces a page's baseline.
- **Selecting another item** in a tab (`MaRDMO.exchange.additions.selected`,
  #468) removes what the page loaded for the item before, also if the tab was
  cleared in between, and loads the new one.  What the user gave stays, and is
  an addition on a portal item's page; for a single answer (name, description)
  the new item's counts.  Answers on other pages that refer to the item before
  follow the tab, but not those the portal has there: a paper about the SI
  model stays one when the model's tab becomes the SIR model.  The tabs of the
  related items of the item before stay.
- **MaRDMO's own later writes** to such a page (`value_editor`, e.g. the preview
  catching up on a publication's class) update its baseline, so they do not look
  like the user's changes.  A new answer MaRDMO writes joins the baseline of a
  locked page; on a curated page it stays the user's (e.g. in a row the user
  added).  Writes that change only the texts or IDs of the
  user's answers (names of related items, IDs written back after the export,
  "Use this item") need not: curating compares statements, not texts.
- **Another item, or none:** a page switched to another item (a portal item
  used as the template of a new one), or deleted, loses its baseline
  (`forget_page`); `baseline_of` checks that the page still has its item.
- **With the project:** snapshots, copies and RDMO's export and import of a
  project carry the baseline, so a portal item stays protected there; rolling
  back a snapshot brings its baseline back.  Deleting a project deletes it.
  RDMO's interview does not show it, and deleting or copying a tab does not
  touch it (RDMO's set operations take only the attributes of the catalog's
  questions): `forget_page` follows the tabs.  Older projects have no
  baseline: nothing of theirs can be curated.
- **Copied tabs** (#361): a copy of a portal item's tab gets the baseline of
  its original, on its own page, with curating off. This covers "Copy tab",
  a new tab from another project, and taking a tab over into an existing one
  that has no item or the same item. Two tabs of one item are not both
  curated unless the user switches curating on for the copy. MaRDMO reads
  the original from RDMO's copy request. Under ASGI it cannot read the
  request at that point, and on a site without MaRDMO no MaRDMO code runs, so
  in both cases the copy gets no baseline and the item is only protected.

The baseline holds copies, not links to RDMO's answers: RDMO deletes and
recreates answers.  At the export, curating turns the baseline answers and
the current answers into statements with the export's own mapping (including
its direction, e.g. a model's research problem is a statement of the problem,
*modelled by*), and compares both with the portal ([The export](#the-export)).

## Protection

A page is *locked* if it has a baseline and curating its item is switched off
(`MaRDMO.project.protection`).  **On a locked page nothing can be changed,
deleted or added**, whatever the kind of item, publications included (#468).
What counts is the page the user works on, not the item at the other end: a
research problem can be added to a new or curated model also if the problem's
own page is locked, and a new paper can be linked to a locked item on the
paper's page.  The page's own tab and ID answers stay free, so a portal item
can become the template of a new item (the page then has no baseline, and
nothing is locked).

An answer is *locked* if it is in a place the baseline of a locked page has
(attribute, `set_prefix`, `set_index`, `collection_index`).  Any other answer
of a locked page is an *addition*: brought by an import, or given in an earlier
version.  It is kept, and the user can remove it.

**An imported document may describe a portal item** with answers of its own, as
a language model does.  The import loads the item from the portal too, so its
page has a baseline and is locked as any other (`services.write(…,
compare=True)`, `MaRDMO.exchange.additions`).  Then it puts back what the
document says beyond the portal: an entry of a list or a row of a block the
portal does not have joins at the end, and another value of a single answer (a
different description) takes the place of the portal's.  Nothing of the
document is lost, and all of it is listed as additions or changes.

Not locked are the pages of portal items **without baseline**: "Use this item"
in the preview, imported items the portal did not answer for, and projects made
before the baseline.  They cannot be curated; selecting the item again gives a
baseline.

- **The look: RDMO's `disabled`.**  RDMO 3 greys out an answer whose
  `disabled` is set and hides its ✕, erase, copy and reuse buttons.  The
  baseline sets the flag on exactly the locked answers of its page whenever it
  is saved, followed or forgotten, or curating is switched (`lock`).  RDMO
  hides "Add" for a question as soon as one of its answers is disabled.  RDMO
  can disable stored answers only: what has no answer yet, MaRDMO's script
  closes (see the portal line).  RDMO copies the
  flag with the answers: a project copy, snapshot or XML import is locked as
  its baseline says.  After RDMO copied a tab or imported from the parent
  project, the router sets the flags anew (`relock`): a copy that got no
  baseline is not greyed out.  Projects of 0.8.x have baselines but no
  flags: `python manage.py mardmo_lock` sets them once after updating.  It
  also moves answers whose question was replaced, in the baselines too
  (`MaRDMO.project.moved`).
- **The safety: MaRDMO's guard.**  RDMO's value API does not enforce
  `disabled`.  Through the questionnaire's value API, the router refuses
  changing a locked answer or adding one to a locked page (pre-save),
  and deleting one (pre-delete; "Remove block" deletes a row answer by
  answer), with a message RDMO shows at the question; it keeps `disabled` as
  MaRDMO set it.  Deleting a tab, a project, imports, snapshots and MaRDMO's
  own writes pass.
- **Deleting a tab** of a portal item needs no unlocking: it removes the item
  from the documentation, nothing on the portal.  The answers that refer to it
  in the places of other pages' baselines stay (`remove_references`).
- **The switch** (`MaRDMO.views.show_curation`, `switch_curation`): the
  questionnaire's script lists the portal pages with how many answers are
  locked and how many were changed or added, and switches curating a
  page on or off (anyone who may change the project's answers).  Switching off
  after changes or additions is refused (409, with their places) unless the
  user restores the baseline (`restore`): the loaded answers get what the
  portal said again, additions are removed, and the page is locked.
- **The portal line** (`MaRDMO/js/curation.js`, `portal_pages`): a tab of a
  portal item shows a line below RDMO's tab bar, as the review of imported
  answers does (#361), and below the review's line when the tab has both.
  Grey with a lock: the item's QID (a link to the portal), that it is locked,
  and "Curate this item on the MaRDI Portal".  Orange: the locked page has
  answers MaRDMO did not load (`unloaded`: additions, or loaded answers changed
  in MaRDMO 0.8.x, which locked nothing); how many, with "Restore the portal's
  state" and "Curate …".  Blue while curating: how many answers were changed or
  added, and "Stop curating".  After changes, "Stop curating" asks: "Restore
  the portal's state" or "Keep curating".  Each switch reloads the page, which
  stays on its tab, so that RDMO shows the answers with their new `disabled`.
  On a locked page the script also hides "Add answer", "Add block", "Copy
  block" and "Remove block" of a row with locked answers, and makes questions
  without an answer `inert` and grey, except the one that selects the item.  It
  adds a notice to RDMO's "Delete tab" dialog that nothing is deleted on the
  portal.  The
  switch is a line, not a question: questions hold the content of the
  documentation, not its settings.
- **"Use this item"** in the preview gives no baseline: the page's answers are
  the user's, nothing is locked.

- **The export waits** while a locked page has answers MaRDMO did not load
  (`added_pages`, `Gate.additions`): the preview lists them per page under
  "Additions to locked portal items", and the user curates the item or restores
  the portal's state.  So nothing an import brought is lost, and nothing
  reaches a portal item the user did not unlock on its page.

## The export

A page whose curating is switched on sends the user's changes to its item
(`MaRDMO.export.curation`, #241).

- **Two exports, one difference.**  The export is built twice: from the
  answers as MaRDMO loaded them (`as_loaded`: the answers of every tab loaded
  from the portal come from its baseline; `MaRDMO.main.curated_answers`) and
  from the answers now.  Both go through the same export, so the item comes
  out in the portal's terms.  Each statement on an existing item records the
  tab and the row of its answers (its *origin*).  A statement a curated tab
  gave as loaded but no longer gives was *removed*; one it gives only now is
  *added*, posted as every statement is.  Label and description are compared
  as the pages have them; an alias as loaded but no longer there was removed.
  The REST API removes an alias by its place in the list, so the upload reads
  the list right before (`curation.alias_patch`).
- **Three-way at the export.**  The item is read from the portal again
  (labels, descriptions, aliases, claims).  A removed statement is deleted by
  its statement ID if the portal has it exactly (value and qualifiers); one
  with more there (qualifiers or references MaRDMO does not show) is not
  deleted.  A label or description is set if the portal has what was loaded;
  if it has what the user wrote, nothing is to do.  Whatever someone else
  changed since loading that the user changed too is a **conflict**: MaRDMO
  overwrites nothing, the preview lists it, and the export waits until the
  user restores the answer or selects the item again.  A conflict drops every
  edit of its item.
- **A curated tab owns the statements of its answers**, whichever item the
  portal stores them on.  Many relations are stored on the other item:
  "model A *specializes* model C" is "C *specialized by* A" on C, and so are
  approximates, discretizes, linearizes, nondimensionalizes, contained in,
  component of, has subclass, is weak formulation of, contained in workflow,
  a research problem's field, a model's research problem ("modelled by"), an
  algorithmic task's benchmark, an algorithm's problem, a software's
  benchmark and a publication's entities.  Removed on A's tab, the statement
  is deleted on C, with the same checks; a conflict there drops every edit of
  A's tab.  The user does not need to know where the portal keeps it.
  - If C has a **locked tab** in the project that still gives the relation,
    that row is removed once the deletion went through, and C's tab gets a
    new baseline (`MaRDMO.project.protection.remove_row`, MaRDMO's own write).
    The lock means that the tab shows the portal; it does so again.  The rest
    of C's tab stays locked.
  - If a **curated tab**, or a tab not loaded from the portal, still gives it,
    the export stops with a problem: the two tabs contradict each other.
  - The preview lists the change under C, with the tab it was removed on.
    So it does with a relation added or changed on the curated tab that is
    stored on C.
  - The same holds for the **qualifiers** (assumptions) of a relation on
    both tabs: the export joins a relation given by several tabs into one
    statement (#284), but the qualifiers of a curated tab are not joined
    with those of a locked one (`claims.preferring`), which shows the
    portal.  The changed statement replaces the portal's (`PUT`), and the
    locked tab's row gets the new assumptions afterwards
    (`MaRDMO.project.protection.align_row`; if other relatants share that
    row, the item moves to a row of its own).  Two curated tabs that give
    the relation with other assumptions stop the export with a problem.
  - The **number of cores of a CPU** is answered on the hardware tab and
    stored on the item of the CPU, which has no tab of its own
    (`claims.SHARED_VALUES`, #447).  An item has one: changed on a curated
    hardware tab, the new number replaces the portal's, the preview lists it
    under the CPU, and locked tabs of other hardware with this CPU get it
    afterwards (`MaRDMO.project.protection.set_value`).  A CPU replaced or
    removed on the tab keeps its number on the portal.  Without curating, another
    number than the portal's stops the export, and so do two numbers for one
    CPU in the documentation (`claims.check_shared_values`).
  Items are never deleted: deleting a tab removes the item from the
  documentation only.
- **Removed on the portal since loading.**  Not only for curated tabs: a
  statement of a tab loaded from the portal that the portal no longer has,
  while the tab still gives it as loaded, was removed there by someone else
  (perhaps from another project).  The export does not post it again; a hint
  says "… was removed from the MaRDI Portal since loading; ignored in the
  export."  A statement of a row the user added is posted.  The export as
  loaded is built for this only when such a statement is posted, and both
  exports share the claims they read.  The same holds for an **alias** the
  portal item no longer has, and for a **qualifier** (an assumption) removed
  from a statement the portal still has.
  So is a symbol ignored that got another quantity there: it does not stop the
  export, unless the user changed it too.
- **One change instead of removed and added.**  A removed and an added
  statement of a curated tab are one change if they differ only in what the
  portal statement can take: the same item, property and value with other
  qualifiers (an assumption added or removed; a symbol that stands for
  another quantity now, or gets the quantity it lacked on the portal), or a
  new defining formula (an item has one).  The portal statement is replaced
  (`PUT`, same checks as a deletion), and the new statement is not posted.
  Without this, the upload would first add the qualifier to the portal
  statement and then delete it.  Without curating, a symbol that stands for
  another quantity on the portal still stops the export.
- **Formulas, symbols and quantities** are curated like every other page.
  A quantity that becomes a quantity kind (or the other way round) gets its
  class replaced on the portal (the class is a marker, which the export
  otherwise never changes on an existing item) and has only the new class
  afterwards; its relations and QUDT IDs follow the answers as every
  statement does.  The QUDT ID of the kind before leaves the tab as soon as
  the other kind is chosen (its question is not shown any more, see
  [QUDT IDs](validation.md#qudt-ids)), and the export deletes it on the
  portal.  The preview shows formulas and symbols as rendered TeX.
- **Markers stay.**  Apart from that class, curating never removes a marker
  (class, community, profile type): the export gives an item the markers of
  its sections, and these can change with the answers of other tabs (a
  software belongs to the software community only while an algorithm links
  to it).  A marker is no answer of the user.
- **Removed is missing.**  On a locked page, what a loaded item lacks is a
  gap of the portal item: a hint, the export goes on (#283).  On a curated
  page, what the user removed is a problem like on a new page: a required
  answer (a symbol's quantity, a quantity's class) cannot be deleted, and a
  row of a block counts as loaded only if it holds exactly what it held.
- **The preview** lists the changes per item (box "Changes on the MaRDI
  Portal": label and description old → new, aliases, removed, changed and
  added statements), and the export asks for a confirmation ("I want to change these
  items on the MaRDI Portal"); without it, nothing is exported.
- **The upload** sends the edits (`EDIT<n>` entries of the payload: `PUT`
  label or description, `DELETE` or `PUT` statement, `POST` a class, `PATCH` aliases, each with the
  summary "Curated with MaRDMO") after the new items and statements, so a
  replaced value is never missing.  A statement already deleted on the portal
  counts as done.  The result page lists the changes.
- **Afterwards** each curated page whose edits all went through, on its item
  and on others, gets its answers as the new baseline and is locked again
  (`finish`); one with a failed edit stays curated, and the next export sends
  what is left.  A locked tab that loses a row (see above) gets a new
  baseline too.

**The baseline never breaks the fill-in.**  Each access runs in a savepoint
of its own (`safely`); a database error is logged once and otherwise
ignored, so the fill-in goes on (on PostgreSQL a failed query would otherwise
spoil the whole open transaction).  Without the attribute (the questionnaire
of this version not imported) nothing is recorded, which is logged once; a
baseline that cannot be read counts as none.  An item without baseline is
only protected, never curated.  `python manage.py check` warns without the
attribute (`MaRDMO.W003`) and while the tables of MaRDMO 0.8.0 are still in
the database (`MaRDMO.W002`, `MaRDMO/checks.py`); without a database it says
nothing.  The tests add the attribute when the questionnaire lacks it
(`tests/db/conftest.py`): they run against every questionnaire release of the
series.
