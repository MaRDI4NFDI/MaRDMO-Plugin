'''Wikidata: which of its items fit a dropdown, by their classes (#170), and their DOIs.

A dropdown offers Wikidata items of certain kinds only: those that are an
instance or a subclass of something at or below its *roots* (e.g. software
for the software dropdown), or, where no class fits (research problems),
those that are not an instance of a class of a *noise* list (persons, taxa,
articles, …).  :func:`wikidata_matches` answers this for the hits of a
search with one SPARQL query, walking from each item's classes upwards.

QLever's public Wikidata endpoint (all of Wikidata, updated live) answers
such queries in a fraction of a second; Wikidata's own query service (QLever
too since WDQS v2, #228, but without the scholarly articles in its main
graph) is asked if it fails.  If both fail
the caller shows the hits unfiltered, as before.  Answers are cached per item
and set of classes, so items found again are not checked again.

:func:`wikidata_dois` gives the DOIs of Wikidata publications (#158).
'''

import hashlib
import json
import logging
import re
import time

import requests

from django.core.cache import cache

from ..core.constants import WIKIDATA
from . import http, sparql
from .wikibase import claim_values, entities_of

logger = logging.getLogger(__name__)

# Class memberships rarely change; a checked item is not checked again for so long
CLASS_CHECK_TIMEOUT = 24 * 60 * 60
# QLever answers within a second; a longer wait leaves no time for Wikidata's endpoint
QLEVER_TIMEOUT = 3

# Only these go into a query; anything else (e.g. typed by a user) does not fit
QID = re.compile(r'Q[1-9][0-9]*')

PREFIXES = (
    'PREFIX wd: <http://www.wikidata.org/entity/>\n'
    'PREFIX wdt: <http://www.wikidata.org/prop/direct/>\n'
)


def _qid(item):
    '''*item* as a bare QID (``wikidata:Q42`` → ``Q42``).'''
    return item.removeprefix('wikidata:')


def _values(name, qids):
    return f'VALUES ?{name} {{ {" ".join(f"wd:{qid}" for qid in sorted(qids))} }}'


def query_roots(qids, roots, wikidata=False):
    '''The query for the *qids* that are an instance or subclass of something at or below *roots*.

    The same for both endpoints (*wikidata* is the main graph of Wikidata's
    query service, which makes no difference here).
    '''
    return (f'SELECT DISTINCT ?item WHERE {{\n'
            f'  {_values("item", qids)}\n'
            f'  {{ ?item wdt:P31 ?class . }} UNION {{ ?item wdt:P279 ?class . }}\n'
            f'  ?class wdt:P279* ?root .\n'
            f'  {_values("root", roots)}\n'
            f'}}')


def query_noise(qids, noise, wikidata=False):
    '''The query for the *qids* that are an instance of a class of *noise* or of one of its subclasses.

    The main graph of Wikidata's query service (*wikidata*) does not have
    scholarly articles at all: they are in a graph of their own.  There an item the endpoint
    does not know (it has no modification date) counts as noise too; an
    item without a class it knows does not.
    '''
    if not wikidata:
        return (f'SELECT DISTINCT ?item WHERE {{\n'
                f'  {_values("item", qids)}\n'
                f'  ?item wdt:P31 ?class .\n'
                f'  ?class wdt:P279* ?noise .\n'
                f'  {_values("noise", noise)}\n'
                f'}}')
    return (f'SELECT DISTINCT ?item WHERE {{\n'
            f'  {_values("item", qids)}\n'
            f'  OPTIONAL {{ ?item schema:dateModified ?modified . }}\n'
            f'  OPTIONAL {{ ?item wdt:P31 ?class .\n'
            f'             ?class wdt:P279* ?noise .\n'
            f'             {_values("noise", noise)} }}\n'
            f'  FILTER(!BOUND(?modified) || BOUND(?noise))\n'
            f'}}')


