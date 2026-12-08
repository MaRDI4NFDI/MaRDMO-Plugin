'''Base dataclasses shared across all MaRDMO documentation sub-packages.

Provides:

- :class:`Relatant` — a lightweight ``(id, label, description)`` triple used
  to represent any referenced entity (model, software, publication, …).
- :class:`RelatantWithClass` — extends :class:`Relatant` with an
  ``item_class`` field for entities whose Wikibase class matters (e.g.
  quantities that are either ``Quantity`` or ``QuantityKind``).

Both classes expose ``from_query``, ``from_triple``, and (for
:class:`Relatant`) ``from_msc`` class methods for constructing instances
from different data sources.

- :class:`RelatantWithQualifier` — entity triple extended with a qualifier
  value and an optional free-form ``other`` field (e.g. parameters).
- :class:`QueryBatch` — base of the entities filled from the MaRDI Portal
  and Wikidata: parses the rows of a batch SPARQL query.
- :class:`Algorithm` — algorithm entity with relation lists populated from
  SPARQL results (problems solved, implementations, intra-class relations).
- :class:`Software` — software entity with references and relations.

'''

from dataclasses import dataclass, field
from typing import Optional

from .constants import software_reference_ids
from .config import get_options
from .values import split_value


@dataclass
class Relatant:
    '''Data Class For Relatant Items'''
    id: Optional[str]
    label: Optional[str]
    description: Optional[str]

    @classmethod
    def from_query(cls, raw: str) -> 'Relatant':
        '''Construct a :class:`Relatant` from a pipe-delimited query string.

        Args:
            raw: String in the format ``"id || label || description"``.

        Returns:
            New :class:`Relatant` instance.
        '''
        identifier, label, description = raw.split(" || ")
        return cls(
            id = identifier,
            label = label,
            description = description,
        )

    @classmethod
    def from_triple(cls, identifier: str, label: str, description: str) -> 'Relatant':
        '''Construct a :class:`Relatant` from explicit id, label, description arguments.

        Args:
            identifier:  External ID string (e.g. ``"mardi:Q42"``).
            label:       Human-readable label.
            description: Short description.

        Returns:
            New :class:`Relatant` instance.
        '''
        return cls(
            id = identifier,
            label = label,
            description = description,
        )


@dataclass
class Usage:
    '''An item used with a qualifier item and hardware, given as fields (not as text).

    The shared hydration and adders write its qualifier and hardware items
    from these fields; a :class:`Relatant` gives its qualifiers as text
    (:func:`~MaRDMO.core.values.process_qualifier`).  The workflow's process steps
    use it (:class:`~MaRDMO.workflow.entities.ProcessStepUsage`).
    '''
    id: Optional[str]
    label: Optional[str]
    description: Optional[str]
    qualifier: Optional[str]
    qualifier_label: Optional[str]
    qualifier_description: Optional[str]
    hardware: Optional[str]
    hardware_label: Optional[str]
    hardware_description: Optional[str]


@dataclass
class RelatantWithClass:
    '''Data Class For Relatant Items With Class'''
    id: Optional[str]
    label: Optional[str]
    description: Optional[str]
    item_class: Optional[str]

    @classmethod
    def from_query(cls, raw: str) -> 'RelatantWithClass':
        '''Parse a ``||``-delimited SPARQL result string into a RelatantWithClass instance.

        Args:
            raw: String with three or four ``" || "``-separated fields:
                 identifier, label, description, and optionally item_class.

        Returns:
            New :class:`RelatantWithClass` instance; ``item_class`` is ``None``
            when only three fields are present.
        '''
        raw_split = raw.split(" || ")
        if len(raw_split) == 3:
            item_class = None
        else:
            item_class = raw_split[3]
        return cls(
            id = raw_split[0],
            label = raw_split[1],
            description = raw_split[2],
            item_class = item_class
        )


@dataclass
class RelatantWithQualifier:
    '''Entity triple extended with a qualifier value.

    The ``qualifier`` field holds the ID of a qualifier entity (e.g. a platform
    or formulation type).
    '''
    id: Optional[str]
    label: Optional[str]
    description: Optional[str]
    qualifier: Optional[str]

    @classmethod
    def from_query(cls, raw: str) -> 'RelatantWithQualifier':
        '''Parse a delimited SPARQL result string into a RelatantWithQualifier instance.

        Args:
            raw: Delimited string with four ``||``-separated fields (identifier,
                 label, description, qualifier).

        Returns:
            RelatantWithQualifier instance populated from the parsed fields.
        '''
        identifier, label, description, qualifier = raw.split(" || ", 3)
        # The qualifier entries come in no fixed order; sorted, equal
        # qualifiers compare equal (see adders.add_relations_flexible)
        if qualifier:
            qualifier = ' <<||>> '.join(sorted(qualifier.split(' <<||>> ')))
        return cls(
            id = identifier,
            label = label,
            description = description,
            qualifier = qualifier,
        )


