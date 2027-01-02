'''How well a documentation matches a ground truth: the benchmark scorer (#319).

:func:`score` compares an *extraction* (a document of the exchange format,
written by a person, a program or an LLM) with a *truth* of the same
catalog (e.g. a documentation of ``tests/data/projects``):

1. **Items** are matched per section, one to one: the same item of the
   MaRDI Portal or Wikidata (also a Wikidata item and the portal item with
   its Wikidata QID, *twins*), the same identifier (a publication's DOI),
   the same formula, or a similar name, best first (:data:`THRESHOLD`);
   a formula goes before a name (an equation and its solution may have
   the same name), and two short formulas count only if nearly the same
   (``a > 0`` is not ``r > 0``, :data:`SHORT`).
   Then items still without match are matched

   - by their symbols: two quantities that stand for the same symbol in
     formulas already matched are the same quantity, whatever their names
     (``natural death rate`` and ``rate constant (natural death)``);
   - by their links: a model, task or problem linked like its counterpart
     to items already matched (the same relation to the same items: two
     links or one governing equation, :data:`LINK_VOTES`, and at least
     :data:`LINK_SHARE` of its matched links, a governing equation counting
     twice) is its counterpart, whatever its name;
   - by parts: a formulation whose equations (the lines of a system, the
     parts split by ``\\quad``) are all found in the other document's
     formulations, e.g. three initial conditions written as one (each
     equation at least :data:`STRONG` alike: short equations are alike
     soon).

   Each match says how it was made, so that it can be checked by hand.
2. **Required and optional**: the items of the truth reached from its
   publications and models by links between kinds (a model's formulations,
   a formula's quantities, ...) are required.  Items reached only by a
   relation between items of one kind (``model-to-model``, a quantity's
   kind, an assumption of such a relation) are optional: found, they
   count for nothing; missing, against nothing.
3. **Definitions** may stand in either place: a formulation of the one
   document that is the defining formula of a quantity of the other
   (``\\equiv``, ``:=`` and ``=`` alike) counts for nothing, on either side.
4. **Facts** are what an item says beyond its texts: an option
   (``properties: is-deterministic``), a reference to an item, a field of
   a group, and every row of a relation block with its type and
   assumptions.  References of the extraction are read as the truth's
   items they were matched to.  Only the facts of matched items count, and

   - a property counts where the truth has it or its opposite
     (deterministic and stochastic, ...): other properties, written or
     not, count for nothing;
   - a relation between items of one kind counts only where both have it.
5. **Symbols** are the rows "formula, symbol, quantity" of matched items
   after the rule of #179 on both sides: a symbol that stands for one
   quantity in a document holds in every formula that uses it, so an
   extraction that enters it once loses nothing.
6. **Texts** (names, descriptions, formulas) are compared by similarity,
   from 0 to 1; a missing text is 0.
7. **Reuse**: how many portal items of the truth the extraction took
   (the same ID or a twin), created anew, or left out; and the portal
   items of the extraction that stand for another item of the truth, to be
   checked by hand (whether the meaning is the same is not for a program).

Items, facts and symbols are counted as correct, extracted and expected,
with precision, recall and F1.  Neither document is changed, nothing is
asked of the portal: twins and the names of items entered only by their
ID are given by the caller (:func:`MaRDMO.services.score` looks them up).
'''
from collections import Counter
from copy import deepcopy
from difflib import SequenceMatcher
import re

from .core.ids import is_portal_item
from .exchange.document import ANSWERS, BLOCKS, ID, SECTION, fields_of
from .exchange.layout import layout
from .model.constants import data_properties_check
from .model.symbols import canonical, occurrences, tokens

THRESHOLD = 0.6
'''The similarity two items need at least to be matched by name or formula.'''

STRONG = 0.85
'''The similarity of names or formulas that matches before symbols and links do (weaker ones after them).'''

SHORT = 6
'''The TeX tokens below which a formula is short: two short ones are alike only if at least :data:`STRONG` alike.'''

LINK_VOTES = 2
'''The weight of links to matched items an item needs at least to be matched by its links (see :func:`_weight`).'''

LINK_SHARE = 0.5
'''The share of its links to matched items that an item matched by its links needs.'''

FORMULA, NAME, PROPERTIES = 'defining-formulas', 'name', 'properties'
ELEMENT_SYMBOL, ELEMENT_QUANTITY = 'symbol', 'quantity'
FORMULATION, QUANTITY = 'formula', 'quantity'

