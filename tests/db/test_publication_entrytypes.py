'''A publication selected from the MaRDI Portal or Wikidata is checked to be one (#224).

Its Entrytype is its class, or what it is instead: on the portal by its
classes (those MaRDI's importer gives; another one by its Wikidata QID), on
Wikidata by the rule of PUBLICATION_ROOTS and PUBLICATION_EXCLUDED (QLever's
full Wikidata, as the dropdowns' class check), its class also by a class it
is a subclass of.  Real items, recorded (``publication_entrytypes``); the
logic with made-up classes.
'''
import pytest
import requests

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
    # Subclasses of MaRDI's classes on Wikidata
    'wikidata:Q140788680': 'scholarly article',      # an academic journal article
    'wikidata:Q42427700': 'scholarly article',       # a case report (also a report)
    'wikidata:Q124314333': 'chapter',                # a scholarly chapter
    'wikidata:Q25930566': 'report',                  # a technical report
    'wikidata:Q112866993': 'dissertation',           # a master's thesis
    # Not below "publication" on Wikidata, but publications
    'wikidata:Q142280991': 'book',                   # an edited volume
    'wikidata:Q58435487': 'publication',             # a book review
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


def reached(classes, kinds=(), root=True, excluded=False):
    return {'classes': classes, 'root': root, 'excluded': excluded, 'kinds': list(kinds)}


@pytest.mark.parametrize('found, expected', [
    (reached({'Q13442814': 'scholarly article'}, ['Q13442814']), 'scholarly article'),
    (reached({'Q580922': 'preprint'}, ['Q580922', 'Q13442814']), 'scholarly article'),
    (reached({'Q187685': 'doctoral thesis'}, ['Q187685', 'Q1266946']), 'doctoral thesis'),
    # A subclass of one of them: the class it reaches
    (reached({'Q7318358': 'review article'}, ['Q13442814']), 'scholarly article'),
    (reached({'Q1907875': "master's thesis"}, ['Q1266946']), 'dissertation'),
    # Its own class first; of the classes reached, the more specific
    (reached({'Q1980247': 'chapter', 'Q99': 'x'}, ['Q1980247', 'Q571']), 'chapter'),
    (reached({'Q2782326': 'case report'}, ['Q10870555', 'Q13442814']), 'scholarly article'),
    (reached({'Q99': 'thesis of a kind'}, ['Q187685', 'Q1266946']), 'doctoral thesis'),
    (reached({'Q637866': 'book review'}), 'publication'),
    (reached({'Q1711593': 'edited volume'}, ['Q1711593']), 'book'),
    (reached({}, root=False), 'publication'),   # without a class (or unknown)
    (reached({'Q1172284': 'data set'}, excluded=True), 'not a publication: data set (Wikidata)'),
    (reached({'Q7397': 'software', 'Q341': 'Free Software'}, root=False, excluded=True),
     'not a publication: Free Software (Wikidata)'),
])
def test_wikidata_entrytype(found, expected):
    assert wikidata_entrytype(found) == expected


# A class MaRDMO does not know on the portal (one MaRDI's importer brought from Wikidata), by its Wikidata QID
UNKNOWN = {'Q57007': 'academic journal article'}


@pytest.mark.parametrize('reach, expected', [
    ({'Q18918145': {'root': True, 'excluded': False, 'kinds': ['Q13442814']}}, 'scholarly article'),
    ({'Q18918145': {'root': True, 'excluded': False, 'kinds': []}}, 'publication'),
    ({'Q18918145': {'root': True, 'excluded': True, 'kinds': []}},
     'not a publication: academic journal article (MaRDI Portal)'),
    ({'Q18918145': {'root': False, 'excluded': False, 'kinds': []}},
     'not a publication: academic journal article (MaRDI Portal)'),
    (None, None),                     # Wikidata did not answer: cannot be told now
])
def test_a_portal_class_mardmo_does_not_know_is_told_on_wikidata(reach, expected):
    assert portal_entrytype(UNKNOWN, {'Q57007': 'Q18918145'}, reach) == expected


def test_the_zenodo_importers_information_resource_is_a_publication():
    # The Zenodo importer's class for the Zenodo types it does not map (thesis, conference paper, ...; #225)
    assert portal_entrytype({'Q158756': 'information resource'}, {'Q158756': 'Q37866906'}, None) == 'publication'


def test_a_portal_class_without_wikidata_qid_is_not_a_publication():
    assert portal_entrytype(UNKNOWN, {}, {}) == 'not a publication: academic journal article (MaRDI Portal)'


