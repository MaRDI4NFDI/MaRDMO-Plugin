'''Pre-save validators for MaRDMO questionnaire values.

Each validator receives an RDMO ``Value`` instance and raises
``rest_framework.exceptions.ValidationError`` when the value is rejected.
The catalogs register them for their questions (``catalog.py``,
:attr:`~MaRDMO.core.catalogs.Registration.validators`); :mod:`MaRDMO.builders`
builds the map.

Provides:

- :func:`validate_short_description` — rejects descriptions longer than the maximum length
- :func:`validate_qudt_id`           — rejects QUDT IDs not matching the expected format
- :func:`validate_doi`               — rejects DOI text not matching the expected format
- :func:`validate_single_line`       — rejects line breaks in textarea answers exported as text
- :func:`validate_url`               — rejects URLs that can never become valid while typing
- :func:`validate_swmath`            — rejects swMATH IDs that are not numbers
- :func:`validate_reference`         — DOI, URL or swMATH check, depending on the selected option
- :func:`validate_archive_year`      — rejects archival years that can never become four digits
- :func:`validate_count`             — rejects counts (nodes, CPUs, cores) that are not whole numbers
- :func:`validate_data_size`         — rejects data sizes that are not numbers (whole for items)

Shared rules, also used by the documentation checker (:mod:`~MaRDMO.export.checks`)
and the preview templates (:mod:`~MaRDMO.templatetags.mardmo_tags`), so that
all three always agree:

- :func:`short_description_problem` — what is wrong with a short description
- :func:`has_equivalence_sign`      — whether a defining formula contains ``≡``
- :func:`normalize_formula`         — a formula as one line, as checked and exported
- :func:`formula_comment_problem`   — a ``%`` comment that joining the lines would break
- :func:`url_problem`               — what is wrong with a complete URL
- :func:`url_typing_problem`        — progressive URL check while typing (pre-save)
- :func:`doi_problem`               — what is wrong with a complete DOI
- :func:`arxiv_problem`             — what is wrong with an arXiv ID
- :func:`zbmath_problem`            — what is wrong with a zbMATH number
- :func:`identifier_problem`        — what is wrong with a publication's identifier
- :func:`swmath_problem`            — what is wrong with a swMATH work ID
- :func:`archive_year_problem`      — what is wrong with a complete archival year
- :func:`count_problem`             — what is wrong with a count (whole number ≥ 1)
- :func:`size_problem`              — what is wrong with a data size
'''

import ipaddress
import re
from urllib.parse import urlsplit

from django.utils.text import format_lazy
from django.utils.translation import gettext, gettext_lazy as _, gettext_noop as N_
from rest_framework.exceptions import ValidationError

from ..core.config import get_options
from ..core.ids import (
    clean_arxiv_id,
    clean_doi,
    clean_zbmath_number,
    is_arxiv_link,
    is_own_item,
    publication_identifier,
    zbmath_kind,
)
from ..core.patterns import (
    ARXIV_ID_RE,
    ZBL_RE,
    ZBMATH_DE_RE,
    DOI_RE,
    DOI_STRICT_RE,
    LINE_BREAK_RE,
    QUDT_ID_RE,
    SWMATH_ID_RE,
    COUNT_RE,
    COUNT_STRICT_RE,
    FORMULA_WHITESPACE_RE,
    SIZE_RE,
    SIZE_STRICT_RE,
    TEX_COMMENT_RE,
    URL_FORBIDDEN_CHARS_RE,
    URL_HOST_RE,
    YEAR_RE,
    YEAR_STRICT_RE,
)

SHORT_DESCRIPTION_MAX_LENGTH = 2000

# Encodings of the equivalence sign accepted in defining formulas
# (MathML from the portal or LaTeX entered by users)
EQUIVALENCE_SIGNS = ('>≡</', '>&#x2261;</', '>&equiv;</', '\\equiv', '\\Equiv')


