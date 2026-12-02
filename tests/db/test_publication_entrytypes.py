'''A publication selected from the MaRDI Portal or Wikidata is checked to be one (#224).

Its Entrytype is its class, or what it is instead: on the portal by its
classes (those MaRDI's importer gives), on Wikidata by the rule of
PUBLICATION_ROOTS and PUBLICATION_EXCLUDED (QLever's full Wikidata, as the
dropdowns' class check).  Real items, recorded (``publication_entrytypes``);
the logic with made-up classes.
'''
import pytest

from MaRDMO.components.publication import classes, handlers
from MaRDMO.components.publication.classes import portal_entrytype, publication_entrytypes, wikidata_entrytype
from MaRDMO.components.publication.types import not_publication
from MaRDMO.core.config import get_items

from .conftest import answer, save

REAL = {
    'mardi:Q117757': 'book',                        # Multivariate Nonparametric Methods with R
    'mardi:Q78129': 'scholarly article',            # A note on two problems in connexion with graphs
    'mardi:Q5978397': ('data set', 'MaRDI Portal'),  # Historical Carbon Dioxide Record from the Vostok Ice Core
    'mardi:Q61397': ('software', 'MaRDI Portal'),    # Rcatch22
    'wikidata:Q100005034': 'scholarly article',
    'wikidata:Q105182934': 'doctoral thesis',
    'wikidata:Q100153452': 'Wikidata',               # a Python library: not a publication
    'wikidata:Q108515802': 'Wikidata',               # a scientific journal: not a publication
}


def test_real_publications_and_what_is_not_one(portal):
    portal('publication_entrytypes')
    found = publication_entrytypes(list(REAL))
    for identifier, expected in REAL.items():
        if expected == 'Wikidata':
            assert not_publication(found[identifier])[1] == 'Wikidata', identifier
        elif isinstance(expected, tuple):
            assert not_publication(found[identifier]) == expected, identifier
        else:
            assert found[identifier] == expected, identifier


def qids(*names):
    items = get_items()
    return {items[name]: name for name in names}


@pytest.mark.parametrize('names, expected', [
    (('scholarly article',), 'scholarly article'),
    (('publication', 'scholarly article'), 'scholarly article'),   # the more specific one
    (('publication',), 'publication'),
    (('book', 'data set'), 'book'),
    ((), 'publication'),                                          # without a class: passes
    (('data set',), 'not a publication: data set (MaRDI Portal)'),
])
def test_portal_entrytype(names, expected):
    assert portal_entrytype(qids(*names)) == expected


@pytest.mark.parametrize('found, expected', [
    ({'classes': {'Q13442814': 'scholarly article'}, 'root': True, 'excluded': False}, 'scholarly article'),
    ({'classes': {'Q580922': 'preprint'}, 'root': True, 'excluded': False}, 'scholarly article'),
    ({'classes': {'Q187685': 'doctoral thesis'}, 'root': True, 'excluded': False}, 'doctoral thesis'),
    ({'classes': {'Q7318358': 'review article'}, 'root': True, 'excluded': False}, 'publication'),
    ({'classes': {}, 'root': False, 'excluded': False}, 'publication'),   # without a class (or unknown)
    ({'classes': {'Q1172284': 'data set'}, 'root': True, 'excluded': True}, 'not a publication: data set (Wikidata)'),
    ({'classes': {'Q7397': 'software', 'Q341': 'Free Software'}, 'root': False, 'excluded': True},
     'not a publication: Free Software (Wikidata)'),
])
def test_wikidata_entrytype(found, expected):
    assert wikidata_entrytype(found) == expected


def test_a_source_that_does_not_answer_tells_nothing(monkeypatch):
    monkeypatch.setattr(classes, 'query_sparql', lambda *args, **kwargs: None)
    monkeypatch.setattr(classes, 'wikidata_classes', lambda *args, **kwargs: None)
    assert publication_entrytypes(['mardi:Q1', 'wikidata:Q2']) == {}


def test_the_selection_stores_the_entrytype(project, monkeypatch):
    documentation = project('mardmo-model-catalog')
    save(documentation, answer('publication', 'P1', set_index=0),
         answer('publication/id', 'Vostok (data set) [mardi]', external_id='mardi:Q5978397', set_index=0))
    monkeypatch.setattr(handlers, '_query_citations', lambda source, ids: {})
    monkeypatch.setattr(handlers, 'publication_entrytypes',
                        lambda ids: {'mardi:Q5978397': 'not a publication: data set (MaRDI Portal)'})
    handlers.Information().fill_citation(documentation, 'Vostok (data set) [mardi]', 'mardi:Q5978397', 0)
    assert list(documentation.values.filter(attribute__uri__endswith='domain/publication/entry-type')
                .values_list('text', flat=True)) == ['not a publication: data set (MaRDI Portal)']


@pytest.mark.parametrize('identifier, expected', [
    ('mardi:Q5978397', 'not a publication: data set (MaRDI Portal)'),   # found there: the item's class
    ('user:abc', 'scholarly article'),                                  # a source's citation: its own
    (None, 'scholarly article'),
])
def test_a_new_publication_found_on_the_portal_gets_the_class_of_that_item(monkeypatch, identifier, expected):
    from MaRDMO.components.publication.models import Publication
    monkeypatch.setattr(classes, 'publication_entrytypes',
                        lambda ids: {'mardi:Q5978397': 'not a publication: data set (MaRDI Portal)'})
    data = Publication(id=identifier, label='x', description='y', entrytype='scholarly article')
    assert classes.with_entrytype(data).entrytype == expected
    assert classes.with_entrytype(None) is None
