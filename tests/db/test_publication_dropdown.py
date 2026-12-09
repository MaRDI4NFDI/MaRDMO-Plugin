'''The publication dropdown: a publication is selected by its identifier (#158).

The user types the identifier with its prefix (``doi:10.…``; ``arxiv:…``
and ``zbmath:…``, #219; ``zenodo:…``, #225); a title finds nothing.  A publication on the MaRDI Portal is offered as the
portal item only, one only on Wikidata as the Wikidata item, one found
nowhere as the identifier itself (a new publication, tagged "new").  An
identifier that is not valid is offered without asking anyone: saving it is
refused with the reason.  The searches of the portal and Wikidata were
recorded (``publication_dropdown``); the dropdown is asked through RDMO's
options API, as the interview does.
'''
import pytest
from rdmo.options.models import OptionSet
from rdmo.projects.models import Membership

from MaRDMO.core.ids import publication_identifier
from MaRDMO.components.dropdowns import option_help

DIJKSTRA = '10.1007/BF01386390'           # on the portal (Q78129) and on Wikidata (Q21694527)
SEG1D = '10.21105/joss.02404'             # only on Wikidata (Q106245557)
NOWHERE = '10.9999/mardmo.tests.nowhere'
# On the portal (Q4608560) with "<" and ">" percent-encoded, as imported
LORENZ = '10.1175/1520-0469(1963)020<0130:DNF>2.0.CO;2'
# An arXiv preprint on the portal (Q7284325, with the DOI of its journal version), and
# the journal article from zbMATH (Q1755889: DE number, Zbl number)
SIGMA_ARXIV, SIGMA_DE, SIGMA_ZBL = '1803.07149', '7000289', '1406.35106'
# An old arXiv ID on the portal (Q137131)
OLD_ARXIV = 'quant-ph/0108075'
# A Zenodo record the Zenodo importer brought (Q6483241, "MATH+ Manual for publication to Zenodo"): the
# portal item has the concept DOI (record 10684541) and the record IDs of the versions ("Zenodo ID")
ZENODO_CONCEPT, ZENODO_V2 = '10684541', '10688674'


@pytest.mark.parametrize('typed, identifier', [
    (f'doi:{DIJKSTRA}', ('doi', DIJKSTRA)),
    (f'  DOI: {DIJKSTRA} ', ('doi', DIJKSTRA)),
    (f'doi:https://doi.org/{DIJKSTRA}', ('doi', DIJKSTRA)),
    (f'doi: http://dx.doi.org/{DIJKSTRA}', ('doi', DIJKSTRA)),
    # A link is percent-encoded: its DOI is decoded
    ('doi:https://doi.org/10.1175/1520-0469(1963)020%3C0130:DNF%3E2.0.CO;2', ('doi', LORENZ)),
    ('doi:', ('doi', '')),
    (DIJKSTRA, None),                                  # no prefix
    (f'https://doi.org/{DIJKSTRA}', None),
    ('A note on two problems in connexion with graphs', None),
    ('zbmath:0092.16002', ('zbmath', '0092.16002')),   # a zbMATH number has no DOI of its own
    # A Zenodo record is its DOI (#225)
    (f'zenodo:{ZENODO_V2}', ('doi', f'10.5281/zenodo.{ZENODO_V2}')),
    (f'zenodo:https://zenodo.org/records/{ZENODO_V2}', ('doi', f'10.5281/zenodo.{ZENODO_V2}')),
    (f'Zenodo: 10.5281/zenodo.{ZENODO_V2}', ('doi', f'10.5281/zenodo.{ZENODO_V2}')),
    ('zenodo:manual', ('zenodo', 'manual')),           # no record ID
])
def test_the_identifier_of_what_is_typed(typed, identifier):
    assert publication_identifier(typed) == identifier


