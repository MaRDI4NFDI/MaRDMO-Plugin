'''MaRDMO's dropdowns in RDMO's questionnaire: badge, label and description; the answer stays plain (#142).

The options come from MaRDMO's provider and query layer as in the
interview; only the searches of the MaRDI Portal and Wikidata are given.
The open list shows each option's source as a badge, its label and its
description, not its plain text; the stored answer and the filled field are
the plain "Label (Description)".  This also fails if RDMO stops rendering
the options' help as HTML.
'''
import pytest
from playwright.sync_api import TimeoutError as PlaywrightTimeout
from rdmo.projects.models import Membership
from rdmo.questions.models import Page

import MaRDMO.components.dropdowns as dropdowns
from MaRDMO import router
from MaRDMO.core.constants import BASE_URI
from tests.browser.conftest import screenshot
from tests.db.conftest import answer, save

PORTAL = [{'id': 'mardi:Q5', 'text': 'mass (property of matter) [mardi]'}]
# The portal is searched by class or by profile (quantities: by profile, #170)
FOUND = {'mardi': PORTAL, 'mardi-profiles': PORTAL,
         'wikidata': [{'id': 'Q11423', 'display': {'label': {'value': 'mass'},
                                                   'description': {'value': 'property of physical bodies'}}}]}


@pytest.fixture
def interview(project, django_user_model, monkeypatch):
    '''The quantity page of a model documentation with one tab; the searches are given, nothing is filled.'''
    monkeypatch.setattr(dropdowns, '_cached_search', lambda source, *args: FOUND[source])
    # The Wikidata hit is a quantity (class check, #170)
    monkeypatch.setattr(dropdowns, 'wikidata_matches', lambda items, **kwargs: dict.fromkeys(items, True))
    monkeypatch.setitem(router.HANDLER_MAP['mardmo-model-catalog'], f'{BASE_URI}domain/quantity/id',
                        lambda instance: None)
    documentation = project('mardmo-model-catalog')
    user = django_user_model.objects.create_user('owner', password='owner')
    Membership.objects.create(project=documentation, user=user, role='owner')
    save(documentation, answer('quantity', 'Q1', set_index=0))
    page = Page.objects.filter(attribute__uri=f'{BASE_URI}domain/quantity',
                               sections__catalogs=documentation.catalog).first()
    return documentation, user, f'/projects/{documentation.pk}/questionnaire/{page.pk}/'


def test_the_options_show_badge_label_and_description(interview, interview_as):
    documentation, user, url = interview
    page = interview_as(user)
    page.goto(url)
    field = page.locator('.react-select__input').first
    field.wait_for(timeout=30000)
    field.click()
    field.fill('mass')
    options = page.locator('.react-select__option')
    options.nth(2).wait_for(timeout=30000)
    screenshot(page.locator('.react-select__menu'), 'dropdown-options')

    # new item, then the portal's and Wikidata's: badge, label, description; not the plain text
    shown = [text.split('\n') for text in options.all_inner_texts()]
    assert shown == [['new item'], ['mardimass', 'property of matter'], ['wikidatamass', 'property of physical bodies']]
    assert options.nth(1).locator('.mardmo-option span').first.inner_text() == 'mardi'

    # The field shows the choice at once; the answer is stored by the request that follows
    with page.expect_response(lambda response: '/values/' in response.url
                              and response.request.method in ('POST', 'PUT'), timeout=30000) as saved:
        options.nth(2).click()
    assert saved.value.ok
    # ... with the layout of the option (#226)
    assert shown_value(page) == ['wikidata', 'mass', 'property of physical bodies']
    stored = documentation.values.get(attribute__uri=f'{BASE_URI}domain/quantity/id', set_index=0)
    # Stored with its source
    assert (stored.external_id, stored.text) == ('wikidata:Q11423', 'mass (property of physical bodies) [wikidata]')
    screenshot(page.locator('.react-select').first, 'dropdown-filled')


# --- A filled dropdown: the layout of its option, drawn from the source tag of its text (#226) -------

def shown_value(page):
    '''What a filled dropdown shows: the parts of its layout; the stored text stays for screen readers.'''
    value = page.locator('.react-select__single-value').first
    value.locator('.mardmo-selected').wait_for(timeout=30000)
    hidden = value.locator('.mardmo-selected-text')
    assert hidden.count() == 1 and hidden.inner_text().endswith(']')
    assert value.locator('.mardmo-selected').get_attribute('aria-hidden') == 'true'
    return value.locator('.mardmo-selected-badge, .mardmo-selected-label, .mardmo-selected-description').all_inner_texts()


