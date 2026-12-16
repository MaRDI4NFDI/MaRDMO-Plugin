'''The search text becomes a prefix query the portal's full-text search can read.

Characters of CirrusSearch's query syntax, and punctuation at the end of
the last word, right before the appended ``*`` gave no results at all:
"linear rotor (polar)", "SIR model." or "r-" found nothing, the same text
without them found the item (search spike of 2026-12-14: 233 of 286 full
labels that today's search missed had no results).
'''
import pytest

import MaRDMO.sources.portal as portal_api
from MaRDMO.core.config import get_items
from MaRDMO.sources.portal import prefix_query


@pytest.mark.parametrize('text, query', [
    ('logistic', 'logistic*'),
    ('linear rotor (polar)', 'linear rotor polar*'),
    ('determine frequency of a pendulum (small angle, damped)',
     'determine frequency of a pendulum small angle damped*'),
    ('determine frequency of a pendulum (small angle,', 'determine frequency of a pendulum small angle*'),
    ('gi0na/r-ghypernet:', 'gi0na r-ghypernet*'),
    ('SIR model.', 'SIR model*'),
    ('SIR -', 'SIR*'),
    ('r-', 'r*'),
    ("Kadane's algorithm", "Kadane's algorithm*"),
    ("Kadane'", 'Kadane*'),
    ('v0.7.0', 'v0.7.0*'),
    ('SIR model "classic"', 'SIR model classic*'),
    ('C++', 'C*'),
    ('  two   spaces ', 'two spaces*'),
    ('Lotka–Volterra', 'Lotka–Volterra*'),
    ('α-stable', 'α-stable*'),
])
def test_a_search_text_as_prefix_query(text, query):
    assert prefix_query(text) == query


@pytest.mark.parametrize('text', ['', '  ', '(', '"…"', '-', None])
def test_a_text_without_a_word_is_no_query(text):
    assert prefix_query(text) is None


class Portal:
    '''Records the search requests; no hits.'''

    def __init__(self, monkeypatch):
        self.params = []
        monkeypatch.setattr(portal_api, 'request_with_retry', self)

    def __call__(self, method, url, **kwargs):
        self.params.append(kwargs['params'])
        return Response()


class Response:
    def raise_for_status(self):
        pass

    def json(self):
        return {'query': {'search': [], 'pages': {}}}


def test_both_searches_send_the_prefix_query(monkeypatch):
    portal = Portal(monkeypatch)
    items = get_items()
    portal_api.query_api_per_class('linear rotor (polar)', items['mathematical model'])
    portal_api.query_api_per_profile('linear rotor (polar)', [items['MaRDI model profile']])
    class_search, profile_search = portal.params
    assert class_search['srsearch'].startswith('linear rotor polar* haswbstatement:')
    assert profile_search['gsrsearch'].startswith('linear rotor polar* haswbfacet:')


def test_a_text_without_a_word_asks_nothing(monkeypatch):
    portal = Portal(monkeypatch)
    items = get_items()
    assert portal_api.query_api_per_class('(', items['mathematical model']) == []
    assert portal_api.query_api_per_profile('…', [items['MaRDI model profile']]) == []
    assert portal.params == []