def short_description_problem(description, name):
    '''Return what is wrong with an entity's short description, or ``None``.

    Args:
        description: Short description text (may be empty or ``None``).
        name:        Name of the same entity.

    Returns:
        ``'missing'``, ``'too_long'`` (more than
        :data:`SHORT_DESCRIPTION_MAX_LENGTH` characters), ``'same_as_name'``,
        or ``None`` if the description is fine.
    '''
    if not description:
        return 'missing'
    if len(description) > SHORT_DESCRIPTION_MAX_LENGTH:
        return 'too_long'
    if description == name:
        return 'same_as_name'
    return None


URL_MAX_LENGTH = 500

# Schemes accepted for URLs: web pages, and additionally version-control and
# file-transfer schemes for source code repositories (as used on Wikidata)
WEB_URL_SCHEMES = ('http', 'https')
REPOSITORY_URL_SCHEMES = WEB_URL_SCHEMES + ('git', 'ssh', 'svn', 'cvs', 'bzr', 'ftp')


def url_schemes(option_uri):
    '''Return the URL schemes allowed for a reference/documentation option.

    Source code repository URLs may also use version-control schemes; every
    other URL must be a web address.
    '''
    if option_uri == get_options().get('SOURCECODE_URL'):
        return REPOSITORY_URL_SCHEMES
    return WEB_URL_SCHEMES


def _scheme_message(schemes):
    '''Return the "must start with" message for *schemes*.'''
    if schemes == WEB_URL_SCHEMES:
        return gettext('URL must start with http:// or https://')
    return gettext('URL must start with http://, https://, git://, ssh://, svn://, cvs://, bzr:// or ftp://')


def _common_url_problem(url):
    '''Problems that make a URL invalid no matter how it continues.'''
    if len(url) > URL_MAX_LENGTH:
        return gettext('URL must not be longer than {length} characters').format(length=URL_MAX_LENGTH)
    if any(char.isspace() for char in url):
        return gettext('URL must not contain spaces')
    if URL_FORBIDDEN_CHARS_RE.search(url):
        return gettext('URL contains characters that are not allowed (< > " { } | \\ ^ `)')
    return None


def url_problem(url, schemes=WEB_URL_SCHEMES):
    '''Return what is wrong with a complete URL, or ``None`` if it is valid.

    Used by the preview, the documentation checker, and the export.  Leading
    and trailing whitespace is ignored (it is trimmed on export).

    Args:
        url:     URL text (empty or ``None`` is not checked here).
        schemes: Allowed schemes, see :func:`url_schemes`.

    Returns:
        A message for the user, or ``None``.
    '''
    url = (url or '').strip()
    if not url:
        return None
    problem = _common_url_problem(url)
    if problem:
        return problem
    parts = urlsplit(url)
    if parts.scheme.lower() not in schemes or not url.lower().startswith(f'{parts.scheme.lower()}://'):
        return _scheme_message(schemes)
    try:
        host, _port = parts.hostname or '', parts.port
    except ValueError:
        return gettext('URL contains an invalid port')
    try:
        ipaddress.ip_address(host)
    except ValueError:
        if not URL_HOST_RE.match(host):
            return gettext('URL needs a domain such as example.org')
    return None


def url_typing_problem(url, schemes=WEB_URL_SCHEMES):
    '''Return what is wrong with a URL that is still being typed, or ``None``.

    Progressive variant of :func:`url_problem` for the pre-save validator:
    only rejects what can never become valid by typing on (spaces inside,
    forbidden characters, a beginning that cannot lead to an allowed scheme,
    excessive length), so ``h``, ``https:`` or ``https://exa`` are accepted.
    '''
    url = (url or '').strip()
    if not url:
        return None
    problem = _common_url_problem(url)
    if problem:
        return problem
    lowered = url.lower()
    if '://' in lowered:
        scheme = lowered.split('://', 1)[0]
        if scheme not in schemes:
            return _scheme_message(schemes)
    elif not any(f'{scheme}://'.startswith(lowered) for scheme in schemes):
        return _scheme_message(schemes)
    return None


