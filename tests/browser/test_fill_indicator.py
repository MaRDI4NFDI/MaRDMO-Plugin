'''A spinner covers the interview while MaRDMO fills the documentation from the MaRDI Portal or Wikidata.

Selecting an item of the portal or Wikidata makes MaRDMO fill pages in the
request that saves the answer; a save that takes longer than 400 ms shows a
blocking overlay (MaRDMO/js/fill-indicator.js) until the save and RDMO's
reload of the page are answered.  The fill-in here is replaced by a pause.
'''
import time

import pytest

from MaRDMO import router
from MaRDMO.core.constants import BASE_URI
from tests.browser.conftest import screenshot
from tests.browser import test_dropdown

# The fixture of the dropdown test: a quantity page, the searches given, nothing filled
interview = test_dropdown.interview
OVERLAY = '.mardmo-fill'
ID = f'{BASE_URI}domain/quantity/id'


def choose(page, url, option):
    '''Open the quantity page, search "mass", choose option number *option*; return the save's response.'''
    page.goto(url)
    field = page.locator('.react-select__input').first
    field.wait_for(timeout=30000)
    field.click()
    field.fill('mass')
    options = page.locator('.react-select__option')
    options.nth(2).wait_for(timeout=30000)
    with page.expect_response(lambda response: '/values/' in response.url
                              and response.request.method in ('POST', 'PUT'), timeout=30000) as saved:
        options.nth(option).click()
    return saved


@pytest.fixture
def slow_fill(monkeypatch):
    monkeypatch.setitem(router.HANDLER_MAP['mardmo-model-catalog'], ID, lambda instance: time.sleep(1.5))


def test_a_slow_fill_in_from_the_portal_shows_the_spinner_until_it_is_done(interview, interview_as, slow_fill):
    _, user, url = interview
    page = interview_as(user)
    page.goto(url)
    field = page.locator('.react-select__input').first
    field.wait_for(timeout=30000)
    field.click()
    field.fill('mass')
    options = page.locator('.react-select__option')
    options.nth(2).wait_for(timeout=30000)
    options.nth(1).click()                                   # the MaRDI Portal's mass
    overlay = page.locator(OVERLAY)
    overlay.wait_for(state='visible', timeout=5000)
    assert overlay.get_attribute('role') == 'status'
    assert overlay.inner_text() == 'MaRDMO is filling in the documentation from the MaRDI Portal…'
    assert overlay.locator('svg circle').count() == 2       # two rings, MaRDI blue and orange
    screenshot(page, 'fill-indicator')
    overlay.wait_for(state='detached', timeout=10000)


def test_a_quick_save_shows_no_spinner(interview, interview_as):
    _, user, url = interview
    page = interview_as(user)
    choose(page, url, 1)
    page.wait_for_timeout(800)
    assert page.locator(OVERLAY).count() == 0


def test_a_new_item_shows_no_spinner(interview, interview_as, slow_fill):
    '''"new item" has no ID of the portal or Wikidata: nothing is filled from them.'''
    _, user, url = interview
    page = interview_as(user)
    choose(page, url, 0)
    page.wait_for_timeout(800)
    assert page.locator(OVERLAY).count() == 0
