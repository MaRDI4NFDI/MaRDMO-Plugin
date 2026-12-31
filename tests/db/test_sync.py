'''Relations show the current name and description of their item's page (#101).'''
import pytest
from rdmo.domain.models import Attribute
from rdmo.projects.models import Membership

from MaRDMO.core.constants import BASE_URI
from tests.db.conftest import answer, save


@pytest.fixture
def interview(project, client, django_user_model):
    '''A model project with a quantity page (own or portal) and a task relating to it; *edit* saves as the interview.'''
    user = django_user_model.objects.create_user('owner', password='owner')
    client.force_login(user)

    def open_project(identifier='user:aaa', title='alpha (first)'):
        model = project('mardmo-model-catalog')
        Membership.objects.create(project=model, user=user, role='owner')
        save(model, answer('quantity', 'QQK1', set_index=0),
             answer('quantity/id', 'not found' if identifier.startswith('user:') else f'{title} [mardi]',
                    external_id=identifier, set_index=0),
             answer('quantity/name', 'alpha', set_prefix='0'),
             answer('quantity/description', 'first', set_prefix='0'),
             answer('task/quantity-relatant', title, external_id=identifier, set_prefix='0'))

        def edit(path, text, **index):
            value = model.values.get(attribute__uri=f'{BASE_URI}domain/{path}', **index)
            response = client.put(f'/api/v1/projects/projects/{model.pk}/values/{value.pk}/', {
                'attribute': Attribute.objects.get(uri=f'{BASE_URI}domain/{path}').pk,
                'set_prefix': value.set_prefix, 'set_index': value.set_index,
                'collection_index': value.collection_index, 'text': text, 'value_type': 'text',
                'external_id': value.external_id}, content_type='application/json')
            assert response.status_code == 200, response.content
        return model, edit
    return open_project


def text(model, path):
    return model.values.get(attribute__uri=f'{BASE_URI}domain/{path}').text


def test_relations_get_the_new_name(interview):
    model, edit = interview()
    edit('quantity/name', 'reaction rate', set_prefix='0')
    assert text(model, 'task/quantity-relatant') == 'reaction rate (first) [project]'


def test_relations_get_the_new_description(interview):
    model, edit = interview()
    edit('quantity/description', 'rate of a reaction', set_prefix='0')
    assert text(model, 'task/quantity-relatant') == 'alpha (rate of a reaction) [project]'


def test_a_cleared_description_leaves_the_label(interview):
    model, edit = interview()
    edit('quantity/description', '', set_prefix='0')
    assert text(model, 'task/quantity-relatant') == 'alpha [project]'


def test_a_portal_item_keeps_its_tag(interview):
    '''The tag is the ID's (#226): a new name keeps it.'''
    model, edit = interview('mardi:Q1', 'alpha (first) [mardi]')
    edit('quantity/name', 'Alpha', set_prefix='0')
    assert text(model, 'task/quantity-relatant') == 'Alpha (first) [mardi]'


def test_the_pages_own_id_keeps_its_text(interview):
    '''For an own item it says "not found" until the ID dropdown shows labels (#119).'''
    model, edit = interview()
    edit('quantity/name', 'reaction rate', set_prefix='0')
    assert text(model, 'quantity/id') == 'not found'


def test_a_cleared_name_changes_nothing(interview):
    model, edit = interview()
    edit('quantity/name', '', set_prefix='0')
    assert text(model, 'task/quantity-relatant') == 'alpha (first)'


def test_the_relation_keeps_its_time_so_an_open_interview_can_save_it(interview):
    model, edit = interview()
    before = model.values.get(attribute__uri=f'{BASE_URI}domain/task/quantity-relatant').updated
    edit('quantity/name', 'reaction rate', set_prefix='0')
    assert model.values.get(attribute__uri=f'{BASE_URI}domain/task/quantity-relatant').updated == before


def test_another_project_is_not_touched(interview):
    model, edit = interview()
    other, _ = interview()
    edit('quantity/name', 'reaction rate', set_prefix='0')
    assert text(other, 'task/quantity-relatant') == 'alpha (first)'


def test_a_publication_on_its_own_tab(interview):
    '''A publication's name is an answer of its tab (set index), not of a set prefix.

    No question refers to publications yet; any answer with its ID is synced.
    '''
    model, edit = interview()
    save(model, answer('publication', 'P1', set_index=0),
         answer('publication/id', 'not found', external_id='user:paper', set_index=0),
         answer('publication/name', 'A paper', set_index=0),
         answer('publication/description', 'scientific article', set_index=0),
         answer('task/quantity-relatant', 'A paper (scientific article)', external_id='user:paper',
                set_prefix='1'))
    edit('publication/name', 'The paper', set_index=0, set_prefix='')
    assert model.values.get(external_id='user:paper', set_prefix='1').text == 'The paper (scientific article) [project]'


def test_a_software_given_as_programming_language_follows_its_tab(project):
    '''A programming language, CPU, instrument or method is chosen as an item itself, but on another page it is a link.'''
    from MaRDMO.project.identity import sync_text
    model = project('mardmo-algorithm-catalog')
    save(model, answer('software/id', 'Python (language) [mardi]', external_id='mardi:Q458', set_index=0),
         answer('software/name', 'Python', set_prefix='0'), answer('software/description', 'language', set_prefix='0'),
         answer('software/id', 'NumPy [mardi]', external_id='mardi:Q311', set_index=1),
         answer('software/programming-language-relatant', 'Python (language) [mardi]', external_id='mardi:Q458',
                set_prefix='1'))
    description = model.values.get(attribute__uri=f'{BASE_URI}domain/software/description')
    model.values.filter(pk=description.pk).update(text='general-purpose language')
    sync_text(description)
    assert text(model, 'software/programming-language-relatant') == 'Python (general-purpose language) [mardi]'
    assert model.values.get(attribute__uri=f'{BASE_URI}domain/software/id', set_index=0).text == \
        'Python (language) [mardi]'


def test_the_sync_is_one_read_and_one_write(project, django_assert_num_queries):
    '''However many answers refer to the item (#105): no query per answer, no signals.'''
    from MaRDMO.project.identity import id_attributes, sync_text
    model = project('mardmo-model-catalog')
    save(model, answer('quantity/id', 'new item', external_id='user:aaa', set_index=0),
         answer('quantity/name', 'reaction rate', set_prefix='0'),
         *[answer('task/quantity-relatant', 'alpha', external_id='user:aaa', set_prefix=str(index))
           for index in range(20)])
    id_attributes()
    # The router has the attribute of the saved answer already
    name = model.values.select_related('attribute').get(attribute__uri=f'{BASE_URI}domain/quantity/name')
    with django_assert_num_queries(2):
        sync_text(name)
    assert set(model.values.filter(attribute__uri=f'{BASE_URI}domain/task/quantity-relatant')
               .values_list('text', flat=True)) == {'reaction rate [project]'}
