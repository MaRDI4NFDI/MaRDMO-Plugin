'''Functions that write retrieved metadata into an RDMO questionnaire.

After a background worker has collected entity data from external knowledge
graphs, the results must be stored as RDMO ``Value`` objects so that the
questionnaire reflects the fetched information.  This module provides helpers
that create or update those values for a given project and set of answers.

Portal-fetched data is sanitized before writing: ``add_properties`` silently
drops any pair of mutually exclusive data properties (neither can be judged
correct), and ``add_references`` skips QUDT IDs that do not match the expected
format.  The documentation checker surfaces any resulting gaps at export time.

Provides:

- ``add_basics``             — write basic (label/description) values for a single entity entry
- ``add_entities``           — write a list of entities into a set of questionnaire answers
- ``add_new_entities``       — write newly user-created entities into the questionnaire
- ``add_relations_static``   — write relation values using a fixed property-to-question mapping
- ``add_relations_flexible`` — write relation values using a dynamic property-to-question mapping
- ``add_references``         — write external-reference values; skips those in a wrong format
'''


from rdmo.options.models import Option

from ...core.constants import BASE_URI
from ...core.config import get_options
from ...project.answers import get_id
from ...core.values import is_qualifier_text, process_qualifier
from ...project.writes import value_editor
from ...core.ids import NEW_ITEM, item_text
from ...core.entities import Usage


def add_basics(project, label, description, questions, item_type, index = (None, None)):
    '''Write the *label* and *description* of an item into the Name and Description answers of its page.

    The values come as data (#229): from the batch query of the page's item,
    from the related item's data, or from a citation row; only where none of
    these has them, from the item's text (:func:`~MaRDMO.components.fill.base.name_pages`).

    Args:
        project:     RDMO project instance.
        label:       The item's label.
        description: The item's description.
        questions:   Questions dict for the relevant catalog.
        item_type:   Entity type key in *questions* (e.g. ``"Research Field"``).
        index:       ``(set_index, set_prefix)`` tuple for the target page.
    '''
    label = (label or '').strip()
    description = (description or '').strip()

    # Add Label to Questionnaire
    value_editor(
        project = project,
        uri = f'{BASE_URI}{questions[item_type]["Name"]["uri"]}',
        info = {
            'text': label,
            'set_index': index[0],
            'set_prefix': index[1]
        }
    )

    # Add Description to Questionnaire
    value_editor(
        project = project,
        uri = f'{BASE_URI}{questions[item_type]["Description"]["uri"]}',
        info = {
            'text': description,
            'set_index': index[0],
            'set_prefix': index[1]
        }
    )


def _first_part(text):
    '''*text* up to its first ``|`` (as :func:`~MaRDMO.project.answers.get_id` reads a single field).'''
    return text.split('|')[0] if isinstance(text, str) and '|' in text else text


def add_entities(project, question_set, datas, prefix):
    '''Ensure each item in *datas* has a page in *question_set*, creating one if absent.

    An item has a page when a page has its ID; an own page with the same
    label and description is another item.

    Args:
        project:      RDMO project instance.
        question_set: Attribute URI of the set question (e.g. the section root).
        datas:        Iterable of :class:`~MaRDMO.core.entities.Relatant` instances.
        prefix:       Label prefix for the set page (e.g. ``"AD"``).
    '''

    # Generate ID URL from Set URL
    question = {'id': f'{question_set}/id'}

    # Get existing Set and Item Information
    info = {'set_ids': get_id(project, question_set, ['set_index']),
            'value_ids': get_id(project, question['id'], ['external_id'])}

    # Add Item to Questionnaire
    idx = max(info['set_ids'], default = -1) + 1

    for data in datas:
        # If Item not already in Questionnaire
        if data.id not in info['value_ids']:
            # Set up Page in Questionnaire
            value_editor(
                project = project,
                uri = question_set,
                info = {
                    'text': f"{prefix}{int(idx)+1}",
                    'set_index': idx
                }
            )
            # Add ID Values
            value_editor(
                project = project,
                uri = question['id'],
                info = {
                    'text': item_text(data.label, data.description, data.id),
                    'external_id': f"{data.id}",
                    'set_index': idx
                }
            )

            # Update Index and existing Items
            idx += 1
            info['value_ids'].append(data.id)


