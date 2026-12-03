'''MaRDMO against a local MaRDI Wikibase: the setup works for the export, the search, the fill-in and the TeX check (#242).

The first end-to-end tests: a new publication is created as the export
creates items (the REST API with the OAuth 2 token, Upload.post_data), then
found by MaRDMO's own functions, as the dropdowns, the duplicate check and
the selection find portal items: by its DOI (haswbstatement), by its label
(wbsearchentities), by its class (SPARQL with bare wd:/wdt:).
'''
import json
import time

import pytest

from MaRDMO.components import tex_check
from MaRDMO.components.publication.classes import publication_entrytypes
from MaRDMO.core.config import get_items, get_properties, get_url
from MaRDMO.export.payload.bodies import build_statement, items_url, statement_url
from MaRDMO.export.upload import Upload
from MaRDMO.sources.portal import find_publications_by_identifiers
from MaRDMO.sources.wikibase import query_api

from .conftest import eventually


def test_mardmo_has_the_local_vocabulary(out):
    local = json.loads((out / 'items_local.json').read_text())
    assert get_items()['scholarly article'] == local['scholarly article']
    assert get_url('mardi', 'api') == 'http://localhost:8080/w/api.php'


@pytest.fixture(scope='module')
def publication(headers):
    '''A new publication, created as the export does: ``(QID, label, DOI)``.'''
    items, properties = get_items(), get_properties()
    doi = f'10.9999/mardmo.e2e.{int(time.time())}'
    label = f'MaRDMO end-to-end test {doi}'
    url = get_url('mardi', 'uri')
    jsons = {
        'Item0000000001': {
            'id': '', 'url': items_url(url),
            'payload': {'item': {
                'labels': {'en': label}, 'descriptions': {'en': f'scientific article (doi: {doi})'},
                'statements': {
                    properties['instance of']: [{
                        'property': {'id': properties['instance of'], 'data_type': 'wikibase-item'},
                        'value': {'type': 'value', 'content': items['scholarly article']}}],
                    properties['DOI']: [{
                        'property': {'id': properties['DOI'], 'data_type': 'external-id'},
                        'value': {'type': 'value', 'content': doi}}],
                }}},
        },
        # A statement added afterwards, as the export adds statements to existing items
        'RELATION1': {
            'id': '', 'url': statement_url(url, 'Item0000000001'),
            'payload': build_statement(properties['MaRDI profile type'], items['MaRDI publication profile']),
        },
    }
    upload = Upload('mardmo-e2e', headers)
    jsons = upload.post_data('Item0000000001', jsons)
    jsons = upload.post_data('RELATION1', jsons)
    qid = jsons['Item0000000001']['id']
    assert qid and qid.startswith('Q')
    return qid, label, doi


def test_the_new_publication_is_found_by_its_doi(publication):
    qid, _, doi = publication
    found = eventually(lambda: find_publications_by_identifiers([('DOI', doi)]))
    assert found and next(iter(found.values()))[0] == qid


def test_the_new_publication_is_found_by_its_label(publication):
    qid, label, _ = publication
    hits = eventually(lambda: query_api(get_url('mardi', 'api'), label))
    # The raw hits of wbsearchentities: bare QIDs
    assert qid in {hit.get('id') for hit in hits}


def test_the_query_service_has_its_class(publication):
    qid, _, _ = publication
    entrytypes = eventually(lambda: publication_entrytypes([f'mardi:{qid}']).get(f'mardi:{qid}') == 'scholarly article')
    assert entrytypes


def test_the_local_tex_check():
    assert get_url('mardi', 'tex_check') == 'http://localhost:8080/w/rest.php/math/v0/check/tex'
    verdicts = tex_check.check_formulas([r'E = mc^2', r'\frac{a}{'])
    assert verdicts[r'E = mc^2'] is None
    assert verdicts[r'\frac{a}{'] not in (None, tex_check.UNAVAILABLE, tex_check.FAILED)
