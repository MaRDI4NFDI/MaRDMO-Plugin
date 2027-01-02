'''Publications in a template of one's own (MARDMO_COMPONENTS with 'publication', components/embed.py).

A page with the identifier of a publication (a select question) and
questions for its title, authors, ORCID iDs, journal and so on.  The answers
of the portal and the citation services were recorded (``quick_lookup``), or are
prepared here where a service is slow, down or answers something unusual.
Any request to Wikidata, to a SPARQL endpoint or for a class fails the test.
'''
import time
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import pytest
import requests
from django.core.cache import cache
from rdmo.questions.models import Question

from MaRDMO.checks import COMPONENT_PROVIDER
from MaRDMO.components import dropdowns, embed
from MaRDMO.components.publication import lookup
from MaRDMO.components.publication.entities import Author, Journal, Publication
from MaRDMO.core.config import get_options
from MaRDMO.providers import ComponentProvider
from tests.db.test_embed import PREFIX, components, interview, question, smp, template, warnings  # noqa: F401

pytestmark = pytest.mark.django_db

LISTS = {'author', 'orcid', 'journal', 'issn'}
FILL = {name: f'{PREFIX}/domain/publication/{name}' for name in lookup.FIELDS}
LAKES = 'doi:10.1029/2023RG000816'                 # eleven authors, eight with an ORCID iD; not on the portal
DIJKSTRA = 'doi:10.1007/BF01386390'                # on the portal
ATTENTION = 'arxiv:1706.03762'                     # on the portal
# A preprint on the portal (Q7284325), which has the DOI of its journal article, too; the article is Q1755889
PREPRINT, ARTICLE_DE, ARTICLE_ZBL = 'arxiv:1803.07149', 'zbmath:7000289', 'zbmath:1406.35106'
ZENODO = 'zenodo:10684541'                         # on the portal
NOWHERE = 'doi:10.9999/mardmo.tests.nowhere'


@pytest.fixture(autouse=True)
def nothing_kept(monkeypatch):
    '''No cache between the tests, and no request a data management plan has no use for.'''
    def refused(*args, **kwargs):
        pytest.fail('Wikidata, SPARQL or the class check was asked')
    monkeypatch.setattr(dropdowns, 'publication_entrytypes', refused)
    for name in ('query_sparql', 'query_sparql_pool'):
        monkeypatch.setattr(f'MaRDMO.components.publication.utils.{name}', refused)
    cache.clear()
    yield
    cache.clear()


@pytest.fixture
def plan(components, settings):  # noqa: F811
    '''The template: every field of a publication, each in a question of the page.'''
    components['Publication'] = {'search': ['publication'], 'fill': dict(FILL)}
    settings.OPTIONSET_PROVIDERS = {**settings.OPTIONSET_PROVIDERS, 'Publication': COMPONENT_PROVIDER}
    catalog, page = template('plan', 'Publication')
    for order, name in enumerate(lookup.FIELDS, start=1):
        question(page, f'publication/{name}', order, is_collection=name in LISTS)
    return catalog


def options(typed, project=None):
    return ComponentProvider('Publication', 'OPTIONSET_PROVIDERS').get_options(project, typed)


@pytest.fixture
def pick(interview):  # noqa: F811
    '''Type an identifier and pick the first option, as the user does.'''
    def pick(typed):
        option = options(typed, interview.project)[0]
        interview.pick(option['id'], option['text'])
        return option['id']
    return pick


def filled(interview):  # noqa: F811
    '''``{field: text, or the list of texts of a list field}`` of the page.'''
    found = {}
    for value in interview.project.values.filter(snapshot=None).exclude(attribute__key='search').order_by(
            'collection_index'):
        name = value.attribute.key.rsplit('/', 1)[-1]
        if name in LISTS:
            assert value.collection_index == len(found.setdefault(name, []))
            found[name].append(value.text)
        else:
            assert name not in found
            found[name] = value.text
    return found