def _looks_like_link(text):
    '''Return ``True`` if *text* looks like a pasted link instead of a bare identifier.'''
    lowered = text.lower()
    return lowered.startswith(('http:', 'https:', 'www.', 'doi:')) or '.org/' in lowered


def doi_problem(doi):
    '''Return what is wrong with a complete DOI, or ``None`` if it is valid.

    Used by the preview, the documentation checker, and the export (the
    pre-save validator uses the progressive :data:`~MaRDMO.core.patterns.DOI_RE`).
    '''
    doi = (doi or '').strip()
    if not doi:
        return None
    if _looks_like_link(doi):
        return gettext('Enter only the DOI (e.g. 10.1000/xyz123), not the link')
    if not DOI_STRICT_RE.match(doi):
        return gettext('DOI must have the form 10.XXXX/suffix (e.g. 10.1000/xyz123)')
    return None


def arxiv_problem(arxiv_id):
    '''Return what is wrong with an arXiv ID (as :func:`~MaRDMO.core.ids.clean_arxiv_id` gives it), or ``None``.'''
    arxiv_id = (arxiv_id or '').strip()
    if not arxiv_id or ARXIV_ID_RE.match(arxiv_id):
        return None
    if _looks_like_link(arxiv_id):
        return gettext('Enter only the arXiv ID (e.g. 2301.01234), not the link')
    return gettext('arXiv ID must have the form YYMM.NNNNN (e.g. 2301.01234) or archive/YYMMNNN '
                   '(e.g. math/0601001)')


def zbmath_problem(number):
    '''Return what is wrong with a zbMATH number (Zbl or DE number), or ``None`` if it is valid.'''
    number = (number or '').strip()
    if not number or (ZBL_RE if zbmath_kind(number) == 'zbl' else ZBMATH_DE_RE).match(number):
        return None
    if _looks_like_link(number):
        return gettext('Enter only the zbMATH number (e.g. 1406.35106), not the link')
    return gettext('zbMATH number must be a Zbl number (e.g. 1406.35106) or a zbMATH DE number (e.g. 7000289)')


def zenodo_problem(record):
    '''Return what is wrong with a Zenodo record ID, or ``None`` if it is valid (a number, #225).'''
    record = (record or '').strip()
    if not record or record.isdigit():
        return None
    return gettext(_IDENTIFIER_FORMS['zenodo'])


# What is wrong with each identifier of a publication, and its name in messages
_IDENTIFIER_PROBLEMS = {'doi': doi_problem, 'arxiv': arxiv_problem, 'zbmath': zbmath_problem,
                        'zenodo': zenodo_problem}
IDENTIFIER_NAMES = {'doi': N_('DOI'), 'arxiv': N_('arXiv ID'), 'zbmath': N_('zbMATH number'),
                    'zenodo': N_('Zenodo record ID')}
_IDENTIFIER_FORMS = {
    'doi': N_('DOI must have the form 10.XXXX/suffix (e.g. 10.1000/xyz123)'),
    'arxiv': N_('arXiv ID must have the form YYMM.NNNNN (e.g. 2301.01234) or archive/YYMMNNN (e.g. math/0601001)'),
    'zbmath': N_('zbMATH number must be a Zbl number (e.g. 1406.35106) or a zbMATH DE number (e.g. 7000289)'),
    'zenodo': N_('Zenodo record ID must be a number (e.g. 10720944)'),
}


# The message for an identifier typed after the prefix of another (#276)
_OTHER_SCHEME = {
    'doi': N_('This is a DOI: type doi:{identifier} instead'),
    'arxiv': N_('This is an arXiv ID: type arxiv:{identifier} instead'),
    'zbmath': N_('This is a zbMATH number: type zbmath:{identifier} instead'),
}
_DOI_PREFIX_RE = re.compile(r'^doi:\s*', re.IGNORECASE)
_ZBMATH_MARK_RE = re.compile(r'^(?:zbl|jfm)\s|zbmath\.org/', re.IGNORECASE)


