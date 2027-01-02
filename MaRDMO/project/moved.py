'''Answers of earlier versions whose question was replaced by others (#440).

A catalog declares them (:attr:`~MaRDMO.core.catalogs.Registration.moved`):
the old attribute, and for each option of its answers the question that asks
it now.  The questionnaire keeps the old attribute, without a question: RDMO
leaves out the answers of an imported project whose attribute it does not
know.

- :func:`move`: the router moves every answer before it is saved, so an
  imported project file, a restored snapshot and the like are right from the
  start;
- :func:`move_all`: ``manage.py mardmo_lock`` moves those in the database,
  once after updating;
- :func:`waiting`: how many still wait for it (``manage.py check``).

The baselines of the tabs loaded from the MaRDI Portal name the attributes of
their answers, so they are rewritten along: else a moved answer would look
like one the user removed and added.
'''
import json
from functools import cache

from django.db import transaction
from rdmo.domain.models import Attribute
from rdmo.projects.models import Value

from ..core.catalogs import registrations
from ..core.config import get_options, get_questions
from ..core.constants import BASE_URI
from .baseline import ATTRIBUTE
from .writes import internal_write


@cache
def moves():
    '''``{old attribute URI: {option URI: (new attribute URI, collection index)}}`` of every catalog.

    The collection index is the option's position in its new question, where
    RDMO's checkboxes store it.
    '''
    found, options = {}, get_options()
    for registration in registrations():
        for old, questions in registration.moved.items():
            config, positions = get_questions(registration.question_set), {}
            for key, (section, question) in questions.items():
                position = positions[question] = positions.get(question, -1) + 1
                found.setdefault(f'{BASE_URI}{old}', {})[options[key]] = (
                    f'{BASE_URI}{config[section][question]["uri"]}', position)
    return found


def move(value):
    '''Give the answer *value*, about to be saved, the question that asks it now; an answer there gives way.'''
    uri = getattr(value.attribute, 'uri', None)
    if uri == ATTRIBUTE:
        value.text = moved_baseline(value.text)
    if uri not in moves() or not value.option:
        return
    new, position = moves()[uri].get(value.option.uri, (None, None))
    attribute = Attribute.objects.filter(uri=new).first() if new else None
    if attribute is None:
        return                      # the questionnaire of an earlier version
    value.attribute, value.collection_index = attribute, position
    with internal_write():
        for other in _there(value).exclude(pk=value.pk):
            other.delete()


def _there(value):
    '''The answers in the place of *value*.'''
    return Value.objects.filter(project=value.project, snapshot=value.snapshot, attribute=value.attribute,
                                set_prefix=value.set_prefix, set_index=value.set_index,
                                collection_index=value.collection_index)


def _answered_since(value):
    '''Whether the question that asks the answer *value* now has an answer already: the user's newer one.'''
    new, position = moves()[value.attribute.uri][value.option.uri]
    return Value.objects.filter(project=value.project, snapshot=value.snapshot, attribute__uri=new,
                                set_prefix=value.set_prefix, set_index=value.set_index,
                                collection_index=position).exists()


def moved_baseline(text):
    '''The JSON *text* of a baseline with its answers at the questions that ask them now.'''
    if not any(f'"{old}"' in (text or '') for old in moves()):
        return text
    try:
        data = json.loads(text)
        answers = [_moved_answer(*answer) for answer in data['answers']]
    except (ValueError, TypeError, KeyError):
        return text                 # no baseline (Baseline.loads)
    return json.dumps({**data, 'answers': answers}, ensure_ascii=False)


def _moved_answer(attribute, set_prefix, set_index, collection_index, text, option, external_id):
    attribute, collection_index = moves().get(attribute, {}).get(option, (attribute, collection_index))
    return [attribute, set_prefix, set_index, collection_index, text, option, external_id]


def _waiting():
    '''The answers of the old questions with an option that has a new one.'''
    options = {option for questions in moves().values() for option in questions}
    return Value.objects.filter(attribute__uri__in=list(moves()), option__uri__in=options)


def waiting():
    '''The number of answers :func:`move_all` would move.'''
    return _waiting().count()


def move_all():
    '''Move the answers of all projects and their snapshots, and their baselines; the number of answers moved.'''
    moved = 0
    with transaction.atomic():
        for value in _waiting().select_related('attribute', 'option'):
            if _answered_since(value):
                with internal_write():
                    value.delete()
                continue
            move(value)
            if value.attribute.uri in moves():
                continue            # the new question is not imported
            # Not saved: the answer is the same, so it keeps the date of its last change
            Value.objects.filter(pk=value.pk).update(attribute=value.attribute,
                                                     collection_index=value.collection_index)
            moved += 1
        if not _waiting().exists():
            for value in Value.objects.filter(attribute__uri=ATTRIBUTE):
                text = moved_baseline(value.text)
                if text != value.text:
                    Value.objects.filter(pk=value.pk).update(text=text)
    return moved