# --- With the recorded answers ------------------------------------------------------------------

@pytest.fixture
def recorded(portal, monkeypatch):
    '''The recorded answers; the services nobody waits for finish within the test, so that theirs are recorded, too.'''
    class Patient(ThreadPoolExecutor):
        def shutdown(self, wait=True, *, cancel_futures=False):
            super().shutdown(wait=True)
    monkeypatch.setattr(lookup, 'ThreadPoolExecutor', Patient)
    portal('quick_lookup')


def test_a_publication_the_portal_does_not_have(plan, interview, pick, recorded):  # noqa: F811
    interview.start(plan)
    assert pick(LAKES) == 'new:doi:10.1029/2023RG000816'
    found = filled(interview)
    assert found['title'].startswith('Lake Water Temperature Modeling in an Era of Climate Change')
    assert found['journal'] == ['Reviews of Geophysics'] and found['issn'] == ['8755-1209']
    assert found['year'] == '2024'
    # It has an article number instead of pages (#462)
    assert (found['volume'], found['issue'], found['pages']) == ('62', '1', 'e2023RG000816')
    # As the user typed it
    assert found['identifier'] == LAKES and found['link'] == 'https://doi.org/10.1029/2023RG000816'
    assert 'id' not in found
    # Each ORCID iD in the row of its author, an empty one for an author without
    assert len(found['author']) == len(found['orcid']) == 11
    assert dict(zip(found['author'], found['orcid'], strict=True))['S. Piccolroaz'] == '0000-0003-1796-7624'
    assert found['orcid'][1] == ''
    empty = interview.project.values.get(attribute__key='publication/orcid', collection_index=1)
    assert empty.is_empty


@pytest.mark.parametrize('typed, item, title, journal, year, link', [
    (DIJKSTRA, 'Q78129', 'A note on two problems in connexion with graphs', 'Numerische Mathematik', '1959',
     'https://doi.org/10.1007/BF01386390'),
    (ATTENTION, 'Q102015', 'Attention Is All You Need', None, '2017', 'https://arxiv.org/abs/1706.03762'),
    (ZENODO, 'Q6483241', 'MATH+ Manual for publication to Zenodo', None, '2024',
     'https://doi.org/10.5281/zenodo.10684541'),
    (PREPRINT, 'Q7284325', 'Fundamental Solutions and Gegenbauer Expansions', None, '2018',
     'https://arxiv.org/abs/1803.07149'),
    (ARTICLE_DE, 'Q1755889', 'Fundamental solutions and Gegenbauer expansions', 'SIGMA', '2018',
     'https://zbmath.org/?q=an:7000289'),
    (ARTICLE_ZBL, 'Q1755889', 'Fundamental solutions and Gegenbauer expansions', 'SIGMA', '2018',
     'https://zbmath.org/?q=an:1406.35106'),
])
def test_a_publication_on_the_portal(plan, interview, pick, recorded, typed, item, title, journal, year,  # noqa: F811
                                     link):
    interview.start(plan)
    assert pick(typed) == f'mardi:{item}'
    found = filled(interview)
    assert found['title'].startswith(title) and found['id'] == item and found['author']
    assert found['year'] == year and found['link'] == link
    assert found['identifier'] == ('doi:10.5281/zenodo.10684541' if typed == ZENODO else typed)
    assert ('journal' in found) == bool(journal)
    if journal:
        assert journal in found['journal'][0]
    if typed == DIJKSTRA:
        assert (found['volume'], found['issue'], found['pages']) == ('1', '1', '269-271')


def test_an_identifier_nobody_knows(plan, interview, pick, recorded):  # noqa: F811
    interview.start(plan)
    pick(LAKES)
    pick(NOWHERE)
    assert filled(interview) == {}


