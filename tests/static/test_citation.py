'''The citation metadata (CITATION.cff): GitHub's "Cite this repository" and the Zenodo record of every release.

Zenodo takes the authors of a release from CITATION.cff; without it, it
took the contributors of the repository.  Validated in full by cffconvert
(not a test dependency); here the parts that must not drift.
'''
from importlib.metadata import metadata
from pathlib import Path

import yaml

CITATION = yaml.safe_load((Path(__file__).parents[2] / 'CITATION.cff').read_text(encoding='utf-8'))
CONCEPT_DOI = '10.5281/zenodo.13765510'


def test_the_required_fields():
    assert CITATION['cff-version'] == '1.2.0'
    assert CITATION['type'] == 'software'
    assert CITATION['title'] and CITATION['message'] and CITATION['abstract']


def test_the_authors():
    person, institution = CITATION['authors']
    assert (person['given-names'], person['family-names']) == ('Marco', 'Reidelbach')
    assert person['orcid'] == 'https://orcid.org/0000-0002-1919-1834'
    assert institution['name'] == 'Mathematical Research Data Initiative (MaRDI)'


def test_the_concept_doi_and_the_license_of_the_package():
    assert CITATION['doi'] == CONCEPT_DOI
    assert CITATION['identifiers'] == [{'type': 'doi', 'value': CONCEPT_DOI,
                                        'description': 'Concept DOI of all releases (Zenodo)'}]
    assert CITATION['license'] == metadata('MaRDMO')['License-Expression']


def test_no_version_that_would_have_to_follow_every_release():
    '''Zenodo takes the version from the release tag.'''
    assert 'version' not in CITATION and 'date-released' not in CITATION
