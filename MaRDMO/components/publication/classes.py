'''The class of a publication of the MaRDI Portal or Wikidata, or what it is instead (#224).

A publication selected from the MaRDI Portal or Wikidata keeps its own class;
it is only checked that it is a publication.  On the portal, whose classes are
the ones MaRDI's importer gives (:data:`~MaRDMO.core.markers.PUBLICATION_CLASSES`),
by its classes; on Wikidata, whose classes are open-ended, by the rule of
:data:`~MaRDMO.core.searches.PUBLICATION_ROOTS` and
:data:`~MaRDMO.core.searches.PUBLICATION_EXCLUDED`, and its class by
:data:`~.types.WIKIDATA_CLASSES`: of its own classes, else of the ones it is
an instance of a subclass of (an academic journal article is a scholarly
article).  A portal item of a class MaRDMO does not know (one MaRDI's
importer brought from Wikidata, without its superclasses) is told by that
class's Wikidata QID, as a Wikidata item; the Zenodo importer's "information
resource" is a publication without a class of its own (#225).  An item without a class passes.
The answer is an Entrytype: the publication's class, or
``"not a publication: data set (MaRDI Portal)"``
(:class:`~.types.NotPublication`).
'''
import logging
from collections import defaultdict

import requests

from ...core.config import get_items, get_properties
from ...core.markers import PUBLICATION_CLASSES
from ...core.searches import PUBLICATION_EXCLUDED, PUBLICATION_ROOTS
from ...sources.wikibase import claim_values, entities_of, entity_classes
from ...sources.wikidata import wikidata_class_reach, wikidata_classes
from .types import PORTAL_PUBLICATIONS_WITHOUT_CLASS, WIKIDATA_CLASSES, NotPublication

logger = logging.getLogger(__name__)


# The classes, the more specific first (PUBLICATION_CLASSES, but a doctoral thesis is also a
# thesis, a "dissertation", on Wikidata)
SPECIFIC_FIRST = tuple(name for name in PUBLICATION_CLASSES[1:] if name != 'dissertation') + ('dissertation',)
# The Wikidata classes that give a publication its class
KINDS = sorted(WIKIDATA_CLASSES)


def _most_specific(names):
    '''The first of *names* in the order of SPECIFIC_FIRST; *publication* if none.'''
    return next((name for name in SPECIFIC_FIRST if name in names), 'publication')


def _wikidata_kind(classes, reached):
    '''The class of a Wikidata publication: by its own *classes*, else by the classes of *kinds* it *reached*.'''
    own = {WIKIDATA_CLASSES[qid] for qid in classes if qid in WIKIDATA_CLASSES}
    return _most_specific(own or {WIKIDATA_CLASSES[qid] for qid in reached if qid in WIKIDATA_CLASSES})


def portal_entrytype(classes, wikidata=None, reach=None):
    '''The Entrytype of a portal item of *classes* (``{class QID: label}``); ``None`` if it cannot be told now.

    A class MaRDMO does not know is told by its Wikidata QID (*wikidata*:
    ``{class QID: Wikidata QID}``) and what it reaches on Wikidata (*reach*,
    :func:`~MaRDMO.sources.wikidata.wikidata_class_reach`; ``None`` if that
    failed).
    '''
    if not classes:
        return 'publication'
    names = {get_items().get(name): name for name in PUBLICATION_CLASSES}
    own = {names[qid] for qid in classes if qid in names}
    if own:
        return _most_specific(own)
    mapped = [(wikidata or {}).get(qid) for qid in classes if (wikidata or {}).get(qid)]
    # The Zenodo importer's "information resource": a publication without a class of its own (#225)
    if PORTAL_PUBLICATIONS_WITHOUT_CLASS & set(mapped):
        return 'publication'
    if mapped and reach is None:
        return None
    reached = [reach[qid] for qid in mapped if qid in (reach or {})]
    if reached and any(entry['root'] for entry in reached) and not any(entry['excluded'] for entry in reached):
        return _wikidata_kind(mapped, [kind for entry in reached for kind in entry['kinds']])
    return NotPublication(sorted(classes.values(), key=str.lower)[0], 'MaRDI Portal').entrytype


def wikidata_entrytype(found):
    '''The Entrytype of a Wikidata item with the classes *found* (see :func:`~MaRDMO.sources.wikidata.wikidata_classes`).'''
    if not found['classes']:
        return 'publication'
    if found['root'] and not found['excluded']:
        return _wikidata_kind(found['classes'], found.get('kinds', ()))
    return NotPublication(sorted(found['classes'].values(), key=str.lower)[0], 'Wikidata').entrytype


