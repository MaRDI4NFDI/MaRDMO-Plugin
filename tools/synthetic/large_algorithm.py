'''A large synthetic documentation of the algorithm catalog (see tools/synthetic/large_model.py).

Fifty new algorithms with what they need: twenty algorithmic tasks, fifteen
software and ten benchmarks.  Cycles run through all algorithms ("has
component") and all software (dependencies); the tasks form a chain of
specializations, every tenth algorithm is a subclass of the one before.  A
few items of the MaRDI Portal are linked as well.  The e2e round trip
exports it in the nightly run only.
'''
from . import complete
from .algorithm import HPL, LAPACK, PYTHON, QUICKSORT, SORTING
from .large_model import large

ALGORITHMS = 50
TASKS = 20
SOFTWARE = 15
BENCHMARKS = 10


def describe(doc):
    # --- Benchmarks ---------------------------------------------------------------------------
    benchmarks = []
    for i in range(BENCHMARKS):
        benchmark = doc.tab('benchmark', f'B{i + 1}', large('benchmark', i + 1))
        benchmark.answer('reference', ('described-at-url', f'https://www.mardi4nfdi.de/large/benchmark/{i + 1}'))
        benchmarks.append(benchmark)

    # --- Software: a cycle of dependencies ------------------------------------------------------
    software = []
    for i in range(SOFTWARE):
        page = doc.tab('software', f'S{i + 1}', large('software', i + 1))
        page.answer('reference', ('source-code-repository-url', f'https://github.com/MaRDI4NFDI/large-{i + 1}'))
        page.answer('programming-language-relatant', PYTHON)
        page.answer('benchmark-relatant', benchmarks[i % BENCHMARKS])
        software.append(page)
    for i in range(SOFTWARE):
        software[i].answer('dependency-relatant', software[(i + 1) % SOFTWARE])
    software[0].answer('dependency-relatant', software[1], LAPACK)
    software[0].answer('benchmark-relatant', benchmarks[0], HPL)

    # --- Algorithmic tasks: a chain ---------------------------------------------------------------
    tasks = []
    for i in range(TASKS):
        task = doc.tab('problem', f'AT{i + 1}', large('algorithmic task', i + 1))
        task.answer('benchmark-relatant', benchmarks[i % BENCHMARKS])
        if i:
            task.block('problem-to-problem', {'problem-relation': 'specializes', 'problem-relatant': [tasks[-1]]})
        tasks.append(task)
    tasks[0].block('problem-to-problem', {'problem-relation': 'specializes', 'problem-relatant': [SORTING]})

    # --- Algorithms: a cycle of components ----------------------------------------------------------
    algorithms = []
    for i in range(ALGORITHMS):
        algorithm = doc.tab('algorithm', f'A{i + 1}', large('algorithm', i + 1))
        algorithm.answer('problem-relatant', tasks[i % TASKS])
        algorithm.answer('software-relatant', software[i % SOFTWARE])
        algorithms.append(algorithm)
    for i in range(ALGORITHMS):
        algorithms[i].block('algorithm-to-algorithm', {'algorithm-relation': 'has-component',
                                                       'algorithm-relatant': [algorithms[(i + 1) % ALGORITHMS]]})
    for i in range(3, ALGORITHMS, 10):
        algorithms[i].block('algorithm-to-algorithm', {'algorithm-relation': 'subclass-of',
                                                       'algorithm-relatant': [algorithms[i - 1]]})
    algorithms[0].block('algorithm-to-algorithm', {'algorithm-relation': 'related-to', 'algorithm-relatant': [QUICKSORT]})
    complete.descriptions(doc, 'algorithm', 'problem', 'software', 'benchmark')
    complete.references(doc, 'software', 'benchmark')
