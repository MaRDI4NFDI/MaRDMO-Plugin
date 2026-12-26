'''The export waits for the review of imported answers (#361, PR 3).

Imported answers that rest on a source (stated, inferred) and that nobody
confirmed stop the export: the preview lists their tabs at the top ("Before
you export", with links into the questionnaire) and greys out the export
button, and the export button checks again, since a tab may have changed
since the preview.  Confirming every tab, or changing the answers, opens the
export.  white_2006 is a clean documentation: without the record the export
goes to the portal's login (test_export_step, test_oauth2).
'''
import re

from MaRDMO import services
from MaRDMO.project.provenance import Provenance, confirm, record
from tests.db.conftest import portal, white  # noqa: F401
from tests.support.html import answered, element, elements, export_button, export_page, links, preview_page, text

WHEN = '2026-12-26T12:00:00+00:00'


def imported(documentation, basis='stated'):
    '''Give the first model page of *documentation* a record: its name rests on a source.'''
    item = next(entry for entry in services.read(documentation)['items'] if entry['section'] == 'Mathematical Model')
    claim = {'key': 'Name', 'basis': basis, 'value': item['answers']['Name']}
    claim.update({'evidence': {'page': 3, 'quote': 'the model'}} if basis == 'stated' else
                 {'reason': 'from the title'} if basis == 'inferred' else {})
    assert record(documentation.pk, 'model', 0, Provenance(item=item['id'], producer={'name': 'test'},
                                                           claims=[claim]))


def test_the_preview_lists_the_tabs_to_check_and_greys_out_the_export(white, client):  # noqa: F811
    imported(white)
    html = preview_page(client, white)
    part = element(html, id='imported-answers')
    assert part is not None and 'Imported answers to check' in text(part)
    assert 'Mathematical Model' in text(part) and '1 imported answer' in text(part)
    # As the problems name it: the section, the item's name, the tab
    assert re.search(r'Mathematical Model, .+ \(MM1\)', text(part))
    # To the model's page of the questionnaire
    assert [href for label, href in links(part) if label == 'To the questionnaire'] == [
        f'/projects/{white.pk}/questionnaire/{_model_page(white)}/']
    assert '1 tab with imported answers to check' in text(element(html, id='before-export'))
    assert export_button(html) == 'disabled'
    assert 'confirm each tab in the questionnaire' in text(element(html, id='export-blocked'))


def test_the_export_button_checks_again(white, client):  # noqa: F811
    imported(white, basis='inferred')
    html = answered(export_page(client, white))
    assert 'Imported answers not checked' in text(html) and 'Mathematical Model' in text(html)
    assert 'I checked this tab' in text(html)
    # Nothing waits for the portal's login
    assert not any(key.endswith('.export') for key in client.session.keys())


def test_confirmed_tabs_open_the_export(white, client):  # noqa: F811
    imported(white)
    confirm(white, 'model', 0, 'owner', WHEN)
    html = preview_page(client, white)
    assert not elements(html, id='imported-answers') and export_button(html) == 'enabled'
    assert 'redirect_url' in export_page(client, white).json()


def test_changed_answers_open_the_export(white, client):  # noqa: F811
    imported(white)
    name = white.values.get(snapshot=None, attribute__uri__endswith='domain/model/name', set_prefix='0')
    name.text = name.text + ' (checked)'
    name.save()
    assert not elements(preview_page(client, white), id='imported-answers')
    assert 'redirect_url' in export_page(client, white).json()


def test_answers_from_the_portal_or_wikidata_need_no_check(white, client):  # noqa: F811
    imported(white, basis='external')
    assert export_button(preview_page(client, white)) == 'enabled'


def test_the_list_speaks_german(white, client):  # noqa: F811
    imported(white)
    html = preview_page(client, white, language='de')
    part = text(element(html, id='imported-answers'))
    assert 'Importierte Antworten zu prüfen' in part and 'importierte Antwort' in part


def _model_page(documentation):
    from rdmo.questions.models import Page
    return Page.objects.get(attribute__uri__endswith='domain/model', sections__catalogs=documentation.catalog).pk
