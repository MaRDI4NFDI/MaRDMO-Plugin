<div align='center' style="margin-top: 50px; font-size: 14px; color: grey;">
  <img src="https://github.com/user-attachments/assets/98c92c58-9d31-41ca-a3ca-189bbfb92101" />
  <p>MaRDMO Logo by <a href="https://www.mardi4nfdi.de/about/mission" target="_blank" style="color: grey;">MaRDI</a>, licensed under <a href="https://creativecommons.org/licenses/by-nc-nd/4.0/" target="_blank" style="color: grey;">CC BY-NC-ND 4.0</a>.</p>
</div>

<p align="center">
  <a href="https://github.com/MaRDI4NFDI/MaRDMO-Plugin/actions/workflows/tests.yml?query=branch%3Amain"><img alt="Tests" src="https://img.shields.io/github/actions/workflow/status/MaRDI4NFDI/MaRDMO-Plugin/tests.yml?branch=main&label=tests"></a>
  <a href="https://github.com/MaRDI4NFDI/MaRDMO-Plugin/actions/workflows/e2e-local-wikibase.yml?query=event%3Aschedule"><img alt="e2e (nightly)" src="https://img.shields.io/github/actions/workflow/status/MaRDI4NFDI/MaRDMO-Plugin/e2e-local-wikibase.yml?event=schedule&label=e2e%20(nightly)"></a>
  <a href="https://github.com/MaRDI4NFDI/MaRDMO-Plugin/actions/workflows/live-check.yml?query=event%3Aschedule"><img alt="live check (nightly)" src="https://img.shields.io/github/actions/workflow/status/MaRDI4NFDI/MaRDMO-Plugin/live-check.yml?event=schedule&label=live%20check%20(nightly)"></a>
  <a href="https://mardi4nfdi.github.io/MaRDMO-Plugin/"><img alt="Documentation" src="https://img.shields.io/github/actions/workflow/status/MaRDI4NFDI/MaRDMO-Plugin/docs.yml?branch=main&label=docs"></a>
  <a href="https://github.com/MaRDI4NFDI/MaRDMO-Plugin/actions/workflows/tests.yml?query=branch%3Amain"><img alt="Coverage" src="https://img.shields.io/endpoint?url=https%3A%2F%2Fraw.githubusercontent.com%2FMaRDI4NFDI%2FMaRDMO-Plugin%2Fbadges%2Fcoverage.json&label=coverage"></a>
</p>
<p align="center">
  <a href="https://pypi.org/project/MaRDMO/"><img alt="PyPI" src="https://img.shields.io/pypi/v/MaRDMO"></a>
  <a href="https://pypi.org/project/MaRDMO/"><img alt="Python versions" src="https://img.shields.io/pypi/pyversions/MaRDMO"></a>
  <a href="https://rdmorganiser.github.io/"><img alt="RDMO 2.5.1 or later" src="https://img.shields.io/badge/RDMO-%E2%89%A5%202.5.1-blue"></a>
  <a href="https://github.com/MaRDI4NFDI/MaRDMO-Questionnaire/releases/latest"><img alt="MaRDMO-Questionnaire release" src="https://img.shields.io/github/v/release/MaRDI4NFDI/MaRDMO-Questionnaire?label=questionnaire"></a>
  <a href="https://github.com/MaRDI4NFDI/MaRDMO-Plugin/blob/main/LICENSE.md"><img alt="License" src="https://img.shields.io/github/license/MaRDI4NFDI/MaRDMO-Plugin"></a>
  <a href="https://github.com/astral-sh/ruff"><img alt="Ruff" src="https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json"></a>
  <a href="https://www.bestpractices.dev/projects/17940"><img alt="OpenSSF Best Practices" src="https://www.bestpractices.dev/projects/17940/badge"></a>
  <a href="https://www.bestpractices.dev/projects/17940"><img alt="OpenSSF Baseline" src="https://www.bestpractices.dev/projects/17940/baseline"></a>
