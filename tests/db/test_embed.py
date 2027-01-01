'''MaRDMO's search in a template of one's own (MARDMO_COMPONENTS, components/embed.py).

Two templates, both built here: a data management plan as MaRDI's (a search and a
checkbox question with the filled options in a block of every data set tab) and a
software management plan (text questions beside the search).  The portal is replaced
by the answers below.
'''
import copy
from types import SimpleNamespace

import pytest
import requests
from django.contrib.sites.models import Site
from rdmo.domain.models import Attribute
from rdmo.options.models import Option, OptionSet
from rdmo.projects.models import Membership, Project, Value
from rdmo.questions.models import Catalog, Page, Question, QuestionSet, Section

from MaRDMO.checks import COMPONENT_PROVIDER, check_components
from MaRDMO.components import embed
from MaRDMO.core.config import get_items, get_properties
from MaRDMO.providers import ComponentProvider

pytestmark = pytest.mark.django_db

PREFIX = 'https://example.org/terms'
SOURCE = f'{PREFIX}/domain/source'
ITEMS, PROPERTIES = get_items(), get_properties()
FIELDS = ('id', 'label', 'description', 'type')
DMP = {'search': ['algorithm', 'mathematical model', 'research workflow'],
       'fill': {name: (SOURCE, f'{PREFIX}/options/{name}') for name in FIELDS}}
SMP = {'search': ['software'],
       'fill': {'label': f'{PREFIX}/domain/name', 'description': f'{PREFIX}/domain/about',
                'link': f'{PREFIX}/domain/url'}}


def entity(qid, label='', description='', **statements):
    texts = {what: {'en': {'language': 'en', 'value': text}} if text else {}
             for what, text in (('labels', label), ('descriptions', description))}
    claims = {PROPERTIES[prop]: [{'mainsnak': {'snaktype': 'value', 'datavalue': {'value': {'id': ITEMS[name]}}}}]
              for prop, name in statements.items()}
    return {'id': qid, **texts, 'claims': claims}


PORTAL = {
    'Q1': entity('Q1', 'Quicksort', 'sorts a list', **{'instance of': 'algorithm'}),
    'Q2': entity('Q2', 'SIR model', **{'MaRDI profile type': 'MaRDI model profile'}),
    'Q3': entity('Q3', 'GAP', 'computer algebra', **{'MaRDI profile type': 'MaRDI software profile'}),
}


@pytest.fixture
def portal(monkeypatch):
    '''The portal's items; ``portal['down']``: it does not answer.'''
    state = {'down': False, 'asked': [], 'items': copy.deepcopy(PORTAL)}

    def entities_of(source, qids, props, **kwargs):
        state['asked'] += qids
        if state['down']:
            raise requests.exceptions.ConnectionError('down')
        return {qid: state['items'].get(qid, {'id': qid, 'missing': ''}) for qid in qids}
    monkeypatch.setattr(embed, 'entities_of', entities_of)
    return state


def attribute(key):
    return Attribute.objects.get_or_create(uri_prefix=PREFIX, key=key)[0]


def question(parent, key, order, **fields):
    created = Question.objects.create(uri_prefix=PREFIX, uri_path=f'{parent.uri_path}/{key}', attribute=attribute(key),
                                      **fields)
    parent.questions.add(created, through_defaults={'order': order})
    return created


def template(name, provider, block=False, collection=False):
    '''A catalog with one page; with *block*, the questions are in a block of it.'''
    catalog = Catalog.objects.create(uri_prefix=PREFIX, uri_path=name)
    section = Section.objects.create(uri_prefix=PREFIX, uri_path=f'{name}/section')
    page = Page.objects.create(uri_prefix=PREFIX, uri_path=f'{name}/page', is_collection=collection)
    catalog.sections.add(section, through_defaults={'order': 0})
    section.pages.add(page, through_defaults={'order': 0})
    parent = page
    if block:
        parent = QuestionSet.objects.create(uri_prefix=PREFIX, uri_path=f'{name}/block', is_collection=True)
        page.questionsets.add(parent, through_defaults={'order': 0})
    search = question(parent, 'search', 0, widget_type='autocomplete')
    search.optionsets.add(OptionSet.objects.create(uri_prefix=PREFIX, uri_path=f'{name}/portal', provider_key=provider))
    return catalog, parent


@pytest.fixture
def components(settings):
    settings.MARDMO_COMPONENTS = {'DataSource': copy.deepcopy(DMP), 'PortalSoftware': copy.deepcopy(SMP)}
    settings.OPTIONSET_PROVIDERS = {**settings.OPTIONSET_PROVIDERS, 'DataSource': COMPONENT_PROVIDER,
                                    'PortalSoftware': COMPONENT_PROVIDER}
    return settings.MARDMO_COMPONENTS


