'''MaRDMO's search in an RDMO template of one's own, with the answers next to it filled in (beta).

A question of any template can search the MaRDI Portal: its option set names
a provider key of the setting ``MARDMO_COMPONENTS``, and
:class:`MaRDMO.providers.ComponentProvider` searches what the entry says.
When the user picks an item, its ID, label, description, type and link are
written to the questions the entry names (``fill``).  A publication is found
by its identifier (``doi:…``, ``arxiv:…``, ``zbmath:…``, ``zenodo:…``) and
need not be on the portal: its texts come from the citation services
(:mod:`MaRDMO.components.publication.lookup`)::

    MARDMO_COMPONENTS = {
        'MySoftware': {
            'search': ['software'],
            'fill': {'label': 'https://example.org/terms/domain/software/name',
                     'link': 'https://example.org/terms/domain/software/url'},
        },
    }

A target is the attribute of a text question, or ``(attribute, option)``: an
option with additional text of a checkbox question.

One rule keeps it independent of the template: the filled questions are in
the same page or the same block as the search, so their answers have its
``set_prefix`` and ``set_index``.  What does not follow the rule is left
alone and reported by ``manage.py check`` (:func:`problems`).

MaRDMO's own catalogs are never touched: there the handlers of the router fill
whole pages.
'''
import logging
import re
from dataclasses import dataclass, field
from functools import partial

import requests
from django.conf import settings
from django.db import transaction
from django.db.models import Q
from django.dispatch import receiver
from django.utils import timezone
from rdmo.projects.models import Value
from rdmo.projects.signals import value_created, value_deleted, value_updated
from rdmo.questions.models import Page, Question, QuestionSet

from ..core.catalogs import catalog_of
from ..core.config import get_item_url, get_items, get_properties
from ..core.ids import NEW_PUBLICATION, identifier_text, new_publication, publication_identifier
from ..core.searches import PROFILES, PROVIDERS, Search
from ..sources.http import search_deadline
from ..sources.portal import portal_doi
from ..sources.wikibase import claim_values, entities_of, entity_classes
from .publication import lookup
from .validators import identifier_problem

logger = logging.getLogger(__name__)

# What can be filled in (of a publication: lookup.FIELDS)
FIELDS = ('id', 'label', 'description', 'type', 'link')
# The item type that stands alone: found by its identifier, filled in from the citation services
PUBLICATION = 'publication'
# The other item types that can be searched: those of MaRDMO's own dropdowns
TYPES = frozenset(name for search in PROVIDERS.values() if not search.by_identifier for name in search.classes)
# Types with names of one letter (C, R): searched from the first character on
SHORT_NAMES = {'software', 'programming language'}

PORTAL_ITEM = re.compile(r'mardi:(Q[1-9][0-9]*)')


@dataclass(frozen=True)
class Component:
    '''An entry of ``MARDMO_COMPONENTS``.

    Attributes:
        key:    The provider key the template's option set names.
        search: The item types that are searched (:data:`TYPES`), or :data:`PUBLICATION` alone.
        fill:   ``{field: (attribute URI, option URI or None)}``, fields of :data:`FIELDS`
                or, of a publication, :data:`MaRDMO.components.publication.lookup.FIELDS`.
        sites:  The IDs of the sites whose projects it serves (``None``: all).
    '''
    key: str
    search: tuple
    fill: dict = field(default_factory=dict)
    sites: tuple | None = None

    @property
    def is_publication(self):
        '''Whether it finds publications by their identifier.'''
        return self.search == (PUBLICATION,)

    @property
    def config(self):
        '''Its search of the MaRDI Portal (not of publications).'''
        return Search('MaRDI Portal', list(self.search), sources=['mardi'], not_found=False, refresh=bool(self.fill),
                      min_search=1 if SHORT_NAMES & set(self.search) else 3)

    def serves(self, project):
        '''Whether it is switched on for *project*.'''
        return self.sites is None or getattr(project, 'site_id', None) in self.sites


@dataclass(frozen=True)
class Target:
    '''Where a field is written: a question in the same set as the search, or an option of it.'''
    attribute_id: int
    option_id: int | None
    collection_index: int
    value_type: str
    unit: str


