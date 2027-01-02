'''The portal line of a tab of a MaRDI Portal item in RDMO 3's questionnaire (MaRDMO/js/curation.js, #241).

The SI model selected (tests/db/test_baseline.py): its tab shows below the tab
bar that it is a portal item and locked, with "Curate this item on the MaRDI
Portal"; nothing can be added to it (#468).  Switching loads the page again on the same
tab; stopping after changes asks to restore the portal's state or keep
curating.  Locked rows have no "Remove block"; RDMO's dialog for deleting the
tab says that nothing is deleted on the portal.
'''
import pytest
from playwright.sync_api import expect
from rdmo.projects.models import Membership
from rdmo.questions.models import Page

from MaRDMO.core.constants import BASE_URI
from tests.browser.conftest import screenshot
from tests.db.conftest import answer, portal, save  # noqa: F401 (the recordings)
from tests.db.test_baseline import model_page, selected

BAR = '.mardmo-curation-bar'


@pytest.fixture
def opened(project, portal, interview_as, django_user_model):  # noqa: F811
    '''The model page of the SI model selected, opened by its owner: ``(documentation, page)``.'''
    documentation = selected(project, portal, 'si_model')
    user = django_user_model.objects.create_user('owner', password='owner')
    Membership.objects.create(project=documentation, user=user, role='owner')
    rdmo_page = Page.objects.filter(attribute__uri=f'{BASE_URI}domain/model',
                                    sections__catalogs=documentation.catalog).first()
    page = interview_as(user)
    # The options of the page's providers (searches of the portal, not recorded) are not needed here
    page.route('**/options/**', lambda route: route.fulfill(status=200, content_type='application/json', body='[]'))
    page.goto(f'/projects/{documentation.pk}/questionnaire/{rdmo_page.pk}/')
    page.locator(BAR).wait_for(timeout=30000)
    return documentation, page


def description(page):
    question = page.locator('.project-questionnaire-question', has=page.locator(
        '.project-questionnaire-question-text', has_text='Short description of the mathematical model')).first
    return question.locator('.project-questionnaire-input input, .project-questionnaire-input textarea').first


def loaded_description(documentation):
    return documentation.values.get(attribute__uri=f'{BASE_URI}domain/model/description', set_prefix='0').text


def test_a_portal_tab_is_locked_with_the_switch(opened):
    documentation, page = opened
    bar = page.locator(BAR)
    assert 'alert-secondary' in bar.get_attribute('class')
    assert 'This tab is the MaRDI Portal item Q6675167. It is locked' in bar.inner_text()
    assert bar.locator('a').get_attribute('href').endswith('Q6675167')
    assert bar.locator('button').inner_text() == 'Curate this item on the MaRDI Portal'
    expect(description(page)).to_be_disabled()
    # The rows of loaded relations have no "Remove block"
    blocks = page.locator('.project-questionnaire-block[data-mardmo-locked]')
    assert blocks.count() > 0
    for index in range(blocks.count()):
        expect(blocks.nth(index).locator(':scope > .d-flex > .btn-remove-set')).to_be_hidden()
    screenshot(bar, 'curation-locked')


def test_curating_unlocks_and_stopping_after_changes_asks(opened):
    documentation, page = opened
    loaded = loaded_description(documentation)
    page.locator(BAR).locator('button').click()
    # The page is loaded again: the same tab, curating, the answers free
    page.wait_for_selector(f'{BAR}.alert-primary', timeout=30000)
    assert model_page(documentation)[1].curate
    field = description(page)
    expect(field).to_be_enabled(timeout=10000)
    field.fill('curated by the user')
    field.press('Tab')
    expect(page.locator(BAR)).to_contain_text('Changed or added: 1.', timeout=10000)
    screenshot(page.locator(BAR), 'curation-curating')

    page.locator(BAR).locator('button').click()
    expect(page.locator(BAR)).to_contain_text('You changed or added 1 answers', timeout=10000)
    screenshot(page.locator(BAR), 'curation-ask')
    # Keep curating: nothing changes
    page.locator(BAR).locator('button', has_text='Keep curating').click()
    expect(page.locator(BAR)).to_contain_text('Changed or added: 1.')
    assert loaded_description(documentation) == 'curated by the user'

    page.locator(BAR).locator('button', has_text='Stop curating').click()
    page.locator(BAR).locator('button', has_text="Restore the portal's state").click()
    page.wait_for_selector(f'{BAR}.alert-secondary', timeout=30000)
    expect(description(page)).to_be_disabled(timeout=10000)
    expect(description(page)).to_have_value(loaded)
    assert loaded_description(documentation) == loaded and not model_page(documentation)[1].curate


def test_deleting_the_tab_says_that_the_portal_keeps_the_item(opened):
    documentation, page = opened
    page.locator('.project-questionnaire-page .sticky-top .bi-trash').first.click()
    notice = page.locator('.modal.show .mardmo-curation-notice')
    expect(notice).to_be_visible(timeout=10000)
    assert 'MaRDMO deletes nothing on the portal' in notice.inner_text()
    screenshot(page.locator('.modal.show .modal-content'), 'curation-delete-notice')


