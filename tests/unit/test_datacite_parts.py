'''Authors and journals of DataCite records that are incomplete (#274).

Found by the paper check: repositories give a creator's name only in ``name``
("Family, Given"), Zenodo often the whole name in ``familyName``; DataCite
gives a journal's ISSN without its title.  Such authors got no name, such
journals stayed without one, and the export stopped with a message that named
no item.
'''
import copy
import json
from types import SimpleNamespace

import pytest

import MaRDMO.components.publication.utils as utils
from MaRDMO.components.publication.entities import Author, Journal, Publication
from MaRDMO.export.payload import DocumentationProblem, GeneratePayload


@pytest.mark.parametrize('creator, label', [
    ({'name': 'Spengler, Thomas', 'givenName': 'Thomas', 'familyName': 'Spengler'}, 'Thomas Spengler'),
    # Only "name", as "Family, Given"
    ({'name': 'Welham Ruiters, Maria Verena'}, 'Maria Verena Welham Ruiters'),
    # Only "name", as it is
    ({'name': 'Aneykutty Joseph'}, 'Aneykutty Joseph'),
    # Zenodo: the whole name in familyName
    ({'name': 'Каплін С. М.', 'nameType': 'Personal', 'familyName': 'Каплін С. М.'}, 'Каплін С. М.'),
    ({'familyName': 'Wangius'}, 'Wangius'),
    # More than one comma is not "Family, Given"
    ({'name': 'Smith, J., Jr.'}, 'Smith, J., Jr.'),
    ({'name': 'MaRDI Consortium', 'nameType': 'Organizational'}, None),
    ({'nameIdentifiers': []}, None),
])
def test_the_name_of_a_datacite_creator(creator, label):
    assert Author.from_datacite(creator).label == label


def response(attributes):
    '''DataCite's answer with *attributes*, as the parser receives it.'''
    body = {'data': {'attributes': attributes}}
    return SimpleNamespace(status_code=200, json=lambda: copy.deepcopy(body), text=json.dumps(body))


RECORD = {'doi': '10.1234/x', 'titles': [{'title': 'A paper'}], 'types': {'resourceTypeGeneral': 'JournalArticle'}}


def test_organizations_and_creators_without_name_are_no_authors():
    publication = Publication.from_datacite(response({**RECORD, 'creators': [
        {'name': 'Weber, Jim'}, {'name': 'MaRDI Consortium', 'nameType': 'Organizational'}, {'nameIdentifiers': []},
    ]}))
    assert [author.label for author in publication.authors] == ['Jim Weber']


@pytest.mark.parametrize('identifiers, issn', [
    ([{'relationType': 'IsPartOf', 'relatedIdentifierType': 'ISSN', 'relatedIdentifier': '2628-1724'}], '2628-1724'),
    ([{'relationType': 'IsPublishedIn', 'relatedIdentifierType': 'ISSN', 'relatedIdentifier': '2359-3164'}],
     '2359-3164'),
    # Not the first related identifier
    ([{'relationType': 'IsSupplementTo', 'relatedIdentifierType': 'DOI', 'relatedIdentifier': '10.1/y'},
      {'relationType': 'IsPartOf', 'relatedIdentifierType': 'ISSN', 'relatedIdentifier': '2628-1724'}], '2628-1724'),
    # The ISSN of a journal the publication is derived from, or identical to, is not its journal's
    ([{'relationType': 'IsDerivedFrom', 'relatedIdentifierType': 'ISSN', 'relatedIdentifier': '2311-1402'}], None),
    ([{'relationType': 'IsIdenticalTo', 'relatedIdentifierType': 'ISSN', 'relatedIdentifier': '2222-3045'}], None),
])
def test_the_issn_of_the_journal_a_publication_is_part_of(identifiers, issn):
    assert Journal.from_datacite(identifiers, [{}]).issn == issn


@pytest.fixture
def no_lookups(monkeypatch):
    '''The portal and Wikidata have no author or journal.'''
    monkeypatch.setattr(utils, 'additional_queries', lambda *args: None)


def test_a_journal_known_only_by_its_issn_is_left_out(no_lookups):
    publication = {'datacite': Publication.from_datacite(response({**RECORD, 'relatedIdentifiers': [
        {'relationType': 'IsPartOf', 'relatedIdentifierType': 'ISSN', 'relatedIdentifier': '2628-1724'}]}))}
    assert publication['datacite'].journal[0].issn == '2628-1724'
    utils._enrich(publication)
    assert publication['datacite'].journal == []


def test_a_journal_with_its_title_stays(no_lookups):
    publication = {'datacite': Publication.from_datacite(response({
        **RECORD,
        'relatedIdentifiers': [{'relationType': 'IsPartOf', 'relatedIdentifierType': 'ISSN',
                                'relatedIdentifier': '2628-1724'}],
        'relatedItems': [{'relationType': 'IsPublishedIn', 'relatedItemType': 'Journal',
                          'titles': [{'title': 'Journal of Examples'}]}],
    }))}
    utils._enrich(publication)
    assert [journal.label for journal in publication['datacite'].journal] == ['Journal of Examples']


@pytest.fixture
def payload():
    return GeneratePayload(url='https://portal.example.org', dependency={},
                           wikibase={'properties': {}, 'items': {}, 'relations': {}})


@pytest.mark.parametrize('item, message', [
    ({'ID': 'user:j1', 'Name': '', 'Description': '', 'issn': '2628-1724'},
     'A new item has no name (ISSN 2628-1724): every new item needs a name and a description'),
    ({'ID': 'user:a1', 'Name': '', 'Description': 'scientist (ORCID iD 0000-0002-1825-0097)',
      'orcid': '0000-0002-1825-0097'},
     'A new item has no name (ORCID iD 0000-0002-1825-0097, scientist (ORCID iD 0000-0002-1825-0097))'),
    ({'ID': 'user:x1', 'Name': '', 'Description': ''}, 'A new item has no name (user:x1)'),
    ({'ID': 'user:a2', 'Name': 'Jim Weber', 'Description': ''},
     'The new item "Jim Weber" has no description: every new item needs a name and a description'),
])
def test_the_export_names_an_item_without_name_or_description(payload, item, message):
    with pytest.raises(DocumentationProblem) as error:
        payload.get_item_key(item)
    assert message in str(error.value)


@pytest.mark.parametrize('item, page', [
    ({'firstPage': '12', 'lastPage': '20'}, '12-20'), ({'firstPage': '12'}, '12'), ({'lastPage': None, 'firstPage': None}, None),
    ({}, None)])
def test_pages_datacite_has_only_in_part(item, page):
    '''No lone hyphen where a page is missing (#462).'''
    assert Publication.from_datacite(response({**RECORD, 'relatedItems': [{'titles': [{'title': 'J'}], **item}]})).page == page