def _rows(qids, build, deadline):
    '''The rows of the query of *build* for *qids*: QLever first, then Wikidata's endpoint; ``None`` if both fail.'''
    rows = sparql.query_sparql(PREFIXES + build(qids, wikidata=False), WIKIDATA['qlever'], strict=True,
                                waits=(), deadline=time.monotonic() + QLEVER_TIMEOUT)
    if rows is None:
        logger.warning('Class check: QLever failed; asking Wikidata.')
        rows = sparql.query_sparql(PREFIXES + build(qids, wikidata=True), WIKIDATA['sparql'], strict=True, waits=(),
                                    deadline=deadline)
    return rows


def _found(qids, build, deadline):
    '''The *qids* the query of *build* returns: QLever first, then Wikidata's endpoint; ``None`` if both fail.'''
    rows = _rows(qids, build, deadline)
    if rows is None:
        logger.warning('Class check: QLever and Wikidata failed; the hits are not filtered.')
        return None
    return {row['item']['value'].rsplit('/', 1)[-1] for row in rows}


def query_item_classes(qids, wikidata=False):
    '''The query for the classes of the *qids*, with their English labels (#224).'''
    return ('PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>\n'
            f'SELECT ?item ?class ?label WHERE {{\n'
            f'  {_values("item", qids)}\n'
            f'  ?item wdt:P31 ?class .\n'
            f'  OPTIONAL {{ ?class rdfs:label ?label . FILTER(LANG(?label) = "en") }}\n'
            f'}}')


def query_reached(qids, classes, wikidata=False):
    '''The query for which of *classes* each of the *qids* is an instance of, or of a subclass (#224).'''
    return (f'SELECT DISTINCT ?item ?reached WHERE {{\n'
            f'  {_values("item", qids)}\n'
            f'  {_values("reached", classes)}\n'
            f'  ?item wdt:P31/wdt:P279* ?reached .\n'
            f'}}')


def wikidata_classes(items, roots, excluded, deadline=None):
    '''The classes of the Wikidata *items*, and whether they reach *roots* or *excluded* (#224).

    ``{QID: {'classes': {class QID: label}, 'root': bool, 'excluded': bool}}``
    (keyed by QID; *items* may be ``wikidata:`` IDs); ``None`` if QLever and
    Wikidata's endpoint both failed.  Anything that is not a QID is not asked
    for.  Two short queries (one with both would take seconds on QLever); the
    main graph of Wikidata's query service does not have the scholarly
    articles, which there are items without a class.  Each answer is cached
    for :data:`CLASS_CHECK_TIMEOUT`.
    '''
    if not all(QID.fullmatch(cls) for cls in [*roots, *excluded]):
        raise ValueError('roots and excluded must be QIDs')
    qids = [qid for qid in dict.fromkeys(_qid(item) for item in items) if QID.fullmatch(qid)]
    scope = hashlib.sha1(json.dumps(['publication', sorted(roots), sorted(excluded)]).encode()).hexdigest()
    keys = {qid: f'mardmo_classes_{scope}_{qid}' for qid in qids}
    cached = cache.get_many(list(keys.values()))
    known = {qid: cached[key] for qid, key in keys.items() if key in cached}
    unknown = [qid for qid in qids if qid not in known]
    if unknown:
        own = _rows(unknown, query_item_classes, deadline)
        reached = None if own is None else _rows(
            unknown, lambda q, wikidata: query_reached(q, sorted({*roots, *excluded}), wikidata), deadline)
        if reached is None:
            logger.warning('Publication check: QLever and Wikidata failed; the class cannot be told now.')
            return None
        found = {qid: {'classes': {}, 'root': False, 'excluded': False} for qid in unknown}
        for row in own:
            entry = found.get(row['item']['value'].rsplit('/', 1)[-1])
            if entry is not None:
                cls = row['class']['value'].rsplit('/', 1)[-1]
                entry['classes'][cls] = row.get('label', {}).get('value') or entry['classes'].get(cls) or cls
        for row in reached:
            entry = found.get(row['item']['value'].rsplit('/', 1)[-1])
            if entry is not None:
                cls = row['reached']['value'].rsplit('/', 1)[-1]
                entry['root'] |= cls in roots
                entry['excluded'] |= cls in excluded
        cache.set_many({keys[qid]: entry for qid, entry in found.items()}, CLASS_CHECK_TIMEOUT)
        known.update(found)
    return {qid: known[qid] for qid in qids}