ROOTS = ('publication', 'mathematical-model')
'''The sections whose items are always required; the others are required if these reach them.'''

LINKED = ('mathematical-model', 'computational-task', 'research-problem')
'''The sections whose items can be matched by their links.'''

NEIGHBOURS = ('publication', 'mathematical-model', 'computational-task', 'research-problem', 'academic-discipline',
              FORMULATION)
'''The sections whose items count as links for the match by links (quantities do not: too many alike).'''

INTRA = {'model-to-model', 'formula-to-formula', 'quantity-to-quantity', 'quantity-to-quantity-kind',
         'quantity-kind-to-quantity', 'problem-to-problem', 'discipline-to-discipline', 'task-to-task'}
'''The blocks of relations between items of one kind: optional.'''

OPPOSITES = {pair for first, second in data_properties_check
             for pair in ((first.replace('_', '-'), second.replace('_', '-')),
                          (second.replace('_', '-'), first.replace('_', '-')))}
'''Pairs of properties that contradict each other (``is-deterministic``, ``is-stochastic``).'''

DEFINES = re.compile(r'\\equiv|:=|\\coloneqq|\\eqqcolon')


def counts(correct, extracted, expected, found=None):
    '''``{'correct', 'extracted', 'expected', 'precision', 'recall', 'f1'}``; an empty side counts as 1.

    *correct* items of the truth are found; *found* items of the extraction
    are right (if not *correct*: several items of the truth can be found in
    one of the extraction, see :func:`match`).
    '''
    found = correct if found is None else found
    precision = found / extracted if extracted else 1.0
    recall = correct / expected if expected else 1.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    result = {'correct': correct, 'extracted': extracted, 'expected': expected,
              'precision': round(precision, 4), 'recall': round(recall, 4), 'f1': round(f1, 4)}
    if found != correct:
        result['found'] = found
    return result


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


def lines(formula):
    '''The equations of *formula*: the rows of a system (``align``, ``gathered``, ...), split at ``\\quad``.

    Definitions read as equations (``\\equiv`` and ``:=`` as ``=``); the rows of
    ``cases`` (a function defined piecewise) stay together.
    '''
    text = DEFINES.sub('=', formula or '').strip()
    system = re.fullmatch(r'\\begin\{(align\*?|aligned|gather\*?|gathered|eqnarray\*?)\}(.*)\\end\{\1\}', text,
                          re.S)
    rows = re.split(r'\\\\', system.group(2)) if system else [text]
    found = []
    for row in rows:
        for part in re.split(r',?\s*\\q?quad\b', row):
            part = ' '.join(part.replace('&', ' ').split()).rstrip(',.;').strip()
            if part:
                found.append(part)
    return found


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

    def section(self, identifier):
        return self.items[identifier][SECTION] if identifier in self.items else None

    def name(self, item):
        return (item.get(ANSWERS) or {}).get(NAME) or ''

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

    def links(self, identifier):
        '''``[(target, label, intra)]``: the references of the item *identifier*.

        *label* is how it refers: ``(answer key,)`` or ``(block, relation
        options)``; *intra* whether it is a relation between items of one
        kind.  Symbols refer to their quantities.
        '''
        item = self.items[identifier]
        answers, _, blocks = self.fields(item)
        found = []
        for key, entry in (item.get(ANSWERS) or {}).items():
            if _kind(answers.get(key)) == 'reference':
                found += [(_reference(single), (key,), False) for single in _listed(entry) if _reference(single)]
        for name, rows in (item.get(BLOCKS) or {}).items():
            questions = blocks.get(name, {})
            for row in rows or []:
                row = row or {}
                kind = tuple(sorted((key, single) for key, entry in row.items()
                                    if _kind(questions.get(key)) == 'option' for single in _listed(entry)))
                for key, entry in row.items():
                    if key == ELEMENT_QUANTITY or _kind(questions.get(key)) == 'reference':
                        found += [(_reference(single), (name, kind), name in INTRA)
                                  for single in _listed(entry) if _reference(single)]
        return found

    def required(self):
        '''The items reached from the items of :data:`ROOTS` by links between kinds.'''
        seen = {identifier for identifier, item in self.items.items() if item[SECTION] in ROOTS}
        todo = list(seen)
        while todo:
            for target, _, intra in self.links(todo.pop()):
                if not intra and target in self.items and target not in seen:
                    seen.add(target)
                    todo.append(target)
        return seen

    def definitions(self):
        '''``{quantity: [equation]}``: the defining formulas of quantities, as :func:`lines`.'''
        return {identifier: [line for text in self.formulas(item) for line in lines(text)]
                for identifier, item in self.items.items() if item[SECTION] == QUANTITY and self.formulas(item)}


