'''The protection of the tabs MaRDMO loaded from the MaRDI Portal (#241, step 3; #468).

A page is *locked* if it has a baseline (:mod:`~MaRDMO.project.baseline`) and
curating its item is switched off
(:attr:`Baseline.curate <MaRDMO.project.baseline.Baseline.curate>`): nothing on
it can be changed, deleted or added, whatever the kind of item (decided
2027-01-02, #468).  What counts is the page the user works on: a relation to a
locked item can be added on the page of a new or a curated one.  The page's
own tab and ID answers stay free: choosing another item for the page (e.g. a
portal item as the template of a new one) changes no statement.

An answer is *locked* if it is in a place the baseline of a locked page has:
the same attribute, prefix and indices
(:func:`~MaRDMO.project.baseline.locked_places`).  Any other answer of a locked
page is an *addition* (:func:`additions`): from an import, or from a project
made before #468.  It is kept and can be removed.  The export waits until the
user curates the item or restores what was loaded (:func:`added_pages`), also
where a loaded answer says something else (MaRDMO 0.8.x locked nothing).

- **The look:** RDMO 3 greys out an answer whose ``disabled`` is set and hides
  its buttons.  The baseline sets ``disabled`` on exactly the locked answers of
  its page (:func:`~MaRDMO.project.baseline.lock`) whenever it or the switch
  changes; RDMO copies the flag with the answers (copies, imports, snapshots),
  as it copies the baseline.
- **The safety:** RDMO's value API does not enforce ``disabled``, so the router
  refuses changing and deleting locked answers, and adding any, through the
  questionnaire's value API (:func:`refuse_change`, :func:`refuse_deletion`),
  and keeps the flag as MaRDMO set it (:func:`keep_flag`).
- **The switch:** :func:`curate` switches curating an item on or off; switching
  off after changes or additions is refused unless the user restores the
  baseline (:func:`changes`, :func:`restore`).
- **MaRDMO's own change of a locked tab:** a relation the user removed on a
  curated tab is deleted on the portal, also when the portal stores it on
  another item (#241, PR 4).  A locked tab of that item that still gives it
  loses the row afterwards (:func:`remove_row`): the lock means that the tab
  shows the portal, and the portal no longer has it.
- **An ID that does not fit any more:** a quantity that became a quantity
  kind (or the other way round) loses its QUDT ID on the portal; the tab
  loses it too once the export is through (:func:`remove_reference`).
'''
from django.apps import apps
from django.db.models import Q
from django.utils.translation import gettext_lazy as _
from rdmo.options.models import Option
from rdmo.projects.models import Value
from rest_framework.exceptions import ValidationError

from ..core.constants import BASE_URI
from .baseline import STORE, baseline_of, is_own, loaded_pages, locked_places, page_answers
from .records import DOMAIN, page_of, section_of
from .writes import get_attribute, internal_write

MESSAGE = _('This answer was loaded from the MaRDI Portal and is protected. To change it, choose "Curate this item '
            'on the MaRDI Portal" above the questions of this tab.')


ADD_MESSAGE = _('This tab is an item of the MaRDI Portal and is locked. To add something, choose "Curate this item '
                'on the MaRDI Portal" above the questions of this tab.')


def _place_of(value):
    '''The place of the answer *value*: attribute URI, set_prefix, set_index, collection_index.'''
    return value.attribute.uri, value.set_prefix, value.set_index, value.collection_index


def is_locked(value):
    '''Whether the answer *value* is locked (see the module).'''
    places = _places_if_locked(value)
    return places is not None and _place_of(value) in places


def _places_if_locked(value):
    '''The locked places of the page of *value*; ``None`` if the page is not locked, or *value* is its tab or ID.'''
    if value.snapshot_id or value.attribute is None:
        return None
    section = section_of(value.attribute.uri)
    if not section or is_own(value.attribute.uri, value.set_prefix, section):
        return None
    baseline = baseline_of(value.project_id, section, page_of(value))
    if baseline is None or baseline.curate:
        return None
    return locked_places(baseline, section)


