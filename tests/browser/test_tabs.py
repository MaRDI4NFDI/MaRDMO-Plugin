'''Tabs are made at once with MaRDMO's name, and keep it (MaRDMO/js/tabs.js, core.tabs).

"+ Quantity" and "Copy tab" make the tab without RDMO's form; MaRDMO gives it
the name of its section and number (QQK2, QQK3); "Edit tab" is not shown.
'''
import pytest
from rdmo.projects.models import Value

from MaRDMO.core.constants import BASE_URI
from tests.browser import test_dropdown
from tests.browser.conftest import screenshot

# The fixture of the dropdown test: a quantity page with one tab, nothing filled
interview = test_dropdown.interview


def tabs(page):
    return [text.strip() for text in page.locator('.interview-page-tabs .nav-tabs li:not(:last-child) a').all_inner_texts()]


def stored(documentation):
    return sorted(Value.objects.filter(project=documentation, snapshot=None, attribute__uri=f'{BASE_URI}domain/quantity',
                                       set_prefix='').values_list('text', flat=True))


def test_a_new_and_a_copied_tab_are_made_at_once_with_mardmos_name(interview, interview_as):
    documentation, user, url = interview
    page = interview_as(user)
    page.goto(url)
    add = page.locator('.interview-page-tabs a.add-set')
    add.wait_for(timeout=30000)
    add.click()
    page.wait_for_function("document.querySelectorAll('.interview-page-tabs .nav-tabs li').length === 3", timeout=10000)
    page.wait_for_function("[...document.querySelectorAll('.interview-page-tabs .nav-tabs li a')]"
                           ".some((a) => a.innerText.trim() === 'QQK2')", timeout=10000)
    assert page.locator('.interview-page-tabs .nav-tabs li.active a').inner_text().strip() == 'QQK2'
    assert page.locator('.modal.in, .modal.show').count() == 0
    screenshot(page.locator('.interview-page-tabs'), 'tabs-made')

    page.locator('.interview-page-tabs-buttons button.fa-copy').click()
    page.wait_for_function("[...document.querySelectorAll('.interview-page-tabs .nav-tabs li a')]"
                           ".some((a) => a.innerText.trim() === 'QQK3')", timeout=10000)
    assert 'QQK2' in tabs(page) and 'QQK3' in tabs(page)
    assert stored(documentation)[-2:] == ['QQK2', 'QQK3']
    # A tab keeps its name: no "Edit tab"
    assert not page.locator('.interview-page-tabs-buttons button.fa-pencil').is_visible()


# RDMO sets the form's field to its initial value once more after the script filled it: an answer
# saved at that moment renders the interview again (a name typed just before the click)
EMPTY_ONCE = '''
new MutationObserver(function (records, observer) {
  var input = document.getElementById('interview-page-tabs-modal-form-title')
  if (!input || input.value !== '…') return
  observer.disconnect()
  var setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set
  setter.call(input, '')
  input.dispatchEvent(new Event('input', { bubbles: true }))
}).observe(document, { childList: true, subtree: true, attributes: true, attributeFilter: ['value'] })
'''

# RDMO does not take the first submit
IGNORE_FIRST_SUBMIT = '''
document.addEventListener('click', function ignore(event) {
  if (!event.target.closest('.modal .btn-success')) return
  document.removeEventListener('click', ignore, true)
  event.stopPropagation()
  event.preventDefault()
}, true)
'''


# Whether RDMO's form was ever visible (the script hides it while it fills it in)
WATCH_SHOWN = '''
setInterval(function () {
  var modal = document.querySelector('.modal')
  if (modal && document.getElementById('interview-page-tabs-modal-form-title')
      && getComputedStyle(modal).opacity !== '0') window.__mardmoFormShown = true
}, 20)
'''


def make_a_tab(page, url, script):
    page.add_init_script(script)
    page.add_init_script(WATCH_SHOWN)
    page.goto(url)
    add = page.locator('.interview-page-tabs a.add-set')
    add.wait_for(timeout=30000)
    add.click()
    page.wait_for_function("[...document.querySelectorAll('.interview-page-tabs .nav-tabs li a')]"
                           ".some((a) => a.innerText.trim() === 'QQK2')", timeout=10000)
    # RDMO's form is gone, never shown
    page.wait_for_function("!document.getElementById('interview-page-tabs-modal-form-title')", timeout=5000)
    assert not page.evaluate("window.__mardmoFormShown || false")


@pytest.mark.parametrize('script', [EMPTY_ONCE, IGNORE_FIRST_SUBMIT], ids=['emptied', 'ignored'])
def test_the_tab_is_made_also_when_rdmo_empties_the_form_or_ignores_its_submit(interview, interview_as, script):
    documentation, user, url = interview
    page = interview_as(user)
    make_a_tab(page, url, script)
    assert stored(documentation)[-1] == 'QQK2'


# RDMO opens no form at all: the click does not reach it (MaRDMO's listener, on the document, still sees it)
NO_FORM = '''
new MutationObserver(function () {
  var add = document.querySelector('.interview-page-tabs a.add-set')
  if (!add || add.__mardmoStopped) return
  add.__mardmoStopped = true
  add.addEventListener('click', function (event) {
    event.stopPropagation()
    event.preventDefault()
  })
}).observe(document, { childList: true, subtree: true })
'''

# RDMO takes no submit: the form stays open
IGNORE_EVERY_SUBMIT = '''
document.addEventListener('click', function (event) {
  if (!event.target.closest('.modal .btn-success')) return
  event.stopPropagation()
  event.preventDefault()
}, true)
'''

BUSY = "document.documentElement.classList.contains('mardmo-tabs-busy')"


def test_without_rdmos_form_nothing_stays_hidden(interview, interview_as):
    documentation, user, url = interview
    page = interview_as(user)
    page.add_init_script(NO_FORM)
    page.goto(url)
    add = page.locator('.interview-page-tabs a.add-set')
    add.wait_for(timeout=30000)
    add.click()
    assert page.evaluate(BUSY)
    # After the wait for the form (3 s) the interview is shown again; no tab was made
    page.wait_for_function(f'!{BUSY}', timeout=6000)
    assert tabs(page) == ['Q1'] and stored(documentation) == ['Q1']


def test_a_form_rdmo_keeps_open_is_shown_after_all(interview, interview_as):
    documentation, user, url = interview
    page = interview_as(user)
    page.add_init_script(IGNORE_EVERY_SUBMIT)
    page.add_init_script(WATCH_SHOWN)
    page.goto(url)
    add = page.locator('.interview-page-tabs a.add-set')
    add.wait_for(timeout=30000)
    add.click()
    # Hidden while MaRDMO submits it, shown after 5 s: the user can make the tab by hand
    page.wait_for_function(f'!{BUSY} && window.__mardmoFormShown', timeout=10000)
    assert page.locator('#interview-page-tabs-modal-form-title').input_value() == '…'
    assert stored(documentation) == ['Q1']