@pytest.mark.parametrize('stored, parts', [
    (('mardi:Q5', 'mass (property of matter) [mardi]'), ['mardi', 'mass', 'property of matter']),
    (('wikidata:Q11423', 'mass (No Description Provided!) [wikidata]'), ['wikidata', 'mass']),
    (('user:mass', 'Navier-Stokes (incompressible) () [project]'), ['project', 'Navier-Stokes (incompressible)']),
    (('user:mass', 'reaction rate (rate (fast) [project]'), ['project', 'reaction rate (rate', 'fast']),
    # No description: a bracket without a space before it, one that is not closed, none at all
    (('user:mass', 'f(x) [project]'), ['project', 'f(x)']),
    (('user:mass', 'rate) [project]'), ['project', 'rate)']),
    (('mardi:Q5', 'mass [mardi]'), ['mardi', 'mass']),
])
def test_a_filled_dropdown_shows_the_layout_of_its_option(interview, interview_as, stored, parts):
    documentation, user, url = interview
    save(documentation, answer('quantity/id', stored[1], external_id=stored[0], set_index=0))
    page = interview_as(user)
    page.goto(url)
    assert shown_value(page) == parts


def test_a_text_without_source_tag_stays_as_it_is(interview, interview_as):
    '''An answer saved before the tag: shown as RDMO shows it.'''
    documentation, user, url = interview
    save(documentation, answer('quantity/id', 'mass (property of matter)', external_id='mardi:Q5', set_index=0))
    page = interview_as(user)
    page.goto(url)
    value = page.locator('.react-select__single-value').first
    value.wait_for(timeout=30000)
    page.wait_for_timeout(500)
    assert value.inner_text() == 'mass (property of matter)' and value.locator('.mardmo-selected').count() == 0


def test_the_description_is_on_a_second_line_and_long_lines_end_inside_the_field(interview, interview_as):
    '''As in the open dropdown (#142): badge and label above, the description below; "…" where a line is too long.'''
    documentation, user, url = interview
    label = 'Navier–Stokes equations for an incompressible Newtonian fluid with constant density and viscosity'
    description = ('system of partial differential equations describing the motion of a viscous fluid, derived from '
                   'the conservation of momentum and mass, used in hydrodynamics, aerodynamics and weather prediction')
    save(documentation, answer('quantity/id', f'{label} ({description}) [mardi]', external_id='mardi:Q5', set_index=0))
    page = interview_as(user)
    page.goto(url)
    assert shown_value(page) == ['mardi', label, description]
    value = page.locator('.react-select__single-value').first
    screenshot(page.locator('.react-select').first, 'dropdown-filled-long')
    label_box = value.locator('.mardmo-selected-label').bounding_box()
    description_box = value.locator('.mardmo-selected-description').bounding_box()
    assert description_box['y'] >= label_box['y'] + label_box['height'] - 1
    # React redraws the field after the layout is in place: wait until its lines have the field's
    # width (at most 5 s), else the measure below may be of a frame before (a failure once in CI)
    try:
        page.wait_for_function('''() => {
            const field = document.querySelector('.react-select__value-container').getBoundingClientRect();
            const lines = [...document.querySelectorAll('.react-select__single-value .mardmo-selected-line')];
            return lines.length > 0 && lines.every(line => line.getBoundingClientRect().right <= field.right + 1);
        }''', timeout=5000)
    except PlaywrightTimeout:
        pass  # the assertions below say what is wrong
    # What the layout looks like, in a failure: the boxes from the line to the field's buttons
    geometry = page.evaluate('''() => {
        const box = selector => {
            const element = document.querySelector(selector);
            if (!element) return null;
            const rect = element.getBoundingClientRect();
            return {left: rect.left, right: rect.right, width: rect.width,
                    scrollWidth: element.scrollWidth, clientWidth: element.clientWidth};
        };
        return {lines: [...document.querySelectorAll('.react-select__single-value .mardmo-selected-line')].map(line => {
                    const rect = line.getBoundingClientRect();
                    return {left: rect.left, right: rect.right, scrollWidth: line.scrollWidth,
                            clientWidth: line.clientWidth};
                }),
                layout: box('.react-select__single-value .mardmo-selected'),
                single_value: box('.react-select__single-value'),
                container: box('.react-select__value-container'),
                indicators: box('.react-select__indicators'),
                control: box('.react-select__control')};
    }''')
    # Measured by the browser itself (getBoundingClientRect): in CI, Playwright's bounding_box()
    # gave the lines 40 px more than the browser draws them (the screenshot shows them inside)
    assert geometry['lines'], geometry
    for line in geometry['lines']:
        assert line['right'] <= geometry['container']['right'] + 1, geometry
    for line in value.locator('.mardmo-selected-line').all():
        assert line.evaluate('element => getComputedStyle(element).textOverflow') == 'ellipsis'