def add_new_entities(project, question_set, datas, prefix):
    '''Ensure each new item of the user's own in *datas* has a page in *question_set*.

    Like :func:`add_entities`, but for items the user creates in a relation
    ("new" option): the page gets the ``user:`` ID the relation holds, so the
    relation refers to it.  A page with that ID already there is kept; pages
    are never matched by name (another item may have the same name).

    Args:
        project:      RDMO project instance.
        question_set: Attribute URI of the set question.
        datas:        Iterable of :class:`~MaRDMO.core.entities.Relatant` instances
                      (``id`` is the ``user:`` ID).
        prefix:       Label prefix for the set page.
    '''

    # Generate ID, Name and Description URL from Set URL
    question = {'id': f'{question_set}/id',
                'name': f'{question_set}/name',
                'description': f'{question_set}/description'}

    # Get existing Set and Item Information
    info = {'set_ids': get_id(project, question_set, ['set_index']),
            'value_ids': get_id(project, question['id'], ['external_id'])}

    idx = max(info['set_ids'], default = -1) + 1
    for data in datas:
        if data.id in info['value_ids']:
            continue
        # Set up Page
        value_editor(
            project = project,
            uri = question_set,
            info = {
                'text': f"{prefix}{int(idx)+1}",
                'set_index': idx
            }
        )
        # Add ID Values
        value_editor(
            project = project,
            uri = question['id'],
            info = {
                'text': NEW_ITEM,
                'external_id': data.id,
                'set_index': idx
            }
        )
        # Add Name Values
        value_editor(
            project = project,
            uri = question['name'],
            info = {
                'text': data.label,
                'set_prefix': idx
            }
        )
        # Add Description Values
        value_editor(
            project = project,
            uri = question['description'],
            info = {
                'text': data.description,
                'set_prefix': idx
            }
        )

        # Update Index and existing Items
        idx += 1
        info['value_ids'].append(data.id)


def _parts(use):
    '''What belongs to *use* besides its item: qualifier item, hardware, documentation and parameters.'''
    return (use.qualifier or '', use.hardware or '',
            frozenset((entry[0], entry[1]) for entry in (use.doi, use.url) if entry),
            frozenset(use.parameters.split(' || ')) if use.parameters else frozenset())


def _rows_of_uses(project, statement, set_prefix):
    '''``[(item ID, parts)]`` of the uses in the sets of *set_prefix*, with the parts of :func:`_parts`.'''
    def by_set(key, *fields):
        found = {}
        if statement.get(key):
            for prefix, set_index, *content in get_id(project, statement[key], ['set_prefix', 'set_index', *fields]):
                if str(prefix) == str(set_prefix) and content[0]:
                    found.setdefault(set_index, []).append(content)
        return found

    platform, hardware = by_set('platform', 'external_id'), by_set('hardware', 'external_id')
    documentation, parameters = by_set('documentation', 'text', 'option_uri'), by_set('parameter', 'text')
    return [(_first_part(item), (
        _first_part(platform[set_index][0][0]) if set_index in platform else '',
        _first_part(hardware[set_index][0][0]) if set_index in hardware else '',
        frozenset((option, text) for text, option in documentation.get(set_index, ())),
        frozenset(text for text, in parameters.get(set_index, ()))))
        for set_index, items in by_set('relatant', 'external_id').items() for item, in items]


