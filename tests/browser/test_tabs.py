'''Tabs are made at once with MaRDMO's name, and keep it (MaRDMO/js/tabs.js, core.tabs).

"+ Quantity" and "Copy tab" make the tab without RDMO's form; MaRDMO gives it
the name of its section and number (QQK2, QQK3); "Edit tab" is not shown.
'''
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