@pytest.fixture
def dmp(components):
    '''The template with a checkbox question, its own options in another order than the setting's.'''
    catalog, block = template('dmp', 'DataSource', block=True, collection=True)
    options = OptionSet.objects.create(uri_prefix=PREFIX, uri_path='source')
    for order, name in enumerate(['type', 'id', 'label', 'description', 'other']):
        options.options.add(Option.objects.create(uri_prefix=PREFIX, uri_path=name, additional_input='text'),
                            through_defaults={'order': order})
    question(block, 'source', 1, is_collection=True, widget_type='checkbox').optionsets.add(options)
    question(block, 'url', 2)
    return catalog


@pytest.fixture
def smp(components):
    catalog, page = template('smp', 'PortalSoftware')
    for order, (key, value_type) in enumerate([('name', 'text'), ('about', 'text'), ('url', 'url')], start=1):
        question(page, key, order, value_type=value_type)
    return catalog


@pytest.fixture
def interview(client, django_user_model, django_capture_on_commit_callbacks):
    '''Answers as the interview saves them, through RDMO's API.'''
    user = django_user_model.objects.create_user('owner', password='owner')
    client.force_login(user)

    class Interview:
        def start(self, catalog):
            self.project = Project.objects.create(title='test', catalog=catalog, site=Site.objects.get_current())
            Membership.objects.create(project=self.project, user=user, role='owner')
            return self.project

        def _send(self, method, path, data=None):
            with django_capture_on_commit_callbacks(execute=True):
                response = getattr(client, method)(f'/api/v1/projects/projects/{self.project.pk}/values/{path}', data,
                                                   content_type='application/json')
            assert response.status_code in (200, 201, 204), response.content
            return response.json() if response.content else None

        def pick(self, external_id, text='picked', set_prefix='', set_index=0):
            '''Pick an item (or clear the answer with ``''``) in a set.'''
            data = {'attribute': attribute('search').pk, 'set_prefix': set_prefix, 'set_index': set_index,
                    'collection_index': 0, 'text': text, 'external_id': external_id}
            value = self.project.values.filter(snapshot=None, attribute=data['attribute'], set_prefix=set_prefix,
                                               set_index=set_index).first()
            return self._send('put', f'{value.pk}/', data) if value else self._send('post', '', data)

        def delete(self, value):
            self._send('delete', f'{value.pk}/')

        def type(self, key, text, set_prefix='', set_index=0, option=None, external_id=''):
            return Value.objects.create(project=self.project, attribute=attribute(key), set_prefix=set_prefix,
                                        set_index=set_index, text=text, option=option, external_id=external_id)

        def filled(self, set_prefix='', set_index=0, project=None):
            '''``{option or question: text}`` of a set, without the search.'''
            values = (project or self.project).values.filter(snapshot=None, set_prefix=set_prefix, set_index=set_index)
            return {(value.option.uri_path if value.option else value.attribute.key): value.text
                    for value in values.exclude(attribute__key='search')}
    return Interview()


QUICKSORT = {'id': 'Q1', 'label': 'Quicksort', 'description': 'sorts a list', 'type': 'Algorithm'}


# --- Filling in ---------------------------------------------------------------------------------

def test_picking_an_item_fills_the_options_of_its_own_block(dmp, interview, portal):
    interview.start(dmp)
    interview.pick('mardi:Q1', set_prefix='1', set_index=2)
    assert interview.filled('1', 2) == QUICKSORT
    assert interview.filled('1', 0) == interview.filled('0', 2) == interview.filled('', 0) == {}
    assert portal['asked'] == ['Q1']
    # Each option where RDMO's checkbox would put it, and with the ID of the item
    values = interview.project.values.filter(attribute__key='source')
    assert {value.option.uri_path: value.collection_index for value in values} == {
        'type': 0, 'id': 1, 'label': 2, 'description': 3}
    assert {value.external_id for value in values} == {'mardi:Q1'}


def test_the_text_questions_of_a_page(smp, interview, portal):
    interview.start(smp)
    interview.pick('mardi:Q3')
    assert interview.filled() == {'name': 'GAP', 'about': 'computer algebra',
                                  'url': 'https://portal.mardi4nfdi.de/wiki/Item:Q3'}
    assert interview.project.values.get(attribute__key='url').value_type == 'url'