def _missing_uses(uses, rows):
    '''The *uses* that have no row among *rows* (:func:`_rows_of_uses`) yet.

    A process step can use an item several times, with other software or
    hardware each time (#449): a use is there when a row has its item and its
    parts.  A row the user changed still stands for a use: for the one of its
    item without a row that it has most in common with.
    '''
    missing, changed = [use for number, use in enumerate(uses) if use not in uses[:number]], []
    for item, parts in rows:
        same = next((use for use in missing if use.id == item and _parts(use) == parts), None)
        if same is None:
            changed.append((item, parts))
        else:
            missing.remove(same)
    for item, parts in changed:
        left = [use for use in missing if use.id == item]
        if left:
            missing.remove(max(left, key=lambda use: sum(a == b for a, b in zip(_parts(use), parts, strict=True))))
    return missing


def add_relations_static(project, data, props, index, statement):
    '''Write static (fixed-type) relations from *data* into the questionnaire.

    Iterates over the relatant lists named by ``props['keys']`` and, for each
    relatant not already present (checked by its ID), adds a new collection
    entry to ``statement['relatant']``.

    When ``statement`` contains a ``'platform'`` key and a relatant is a
    :class:`~MaRDMO.core.entities.Usage`, it gets a set of its own with its
    qualifier item, hardware, documentation and parameters (each ``' || '``-split
    segment is an entry).  An item used several times with other parts has
    several sets; a use is present when its item and parts are (:func:`_missing_uses`).
    Without a qualifier the original behaviour is preserved:
    ``set_index=0``, ``collection_index=index['idx']``.

    Args:
        project:   RDMO project instance.
        data:      Dataclass instance whose attributes hold lists of relatants.
        props:     Dict with key ``'keys'`` listing attribute names on *data*.
        index:     Dict containing ``'set_prefix'``; ``'set_prefix_reduced'``
                   and ``'idx'`` are computed and written back into this dict.
        statement: Dict with key ``'relatant'`` (attribute URI of the
                   collection question) and optional keys ``'platform'``
                   (attribute URI of the platform question) and
                   ``'parameter'`` (attribute URI of the parameter question).
    '''

    # Get existing Set and Item Information (one query)
    relatants = get_id(project, statement['relatant'], ['set_prefix', 'set_index', 'collection_index', 'external_id'])
    info = {'set_prefix_ids': [_first_part(set_prefix) for set_prefix, _, _, _ in relatants],
            'value_ids': [_first_part(external_id) for _, _, _, external_id in relatants]}

    # Get reduced set_prefixes
    index.update({'set_prefix_reduced': reduce_prefix(index['set_prefix'])})

    # Count only within the sets of this entity: without platform all relatants
    # share set 0 and idx is the collection index, with platform each relatant
    # gets a set of its own (numbered from 1) and idx is the set index
    own = [(set_index, collection_index) for set_prefix, set_index, collection_index, _ in relatants
           if str(set_prefix) == str(index['set_prefix'])]
    if statement.get('platform'):
        index.update({'idx': max((set_index for set_index, _ in own), default=0)})
    else:
        index.update({'idx': initialize_counter(
            [collection_index for set_index, collection_index in own if set_index == 0])})

    # Add Relations and Relatants
    for prop in props['keys']:
        inner_idx = 0
        values = getattr(data, prop)
        uses = [value for value in values if isinstance(value, Usage)] if statement.get('platform') else []
        if uses:
            values = [value for value in values if value not in uses]
            values += _missing_uses(uses, _rows_of_uses(project, statement, index['set_prefix']))
        for value in values:
            assumption_index = None

            # Continue if the Relatant exists
            if value not in uses and relation_exists(
                    value = value,
                    set_prefix_red = index['set_prefix_reduced'],
                    info = info):
                continue

            # Add Assumption
            if value in uses:
                index['idx'] += 1
                inner_idx = 0
                assumption_index = index['idx']

                if value.qualifier:
                    value_editor(
                        project = project,
                        uri = statement['platform'],
                        info = {
                            'text': item_text(value.qualifier_label, value.qualifier_description, value.qualifier),
                            'external_id': value.qualifier,
                            'collection_index': 0,
                            'set_index': assumption_index,
                            'set_prefix': index['set_prefix']
                        }
                    )

                if statement.get('hardware') and value.hardware:
                    value_editor(
                        project = project,
                        uri = statement['hardware'],
                        info = {
                            'text': item_text(value.hardware_label, value.hardware_description, value.hardware),
                            'external_id': value.hardware,
                            'collection_index': 0,
                            'set_index': assumption_index,
                            'set_prefix': index['set_prefix']
                        }
                    )

                if statement.get('documentation'):
                    doc_idx = 0
                    for doc_val in (value.doi, value.url):
                        if doc_val:
                            value_editor(
                                project = project,
                                uri = statement['documentation'],
                                info = {
                                    'text': doc_val[1],
                                    'option': Option.objects.get(uri=doc_val[0]),
                                    'collection_index': doc_idx,
                                    'set_index': assumption_index,
                                    'set_prefix': index['set_prefix']
                                }
                            )
                            doc_idx += 1

                if statement.get('parameter') and value.parameters:
                    for i, param in enumerate(value.parameters.split(' || ')):
                        value_editor(
                            project = project,
                            uri = statement['parameter'],
                            info = {
                                'text': param,
                                'collection_index': i,
                                'set_index': assumption_index,
                                'set_prefix': index['set_prefix']
                            }
                        )

            # Add Relatant to Questionnaire
            value_editor(
                project = project,
                uri = statement['relatant'],
                info = {
                    'text': item_text(value.label, value.description, value.id),
                    'external_id': value.id,
                    'collection_index': inner_idx if assumption_index is not None else index['idx'],
                    'set_index': assumption_index or 0,
                    'set_prefix': index['set_prefix']
                }
            )

            # Update Index
            if assumption_index is not None:
                inner_idx += 1
            else:
                index['idx'] += 1

            # Update existing IDs, Texts, and Relations
            info['value_ids'].append(value.id)
            info['set_prefix_ids'].append(index['set_prefix_reduced'])