def type_name(name):
    '''The name of the item type *name* as it is filled in: ``mathematical model`` -> ``Mathematical Model``.'''
    return ' '.join(word if word == 'of' else word[:1].upper() + word[1:] for word in name.split())


# --- The setting --------------------------------------------------------------------------------

def _listed(value):
    return isinstance(value, (list, tuple, set, frozenset))


def _target(value):
    '''``(attribute URI, option URI or None)`` of a target in the setting, or ``None`` if it is none.'''
    if isinstance(value, str) and value:
        return value, None
    if isinstance(value, (list, tuple)) and len(value) == 2 and all(isinstance(uri, str) and uri for uri in value):
        return tuple(value)
    return None


def _read(key, entry):
    '''``(component, problems)`` of an entry of the setting; no component if there are problems.'''
    if not isinstance(entry, dict):
        return None, ['it must be a dictionary.']
    found = [f'unknown entry {name!r} (known: search, fill, sites).' for name in entry
             if name not in ('search', 'fill', 'sites')]
    search, fill, sites = entry.get('search'), entry.get('fill') or {}, entry.get('sites')
    if not _listed(search) or not search:
        found.append("'search' must be a list of item types.")
        search = ()
    found += [f'unknown item type {name!r} (known: {", ".join(sorted(TYPES | {PUBLICATION}))}).' for name in search
              if name not in TYPES and name != PUBLICATION]
    publication = PUBLICATION in search
    if publication and len(search) > 1:
        found.append(f'{PUBLICATION!r} is found by its identifier and cannot be searched with other item types: give '
                     'it an entry of its own.')
    fields = lookup.FIELDS if publication else FIELDS
    targets = {}
    if not isinstance(fill, dict):
        found.append("'fill' must be a dictionary.")
        fill = {}
    for name, value in fill.items():
        target = _target(value)
        if name not in fields:
            found.append(f'unknown field {name!r} in fill (known: {", ".join(fields)}).')
        elif target is None:
            found.append(f'fill[{name!r}] must be the URI of an attribute, or (attribute, option).')
        elif publication and name in lookup.LIST_FIELDS and target[1]:
            found.append(f'fill[{name!r}] must be the URI of an attribute: it has one answer for each author or '
                         'journal, which an option cannot take.')
        elif target in targets.values():
            found.append(f'fill[{name!r}] is written to the same place as another field.')
        else:
            targets[name] = target
    if sites is not None and not _listed(sites):
        found.append("'sites' must be a list of site IDs.")
        sites = ()
    if found:
        return None, found
    return Component(key, tuple(search), targets, None if sites is None else tuple(sites)), []


def _entries():
    '''``{key: (component or None, problems)}`` of the setting ``MARDMO_COMPONENTS``.'''
    setting = getattr(settings, 'MARDMO_COMPONENTS', None) or {}
    if not isinstance(setting, dict):
        return {}
    return {key: _read(key, entry) for key, entry in setting.items()}


def components():
    '''The components of the setting by provider key; an entry with a mistake is left out (:func:`problems`).'''
    return {key: component for key, (component, _) in _entries().items() if component is not None}


# --- The template -------------------------------------------------------------------------------

def _options(question):
    '''The options of *question* in the order of the page; their position is the ``collection_index`` of a checkbox.'''
    return [option for optionset in sorted(question.optionsets.all(), key=lambda optionset: optionset.order)
            for option in optionset.elements]


def _place(component, parent, search):
    '''``(targets, problems)`` of *component* for the question *search* of the page or block *parent*.'''
    if not component.fill:
        return {}, []
    if search.is_collection:
        return {}, [f'{search.uri} takes several answers, so nothing is filled in: use a block for each item.']
    targets, found = {}, []
    neighbours = {question.attribute.uri: question for question in parent.elements
                  if isinstance(question, Question) and question.attribute}
    for name, (attribute, option) in component.fill.items():
        question = neighbours.get(attribute)
        if question is None:
            found.append(f'{name} is not filled in: no question with the attribute {attribute} is in the same page or '
                         f'block as {search.uri}.')
        elif question == search:
            found.append(f'{name} is not filled in: {attribute} is the attribute of the search itself.')
        elif component.is_publication and name in lookup.LIST_FIELDS:
            if question.is_collection:
                targets[name] = Target(question.attribute_id, None, 0, question.value_type, question.unit)
            else:
                found.append(f'{name} is not filled in: {question.uri} takes one answer only, but there is one for '
                             'each author or journal.')
        elif option is None and question.is_collection:
            found.append(f'{name} is not filled in: {question.uri} takes several answers.')
        elif option is None:
            targets[name] = Target(question.attribute_id, None, 0, question.value_type, question.unit)
        elif not question.is_collection:
            found.append(f'{name} is not filled in: {question.uri} takes one answer only, an option needs a checkbox '
                         'question.')
        else:
            options = _options(question)
            index = next((index for index, known in enumerate(options) if known.uri == option), None)
            if index is None:
                found.append(f'{name} is not filled in: {question.uri} does not have the option {option}.')
            elif not options[index].additional_input:
                found.append(f'{name} is not filled in: the option {option} has no additional text.')
            else:
                targets[name] = Target(question.attribute_id, options[index].pk, index, question.value_type,
                                       question.unit)
    return targets, found


