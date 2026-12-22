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
    # One folded section per class, its count in the heading; a click unfolds it
    parts = page.locator('details.mardmo-document-part')
    expect(parts.first).to_contain_text('Mathematical Models (1)')
    assert parts.count() == 6 and page.locator('details.mardmo-document-part[open]').count() == 0
    screenshot(page, 'import-summary-folded', full_page=True)
    formulas = page.locator('#mardmo-part-formulation')
    formulas.locator('summary').click()
    expect(formulas.locator('.mardmo-document-entry').first).to_be_visible()
    # The formulas of the list are typeset, left-aligned under their heading
    page.wait_for_function("document.querySelector('.mardmo-document-formula mjx-container') !== null")
    expect(formulas.locator('dt', has_text='Defining formula').first).to_be_visible()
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
    # the edges are the export's statements, with qualifiers to show on a click
    roles = page.evaluate('''() => window.mardmoGraph.edges('[label = "contains"]')
        .map(edge => edge.data('qualifiers').map(q => q.prop + ': ' + q.obj)).flat()''')
    assert 'object has role: governing equation' in roles
    screenshot(page, 'import-summary-graph', full_page=True)


# A tool's notes on its statements: marks in one row, a box below it

def a_tool(request, pk):
    from rdmo.projects.models import Project

    from MaRDMO import documents
    from tests.db.test_import_preview import NOTES
    return documents.offer(request, Project.objects.get(pk=pk), reference('white_2006'), 'paper.pdf', notes=NOTES)


def _urls():
    from django.urls import include, path
    return [path('tool/<int:pk>/', a_tool), path('', include('tests.urls'))]


urlpatterns = _urls()


@pytest.mark.urls(__name__)
def test_the_marks_of_the_statements_open_their_box_below_their_row(owner, project, page_as, monkeypatch):
    from rdmo.projects.models import Membership
    monkeypatch.setattr(preview, 'labels', lambda identifiers: {})
    empty = project('mardmo-model-catalog')
    Membership.objects.create(project=empty, user=owner, role='owner')
    page = page_as(owner)
    page.goto(f'/tool/{empty.pk}/')
    entry = page.locator('.mardmo-document-entry', has=page.locator('.mardmo-statement--not-found'))
    page.locator('details.mardmo-document-part', has=entry).locator('summary').click()
    marks = entry.locator('.mardmo-statement')
    expect(marks).to_have_count(2)                       # not found (Description), and 1 found
    boxes = entry.locator('.mardmo-statement__text')
    expect(boxes.first).to_be_hidden()

    def row():
        return [marks.nth(index).bounding_box()['y'] for index in range(2)]
    assert row()[0] == row()[1]                          # the marks in one row

    marks.first.click()
    expect(boxes.first).to_be_visible()
    expect(boxes.first).to_contain_text('susceptibles leave at rate mu')
    top = row()
    assert top[0] == top[1]                              # the row stays, the box below it
    assert boxes.first.bounding_box()['y'] > top[0]
    screenshot(entry, 'import-summary-statement')

    marks.nth(1).click()                                 # one box at a time
    expect(boxes.first).to_be_hidden()
    expect(boxes.nth(1)).to_be_visible()
    expect(boxes.nth(1)).to_contain_text('Eq. (1)')
    marks.nth(1).click()                                 # and closed again
    expect(boxes.nth(1)).to_be_hidden()
    # the symbols of a formula: one row each
    symbols = entry.locator('.mardmo-document-symbols tbody tr')
    assert symbols.count() >= 5


def test_a_link_to_an_item_unfolds_its_section(owner, project, page_as, tmp_path, monkeypatch):
    from rdmo.projects.models import Membership
    monkeypatch.setattr(preview, 'labels', lambda identifiers: {})
    empty = project('mardmo-model-catalog')
    Membership.objects.create(project=empty, user=owner, role='owner')
    document = tmp_path / 'white_2006.json'
    document.write_text(json.dumps(reference('white_2006')))
    page = page_as(owner)
    page.goto(f'/projects/{empty.pk}/import/mardmo-document/')
    page.locator('input[type=file]').set_input_files(document)
    page.locator('form[enctype="multipart/form-data"] .btn-primary').click()
    page.locator('#mardmo-part-model summary').click()
    # the model's governing equation links to the formula, whose section is still folded
    link = page.locator('#mardmo-part-model a[href^="#mardmo-item-"]', has_text='opiate-using career ODE system')
    link.first.click()
    expect(page.locator('#mardmo-part-formulation')).to_have_attribute('open', '')
    expect(page.locator(link.first.get_attribute('href'))).to_be_in_viewport()
