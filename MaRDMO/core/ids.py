'''The IDs of the items in a project, and what they say (#198).

Every item in a project has an ID: ``mardi:<QID>`` or ``wikidata:<QID>`` for
an item of the MaRDI Portal or Wikidata, ``user:<uuid>`` for an item of the
user's own.  The dropdowns offer "new item" (ID of a page) or the typed
label (relations) to add an own item, both with the option ID "not found",
which never becomes a stored ID
(:func:`~MaRDMO.project.identity.assign_id`).

These are the rules only, without the database: what keeps the IDs right
while a project is answered is in :mod:`MaRDMO.project.identity`, the items
of an export in :mod:`MaRDMO.export.items`.
'''
import re
import uuid
from urllib.parse import unquote

NOT_FOUND = 'not found'
# Text of the option NOT_FOUND in the ID dropdown of a page
NEW_ITEM = 'new item'
SOURCES = ('user', 'mardi', 'wikidata')
# The text of an item answer ends with the source of its item (#226): "Euler method
# (numerical method) [mardi]", "reaction rate [project]".  The tag is the ID's (user: is
# shown as "project"); the interview draws a filled dropdown's layout from it.
SOURCE_TAGS = {'mardi': 'mardi', 'wikidata': 'wikidata', 'user': 'project'}
TAG_RE = re.compile(r' \[(mardi|wikidata|project)\]$')

# A publication is selected by its identifier with a prefix (#158, #219): a DOI, an
# arXiv ID, a zbMATH number (Zbl or DE number) or a Zenodo record (#225, its DOI 10.5281/zenodo.<record>).
# The option of a new publication
# has the ID NEW_PUBLICATION + scheme + ":" + identifier (new_publication_id), which
# the router turns into a user: ID (assign_id)
PUBLICATION_SCHEMES = ('doi', 'arxiv', 'zbmath', 'zenodo')
DOI_PREFIX = 'doi:'
ARXIV_PREFIX = 'arxiv:'
ZBMATH_PREFIX = 'zbmath:'
# Every Zenodo record (a version or the concept of all versions) has the DOI 10.5281/zenodo.<record ID>
ZENODO_DOI_PREFIX = '10.5281/zenodo.'
_ZENODO_LINK_RE = re.compile(r'^(https?://)?(www\.)?zenodo\.org/(records?|doi/10\.5281/zenodo\.)/?', re.IGNORECASE)
NEW_PUBLICATION = 'new:'
NEW_DOI = f'{NEW_PUBLICATION}doi:'
# Links to a DOI that are dropped when pasted after the prefix
_DOI_LINKS = ('https://doi.org/', 'http://doi.org/', 'https://dx.doi.org/', 'http://dx.doi.org/', 'doi.org/')
# Every arXiv paper has the DOI 10.48550/arXiv.<arXiv ID> (DataCite)
ARXIV_DOI_PREFIX = '10.48550/arXiv.'
# Pasted after the prefix: links, "arXiv:", the version, the subject class of an
# old identifier (math.GT/0309136 is math/0309136; the class is not part of it)
_ARXIV_LINK_RE = re.compile(r'^(?:https?://)?(?:www\.|export\.)?arxiv\.org/(?:abs|pdf)/', re.IGNORECASE)
_ARXIV_PDF_RE = re.compile(r'\.pdf$', re.IGNORECASE)
_ARXIV_INNER_PREFIX_RE = re.compile(r'^arxiv:\s*', re.IGNORECASE)
_ARXIV_VERSION_RE = re.compile(r'v\d+$', re.IGNORECASE)
_ARXIV_SUBJECT_CLASS_RE = re.compile(r'^([a-z]+(?:-[a-z]+)?)\.[a-z]{2}/')
# Pasted after the prefix: links (zbmath.org/1406.35106, zbmath.org/?q=an:1406.35106)
# and the "Zbl", "JFM" or "an:" before a number
_ZBMATH_LINK_RE = re.compile(r'^(?:https?://)?(?:www\.)?zbmath\.org/(?:\?q=an(?::|%3A))?', re.IGNORECASE)
_ZBMATH_INNER_PREFIX_RE = re.compile(r'^(?:zbl|jfm|an:)\s*', re.IGNORECASE)


def new_user_id():
    '''Return a new ID for an item of the user's own.'''
    return f'user:{uuid.uuid4()}'


def part_id(kind, *keys):
    '''Return the ``user:`` ID of a new author or journal (*kind*) of a publication.

    The preview writes a publication's authors and journal again each time
    from its citation, so their ID is derived from the first of *keys* that
    is given (ORCID iD, zbMATH ID, Wikidata QID, name; ISSN, Wikidata QID,
    title): the same each time, and the same for the same author in two
    publications.
    '''
    key = next((key for key in keys if key and key != 'None'), '')
    return f'user:{uuid.uuid5(uuid.NAMESPACE_URL, f"mardmo/{kind}/{key}")}'


def is_user_id(identifier):
    '''Return ``True`` if *identifier* is the ID of an item of the user's own.'''
    return bool(identifier) and identifier.startswith('user:')


