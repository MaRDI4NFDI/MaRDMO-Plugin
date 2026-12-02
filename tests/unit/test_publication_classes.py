'''A publication gets the class it has, as the MaRDI Portal has them (#224).

The portal's publications are scholarly articles, books, chapters, monographs,
conference papers, proceedings, reports, dissertations, doctoral theses,
preprints, presentations and posters (counted on the portal, also for its
Wikidata imports).  The export gives a publication the markers of its class
(publication_section); all of them are one family, so a portal publication of
one class may be reused for another, but not a data set or software.
'''
import json
from pathlib import Path

import pytest

import MaRDMO
from MaRDMO.core.config import get_items
from MaRDMO.core.markers import (
    PUBLICATION_CLASSES,
    PUBLICATION_MARKERS,
    SECTION_MARKERS,
    class_contradicts,
    publication_section,
)
from MaRDMO.export.worker import CatalogExport

DATA = Path(MaRDMO.__file__).parent / 'data'


@pytest.mark.parametrize('name', ['items.json', 'items_staging.json'])
def test_every_publication_class_is_known_on_every_portal(name):
    items = json.loads((DATA / name).read_text(encoding='utf-8'))
    assert [cls for cls in PUBLICATION_CLASSES if cls not in items] == []
    assert len({items[cls] for cls in PUBLICATION_CLASSES}) == len(PUBLICATION_CLASSES)


def test_every_publication_class_has_the_publication_profile_in_every_catalog():
    for cls in PUBLICATION_CLASSES:
        assert PUBLICATION_MARKERS[cls].cls == cls
        assert PUBLICATION_MARKERS[cls].profile == 'MaRDI publication profile'
        assert all(SECTION_MARKERS[catalog][cls] == PUBLICATION_MARKERS[cls] for catalog in SECTION_MARKERS)


@pytest.mark.parametrize('entrytype, section', [
    ('book', 'book'),
    ('scholarly article', 'scholarly article'),
    ('doctoral thesis', 'doctoral thesis'),
    ('review article', 'publication'),   # a class MaRDMO does not use
    ('', 'publication'),
    (None, 'publication'),
])
def test_a_publication_is_exported_with_the_markers_of_its_class(entrytype, section):
    assert publication_section(entrytype) == section
    assert CatalogExport._publication_section({'entrytype': entrytype}) == section


def test_a_class_the_wikibase_does_not_have_is_exported_as_publication(monkeypatch):
    items = {name: qid for name, qid in get_items().items() if name != 'poster'}
    monkeypatch.setattr('MaRDMO.core.markers.get_items', lambda: items)
    assert publication_section('poster') == 'publication'
    assert publication_section('book') == 'book'


@pytest.mark.parametrize('section_class, item_class, contradicts', [
    ('publication', 'book', False),
    ('book', 'scholarly article', False),
    ('poster', 'presentation', False),
    ('scholarly article', 'review', False),   # a class MaRDMO does not use for publications
    ('book', 'data set', True),
    ('scholarly article', 'software', True),
])
def test_publications_are_one_family(section_class, item_class, contradicts):
    items = get_items()
    assert class_contradicts(items[section_class], {items[item_class]}) is contradicts
