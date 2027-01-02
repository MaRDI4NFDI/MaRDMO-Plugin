# Item IDs

Every item in a MaRDMO project has an ID, stored as the `external_id` of its
ID answer:

| ID | Item |
|---|---|
| `mardi:<QID>` | an item of the MaRDI Portal |
| `wikidata:<QID>` | an item of Wikidata |
| `user:<uuid>` | an item of the user's own, not on the portal yet |

The ID dropdown of a page offers **new item** to add an own item (its option
ID is `not found`).  Before the answer is saved, MaRDMO replaces it by a new
`user:` ID (`MaRDMO.project.identity.assign_id`, called
by the pre-save router), whoever saves it: the interview, a project import or
MaRDMO itself.  The interview shows what the server returns, so the field has
the real ID at once.  An answer that has a `user:` ID already keeps it:
selecting **new item** again does not make a new item.  Name and short
description are typed in their own questions on the page; changing them
renames the item, the ID dropdown only says which item the page is.

This holds for every answer that holds an item: the ID of every page
(`<section>/id`), the items entered on a page without one of their own
(programming languages, CPU models, instruments, methods, and in the workflow
catalog research fields and algorithmic tasks), and relations.

## Relations

A relation holds the ID of the item it refers to; its text is only what the
dropdown showed.

- **An item of the project** is offered with the ID of its page; selecting
  it stores that ID.
- **A new item**: the relation dropdowns offer the typed text as a new item.
  It is the item's label, as typed: "Navier-Stokes (incompressible)" is not
  split into label and description.  Selecting it gives the relation a new
  `user:` ID, and MaRDMO creates the item's page with the same ID and the
  typed name; the short description is entered on the page.  This always
  makes a new page, also when an item of the project has the same label: two
  items may share it.  A page made by mistake is deleted, and the relation
  set to the right item.
- **A new item without a page** stays on the page where it was entered:
  programming languages, CPU models, methods and instruments, and in the
  workflow catalog research fields and algorithmic tasks.  Preview, checks
  and export give it the generic description of its kind
  (`MaRDMO.project.pages.describe_items_without_page`; not stored in the project):

    | Item | Description |
    |---|---|
    | programming language | programming language |
    | CPU model | cpu model |
    | method | experimental method |
    | instrument | instrument |
    | research field (workflow catalog) | academic discipline |
    | algorithmic task (workflow catalog) | algorithmic task |

    The same label is the same item: the export creates it once, and finds it
    on the MaRDI Portal if it is there already (the user then selects it).