def _places(component, catalog):
    '''``(attribute ID of the search, targets, problems)`` for every question of *catalog* that searches by *component*.'''
    catalog.prefetch_elements()
    return [(question.attribute_id, *_place(component, parent, question))
            for parent in catalog.descendants if isinstance(parent, (Page, QuestionSet))
            for question in parent.elements if isinstance(question, Question)
            and any(optionset.provider_key == component.key for optionset in question.optionsets.all())]


def setting_problems():
    '''What is wrong in the setting itself, as texts.'''
    setting = getattr(settings, 'MARDMO_COMPONENTS', None)
    if setting and not isinstance(setting, dict):
        return ['MARDMO_COMPONENTS must be a dictionary.']
    return [f'MARDMO_COMPONENTS[{key!r}]: {problem}' for key, (_, found) in _entries().items() for problem in found]


def template_problems(catalogs):
    '''What the components cannot fill in in the templates *catalogs*, as texts (MaRDMO's own are left out).'''
    return [f'MARDMO_COMPONENTS[{component.key!r}] in the catalog {catalog.uri}: {problem}'
            for catalog in catalogs if catalog_of(catalog) is None
            for component in components().values()
            for _, _, found in _places(component, catalog) for problem in found]


# --- The item -----------------------------------------------------------------------------------

def _type_of(entity, search):
    '''The name of the first type of *search* the *entity* has: by its class, else by its MaRDI profile; else ``''``.

    The class first: two types may share a profile (computational and algorithmic tasks).
    '''
    items, properties = get_items(), get_properties()
    classes = entity_classes(entity, properties['instance of'])
    profiles = entity_classes(entity, properties['MaRDI profile type'])
    return next((type_name(name) for name in search if items[name] in classes),
                next((type_name(name) for name in search if name in PROFILES and items[PROFILES[name]] in profiles),
                     ''))


def _portal_entity(qid):
    '''The portal item *qid*; ``None`` if the portal does not answer or does not have it.'''
    try:
        entities = entities_of('mardi', [qid], 'labels|descriptions|claims', deadline=search_deadline())
    except (requests.exceptions.RequestException, ValueError) as error:
        logger.warning('The portal item %s could not be read: %s', qid, error)
        return None
    entity = entities.get(qid) or next(iter(entities.values()), {})
    if not entity or 'missing' in entity:
        logger.warning('The MaRDI Portal does not have the item %s.', qid)
        return None
    return entity


def _english(entity, what):
    return (entity.get(what) or {}).get('en', {}).get('value', '')


def portal_item(qid, search):
    '''``{field: text}`` of the portal item *qid*, ``''`` where it has none; ``None`` if the portal does not answer or does not have it.'''
    entity = _portal_entity(qid)
    if entity is None:
        return None
    # A merged item is answered with the one it was merged into
    target = entity.get('id', qid)
    return {'id': target, 'label': _english(entity, 'labels'), 'description': _english(entity, 'descriptions'),
            'type': _type_of(entity, search), 'link': f'{get_item_url("mardi")}{target}'}


# --- The publication ----------------------------------------------------------------------------

# The identifiers of a publication on the portal (names of properties) and the prefix each is typed with
_PORTAL_IDENTIFIERS = (('DOI', 'doi'), ('arXiv ID', 'arxiv'), ('zbMATH Open document ID', 'zbmath'),
                       ('zbMATH DE Number', 'zbmath'))