</p>
<p align="center">
  <a href="https://github.com/MaRDI4NFDI/MaRDMO-Plugin/actions/workflows/codeql.yml?query=branch%3Amain"><img alt="CodeQL" src="https://img.shields.io/github/actions/workflow/status/MaRDI4NFDI/MaRDMO-Plugin/codeql.yml?branch=main&label=CodeQL"></a>
  <a href="https://scorecard.dev/viewer/?uri=github.com/MaRDI4NFDI/MaRDMO-Plugin"><img alt="OpenSSF Scorecard" src="https://api.scorecard.dev/projects/github.com/MaRDI4NFDI/MaRDMO-Plugin/badge"></a>
  <a href="https://fair-software.eu"><img alt="fair-software.eu" src="https://img.shields.io/badge/fair--software.eu-%E2%97%8F%20%20%E2%97%8F%20%20%E2%97%8F%20%20%E2%97%8F%20%20%E2%97%8B-yellow"></a>
</p>


# MaRDMO Plugin

This repository contains the MaRDMO Plugin for the [Research Datamanagement Organiser](https://rdmorganiser.github.io/) (RDMO) developed within the [Mathematical Research Data Initiative](https://www.mardi4nfdi.de/about/mission) (MaRDI). 

The plugin allows a standardized documentation of:

<ol>
  <li>Algorithms</li>
  <li>Interdisciplinary Workflows</li>
  <li>Mathematical Models</li>
</ol>

Model documentation in MaRDMO follows the [MathModDB ontology](https://portal.mardi4nfdi.de/wiki/MathModDB). Within the plugin, users can record a model, related formulas, computational tasks, quantities or quantity kinds, research problems, academic disciplines, and publications. These inputs are gathered in a guided interview, enabling MaRDMO to produce metadata that is directly compatible with the MaRDI Knowledge Graph. A demo video showing the documentation process for a mathematical model in MaRDMO is available [here](https://www.youtube.com/watch?v=pe3FkC3DGDw).

Workflow documentation follows a [standardized scheme](https://portal.mardi4nfdi.de/wiki/MD_UseCases) developed in MaRDI. Within the plugin, users can record a workflow, related models, algorithms, methods, software, hardware, experimental equipments, data sets, and publications. These inputs are gathered in a guided interview, enabling MaRDMO to produce metadata that is directly compatible with the MaRDI Knowledge Graph.

Algorithm documentation in MaRDMO follows the [MathAlgoDB ontology](https://portal.mardi4nfdi.de/wiki/Service:6534228). Within the plugin, users can record an algorithm, related algorithmic tasks, implementing software, benchmarks, and publications. These inputs are gathered in a guided interview, enabling MaRDMO to produce metadata that is directly compatible with the MaRDI Knowledge Graph. A demo video showing the documentation process for an algorithm in MaRDMO is available [here](https://www.youtube.com/playlist?list=PLgoPZ7uPWbo-aC9pnVMYRZYM3iygBYWwn).

Completed documentations in MaRDMO can be exported directly from RDMO to the MaRDI Knowledge Graph via the **Export to MaRDI Portal** button. This feature generates a concise summary of the documented model, algorithm, or workflow, and - after user authentication - submits the metadata to the MaRDI Knowledge Graph. This streamlines the publication process and ensures the documentation becomes immediately discoverable within the MaRDI ecosystem. 

In addition to documentation, MaRDMO provides a dedicated interview for searching existing workflows, algorithms, and models. Users can specify individual search parameters related to the underlying ontologies. The **Query MaRDI Portal** button will generate the corresponding SPARQL query based on the user input. The query results are displayed directly in RDMO, enabling researchers to discover and reuse existing knowledge - thus closing the knowledge transfer loop within the MaRDI ecosystem. A demo video showing the search of a model in MaRDMO is available [here](https://www.youtube.com/watch?v=hd3PrlPV3EA).
  
## MaRDMO Plugin Installation

<!-- --8<-- [start:requirements] -->
MaRDMO requires Python 3.10 or later and RDMO 2.5.1 or later, not RDMO 3 yet. Follow the installation / update instructions of [RDMO](https://rdmo.readthedocs.io/en/latest/installation) if required.

MaRDMO 0.8.x works with MaRDMO-Questionnaire 2.5.x: every release of the one with every release of the other.
<!-- --8<-- [end:requirements] -->

<!-- --8<-- [start:install] -->
Go to the `rdmo-app` directory of your RDMO installation. In the virtual environment of the RDMO installation install the MaRDMO Plugin:

```bash
pip install MaRDMO
```

To connect the MaRDMO Plugin with the RDMO installation add the following lines to `config/settings/local.py` (if not already present):

```python
from django.utils.translation import gettext_lazy as _
from MaRDMO.optionsets import OPTIONSET_PROVIDERS as MARDMO_OPTIONSET_PROVIDERS
```

```python
INSTALLED_APPS = ['MaRDMO'] + INSTALLED_APPS

PROJECT_EXPORTS += [
        ('wikibase', _('Export to MaRDI Portal'), 'MaRDMO.main.MaRDMOExportProvider'),
        ('wikibase-search', _('Query MaRDI Portal'), 'MaRDMO.main.MaRDMOQueryProvider'),
        ]

# All option set providers of MaRDMO (the questionnaire's option sets name them by key)
OPTIONSET_PROVIDERS += MARDMO_OPTIONSET_PROVIDERS

# MaRDMO's scripts in the interview of MaRDMO projects: rendered formulas, dropdown layout, spinner, tabs made at once
MIDDLEWARE += ['MaRDMO.middleware.MaRDMOInterview']

```

Without the `MIDDLEWARE` line the interview does not render formulas and symbols, and a filled dropdown shows its stored text (e.g. "Euler method (numerical method) [mardi]") instead of the layout of its option, no spinner shows while MaRDMO fills in the documentation, and RDMO asks for a name for every new tab (MaRDMO names the tab anyway); `python manage.py check` then warns (MaRDMO.W001). The middleware changes only the interview of projects of a MaRDMO catalog. Up to MaRDMO 0.6 the settings listed the providers one by one (`MaRDMO.model.providers.MathematicalModel` and so on); these classes no longer exist, so replace such a list by the import and the line `OPTIONSET_PROVIDERS += MARDMO_OPTIONSET_PROVIDERS` above. Providers of later MaRDMO versions then need no change of the settings.

If your instance has an RDMO theme of its own, its interview template can add MaRDMO's scripts instead of the middleware, in RDMO's block `extra_body` (`projects/project_interview.html` of the theme):

```django
{% extends 'projects/project_interview.html' %}
{% load mardmo_tags %}

{% block extra_body %}
    {{ block.super }}
    {% mardmo_interview_scripts project %}
{% endblock %}
```

The tag, too, adds the scripts only to the interview of projects of a MaRDMO catalog; the `MIDDLEWARE` line can then be left out, and `python manage.py check` finds the tag. With both, the middleware leaves a page that has the scripts already as it is.

In addition add the following urlpattern to `config/urls.py`:

```python
path('services/', include("MaRDMO.urls")),
```

MaRDMO has no tables of its own: what it loaded from the MaRDI Portal for a project is kept as answers of the project, for an attribute of the questionnaire that no question asks (`mardmo-baseline`, since MaRDMO 0.8.1 and MaRDMO-Questionnaire 2.5.1). Without it, MaRDMO works without recording what it loaded, and `python manage.py check` warns (MaRDMO.W003).

**Updating from MaRDMO 0.8.0:** 0.8.0 had two tables of its own. If you ran `python manage.py migrate` with it, remove them *before* updating:

```bash
python manage.py migrate MaRDMO zero
```

Forgotten? `python manage.py check` then warns (MaRDMO.W002) and says how to remove them by hand. They refer to RDMO's projects, so with them an RDMO instance without MaRDMO that shares the database could not delete such a project.

Thereby, the MaRDMO Plugin is installed and "Export to MaRDI Portal" and "Query MaRDI Portal" buttons are added in the project view.
<!-- --8<-- [end:install] -->

## MaRDI Portal and Wikidata Connections

<!-- --8<-- [start:connection] -->
Add the following lines to `config/settings/local.py` to connect MaRDMO with the individual databases.

```python
MARDMO_PROVIDER = {
    'mardi': {
        'items': 'data/items.json',
        'properties': 'data/properties.json',
        'api': 'https://portal.mardi4nfdi.de/w/api.php',
        'sparql': 'https://query.portal.mardi4nfdi.de/sparql',
        'uri': 'https://portal.mardi4nfdi.de',
        'entity_uri': 'http://portal.mardi4nfdi.de',
        'oauth2_client_id': '',
        'oauth2_client_secret': '',
    }
}
``` 
Contact the MaRDI consortium for the individual credentials. Wikidata needs no configuration; its endpoints are built into MaRDMO.

`items` and `properties` are paths relative to the MaRDMO package. An absolute path uses your own files instead, e.g. the IDs of another Wikibase; they need the same names as MaRDMO's files.

Formulas entered in the questionnaires are checked with the TeX checker of the MaRDI Portal before the export, so the RDMO server needs to be able to reach the MaRDI Portal. No credentials are needed for this check. Another Wikibase's TeX checker can be used instead, with its address in `MARDMO_PROVIDER['mardi']`, e.g. `'tex_check': 'https://wikibase.example.org/w/rest.php/math/v0/check/tex'`.

The dropdowns search the MaRDI Portal by the MaRDI profiles of their items. On the MaRDI Portal every item has a page of its own in the main namespace, where its profile is indexed. A Wikibase that indexes the profile on the items themselves needs the namespace of its items in `MARDMO_PROVIDER['mardi']`, e.g. `'profile_namespace': 120`.
<!-- --8<-- [end:connection] -->

## MaRDMO-Questionnaire        

<!-- --8<-- [start:questionnaire] -->
The MaRDMO Plugin requires the [MaRDMO-Questionnaire](https://github.com/MaRDI4NFDI/MaRDMO-Questionnaire), download its latest 2.5.x release [![Latest Release](https://img.shields.io/github/v/release/MaRDI4NFDI/MaRDMO-Questionnaire)](https://github.com/MaRDI4NFDI/MaRDMO-Questionnaire/releases/latest).

Integrate the MaRDMO Questionnaire into your RDMO instance through the user interface of your RDMO instance (`Management -> Import -> attributes.xml/optionsets.xml/conditions.xml/catalogs.xml`) or via 

```bash
python manage.py import /path/to/MaRDMO-Questionnaire/catalog/attributes.xml
python manage.py import /path/to/MaRDMO-Questionnaire/catalog/optionsets.xml
python manage.py import /path/to/MaRDMO-Questionnaire/catalog/conditions.xml
python manage.py import /path/to/MaRDMO-Questionnaire/catalog/mardmo-search-catalog.xml
python manage.py import /path/to/MaRDMO-Questionnaire/catalog/mardmo-model-catalog.xml
python manage.py import /path/to/MaRDMO-Questionnaire/catalog/mardmo-model-basics-catalog.xml
python manage.py import /path/to/MaRDMO-Questionnaire/catalog/mardmo-interdisciplinary-workflow-catalog.xml
python manage.py import /path/to/MaRDMO-Questionnaire/catalog/mardmo-algorithm-catalog.xml
```
<!-- --8<-- [end:questionnaire] -->

## Usage of MaRDMO Plugin

Once the MaRDMO Plugin is set up, the Questionnaires can be used to document and query interdisciplinary workflows, mathematical models, and algorithms. Therefore, select "Create New Project" in RDMO, choose a proper project name (for interdisciplinary workflow the project name will the workflow name), assign one of the MaRDMO Catalogs and select "Create Project". The project is created. Choose "Answer Questions" to start the Interview. Once the Interview is completed, return to the Project Page. On the right hand side in the "Export" section the "Export to MaRDI Portal" and "Query MaRDI Portal" buttons are located to process and subsequently export the completed Questionnaires or query the MaRDI Portal.

## Contributing

Bug reports, ideas and pull requests are welcome: see [`CONTRIBUTING.md`](CONTRIBUTING.md) for how to report a bug, suggest an enhancement or contribute a change, and [`SECURITY.md`](SECURITY.md) for security problems.

## Citation

Please cite the MaRDMO Plugin with its Zenodo DOI [10.5281/zenodo.13765510](https://doi.org/10.5281/zenodo.13765510), which always points to the latest release; the citation metadata are in [`CITATION.cff`](CITATION.cff) (GitHub: "Cite this repository").
