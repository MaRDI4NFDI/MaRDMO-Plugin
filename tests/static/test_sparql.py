'''The SPARQL templates: their placeholders are known and they parse.

The templates are filled with str.format: numbered placeholders take the
values (item IDs, DOIs), named ones the IDs from data/items.json and
data/properties.json (see handler_base.py).  The DOI lookup on Wikidata has
three more (#228): the DOI, the address of the scholarly graph, and the
pattern of the article (doi_article_wikidata.sparql, a fragment that is
inserted twice).  The prefixes (wd:, wdt:, ...) are predefined by the query
services, so they are declared here.
'''
import json
import re
import string
from pathlib import Path

import pytest
from rdflib.plugins.sparql.parser import parseQuery

PACKAGE = Path(__file__).parents[2] / 'MaRDMO'
QUERIES = sorted(PACKAGE.glob('**/*.sparql'))
# Parts of a query, not queries: inserted into another template
FRAGMENTS = {'doi_article_wikidata.sparql'}
# The named placeholders of the DOI lookup on Wikidata, besides IDs (#228)
LOOKUP = {'doi', 'scholarly', 'article'}


def load(name):
    with open(PACKAGE / 'data' / name, encoding='utf-8') as file:
        return json.load(file)


def placeholders(text):
    return [name for _, name, _, _ in string.Formatter().parse(text) if name is not None]


def fill_values(text):
    '''*text* with every placeholder filled with something valid at its place.'''
    parts = []
    for literal, name, _, _ in string.Formatter().parse(text):
        parts.append(literal)
        if name is None:
            continue
        before = ''.join(parts)[-1:]
        if name == 'doi':        # ?idraw wdt:P356 {doi}.
            parts.append('"10.1000/x"')
        elif name == 'scholarly':  # SERVICE <{scholarly}>
            parts.append('https://example.org/sparql')
        elif name == 'article':  # the pattern of doi_article_wikidata.sparql
            parts.append(fill_values((PACKAGE / 'components/publication/queries/doi_article_wikidata.sparql')
                                     .read_text(encoding='utf-8')))
        elif before == ':':      # wd:{0}, wdt:{instance of}
            parts.append('X1')
        elif before == '"':    # "{0}"
            parts.append('x')
        else:                  # VALUES ?id {{{0}}}
            parts.append('wd:Q1')
    return ''.join(parts)


def fill(text):
    '''Fill every placeholder with something valid at its place, and declare the prefixes.'''
    query = fill_values(text)
    prefixes = sorted(set(re.findall(r'(?<![\w<"/])([A-Za-z][\w-]*):(?!//)', query)))
    declarations = ''.join(f'PREFIX {prefix}: <https://example.org/{prefix}/>\n' for prefix in prefixes)
    return declarations + query


@pytest.mark.parametrize('path', QUERIES, ids=lambda p: str(p.relative_to(PACKAGE)))
def test_named_placeholders_are_known_ids(path):
    known = load('items.json').keys() | load('properties.json').keys()
    names = {name for name in placeholders(path.read_text(encoding='utf-8')) if name and not name.isdigit()}
    assert sorted(names - known - LOOKUP) == []


@pytest.mark.parametrize('path', QUERIES, ids=lambda p: str(p.relative_to(PACKAGE)))
def test_query_parses(path):
    text = path.read_text(encoding='utf-8')
    if path.name in FRAGMENTS:
        text = f'SELECT * WHERE {{{{\n{text}\n}}}}'
    parseQuery(fill(text))


def test_the_authors_of_a_wikidata_article_are_looked_up_by_its_doi():
    '''Each part of the UNION names the DOI: else the service reads the authors of all publications, 18 s (#458).'''
    text = (PACKAGE / 'components/publication/queries/doi_article_wikidata.sparql').read_text(encoding='utf-8')
    parts = re.findall(r'\{\{ (.*?) \?idraw p:(P\d+) \?authorstatement\.', text)
    assert parts == [('?idraw wdt:P356 {doi}.', 'P50'), ('?idraw wdt:P356 {doi}.', 'P2093')]