def other_identifier(scheme, identifier):
    '''``(scheme, identifier)`` of what *identifier*, typed after *scheme*'s prefix, clearly is instead, or ``None``.

    Clearly means by its own mark (#276): ``arXiv:`` or an arXiv link, ``Zbl``,
    ``JFM`` or a zbMATH link, a DOI (``10.…/…``, also with ``doi:`` or as a
    link).  zbMATH shows a preprint record with its arXiv ID where the Zbl
    number would be, so ``zbmath:arXiv:2103.01068`` is the arXiv ID.  A bare
    number such as ``1406.35106`` may be a Zbl number or an arXiv ID: it is
    left to the scheme typed.  The other identifier must be valid itself.
    '''
    text = (identifier or '').strip()
    candidates = []
    if text.lower().startswith('arxiv:') or is_arxiv_link(text):
        candidates.append(('arxiv', clean_arxiv_id(text)))
    if _ZBMATH_MARK_RE.search(text):
        candidates.append(('zbmath', clean_zbmath_number(text)))
    if '/' in text:
        candidates.append(('doi', clean_doi(_DOI_PREFIX_RE.sub('', text))))
    for other, value in candidates:
        if other != scheme and value and _IDENTIFIER_PROBLEMS[other](value) is None:
            return other, value
    return None


def identifier_problem(scheme, identifier):
    '''Return what is wrong with the identifier of a publication (*scheme* ``doi``, ``arxiv``, ``zbmath``, ``zenodo``), or ``None``.

    Missing is wrong too: the form it must have.  An identifier of another
    kind (:func:`other_identifier`) says which prefix to type instead.
    '''
    if not (identifier or '').strip():
        return gettext(_IDENTIFIER_FORMS[scheme])
    problem = _IDENTIFIER_PROBLEMS[scheme](identifier)
    if problem:
        other = other_identifier(scheme, identifier)
        if other:
            return gettext(_OTHER_SCHEME[other[0]]).format(identifier=other[1])
    return problem


def swmath_problem(swmath_id):
    '''Return what is wrong with a swMATH work ID, or ``None`` if it is valid.

    swMATH IDs are numbers; the same rule applies while typing and when
    complete, so it is used by all four places (pre-save, preview, checks,
    export).
    '''
    swmath_id = (swmath_id or '').strip()
    if not swmath_id:
        return None
    if _looks_like_link(swmath_id) or '/' in swmath_id:
        return gettext('Enter only the swMATH number (e.g. 7554), not the link')
    if not SWMATH_ID_RE.match(swmath_id):
        return gettext('swMATH ID must be a number (e.g. 7554)')
    return None


def archive_year_problem(year):
    '''Return what is wrong with a complete archival year, or ``None`` if it is valid.

    Used by the preview, the documentation checker, and the export (the
    pre-save validator uses the progressive :data:`~MaRDMO.core.patterns.YEAR_RE`).
    '''
    year = str(year or '').strip()
    if not year:
        return None
    if not YEAR_STRICT_RE.match(year):
        return gettext('Archival year must be a 4-digit year (e.g. 2030)')
    return None


def has_equivalence_sign(formula):
    '''Return ``True`` if *formula* contains an equivalence sign (``\\equiv`` or ``≡``).'''
    return isinstance(formula, str) and any(sign in formula for sign in EQUIVALENCE_SIGNS)


def normalize_formula(tex):
    '''Return *tex* as one line: line breaks and tabs become spaces, outer whitespace is removed.

    The MaRDI Portal rejects line breaks, tabs and leading/trailing whitespace
    in math values.  TeX reads a line break as a space, so the formula keeps
    its meaning (``\\\\`` line breaks are untouched), except after a ``%``
    comment, see :func:`formula_comment_problem`.  Used by the TeX check and
    the export.
    '''
    return FORMULA_WHITESPACE_RE.sub(' ', str(tex or '')).strip()


# What element_symbol_problems() reports, for the checks and the preview
ELEMENT_SYMBOL_MESSAGES = {
    'several': N_('stands for several quantities (in MaRDMO a symbol stands for exactly one quantity; '
                  'properties belong to the quantity)'),
    'duplicate': N_('appears twice with the same quantity'),
}


