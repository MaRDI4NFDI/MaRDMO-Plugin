'''GeneratePayload.check_existing_aliases: an alias the portal item has is not posted again.

Aliases of existing items are posted one by one (ALIAS entries).  Before, each
was posted on every export, also when the item had it already (found by the
end-to-end tests, #242).  The portal's aliases are answered by a stub.
'''
import pytest

from MaRDMO.export.payload import GeneratePayload, PortalUnavailable, claims
from MaRDMO.export.payload.bodies import alias_url, build_alias
from MaRDMO.export.upload import Upload

URL = 'https://portal.example.org'
API = f'{URL}/w/api.php'
ITEM = 'Item0000000001'


@pytest.fixture
def payload(monkeypatch):
    payload = GeneratePayload(url=URL, wikibase={'properties': {}}, dependency={})
    payload.state.dictionary = {
        ITEM: {'id': 'Q1', 'label': 'heat equation', 'description': 'partial differential equation'},
        'ALIAS1': {'id': '', 'url': alias_url(URL, ITEM), 'payload': build_alias(['diffusion equation'])},
        'ALIAS2': {'id': '', 'url': alias_url(URL, 'Q2'), 'payload': build_alias(['Fourier equation'])},
    }
    payload.asked = []

    def entities(api_url, qids, props, **kwargs):
        payload.asked.append((sorted(qids), props, kwargs.get('languages')))
        return {'Q1': {'aliases': {'en': [{'language': 'en', 'value': 'diffusion equation'}]}},
                'Q2': {'aliases': {}}}
    monkeypatch.setattr(claims, 'get_entities', entities)
    return payload


def test_an_alias_the_item_has_is_not_posted_again(payload):
    payload.check_existing_aliases(API)
    assert payload.state.dictionary['ALIAS1']['exists'] == 'true'
    assert payload.state.dictionary['ALIAS2']['exists'] == 'false'
    # One request for the items of all aliases, their English aliases only
    assert payload.asked == [(['Q1', 'Q2'], 'aliases', 'en')]


def test_without_aliases_nothing_is_asked(payload):
    payload.state.dictionary = {ITEM: payload.state.dictionary[ITEM]}
    payload.check_existing_aliases(API)
    assert payload.asked == []


def test_a_portal_that_does_not_answer_stops_the_export(payload, monkeypatch):
    import requests

    def down(*args, **kwargs):
        raise requests.exceptions.ConnectionError('down')
    monkeypatch.setattr(claims, 'get_entities', down)
    with pytest.raises(PortalUnavailable, match='aliases'):
        payload.check_existing_aliases(API)


def test_the_upload_skips_an_alias_the_item_has(monkeypatch):
    jsons = {'ALIAS1': {'id': '', 'url': alias_url(URL, 'Q1'), 'payload': build_alias(['a']), 'exists': 'true'}}
    monkeypatch.setattr('requests.Session.request', lambda *args, **kwargs: pytest.fail('posted'))
    assert Upload('job', {}).post_data('ALIAS1', jsons) == jsons
