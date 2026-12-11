'''How well a documentation matches a ground truth: the benchmark scorer (#319).

:func:`score` compares an *extraction* (a document of the exchange format,
written by a person, a program or an LLM) with a *truth* of the same
catalog (e.g. a documentation of ``tests/data/projects``):

1. **Items** are matched per section, one to one: the same item of the
   MaRDI Portal or Wikidata, the same identifier (a publication's DOI), the
   same formula, or a similar name, best first (:data:`THRESHOLD`).  Then
   items still without match are matched by their symbols: two quantities
   that stand for the same symbol in formulas already matched are the same
   quantity, whatever their names (``natural death rate`` and ``rate
   constant (natural death)``).  Each match says how it was made, so that
   it can be checked by hand.
2. **Facts** are what an item says beyond its texts: an option
   (``Properties: is-deterministic``), a reference to an item, a field of
   a group, and every row of a relation block with its type and
   assumptions.  References of the extraction are read as the truth's
   items they were matched to.
3. **Symbols** are the rows "formula, symbol, quantity" after the rule of
   #179 on both sides: a symbol that stands for one quantity in a document
   holds in every formula that uses it, so an extraction that enters it
   once loses nothing.
4. **Texts** (names, descriptions, formulas) are compared by similarity,
   from 0 to 1; a missing text is 0.
5. **Reuse**: how many portal items of the truth the extraction took
   (the same ID), created anew, or left out.

Items, facts and symbols are counted as correct, extracted and expected,
with precision, recall and F1.  Neither document is changed, nothing is
asked of the portal.
'''
from collections import Counter
from difflib import SequenceMatcher
import re

from .core.ids import is_portal_item
from .exchange.document import ANSWERS, BLOCKS, ID, SECTION, fields_of
from .exchange.layout import layout
from .model.symbols import canonical, occurrences, tokens

THRESHOLD = 0.6
'''The similarity two items need at least to be matched by name or formula.'''

FORMULA = 'Formula'
ELEMENT_SYMBOL, ELEMENT_QUANTITY = 'Element Symbol', 'Element Quantity'


def counts(correct, extracted, expected):
    '''``{'correct', 'extracted', 'expected', 'precision', 'recall', 'f1'}``; an empty side counts as 1.'''
    precision = correct / extracted if extracted else 1.0
    recall = correct / expected if expected else 1.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {'correct': correct, 'extracted': extracted, 'expected': expected,
            'precision': round(precision, 4), 'recall': round(recall, 4), 'f1': round(f1, 4)}


def _compare(extracted, expected):
    return counts(len(extracted & expected), len(extracted), len(expected))


def _plain(text):
    '''*text* in lower case, with single spaces and without punctuation.'''
    return ' '.join(re.sub(r'[^\w\s]', ' ', (text or '').lower()).split())


def similarity(first, second):
    '''How alike two texts are, from 0 to 1 (case, spaces and punctuation do not count).'''
    first, second = _plain(first), _plain(second)
    if not first and not second:
        return 1.0
    return SequenceMatcher(None, first, second).ratio()


def formula_similarity(first, second):
    '''How alike two formulas are, from 0 to 1, by their TeX tokens (``T_0`` and ``T_{0}`` are the same).'''
    first, second = tokens(first or ''), tokens(second or '')
    if not first and not second:
        return 1.0
    return SequenceMatcher(None, first, second).ratio()


def _reference(entry):
    '''The ID of a reference entry (``"id"`` or ``{"id", "text"}``).'''
    return entry if isinstance(entry, str) else (entry or {}).get('id')


def _listed(entry):
    return entry if isinstance(entry, list) else [entry]