def _is_empty(value):
    '''Whether the answer *value* says nothing (RDMO stores an erased answer as an empty one).'''
    return not ((value.text or '').strip() or value.option_id or value.external_id)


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
    '''Refuse saving *value* if it changes a locked answer, or adds something to a locked page.

    *stored* is the answer as stored (``None`` for a new answer).  An
    addition (:func:`additions`) can be erased, as it can be deleted.
    '''
    if stored is not None and _says(stored) == _says(value):
        return
    if is_locked(stored if stored is not None else value):
        raise ValidationError({'text': [MESSAGE]})
    if _places_if_locked(value) is not None and not _is_empty(value):
        raise ValidationError({'text': [ADD_MESSAGE]})


def refuse_deletion(value):
    '''Refuse deleting *value* if it is locked (the questionnaire's deletion of one answer).'''
    if is_locked(value):
        raise ValidationError({'text': [MESSAGE]})


def _content(text, option, external_id):
    '''What an answer says, as the comparison sees it: an item by its ID, an option, or a text.'''
    return option or '', external_id or '', '' if external_id else (text or '').strip()


def changes(project, section, page):
    '''The places of the page whose answer is not as loaded: changed, gone or added (sorted).

    The page's own tab and ID answers are not changes.  An item is compared
    by its ID: MaRDMO updates the texts of the answers that name it.
    '''
    baseline = baseline_of(project, section, page)
    if baseline is None:
        return []
    answers = list(page_answers(project, section, page).select_related('attribute', 'option'))
    current = {_place_of(value): _content(value.text, value.option.uri if value.option else '', value.external_id)
               for value in answers}
    changed = {tuple(answer[:4]) for answer in baseline.answers
               if not is_own(answer[0], answer[1], section) and current.get(tuple(answer[:4])) != _content(*answer[4:])}
    return sorted(changed | {_place_of(value) for value in _added(answers, baseline, section)})


def _added(answers, baseline, section):
    '''Those of the page's *answers* that say something in a place the *baseline* does not have.'''
    places = {tuple(answer[:4]) for answer in baseline.answers}
    return [value for value in answers if _place_of(value) not in places and not _is_empty(value)
            and not is_own(value.attribute.uri, value.set_prefix, section)]


def _unloaded(answers, baseline, section):
    '''Those of the page's *answers* that say something MaRDMO did not load: added, or changed.'''
    loaded = {tuple(answer[:4]): _content(*answer[4:]) for answer in baseline.answers}
    return [value for value in answers if not _is_empty(value) and not is_own(value.attribute.uri, value.set_prefix, section)
            and loaded.get(_place_of(value)) != _content(value.text, value.option.uri if value.option else '',
                                                         value.external_id)]


def additions(project, section, page):
    '''The answers a page with a baseline has in places MaRDMO loaded nothing for.'''
    baseline = baseline_of(project, section, page)
    return _added(page_answers(project, section, page).select_related('attribute', 'option'), baseline,
                  section) if baseline else []


def unloaded(project, section, page):
    '''The answers of a page with a baseline that say something MaRDMO did not load, in the order of their places.'''
    baseline = baseline_of(project, section, page)
    if baseline is None:
        return []
    answers = page_answers(project, section, page).select_related('attribute', 'option')
    return sorted(_unloaded(answers, baseline, section), key=lambda value: (
        value.set_prefix, value.set_index, value.attribute.uri, value.collection_index))


def added_pages(project):
    '''The locked pages with answers MaRDMO did not load, as :func:`portal_pages` lists them; the export waits for them.

    Each has ``rows`` too: what was added or changed, a text per row of a
    block or answer of its own (the relation's type, the items and values).
    '''
    pages = []
    for entry in portal_pages(project):
        if entry['curate'] or not entry['added']:
            continue
        rows = {}
        for value in unloaded(project, entry['section'], entry['page']):
            # The answers of a block's set are one row; the page's own fields are not (each its own)
            own_field = value.set_prefix in ('', str(entry['page'])) and not value.set_index
            key = (value.set_prefix, value.set_index, value.attribute.uri if own_field else '')
            text = value.text or (value.option.text if value.option else '') or value.external_id
            rows.setdefault(key, []).append((value.option is None, text))
        pages.append({**entry, 'rows': [', '.join(text for _, text in sorted(row, key=lambda part: part[0]))
                                        for row in rows.values()]})
    return pages