@pytest.fixture
def options(project, client, django_user_model, portal):
    '''The options of the publication dropdown for a text, as the interview asks for them.'''
    portal('publication_dropdown')
    user = django_user_model.objects.create_user('owner', password='owner')
    client.force_login(user)
    documentation = project('mardmo-model-catalog')
    Membership.objects.create(project=documentation, user=user, role='owner')
    optionset = OptionSet.objects.get(provider_key='Publication')

    def ask(text):
        response = client.get(f'/api/v1/projects/projects/{documentation.pk}/options/',
                              {'optionset': optionset.pk, 'search': text})
        assert response.status_code == 200
        return [(option['id'], option['text'], option.get('help', '')) for option in response.json()]
    return ask


def test_a_publication_on_the_portal_is_offered_as_the_portal_item_only(options):
    found = options(f'doi:{DIJKSTRA}')
    assert [(identifier, '>mardi<' in tag) for identifier, _, tag in found] == [('mardi:Q78129', True)]
    assert 'two problems in connexion with graphs' in found[0][1]


def test_a_publication_only_on_wikidata_is_the_wikidata_item(options):
    (identifier, text, tag), = options(f'doi:{SEG1D}')
    assert identifier == 'wikidata:Q106245557' and '>wikidata<' in tag and text.startswith('seg1d')


def test_a_publication_found_nowhere_is_new(options):
    assert options(f'doi:{NOWHERE}') == [(f'new:doi:{NOWHERE}', f'doi:{NOWHERE}', option_help('new:doi:', f'doi:{NOWHERE}'))]


def test_the_case_of_a_doi_does_not_matter(options):
    assert [identifier for identifier, _, _ in options(f'doi:{DIJKSTRA.lower()}')] == ['mardi:Q78129']


def test_an_invalid_doi_is_offered_without_a_search(options, monkeypatch):
    monkeypatch.setattr('MaRDMO.components.dropdowns.find_publications', lambda *args: pytest.fail('searched'))
    assert options('doi:11.1000/x') == [('new:doi:11.1000/x', 'doi:11.1000/x', option_help('new:doi:', 'doi:11.1000/x'))]


@pytest.mark.parametrize('typed', [DIJKSTRA, 'A note on two problems', 'doi:'])
def test_no_identifier_no_options(options, typed):
    assert options(typed) == []


def test_a_doi_the_portal_has_percent_encoded_is_the_portal_item(options):
    assert [identifier for identifier, _, _ in options(f'doi:{LORENZ}')] == ['mardi:Q4608560']


def test_the_forms_of_a_doi_on_the_portal():
    from MaRDMO.sources.portal import portal_doi_forms# noqa: PLC0415
    assert portal_doi_forms(DIJKSTRA) == [DIJKSTRA]
    assert portal_doi_forms(LORENZ) == [LORENZ, '10.1175/1520-0469(1963)020%3C0130:DNF%3E2.0.CO;2']
    # The check character of old DOIs
    assert portal_doi_forms('10.1002/(SICI)1097-4636(199907)46:1<1::AID-JBM1>3.0.CO;2-#')[1] == (
        '10.1002/(SICI)1097-4636(199907)46:1%3C1::AID-JBM1%3E3.0.CO;2-%23')


@pytest.mark.parametrize('typed, found', [
    (f'arxiv:{SIGMA_ARXIV}', 'mardi:Q7284325'),
    (f'arxiv:https://arxiv.org/abs/{SIGMA_ARXIV}v2', 'mardi:Q7284325'),
    (f'doi:10.48550/arXiv.{SIGMA_ARXIV}', 'mardi:Q7284325'),
    (f'arxiv:{OLD_ARXIV}', 'mardi:Q137131'),
    (f'zbmath:{SIGMA_DE}', 'mardi:Q1755889'),
    (f'zbmath:Zbl {SIGMA_ZBL}', 'mardi:Q1755889'),
    # The Zenodo importer's item: by its concept DOI, and by a version (its "Zenodo ID", #225)
    (f'zenodo:{ZENODO_CONCEPT}', 'mardi:Q6483241'),
    (f'zenodo:{ZENODO_V2}', 'mardi:Q6483241'),
    (f'doi:10.5281/zenodo.{ZENODO_V2}', 'mardi:Q6483241'),
])
def test_a_publication_is_found_by_its_arxiv_id_or_zbmath_number(options, typed, found):
    assert [identifier for identifier, _, _ in options(typed)] == [found]