class _Document:
    '''A document with its items by ID and the kinds of its fields.'''

    def __init__(self, document, sections, prefix):
        self.items = {}
        for number, item in enumerate(document.get('items', []), 1):
            identifier = item.get(ID) if item.get(ID) is not None else f'{prefix}#{number}'
            self.items[identifier] = item
        self.sections = sections

    def fields(self, item):
        return fields_of(self.sections[item[SECTION]])

    def name(self, item):
        return (item.get(ANSWERS) or {}).get('Name') or ''

    def formulas(self, item):
        return [text for text in _listed((item.get(ANSWERS) or {}).get(FORMULA)) if text]

    def identifiers(self, item):
        '''The (option, text) answers of *item*: a publication's DOI and the like.'''
        answers, _, _ = self.fields(item)
        found = set()
        for key, entry in (item.get(ANSWERS) or {}).items():
            question = answers.get(key)
            if question is not None and question.option_text:
                found |= {(single.get('option'), _plain(single.get('text'))) for single in _listed(entry)
                          if isinstance(single, dict)}
        return found


def _likeness(truth, extraction, expected, extracted):
    '''``(similarity, how)`` of the truth item *expected* and the extracted item *extracted*.'''
    if is_portal_item(expected[0]) and expected[0] == extracted[0]:
        return 1.0, 'id'
    if truth.identifiers(expected[1]) & extraction.identifiers(extracted[1]):
        return 1.0, 'identifier'
    best = (similarity(truth.name(expected[1]), extraction.name(extracted[1])), 'name')
    for mine in truth.formulas(expected[1]):
        for theirs in extraction.formulas(extracted[1]):
            best = max(best, (formula_similarity(mine, theirs), 'formula'))
    return best


def match(truth, extraction, threshold=THRESHOLD):
    '''``[(truth ID, extraction ID, how, similarity)]``: the items matched one to one per section, best first.

    Items still without match are then matched by symbol (:func:`_by_symbol`).
    '''
    pairs = []
    for expected in truth.items.items():
        for extracted in extraction.items.items():
            if expected[1][SECTION] != extracted[1][SECTION]:
                continue
            likeness, how = _likeness(truth, extraction, expected, extracted)
            if likeness >= threshold:
                pairs.append((likeness, how == 'id', expected[0], extracted[0], how))
    pairs.sort(key=lambda pair: (-pair[0], not pair[1]))
    matched, used, taken = [], set(), set()
    for likeness, _, expected, extracted, how in pairs:
        if expected in used or extracted in taken:
            continue
        used.add(expected)
        taken.add(extracted)
        matched.append((expected, extracted, how, round(likeness, 4)))
    return matched + _by_symbol(truth, extraction, matched)


def _by_symbol(truth, extraction, matched):
    '''``[(truth ID, extraction ID, 'symbol', similarity)]``: items matched by the symbols of matched items.

    A symbol that stands for the item *a* in a matched item of the truth and
    for *b* in its counterpart is a vote for *a* = *b* (both without match,
    of the same section).  Pairs are taken one to one, most votes first, the
    similarity of their names deciding a tie; new pairs can bring new votes
    (a quantity with a defining formula), so this repeats until none is
    left.  The similarity reported is that of the names.
    '''
    rows = {side: {} for side in ('truth', 'extraction')}
    for side, document in (('truth', truth), ('extraction', extraction)):
        for identifier, symbol, quantity in _rows(document):
            rows[side].setdefault(identifier, {}).setdefault(symbol, set()).add(quantity)
    used = {expected for expected, _, _, _ in matched}
    taken = {extracted for _, extracted, _, _ in matched}
    pairs, found = list(matched), []
    while True:
        votes = Counter()
        for expected, extracted, _, _ in pairs:
            theirs = rows['extraction'].get(extracted, {})
            for symbol, mine in rows['truth'].get(expected, {}).items():
                for first in mine:
                    for second in theirs.get(symbol, ()):
                        if (first in used or second in taken or first not in truth.items
                                or second not in extraction.items
                                or truth.items[first][SECTION] != extraction.items[second][SECTION]):
                            continue
                        votes[(first, second)] += 1
        if not votes:
            return found
        ranked = sorted(votes, key=lambda pair: (-votes[pair], -similarity(truth.name(truth.items[pair[0]]),
                                                                            extraction.name(extraction.items[pair[1]]))))
        new = []
        for first, second in ranked:
            if first in used or second in taken:
                continue
            used.add(first)
            taken.add(second)
            likeness = similarity(truth.name(truth.items[first]), extraction.name(extraction.items[second]))
            new.append((first, second, 'symbol', round(likeness, 4)))
        found += new
        pairs = new


