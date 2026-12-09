'''The identifiers of a new publication: the one it was selected by, and those the sources add (#219).

They are its hidden reference answers.  The lookup adds those its sources
know of the publication itself, the most trusted source first; a zbMATH
document is looked up by its number, then by the DOI zbMATH knows.
'''
from types import SimpleNamespace

import pytest


def test_the_identifiers_the_user_selected_a_new_publication_by():
    from MaRDMO.components.publication.worker import typed_identifiers  # noqa: PLC0415
    assert typed_identifiers('doi', '10.1000/x') == {'DOI': '10.1000/x'}
    assert typed_identifiers('arxiv', '1803.07149') == {'DOI': '10.48550/arXiv.1803.07149', 'ARXIV': '1803.07149'}
    assert typed_identifiers('zbmath', '1406.35106') == {'ZBMATH_ZBL': '1406.35106'}
    assert typed_identifiers('zbmath', '7000289') == {'ZBMATH_DE': '7000289'}


def citation(**identifiers):
    from MaRDMO.core.config import get_options  # noqa: PLC0415
    from MaRDMO.components.publication.entities import Publication  # noqa: PLC0415
    options = get_options()
    return Publication(label='x', reference={index: [options[key], text]
                                             for index, (key, text) in enumerate(identifiers.items())})


def test_the_sources_add_identifiers_the_most_trusted_first_the_known_ones_stay():
    from MaRDMO.components.publication.worker import merged_identifiers  # noqa: PLC0415
    citations = {'crossref': citation(DOI='10.3842/sigma.2018.136'),
                 'zbmath': citation(DOI='10.3842/SIGMA.2018.136', ZBMATH_DE='7000289', ZBMATH_ZBL='1406.35106'),
                 'doi': None}
    assert merged_identifiers({'ZBMATH_DE': '7000289'}, citations) == {
        'DOI': '10.3842/sigma.2018.136', 'ZBMATH_DE': '7000289', 'ZBMATH_ZBL': '1406.35106'}
    assert merged_identifiers({'DOI': '10.3842/X'}, citations)['DOI'] == '10.3842/X'


@pytest.mark.parametrize('identifiers, looked_up', [
    ({'DOI': '10.1000/x', 'ZBMATH_DE': '1'}, ('doi', '10.1000/x')),
    ({'DOI': '10.48550/ARXIV.1803.07149'}, ('arxiv', '1803.07149')),
    ({'ARXIV': '1803.07149'}, ('arxiv', '1803.07149')),
    ({'ZBMATH_ZBL': '1406.35106', 'ZBMATH_DE': '7000289'}, ('zbmath', '7000289')),
    ({'ZBMATH_ZBL': '1406.35106'}, ('zbmath', '1406.35106')),
    ({}, None),
])
def test_what_a_publication_is_looked_up_by(identifiers, looked_up):
    from MaRDMO.components.publication.worker import lookup_identifier  # noqa: PLC0415
    assert lookup_identifier(citation(**identifiers).reference) == looked_up


@pytest.fixture
def zbmath(monkeypatch):
    '''zbMATH's document by number (given), the DOIs looked up the usual way.'''
    from django.core.cache import cache  # noqa: PLC0415
    from MaRDMO.components.publication import utils  # noqa: PLC0415
    cache.clear()
    found = {'dois': [], 'document': None}
    monkeypatch.setattr(utils, 'get_zbmath_document', lambda number: SimpleNamespace(
        status_code=200, json=lambda: {'result': found['document']}))
    monkeypatch.setattr(utils, 'get_citation', lambda doi: found['dois'].append(doi) or {'crossref': citation(DOI=doi)})
    monkeypatch.setattr(utils, '_enrich', lambda publication, doi=None: None)
    return found


