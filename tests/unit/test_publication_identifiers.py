'''A publication is selected by its DOI, arXiv ID or zbMATH number (#219).

What the user types after the prefix is cleaned up as the MaRDI Portal has
the identifier (links, ``arXiv:``, versions, ``Zbl``, leading zeros
dropped), then checked; an arXiv DOI is the arXiv ID.
'''
from types import SimpleNamespace

import pytest
from rest_framework.exceptions import ValidationError

from MaRDMO.components.validators import identifier_problem, validate_publication_id
from MaRDMO.core.ids import (
    arxiv_doi,
    arxiv_id_of_doi,
    is_arxiv_link,
    new_publication,
    new_publication_id,
    publication_identifier,
    zbmath_kind,
)


@pytest.mark.parametrize('typed, identifier', [
    ('doi:10.1007/BF01386390', ('doi', '10.1007/BF01386390')),
    ('arxiv:2301.01234', ('arxiv', '2301.01234')),
    ('  ArXiv: 2301.01234 ', ('arxiv', '2301.01234')),
    ('arxiv:arXiv:2301.01234', ('arxiv', '2301.01234')),
    ('arxiv:2301.01234v3', ('arxiv', '2301.01234')),
    ('arxiv:https://arxiv.org/abs/2301.01234v2', ('arxiv', '2301.01234')),
    ('arxiv:https://arxiv.org/pdf/2301.01234v2.pdf', ('arxiv', '2301.01234')),
    ('arxiv:arxiv.org/abs/1412.5250', ('arxiv', '1412.5250')),
    ('arxiv:quant-ph/0108075', ('arxiv', 'quant-ph/0108075')),
    # The subject class is not part of an old identifier
    ('arxiv:math.GT/0309136v1', ('arxiv', 'math/0309136')),
    # An arXiv DOI is the arXiv ID: the same publication
    ('doi:10.48550/arXiv.2301.01234', ('arxiv', '2301.01234')),
    ('doi:https://doi.org/10.48550/ARXIV.1803.07149', ('arxiv', '1803.07149')),
    ('zbmath:1406.35106', ('zbmath', '1406.35106')),
    ('zbmath:Zbl 1406.35106', ('zbmath', '1406.35106')),
    ('zbmath:JFM 31.0068.03', ('zbmath', '31.0068.03')),
    ('zbmath:https://zbmath.org/?q=an:1406.35106', ('zbmath', '1406.35106')),
    ('zbmath:zbmath.org/1406.35106', ('zbmath', '1406.35106')),
    ('ZBMATH: 7000289', ('zbmath', '7000289')),
    # zbMATH shows a document without Zbl number with its DE number and zeros
    ('zbmath:Zbl 08060438', ('zbmath', '8060438')),
    # A Zenodo record is its DOI (#225); from a link or its DOI too
    ('zenodo:10720944', ('doi', '10.5281/zenodo.10720944')),
    ('Zenodo: 10720944 ', ('doi', '10.5281/zenodo.10720944')),
    ('zenodo:https://zenodo.org/records/10720944', ('doi', '10.5281/zenodo.10720944')),
    ('zenodo:zenodo.org/record/10720944/', ('doi', '10.5281/zenodo.10720944')),
    ('zenodo:https://zenodo.org/doi/10.5281/zenodo.10720944', ('doi', '10.5281/zenodo.10720944')),
    ('zenodo:10.5281/zenodo.10720944', ('doi', '10.5281/zenodo.10720944')),
    ('zenodo:poster', ('zenodo', 'poster')),
    ('arxiv:', ('arxiv', '')),
    ('2301.01234', None),
    ('biorxiv:10.1101/2020.01.01.000001', None),
    ('A note on two problems in connexion with graphs', None),
])
def test_the_identifier_of_what_is_typed(typed, identifier):
    assert publication_identifier(typed) == identifier


def test_arxiv_ids_and_their_dois():
    assert arxiv_doi('quant-ph/0108075') == '10.48550/arXiv.quant-ph/0108075'
    assert arxiv_id_of_doi('10.48550/ARXIV.1803.07149') == '1803.07149'
    assert arxiv_id_of_doi('10.3842/SIGMA.2018.136') is None


@pytest.mark.parametrize('number, kind', [('1406.35106', 'zbl'), ('31.0068.03', 'zbl'), ('7000289', 'de')])
def test_a_zbmath_number_with_a_dot_is_a_zbl_number(number, kind):
    assert zbmath_kind(number) == kind


@pytest.mark.parametrize('scheme, identifier', [('doi', '10.1000/x:y'), ('arxiv', 'math/0601001'),
                                                ('zbmath', '1406.35106')])
def test_the_option_of_a_new_publication_keeps_its_identifier(scheme, identifier):
    assert new_publication(new_publication_id(scheme, identifier)) == (scheme, identifier)


@pytest.mark.parametrize('external_id', ['not found', 'user:1', 'mardi:Q1', 'new:biorxiv:1', 'new:doi'])
def test_other_ids_are_no_new_publications(external_id):
    assert new_publication(external_id) is None


