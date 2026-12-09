'''A new publication goes to the MaRDI Portal with all its identifiers, and is checked by them (#219).

Its DOI, arXiv ID and zbMATH numbers are its hidden reference answers.  The
export writes each one (an arXiv paper always its bare arXiv ID: other
scripts on the portal find preprints by it), the checks report a missing or
invalid one, and a publication with one of a portal item is that item.
'''
import pytest

from MaRDMO.core.config import get_options, get_properties
from MaRDMO.components.publication.worker import exported_identifiers
from MaRDMO.export.payload.validation import invalid_values
from MaRDMO.model.checks import ModelChecks
from MaRDMO.model.catalog import CATALOG_MODEL
from MaRDMO.export.problems import attach

OWN = 'user:6f1c2a3e-0000-4000-8000-000000000000'


def references(**identifiers):
    options = get_options()
    return {index: [options[key], text] for index, (key, text) in enumerate(identifiers.items())}


@pytest.mark.parametrize('identifiers, exported', [
    ({'DOI': '10.48550/arXiv.1803.07149'}, {'DOI': '10.48550/arXiv.1803.07149', 'ARXIV': '1803.07149'}),
    ({'DOI': '10.48550/arXiv.1803.07149', 'ARXIV': 'arXiv:1803.07149v2'},
     {'DOI': '10.48550/arXiv.1803.07149', 'ARXIV': '1803.07149'}),
    ({'ZBMATH_DE': '7000289'}, {'ZBMATH_DE': '7000289'}),
    ({'ZBMATH_ZBL': '1406.35106', 'DOI': ' 10.3842/SIGMA.2018.136 ', 'ZBMATH_DE': '7000289'},
     {'DOI': '10.3842/SIGMA.2018.136', 'ZBMATH_DE': '7000289', 'ZBMATH_ZBL': '1406.35106'}),
    ({'DOI': '10.1000/x', 'URL': 'https://example.org'}, {'DOI': '10.1000/x'}),
    # A Zenodo record also its record ID: the Zenodo importer takes care of the item then (#225)
    ({'DOI': '10.5281/zenodo.10688674'}, {'DOI': '10.5281/zenodo.10688674', 'ZENODO': '10688674'}),
    ({'DOI': '10.5281/ZENODO.10684541'}, {'DOI': '10.5281/ZENODO.10684541', 'ZENODO': '10684541'}),
])
def test_what_the_export_writes_for_a_new_publication(identifiers, exported):
    assert exported_identifiers(references(**identifiers)) == exported


def checked(publication):
    answers = {'publication': {0: {'ID': OWN, 'Tab': 'publication1', 'Anchor': 'page-publication-0', **publication}}}
    runner = ModelChecks()
    runner.publication(None, answers, CATALOG_MODEL)
    attach(answers, runner.err)
    return {field: [str(problem) for problem in found]
            for field, found in (answers['publication'][0].get('Problems') or {}).items()
            if not field.startswith('Relation')}


@pytest.mark.parametrize('publication, problems', [
    ({'Name': 'p'}, ['Missing Publication Identifier (DOI, arXiv ID or zbMATH number)']),
    ({'reference': references(ZBMATH_DE='7000289')},
     ['No citation found for the zbMATH number 7000289: check the zbMATH number, or open the preview again later']),
    ({'reference': references(DOI='10.48550/arXiv.1803.07149', ARXIV='1803.07149')},
     ['No citation found for the arXiv ID 1803.07149: check the arXiv ID, or open the preview again later']),
    ({'reference': references(ARXIV='1803.071'), 'Name': 'p'},
     ['Invalid Publication arXiv ID: arXiv ID must have the form YYMM.NNNNN (e.g. 2301.01234) or archive/YYMMNNN '
      '(e.g. math/0601001)']),
    ({'reference': references(ZBMATH_DE='7000289'), 'Name': 'p'}, None),
])
def test_the_checks_of_a_new_publication_by_its_identifiers(publication, problems):
    assert checked(publication).get('ID') == problems


def test_the_preview_names_a_publication_without_citation_by_its_identifier():
    from MaRDMO.templatetags.mardmo_tags import publication_name  # noqa: PLC0415
    assert publication_name({'reference': references(DOI='10.48550/arXiv.1803.07149', ARXIV='1803.07149')}) == (
        'arxiv:1803.07149')
    assert publication_name({'reference': references(ZBMATH_ZBL='1406.35106')}) == 'zbmath:1406.35106'
    assert publication_name({'Name': 'seg1d', 'reference': references(DOI='10.1000/x')}) == 'seg1d'


def test_the_export_refuses_an_invalid_arxiv_id_or_zbmath_number():
    properties = get_properties()
    dictionary = {'Item0000000001': {'id': '', 'label': 'p', 'statements': [
        [properties['arXiv ID'], 'external-id', '1803.071', []],
        [properties['zbMATH DE Number'], 'external-id', '7000289', []],
        [properties['zbMATH Open document ID'], 'external-id', '1406.351', []],
    ]}}
    errors = invalid_values(dictionary, properties)
    assert len(errors) == 2
    assert 'arXiv ID' in errors[0] and 'zbMATH number must be' in errors[1]


def test_other_publications_with_the_same_name_get_their_first_identifier_in_the_description():
    from MaRDMO.project.pages import distinguish_publications  # noqa: PLC0415
    pages = {index: {'ID': f'user:{index}', 'Name': 'Introduction', 'Description': 'scientific article',
                     'reference': refs}
             for index, refs in enumerate([references(DOI='10.1000/a'), references(ZBMATH_DE='7000289'),
                                           references(ARXIV='1803.07149')])}
    answers = distinguish_publications({'publication': pages})
    assert [page['Description'] for page in answers['publication'].values()] == [
        'scientific article', 'scientific article (zbMATH DE number 7000289)',
        'scientific article (arXiv ID 1803.07149)']


# --- A citation without title: exported without label, as the zbMATH importer does ------------

def test_a_publication_without_title_gets_no_label_but_its_description():
    from MaRDMO.export.payload import GeneratePayload  # noqa: PLC0415
    payload = GeneratePayload(url='https://portal.example.org', dependency={}, wikibase={'properties': {}})
    payload.state.dictionary = {
        'Item0000000001': {'id': '', 'label': '', 'description': 'scientific article (zbMATH DE number 7000289)',
                           'statements': []},
        'Item0000000002': {'id': '', 'label': 'seg1d', 'description': 'scientific article', 'statements': []},
    }
    payload.add_item_payload()
    untitled, titled = (payload.state.dictionary[key]['payload']['item'] for key in ('Item0000000001', 'Item0000000002'))
    assert untitled['labels'] == {} and untitled['descriptions'] == {'en': 'scientific article (zbMATH DE number 7000289)'}
    assert titled['labels'] == {'en': 'seg1d'}


def test_a_new_publication_with_a_citation_without_title_is_not_marked():
    assert checked({'reference': references(ZBMATH_DE='7000289'),
                    'Description': 'scientific article (zbMATH DE number 7000289)'}).get('ID') is None