def add_relations_flexible(project, data, props, index, statement):
    '''Write flexible (typed) relations from *data* into the questionnaire.

    For each relatant in ``data.<prop>`` (where *prop* ∈ ``props['keys']``),
    checks whether the (relation-type, relatant) pair already exists.  If not,
    writes the relation-type option and the relatant text/ID, handling the
    optional assumption qualifier.

    Args:
        project:   RDMO project instance.
        data:      Dataclass instance whose attributes hold lists of relatants.
        props:     Dict with keys ``'keys'`` (attribute names) and ``'mapping'``
                   (:class:`~MaRDMO.core.properties.PropertyRegistry` mapping prop
                   name → relation URL).
        index:     Dict containing ``'set_prefix'``; updated with
                   ``'set_prefix_reduced'`` and ``'idx'`` in place.
        statement: Dict with keys ``'relation'``, ``'relatant'``, and
                   optionally ``'assumption'`` (attribute URIs).
    '''

    # Get existing Set, Item and Relation Information; 'rels' holds the
    # relation of each relatant's set (a set has one relation, several relatants)
    relation_of_set = {
        (set_prefix, set_index): option_uri
        for set_prefix, set_index, option_uri in get_id(
            project, statement['relation'], ['set_prefix', 'set_index', 'option_uri'])
    }
    relatants = get_id(project, statement['relatant'], ['set_prefix', 'set_index', 'external_id'])
    info = {'set_prefix_ids': [_first_part(set_prefix) for set_prefix, _, _ in relatants],
            'set_index_ids': [set_index for _, set_index, _ in relatants],
            'value_ids': [_first_part(external_id) for _, _, external_id in relatants],
            'rels': [relation_of_set.get((set_prefix, set_index)) for set_prefix, set_index, _ in relatants]}

    # Get reduced set prefix ids
    index.update({'set_prefix_reduced': reduce_prefix(index['set_prefix'])})

    # Get relevant set index ids (also of sets with a relation but no relatant yet)
    ids = relevant_set_ids(info, index['set_prefix_reduced']) + relevant_set_ids(
        {'set_index_ids': [set_index for _, set_index in relation_of_set],
         'set_prefix_ids': [set_prefix for set_prefix, _ in relation_of_set]},
        index['set_prefix_reduced'])

    # Set initial value of counter
    index.update({'idx': initialize_counter(ids)})

    # Relatants without an assumption share one set, each assumption gets a set
    # of its own; group them first, as the portal returns them in no fixed order
    def assumption_group(value):
        qualifier = getattr(value, 'qualifier', None) if statement.get('assumption') else None
        return (bool(qualifier), qualifier or '')

    # Add Relations and Relatants; a set number is only used up once something
    # is written into it, so the sets are numbered without gaps
    for prop in props['keys']:
        inner_idx = 0
        assumption_store = {}
        used = False
        for value in sorted(getattr(data, prop), key=assumption_group):
            assumption_index = None

            # Check if Relation / Relatant Combination exists (flexible relation)
            matches = relation_exists(
                value = value,
                set_prefix_red = index['set_prefix_reduced'],
                info = info,
                relation_id = props['mapping'].get(key=prop)["url"]
            )

            if matches:
                # Continue if existing
                continue

            # Add Assumption: from a qualifier text only, not from the role of a contained formula
            if statement.get('assumption') and is_qualifier_text(getattr(value, 'qualifier', None)):
                if value.qualifier not in assumption_store:
                    if used:
                        index['idx'] += 1
                    inner_idx = 0
                    assumption_store.update({value.qualifier: index['idx']})
                assumption_index = assumption_store.get(value.qualifier)
                # Get Assumptions
                assumption_dict = process_qualifier(value.qualifier)
                # Add Assumptions
                for assumption_key, assumption_value in assumption_dict.items():
                    value_editor(
                        project = project,
                        uri = statement['assumption'],
                        info = {
                            'text': item_text(assumption_value['label'], assumption_value['description'],
                                          assumption_value['id']),
                            'external_id': assumption_value['id'],
                            'collection_index': assumption_key,
                            'set_index': assumption_index,
                            'set_prefix': index['set_prefix']
                        }
                    )

            # Add Relation to Questionnaire
            value_editor(
                project = project,
                uri = statement['relation'],
                info = {
                    'option': Option.objects.get(uri=props['mapping'].get(key=prop)["url"]),
                    'collection_index': None,
                    'set_index': index['idx'] if assumption_index is None else assumption_index,
                    'set_prefix': index['set_prefix']
                }
            )

            # Add Relatant to Questionnaire
            value_editor(
                project = project,
                uri = statement['relatant'],
                info = {
                    'text': item_text(value.label, value.description, value.id),
                    'external_id': value.id,
                    'collection_index': inner_idx,
                    'set_index': index['idx'] if assumption_index is None else assumption_index,
                    'set_prefix': index['set_prefix']
                }
            )

            # Update existing IDs, Texts, and Relations
            info['value_ids'].append(value.id)
            info['set_prefix_ids'].append(index['set_prefix_reduced'])
            info['rels'].append(props['mapping'].get(key=prop)["url"])

            inner_idx += 1
            used = True

        # Update index
        if used:
            index['idx'] += 1


