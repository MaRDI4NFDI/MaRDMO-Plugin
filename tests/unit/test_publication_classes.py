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


def test_every_publication_class_is_known_on_the_portal():
    items = json.loads((DATA / 'items.json').read_text(encoding='utf-8'))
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


# --- The class and description of a new publication, from its source's type

from MaRDMO.components.publication.types import (  # noqa: E402
    ARTICLE, BOOK, CHAPTER, CONFERENCE_PAPER, DISSERTATION, MONOGRAPH, POSTER, PREPRINT, PRESENTATION,
    PROCEEDINGS, PUBLICATION, REPORT, NotPublication, crossref_kind, datacite_kind, describe, doi_kind, entrytype,
    not_publication,
)


@pytest.mark.parametrize('data, kind', [
    ({'type': 'journal-article'}, ARTICLE),
    ({'type': 'journal-article', 'relation': {'is-preprint-of': [{}]}}, PREPRINT),   # as the importer
    ({'type': 'posted-content', 'subtype': 'preprint'}, PREPRINT),
    ({'type': 'posted-content'}, PREPRINT),
    ({'type': 'posted-content', 'subtype': 'working-paper'}, PREPRINT),
    ({'type': 'posted-content', 'subtype': 'report'}, REPORT),
    ({'type': 'proceedings-article'}, CONFERENCE_PAPER),
    ({'type': 'book-chapter'}, CHAPTER), ({'type': 'book-part'}, CHAPTER),
    ({'type': 'edited-book'}, BOOK), ({'type': 'monograph'}, MONOGRAPH),
    ({'type': 'proceedings'}, PROCEEDINGS), ({'type': 'report-component'}, REPORT),
    ({'type': 'dissertation'}, DISSERTATION), ({'type': 'journal-issue'}, PUBLICATION),
    # A standard is a publication (ASTM, BSI)
    ({'type': 'standard'}, PUBLICATION),
])
def test_crossref_types_give_the_class(data, kind):
    assert crossref_kind(data) == kind


@pytest.mark.parametrize('kind', ['dataset', 'database', 'component', 'grant', 'peer-review', 'journal', 'book-series',
                                  'report-series', 'proceedings-series', 'other', 'a-new-type', None])
def test_crossref_types_that_are_not_publications(kind):
    assert isinstance(crossref_kind({'type': kind}), NotPublication)


def test_crossref_posted_content_of_another_subtype_is_not_a_publication():
    assert crossref_kind({'type': 'posted-content', 'subtype': 'letter'}) == NotPublication(
        'posted-content (letter)', 'Crossref')


@pytest.mark.parametrize('general, specific, kind', [
    ('JournalArticle', '', ARTICLE), ('DataPaper', '', ARTICLE), ('Preprint', '', PREPRINT),
    ('ConferencePaper', '', CONFERENCE_PAPER), ('BookChapter', '', CHAPTER), ('Book', '', BOOK),
    ('ConferenceProceeding', '', PROCEEDINGS), ('Report', '', REPORT), ('Dissertation', '', DISSERTATION),
    # Zenodo's kinds of publication are Text with a resourceType
    ('Text', 'Presentation', PRESENTATION), ('Text', 'Poster', POSTER), ('Text', 'Working paper', PREPRINT),
    ('Text', 'Technical note', REPORT), ('Text', 'Project deliverable', REPORT), ('Text', 'Thesis', DISSERTATION),
    # Other repositories' names, in any case (#275)
    ('Text', 'Journal Article', ARTICLE), ('Text', 'Conference Paper', CONFERENCE_PAPER),
    ('Text', 'Working Paper', PREPRINT), ('Text', 'book', BOOK), ('Text', 'Conference Poster', POSTER),
    ('Text', 'Paper', ARTICLE), ('Text', 'Articles', ARTICLE), ('Text', 'Dissertation', DISSERTATION),
    ('Text', 'Konferenzschrift', CONFERENCE_PAPER),
    # Any other Text is a publication (#275)
    ('Text', '', PUBLICATION), ('Text', 'Other', PUBLICATION), ('Text', 'other text', PUBLICATION),
    ('Text', 'Text', PUBLICATION), ('Text', 'Digital copy', PUBLICATION), ('Text', 'Book Review', PUBLICATION),
    # Other is a publication if its resourceType is a kind of publication (OPUS: "article")
    ('Other', 'article', ARTICLE), ('Other', 'Conference Paper', CONFERENCE_PAPER), ('Other', 'Thesis', DISSERTATION),
])
def test_datacite_types_give_the_class(general, specific, kind):
    assert datacite_kind({'types': {'resourceTypeGeneral': general, 'resourceType': specific}}) == kind