def _prepared(document, twins, names):
    '''*document* with every twin's ID read as the portal item's, names for items without; and the IDs read so.'''
    document = deepcopy(document)
    twinned = set()

    def walk(value):
        if isinstance(value, str):
            if value in twins:
                twinned.add(twins[value])
                return twins[value]
            return value
        if isinstance(value, list):
            return [walk(single) for single in value]
        if isinstance(value, dict):
            return {key: walk(single) for key, single in value.items()}
        return value

    document['items'] = walk(document.get('items', []))
    for item in document['items']:
        if item.get(ID) in names and not (item.get(ANSWERS) or {}).get(NAME):
            item[ANSWERS] = {**(item.get(ANSWERS) or {}), NAME: names[item[ID]]}
    return document, twinned


def _likeness(truth, extraction, expected, extracted, twinned):
    '''``(similarity, how, formula, name)`` of the truth item *expected* and the extracted item *extracted*.

    *similarity* and *how* are the best evidence; *formula* and *name* the
    similarity of the formulas (0 without) and of the names, for the order
    of :func:`match`.
    '''
    if is_portal_item(expected[0]) and expected[0] == extracted[0]:
        return 1.0, 'twin' if expected[0] in twinned else 'id', 1.0, 1.0
    if truth.identifiers(expected[1]) & extraction.identifiers(extracted[1]):
        return 1.0, 'identifier', 1.0, 1.0
    name = similarity(truth.name(expected[1]), extraction.name(extracted[1]))
    formula = max((_formula_likeness(mine, theirs) for mine in truth.formulas(expected[1])
                   for theirs in extraction.formulas(extracted[1])), default=0.0)
    best = max((name, 'name'), (formula, 'formula'))
    return best[0], best[1], formula, name


def _formula_likeness(first, second):
    ''':func:`formula_similarity`, but 0 for two short formulas (:data:`SHORT`) less than :data:`STRONG` alike.

    In two conditions or parameter values of three tokens one other token
    is another statement, not a variant of the same (a short formula in a
    longer one still counts: a part of it).
    '''
    likeness = formula_similarity(first, second)
    if likeness < STRONG and max(len(tokens(first)), len(tokens(second))) < SHORT:
        return 0.0
    return likeness


def _rank(candidate):
    '''The order of the candidates of :func:`match`: the same item, then strong formulas, then the rest.

    A formula at least :data:`STRONG` alike goes before every name: the
    formula is what a formulation says, its name a label (an equation and
    its solution may well have the same).  Within a rank the more alike go
    first, and between formulas equally alike (short ones: ``\\beta = 1``)
    the more alike name.
    '''
    likeness, how, formula, name = candidate[:4]
    rank = 0 if how in ('id', 'twin', 'identifier') else 1 if formula >= STRONG else 2
    return rank, -(formula if rank == 1 else likeness), -name


def match(truth, extraction, threshold=THRESHOLD, twinned=frozenset()):
    '''``[(truth ID, extraction ID, how, similarity)]``: the items matched one to one per section, best first.

    Strong evidence first: the same item or identifier, a formula at least
    :data:`STRONG` alike, then a name so alike (:func:`_rank`).  Then, in
    turns as long as new pairs are found, by symbol (:func:`_by_symbol`)
    and by link (:func:`_by_link`); only then names and formulas at least
    *threshold* alike, for the items still without match, and symbols and
    links again.  So a quantity whose symbol says what it is is not taken
    by a similar name first.
    '''
    candidates = []
    for expected in truth.items.items():
        for extracted in extraction.items.items():
            if expected[1][SECTION] != extracted[1][SECTION]:
                continue
            likeness, how, formula, name = _likeness(truth, extraction, expected, extracted, twinned)
            if likeness >= threshold:
                candidates.append((likeness, how, formula, name, expected[0], extracted[0]))
    candidates.sort(key=_rank)
    matched = []
    for level in (STRONG, threshold):
        used = {expected for expected, _, _, _ in matched}
        taken = {extracted for _, extracted, _, _ in matched}
        for likeness, how, _, _, expected, extracted in candidates:
            if likeness < level or expected in used or extracted in taken:
                continue
            used.add(expected)
            taken.add(extracted)
            matched.append((expected, extracted, how, round(likeness, 4)))
        while True:
            matched += _by_symbol(truth, extraction, matched)
            linked = _by_link(truth, extraction, matched)
            if not linked:
                break
            matched += linked
    return matched


