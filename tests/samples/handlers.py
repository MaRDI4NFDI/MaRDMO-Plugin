'''Fills in the page of a sample selected from the MaRDI Portal: name, description, mass, where it was taken from.'''
from dataclasses import dataclass, field
from functools import partial

from MaRDMO.components.fill.adders import add_relations_static
from MaRDMO.components.fill.base import BaseInformation, _RelatantSpec, _fetch_by_source, level_batch, name_pages
from MaRDMO.core.config import get_questions
from MaRDMO.core.constants import BASE_URI
from MaRDMO.core.entities import QueryBatch, Relatant
from MaRDMO.core.values import split_value
from MaRDMO.project.writes import value_editor

from .catalog import HERE


@dataclass
class Sample(QueryBatch):
    '''A sample as the query answers it.'''
    mass: str = ''
    taken_from: list[Relatant] = field(default_factory=list)

    @classmethod
    def from_query_single(cls, data):
        return cls(mass=data.get('mass', {}).get('value', ''),
                   taken_from=split_value(data=data, key='taken_from', transform=Relatant.from_query))


class Information(BaseInformation):
    '''The handlers of the samples questionnaire.'''

    _ENTITY_KEYS = ('Sample',)

    def __init__(self):
        self.questions = get_questions('samples')
        self.base = BASE_URI

    def sample(self, instance):
        '''A sample was selected: fill in its page.'''
        self._entry(instance, 'Sample', self._fill_sample_batch)

    @level_batch
    def _fill_sample_batch(self, project, items, catalog='', visited=None):
        if not items:
            return
        visited = set() if visited is None else visited
        sample = self.questions['Sample']
        found = _fetch_by_source(items, str(HERE / 'queries' / 'sample_mardi.sparql'),
                                 str(HERE / 'queries' / 'sample_wikidata.sparql'), Sample)
        name_pages(project, self.questions, items, found, 'Sample')
        for _, external_id, set_index in items:
            data = found.get(external_id)
            if not data:
                continue
            if data.mass:
                value_editor(project=project, uri=f'{self.base}{sample["Mass"]["uri"]}',
                             info={'text': data.mass, 'set_prefix': set_index})
            add_relations_static(project=project, data=data, props={'keys': ['taken_from']},
                                 index={'set_prefix': set_index},
                                 statement={'relatant': f'{self.base}{sample["taken-from"]["uri"]}'})
            self._hydrate_relatants(project, data, ['taken_from'], _RelatantSpec(
                question_id_uri=f'{self.base}{sample["ID"]["uri"]}', question_set_uri=f'{self.base}{sample["uri"]}',
                prefix='MS', fill_method=partial(self._fill, item_type='Sample',
                                                 batch_fill_method=self._fill_sample_batch),
                catalog=catalog, visited=visited, batch_fill_method=self._fill_sample_batch))
