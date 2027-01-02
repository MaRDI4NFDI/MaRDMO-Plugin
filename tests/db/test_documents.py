'''"MaRDMO document (JSON)" in RDMO's export and import menus (#360).

A project of a documentation catalog is downloaded as its document of the
exchange format (what ``services.read`` returns, the reference document of
tests/data/exchange for an imported documentation); any other project gets
RDMO's error page.  The import (the second half) writes a document into an
existing project whose interview is still empty; a downloaded document is
imported unchanged (:func:`json_round_trip`).
'''
import json
from pathlib import Path

import pytest
from rdmo.projects.models import Membership

from MaRDMO import services
from tests.db.test_export import DOCUMENTATIONS, imported
from tests.support.contract import tagged

EXCHANGE = Path(__file__).resolve().parents[1] / 'data' / 'exchange'
API = '/api/v1/projects/projects'


def download(project):
    '''The download of the MaRDMO document (RDMO 3: the export's download()).'''
    return f'{API}/{project.pk}/exports/mardmo-document/download/'


def step(project):
    '''The import's step of RDMO's export and import area (RDMO 3's API: GET render, POST submit).'''
    return f'{API}/{project.pk}/imports/mardmo-document/'


@pytest.fixture
def owner(client, django_user_model):
    '''A logged-in user who owns the projects given to it.'''
    user = django_user_model.objects.create_user('owner', password='owner')
    client.force_login(user)

    def own(project):
        Membership.objects.create(project=project, user=user, role='owner')
        return project
    return own


def test_a_documentation_is_downloaded_as_its_document(project, owner, client):
    documentation = owner(imported(project, 'white_2006'))
    documentation.title = 'White "2006"'
    documentation.save()
    response = client.get(download(documentation))
    assert response.status_code == 200
    assert response['Content-Type'] == 'application/json; charset=utf-8'
    assert response['Content-Disposition'] == 'attachment; filename="White \\"2006\\".json"'
    document = json.loads(response.content)
    assert document == services.read(documentation)
    assert document == json.loads((EXCHANGE / 'white_2006.json').read_text())


def test_an_empty_documentation_is_an_empty_document(project, owner, client):
    algorithm = owner(project('mardmo-algorithm-catalog'))
    document = json.loads(client.get(download(algorithm)).content)
    assert (document['catalog'], document['items']) == ('mardmo-algorithm-catalog', [])


def test_a_search_has_no_document(project, owner, client):
    search = owner(project('mardmo-search-catalog'))
    response = client.get(download(search))
    assert response.status_code == 200 and response['Content-Type'].startswith('text/html')
    assert 'can be exported as a MaRDMO document' in response.content.decode()


def test_only_who_may_export_gets_the_document(project, client, django_user_model):
    documentation = project('mardmo-model-catalog')
    author = django_user_model.objects.create_user('author', password='author')
    Membership.objects.create(project=documentation, user=author, role='author')
    client.force_login(author)
    # RDMO 3's API does not show the export to who may not use it
    assert client.get(download(documentation)).status_code == 404


# The import (#360): only into an existing project whose interview is empty

from django.conf import settings  # noqa: E402
from django.core.files.uploadedfile import SimpleUploadedFile  # noqa: E402
import requests  # noqa: E402

from MaRDMO import documents  # noqa: E402
from MaRDMO.export.store import _progress_store  # noqa: E402
from tests.db.conftest import answer, save  # noqa: E402


def reference(name):
    return json.loads((EXCHANGE / f'{name}.json').read_text())


def upload(client, project, content, name='document.json'):
    '''The document chosen in MaRDMO's form of the import's step.'''
    data = content if isinstance(content, bytes) else json.dumps(content).encode()
    return client.post(step(project),
                       {'step': 'upload', 'uploaded_file': SimpleUploadedFile(name, data, 'application/json')})


def dropped(client, project, content, name='document.json'):
    '''The document dropped on RDMO's upload of the export and import area (of the project list without project).'''
    data = content if isinstance(content, bytes) else json.dumps(content).encode()
    url = f'{API}/{project.pk}/imports/' if project else f'{API}/imports/'
    return client.post(url, {'uploaded_file': SimpleUploadedFile(name, data, 'application/json')})


def page(response):
    '''The HTML of the import's step (RDMO's API answers {"html": …}), or of a page.'''
    if response.get('Content-Type', '').startswith('application/json'):
        return response.json().get('html', '')
    return response.content.decode()


