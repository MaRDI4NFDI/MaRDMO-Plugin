'''Every table MaRDMO's shared code works with, as one JSON document ("photo"): :func:`tables`.

The tables are to move from the shared code to the declarations of the
catalogs (the neutral base).  tests/unit/test_tables.py compares them with
``tests/data/tables.json``, which was written before: only *where* this module
reads a table may change with such a move, never the file.  Lists keep their
order, the entries of dicts and sets are sorted; a function or class is its
name, without its module.
'''
from dataclasses import asdict, is_dataclass
from functools import partial

from django.utils.functional import Promise

from MaRDMO import builders
from MaRDMO.algorithm import constants as algorithm
from MaRDMO.components import embed, tex_check
from MaRDMO.components.fill import base
from MaRDMO.components.publication import constants as publication
from MaRDMO.core import constants, markers, properties, searches, tabs
from MaRDMO.core.catalogs import catalogs, registrations
from MaRDMO.exchange import preview
from MaRDMO.export import checks, curation, success, worker
from MaRDMO.model import constants as model
from MaRDMO.optionsets import OPTIONSET_PROVIDERS
from MaRDMO.project import pages
from MaRDMO.workflow import constants as workflow

MODULES = {'model': model, 'algorithm': algorithm, 'workflow': workflow}
# What a row of the searches derives from the other tables
DERIVED = ('with_answers', 'classes', 'profiles', 'classes_without_profile', 'excluded_classes', 'search_sources',
           'noise_filtered', 'wikidata_roots', 'wikidata_noise')


def plain(value):
    '''*value* as JSON has it; an unknown kind of value is an error, not its ``repr``.'''
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, Promise):
        return str(value)
    if isinstance(value, dict):
        named = {' | '.join(map(str, key)) if isinstance(key, tuple) else name(key): plain(entry)
                 for key, entry in value.items()}
        assert len(named) == len(value), f'two keys with one name: {list(value)}'
        return dict(sorted(named.items()))
    if isinstance(value, (set, frozenset)):
        return sorted(map(plain, value))
    if isinstance(value, (list, tuple)):
        return [plain(entry) for entry in value]
    if is_dataclass(value) and not isinstance(value, type):
        return plain(asdict(value))
    if callable(value):
        return name(value)
    raise TypeError(f'{type(value)}: {value!r}')


def name(value):
    '''The name of a function, method or class (``Information.problem``), or *value* as text.'''
    if isinstance(value, partial):
        return f'partial {name(value.func)}'
    return value.__qualname__ if callable(value) else str(value)


def _registry(registry):
    return {key: [entry['label'], entry['url']] for key, entry in registry._by_key.items()}


def _searches():
    # Publications are found by their identifier: they have no Wikidata roots
    return {
        'providers': {key: {**asdict(row), **{derived: getattr(row, derived) for derived in DERIVED
                                              if not (row.by_identifier and derived == 'wikidata_roots')}}
                      for key, row in searches.PROVIDERS.items()},
        'provider settings': OPTIONSET_PROVIDERS,
        'wikidata roots': searches.WIKIDATA_ROOTS,
        'profiles': searches.PROFILES,
        'no wikidata': searches.NO_WIKIDATA,
        'noise filtered': searches.NOISE_FILTERED,
        'wikidata noise': searches.WIKIDATA_NOISE,
        'types for other templates': embed.TYPES,
        'types with short names': embed.SHORT_NAMES,
    }


def _markers():
    kinds = sorted({kind for _others, kinds in markers.FAMILIES.values() for kind in kinds})
    return {
        'sections': {catalog: {section: {**asdict(row), 'qids': row.qids()} for section, row in sections.items()}
                     for catalog, sections in markers.SECTION_MARKERS.items()},
        'families': markers.FAMILIES,
        'class families': markers.class_families(),
        'data properties': {kind: markers.get_data_properties(kind) for kind in kinds},
        'reproducibility': markers.REPRODUCIBILITY,
        'irreproducibility': markers.IRREPRODUCIBILITY,
    }


