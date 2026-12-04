'''The protection of what MaRDMO loaded from the MaRDI Portal (#241, step 3).

An answer is *locked* if its page has a baseline
(:mod:`~MaRDMO.project.baseline`), curating the item is switched off
(``PortalItem.curate``), and the answer is in a place the baseline has: the
same attribute, prefix and indices.  New places stay free (a further relation
row, alias or entry), so adding to a portal item is possible as before.  A
relation row is locked as a whole (type, relatant, assumptions, roles: all of
them are baseline places).  The page's own tab and ID answers stay free: choosing
another item for the page (e.g. a portal item as the template of a new one)
changes no statement.

The interview's script greys out what is locked; the router refuses changing
and deleting locked answers through the interview's value API
(:func:`refuse_change`, :func:`refuse_deletion`) for a second tab or the API.
Switching curating off after changes asks whether to restore the baseline
(:func:`changes`, :func:`restore`).
'''
from django.utils.translation import gettext_lazy as _
from rdmo.projects.models import Value
from rest_framework.exceptions import ValidationError

from ..core.constants import BASE_URI
from .baseline import baseline_of, page_answers, page_of, safely, section_of
from .writes import value_editor

MESSAGE = _('This answer was loaded from the MaRDI Portal and is protected. Switch on "Curate this item on the '
            'MaRDI Portal" on this page to change it.')


def _place(answer):
    return (answer.attribute if isinstance(answer.attribute, str) else answer.attribute.uri, answer.set_prefix,
            answer.set_index, answer.collection_index)


def _is_own(uri, set_prefix, section):
    '''Whether the answer is the page's own tab or ID answer (always free).'''
    return not set_prefix and uri in (f'{BASE_URI}domain/{section}', f'{BASE_URI}domain/{section}/id')


def is_locked(value):
    '''Whether the answer *value* is locked (see the module).'''
    if value.snapshot_id:
        return False
    uri = value.attribute.uri
    section = section_of(uri)
    if not section or _is_own(uri, value.set_prefix, section):
        return False
    item = baseline_of(value.project, section, page_of(value))
    if item is None or item.curate:
        return False
    found = safely(lambda: item.answers.filter(attribute=uri, set_prefix=value.set_prefix,
                                                set_index=value.set_index,
                                                collection_index=value.collection_index).exists())
    return bool(found)


def refuse_change(value):
    '''Refuse saving *value* if it changes a locked answer (the interview's save; a new answer is free).'''
    if value.pk is None:
        return
    stored = Value.objects.filter(pk=value.pk).select_related('attribute', 'project').first()
    if stored is None or not is_locked(stored):
        return
    if (stored.text or '', stored.option_id, stored.external_id or '') != (
            value.text or '', value.option_id, value.external_id or ''):
        raise ValidationError({'text': [MESSAGE]})


def refuse_deletion(value):
    '''Refuse deleting *value* if it is locked (the interview's deletion of one answer).'''
    if is_locked(value):
        raise ValidationError({'text': [MESSAGE]})


def locked_places(item):
    '''``[(attribute, set_prefix, set_index, collection_index)]`` locked on the page of *item* (none while curating).'''
    if item.curate:
        return []
    return sorted(_place(answer) for answer in item.answers.all() if not _is_own(answer.attribute, answer.set_prefix,
                                                                                 item.section))


def _current(item):
    '''``{place: (text, option URI, external ID)}`` of the page's current answers.'''
    return {_place(value): (value.text or '', value.option.uri if value.option else '', value.external_id or '')
            for value in page_answers(item.project_id, item.section, item.page).select_related('attribute', 'option')}


def changes(item):
    '''The places of the baseline whose current answer differs from it, or is gone.'''
    current = _current(item)
    return sorted(place for answer in item.answers.all()
                  if current.get(place := _place(answer)) != (answer.text, answer.option, answer.external_id))


def restore(item):
    '''Give the page's answers in the baseline's places their baseline again (MaRDMO's own writes).'''
    project = item.project
    for answer in item.answers.all():
        info = {'text': answer.text, 'external_id': answer.external_id, 'set_prefix': answer.set_prefix,
                'set_index': answer.set_index, 'collection_index': answer.collection_index}
        if answer.option:
            info['option'] = answer.option
        value_editor(project=project, uri=answer.attribute, info=info)
