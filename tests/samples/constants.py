'''The tables of the samples module, and the portal's IDs of its item types and properties (invented).'''
from MaRDMO.core.config import get_questions
from MaRDMO.core.constants import BASE_URI

ITEMS = {'material sample': 'Q99000001', 'material sample profile': 'Q99000002', 'gram': 'Q99000003'}
PROPERTIES = {'mass': 'P99001', 'taken from': 'P99002'}

SECTION_NAMES = {'sample': 'Material Sample'}


def get_uri_prefix_map():
    '''The section of the items each relation question names, by the question's attribute URI.'''
    sample = get_questions('samples')['Sample']
    return {f'{BASE_URI}{sample["taken-from"]["uri"]}': {
        'question_set': f'{BASE_URI}{sample["uri"]}',
        'question_id': f'{BASE_URI}{sample["ID"]["uri"]}',
        'prefix': 'MS',
    }}


preview_relations = [
    {'from_idx': 'sample', 'to_idx': 'sample', 'relation': None, 'old_name': 'takenfrom', 'new_name': 'RelationS'},
]