def _catalogs():
    found = {}
    for key, catalog in catalogs().items():
        found[key] = {'kind': catalog.kind, 'questions': catalog.questions, 'template': catalog.template,
                      'subset': catalog.subset, 'documents': catalog.documents}
        if catalog.documents:
            found[key].update({
                'worker': catalog.prepare_class.__name__,
                'markers': catalog.prepare_class.catalog,
                'checks': catalog.checks_class.__name__,
                'section names': catalog.checks_class.section_map,
                'page sections': catalog.checks_class.page_sections,
            })
    return found


def _modules():
    return {
        registration.question_set or 'search': {
            'fills': registration.fills,
            'relation targets': registration.relation_targets() if registration.targets else None,
        } for registration in registrations()}


def tables():
    '''All tables, as JSON has them: ``{area: {table: content}}``.'''
    return plain({
        'searches': _searches(),
        'markers': _markers(),
        'catalogs': _catalogs(),
        'modules': _modules(),
        'tabs': tabs.TAB_PREFIXES,
        'router': {
            'post save': builders.build_post_save_handler_set(),
            'post delete': builders.build_post_delete_handler_set(),
            'pre save': builders.build_presave_validator_map(),
        },
        'relations': {key: module.get_relations() for key, module in MODULES.items()},
        'preview relations': {key: module.preview_relations for key, module in MODULES.items()},
        'ontologies': {
            'mathmoddb': _registry(properties.get_mathmoddb()),
            'mathalgodb': _registry(properties.get_mathalgodb()),
            'publication': _registry(properties.get_publication_mapping()),
        },
        'model': {
            'properties of a class': model.data_properties_per_class,
            'contradicting properties': model.data_properties_check,
            'references': model.qudt_reference_ids,
            'relations of the fill-in': model.props,
            'with assumption': model.QUANTITY_WITH_ASSUMPTION,
            'relation questions': model.relation_uris,
            'relatant questions': model.relatant_uris,
            'preview map': model.preview_map_general,
            'preview map of quantities': model.preview_map_quantity,
        },
        'algorithm': {
            'relations of the fill-in': algorithm.PROPS,
            'references': algorithm.benchmark_reference_ids,
        },
        'workflow': {'relations of the fill-in': workflow.PROPS},
        'algorithm and software': {
            'algorithm relations': constants.ALGORITHM_PROPS,
            'software relations': constants.SOFTWARE_PROPS,
            'software references': constants.SOFTWARE_REFERENCES,
            'benchmark references': constants.BENCHMARK_REFERENCES,
            'software reference options': constants.software_reference_ids,
            'algorithm twins': base.twin_fields('algorithm', base.ALGORITHM_TWINS),
            'software twins': base.twin_fields('algorithm', base.SOFTWARE_TWINS),
        },
        'publication': {'routing': publication.routing(), 'relations of the fill-in': publication.PROPS},
        'project': {'generic descriptions': pages.GENERIC_DESCRIPTIONS},
        'checks': {
            'row blocks': checks.ROW_BLOCKS,
            'software references': checks.SOFTWARE_REFERENCE_CHECKS,
            'benchmark references': checks.BENCHMARK_REFERENCE_CHECKS,
            'reference properties': checks.REFERENCE_PROPERTIES,
            'formula sections': tex_check._FORMULA_SECTIONS,
        },
        'export': {
            'plain items': worker.PLAIN_ITEMS,
            'quantity kinds': curation.QUANTITY_KINDS,
            'qudt references': curation.QUDT_REFERENCES,
            'class order': success.CLASS_ORDER,
            'identifier links': success.OBJECT_URLS,
        },
        'exchange': {
            'headings': preview.HEADINGS,
            'order': preview.ORDER,
            'classes': preview.CLASSES,
            'single relations': preview.SINGLE_RELATIONS,
            'labels': preview.LABELS,
            'portal relations': preview.portal_relations(),
        },
    })
