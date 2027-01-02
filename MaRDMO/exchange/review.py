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

from ..project.records import DOMAIN, page_answers, section_of
from .document import fields_of, held_claims
from .layout import layout
from .provenance import ID_KEY

__all__ = ['CHECKED', 'page_review', 'pending', 'review']

# The bases of the claims the user checks: what rests on the source
CHECKED = ('stated', 'inferred')

# The fields of a claim the review shows
_SHOWN = ('key', 'row', 'basis', 'evidence', 'reason')


def review(project):
    '''The pages of *project* with stated or inferred claims that still hold, in the catalog's order.

    Each is a dict with ``section`` (its key), ``title`` (the section's
    title, as the preview names sections), ``page`` (its index),
    ``item`` (the item's ID), ``name`` (the tab's name as RDMO shows it),
    ``label`` (the item's name on the page, ``''`` without),
    ``rdmo_page`` (the ID of RDMO's page of the section, ``None`` if the
    catalog has none), ``producer`` and ``date`` of the document,
    ``claims`` (``key``, ``row`` if on a row, ``basis``, ``evidence`` or
    ``reason``, and ``places``: where RDMO's questionnaire shows the answer,
    :func:`_places`) and ``confirmed`` (``None``, or ``user`` and ``date``).
    '''
    pages, sections, catalog = [], None, None
    for section, page, item, provenance, claims in held_claims(project):
        checked = [claim for claim in claims if claim.get('basis') in CHECKED]
        if not checked:
            continue
        if sections is None:
            sections = {section_of(entry.uri): entry for entry in layout(project.catalog).values()}
            catalog = _catalog(project.catalog)
        layout_section = sections[section]
        answers = list(page_answers(project, section, page).select_related('attribute'))
        shown = [{**{key: claim[key] for key in _SHOWN if key in claim},
                  'places': _places(layout_section, page, claim, answers, catalog['questions'])}
                 for claim in checked]
        pages.append({'section': section, 'title': layout_section.title, 'page': page, 'item': item.get('id', ''),
                      'name': _tab_name(project, section, page), 'label': _label(project, section, page),
                      'rdmo_page': catalog['pages'].get(layout_section.uri),
                      'producer': provenance.producer, 'date': provenance.date, 'claims': shown,
                      'confirmed': provenance.confirmed})
    return pages


def pending(project):
    '''The pages of :func:`review` that nobody confirmed yet.'''
    return [page for page in review(project) if not page['confirmed']]


def page_review(project, section, page):
    '''The page *page* of *section* as :func:`review` lists it, or ``None`` if it needs no review.'''
    return next((entry for entry in review(project) if (entry['section'], entry['page']) == (section, page)), None)


def _catalog(catalog):
    '''``{'questions': {attribute URI: [question IDs]}, 'pages': {attribute URI: page ID}}`` of *catalog*.'''
    questions, pages = {}, {}
    for question in catalog.questions:
        if question.attribute is not None:
            questions.setdefault(question.attribute.uri, []).append(question.id)
    for page in catalog.pages:
        if page.attribute is not None:
            pages.setdefault(page.attribute.uri, page.id)
    return {'questions': questions, 'pages': pages}


def _places(section, page, claim, answers, questions):
    '''Where RDMO's questionnaire shows the answer of *claim* on *page* of *section*: ``[{question, set}]``.

    RDMO 3 gives each question of a set the element ``question-help-<set>-<question>``,
    with ``<set>`` the set's prefix and index (``"0"``, ``"0-0"`` …) and, in a
    questionset, the questionset's ID before the question's.  A place has
    the question's ID and that ``<set>`` (``"0-0"``); a script finds the
    question by both.  The answers of a block's row lie in the row's set: the
    *n*-th row is the *n*-th block that has answers among *answers* (the
    page's), as the document counts them.  An answer no question asks (a
    publication's citation data) has no place.
    '''
    answers_of, groups, blocks = fields_of(section)
    key, row, block = claim['key'], claim.get('row'), None
    if key == ID_KEY:
        fields = [section.id_field]
    elif key in blocks:
        fields = list(blocks[key].values())
        uris = {field.uri: field for field in fields}
        filled = sorted({position[1] for value in answers if value.attribute.uri in uris
                         and (value.option_id or value.text)
                         for position in [uris[value.attribute.uri].position(value)] if position[0] == page})
        if row is None or not 1 <= row <= len(filled):
            return []
        block = filled[row - 1]
    elif key in groups:
        fields = list(groups[key].values())
    elif key in answers_of:
        field = answers_of[key]
        # A joined answer: the questions that have it, the others RDMO does not show (#440)
        given = {value.attribute.uri for value in answers if value.option_id or value.text}
        fields = [part for part in field.parts if part.uri in given] if field.parts else [field]
    else:
        return []
    places = []
    for field in fields:
        prefix, index, __ = field.storage(page, block or 0)
        where = (f'{prefix}|{index}' if prefix else str(index)).replace('|', '-')
        places += [{'question': question, 'set': where} for question in questions.get(field.uri, [])]
    return places


def _label(project, section, page):
    '''The name of the page's item (its answer of ``<section>/name``), or ``''``.'''
    value = Value.objects.filter(project=project, snapshot=None, attribute__uri=f'{DOMAIN}{section}/name',
                                 set_prefix=str(page)).first()
    return (value.text if value else '') or ''


def _tab_name(project, section, page):
    '''The name of the tab, as RDMO's tab bar shows it (the text of the section's answer).'''
    value = Value.objects.filter(project=project, snapshot=None, attribute__uri=f'{DOMAIN}{section}',
                                 set_prefix='', set_index=page).first()
    return (value.text if value else '') or ''
