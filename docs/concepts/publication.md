# Publication Retrieval

A publication is selected by its identifier: its **DOI** (`doi:10.…`), its **arXiv ID** (`arxiv:2301.01234`), its **zbMATH number** (`zbmath:1406.35106`, a Zbl or JFM number, or `zbmath:7000289`, a DE number) or its **Zenodo record** (`zenodo:10720944`).  This page describes the selection, the lookup of the citation, and how authors and journals are resolved.

- **Typed identifiers** are cleaned up as the MaRDI Portal has them (`core.ids.publication_identifier`): links, `arXiv:`, versions, the subject class of an old arXiv ID, `Zbl` and the leading zeros of a DE number are removed; an arXiv DOI is the arXiv ID, a Zenodo record its DOI (`10.5281/zenodo.<record>`).
- **The dropdown** (`components.dropdowns.publication_options`) searches the MaRDI Portal and Wikidata at once (`haswbstatement`, which ignores the case; `publication_statements`) and offers the portal publication if the portal has it, else the Wikidata publication, else the identifier itself as a new publication (`new:doi:…`, `new:arxiv:…`, `new:zbmath:…`, tagged *new*).  Only publications are offered: a hit that is software, a data set or the like is not (see [Classes](#classes)).
- **An invalid identifier** is offered too, without a search: the pre-save validator (`validate_publication_id`) refuses it with the reason.  An identifier of another kind after the prefix is refused with the prefix to type instead (`other_identifier`): `zbmath:arXiv:2103.01068` (zbMATH shows a preprint with its arXiv ID where the Zbl number would be) gives "This is an arXiv ID: type arxiv:2103.01068 instead"; so do a DOI, an arXiv ID or a zbMATH number recognised by its own mark (`10.…/…`, `arXiv:`, `Zbl`, `JFM`, a link).  A bare number such as `1406.35106` may be a Zbl number or an arXiv ID and gets only the message of the prefix typed.
- **The citation** of a new publication is looked up in the background after it is saved (see [Handlers](handlers.md)), and by the preview if it is still missing.

## Identifiers

| Typed | Portal (searched by) | Wikidata | Looked up at |
|---|---|---|---|
| `doi:10.…` | DOI (P27), both forms of a percent-encoded DOI | DOI (P356) | the DOI sources below |
| `arxiv:<ID>` | arXiv ID (P21) or its DOI `10.48550/ARXIV.<ID>` | arXiv ID (P818) | DataCite, by the arXiv DOI (it gives the arXiv ID too) |
| `zbmath:<Zbl number>` | zbMATH Open document ID (P225); if none has it, the DE number zbMATH gives for it | zbMATH Open document ID (P894) | zbMATH Open (`an:<number>`), then its DOI |
| `zbmath:<DE number>` | zbMATH DE Number (P1451) | (none) | zbMATH Open (`/v1/document/<DE>`), then its DOI |
| `zenodo:<record>`, or a Zenodo DOI | its DOI (P27) or its record ID, "Zenodo ID" (P227) | DOI (P356) or Zenodo ID (P4901) | DataCite, by the DOI |

**Zenodo** gives every version of a record a DOI of its own (`10.5281/zenodo.<record>`) and one concept DOI for all versions.  MaRDI's Zenodo importer gives an item the concept DOI and the record IDs of its newest versions ("Zenodo ID", with their version and date), so the DOI of a version finds it by its record ID.  A new publication with a Zenodo DOI is exported with the DOI that was selected and its record ID as "Zenodo ID": the importer then recognises the item as its own and may take care of it (on an update it rewrites, among others, label, description, class, authors and the identifiers; MaRDMO's relations are statements of the documented items and stay).  The importer's class for the Zenodo types it does not map (thesis, conference paper, book section, ...) is *information resource*: a publication without a class of its own for MaRDMO (`types.PORTAL_PUBLICATIONS_WITHOUT_CLASS`), so such an item can be selected and used.  "Zenodo ID" alone does not mark an item of the importer: items imported from Wikidata may have it too (Wikidata's Zenodo ID, e.g. the *Johnson solids*).