def going_on(response):
    '''The page the import goes on to (RDMO's API answers {"redirect_url": …}).'''
    assert response.status_code == 200, response.content[:2000]
    return response.json()['redirect_url']


@pytest.fixture
def inline(monkeypatch):
    '''The import's job runs at once, in the test's thread and transaction.'''
    monkeypatch.setattr(documents, 'start', lambda function, *args: function(*args))


@pytest.fixture
def unreachable(monkeypatch):
    '''The portal does not answer: an item the document describes keeps the document's answers (#468).

    With the portal's answers: tests/db/test_import_additions.py.
    '''
    def fail(value):
        raise requests.ConnectionError('portal down')
    monkeypatch.setattr(services, 'FILL_WAITS', (0, 0))
    monkeypatch.setattr(services, 'HANDLER_MAP', {name: dict.fromkeys(handlers, fail)
                                                  for name, handlers in services.HANDLER_MAP.items()})


def test_a_document_is_imported_into_an_empty_project(project, owner, client, inline, unreachable):
    empty = owner(project('mardmo-model-catalog'))
    form = client.get(step(empty))
    assert form.status_code == 200 and 'enctype="multipart/form-data"' in page(form)
    summary = upload(client, empty, reference('white_2006'))
    assert summary.status_code == 200
    assert 'Total: 21 items' in page(summary) and '<td>Mathematical Models</td>' in page(summary)
    started = client.post(step(empty), {'step': 'import'})
    assert going_on(started).startswith('/services/progress/')
    job = going_on(started).split('/')[-2]
    assert _progress_store[job]['phase'] == 'done'
    # the portal's items could not be compared with the portal: the page after the import names them
    assert _progress_store[job]['redirect'] == f'/services/import/{job}/'
    assert services.read(empty) == tagged(reference('white_2006'))
    # the progress page speaks of the import, and the session's file is gone
    assert 'Import complete!' in page(client.get(going_on(started)))
    assert documents.SESSION_KEY not in client.session


def test_the_empty_values_of_an_opened_interview_are_cleared(project, owner, client, inline, unreachable):
    opened = owner(project('mardmo-model-catalog'))
    save(opened, answer('model/id', set_index=0), answer('model/name', set_index=0))
    assert not documents.has_answers(opened)
    upload(client, opened, reference('white_2006'))
    client.post(step(opened), {'step': 'import'})
    assert services.read(opened) == tagged(reference('white_2006'))


def test_a_project_with_answers_is_refused(project, owner, client):
    answered = owner(project('mardmo-model-catalog'))
    save(answered, answer('model/name', 'mine'))
    response = client.get(step(answered))
    assert 'has answers already' in page(response) and 'enctype' not in page(response)
    assert 'has answers already' in page(upload(client, answered, reference('white_2006')))
    assert answered.values.count() == 1


def test_the_project_list_shows_the_way_in(project, owner, client):
    way_in = 'A MaRDMO document is imported into an existing project whose questionnaire is still empty'
    assert way_in in page(client.get(f'{API}/imports/mardmo-document/'))
    # dropped on the upload of the project list, the document gets the way in as the upload's error
    response = dropped(client, None, reference('white_2006'))
    assert response.status_code == 400 and way_in in response.content.decode()


def test_a_document_dropped_on_rdmo_s_upload_goes_to_the_summary(project, owner, client, inline):
    empty = owner(project('mardmo-model-catalog'))
    response = dropped(client, empty, reference('white_2006'), name='white.json')
    assert response.status_code == 200 and response.json() == {'key': 'mardmo-document'}
    summary = page(client.get(step(empty)))
    assert 'Total: 21 items' in summary and 'white.json' in summary
    client.post(step(empty), {'step': 'import'})
    assert services.read(empty) == tagged(reference('white_2006'))


@pytest.mark.parametrize('content, message', [
    ({'format': 'mardmo-documentation/1', 'catalog': 'mardmo-algorithm-catalog', 'items': []},
     "catalog is 'mardmo-algorithm-catalog', not 'mardmo-model-catalog'"),
])
def test_what_does_not_fit_is_the_error_of_rdmo_s_upload(project, owner, client, content, message):
    empty = owner(project('mardmo-model-catalog'))
    response = dropped(client, empty, content)
    assert response.status_code == 400 and message in response.json()['uploaded_file'][1]
    assert documents.SESSION_KEY not in client.session


def test_rdmo_s_upload_refuses_a_project_with_answers(project, owner, client):
    answered = owner(project('mardmo-model-catalog'))
    save(answered, answer('model/name', 'mine'))
    response = dropped(client, answered, reference('white_2006'))
    assert response.status_code == 400 and 'has answers already' in response.content.decode()


