'''Where the imported answers of a project come from (#359), stored as answers of the project.

A document of the exchange format may say who produced its answers and on
what evidence (its ``provenance`` block, :mod:`MaRDMO.exchange.provenance`).
When such a document is written into a project, each page that has claims
gets a record of :mod:`MaRDMO.project.records`: one answer of the project
for the attribute :data:`ATTRIBUTE`, which no question asks, its text the
record as JSON (:class:`Provenance`), its external ID
``provenance:<section>:<page>``.  So it lives and dies with the project, as
the baseline does (:mod:`MaRDMO.project.baseline`).

A record holds the page's item ID (its guard, as the baseline's QID), the
producer and date of the document, and its claims, each with the value of
its answer at the import.  Reading the project gives back the claims whose
answer still has that value (:func:`MaRDMO.exchange.document.read_document`):
an answer the user changed is the user's own.

A record may also say who confirmed the page and when (``confirmed``,
#361): the user checked the imported answers against the source.
:func:`confirm` sets it and :func:`unconfirm` takes it back; a new import
of the page writes a new record, without it.

- A page switched to another item, or deleted, loses its record
  (:func:`~MaRDMO.project.records.forget_page`); :func:`provenance_of` checks
  that the page still has the item.
- MaRDMO's own later writes change nothing: a claim is compared by value,
  not by the answer it was made on.
- A copied tab, within the project or taken over from another one, gets
  the claims of its original, with its own item and not confirmed
  (:func:`~MaRDMO.project.records.copy_records`, #361).

A record never breaks what MaRDMO does
(:meth:`~MaRDMO.project.records.PageRecords.safely`).  Without the attribute
(the questionnaire of this MaRDMO version is not imported) nothing is
recorded, which is logged once (``manage.py check`` warns,
:func:`MaRDMO.checks.check_provenance_attribute`); a record that cannot be
read counts as none.
'''
import json
from dataclasses import dataclass, field

from rdmo.projects.models import Value

from ..core.constants import BASE_URI
from .records import DOMAIN, PageRecords

__all__ = ['ATTRIBUTE', 'Provenance', 'confirm', 'provenance_of', 'record', 'recorded_pages', 'unconfirm']

# The attribute of the provenance's answers (in the questionnaire's attributes.xml, no question)
ATTRIBUTE = f'{BASE_URI}domain/mardmo-provenance'

# The fields of a claim a record keeps (the document's claim without its item, with the value at the import)
_CLAIM = ('key', 'row', 'basis', 'evidence', 'reason', 'verified', 'value')


@dataclass
class Provenance:
    '''The provenance of a page: its item's ID, who produced the document and when, and the claims on the page.

    *claims* are dicts with the keys of a claim of the document but
    ``item`` (``key``, ``row``, ``basis``, ``evidence``, ``reason``,
    ``verified``) and ``value``, what the answer was at the import.
    *confirmed* is ``None`` or who confirmed the page and when
    (``{'user': username, 'date': ISO time}``, #361).
    '''

    item: str
    producer: dict = field(default_factory=dict)
    date: str = ''
    claims: list = field(default_factory=list)
    confirmed: dict | None = None

    def dumps(self):
        data = {'item': self.item, 'producer': self.producer, 'date': self.date, 'claims': self.claims}
        if self.confirmed:
            data['confirmed'] = self.confirmed
        return json.dumps(data, ensure_ascii=False)

    @classmethod
    def loads(cls, text):
        '''The provenance of the JSON *text*, or ``None`` if it cannot be read.

        As for the baseline: RDMO's XML import or its API can bring in any
        text, and whatever does not have the shape MaRDMO writes counts as
        no record.
        '''
        try:
            data = json.loads(text or '')
        except (ValueError, TypeError):
            return None
        if not isinstance(data, dict):
            return None
        item, producer, date, claims = data.get('item'), data.get('producer'), data.get('date'), data.get('claims')
        if not (isinstance(item, str) and item and isinstance(producer, dict) and isinstance(date, str)
                and isinstance(claims, list) and all(map(_valid_claim, claims))):
            return None
        confirmed = data.get('confirmed')
        if confirmed is not None and not _valid_confirmation(confirmed):
            return None
        return cls(item=item, producer=producer, date=date, claims=claims, confirmed=confirmed)


