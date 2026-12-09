'''Additions to documentations selected again (#242, step 3b).

What a user adds to items loaded from the portal: new pages, relations
between existing items, aliases, written as the interview stores them
(:func:`put`).  Each catalog's additions return what the export must post
for them, by name: the new items ``(label, description)``, the statements
``(subject, property, object, qualifiers)`` and the aliases
``(subject, alias)``, where items are named by their labels and properties
by MaRDMO's names (``MaRDMO/data/properties.json``).

The pages are found by their names (:func:`find`), not by their place,
which the fill-in decides.
'''
import json
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
from uuid import uuid4

from django.db.models import Max
from rdmo.projects.models import Value

from MaRDMO.components.publication import handlers
from MaRDMO.core.constants import BASE_URI
from tests.db.conftest import answer, save


@dataclass
class Page:
    '''A page of a section: its index, the ID of its item and its text as a relatant.'''
    section: str
    index: int
    external_id: str
    name: str
    description: str

    @property
    def relatant(self):
        '''The answer of a relatant field that selects the page's item.'''
        return {'text': f'{self.name} ({self.description})', 'external_id': self.external_id}


def values(project, path, **fields):
    return Value.objects.filter(project=project, attribute__uri=f'{BASE_URI}domain/{path}', **fields)


def put(project, path, text='', option=None, external_id='', set_prefix='', set_index=0, collection_index=0):
    '''Save one answer, as the interview does.'''
    save(project, answer(path, text, option, external_id=external_id, set_prefix=set_prefix, set_index=set_index,
                         collection_index=collection_index))


def following(project, path, field='set_index', **fields):
    '''The index after the last answer of *path* (``set_index`` or ``collection_index``).'''
    last = values(project, path, **fields).aggregate(last=Max(field))['last']
    return 0 if last is None else last + 1


def find(project, section, name):
    '''The page of *section* named *name*.'''
    named = values(project, f'{section}/name', text=name).first()
    assert named, f'no {section} page named {name!r}'
    index = int(named.set_prefix)
    identifier = values(project, f'{section}/id', set_prefix='', set_index=index).get()
    description = values(project, f'{section}/description', set_prefix=str(index)).first()
    return Page(section, index, identifier.external_id, name, description.text if description else '')


@dataclass
class Chosen:
    '''An item chosen in a field without a page of its own (e.g. an academic discipline of a process step).'''
    text: str
    external_id: str

    @property
    def relatant(self):
        return {'text': self.text, 'external_id': self.external_id}


def chosen(project, path, label):
    '''The item *label* as an answer of *path* has it already.'''
    value = values(project, path, text__startswith=f'{label} (').exclude(external_id='').first()
    assert value, f'{label!r} is no answer of {path}'
    return Chosen(value.text, value.external_id)


def page(project, section, name, description, tab):
    '''A new page of *section* for a new item.'''
    index = following(project, section, set_prefix='')
    external_id = f'user:{uuid4()}'
    put(project, section, f'{tab}', set_index=index)
    put(project, f'{section}/id', 'new item', external_id=external_id, set_index=index)
    put(project, f'{section}/name', name, set_prefix=str(index))
    put(project, f'{section}/description', description, set_prefix=str(index))
    return Page(section, index, external_id, name, description)


def publication(project, doi, tab):
    '''A new publication selected by its DOI, its citation looked up (in the test's thread, not in the background).'''
    index = following(project, 'publication', set_prefix='')
    external_id = f'user:{uuid4()}'
    put(project, 'publication', tab, set_index=index)
    put(project, 'publication/id', f'doi:{doi}', external_id=external_id, set_index=index)
    with mock.patch.object(handlers.transaction, 'on_commit', lambda callback, *args, **kwargs: callback()), \
            mock.patch.object(handlers, 'start_lookup', handlers.lookup_publication), \
            mock.patch.object(handlers, 'connection', SimpleNamespace(close=lambda: None)):
        handlers.Information().new_publication(project, index, external_id, ('doi', doi))
    name = values(project, 'publication/name', set_index=index).first()
    assert name, f'no citation found for {doi}'
    description = values(project, 'publication/description', set_index=index).first()
    return Page('publication', index, external_id, name.text, description.text if description else '')