def test_the_dropdown(plan, recorded):
    [option] = options(DIJKSTRA)
    # The identifier is stored, so that an opened dropdown finds the publication again; the title is shown
    assert option['id'] == 'mardi:Q78129' and option['text'] == DIJKSTRA
    assert 'A note on two problems' in option['help']
    [option] = options(f' DOI: https://doi.org/{LAKES[4:]} ')
    assert option['text'] == LAKES and '>new<' in option['help']


@pytest.mark.parametrize('typed, reason', [
    ('doi:10.1', 'DOI must have the form'), ('doi:', None), ('zenodo:x', 'must be a number'), ('a title', None)])
def test_an_invalid_identifier_is_offered_with_the_reason_and_fills_in_nothing(
        plan, interview, typed, reason):  # noqa: F811
    interview.start(plan)
    found = options(typed)
    if reason is None:
        assert found == []
        return
    assert reason in found[0]['help']
    interview.pick(found[0]['id'], found[0]['text'])
    assert filled(interview) == {}


# --- With prepared answers ----------------------------------------------------------------------

UNKNOWN = SimpleNamespace(status_code=404)
DOWN = requests.exceptions.ConnectionError('down')


def author(label, orcid=None):
    return Author(id=None, label=label, description=None, orcid_id=orcid, zbmath_id=None, wikidata_id=None)


def paper(title='A paper', authors=('Ada Lovelace',), journal=None, issn=None, doi='10.1000/x'):
    return Publication(label=title, title=title, date='2020-01-00T00:00:00Z', reference={0: [get_options()['DOI'], doi]},
                       authors=[author(name) for name in authors],
                       journal=[Journal(id=None, issn=issn, label=journal, description='')] if journal or issn else [])


@pytest.fixture
def services(monkeypatch):
    '''The services' answers (``services['crossref'] = paper()``, a function, ``UNKNOWN``, ``DOWN``) and who was asked.'''
    answers = {**dict.fromkeys(lookup.DOI_SERVICES, UNKNOWN), 'orcid': {}, 'document': UNKNOWN, 'portal': [],
               'entity': None, 'asked': []}

    def ask(name, *args):
        answers['asked'].append(name)
        answer = answers[name]
        answer = answer() if callable(answer) else answer
        return SimpleNamespace(status_code=200, publication=answer) if isinstance(answer, Publication) else answer

    def orcids(doi):
        found = ask('orcid')
        if found is None:
            return None
        entries = [{'given-names': name.split()[0], 'family-names': name.split()[1], 'orcid-id': orcid}
                   for name, orcid in found.items()]
        return SimpleNamespace(status_code=200, json=lambda: {'expanded-result': entries})
    for name in lookup.DOI_SERVICES:
        monkeypatch.setitem(lookup._SERVICES, name, lambda doi, name=name: ask(name))
        monkeypatch.setattr(Publication, f'from_{name}', lambda response: response.publication)
    monkeypatch.setattr(lookup, 'get_orcids', orcids)
    monkeypatch.setattr(lookup, 'get_zbmath_document', lambda number: ask('document'))

    def find(scheme, identifier, failed=None, portal_only=False):
        assert portal_only
        return answers['portal'], []

    def entities_of(source, qids, props, **kwargs):
        answers['asked'].append('entity')
        if answers['entity'] is None:
            raise DOWN
        return {qids[0]: answers['entity']}
    monkeypatch.setattr(dropdowns, 'find_publications', find)
    monkeypatch.setattr(embed, 'entities_of', entities_of)
    return answers


def slowly(answer, seconds):
    def wait():
        time.sleep(seconds)
        return answer
    return wait