A number with a dot is a Zbl number (`1406.35106`, JFM `31.0068.03`), one of digits only a DE number: every zbMATH document has one, a Zbl number only once it is reviewed (zbMATH shows the others as "Zbl 0…", the DE number with zeros).  The portal has every zbMATH document by its DE number, newer ones often without the Zbl number zbMATH gave them later.  Several portal items with one identifier (two zbMATH documents of one paper) are offered lowest QID first, the one the duplicate check takes.

The identifiers are the publication's hidden reference answers (options *DOI*, *arXiv ID*, *zbMATH DE number*, *zbMATH Zbl number*; `components.publication.worker`): a new one gets the one it was selected by (an arXiv ID with its DOI), and the lookup adds those its sources know of the publication itself, the most trusted source first (`merged_identifiers`).  A preprint and its journal article are two publications: the journal DOI arXiv knows is not added to the preprint, nor the arXiv link zbMATH knows to the article.  The export writes every identifier, an arXiv paper always its bare arXiv ID (other scripts on the portal find preprints by it), and the duplicate check finds a publication on the portal by any of them (see [Export](export.md)).

## Source Cascade

When a DOI is entered MaRDMO queries multiple sources in two stages.

**Stage 1 — Knowledge graphs (parallel):**
The MaRDI Portal and Wikidata are queried simultaneously via SPARQL.  If either source returns a result, Stage 2 is skipped entirely and the found metadata is used.  On Wikidata one query asks both of its graphs: the scholarly articles by federation, and the main graph, which has books, chapters and some preprints (`doi_article_wikidata.sparql`, inserted twice into `full_doi_wikidata.sparql`).  The citations of publications selected from Wikidata are read the same way (`doi_from_wikidata.sparql`).

**Stage 2 — External APIs (parallel, only if Stage 1 yields nothing):**
CrossRef, DataCite, zbMath, and the DOI metadata service are queried simultaneously:

| Source | Endpoint |
|---|---|
| CrossRef | `https://api.crossref.org/works/{doi}` |
| DataCite | `https://api.datacite.org/dois/{doi}` |
| zbMath | `https://api.zbmath.org/v1/document/_structured_search?DOI={doi}` |
| DOI metadata | `https://citation.doi.org/metadata?doi={doi}` |

The first source in that order that returns a valid response with a title wins.  If none has a title, the first that knows the publication is used: the export creates it without label, as the zbMATH importer does, and its description has its identifier ("scientific article (doi: …)", "scientific article (zbMATH DE number …)").  zbMATH's placeholder for texts it may not show ("zbMATH Open Web Interface contents unavailable due to conflicting licenses") counts as no text.  DataCite has newer arXiv papers without an "Issued" date: their date is that of the first version ("Submitted"), else the month ("Available"), else the year.

Once the primary metadata has been retrieved, the **ORCiD public API** is queried to find researchers associated with the DOI:

```
https://pub.orcid.org/v3.0/expanded-search/?q=doi-self:"{doi}"
```

The expanded search returns the names together with the ORCiD iDs, so one request suffices however many researchers list the DOI.

The results enrich author records with ORCiD identifiers regardless of which primary source was chosen.

## Author Resolution

**The order of the authors** is the publication's: the citation services give them in order, and a Wikidata publication by the qualifier *series ordinal* (P1545) of its *author* and *author name string* statements (`doi_article_wikidata.sparql`, sorted by `entities.authors_in_order`; SPARQL's `GROUP_CONCAT` keeps no order).  The export writes them in this order, so the portal has them in the order of its statements, as MaRDI's importers do (they write no series ordinal).  A portal publication's authors are read by SPARQL in no particular order; MaRDMO only shows them, it does not export them.