@pytest.mark.parametrize('general, specific, name', [
    ('Software', '', 'Software'), ('ComputationalNotebook', '', 'ComputationalNotebook'),
    ('Dataset', '', 'Dataset'), ('Image', 'Photo', 'Image'), ('Audiovisual', '', 'Audiovisual'),
    ('Journal', '', 'Journal'), ('Collection', '', 'Collection'), ('PeerReview', '', 'PeerReview'),
    ('Other', '', 'Other'), ('Other', 'lecture', 'Other'), (None, '', 'no type'),
    # Text that is clearly not a publication (#275)
    ('Text', 'Taxonomic treatment', 'Text (Taxonomic treatment)'), ('Text', 'post', 'Text (post)'),
    ('Text', 'ProjectComponent', 'Text (ProjectComponent)'),
    ('Text', 'RegistrationComponent', 'Text (RegistrationComponent)'),
    ('Text', 'Software documentation', 'Text (Software documentation)'), ('Text', 'Proposal', 'Text (Proposal)'),
    ('Text', 'Project milestone', 'Text (Project milestone)'), ('Text', 'Newsletter', 'Text (Newsletter)'),
    ('Text', 'Letter', 'Text (Letter)'),
    ('Text', 'VHS-ProgrammAdult Education Colleges-Programme',
     'Text (VHS-ProgrammAdult Education Colleges-Programme)'),
])
def test_datacite_types_that_are_not_publications(general, specific, name):
    # The old rule took any bibtex "article" for a scholarly article: Zenodo's presentations too
    kind = datacite_kind({'types': {'resourceTypeGeneral': general, 'resourceType': specific, 'bibtex': 'article'}})
    assert kind == NotPublication(name, 'DataCite')


@pytest.mark.parametrize('kind, expected', [
    ('article-journal', ARTICLE), ('journal-article', ARTICLE), ('article', PREPRINT), ('posted-content', PREPRINT),
    ('paper-conference', CONFERENCE_PAPER), ('chapter', CHAPTER), ('book', BOOK), ('thesis', DISSERTATION),
    ('report', REPORT), ('speech', PRESENTATION),
])
def test_csl_types_give_the_class(kind, expected):
    assert doi_kind({'type': kind}) == expected


@pytest.mark.parametrize('kind', ['dataset', 'software', 'graphic', 'motion_picture', 'song', 'review', 'manuscript'])
def test_csl_types_that_are_not_publications(kind):
    assert isinstance(doi_kind({'type': kind}), NotPublication)


def test_descriptions_and_entrytypes():
    assert describe(CHAPTER, 'doi: 10.1/x') == 'book chapter (doi: 10.1/x)'
    assert describe(PREPRINT) == 'scientific article preprint'
    assert entrytype(MONOGRAPH) == 'monograph'
    software = NotPublication('Software', 'DataCite')
    assert entrytype(software) == 'not a publication: Software (DataCite)'
    assert describe(software, 'doi: 10.1/x') == 'Software (doi: 10.1/x)'


