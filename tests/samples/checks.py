'''The checks of the samples module.'''
from MaRDMO.export.checks import ChecksBase

from .constants import SECTION_NAMES


class SampleChecks(ChecksBase):
    '''ID, name and description, the mass, and the sample it was taken from.'''

    section_map = SECTION_NAMES
    page_sections = ('sample',)

    def run(self, project, data, catalog=None):
        self._start(project, data)
        self.id_name_description(project, data, catalog)
        for index, entry in data.get('sample', {}).items():
            page = self._page('sample', index, entry)
            if not entry.get('Mass'):
                self._missing('Material Sample', page, 'Missing Mass', 'Mass')
            self._check_optional_static(entry, page, 'RelationS', 'Material Sample', 'Material Sample')
        return self._finalise()