def test_rdmo_s_upload_leaves_other_files_to_other_plugins(project, owner, client):
    empty = owner(project('mardmo-model-catalog'))
    response = dropped(client, empty, {'format': 'something/1'})
    assert response.status_code == 400 and 'cannot be imported' in response.content.decode()


@pytest.mark.parametrize('content, message', [
    (b'not json', 'The file is no JSON document.'),
    ({'format': 'something/1', 'items': []}, 'The file is no MaRDMO document'),
    ({'format': 'mardmo-documentation/1', 'catalog': 'mardmo-algorithm-catalog', 'items': []},
     "catalog is &#x27;mardmo-algorithm-catalog&#x27;, not &#x27;mardmo-model-catalog&#x27;"),
])
def test_what_is_no_document_of_the_catalog_stays_on_the_form(project, owner, client, content, message):
    empty = owner(project('mardmo-model-catalog'))
    response = upload(client, empty, content)
    assert message in page(response) and 'enctype="multipart/form-data"' in page(response)
    assert documents.SESSION_KEY not in client.session


def test_a_file_too_large_is_refused(project, owner, client, settings):
    settings.MARDMO_IMPORT_MAX_SIZE = 100
    empty = owner(project('mardmo-model-catalog'))
    assert 'The file is larger than 1 MB.' in page(upload(client, empty, reference('white_2006')))


def test_another_questionnaire_series_is_a_hint_of_the_summary(project, owner, client):
    empty = owner(project('mardmo-model-catalog'))
    document = {**reference('white_2006'), 'questionnaire': '1.0'}
    assert 'alert-warning' in page(upload(client, empty, document))


def test_claims_of_the_provenance_that_name_nothing_are_hints_of_the_summary(project, owner, client):
    '''A document with provenance goes to the summary as any other; a claim about no item is a hint (#359).'''
    empty = owner(project('mardmo-model-catalog'))
    document = {**reference('white_2006'), 'provenance': {
        'producer': {'name': 'test', 'version': '1'},
        'claims': [{'item': 'nowhere', 'key': 'name', 'basis': 'external'}]}}
    shown = page(upload(client, empty, document))
    assert 'alert-warning' in shown and 'Claim 1 of the provenance (nowhere, name)' in shown


def test_cancel_forgets_the_document(project, owner, client):
    empty = owner(project('mardmo-model-catalog'))
    upload(client, empty, reference('white_2006'))
    stored = client.session[documents.SESSION_KEY]['file']
    response = client.post(step(empty), {'cancel': 'Cancel', 'step': 'import'})
    assert response.json() == {'cancel': True}
    assert documents.SESSION_KEY not in client.session and not Path(stored).exists()
    assert 'could not be found any more' in page(
        client.post(step(empty), {'step': 'import'}))


def test_only_who_may_import_gets_the_form(project, client, django_user_model):
    empty = project('mardmo-model-catalog')
    author = django_user_model.objects.create_user('author', password='author')
    Membership.objects.create(project=empty, user=author, role='author')
    client.force_login(author)
    assert client.get(step(empty)).status_code == 404  # RDMO 3 does not show the import


def test_items_the_portal_does_not_answer_are_tried_again_and_named(project, owner, client, inline, monkeypatch):
    monkeypatch.setattr(services, 'FILL_WAITS', (0, 0))
    calls = []

    def unreachable(value):
        calls.append(value.external_id)
        raise requests.ConnectionError('portal down')
    monkeypatch.setitem(services.HANDLER_MAP, 'mardmo-model-catalog',
                        dict.fromkeys(services.HANDLER_MAP['mardmo-model-catalog'], unreachable))
    empty = owner(project('mardmo-model-catalog'))
    document = {'format': 'mardmo-documentation/1', 'catalog': 'mardmo-model-catalog',
                'items': [{'id': 'mardi:Q5', 'section': 'quantity'}]}
    upload(client, empty, document)
    started = client.post(step(empty), {'step': 'import'})
    job = going_on(started).split('/')[-2]
    assert calls == ['mardi:Q5'] * 3                                  # the first attempt and two more
    assert _progress_store[job]['redirect'] == f'/services/import/{job}/'
    result = client.get(f'/services/import/{job}/')
    assert result.status_code == 200 and '<td>Quantity</td>' in page(result)
    assert f'href="/projects/{empty.pk}/"' in page(result)
    assert empty.values.filter(external_id='mardi:Q5').exists()       # the item stays, with its ID