def _portal_classes(qids, deadline=None):
    '''``({QID: {class QID: label}}, {class QID: its Wikidata QID})`` of the portal items *qids*; ``None`` if the lookup failed.

    From the items themselves (``wbgetentities``, #278), not from the SPARQL
    endpoint, which may lag behind: the classes of the publications, then the
    English labels and Wikidata QIDs of these classes.
    '''
    properties = get_properties()
    try:
        entities = entities_of('mardi', qids, 'claims', deadline=deadline)
        found = {}
        for key, entity in entities.items():
            qid = (entity.get('redirects') or {}).get('from') or key
            found[qid] = {cls: cls for cls in entity_classes(entity, properties['instance of']) if cls}
        class_qids = sorted({cls for classes in found.values() for cls in classes}, key=lambda qid: int(qid[1:]))
        class_entities = entities_of('mardi', class_qids, 'labels|claims', deadline=deadline) if class_qids else {}
    except (requests.exceptions.RequestException, ValueError) as error:
        logger.warning('Could not read the classes of portal publications: %s', error)
        return None
    wikidata = {}
    for cls, entity in class_entities.items():
        label = (entity.get('labels') or {}).get('en', {}).get('value')
        for classes in found.values():
            if cls in classes and label:
                classes[cls] = label
        twins = claim_values(entity, properties['Wikidata QID'])
        if twins:
            wikidata[cls] = twins[0]
    return defaultdict(dict, found), wikidata


def _portal_entrytypes(qids, deadline):
    '''``{mardi:QID: Entrytype}`` of the portal items *qids*: those whose class can be told now.'''
    answer = _portal_classes(qids, deadline)
    if answer is None:
        logger.warning('Could not get the classes of the portal publications %s', qids)
        return {}
    found, wikidata = answer
    names = {get_items().get(name) for name in PUBLICATION_CLASSES}
    # The classes MaRDMO does not know, of the items without one it knows: asked on Wikidata
    unknown = sorted({wikidata[cls] for qid in qids for cls in found.get(qid, {})
                      if cls in wikidata and not names & set(found[qid])})
    reach = wikidata_class_reach(unknown, PUBLICATION_ROOTS, PUBLICATION_EXCLUDED, KINDS, deadline) if unknown else {}
    entrytypes = {}
    for qid in qids:
        entrytype = portal_entrytype(found.get(qid, {}), wikidata, reach)
        if entrytype is None:
            logger.warning('Could not tell the class of the portal publication %s on Wikidata', qid)
        else:
            entrytypes[f'mardi:{qid}'] = entrytype
    return entrytypes


def publication_entrytypes(ids, deadline=None):
    '''``{ID: Entrytype}`` of the publications *ids* (``mardi:Q1``, ``wikidata:Q2``).

    One query per source (*deadline*: a :func:`time.monotonic` value by which
    they must answer, as a dropdown's), and Wikidata for the portal classes
    MaRDMO does not know.  An ID whose class cannot be told now (its source
    did not answer) is left out.
    '''
    entrytypes = {}
    mardi = sorted({identifier.split(':', 1)[1] for identifier in ids if identifier.startswith('mardi:')})
    wikidata = sorted({identifier.split(':', 1)[1] for identifier in ids if identifier.startswith('wikidata:')})
    if mardi:
        entrytypes.update(_portal_entrytypes(mardi, deadline))
    if wikidata:
        found = wikidata_classes(wikidata, PUBLICATION_ROOTS, PUBLICATION_EXCLUDED, KINDS, deadline)
        if found is None:
            logger.warning('Could not get the classes of the Wikidata publications %s', wikidata)
        else:
            entrytypes.update({f'wikidata:{qid}': wikidata_entrytype(found[qid]) for qid in found})
    return entrytypes


def with_entrytype(data):
    '''*data* (a citation, :class:`~.models.Publication`) with the Entrytype of its item, if it is one of the portal or Wikidata.

    A new publication found there by its identifier gets the class of that item.
    '''
    identifier = getattr(data, 'id', None) or ''
    if identifier.startswith(('mardi:', 'wikidata:')):
        found = publication_entrytypes([identifier]).get(identifier)
        if found:
            data.entrytype = found
    return data