def relate(project, of, relation, option, relatant, to, prefix=None):
    '''A relation of the page *of* (``<section>/<relation>``, option *option*) to the page *to*.'''
    set_prefix = str(of.index) if prefix is None else prefix
    index = following(project, f'{of.section}/{relatant}', set_prefix=set_prefix)
    put(project, f'{of.section}/{relation}', option=option, set_prefix=set_prefix, set_index=index)
    put(project, f'{of.section}/{relatant}', set_prefix=set_prefix, set_index=index, **to.relatant)
    return index


def add_to(project, of, relatant, to, set_index=0):
    '''One more item *to* in the collection *relatant* of the page *of* (of its set *set_index*).'''
    index = following(project, f'{of.section}/{relatant}', 'collection_index', set_prefix=str(of.index),
                      set_index=set_index)
    put(project, f'{of.section}/{relatant}', set_prefix=str(of.index), set_index=set_index, collection_index=index,
        **to.relatant)


def alias(project, of, text):
    index = following(project, f'{of.section}/alias', 'collection_index', set_prefix=str(of.index))
    put(project, f'{of.section}/alias', text, set_prefix=str(of.index), collection_index=index)


# --- The additions of each catalog

ADDED = 'MaRDMO addition'
SNAPSHOT = Path(__file__).parents[1] / 'data' / 'local_wikibase' / 'vocabulary.json'


def vocabulary(name):
    '''The label of MaRDMO's item *name* (``MaRDMO/data/items.json``), as the local Wikibase has it.'''
    return json.loads(SNAPSHOT.read_text(encoding='utf-8'))['items'][name]['label']


def model(project):
    '''Model A: an alias, a new governing equation with a new quantity, approximates model B assuming formula C and
    specializes model C; quantity A is approximated by the new quantity, assuming the new formula.'''
    model_a = find(project, 'model', 'MaRDMO synthetic mathematical model A')
    model_b = find(project, 'model', 'MaRDMO synthetic mathematical model B')
    model_c = find(project, 'model', 'MaRDMO synthetic mathematical model C')
    formula_c = find(project, 'formulation', 'MaRDMO synthetic formula C')
    quantity_a = find(project, 'quantity', 'MaRDMO synthetic quantity A')
    quantity = page(project, 'quantity', f'{ADDED} quantity', 'quantity added to a model selected again', 'Q+')
    put(project, 'quantity/is-quantity-or-quantity-kind', option='mathmoddb/quantity', set_index=quantity.index)
    formula = page(project, 'formulation', f'{ADDED} formula', 'formula added to a model selected again', 'F+')
    put(project, 'formulation/formula', r'\Delta p = 0', set_prefix=f'{formula.index}|0')
    put(project, 'formulation/element/symbol', 'p', set_prefix=f'{formula.index}|0|0')
    put(project, 'formulation/element/quantity', set_prefix=f'{formula.index}|0|0', **quantity.relatant)
    relate(project, model_a, 'formulation-relation', 'mathmoddb/contains-governing-equation', 'formulation-relatant',
           formula, prefix=f'{model_a.index}|0')
    # An approximation needs its assumption (#283), on a page loaded from the portal as well
    approximates = relate(project, model_a, 'model-relation', 'mathmoddb/approximates', 'model-relatant', model_b)
    add_to(project, model_a, 'model-assumption', formula_c, approximates)
    # A specialization may go without
    relate(project, model_a, 'model-relation', 'mathmoddb/specializes', 'model-relatant', model_c)
    approximated = relate(project, quantity_a, 'quantity-to-quantity/relation', 'mathmoddb/approximated-by',
                          'quantity-to-quantity/relatant', quantity)
    add_to(project, quantity_a, 'quantity-to-quantity/assumption', formula, approximated)
    alias(project, model_a, f'{ADDED} model alias')
    return {
        'items': [(quantity.name, quantity.description), (formula.name, formula.description)],
        'statements': [
            (formula.name, 'defining formula', r'\Delta p = 0', ()),
            (formula.name, 'in defining formula', 'p', (('symbol represents', quantity.name),)),
            (model_a.name, 'contains', formula.name, (('object has role', vocabulary('governing equation')),)),
            # Approximating and specializing are stated on the approximated and the general model
            (model_b.name, 'approximated by', model_a.name, (('assumes', formula_c.name),)),
            (model_c.name, 'specialized by', model_a.name, ()),
            (quantity_a.name, 'approximated by', quantity.name, (('assumes', formula.name),)),
        ],
        'aliases': [(model_a.name, f'{ADDED} model alias')],
    }


