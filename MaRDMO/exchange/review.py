'''The review of imported answers before an export to the MaRDI Portal (#361).

Answers imported with a ``provenance`` block (:mod:`MaRDMO.exchange.provenance`)
rest on a source that a person or a program read: ``stated`` in it or
``inferred`` from it.  Before such answers reach the portal, the user checks
them, page by page (a page is an item, the unit the portal receives), and
confirms it (:func:`MaRDMO.project.provenance.confirm`).

:func:`review` lists the pages that need it: those with a record whose
stated or inferred claims still hold, that is whose answers still have
their value at the import (:func:`MaRDMO.exchange.document.held_claims`).
It reads the answers each time, not events: a project edited where no
MaRDMO runs (another site of a multisite RDMO) is judged by what it holds.

- An answer the user changed is the user's own: it has no claim.  A page
  whose claims were all changed needs no confirmation.
- Claims taken from the MaRDI Portal or Wikidata (``external``) need none.
- A project imported without a ``provenance`` block has no records and
  needs none: it is the user's own data.
- A copied tab gets the record of its original, not confirmed
  (:func:`MaRDMO.project.records.copy_records`): its answers rest on the
  same source and need their own review.

:func:`pending` gives the pages of :func:`review` not confirmed yet: the
export waits for them.
'''
from rdmo.projects.models import Value

from ..project.records import DOMAIN
from .document import held_claims

__all__ = ['CHECKED', 'page_review', 'pending', 'review']

# The bases of the claims the user checks: what rests on the source
CHECKED = ('stated', 'inferred')

# The fields of a claim the review shows
_SHOWN = ('key', 'row', 'basis', 'evidence', 'reason')


def review(project):
    '''The pages of *project* with stated or inferred claims that still hold, in the catalog's order.

    Each is a dict with ``section`` (its key), ``page`` (its index),
    ``item`` (the item's ID), ``name`` (the tab's name as RDMO shows it),
    ``producer`` and ``date`` of the document, ``claims`` (``key``,
    ``row`` if on a row, ``basis``, ``evidence`` or ``reason``) and
    ``confirmed`` (``None``, or ``user`` and ``date``).
    '''
    pages = []
    for section, page, item, provenance, claims in held_claims(project):
        checked = [{key: claim[key] for key in _SHOWN if key in claim}
                   for claim in claims if claim.get('basis') in CHECKED]
        if not checked:
            continue
        pages.append({'section': section, 'page': page, 'item': item.get('id', ''),
                      'name': _tab_name(project, section, page), 'producer': provenance.producer,
                      'date': provenance.date, 'claims': checked, 'confirmed': provenance.confirmed})
    return pages


def pending(project):
    '''The pages of :func:`review` that nobody confirmed yet.'''
    return [page for page in review(project) if not page['confirmed']]


def page_review(project, section, page):
    '''The page *page* of *section* as :func:`review` lists it, or ``None`` if it needs no review.'''
    return next((entry for entry in review(project) if (entry['section'], entry['page']) == (section, page)), None)


def _tab_name(project, section, page):
    '''The name of the tab, as RDMO's tab bar shows it (the text of the section's answer).'''
    value = Value.objects.filter(project=project, snapshot=None, attribute__uri=f'{DOMAIN}{section}',
                                 set_prefix='', set_index=page).first()
    return (value.text if value else '') or ''
