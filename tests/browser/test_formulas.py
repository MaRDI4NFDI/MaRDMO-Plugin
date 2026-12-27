'''Formulas in the preview, rendered by MathJax in a browser (_mathjax_errors.html).

A formula MathJax can render is shown as mathematics; one it cannot is shown
as raw TeX with MathJax's message instead of MathJax's red error box.
'''
from playwright.sync_api import expect

from MaRDMO.core.constants import BASE_URI
from tests.browser.conftest import open_export, screenshot
from tests.db.conftest import portal, white  # noqa: F401 (white_2006, complete; its recorded portal)


def mathjax_ready(page):
    page.wait_for_function('window.MathJax && MathJax.startup && MathJax.startup.promise')
    page.evaluate('() => MathJax.startup.promise')


def test_formulas_are_rendered(white, page_as):  # noqa: F811
    owner = white.memberships.get(role='owner').user
    page = page_as(owner)
    open_export(page, white)
    mathjax_ready(page)
    formulas = page.locator('.mardmo-formula')
    assert formulas.count() > 0
    expect(formulas.first.locator('mjx-container')).to_have_count(1)
    assert page.locator('mjx-merror').count() == 0
    assert 'FORMULA CANNOT BE DISPLAYED' not in page.locator('.mardmo-preview').inner_text()


def test_a_formula_mathjax_cannot_render_is_shown_as_tex(white, page_as):  # noqa: F811
    formula = white.values.filter(attribute__uri=f'{BASE_URI}domain/formulation/formula').order_by('set_prefix').first()
    formula.text = r'\frac{a}{b'
    formula.save()
    owner = white.memberships.get(role='owner').user
    page = page_as(owner)
    open_export(page, white)
    mathjax_ready(page)
    raw = page.locator('code.mardmo-tex', has_text=r'\frac{a}{b')
    expect(raw).to_have_count(1)
    expect(raw.locator('xpath=..')).to_contain_text('FORMULA CANNOT BE DISPLAYED')
    assert page.locator('mjx-merror').count() == 0
    screenshot(raw.locator('xpath=..'), 'formula-cannot-be-displayed')


def test_formulas_are_rendered_after_the_questionnaire(white, page_as):  # noqa: F811
    '''RDMO 3 shows the questionnaire and the export on one page: the questionnaire's
    MathJax (loaded without typesetting the page) also renders the preview.'''
    from rdmo.questions.models import Page  # noqa: PLC0415

    owner = white.memberships.get(role='owner').user
    formulas = Page.objects.filter(attribute__uri=f'{BASE_URI}domain/formulation',
                                   sections__catalogs=white.catalog).first()
    page = page_as(owner)
    # The options of the page's providers (searches of the portal, not recorded) are not needed here
    page.route('**/options/**', lambda route: route.fulfill(status=200, content_type='application/json', body='[]'))
    page.goto(f'/projects/{white.pk}/questionnaire/{formulas.pk}/')
    expect(page.locator('.mardmo-math-preview mjx-container').first).to_be_visible(timeout=30_000)
    # To the export without loading the page
    page.locator(f'a[href$="/projects/{white.pk}/transfer/"]').first.click()
    page.locator('.project-transfer-exports .col-lg-4', has_text='Export to MaRDI Portal').locator('button').click()
    expect(page.locator('.project-export .mardmo-export-form').first).to_be_visible(timeout=60_000)
    formula = page.locator('.mardmo-preview .mardmo-formula').first
    expect(formula.locator('mjx-container')).to_have_count(1, timeout=30_000)
    assert r'\(' not in page.locator('.mardmo-preview').inner_text()


def test_the_questionnaire_renders_after_the_preview(white, page_as):  # noqa: F811
    '''The other way round: the questionnaire reuses the MathJax the preview loaded.'''
    from rdmo.questions.models import Page  # noqa: PLC0415

    owner = white.memberships.get(role='owner').user
    formulas = Page.objects.filter(attribute__uri=f'{BASE_URI}domain/formulation',
                                   sections__catalogs=white.catalog).first()
    page = page_as(owner)
    page.route('**/options/**', lambda route: route.fulfill(status=200, content_type='application/json', body='[]'))
    open_export(page, white)
    mathjax_ready(page)
    expect(page.locator('.mardmo-preview .mardmo-formula mjx-container').first).to_be_visible(timeout=30_000)
    # To the formula page without loading the page
    page.locator(f'a[href$="/projects/{white.pk}/questionnaire/"]').first.click()
    page.locator(f'a[href$="/questionnaire/{formulas.pk}/"]').first.click()
    expect(page.locator('.mardmo-math-preview mjx-container').first).to_be_visible(timeout=30_000)
    assert page.evaluate("document.querySelectorAll('script#MathJax-script').length") == 1
