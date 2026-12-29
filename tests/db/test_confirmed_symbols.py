'''Symbols of a formula without a quantity: the user confirms them or adds them to a table (#367).

MaRDMO cannot tell whether a letter is a forgotten quantity or an index, so
the export waits for the decision.  white_2006 is a clean documentation: the
tests put letters into its formula that no symbol table defines.
'''
import json

import pytest
from rdmo.domain.models import Attribute
from rdmo.projects.models import Membership, Snapshot

from MaRDMO import services
from MaRDMO.checks import check_symbols_attribute
from MaRDMO.core.constants import BASE_URI
from MaRDMO.main import documentation_answers
from MaRDMO.project.confirmed_symbols import ATTRIBUTE, STORE
from tests.db.conftest import portal, white  # noqa: F401
from tests.support.html import (PREVIEW_URL, answered, attribute, element, elements, export_button, export_page, links,
                                preview_page, text)


def write(documentation, tex):
    '''Append *tex* to the first formula of *documentation* that is the user's own; its page's index.'''
    value = documentation.values.filter(snapshot=None, attribute__uri=f'{BASE_URI}domain/formulation/formula'
                                        ).order_by('set_prefix').first()
    original = documentation.__dict__.setdefault('_formula', value.text)
    value.text = original + tex
    value.save()
    return int(value.set_prefix.split('|')[0]) if value.set_prefix else value.set_index


def asked(html):
    '''The symbols the box asks for (their TeX), or ``None`` without the box.'''
    part = element(html, id='symbols-without-quantity') if elements(html, id='symbols-without-quantity') else None
    return part and [attribute(node, 'data-tex') for node in elements(part, cls='mardmo-formula')]


def noted(html):
    '''The symbols the page of the formula shows as confirmed.'''
    return [attribute(node, 'data-tex') for form in elements(html, cls='mardmo-confirmed-symbols')
            for node in elements(form, cls='mardmo-formula')]


def fields(part):
    '''The hidden fields of the form in *part* of the preview.'''
    found = {attribute(node, 'name'): attribute(node, 'value') for node in elements(part, tag='input')}
    found.pop('csrfmiddlewaretoken', None)
    return found


def confirm(client, documentation, html, **changed):
    data = fields(element(html, id='symbols-without-quantity'))
    return answered(client.post(PREVIEW_URL.format(documentation.pk), {**data, 'confirm-symbols': '1', **changed}))


def undo(client, documentation, html):
    data = fields(elements(html, cls='mardmo-confirmed-symbols')[0])
    return answered(client.post(PREVIEW_URL.format(documentation.pk), {**data, 'unconfirm-symbols': '1'}))


def test_the_preview_asks_and_the_export_waits(white, client):  # noqa: F811
    assert asked(preview_page(client, white)) is None
    write(white, r' + \Xi J')
    html = preview_page(client, white)
    assert asked(html) == [r'\Xi', 'J']
    box = element(html, id='before-export')
    assert '1 formula with symbols without a quantity' in text(box)
    assert 'portal item could be completed' not in text(box) and not elements(html, id='portal-hints')
    assert 'To the questionnaire' in [label for label, _ in links(element(html, id='symbols-without-quantity'))]
    assert export_button(html) == 'disabled'
    assert 'Decide on the symbols without a quantity first' in text(element(html, id='export-blocked'))
    # The export button checks again
    stopped = text(answered(export_page(client, white)))
    assert 'Symbols without a quantity' in stopped and 'Nothing was exported' in stopped
    assert not any(key.endswith('.export') for key in client.session.keys())


def test_confirmed_symbols_are_noted_at_the_formula_and_open_the_export(white, client):  # noqa: F811
    write(white, r' + \Xi J')
    html = confirm(client, white, preview_page(client, white))
    assert asked(html) is None and noted(html) == [r'\Xi', 'J']
    assert export_button(html) == 'enabled'
    assert 'redirect_url' in export_page(client, white).json()


def test_undo_asks_again(white, client):  # noqa: F811
    write(white, r' + \Xi J')
    html = undo(client, white, confirm(client, white, preview_page(client, white)))
    assert asked(html) == [r'\Xi', 'J'] and noted(html) == [] and not STORE.entries(white.pk).exists()


