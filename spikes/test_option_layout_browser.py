"""Spike (#142): two ways to lay out MaRDMO's dropdown options, in the real interview.

A (spike of 2026-11-12): the option's text is the layout (HTML), the plain text travels in data-text and the
pre-save router stores it.  B: the text stays plain, the layout goes into the option's help with a CSS rule
that hides the plain text in laid-out options.  For each: the open list, what react-select announces to
screen readers on focus (aria-live), what is stored, what the filled field shows.  Local only:

    cd ~/Work/MaRDMO-Plugin
    BROWSER=1 QUESTIONNAIRE=~/Work/MaRDMO-Questionnaire/catalog SCREENSHOTS=/tmp/claude-1000/layout \\
        pytest dev-tests/spikes/test_option_layout_browser.py --force-enable-socket -p no:cacheprovider -q -s
"""
import html
import os

import pytest
from rdmo.projects.models import Membership
from rdmo.questions.models import Page

from MaRDMO import router
from MaRDMO.constants import BASE_URI
from django.contrib.staticfiles.handlers import StaticFilesHandler
from django.core.servers.basehttp import ThreadedWSGIServer
from django.db import connections
from django.test.testcases import LiveServerThread

from tests.browser.conftest import browser, page_as, screenshot  # noqa: F401
from tests.conftest import questionnaire  # noqa: F401
from tests.db.conftest import answer, django_db_setup, project, save  # noqa: F401

pytestmark = pytest.mark.skipif(not os.environ.get('BROWSER'), reason='BROWSER=1')


class OneAtATime(ThreadedWSGIServer):
    '''Each request in the server thread (which has the test's connection), one after another.'''

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Close every connection after its request: the browser's kept-open ones would block the next
        self.RequestHandlerClass = type('Closing', (self.RequestHandlerClass,), {'protocol_version': 'HTTP/1.0'})

    def process_request(self, request, client_address):
        try:
            self.finish_request(request, client_address)
        except Exception:  # noqa: BLE001
            self.handle_error(request, client_address)
        finally:
            self.shutdown_request(request)


class SingleThreaded(LiveServerThread):
    '''One request at a time: the interview sends several at once, and they share the test's connection.'''
    server_class = OneAtATime


@pytest.fixture
def server(db, settings):
    settings.ALLOWED_HOSTS = ['localhost']
    connection = connections['default']
    connection.inc_thread_sharing()
    thread = SingleThreaded('localhost', StaticFilesHandler, connections_override={'default': connection}, port=0)
    thread.daemon = True
    thread.start()
    thread.is_ready.wait()
    if thread.error:
        raise thread.error
    yield f'http://localhost:{thread.port}'
    thread.terminate()
    connection.dec_thread_sharing()

OPTIONS = [('mardi:Q5', 'mass (property of matter)'), ('wikidata:Q11423', 'mass (property of physical bodies)'),
           ('not found', 'new item')]
BADGES = {'mardi': ('mardi', '#dbe9ff', '#1a3d7c'), 'wikidata': ('wikidata', '#dcf3e3', '#1e5e33')}


def parts(text):
    label, _, description = text.partition(' (')
    return label, description.rstrip(')')


def badge(source):
    word, background, colour = BADGES[source]
    return (f'<span style="display:inline-block;background:{background};color:{colour};border-radius:3px;'
            f'padding:0 5px;margin-right:6px;font-size:80%;vertical-align:1px">{word}</span>')


def layout(label, description, source):
    return (f'{badge(source)}<span style="font-weight:600">{html.escape(label)}</span><br>'
            f'<span style="color:#6c757d;font-style:italic;font-size:90%;margin-left:2px">{html.escape(description)}</span>')


def variant_a(external_id, text):
    if external_id == 'not found':
        return {'id': external_id, 'text': text}
    label, description = parts(text)
    return {'id': external_id, 'help': '',
            'text': f'<span class="mardmo-option" data-text="{html.escape(text)}">'
                    f'{layout(label, description, external_id.split(":")[0])}</span>'}


