'''The preview shows what a portal item lacks only where the user can act on it (#442).

On a locked tab (loaded from the MaRDI Portal, the item not curated) the
preview only counts the item, in a grey line; curating it shows the hints.
Tabs of portal items without baseline are not locked and keep them, and a
document that is only checked (``services.check``) reports all.
'''
import pytest
from rdmo.projects.models import Membership

from MaRDMO.core.catalogs import catalog_of
from MaRDMO.export import pipeline
from MaRDMO.export.problems import Problem
from MaRDMO.main import MaRDMOExportProvider, curated_answers
from MaRDMO.project.baseline import ATTRIBUTE, record
from MaRDMO.project.pages import PageRef
from MaRDMO.project.protection import curate
from MaRDMO.sources.portal import PortalItems
from tests.db.test_curation_today import selected
from tests.support.html import element, elements, export_button, preview_page, text

MISSING = 'Missing Short Description'


@pytest.fixture
def lacking(project, portal, client, django_user_model, monkeypatch):
    '''The SI model selected (locked), its portal item without short description; its owner logged in.'''
    monkeypatch.setattr('MaRDMO.components.tex_check.check_formulas', lambda formulas: {})
    monkeypatch.setattr('MaRDMO.model.checks.check_formulas', lambda formulas: {})
    monkeypatch.setattr('MaRDMO.components.publication.worker.PublicationRetriever.get_information',
                        lambda self, project, snapshot, answers: answers)
    monkeypatch.setattr('MaRDMO.export.duplicates.find_portal_items', lambda **kwargs: PortalItems())
    documentation, qid = selected(project, portal, 'si_model')
    # As the fill-in leaves it: the answer is not there, neither in the baseline
    documentation.values.filter(attribute__uri__endswith='domain/model/description', set_prefix='0').delete()
    record(documentation.pk, 'model', 0, qid)
    user = django_user_model.objects.create_user('owner', password='owner')
    Membership.objects.create(project=documentation, user=user, role='owner')
    client.force_login(user)
    return documentation


def run(documentation, **kwargs):
    provider = MaRDMOExportProvider('wikibase', 'x', 'MaRDMO.main.MaRDMOExportProvider')
    provider.project, provider.snapshot = documentation, None
    answers, _ = provider.get_post_data()
    catalog = catalog_of(documentation)
    return pipeline.run(documentation, answers, catalog.prepare_class, catalog.checks_class, **kwargs)


def gate_of(documentation):
    curated, loaded = curated_answers(documentation)
    return run(documentation, curated=curated, loaded=loaded)


def of_the_model(hints):
    return [hint.message for hint in hints if hint.page.section == 'model']


def test_a_locked_item_is_only_counted(lacking, client):
    gate = gate_of(lacking)
    assert MISSING in of_the_model(gate.locked_hints) and gate.clear
    # Shown: only that the recorded portal lacks statements of the model (removed since loading)
    assert all('was removed from the MaRDI Portal' in hint.message for hint in gate.hints)
    html = preview_page(client, lacking)
    line = text(element(html, id='locked-portal-items'))
    noun = 'portal item' if gate.locked_items == 1 else 'portal items'
    assert line.startswith(f'{gate.locked_items} {noun} could be completed. To see what is missing, choose')
    # Not listed, no blue mark, and nothing in the way of the export
    assert MISSING not in html
    assert '<b>Short Description</b>: - ' in html
    assert export_button(html) == 'enabled'


def test_curating_the_item_shows_its_hints(lacking, client):
    locked = gate_of(lacking).locked_items
    curate(lacking, 'model', 0, True)
    gate = gate_of(lacking)
    assert MISSING in of_the_model(gate.hints) and of_the_model(gate.locked_hints) == []
    assert gate.locked_items == locked - 1
    html = preview_page(client, lacking)
    assert MISSING in text(element(html, id='portal-hints'))
    assert f'<strong class="mardmo-hint">{MISSING}</strong>' in html
    assert len(elements(html, id='locked-portal-items')) == bool(gate.locked_items)


def test_a_tab_without_baseline_keeps_its_hints(lacking):
    '''Not locked, and nobody can say which answers are the user's: nothing goes to the portal unseen.'''
    lacking.values.filter(attribute__uri=ATTRIBUTE).delete()
    gate = gate_of(lacking)
    assert MISSING in of_the_model(gate.hints) and gate.locked_hints == []


def test_a_document_that_is_only_checked_reports_all_hints(lacking):
    gate = run(lacking, ask_symbols=False)
    assert MISSING in of_the_model(gate.hints) and gate.locked_hints == []


def test_an_item_curated_on_another_tab_is_not_counted():
    curated, locked, other = (Problem('Model', PageRef('model', index, 'SI', tab, item), MISSING, hint=True)
                              for index, tab, item in ((0, 'M1', 'mardi:Q1'), (1, 'M2', 'mardi:Q1'),
                                                       (2, 'M3', 'mardi:Q2')))
    gate = pipeline.Gate(hints=[curated], locked_hints=[locked, other, other])
    assert (gate.hint_items, gate.locked_items) == (1, 1)