# On the portal (Q6875803) by its DE number 8144013 only: zbMATH gave it its Zbl number later
LATE_ZBL = '1577.49029'
# Twice on the portal (two zbMATH documents of one paper): Q576995 and Q4477317
TWICE = '10.1007/BF02959473'


def test_a_zbl_number_the_portal_does_not_have_is_found_by_the_de_number(options):
    assert [identifier for identifier, _, _ in options(f'zbmath:{LATE_ZBL}')] == ['mardi:Q6875803']


def test_several_portal_items_come_lowest_qid_first_as_the_duplicate_check_takes_it(options):
    assert [identifier for identifier, _, _ in options(f'doi:{TWICE}')] == ['mardi:Q576995', 'mardi:Q4477317']


@pytest.mark.parametrize('typed, new', [('arxiv:2301.123', 'new:arxiv:2301.123'),
                                        ('zbmath:1332.6005', 'new:zbmath:1332.6005'),
                                        ('zenodo:manual', 'new:zenodo:manual')])
def test_an_invalid_arxiv_id_or_zbmath_number_is_offered_without_a_search(options, monkeypatch, typed, new):
    monkeypatch.setattr('MaRDMO.components.dropdowns.find_publications', lambda *args: pytest.fail('searched'))
    assert [identifier for identifier, _, _ in options(typed)] == [new]


def test_the_statements_a_publication_is_searched_by(settings):
    from MaRDMO.components.dropdowns import publication_statements  # noqa: PLC0415
    assert publication_statements('arxiv', SIGMA_ARXIV) == {
        'mardi': f'P21={SIGMA_ARXIV}|P27=10.48550/ARXIV.{SIGMA_ARXIV}', 'wikidata': f'P818={SIGMA_ARXIV}'}
    assert publication_statements('zbmath', SIGMA_ZBL) == {'mardi': f'P225={SIGMA_ZBL}', 'wikidata': f'P894={SIGMA_ZBL}'}
    # Wikidata has no DE numbers
    assert publication_statements('zbmath', SIGMA_DE) == {'mardi': f'P1451={SIGMA_DE}', 'wikidata': None}
    assert publication_statements('doi', DIJKSTRA) == {'mardi': f'P27={DIJKSTRA}', 'wikidata': f'P356={DIJKSTRA}'}
    # A Zenodo DOI also by its record ID ("Zenodo ID": P227 on the portal, P4901 on Wikidata, #225)
    assert publication_statements('doi', f'10.5281/zenodo.{ZENODO_V2}') == {
        'mardi': f'P27=10.5281/zenodo.{ZENODO_V2}|P227={ZENODO_V2}',
        'wikidata': f'P356=10.5281/ZENODO.{ZENODO_V2}|P4901={ZENODO_V2}'}


# A data set on the portal (Q5978397, the Vostok ice core record): not a publication (#224)
VOSTOK = '10.3334/CDIAC/ATG.009'


def test_what_is_not_a_publication_is_not_offered_but_new_with_what_it_is(options):
    (identifier, text, help_text), = options(f'doi:{VOSTOK}')
    assert (identifier, text) == (f'new:doi:{VOSTOK}', f'doi:{VOSTOK}')
    assert help_text.startswith(option_help(f'new:doi:{VOSTOK}', f'doi:{VOSTOK}'))
    assert 'The MaRDI Portal has this as &quot;data set&quot;, not as a publication' in help_text


def test_publications_are_offered_as_before(options):
    assert [identifier for identifier, _, _ in options(f'doi:{DIJKSTRA}')] == ['mardi:Q78129']
    assert [identifier for identifier, _, _ in options(f'doi:{SEG1D}')] == ['wikidata:Q106245557']