def test_another_publication_with_fewer_authors(plan, interview, pick, services):  # noqa: F811
    interview.start(plan)
    services['crossref'] = paper(authors=['Ada Lovelace', 'Emmy Noether', 'Kurt Gödel'], journal='Acta', issn='1234-5678')
    services['orcid'] = {'Emmy Noether': '0000-0001', 'Kurt Gödel': '0000-0002'}
    pick('doi:10.1000/x')
    assert filled(interview)['orcid'] == ['', '0000-0001', '0000-0002']
    # An edited author is overwritten
    interview.project.values.filter(text='Ada Lovelace').update(text='A. L.')
    services['crossref'], services['orcid'] = paper('Another', ['Emmy Noether'], doi='10.1000/y'), {}
    pick('doi:10.1000/y')
    assert filled(interview) == {'title': 'Another', 'author': ['Emmy Noether'], 'year': '2020',
                                 'identifier': 'doi:10.1000/y', 'link': 'https://doi.org/10.1000/y'}


@pytest.mark.parametrize('by', ['clearing', 'free text'])
def test_what_was_filled_in_goes_with_the_publication(plan, interview, pick, services, by):  # noqa: F811
    interview.start(plan)
    services['crossref'] = paper(authors=['Ada Lovelace', 'Emmy Noether'])
    services['orcid'] = {'Emmy Noether': '0000-0001'}
    pick('doi:10.1000/x')
    interview.type('publication/journal', 'my own')
    interview.pick('', '' if by == 'clearing' else 'something else')
    assert filled(interview) == {'journal': ['my own']}


@pytest.mark.parametrize('found, expected', [
    (('62', '1', '269-271'), {'volume': '62', 'issue': '1', 'pages': '269-271'}),
    ((7, None, 'e217'), {'volume': '7', 'pages': 'e217'}),
    ((None, None, None), {}),
])
def test_volume_issue_and_pages(plan, interview, pick, services, found, expected):  # noqa: F811
    interview.start(plan)
    services['crossref'] = paper()
    services['crossref'].volume, services['crossref'].issue, services['crossref'].page = found
    pick('doi:10.1000/x')
    assert {name: text for name, text in filled(interview).items() if name in ('volume', 'issue', 'pages')} == expected
    # Another publication without them
    services['crossref'] = paper('Another', doi='10.1000/y')
    pick('doi:10.1000/y')
    assert not {'volume', 'issue', 'pages'} & filled(interview).keys()


def test_titles_and_names_as_text(plan, interview, pick, services):  # noqa: F811
    interview.start(plan)
    services['crossref'] = paper('Über  <i>H</i><sup>2</sup> &amp; $L^2$,\n a < b', ['Kurt Gödel', ''], 'Z.&nbsp;Math')
    pick('doi:10.1000/x')
    found = filled(interview)
    assert found['title'] == 'Über H2 & $L^2$, a < b'
    assert found['author'] == ['Kurt Gödel'] and found['journal'] == ['Z. Math']


def test_a_journal_without_name_is_left_out(plan, interview, pick, services):  # noqa: F811
    interview.start(plan)
    services['datacite'] = paper(issn='1234-5678')
    pick('doi:10.1000/x')
    assert not {'journal', 'issn'} & set(filled(interview))


def test_a_link_to_an_unusual_doi():
    assert lookup.identifier_texts('doi', '10.1175/1520-0469(1963)020<0130:DNF>2.0.CO;2#x') == {
        'identifier': 'doi:10.1175/1520-0469(1963)020<0130:DNF>2.0.CO;2#x',
        'link': 'https://doi.org/10.1175/1520-0469(1963)020%3C0130:DNF%3E2.0.CO;2%23x'}


def test_a_thousand_authors_take_a_few_queries(plan, interview, pick, services, django_assert_max_num_queries):  # noqa: F811
    interview.start(plan)
    services['crossref'] = paper(authors=[f'Author No{number}' for number in range(1000)])
    services['orcid'] = {'Author No7': '0000-0007'}
    with django_assert_max_num_queries(150):
        pick('doi:10.1000/x')
    found = filled(interview)
    assert len(found['author']) == len(found['orcid']) == 1000 and found['orcid'][7] == '0000-0007'


# --- Slow and missing services ------------------------------------------------------------------

