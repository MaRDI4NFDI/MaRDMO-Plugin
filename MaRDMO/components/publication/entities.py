'''Dataclasses that represent bibliographic entities in the Publication catalog.

Each class maps to one entity type retrieved from external sources (Crossref,
ZbMATH, Wikidata, ORCID) during publication metadata collection. Instances
are populated from API responses and carry all fields needed to fill
questionnaire answers and produce export entries.

Provides:

- :class:`Author`      — person entity with ORCID, ZbMATH, and Wikidata identifiers
- :class:`Journal`     — publication venue with ISSN and portal identifiers
- :class:`Publication` — central bibliographic record linking authors and journal
'''

from dataclasses import dataclass, field
from typing import ClassVar

from ...core.config import get_items, get_options
from ...core.values import date_format, provided, split_value
from ...core.ids import arxiv_id_of_doi, clean_arxiv_id, part_id
from ...core.patterns import ZBL_RE
from .types import ARTICLE, crossref_kind, datacite_kind, describe, doi_kind
from .types import entrytype as entrytype_of


def _references(options, identifiers):
    '''The reference answers ``{index: [option, text]}`` of the identifiers ``[(option key, text)]`` that are given.'''
    given = [(options[key], str(text)) for key, text in identifiers if text]
    return dict(enumerate([list(entry) for entry in given]))


def _datacite_arxiv_id(data):
    '''The arXiv ID of the DataCite record *data* of an arXiv paper (its DOI is an arXiv DOI), else ``None``.

    DataCite has it as identifier of type "arXiv"; the record of another
    publication is never given one, even if it lists a preprint (#219).
    '''
    derived = arxiv_id_of_doi(data.get('doi'))
    if not derived:
        return None
    listed = next((entry.get('identifier') for entry in data.get('identifiers') or []
                   if entry.get('identifierType') == 'arXiv' and entry.get('identifier')), None)
    return clean_arxiv_id(listed) if listed else derived


# What zbMATH gives instead of a text it may not show (title, authors, journal, DOI)
ZBMATH_PLACEHOLDER = 'zbMATH Open Web Interface contents unavailable due to conflicting licenses'


def _without_placeholders(data):
    '''*data* of zbMATH with every text that is :data:`ZBMATH_PLACEHOLDER` (or contains it) as ``None``.'''
    if isinstance(data, dict):
        return {key: _without_placeholders(value) for key, value in data.items()}
    if isinstance(data, list):
        return [_without_placeholders(value) for value in data]
    if isinstance(data, str) and ZBMATH_PLACEHOLDER in data:
        return None
    return data


def _datacite_date(data):
    '''The date of the DataCite record *data*: "Issued", else the first "Submitted" (arXiv), "Available", the year.

    DataCite has newer arXiv papers without "Issued"; the date of a preprint
    is its first version's, as the arXiv importer has it.
    '''
    dates = data.get('dates') or []
    for kind in ('Issued', 'Submitted', 'Available'):
        found = next((part['date'] for part in dates if part.get('dateType') == kind and part.get('date')), None)
        if found:
            # A range ("2019/2020") counts from its start; a time is not part of the date
            return date_format(found.split('/')[0].split('T')[0].split('-'))
    return date_format([str(data['publicationYear'])]) if data.get('publicationYear') else None


def _zbmath_numbers(data):
    '''``(DE number, Zbl number)`` of the zbMATH document *data*; the Zbl number ``None`` if it has none.

    zbMATH gives a document without Zbl number ``None``, an arXiv preprint
    sometimes ``arXiv:…`` as its identifier: neither is a Zbl number.
    '''
    de_number = data.get('id')
    zbl = data.get('identifier')
    return (str(de_number) if de_number else None,
            zbl if isinstance(zbl, str) and ZBL_RE.match(zbl) else None)


def _pages(data):
    '''The pages of a Crossref or CSL record, else its article number (#462).

    Crossref has the number of an article without pages in either field; the
    portal and Wikidata have it as pages.
    '''
    return data.get('page') or data.get('article-number')


