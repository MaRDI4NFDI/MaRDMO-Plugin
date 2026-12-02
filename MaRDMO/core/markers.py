'''The markers MaRDMO gives the items it exports: class, community, profile type (#141).

Also the further classes of exported items: the data properties of
MathModDB items (:func:`get_data_properties`) and the reproducibility of
workflows (:data:`REPRODUCIBILITY`).  These are the MaRDI Portal's
vocabulary, shared by the catalogs: the workflow catalog uses the markers of
models and algorithms too.

An existing item of the MaRDI Portal gets only the markers it lacks and that
do not contradict the ones it has, so it never ends up with a second MaRDMO
class, community or profile type.  A class contradicts if the item has a
class of another MaRDMO family; classes MaRDMO does not use (e.g. *open
source software*) do not count.
'''
from dataclasses import dataclass
from functools import lru_cache

from .config import get_items
from .properties import get_mathmoddb

# Key-Item Map for Class-Independent Data Properties
INDEPENDENT_PROPERTIES = [
    ('is_ordinary_differential_equation',   'ordinary differential equation'),
    ('is_partial_differential_equation',    'partial differential equation'),
    ('is_stochastic_differential_equation', 'stochastic differential equation'),
    ('is_integro_differential_equation',    'integro-differential equation'),
    ('is_chemical_constant',                'chemical constant'),
    ('is_mathematical_constant',            'mathematical constant'),
    ('is_physical_constant',                'physical constant'),
]

# Key-Item Map for Class-Dependent Data Properties
DEPENDENT_PROPERTIES = [
    ('is_deterministic',     'deterministic'),
    ('is_stochastic',        'probabilistic'),
    ('is_dimensional',       'dimensional'),
    ('is_dimensionless',     'dimensionless'),
    ('is_dynamic',           'dynamic'),
    ('is_static',            'static'),
    ('is_linear',            'linear'),
    ('is_not_linear',        'nonlinear'),
    ('is_space_continuous',  'continuous-space'),
    ('is_space_discrete',    'discrete-space'),
    ('is_time_continuous',   'continuous-time'),
    ('is_time_discrete',     'discrete-time'),
]


def get_data_properties(item_type):
    """Return a URL→QID mapping of data properties for the given *item_type*.

    Combines class-independent properties (the same for all entity types) with
    class-dependent properties whose Wikibase item QID is suffixed with the
    *item_type* string (e.g. ``"linear model"`` → ``"linear quantity"``).

    Args:
        item_type: Entity class string, e.g. ``"model"``, ``"task"``,
                   ``"quantity"``, or ``"quantity kind"``.

    Returns:
        Dict mapping MathModDB property URL to Wikibase item QID.
    """

    # Get MathModDB Mapping and Items
    mathmoddb = get_mathmoddb()
    items = get_items()

    # Add class-independent Properties
    properties = {
        mathmoddb.get(key=k)["url"]: items.get(label)
        for k, label in INDEPENDENT_PROPERTIES
    }

    # Add class-dependent Properties
    properties.update({
        mathmoddb.get(key=k)["url"]: items.get(f'{label} {item_type}')
        for k, label in DEPENDENT_PROPERTIES
    })

    return properties


# The classes of the reproducibility aspects of a workflow (names in items.json)
REPRODUCIBILITY = {
    'mathematical':    'mathematically reproducible research workflow',
    'runtime':         'runtime reproducible research workflow',
    'result':          'result reproducible research workflow',
    'originalplatform': 'original platform reproducible research workflow',
    'otherplatform':   'cross-platform reproducible research workflow',
}

IRREPRODUCIBILITY = {
    'mathematical':    'mathematically irreproducible research workflow',
    'runtime':         'runtime irreproducible research workflow',
    'result':          'result irreproducible research workflow',
    'originalplatform': 'original platform irreproducible research workflow',
    'otherplatform':   'cross-platform irreproducible research workflow',
}


# The classes of a publication (names in items.json), as the MaRDI Portal has them (#224): the
# first is the class of a publication without a more specific one
PUBLICATION_CLASSES = (
    'publication', 'scholarly article', 'book', 'chapter', 'monograph', 'conference paper', 'proceedings',
    'report', 'dissertation', 'doctoral thesis', 'preprint', 'presentation', 'poster',
)

# Main class of a section (name in items.json): its other classes, and the
# item types of its data-property classes (e.g. "linear model", see
# get_data_properties)
FAMILIES = {
    'academic discipline': ((), ()),
    'research problem': ((), ()),
    'mathematical model': ((), ('model',)),
    'computational task': ((), ('task',)),
    'formula': ((), ('equation',)),
    'quantity': (('kind of quantity',), ('quantity', 'quantity kind')),
    'algorithm': ((), ()),
    'algorithmic task': ((), ()),
    'software': ((), ()),
    'benchmark': ((), ()),
    'research workflow': (('transferable research workflow', *REPRODUCIBILITY.values(),
                           *IRREPRODUCIBILITY.values()), ()),
    'process step': ((), ()),
    'computer hardware': ((), ()),
    'CPU model': ((), ()),
    'data set': (('binary data', 'text data', 'proprietary information', 'open data'), ()),
    'method': ((), ()),
    'research tool': ((), ()),
    'programming language': ((), ()),
    'human': ((), ()),
    'scientific journal': ((), ()),
    'publication': (PUBLICATION_CLASSES[1:], ()),
}