def add_references(project, data, uri, set_index = 0, set_prefix = None, formats=None, keys=None):
    '''Write the reference entries from *data.reference* into the questionnaire.

    Does nothing when ``data.reference`` is empty.  Each entry in the
    ``{collection_index: [option_uri, text]}`` mapping is stored as an option
    value at the given *set_index* / *set_prefix*.

    A reference of an option in *formats* whose text does not match its
    pattern is silently skipped (e.g. the QUDT IDs of a quantity, see
    ``model/handlers.py``).  The documentation checker will report the
    missing reference at export time.

    Args:
        project:    RDMO project instance.
        data:       Dataclass instance with a ``reference`` attribute.
        uri:        Attribute URI of the reference collection question.
        set_index:  Set-index of the parent entity page (default ``0``).
        set_prefix: Set-prefix of the parent entity page (optional).
        formats:    ``{option key: compiled pattern}`` the text of a reference
                    of that option must match (optional).
        keys:       The option keys of the question, in its order, where the
                    references of *data* belong to several questions: only
                    these are written, each at its position here (optional).
    '''
    if not data.reference:
        return

    options = get_options()
    patterns = {options[key]: pattern for key, pattern in (formats or {}).items() if key in options}

    references = data.reference
    if keys is not None:
        positions = {options[key]: position for position, key in enumerate(keys)}
        references = {positions[value[0]]: value for value in references.values() if value[0] in positions}

    for key, value in references.items():
        option_uri, text = value[0], value[1]
        if option_uri in patterns and not patterns[option_uri].match(text or ''):
            continue
        value_editor(
            project = project,
            uri  = uri,
            info = {
                'text': text,
                'option': Option.objects.get(uri=option_uri),
                'collection_index': key,
                'set_index': set_index,
                'set_prefix': set_prefix
            }
        )


