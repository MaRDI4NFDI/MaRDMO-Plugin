'''A large synthetic documentation of the model catalog: volume, long cycles, deep dependencies.

Fifty new mathematical models, each with a formula of its own, and what
they need: research problems, academic disciplines, computational tasks,
quantities and quantity kinds.  Not every question is used (the model
documentation does that, tools/synthetic/model.py); the point is the size of
the export and its order:

- cycles through all new models, all formulas, all tasks and ten quantities
  ("contains", "approximates" with assumptions, of models and formulas under
  one shared assumption), so the export must create them before it links
  them (#164);
- specializations with and without assumptions, chains of problems and of
  disciplines;
- quantities defined by other quantities (a chain of ten definitions);
- every symbol stands for one quantity in the whole documentation (#179).

A few items of the MaRDI Portal are linked as well.  The e2e round trip
exports it in the nightly run only (tests/e2e/test_round_trip.py).
'''
from .model import EPIDEMIOLOGY, SIS_INFECTIOUS, SIS_MODEL, SPREADING
from .writer import New

MODELS = 50
FORMULAS = 50
TASKS = 10
PROBLEMS = 10
FIELDS = 3
QUANTITIES = 20
KINDS = 5

MODEL_PROPERTIES = (('is-deterministic', 'is-dimensionless', 'is-dynamic', 'is-linear', 'is-space-continuous',
                     'is-time-continuous'),
                    ('is-stochastic', 'is-dimensional', 'is-static', 'is-not-linear', 'is-space-discrete',
                     'is-time-discrete'))
FORMULA_PROPERTIES = (('is-deterministic', 'is-dynamic', 'is-linear', 'is-ordinary-differential-equation'),
                      ('is-stochastic', 'is-static', 'is-not-linear', 'is-partial-differential-equation'))


def large(kind, number):
    return New(f'MaRDMO large {kind} {number}', f'large synthetic {kind} {number} of the MaRDMO tests')


def symbol(number):
    return f'x_{{{number}}}'