def test_another_item_overwrites_and_what_it_lacks_is_cleared(dmp, interview, portal):
    interview.start(dmp)
    interview.pick('mardi:Q1', set_prefix='0')
    interview.project.values.filter(option__uri_path='label').update(text='edited')
    interview.pick('mardi:Q2', set_prefix='0')
    # By its profile a model; no description
    assert interview.filled('0') == {'id': 'Q2', 'label': 'SIR model', 'type': 'Mathematical Model'}


@pytest.mark.parametrize('by', ['clearing', 'deleting', 'free text'])
def test_without_an_item_the_filled_answers_go_and_the_users_own_stay(dmp, interview, portal, by):
    interview.start(dmp)
    interview.type('source', 'my own', '0', option=Option.objects.get(uri_path='other'))
    interview.type('url', 'https://example.org', '0')
    interview.pick('mardi:Q1', set_prefix='0')
    if by == 'deleting':
        interview.delete(interview.project.values.get(attribute__key='search'))
    else:
        interview.pick('', '' if by == 'clearing' else 'something else', set_prefix='0')
    assert interview.filled('0') == {'other': 'my own', 'url': 'https://example.org'}


def test_a_text_typed_without_an_item_stays_when_the_search_is_cleared(smp, interview, portal):
    interview.start(smp)
    interview.type('name', 'my own program')
    interview.pick('', 'my own program')
    assert interview.filled() == {'name': 'my own program'}


def test_the_portal_is_down(dmp, interview, portal):
    interview.start(dmp)
    interview.pick('mardi:Q1', set_prefix='0')
    portal['down'] = True
    interview.pick('mardi:Q1', set_prefix='0')
    assert interview.filled('0') == QUICKSORT
    interview.pick('mardi:Q2', set_prefix='0')
    assert interview.filled('0') == {}


def test_an_item_the_portal_no_longer_has(dmp, interview, portal):
    interview.start(dmp)
    interview.pick('mardi:Q1', set_prefix='0')
    del portal['items']['Q1']
    interview.pick('mardi:Q1', set_prefix='0')
    assert interview.filled('0') == QUICKSORT


def test_a_mistake_in_filling_in_does_not_fail_the_answer(dmp, interview, monkeypatch, caplog):
    def broken(*args):
        raise RuntimeError('broken')
    monkeypatch.setattr(embed, 'portal_item', broken)
    interview.start(dmp)
    assert interview.pick('mardi:Q1', set_prefix='0')['external_id'] == 'mardi:Q1'
    assert 'could not be filled in' in caplog.text


def test_the_answer_changed_while_the_portal_was_asked(dmp, interview, portal, monkeypatch):
    interview.start(dmp)
    portal_item = embed.portal_item

    def slow(*args):
        interview.project.values.filter(attribute__key='search').update(external_id='mardi:Q2')
        return portal_item(*args)
    monkeypatch.setattr(embed, 'portal_item', slow)
    interview.pick('mardi:Q1', set_prefix='0')
    assert interview.filled('0') == {}


def test_answers_of_mardi_portal_request_are_taken_over(dmp, interview, portal):
    '''It wrote the same options, only the one of the ID with the item's ID.'''
    interview.start(dmp)
    for name, text in QUICKSORT.items():
        interview.type('source', text, '0', option=Option.objects.get(uri_path=name),
                       external_id='mardi:Q1' if name == 'id' else '')
    interview.type('search', 'Quicksort [Algorithm]', '0', external_id='mardi:Q1')
    portal['down'] = True
    interview.pick('mardi:Q1', 'Quicksort [Algorithm]', set_prefix='0')
    assert interview.filled('0') == QUICKSORT
    portal['down'] = False
    interview.pick('mardi:Q2', set_prefix='0')
    assert interview.filled('0') == {'id': 'Q2', 'label': 'SIR model', 'type': 'Mathematical Model'}
    assert interview.project.values.filter(attribute__key='source').count() == 3


# --- Where it does nothing ----------------------------------------------------------------------

def test_the_same_attribute_in_another_template(dmp, interview, portal):
    '''The attribute is answered by hand there: no question with the provider.'''
    other = Catalog.objects.create(uri_prefix=PREFIX, uri_path='other')
    interview.start(other)
    interview.pick('mardi:Q1')
    assert interview.filled() == {} and portal['asked'] == []


def test_only_the_sites_of_the_setting(dmp, components, interview, portal):
    elsewhere = Site.objects.create(domain='other.example.org', name='other')
    components['DataSource']['sites'] = [elsewhere.pk]
    project = interview.start(dmp)
    interview.pick('mardi:Q1', set_prefix='0')
    assert interview.filled('0') == {} and portal['asked'] == []
    assert not embed.components()['DataSource'].serves(project)
    components['DataSource']['sites'] = [project.site_id]
    interview.pick('mardi:Q1', set_prefix='0')
    assert interview.filled('0') == QUICKSORT