After the primary publication metadata has been retrieved, MaRDMO attempts to resolve each author to a persistent identifier:

1. Each author may carry an **ORCiD** (from CrossRef, DataCite, DOI API, or the ORCiD enrichment step) and/or a **zbMath author code** (from zbMath).
2. These identifiers are used to search **Wikidata** for the author's QID.
3. The ORCiD, zbMath code, and Wikidata QID together are then used to search the **MaRDI Portal** for the author's portal QID.
4. If the author matches no MaRDI Portal or Wikidata item but has an ORCiD or zbMath code, the export creates a new author item with these identifiers (instance of *human*, MaRDI person profile).
5. An author without any identifier is stored as a plain name string attached to the publication record.

Authors are matched by identifiers only, never by name: two authors with the same name are different people unless they share an identifier.  The rules are:

- **Order of identifiers:** if the identifiers of an author point to different items, the ORCiD decides, then the zbMath code, then the Wikidata QID.
- **MaRDI Portal first:** per author, an item on the MaRDI Portal is preferred over one on Wikidata.  An item found on Wikidata adds its QID to the author's identifiers, so the MaRDI Portal item holding that Wikidata QID matches as well.
- **"None" is no identifier:** some MaRDI Portal items carry the text `None` as zbMath code; it does not match anything.
- **One item, one author:** an item is given to one author only.  Wikidata often lists an author both as item and as name string; the name string then stays a name string, so the export cites the authors as Wikidata does.

## Journal Resolution

1. The **ISSN** is extracted from whichever primary source provided the publication metadata (from DataCite only that of the journal the publication *is part of* or *is published in*).
2. The ISSN is used to search **Wikidata** for the journal's QID.
3. The ISSN and the Wikidata QID together are used to search the **MaRDI Portal** for the journal's portal QID.
4. If a match is found anywhere the existing item is reused; if not, a new journal item is created during export with the ISSN as an identifier, as instance of *scientific journal* with the MaRDI journal profile.  A journal that has only an ISSN (DataCite often gives no title) and is neither on the MaRDI Portal nor on Wikidata has no name to export: the publication is documented without it.

As for authors, journals are matched by identifiers only: the ISSN decides before the Wikidata QID, the MaRDI Portal comes before Wikidata, and a MaRDI Portal journal also matches through its Wikidata QID.

## Field Mapping

The table below shows which field each source provides and how it maps to the MaRDMO publication record.