def is_item_id(identifier):
    '''Return ``True`` if *identifier* is an ID of the form ``<source>:<id>``.'''
    return bool(identifier) and identifier.split(':', 1)[0] in SOURCES and ':' in identifier


def is_portal_item(identifier):
    '''Return ``True`` if *identifier* is the ID of an item of the MaRDI Portal or Wikidata.'''
    return bool(identifier) and identifier.split(':', 1)[0] in ('mardi', 'wikidata') and ':' in identifier


def is_own_item(identifier):
    '''Return ``True`` for an item of the user's own: a ``user:`` ID or "not found".

    Answers never store "not found" (:func:`assign_id`); it is the ID of the
    workflow itself in the export (:func:`~MaRDMO.export.items.unique_items`), and
    of the items of projects made before 0.8.0, which the checks report.
    '''
    return identifier == NOT_FOUND or is_user_id(identifier)


# The ID of the links of a tab whose item was cleared: tab:<section>:<set index>
PLACEHOLDER_PREFIX = 'tab:'


def tab_placeholder(section, set_index):
    '''The ID the links of tab *set_index* of *section* get while it has no item (#186).'''
    return f'{PLACEHOLDER_PREFIX}{section}:{set_index}'


def publication_identifier(text):
    '''The identifier of the text *text* typed for a publication: ``(scheme, identifier)``, or ``None``.

    The scheme is the prefix (:data:`PUBLICATION_SCHEMES`, case does not
    matter): ``doi:10.1000/x``, ``arxiv:2301.01234``, ``zbmath:1406.35106``,
    ``zenodo:10720944``.  A Zenodo record is its DOI (``doi:10.5281/zenodo.10720944``,
    #225); a record ID that is no number stays ``zenodo`` for the validator.
    Spaces around and what is pasted after the prefix are dropped
    (:func:`clean_doi`, :func:`clean_arxiv_id`, :func:`clean_zbmath_number`);
    an arXiv DOI is the arXiv ID (``doi:10.48550/arXiv.2301.01234`` is
    ``arxiv:2301.01234``, the same publication).  The identifier itself is
    not checked: :func:`~MaRDMO.components.validators.identifier_problem` does.
    The source tag of a stored text (``"doi:10.1/x [project]"``, #226) is
    not part of it.
    '''
    prefix, separator, rest = without_tag((text or '').strip()).partition(':')
    scheme = prefix.strip().lower()
    if not separator or scheme not in PUBLICATION_SCHEMES:
        return None
    if scheme == 'doi':
        doi = clean_doi(rest)
        arxiv_id = arxiv_id_of_doi(doi)
        return ('arxiv', arxiv_id) if arxiv_id else ('doi', doi)
    if scheme == 'arxiv':
        return 'arxiv', clean_arxiv_id(rest)
    if scheme == 'zenodo':
        record = clean_zenodo_record(rest)
        return ('doi', zenodo_doi(record)) if record.isdigit() else ('zenodo', record)
    return 'zbmath', clean_zbmath_number(rest)


def publication_doi(text):
    '''The DOI of the identifier *text* typed for a publication (``doi:10.1000/x``), or ``None``.

    An arXiv DOI too (:func:`publication_identifier` takes it for the arXiv
    ID), and a Zenodo record (its DOI); ``None`` for a zbMATH number or a
    Zenodo record ID that is no number.
    '''
    identifier = publication_identifier(text)
    if identifier is None or identifier[0] in ('zbmath', 'zenodo'):
        return None
    return arxiv_doi(identifier[1]) if identifier[0] == 'arxiv' else identifier[1]


def clean_doi(text):
    '''*text* without spaces around and without a link (``https://doi.org/…``); a link's DOI is decoded.

    A link is percent-encoded (``%3C`` for ``<``, ``%23`` for ``#`` in old DOIs).
    '''
    doi = (text or '').strip()
    for link in _DOI_LINKS:
        if doi.lower().startswith(link):
            return unquote(doi[len(link):].strip())
    return doi


def clean_arxiv_id(text):
    '''The arXiv ID in *text*, as the MaRDI Portal has it: without link, ``arXiv:``, version and subject class.

    ``https://arxiv.org/abs/2301.01234v2`` and ``arXiv:2301.01234`` are
    ``2301.01234``; ``math.GT/0309136`` is ``math/0309136``.  Not checked.
    '''
    arxiv_id = _ARXIV_LINK_RE.sub('', (text or '').strip())
    arxiv_id = _ARXIV_PDF_RE.sub('', _ARXIV_INNER_PREFIX_RE.sub('', arxiv_id)).strip()
    arxiv_id = _ARXIV_VERSION_RE.sub('', arxiv_id)
    if '/' in arxiv_id:
        arxiv_id = _ARXIV_SUBJECT_CLASS_RE.sub(r'\1/', arxiv_id.lower())
    return arxiv_id


