'''The names of the tabs of a MaRDMO documentation: a prefix per section and the tab's number.

Every tab of a section is called by the section's prefix and its number,
``prefix + (set index + 1)``: ``MM1``, ``F4``, ``QQK12``.  The name is the
tab's, whoever makes it: MaRDMO's fill-in, an import, or the user in the
interview (MaRDMO.router gives every saved tab answer its name), so the names
of the tabs and of the pages the checks report cannot diverge.  Deleting a
tab leaves a gap, as the numbers are the tabs' own.

Research problems (model catalogs) and algorithmic tasks (algorithm catalog)
share the attribute ``domain/problem``: the prefix depends on the catalog.
'''
from .constants import BASE_URI

_MODEL = {
    'model': 'MM', 'formulation': 'F', 'quantity': 'QQK', 'task': 'CT', 'problem': 'RP', 'field': 'AD',
    'publication': 'P',
}
_ALGORITHM = {'algorithm': 'A', 'problem': 'AT', 'benchmark': 'B', 'software': 'S', 'publication': 'P'}
_WORKFLOW = {
    'workflow': 'IW', 'processstep': 'PS', 'dataset': 'DS', 'hardware': 'HW', 'software': 'S', 'algorithm': 'A',
    'publication': 'P',
}
# {catalog name: {section: prefix}}: the sections with tabs of each catalog
TAB_PREFIXES = {
    'mardmo-model-catalog': _MODEL,
    'mardmo-model-basics-catalog': _MODEL,
    'mardmo-algorithm-catalog': _ALGORITHM,
    'mardmo-interdisciplinary-workflow-catalog': _WORKFLOW,
}
_DOMAIN = f'{BASE_URI}domain/'


def tab_name(catalog, attribute, set_prefix, set_index):
    '''The name of the tab whose answer has *attribute*, *set_prefix* and *set_index* in *catalog*; ``None`` if it is none.

    *catalog* is the catalog's name (``mardmo-model-catalog``), *attribute*
    the attribute's URI.  Only the answer that is the tab itself (the
    section's attribute, no set prefix) has a name.
    '''
    if set_prefix or set_index is None or not (attribute or '').startswith(_DOMAIN):
        return None
    prefix = TAB_PREFIXES.get(catalog, {}).get(attribute[len(_DOMAIN):])
    return f'{prefix}{set_index + 1}' if prefix else None
