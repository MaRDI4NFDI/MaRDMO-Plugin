# Configuration

The [installation](index.md#installation) covers what every instance needs.
This page explains the parts an operator may want to know more about or
change.  After every change, `python manage.py check` reports what is
missing (`MaRDMO.W001` to `MaRDMO.W008`, see below; `MaRDMO.W004` is gone with
RDMO 3).  It asks for the parts of the questionnaires only if the settings offer
them (an export of MaRDMO or the searches of its dropdowns).

## Interview scripts: middleware or template tag

MaRDMO adds scripts to the interview of projects of a MaRDMO catalog (and
only there): formulas and symbols are rendered, a filled dropdown shows the
layout of its option (source, label, description) instead of its stored text
(e.g. "Euler method (numerical method) [mardi]"), a spinner shows while
MaRDMO fills in the documentation from the MaRDI Portal or Wikidata, and new
tabs are made at once with MaRDMO's name instead of RDMO asking for one.

Either of two ways adds them:

- **The middleware** (the default of the installation):

    ```python
    MIDDLEWARE += ['MaRDMO.middleware.MaRDMOInterview']
    ```

- **The template tag**, for an instance with an RDMO theme of its own that
  would rather not add a middleware.  In RDMO 3 the questionnaire is part of
  the project page, one app in the browser: the tag goes into the theme's
  project page (`projects/project_detail.html`), in RDMO's block `js`:

    ```django
    {% extends 'projects/project_detail.html' %}
    {% load mardmo_tags %}

    {% block js %}
        {{ block.super }}
        {% mardmo_interview_scripts project %}
    {% endblock %}
    ```

With both, the scripts are added once: the middleware leaves a page that has
them already as it is.  With neither, `python manage.py check` warns
(`MaRDMO.W001`).  How the scripts work: [Validation](concepts/validation.md).

## What MaRDMO stores

MaRDMO has no database tables of its own, so it needs no `migrate`.  What it
loaded from the MaRDI Portal for a page of a project (its baseline) is kept as
an answer of the project, for the questionnaire's attribute `mardmo-baseline`,
which no question asks for (MaRDMO-Questionnaire 2.5.1 or later).  Snapshots,
copies and RDMO's project export and import carry it along, and deleting the
project deletes it.  Details: [Curating Portal Items](concepts/curation.md).

- Without the attribute (MaRDMO-Questionnaire 2.5.0), MaRDMO works but records
  nothing, and `python manage.py check` warns (`MaRDMO.W003`).
- Where the answers of an imported document come from (its provenance) is kept
  the same way, for the attribute `mardmo-provenance` (MaRDMO-Questionnaire
  2.6.0); without it, `python manage.py check` warns (`MaRDMO.W005`).
  Details: [Exchange Format](concepts/exchange-format.md#provenance).
- Which symbols of a formula the user confirmed to stand for no quantity is kept
  the same way, for the attribute `mardmo-confirmed-symbols` (MaRDMO-Questionnaire
  2.6.0); without it, `python manage.py check` warns (`MaRDMO.W006`).
  Details: [Export](concepts/export.md#symbols-without-a-quantity).
- MaRDMO 0.8.0 had two tables of its own; while they are still in the
  database, `python manage.py check` warns (`MaRDMO.W002`) and says how to
  remove them.

## Import of MaRDMO documents

The import of a MaRDMO document (JSON) is an entry of `PROJECT_IMPORTS` (see
the [installation](index.md#installation)).  The file is dropped on "Upload" in the
export and import area of the project.  A file may
have at most 5 MB; `MARDMO_IMPORT_MAX_SIZE` (in bytes) changes the limit.
How the import works: [Exchange Format](concepts/exchange-format.md#import).

## Search in your own template

!!! note "Beta"
    The setting may still change with the next releases.

A question of any RDMO template, e.g. of a data management plan, can search
the MaRDI Portal as MaRDMO's dropdowns do, and the answers next to it are
filled in from the item the user picks.  This needs neither MaRDMO's
questionnaires nor credentials: `MaRDMO` in `INSTALLED_APPS` and the
following in `config/settings/local.py`.  Step by step, with the
questions to create: [How to Use MaRDMO in Your Own
Template](how-to/mardmo/own-template.md).

```python
OPTIONSET_PROVIDERS['PortalSoftware'] = 'MaRDMO.providers.ComponentProvider'

MARDMO_COMPONENTS = {
    'PortalSoftware': {
        'search': ['software'],
        'fill': {
            'label':       'https://example.org/terms/domain/software/name',
            'description': 'https://example.org/terms/domain/software/description',
            'link':        'https://example.org/terms/domain/software/url',
        },
    },
}
```

The key (`PortalSoftware`) is the provider of an option set; the question with
the search uses this option set and the widget *Select drop-down* (or *Select
drop-down (free)*, if the user may also enter a text of their own).

| Entry | Meaning |
|---|---|
| `search` | the item types to search, all in one search (publications: [see below](#publications)): `academic discipline`, `algorithm`, `algorithmic task`, `benchmark`, `computational task`, `computer hardware`, `CPU model`, `data set`, `formula`, `kind of quantity`, `mathematical model`, `method`, `process step`, `programming language`, `quantity`, `research problem`, `research tool`, `research workflow`, `software` |
| `fill` | optional: where `id`, `label`, `description`, `type` and `link` of the item go.  Either the attribute of a text question, or `(attribute, option)`: an option with additional text of a checkbox question |
| `sites` | optional, for several sites in one installation: the IDs of the sites whose projects it serves; left out: all |

**The filled questions are in the same page or the same block as the
search.**  Blocks and tabs can repeat, each has an item of its own.  Questions
on another page, or in a block within the block, are not filled in, and neither
is a search that takes several answers (use a block for each item).  `python
manage.py check` names what is wrong in the setting and in the templates
(`MaRDMO.W007`).

| The user | What happens |
|---|---|
| picks an item | its texts are written; a text the item does not have is cleared |
| picks another item | the texts are overwritten, also edited ones |
| clears the search | what was filled in is deleted; other options, and texts typed without picking an item, stay |
| picks an item while the portal does not answer | the texts stay if they belong to this item, else they are deleted |

MaRDMO's own questionnaires are never changed by this setting.

### Publications

A question can also take the identifier of a publication, and its title,
authors, journal and so on are filled in.  The item type `publication` stands
alone, in an entry of its own; an entry for items can be used beside it.

```python
OPTIONSET_PROVIDERS['Publication'] = 'MaRDMO.providers.ComponentProvider'

PUBLICATION = 'https://example.org/terms/domain/publication'
MARDMO_COMPONENTS = {
    'Publication': {
        'search': ['publication'],
        'fill': {
            'title':   f'{PUBLICATION}/title',
            'author':  f'{PUBLICATION}/author/name',
            'orcid':   f'{PUBLICATION}/author/orcid',
            'journal': f'{PUBLICATION}/journal',
            'volume':  f'{PUBLICATION}/volume',
            'issue':   f'{PUBLICATION}/issue',
            'pages':   f'{PUBLICATION}/pages',
            'year':    f'{PUBLICATION}/year',
            'link':    f'{PUBLICATION}/url',
        },
    },
}
```

The user types the identifier **with its prefix**, which the help text of the
question should say: `doi:10.1000/xyz123`, `arxiv:2301.01234`,
`zbmath:1406.35106` or `zenodo:10720944`.  A title finds nothing.  The
dropdown offers the publication of the MaRDI Portal, or the identifier itself
if the portal does not have it; an invalid identifier is offered with the
reason, and fills in nothing.

| Field | Filled in | Target question |
|---|---|---|
| `title` | the title | one answer |
| `author` | the names, one answer for each author | **several answers** |
| `orcid` | the ORCID iDs, each in the row of its author; an author without one has an empty answer there | **several answers** |
| `journal`, `issn` | the journal and its ISSN | **several answers** |
| `volume`, `issue`, `pages` | volume, issue and pages, as the service has them; the article number if there are no pages; empty for most preprints | one answer each |
| `year` | the year | one answer |
| `identifier` | the identifier with its prefix | one answer |
| `link` | the page at doi.org, arXiv or zbMATH Open | one answer |
| `id` | the item of the MaRDI Portal, if there is one | one answer |

The texts come from Crossref, DataCite, zbMATH Open, doi.org and ORCID, which
the RDMO server must reach.  This usually takes less than a second and is given
up after 10 seconds.  If none of them answers, the texts stay if they belong to
this publication; else they are deleted, or for an item of the portal replaced
by what the portal knows (its label as title, the identifier, the link).
Picking it again tries again.  The other rules are those of the items above:
same page or block, a block for each publication, other texts are overwritten.

### The math data management plan

The math data management plan (`MaRDI4NFDI` in
[rdmo-catalog](https://github.com/rdmorganiser/rdmo-catalog/tree/main/shared/NFDI_catalogs/MaRDI))
needs no change.  This replaces the plugin `mardi-portal-request`, which must
be removed from the settings; existing answers stay valid.

```python
OPTIONSET_PROVIDERS['MaRDIPortalItem'] = 'MaRDMO.providers.ComponentProvider'

SOURCE = 'https://rdmorganiser.github.io/terms/domain/project/dataset/origin/source'
MARDMO_COMPONENTS = {
    'MaRDIPortalItem': {
        'search': ['algorithm', 'mathematical model', 'research workflow'],
        'fill': {
            'id':          (SOURCE, 'https://nfdi.mardi.de/terms/options/im00'),
            'label':       (SOURCE, 'https://nfdi.mardi.de/terms/options/im01'),
            'description': (SOURCE, 'https://nfdi.mardi.de/terms/options/im02'),
            'type':        (SOURCE, 'https://nfdi.mardi.de/terms/options/im03'),
        },
    },
}
```

## Another Wikibase

MaRDMO knows the addresses of the MaRDI Portal; `MARDMO_PROVIDER['mardi']` only
needs the credentials of the export (see the [installation](index.md#portal-connection)).
A Wikibase other than the MaRDI Portal needs all of its addresses there; as soon
as one differs from the MaRDI Portal's, MaRDMO fills in none:

```python
MARDMO_PROVIDER = {
    'mardi': {
        'api': 'https://wikibase.example.org/w/api.php',
        'sparql': 'https://query.wikibase.example.org/sparql',
        'uri': 'https://wikibase.example.org',
        'entity_uri': 'http://wikibase.example.org',
        'items': '/path/to/items.json',
        'properties': '/path/to/properties.json',
        'oauth2_client_id': '',
        'oauth2_client_secret': '',
    }
}
```

Besides its addresses it needs:

- **Its IDs:** `items` and `properties` are paths relative to the MaRDMO
  package (`data/items.json`, `data/properties.json`).  An absolute path uses
  your own files instead; they need the same names as MaRDMO's files.
- **Its TeX checker:** formulas are checked with the TeX checker of the MaRDI
  Portal before the export (no credentials needed, but the RDMO server must
  reach the portal).  Another Wikibase's checker goes into
  `'tex_check'`, e.g.
  `'tex_check': 'https://wikibase.example.org/w/rest.php/math/v0/check/tex'`.
- **The namespace of its items,** if it indexes the MaRDI profiles on the
  items themselves: the dropdowns search by profile, and on the MaRDI Portal
  every item has a page of its own in the main namespace, where its profile
  is indexed.  Otherwise set `'profile_namespace'`, e.g.
  `'profile_namespace': 120`.

Wikidata needs no configuration; its endpoints are built into MaRDMO.

## Updating

Every [release](https://github.com/MaRDI4NFDI/MaRDMO-Plugin/releases) says in
its notes what to do when updating, e.g. `python manage.py migrate MaRDMO zero`
before updating from 0.8.0, or which questionnaire to import.  Skipping
versions means following the notes of each version in between.  From MaRDMO
0.6 or earlier, this includes the new option set providers of
[0.7.0](https://github.com/MaRDI4NFDI/MaRDMO-Plugin/releases/tag/v0.7.0): the
settings import MaRDMO's providers as a whole instead of listing them one by
one.  From 0.8.x to 0.9.0, run `python manage.py mardmo_lock` after importing the
questionnaire. It moves the QUDT IDs of the existing projects to the questions
that ask them now (one for quantities, one for quantity kinds; until then they
are neither shown nor exported, and `python manage.py check` warns,
`MaRDMO.W008`), and marks what the projects loaded from the MaRDI Portal as
locked (RDMO's `disabled`, [curating](concepts/curation.md#protection)). It can
run again at any time. Project files of earlier versions are moved when they
are imported.
