'''Reading and converting the values of answers and external sources.

The text of an item answer (:func:`extract_parts`), the parts of SPARQL
results (:func:`split_value`), dates (:func:`date_format`, :func:`wikibase_time`,
:func:`date_precision`), qualifiers (:func:`process_qualifier`) and the
basic entries of the answer routing (:func:`basic_dict`, :func:`basic_list`).
'''
import re

from typing import Any
from collections.abc import Callable

from .ids import TAG_RE, is_own_item

# The placeholders of the queries where an item has neither an English nor a "mul" label or
# description (#272); they are shown, but never taken for a name or description
NO_LABEL = 'No Label Provided!'
NO_DESCRIPTION = 'No Description Provided!'


def provided(text):
    '''*text*, or ``''`` where it is empty or a placeholder (:data:`NO_LABEL`, :data:`NO_DESCRIPTION`).'''
    return '' if not text or text in (NO_LABEL, NO_DESCRIPTION) else text


def date_format(parts: list) -> str | None:
    """Return a date string as YYYY-MM-DDT00:00:00Z given a list of date parts.

    Tolerates the shapes external sources deliver: numbers or strings, a
    missing (``None``) part, or a part with trailing text such as
    ``"13T10:00:00Z"``.  The date ends at the first missing or unreadable
    part, so ``[2020, None]`` gives a year-only date; ``None`` is returned
    if not even the year is readable.
    """
    numbers = []
    for part in (parts or [])[:3]:
        match = re.match(r'\s*(\d+)', str(part)) if part is not None else None
        if not match:
            break
        numbers.append(int(match.group(1)))
    if not numbers:
        return None
    year, month, day = (numbers + [0, 0])[:3]
    return f"{year:04d}-{month:02d}-{day:02d}T00:00:00Z"


DATE_RE = re.compile(r'\s*\+?(\d{1,4})(?:-(\d{1,2})(?:-(\d{1,2}))?)?(?:T[\d:.]*Z?)?\s*')


def wikibase_time(text) -> str | None:
    """Return the Wikibase time value ``+YYYY-MM-DDT00:00:00Z`` of a date answer (#395).

    Takes the stored form of the lookups (``2014-12-17T00:00:00Z``, see
    :func:`date_format`) and the forms people and other programs write:
    ``2014``, ``2014-12``, ``2014-12-17``, with or without time and leading
    ``+``.  Missing parts are ``00``, so :func:`date_precision` still reads
    year, month or day precision.  ``None`` if *text* is no such date.
    """
    match = DATE_RE.fullmatch(str(text or ''))
    return f"+{date_format(list(match.groups()))}" if match else None


def date_precision(date_str: str) -> int | None:
    """
    Return Wikibase precision based on a date string.
    '+YYYY' -> 9, '+YYYY-MM' -> 10, '+YYYY-MM-DD' -> 11.
    """
    if not date_str:
        return None

    # Remove leading + and split date/time
    date_only = date_str.lstrip('+').split('T')[0]  # 'YYYY-MM-DD' or shorter
    parts = date_only.split('-')

    year = parts[0]
    month = parts[1] if len(parts) > 1 else '00'
    day = parts[2] if len(parts) > 2 else '00'

    if year != '0000':
        if month != '00':
            if day != '00':
                return 11  # day precision
            return 10  # month precision
        return 9  # year precision
    return None


def split_value(
    data: dict,
    key: str,
    transform: Callable[[str], Any] | None = None,
    object_role: Callable[[Any], bool] | None = None,
) -> list:
    """
    Split ``data[key]['value']`` on ``' <|> '``. Optionally apply a transform
    to each element and filter the results with ``object_role``.

    The elements are sorted (relatants thereby by ID), as SPARQL's
    ``GROUP_CONCAT`` returns them in no fixed order.
    """
    if key not in data:
        return []

    raw = sorted(data.get(key, {}).get('value', '').split(" <|> "))

    parts = [part for part in raw if part]

    if transform is not None:
        parts = [transform(part) for part in parts]

    if object_role is not None:
        parts = [part for part in parts if object_role(part)]

    return parts


def basic_dict(value):
    '''Build a basic entity dict from an RDMO ``Value`` object.

    Extracts the label and description from the human-readable text of a
    relation answer and returns them together with the external ID.  The
    text of an item is ``"Label (Description) [source]"`` (:func:`extract_parts`);
    an own item's text saved before the tag (#226) is its label as typed
    (#129).  An own item with a page gets its
    page's name and description (:func:`~MaRDMO.project.pages.link_to_pages`), one without a
    generic description (:func:`~MaRDMO.project.pages.describe_items_without_page`).

    Args:
        value: An RDMO :class:`~rdmo.projects.models.Value` instance.

    Returns:
        Dict with keys ``ID``, ``Name``, and ``Description``.
    '''
    label, description, source = extract_parts(value.text)
    if is_own_item(value.external_id) and not source:
        # Saved before the tag (#226): its label as typed (#129), brackets and all
        label, description = value.text, ''
    # Return Basic Dict
    return {
        'ID': value.external_id,
        'Name': label,
        'Description': description
    }