Preview, checks and export find the page of a relation by its ID and use the
page's name and description (`MaRDMO.project.pages.link_to_pages`), so a page
renamed later is shown and exported with its new name.  A relation to an own
item whose page is not there is reported ("Selected … not found in …
Section"), as are two own pages of a section with the same name and
description (the export would make one item of them).

Preview and checks name a page by its tab, the name it has in the interview
(`MaRDMO.project.pages.add_tab_names`): the preview heads each page with its tab and
the name of its item ("F4: Navier-Stokes equation") and shows a relation as
the name of its page's item, linked to the page, with the tab in brackets
("Navier-Stokes equation (F4)", a `MaRDMO.project.pages.PageRef`).  A deleted tab
changes nothing else.  Every tab is called by its section's prefix and its
number, `prefix + (set index + 1)` (`MaRDMO.core.tabs.TAB_PREFIXES`: `MM`, `F`,
`QQK`, `CT`, `RP`, `AD`, `P` in the model catalogs; `A`, `AT`, `B`, `S` in the
algorithm catalog; `IW`, `PS`, `DS`, `HW`, `S`, `A` in the workflow catalog):
the pre-save router gives every saved tab answer this name, whether MaRDMO,
an import or the interview saves it, so a name typed in RDMO's form is not
taken and tab names cannot diverge.  In the interview `MaRDMO/js/tabs.js` makes
a new or copied tab without RDMO's form and hides **Edit tab**: it fills the
hidden form with a placeholder and submits it.  If RDMO empties the form's
field again (an answer typed just before the click is saved at that moment)
or keeps the form open, the script fills and submits it again; only after five
seconds is the form shown as it is.  Tabs saved
before keep their names until they are saved again.

## When the name or description of a page changes

Saving the name or short description of a page in the interview gives every
answer that refers to its item the new text (`MaRDMO.project.identity.sync_text`),
as described in [The text of an item answer](#the-text-of-an-item-answer).  The answers are written with `update()`: they keep their
`updated` time, so an interview open on another page can still save them;
it shows the new text when the page is opened again.

Changing the name renames the item everywhere: MaRDMO cannot tell a typo fix
from another item.  To document another item, add a new page (and delete the
old one if it is not needed).

Not synced: the page's own ID answer (for an own item it says "new item"),
a page without name, and saves outside the interview (hydration and imports
bring their texts along).  Preview, checks and export use the page's name
and description anyway.

## The text of an item answer

An answer that refers to an item stores its ID and a text (RDMO keeps one text
per answer): **"Label (Description) [source]"** (`MaRDMO.core.ids.item_text`), e.g. "Euler method (numerical method) [mardi]".  The tag at the end is
the ID's source: **[mardi]**, **[wikidata]**, or **[project]** for a `user:` ID.
Without description the text is "Label [source]"; where the label ends with a
bracket itself, "Label () [source]" ("Navier-Stokes (incompressible) ()
[project]"), so the text says what is label.  The tag follows the ID: a new
item or publication gets [project] when it is saved
(`MaRDMO.project.identity.assign_id`), the export and **Use this item** give
[mardi] (`MaRDMO.core.ids.retag`).  "new item" on a page's own ID stays as it
is.

The text is read from the end (`MaRDMO.core.values.extract_parts`): the tag,
then the description between the closing bracket and the bracket that opens
it after a space.  Only the description's brackets are counted, so a label
may hold any.  That is exact for every text MaRDMO writes, unless a
description from the MaRDI Portal or Wikidata has an unbalanced bracket.  An
own item's text without tag (saved before) is its label as typed;
other texts without tag are read as "Label (Description)".  The fill-in does
not rely on the split: a page of an item of the MaRDI Portal or Wikidata
gets its name and description from the item's data (see
[Handlers](handlers.md)), the text only where the data has none.  An answer
gets its tag the next time it is written.  A label or description that is
exported never has a tag: the export stops if one has
(`MaRDMO.export.payload.validation.tagged_texts`).

The interview draws a filled dropdown from that text as the open dropdown
shows its option (see [Providers](providers.md)); preview, checks and export
take an item's source from its ID.

## When the ID of a page changes

A tab is the item: when the interview saves another item for a tab,
every answer that referred to its previous item refers to the new one
(`MaRDMO.project.identity.follow_tab`), whatever the switch: an own item found on the MaRDI
Portal or Wikidata, a Wikidata item and its portal twin, a correction, or a
portal item made the template of a new item.  The answers get the new ID, and
for a portal or Wikidata item the text of the option chosen; a new item keeps
the name and description of the tab, so the texts stay.  Links on tabs of
portal items the user added move too: the export adds them to those portal
items.  What MaRDMO loaded there from the portal stays as the portal has it
(#468), and so do its links.

| Change | Meaning | ID of the tab | Links |
|---|---|---|---|
| `user:` → new item | selected again | keeps its `user:` ID | stay |
| `mardi:` / `wikidata:` → new item | the tab is the template of a new item | a new `user:` ID | follow |
| any other change | another item | the selected item's ID | follow |

Several tabs with one item (a copied portal item, or the same item selected
twice) share its links: they belong to the first of these tabs (the lowest
set index; RDMO numbers a new or copied tab after the last one).  Switching
that tab takes them along; switching a later tab, or a tab of another
section with the item, moves nothing.

Clearing the item of a tab keeps its links with the tab: they get its
placeholder `tab:<section>:<set index>`, and the item chosen there next takes
them.  Meanwhile preview and checks show them as links to the tab, and the
tab is reported without ID, which stops the export.

The content of a tab is kept on a switch, and what the new item brings is
added (as with "Use this item" in the preview).  A wrong pick is best
corrected by deleting the tab and adding a new one.

A tab's ID never takes another `user:` ID than its own (`ids.assign_id`): the
ID dropdowns do not offer the project's own items, so such a save can only be
the interview sending an old ID again.  Only saves through the interview move
links: imports, snapshot rollbacks and MaRDMO's own writes do not, and "Use
this item" and the export change the IDs themselves (see below).

Publications are no templates: a publication is selected by its identifier.  The dropdown offers a new publication as the identifier
itself, the option `new:<scheme>:<identifier>` (`new:doi:…`, `new:arxiv:…`,
`new:zbmath:…`) with the text `<scheme>:<identifier>`; saving it gives the
page a `user:` ID (`ids.assign_id`) and keeps the text, and the identifier
travels on the saved value to the publication handler
(`value.mardmo_identifier`), which stores it as the page's hidden reference.  Saving the ID of a publication page clears
the data of the previous one.

## Deleting a page

Deleting the tab of an item removes every answer in the project that refers
to it, matched by the exact ID: relations, assumptions, publication
relations, for own and portal items alike (`MaRDMO.project.identity.remove_references`).
A relation row (relation type, targets and assumptions of one block) whose
last target is removed loses its relation type and assumptions too; a row
with other targets keeps them.

A tab whose item was cleared takes the links on its placeholder along.  This
matters: RDMO gives the number of a deleted last tab to the next new one.

Nothing is removed

- when only the ID of a page is cleared (the tab is still there, another
  item may be selected next; the links wait on its placeholder);
- when another page still has the item's ID (a copied tab, see below): the
  relations now refer to that page;
- in the usage blocks of a process step (algorithm with software and
  hardware, method with instrument): only the deleted item is removed, the
  checks report the missing one.

The interview shows the removed answers on other pages until they are
opened again.

## Copied tabs

"Copy tab" (and taking over a tab from another project) copies a tab with
its ID: RDMO writes the copy with `bulk_create`, without signals.  At the end
of the copy request (the router remembers its path,
`MaRDMO.project.identity.give_copies_their_ids`) every tab of a section with the `user:`
ID of an earlier tab gets a new one: a copy of an own item is a new item,
and the links stay with the original (the first tab; RDMO numbers a copy
after the last tab).  The interview shows the copy's old ID until the page
is loaded again; if it sends it back, `assign_id` keeps the copy's own.
Checks and preview report a copy whose name and short description are
still the original's ("Same Name and Short Description as Page …").

A copy of a MaRDI Portal or Wikidata item keeps its ID: the tab shows that
item.  Checks and preview report both tabs as one item ("Same Item as Page
…", naming the first), since the export would merge them; the links belong
to the first.  Deleting the original leaves them with the copy, which has
the item's ID.

RDMO 3's import of answers from the parent project ("Parent project" under
"Export / Import") copies answers as well, not a file: its answers get real
IDs like the questionnaire's (an import of a file keeps the IDs it has), and
at the end of its request the same rule applies, so a tab of an own item the
project holds already (e.g. taken over earlier) gets an ID of its own (#409).
The other tabs keep the parent's IDs, and so do the links between them.

## In the export

The user's own items with the same name and description are one item: the
same new programming language on two software pages is created once.  The
export item keeps the `user:` IDs it stands for (`user_ids`, not sent to the
portal); afterwards every answer with one of them gets the new `mardi:` ID
and the text "Label (Description) [mardi]" (`MaRDMO.export.items.replace_ids`).
Answers with the ID of an exported Wikidata item get its new `mardi:` ID too.

## Using a portal item instead

An item the export would create may exist on the MaRDI Portal already (the
same label and description, or for a Wikidata item the same Wikidata QID).
The preview lists these; **Use this item** (`MaRDMO.export.duplicates.reuse`) makes
the item the portal item: every answer with one of its IDs (all `user:` IDs
the export would merge, or its `wikidata:` ID) gets `mardi:<QID>` and the
text "Label (Description) [mardi]" of the portal item, and its page the portal item's
name and description.  Like `replace_ids`, it writes with `update()`, without
MaRDMO's handlers.  Items without a page of their own (e.g. a programming
language) change only in the answers that refer to them.

## Authors and journals of publications

The preview writes the authors and the journal of a publication from its
citation each time again (background answers, no questions).  An author or
journal that is neither on the MaRDI Portal nor on Wikidata gets a `user:`
ID derived from its first identifier (`MaRDMO.core.ids.part_id`: ORCID iD,
zbMATH author ID, Wikidata QID or name; ISSN, Wikidata QID or title), so it
has the same ID in every preview and in every publication.  The export
knows from where it is (author or journal of a publication) what to create:
a person with ORCID iD / zbMATH author ID (not created without either), or
a journal with its ISSN; afterwards `replace_ids` gives it its `mardi:` ID.
If the MaRDI Portal has it already, the export uses that item instead or
creates it with its identifier in the description (see
[Export Pipeline](export.md#6-payload-construction)); the user never decides
for authors and journals.

## Projects made before MaRDMO 0.8.0

Before 0.8.0, own items had `not found` as their ID, and relations to them
only their text.  Such projects are not supported: the checks report every
page with an answer without a real ID ("Made with MaRDMO before 0.8.0, not
supported"), so the export stops.  The same holds for such a project
imported from its RDMO export: RDMO's import saves the answers as the file
has them, and MaRDMO gives no IDs during an import (the router's
`_is_project_import`), so `not found` stays and the checks report it.
If importing a large project fails with an error (400), Django's
`DATA_UPLOAD_MAX_NUMBER_FIELDS` (1000 by default) can be raised in the
settings: RDMO's import confirmation sends one field per answer.