def restore(project, section, page):
    '''Give the page what the baseline says: its answers in the baseline's places, and no additions.

    MaRDMO's own writes.
    '''
    baseline = baseline_of(project, section, page)
    if baseline is None:
        return
    with internal_write():
        for value in additions(project, section, page):
            value.delete()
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
    many answers were changed, removed or added since loading), ``added`` (how
    many say something MaRDMO did not load: added or changed), ``name`` (the tab's name as RDMO shows it), ``label`` (the item's name on the page) and ``rdmo_page``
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
                      'added': len(unloaded(project, section, page)),
                      'name': texts.get(f'{DOMAIN}{section}') or '', 'label': texts.get(f'{DOMAIN}{section}/name') or '',
                      'rdmo_page': rdmo_pages.get(f'{DOMAIN}{section}')})
    return pages


def _questions(section):
    '''``{key2: question}`` of the questions of *section* (``key1``) in every catalog's ``questions.json``.'''
    found = {}
    for groups in apps.get_app_config('MaRDMO').questions.values():
        for group in groups.values():
            if isinstance(group, dict):
                for question in group.values():
                    if isinstance(question, dict) and question.get('key1') == section and question.get('key2'):
                        found.setdefault(question['key2'], question)
    return found


def _row_answers(project, section, page, row, item_id):
    '''``(questions, relatant question, [answer])``: the answers that select *item_id* in the relation *row*.'''
    questions = _questions(section)
    relatant = questions.get((row or {}).get('field'))
    if relatant is None:
        return questions, None, []
    answers = Value.objects.filter(project=project, snapshot=None, attribute__uri=f'{BASE_URI}{relatant["uri"]}',
                                   external_id=item_id)
    if row.get('set') is not None and relatant.get('set_index'):
        answers = answers.filter(set_index=row['set'])
    if row.get('item') is not None and relatant.get('collection_index'):
        answers = answers.filter(collection_index=row['item'])
    return questions, relatant, [answer for answer in answers if page_of(answer) == page]


def remove_row(project, section, page, row, item_id):
    '''Remove the item *item_id* from the relation *row* of the tab *page* of *section*, as MaRDMO's own write.

    *row* is a statement's origin in the tab's answers
    (``{field, relation, set, item, qualifiers}``, see
    :meth:`~MaRDMO.export.payload.statements.StatementsMixin._origin`).  The
    relatant answer that selects *item_id* goes; with the row's last
    relatant also its relation type and its qualifier answers (assumptions).
    Returns the number of relatant answers removed.
    '''
    questions, relatant, answers = _row_answers(project, section, page, row, item_id)
    removed = 0
    with internal_write():
        for answer in answers:
            set_prefix, set_index = answer.set_prefix, answer.set_index
            answer.delete()
            removed += 1
            if not row.get('relation') or Value.objects.filter(
                    project=project, snapshot=None, attribute__uri=f'{BASE_URI}{relatant["uri"]}',
                    set_prefix=set_prefix, set_index=set_index).exists():
                continue
            for key in [row['relation'], *row.get('qualifiers', [])]:
                if key in questions:
                    Value.objects.filter(project=project, snapshot=None,
                                         attribute__uri=f'{BASE_URI}{questions[key]["uri"]}',
                                         set_prefix=set_prefix, set_index=set_index).delete()
    return removed


def set_value(project, section, page, row, text):
    '''Write *text* into the answer of the *row* (``{field, set}``) of the tab *page* of *section*.

    MaRDMO's own write, after a curated tab changed a value of an item that
    a locked tab shows too (the number of cores of a CPU, #447).  Returns the
    number of answers changed.
    '''
    question = _questions(section).get(row.get('field'))
    if question is None:
        return 0
    answers = [answer for answer in page_answers(project, section, page).filter(
        attribute__uri=f'{BASE_URI}{question["uri"]}', set_index=row.get('set')) if answer.text != text]
    with internal_write():
        for answer in answers:
            answer.text = text
            answer.save()
    return len(answers)


