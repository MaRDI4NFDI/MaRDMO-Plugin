'''The verdicts of the portal's TeX check (#165): valid, invalid, not reachable, failed.

Only "not reachable" asks to try again; a check that fails on a formula
(e.g. HTTP 500 for valid TeX, which the portal saves and renders) lets the
formula pass as not verified, as trying again would not help.
'''
import time

import pytest
import requests

from MaRDMO.components import tex_check
from MaRDMO.sources import portal as portal_api
from MaRDMO.components.tex_check import FAILED, UNAVAILABLE

# The portal's answer for b_{\mathrm{B}} (2026-11-16)
CRASH = ('{"message":"Error: exception of type TypeError: MediaWiki\\\\Extension\\\\Math\\\\WikiTexVC\\\\Nodes\\\\'
         'Fun1::getSubs(): Argument #1 ($subs) must be of type array, string given"}')


class Answer:
    def __init__(self, status, body):
        self.status_code, self.text = status, body

    def json(self):
        import json
        return json.loads(self.text)


@pytest.fixture
def portal(monkeypatch):
    '''The checker answers what a test gives it; returns the TeX of every request sent.'''
    sent, answers = [], {}

    def ask(method, url, data=None, **kwargs):
        sent.append(data['q'])
        answer = answers[data['q']]
        if isinstance(answer, Exception):
            raise answer
        return answer
    monkeypatch.setattr(portal_api, 'request_with_retry', ask)
    return answers, sent


@pytest.mark.parametrize('answer, verdict', [
    (Answer(200, '{"success": true, "checked": "x"}'), None),
    (Answer(400, '{"message": "unknown function \\\\foo"}'), 'unknown function \\foo'),
    (Answer(400, '{}'), 'syntax error'),
    (Answer(500, CRASH), FAILED),
    (Answer(200, 'not JSON'), FAILED),
    (Answer(200, '{"success": false}'), FAILED),
    (Answer(503, 'Service Unavailable'), UNAVAILABLE),
    (Answer(429, 'Too Many Requests'), UNAVAILABLE),
    (requests.exceptions.ConnectTimeout('timed out'), UNAVAILABLE),
])
def test_the_verdicts(portal, answer, verdict):
    answers, _ = portal
    answers[r'b_{\mathrm{B}}'] = answer
    assert tex_check.check_formulas([r'b_{\mathrm{B}}']) == {r'b_{\mathrm{B}}': verdict}


@pytest.mark.parametrize('answer, asked_again', [
    (Answer(200, '{"success": true}'), False),          # kept for a week
    (Answer(400, '{"message": "syntax error"}'), False),
    (Answer(500, CRASH), False),                         # kept for a day: asking again does not help
    (Answer(503, 'Service Unavailable'), True),          # not kept: the portal may answer shortly
])
def test_which_verdicts_are_kept(portal, answer, asked_again):
    answers, sent = portal
    answers['x'] = answer
    tex_check.check_formulas(['x'])
    tex_check.check_formulas(['x'])
    assert len(sent) == (2 if asked_again else 1)


# --- The note in the preview -------------------------------------------------------------------

@pytest.mark.parametrize('tex, hint', [
    (r'T(0) = T_\mathrm{init}', r'\mathrm'),
    (r'b_{\mathrm{B}} \equiv n_{\mathrm{B}}/m_{\mathrm{A}}', r'\mathrm'),
    (r'x_{ \operatorname{max}} + y_\mathrm{a}', r'\mathrm, \operatorname'),
    (r'c_T \, \mathrm{d}T = F \, \mathrm{d}t', None),            # \mathrm outside a subscript
    (r'T(0) = T_{\text{init}}', None),
])
def test_failure_hint(tex, hint):
    found = tex_check.failure_hint(tex)
    assert (found is None) if hint is None else (f'on {hint} in a subscript' in found and r'\text{…}' in found)


@pytest.mark.parametrize('tex, hints', [
    (r'\int_{\Omega} w \, \mathrm{d}X', ['lower limit of an integral']),
    (r'\int_{\Omega_{0}} w', ['lower limit of an integral']),
    (r'\int_{0}^{1} w', []), (r'\int_{-\infty} ^t w', []), (r'\int_\Omega w', []), (r'\sum_{\Omega} w', []),
    (r'\frac{\partial \bar{u}}{\partial t}', []), (r'c_{a} \mathbf{x}', []),
    (r'x_{0,\bar{a}} + y_\mathbf{b}', [r'on \bar, \mathbf in a subscript']),
    (r'\int_{\mathbb{R}} x_\mathrm{a}', [r'on \mathrm in a subscript; \text', r'on \mathbb in a subscript', 'lower limit']),
])
def test_failure_hint_of_integrals_and_fonts(tex, hints):
    found = tex_check.failure_hint(tex)
    assert (found is None) if not hints else all(hint in found for hint in hints)