def _by_symbol(truth, extraction, matched, voters=()):
    '''``[(truth ID, extraction ID, 'symbol', similarity)]``: items matched by the symbols of matched items.

    A symbol that stands for the item *a* in a matched item of the truth and
    for *b* in its counterpart is a vote for *a* = *b* (both without match,
    of the same section).  Pairs are taken one to one, most votes first, the
    similarity of their names deciding a tie; new pairs can bring new votes
    (a quantity with a defining formula), so this repeats until none is
    left.  The similarity reported is that of the names.  *voters* are more
    pairs ``(truth ID, extraction ID)`` that vote, but are no match.
    '''
    rows = {side: {} for side in ('truth', 'extraction')}
    for side, document in (('truth', truth), ('extraction', extraction)):
        for identifier, symbol, quantity in _rows(document):
            rows[side].setdefault(identifier, {}).setdefault(symbol, set()).add(quantity)
    used = {expected for expected, _, _, _ in matched}
    taken = {extracted for _, extracted, _, _ in matched}
    pairs, found = list(matched) + [(mine, theirs, None, None) for mine, theirs in voters], []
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


def _neighbours(document):
    '''``{item: {(other item, label)}}``: the links between kinds of the items of :data:`NEIGHBOURS`, both ways.

    *label* says the relation and its direction (``('out', ...)``,
    ``('in', ...)``), so that only the same relation counts.
    '''
    found = {identifier: set() for identifier in document.items}
    for identifier in document.items:
        if document.section(identifier) not in NEIGHBOURS:
            continue
        for target, label, intra in document.links(identifier):
            if intra or document.section(target) not in NEIGHBOURS:
                continue
            found[identifier].add((target, ('out',) + label))
            found[target].add((identifier, ('in',) + label))
    return found


def _weight(link):
    '''How much a link counts for the match by links: a governing equation twice (it makes a model or task what it is).'''
    return 2 if 'governing-equation' in repr(link[1]) else 1


def _by_link(truth, extraction, matched, votes=LINK_VOTES, share=LINK_SHARE):
    '''``[(truth ID, extraction ID, 'link', similarity)]``: models, tasks and problems matched by their links.

    An item of the truth without match and one of the extraction, both of
    :data:`LINKED` and of the same section, are a pair if the extraction's
    has links to the counterparts of the truth item's matched links (by the
    same relation) of a weight (:func:`_weight`) of at least *votes* and at
    least *share* of theirs: two links, or one governing equation.
    Pairs are taken one to one, most links first.  The similarity reported
    is that of the names.
    '''
    to_extraction = {expected: extracted for expected, extracted, _, _ in matched}
    taken = set(to_extraction.values())
    mine, theirs = _neighbours(truth), _neighbours(extraction)
    candidates = []
    for expected, item in truth.items.items():
        if expected in to_extraction or item[SECTION] not in LINKED:
            continue
        wanted = {(to_extraction[other], label) for other, label in mine[expected] if other in to_extraction}
        if not wanted:
            continue
        weight = sum(_weight(link) for link in wanted)
        for extracted, other in extraction.items.items():
            if extracted in taken or other[SECTION] != item[SECTION]:
                continue
            common = wanted & theirs[extracted]
            support = sum(_weight(link) for link in common)
            if support >= votes and support >= share * weight:
                candidates.append((support / weight, support, similarity(truth.name(item), extraction.name(other)),
                                   expected, extracted))
    candidates.sort(key=lambda candidate: candidate[:3], reverse=True)
    found, used = [], set()
    for _, _, likeness, expected, extracted in candidates:
        if expected in used or extracted in taken:
            continue
        used.add(expected)
        taken.add(extracted)
        found.append((expected, extracted, 'link', round(likeness, 4)))
    return found