def _quantity_key(quantity):
    '''What makes two element quantities the same: the portal or Wikidata ID, else name and description.'''
    if not isinstance(quantity, dict):
        return None
    identifier = quantity.get('ID') or ''
    if identifier and not is_own_item(identifier):
        return identifier
    if not quantity.get('Name'):
        return None
    return ('own', quantity['Name'].strip().lower(), (quantity.get('Description') or '').strip())


def element_symbol_problems(elements):
    '''Return ``{element key: problem}`` for symbols that do not stand for exactly one quantity.

    *elements* is the symbol table of one formula or one quantity definition
    (``{key: {'symbol': ..., 'quantity': {...}}}``); it is shared by all of
    its formula fields, so a symbol must stand for one quantity in all of
    them.  Symbols are compared as the export writes them
    (:func:`normalize_formula`); elements without a symbol or quantity are
    left to the checks for missing information.  Several symbols for one
    quantity are fine (``k_1``, ``k_2`` for a rate constant).

    Returns:
        ``'several'`` for every element whose symbol stands for more than
        one quantity, ``'duplicate'`` for the second and later elements with
        the same symbol and the same quantity.
    '''
    quantities = {}
    seen = set()
    duplicates = set()
    for key, element in (elements or {}).items():
        if not isinstance(element, dict):
            continue
        symbol = normalize_formula(element.get('symbol'))
        quantity = _quantity_key(element.get('quantity'))
        if not symbol or quantity is None:
            continue
        quantities.setdefault(symbol, set()).add(quantity)
        if (symbol, quantity) in seen:
            duplicates.add(key)
        seen.add((symbol, quantity))
    problems = {}
    for key, element in (elements or {}).items():
        if not isinstance(element, dict):
            continue
        symbol = normalize_formula(element.get('symbol'))
        if len(quantities.get(symbol, ())) > 1:
            problems[key] = 'several'
        elif key in duplicates:
            problems[key] = 'duplicate'
    return problems


def formula_comment_problem(tex):
    '''Return what is wrong with a multi-line formula containing a ``%`` comment, or ``None``.

    A comment runs to the end of its line; once the lines are joined for the
    export it would hide the rest of the formula.  ``\\%`` (a percent sign)
    is fine.
    '''
    if isinstance(tex, str) and LINE_BREAK_RE.search(tex) and TEX_COMMENT_RE.search(tex):
        return gettext('contains a % comment, which would hide the rest of the formula (use \\% for a percent sign)')
    return None


def validate_single_line(instance):
    '''Reject text containing line breaks.

    Registered for textarea answers (and textarea option inputs) that are
    exported as single-line text statements; the MaRDI Portal rejects line
    breaks in those values.

    Args:
        instance: RDMO ``Value`` instance about to be saved.

    Raises:
        ValidationError: when ``instance.text`` contains a line break.
    '''
    if instance.text and LINE_BREAK_RE.search(instance.text):
        raise ValidationError({
            'text': [_(
                'Line breaks are not allowed here: the MaRDI Portal stores'
                ' this answer as single-line text.'
            )]
        })


def validate_short_description(instance):
    '''Reject a short description that exceeds the maximum length.

    Args:
        instance: RDMO ``Value`` instance about to be saved.

    Raises:
        ValidationError: when ``instance.text`` exceeds
            :data:`SHORT_DESCRIPTION_MAX_LENGTH` characters.
    '''
    if instance.text and len(instance.text) > SHORT_DESCRIPTION_MAX_LENGTH:
        raise ValidationError({
            'text': [format_lazy(
                _('Short description must not exceed {max_length} characters.'),
                max_length=SHORT_DESCRIPTION_MAX_LENGTH,
            )]
        })


