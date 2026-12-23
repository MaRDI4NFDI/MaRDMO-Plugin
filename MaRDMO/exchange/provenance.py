'''The provenance of a document: where its answers come from (#359).

A document may say who made it and, per answer, on what it rests: an
optional key ``provenance`` beside ``items``, which leaves the items as they
are::

    "provenance": {
      "producer": {"name": "mardmo-llm", "version": "0.3.0", "model": "…", "guide": "0.5.0"},
      "date": "2026-12-23T18:30:00Z",
      "claims": [
        {"item": "m1", "key": "Name", "basis": "stated",
         "evidence": {"page": 1, "locator": "Abstract", "quote": "…"}, "verified": true},
        {"item": "m1", "key": "model-to-formulation", "row": 2, "basis": "inferred", "reason": "…"},
        {"item": "q4", "key": "id", "basis": "external"}
      ]
    }

A claim is about one answer of an item (``key``: the key of the answer),
one row of a block or of a group of answers (``key`` and ``row``, counted
from 1), or the ID chosen for the item (``key`` ``id``: "this quantity is
mardi:Q…" is the producer's decision).  ``basis`` says on what it rests:
``stated`` in the source (with ``evidence``), ``inferred`` from it (with a
``reason``), or taken from the MaRDI Portal or Wikidata (``external``).
``verified`` is the producer's own check that the quote is in the source,
not a review by a person.  There is no numeric confidence.

:func:`check_provenance` checks the form, which is a problem of the
document as any other; claims that name no item or answer of the document
are hints (:func:`~MaRDMO.exchange.document.provenance_hints`), since they
take nothing from the answers.
'''
import re
from datetime import datetime

PROVENANCE = 'provenance'
'''The key of the provenance in a document (optional).'''

BASES = ('stated', 'inferred', 'external')
'''What a claim may rest on.'''

QUOTE_LIMIT = 300
'''The longest quote of a claim's evidence, in characters (as MaRDMO-LLM's import of papers keeps them).'''

ID_KEY = 'id'
'''The key of a claim about the ID chosen for its item.'''

_TEXT = {'type': 'string'}
_FILLED = {'type': 'string', 'minLength': 1}


def provenance_schema():
    '''The JSON Schema of the provenance of a document.'''
    evidence = {
        'type': 'object',
        'properties': {
            'page': {'description': 'The page of the source, from 1', 'type': 'integer', 'minimum': 1},
            'locator': {'description': 'Where on the page, as the source names it ("Eq. (2)", "Table 1")',
                        **_TEXT},
            'quote': {'description': 'The words of the source the claim rests on', 'type': 'string',
                      'maxLength': QUOTE_LIMIT},
        },
        'additionalProperties': False,
    }
    claim = {
        'type': 'object',
        'properties': {
            'item': {'description': 'The ID of the item in the document', **_FILLED},
            'key': {'description': 'The key of an answer, of a block or of a group of answers, or "id" '
                                   'for the ID chosen for the item', **_FILLED},
            'row': {'description': 'The row of the block or group, from 1', 'type': 'integer', 'minimum': 1},
            'basis': {'enum': list(BASES)},
            'evidence': evidence,
            'reason': {'description': 'Why an inferred claim follows from the source', **_TEXT},
            'verified': {'description': "The producer's own check that the quote is in the source; "
                                        'no review by a person', 'type': 'boolean'},
        },
        'required': ['item', 'key', 'basis'],
        'allOf': [
            {'if': {'properties': {'basis': {'const': 'stated'}}}, 'then': {'required': ['evidence']}},
            {'if': {'properties': {'basis': {'const': 'inferred'}}}, 'then': {'required': ['reason']}},
        ],
        'additionalProperties': False,
    }
    return {
        'description': 'Where the answers of the document come from (optional, #359)',
        'type': 'object',
        'properties': {
            'producer': {
                'description': 'The program or person that made the document: its name and version, and '
                               'whatever else says how (model, guide, …)',
                'type': 'object',
                'properties': {'name': _FILLED, 'version': _FILLED},
                'required': ['name', 'version'],
                'additionalProperties': _TEXT,
            },
            'date': {'description': 'When the document was made (ISO 8601, with time)', 'type': 'string',
                     'pattern': r'^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}'},
            'claims': {'type': 'array', 'items': claim},
        },
        'required': ['producer'],
        'additionalProperties': False,
    }