def test_answers_typed_after_the_summary_stop_the_import(project, owner, client, inline):
    empty = owner(project('mardmo-model-catalog'))
    upload(client, empty, reference('white_2006'))
    save(empty, answer('model/name', 'typed meanwhile'))             # answered between summary and import
    started = client.post(step(empty), {'step': 'import'})
    assert 'has answers already' in page(started)
    assert list(empty.values.values_list('text', flat=True)) == ['typed meanwhile']


def test_the_job_writes_nothing_of_a_document_that_cannot_be_written(project):
    empty = project('mardmo-model-catalog')
    documents.run_import('job', empty.pk, {'format': 'mardmo-documentation/1', 'catalog': 'mardmo-model-catalog',
                                           'items': [{'id': 'user:x', 'section': 'No such section'}]})
    job = _progress_store['job']
    assert (job['phase'], job['done']) == ('error', True)
    assert job['error'].startswith('Nothing was imported: ') and 'No such section' in job['error']
    assert not empty.values.exists()


def json_round_trip(documentation, project, client, own, answered=True):
    '''A new project of the catalog with the documentation's MaRDMO document, downloaded and imported as a user does.

    The download of the export menu, then "Import values" of a new empty
    project: the summary, the import (the job runs at once).  The import
    compares the portal items with the portal (the local Wikibase), which
    says the same.  If it does not answer (*answered*), they are named and
    keep their answers.  Either way the copy's document is the one
    downloaded.  The end-to-end round trip (tests/e2e/test_round_trip.py)
    does this with a project filled in from a local Wikibase.
    '''
    downloaded = client.get(download(own(documentation)))
    assert downloaded.status_code == 200, downloaded.content[:500]
    document = json.loads(downloaded.content)
    assert document['items']
    copied = own(project(documentation.catalog.uri.rsplit('/', 1)[-1]))
    summary = upload(client, copied, document)
    assert summary.status_code == 200 and 'name="step" value="import"' in page(summary), page(summary)[:2000]
    started = client.post(step(copied), {'step': 'import'})
    job = _progress_store[going_on(started).rstrip('/').rsplit('/', 1)[-1]]
    assert job['phase'] == 'done', job.get('error')
    described = [] if answered else [entry['id'] for entry in document['items'] if entry['id'].startswith('mardi:')]
    assert sorted(entry['id'] for entry in job['unfilled']) == sorted(described)
    again = json.loads(client.get(download(copied)).content)
    assert again == tagged(document)
    return copied


@pytest.mark.parametrize('name', DOCUMENTATIONS)
def test_a_downloaded_document_is_imported_unchanged(name, project, owner, client, inline, unreachable, monkeypatch):
    def no_request(*args, **kwargs):
        raise AssertionError(f'the import asked {args[1:3]}')
    monkeypatch.setattr(requests.Session, 'request', no_request)
    documentation = imported(project, name)
    copied = json_round_trip(documentation, project, client, owner, answered=False)
    assert services.read(copied) == tagged(services.read(documentation))


# A document another tool made (MaRDMO-LLM's import of a paper): documents.offer

from django.urls import include, path  # noqa: E402

from rdmo.projects.models import Project  # noqa: E402


def a_tool(request, pk):
    '''The view of a tool that made the document in the request's body.'''
    return documents.offer(request, Project.objects.get(pk=pk), json.loads(request.body), 'paper.pdf',
                           hints=['2 problems left'], source='a tool: run 7')


urlpatterns = [path('tool/<int:pk>/', a_tool), path('', include('tests.urls'))]


def offered(client, project, document):
    return client.post(f'/tool/{project.pk}/', json.dumps(document), content_type='application/json')


@pytest.fixture
def announced():
    '''The signals document_imported sent during the test: ``[(project id, source)]``.'''
    from MaRDMO.signals import document_imported
    sent = []

    def receiver(sender, project, source, **kwargs):
        sent.append((project.pk, source))
    document_imported.connect(receiver)
    yield sent
    document_imported.disconnect(receiver)


