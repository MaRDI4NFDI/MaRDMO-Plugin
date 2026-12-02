'''The class of a publication of the MaRDI Portal or Wikidata, or what it is instead (#224).

A publication selected from the MaRDI Portal or Wikidata keeps its own class;
it is only checked that it is a publication.  On the portal, whose classes are
the ones MaRDI's importer gives (:data:`~MaRDMO.core.markers.PUBLICATION_CLASSES`),
by its classes; on Wikidata, whose classes are open-ended, by the rule of
:data:`~MaRDMO.core.searches.PUBLICATION_ROOTS` and
:data:`~MaRDMO.core.searches.PUBLICATION_EXCLUDED`.  An item without a class
passes.  The answer is an Entrytype: the publication's class, or
``"not a publication: data set (MaRDI Portal)"``
(:class:`~.types.NotPublication`).
'''
import logging
from collections import defaultdict

from ...core.config import get_items, get_properties, get_url
from ...core.markers import PUBLICATION_CLASSES
from ...core.searches import PUBLICATION_EXCLUDED, PUBLICATION_ROOTS
from ...sources.sparql import get_sparql_query, query_sparql
from ...sources.wikidata import wikidata_classes
from .types import WIKIDATA_CLASSES, NotPublication

logger = logging.getLogger(__name__)


def _most_specific(names):
    '''The first of *names* in the order of PUBLICATION_CLASSES, *publication* last; *publication* if none.'''
    return next((name for name in PUBLICATION_CLASSES[1:] if name in names), 'publication')


def portal_entrytype(classes):
    '''The Entrytype of a portal item of *classes* (``{class QID: label}``).'''
    if not classes:
        return 'publication'
    names = {get_items().get(name): name for name in PUBLICATION_CLASSES}
    own = {names[qid] for qid in classes if qid in names}
    if own:
        return _most_specific(own)
    return NotPublication(sorted(classes.values(), key=str.lower)[0], 'MaRDI Portal').entrytype


def wikidata_entrytype(found):
    '''The Entrytype of a Wikidata item with the classes *found* (see :func:`~MaRDMO.sources.wikidata.wikidata_classes`).'''
    if not found['classes']:
        return 'publication'
    if found['root'] and not found['excluded']:
        return _most_specific({WIKIDATA_CLASSES[qid] for qid in found['classes'] if qid in WIKIDATA_CLASSES})
    return NotPublication(sorted(found['classes'].values(), key=str.lower)[0], 'Wikidata').entrytype


def _portal_classes(qids, deadline=None):
    '''``{QID: {class QID: label}}`` of the portal items *qids*; ``None`` if the query failed.'''
    query = get_sparql_query('components/publication/queries/classes_mardi.sparql').format(
        ' '.join(f'wd:{qid}' for qid in qids), **get_items(), **get_properties())
    rows = query_sparql(query, get_url('mardi', 'sparql'), strict=True, deadline=deadline)
    if rows is None:
        return None
    found = defaultdict(dict)
    for row in rows:
        classes = found[row['item']['value'].rsplit('/', 1)[-1]]
        if 'class' in row:
            cls = row['class']['value'].rsplit('/', 1)[-1]
            classes[cls] = row.get('label', {}).get('value') or cls
    return found


def publication_entrytypes(ids, deadline=None):
    '''``{ID: Entrytype}`` of the publications *ids* (``mardi:Q1``, ``wikidata:Q2``).

    One query per source (*deadline*: a :func:`time.monotonic` value by which
    they must answer, as a dropdown's).  An ID whose source did not answer is
    left out: its class cannot be told now.
    '''
    entrytypes = {}
    mardi = sorted({identifier.split(':', 1)[1] for identifier in ids if identifier.startswith('mardi:')})
    wikidata = sorted({identifier.split(':', 1)[1] for identifier in ids if identifier.startswith('wikidata:')})
    if mardi:
        found = _portal_classes(mardi, deadline)
        if found is None:
            logger.warning('Could not get the classes of the portal publications %s', mardi)
        else:
            entrytypes.update({f'mardi:{qid}': portal_entrytype(found.get(qid, {})) for qid in mardi})
    if wikidata:
        found = wikidata_classes(wikidata, PUBLICATION_ROOTS, PUBLICATION_EXCLUDED, deadline)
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