def _datacite_pages(data):
    '''The first and last page of a DataCite record, one of them if the other is missing, or ``None``.'''
    item = (data.get('relatedItems') or [{}])[0]
    return '-'.join(str(item[key]) for key in ('firstPage', 'lastPage') if item.get(key)) or None


def _first(values):
    '''Return the first element of a list (``None`` if empty); other values unchanged.

    External APIs deliver some fields sometimes as list, sometimes as plain
    value, and sometimes as empty list.
    '''
    if isinstance(values, list):
        return values[0] if values else None
    return values


from ...core.entities import Relatant, RelatantWithClass


def authors_in_order(infos):
    """The author strings *infos* of a query in the order of their series ordinal (the seventh field, #264).

    Those with an ordinal by it, the others after them in the order they
    came; SPARQL's GROUP_CONCAT has no order of its own.
    """
    def ordinal(info):
        fields = info.split(" <|> ")
        number = fields[6].strip() if len(fields) > 6 else ''
        return (0, int(number)) if number.isdigit() else (1, 0)
    return sorted(infos, key=ordinal)


# The relations of a DataCite related identifier to the journal a publication appeared in
JOURNAL_RELATIONS = ('IsPartOf', 'IsPublishedIn')


def _datacite_person_name(raw):
    '''The name of the DataCite creator *raw* as "Given Family", or ``None`` for an organization or no name (#274).

    ``givenName`` and ``familyName`` if both are there; else ``name``, turned
    round if it is "Family, Given" (as many repositories give it); else the
    one part there is (Zenodo often has the whole name in ``familyName``).
    '''
    if raw.get('nameType') == 'Organizational':
        return None
    given, family = (raw.get('givenName') or '').strip(), (raw.get('familyName') or '').strip()
    if given and family:
        return f'{given} {family}'
    name = (raw.get('name') or '').strip()
    if name.count(',') == 1:
        name_family, name_given = (part.strip() for part in name.split(','))
        if name_family and name_given:
            return f'{name_given} {name_family}'
    return name or family or given or None


