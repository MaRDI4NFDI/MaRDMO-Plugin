'''Compiled regular expressions shared across MaRDMO modules.

Two families of patterns are defined here, each in a lenient and a strict
variant:

QUDT identifier patterns
------------------------
- :data:`QUDT_ID_RE`        — lenient, used in pre-save validation
  (:mod:`~MaRDMO.components.validators`).  Accepts a single uppercase letter so that
  incremental typing is not rejected before the user has finished.
- :data:`QUDT_ID_STRICT_RE` — strict, used in the documentation checker
  (:mod:`~MaRDMO.model.checks`) and portal importer (:mod:`~MaRDMO.components.fill.adders`).
  Requires at least two characters so that a lone capital letter is flagged as
  incomplete.

DOI patterns
------------
- :data:`DOI_RE`        — progressive, used in pre-save validation
  (:mod:`~MaRDMO.components.validators`).  Accepts every valid prefix character by
  character (``1``, ``10``, ``10.``, ``10.1234``, ``10.1234/``,
  ``10.1234/suffix``) so the user is not blocked while still typing.
- :data:`DOI_STRICT_RE` — strict, used in the documentation checker
  (:mod:`~MaRDMO.workflow.checks`).  Requires the complete
  ``10.NNNN/suffix`` form.

Publication identifier patterns (#219)
--------------------------------------
- :data:`ARXIV_ID_RE`  — an arXiv ID, new style (``2301.01234``) or old
  style (``math/0601001``), as :func:`~MaRDMO.core.ids.clean_arxiv_id` gives it.
- :data:`ZBL_RE`       — a Zbl number (``1406.35106``) or JFM number (``31.0068.03``).
- :data:`ZBMATH_DE_RE` — a zbMATH DE number (``7000289``).

They check a complete identifier only: a publication is selected from a
dropdown, never typed into a field that is checked while typing.

Single-line text pattern
------------------------
- :data:`LINE_BREAK_RE` — line breaks, which the MaRDI Portal rejects in
  text values.
'''

import re

# ---------------------------------------------------------------------------
# QUDT identifier patterns
# ---------------------------------------------------------------------------

QUDT_ID_RE = re.compile(r'^[A-Z][a-zA-Z_\-]*$')
'''Lenient QUDT ID pattern (pre-save).

Matches an uppercase letter optionally followed by letters, underscores, or
hyphens.  The trailing quantifier is ``*`` (zero or more) so that a single
capital letter — the very first character the user types — is accepted without
error.  The strict variant enforces at least one additional character.
'''

QUDT_ID_STRICT_RE = re.compile(r'^[A-Z][a-zA-Z_\-]+$')
'''Strict QUDT ID pattern (documentation checker and portal importer).

Same character set as :data:`QUDT_ID_RE` but requires at least one character
after the initial uppercase letter (``+`` instead of ``*``), ensuring that a
lone capital is rejected as an incomplete identifier.
'''

# ---------------------------------------------------------------------------
# DOI patterns
# ---------------------------------------------------------------------------

DOI_RE = re.compile(r'^1(0(\.[\d.]*(/\S*)?)?)?$')
'''Progressive DOI pattern (pre-save).

Accepts the DOI string character-by-character as the user types:

- ``1``           — first character of the fixed prefix
- ``10``          — prefix so far
- ``10.``         — separator typed
- ``10.1234``     — registrant code being entered (also ``10.1234.10``)
- ``10.1234/``    — separator between prefix and suffix
- ``10.1234/abc`` — suffix in progress

This prevents the field from turning red before the user has finished typing.
Completeness (``10.NNNN/suffix``) is enforced by :data:`DOI_STRICT_RE` at
export time.
'''

DOI_STRICT_RE = re.compile(r'^10\.\d{4,}(\.\d+)*/\S+$')
'''Strict DOI pattern (documentation checker).

Requires the canonical ``10.NNNN/suffix`` form: the fixed prefix ``10.``,
at least four registrant digits (optionally sub-divided, ``10.1000.10``), a
``/`` separator, and one or more non-whitespace suffix characters.
'''

# ---------------------------------------------------------------------------
# Publication identifier patterns
# ---------------------------------------------------------------------------