def test_the_notice_comes_also_when_nothing_else_changes_after_the_dialog_shows(opened):
    '''RDMO shows its dialog a moment after inserting it ("show", a class only); with the page's other loading
    done before, no other change follows that would draw the notice (as the CI showed).'''
    documentation, page = opened
    page.wait_for_function("!document.querySelector('.react-select__loading-indicator')", timeout=30000)
    page.wait_for_timeout(500)
    page.locator('.project-questionnaire-page .sticky-top .bi-trash').first.click()
    expect(page.locator('.modal.show .mardmo-curation-notice')).to_be_visible(timeout=5000)


def test_a_portal_tab_with_imported_answers_shows_both_lines(project, portal, interview_as, django_user_model):  # noqa: F811
    '''The review's line first, the portal line below it; neither script draws the other one away.'''
    from MaRDMO.project.provenance import Provenance, record  # noqa: PLC0415

    documentation = selected(project, portal, 'si_model')
    name = documentation.values.get(attribute__uri=f'{BASE_URI}domain/model/name', set_prefix='0').text
    item = documentation.values.get(attribute__uri=f'{BASE_URI}domain/model/id', set_prefix='', set_index=0,
                                    snapshot=None).external_id
    assert record(documentation.pk, 'model', 0, Provenance(
        item=item, producer={'name': 'test', 'version': '1'}, date='2026-12-27T10:00:00Z',
        claims=[{'key': 'name', 'basis': 'stated', 'evidence': {'quote': 'the SI model'}, 'value': name}]))
    user = django_user_model.objects.create_user('owner', password='owner')
    Membership.objects.create(project=documentation, user=user, role='owner')
    rdmo_page = Page.objects.filter(attribute__uri=f'{BASE_URI}domain/model',
                                    sections__catalogs=documentation.catalog).first()
    page = interview_as(user)
    page.route('**/options/**', lambda route: route.fulfill(status=200, content_type='application/json', body='[]'))
    page.goto(f'/projects/{documentation.pk}/questionnaire/{rdmo_page.pk}/')
    lines = page.locator('.project-questionnaire-page > .mardmo-review-bar, .project-questionnaire-page > .mardmo-curation-bar')
    expect(lines).to_have_count(2, timeout=30000)
    assert 'mardmo-review-bar' in lines.nth(0).get_attribute('class')
    assert 'mardmo-curation-bar' in lines.nth(1).get_attribute('class')
    # Quiet: once both are drawn, neither script draws again (each would replace its line)
    page.wait_for_timeout(1500)
    drawn = page.evaluate('''() => new Promise((resolve) => {
        let count = 0
        new MutationObserver((mutations) => mutations.forEach((mutation) => mutation.addedNodes.forEach((node) => {
            if (node.className && String(node.className).match(/mardmo-(review|curation)-bar/)) count += 1
        }))).observe(document.documentElement, {childList: true, subtree: true})
        setTimeout(() => resolve(count), 3000)
    })''')
    assert drawn == 0
    screenshot(page.locator('.project-questionnaire-page'), 'curation-with-review')


def question(page, text):
    return page.locator('.project-questionnaire-question', has=page.locator(
        '.project-questionnaire-question-text', has_text=text)).first


def test_nothing_can_be_added_to_a_locked_tab(opened):
    _, page = opened
    page.wait_for_selector('.project-questionnaire-page[data-mardmo-locked-tab]')
    for button in ('.add-set-button', '.question-add-value-button', '.copy-set-button'):
        found = page.locator(f'.project-questionnaire-page {button}')
        for index in range(found.count()):
            expect(found.nth(index)).to_be_hidden()
    assert page.locator('.project-questionnaire-page .add-set-button').count() > 0
    # A question without an answer is greyed out and cannot be used; the one that selects the item can
    tasks = question(page, 'Computational tasks that use the mathematical model')
    assert tasks.locator('.project-questionnaire-widgets').get_attribute('inert') is not None
    selects = question(page, 'Select the mathematical model')
    assert selects.locator('.project-questionnaire-widgets').get_attribute('inert') is None
    expect(selects.locator('input').first).to_be_enabled()
    screenshot(page.locator('.project-questionnaire-page'), 'curation-locked-tab')

    page.locator(BAR).locator('button').click()
    page.wait_for_selector(f'{BAR}.alert-primary', timeout=30000)
    assert page.locator('[inert], [data-mardmo-locked-tab]').count() == 0
    expect(page.locator('.project-questionnaire-page .add-set-button').first).to_be_visible()


def test_additions_are_named_and_can_be_removed(opened):
    '''E.g. from an import: they stay until the user curates the item or removes them.'''
    documentation, page = opened
    save(documentation, answer('model/alias', 'an imported alias', set_prefix='0', set_index=0, collection_index=7))
    page.reload()
    bar = page.locator(f'{BAR}.alert-warning')
    expect(bar).to_contain_text('has 1 answers that do not come from the portal', timeout=30000)
    alias = question(page, 'Alias of the mathematical model')
    assert alias.locator('.project-questionnaire-widgets').get_attribute('inert') is None
    screenshot(page.locator('.project-questionnaire-page'), 'curation-additions')
    bar.locator('button', has_text="Restore the portal's state").click()
    page.wait_for_selector(f'{BAR}.alert-secondary', timeout=30000)
    assert not documentation.values.filter(text='an imported alias').exists()
    assert not model_page(documentation)[1].curate