@dataclass
class Author:
    '''Data Class For Authors'''
    id: str | None
    label: str | None
    description: str | None
    orcid_id: str | None
    zbmath_id: str | None
    wikidata_id: str | None

    def __post_init__(self):
        '''A new author (a name, no item of the MaRDI Portal or Wikidata) gets its ``user:`` ID (#118).'''
        if not self.id and self.label:
            self.id = part_id('author', self.orcid_id, self.zbmath_id, self.wikidata_id, self.label)

    @classmethod
    def from_query(cls, raw: str) -> 'Author':
        '''Parse a ``<|>``-delimited SPARQL result string into an Author instance.

        Args:
            raw: Space-and-pipe-delimited string with six fields:
                 identifier, label, description, orcid_id, zbmath_id, wikidata_id;
                 a seventh, the series ordinal (Wikidata, #264), only orders the
                 authors (:func:`authors_in_order`).

        Returns:
            Author instance populated from the parsed fields.
        '''
        identifier, label, description, orcid_id, zbmath_id, wikidata_id = raw.split(" <|> ")[:6]
        # Without an English or "mul" label the query gives placeholders (#272)
        label, description = provided(label), provided(description)

        if not description:
            if orcid_id:
                description = f'scientist (ORCID iD {orcid_id})'
            elif zbmath_id:
                description = f'scientist (zbMath ID {zbmath_id})'
            else:
                description = 'scientist'

        return cls(
            id = identifier,
            label = label,
            description = description,
            orcid_id = orcid_id,
            zbmath_id = zbmath_id,
            wikidata_id = wikidata_id
        )

    @classmethod
    def from_crossref(cls, raw: str) -> 'Author':
        '''Build an Author instance from a single Crossref contributor dict.

        Args:
            raw: Dict-like object from the Crossref ``author`` list with optional
                 keys ``given``, ``family``, and ``ORCID``.

        Returns:
            Author instance; ``id`` is a new ``user:`` ID when a name is present
            but no MaRDI Portal entry exists yet.
        '''
        # Get Label
        label = None
        if raw.get('given') and raw.get('family'):
            label = f"{raw['given']} {raw['family']}"

        # Get MaRDI Portal ID
        identifier = None

        # Get ORCID ID
        orcid_id = None
        if raw.get('ORCID'):
            orcid_id = raw.get('ORCID').split('/')[-1]

        # Get ZBMath ID
        zbmath_id = None

        # Get Wikidata ID
        wikidata_id = None

        # Get Description
        description = None
        if label:
            if orcid_id:
                description = f'scientist (ORCID iD {orcid_id})'
            else:
                description = 'scientist'

        return cls(
            id = identifier,
            label = label,
            description = description,
            orcid_id = orcid_id,
            zbmath_id = zbmath_id,
            wikidata_id = wikidata_id
        )

    @classmethod
    def from_datacite(cls, raw: str) -> 'Author':
        '''Build an Author instance from a single DataCite creator dict.

        Args:
            raw: Dict-like object from the DataCite ``creators`` list with optional
                 keys ``name``, ``nameType``, ``givenName``, ``familyName``, and
                 ``nameIdentifiers``.

        Returns:
            Author instance; ``id`` is a new ``user:`` ID when a name is present
            but no MaRDI Portal entry exists yet.  An organization, or a creator
            without any name, has no label (:meth:`Publication.from_datacite`
            leaves it out).
        '''
        # Get Label
        label = _datacite_person_name(raw)

        # Get MaRDI Portal ID
        identifier = None

        # Get ORCID ID
        orcid_id = None
        for name_identifier in raw.get('nameIdentifiers', []):
            if name_identifier.get('nameIdentifierScheme') == 'ORCID':
                orcid_uri = name_identifier.get('nameIdentifier', '')
                orcid_id = orcid_uri.split('/')[-1]
                break

        # Get ZBMath ID
        zbmath_id = None

        # Get Wikidata ID
        wikidata_id = None

        # Get Description
        description = None
        if label:
            if orcid_id:
                description = f'scientist (ORCID iD {orcid_id})'
            else:
                description = 'scientist'

        return cls(
            id = identifier,
            label = label,
            description = description,
            orcid_id = orcid_id,
            zbmath_id = zbmath_id,
            wikidata_id = wikidata_id
        )

    @classmethod
    def from_doi(cls, raw: str) -> 'Author':
        '''Build an Author instance from a single DOI API author dict.

        Args:
            raw: Dict-like object from the DOI API ``author`` list with optional
                 keys ``given``, ``family``, and ``ORCID``.

        Returns:
            Author instance, as :meth:`from_crossref`.
        '''
        # DOI.org answers with the same CSL contributors as Crossref
        return cls.from_crossref(raw)

    @classmethod
    def from_zbmath(cls, raw: str) -> 'Author':
        '''Build an Author instance from a single zbMath author dict.

        Args:
            raw: Dict-like object from the zbMath ``contributors.authors`` list
                 with optional keys ``name`` and ``codes``.

        Returns:
            Author instance; ``id`` is a new ``user:`` ID when a name is present
            but no MaRDI Portal entry exists yet.
        '''
        # Get Label
        label = None
        if raw.get('name'):
            label = " ".join(reversed(raw['name'].split(", ")))

        # Get MaRDI Portal ID
        identifier = None

        # Get ORCID ID
        orcid_id = None

        # Get zbMath ID
        zbmath_id = None
        if raw.get('codes'):
            zbmath_id = raw['codes'][0]

        # Get Wikidata ID
        wikidata_id = None

        # Get Description
        description = None
        if label:
            if zbmath_id:
                description = f'scientist (zbMath ID {zbmath_id})'
            else:
                description = 'scientist'

        return cls(
            id = identifier,
            label = label,
            description = description,
            orcid_id = orcid_id,
            zbmath_id = zbmath_id,
            wikidata_id = wikidata_id
        )

    @classmethod
    def from_orcid(cls, raw: str) -> 'Author':
        '''Build an Author instance from an ORCID expanded-search record.

        Args:
            raw: Dict-like entry of the ``expanded-result`` list with
                 ``orcid-id``, ``given-names``, and ``family-names``.

        Returns:
            Author instance; ``id`` is a new ``user:`` ID when a name is present
            but no MaRDI Portal entry exists yet.
        '''

        label = None
        zbmath_id = wikidata_id = None

        # Get Name & ORCID ID
        given = raw.get('given-names')
        family = raw.get('family-names')
        orcid_id = raw.get('orcid-id')
        if given and family:
            label = f"{given} {family}"

        # Get MaRDI Portal ID
        identifier = None

        # Get Description
        description = None
        if label:
            if orcid_id:
                description = f'scientist (ORCID iD {orcid_id})'
            else:
                description = 'scientist'

        return cls(
            id = identifier,
            label = label,
            description = description,
            orcid_id = orcid_id,
            zbmath_id = zbmath_id,
            wikidata_id = wikidata_id
        )


