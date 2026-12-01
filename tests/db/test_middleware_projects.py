'''Only the interview of a project of a MaRDMO catalog gets MaRDMO's scripts (MaRDMO.middleware).'''
from rdmo.questions.models import Catalog

from MaRDMO.middleware import mardmo_catalog


def test_a_project_of_a_mardmo_catalog_gets_the_scripts(project):
    assert mardmo_catalog(project('mardmo-model-catalog').pk) == 'mardmo-model-catalog'
    assert mardmo_catalog(project('mardmo-search-catalog').pk) == 'mardmo-search-catalog'


def test_a_project_of_another_catalog_does_not(project):
    other = project('mardmo-model-catalog')
    other.catalog = Catalog.objects.create(uri_prefix='https://example.org', uri_path='another-catalog')
    other.save()
    assert mardmo_catalog(other.pk) is None


def test_no_project_no_scripts(db):
    assert mardmo_catalog(None) is None and mardmo_catalog(987654) is None