def validate_qudt_id(instance):
    '''Reject a QUDT reference ID that does not match the expected format.

    The ID must start with an uppercase letter, optionally followed by letters,
    underscores, or hyphens (e.g. ``SpeedOfLight``, ``MassOfElectron``).
    A single uppercase letter is accepted to avoid false errors during incremental
    typing; completeness is enforced by the documentation checker.

    Skips validation when no option or no text is present — the option being
    set indicates the user has committed to a reference type; only then is the
    text format enforced.

    Args:
        instance: RDMO ``Value`` instance about to be saved.

    Raises:
        ValidationError: when both ``instance.option`` and ``instance.text``
            are set and ``instance.text`` does not match
            ``^[A-Z][a-zA-Z_\\-]*$``.
    '''
    if not instance.option or not instance.text:
        return
    if not QUDT_ID_RE.match(instance.text):
        raise ValidationError({
            'text': [_(
                'Invalid QUDT ID. Must start with an uppercase letter'
                ' and contain only letters, underscores, or hyphens'
                ' (e.g. SpeedOfLight).'
            )]
        })


def validate_doi(instance):
    '''Reject a DOI that does not match the expected format.

    Validates incrementally as the user types: accepts ``1``, ``10``, ``10.``,
    ``10.1234``, ``10.1234/``, ``10.1234/suffix`` — each a valid prefix of a
    complete DOI.  Completeness (``10.NNNN/suffix``) is enforced by the
    documentation checker via a strict regex.

    Triggers only when the selected option is the DOI option or the
    ``YesText`` option (Data Set "To Publish") and text is non-empty.

    Args:
        instance: RDMO ``Value`` instance about to be saved.

    Raises:
        ValidationError: when both ``instance.option`` and ``instance.text``
            are set, the option is a DOI-entry option, and ``instance.text``
            does not match ``^1(0(\\.\\d*(/\\S*)?)?)?$``.
    '''
    if not instance.option or not instance.text:
        return
    opts = get_options()
    if instance.option.uri not in (opts.get('DOI'), opts.get('YesText')):
        return
    if _looks_like_link(instance.text.strip()):
        raise ValidationError({
            'text': [_('Enter only the DOI (e.g. 10.1000/xyz123), not the link.')]
        })
    if not DOI_RE.match(instance.text.strip()):
        raise ValidationError({
            'text': [_('Invalid DOI. Expected format: 10.XXXX/suffix (e.g. 10.1000/xyz123).')]
        })


def validate_publication_id(instance):
    '''Reject a publication typed by an identifier that is not valid (#158, #219).

    A publication is selected by its identifier with its prefix (``doi:``,
    ``arxiv:``, ``zbmath:``); the dropdown offers an invalid one too, so
    that saving it gives the reason.  Publications of the MaRDI Portal and
    Wikidata (their label as text) are not checked.

    Raises:
        ValidationError: when the text is an identifier with a prefix that
            is missing or not complete and valid.
    '''
    identifier = publication_identifier(instance.text)
    if identifier is None:
        return
    scheme, value = identifier
    problem = identifier_problem(scheme, value)
    if problem:
        raise ValidationError({'text': [gettext('Invalid {identifier}: {problem}').format(
            identifier=gettext(IDENTIFIER_NAMES[scheme]), problem=problem)]})


def validate_url(instance):
    '''Reject a URL that can never become valid while it is being typed.

    Triggers only for the URL options (source code repository URL,
    described-at URL, documentation URL) with non-empty text; uses the
    progressive :func:`url_typing_problem`, completeness is enforced by the
    documentation checker and the export.

    Args:
        instance: RDMO ``Value`` instance about to be saved.

    Raises:
        ValidationError: when the URL text can no longer become valid.
    '''
    if not instance.option or not instance.text:
        return
    opts = get_options()
    if instance.option.uri not in (opts.get('SOURCECODE_URL'), opts.get('DESCRIPTION_URL'), opts.get('URL')):
        return
    problem = url_typing_problem(instance.text, url_schemes(instance.option.uri))
    if problem:
        raise ValidationError({'text': [problem]})