def model_basics(project):
    '''The smallest case: model C similar to the Black–Scholes model.'''
    model_c = find(project, 'model', 'MaRDMO synthetic mathematical model C')
    black_scholes = find(project, 'model', 'Black–Scholes model')
    relate(project, model_c, 'model-relation', 'mathmoddb/similar-to', 'model-relatant', black_scholes)
    return {'items': [], 'statements': [(model_c.name, 'similar to', black_scholes.name, ())], 'aliases': []}


def algorithm(project):
    '''Algorithm A solves a new algorithmic task and is implemented by new software.'''
    algorithm_a = find(project, 'algorithm', 'MaRDMO synthetic algorithm A')
    task = page(project, 'problem', f'{ADDED} algorithmic task', 'algorithmic task added to an algorithm selected again',
                'AT+')
    software = page(project, 'software', f'{ADDED} software', 'software added to an algorithm selected again', 'S+')
    # Software needs a reference (the slot of "described at URL")
    url = 'https://www.mardi4nfdi.de/mardmo-addition-software'
    put(project, 'software/reference', url, option='described-at-url', set_prefix=str(software.index),
        collection_index=2)
    add_to(project, algorithm_a, 'problem-relatant', task)
    add_to(project, algorithm_a, 'software-relatant', software)
    return {
        'items': [(task.name, task.description), (software.name, software.description)],
        'statements': [
            (task.name, 'solved by', algorithm_a.name, ()),
            (software.name, 'described at URL', url, ()),
            (algorithm_a.name, 'implemented by', software.name, ()),
        ],
        'aliases': [],
    }


# A new publication, selected by its DOI: MTGeophysics.jl (JOSS), neither on Wikidata nor on the
# portal; its author is on Wikidata (found by the ORCID iD)
PAPER = '10.21105/joss.10921'
TITLE = 'MTGeophysics.jl: A software repository for magnetotelluric research and applications'
AUTHOR = 'Pankaj K Mishra'


def workflow(project):
    '''Workflow A has a new process step of its existing items, and a new publication documents it.'''
    workflow_a = find(project, 'workflow', 'MaRDMO synthetic workflow A')
    algorithm_a = find(project, 'algorithm', 'MaRDMO synthetic algorithm A')
    software_a = find(project, 'software', 'MaRDMO synthetic software A')
    hardware_a = find(project, 'hardware', 'MaRDMO synthetic hardware A')
    data_a = find(project, 'dataset', 'MaRDMO synthetic data set A')
    data_b = find(project, 'dataset', 'MaRDMO synthetic data set B')
    step = page(project, 'processstep', f'{ADDED} process step', 'process step added to a workflow selected again',
                'PS+')
    put(project, 'processstep/field-relatant', set_prefix=str(step.index),
        **chosen(project, 'processstep/field-relatant', 'epidemiology').relatant)
    put(project, 'processstep/input-data-set-relatant', set_prefix=str(step.index), **data_a.relatant)
    put(project, 'processstep/output-data-set-relatant', set_prefix=str(step.index), **data_b.relatant)
    # The algorithm path: the algorithm, its software (and where it is documented), the hardware
    path = f'{step.index}|0'
    put(project, 'processstep/algorithm-relatant', set_prefix=path, **algorithm_a.relatant)
    put(project, 'processstep/software-relatant', set_prefix=path, **software_a.relatant)
    put(project, 'processstep/software-documentation', 'https://www.mardi4nfdi.de/', option='url', set_prefix=path,
        collection_index=1)
    put(project, 'processstep/hardware-relatant', set_prefix=path, **hardware_a.relatant)
    add_to(project, workflow_a, 'step-relatant', step)
    paper = publication(project, PAPER, 'P+')
    relate(project, paper, 'remaining-workflow-entity-relation', 'mardmo/documents',
           'remaining-workflow-entity-relatant', workflow_a)
    return {
        'items': [(step.name, step.description), (TITLE, f'scientific article (doi: {PAPER})'),
                  (AUTHOR, 'researcher')],
        'statements': [
            (step.name, 'field of work', 'epidemiology', ()),
            (step.name, 'input data set', data_a.name, ()),
            (step.name, 'output data set', data_b.name, ()),
            (step.name, 'uses', algorithm_a.name, (('URL', 'https://www.mardi4nfdi.de/'),
                                                   ('platform', hardware_a.name), ('platform', software_a.name))),
            (workflow_a.name, 'contains', step.name, ()),
            (workflow_a.name, 'described by source', TITLE, (('object has role', vocabulary('documentation')),)),
            (TITLE, 'DOI', PAPER.upper(), ()),
            (TITLE, 'title', {'text': TITLE, 'language': 'en'}, ()),
            (TITLE, 'author', AUTHOR, ()),
            (TITLE, 'published in', 'Journal of Open Source Software', ()),
            (TITLE, 'publication date', {'time': '+2026-11-13T00:00:00Z', 'precision': 11,
                                         'calendarmodel': 'http://www.wikidata.org/entity/Q1985727'}, ()),
            (TITLE, 'volume', '11', ()),
            (TITLE, 'issue', '127', ()),
            (TITLE, 'page(s)', '10921', ()),
            (AUTHOR, 'ORCID iD', '0000-0003-4907-4724', ()),
            (AUTHOR, 'Wikidata QID', 'Q60696173', ()),
        ],
        'aliases': [],
    }