@dataclass
class RelatantWithClassAndQualifier:
    '''A relatant with its class and the qualifier of its statement.

    For the relations between quantities: the class decides the block of the
    questionnaire (quantity or kind of quantity), the qualifier holds the
    assumptions of an approximation or specialization (#283).
    '''
    id: Optional[str]
    label: Optional[str]
    description: Optional[str]
    item_class: Optional[str]
    qualifier: Optional[str]

    @classmethod
    def from_query(cls, raw: str) -> 'RelatantWithClassAndQualifier':
        '''Parse ``"id || label || description || class || qualifier"`` (qualifier entries ``' <<||>> '``-separated).

        Without qualifier (``"id || label || description || class"``) the qualifier is empty.
        '''
        fields = raw.split(" || ", 4)
        identifier, label, description, item_class, qualifier = fields + [''] * (5 - len(fields))
        # Sorted, as in RelatantWithQualifier: equal qualifiers compare equal
        if qualifier:
            qualifier = ' <<||>> '.join(sorted(qualifier.split(' <<||>> ')))
        return cls(
            id = identifier,
            label = label,
            description = description,
            item_class = item_class or None,
            qualifier = qualifier,
        )


class QueryBatch:
    '''Base of the entities filled from a batch SPARQL query (one row per item).

    A subclass parses one row with ``from_query_single``.  Every instance
    also has the item's own label and description (``item_label``,
    ``item_description``; ``None`` if the item has none in English or
    "mul"), from the query's columns of the same names (#229).
    '''

    item_label = None
    item_description = None

    @classmethod
    def from_query_batch(cls, raw_data: list) -> dict:
        '''Parse a batch SPARQL result into ``{external_id: instance}``.'''
        found = {}
        for row in raw_data:
            if not row.get('qid', {}).get('value'):
                continue
            instance = cls.from_query_single(row)
            instance.item_label = row.get('item_label', {}).get('value') or None
            instance.item_description = row.get('item_description', {}).get('value') or None
            found[row['qid']['value']] = instance
        return found


@dataclass
class Algorithm(QueryBatch):
    '''Algorithm entity with relation lists populated from SPARQL results.'''
    component_of: list[Relatant] = field(default_factory=list)
    has_component: list[Relatant] = field(default_factory=list)
    subclass_of: list[Relatant] = field(default_factory=list)
    has_subclass: list[Relatant] = field(default_factory=list)
    related_to: list[Relatant] = field(default_factory=list)
    solves: list[Relatant] = field(default_factory=list)
    implemented_by: list[Relatant] = field(default_factory=list)
    publications: list[Relatant] = field(default_factory=list)

    @classmethod
    def from_query_single(cls, data: dict) -> 'Algorithm':
        '''Parse one SPARQL result row into an Algorithm instance.'''
        return cls(
            solves=split_value(data=data, key='solved_by', transform=Relatant.from_query),
            implemented_by=split_value(data=data, key='implementation_by', transform=Relatant.from_query),
            has_component=split_value(data=data, key='has_parts', transform=Relatant.from_query),
            component_of=split_value(data=data, key='part_of', transform=Relatant.from_query),
            has_subclass=split_value(data=data, key='has_subclass', transform=Relatant.from_query),
            subclass_of=split_value(data=data, key='subclass_of', transform=Relatant.from_query),
            related_to=split_value(data=data, key='similar_to', transform=Relatant.from_query),
            publications=split_value(data=data, key='publication', transform=Relatant.from_query),
        )


@dataclass
class Software(QueryBatch):
    '''Software entity with references and relations populated from SPARQL results.'''
    reference: dict[int, list[str]] = field(default_factory=dict)
    programmed_in: list[Relatant] = field(default_factory=list)
    depends_on_software: list[Relatant] = field(default_factory=list)
    tested_by: list[Relatant] = field(default_factory=list)
    publications: list[Relatant] = field(default_factory=list)

    @classmethod
    def from_query_single(cls, data: dict) -> 'Software':
        '''Parse one SPARQL result row into a Software instance.'''
        options = get_options()
        return cls(
            reference={
                idx: [options[prop], data[prop]['value']]
                for idx, prop in enumerate(software_reference_ids)
                if data.get(prop, {}).get('value')
            },
            programmed_in=split_value(
                data=data, key='programmed_in', transform=Relatant.from_query
            ),
            depends_on_software=split_value(
                data=data, key='depends_on_software', transform=Relatant.from_query
            ),
            tested_by=split_value(
                data=data, key='tested_by', transform=Relatant.from_query
            ),
            publications=split_value(
                data=data, key='publication', transform=Relatant.from_query
            ),
        )