@pytest.mark.parametrize('scheme, identifier, problem', [
    ('arxiv', '2301.01234', None),
    ('arxiv', '0704.0001', None),
    ('arxiv', 'math/0601001', None),
    ('arxiv', 'math-ph/0601001', None),
    ('arxiv', '2301.123', 'arXiv ID must have the form'),
    ('arxiv', '2301.01234.5', 'arXiv ID must have the form'),
    ('arxiv', 'www.arxiv.com/2301.01234', 'not the link'),
    ('arxiv', '', 'arXiv ID must have the form'),
    ('zbmath', '1406.35106', None),
    ('zbmath', '31.0068.03', None),
    ('zbmath', '7000289', None),
    ('zbmath', '900039260', None),
    ('zbmath', '1332.6005', 'zbMATH number must be'),
    # Another kind of identifier after the prefix: which prefix to type instead (#276)
    ('zbmath', 'arXiv:2607.28872', 'This is an arXiv ID: type arxiv:2607.28872 instead'),
    ('zbmath', 'arXiv:foo', 'zbMATH number must be'),
    ('zbmath', '10.1007/s00222-021-01055-7', 'This is a DOI: type doi:10.1007/s00222-021-01055-7 instead'),
    ('zbmath', 'doi:10.1007/x', 'This is a DOI: type doi:10.1007/x instead'),
    ('doi', 'arXiv:2103.01068', 'This is an arXiv ID: type arxiv:2103.01068 instead'),
    ('doi', 'https://arxiv.org/abs/2103.01068v2', 'This is an arXiv ID: type arxiv:2103.01068 instead'),
    # "arxiv.org/" elsewhere than at the start is no arXiv link (CodeQL py/incomplete-url-substring-sanitization)
    ('doi', 'https://example.org/arxiv.org/abs/2103.01068', 'not the link'),
    ('doi', 'Zbl 1406.35106', 'This is a zbMATH number: type zbmath:1406.35106 instead'),
    ('doi', 'https://zbmath.org/?q=an:1406.35106', 'This is a zbMATH number: type zbmath:1406.35106 instead'),
    ('arxiv', '10.1007/abc', 'This is a DOI: type doi:10.1007/abc instead'),
    ('arxiv', 'Zbl 1406.35106', 'This is a zbMATH number: type zbmath:1406.35106 instead'),
    ('zenodo', '10.1007/abc', 'This is a DOI: type doi:10.1007/abc instead'),
    # A bare number may be a Zbl number or an arXiv ID: only the form of the prefix typed
    ('doi', '2103.01068', 'DOI must have the form'),
    ('zbmath', '0', 'zbMATH number must be'),
    ('zbmath', '1234567890', 'zbMATH number must be'),
    ('doi', '10.1000/xyz123', None),
    ('doi', '11.1000/x', 'DOI must have the form'),
    ('zenodo', '10720944', None),
    ('zenodo', 'poster', 'Zenodo record ID must be a number'),
    ('zenodo', '', 'Zenodo record ID must be a number'),
])
def test_what_is_wrong_with_an_identifier(scheme, identifier, problem):
    found = identifier_problem(scheme, identifier)
    assert (found is None) if problem is None else (problem in found)


@pytest.mark.parametrize('text, refused', [
    ('arxiv:2301.01234', None),
    ('zbmath:7000289', None),
    ('doi:10.1000/xyz123', None),
    ('arxiv:2301.123', 'Invalid arXiv ID: arXiv ID must have the form'),
    ('zbmath:1332.6005', 'Invalid zbMATH number: zbMATH number must be'),
    ('doi:11.1000/x', 'Invalid DOI: DOI must have the form'),
    ('zbmath:', 'Invalid zbMATH number'),
    ('zenodo:10720944', None),
    ('zenodo:poster', 'Invalid Zenodo record ID: Zenodo record ID must be a number'),
    # zbMATH shows a preprint record with its arXiv ID where the Zbl number would be (#276)
    ('zbmath:Zbl arXiv:2103.01068', 'Invalid zbMATH number: This is an arXiv ID: type arxiv:2103.01068 instead'),
    ('zbmath:https://zbmath.org/?q=an:arXiv:2103.01068',
     'Invalid zbMATH number: This is an arXiv ID: type arxiv:2103.01068 instead'),
    # A publication of the MaRDI Portal or Wikidata: its label
    ('A note on two problems in connexion with graphs (scientific article)', None),
])
def test_saving_a_publication_with_an_invalid_identifier_is_refused(text, refused):
    instance = SimpleNamespace(text=text)
    if refused is None:
        validate_publication_id(instance)
        return
    with pytest.raises(ValidationError) as error:
        validate_publication_id(instance)
    assert refused in str(error.value.detail)


@pytest.mark.parametrize('text, link', [
    ('https://arxiv.org/abs/2301.01234v2', True), ('arxiv.org/pdf/2301.01234', True),
    ('http://export.arxiv.org/abs/math/0601001', True), ('https://example.org/arxiv.org/abs/2301.01234', False),
    ('https://arxiv.org.example.org/abs/2301.01234', False), ('arXiv:2301.01234', False), ('', False),
])
def test_an_arxiv_link_starts_with_arxiv(text, link):
    assert is_arxiv_link(text) is link