def _found(line, pool, threshold):
    '''The places (the first of a pair ``(place, equation)``) of *pool* that have *line*.'''
    return {place for place, other in pool if formula_similarity(line, other) >= threshold}


def _pool(document, identifiers):
    '''``[(item, equation)]`` of the formulas of *identifiers* (:func:`lines`).'''
    return [(identifier, line) for identifier in identifiers for text in document.formulas(document.items[identifier])
            for line in lines(text)]


def _by_parts(truth, extraction, matched, required, threshold=STRONG):
    '''The formulations matched by their parts, and the definitions that stand in the other place.

    Returns ``(pairs, covered, neutral, defined, elsewhere)``:

    - *pairs* ``[(truth ID, extraction ID, 'part', similarity)]``: required
      formulations of the truth without match whose equations are all found
      in the extraction's formulations (named after the first that has one);
    - *covered*: the truth's formulations without match whose equations are
      all found in the extraction's formulations and defining formulas of
      quantities, at least one in a definition (a definition in the other
      place);
    - *neutral* ``{extraction ID: why}``: the extraction's formulations
      without match whose equations are all parts of matched formulations of
      the truth (``'part'``) or of its defining formulas (``'definition'``);
    - *defined* ``{'truth': set, 'extraction': set}``: the quantities whose
      defining formulas stand in the other document's formulations (their
      symbols count for nothing);
    - *elsewhere* ``[(truth ID, extraction ID)]``: each such quantity with
      the formulation that has its definition (for the symbols, :func:`score`).
    '''
    to_extraction = {expected: extracted for expected, extracted, _, _ in matched}
    to_truth = set(to_extraction.values())
    formulations = [identifier for identifier, item in extraction.items.items() if item[SECTION] == FORMULATION]
    theirs = _pool(extraction, formulations)
    their_definitions = _pool(extraction, list(extraction.definitions()))
    pairs, covered, defined, elsewhere = [], set(), {'truth': set(), 'extraction': set()}, []
    for expected, item in truth.items.items():
        if expected in to_extraction or expected not in required or item[SECTION] != FORMULATION:
            continue
        equations = [line for _, line in _pool(truth, [expected])]
        places = [(_found(line, theirs, threshold), _found(line, their_definitions, threshold)) for line in equations]
        if not equations or not all(first or second for first, second in places):
            continue
        if all(first for first, _ in places):
            pairs.append((expected, next(place for place in formulations if place in places[0][0]), 'part', 1.0))
        else:
            covered.add(expected)
            found = {place for first, second in places if not first for place in second}
            defined['extraction'] |= found
            elsewhere += [(expected, place) for place in found]
    mine = _pool(truth, [expected for expected in to_extraction if truth.section(expected) == FORMULATION])
    my_definitions = _pool(truth, list(truth.definitions()))
    neutral = {}
    for extracted in formulations:
        equations = [line for _, line in _pool(extraction, [extracted])]
        if extracted in to_truth or any(extracted == pair[1] for pair in pairs) or not equations:
            continue
        places = [(_found(line, mine, threshold), _found(line, my_definitions, threshold)) for line in equations]
        if all(first for first, _ in places):
            neutral[extracted] = 'part'
        elif all(first or second for first, second in places):
            neutral[extracted] = 'definition'
            found = {place for first, second in places if not first for place in second}
            defined['truth'] |= found
            elsewhere += [(place, extracted) for place in found]
    return pairs, covered, neutral, defined, elsewhere


def _facts(document, read, owners=None):
    '''The facts of *document*: ``{(owner, key, …)}``; *read* (*owners*) turns a reference's (an owner's) ID into the truth's IDs (a list).'''
    found = set()
    for identifier, item in document.items.items():
        for owner in (owners or read)(identifier):
            answers, groups, blocks = document.fields(item)
            for key, entry in (item.get(ANSWERS) or {}).items():
                if key in groups:
                    for row in entry or []:
                        for key3, single in (row or {}).items():
                            found |= {(owner, key, key3, fact)
                                      for fact in _values(groups[key].get(key3), single, read)}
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
                            found |= {(owner, name, kind, key, target) for single in _listed(entry)
                                      for target in read(_reference(single))}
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
        return {target for single in _listed(entry) for target in read(_reference(single))}
    if kind == 'identifier':
        return {(single.get('option'), _plain(single.get('text'))) for single in _listed(entry)
                if isinstance(single, dict)}
    return {single for single in _listed(entry) if single}