ARXIV_ID_RE = re.compile(r'^(\d{4}\.\d{4,5}|[a-z]+(-[a-z]+)?/\d{7})$')
'''An arXiv ID: ``YYMM.NNNN`` (2007 to 2014) or ``YYMM.NNNNN`` (since 2015), or ``archive/YYMMNNN`` before 2007.'''

ZBL_RE = re.compile(r'^(\d{4}\.\d{5}|\d{2}\.\d{4}\.\d{2})$')
'''A Zbl number (``1406.35106``) or the number of a document of the Jahrbuch (JFM, ``31.0068.03``).'''

ZBMATH_DE_RE = re.compile(r'^[1-9]\d{0,8}$')
'''A zbMATH DE number, the number of every zbMATH document (``7000289``; up to nine digits).'''

# ---------------------------------------------------------------------------
# Single-line text pattern
# ---------------------------------------------------------------------------

LINE_BREAK_RE = re.compile(r'[\n\r]')
'''Line breaks, which the MaRDI Portal rejects in text values.

Only visible line breaks are matched; tabs and other invisible whitespace
(also rejected by the portal) are replaced by spaces on export instead.

Used by the pre-save validator for textarea answers (:mod:`~MaRDMO.components.validators`),
the documentation checker (:mod:`~MaRDMO.export.checks`), and the preview templates.
'''

# ---------------------------------------------------------------------------
# Formula patterns
# ---------------------------------------------------------------------------

FORMULA_WHITESPACE_RE = re.compile(r'[\r\n\t\v\f]+')
'''Line breaks and tabs in a formula, replaced by a space before the TeX check and the export.

TeX treats them as spaces, the MaRDI Portal rejects them in math values.
'''

TEX_COMMENT_RE = re.compile(r'(?:^|[^\\])(?:\\\\)*%')
'''A ``%`` that starts a TeX comment, i.e. not escaped as ``\\%``.'''

# ---------------------------------------------------------------------------
# URL patterns
# ---------------------------------------------------------------------------

URL_FORBIDDEN_CHARS_RE = re.compile(r'[<>"{}|\\^`\x00-\x1f\x7f]')
'''Characters that are never valid in a URL (and break SPARQL IRIs).

Whitespace is checked separately to give a more specific message.
'''

URL_HOST_RE = re.compile(r'^[^\s.]+(\.[^\s.]+)+$')
'''Host with at least one dot (``example.org``); IP addresses are handled separately.'''

# ---------------------------------------------------------------------------
# swMATH pattern
# ---------------------------------------------------------------------------

SWMATH_ID_RE = re.compile(r'^[0-9]+$')
'''swMATH work ID: digits only (format of Wikidata property P6830).

Every prefix of a valid ID is valid, so the same pattern serves the pre-save
validator, the preview, the documentation checker, and the export.
'''

# ---------------------------------------------------------------------------
# Archival year patterns
# ---------------------------------------------------------------------------

YEAR_RE = re.compile(r'^\d{0,4}$')
'''Progressive year pattern (pre-save): up to four digits while typing.'''

YEAR_STRICT_RE = re.compile(r'^\d{4}$')
'''Complete year (preview, documentation checker, export): exactly four digits.'''

# ---------------------------------------------------------------------------
# Count and size patterns (hardware, data set)
# ---------------------------------------------------------------------------

COUNT_RE = re.compile(r'^([1-9][0-9]*)?$')
'''Progressive count pattern (pre-save): digits without a leading zero.'''

COUNT_STRICT_RE = re.compile(r'^[1-9][0-9]*$')
'''Whole number of at least 1, without leading zeros (Wikibase rejects ``+08``).'''

SIZE_RE = re.compile(r'^((0|[1-9][0-9]*)(\.[0-9]*)?)?$')
'''Progressive size pattern (pre-save): a decimal with a dot, ``1.`` allowed while typing.'''

SIZE_STRICT_RE = re.compile(r'^(0|[1-9][0-9]*)(\.[0-9]+)?$')
'''Complete decimal with a dot as separator and no leading zeros.'''

QUANTITY_AMOUNT_RE = re.compile(r'^[+-](0|[1-9][0-9]*)(\.[0-9]+)?$')
'''Amount of a Wikibase quantity value (``+8``, ``+1.5``), checked before export.'''