def _facts(document, read):
    '''The facts of *document*: ``{(owner, key, …)}``; *read* turns an ID into the truth's.'''
    found = set()
    for identifier, item in document.items.items():
        owner = read(identifier)
        answers, groups, blocks = document.fields(item)
        for key, entry in (item.get(ANSWERS) or {}).items():
            if key in groups:
                for row in entry or []:
                    for key3, single in (row or {}).items():
                        found |= {(owner, key, key3, fact) for fact in _values(groups[key].get(key3), single, read)}
                continue
            found |= {(owner, key, fact) for fact in _values(answers.get(key), entry, read)}
        for name, rows in (item.get(BLOCKS) or {}).items():
            questions = blocks.get(name, {})
            if ELEMENT_SYMBOL in questions:
                continue
            for row in rows or []:
                kind = tuple(sorted((key, single) for key, entry in (row or {}).items()
                                    if _kind(questions.get(key)) == 'option' for single in _listed(entry)))
                for key, entry in (row or {}).items():
                    if _kind(questions.get(key)) == 'reference':
                        found |= {(owner, name, kind, key, read(_reference(single))) for single in _listed(entry)}
    return found


def _kind(question):
    '''``reference``, ``identifier``, ``option`` or ``text``: how an answer of *question* counts.'''
    if question is None:
        return 'text'
    if question.option_text:
        return 'identifier'
    if question.external_id:
        return 'reference'
    if question.options:
        return 'option'
    return 'text'


def _values(question, entry, read):
    '''The facts of the answer *entry* of *question* (texts have none, see :func:`_texts`).'''
    kind = _kind(question)
    if kind == 'text':
        return set()
    if kind == 'reference':
        return {read(_reference(single)) for single in _listed(entry)}
    if kind == 'identifier':
        return {(single.get('option'), _plain(single.get('text'))) for single in _listed(entry)
                if isinstance(single, dict)}
    return {single for single in _listed(entry) if single}


def _texts(truth, extraction, matched):
    '''``{key: [similarity]}`` of the texts of the truth, each against its matched item's (0 if none).'''
    found = {}
    for identifier, item in truth.items.items():
        other = extraction.items.get(matched.get(identifier)) or {}
        answers, _, _ = truth.fields(item)
        for key, entry in (item.get(ANSWERS) or {}).items():
            # Groups (a publication's authors) are facts; answers without question have no text
            if key not in answers or _kind(answers[key]) != 'text':
                continue
            compare = formula_similarity if key == FORMULA else similarity
            theirs = [text for text in _listed((other.get(ANSWERS) or {}).get(key)) if text]
            for mine in (text for text in _listed(entry) if text):
                found.setdefault(key, []).append(max((compare(mine, text) for text in theirs), default=0.0))
    return found


def _rows(document):
    '''``{(item, symbol, quantity)}`` of *document*, with the rows the rule of #179 derives.'''
    rows = set()
    for identifier, item in document.items.items():
        _, _, blocks = document.fields(item)
        for name, rows_of_block in (item.get(BLOCKS) or {}).items():
            if ELEMENT_SYMBOL not in blocks.get(name, {}):
                continue
            for row in rows_of_block or []:
                symbol = canonical((row or {}).get(ELEMENT_SYMBOL) or '')
                quantity = _reference((row or {}).get(ELEMENT_QUANTITY))
                if symbol and quantity:
                    rows.add((identifier, symbol, quantity))
    meanings = {}
    for _, symbol, quantity in rows:
        meanings.setdefault(symbol, set()).add(quantity)
    for identifier, item in document.items.items():
        texts = document.formulas(item)
        for symbol, quantities in meanings.items():
            if len(quantities) == 1 and any(occurrences(symbol, text) for text in texts):
                rows.add((identifier, symbol, next(iter(quantities))))
    return rows


