'''Background worker for the Model documentation catalog.

Implements the task that collects mathematical model metadata from User, MarDI Portal,
and Wikidata, renders a preview document, and exports the result to the MaRDI
Portal.

Provides:

- :class:`PrepareModel` — orchestrates data collection, preview rendering,
  and portal export for a single model documentation project
'''


from .symbols import derive_symbols
from .constants import (
    KIND_REFERENCES,
    data_properties_check,
    preview_relations,
    preview_map_general,
    preview_map_quantity,
    get_relations,
)
from .utils import map_entity_quantity
from ..core.markers import DEPENDENT_PROPERTIES, INDEPENDENT_PROPERTIES, get_data_properties

from ..core.config import get_items, get_properties, get_questions, get_url
from ..core.properties import get_mathmoddb, get_publication_mapping
from ..export.items import unique_items
from ..export.relations import map_entity, resolve_relations
from ..export.payload import GeneratePayload, tab_index

from ..export.worker import CatalogExport
from ..components.tex_check import annotate_formulas


class PrepareModel(CatalogExport):
    '''Prepare Mathematical Model answers for preview rendering and MaRDI Portal export.

    Inherits the exports all catalogs share from
    :class:`~MaRDMO.export.worker.CatalogExport` and extends them
    with model-specific relation mapping, property conflict detection, and
    Wikibase payload generation.
    '''
    catalog = 'model'

    def __init__(self):
        '''Initialise with Wikibase vocabulary and the MathModDB ontology registry.'''
        super().__init__()
        self.mathmoddb          = get_mathmoddb()
        self.publication_mapping = get_publication_mapping()

    def preview(self, answers):
        '''Resolve entity cross-references and property checks for the preview page.

        Applies general label/relation mappings, entity-relation links, and
        data-property conflict detection so that the preview template receives
        a fully-resolved answers dict.

        Args:
            answers: Top-level answers dict (mutated in place).

        Returns:
            The mutated *answers* dict.
        '''

        # Prepare General Mappings
        for mapping in preview_map_general:
            map_entity(
                data = answers,
                idx = {
                    'from': mapping[0],
                    'to': mapping[1]
                },
                entity = {
                    'old_name': mapping[2],
                    'new_name': mapping[3]
                }
            )

        # Prepare Relations for Preview
        resolve_relations(answers, preview_relations, {'publication': self.publication_mapping}, self.mathmoddb)

        # Quantity Type as Label
        for quantity in answers.get("quantity", {}).values():
            if quantity.get("QorQK"):
                quantity['QorQK'] = self.mathmoddb.get(url=quantity["QorQK"])['label']
                self._keep_fitting_references(quantity)

        # The symbols defined once complete the tables of the other formulas (#179)
        derive_symbols(answers)

        # Prepare Quantity Mapping
        for mapping in preview_map_quantity:
            map_entity_quantity(
                data = answers,
                entity_type = mapping
            )

        # Check Data Properties for Preview
        for mathmoddb_class in answers.values():
            for class_item in mathmoddb_class.values():
                properties = class_item.get('Properties')
                if not properties:
                    continue

                present = set(properties.values())
                wrong = set()

                for pair in data_properties_check:
                    opt_a, opt_b = self.mathmoddb.get(key=pair[0])["url"], self.mathmoddb.get(key=pair[1])["url"]
                    if {opt_a, opt_b}.issubset(present):
                        wrong.update([pair[0], pair[1]])
                        present.discard(opt_a)
                        present.discard(opt_b)

                all_prop_keys = [k for k, _ in DEPENDENT_PROPERTIES + INDEPENDENT_PROPERTIES]
                correct = {key for key in all_prop_keys if self.mathmoddb.get(key=key)["url"] in present}

                # Fixed order of the constants, so contradicting pairs stand together
                class_item['Properties_Check'] = [
                    {'label': self.mathmoddb.get(key=k)['label'], 'error': k in wrong}
                    for k in all_prop_keys
                    if k in correct or k in wrong
                ]

        # Portal verdict for every formula and symbol (shown next to each)
        annotate_formulas(answers)

        return answers

    def _keep_fitting_references(self, quantity):
        '''Drop the answers of *quantity* to the question of the other kind (#440).

        The portal has quantities with the QUDT ID of a quantity kind:
        filled in, it is stored but not shown, as the question is the other
        kind's.  Nobody could correct it, so it is neither checked nor
        exported; the portal keeps it.
        '''
        questions = get_questions('model')['Quantity']
        for kind, question in KIND_REFERENCES.items():
            if quantity['QorQK'] != self.mathmoddb.get(key=kind)['label']:
                quantity.pop(questions[question]['key2'], None)

    def export(self, data, url):
        '''Assemble and return the complete Wikibase payload for a Model documentation export.

        Creates a :class:`~MaRDMO.export.payload.GeneratePayload` instance, processes
        all unique items, then delegates each entity section (fields, problems,
        models, formulations, quantities, tasks, publications) to dedicated
        helper methods.

        Args:
            data: Top-level answers dict produced by ``get_post_data``.
            url:  Target Wikibase API URL for the upload.

        Returns:
            Tuple ``(payload_dict, dependency_order)`` ready for
            :func:`~MaRDMO.export.oauth2.start_upload`.
        '''

        items, dependency = unique_items(data)

        payload = GeneratePayload(
            dependency = dependency,
            tabs = tab_index(data),
            user_items = items,
            url = url,
            wikibase = {
                'data_properties': get_data_properties,
                'items': get_items(),
                'properties': get_properties(),
                'relations': get_relations()
            }
        )

        # Add / Retrieve Components of Model Item
        payload.process_items()

        # Delegate to helper functions
        self._export_fields(
            payload = payload,
            fields = data.get("field", {}),
        )
        self._export_problems(
            payload = payload,
            problems = data.get("problem", {})
        )
        self._export_models(
            payload = payload,
            models = data.get("model", {})
        )
        self._export_tasks(
            payload = payload,
            tasks = data.get("task", {})
        )
        self._export_formulations(
            payload = payload,
            formulations = data.get("formulation", {})
        )
        self._export_quantities(
            payload = payload,
            quantities = data.get("quantity", {})
        )
        self._export_authors(
            payload = payload,
            publications = data.get("publication", {})
        )
        self._export_journals(
            payload = payload,
            publications = data.get("publication", {})
        )
        self._export_publications(
            payload = payload,
            publications = data.get("publication", {}),
            relations = [('P2E', 'EntityRelatant')]
        )

        # Construct Item Payloads
        payload.add_item_payload()

        # Invalid values, existing statements and symbols: all problems at once
        payload.final_checks(get_url('mardi', 'api'))
        return payload.get_dictionary(), payload.dependency

    # ---------------------------
    # Shared helper
    # ---------------------------
    # ---------------------------
    # Entity export helpers
    # ---------------------------
    def _marked_entries(self, data):
        for section in ('field', 'problem', 'model', 'task', 'formulation'):
            for entry in data.get(section, {}).values():
                yield section, entry
        for entry in data.get('quantity', {}).values():
            if self._quantity_section(entry):
                yield self._quantity_section(entry), entry
        yield from self._publication_entries(data)

    def _quantity_section(self, entry):
        '''``quantity`` or ``quantity kind`` (the section of the markers), or ``None``.'''
        return {self.mathmoddb.get(key='Quantity')['label']: 'quantity',
                self.mathmoddb.get(key='QuantityKind')['label']: 'quantity kind'}.get(entry.get('QorQK'))

    def _export_fields(self, payload, fields: dict):
        for entry in fields.values():
            if not entry.get("ID"):
                continue

            payload.get_item_key(
                value = entry
            )
            payload.set_class('Academic Discipline')

            self._add_common_metadata(payload, 'field', description_long=True)

            payload.add_aliases(
                aliases_dict = entry.get('Alias')
            )

            payload.add_multiple_relation(
                statement = {
                    'relation': "IntraClassRelation",
                    'relatant': "IntraClassElement"
                }
            )

    def _export_problems(self, payload, problems: dict):
        for entry in problems.values():
            if not entry.get("ID"):
                continue

            payload.get_item_key(
                value = entry
            )
            payload.set_class('Research Problem')

            self._add_common_metadata(payload, 'problem', description_long=True)

            payload.add_aliases(
                aliases_dict = entry.get('Alias')
            )

            payload.add_single_relation(
                statement = {
                    'relation': self.properties["contains"],
                    'relatant': "RFRelatant"
                },
                reverse = True
            )

            payload.add_multiple_relation(
                statement = {
                    'relation': "IntraClassRelation",
                    'relatant': "IntraClassElement"
                }
            )

    def _export_models(self, payload, models: dict):
        for entry in models.values():
            if not entry.get("ID"):
                continue

            payload.get_item_key(
                value = entry
            )
            payload.set_class('Mathematical Model')

            self._add_common_metadata(payload, 'model', description_long=True)

            payload.add_aliases(
                aliases_dict = entry.get('Alias')
            )

            payload.add_data_properties(
                item_class = "model"
            )

            payload.add_multiple_relation(
                statement = {
                    'relation': "MM2MF",
                    'relatant': "MFRelatant"
                }
            )

            payload.add_single_relation(
                statement = {
                    'relation': self.properties["modelled by"],
                    'relatant': "RPRelatant"
                },
                reverse = True
            )

            payload.add_single_relation(
                statement = {
                    'relation': self.properties["used by"],
                    'relatant': "TRelatant"
                }
            )

            payload.add_multiple_relation(
                statement = {
                    'relation': "IntraClassRelation",
                    'relatant': "IntraClassElement"
                },
                optional_qualifier = ['assumes']
            )

    def _export_tasks(self, payload, tasks: dict):
        for entry in tasks.values():
            if not entry.get("ID"):
                continue

            payload.get_item_key(
                value = entry
            )
            payload.set_class('Computational Task')

            self._add_common_metadata(payload, 'task', description_long=True)

            payload.add_aliases(
                aliases_dict = entry.get('Alias')
            )

            payload.add_data_properties(
                item_class = "task"
            )

            payload.add_multiple_relation(
                statement = {
                    'relation': "T2MF",
                    'relatant': "MFRelatant"
                }
            )

            payload.add_multiple_relation(
                statement = {
                    'relation': "T2Q",
                    'relatant': "QRelatant"
                }
            )

            payload.add_multiple_relation(
                statement = {
                    'relation': "IntraClassRelation",
                    'relatant': "IntraClassElement"
                },
                optional_qualifier = ['assumes']
            )

    def _export_formulations(self, payload, formulations: dict):
        for entry in formulations.values():
            if not entry.get("ID"):
                continue

            payload.get_item_key(
                value = entry
            )
            payload.set_class('Formula')

            self._add_common_metadata(payload, 'formulation', description_long=True)

            payload.add_aliases(
                aliases_dict = entry.get('Alias')
            )

            payload.add_data_properties(
                item_class = "equation"
            )

            if entry.get('reference'):
                payload.add_answer(
                    verb = self.properties["comment"],
                    object_and_type = [entry.get('reference'), "string"],
                )

            payload.add_answers(
                mardmo_property = "Formula",
                wikibase_property = "defining formula",
                datatype = "math",
            )

            payload.add_in_defining_formula()

            payload.add_multiple_relation(
                statement = {
                    'relation': "IntraClassRelation",
                    'relatant': "IntraClassElement"
                },
                optional_qualifier = ['assumes']
            )

    def _export_quantities(self, payload, quantities: dict):
        for entry in quantities.values():
            if not entry.get("ID"):
                continue

            payload.get_item_key(
                value = entry
            )
            payload.set_class('Quantity')

            qtype = self._quantity_section(entry)
            if not qtype:
                continue
            self._add_common_metadata(payload, qtype)

            payload.add_aliases(
                aliases_dict = entry.get('Alias')
            )

            payload.add_data_properties(
                item_class = qtype
            )

            for key, prop in (("referenceQuantityKind", "QUDT quantity kind ID"),
                              ("referenceQuantity", "QUDT constant ID")):
                if reference := (entry.get(key) or {}).get(0):
                    payload.add_answer(
                        verb = self.properties[prop],
                        object_and_type = [reference[1], "external-id"],
                    )

            payload.add_answers(
                mardmo_property = "Formula",
                wikibase_property = "defining formula",
                datatype = "math",
            )

            payload.add_in_defining_formula()

            if qtype == "quantity":
                # Between quantities with their assumptions (#283)
                payload.add_multiple_relation(
                    statement = {
                        'relation': "Q2Q",
                        'relatant': "QRelatant-Q"
                    },
                    optional_qualifier = ['assumes']
                )

                payload.add_multiple_relation(
                    statement = {
                        'relation': "Q2QK",
                        'relatant': "QKRelatant-Q"
                    }
                )

            else:
                payload.add_multiple_relation(
                    statement = {
                        'relation': "QK2QK",
                        'relatant': "QKRelatant-QK"
                    }
                )

                payload.add_multiple_relation(
                    statement = {
                        'relation': "QK2Q",
                        'relatant': "QRelatant-QK"
                    }
                )