def test_the_preview_tells_a_failed_check_from_an_unreachable_portal():
    from MaRDMO.templatetags.mardmo_tags import formula
    failed = formula(r'T_\mathrm{init}', FAILED)
    assert "TeX check failed on this formula; it is exported unchecked" in failed and r'\text{…}' in failed
    assert 'not verified' not in failed
    assert 'not verified by the MaRDI Portal' in formula(r'T_\mathrm{init}', UNAVAILABLE)
    assert 'subscript' not in formula(r'\frac{a}{b}', FAILED)


# --- One formula typed into the interview (#190) -------------------------------------------------

def test_a_formula_typed_is_checked_as_exported_and_with_the_same_cache(portal):
    answers, sent = portal
    answers[r'\R + x'] = Answer(200, r'{"success": true, "checked": "\\mathbb{R}+x"}')
    # The checker's form, for rendering what MathJax cannot render as typed
    assert tex_check.check_formula(r'\R + x') == {'state': tex_check.VALID, 'message': '',
                                                   'checked': r'\mathbb{R}+x'}
    # Checked on one line, as exported: a formula on two lines is the same
    assert tex_check.check_formula('\\R +\nx\n')['checked'] == r'\mathbb{R}+x'
    # The preview and the export do not ask again
    assert tex_check.check_formulas([r'\R + x']) == {r'\R + x': None}
    assert sent == [r'\R + x']


def test_a_formula_the_portal_rejects_has_its_message_and_the_environment_explained(portal):
    answers, _ = portal
    answers[r'\begin{gather} a \end{gather}'] = Answer(400, '{"message": "syntax error"}')
    result = tex_check.check_formula(r'\begin{gather} a \end{gather}')
    assert result['state'] == tex_check.INVALID and result['checked'] == ''
    assert result['message'].startswith('syntax error (gather is not supported; supported environments are aligned')


@pytest.mark.parametrize('answer', [Answer(503, 'Service Unavailable'), Answer(500, CRASH),
                                    requests.exceptions.ConnectTimeout('timed out')])
def test_without_a_verdict_nothing_for_the_user(portal, answer):
    answers, _ = portal
    answers['x'] = answer
    assert tex_check.check_formula('x') == {'state': tex_check.UNVERIFIED, 'message': '', 'checked': ''}


def test_nothing_to_check(portal):
    _, sent = portal
    assert tex_check.check_formula('  \n ')['state'] == tex_check.VALID and sent == []


# --- Which TeX check: the production MaRDI Portal's, unless another is configured

LOCAL = 'http://localhost:8080/w/rest.php/math/v0/check/tex'


@pytest.fixture
def configured(settings):
    '''MARDMO_PROVIDER with another TeX check (e.g. that of a local Wikibase).'''
    settings.MARDMO_PROVIDER = {'mardi': {**settings.MARDMO_PROVIDER['mardi'], 'tex_check': LOCAL}}


def test_the_portal_s_check_without_configuration():
    from MaRDMO.core.config import get_url
    from MaRDMO.core.constants import TEX_CHECK_URL
    assert get_url('mardi', 'tex_check') == TEX_CHECK_URL == 'https://portal.mardi4nfdi.de/w/rest.php/math/v0/check/tex'


def test_a_configured_check_is_asked(monkeypatch, configured):
    asked = []
    monkeypatch.setattr(portal_api, 'request_with_retry',
                        lambda method, url, **kwargs: asked.append(url) or Answer(200, '{"success": true}'))
    assert tex_check.check_formulas(['x']) == {'x': None}
    assert asked == [LOCAL]


def test_a_verdict_belongs_to_its_check(portal, settings):
    answers, sent = portal
    answers['x'] = Answer(200, '{"success": true}')
    tex_check.check_formulas(['x'])
    settings.MARDMO_PROVIDER = {'mardi': {**settings.MARDMO_PROVIDER['mardi'], 'tex_check': LOCAL}}
    tex_check.check_formulas(['x'])
    # Another check is asked again: its verdict is its own
    assert sent == ['x', 'x']


def test_unsupported_environments_are_named():
    assert 'multline' in tex_check.environment_hint(r'\begin{multline} a \end{multline}')
    assert tex_check.environment_hint(r'\begin{cases} a \end{cases}') is None


def test_many_unclosed_environments_are_read_in_linear_time():
    '''CodeQL py/polynomial-redos: "\\begin{" many times without "}" (some ms; quadratic, minutes).'''
    started = time.perf_counter()
    assert tex_check.environment_hint('\\begin{' * 100_000) is None
    assert time.perf_counter() - started < 2
