'''The class and description of a new publication, from the type its source gives it (#224).

A publication looked up by its identifier gets the class the MaRDI Portal
gives such a publication (:data:`~MaRDMO.core.markers.PUBLICATION_CLASSES`)
and the portal's description of that class, as MaRDI's importer does it:
Crossref's ``type`` (and ``subtype``), DataCite's ``resourceTypeGeneral``
(and Zenodo's ``resourceType``), the CSL ``type`` of doi.org; zbMATH and arXiv
are always scholarly articles, preprints too ("scientific article
preprint").

What is not a publication, or not clearly one, is not given a class: its
``entrytype`` says so (:func:`not_publication`), and the checks stop its
export.  That is software, data sets, peer reviews, journals and series,
and the vague types (DataCite *Other* without a kind of publication;
Crossref *other*).  A type no table has is not a publication either.
A standard (Crossref *standard*) is a publication.

DataCite's *Text* is the exception (#275): its ``resourceType`` (any case)
gives the class if :data:`DATACITE_TEXT` has it; what is clearly not a
publication (:data:`DATACITE_TEXT_NOT_PUBLICATION`) is not one; every other
*Text*, with or without a ``resourceType``, is a publication.  DataCite's
*Other* is a publication only if its ``resourceType`` is one of
:data:`DATACITE_TEXT` (repositories of the DINI types, as OPUS: "article").
'''
from dataclasses import dataclass


@dataclass(frozen=True)
class Kind:
    '''The class (a name of PUBLICATION_CLASSES) and description of a publication.'''
    cls: str
    description: str


ARTICLE = Kind('scholarly article', 'scientific article')
PREPRINT = Kind('scholarly article', 'scientific article preprint')
CONFERENCE_PAPER = Kind('conference paper', 'proceedings article')
CHAPTER = Kind('chapter', 'book chapter')
BOOK = Kind('book', 'academic book')
MONOGRAPH = Kind('monograph', 'scholarly monograph')
PROCEEDINGS = Kind('proceedings', 'conference proceedings')
REPORT = Kind('report', 'report')
DISSERTATION = Kind('dissertation', 'dissertation')
PRESENTATION = Kind('presentation', 'presentation')
POSTER = Kind('poster', 'poster')
PUBLICATION = Kind('publication', 'publication')

# Crossref's type (a work's "type"); posted-content by its subtype (POSTED_CONTENT)
CROSSREF = {
    'journal-article': ARTICLE,
    'proceedings-article': CONFERENCE_PAPER,
    'book-chapter': CHAPTER, 'book-section': CHAPTER, 'book-part': CHAPTER,
    'book': BOOK, 'edited-book': BOOK, 'reference-book': BOOK,
    'monograph': MONOGRAPH,
    'proceedings': PROCEEDINGS,
    'report': REPORT, 'report-component': REPORT,
    'dissertation': DISSERTATION,
    'journal-issue': PUBLICATION, 'journal-volume': PUBLICATION, 'reference-entry': PUBLICATION,
    'standard': PUBLICATION,
}
# Crossref's subtypes of posted-content; without one a preprint, as before
POSTED_CONTENT = {
    None: PREPRINT, 'preprint': PREPRINT, 'working-paper': PREPRINT,
    'report': REPORT, 'dissertation': DISSERTATION,
}
# DataCite's resourceTypeGeneral
DATACITE = {
    'JournalArticle': ARTICLE, 'DataPaper': ARTICLE,
    'Preprint': PREPRINT,
    'ConferencePaper': CONFERENCE_PAPER,
    'BookChapter': CHAPTER,
    'Book': BOOK,
    'ConferenceProceeding': PROCEEDINGS,
    'Report': REPORT,
    'Dissertation': DISSERTATION,
}
# DataCite's Text by its resourceType in lower case (Zenodo's kinds of publication, and
# what other repositories call them)
DATACITE_TEXT = {
    'journal article': ARTICLE, 'article': ARTICLE, 'articles': ARTICLE, 'paper': ARTICLE,
    'preprint': PREPRINT, 'working paper': PREPRINT,
    'conference paper': CONFERENCE_PAPER, 'konferenzschrift': CONFERENCE_PAPER,
    'book section': CHAPTER, 'book chapter': CHAPTER,
    'book': BOOK,
    'report': REPORT, 'technical note': REPORT, 'project deliverable': REPORT,
    'thesis': DISSERTATION, 'dissertation': DISSERTATION,
    'presentation': PRESENTATION,
    'poster': POSTER, 'conference poster': POSTER,
}
# DataCite's Text that is clearly not a publication, by its resourceType in lower case
DATACITE_TEXT_NOT_PUBLICATION = frozenset({
    'taxonomic treatment', 'post', 'projectcomponent', 'registrationcomponent', 'software documentation',
    'proposal', 'project milestone', 'newsletter', 'letter',
})
# ... and by the beginning of its resourceType (some repositories run two languages together:
# "VHS-ProgrammAdult Education Colleges-Programme")
DATACITE_TEXT_NOT_PUBLICATION_PREFIXES = ('vhs-programm',)
# The CSL type of doi.org; it gives some Crossref types as they are
CSL = {
    **CROSSREF,
    'posted-content': PREPRINT,
    'article-journal': ARTICLE, 'article': PREPRINT,
    'paper-conference': CONFERENCE_PAPER,
    'chapter': CHAPTER,
    'thesis': DISSERTATION,
    'speech': PRESENTATION,
}