# The property of each kind of marker (name in properties.json)
MARKER_PROPERTIES = {'class': 'instance of', 'community': 'community', 'profile': 'MaRDI profile type'}


@dataclass(frozen=True)
class Markers:
    '''The markers a section gives its items: names of items in items.json, or ``None``.'''
    cls: str
    community: str | None = None
    profile: str | None = None

    def qids(self):
        '''``{'class': QID, 'community': QID or None, 'profile': QID or None}``.'''
        items = get_items()
        return {'class': items[self.cls],
                'community': items[self.community] if self.community else None,
                'profile': items[self.profile] if self.profile else None}


# Markers of the authors, journals and publications; every catalog has them.  A publication's
# section is its class (publication_section)
PUBLICATION_MARKERS = {
    'author': Markers('human', None, 'MaRDI person profile'),
    'journal': Markers('scientific journal', None, 'MaRDI journal profile'),
    **{name: Markers(name, None, 'MaRDI publication profile') for name in PUBLICATION_CLASSES},
}


def publication_section(entrytype):
    '''The section of the markers of a publication of the class *entrytype* (#224).

    Its class if it is one of :data:`PUBLICATION_CLASSES` the vocabulary has,
    else *publication*: an unknown class, none, or a class the Wikibase does
    not have.
    '''
    if entrytype in PUBLICATION_CLASSES and entrytype in get_items():
        return entrytype
    return 'publication'


_SOFTWARE = {
    'software': Markers('software', None, 'MaRDI software profile'),
    # Software that implements an algorithm of the documentation
    'implementing software': Markers('software', 'MathAlgoDB', 'MaRDI software profile'),
    'programminglanguage': Markers('programming language'),
}
# Research fields of the model catalogs and academic disciplines of the workflow catalog (#147)
_DISCIPLINE = Markers('academic discipline', 'MathModDB', 'MaRDI research field profile')

# The markers the export gives the items of each section: {catalog: {section: Markers}}.
# The workers read them from here (CatalogExport._add_common_metadata), the
# preview decides with them whether a portal item may be reused (duplicates.py).
SECTION_MARKERS = {
    'model': {
        'field': _DISCIPLINE,
        'problem': Markers('research problem', 'MathModDB', 'MaRDI research problem profile'),
        'model': Markers('mathematical model', 'MathModDB', 'MaRDI model profile'),
        'task': Markers('computational task', 'MathModDB', 'MaRDI task profile'),
        'formulation': Markers('formula', 'MathModDB', 'MaRDI formula profile'),
        'quantity': Markers('quantity', 'MathModDB', 'MaRDI quantity profile'),
        'quantity kind': Markers('kind of quantity', 'MathModDB', 'MaRDI quantity profile'),
        **PUBLICATION_MARKERS,
    },
    'algorithm': {
        'algorithm': Markers('algorithm', 'MathAlgoDB', 'MaRDI algorithm profile'),
        'problem': Markers('algorithmic task', 'MathAlgoDB', 'MaRDI task profile'),
        'benchmark': Markers('benchmark', 'MathAlgoDB'),
        **_SOFTWARE,
        **PUBLICATION_MARKERS,
    },
    'workflow': {
        'workflow': Markers('research workflow', None, 'MaRDI workflow profile'),
        'processstep': Markers('process step'),
        'algorithm': Markers('algorithm', 'MathAlgoDB', 'MaRDI algorithm profile'),
        'algorithmictask': Markers('algorithmic task', 'MathAlgoDB', 'MaRDI task profile'),
        'hardware': Markers('computer hardware'),
        'cpu': Markers('CPU model'),
        'dataset': Markers('data set', None, 'MaRDI data set profile'),
        'method': Markers('method'),
        'instrument': Markers('research tool'),
        'academicdiscipline': _DISCIPLINE,
        **_SOFTWARE,
        **PUBLICATION_MARKERS,
    },
}


def allowed(kind, value, portal):
    '''Whether the marker *kind* (``class``, ``community``, ``profile``) *value* (QID) may be added.

    *portal* are the markers of an existing portal item (``{'class': set,
    'community': set, 'profile': set}``): it gets only a marker it lacks and
    that does not contradict its own.
    '''
    if kind == 'class':
        return not class_contradicts(value, portal['class'])
    return not portal[kind] or value in portal[kind]


def contradictions(markers, portal):
    '''The kinds (``class``, ``community``, ``profile``) of *markers* (:class:`Markers`)
    that contradict the markers *portal* of an existing item: empty if it may be reused.'''
    return [kind for kind, value in markers.qids().items() if value and not allowed(kind, value, portal)]


@lru_cache(maxsize=None)
def class_families():
    '''``{class QID: names of the families it belongs to}`` for every MaRDMO class.

    Classes of several families (e.g. "ordinary differential equation", a
    data-property class of models, tasks and formulas) belong to all of them.
    '''
    items = get_items()
    families = {}
    for main, (others, data_property_types) in FAMILIES.items():
        members = {items[main], *(items[name] for name in others)}
        for item_type in data_property_types:
            members |= {qid for qid in get_data_properties(item_type).values() if qid}
        for qid in members:
            families.setdefault(qid, set()).add(main)
    return families


def class_contradicts(section_class, item_classes):
    '''Whether *item_classes* (QIDs) contradict the class *section_class* (QID) a section sets.

    True if the item has a MaRDMO class of another family than the section's.
    '''
    families = class_families()
    section = families.get(section_class, set())
    return any(families[qid].isdisjoint(section) for qid in item_classes if qid in families)