def remove_reference(project, section, page, option_uri, text):
    '''Remove the reference (ID) *text* with the option *option_uri* from the tab *page* of *section*.

    MaRDMO's own write, after the export deleted the ID on the portal because
    it does not fit the item any more (a QUDT ID after a quantity became a
    quantity kind, #241): kept, it would stop the next export on a tab that
    is locked again.  Returns the number of answers removed.
    '''
    answers = [answer for answer in page_answers(project, section, page).filter(
        attribute__uri__startswith=f'{DOMAIN}{section}/reference', option__uri=option_uri) if (answer.text or '').strip() == text]
    with internal_write():
        for answer in answers:
            answer.delete()
    return len(answers)


def align_row(project, section, page, row, item_id, source):
    '''Give the relation *row* of the tab *page* of *section* the qualifier answers of the row *source*.

    MaRDMO's own write, after a relation was replaced on the portal with the
    qualifiers (assumptions) a curated tab gave it (#241): the locked tab
    that gives the relation too shows the portal again.  *row* is as for
    :func:`remove_row`; *source* is ``{tab: [section, page], row}``, the
    origin of the relation on the curated tab.  A row that holds other
    relatants as well (they share its qualifiers) keeps them: the item
    *item_id* moves to a row of its own with the same relation type.
    Returns the number of rows changed.
    '''
    questions, relatant, answers = _row_answers(project, section, page, row, item_id)
    source_section, source_page = source['tab']
    source_row = source.get('row') or {}
    source_questions = _questions(source_section)
    source_relatant = source_questions.get(source_row.get('field'))
    if not answers or source_relatant is None:
        return 0
    held = Value.objects.filter(project=project, snapshot=None,
                                attribute__uri=f'{BASE_URI}{source_relatant["uri"]}', set_index=source_row.get('set'))
    held = [answer for answer in held if page_of(answer) == source_page]
    if not held:
        return 0
    source_prefix, source_set = held[0].set_prefix, held[0].set_index
    keys = [key for key in row.get('qualifiers') or [] if key in questions and key in source_questions]
    block = [questions[key]['uri'] for key in (row.get('field'), row.get('relation'), *keys) if key in questions]
    changed = 0
    with internal_write():
        for answer in answers:
            set_prefix, set_index = answer.set_prefix, answer.set_index
            here = Value.objects.filter(project=project, snapshot=None, set_prefix=set_prefix, set_index=set_index)
            if here.filter(attribute__uri=answer.attribute.uri).exclude(pk=answer.pk).exists():
                # Other relatants share the row and its qualifiers: the item moves to a row of its own
                used = Value.objects.filter(project=project, snapshot=None, set_prefix=set_prefix,
                                            attribute__uri__in=[f'{BASE_URI}{uri}' for uri in block])
                new_index = max(used.values_list('set_index', flat=True)) + 1
                if row.get('relation') in questions:
                    for value in here.filter(attribute__uri=f'{BASE_URI}{questions[row["relation"]]["uri"]}'):
                        value.pk, value.set_index = None, new_index
                        value.save()
                answer.set_index, answer.collection_index = new_index, 0
                answer.save()
                set_index = new_index
            else:
                for key in keys:
                    here.filter(attribute__uri=f'{BASE_URI}{questions[key]["uri"]}').delete()
            for key in keys:
                attribute = get_attribute(f'{BASE_URI}{questions[key]["uri"]}')
                for value in Value.objects.filter(project=project, snapshot=None, set_prefix=source_prefix,
                                                  set_index=source_set,
                                                  attribute__uri=f'{BASE_URI}{source_questions[key]["uri"]}'):
                    value.pk, value.attribute, value.set_prefix, value.set_index = None, attribute, set_prefix, \
                        set_index
                    value.save()
            changed += 1
    return changed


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