def _judged(extracted, expected):
    '''The facts that count (see the module's text): ``(extracted, expected)``.'''
    def intra(fact):
        return len(fact) == 5 and fact[1] in INTRA

    def prop(fact):
        return len(fact) == 3 and fact[1] == PROPERTIES

    truth_properties = {(fact[0], fact[2]) for fact in expected if prop(fact)}
    extracted_properties = {(fact[0], fact[2]) for fact in extracted if prop(fact)}

    def stated(fact, others):
        return (fact[0], fact[2]) in others or any((fact[0], other) in others
                                                   for first, other in OPPOSITES if first == fact[2])

    kept_extracted = {fact for fact in extracted
                      if not (intra(fact) and fact not in expected)
                      and not (prop(fact) and not stated(fact, truth_properties))}
    kept_expected = {fact for fact in expected
                     if not (intra(fact) and fact not in extracted)
                     and not (prop(fact) and not stated(fact, extracted_properties))}
    return kept_extracted, kept_expected


def _texts(truth, extraction, matched, wanted):
    '''``{key: [similarity]}`` of the texts of the *wanted* truth items, each against its match's (0 if none).'''
    found = {}
    for identifier, item in truth.items.items():
        if identifier not in wanted:
            continue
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


def _symbols(document, read, owners=None):
    '''``{(formula, symbol, quantity)}`` of *document* (:func:`_rows`), its IDs read by *read* (owners by *owners*).'''
    return {(owner, symbol, target) for identifier, symbol, quantity in _rows(document)
            for owner in (owners or read)(identifier) for target in read(quantity)}


def _counting(fact):
    '''Whether a fact (or symbol row) counts: it belongs to an item that counts and refers to none that does not.'''
    return not any(isinstance(part, tuple) and part[:1] == ('drop',) for part in fact)


