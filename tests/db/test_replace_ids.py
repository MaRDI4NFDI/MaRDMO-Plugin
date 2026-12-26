'''IDs of new portal items written back into the project after an export (ids.replace_ids).'''
import pytest

from MaRDMO.core.constants import BASE_URI
from MaRDMO.export.items import replace_ids
from tests.db.conftest import answer, save


def get(project, path, **fields):
    value = project.values.get(attribute__uri=f'{BASE_URI}domain/{path}', **fields)
    return value.external_id, value.text


@pytest.fixture
def exported(project):
    '''A model project after an export that created three items.'''
    model = project('mardmo-model-catalog')
    save(model,
         # quantity 0: user-defined, now a portal item
         answer('quantity/id', 'not found', external_id='user:alpha', set_index=0),
         answer('quantity/name', 'alpha', set_prefix='0'),
         answer('quantity/description', 'first quantity', set_prefix='0'),
         # quantity 1: from Wikidata, now a portal item; relations to quantities 0 and 2
         answer('quantity/id', 'concentration (amount per volume) [wikidata]',
                external_id='wikidata:Q3686031', set_index=1),
         answer('quantity/quantity-to-quantity/relatant', 'alpha (older description)',
                external_id='user:alpha', set_prefix='1', set_index=0),
         answer('quantity/quantity-to-quantity/relatant', 'beta (other quantity)',
                external_id='user:beta', set_prefix='1', set_index=1),
         # quantity 2: user-defined, not exported
         answer('quantity/id', 'not found', external_id='user:beta', set_index=2),
         answer('quantity/name', 'beta', set_prefix='2'),
         answer('quantity/description', 'other quantity', set_prefix='2'),
         # publication 0: entered twice as the same item (merged by the export)
         answer('publication/id', 'not found', external_id='user:paper', set_index=0),
         answer('publication/id', 'not found', external_id='user:paper-again', set_index=1),
         # its citation data: a new author (by ORCID), an author from Wikidata, a journal not exported
         answer('publication/author/id', 'user:author-orcid', set_index=0, collection_index=0),
         answer('publication/author/id', 'wikidata:Q42', set_index=0, collection_index=1),
         answer('publication/journal/id', 'user:journal-issn', set_index=0, collection_index=0),
         # and its language from Wikidata
         answer('publication/language/id', 'wikidata:Q1860', set_index=0, collection_index=0))
    replace_ids(model, {
        'Item0000000001': {'label': 'alpha', 'description': 'first quantity', 'old_id': 'user', 'new_qid': 'Q1',
                           'user_ids': ['user:alpha']},
        'Item0000000002': {'label': 'concentration', 'description': 'amount per volume',
                           'old_id': 'wikidata:Q3686031', 'new_qid': 'Q2'},
        'Item0000000003': {'label': 'A paper', 'description': 'scientific article', 'old_id': 'user',
                           'new_qid': 'Q3', 'user_ids': ['user:paper', 'user:paper-again']},
        'Item0000000004': {'label': 'Ada Lovelace', 'description': 'researcher (ORCID iD 0000-0001)', 'old_id': 'user',
                           'new_qid': 'Q4', 'user_ids': ['user:author-orcid']},
        'Item0000000005': {'label': 'Douglas Adams', 'description': 'writer', 'old_id': 'wikidata:Q42',
                           'new_qid': 'Q5'},
        'Item0000000006': {'label': 'English', 'description': 'West Germanic language', 'old_id': 'wikidata:Q1860',
                           'new_qid': 'Q6'},
    })
    return model


def test_user_defined_item_gets_its_portal_id(exported):
    assert get(exported, 'quantity/id', set_index=0) == ('mardi:Q1', 'alpha (first quantity) [mardi]')


def test_relations_to_the_item_get_its_portal_id(exported):
    '''Found by the ID; the text becomes the item's.'''
    assert get(exported, 'quantity/quantity-to-quantity/relatant', set_prefix='1', set_index=0) == (
        'mardi:Q1', 'alpha (first quantity) [mardi]')


def test_wikidata_item_gets_its_portal_id(exported):
    assert get(exported, 'quantity/id', set_index=1) == (
        'mardi:Q2', 'concentration (amount per volume) [mardi]')


def test_every_id_of_a_merged_item_gets_its_portal_id(exported):
    assert get(exported, 'publication/id', set_index=0) == ('mardi:Q3', 'A paper (scientific article) [mardi]')
    assert get(exported, 'publication/id', set_index=1) == ('mardi:Q3', 'A paper (scientific article) [mardi]')


def test_items_not_exported_stay_user_defined(exported):
    assert get(exported, 'quantity/id', set_index=2) == ('user:beta', 'not found')
    assert get(exported, 'quantity/quantity-to-quantity/relatant', set_prefix='1', set_index=1) == (
        'user:beta', 'beta (other quantity)')


def test_authors_of_publications_get_their_portal_id_in_the_citation_data(exported):
    '''Their ID is the text of a hidden answer: a second export does not create them again (#242).'''
    assert get(exported, 'publication/author/id', set_index=0, collection_index=0)[1] == 'mardi:Q4'
    assert get(exported, 'publication/author/id', set_index=0, collection_index=1)[1] == 'mardi:Q5'


def test_a_journal_not_exported_keeps_its_id(exported):
    assert get(exported, 'publication/journal/id', set_index=0, collection_index=0)[1] == 'user:journal-issn'


def test_the_language_of_a_publication_gets_its_portal_id_in_the_citation_data(exported):
    """Like authors and journals: a second export does not create it again."""
    assert get(exported, 'publication/language/id', set_index=0, collection_index=0)[1] == 'mardi:Q6'