def publications(project):
    '''The publication documentation's models are the portal's: an alias of the SIS model.'''
    sis = find(project, 'model', 'susceptible infectious susceptible model')
    alias(project, sis, f'{ADDED} SIS model alias')
    return {'items': [], 'statements': [], 'aliases': [(sis.name, f'{ADDED} SIS model alias')]}


def publications_wide(project):
    '''The wide publication documentation's models are the portal's: an alias of the logistic equation.'''
    logistic = find(project, 'model', 'logistic equation')
    alias(project, logistic, f'{ADDED} logistic equation alias')
    return {'items': [], 'statements': [], 'aliases': [(logistic.name, f'{ADDED} logistic equation alias')]}


def large_model(project):
    '''The large documentations are about size: an alias each on the first and the last model.'''
    expected = {'items': [], 'statements': [], 'aliases': []}
    for number in (1, 50):
        model = find(project, 'model', f'MaRDMO large mathematical model {number}')
        alias(project, model, f'{ADDED} large model {number} alias')
        expected['aliases'].append((model.name, f'{ADDED} large model {number} alias'))
    return expected


def aliases(*pairs):
    '''Additions of a documentation of a paper: for each ``(model, alias)`` of *pairs*, the alias of the model.'''
    def additions(project):
        expected = {'items': [], 'statements': [], 'aliases': []}
        for name, text in pairs:
            alias(project, find(project, 'model', name), text)
            expected['aliases'].append((name, text))
        return expected
    return additions


def tsoularis(project):
    '''The growth models: the generic model is similar to Blumberg's (both logistic-type with exponents), and
    Smith's model is also known as the food-limited growth model.'''
    generic = find(project, 'model', 'generic growth model')
    blumberg = find(project, 'model', 'Blumberg growth model')
    smith = find(project, 'model', 'Smith growth model')
    relate(project, generic, 'model-relation', 'mathmoddb/similar-to', 'model-relatant', blumberg)
    alias(project, smith, 'food-limited growth model')
    return {'items': [], 'statements': [(generic.name, 'similar to', blumberg.name, ())],
            'aliases': [(smith.name, 'food-limited growth model')]}


def large_relations(section, kind, key, other_section, other_kind, property_name, pairs):
    '''Additions of a large documentation of a catalog without aliases: for each ``(number, other)``
    of *pairs*, the main item *number* gets the existing item *other* in its field *key*.'''
    def additions(project):
        expected = {'items': [], 'statements': [], 'aliases': []}
        for number, other in pairs:
            main = find(project, section, f'MaRDMO large {kind} {number}')
            relatant = find(project, other_section, f'MaRDMO large {other_kind} {other}')
            add_to(project, main, key, relatant)
            expected['statements'].append((main.name, property_name, relatant.name, ()))
        return expected
    return additions


