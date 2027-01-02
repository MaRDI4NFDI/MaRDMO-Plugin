'''The questionnaire asks a quantity for its QUDT constant ID, a quantity kind for its quantity kind ID (#440).'''
from playwright.sync_api import expect
from rdmo.projects.models import Membership
from rdmo.questions.models import Page

from MaRDMO.core.constants import BASE_URI
from tests.browser.conftest import screenshot
from tests.db.conftest import answer, save
from tests.db.test_approximation_assumptions import own_page


def test_the_question_of_the_kind_is_shown_also_after_switching(project, interview_as, django_user_model):
    documentation = project('mardmo-model-catalog')
    save(documentation, *own_page('quantity', 0, 'user:a', 'alpha'),
         answer('quantity/is-quantity-or-quantity-kind', option='mathmoddb/quantity-kind', set_index=0),
         answer('quantity/reference-quantity-kind', 'Mass', option='mathmoddb/qudt-quantitykind-id', set_prefix='0'))
    user = django_user_model.objects.create_user('owner', password='owner')
    Membership.objects.create(project=documentation, user=user, role='owner')
    page = Page.objects.filter(attribute__uri=f'{BASE_URI}domain/quantity',
                               sections__catalogs=documentation.catalog).first()
    browser = interview_as(user)
    # The searches of the portal are not needed here
    browser.route('**/projects/*/options/**', lambda route: route.fulfill(
        status=200, content_type='application/json', body='[]'))
    browser.goto(f'/projects/{documentation.pk}/questionnaire/{page.pk}/')
    kind, constant = (browser.get_by_text(f'QUDT {name} ID', exact=True) for name in ('quantity kind', 'constant'))
    expect(kind).to_be_visible(timeout=30_000)
    expect(constant).to_have_count(0)
    screenshot(browser, 'quantity-kind-reference', full_page=True)

    question = browser.locator('.project-questionnaire-question', has=browser.get_by_text('Quantity or quantity kind?'))
    question.locator('input[type=radio]:not(:checked)').check()
    expect(constant).to_be_visible(timeout=30_000)
    expect(kind).to_have_count(0)
    screenshot(browser, 'quantity-reference', full_page=True)
    assert not documentation.values.filter(attribute__uri__endswith='/quantity/reference-quantity-kind').exists()
