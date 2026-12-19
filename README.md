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

MaRDMO documents three kinds of mathematical research data in guided interviews and turns the answers into metadata that fits the MaRDI Knowledge Graph directly:

| Documentation | Scheme | What is recorded | Video |
|---|---|---|---|
| Mathematical models (full) | [MathModDB ontology](https://portal.mardi4nfdi.de/wiki/MathModDB) | model, formulas, computational tasks, quantities, research problems, academic disciplines, publications | [model documentation](https://www.youtube.com/watch?v=pe3FkC3DGDw) |
| Mathematical models (basic) | selected parts of the [MathModDB ontology](https://portal.mardi4nfdi.de/wiki/MathModDB) | model, formulas (described in words), computational tasks, research problems, publications | [basic model documentation](https://www.youtube.com/watch?v=Fi8W0s8E-x0) |
| Algorithms | [MathAlgoDB ontology](https://portal.mardi4nfdi.de/wiki/Service:6534228) | algorithm, algorithmic tasks, software, benchmarks, publications | [algorithm documentation](https://www.youtube.com/playlist?list=PLgoPZ7uPWbo-aC9pnVMYRZYM3iygBYWwn) |
| Interdisciplinary workflows | [MaRDI workflow scheme](https://portal.mardi4nfdi.de/wiki/MD_UseCases) | workflow, models, algorithms, methods, software, hardware, experimental equipment, data sets, publications | – |

Completed documentations in MaRDMO can be exported directly from RDMO to the MaRDI Knowledge Graph via the **Export to MaRDI Portal** button. This feature generates a concise summary of the documented model, algorithm, or workflow, and - after user authentication - submits the metadata to the MaRDI Knowledge Graph. This streamlines the publication process and ensures the documentation becomes immediately discoverable within the MaRDI ecosystem. 

In addition to documentation, MaRDMO provides a dedicated interview for searching existing workflows, algorithms, and models. Users can specify individual search parameters related to the underlying ontologies. The **Query MaRDI Portal** button will generate the corresponding SPARQL query based on the user input. The query results are displayed directly in RDMO, enabling researchers to discover and reuse existing knowledge - thus closing the knowledge transfer loop within the MaRDI ecosystem. A demo video shows the [search for a model](https://www.youtube.com/watch?v=hd3PrlPV3EA).
  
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
        ('mardmo-document', _('MaRDMO document (JSON)'), 'MaRDMO.documents.DocumentExport'),
        ]

# Import of a MaRDMO document (JSON) into an empty project ("Import values")
PROJECT_IMPORTS += [
        ('mardmo-document', _('MaRDMO document (JSON)'), 'MaRDMO.documents.DocumentImport'),
        ]
PROJECT_IMPORTS_LIST += ['mardmo-document']

# All option set providers of MaRDMO (the questionnaire's option sets name them by key)
OPTIONSET_PROVIDERS += MARDMO_OPTIONSET_PROVIDERS

# MaRDMO's scripts in the interview of MaRDMO projects: rendered formulas, dropdown layout, spinner, tabs made at once
MIDDLEWARE += ['MaRDMO.middleware.MaRDMOInterview']

```

The middleware adds MaRDMO's scripts to the interview of MaRDMO projects. An instance with an RDMO theme of its own can add them with the template tag `{% mardmo_interview_scripts project %}` in its interview template instead ([Configuration](https://mardi4nfdi.github.io/MaRDMO-Plugin/configuration/#interview-scripts-middleware-or-template-tag)).

In addition add the following urlpattern to `config/urls.py`:

```python
path('services/', include("MaRDMO.urls")),
```

MaRDMO has no database tables of its own, so it needs no `migrate`. `python manage.py check` reports what is missing (MaRDMO.W001–W003). When updating, follow the notes of the [release](https://github.com/MaRDI4NFDI/MaRDMO-Plugin/releases).

Thereby, the MaRDMO Plugin is installed: "Export to MaRDI Portal", "Query MaRDI Portal" and "MaRDMO document (JSON)" are added to the export menu of the project view, and "MaRDMO document (JSON)" to its "Import values".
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

Using another Wikibase than the MaRDI Portal (its IDs, TeX checker, namespace): see [Configuration](https://mardi4nfdi.github.io/MaRDMO-Plugin/configuration/#another-wikibase).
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
