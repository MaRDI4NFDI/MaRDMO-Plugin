'''A publication in a template of one's own, in RDMO's questionnaire: picked by its identifier, filled in without a reload.

The template and the services' answers are those of :mod:`tests.db.test_embed_publication`.
'''
import pytest
from django.contrib.sites.models import Site
from rdmo.projects.models import Membership, Project
from rdmo.questions.models import Page, Question

from MaRDMO.components import embed
from tests.browser.conftest import screenshot
from tests.db.test_embed import components  # noqa: F401
from tests.db.test_embed_publication import nothing_kept, paper, plan, services  # noqa: F401


pytestmark = pytest.mark.django_db


def rows(page, name):
    '''The texts in the rows of the question *name*.'''
    # The innermost element with the question's text and inputs
    return page.evaluate('''text => {
        const found = [...document.querySelectorAll('div')].filter(
            div => div.innerText.startsWith(text) && div.querySelector('input[type=text]'))
        return [...found.at(-1).querySelectorAll('input[type=text]')].map(input => input.value)
    }''', f'The {name}.')


def test_picking_fills_in_the_page(plan, services, interview_as, django_user_model, monkeypatch):  # noqa: F811
    # The test itself is a transaction that is never committed
    monkeypatch.setattr(embed.transaction, 'on_commit', lambda function: function())
    for question in Question.objects.filter(uri_path__startswith='plan/'):
        name = question.uri_path.rsplit('/', 1)[-1]
        question.text_lang1 = question.text_lang2 = f'The {name}.'
        question.widget_type, question.value_type = question.widget_type or 'text', 'text'
        question.save()
    user = django_user_model.objects.create_user('owner', password='owner')
    project = Project.objects.create(title='Plan', catalog=plan, site=Site.objects.get_current())
    Membership.objects.create(project=project, user=user, role='owner')
    services['portal'] = [{'id': 'mardi:Q5', 'text': 'Lakes (scientific article) [mardi]'}]
    services['crossref'] = paper('Lakes and <i>rivers</i>', ['Ada Lovelace', 'Emmy Noether', 'Kurt Gödel'], 'Acta', '1234-5678')
    services['orcid'] = {'Emmy Noether': '0000-0001', 'Kurt Gödel': '0000-0002'}

    page = interview_as(user)
    page.goto(f'/projects/{project.pk}/questionnaire/{Page.objects.get(uri_path="plan/page").pk}/')
    field = page.locator('.react-select__input').first
    field.wait_for(timeout=30000)
    field.click()
    field.fill('doi:10.1000/x')
    option = page.locator('.react-select__option').first
    option.wait_for(timeout=30000)
    # The dropdown says what it is, the answer is the identifier
    assert option.inner_text().split('\n') == ['mardiLakes', 'scientific article']
    option.click()
    page.wait_for_function('[...document.querySelectorAll("input[type=text]")].some(i => i.value === "Lakes and rivers")',
                           timeout=30000)
    screenshot(page, 'template-publication', full_page=True)
    assert rows(page, 'author') == ['Ada Lovelace', 'Emmy Noether', 'Kurt Gödel']
    # The ORCID iDs in the rows of their authors
    assert rows(page, 'orcid') == ['', '0000-0001', '0000-0002']
    assert rows(page, 'journal') == ['Acta'] and rows(page, 'issn') == ['1234-5678']
    assert rows(page, 'identifier') == ['doi:10.1000/x'] and rows(page, 'id') == ['Q5']
    assert page.locator('.react-select__single-value').first.inner_text() == 'doi:10.1000/x'