def quick(identifier='10.1000/x', scheme='doi', seconds=5):
    '''``(citation, seconds it took)``.'''
    start = time.monotonic()
    return lookup.quick_citation(scheme, identifier, start + seconds), time.monotonic() - start


def test_the_others_are_not_waited_for_once_crossref_has_it(services):
    services['crossref'] = paper('Crossref')
    services.update(dict.fromkeys(['datacite', 'zbmath', 'doi'], slowly(UNKNOWN, 1.5)))
    citation, seconds = quick()
    assert citation.title == 'Crossref' and seconds < 1
    # Kept: nobody is asked again
    services['asked'].clear()
    assert quick()[0].title == 'Crossref' and services['asked'] == []


def test_a_more_trusted_service_is_waited_for(services):
    services['crossref'], services['doi'] = slowly(paper('Crossref'), 0.3), paper('doi.org')
    assert quick()[0].title == 'Crossref'


def test_a_service_that_is_down_or_late_is_replaced_by_the_next_and_asked_again(services):
    services['crossref'], services['doi'] = DOWN, paper('doi.org')
    assert quick()[0].title == 'doi.org'
    services['crossref'] = slowly(paper('Crossref'), 1)
    citation, seconds = quick(seconds=0.3)
    assert citation.title == 'doi.org' and seconds < 0.9
    services['crossref'] = paper('Crossref')
    assert quick()[0].title == 'Crossref'


def test_a_more_trusted_service_is_not_waited_for_all_the_time(services, monkeypatch):
    monkeypatch.setattr(lookup, 'PATIENCE', 0.3)
    services['datacite'], services['doi'] = slowly(paper('DataCite'), 1.5), paper('doi.org')
    citation, seconds = quick('2301.01234', 'arxiv')
    assert citation.title == 'doi.org' and seconds < 1


def test_a_title_counts_more_than_the_order(services):
    services['crossref'], services['zbmath'] = paper(None), paper('zbMATH')
    assert quick()[0].title == 'zbMATH'
    cache.clear()
    services['zbmath'] = UNKNOWN
    assert quick()[0].reference


def test_orcid_late_or_down_leaves_the_names(services, monkeypatch):
    monkeypatch.setattr(lookup, 'ORCID_WAIT', 0.2)
    services['crossref'] = paper()
    for orcid in (slowly({'Ada Lovelace': '0000-0001'}, 1), None):
        services['orcid'] = orcid
        citation, seconds = quick()
        assert citation.authors[0].orcid_id is None and seconds < 0.9
    services['orcid'] = {'Ada Lovelace': '0000-0001'}
    assert quick()[0].authors[0].orcid_id == '0000-0001'


@pytest.mark.parametrize('scheme, identifier', [('arxiv', '2301.01234'), ('doi', '10.5281/zenodo.123')])
def test_arxiv_and_zenodo_are_asked_at_datacite(services, scheme, identifier):
    services['datacite'] = paper('DataCite')
    assert quick(identifier, scheme)[0].title == 'DataCite'
    assert {'crossref', 'zbmath'}.isdisjoint(services['asked'])


def test_a_zbmath_number(services):
    services['document'], services['orcid'] = paper('zbMATH'), {'Ada Lovelace': '0000-0001'}
    citation, _ = quick('7000289', 'zbmath')
    assert citation.title == 'zbMATH' and citation.authors[0].orcid_id == '0000-0001'
    assert set(services['asked']) == {'document', 'orcid'}
    # zbMATH may not show the title: the DOI has it
    cache.clear()
    services['document'], services['crossref'] = paper(None), paper('Crossref')
    assert quick('7000289', 'zbmath')[0].title == 'Crossref'
    cache.clear()
    services['document'] = DOWN
    assert quick('7000289', 'zbmath')[0] is None


def test_no_service_answers(plan, interview, pick, services):  # noqa: F811
    '''What belongs to the publication stays, what does not goes (as for items).'''
    interview.start(plan)
    services['crossref'] = paper()
    pick('doi:10.1000/x')
    before = filled(interview)
    cache.clear()
    services.update(dict.fromkeys(lookup.DOI_SERVICES, DOWN))
    pick('doi:10.1000/x')
    assert filled(interview) == before
    pick('doi:10.1000/y')
    assert filled(interview) == {}