def check_provenance(document):
    '''What is wrong with the form of the provenance of *document*, as sentences; empty if it has none.'''
    if PROVENANCE not in document:
        return []
    provenance = document[PROVENANCE]
    if not isinstance(provenance, dict):
        return ['provenance: not an object']
    problems = [f'provenance: unknown key {key!r}' for key in provenance if key not in ('producer', 'date', 'claims')]
    problems += _producer(provenance.get('producer'))
    if 'date' in provenance and not _is_date(provenance['date']):
        problems.append(f'provenance: date {provenance["date"]!r} is no ISO 8601 date with time')
    claims = provenance.get('claims', [])
    if not isinstance(claims, list):
        return [*problems, 'provenance: claims is not a list']
    for number, claim in enumerate(claims, 1):
        problems += [f'provenance, claim {number}: {problem}' for problem in _claim(claim)]
    return problems


def _producer(producer):
    if not isinstance(producer, dict):
        return ['provenance: no producer']
    problems = [f'provenance: the producer has no {key}' for key in ('name', 'version')
                if not (isinstance(producer.get(key), str) and producer[key].strip())]
    problems += [f'provenance: the producer\'s {key} is not a text' for key, value in producer.items()
                 if key not in ('name', 'version') and not isinstance(value, str)]
    return problems


def _is_date(text):
    if not (isinstance(text, str) and re.match(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}', text)):
        return False
    try:
        # Python 3.10 reads no "Z" (UTC) at the end
        datetime.fromisoformat(text[:-1] + '+00:00' if text.endswith('Z') else text)
    except ValueError:
        return False
    return True


def _claim(claim):
    '''What is wrong with the form of one claim.'''
    if not isinstance(claim, dict):
        return ['not an object']
    known = ('item', 'key', 'row', 'basis', 'evidence', 'reason', 'verified')
    problems = [f'unknown key {key!r}' for key in claim if key not in known]
    problems += [f'no {key}' for key in ('item', 'key') if not (isinstance(claim.get(key), str) and claim[key])]
    row = claim.get('row')
    if 'row' in claim and not (isinstance(row, int) and not isinstance(row, bool) and row >= 1):
        problems.append(f'row {row!r} is no number from 1')
    basis = claim.get('basis')
    if basis not in BASES:
        problems.append(f'basis {basis!r} is not one of {", ".join(BASES)}')
    if 'verified' in claim and not isinstance(claim['verified'], bool):
        problems.append('verified is not true or false')
    if 'reason' in claim and not isinstance(claim['reason'], str):
        problems.append('reason is not a text')
    if basis == 'inferred' and not (isinstance(claim.get('reason'), str) and claim['reason'].strip()):
        problems.append('an inferred claim needs a reason')
    if 'evidence' in claim:
        problems += _evidence(claim['evidence'])
    elif basis == 'stated':
        problems.append('a stated claim needs evidence (page, locator, quote)')
    return problems


def _evidence(evidence):
    if not isinstance(evidence, dict):
        return ['evidence is not an object']
    problems = [f'evidence: unknown key {key!r}' for key in evidence if key not in ('page', 'locator', 'quote')]
    page = evidence.get('page')
    if 'page' in evidence and not (isinstance(page, int) and not isinstance(page, bool) and page >= 1):
        problems.append(f'evidence: page {page!r} is no number from 1')
    for key in ('locator', 'quote'):
        if key in evidence and not isinstance(evidence[key], str):
            problems.append(f'evidence: {key} is not a text')
    if isinstance(evidence.get('quote'), str) and len(evidence['quote']) > QUOTE_LIMIT:
        problems.append(f'evidence: the quote is longer than {QUOTE_LIMIT} characters')
    return problems
