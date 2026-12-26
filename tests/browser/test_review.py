'''The review of imported answers in RDMO 3's questionnaire (MaRDMO/js/review.js, #361).

A tab with answers imported from a source shows a bar below the tab bar
("I checked this tab"), a "Source" button beside the questions with such
answers, a mark at inferred answers, and a dot at the tab in RDMO's tab bar.
Confirming and undoing go to MaRDMO's view; a changed answer drops out.
'''
import pytest
from rdmo.projects.models import Membership
from rdmo.questions.models import Page

from MaRDMO.core.constants import BASE_URI
from MaRDMO.project.provenance import provenance_of
from tests.browser import test_dropdown
from tests.browser.conftest import screenshot
from tests.db.test_provenance_record import written

BAR = '.mardmo-review-bar'
SOURCE = '.mardmo-review-source'
BOX = '.mardmo-review-box'
INFERRED = '.mardmo-review-inferred'
DOT = '.project-questionnaire-page .sticky-top .nav-link[data-mardmo-review="pending"]'

# A model documentation without imported answers
interview = test_dropdown.interview


@pytest.fixture
def imported(project, django_user_model):
    '''A model documentation imported with a provenance block, its owner, and the URL of its model page.'''
    documentation, __ = written(project)
    user = django_user_model.objects.create_user('owner', password='owner')
    Membership.objects.create(project=documentation, user=user, role='owner')
    page = Page.objects.filter(attribute__uri=f'{BASE_URI}domain/model',
                               sections__catalogs=documentation.catalog).first()
    return documentation, user, f'/projects/{documentation.pk}/questionnaire/{page.pk}/'


def test_a_tab_with_imported_answers_is_checked_and_confirmed(imported, interview_as):
    documentation, user, url = imported
    page = interview_as(user)
    page.goto(url)
    bar = page.locator(BAR)
    bar.wait_for(timeout=30000)
    assert 'alert-warning' in bar.get_attribute('class')
    assert '(stated: 1, inferred: 1)' in bar.inner_text()
    # One badge per claim: the name (stated), and the inferred relation on the first question of its row
    assert page.locator(SOURCE).count() == 2
    assert page.locator(SOURCE).nth(0).inner_text().strip() == 'stated'
    assert page.locator(SOURCE).nth(1).inner_text().strip() == 'inferred'
    assert 'mardmo-review-badge--inferred' in page.locator(SOURCE).nth(1).get_attribute('class')
    # The inferred relation is marked along its block row, not at each of its questions
    assert page.locator(INFERRED).count() == 1
    assert 'project-questionnaire-block' in page.locator(INFERRED).get_attribute('class')
    assert page.locator(DOT).count() == 1

    page.locator(SOURCE).first.click()
    box = page.locator(f'{BOX}:not([hidden])')
    assert 'Stated in the source' in box.inner_text() and 'the logistic model' in box.inner_text()
    assert 'page 1, Section 2' in box.inner_text()
    screenshot(page.locator('.project-questionnaire-page'), 'review-pending')

    bar.locator('button').click()
    page.wait_for_selector(f'{BAR}.alert-success', timeout=10000)
    assert 'Checked by owner' in page.locator(BAR).inner_text()
    assert provenance_of(documentation, 'model', 0).confirmed['user'] == 'owner'
    # Confirmed: no marks, no dot; the sources stay
    assert page.locator(INFERRED).count() == 0 and page.locator(DOT).count() == 0
    assert page.locator(SOURCE).count() == 2
    assert page.locator('.mardmo-review-badge--confirmed').count() == 2
    screenshot(page.locator(BAR), 'review-confirmed')

    page.locator(BAR).locator('button').click()
    page.wait_for_selector(f'{BAR}.alert-warning', timeout=10000)
    assert provenance_of(documentation, 'model', 0).confirmed is None
    assert page.locator(DOT).count() == 1


def test_a_changed_answer_drops_out_of_the_review(imported, interview_as):
    documentation, user, url = imported
    page = interview_as(user)
    page.goto(url)
    page.locator(BAR).wait_for(timeout=30000)
    inputs = '.project-questionnaire-page input[type="text"]'
    index = page.evaluate(f"[...document.querySelectorAll('{inputs}')].findIndex((i) => i.value === 'logistic growth model')")
    assert index >= 0
    field = page.locator(inputs).nth(index)
    field.fill('my own name')
    field.press('Tab')
    page.wait_for_function(f"(document.querySelector('{BAR}') || {{innerText: ''}}).innerText.includes('stated: 0')",
                           timeout=15000)
    assert page.locator(SOURCE).count() == 1


def test_the_review_speaks_german(imported, interview_as):
    documentation, user, url = imported
    page = interview_as(user, language='de')
    page.goto(url)
    page.locator(BAR).wait_for(timeout=30000)
    assert page.locator(BAR).locator('button').inner_text() == 'Ich habe diesen Tab geprüft'
    assert page.locator(SOURCE).first.inner_text().strip() == 'genannt'
    assert page.locator(SOURCE).first.get_attribute('aria-label') == 'Quelle: In der Quelle genannt'


def test_a_documentation_without_imported_answers_shows_nothing(interview, interview_as):
    documentation, user, url = interview
    page = interview_as(user)
    page.goto(url)
    page.locator('.project-questionnaire-question').first.wait_for(timeout=30000)
    page.wait_for_load_state('networkidle')
    assert page.locator(f'{BAR}, {SOURCE}, {INFERRED}, {DOT}').count() == 0
