# Curating portal items

MaRDMO is to curate the MaRDI Portal items it documents: change and delete
their statements, within its scope (#241).  It builds on the *baseline*: what
MaRDMO loaded for an item.  Until curating is done, the export only adds, as
before (`tests/db/test_curation_today.py` pins this down).

## The baseline

When MaRDMO fills in the page of a MaRDI Portal item (selected in a dropdown,
or filled in as a related item), it records the answers it wrote for that page
(`MaRDMO.project.baseline`, tables `mardmo_portal_item` and
`mardmo_baseline_answer`, MaRDMO's first database models, `MaRDMO.models`):

| `PortalItem` | `BaselineAnswer` |
|---|---|
| project, section and index of the page, the item's QID, the switch `curate` (off), when it was recorded | attribute, `set_prefix`, `set_index`, `collection_index`, text, option, external ID: a copy of an answer |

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
- **MaRDMO's own later writes** to such a page (`value_editor`, e.g. the preview
  catching up on a publication's class) update its baseline, so they do not look
  like the user's changes.  Writes that change only the texts or IDs of the
  user's answers (names of related items, IDs written back after the export,
  "Use this item") need not: curating compares statements, not texts.
- **Another item, or none:** a page switched to another item (a portal item
  used as the template of a new one), or deleted, loses its baseline
  (`forget_page`); `baseline_of` checks that the page still has its item.
- **Safe by default:** copied, imported and older projects, and snapshots, have
  no baseline: nothing of theirs can be curated.  Deleting a project deletes its
  baseline.

The baseline holds copies, not links to RDMO's answers: RDMO deletes and
recreates answers.  At the export, curating will turn the baseline answers and
the current answers into statements with the export's own mapping (including
its direction, e.g. a model's research problem is a statement of the problem,
*modelled by*), and compare both with the portal.

The tables are created by `python manage.py migrate` (`MaRDMO/migrations`).
The tests create them without migrations; `tests/db/test_baseline.py` checks
that the migrations are complete.

**The baseline never breaks the fill-in.**  Each access to its tables runs in
a savepoint of its own (`_safely`); a database error, e.g. tables missing
because `migrate` was not run after an update, is logged once and otherwise
ignored, so the fill-in goes on (on PostgreSQL a failed query would otherwise
spoil the whole open transaction).  An item without baseline is only protected,
never curated.  `python manage.py check` warns while MaRDMO's migrations are not
all applied (`MaRDMO.W002`, `MaRDMO/checks.py`); without a database it says
nothing.
