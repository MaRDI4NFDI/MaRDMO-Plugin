# Publication Retrieval

A publication is selected by its identifier (#158, #219): its **DOI** (`doi:10.…`), its **arXiv ID** (`arxiv:2301.01234`) or its **zbMATH number** (`zbmath:1406.35106`, a Zbl or JFM number, or `zbmath:7000289`, a DE number).  `core.ids.publication_identifier` cleans up what is typed after the prefix as the MaRDI Portal has the identifier (links, `arXiv:`, versions, the subject class of an old arXiv ID, `Zbl`, the leading zeros of a DE number); an arXiv DOI is the arXiv ID.  The dropdown (`components.dropdowns.publication_options`) searches the MaRDI Portal and Wikidata for it at once (`haswbstatement`, which ignores the case; `publication_statements`) and offers the portal publication if the portal has it, else the Wikidata publication, else the identifier itself as a new publication (`new:doi:…`, `new:arxiv:…`, `new:zbmath:…`, tagged *new*).  An invalid identifier is offered too, without a search: the pre-save validator (`validate_publication_id`) refuses it with the reason.  A new publication's citation is looked up in the background after it is saved (see [Handlers](handlers.md)), and by the preview if it is still missing.  This page describes the lookup and how authors and journals are resolved.

## Identifiers

| Typed | Portal (searched by) | Wikidata | Looked up at |
|---|---|---|---|
| `doi:10.…` | DOI (P27), both forms of a percent-encoded DOI | DOI (P356) | the DOI sources below |
| `arxiv:<ID>` | arXiv ID (P21) or its DOI `10.48550/ARXIV.<ID>` | arXiv ID (P818) | DataCite, by the arXiv DOI (it gives the arXiv ID too) |
| `zbmath:<Zbl number>` | zbMATH Open document ID (P225); if none has it, the DE number zbMATH gives for it | zbMATH Open document ID (P894) | zbMATH Open (`an:<number>`), then its DOI |
| `zbmath:<DE number>` | zbMATH DE Number (P1451) | (none) | zbMATH Open (`/v1/document/<DE>`), then its DOI |

A number with a dot is a Zbl number (`1406.35106`, JFM `31.0068.03`), one of digits only a DE number: every zbMATH document has one, a Zbl number only once it is reviewed (zbMATH shows the others as "Zbl 0…", the DE number with zeros).  The portal has every zbMATH document by its DE number, newer ones often without the Zbl number zbMATH gave them later.  Several portal items with one identifier (two zbMATH documents of one paper) are offered lowest QID first, the one the duplicate check takes.

The identifiers are the publication's hidden reference answers (options *DOI*, *arXiv ID*, *zbMATH DE number*, *zbMATH Zbl number*; `components.publication.worker`): a new one gets the one it was selected by (an arXiv ID with its DOI), and the lookup adds those its sources know of the publication itself, the most trusted source first (`merged_identifiers`).  A preprint and its journal article are two publications: the journal DOI arXiv knows is not added to the preprint, nor the arXiv link zbMATH knows to the article.  The export writes every identifier, an arXiv paper always its bare arXiv ID (other scripts on the portal find preprints by it), and the duplicate check finds a publication on the portal by any of them (see [Export](export.md)).

## Source Cascade

When a DOI is entered MaRDMO queries multiple sources in two stages.

**Stage 1 — Knowledge graphs (parallel):**
The MaRDI Portal and Wikidata are queried simultaneously via SPARQL.  If either source returns a result, Stage 2 is skipped entirely and the found metadata is used.  On Wikidata one query asks both of its graphs: the scholarly articles by federation, and the main graph, which has books, chapters and some preprints (`doi_article_wikidata.sparql`, inserted twice into `full_doi_wikidata.sparql`; #228).  The citations of publications selected from Wikidata are read the same way (`doi_from_wikidata.sparql`).

**Stage 2 — External APIs (parallel, only if Stage 1 yields nothing):**
CrossRef, DataCite, zbMath, and the DOI metadata service are queried simultaneously:

| Source | Endpoint |
|---|---|
| CrossRef | `https://api.crossref.org/works/{doi}` |
| DataCite | `https://api.datacite.org/dois/{doi}` |
| zbMath | `https://api.zbmath.org/v1/document/_structured_search?DOI={doi}` |
| DOI metadata | `https://citation.doi.org/metadata?doi={doi}` |

The first source in that order that returns a valid response with a title wins.  If none has a title, the first that knows the publication is used (#219): the export creates it without label, as the zbMATH importer does, and its description has its identifier ("scientific article (doi: …)", "scientific article (zbMATH DE number …)").  zbMATH's placeholder for texts it may not show ("zbMATH Open Web Interface contents unavailable due to conflicting licenses") counts as no text.  DataCite has newer arXiv papers without an "Issued" date: their date is that of the first version ("Submitted"), else the month ("Available"), else the year.

Once the primary metadata has been retrieved, the **ORCiD public API** is queried to find researchers associated with the DOI:

```
https://pub.orcid.org/v3.0/expanded-search/?q=doi-self:"{doi}"
```

The expanded search returns the names together with the ORCiD iDs, so one request suffices however many researchers list the DOI.

The results enrich author records with ORCiD identifiers regardless of which primary source was chosen.

## Author Resolution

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

1. The **ISSN** is extracted from whichever primary source provided the publication metadata.
2. The ISSN is used to search **Wikidata** for the journal's QID.
3. The ISSN and the Wikidata QID together are used to search the **MaRDI Portal** for the journal's portal QID.
4. If a match is found anywhere the existing item is reused; if not, a new journal item is created during export with the ISSN as an identifier, as instance of *scientific journal* with the MaRDI journal profile.

As for authors, journals are matched by identifiers only: the ISSN decides before the Wikidata QID, the MaRDI Portal comes before Wikidata, and a MaRDI Portal journal also matches through its Wikidata QID.

## Field Mapping

The table below shows which field each source provides and how it maps to the MaRDMO publication record.

| Field | MaRDI Portal / Wikidata (SPARQL) | CrossRef | DataCite | zbMath | DOI API |
|---|---|---|---|---|---|
| Title | `label` | `title[0]` | `titles[0].title` | `title.title` | `title` |
| Description | arbitrary string generated by MaRDMO | ← | ← | ← | ← |
| Entry type | `entrytypelabel` | `type` | `types.bibtex` | `document_type.description` | `type` |
| Date | `date` | `published.date-parts` | `dates` (Issued) | `year` | `published.date-parts` |
| Volume | `volume` | `volume` | `relatedItems[0].volume` | `source.series[0].volume` | `volume` |
| Issue | `issue` | `issue` | `relatedItems[0].issue` | `source.series[0].issue` | `issue` |
| Page | `page` | `page` | `firstPage`–`lastPage` | `source.page` | `page` |
| DOI | `doi` | `DOI` | `doi` | `links[doi].identifier` | `DOI` |
| Language | `languagelabel` | `language` | `language` | `language.languages` | `language` |
| Authors | `authorInfos` (SPARQL) | `author[].given` + `family` + ORCiD | `creators[].givenName` + `familyName` + `nameIdentifiers[ORCID]` | `contributors.authors[].name` + `codes[0]` | `author[].given` + `family` + ORCiD |
| Journal | `journalInfo` (SPARQL) | `ISSN` + `container-title` | `relatedIdentifiers` + `relatedItems` | `source.series` | `ISSN` + `container-title` |

Titles and names fetched from these sources are cleaned when they are stored, since users cannot edit this background data: line breaks become spaces, formatting tags such as `<i>` or `<sup>` are removed, and HTML entities such as `&amp;` are decoded.  Preprints (Crossref `posted-content`, CSL `article`) count as scholarly articles, as on the MaRDI Portal and Wikidata.