def test_a_snapshot_and_a_copied_project_ask_nobody(dmp, interview, portal):
    project = interview.start(dmp)
    interview.pick('mardi:Q1', set_prefix='0')
    portal['asked'].clear()
    snapshot = project.snapshots.create(title='before')
    interview.pick('mardi:Q2', set_prefix='0')
    assert portal['asked'] == ['Q2']
    snapshot.rollback()
    assert interview.filled('0') == QUICKSORT and portal['asked'] == ['Q2']


def test_without_the_setting_nothing_is_looked_up(dmp, interview, settings, django_assert_num_queries):
    project = interview.start(dmp)
    value = interview.type('search', 'x', external_id='mardi:Q1')
    settings.MARDMO_COMPONENTS = {}
    with django_assert_num_queries(0):
        embed.search_answered(sender=Value, instance=value)
    assert project.values.count() == 1


# --- The search ---------------------------------------------------------------------------------

@pytest.fixture
def searched(monkeypatch):
    calls = []

    def search(text, profiles, exclude=None, raise_errors=False):
        calls.append((text, profiles))
        return [{'id': 'mardi:Q1', 'text': 'Quicksort (sorts a list) [mardi]'}]
    monkeypatch.setattr('MaRDMO.components.dropdowns.query_api_per_profile', search)
    monkeypatch.setattr('MaRDMO.components.dropdowns.query_api_per_class',
                        lambda *args, **kwargs: pytest.fail('searched by class'))
    return calls


def test_all_types_are_searched_in_one_request_on_the_portal_only(dmp, interview, searched, client):
    project = interview.start(dmp)
    optionset = OptionSet.objects.get(provider_key='DataSource')
    response = client.get(f'/api/v1/projects/projects/{project.pk}/options/',
                          {'optionset': optionset.pk, 'search': 'Quicksort [Algorithm]'})
    assert [option['id'] for option in response.json()] == ['mardi:Q1']
    assert searched == [('Quicksort', [ITEMS[name] for name in (
        'MaRDI algorithm profile', 'MaRDI model profile', 'MaRDI workflow profile')])]


def test_when_the_search_starts(dmp, components, interview, searched):
    project = interview.start(dmp)
    assert ComponentProvider('DataSource', 'OPTIONSET_PROVIDERS').get_options(project, 'Qu') == []
    assert ComponentProvider('DataSource', 'OPTIONSET_PROVIDERS').get_options(project) == []
    assert searched == []
    # Software has names of one letter
    assert ComponentProvider('PortalSoftware', 'OPTIONSET_PROVIDERS').get_options(project, 'R')


def test_the_page_is_reloaded_only_if_something_is_filled_in(components):
    assert ComponentProvider('DataSource', 'OPTIONSET_PROVIDERS').refresh
    del components['DataSource']['fill']
    assert not ComponentProvider('DataSource', 'OPTIONSET_PROVIDERS').refresh


def test_a_search_that_is_not_switched_on_finds_nothing(dmp, components, interview, searched):
    project = interview.start(dmp)
    components['DataSource']['sites'] = []
    assert ComponentProvider('DataSource', 'OPTIONSET_PROVIDERS').get_options(project, 'Quicksort') == []
    components['DataSource'] = {'search': ['nonsense']}
    assert ComponentProvider('DataSource', 'OPTIONSET_PROVIDERS').get_options(project, 'Quicksort') == []
    assert ComponentProvider('NotInTheSetting', 'OPTIONSET_PROVIDERS').get_options(project, 'Quicksort') == []
    assert searched == []


# --- The check ----------------------------------------------------------------------------------

def warnings():
    return [warning.msg for warning in check_components()]


def test_the_templates_above_are_fine(dmp, smp):
    assert warnings() == []


@pytest.mark.parametrize('entry, expected', [
    (['algorithm'], 'must be a dictionary'),
    ({'search': 'algorithm'}, "'search' must be a list"),
    ({'search': ['publication']}, "unknown item type 'publication'"),
    ({'search': ['algorithm'], 'fil': {}}, "unknown entry 'fil'"),
    ({'search': ['algorithm'], 'fill': ['label']}, "'fill' must be a dictionary"),
    ({'search': ['algorithm'], 'fill': {'doi': SOURCE}}, "unknown field 'doi'"),
    ({'search': ['algorithm'], 'fill': {'label': (SOURCE,)}}, "fill['label'] must be the URI"),
    ({'search': ['algorithm'], 'fill': {'label': SOURCE, 'link': SOURCE}}, 'the same place'),
    ({'search': ['algorithm'], 'sites': 1}, "'sites' must be a list"),
])
def test_a_mistake_in_the_setting(components, entry, expected):
    components['DataSource'] = entry
    [message] = warnings()
    assert message.startswith("MARDMO_COMPONENTS['DataSource']") and expected in message
    assert 'DataSource' not in embed.components() and 'PortalSoftware' in embed.components()


