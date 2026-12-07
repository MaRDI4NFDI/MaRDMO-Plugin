'''Labels and descriptions only in "mul" are read like English ones; the placeholders are no names (#272).

Wikidata gives many names (of people especially) only as the label of the
language "mul".  Every label and description lookup of the queries falls back
to it before the placeholders "No Label Provided!" / "No Description
Provided!"; wbgetentities asks with ``languagefallback``.  A placeholder is
never taken for an author's or a journal's name or description, and a
Wikidata item without a name is not exported.
'''
import re
from pathlib import Path

import pytest

import MaRDMO.sources.http as http
from MaRDMO.components.publication.entities import Author, Journal
from MaRDMO.core.values import NO_DESCRIPTION, NO_LABEL, provided
from MaRDMO.export.payload import DocumentationProblem, GeneratePayload
from MaRDMO.sources.wikibase import get_entities

PACKAGE = Path(__file__).parents[2] / 'MaRDMO'
QUERIES = sorted(PACKAGE.rglob('*.sparql'))
ENGLISH = re.compile(r"lang\(\?(\w+)\)\s*=\s*['\"]en['\"]", re.I)
# Lookups that stay English: aliases (posted as English ones), the class labels of the portal and
# the units of a data set's size, which are compared with MaRDMO's English ones
ENGLISH_ONLY = re.compile(r'alias|^label$|^size_unit$')


@pytest.mark.parametrize('path', QUERIES, ids=lambda path: str(path.relative_to(PACKAGE)))
def test_every_english_label_and_description_falls_back_to_mul(path):
    text = path.read_text(encoding='utf-8')
    for variable in ENGLISH.findall(text):
        if ENGLISH_ONLY.search(variable):
            continue
        assert re.search(r'COALESCE\([^;]*\?%s\b[^;]*?\?\w*mul\w*' % variable, text, re.I | re.S), variable


def test_the_placeholders_are_not_provided():
    assert [provided(text) for text in (NO_LABEL, NO_DESCRIPTION, '', None, 'Klaus Benndorf')] == [
        '', '', '', '', 'Klaus Benndorf']


def test_an_author_without_label_and_description_gets_no_placeholder_as_name():
    author = Author.from_query(f'wikidata:Q137318632 <|> {NO_LABEL} <|> {NO_DESCRIPTION} <|> '
                               f'0000-0002-0707-4083 <|>  <|> Q137318632')
    assert (author.id, author.label, author.description) == (
        'wikidata:Q137318632', '', 'scientist (ORCID iD 0000-0002-0707-4083)')


def test_a_journal_without_description_gets_its_issn_as_description():
    journal = Journal.from_query(f'wikidata:Q1 <|> Optica Pura y Aplicada <|> {NO_DESCRIPTION} <|> 0030-3917')
    assert (journal.label, journal.description) == ('Optica Pura y Aplicada', 'scientific journal (ISSN 0030-3917)')


class Answer:
    status_code = 200

    def json(self):
        return {'entities': {}}


class Session:
    def __init__(self):
        self.params = []

    def request(self, method, url, **kwargs):
        self.params.append(kwargs['params'])
        return Answer()


@pytest.mark.parametrize('props, fallback', [('labels|descriptions', True), ('claims|labels', True),
                                             ('aliases', False), ('claims', False)])
def test_wbgetentities_falls_back_to_mul_for_labels_and_descriptions(monkeypatch, props, fallback):
    session = Session()
    monkeypatch.setattr(http, 'http_session', lambda: session)
    get_entities('https://portal.example.org/w/api.php', ['Q1'], props, languages='en')
    assert ('languagefallback' in session.params[0]) == fallback


@pytest.mark.parametrize('name', [NO_LABEL, '', None])
def test_a_wikidata_item_without_a_name_is_not_exported(name):
    payload = GeneratePayload(url='https://portal.example.org', wikibase={'properties': {}}, dependency={})
    with pytest.raises(DocumentationProblem, match='Q137318632 has no English name'):
        payload.get_item_key({'ID': 'wikidata:Q137318632', 'Name': name, 'Description': 'scientist'})


def test_a_new_item_named_like_the_placeholder_is_not_exported():
    payload = GeneratePayload(url='https://portal.example.org', wikibase={'properties': {}}, dependency={})
    with pytest.raises(DocumentationProblem):
        payload.get_item_key({'ID': 'user:abc', 'Name': NO_LABEL, 'Description': 'scientist'})