def _valid_confirmation(confirmed):
    '''Whether *confirmed* (from JSON) has the shape :func:`confirm` writes.'''
    return (isinstance(confirmed, dict) and set(confirmed) == {'user', 'date'}
            and all(isinstance(confirmed[key], str) and confirmed[key] for key in confirmed))


def _valid_claim(claim):
    '''Whether *claim* (from JSON) has the shape :func:`record` writes.'''
    return (isinstance(claim, dict) and set(claim) <= set(_CLAIM) and isinstance(claim.get('key'), str)
            and 'value' in claim and (claim.get('row') is None or type(claim['row']) is int))


def record(project_id, section, page, provenance):
    '''Store the :class:`Provenance` *provenance* as the record of the page; ``False`` without the attribute.'''
    result = STORE.safely(STORE.save, project_id, section, page, provenance.dumps())
    return bool(result)


def provenance_of(project, section, page):
    '''The :class:`Provenance` of the page, if the page still has its item; else ``None``.'''
    return STORE.safely(_provenance_of, project, section, page)


def _provenance_of(project, section, page):
    entry = STORE.entry(getattr(project, 'pk', project), section, page)
    provenance = Provenance.loads(entry.text) if entry else None
    if provenance is None:
        return None
    holds = Value.objects.filter(project=project, snapshot=None, attribute__uri=f'{DOMAIN}{section}/id',
                                 set_prefix='', set_index=page, external_id=provenance.item).exists()
    return provenance if holds else None


def confirm(project, section, page, user, date):
    '''Note that *user* (a username) confirmed the page at *date* (ISO time); ``False`` if the page has no record.'''
    return bool(STORE.safely(_set_confirmed, project, section, page, {'user': user, 'date': date}))


def unconfirm(project, section, page):
    '''Take back the confirmation of the page; ``False`` if the page has no record.'''
    return bool(STORE.safely(_set_confirmed, project, section, page, None))


def _set_confirmed(project, section, page, confirmed):
    provenance = _provenance_of(project, section, page)
    if provenance is None:
        return False
    provenance.confirmed = confirmed
    project_id = getattr(project, 'pk', project)
    return STORE.save(project_id, section, page, provenance.dumps(), STORE.entry(project_id, section, page))


def recorded_pages(project):
    '''``{(section, page)}`` of the pages of *project* that have a record (whether it can be read or not).'''
    def pages():
        found = set()
        for external_id in STORE.entries(getattr(project, 'pk', project)).values_list('external_id', flat=True):
            key, section, page = (external_id.split(':') + ['', ''])[:3]
            if key == STORE.key and section and page.isdigit():
                found.add((section, int(page)))
        return found
    return STORE.safely(pages) or set()


class _ProvenanceRecords(PageRecords):
    '''The provenance of the pages: a page keeps it while it holds the item it was imported with.'''

    def forget(self, entry, value, deleted):
        provenance = Provenance.loads(entry.text)
        return deleted or provenance is None or provenance.item != (value.external_id or '')

    def copied(self, text, original, page, item):
        '''A copied tab rests on the same source: its claims, with the copy's item, not confirmed (#361).'''
        provenance = Provenance.loads(text)
        if provenance is None or provenance.item != original or not item:
            return None
        return Provenance(item=item, producer=provenance.producer, date=provenance.date,
                          claims=provenance.claims).dumps()


STORE = _ProvenanceRecords(ATTRIBUTE, 'provenance', 'where the imported answers come from')
'''The records of the provenance (:mod:`MaRDMO.project.records`).'''