@pytest.mark.parametrize('text, expected', [
    ('not a publication: Software (DataCite)', ('Software', 'DataCite')),
    ('not a publication: Text (Other) (DataCite)', ('Text (Other)', 'DataCite')),
    ('book', None), ('', None), (None, None),
])
def test_what_is_not_a_publication_is_read_back(text, expected):
    assert not_publication(text) == expected


def test_every_kind_is_a_publication_class():
    from MaRDMO.components.publication import types
    kinds = {value for value in vars(types).values() if isinstance(value, types.Kind)}
    assert {kind.cls for kind in kinds} <= set(PUBLICATION_CLASSES)


# --- The check: what is not a publication is an error that stops the export

from tests.unit.test_preview_ids import checked, problems  # noqa: E402


@pytest.mark.parametrize('identifier', ['user:6f1c2a3e-0000-4000-8000-000000000000', 'mardi:Q5978397',
                                        'wikidata:Q100153452'])
def test_what_is_not_a_publication_is_an_error_at_its_id(identifier):
    from MaRDMO.model.catalog import CATALOG_MODEL
    from MaRDMO.model.checks import ModelChecks
    message = ('Not a publication: DataCite has it as "Dataset". Document software and data sets on their own '
               'pages, or remove this publication')
    entry = {'ID': identifier, 'Name': 'Vostok', 'Description': 'data set',
             'entrytype': 'not a publication: Dataset (DataCite)'}
    answers = checked({'publication': {0: dict(entry)}}, 'publication')
    assert message in problems(answers['publication'][0])['ID']
    # An error also on the page of a portal item: it is not a hint, it stops the export
    runner = ModelChecks()
    runner.publication(None, {'publication': {0: {**entry, 'Tab': 'P1', 'Anchor': 'p'}}}, CATALOG_MODEL)
    assert [problem.hint for problem in runner.err if problem.message == message] == [False]


@pytest.mark.parametrize('entrytype', ['book', 'scholarly article', 'review article', '', None])
def test_a_publication_is_not_marked_for_its_class(entrytype):
    entry = {'ID': 'mardi:Q117757', 'Name': 'Multivariate Nonparametric Methods with R', 'Description': 'book',
             'entrytype': entrytype}
    answers = checked({'publication': {0: entry}}, 'publication')
    assert 'ID' not in problems(answers['publication'][0])


# --- The publication dropdown offers publications only

from MaRDMO.components import dropdowns  # noqa: E402


@pytest.mark.parametrize('entrytypes, kept, other', [
    ({'mardi:Q1': 'book', 'mardi:Q2': 'not a publication: data set (MaRDI Portal)'}, ['mardi:Q1'],
     ('data set', 'MaRDI Portal')),
    ({'mardi:Q1': 'not a publication: software (MaRDI Portal)', 'mardi:Q2': 'publication'}, ['mardi:Q2'],
     ('software', 'MaRDI Portal')),
    ({}, ['mardi:Q1', 'mardi:Q2'], None),   # the class cannot be told now: kept
])
def test_only_publications(monkeypatch, entrytypes, kept, other):
    monkeypatch.setattr(dropdowns, 'publication_entrytypes', lambda ids, deadline=None: entrytypes)
    found, what = dropdowns.only_publications([{'id': 'mardi:Q1'}, {'id': 'mardi:Q2'}])
    assert ([option['id'] for option in found], what) == (kept, other)


def test_a_wikidata_item_that_is_not_a_publication_is_named_by_wikidata(monkeypatch):
    monkeypatch.setattr(dropdowns, 'find_publications', lambda *args: ([], [{'id': 'wikidata:Q7', 'text': 'x'}]))
    monkeypatch.setattr(dropdowns, 'publication_entrytypes',
                        lambda ids, deadline=None: {'wikidata:Q7': 'not a publication: Python package (Wikidata)'})
    (option,) = dropdowns.publication_options('doi:10.1000/x')
    assert option['id'] == 'new:doi:10.1000/x'
    assert 'Wikidata has this as &quot;Python package&quot;, not as a publication' in option['help']
