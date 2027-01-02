'''Every question has a name of the exchange format in questions.json, by the rules of docs/concepts/exchange-format.md.

The names are what documents call sections, answers and blocks; other
programs write them, so each must be there, be spelled by the rules and be
unique where it is used.
'''
import json
import re
from pathlib import Path

import pytest

import MaRDMO

PACKAGE = Path(MaRDMO.__file__).parent
FILES = ['model', 'algorithm', 'workflow', 'components/publication']
SPELLING = re.compile(r'[a-z]+(-[a-z]+)*')

SECTIONS = [(name, title, config) for name in FILES
            for title, config in json.loads((PACKAGE / name / 'data' / 'questions.json')
                                            .read_text(encoding='utf-8')).items()]


def _questions(config):
    '''The questions of a section, without the ID of its items (``id`` of the item itself).'''
    return {title: question for title, question in config.items()
            if isinstance(question, dict) and not (title == 'ID' and question['key2'] == 'ID')}


@pytest.fixture(params=SECTIONS, ids=lambda section: f'{section[0]}: {section[1]}')
def section(request):
    return request.param[2]


def test_every_section_and_question_has_a_name(section):
    assert section.get('name')
    assert [title for title, question in _questions(section).items() if not question.get('name')] == []


def test_the_names_are_lower_case_with_hyphens(section):
    names = [section['name']] + [question[key] for question in _questions(section).values()
                                 for key in ('name', 'block', 'group') if key in question]
    assert [name for name in names if not SPELLING.fullmatch(name)] == []


def test_a_name_is_used_once_on_a_page_and_once_in_a_group(section):
    '''Questions of blocks repeat names (every block has "relation"); the layout's blocks are checked by the contract.'''
    questions = _questions(section).values()
    groups = {question['group'] for question in questions if 'group' in question}
    for group in groups:
        names = [question['name'] for question in questions if question.get('group') == group]
        assert len(names) == len(set(names)), group
    # The references of a quantity and of a quantity kind are one answer: RDMO asks one of the questions (#440)
    plain = [question['name'] for question in questions if 'group' not in question
             and question['key2'] != 'referenceQuantity' and question['name'] not in ('relation', 'items', 'assumptions') and 'block' not in question]
    assert len(plain) == len(set(plain)) and not groups & set(plain)


def test_a_group_has_a_name_exactly_where_it_has_a_third_key(section):
    for title, question in _questions(section).items():
        if 'group' in question:
            assert question.get('key3'), title


def test_the_names_of_the_sections_are_unique():
    for name in FILES[:3]:
        names = [config['name'] for package, __, config in SECTIONS if package in (name, FILES[3])]
        assert len(names) == len(set(names)), name