def test_a_zbmath_document_with_doi_is_looked_up_by_its_doi_too(zbmath):
    from MaRDMO.components.publication.utils import zbmath_citation  # noqa: PLC0415
    zbmath['document'] = {'id': 7000289, 'identifier': '1406.35106', 'title': {'title': 'Fundamental solutions'},
                          'links': [{'type': 'doi', 'identifier': '10.3842/SIGMA.2018.136'},
                                    {'type': 'arxiv', 'identifier': '1803.07149'}]}
    citations = zbmath_citation('7000289')
    assert zbmath['dois'] == ['10.3842/SIGMA.2018.136']
    assert set(citations) == {'crossref', 'zbmath'} and citations['zbmath'].label == 'Fundamental solutions'


def test_a_zbmath_document_without_doi_is_zbmath_s_citation_only(zbmath):
    from MaRDMO.components.publication.utils import zbmath_citation  # noqa: PLC0415
    zbmath['document'] = {'id': 8236698, 'identifier': None, 'title': {'title': 'A new result'}, 'links': []}
    citations = zbmath_citation('8236698')
    assert zbmath['dois'] == [] and citations['zbmath'].label == 'A new result'
    assert [source for source, found in citations.items() if found] == ['zbmath']


def test_a_zbmath_number_zbmath_does_not_know_has_no_citation(zbmath):
    from MaRDMO.components.publication.utils import zbmath_citation  # noqa: PLC0415
    zbmath['document'] = {}
    assert zbmath_citation('1') == {}


def test_a_zbmath_document_without_title_is_a_citation(zbmath):
    from MaRDMO.components.publication.utils import zbmath_citation  # noqa: PLC0415
    zbmath['document'] = {'id': 3351793, 'identifier': '0222.14025', 'title': {'title': None}, 'links': []}
    citations = zbmath_citation('3351793')
    assert citations['zbmath'].label is None
    assert citations['zbmath'].description == 'scientific article (zbMATH DE number 3351793)'


def test_a_title_another_source_has_is_preferred_to_zbmath_without(zbmath):
    from MaRDMO.components.publication.utils import zbmath_citation  # noqa: PLC0415
    from MaRDMO.components.publication.worker import best_citation  # noqa: PLC0415
    zbmath['document'] = {'id': 3351793, 'identifier': '0222.14025', 'title': {'title': None},
                          'links': [{'type': 'doi', 'identifier': '10.1000/x'}]}
    citations = zbmath_citation('3351793')
    assert best_citation(citations).label == 'x' and 'zbmath' not in citations


@pytest.mark.parametrize('field', ['title', 'doi', 'everything'])
def test_zbmath_s_placeholder_for_a_text_it_may_not_show_is_no_text(field):
    from MaRDMO.components.publication.entities import ZBMATH_PLACEHOLDER, Publication  # noqa: PLC0415
    document = {'id': 1, 'identifier': '1406.35106', 'title': {'title': 'Fundamental solutions'},
                'links': [{'type': 'doi', 'identifier': '10.3842/SIGMA.2018.136'}]}
    if field == 'title':
        document['title']['title'] = ZBMATH_PLACEHOLDER
    elif field == 'doi':
        document['links'][0]['identifier'] = ZBMATH_PLACEHOLDER
    else:
        # DE 8248743: title, author name, language, pages all hidden; the author code is not
        document.update(identifier=None, title={'title': ZBMATH_PLACEHOLDER},
                        contributors={'authors': [{'name': ZBMATH_PLACEHOLDER, 'codes': ['nelsen.roger-b']}]},
                        language={'languages': [ZBMATH_PLACEHOLDER], 'addition': [None]},
                        source={'pages': ZBMATH_PLACEHOLDER, 'series': [{'title': 'Mathematics Magazine'}]})
    publication = Publication.from_zbmath(SimpleNamespace(json=lambda: {'result': document}))
    assert ZBMATH_PLACEHOLDER not in str(publication)
    if field == 'everything':
        assert publication.label is None and publication.language == []
        assert [(author.label, author.zbmath_id) for author in publication.authors] == [(None, 'nelsen.roger-b')]
    else:
        assert (publication.label is None) if field == 'title' else (len(publication.reference) == 2)