def initialize_counter(counter):
    '''Return ``max(counter) + 1``, or ``0`` when *counter* is empty.

    Args:
        counter: Iterable of numeric values (e.g. existing set-index list).

    Returns:
        Next available integer index.
    '''
    return int(max(counter, default=-1)) + 1


def reduce_prefix(prefix):
    '''Strip the ``|``-appended suffix from a set-prefix value and return the integer part.

    Prefixes stored in RDMO can be either plain integers or strings of the
    form ``"3|1"`` (parent index ``|`` child index).  This function always
    returns the leading integer component.

    Args:
        prefix: Integer or string prefix value.

    Returns:
        Integer prefix.
    '''
    if isinstance(prefix, int):
        prefix_reduced = prefix
    else:
        prefix_reduced = int(prefix.split('|')[0])
    return prefix_reduced


def relation_exists(value, set_prefix_red, info, relation_id=None):
    '''Check whether a value–set (–relation) triple already exists in the questionnaire.

    Used by :func:`~MaRDMO.components.fill.adders.add_relations_static` and
    :func:`~MaRDMO.components.fill.adders.add_relations_flexible` to avoid duplicate entries.

    A relation is the same when it has the item's ID (#103); another item
    with the same label and description is another relation.

    Args:
        value:           Relatant object with an ``id`` attribute.
        set_prefix_red:  Reduced integer set-prefix of the parent entity.
        info:            Dict of existing DB values keyed by ``value_ids``,
                         ``set_prefix_ids``, and optionally ``rels``.
        relation_id:     Option URI of the relation type; when provided the
                         check also verifies that the relation type matches.

    Returns:
        ``True`` if the combination is already present, ``False`` otherwise.
    '''

    # Case: relation check required
    if relation_id and "rels" in info:
        return any(
            vid == value.id and int(sid) == set_prefix_red and rel == relation_id
            for vid, sid, rel in zip(info['value_ids'], info['set_prefix_ids'], info['rels'], strict=True)
        )

    # Case: only value + set check
    return any(
        vid == value.id and int(sid) == set_prefix_red
        for vid, sid in zip(info['value_ids'], info['set_prefix_ids'], strict=True)
    )


def relevant_set_ids(info, set_prefix_red):
    '''Return all set-index values whose set-prefix matches *set_prefix_red*.

    Args:
        info:           Dict containing parallel lists ``set_index_ids`` and
                        ``set_prefix_ids``.
        set_prefix_red: Reduced integer set-prefix to filter by.

    Returns:
        List of matching set-index integers.
    '''
    relevant_set_ids_list = []
    for set_index, set_prefix in zip(info['set_index_ids'], info['set_prefix_ids'], strict=True):
        # Stored prefixes are strings ('3'), written ones integers
        if set_prefix not in (None, '') and reduce_prefix(set_prefix) == set_prefix_red:
            relevant_set_ids_list.append(set_index)
    return relevant_set_ids_list
