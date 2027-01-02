# How to Use MaRDMO in Your Own Template

This guide is for administrators of an RDMO instance who want parts of MaRDMO
in a template of their own, e.g. a data management plan or a software
management plan.  Two parts are ready for it (beta: the setting may still
change):

- **Search for items:** the user searches software, data sets, algorithms,
  models and so on in the MaRDI Portal; ID, name, description, type and link of
  the picked item are filled in.
- **Publications:** the user enters a DOI or another identifier; title,
  authors, journal and so on are filled in.  The publication need not be on the
  MaRDI Portal.

You need neither MaRDMO's questionnaires nor credentials for the MaRDI Portal,
no `migrate` and no background worker.

The example is a software management plan with one page for each part.
Replace `https://example.org/terms` with the URI prefix of your template.

## 1. Install MaRDMO

You need MaRDMO 0.9.0 or later, and RDMO 3.  Install it in the virtual environment of RDMO:

```bash
pip install MaRDMO
```

Add it to `config/settings/local.py`:

```python
INSTALLED_APPS = ['MaRDMO'] + INSTALLED_APPS
```

That is all of the [installation](../../index.md#installation) these parts
need.  The rest (exports, imports, middleware, URLs) is for MaRDMO's own
questionnaires.

The RDMO server must reach these addresses:

| For | Addresses |
|---|---|
| items | `portal.mardi4nfdi.de` |
| publications, also | `api.crossref.org`, `api.datacite.org`, `api.zbmath.org`, `citation.doi.org`, `pub.orcid.org` |

## 2. Say what is searched and filled in

Add to `config/settings/local.py`:

```python
OPTIONSET_PROVIDERS['PortalSoftware'] = 'MaRDMO.providers.ComponentProvider'
OPTIONSET_PROVIDERS['PaperLookup'] = 'MaRDMO.providers.ComponentProvider'

DOMAIN = 'https://example.org/terms/domain'
MARDMO_COMPONENTS = {
    'PortalSoftware': {
        'search': ['software'],
        'fill': {
            'label':       f'{DOMAIN}/software/name',
            'description': f'{DOMAIN}/software/description',
            'link':        f'{DOMAIN}/software/url',
        },
    },
    'PaperLookup': {
        'search': ['publication'],
        'fill': {
            'title':   f'{DOMAIN}/paper/title',
            'author':  f'{DOMAIN}/paper/author',
            'orcid':   f'{DOMAIN}/paper/orcid',
            'journal': f'{DOMAIN}/paper/journal',
            'volume':  f'{DOMAIN}/paper/volume',
            'issue':   f'{DOMAIN}/paper/issue',
            'pages':   f'{DOMAIN}/paper/pages',
            'year':    f'{DOMAIN}/paper/year',
        },
    },
}
```

- `PortalSoftware` and `PaperLookup` are names you choose.  Each must be the
  same in both settings.
- `search` lists what can be found.  Several item types can be searched at
  once, e.g. `['software', 'algorithm']`; `publication` always has an entry of
  its own.
- `fill` says which answer goes to which attribute.  Leave out what your
  template does not ask for.

All item types and fields:
[Configuration](../../configuration.md#search-in-your-own-template).
Restart RDMO after a change.

## 3. Create the option sets

In the management of RDMO, create one option set for each name, without options
of its own ([how to](../rdmo/add-optionset.md)):

| Option set | Provider |
|---|---|
| `https://example.org/terms/options/portal-software` | `PortalSoftware` |
| `https://example.org/terms/options/paper-lookup` | `PaperLookup` |

## 4. Create the questions

Each part needs a search question and the questions that are filled in, **all in
the same page or in the same block** ([how to](../rdmo/add-question.md)).

**The search question**

| | Software | Publication |
|---|---|---|
| Attribute | one of its own, e.g. `software/search` | one of its own, e.g. `paper/search` |
| Option set | `portal-software` | `paper-lookup` |
| Widget type | Select drop-down | Select drop-down |
| Value type | Text | Text |
| Is collection | no | no |

With *Select drop-down (free)* the user can also enter a text that is not
found.

**The filled questions** have the attributes of `fill` and the widget type
*Text* or *Textarea*.  *Is collection* is switched on for the lists of a
publication, and off for everything else:

| Question | Is collection |
|---|---|
| name, description, link; title, volume, issue, pages, year | no |
| authors, ORCID iDs, journal, ISSN | **yes** |

Authors and ORCID iDs are in the same order.  An author without an ORCID iD has
an empty answer there.

**More than one software or paper:** make the page or the block a collection,
not the search question.  Each tab or block then has its own search and its own
answers.

**Help text:** the search for publications finds nothing by title, so tell the
user what to enter, for example:

> Enter the identifier of the publication with its prefix, e.g.
> `doi:10.1000/xyz123`, `arxiv:2301.01234`, `zbmath:1406.35106` or
> `zenodo:10720944`.

## 5. Check

```bash
python manage.py check
```

`MaRDMO.W007` names what does not fit, for example a filled question on another
page, or a list whose question takes only one answer.  No message means that
setting and template fit together.

Then try it in a new project:

1. Type `python` in the software search and pick an item.
2. Type `doi:10.1007/BF01386390` in the publication search and pick the
   publication.  The title *A note on two problems in connexion with graphs* is
   filled in, with *Numerische Mathematik*, volume 1, issue 1, pages 269-271,
   1959.

## If something does not work

| What you see | Reason |
|---|---|
| The dropdown stays empty | the option set has no provider, or its name is missing in one of the two settings; RDMO was not restarted |
| The dropdown for publications stays empty | the prefix is missing (`doi:`), or a title was entered |
| The dropdown works, nothing is filled in | run `python manage.py check`; most often the questions are not in the same page or block |
| The identifier is offered, but no title comes | no citation service knows it or answered within 10 seconds; pick it again later, and check that the server reaches the addresses above |
| Only some projects have the search | `sites` limits it to the sites it names |

## What to know before you use it

- Picking another item or publication overwrites the filled answers, also
  edited ones.  Clearing the search deletes them.
- The answers are normal answers of your template: they are in its views and
  exports, and stay when you remove MaRDMO.
- Nothing is written to the MaRDI Portal.