def _valid_identifier(scheme, text):
    '''``(scheme, identifier)`` as MaRDMO reads *text* typed after the prefix *scheme*, or ``None`` if it is not valid.'''
    found = publication_identifier(identifier_text(scheme, text))
    return found if found and found[1] and identifier_problem(*found) is None else None


def _portal_identifiers(entity):
    '''The valid identifiers of the portal item *entity*, the one to look it up by first.'''
    properties = get_properties()
    found = [_valid_identifier(scheme, portal_doi(value) if scheme == 'doi' else value)
             for name, scheme in _PORTAL_IDENTIFIERS for value in claim_values(entity, properties[name])]
    return [identifier for identifier in found if identifier]


def new_publication_item(scheme, identifier):
    '''``{field: text or list of texts}`` of the publication with the identifier, which the portal does not have.

    ``None`` if no citation service knows it or answers in time.
    '''
    citation = lookup.quick_citation(scheme, identifier, lookup.lookup_deadline())
    if citation is None:
        return None
    return {'id': '', **lookup.citation_texts(citation), **lookup.identifier_texts(scheme, identifier)}


def portal_publication(qid, typed=None):
    '''``(texts, complete)`` of the publication *qid* of the portal, as :func:`new_publication_item`.

    Looked up by *typed*, the ``(scheme, identifier)`` the user found it by,
    else by the identifiers the portal has.  If no service knows it or
    answers, there are the label as title, the identifier and the link, and
    *complete* is false; the texts are ``None`` if the portal does not answer either.
    '''
    deadline = lookup.lookup_deadline()
    citation = lookup.quick_citation(*typed, deadline) if typed else None
    if citation is not None and citation.title:
        return {**lookup.citation_texts(citation), **lookup.identifier_texts(*typed), 'id': qid}, True
    entity = _portal_entity(qid)
    if entity is None:
        return None, False
    label = _english(entity, 'labels')
    # A merged item is answered with the one it was merged into
    target = entity.get('id', qid)
    identifiers = [typed] if typed else []
    identifiers += [identifier for identifier in _portal_identifiers(entity) if identifier != typed]
    for scheme, identifier in identifiers:
        citation = lookup.quick_citation(scheme, identifier, deadline)
        if citation is not None:
            texts = lookup.citation_texts(citation)
            return {**texts, 'title': texts['title'] or label, 'id': target,
                    **lookup.identifier_texts(scheme, identifier, citation)}, True
    texts = {**dict.fromkeys(lookup.FIELDS, ''), **dict.fromkeys(lookup.LIST_FIELDS, ())}
    return {**texts, 'title': label, 'id': target, 'link': f'{get_item_url("mardi")}{target}',
            **(lookup.identifier_texts(*identifiers[0]) if identifiers else {})}, False


def _reader(component, picked):
    '''The function that reads what the answer *picked* is, as ``(texts or None, complete)``; ``None`` if nothing was picked.'''
    match = PORTAL_ITEM.fullmatch(picked.external_id or '')
    if match and component.is_publication:
        typed = publication_identifier(picked.text)
        return partial(portal_publication, match[1], _valid_identifier(*typed) if typed else None)

    def complete(texts):
        return texts, texts is not None
    if match:
        return lambda: complete(portal_item(match[1], component.search))
    identifier = new_publication(picked.external_id) if component.is_publication else None
    identifier = _valid_identifier(*identifier) if identifier else None
    return (lambda: complete(new_publication_item(*identifier))) if identifier else None


# --- The answers --------------------------------------------------------------------------------

def _answers(where, target):
    '''The answers of *target* in the set *where*.'''
    answers = Value.objects.filter(**where, attribute_id=target.attribute_id)
    return answers.filter(option_id=target.option_id) if target.option_id else answers


def _clear(where, targets):
    '''Delete what was filled in.

    An option of a target is the component's own.  A text question may hold
    what the user typed without picking an item: it stays (it does not have
    the ID of an item, as every answer :func:`_write` fills in does, but for
    the empty ones of a list).
    '''
    filled_in = Q(external_id__startswith='mardi:') | Q(external_id__startswith=NEW_PUBLICATION) | Q(text='')
    for target in targets.values():
        answers = _answers(where, target)
        (answers if target.option_id else answers.filter(filled_in)).delete()


