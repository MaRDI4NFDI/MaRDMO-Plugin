'''What the checks of the model catalogs report on a page's own answers: properties, QUDT IDs, definitions, texts.

Each case is one page with one mistake, entered as the interview stores it,
and the message the preview shows; a page without the mistake has none of
them.  These rules are only the model's, so they must stay where the code
around them moves (the neutral base, step 4).
'''
import pytest

from MaRDMO.core.catalogs import catalog_of
from MaRDMO.core.properties import get_mathmoddb
from MaRDMO.model.constants import data_properties_check
from tests.db.conftest import answer, save
from tests.db.test_approximation_assumptions import own_page, preview_answers

FULL, BASICS = 'mardmo-model-catalog', 'mardmo-model-basics-catalog'


@pytest.fixture
def messages(project, monkeypatch):
    '''The messages for *answers*; the portal rejects the formulas and symbols *rejected* (``{TeX: problem}``).'''
    monkeypatch.setattr('MaRDMO.model.worker.annotate_formulas', lambda answers: None)      # the preview's marks

    def found(answers, catalog=FULL, rejected=None):
        monkeypatch.setattr('MaRDMO.model.checks.check_formulas',
                            lambda formulas: {tex: (rejected or {}).get(tex) for tex in formulas})
        documentation = project(catalog)
        save(documentation, *answers)
        entry = catalog_of(documentation)
        return [str(problem) for problem in entry.checks_class().run(
            project=documentation, data=preview_answers(documentation), catalog=str(documentation.catalog))]
    return found


def page(section, *extra):
    return own_page(section, 0, 'user:a', 'alpha', *extra)


def properties(section, *keys):
    return [answer(f'{section}/properties', option='mathmoddb/' + get_mathmoddb().get(key=key)['url'].rsplit('/', 1)[1],
                   set_prefix='0', collection_index=number) for number, key in enumerate(keys)]


def quantity(kind, *extra):
    return page('quantity', answer('quantity/is-quantity-or-quantity-kind', option=f'mathmoddb/{kind}', set_index=0),
                *extra)


def qudt(option, text):
    question = {'qudt-quantitykind-id': 'reference-quantity-kind', 'qudt-constant-id': 'reference-quantity'}[option]
    return answer(f'quantity/{question}', text, option=f'mathmoddb/{option}', set_prefix='0', collection_index=0)


@pytest.mark.parametrize('first, second', data_properties_check, ids=lambda key: key)
def test_contradicting_properties_are_reported(messages, first, second):
    label = {key: get_mathmoddb().get(key=key)['label'] for key in (first, second)}
    expected = f'Inconsistent Properties ({label[first]} and {label[second]})'
    section = 'quantity' if 'constant' in first + second else 'formulation'
    assert [message for message in messages(page(section, *properties(section, first, second)))
            if 'Inconsistent Properties' in message and expected in message]
    assert not [message for message in messages(page(section, *properties(section, first)))
                if 'Inconsistent Properties' in message]


@pytest.mark.parametrize('catalog, section', [
    (FULL, 'model'), (FULL, 'formulation'), (FULL, 'quantity'), (FULL, 'task'),
    (BASICS, 'model'), (BASICS, 'formulation'), (BASICS, 'task'),
])
def test_contradicting_properties_are_reported_in_every_section(messages, catalog, section):
    found = messages(page(section, *properties(section, 'is_time_continuous', 'is_time_discrete')), catalog)
    assert len([message for message in found if 'Inconsistent Properties' in message]) == 1


@pytest.mark.parametrize('kind, option, text, expected', [
    ('quantity-kind', 'qudt-quantitykind-id', 'not an id!', 'Invalid QUDT Quantity Kind ID format: "not an id!"'),
    ('quantity', 'qudt-constant-id', 'not an id!', 'Invalid QUDT Constant ID format: "not an id!"'),
    ('quantity-kind', 'qudt-quantitykind-id', '', 'QUDT Quantity Kind ID selected, but no ID provided!'),
    ('quantity', 'qudt-constant-id', '', 'QUDT Constant ID selected, but no ID provided!'),
    # An ID of the other kind is not shown in the interview: nobody could correct it (#440)
    ('quantity', 'qudt-quantitykind-id', 'not an id!', None),
    ('quantity-kind', 'qudt-constant-id', '', None),
    ('quantity-kind', 'qudt-quantitykind-id', 'Mass', None),
    ('quantity', 'qudt-constant-id', 'SpeedOfLight', None),
])
def test_the_qudt_id_of_the_kind_is_valid(messages, kind, option, text, expected):
    found = [message.split(': ', 1)[1] for message in messages(quantity(kind, qudt(option, text)))
             if 'QUDT' in message]
    assert found == ([expected] if expected else [])


def test_a_quantity_needs_its_kind(messages):
    assert any('Missing Quantity [Kind] Class' in message for message in messages(page('quantity')))
    assert not any('Missing Quantity [Kind] Class' in message for message in messages(quantity('quantity')))


def test_a_definition_needs_an_equivalence_sign_and_its_symbols(messages):
    definition = answer('quantity/formula', 'a = b', set_prefix='0')
    found = messages(quantity('quantity', definition))
    assert any(r'Inconsistent Quantity Definition (missing \equiv)' in message for message in found)
    assert any('Missing Quantity Definition Element Information' in message for message in found)


@pytest.mark.parametrize('section', ['formulation', 'quantity'])
def test_a_formula_or_symbol_the_portal_rejects_is_reported(messages, section):
    answers = page(section, answer(f'{section}/formula', r'a \equiv \foo', set_prefix='0'),
                   answer(f'{section}/element/symbol', r'\foo', set_prefix='0', set_index=0))
    found = messages(answers, rejected={r'a \equiv \foo': 'unknown function', r'\foo': 'unknown function'})
    assert any('Invalid Formula 1: rejected by the MaRDI Portal (unknown function)' in message for message in found)
    assert any(r'Invalid Symbol "\foo": rejected by the MaRDI Portal (unknown function)' in message
               for message in found)


@pytest.mark.parametrize('section', ['formulation', 'quantity'])
def test_a_comment_in_a_formula_or_symbol_of_several_lines_is_reported(messages, section):
    '''Joined to one line for the export, the comment would hide what follows it.'''
    def found(tex):
        answers = page(section, answer(f'{section}/formula', tex, set_prefix='0'),
                       answer(f'{section}/element/symbol', tex, set_prefix='0', set_index=0))
        return [message for message in messages(answers) if 'contains a % comment' in message]
    formula, symbol = found('a % note\n\\equiv b')
    assert 'Invalid Formula 1:' in formula and 'Invalid Symbol "' in symbol
    assert found('a \\equiv b % note') == []


@pytest.mark.parametrize('section', ['field', 'problem', 'model', 'formulation', 'quantity', 'task'])
def test_a_long_description_is_one_line(messages, section):
    def lines(text):
        return [message for message in messages(page(section, answer(f'{section}/long-description', text,
                                                                     set_prefix='0')))
                if 'Line Breaks Not Allowed in Detailed Description' in message]
    assert len(lines('first\nsecond')) == 1 and lines('first second') == []