def test_the_setting_and_the_providers_must_match(components, settings, monkeypatch):
    settings.OPTIONSET_PROVIDERS = {'PortalSoftware': COMPONENT_PROVIDER, 'Other': COMPONENT_PROVIDER}
    assert [message.split(':')[0] for message in warnings()] == [
        "MARDMO_COMPONENTS['DataSource'] is not used", "OPTIONSET_PROVIDERS['Other'] finds nothing"]
    # Not by the fixture "settings", which would load the app
    monkeypatch.setattr('MaRDMO.checks.settings', SimpleNamespace(
        MARDMO_COMPONENTS=components, OPTIONSET_PROVIDERS=settings.OPTIONSET_PROVIDERS,
        INSTALLED_APPS=[*settings.INSTALLED_APPS, 'mardi_portal_request']))
    assert 'remove mardi_portal_request' in warnings()[-1]


def one_answer(catalog):
    Question.objects.filter(uri_path='dmp/block/source').update(is_collection=False)


def no_additional_text(catalog):
    Option.objects.filter(uri_path='label').update(additional_input='')


def no_option(catalog):
    Option.objects.filter(uri_path='label').delete()


def on_the_page(catalog):
    source = Question.objects.get(uri_path='dmp/block/source')
    Page.objects.get(uri_path='dmp/page').questions.add(source, through_defaults={'order': 0})
    QuestionSet.objects.get(uri_path='dmp/block').questions.remove(source)


def several_items(catalog):
    Question.objects.filter(uri_path='dmp/block/search').update(is_collection=True)


@pytest.mark.parametrize('change, expected, count, kept', [
    (one_answer, 'takes one answer only', 4, set()),
    (no_additional_text, 'has no additional text', 1, {'id', 'description', 'type'}),
    (no_option, 'does not have the option', 1, {'id', 'description', 'type'}),
    (on_the_page, 'in the same page or block', 4, set()),
    (several_items, 'use a block for each item', 1, set()),
])
def test_what_the_template_cannot_take_is_reported_and_left_out(dmp, interview, portal, change, expected, count, kept):
    change(dmp)
    found = warnings()
    assert len(found) == count and all(expected in message and dmp.uri in message for message in found)
    interview.start(dmp)
    interview.pick('mardi:Q1', set_prefix='0')
    assert set(interview.filled('0')) == kept


def test_text_questions_the_template_cannot_take(smp, components):
    Question.objects.filter(uri_path='smp/page/name').update(is_collection=True)
    components['PortalSoftware']['fill']['link'] = f'{PREFIX}/domain/search'
    found = warnings()
    assert len(found) == 2 and 'takes several answers' in found[0] and 'of the search itself' in found[1]


def test_mardmos_own_catalogs_are_left_alone(components, project, portal, settings):
    '''Even if the setting names a key of MaRDMO's own dropdowns.'''
    settings.MARDMO_COMPONENTS = {'MathematicalModel': {'search': ['mathematical model'], 'fill': {
        'label': f'{PREFIX}/domain/name'}}}
    assert embed.template_problems(Catalog.objects.all()) == []
    model = project('mardmo-model-catalog')
    [search] = {question.attribute for question in Question.objects.filter(
        optionsets__provider_key='MathematicalModel')} or [None]
    value = Value(project=model, attribute=search, external_id='mardi:Q2')
    embed.search_answered(sender=Value, instance=value)
    assert portal['asked'] == []


# --- The type -----------------------------------------------------------------------------------

@pytest.mark.parametrize('search, statements, expected', [
    (['computational task', 'algorithmic task'], {'instance of': 'algorithmic task',
                                                  'MaRDI profile type': 'MaRDI task profile'}, 'Algorithmic Task'),
    (['quantity', 'kind of quantity'], {'instance of': 'kind of quantity'}, 'Kind of Quantity'),
    (['algorithm'], {'instance of': 'software'}, ''),
])
def test_the_type_is_the_class_before_the_profile(search, statements, expected):
    assert embed._type_of(entity('Q9', **statements), search) == expected
