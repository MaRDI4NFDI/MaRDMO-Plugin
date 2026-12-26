# Curating portal items

MaRDMO is to curate the MaRDI Portal items it documents: change and delete
their statements, within its scope.  It builds on the *baseline*: what
MaRDMO loaded for an item.  Until curating is done, the export only adds, as
before (`tests/db/test_curation_today.py` pins this down).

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
- **MaRDMO's own later writes** to such a page (`value_editor`, e.g. the preview
  catching up on a publication's class) update its baseline, so they do not look
  like the user's changes.  Writes that change only the texts or IDs of the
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
recreates answers.  At the export, curating will turn the baseline answers and
the current answers into statements with the export's own mapping (including
its direction, e.g. a model's research problem is a statement of the problem,
*modelled by*), and compare both with the portal.

**The baseline never breaks the fill-in.**  Each access runs in a savepoint
of its own (`_safely`); a database error is logged once and otherwise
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