HIDE = ('<style>.interview-select-option:has(.mardmo-option) > span:first-child {display: none}'
        '.interview-select-option:has(.mardmo-option) > span.ml-10 {margin-left: 0}</style>')


def variant_b(external_id, text):
    if external_id == 'not found':
        return {'id': external_id, 'text': text}
    label, description = parts(text)
    return {'id': external_id, 'text': text,
            'help': f'{HIDE}<span class="mardmo-option">{layout(label, description, external_id.split(":")[0])}</span>'}


@pytest.fixture
def interview(project, django_user_model, monkeypatch):  # noqa: F811
    documentation = project('mardmo-model-catalog')
    user = django_user_model.objects.create_user('owner', password='owner')
    Membership.objects.create(project=documentation, user=user, role='owner')
    save(documentation, answer('quantity', 'Q1', set_index=0))
    monkeypatch.setitem(router.HANDLER_MAP['mardmo-model-catalog'], f'{BASE_URI}domain/quantity/id',
                        lambda instance: None)
    page = Page.objects.filter(attribute__uri=f'{BASE_URI}domain/quantity',
                               sections__catalogs=documentation.catalog).first()
    return documentation, user, f'/projects/{documentation.pk}/interview/{page.pk}/'


@pytest.mark.parametrize('variant', ['A', 'B'])
def test_layout(interview, page_as, monkeypatch, variant, settings):
    settings.DEBUG = True
    documentation, user, url = interview
    make = variant_a if variant == 'A' else variant_b
    monkeypatch.setattr('MaRDMO.providers.MaRDMOProvider.get_options',
                        lambda self, project, search=None, user=None, site=None: [make(*o) for o in OPTIONS])
    if variant == 'A':
        original = router.assign_id

        def store_plain(instance):
            if instance.text and instance.text.startswith('<span class="mardmo-option" data-text="'):
                instance.text = html.unescape(instance.text.split('data-text="', 1)[1].split('"', 1)[0])
            original(instance)
        monkeypatch.setattr(router, 'assign_id', store_plain)

    page = page_as(user)
    if os.environ.get('APPLE'):
        # react-select announces the focused option itself only on Apple devices (VoiceOver)
        page.add_init_script("Object.defineProperty(navigator, 'platform', {get: () => 'MacIntel'});"
                             "Object.defineProperty(navigator, 'userAgentData', {get: () => ({platform: 'macOS'})})")
    messages = []
    page.on('console', lambda message: messages.append(message.text[:200]))
    page.on('pageerror', lambda error: messages.append(f'ERROR {error}'[:300]))
    response = page.request.get(f'/api/v1/projects/projects/{documentation.pk}/overview/')
    body = response.text()
    import re as _re
    print(f'\n{variant} overview:', response.status, _re.sub(r'\s+', ' ', _re.sub(r'<[^>]+>', ' ', body))[:1500])
    page.goto(url)
    page.wait_for_timeout(8000)
    screenshot(page, f'layout-{variant}-page', full_page=True)
    print(f'\n{variant} page text:', page.inner_text('body')[:600].replace('\n', ' | '))
    print(f'{variant} console:', messages[:8])
    select = page.locator('.react-select__input').first
    select.wait_for(timeout=20000)
    select.click()
    select.fill('mass')
    page.locator('.react-select__option').first.wait_for(timeout=20000)
    page.wait_for_timeout(300)
    screenshot(page, f'layout-{variant}-open')
    print(f'\n{variant} visible options:', page.locator('.react-select__option').all_inner_texts())
    page.keyboard.press('ArrowDown')
    page.wait_for_timeout(500)
    live = page.locator('#aria-context, [aria-live] span').all_text_contents()
    print(f'{variant} announced:', [t for t in live if t.strip() and 'results available' not in t])
    page.keyboard.press('Enter')
    page.wait_for_timeout(1500)
    screenshot(page, f'layout-{variant}-filled')
    stored = documentation.values.get(attribute__uri=f'{BASE_URI}domain/quantity/id', set_index=0)
    print(f'{variant} stored:', (stored.external_id, stored.text))
    print(f'{variant} field shows:', page.locator('.react-select__single-value').first.inner_text())
