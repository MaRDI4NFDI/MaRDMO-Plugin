'''The summary of the import in a browser: what the document holds, as a list and as the result page's graph.'''
import json

import pytest
from playwright.sync_api import expect

from MaRDMO.exchange import preview
from tests.browser.conftest import screenshot
from tests.db.test_documents import reference


@pytest.fixture
def owner(django_user_model):
    return django_user_model.objects.create_user('owner', password='owner')


def test_the_summary_shows_the_document_as_list_and_graph(owner, project, page_as, tmp_path, monkeypatch):
    from rdmo.projects.models import Membership
    monkeypatch.setattr(preview, 'labels', lambda identifiers: {})     # no portal, no Wikidata
    empty = project('mardmo-model-catalog')
    Membership.objects.create(project=empty, user=owner, role='owner')
    document = tmp_path / 'white_2006.json'
    document.write_text(json.dumps(reference('white_2006')))

    page = page_as(owner)
    page.goto(f'/projects/{empty.pk}/import/mardmo-document/')
    page.locator('input[type=file]').set_input_files(document)
    page.locator('form[enctype="multipart/form-data"] .btn-primary').click()
    expect(page.locator('#view-list')).to_contain_text('opiate-using career ODE system')
    expect(page.locator('#view-graph')).to_be_hidden()
    # The formulas of the list are typeset
    page.wait_for_function("document.querySelector('.mardmo-document-formula mjx-container') !== null")
    screenshot(page, 'import-summary-list', full_page=True)

    page.locator('#tab-graph-btn').click()
    expect(page.locator('#view-list')).to_be_hidden()
    page.wait_for_function('window.mardmoGraph !== undefined')
    nodes = page.evaluate('''() => window.mardmoGraph.nodes().map(node => [node.data('label'), node.data('node_type'),
                                                                           node.data('cls')])''')
    assert ['opiate-using career ODE model', 'new', 'Mathematical Model'] in nodes
    assert ['substance dependence', 'item', ''] in nodes
    # The formulas are pictures (MathJax's SVG), as on the result page
    assert page.evaluate("() => window.mardmoGraph.nodes('[is_math = 1]').length") > 0
    assert page.evaluate("() => window.mardmoGraph.edges().length") > len(nodes) // 2
    expect(page.locator('#cy-legend')).to_contain_text('New Mathematical Model')
    screenshot(page, 'import-summary-graph', full_page=True)