def _symbols(document, read):
    '''``{(formula, symbol, quantity)}`` of *document* (:func:`_rows`), its IDs read by *read*.'''
    return {(read(identifier), symbol, read(quantity)) for identifier, symbol, quantity in _rows(document)}


def score(extraction, truth, catalog, threshold=THRESHOLD):
    '''How well the document *extraction* matches the document *truth* (both of the RDMO catalog *catalog*).

    Returns:
        A dict:

        ``items``
            ``{'total': counts, 'sections': {section: counts}}`` (:func:`counts`).
        ``facts``
            ``{'total': counts, 'keys': {key or block: counts}}``.
        ``symbols``
            counts of the rows "formula, symbol, quantity".
        ``texts``
            ``{'similarity': mean, 'keys': {key: mean}}`` over the texts of the truth.
        ``reuse``
            ``{'portal', 'reused', 'created', 'missing'}``: the truth's portal items
            taken with their ID, matched by an item of another ID, not matched.
        ``matches``
            ``[{'truth', 'extraction', 'section', 'by', 'similarity'}]``.
        ``missing``, ``extra``
            The IDs of the truth's and the extraction's items without match.

        Items without ID are named ``truth#n`` or ``extraction#n`` (their
        place in ``items``).
    '''
    sections = layout(catalog)
    expected, extracted = _Document(truth, sections, 'truth'), _Document(extraction, sections, 'extraction')
    matched = match(expected, extracted, threshold)
    to_truth = {theirs: mine for mine, theirs, _, _ in matched}
    to_extraction = {mine: theirs for mine, theirs, _, _ in matched}

    def read(identifier):
        return to_truth.get(identifier, identifier if identifier not in extracted.items else ('extra', identifier))

    def same(identifier):
        return identifier

    items = {}
    for section in {item[SECTION] for document in (expected, extracted) for item in document.items.values()}:
        mine = sum(1 for item in expected.items.values() if item[SECTION] == section)
        theirs = sum(1 for item in extracted.items.values() if item[SECTION] == section)
        correct = sum(1 for identifier, _, _, _ in matched if expected.items[identifier][SECTION] == section)
        items[section] = counts(correct, theirs, mine)

    facts_expected, facts_extracted = _facts(expected, same), _facts(extracted, read)
    keys = {}
    for key in sorted({fact[1] for fact in facts_expected | facts_extracted}):
        keys[key] = _compare({fact for fact in facts_extracted if fact[1] == key},
                             {fact for fact in facts_expected if fact[1] == key})

    texts = _texts(expected, extracted, to_extraction)
    every = [value for values in texts.values() for value in values]

    portal = [identifier for identifier in expected.items if is_portal_item(identifier)]
    reused = sum(1 for identifier in portal if to_extraction.get(identifier) == identifier)
    created = sum(1 for identifier in portal if identifier in to_extraction) - reused

    return {
        'items': {'total': counts(len(matched), len(extracted.items), len(expected.items)),
                  'sections': dict(sorted(items.items()))},
        'facts': {'total': _compare(facts_extracted, facts_expected), 'keys': keys},
        'symbols': _compare(_symbols(extracted, read), _symbols(expected, same)),
        'texts': {'similarity': round(sum(every) / len(every), 4) if every else 1.0,
                  'keys': {key: round(sum(values) / len(values), 4) for key, values in sorted(texts.items())}},
        'reuse': {'portal': len(portal), 'reused': reused, 'created': created,
                  'missing': len(portal) - reused - created},
        'matches': [{'truth': mine, 'extraction': theirs, 'section': expected.items[mine][SECTION],
                     'by': how, 'similarity': likeness} for mine, theirs, how, likeness in matched],
        'missing': [identifier for identifier in expected.items if identifier not in to_extraction],
        'extra': [identifier for identifier in extracted.items if identifier not in to_truth],
    }
