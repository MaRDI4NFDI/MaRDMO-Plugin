'''What MaRDMO loaded from the MaRDI Portal is greyed out in RDMO's questionnaire (#241).

The SI model selected (tests/db/test_baseline.py): its loaded answers carry
RDMO's ``disabled``, so RDMO shows them read-only; a refused change
(tests/db/test_protection.py) never starts in the questionnaire.
'''
from playwright.sync_api import expect
from rdmo.projects.models import Membership
from rdmo.questions.models import Page

from MaRDMO.core.constants import BASE_URI
from tests.db.conftest import portal  # noqa: F401 (the recordings)
from tests.db.test_baseline import selected


def test_the_loaded_answers_are_read_only_in_the_questionnaire(project, portal, interview_as, django_user_model):  # noqa: F811
    documentation = selected(project, portal, 'si_model')
    user = django_user_model.objects.create_user('owner', password='owner')
    Membership.objects.create(project=documentation, user=user, role='owner')
    page = Page.objects.filter(attribute__uri=f'{BASE_URI}domain/model',
                               sections__catalogs=documentation.catalog).first()
    browser = interview_as(user)
    # The options of the page's providers (searches of the portal, not recorded) are not needed here
    browser.route('**/options/**', lambda route: route.fulfill(status=200, content_type='application/json',
                                                                body='[]'))
    browser.goto(f'/projects/{documentation.pk}/questionnaire/{page.pk}/')
    description = browser.locator('.project-questionnaire-question', has=browser.locator(
        '.project-questionnaire-question-text', has_text='Short Description')).first
    field = description.locator('.project-questionnaire-input input, .project-questionnaire-input textarea').first
    expect(field).to_be_disabled(timeout=30_000)
    loaded = documentation.values.get(attribute__uri=f'{BASE_URI}domain/model/description', set_prefix='0')
    expect(field).to_have_value(loaded.text, timeout=5_000)