ADDITIONS = {'synthetic_model': model, 'synthetic_model_basics': model_basics, 'synthetic_algorithm': algorithm,
             'synthetic_workflow': workflow, 'synthetic_publications': publications,
             'synthetic_publications_wide': publications_wide,
             'synthetic_large_model': large_model,
             # Algorithms 1 and 50 (implemented by software 1 and 5) get software 3 and 7
             'synthetic_large_algorithm': large_relations('algorithm', 'algorithm', 'software-relatant', 'software',
                                                          'software', 'implemented by', ((1, 3), (50, 7))),
             # Workflows 1 and 50 (with steps 1, 2 and 50, 1) get steps 10 and 25
             'synthetic_large_workflow': large_relations('workflow', 'workflow', 'step-relatant', 'processstep',
                                                         'process step', 'contains', ((1, 10), (50, 25))),
             # The documentations of papers (tests/data/projects): what a reader of the paper adds
             'chattopadhyay_1997': aliases(('predator-prey with disease in prey model',
                                            'eco-epidemiological predator-prey model')),
             'chowdhury_2020': aliases(('glucose-hormone dynamics in blood and digestive system model',
                                        'glucose-hormone oscillator model')),
             'mendez_2022': aliases(('stochastic temperature–CO2 energy balance model',
                                     'stochastic Budyko–Sellers model')),
             'tsoularis_2001': tsoularis,
             'white_2006': aliases(('opiate-using career ODE model', 'heroin epidemic model'))}


def in_order(expected):
    '''*expected* sorted as :func:`named` sorts.'''
    return {'items': sorted(expected['items']), 'statements': sorted(expected['statements'], key=repr),
            'aliases': sorted(expected['aliases'])}


# --- What the export posts, by name

# The markers of a new item (its class, profile, community): the round trip checks them already
MARKERS = {'instance of', 'MaRDI profile type', 'community'}


def named(payload, label_of, property_name):
    '''What the upload would post for *payload*, by name (as the additions return it).

    New items ``(label, description)``; statements to post, those of new
    items without their markers included, ``(subject, property, object,
    qualifiers)``; aliases to post ``(subject, alias)``.  Items of the payload
    are named by their labels, other IDs by *label_of*, properties by
    *property_name*.
    '''
    labels = {key: entry.get('label') for key, entry in payload.items() if key.startswith('Item')}
    new = {key: entry for key, entry in payload.items() if key.startswith('Item') and not entry.get('id')}

    def name(content):
        '''The label of the item *content* (an item of the payload or an ID).'''
        return labels[content] if content in labels else label_of(content)

    def subject(url):
        return name(url.split('/entities/items/', 1)[-1].split('/', 1)[0])

    def value(data):
        '''The value of a statement or qualifier *data*: an item by its label, anything else as it is.'''
        content = data['value'].get('content')
        return name(content) if data['property'].get('data_type') == 'wikibase-item' else content

    def statement(about, data):
        qualifiers = tuple(sorted((property_name(qualifier['property']['id']), value(qualifier))
                                  for qualifier in data.get('qualifiers') or []))
        return (about, property_name(data['property']['id']), value(data), qualifiers)

    statements = [statement(subject(entry['url']), entry['payload']['statement'])
                  for key, entry in payload.items()
                  if key.startswith('RELATION') and entry.get('exists') != 'true']
    statements += [statement(entry['label'], data)
                   for entry in new.values()
                   for data in (entry['payload']['item'].get('statements') or {}).values() for data in data
                   if property_name(data['property']['id']) not in MARKERS]
    return {
        'items': sorted((entry.get('label'), entry.get('description')) for entry in new.values()),
        'statements': sorted(statements, key=repr),
        'aliases': sorted((subject(entry['url']), text) for key, entry in payload.items()
                          if key.startswith('ALIAS') and entry.get('exists') != 'true'
                          for text in entry['payload']['aliases']),
    }
