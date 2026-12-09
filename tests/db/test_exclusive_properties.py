'''Properties that exclude each other (linear and not linear, …) cannot both be selected for one item.

``model.validators.validate_properties``, run before a value is saved
(``mardmo_router_pre_save``): the interview's request is refused with the
reason, as the interview saves an answer through RDMO's value API.
'''
import pytest
from rdmo.domain.models import Attribute
from rdmo.options.models import Option
from rdmo.projects.models import Membership

from MaRDMO.core.constants import BASE_URI
from MaRDMO.core.properties import get_mathmoddb


@pytest.fixture
def interview(project, client, django_user_model):
    '''Save a property of a page of the model catalog as the interview does; return the response.'''
    model = project('mardmo-model-catalog')
    user = django_user_model.objects.create_user('owner', password='owner')
    Membership.objects.create(project=model, user=user, role='owner')
    client.force_login(user)

    def save(section, key, set_prefix='0', collection_index=0, value=None):
        attribute = Attribute.objects.get(uri=f'{BASE_URI}domain/{section}/properties')
        option = Option.objects.get(uri=get_mathmoddb().get(key=key)['url'])
        data = {'attribute': attribute.pk, 'set_prefix': set_prefix, 'set_index': 0,
                'collection_index': collection_index, 'option': option.pk, 'value_type': 'option'}
        if value is None:
            return client.post(f'/api/v1/projects/projects/{model.pk}/values/', data,
                               content_type='application/json')
        return client.put(f'/api/v1/projects/projects/{model.pk}/values/{value}/', data,
                          content_type='application/json')

    save.model = model
    return save


@pytest.mark.parametrize('section, first, second', [
    ('model', 'is_linear', 'is_not_linear'),
    ('formulation', 'is_ordinary_differential_equation', 'is_partial_differential_equation'),
    ('quantity', 'is_dimensionless', 'is_dimensional'),
    ('task', 'is_time_continuous', 'is_time_discrete'),
])
def test_the_second_of_two_exclusive_properties_is_refused(interview, section, first, second):
    assert interview(section, first).status_code == 201
    response = interview(section, second, collection_index=1)
    assert response.status_code == 400
    message = response.json()['text'][0]
    assert 'Inconsistent properties' in message and 'cannot both be selected' in message
    assert interview.model.values.filter(attribute__uri=f'{BASE_URI}domain/{section}/properties').count() == 1


def test_properties_that_go_together_are_kept(interview):
    assert interview('model', 'is_linear').status_code == 201
    assert interview('model', 'is_deterministic', collection_index=1).status_code == 201


def test_the_same_properties_of_two_items_are_independent(interview):
    '''Each page has its own properties (its ``set_prefix``).'''
    assert interview('model', 'is_linear', set_prefix='0').status_code == 201
    assert interview('model', 'is_not_linear', set_prefix='1').status_code == 201


def test_a_property_can_be_changed_into_its_opposite(interview):
    '''The answer being changed does not count against its own new option.'''
    first = interview('model', 'is_linear')
    response = interview('model', 'is_not_linear', value=first.json()['id'])
    assert response.status_code == 200
    assert interview.model.values.get(pk=first.json()['id']).option.uri == get_mathmoddb().get(key='is_not_linear')['url']


def test_an_answer_without_option_is_not_checked(interview, client):
    assert interview('model', 'is_linear').status_code == 201
    attribute = Attribute.objects.get(uri=f'{BASE_URI}domain/model/properties')
    response = client.post(f'/api/v1/projects/projects/{interview.model.pk}/values/', {
        'attribute': attribute.pk, 'set_prefix': '0', 'set_index': 0, 'collection_index': 1,
        'text': 'not linear', 'value_type': 'text'}, content_type='application/json')
    assert response.status_code == 201