| Field | MaRDI Portal / Wikidata (SPARQL) | CrossRef | DataCite | zbMath | DOI API |
|---|---|---|---|---|---|
| Title | `label` | `title[0]` | `titles[0].title` | `title.title` | `title` |
| Description | `description` | from the type (see [Classes](#classes)) | ← | ← | ← |
| Entry type | the item's class (see [Classes](#classes)) | `type`, `subtype` | `types.resourceTypeGeneral`, `types.resourceType` | always *scholarly article* | `type` |
| Date | `date` | `published.date-parts` | `dates` (Issued) | `year` | `published.date-parts` |
| Volume | `volume` | `volume` | `relatedItems[0].volume` | `source.series[0].volume` | `volume` |
| Issue | `issue` | `issue` | `relatedItems[0].issue` | `source.series[0].issue` | `issue` |
| Page | `page` | `page`, else `article-number` | `firstPage`–`lastPage` | `source.page` | `page`, else `article-number` |
| DOI | `doi` | `DOI` | `doi` | `links[doi].identifier` | `DOI` |
| Language | `languagelabel` | `language` | `language` | `language.languages` | `language` |
| Authors | `authorInfos` (SPARQL) | `author[].given` + `family` + ORCiD | `creators[].givenName` + `familyName`, else `name` ("Family, Given" turned round), else `familyName` alone; no organizations; `nameIdentifiers[ORCID]` | `contributors.authors[].name` + `codes[0]` | `author[].given` + `family` + ORCiD |
| Journal | `journalInfo` (SPARQL) | `ISSN` + `container-title` | `relatedIdentifiers` + `relatedItems` | `source.series` | `ISSN` + `container-title` |

Titles and names fetched from these sources are cleaned when they are stored, since users cannot edit this background data: line breaks become spaces, formatting tags such as `<i>` or `<sup>` are removed, and HTML entities such as `&amp;` are decoded.

## Classes

A publication gets the class the MaRDI Portal gives such a publication, as MaRDI's importer does it: *scholarly article*, *book*, *chapter*, *monograph*, *conference paper*, *proceedings*, *report*, *dissertation*, *doctoral thesis*, *preprint*, *presentation*, *poster*, or *publication* (`core.markers.PUBLICATION_CLASSES`).  The class is the publication's hidden answer *Entrytype*; the export gives the publication the markers of its class (`publication_section`; a class the Wikibase does not have gives *publication*).  All publication classes are one family: a portal publication of another publication class may be reused, a data set or software not.

**New publications** get class and description from the type their source gives (`components.publication.types`):

| Class | Description | Crossref | DataCite (*Text* by its `resourceType`, any case) | doi.org (CSL) |
|---|---|---|---|---|
| scholarly article | scientific article | `journal-article` | `JournalArticle`, `DataPaper`; *Journal article*, *Article*, *Articles*, *Paper* | `article-journal` |
| scholarly article | scientific article preprint | `posted-content` (subtype preprint, working paper, none), a `journal-article` that is a preprint of another | `Preprint`; *Preprint*, *Working paper* | `article`, `posted-content` |
| conference paper | proceedings article | `proceedings-article` | `ConferencePaper`; *Conference paper*, *Konferenzschrift* | `paper-conference` |
| chapter | book chapter | `book-chapter`, `book-section`, `book-part` | `BookChapter`; *Book section*, *Book chapter* | `chapter` |
| book | academic book | `book`, `edited-book`, `reference-book` | `Book`; *Book* | `book` |
| monograph | scholarly monograph | `monograph` | | |
| proceedings | conference proceedings | `proceedings` | `ConferenceProceeding` | |
| report | report | `report`, `report-component` | `Report`; *Report*, *Technical note*, *Project deliverable* | `report` |
| dissertation | dissertation | `dissertation` | `Dissertation`; *Thesis*, *Dissertation* | `thesis` |
| presentation | presentation | | *Presentation* | `speech` |
| poster | poster | | *Poster*, *Conference poster* | |
| publication | publication | `journal-issue`, `journal-volume`, `reference-entry` | every other *Text*, also without `resourceType` | |

zbMATH's and arXiv's publications are scholarly articles (arXiv's through DataCite's `Preprint`).  The description has the identifier: "book chapter (doi: …)".  Every other type is **not a publication**: software, data sets, peer reviews, journals and series, and the vague types (DataCite *Other* without a kind of publication; Crossref `other`); so is a type no table has.  A standard (Crossref `standard`) is a *publication*.  DataCite's *Other* is a publication if its resource type is one of the table's kinds of *Text* (repositories of the DINI types, such as OPUS: "article").  DataCite's *Text* is the exception: what is clearly not a publication is not one (*Taxonomic treatment*, *post*, *ProjectComponent*, *RegistrationComponent*, *Software documentation*, *Proposal*, *Project milestone*, *Newsletter*, *Letter*, *VHS-Programm*); every other *Text* is a publication, as a type in this table or as *publication*, as repositories name their kinds freely.  What is not a publication says so in its Entrytype: "not a publication: Software (DataCite)".

**Publications of the MaRDI Portal and Wikidata** keep their own class; they are only checked to be publications (`components.publication.classes`), when they are selected (`fill_citations`), one query per source:

- on the portal by their classes (read from the items through the API, `_portal_classes`): one of the classes above is the class (the most specific one).  A class MaRDMO does not know is told by its *Wikidata QID*, as on Wikidata (below): MaRDI's importer brings a Wikidata publication with its Wikidata class and creates that class without its superclasses, so the portal cannot tell that an *academic journal article* is a *scholarly article*.  A class without Wikidata QID, or one that is not a publication there, is not a publication ("not a publication: data set (MaRDI Portal)").  The publication profile does not count: data sets on the portal have it too;
- on Wikidata, whose classes are open-ended (review article, doctoral thesis, editorial, …): an item is a publication if it is an instance of a class at or below *publication*, *presentation*, *poster*, *book review*, *review* or *edited volume* and of none at or below *software*, *data set* or *periodical* (`core.searches.PUBLICATION_ROOTS`, `PUBLICATION_EXCLUDED`).  On Wikidata data sets and journals are below *publication* and software below *written work*: the roots alone do not separate them; book reviews, reviews and edited volumes are not below *publication* at all, though researchers cite them (MaRDI's importer takes a book review in a journal for a scholarly article).  Its class is the one of its own classes in `types.WIKIDATA_CLASSES` (*edited volume* is a *book*), else the one of those it reaches as a subclass, the more specific first: of the publication classes most frequent on Wikidata after *scholarly article*, *meta-analysis*, *academic journal article*, *retracted paper* and *case report* are scholarly articles, *scholarly chapter* a chapter, *master's thesis* a dissertation, *technical report* a report; a doctoral thesis, also a thesis, stays a doctoral thesis.  Others (*editorial*, *erratum*, *encyclopedia article*, *book review*) are publications without a class of their own: *publication*.  The check asks QLever's public Wikidata endpoint first, in two short queries (the classes, and the roots, exclusions and classes they reach), then the main graph of Wikidata's query service, which does not have the scholarly articles: there they have no class.  Answers are cached for a day.

An item without a class passes; a source that does not answer tells nothing, and the preview asks again.  A new publication whose citation comes from a portal or Wikidata item gets that item's class.  The preview fills in a missing Entrytype, and keeps a stored "not a publication" when it writes a Wikidata publication's citation.

**What is not a publication** is an error at the publication's ID in the preview, also on the page of a portal item, and stops the export: "Not a publication: DataCite has it as "Dataset". Document software and data sets on their own pages, or remove this publication".  The publication dropdown checks its hits the same way, within the search's deadline, and does not offer what is not a publication; if only such items have the identifier, it is offered as new, with a notice in its help ("The MaRDI Portal has this as "data set", not as a publication: …").  If the classes cannot be told in time, the hits stay.

## In Other Templates

A template that is not MaRDMO's can use the same retrieval (beta, [Configuration](../configuration.md#publications)).  It needs the texts only, while the user waits, so it takes fewer steps:

| Step | MaRDMO | Other templates |
|---|---|---|
| read and check the identifier | yes | yes |
| find the publication on the portal | yes | yes |
| ... and on Wikidata; check its class | yes | no |
| citation from the portal and Wikidata (SPARQL) | yes, first | no |
| Crossref, DataCite, zbMATH, doi.org | if neither has it | yes |
| ORCID iDs | yes | yes |
| items of the authors and the journal (SPARQL) | yes | no |
| when | in the background | at once |

`components.publication.lookup.quick_citation` asks the services at the same time and stops waiting as soon as the most trusted one has the publication.  Once any of them has it, those trusted more get `PATIENCE` (2) seconds more, and ORCID at most `ORCID_WAIT` (2) seconds; the whole lookup ends after `LOOKUP_LIMIT` (10) seconds.  arXiv and Zenodo identifiers are asked at DataCite and doi.org only, a zbMATH number at zbMATH (at the others only if zbMATH may not show the title).  A citation is cached for an hour, unless a more trusted service or ORCID did not answer.

The stored answer is always the identifier as typed, also for an item of the portal (its ID is the `external_id`): a portal preprint may have the DOI of its journal article as well, and the typed identifier says which of the two is meant.