@dataclass
class Journal:
    '''Data Class For Journals'''
    id: str
    issn: str
    label: str
    description: str
    # Wikidata QID of a MaRDI Portal journal (from journal.sparql)
    wikidata_id: str | None = None

    def __post_init__(self):
        '''A new journal (a title, no item of the MaRDI Portal or Wikidata) gets its ``user:`` ID (#118).'''
        if not self.id and self.label:
            self.id = part_id('journal', self.issn, self.wikidata_id, self.label)

    @classmethod
    def from_query(cls, raw: str) -> 'Journal':
        '''Parse a ``<|>``-delimited SPARQL result string into a Journal instance.

        Args:
            raw: Space-and-pipe-delimited string with three to five fields:
                 identifier, label, description, and optionally issn and
                 Wikidata QID.

        Returns:
            Journal instance populated from the parsed fields.
        '''
        raw_splitted = raw.split(" <|> ")

        identifier = raw_splitted[0]
        # Without an English or "mul" label the query gives placeholders (#272)
        label = provided(raw_splitted[1])
        description = provided(raw_splitted[2])
        issn = raw_splitted[3] if len(raw_splitted) >= 4 else None
        wikidata_id = raw_splitted[4] if len(raw_splitted) >= 5 else None

        if not description:
            if issn:
                description = f'scientific journal (ISSN {issn})'
            else:
                description = 'scientific journal'

        return cls(
            id = identifier,
            issn = issn,
            label = label,
            description = description,
            wikidata_id = wikidata_id or None
        )

    @classmethod
    def from_crossref(cls, ids: list, item: list) -> 'Journal':
        '''Build a Journal instance from Crossref ISSN and title data.

        Args:
            ids:  List of ISSN strings from the Crossref response (may be empty).
            item: List of container-title strings from the Crossref response (may be empty).

        Returns:
            Journal instance; ``id`` is a new ``user:`` ID when a title is present
            but no MaRDI Portal entry exists yet.
        '''
        # Get Label
        label = None
        if item:
            label = item[0]

        # Get ISSN
        issn = None
        if ids:
            issn = ids[0]

        # Get MaRDI Portal ID
        identifier = None

        # Get Description
        description = None
        if label:
            if issn:
                description = f'scientific journal (ISSN {issn})'
            else:
                description = 'scientific journal'

        return cls(
            id = identifier,
            issn = issn,
            label = label,
            description = description,
        )

    @classmethod
    def from_datacite(cls, ids: list, item: list) -> 'Journal':
        '''Build a Journal instance from DataCite related-identifier and related-item data.

        Args:
            ids:  List of relatedIdentifier dicts from the DataCite response (may be empty).
            item: List of relatedItem dicts from the DataCite response (may be empty).

        Returns:
            Journal instance; ``id`` is a new ``user:`` ID when a title is present
            but no MaRDI Portal entry exists yet.
        '''
        # Get Label
        label = None
        if item:
            label = (item[0].get('titles') or [{}])[0].get('title')

        # Get ISSN: of the journal the publication is part of or published in (#274), not of
        # one it is derived from or identical to
        issn = next((entry.get('relatedIdentifier') for entry in ids or []
                     if entry.get('relatedIdentifierType') == 'ISSN'
                     and entry.get('relationType') in JOURNAL_RELATIONS and entry.get('relatedIdentifier')), None)

        # Get MaRDI Portal ID
        identifier = None

        # Get Description
        description = None
        if label:
            if issn:
                description = f'scientific journal (ISSN {issn})'
            else:
                description = 'scientific journal'

        return cls(
            id = identifier,
            issn = issn,
            label = label,
            description = description,
        )

    @classmethod
    def from_doi(cls, ids: list, item: str) -> 'Journal':
        '''Build a Journal instance from DOI API ISSN and container-title data.

        Args:
            ids:  List of ISSN strings from the DOI API response (may be empty).
            item: Container-title string from the DOI API response (may be None).

        Returns:
            Journal instance; ``id`` is a new ``user:`` ID when a title is present
            but no MaRDI Portal entry exists yet.
        '''
        # Get Label
        label = None
        if item:
            label = item

        # Get ISSN
        issn = None
        if ids:
            issn = ids[0]

        # Get MaRDI Portal ID
        identifier = None

        # Get Description
        description = None
        if label:
            if issn:
                description = f'scientific journal (ISSN {issn})'
            else:
                description = 'scientific journal'

        return cls(
            id = identifier,
            issn = issn,
            label = label,
            description = description,
        )

    @classmethod
    def from_zbmath(cls, raw: dict) -> 'Journal':
        '''Build a Journal instance from a zbMath source dict.

        Args:
            raw: The ``source`` dict from a zbMath result entry, expected to contain
                 an optional ``series`` list with ``title`` and ``issn`` entries.

        Returns:
            Journal instance; ``id`` is a new ``user:`` ID when a title is present
            but no MaRDI Portal entry exists yet.
        '''
        series = (raw.get('series') or [{}])[0]

        # Get Label
        label = None
        if series.get('title'):
            label = series['title']

        # Get ISSN
        issn = None
        if (series.get('issn') or [{}])[0].get('number'):
            issn = series['issn'][0]['number']

        # Get MaRDI Portal ID
        identifier = None

        # Get Description
        description = None
        if label:
            if issn:
                description = f'scientific journal (ISSN {issn})'
            else:
                description = 'scientific journal'

        return cls(
            id = identifier,
            issn = issn,
            label = label,
            description = description,
        )