def score(extraction, truth, catalog, threshold=THRESHOLD, twins=None, names=None):
    '''How well the document *extraction* matches the document *truth* (both of the RDMO catalog *catalog*).

    Args:
        twins: ``{Wikidata ID: portal ID}`` of the portal items with a Wikidata QID (``wikidata:Q52139``:
            ``mardi:Q78652``); both IDs are read as the portal item's.
        names: ``{ID: name}`` of items entered only by their ID (the ID after *twins*).

    Returns:
        A dict:

        ``items``
            ``{'total': counts, 'sections': {section: counts}}`` (:func:`counts`)
            of the required items.
        ``optional``
            ``{'expected', 'found'}``: the truth's optional items, and how many were found.
        ``facts``
            ``{'total': counts, 'keys': {key or block: counts}}``.
        ``symbols``
            counts of the rows "formula, symbol, quantity".
        ``texts``
            ``{'similarity': mean, 'keys': {key: mean}}`` over the texts of the required items.
        ``reuse``
            ``{'portal', 'reused', 'created', 'missing', 'doubtful'}``: the truth's required
            portal items taken with their ID (or a twin), matched by an item of another ID, not
            matched; and the matches of a portal item of the extraction with another item of
            the truth, by symbol, link or a name less than :data:`STRONG` alike (to check by
            hand: a portal item reused with another meaning counts as found).
        ``matches``
            ``[{'truth', 'extraction', 'section', 'by', 'similarity', 'optional'}]``.
        ``missing``, ``extra``
            The IDs of the truth's required and the extraction's items without match.
        ``neutral``
            ``{ID: why}``: the items that count for nothing: the extraction's that match an
            optional item (``optional``), are part of a matched formulation (``part``) or a
            definition elsewhere (``definition``), and the truth's that are defined elsewhere
            (``defined elsewhere``).

        Items without ID are named ``truth#n`` or ``extraction#n`` (their
        place in ``items``).
    '''
    sections = layout(catalog)
    twins, names = twins or {}, names or {}
    truth, twinned = _prepared(truth, twins, names)
    extraction, twinned_too = _prepared(extraction, twins, names)
    expected, extracted = _Document(truth, sections, 'truth'), _Document(extraction, sections, 'extraction')
    required = expected.required()
    matched = match(expected, extracted, threshold, twinned | twinned_too)
    parts, covered, neutral, defined, elsewhere = _by_parts(expected, extracted, matched, required)
    matched += parts
    # A definition in the other place says what its symbols stand for, too
    matched += _by_symbol(expected, extracted, matched, elsewhere)
    to_extraction = {mine: theirs for mine, theirs, _, _ in matched}
    to_truth = {}
    for mine, theirs, _, _ in matched:
        to_truth.setdefault(theirs, []).append(mine)
    for mine, theirs, _, _ in matched:
        if mine not in required and to_truth[theirs] == [mine]:
            neutral[theirs] = 'optional'
    dropped = {identifier for identifier in expected.items if identifier not in required} | covered

    def read(identifier):
        if identifier in neutral:
            return [('drop', identifier)]
        if identifier in to_truth:
            return [('drop', mine) if mine in dropped else mine for mine in to_truth[identifier]]
        if identifier in extracted.items:
            return [('extra', identifier)]
        return [identifier]

    def owners(identifier):
        return [('drop', identifier)] if identifier in extracted.items and identifier not in to_truth else read(identifier)

    def symbol_owners(identifier):
        return [('drop', identifier)] if identifier in defined['extraction'] else owners(identifier)

    def symbol_same(identifier):
        return [('drop', identifier)] if identifier in defined['truth'] else same(identifier)

    def same(identifier):
        return [('drop', identifier) if identifier in dropped else identifier]

    def tally(section=None):
        def wanted(identifier, document):
            return section is None or document.section(identifier) == section
        mine = [identifier for identifier in expected.items
                if identifier in required and identifier not in covered and wanted(identifier, expected)]
        theirs = [identifier for identifier in extracted.items
                  if identifier not in neutral and wanted(identifier, extracted)]
        correct = sum(1 for identifier in mine if identifier in to_extraction)
        found = sum(1 for identifier in theirs
                    if any(truth_id in required for truth_id in to_truth.get(identifier, [])))
        return counts(correct, len(theirs), len(mine), found)

    items = {section: tally(section)
             for section in sorted({item[SECTION] for document in (expected, extracted)
                                    for item in document.items.values()})}

    facts_extracted, facts_expected = _judged({fact for fact in _facts(extracted, read, owners) if _counting(fact)},
                                              {fact for fact in _facts(expected, same) if _counting(fact)})
    keys = {}
    for key in sorted({fact[1] for fact in facts_expected | facts_extracted}):
        keys[key] = _compare({fact for fact in facts_extracted if fact[1] == key},
                             {fact for fact in facts_expected if fact[1] == key})

    counted = required - covered
    texts = _texts(expected, extracted, to_extraction, counted)
    every = [value for values in texts.values() for value in values]

    portal = [identifier for identifier in expected.items if is_portal_item(identifier) and identifier in counted]
    reused = sum(1 for identifier in portal if to_extraction.get(identifier) == identifier)
    created = sum(1 for identifier in portal if identifier in to_extraction) - reused
    optional = [identifier for identifier in expected.items if identifier not in required]
    doubtful = [{'truth': mine, 'extraction': theirs, 'by': how}
                for mine, theirs, how, likeness in matched
                if is_portal_item(theirs) and theirs != mine and mine in counted and likeness < STRONG]

    return {
        'items': {'total': tally(), 'sections': items},
        'optional': {'expected': len(optional),
                     'found': sum(1 for identifier in optional if identifier in to_extraction)},
        'facts': {'total': _compare(facts_extracted, facts_expected), 'keys': keys},
        'symbols': _compare({row for row in _symbols(extracted, read, symbol_owners) if _counting(row)},
                            {row for row in _symbols(expected, same, symbol_same) if _counting(row)}),
        'texts': {'similarity': round(sum(every) / len(every), 4) if every else 1.0,
                  'keys': {key: round(sum(values) / len(values), 4) for key, values in sorted(texts.items())}},
        'reuse': {'portal': len(portal), 'reused': reused, 'created': created,
                  'missing': len(portal) - reused - created, 'doubtful': doubtful},
        'matches': [{'truth': mine, 'extraction': theirs, 'section': expected.items[mine][SECTION],
                     'by': how, 'similarity': likeness, 'optional': mine not in required}
                    for mine, theirs, how, likeness in matched],
        'missing': [identifier for identifier in expected.items
                    if identifier in counted and identifier not in to_extraction],
        'extra': [identifier for identifier in extracted.items
                  if identifier not in to_truth and identifier not in neutral],
        'neutral': {**neutral, **dict.fromkeys(sorted(covered), 'defined elsewhere')},
    }