def describe(doc):
    # --- Academic disciplines: a chain ------------------------------------------------------
    fields = [doc.tab('field', f'AD{i + 1}', large('academic discipline', i + 1)) for i in range(FIELDS)]
    for i in range(1, FIELDS):
        fields[i].block('field-to-field', {'field-relation': 'specializes', 'field-relatant': [fields[i - 1]]})
    fields[0].block('field-to-field', {'field-relation': 'similar-to', 'field-relatant': [EPIDEMIOLOGY]})

    # --- Research problems: a chain ---------------------------------------------------------
    problems = []
    for i in range(PROBLEMS):
        problem = doc.tab('problem', f'RP{i + 1}', large('research problem', i + 1))
        problem.answer('field-relatant', fields[i % FIELDS])
        if i:
            problem.block('problem-to-problem', {'problem-relation': 'specializes', 'problem-relatant': [problems[-1]]})
        problems.append(problem)
    problems[0].block('problem-to-problem', {'problem-relation': 'similar-to', 'problem-relatant': [SPREADING]})

    # --- Quantities and quantity kinds ------------------------------------------------------
    kinds = []
    for i in range(KINDS):
        kind = doc.tab('quantity', f'QK{i + 1}', large('quantity kind', i + 1))
        kind.answer('is-quantity-or-quantity-kind', 'quantity-kind')
        kinds.append(kind)
    quantities = []
    for i in range(QUANTITIES):
        quantity = doc.tab('quantity', f'Q{i + 1}', large('quantity', i + 1))
        quantity.answer('is-quantity-or-quantity-kind', 'quantity')
        quantity.block('quantity-to-quantity-kind', {'quantity-to-quantity-kind/relation': 'specializes',
                                                     'quantity-to-quantity-kind/relatant': [kinds[i % KINDS]]})
        quantities.append(quantity)
    # The second ten are defined by the first ten, one after the other: x_10 by x_0 and x_1, ...
    for i in range(10, QUANTITIES):
        quantity = quantities[i]
        quantity.answer('formula', rf'{symbol(i)} \equiv {symbol(i - 10)} + {symbol(i - 9)}')
        for j in (i, i - 10, i - 9):
            quantity.block('element', {'element/symbol': symbol(j), 'element/quantity': quantities[j]})

    # --- Formulas ---------------------------------------------------------------------------
    formulas = []
    for i in range(FORMULAS):
        formula = doc.tab('formulation', f'F{i + 1}', large('formula', i + 1))
        formula.answer('properties', *FORMULA_PROPERTIES[i % 2])
        used = sorted({i % QUANTITIES, (i + 7) % QUANTITIES, (i + 13) % QUANTITIES})
        target, *rest = used
        formula.answer('formula', rf'\frac{{d {symbol(target)}}}{{d t}} = ' + r' \, '.join(symbol(j) for j in rest))
        for j in used:
            formula.block('element', {'element/symbol': symbol(j), 'element/quantity': quantities[j]})
        formula.block('element', {'element/symbol': 't', 'element/quantity': kinds[0]})
        formulas.append(formula)
    # A cycle through all formulas: each contains the next
    for i in range(FORMULAS):
        formulas[i].block('formulation-to-formulation', {'formulation-relation': 'contains',
                                                         'formulation-relatant': [formulas[(i + 1) % FORMULAS]]})
    # Every fifth specializes the one before, under the assumption of the one after
    for i in range(5, FORMULAS, 5):
        formulas[i].block('formulation-to-formulation', {
            'formulation-relation': 'specializes', 'formulation-relatant': [formulas[i - 1]],
            'formulation-assumption': [formulas[(i + 1) % FORMULAS]]})
    formulas[0].block('formulation-to-formulation', {'formulation-relation': 'similar-to',
                                                     'formulation-relatant': [SIS_INFECTIOUS]})
    # A cycle of the first ten quantities: each approximates the next, under the assumption of a formula (#283)
    for i in range(10):
        quantities[i].block('quantity-to-quantity', {'quantity-to-quantity/relation': 'approximates',
                                                     'quantity-to-quantity/relatant': [quantities[(i + 1) % 10]],
                                                     'quantity-to-quantity/assumption': [formulas[i]]})

    # Every fifth formula from the third approximates the one ten after: a cycle (#164), all under
    # one shared assumption (#283)
    for i in range(2, FORMULAS, 10):
        formulas[i].block('formulation-to-formulation', {
            'formulation-relation': 'approximates', 'formulation-relatant': [formulas[(i + 10) % FORMULAS]],
            'formulation-assumption': [formulas[FORMULAS - 2]]})
    # Specializations without assumption: formulas, quantities
    for i in range(7, FORMULAS, 10):
        formulas[i].block('formulation-to-formulation', {'formulation-relation': 'specializes',
                                                         'formulation-relatant': [formulas[i - 2]]})
    for i in (14, 17):
        quantities[i].block('quantity-to-quantity', {'quantity-to-quantity/relation': 'specializes',
                                                     'quantity-to-quantity/relatant': [quantities[i - 1]]})

    # --- Computational tasks: a cycle -------------------------------------------------------
    tasks = []
    for i in range(TASKS):
        task = doc.tab('task', f'CT{i + 1}', large('computational task', i + 1))
        task.block('task-to-formulation', {'formulation-relation': 'contains-governing-equation',
                                           'formulation-relatant': [formulas[5 * i]]})
        task.block('task-to-quantity', {'quantity-relation': 'contains-input', 'quantity-relatant': [quantities[i]]})
        task.block('task-to-quantity', {'quantity-relation': 'contains-output',
                                        'quantity-relatant': [quantities[i + 10]]})
        tasks.append(task)
    for i in range(TASKS):
        tasks[i].block('task-to-task', {'task-relation': 'approximates', 'task-relatant': [tasks[(i + 1) % TASKS]],
                                        'task-assumption': [formulas[5 * i + 1]]})
    # Specializations without assumption
    for i in (3, 8):
        tasks[i].block('task-to-task', {'task-relation': 'specializes', 'task-relatant': [tasks[i - 2]]})

    # --- Mathematical models ----------------------------------------------------------------
    models = []
    for i in range(MODELS):
        model = doc.tab('model', f'MM{i + 1}', large('mathematical model', i + 1))
        model.answer('properties', *MODEL_PROPERTIES[i % 2])
        model.answer('problem-relatant', problems[i % PROBLEMS])
        model.answer('task-relatant', tasks[i % TASKS])
        model.block('model-to-formulation', {'formulation-relation': 'contains-governing-equation',
                                             'formulation-relatant': [formulas[i]]})
        model.block('model-to-formulation', {'formulation-relation': 'contains-initial-condition',
                                             'formulation-relatant': [formulas[(i + 25) % FORMULAS]]})
        models.append(model)
    # A cycle through all models: each contains the next
    for i in range(MODELS):
        models[i].block('model-to-model', {'model-relation': 'contains', 'model-relatant': [models[(i + 1) % MODELS]]})
    # Every tenth model (from the fourth) specializes the one before, under the assumption of its own formula
    for i in range(3, MODELS, 10):
        models[i].block('model-to-model', {'model-relation': 'specializes', 'model-relatant': [models[i - 1]],
                                           'model-assumption': [formulas[i]]})
    # Every tenth model from the sixth approximates the one ten after: a cycle (#164), all under one
    # shared assumption (#283)
    for i in range(5, MODELS, 10):
        models[i].block('model-to-model', {'model-relation': 'approximates',
                                           'model-relatant': [models[(i + 10) % MODELS]],
                                           'model-assumption': [formulas[FORMULAS - 1]]})
    # Specializations without assumption
    for i in range(8, MODELS, 10):
        models[i].block('model-to-model', {'model-relation': 'specializes', 'model-relatant': [models[i - 2]]})
    # Models of the MaRDI Portal
    models[0].block('model-to-model', {'model-relation': 'similar-to', 'model-relatant': [SIS_MODEL]})
    models[1].block('model-to-model', {'model-relation': 'specializes', 'model-relatant': [SIS_MODEL],
                                       'model-assumption': [SIS_INFECTIOUS]})