@dataclass
class Publication:
    '''Data Class For Publications'''
    id: str | None = None
    label: str | None = None
    description: str | None = None
    entrytype: str | None = None
    title: str | None = None
    date: str | None = None
    volume: str | None = None
    issue: str | None = None
    page: str | None = None
    reference: str | None = None
    journal: list[Journal] = field(default_factory=list)
    authors: list[Author] = field(default_factory=list)
    language: list[Relatant] = field(default_factory=list)
    applies: list[RelatantWithClass] = field(default_factory=list)
    analyzes: list[RelatantWithClass] = field(default_factory=list)
    documents: list[RelatantWithClass] = field(default_factory=list)
    invents: list[RelatantWithClass] = field(default_factory=list)
    studies: list[RelatantWithClass] = field(default_factory=list)
    surveys: list[RelatantWithClass] = field(default_factory=list)
    uses: list[RelatantWithClass] = field(default_factory=list)

    options: ClassVar[dict | None] = None

    @classmethod
    def get_options(cls) -> dict:
        '''Return the cached option-label mapping used by all class generators.

        Returns:
            Dict mapping option keys (e.g. ``'DOI'``) to their display labels,
            loaded once and cached as a class variable.
        '''
        if cls.options is None:
            cls.options = get_options()
        return cls.options

    @classmethod
    def from_query(cls, raw_data: dict) -> 'Publication':
        '''Build a Publication instance from a SPARQL query result list.

        Args:
            raw_data: List of SPARQL result row dicts; the first element is used.
                      Expected keys include ``id``, ``label``, ``description``,
                      ``entrytypelabel``, ``title``, ``date``, ``doi``,
                      ``journalInfo``, ``authorInfos``, and relation keys such as
                      ``applies``, ``analyzes``, ``documents``, etc.

        Returns:
            Publication instance populated from the SPARQL result.
        '''
        options = cls.get_options()
        items = get_items()

        data = raw_data[0]

        publication = {
            # Get ID
            'id': data.get('id', {}).get('value'),
            # Get Label
            'label': data.get('label', {}).get('value'),
            # Get Description
            'description': data.get('description', {}).get('value'),
            # Get Entrytype
            'entrytype': data.get('entrytypelabel', {}).get('value'),
            # Get Language
            'language': (
                [
                    Relatant.from_triple(
                        f"mardi:{items['english']}",
                        "English",
                        "West Germanic language"
                    )
                ]
                if data.get('languagelabel', {}).get('value', '').lower()
                    in {"en", "eng", "english"}
                else []
            ),
            # Get Title
            'title': data.get('title', {}).get('value'),
            # Get Date
            'date': data.get('date', {}).get('value', ''),
            # Get Volume
            'volume': data.get('volume', {}).get('value'),
            # Get Issue
            'issue': data.get('issue', {}).get('value'),
            # Get Page
            'page': data.get('page', {}).get('value'),
            # Get Reference
            'reference': {
                idx: [options['DOI'], data[prop]['value']]
                for idx, prop in enumerate(['doi'])
                if data.get(prop, {}).get('value')
            },
            # Get Journal
            'journal':
                [
                    Journal.from_query(
                        data.get('journalInfo', {}).get('value')
                    )
                ]
                if 'journalInfo' in data else [],
            # Get Authors
            'authors':
                [
                    Author.from_query(
                        author
                    )
                    for author in authors_in_order(data.get('authorInfos', {}).get('value', '').split(" || "))
                    if author
                ]
                if 'authorInfos' in data else [],
            # Get Applies Relation(s)
            'applies': split_value(
                data = data,
                key = 'applies',
                transform = RelatantWithClass.from_query
            ),
            # Get Analyzes Relation(s)
            'analyzes': split_value(
                data = data,
                key = 'analyzes',
                transform = RelatantWithClass.from_query
            ),
            # Get Documents Relation(s)
            'documents': split_value(
                data = data,
                key = 'documents',
                transform = RelatantWithClass.from_query
            ),
            # Get Invents Relation(s)
            'invents': split_value(
                data = data,
                key = 'invents',
                transform = RelatantWithClass.from_query
            ),
            # Get Studies Relation(s)
            'studies': split_value(
                data = data,
                key = 'studies',
                transform = RelatantWithClass.from_query
            ),
            # Get Surveys Relation(s)
            'surveys': split_value(
                data = data,
                key = 'surveys',
                transform = RelatantWithClass.from_query
            ),
            # Get Uses Relation(s)
            'uses': split_value(
                data = data,
                key = 'uses',
                transform = RelatantWithClass.from_query
            ),
        }

        return cls(
            **publication
            )

    @classmethod
    def from_crossref(cls, raw_data: dict) -> 'Publication':
        '''Build a Publication instance from a Crossref API response.

        Args:
            raw_data: Response object whose ``.json()['message']`` contains
                      Crossref metadata fields such as ``title``, ``author``,
                      ``DOI``, ``ISSN``, ``volume``, ``issue``, ``page``,
                      ``published``, and ``container-title``.

        Returns:
            Publication instance populated from the Crossref metadata.
        '''
        options = cls.get_options()
        items = get_items()

        data = raw_data.json().get('message', {})

        publication = {
            # Get ID
            'id': None,
            # Get Label
            'label': _first(data.get('title')),
            # Get Description
            # Class and description from Crossref's type (#224)
            'description': describe(crossref_kind(data), f'doi: {data["DOI"]}' if data.get('DOI') else ''),
            'entrytype': entrytype_of(crossref_kind(data)),
            # Get Language
            'language': (
                [
                    Relatant.from_triple(
                        f"mardi:{items['english']}",
                        "English",
                        "West Germanic language"
                    )
                ]
                if (data.get('language') or '').lower()
                    in {"en", "eng", "english"}
                else []
            ),
            # Get Title
            'title': _first(data.get('title')),
            # Get Date
            'date': date_format(
                _first((data.get('published') or {}).get('date-parts'))
            ),
            # Get Volume
            'volume': data.get('volume'),
            # Get Issue
            'issue': data.get('issue'),
            # Get Page
            'page': _pages(data),
            # Get Reference
            'reference': {
                idx: [options['DOI'], data[prop]]
                for idx, prop in enumerate(['DOI'])
                if data.get(prop, {})
            },
            # Get Journal
            'journal':
                [
                    Journal.from_crossref(
                        data.get('ISSN', []),
                        data.get('container-title', [])
                    )
                ]
                if 'ISSN' in data or 'container-title' in data else [],
            # Get Authors
            'authors':
                [
                    Author.from_crossref(
                        author
                    )
                    for author in data.get('author', [])
                    if author
                ]
                if 'author' in data else [],
        }

        return cls(
            **publication
        )

    @classmethod
    def from_datacite(cls, raw_data: dict) -> 'Publication':
        '''Build a Publication instance from a DataCite API response.

        Args:
            raw_data: Response object whose ``.json()['data']['attributes']`` contains
                      DataCite metadata fields such as ``titles``, ``creators``,
                      ``doi``, ``dates``, ``relatedItems``, and ``relatedIdentifiers``.

        Returns:
            Publication instance populated from the DataCite metadata.
        '''
        options = cls.get_options()
        items = get_items()

        data = raw_data.json().get('data', {}).get('attributes', {})

        publication = {
            # Get ID
            'id': None,
            # Get Label
            'label': (data.get('titles') or [{}])[0].get('title'),
            # Get Description
            # Class and description from DataCite's type (#224)
            'description': describe(datacite_kind(data), f'doi: {data["doi"]}' if data.get('doi') else ''),
            'entrytype': entrytype_of(datacite_kind(data)),
            # Get Language
            'language': (
                [
                    Relatant.from_triple(
                        f"mardi:{items['english']}",
                        "English",
                        "West Germanic language"
                    )
                ]
                if (data.get('language') or '').lower()
                    in {"en", "eng", "english"}
                else []
            ),
            # Get Title
            'title': (data.get('titles') or [{}])[0].get('title'),
            # Get Date
            'date': _datacite_date(data),
            # Get Volume
            'volume': (data.get('relatedItems') or [{}])[0].get('volume'),
            # Get Issue
            'issue': (data.get('relatedItems') or [{}])[0].get('issue'),
            # Get Page
            'page': _datacite_pages(data),
            # Get Reference: the DOI, the arXiv ID of an arXiv paper (#219)
            'reference': _references(options, [('DOI', data.get('doi')), ('ARXIV', _datacite_arxiv_id(data))]),
            # Get Journal
            'journal':
                [
                    Journal.from_datacite(
                        data.get('relatedIdentifiers') or [{}],
                        data.get('relatedItems') or [{}],
                    )
                ]
                if 'relatedIdentifiers' in data or 'relatedItems' in data else [],
            # Get Authors
            'authors':
                [
                    author
                    for author in (Author.from_datacite(creator) for creator in data.get('creators', []) if creator)
                    # Organizations and creators without any name are no authors (#274)
                    if author.label
                ]
                if 'creators' in data else [],
        }

        return cls(
            **publication
        )

    @classmethod
    def from_doi(cls, raw_data: dict) -> 'Publication':
        '''Build a Publication instance from a DOI resolution API response.

        Args:
            raw_data: Response object whose ``.json()`` contains DOI metadata
                      fields such as ``title``, ``author``, ``DOI``, ``ISSN``,
                      ``volume``, ``issue``, ``page``, ``published``, and
                      ``container-title``.

        Returns:
            Publication instance populated from the DOI metadata.
        '''
        options = cls.get_options()
        items = get_items()

        data = raw_data.json()

        publication = {
            # Get ID
            'id': None,
            # Get Label
            'label': data.get('title'),
            # Get Description
            # Class and description from the CSL type (#224)
            'description': describe(doi_kind(data), f'doi: {data["DOI"]}' if data.get('DOI') else ''),
            'entrytype': entrytype_of(doi_kind(data)),
            # Get Language
            'language': (
                [
                    Relatant.from_triple(
                        f"mardi:{items['english']}",
                        "English",
                        "West Germanic language"
                    )
                ]
                if (data.get('language') or '').lower()
                    in {"en", "eng", "english"}
                else []
            ),
            # Get Title
            'title': data.get('title'),
            # Get Date ('issued' is the CSL standard, 'published' Crossref-specific)
            'date': date_format(
                _first((data.get('published') or data.get('issued') or {}).get('date-parts'))
            ),
            # Get Volume
            'volume': data.get('volume'),
            # Get Issue
            'issue': data.get('issue'),
            # Get Page
            'page': _pages(data),
            # Get Reference
            'reference': {
                idx: [options['DOI'], data[prop]]
                for idx, prop in enumerate(['DOI'])
                if data.get(prop, {})
            },
            # Get Journal
            'journal':
                [
                    Journal.from_doi(
                        data.get('ISSN', []),
                        data.get('container-title', [])
                    )
                ]
                if 'ISSN' in data or 'container-title' in data else [],
            # Get Authors
            'authors':
                [
                    Author.from_doi(author)
                    for author in data.get('author', [])
                    if author
                ]
                if 'author' in data else [],
        }

        return cls(
            **publication
        )

    @classmethod
    def from_zbmath(cls, raw_data: dict) -> 'Publication':
        '''Build a Publication instance from a zbMath API response.

        Args:
            raw_data: Response object whose ``.json()['result']`` (a document,
                      or a list of them: the first) contains
                      zbMath metadata fields such as ``title``, ``year``,
                      ``document_type``, ``language``, ``source``, ``links``,
                      and ``contributors``.

        Returns:
            Publication instance populated from the zbMath metadata.
        '''
        options = cls.get_options()
        items = get_items()

        data = _without_placeholders(_first(raw_data.json().get('result')) or {})

        publication = {
            # Get ID
            'id': None,
            # Get Label
            'label': (data.get('title') or {}).get('title'),
            # Get Description
            'description': describe(ARTICLE, (
                f"doi: {doi}"
                if (doi := next(
                    (
                        link.get("identifier")
                        for link in data.get("links", [])
                        if link.get("type") == "doi"
                    ),
                    None,
                ))
                # Without DOI its DE number tells it from namesakes (#219)
                else f"zbMATH DE number {_zbmath_numbers(data)[0]}"
                if _zbmath_numbers(data)[0] else ""
            )),
            # Always a scholarly article, as MaRDI's importer has zbMATH's documents (#224)
            'entrytype': ARTICLE.cls,
            # Get Language
            'language':(
                [
                    Relatant.from_triple(
                        f"mardi:{items['english']}",
                        "English",
                        "West Germanic language"
                    )
                ]
                if any(
                    (code or "").lower() in {"en", "eng", "english"}
                    for code in (data.get("language", {}).get("languages") or [""])
                )
                else []
            ),
            # Get Date
            'date': date_format([data.get('year')]),
            # Get Title
            'title': (data.get('title') or {}).get('title'),
            # Get Volume
            'volume': (_first((data.get('source') or {}).get('series')) or {}).get('volume'),
            # Get Issue
            'issue': (_first((data.get('source') or {}).get('series')) or {}).get('issue'),
            # Get Page
            'page': data.get('source', {}).get('page'),
            # Get Reference: the DOI and the zbMATH numbers (#219); not the arXiv
            # link zbMATH knows, that is the preprint, another publication
            'reference': _references(options, [
                ('DOI', next((link.get('identifier') for link in data.get('links', []) if link.get('type') == 'doi'),
                             None)),
                ('ZBMATH_DE', _zbmath_numbers(data)[0]),
                ('ZBMATH_ZBL', _zbmath_numbers(data)[1]),
            ]),
            # Get Journal
            'journal':
                [
                    Journal.from_zbmath(
                        data.get('source', {})
                    )
                ]
                if 'source' in data else [],
            # Get Authors
            'authors':
                [
                    Author.from_zbmath(author)
                    for author in data.get('contributors', {}).get('authors', [])
                    if author
                ]
                if 'contributors' in data else [],
        }

        return cls(
            **publication
        )