def _write(where, targets, item, picked):
    '''Write the texts of *item* to *targets*; a field the item does not have is cleared.

    A list (the authors) has one answer for each text, in its order, and no
    others.  An empty text in it is an empty answer: RDMO shows the answers
    there are one below the other, so a missing one would move the ORCID iDs
    up to other authors.
    '''
    for name, target in targets.items():
        answers, text = _answers(where, target), item[name]
        if isinstance(text, (list, tuple)):
            _write_list(where, target, text, picked)
        elif not text:
            answers.delete()
        elif not answers.update(text=text, external_id=picked.external_id, updated=timezone.now()):
            _answer(where, target, target.collection_index, text, picked).save()


def _write_list(where, target, texts, picked):
    '''Write *texts* as the answers of *target*, in a few queries: a paper may have a thousand authors.'''
    answers = _answers(where, target)
    answers.exclude(collection_index__in=range(len(texts))).delete()
    known = {answer.collection_index: answer for answer in answers}
    now, changed, new = timezone.now(), [], []
    for index, text in enumerate(texts):
        answer = known.get(index)
        if answer is None:
            new.append(_answer(where, target, index, text, picked, created=now, updated=now))
            continue
        external_id = picked.external_id if text else ''
        if (answer.text, answer.external_id) != (text, external_id):
            answer.text, answer.external_id, answer.updated = text, external_id, now
            changed.append(answer)
    Value.objects.bulk_update(changed, ['text', 'external_id', 'updated'], batch_size=500)
    Value.objects.bulk_create(new, batch_size=500)


def _answer(where, target, index, text, picked, **fields):
    '''A new answer of *target*; an empty one does not carry the ID of what was picked, so RDMO knows it is empty.'''
    return Value(**where, attribute_id=target.attribute_id, option_id=target.option_id, collection_index=index,
                 set_collection=picked.set_collection, value_type=target.value_type, unit=target.unit, text=text,
                 external_id=picked.external_id if text else '', **fields)


def fill_in(where, attribute_id, component, targets):
    '''Bring *targets* in the set *where* in line with the item picked there now.

    The answer is read again: it may have changed since the signal, and again
    after the requests.  If the portal (for a publication: the citation
    services) does not answer, what is there stays if it belongs to the picked
    item; otherwise it is replaced by what is known, or cleared.
    '''
    search = Value.objects.filter(**where, attribute_id=attribute_id)
    picked = search.first()
    read = _reader(component, picked) if picked else None
    if read is None:
        with transaction.atomic():
            _clear(where, targets)
        return
    item, complete = read()
    with transaction.atomic():
        if not search.select_for_update().filter(pk=picked.pk, external_id=picked.external_id).exists():
            return
        if not complete and any(_answers(where, target).filter(external_id=picked.external_id).exists()
                                for target in targets.values()):
            return
        if item is not None:
            _write(where, targets, item, picked)
        else:
            _clear(where, targets)


def _fill_in_safely(*args):
    '''Saving the answer itself never fails because of what is filled in.'''
    try:
        fill_in(*args)
    except Exception:
        logger.exception('What belongs to a picked portal item could not be filled in')


@receiver([value_created, value_updated, value_deleted], sender=Value)
def search_answered(sender, instance, **kwargs):  # pylint: disable=unused-argument
    '''Fill in what belongs to the item, when the answer of a search was saved or deleted in the interview.

    After the commit, so no transaction waits for the portal; RDMO reloads the
    page's answers after its own request (the provider's ``refresh``).
    '''
    known = components()
    if not known or instance.snapshot_id or not instance.attribute_id:
        return
    if not Question.objects.filter(attribute_id=instance.attribute_id, optionsets__provider_key__in=known).exists():
        return
    project = instance.project
    if project.catalog is None or catalog_of(project) is not None:
        return
    where = {'project_id': project.pk, 'snapshot': None, 'set_prefix': instance.set_prefix,
             'set_index': instance.set_index}
    for component in known.values():
        if component.fill and component.serves(project):
            for attribute_id, targets, _ in _places(component, project.catalog):
                if attribute_id == instance.attribute_id and targets:
                    transaction.on_commit(partial(_fill_in_safely, where, attribute_id, component, targets))
