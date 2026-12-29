'''The items of the payload and the order of their creation.

:class:`CreationMixin` is a part of :class:`~MaRDMO.export.payload.GeneratePayload`:
it makes an ``Item<n>`` entry of every item of the documentation, after
looking them up on the MaRDI Portal, and builds the request bodies of the
new items and the order in which they are created.
'''

import logging

from django.utils.translation import gettext as _

from ...core.markers import MARKER_PROPERTIES, PUBLICATION_MARKERS
from ...project.writes import commit_writes
from ...sources.http import check_deadline, check_waits
from ..duplicates import identifier_name, item_source, look_up, typed_name
from ..ordering import cycle_groups
from . import claims
from .bodies import ITEM_KEY_RE, build_item
from .errors import DocumentationProblem, PortalUnavailable

_logger = logging.getLogger(__name__)


# Class of new authors and journals of publications (kind, see items.PART_KINDS)
_NEW_ITEM_CLASS = {'author': 'Author', 'journal': 'Journal'}


def _item_references(statement):
    '''The ``Item<n>`` keys a statement ``[pid, type, value, qualifiers]`` of a new item refers to.'''
    found = set()
    values = [statement[2]] + [qualifier['value']['content'] for qualifier in
                               (statement[3] if len(statement) > 3 else [])]
    for value in values:
        if isinstance(value, str) and ITEM_KEY_RE.match(value):
            found.add(value)
    return found


