'''Prepares the preview and the export of a samples documentation.'''
from MaRDMO.core.config import get_items, get_properties, get_url
from MaRDMO.export.items import unique_items
from MaRDMO.export.payload import GeneratePayload, tab_index
from MaRDMO.export.payload.bodies import quantity_amount
from MaRDMO.export.relations import resolve_relations
from MaRDMO.export.worker import CatalogExport

from .constants import preview_relations


class PrepareSamples(CatalogExport):
    '''The export worker of the samples module.'''
    catalog = 'samples'

    def preview(self, answers):
        resolve_relations(answers, preview_relations, {}, None)
        return answers

    def export(self, data, url):
        items, dependency = unique_items(data)
        payload = GeneratePayload(dependency=dependency, tabs=tab_index(data), user_items=items, url=url, wikibase={
            'items': get_items(), 'properties': get_properties(), 'relations': {}})
        payload.process_items()
        for entry in data.get('sample', {}).values():
            if not entry.get('ID'):
                continue
            payload.get_item_key(value=entry)
            payload.set_class('Material Sample')
            self._add_common_metadata(payload, 'sample')
            payload.add_answer(verb=self.properties['mass'], object_and_type=[
                {'amount': quantity_amount(entry.get('Mass')),
                 'unit': f'{get_url("mardi", "entity_uri")}/entity/{self.items["gram"]}'}, 'quantity'])
            payload.add_single_relation(statement={'relation': self.properties['taken from'], 'relatant': 'takenfrom'})
        payload.add_item_payload()
        payload.final_checks(get_url('mardi', 'api'))
        return payload.get_dictionary(), payload.dependency

    def _marked_entries(self, data):
        for entry in data.get('sample', {}).values():
            yield 'sample', entry