@pytest.mark.urls(__name__)
def test_a_tool_s_document_goes_through_the_summary_and_the_import(project, owner, client, inline, announced, unreachable):
    empty = owner(project('mardmo-model-catalog'))
    offer = offered(client, empty, reference('white_2006'))
    # the summary is the import's page: a reload (a change of language) shows it again
    assert offer.status_code == 302 and offer.url == f'/projects/{empty.pk}/transfer/imports/mardmo-document/'
    summary = client.get(step(empty))
    assert summary.status_code == 200
    assert 'What the document holds' in page(summary) and 'Total: 21 items' in page(summary)
    assert '2 problems left' in page(summary)
    # "Import" and "Cancel" go to MaRDMO's import (RDMO posts the form of the step), not back to the tool
    assert 'name="step" value="import"' in page(summary)
    client.cookies[settings.LANGUAGE_COOKIE_NAME] = 'de'      # as RDMO's switch of the language does
    german = page(client.get(step(empty)))
    assert 'Was das Dokument enthält' in german and '2 problems left' in german
    del client.cookies[settings.LANGUAGE_COOKIE_NAME]
    started = client.post(step(empty), {'step': 'import'})
    assert _progress_store[going_on(started).split('/')[-2]]['phase'] == 'done'
    assert services.read(empty) == tagged(reference('white_2006'))
    # the tool hears of it, with its own tag (to delete what it kept for the document)
    assert announced == [(empty.pk, 'a tool: run 7')]
    # once imported, the import's page refuses the filled project
    assert 'has answers already' in page(client.get(step(empty)))


def test_the_summary_of_an_upload_stays_until_import_or_cancel(project, owner, client):
    empty = owner(project('mardmo-model-catalog'))
    upload(client, empty, reference('white_2006'), name='white.json')
    again = page(client.get(step(empty)))
    assert 'Total: 21 items' in again and 'What the document holds' in again
    client.post(step(empty), {'cancel': 'Cancel'})
    assert 'enctype="multipart/form-data"' in page(client.get(step(empty)))


@pytest.mark.urls(__name__)
@pytest.mark.parametrize('document, message', [
    ({'format': 'something/1'}, 'is no MaRDMO document'),
    ({**reference('white_2006'), 'catalog': 'mardmo-algorithm-catalog'}, 'cannot be imported into this project'),
])
def test_a_tool_s_document_is_checked_as_an_upload(project, owner, client, document, message):
    empty = owner(project('mardmo-model-catalog'))
    response = offered(client, empty, document)
    assert message in page(response) and documents.SESSION_KEY not in client.session


@pytest.mark.urls(__name__)
def test_a_tool_s_document_is_refused_where_an_upload_is(project, owner, client, settings):
    answered = owner(project('mardmo-model-catalog'))
    save(answered, answer('model/name', 'mine'))
    assert 'has answers already' in page(offered(client, answered, reference('white_2006')))
    search = owner(project('mardmo-search-catalog'))
    assert 'documentation catalog' in page(offered(client, search, reference('white_2006')))
    settings.PROJECT_IMPORTS = {}
    assert 'not enabled on this instance' in page(offered(client, owner(project('mardmo-model-catalog')),
                                                          reference('white_2006')))


@pytest.mark.urls(__name__)
def test_only_who_may_import_gets_a_tool_s_summary(project, client, django_user_model):
    empty = project('mardmo-model-catalog')
    author = django_user_model.objects.create_user('author', password='author')
    Membership.objects.create(project=empty, user=author, role='author')
    client.force_login(author)
    assert offered(client, empty, reference('white_2006')).status_code == 403


def test_an_upload_is_announced_without_a_source(project, owner, client, inline, announced, unreachable):
    empty = owner(project('mardmo-model-catalog'))
    upload(client, empty, reference('white_2006'))
    client.post(step(empty), {'step': 'import'})
    assert announced == [(empty.pk, None)]


def test_a_document_that_cannot_be_written_is_not_announced(project, announced):
    empty = project('mardmo-model-catalog')
    documents.run_import('job', empty.pk, {'format': 'mardmo-documentation/1', 'catalog': 'mardmo-model-catalog',
                                           'items': [{'id': 'user:x', 'section': 'No such section'}]}, 'a tool')
    assert announced == []


def test_a_failing_receiver_does_not_stop_the_import(project, owner, client, inline, caplog, unreachable):
    from MaRDMO.signals import document_imported

    def broken(sender, **kwargs):
        raise RuntimeError('the tool is broken')
    document_imported.connect(broken)
    try:
        empty = owner(project('mardmo-model-catalog'))
        upload(client, empty, reference('white_2006'))
        started = client.post(step(empty), {'step': 'import'})
    finally:
        document_imported.disconnect(broken)
    assert _progress_store[going_on(started).split('/')[-2]]['phase'] == 'done'
    assert services.read(empty) == tagged(reference('white_2006'))
    assert 'the tool is broken' in caplog.text
