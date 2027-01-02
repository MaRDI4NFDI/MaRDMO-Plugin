'''The guide "How to Use MaRDMO in Your Own Template" works as it is written: its settings, its questions, its example.'''
import re
from pathlib import Path

import pytest

from MaRDMO.components import embed
from tests.db.test_embed import PREFIX, interview, question, template  # noqa: F401
from tests.db.test_embed_publication import nothing_kept, recorded  # noqa: F401

pytestmark = pytest.mark.django_db

GUIDE = (Path(__file__).parents[2] / 'docs/how-to/mardmo/own-template.md').read_text(encoding='utf-8')
# The questions that take several answers, as the table of step 4 says
LISTS = {'author', 'orcid', 'journal'}


@pytest.fixture
def guide(settings):
    '''The settings of step 2.'''
    [block] = [block for block in re.findall(r'```python\n(.*?)```', GUIDE, re.S) if 'MARDMO_COMPONENTS' in block]
    found = {'OPTIONSET_PROVIDERS': dict(settings.OPTIONSET_PROVIDERS)}
    exec(block, found)
    settings.OPTIONSET_PROVIDERS, settings.MARDMO_COMPONENTS = found['OPTIONSET_PROVIDERS'], found['MARDMO_COMPONENTS']
    return found['MARDMO_COMPONENTS']


def build(guide, key):
    '''The page of steps 3 and 4 for the part *key*.'''
    catalog, page = template(key.lower(), key)
    for order, (name, uri) in enumerate(guide[key]['fill'].items(), start=1):
        question(page, uri.removeprefix(f'{PREFIX}/domain/'), order, is_collection=name in LISTS)
    return catalog


def test_settings_and_questions_fit_together(guide):
    catalogs = [build(guide, key) for key in guide]
    assert set(embed.components()) == {'PortalSoftware', 'PaperLookup'}
    assert embed.setting_problems() == [] and embed.template_problems(catalogs) == []


def test_the_publication_to_try(guide, interview, recorded):  # noqa: F811
    project = interview.start(build(guide, 'PaperLookup'))
    interview.pick('mardi:Q78129', 'doi:10.1007/BF01386390')
    found = {value.attribute.key: value.text for value in project.values.exclude(attribute__key='search')}
    assert {key: text for key, text in found.items() if key != 'paper/author'} == {
        'paper/title': 'A note on two problems in connexion with graphs', 'paper/journal': 'Numerische Mathematik',
        'paper/volume': '1', 'paper/issue': '1', 'paper/pages': '269-271', 'paper/year': '1959'}
    assert found['paper/author']