NOT_PUBLICATION = 'not a publication'


@dataclass(frozen=True)
class NotPublication:
    '''A type that is not a publication: its name and its source, for the check's message.'''
    type: str
    source: str

    @property
    def entrytype(self):
        '''``"not a publication: Software (DataCite)"``, stored as the publication's Entrytype.'''
        return f'{NOT_PUBLICATION}: {self.type} ({self.source})'


def crossref_kind(data):
    '''The :class:`Kind` of a Crossref work *data*, or :class:`NotPublication`.'''
    kind = data.get('type')
    if kind == 'posted-content':
        subtype = data.get('subtype')
        found = POSTED_CONTENT.get(subtype)
        return found or NotPublication(f'posted-content ({subtype})', 'Crossref')
    found = CROSSREF.get(kind)
    if found is ARTICLE and 'is-preprint-of' in (data.get('relation') or {}):
        return PREPRINT
    return found or NotPublication(kind or 'no type', 'Crossref')


def datacite_kind(data):
    '''The :class:`Kind` of a DataCite record *data* (its attributes), or :class:`NotPublication`.'''
    types = data.get('types') or {}
    general, specific = types.get('resourceTypeGeneral'), (types.get('resourceType') or '').strip()
    if general in DATACITE:
        return DATACITE[general]
    if general == 'Text':
        key = specific.lower()
        if key in DATACITE_TEXT_NOT_PUBLICATION or key.startswith(DATACITE_TEXT_NOT_PUBLICATION_PREFIXES):
            return NotPublication(f'Text ({specific})', 'DataCite')
        return DATACITE_TEXT.get(key, PUBLICATION)
    if general == 'Other' and specific.lower() in DATACITE_TEXT:
        return DATACITE_TEXT[specific.lower()]
    return NotPublication(general or 'no type', 'DataCite')


def doi_kind(data):
    '''The :class:`Kind` of doi.org's CSL record *data*, or :class:`NotPublication`.'''
    kind = data.get('type')
    return CSL.get(kind) or NotPublication(kind or 'no type', 'doi.org')


def describe(kind, identifier=''):
    '''The description of a publication of *kind*: its class's, with *identifier* (``"doi: 10.1/x"``) if given.

    A :class:`NotPublication` is described by its type.
    '''
    text = kind.description if isinstance(kind, Kind) else kind.type
    return f'{text} ({identifier})' if identifier else text


def entrytype(kind):
    '''The Entrytype of a publication of *kind*: its class, or what it is instead.'''
    return kind.cls if isinstance(kind, Kind) else kind.entrytype


def not_publication(entrytype_text):
    '''``(type, source)`` if *entrytype_text* says that the item is not a publication, else ``None``.'''
    prefix = f'{NOT_PUBLICATION}: '
    if not (entrytype_text or '').startswith(prefix):
        return None
    rest = entrytype_text[len(prefix):]
    name, _, source = rest.rpartition(' (')
    return (name, source.rstrip(')')) if name else (rest, '')


# The class of a Wikidata publication by its Wikidata class (as MaRDI's importer: preprints
# are scholarly articles); a publication of a subclass of one of them has its class (e.g. an
# academic journal article is a scholarly article), one of another class is a "publication"
# Classes of portal items that are publications without a class of their own, by their Wikidata QID:
# "information resource", the Zenodo importer's class for the Zenodo types it does not map (thesis,
# conference paper, book section, working paper, ...; #225)
PORTAL_PUBLICATIONS_WITHOUT_CLASS = {'Q37866906'}

WIKIDATA_CLASSES = {
    'Q13442814': 'scholarly article',
    'Q580922': 'scholarly article',     # preprint
    'Q571': 'book',
    'Q1711593': 'book',                 # edited volume
    'Q1980247': 'chapter',
    'Q193495': 'monograph',
    'Q23927052': 'conference paper',
    'Q1143604': 'proceedings',
    'Q10870555': 'report',
    'Q187685': 'doctoral thesis',
    'Q1266946': 'dissertation',         # thesis
    'Q604733': 'presentation',
    'Q429785': 'poster',
}