def test_the_portal_fallback_asks_wikidata_once_for_the_unknown_classes(monkeypatch):
    items = get_items()
    monkeypatch.setattr(classes, '_portal_classes', lambda qids, deadline=None: (
        {'Q1': UNKNOWN, 'Q2': {items['scholarly article']: 'scholarly article', 'Q57007': 'x'}, 'Q3': UNKNOWN},
        {'Q57007': 'Q18918145'}))
    asked = []
    monkeypatch.setattr(classes, 'wikidata_class_reach', lambda wikidata, *args, **kwargs: asked.append(wikidata) or {
        'Q18918145': {'root': True, 'excluded': False, 'kinds': ['Q13442814']}})
    assert publication_entrytypes(['mardi:Q1', 'mardi:Q2', 'mardi:Q3']) == {
        'mardi:Q1': 'scholarly article', 'mardi:Q2': 'scholarly article', 'mardi:Q3': 'scholarly article'}
    assert asked == [['Q18918145']]


def test_a_portal_item_whose_class_wikidata_cannot_tell_now_is_left_out(monkeypatch):
    monkeypatch.setattr(classes, '_portal_classes', lambda qids, deadline=None: ({'Q1': UNKNOWN}, {'Q57007': 'Q18918145'}))
    monkeypatch.setattr(classes, 'wikidata_class_reach', lambda *args, **kwargs: None)
    assert publication_entrytypes(['mardi:Q1']) == {}


def test_a_source_that_does_not_answer_tells_nothing(monkeypatch):
    def down(*args, **kwargs):
        raise requests.exceptions.ConnectionError('down')
    monkeypatch.setattr(classes, 'entities_of', down)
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
    from MaRDMO.components.publication.entities import Publication
    monkeypatch.setattr(classes, 'publication_entrytypes',
                        lambda ids: {'mardi:Q5978397': 'not a publication: data set (MaRDI Portal)'})
    data = Publication(id=identifier, label='x', description='y', entrytype='scholarly article')
    assert classes.with_entrytype(data).entrytype == expected
    assert classes.with_entrytype(None) is None


def test_the_preview_catches_up_on_publications_selected_before(project, monkeypatch):
    from MaRDMO.components.publication import worker
    documentation = project('mardmo-model-catalog')
    for index, identifier in enumerate(['mardi:Q5978397', 'wikidata:Q100153452', 'mardi:Q117757', 'user:x']):
        save(documentation, answer('publication', f'P{index + 1}', set_index=index),
             answer('publication/id', 'x', external_id=identifier, set_index=index))
    answers = {'publication': {
        0: {'ID': 'mardi:Q5978397'},                                   # selected before #224: none
        1: {'ID': 'wikidata:Q100153452', 'entrytype': 'Python package'},  # the Wikidata label of a preview before
        2: {'ID': 'mardi:Q117757', 'entrytype': 'book'},                  # told already
        3: {'ID': 'user:x'},                                            # an own publication: its lookup tells it
    }}
    asked = []
    monkeypatch.setattr(worker, 'publication_entrytypes', lambda ids: asked.extend(ids) or {
        'mardi:Q5978397': 'not a publication: data set (MaRDI Portal)',
        'wikidata:Q100153452': 'not a publication: Python package (Wikidata)'})
    monkeypatch.setattr(worker.PublicationRetriever, '_lookup_citations', staticmethod(lambda answers: {}))
    worker.PublicationRetriever().get_information(documentation, None, answers)
    assert sorted(asked) == ['mardi:Q5978397', 'wikidata:Q100153452']
    stored = dict(documentation.values.filter(attribute__uri__endswith='domain/publication/entry-type')
                  .values_list('set_index', 'text'))
    assert stored == {0: 'not a publication: data set (MaRDI Portal)',
                      1: 'not a publication: Python package (Wikidata)'}
    assert answers['publication'][0]['entrytype'] == 'not a publication: data set (MaRDI Portal)'


def test_a_snapshot_is_not_caught_up(project, monkeypatch):
    from MaRDMO.components.publication import worker
    monkeypatch.setattr(worker, 'publication_entrytypes', lambda ids: pytest.fail('asked'))
    monkeypatch.setattr(worker.PublicationRetriever, '_lookup_citations', staticmethod(lambda answers: {}))
    worker.PublicationRetriever().get_information(project('mardmo-model-catalog'), object(),
                                                  {'publication': {0: {'ID': 'mardi:Q1'}}})