class CreationMixin:
    '''The ``Item<n>`` entries, their request bodies and their order.'''

    def process_items(self):
        """Populate the payload dictionary with an entry for every item in ``user_items``.

        Dispatches each item to a source-specific handler based on the prefix
        of its ``ID`` field (``mardi``, ``wikidata``, ``not found`` for the
        user's own items), or for a new author or journal of a publication its
        ``kind`` (``author``, ``journal``, #118).  Existing MaRDI items are
        registered with their real QID; new items get an empty id and a
        seed list of statements.

        Before, the items are looked up on the MaRDI Portal (#141, see
        :meth:`_find_on_portal`); items that exist there stop the export, all
        of them in one :exc:`DocumentationProblem`.
        """
        def new_item(id_type):
            return lambda key, value: self._add_entry(
                key,
                build_item(
                    self.url,
                    '',
                    value['Name'],
                    # An author or journal named by its identifier (duplicates._resolve_parts)
                    value.get('create_as') or value['Description'],
                    self._statement_by_id_type(value, id_type)
                )
            )

        handlers = {
            'mardi': lambda key, value: self._add_entry(
                key,
                build_item(
                    self.url,
                    value['ID'].split(':')[1],
                    value['Name'],
                    value['Description'],
                )
            ),
            'wikidata': new_item('wikidata'),
            'not found': new_item('not found'),
            'author': new_item('author'),
            'journal': new_item('journal'),
        }

        todo = []
        for key, value in self.user_items.items():
            id_type = item_source(value)
            if id_type:
                todo.append((id_type, handlers[id_type], key, value))

        self._find_on_portal(todo)
        for id_type, handler, key, value in todo:
            # Authors, journals and languages: left out, or the portal item (duplicates._resolve_parts)
            if value.get('omit'):
                continue
            if value.get('use'):
                self._add_entry(key, build_item(self.url, value['use'], value['Name'], value['Description']))
            else:
                handler(key, value)
            # Not sent: the export gives these the new item's ID (ids.replace_ids)
            if value.get('user_ids'):
                self.state.dictionary[key]['user_ids'] = value['user_ids']
            # New authors and journals get all their statements here and are
            # skipped by the publication worker, so their class is set here too
            # (it groups them on the success page)
            if id_type in _NEW_ITEM_CLASS:
                self.state.dictionary[key]['class'] = _NEW_ITEM_CLASS[id_type]

    def _find_on_portal(self, todo):
        """Look up the items of *todo* on the MaRDI Portal before anything is created (#141).

        New and Wikidata items are duplicates if the portal holds an item with
        exactly their label and description (the portal's own rule), Wikidata
        items also if a portal item has their Wikidata QID (P12), publications
        also if one has their DOI, arXiv ID or zbMATH number (#158, #219), see
        :func:`~MaRDMO.export.duplicates.look_up` (the preview lists the same).  The
        markers of the existing items are kept for :meth:`subject_markers`.

        Raises:
            DocumentationProblem: All duplicates, one line each.
            PortalUnavailable: If the Wikidata QIDs or identifiers could not be looked up; a
                failed label lookup is only logged (the portal rejects exact
                duplicates itself, and the export links those).
        """
        commit_writes()
        found, duplicates = look_up([(id_type, value) for id_type, _, _, value in todo],
                                    check_waits(), check_deadline())
        if found.wikidata_failed:
            raise PortalUnavailable(_(
                "Could not check which Wikidata items already exist on the MaRDI Portal "
                "(the portal did not answer). Nothing was exported; please try again later."
            ))
        if found.doi_failed:
            raise PortalUnavailable(_(
                "Could not check which publications already exist on the MaRDI Portal by their DOI, arXiv ID or "
                "zbMATH number (the portal did not answer). Nothing was exported; please try again later."
            ))
        if found.label_failed:
            _logger.warning("Duplicate check by label and description failed; the portal rejects exact duplicates.")
        self.portal_markers = found.markers
        self.markers_known = not found.markers_failed

        messages = []
        for duplicate in duplicates:
            name, description = duplicate.item['Name'], duplicate.item['Description']
            if duplicate.rule == 'documentation':
                messages.append(_(
                    "'{name}' ({description}) has the label and description of the Wikidata item {qid} of this "
                    "documentation; the MaRDI Portal takes only one item per label and description. Rename yours, "
                    "or select the Wikidata item."
                ).format(name=name, description=description, qid=duplicate.other['ID'].split(':', 1)[-1]))
            elif duplicate.rule == 'doi':
                identifier = identifier_name(duplicate.identifier)
                messages.append(_(
                    "'{name}' has the {identifier} {value}, which the MaRDI Portal has as {portal_qid}: it is this "
                    "publication. Use the portal item (in the preview), or correct the {identifier}."
                ).format(name=name or typed_name(duplicate.item), identifier=identifier,
                         value=duplicate.identifier[1], portal_qid=duplicate.qid))
            elif duplicate.rule == 'wikidata':
                messages.append(_(
                    "'{name}' ({description}) is the Wikidata item {qid}, which exists on the MaRDI Portal as "
                    "{portal_qid}. Use the portal item, or choose another item or make it a new item."
                ).format(name=name, description=description, qid=duplicate.item['ID'].split(':', 1)[-1],
                         portal_qid=duplicate.qid))
            else:
                messages.append(_(
                    "An item ({qid}) with the label '{name}' and description '{description}' already exists on "
                    "the MaRDI Portal. Use the portal item, or rename yours."
                ).format(qid=duplicate.qid, name=name, description=description))
        if messages:
            raise DocumentationProblem(*messages)

    def _statement_by_id_type(self, value: dict, id_type: str):
        """Build the external-identifier statements for a user-defined item.

        Selects which identifier statements to add (Wikidata QID, ORCID iD,
        zbMath ID, or ISSN) based on *id_type* and the fields present in *value*.

        Args:
            value:   Item dict with optional keys ``ID``, ``orcid``, ``zbmath``,
                     and ``issn``.
            id_type: Source of the item (``'wikidata'``), or the kind of a new
                     publication part (``'author'``, ``'journal'``).

        Returns:
            List of ``[property_id, datatype, value_str]`` statement triples.
        """
        statements = []
        if id_type == 'wikidata':
            # Add Wikidata ID
            statements.append(
                [
                    self.wikibase['properties']['Wikidata QID'],
                    'external-id',
                    value['ID'].split(':')[1]
                ]
            )
        if id_type == 'author':
            # Add ORCID ID Statement
            if value.get('orcid'):
                statements.append(
                    [
                        self.wikibase['properties']['ORCID iD'],
                        'external-id',
                        value['orcid']
                    ]
                )
            # Add zbMath ID Statement
            if value.get('zbmath'):
                statements.append(
                    [
                        self.wikibase['properties']['zbMATH author ID'],
                        'external-id',
                        value['zbmath']
                    ]
                )
            # If Authors has ID, add further Statements
            if statements:
                statements += self._marker_statements(value, 'author')
        if id_type == 'journal':
            # Add ISSN ID Statement
            if value.get('issn'):
                statements.append(
                    [
                        self.wikibase['properties']['ISSN'],
                        'external-id',
                        value['issn']
                    ]
                )
            # Add further Statements (as for journals from Wikidata)
            statements += self._marker_statements(value, 'journal')
        return statements

    def _marker_statements(self, value, section):
        """The marker statements of the new author or journal *value* (*section*, see :mod:`MaRDMO.core.markers`)."""
        self.marked.setdefault(value['ID'], set()).add(section)
        return [[self.wikibase['properties'][MARKER_PROPERTIES[kind]], 'wikibase-item', qid]
                for kind, qid in PUBLICATION_MARKERS[section].qids().items() if qid]

    def add_item_payload(self):
        '''Finalise the ``payload`` field for every pending ``Item*`` entry.

        Converts the accumulated ``statements`` list (raw ``[pid, dtype, value,
        qualifiers]`` tuples) into the Wikibase REST API item-creation format
        and stores it back in the dictionary under ``item_data["payload"]``.
        Must be called after all :meth:`add_answer` / :meth:`add_multiple_relation`
        calls and before posting.  First every statement is made unique
        (:func:`~MaRDMO.export.payload.claims.merge_identical`, #284), then
        :meth:`order_items` builds the order of creation.
        '''
        claims.merge_identical(self.state.dictionary, self.wikibase['properties'])
        self.order_items()
        for item_id, item_data in self.state.dictionary.items():
            # Check if Item in Payload
            if not item_id.startswith('Item'):
                continue
            # Extract Information
            label = item_data.get("label", "")
            description = item_data.get("description", "")
            aliases = item_data.get("aliases", "")
            statements_input = item_data.get("statements", [])
            # Grouped statements by PID
            statements = {}
            for s in statements_input:
                pid, dtype, obj = s[0], s[1], s[2]
                qualifier = None
                if len(s) == 4:
                    qualifier = s[3]
                statement = {
                    "property": {"id": pid, "data_type": dtype},
                    "value": {"type": "value", "content": obj}
                }
                if qualifier:
                    statement["qualifiers"] = qualifier

                statements.setdefault(pid, []).append(statement)
            # Build payload
            # A publication whose citation has no title gets no label (#219), as
            # the zbMATH importer does: its description has its identifier
            payload = {
                "item": {
                    "labels": {"en": label} if label else {},
                    "statements": statements
                }
            }
            if description:
                payload["item"]["descriptions"] = {"en": description}
            if aliases:
                payload["item"]["aliases"] = {"en": aliases}
            # Attach to original dict
            item_data["payload"] = payload

    def order_items(self):
        '''Build the dependencies of the new items and break their cycles (#164).

        A new item is created with its statements, after every item they
        refer to, in the value or in a qualifier (e.g. the formula an
        assumption names, the software of an algorithm in a process step).
        ``self.dependency`` becomes these references.  Items that refer to
        each other in a cycle cannot be ordered: of each cycle, the item with
        the fewest statements to the other items of the cycle (ties: the
        lower key) gets these statements afterwards, as single statements
        on the created item (``RELATION`` entries, qualifiers included),
        until no cycle is left.  A statement of an item about itself is added
        afterwards too.  A documentation without cycles keeps all its
        statements in its items.
        '''
        dictionary = self.state.dictionary
        keys = {key for key in dictionary if key.startswith('Item')}
        new = {key for key in keys if not dictionary[key].get('id')}
        references = {key: [_item_references(statement) & keys for statement in dictionary[key].get('statements', [])]
                      for key in sorted(new)}

        def postpone(key, closing):
            '''Move the statements of *key* that refer to an item of *closing* into RELATION entries.'''
            kept, kept_references = [], []
            for statement, refs in zip(dictionary[key]['statements'], references[key], strict=True):
                if refs & closing:
                    self._add_relation(
                        item=key,
                        statement={'property_id': statement[0], 'datatype': statement[1], 'value': statement[2]},
                        qualifier=statement[3] if len(statement) > 3 else [])
                else:
                    kept.append(statement)
                    kept_references.append(refs)
            dictionary[key]['statements'], references[key] = kept, kept_references

        def graph():
            return {key: set().union(*references[key]) - {key} if key in references else set()
                    for key in sorted(keys)}

        for key in references:
            if any(key in refs for refs in references[key]):
                postpone(key, {key})
        # Each cycle is broken within itself: what is left of it may form smaller cycles
        groups = cycle_groups({key: set().union(*references[key]) & new for key in references})
        while groups:
            members = set(groups.pop())
            chosen = min(sorted(members), key=lambda key: (sum(bool(refs & members) for refs in references[key]), key))
            postpone(chosen, members - {chosen})
            # The chosen item refers to no other item of the cycle any more
            rest = members - {chosen}
            groups += cycle_groups({key: set().union(*references[key]) & rest for key in rest})
        self.dependency.clear()
        self.dependency.update(graph())
