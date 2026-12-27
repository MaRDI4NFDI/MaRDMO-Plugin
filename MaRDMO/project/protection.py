'''The protection of what MaRDMO loaded from the MaRDI Portal (#241, step 3).

An answer is *locked* if its page has a baseline
(:mod:`~MaRDMO.project.baseline`), curating the item is switched off
(:attr:`Baseline.curate <MaRDMO.project.baseline.Baseline.curate>`), and the
answer is in a place the baseline has: the same attribute, prefix and indices
(:func:`~MaRDMO.project.baseline.locked_places`).  A relation row is locked as
a whole (type, relatant, assumptions, roles: all of them are baseline places).
The page's own tab and ID answers stay free: choosing another item for the
page (e.g. a portal item as the template of a new one) changes no statement.
New places stay free where RDMO's questionnaire offers them, a new row or
block; inside a question with a locked answer RDMO offers no further entry
(decided 2026-12-27).

- **The look:** RDMO 3 greys out an answer whose ``disabled`` is set and hides
  its buttons.  The baseline sets ``disabled`` on exactly the locked answers of
  its page (:func:`~MaRDMO.project.baseline.lock`) whenever it or the switch
  changes; RDMO copies the flag with the answers (copies, imports, snapshots),
  as it copies the baseline.
- **The safety:** RDMO's value API does not enforce ``disabled``, so the router
  refuses changing and deleting locked answers through the questionnaire's
  value API (:func:`refuse_change`, :func:`refuse_deletion`), and keeps the
  flag as MaRDMO set it (:func:`keep_flag`).
- **The switch:** :func:`curate` switches curating an item on or off; switching
  off after changes is refused unless the user restores the baseline
  (:func:`changes`, :func:`restore`).
'''
from django.db.models import Q
from django.utils.translation import gettext_lazy as _
from rdmo.options.models import Option
from rdmo.projects.models import Value
from rest_framework.exceptions import ValidationError

from .baseline import STORE, baseline_of, is_own, loaded_pages, locked_places, page_answers
from .records import DOMAIN, page_of, section_of
from .writes import get_attribute, internal_write

MESSAGE = _('This answer was loaded from the MaRDI Portal and is protected. To change it, choose "Curate this item '
            'on the MaRDI Portal" above the questions of this tab.')


def _place_of(value):
    '''The place of the answer *value*: attribute URI, set_prefix, set_index, collection_index.'''
    return value.attribute.uri, value.set_prefix, value.set_index, value.collection_index


def is_locked(value):
    '''Whether the answer *value* is locked (see the module).'''
    if value.snapshot_id or value.attribute is None:
        return False
    section = section_of(value.attribute.uri)
    if not section or is_own(value.attribute.uri, value.set_prefix, section):
        return False
    baseline = baseline_of(value.project_id, section, page_of(value))
    return _place_of(value) in locked_places(baseline, section)


def _says(value):
    '''What the answer *value* says: its text, option and external ID.'''
    return value.text or '', value.option_id, value.external_id or ''


def keep_flag(value, stored):
    '''Keep ``disabled`` of the answer *value* as MaRDMO set it (*stored*: the answer as stored, or ``None``).

    RDMO's value API lets anyone set or clear the flag; in a MaRDMO catalog
    only MaRDMO sets it.
    '''
    value.disabled = bool(stored and stored.disabled)


def refuse_change(value, stored):
    '''Refuse saving *value* if it changes a locked answer, or makes a new one in a locked place.

    *stored* is the answer as stored (``None`` for a new answer).
    '''
    locked = is_locked(stored) and _says(stored) != _says(value) if stored is not None else is_locked(value)
    if locked:
        raise ValidationError({'text': [MESSAGE]})


def refuse_deletion(value):
    '''Refuse deleting *value* if it is locked (the questionnaire's deletion of one answer).'''
    if is_locked(value):
        raise ValidationError({'text': [MESSAGE]})


def _content(text, option, external_id):
    '''What an answer says, as the comparison sees it: an item by its ID, an option, or a text.'''
    return option or '', external_id or '', '' if external_id else (text or '').strip()


def changes(project, section, page):
    '''The places of the page's baseline whose answer now says something else, or is gone (sorted).

    The page's own tab and ID answers are not changes.  An item is compared
    by its ID: MaRDMO updates the texts of the answers that name it.
    '''
    baseline = baseline_of(project, section, page)
    if baseline is None:
        return []
    current = {_place_of(value): _content(value.text, value.option.uri if value.option else '', value.external_id)
               for value in page_answers(project, section, page).select_related('attribute', 'option')}
    return sorted(tuple(answer[:4]) for answer in baseline.answers
                  if not is_own(answer[0], answer[1], section) and current.get(tuple(answer[:4])) != _content(*answer[4:]))


def restore(project, section, page):
    '''Give the page's answers in the baseline's places what the baseline says (MaRDMO's own writes).'''
    baseline = baseline_of(project, section, page)
    if baseline is None:
        return
    with internal_write():
        for attribute, set_prefix, set_index, collection_index, text, option, external_id in baseline.answers:
            if is_own(attribute, set_prefix, section):
                continue
            Value.objects.update_or_create(
                project=project, snapshot=None, attribute=get_attribute(attribute), set_prefix=set_prefix,
                set_index=set_index, collection_index=collection_index,
                defaults={'text': text, 'external_id': external_id,
                          'option': Option.objects.filter(uri=option).first() if option else None})


def portal_pages(project):
    '''The project's pages of MaRDI Portal items with a baseline, for the bar of the questionnaire's tabs.

    Each is a dict with ``section``, ``page`` (its index), ``qid``,
    ``curate``, ``locked`` (how many answers are locked), ``changes`` (how
    many loaded answers say something else now), ``name`` (the tab's name as
    RDMO shows it), ``label`` (the item's name on the page) and ``rdmo_page``
    (the ID of RDMO's page of the section, ``None`` if the catalog has none).
    '''
    rdmo_pages = {}
    for rdmo_page in project.catalog.pages:
        if rdmo_page.attribute is not None:
            rdmo_pages.setdefault(rdmo_page.attribute.uri, rdmo_page.id)
    pages = []
    for (section, page), baseline in sorted(loaded_pages(project).items()):
        texts = dict(Value.objects.filter(project=project, snapshot=None).filter(
            Q(attribute__uri=f'{DOMAIN}{section}', set_prefix='', set_index=page)
            | Q(attribute__uri=f'{DOMAIN}{section}/name', set_prefix=str(page))).values_list('attribute__uri', 'text'))
        pages.append({'section': section, 'page': page, 'qid': baseline.qid, 'curate': baseline.curate,
                      'locked': len(locked_places(baseline, section)), 'changes': len(changes(project, section, page)),
                      'name': texts.get(f'{DOMAIN}{section}') or '', 'label': texts.get(f'{DOMAIN}{section}/name') or '',
                      'rdmo_page': rdmo_pages.get(f'{DOMAIN}{section}')})
    return pages


def curate(project, section, page, on):
    '''Switch curating the item of the page *on* or off; the baseline locks or unlocks its answers.

    Returns the page's :class:`~MaRDMO.project.baseline.Baseline`, or
    ``None`` if the page has none.  The caller checks :func:`changes` before
    switching off.
    '''
    baseline = baseline_of(project, section, page)
    if baseline is None:
        return None
    baseline.curate = on
    STORE.save(project.pk, section, page, baseline.dumps())
    return baseline