def clean_zbmath_number(text):
    '''The zbMATH number in *text*: without link and without ``Zbl``, ``JFM`` or ``an:`` before it.

    A DE number (digits only) loses its leading zeros: zbMATH shows a
    document without Zbl number as "Zbl 08060438", its DE number with zeros.
    Not checked.
    '''
    number = _ZBMATH_LINK_RE.sub('', (text or '').strip())
    number = _ZBMATH_INNER_PREFIX_RE.sub('', number).strip()
    if number.isdigit() and number.strip('0'):
        number = number.lstrip('0')
    return number


def clean_zenodo_record(text):
    '''The Zenodo record ID in *text*: without a link (``https://zenodo.org/records/…``) or DOI prefix.  Not checked.'''
    record = _ZENODO_LINK_RE.sub('', (text or '').strip())
    if record.lower().startswith(ZENODO_DOI_PREFIX):
        record = record[len(ZENODO_DOI_PREFIX):]
    return record.strip().rstrip('/')


def zenodo_doi(record):
    '''The DOI of the Zenodo record *record* (``10.5281/zenodo.10720944``).'''
    return f'{ZENODO_DOI_PREFIX}{record}'


def zenodo_record(doi):
    '''The record ID of the Zenodo DOI *doi* (any case), or ``None`` for another DOI (#225).'''
    doi = (doi or '').strip()
    if not doi.lower().startswith(ZENODO_DOI_PREFIX):
        return None
    record = doi[len(ZENODO_DOI_PREFIX):]
    return record if record.isdigit() else None


def zbmath_kind(number):
    '''``"zbl"`` for a Zbl number (with a dot: ``1406.35106``, JFM ``31.0068.03``), else ``"de"`` (``7000289``).'''
    return 'zbl' if '.' in (number or '') else 'de'


def arxiv_doi(arxiv_id):
    '''The DOI of the arXiv paper *arxiv_id* (``10.48550/arXiv.2301.01234``).'''
    return f'{ARXIV_DOI_PREFIX}{arxiv_id}'


def arxiv_id_of_doi(doi):
    '''The arXiv ID of the arXiv DOI *doi* (any case), or ``None`` for another DOI.'''
    doi = (doi or '').strip()
    if not doi.lower().startswith(ARXIV_DOI_PREFIX.lower()):
        return None
    return clean_arxiv_id(doi[len(ARXIV_DOI_PREFIX):]) or None


def identifier_text(scheme, identifier):
    '''The text of the identifier as the user types it and the field of a new publication shows it: ``arxiv:2301.01234``.'''
    return f'{scheme}:{identifier}'


def new_publication_id(scheme, identifier):
    '''The ID of the dropdown option of a new publication with *identifier* (``new:arxiv:2301.01234``).'''
    return f'{NEW_PUBLICATION}{scheme}:{identifier}'


def new_publication(external_id):
    '''``(scheme, identifier)`` of the option ID of a new publication (:func:`new_publication_id`), or ``None``.'''
    if not (external_id or '').startswith(NEW_PUBLICATION):
        return None
    scheme, separator, identifier = external_id[len(NEW_PUBLICATION):].partition(':')
    return (scheme, identifier) if separator and scheme in PUBLICATION_SCHEMES else None


def without_tag(text):
    '''*text* without the source tag at its end (#226), if it has one: ``"doi:10.1/x [project]"`` → ``"doi:10.1/x"``.

    For the identifier of a publication and a dropdown's search, which need
    the text only; the parts of an item's text: :func:`~MaRDMO.core.values.extract_parts`.
    '''
    found = TAG_RE.search(text or '')
    return text[:found.start()].rstrip() if found else text


def source_tag(identifier):
    '''The source tag of the item *identifier* (``mardi``, ``wikidata``, ``project``), or ``None`` (#226).'''
    return SOURCE_TAGS.get((identifier or '').split(':', 1)[0]) if ':' in (identifier or '') else None


def item_text(name, description, identifier=None):
    '''Return the text of an answer that refers to the item *identifier*, as the dropdowns show it.

    ``"Label (Description) [source]"`` (#226): the source tag of the ID
    (:func:`source_tag`), from which the interview draws the layout of a
    filled dropdown; without description ``"Label [source]"``, or
    ``"Label () [source]"`` where the label ends with a bracket itself, so
    that the text says what is label
    (:func:`~MaRDMO.core.values.extract_parts`).  Without *identifier* (a
    text that is not stored) no tag.
    '''
    tag = source_tag(identifier)
    if not tag:
        return f'{name} ({description})' if description else name
    if description:
        return f'{name} ({description}) [{tag}]'
    return f'{name} () [{tag}]' if (name or '').endswith(')') else f'{name} [{tag}]'


def retag(text, identifier):
    '''*text* of an item answer with the tag of the item *identifier*, when the answer's ID changes (#226).

    A tagged text keeps its label and description; a text without tag is a
    new item's label as typed (#129) or an answer saved before the tag.
    Without a tag for *identifier* (no item ID) the text stays.
    '''
    tag = source_tag(identifier)
    if not tag or not text:
        return text
    found = TAG_RE.search(text)
    if found:
        return f'{text[:found.start()]} [{tag}]'
    if is_user_id(identifier):
        return item_text(text, '', identifier)
    return f'{text} [{tag}]'