def wikidata_matches(items, roots=None, noise=None, deadline=None):
    '''Which Wikidata *items* fit: ``{QID: bool}``, or ``None`` if the check failed.

    With *roots*, an item fits if it is an instance or a subclass of
    something at or below one of them.  With *noise* (where no class fits),
    an item fits if it is not an instance of a class of *noise* or of one
    of its subclasses.  *items* may be QIDs or ``wikidata:`` IDs; the answer
    is keyed by QID.  Anything that is not a QID does not fit and is not
    asked for.

    Args:
        items:    QIDs or ``wikidata:`` IDs, e.g. the hits of a label search.
        roots:    QIDs of the classes an item must be at or below.
        noise:    QIDs of the classes an item must not be an instance of.
        deadline: :func:`time.monotonic` value by which Wikidata's endpoint
                  must answer (default: a search's, :func:`~MaRDMO.sources.http.search_deadline`).

    Returns:
        ``{QID: True/False}`` for every item; ``None`` if QLever and
        Wikidata's endpoint both failed (nothing of it is cached).
    '''
    if (roots is None) == (noise is None):
        raise ValueError('wikidata_matches needs either roots or noise')
    if not all(QID.fullmatch(cls) for cls in (roots if roots is not None else noise)):
        raise ValueError('roots and noise must be QIDs')
    qids = list(dict.fromkeys(_qid(item) for item in items))
    if not qids:
        return {}
    classes = sorted(roots if roots is not None else noise)
    scope = hashlib.sha1(json.dumps(['roots' if roots is not None else 'noise', classes]).encode()).hexdigest()
    known = {qid: False for qid in qids if not QID.fullmatch(qid)}
    keys = {qid: f'mardmo_class_{scope}_{qid}' for qid in qids if qid not in known}
    cached = cache.get_many(list(keys.values()))
    known.update({qid: cached[key] for qid, key in keys.items() if key in cached})
    unknown = [qid for qid in qids if qid not in known]
    if unknown:
        if roots is not None:
            found = _found(unknown, lambda q, wikidata: query_roots(q, classes, wikidata), deadline
                           or http.search_deadline())
        else:
            found = _found(unknown, lambda q, wikidata: query_noise(q, classes, wikidata), deadline
                           or http.search_deadline())
        if found is None:
            return None
        # With roots the query returns the items that fit, with noise those that do not
        checked = {qid: (qid in found) == (roots is not None) for qid in unknown}
        cache.set_many({keys[qid]: fits for qid, fits in checked.items()}, CLASS_CHECK_TIMEOUT)
        known.update(checked)
    return {qid: known[qid] for qid in qids}


# Wikidata's DOI property (the portal's is "DOI" in properties.json)
WIKIDATA_DOI = 'P356'
# Wikidata's arXiv ID and zbMATH Open document ID (the Zbl number; Wikidata has no DE number)
WIKIDATA_ARXIV = 'P818'
WIKIDATA_ZBL = 'P894'


def wikidata_dois(qids):
    '''``{QID: DOI}`` of the Wikidata items *qids* that have a DOI (P356; the first one).

    One ``wbgetentities`` request per :data:`~MaRDMO.sources.wikibase.ENTITIES_PER_REQUEST` items.  A
    lookup that fails finds no DOIs.
    '''
    qids = sorted(set(qids))
    if not qids:
        return {}
    try:
        entities = entities_of('wikidata', qids, 'claims')
    except (requests.exceptions.RequestException, ValueError) as error:
        logger.warning('Could not look up the DOIs of Wikidata publications: %s', error)
        return {}
    # Some have their DOI with a leading "/"
    return {qid: dois[0].lstrip('/') for qid in qids if (dois := claim_values(entities.get(qid, {}), WIKIDATA_DOI))}