def basic_list(value):
    '''Build a two-element list ``[option_uri, text]`` from an RDMO ``Value``.

    Args:
        value: An RDMO :class:`~rdmo.projects.models.Value` instance.

    Returns:
        ``[value.option_uri, value.text]``
    '''
    # Return Basic List
    return [
        value.option_uri,
        value.text
    ]


def nested_set(data, path, entry):
    """Set ``data[path[0]][path[1]]…[path[-1]] = entry``, creating intermediate dicts.

    Args:
        data:  Root dict to update in place.
        path:  Sequence of keys describing the nested location.
        entry: Value to store at the leaf.
    """
    d = data
    for key in path[:-1]:
        d = d.setdefault(key, {})
    d[path[-1]] = entry


def extract_parts(string):
    '''Return ``(label, description, source)`` of the text of an item answer.

    The text is ``"Label (Description) [source]"`` (:func:`~MaRDMO.core.ids.item_text`;
    the tag since #226).  The tag is taken from the end, then the description
    from the end of the rest (:func:`_split_description`): the bracket that
    closes the text and the one that opens it, after a space.  The label may
    hold any brackets.  An empty description is written as ``()`` where the
    label ends with a bracket itself, so the text says what is label::

        "Euler method (numerical method) [mardi]"      → Euler method | numerical method | mardi
        "Navier-Stokes (incompressible) () [project]"  → Navier-Stokes (incompressible) | | project
        "reaction rate (rate (fast) [project]"         → reaction rate (rate | fast | project
        "doi:10.1/x [project]"                         → doi:10.1/x | | project

    A text without tag (saved before #226) has the source ``""``; answers
    saved before #103 have a tag of another form after the description
    (``"… (algorithm) [user]"``), which is stripped.  Never raises.
    '''
    string = (string or '').strip()
    found = TAG_RE.search(string)
    if found:
        return (*_split_description(string[:found.start()].rstrip()), found.group(1))
    # A tag before #103: any word, right after the description
    parts = string.rsplit(') [', 1)
    if len(parts) == 2 and parts[1].endswith(']'):
        return (*_split_description(parts[0] + ')'), parts[1][:-1])
    return (*_split_description(string), '')


def _split_description(text):
    '''``(label, description)`` of ``"Label (Description)"``, read from the end.

    The description is between the closing bracket at the end and the
    bracket that opens it, which follows a space; only the description's
    own brackets are counted, so the label may hold any.  A text that does
    not end so is all label (``"f(x)"``, ``"Euler method"``).
    '''
    if not text.endswith(')'):
        return text, ''
    depth = 0
    for index in range(len(text) - 1, -1, -1):
        if text[index] == ')':
            depth += 1
        elif text[index] == '(':
            depth -= 1
            if depth == 0:
                if index > 0 and text[index - 1] == ' ' and text[:index - 1].strip():
                    return text[:index - 1].rstrip(), text[index + 1:-1].strip()
                return text, ''
    return text, ''


def is_qualifier_text(value):
    '''Whether *value* is qualifier text, ``"id || label || description"`` (several joined by ``" <<||>> "``).

    Not every qualifier of a relation is such a text: a formula's ``contains``
    relations have the role of the contained formula (boundary condition,
    constraint, ...) as their qualifier, a bare ID, which the relation's key
    gives already.
    '''
    return isinstance(value, str) and ' || ' in value


def process_qualifier(value):
    '''Parse a compound qualifier string into a structured dict.

    The expected format is entries separated by ``' <<||>> '``, where each
    entry has the form ``"id || label || description"``.

    Args:
        value: Raw qualifier string from the questionnaire.

    Returns:
        Dict mapping integer index to ``{id, label, description, source}``.
    '''
    # Create Value Dictionary
    value_dict = {}
    # Get splitted Values
    value_splitted = value.split(' <<||>> ')
    for value_idx, value_text in enumerate(value_splitted):
        # Extract Value ID, Label, and Description
        value_id, value_label, value_description = value_text.split(' || ')
        # Get Value Source
        value_source, _ = value_id.split(':')
        # Add to dict
        value_dict.update({value_idx: {'id': value_id,
                                       'label': value_label,
                                       'description': value_description,
                                       'source': value_source}})
    return value_dict


def replace_in_dict(d, target, replacement):
    '''Recursively replace all occurrences of *target* with *replacement* in *d*.

    Traverses nested dicts and lists, replacing string values that equal
    *target*.  Used after a Wikibase item is created to substitute the
    temporary ``Item<n>`` placeholder with the real QID.

    Args:
        d:           Dict, list, string, or scalar to process.
        target:      String to search for.
        replacement: Replacement string.

    Returns:
        A new structure with replacements applied (strings are new objects;
        dicts and lists are rebuilt recursively).
    '''
    if isinstance(d, dict):
        return {k: replace_in_dict(v, target, replacement) for k, v in d.items()}
    if isinstance(d, list):
        return [replace_in_dict(v, target, replacement) for v in d]
    if isinstance(d, str):
        return d.replace(target, replacement)
    return d