def test_a_new_symbol_is_asked_for_alone_and_a_removed_one_is_forgotten(white, client):  # noqa: F811
    write(white, r' + \Xi J')
    confirm(client, white, preview_page(client, white))
    page = write(white, r' + J \Upsilon')
    html = preview_page(client, white)
    assert asked(html) == [r'\Upsilon'] and noted(html) == ['J']
    confirm(client, white, html)
    assert json.loads(STORE.entry(white.pk, 'formulation', page).text)['symbols'] == ['J', r'\Upsilon']
    write(white, r' + \Xi J')
    assert asked(preview_page(client, white)) == [r'\Xi']


def test_only_symbols_the_formula_still_has_are_confirmed(white, client):  # noqa: F811
    '''The formula changed after the preview: the user has not seen the new symbol.'''
    write(white, r' + \Xi J')
    html = preview_page(client, white)
    write(white, r' + J \Upsilon')
    html = confirm(client, white, html)
    assert noted(html) == ['J'] and asked(html) == [r'\Upsilon']


@pytest.mark.parametrize('changed', [
    {'item': 'user:another'}, {'section': 'nothing'}, {'page': '99'}, {'page': 'x'}, {'symbols': '{'},
    {'symbols': '3'},
])
def test_a_request_that_does_not_fit_confirms_nothing(white, client, changed):  # noqa: F811
    write(white, r' + \Xi J')
    html = confirm(client, white, preview_page(client, white), **changed)
    assert asked(html) in (None, [r'\Xi', 'J']) and noted(html) == []
    assert asked(preview_page(client, white)) == [r'\Xi', 'J']


def test_only_who_may_change_answers_confirms(white, client, django_user_model):  # noqa: F811
    write(white, r' + \Xi J')
    html = preview_page(client, white)
    guest = django_user_model.objects.create_user('manager', password='x')
    Membership.objects.create(project=white, user=guest, role='guest')
    client.force_login(guest)
    data = fields(element(html, id='symbols-without-quantity'))
    client.post(PREVIEW_URL.format(white.pk), {**data, 'confirm-symbols': '1'})
    assert not STORE.entries(white.pk).exists()


def test_a_tab_that_gets_another_item_or_goes_loses_the_confirmation(white, client):  # noqa: F811
    page = write(white, r' + \Xi J')
    confirm(client, white, preview_page(client, white))
    identifier = white.values.get(snapshot=None, attribute__uri=f'{BASE_URI}domain/formulation/id', set_index=page,
                                  set_prefix='')
    assert STORE.entry(white.pk, 'formulation', page)
    identifier.delete()
    assert STORE.entry(white.pk, 'formulation', page) is None


@pytest.mark.parametrize('stored', ['', 'x', '[]', '{"item": 3, "symbols": []}', '{"item": "user:a", "symbols": ["J"]}'])
def test_a_record_that_does_not_fit_confirms_nothing(white, client, stored):  # noqa: F811
    page = write(white, r' + \Xi J')
    assert STORE.save(white.pk, 'formulation', page, stored)
    assert documentation_answers(white)[0]['formulation'][page]['SymbolsUnknown'] == [r'\Xi', 'J']


def test_without_the_attribute_the_symbols_are_only_reported(white, client):  # noqa: F811
    assert check_symbols_attribute() == []
    Attribute.objects.filter(uri=ATTRIBUTE).delete()
    [warning] = check_symbols_attribute()
    assert warning.id == 'MaRDMO.W006'
    write(white, r' + \Xi J')
    html = preview_page(client, white)
    assert asked(html) == [r'\Xi', 'J'] and export_button(html) == 'enabled'
    part = element(html, id='symbols-without-quantity')
    assert 'They do not prevent the export' in text(part) and not elements(part, tag='button')
    assert 'redirect_url' in export_page(client, white).json()


def test_a_checked_document_reports_them_as_hints(white):  # noqa: F811
    write(white, r' + \Xi J')
    result = services.check(services.read(white), duplicates=False)
    assert any(r'No symbol table defines "\Xi", "J"' in hint['message'] for hint in result['hints'])
    assert not any('No symbol table' in problem['message'] for problem in result['problems'])


def test_a_snapshot_of_the_project_carries_the_confirmation(white, client):  # noqa: F811
    write(white, r' + \Xi J')
    confirm(client, white, preview_page(client, white))
    Snapshot.objects.create(project=white, title='one')
    assert white.values.filter(attribute__uri=ATTRIBUTE).exclude(snapshot=None).count() == 1