def validate_swmath(instance):
    '''Reject a swMATH work ID that is not a number.

    Triggers only for the swMATH option with non-empty text.

    Args:
        instance: RDMO ``Value`` instance about to be saved.

    Raises:
        ValidationError: when the text is not a plain number.
    '''
    if not instance.option or not instance.text:
        return
    if instance.option.uri != get_options().get('SWMATH'):
        return
    problem = swmath_problem(instance.text)
    if problem:
        raise ValidationError({'text': [problem]})


def count_problem(value):
    '''Return what is wrong with a count (nodes, CPUs, cores, items), or ``None``.

    A count is a whole number of at least 1 without leading zeros.  Used by
    the preview, the documentation checker, and the export.
    '''
    text = str(value or '').strip()
    if not text:
        return None
    if not text.isascii() or not text.isdigit():
        return gettext('must be a whole number (e.g. 4)')
    if int(text) == 0:
        return gettext('must be at least 1')
    if not COUNT_STRICT_RE.match(text):
        return gettext('must not start with 0 (e.g. 8 instead of 08)')
    return None


def size_problem(value, integer=False):
    '''Return what is wrong with a data size, or ``None`` if it is valid.

    Args:
        value:   Size text.
        integer: ``True`` for the unit "items", which needs a whole number.
    '''
    if integer:
        return count_problem(value)
    text = str(value or '').strip()
    if not text:
        return None
    if ',' in text:
        return gettext('use a dot as decimal separator (e.g. 1.5)')
    if not SIZE_STRICT_RE.match(text):
        if SIZE_STRICT_RE.match(text.lstrip('0')) and text.lstrip('0')[:1] not in ('', '.'):
            return gettext('must not start with 0 (e.g. 7.5 instead of 07.5)')
        return gettext('must be a number (e.g. 12 or 1.5)')
    if float(text) == 0:
        return gettext('must be greater than 0')
    return None


def validate_count(instance):
    '''Reject a count (nodes, CPUs, cores) that can never become a whole number ≥ 1.

    Args:
        instance: RDMO ``Value`` instance about to be saved.

    Raises:
        ValidationError: when the text contains anything but digits or starts with 0.
    '''
    text = (instance.text or '').strip()
    if text and not COUNT_RE.match(text):
        raise ValidationError({'text': [
            _('Enter a whole number of at least 1 without leading zeros (e.g. 4).')
        ]})


def validate_data_size(instance):
    '''Reject a data size that can never become valid for the selected unit.

    Whole numbers for the unit "items", otherwise decimals with a dot
    (``1.`` is accepted while typing).

    Args:
        instance: RDMO ``Value`` instance about to be saved.

    Raises:
        ValidationError: when the text cannot become a valid size.
    '''
    text = (instance.text or '').strip()
    if not instance.option or not text:
        return
    if instance.option.uri == get_options().get('items'):
        if not COUNT_RE.match(text):
            raise ValidationError({'text': [
                _('Enter the number of items as a whole number of at least 1 (e.g. 250).')
            ]})
        return
    if ',' in text:
        raise ValidationError({'text': [_('Use a dot as decimal separator (e.g. 1.5).')]})
    if not SIZE_RE.match(text):
        raise ValidationError({'text': [_('Enter the size as a number (e.g. 12 or 1.5).')]})


def validate_archive_year(instance):
    '''Reject an archival year that can never become a 4-digit year.

    Triggers only for the ``YesText`` option (Data Set "To Archive") with
    non-empty text; up to four digits are accepted while typing.

    Args:
        instance: RDMO ``Value`` instance about to be saved.

    Raises:
        ValidationError: when the text contains anything but up to four digits.
    '''
    if not instance.option or not instance.text:
        return
    if instance.option.uri != get_options().get('YesText'):
        return
    if not YEAR_RE.match(instance.text.strip()):
        raise ValidationError({
            'text': [_('Archival year must be a 4-digit year (e.g. 2030).')]
        })


def validate_reference(instance):
    '''Validate a reference or documentation answer: DOI, URL, or swMATH ID, depending on the option.

    Registered for questions whose options include several of these entries;
    each validator only reacts to its own options.
    '''
    validate_doi(instance)
    validate_url(instance)
    validate_swmath(instance)
