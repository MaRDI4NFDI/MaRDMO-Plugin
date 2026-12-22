'''The recorder keeps a service's answer, not a moment of its outage (tests/support/recordings.py).

429, 502, 503 and 504 are never recorded; another server error is asked
once more and recorded only if it comes again (the portal's TeX check
fails on some TeX every time, a 500 of a database outage went away: #386).
'''
import json

import pytest
import requests

from tests.support import recordings


class Answer:
    def __init__(self, status, text):
        self.status_code, self.text, self.headers = status, text, {'Content-Type': 'application/json'}


@pytest.fixture
def recorder(monkeypatch, tmp_path):
    '''``(send, answers, asked, saved)``: *answers* are what the service says, one per request, in turn.'''
    answers, asked = [], []

    def real(session, method, url, **kwargs):
        asked.append(url)
        return answers.pop(0)
    monkeypatch.setattr(recordings, 'REAL_REQUEST', real)
    monkeypatch.setattr(recordings, 'FOLDER', tmp_path)
    monkeypatch.setattr(recordings.time, 'sleep', lambda seconds: None)
    save = recordings.record(monkeypatch, ['recorder-test'])

    def send():
        return requests.Session().request('GET', 'https://example.org/api', params={'q': 'x'}).status_code

    def saved():
        recordings._WRITTEN.discard('recorder-test')
        save()
        return [(entry['status'], entry['body']) for entry in
                json.loads((tmp_path / 'recorder-test.json').read_text(encoding='utf-8'))]
    return send, answers, asked, saved


def test_a_server_error_that_goes_away_is_not_recorded(recorder):
    send, answers, asked, saved = recorder
    answers += [Answer(500, 'DBConnectionError'), Answer(200, '{"entities": {}}')]
    assert send() == 200 and len(asked) == 2
    assert saved() == [(200, '{"entities": {}}')]


def test_a_server_error_that_comes_again_is_the_answer(recorder):
    send, answers, asked, saved = recorder
    answers += [Answer(500, 'TypeError in WikiTexVC'), Answer(500, 'TypeError in WikiTexVC')]
    assert send() == 500 and len(asked) == 2
    assert saved() == [(500, 'TypeError in WikiTexVC')]


@pytest.mark.parametrize('status', [429, 502, 503, 504])
def test_a_busy_service_is_never_recorded(recorder, status):
    send, answers, asked, saved = recorder
    answers += [Answer(status, 'busy')]
    assert send() == status and len(asked) == 1
    assert saved() == []


def test_a_busy_answer_after_a_server_error_is_not_recorded(recorder):
    send, answers, asked, saved = recorder
    answers += [Answer(500, 'DBConnectionError'), Answer(503, 'busy')]
    assert send() == 503
    assert saved() == []


def test_other_answers_are_asked_once(recorder):
    send, answers, asked, saved = recorder
    answers += [Answer(404, 'not found')]
    assert send() == 404 and len(asked) == 1
    assert saved() == [(404, 'not found')]
