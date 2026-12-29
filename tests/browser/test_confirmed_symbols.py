'''Symbols without a quantity in the preview (Before you export) in a browser: confirm and undo (#367).'''
import pytest
from playwright.sync_api import expect
from rdmo.projects.models import Membership

from MaRDMO.sources.portal import PortalItems
from tests.browser.conftest import open_export, screenshot
from tests.db.conftest import answer, save


@pytest.fixture
def documentation(project, django_user_model, monkeypatch):
    '''A formula with the symbols \\alpha and i, which no symbol table defines.'''
    monkeypatch.setattr('MaRDMO.model.worker.annotate_formulas', lambda answers: None)
    monkeypatch.setattr('MaRDMO.model.checks.check_formulas', lambda formulas: {})
    monkeypatch.setattr('MaRDMO.export.duplicates.find_portal_items', lambda **kwargs: PortalItems())
    model = project('mardmo-model-catalog')
    owner = django_user_model.objects.create_user('owner', password='owner')
    Membership.objects.create(project=model, user=owner, role='owner')
    save(model,
         answer('formulation', 'F1', set_index=0),
         answer('formulation/id', 'new item', external_id='user:sum', set_index=0),
         answer('formulation/name', 'a sum', set_prefix='0'),
         answer('formulation/description', 'sum over an index', set_prefix='0'),
         answer('formulation/formula', r'\sum_i \alpha = i', set_prefix='0'))
    return model, owner


def test_confirm_and_undo(documentation, page_as):
    model, owner = documentation
    page = page_as(owner)
    open_export(page, model)
    box = page.locator('#symbols-without-quantity')
    # Typeset by MathJax, not raw TeX
    expect(box.locator('.mardmo-formula mjx-container')).to_have_count(2)
    assert r'\alpha' not in box.inner_text()
    orange = 'rgb(236, 151, 31)'
    assert box.evaluate('node => getComputedStyle(node).borderTopColor') == orange
    screenshot(page.locator('#before-export'), 'symbols-box')
    box.get_by_role('button', name='Confirm: not quantities').click()

    note = page.locator('.mardmo-confirmed-symbols')
    expect(note).to_have_count(1, timeout=60_000)
    expect(note.locator('mjx-container')).to_have_count(2)
    assert box.count() == 0
    screenshot(page, 'symbols-confirmed', full_page=True)
    note.get_by_role('button', name='Undo').click()
    expect(box).to_have_count(1, timeout=60_000)
    assert note.count() == 0