def test_no_service_answers_for_a_portal_item(plan, interview, pick, services):  # noqa: F811
    '''What the portal knows is better than nothing, but replaces nothing that belongs to the item.'''
    interview.start(plan)
    services['portal'] = [{'id': 'mardi:Q5', 'text': 'On the portal (scientific article) [mardi]'}]
    services['entity'] = {'id': 'Q5', 'labels': {'en': {'value': 'On the portal'}}, 'claims': {}}
    services.update(dict.fromkeys(lookup.DOI_SERVICES, DOWN))
    pick('doi:10.1000/x')
    assert filled(interview) == {'title': 'On the portal', 'id': 'Q5', 'identifier': 'doi:10.1000/x',
                                 'link': 'https://doi.org/10.1000/x'}
    services['crossref'] = paper('Crossref')
    pick('doi:10.1000/x')
    complete = filled(interview)
    assert complete['title'] == 'Crossref' and complete['id'] == 'Q5'
    cache.clear()
    services['crossref'] = DOWN
    pick('doi:10.1000/x')
    assert filled(interview) == complete


def test_a_portal_item_picked_without_its_identifier(plan, interview, services):  # noqa: F811
    '''As an import or a script may write it: the portal says by which identifiers to look it up.'''
    from MaRDMO.core.config import get_properties  # noqa: PLC0415
    interview.start(plan)
    services['crossref'] = paper('Crossref', doi='10.1000/abc')
    services['entity'] = {'id': 'Q5', 'labels': {}, 'claims': {get_properties()['DOI']: [
        {'mainsnak': {'snaktype': 'value', 'datavalue': {'value': '10.1000/ABC'}}}]}}
    interview.pick('mardi:Q5', 'A title')
    found = filled(interview)
    assert found['title'] == 'Crossref' and found['id'] == 'Q5'
    # The portal has DOIs in upper case
    assert found['identifier'] == 'doi:10.1000/abc'


# --- The setting and the template ---------------------------------------------------------------

def test_both_components_in_one_template(plan, smp, interview, services, monkeypatch):  # noqa: F811
    assert warnings() == []
    services['crossref'] = paper()
    interview.start(smp)
    interview.pick('new:doi:10.1000/x')
    assert interview.project.values.count() == 1 and services['asked'] == []


@pytest.mark.parametrize('entry, expected', [
    ({'search': ['publication', 'software']}, 'an entry of its own'),
    ({'search': ['publication'], 'fill': {'label': f'{PREFIX}/domain/x'}}, "unknown field 'label'"),
    ({'search': ['software'], 'fill': {'title': f'{PREFIX}/domain/x'}}, "unknown field 'title'"),
    ({'search': ['publication'], 'fill': {'author': (f'{PREFIX}/domain/x', f'{PREFIX}/options/y')}},
     'one answer for each author'),
])
def test_a_mistake_in_the_setting(plan, components, entry, expected):  # noqa: F811
    components['Publication'] = entry
    [message] = warnings()
    assert message.startswith("MARDMO_COMPONENTS['Publication']") and expected in message


def test_a_question_for_the_authors_must_take_several_answers(plan, interview, pick, services):  # noqa: F811
    Question.objects.filter(attribute__key='publication/author').update(is_collection=False)
    Question.objects.filter(attribute__key='publication/title').update(is_collection=True)
    found = sorted(warnings())
    assert len(found) == 2 and 'author' in found[0] and 'one for each author' in found[0]
    assert 'title is not filled in' in found[1] and 'takes several answers' in found[1]
    interview.start(plan)
    services['crossref'] = paper()
    pick('doi:10.1000/x')
    assert not {'author', 'title'} & set(filled(interview))
