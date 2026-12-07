'''"No citation found" names the sources that did not answer (#277).

Found by the paper check: while DataCite was down, 27 publications got "No
citation found …: check the DOI", although the DOIs were right.  The lookup
remembers which sources did not answer, and the check says so.
'''
from types import SimpleNamespace

import pytest
import requests
from django.core.cache import cache

from MaRDMO.components.publication.utils import answered, note_unanswered, unanswered_sources
from MaRDMO.export.checks import _no_citation_message


@pytest.fixture(autouse=True)
def empty_cache():
    cache.clear()
    yield
    cache.clear()


@pytest.mark.parametrize('response, expected', [
    (SimpleNamespace(status_code=200), True),
    (SimpleNamespace(status_code=404), True),
    # The sources' functions give an error status as the caught HTTPError
    (requests.exceptions.HTTPError('404', response=SimpleNamespace(status_code=404)), True),
    (requests.exceptions.HTTPError('502', response=SimpleNamespace(status_code=502)), False),
    (SimpleNamespace(status_code=429), False),
    (SimpleNamespace(status_code=503), False),
    (requests.exceptions.ConnectionError('down'), False),
    (None, False),
])
def test_what_counts_as_an_answer(response, expected):
    assert answered(response) is expected


def test_the_record_is_per_identifier_in_any_case():
    note_unanswered('doi', '10.48620/84999', ['doi', 'datacite'])
    assert unanswered_sources('doi', '10.48620/84999') == ['datacite', 'doi']
    assert unanswered_sources('DOI', '10.48620/84999'.upper()) == ['datacite', 'doi']
    assert unanswered_sources('doi', '10.48620/92721') is None


def test_sources_that_did_not_answer_are_named():
    note_unanswered('doi', '10.48620/84999', ['datacite', 'doi'])
    assert _no_citation_message('doi', '10.48620/84999') == (
        'No citation found for the DOI 10.48620/84999: DataCite, doi.org did not answer. '
        'Open the preview again later')


def test_if_all_answered_no_source_knows_it():
    note_unanswered('zbmath', '7000289', [])
    assert _no_citation_message('zbmath', '7000289') == (
        'No source knows the zbMATH number 7000289: check the zbMATH number')


def test_without_a_record_both_are_left_open():
    assert _no_citation_message('arxiv', '1803.07149') == (
        'No citation found for the arXiv ID 1803.07149: check the arXiv ID, or open the preview again later')
