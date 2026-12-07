'''Real answers of Crossref and DataCite per type give a publication its class and description (#224).

One recorded answer per kind (``publication_types``): Zenodo's presentations
and posters are DataCite *Text* with their kind as resourceType (and BibTeX
"article", which the rule before #224 took for a scholarly article); software,
data sets, Crossref's data sets and peer reviews are not publications;
Zenodo's *Text: Other* is a publication without a class of its own (#275).
'''
import pytest

from MaRDMO.components.publication.entities import Publication
from MaRDMO.components.publication.types import not_publication
from MaRDMO.sources import citations

# (DOI, class or what it is instead, description without the DOI)
DATACITE = [
    ('10.5281/zenodo.6569901', 'presentation', 'presentation'),
    ('10.5281/zenodo.10137957', 'poster', 'poster'),
    ('10.5281/zenodo.8116370', ('Software', 'DataCite'), 'Software'),
    ('10.5281/zenodo.13910416', ('Dataset', 'DataCite'), 'Dataset'),
    ('10.5281/zenodo.10886138', 'publication', 'publication'),
]
CROSSREF = [
    ('10.1515/9780295804323-012', 'chapter', 'book chapter'),
    ('10.21125/iceri.2016.0535', 'conference paper', 'proceedings article'),
    ('10.21203/rs.3.rs-4840802/v1', 'scholarly article', 'scientific article preprint'),
    ('10.5962/bhl.title.55633', 'monograph', 'scholarly monograph'),
    ('10.17989/encsr964fec', ('dataset', 'Crossref'), 'dataset'),
    ('10.1177/15330338261465744/v2/review2', ('peer-review', 'Crossref'), 'peer-review'),
]


def check(publication, doi, expected, description):
    if isinstance(expected, tuple):
        assert not_publication(publication.entrytype) == expected
    else:
        assert publication.entrytype == expected
    assert publication.description.lower() == f'{description} (doi: {doi})'.lower()


@pytest.mark.parametrize('doi, expected, description', DATACITE, ids=[doi for doi, *_ in DATACITE])
def test_datacite(portal, doi, expected, description):
    portal('publication_types')
    check(Publication.from_datacite(citations.get_datacite_data(doi)), doi, expected, description)


@pytest.mark.parametrize('doi, expected, description', CROSSREF, ids=[doi for doi, *_ in CROSSREF])
def test_crossref(portal, doi, expected, description):
    portal('publication_types')
    check(Publication.from_crossref(citations.get_crossref_data(doi)), doi, expected, description)
