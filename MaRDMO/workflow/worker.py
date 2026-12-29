'''Worker module for Interdisciplinary Workflow preview and export.

Provides :class:`PrepareWorkflow`, which assembles RDMO questionnaire answers
into a :class:`~MaRDMO.export.payload.GeneratePayload` ready for submission to the
MaRDI Portal Wikibase instance.
'''


from .constants import get_relations, preview_relations
from ..core.markers import IRREPRODUCIBILITY, REPRODUCIBILITY

from ..core.config import get_items, get_options, get_properties, get_url
from ..core.properties import get_mathalgodb, get_mathmoddb, get_publication_mapping
from ..export.items import unique_items
from ..export.relations import collect_items_without_section, resolve_relations
from ..export.payload import GeneratePayload, tab_index
from ..export.payload.bodies import quantity_amount

from ..export.worker import CatalogExport


class PrepareWorkflow(CatalogExport):
    '''Prepare interdisciplinary workflow answers for preview and export.

    Inherits the exports all catalogs share from
    :class:`~MaRDMO.export.worker.CatalogExport` and extends them
    with workflow-specific relation mapping and Wikibase payload generation.
    '''
    catalog = 'workflow'

    def __init__(self):
        '''Initialise with Wikibase vocabulary and ontology registries.'''
        super().__init__()
        self.mathmoddb           = get_mathmoddb()
        self.mathalgodb          = get_mathalgodb()
        self.publication_mapping = get_publication_mapping()

    def preview(self, answers):
        '''Enrich the answers dict with derived display structures for the preview template.

        First resolves the relations of :data:`~MaRDMO.workflow.constants.preview_relations`
        (:func:`~MaRDMO.export.relations.resolve_relations`, e.g. Workflow → Process Step) in the
        ``answers`` dict, as the model and algorithm preview workers do.

        Then builds ``model_task_pairs`` — an ordered list of dicts with keys ``model``,
        ``tasks``, ``has_model``, and ``has_tasks`` — for every workflow in the project
        and stores it directly on each workflow's sub-dict
        (``answers['workflow'][i]['model_task_pairs']``) so the template can access it as
        ``values.model_task_pairs`` inside the ``{% for values in answers.workflow.values %}``
        loop without integer-key lookups.  Indices from both models *and* tasks are unioned
        so that a task with no matching model (or vice versa) still produces a row with the
        appropriate validation flags set.

        Similarly builds ``algorithm_software_pairs`` and ``method_instrument_pairs`` —
        ordered lists of dicts with generic keys ``primary``, ``qualifier``,
        ``has_primary``, and ``has_qualifier`` — for every process step.  Index *i*
        pairs algorithm *i* with software *i* (and method *i* with instrument *i*);
        a missing partner raises a validation flag rendered as a red warning via the
        ``_relation_block_single_with_qualifier.html`` include.

        Args:
            answers: Top-level answers dict produced by ``get_post_data``.

        Returns:
            The same *answers* dict with relation labels and ``model_task_pairs`` added.
        '''

        # Prepare Relations for Preview
        resolve_relations(answers, preview_relations,
                          {'mathmoddb': self.mathmoddb, 'publication': self.publication_mapping}, self.mathalgodb)

        for wf_data in answers.get('workflow', {}).values():
            models = wf_data.get('model', {})
            tasks  = wf_data.get('task', {})
            all_indices = sorted(set(models) | set(tasks))
            wf_data['model_task_pairs'] = [
                {
                    'set':       idx,
                    'model':     models.get(idx),
                    'tasks':     list(tasks.get(idx, {}).values()),
                    'has_model': bool(models.get(idx)),
                    'has_tasks': bool(tasks.get(idx)),
                }
                for idx in all_indices
            ]

        for ps_data in answers.get('processstep', {}).values():
            # RelationA keys are 'set_index|collection_index' strings;
            # group all algorithms sharing the same set_index into one list.
            algo_by_set = {}
            for key, val in ps_data.get('RelationA', {}).items():
                set_idx = int(str(key).split('|')[0])
                algo_by_set.setdefault(set_idx, []).append(val)
            software = ps_data.get('RelationS', {})
            hardware = ps_data.get('RelationH', {})
            software_doc = ps_data.get('software-documentation', {})
            algo_params = ps_data.get('algorithm-parameter', {})
            # Every part of a usage counts, so a block with only parameters is
            # reported as missing its algorithm instead of being dropped
            all_indices = sorted(
                set(algo_by_set) | set(software) | set(hardware) | set(software_doc) | set(algo_params)
            )
            ps_data['algorithm_software_pairs'] = [
                {
                    'set':           idx,
                    'primary':       algo_by_set.get(idx, []),
                    'qualifier':     software.get(idx),
                    'has_primary':   bool(algo_by_set.get(idx)),
                    'has_qualifier': bool(software.get(idx)),
                    'parameters':    ', '.join(
                        v[1] for v in sorted(algo_params.get(idx, {}).items())
                        if v[1]
                    ),
                    'software_doc':  software_doc.get(idx, {}),
                    'hardware':      hardware.get(idx),
                }
                for idx in all_indices
            ]

            # Use raw MRelatant/IRelatant dicts so the template can display
            # Name (Description) for inline items that have no dedicated section.
            # MRelatant is {set_index: {collection_index: item}}; list the
            # methods of each set in collection order.
            meth_by_set = {
                set_idx: [raw[c] for c in sorted(raw)]
                for set_idx, raw in ps_data.get('MRelatant', {}).items()
            }
            instruments = ps_data.get('IRelatant', {})
            method_doc  = ps_data.get('method-documentation', {})
            meth_params = ps_data.get('method-parameter', {})
            all_indices = sorted(set(meth_by_set) | set(instruments) | set(method_doc) | set(meth_params))
            ps_data['method_instrument_pairs'] = [
                {
                    'set':           idx,
                    'primary':       meth_by_set.get(idx, []),
                    'qualifier':     instruments.get(idx),
                    'has_primary':   bool(meth_by_set.get(idx)),
                    'has_qualifier': bool(instruments.get(idx)),
                    'parameters':    ', '.join(
                        v[1] for v in sorted(meth_params.get(idx, {}).items())
                        if v[1]
                    ),
                    'method_doc':    method_doc.get(idx, {}),
                }
                for idx in all_indices
            ]

        for hw_data in answers.get('hardware', {}).values():
            cpu_dict   = hw_data.get('cpu', {})
            count_dict = hw_data.get('number-of-cpu', {})
            cores_dict = hw_data.get('cores', {})
            all_indices = sorted(set(cpu_dict) | set(count_dict) | set(cores_dict))
            hw_data['cpu_entries'] = [
                {
                    'set':         idx,
                    'id':          cpu_dict.get(idx, {}).get('ID'),
                    'name':        cpu_dict.get(idx, {}).get('Name'),
                    'description': cpu_dict.get(idx, {}).get('Description'),
                    'count':       count_dict.get(idx),
                    'cores':       cores_dict.get(idx),
                }
                for idx in all_indices
            ]

        answers['cpu'] = collect_items_without_section(answers, 'hardware', 'cpu')
        answers['programminglanguage'] = collect_items_without_section(
            answers, 'software', 'programminglanguage'
        )
        answers['algorithmictask'] = collect_items_without_section(
            answers, 'algorithm', 'PRelatant'
        )
        answers['academicdiscipline'] = collect_items_without_section(
            answers, 'processstep', 'RFRelatant'
        )
        answers['method'] = collect_items_without_section(
            answers, 'processstep', 'MRelatant', nested=True
        )
        answers['instrument'] = collect_items_without_section(
            answers, 'processstep', 'IRelatant'
        )

        return answers

    def export(self, data, url):
        '''Assemble and return the complete Wikibase payload for a Workflow documentation export.

        Args:
            data: Top-level workflow answers dict produced by ``get_post_data``.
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
                'items':      get_items(),
                'properties': get_properties(),
                'relations':  get_relations(),
            }
        )

        payload.process_items()

        self._export_workflows(
            payload = payload,
            data    = data,
        )
        self._export_processsteps(
            payload      = payload,
            processsteps = data.get('processstep', {}),
        )
        self._export_algorithms(
            payload    = payload,
            algorithms = data.get('algorithm', {}),
        )
        algo_software_keys = self._implementing_software(data)
        self._export_softwares(
            payload           = payload,
            softwares         = data.get('software', {}),
            algo_software_keys = algo_software_keys,
        )
        self._export_hardwares(
            payload   = payload,
            hardwares = data.get('hardware', {}),
        )
        self._export_datasets(
            payload  = payload,
            datasets = data.get('dataset', {}),
        )
        self._export_plain(payload, data, 'cpu', 'programminglanguage', 'method', 'instrument', 'algorithmictask',
                           'academicdiscipline')
        self._export_authors(
            payload      = payload,
            publications = data.get('publication', {}),
        )
        self._export_journals(
            payload      = payload,
            publications = data.get('publication', {}),
        )
        self._export_publications(
            payload      = payload,
            publications = data.get('publication', {}),
            relations    = [
                ('P2A', 'ARelatant'), ('P2BS', 'HSRelatant'), ('P2E', 'EntityRelatant'),
            ],
        )

        payload.add_item_payload()

        payload.final_checks(get_url('mardi', 'api'))

        return payload.get_dictionary(), payload.dependency

    # ------------------------------------------------------------------
    # Entity export helpers
    # ------------------------------------------------------------------
    def _marked_entries(self, data):
        for section in ('workflow', 'processstep', 'algorithm', 'hardware', 'dataset', 'cpu',
                        'method', 'instrument', 'algorithmictask', 'academicdiscipline'):
            for entry in data.get(section, {}).values():
                yield section, entry
        yield from self._software_entries(data)
        yield from self._publication_entries(data)

    def _export_workflows(self, payload, data: dict):
        '''Export the top-level research workflow item.

        Creates the workflow item (instance of: research workflow), adds a
        long description, all reproducibility aspects (from REPRODUCIBILITY
        constant) with optional comment qualifiers, and transferability with
        comment qualifiers.  Then links the workflow to its mathematical model
        with computational-task (used-by) qualifiers, contains process steps,
        and workflow-to-workflow intra-class relations.
        '''
        for entry in data.get('workflow', {}).values():
            if not entry.get('ID'):
                continue

            payload.get_item_key(value=entry)
            payload.set_class('Workflow')

            self._add_common_metadata(payload, 'workflow', description_long=True)

            # Research objective
            if entry.get('objective'):
                payload.add_answer(
                    verb            = self.properties["problem statement"],
                    object_and_type = [entry['objective'], "string"],
                )

            self._add_reproducibility(payload, entry)

            # Mathematical model → uses, with computational task qualifiers
            for set_idx, model_item in entry.get('model', {}).items():
                model_key = self._object_key(payload, model_item)
                if not model_key:
                    continue
                qualifiers = []
                for task_item in entry.get('task', {}).get(set_idx, {}).values():
                    task_key = self._object_key(payload, task_item)
                    if task_key:
                        qualifiers += payload.add_qualifier(
                            self.properties["used by"], "wikibase-item", task_key
                        )
                payload.add_answer(
                    verb            = self.properties["uses"],
                    object_and_type = [model_key, "wikibase-item"],
                    qualifier       = qualifiers,
                )

            # Process steps
            payload.add_single_relation(
                statement = {'relation': self.properties["contains"], 'relatant': "PSRelatant"}
            )

            # Workflow–Workflow intra-class relations
            payload.add_multiple_relation(
                statement = {'relation': "IntraClassRelation", 'relatant': "IntraClassElement"}
            )

    def _add_reproducibility(self, payload, entry):
        '''The reproducibility aspects of the workflow *entry* (each a class, with a comment) and its transferability.'''
        options = get_options()
        # Reproducibility aspects
        for key in REPRODUCIBILITY:
            for val in entry.get(key, {}).values():
                if not val:
                    continue
                if val[0] == options['YesLargeText']:
                    qualifiers = []
                    if val[1]:
                        qualifiers += payload.add_qualifier(
                            self.properties["comment"], "string", val[1]
                        )
                    payload.add_answer(
                        verb            = self.properties["instance of"],
                        object_and_type = [self.items[REPRODUCIBILITY[key]], "wikibase-item"],
                        qualifier       = qualifiers,
                    )
                elif val[0] == options['No']:
                    payload.add_answer(
                        verb            = self.properties["instance of"],
                        object_and_type = [self.items[IRREPRODUCIBILITY[key]], "wikibase-item"],
                    )

        # Transferability
        transferability = entry.get('transferability', {})
        if transferability:
            qualifiers = []
            for coll_dict in transferability.values():
                for val in coll_dict.values():
                    if val:
                        qualifiers += payload.add_qualifier(
                            self.properties["comment"], "string", val
                        )
            payload.add_answer(
                verb            = self.properties["instance of"],
                object_and_type = [
                    self.items["transferable research workflow"], "wikibase-item",
                ],
                qualifier       = qualifiers,
            )

    def _export_processsteps(self, payload, processsteps: dict):
        '''Export each process step item.

        Sets instance of: process step, then adds the input and output data
        sets, the algorithms and methods it uses (:meth:`_add_uses`: their
        platforms, parameters and documentation as qualifiers) and its fields
        of work.
        '''
        for entry in processsteps.values():
            if not entry.get("ID"):
                continue

            payload.get_item_key(value=entry)
            payload.set_class('Process Step')

            self._add_common_metadata(payload, 'processstep')

            payload.add_single_relation(
                statement = {
                    'relation': self.properties["input data set"], 'relatant': "IDSRelatant",
                }
            )
            payload.add_single_relation(
                statement = {
                    'relation': self.properties["output data set"], 'relatant': "ODSRelatant",
                }
            )

            # Algorithms (with the software and hardware they run on) and methods (with
            # their instrument): one 'uses' statement each
            self._add_uses(payload, entry, 'ARelatant', ('SRelatant', 'HRelatant'),
                           'algorithm-parameter', 'software-documentation')
            self._add_uses(payload, entry, 'MRelatant', ('IRelatant',),
                           'method-parameter', 'method-documentation')

            payload.add_single_relation(
                statement = {'relation': self.properties["field of work"], 'relatant': "RFRelatant"}
            )

    @staticmethod
    def _object_key(payload, item):
        '''The payload key of the related *item*, or ``None`` without ID or when it is not in the payload.'''
        if not (item and item.get('ID')):
            return None
        key = payload.get_item_key(item, 'object')
        return key if key in payload.get_dictionary() else None

    def _documentation_qualifiers(self, payload, documentation):
        '''The qualifiers of *documentation* (``{index: [DOI or URL option, text]}``): DOI or URL.'''
        options = get_options()
        kinds = {options['DOI']: (self.properties['DOI'], 'external-id'),
                 options['URL']: (self.properties['URL'], 'url')}
        qualifiers = []
        for doc in documentation.values():
            text = (doc[1] or '').strip() if doc and len(doc) > 1 else ''
            if text and doc[0] in kinds:
                qualifiers += payload.add_qualifier(*kinds[doc[0]], text)
        return qualifiers

    def _add_uses(self, payload, entry, relatant, platforms, parameters, documentation):
        '''A 'uses' statement for each item of *relatant* of the process step *entry*, per set.

        Its qualifiers: the *platforms* of the set (software, hardware or
        instrument), its *parameters* as comments and its *documentation* (DOI
        or URL), the same for every item of the set.
        '''
        for set_idx, items in entry.get(relatant, {}).items():
            qualifiers = []
            for platform in platforms:
                key = self._object_key(payload, entry.get(platform, {}).get(set_idx))
                if key:
                    qualifiers += payload.add_qualifier(self.properties["platform"], "wikibase-item", key)
            for param in entry.get(parameters, {}).get(set_idx, {}).values():
                if param:
                    qualifiers += payload.add_qualifier(self.properties["comment"], "string", param)
            qualifiers += self._documentation_qualifiers(payload, entry.get(documentation, {}).get(set_idx, {}))
            for item in items.values():
                key = self._object_key(payload, item)
                if key:
                    payload.add_answer(
                        verb = self.properties["uses"],
                        object_and_type = [key, "wikibase-item"],
                        qualifier = qualifiers,
                    )

    def _export_hardwares(self, payload, hardwares: dict):
        '''Export each hardware item.

        Sets instance of: computer hardware, adds the number of compute nodes
        (quantity), the CPUs (with their count as qualifier) and the number
        of processor cores of each CPU (quantity, on the CPU item).
        '''
        for entry in hardwares.values():
            if not entry.get("ID"):
                continue

            payload.get_item_key(value=entry)
            payload.set_class('Hardware')

            self._add_common_metadata(payload, 'hardware')

            nodes = str(entry.get('nodes') or '').strip()
            if nodes:
                payload.add_answer(
                    verb = self.properties["number of compute nodes"],
                    object_and_type = [
                        {"amount": quantity_amount(nodes), "unit": "1"},
                        "quantity",
                    ],
                )

            for idx, cpu_entry in entry.get('cpu', {}).items():
                if not cpu_entry.get('ID'):
                    continue

                cpu_item = payload.get_item_key(cpu_entry, 'object')
                if cpu_item not in payload.get_dictionary():
                    continue

                # Add number of processor cores as a statement on the CPU item; its
                # origin is the hardware tab, the CPU has none of its own (#447)
                cores = str(entry.get('cores', {}).get(idx) or '').strip()
                if cores:
                    payload.add_answer(
                        verb = self.properties["number of processor cores"],
                        object_and_type = [
                            {"amount": quantity_amount(cores), "unit": "1"},
                            "quantity",
                        ],
                        subject = cpu_item,
                        row = {'field': 'cores', 'set': idx},
                    )

                # Add CPU relation with count qualifier on the hardware item
                qualifiers = []
                count = str(entry.get('number-of-cpu', {}).get(idx) or '').strip()
                if count:
                    qualifiers += payload.add_qualifier(
                        self.properties["quantity_property"],
                        "quantity",
                        {"amount": quantity_amount(count), "unit": "1"},
                    )
                payload.add_answer(
                    verb = self.properties["CPU"],
                    object_and_type = [cpu_item, "wikibase-item"],
                    qualifier = qualifiers,
                )

    def _export_datasets(self, payload, datasets: dict):
        '''Export each data set item.

        Sets instance of: data set, adds data-size (with unit from
        kilobyte/megabyte/gigabyte/terabyte options) or number-of-records,
        file-extension, binary/text classification, proprietary/open-data
        classification, data-publishing mandate (with optional DOI and URL),
        and research-data-archiving mandate (with optional end-time qualifier).
        '''
        options = get_options()

        for entry in datasets.values():
            if not entry.get("ID"):
                continue

            payload.get_item_key(value=entry)
            payload.set_class('Dataset')

            self._add_common_metadata(payload, 'dataset')

            if entry.get("Size"):
                unit_map = {
                    options["kilobyte"]: self.items["kilobyte"],
                    options["megabyte"]: self.items["megabyte"],
                    options["gigabyte"]: self.items["gigabyte"],
                    options["terabyte"]: self.items["terabyte"],
                }
                size_unit = entry["Size"][0]
                size_val  = quantity_amount(entry["Size"][1] if len(entry["Size"]) > 1 else '')
                if size_unit in unit_map:
                    payload.add_answer(
                        verb = self.properties["data size"],
                        object_and_type = [
                            {
                                "amount": size_val,
                                "unit": (
                                    f"{get_url('mardi', 'entity_uri')}"
                                    f"/entity/{unit_map[size_unit]}"
                                ),
                            },
                            "quantity",
                        ],
                    )
                elif size_unit == options["items"]:
                    payload.add_answer(
                        verb = self.properties["number of records"],
                        object_and_type = [
                            {"amount": size_val, "unit": "1"},
                            "quantity",
                        ],
                    )

            if entry.get("FileFormat"):
                payload.add_answer(
                    verb = self.properties["file extension"],
                    object_and_type = [entry["FileFormat"], "string"],
                )

            # Binary or text data, proprietary or open data: a class each
            for answer, classes in (('BinaryText', {'binary': 'binary data', 'text': 'text data'}),
                                    ('Proprietary', {'Yes': 'proprietary information', 'No': 'open data'})):
                chosen = [item for option, item in classes.items() if entry.get(answer) == options[option]]
                if entry.get(answer) and chosen:
                    payload.add_answer(
                        verb = self.properties["instance of"],
                        object_and_type = [self.items[chosen[0]], "wikibase-item"],
                    )

            if entry.get("ToPublish"):
                if entry["ToPublish"][0] == options["YesText"]:
                    payload.add_answer(
                        verb = self.properties["mandates"],
                        object_and_type = [self.items["data publishing"], "wikibase-item"],
                    )
                    val = (entry["ToPublish"][1] or "").strip() if len(entry["ToPublish"]) > 1 else ""
                    if val:
                        payload.add_answer(
                            verb = self.properties["DOI"],
                            object_and_type = [val, "external-id"],
                        )

            if entry.get("ToArchive"):
                if entry["ToArchive"][0] == options["YesText"]:
                    qualifier = []
                    year = str(entry["ToArchive"][1] or "").strip()
                    if year:
                        qualifier = payload.add_qualifier(
                            self.properties["end time"],
                            "time",
                            {
                                "time": f"+{year}-00-00T00:00:00Z",
                                "precision": 9,
                                "calendarmodel": "http://www.wikidata.org/entity/Q1985727",
                            },
                        )
                    payload.add_answer(
                        verb = self.properties["mandates"],
                        object_and_type = [self.items["research data archiving"], "wikibase-item"],
                        qualifier = qualifier,
                    )
