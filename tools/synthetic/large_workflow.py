'''A large synthetic documentation of the workflow catalog (see tools/synthetic/large_model.py).

Fifty new workflows with what they need: fifty process steps (every fifth
experimental, the others computational), twenty-five data sets, ten
hardware, ten software and ten algorithms.  Cycles run through all
workflows ("contains"), all software (dependencies) and the data sets (each
step reads one and writes the next).  A few items of the MaRDI Portal are
linked as well.  The e2e round trip exports it in the nightly run only.
'''
from . import complete
from .large_model import large
from .workflow import EPIDEMIOLOGY, EXHAUSTION, LAPACK, MICROSCOPE, REPRODUCIBILITY, RYZEN, SORTING

WORKFLOWS = 50
STEPS = 50
DATASETS = 25
HARDWARE = 10
SOFTWARE = 10
ALGORITHMS = 10
SIZES = (('kilobyte', '12'), ('megabyte', '3.5'), ('gigabyte', '7'), ('terabyte', '1'), ('items', '60000'))
REPRODUCED = (('yes', 'Reproduced by a second run of the large synthetic tests.'), 'no', 'not_relevant')


def describe(doc):
    # --- Data sets ------------------------------------------------------------------------------
    datasets = []
    for i in range(DATASETS):
        dataset = doc.tab('dataset', f'DS{i + 1}', large('data set', i + 1))
        dataset.answer('binary-or-text', 'text' if i % 2 else 'binary')
        dataset.answer('proprietary', 'no')
        dataset.answer('file-format', 'CSV' if i % 2 else 'HDF5')
        dataset.answer('size', SIZES[i % len(SIZES)])
        dataset.answer('to-publish', 'no')
        dataset.answer('to-archive', ('yes', '2040') if i % 5 == 0 else 'no')
        datasets.append(dataset)

    # --- Hardware -------------------------------------------------------------------------------
    hardware = []
    for i in range(HARDWARE):
        page = doc.tab('hardware', f'HW{i + 1}', large('hardware', i + 1))
        page.answer('nodes', str(i + 1))
        page.block('cpu-specification', {'cpu': RYZEN, 'number-of-cpu': '1', 'cores': '8'})
        hardware.append(page)

    # --- Software: a cycle of dependencies --------------------------------------------------------
    software = []
    for i in range(SOFTWARE):
        page = doc.tab('software', f'S{i + 1}', large('software', i + 1))
        page.answer('reference', ('source-code-repository-url', f'https://github.com/MaRDI4NFDI/large-{i + 1}'))
        software.append(page)
    for i in range(SOFTWARE):
        software[i].answer('dependency-relatant', software[(i + 1) % SOFTWARE])
    software[0].answer('dependency-relatant', software[1], LAPACK)

    # --- Algorithms -------------------------------------------------------------------------------
    algorithms = []
    for i in range(ALGORITHMS):
        algorithm = doc.tab('algorithm', f'A{i + 1}', large('algorithm', i + 1))
        algorithm.answer('problem-relatant', SORTING)
        algorithm.answer('software-relatant', software[i % SOFTWARE])
        algorithms.append(algorithm)

    # --- Process steps: each reads a data set and writes the next ----------------------------------
    steps = []
    for i in range(STEPS):
        step = doc.tab('processstep', f'PS{i + 1}', large('process step', i + 1))
        step.answer('input-data-set-relatant', datasets[i % DATASETS])
        step.answer('output-data-set-relatant', datasets[(i + 1) % DATASETS])
        step.answer('field-relatant', EPIDEMIOLOGY)
        if i % 5 == 4:
            step.block('experimental', {'method-relatant': [EXHAUSTION],
                                        'method-documentation': [('url', f'https://www.mardi4nfdi.de/large/method/{i + 1}')],
                                        'instrument-relatant': MICROSCOPE})
        else:
            step.block('computational', {'algorithm-relatant': [algorithms[i % ALGORITHMS]],
                                         'algorithm-parameter': [f'tolerance 1e-{i % 10 + 1}'],
                                         'software-relatant': software[i % SOFTWARE],
                                         'software-documentation': [('url', f'https://github.com/MaRDI4NFDI/large-{i % SOFTWARE + 1}')],
                                         'hardware-relatant': hardware[i % HARDWARE]})
        steps.append(step)

    # --- Workflows: a cycle ------------------------------------------------------------------------
    workflows = []
    for i in range(WORKFLOWS):
        workflow = doc.tab('workflow', f'IW{i + 1}', large('workflow', i + 1))
        workflow.answer('objective', f'Test the size of the export (large workflow {i + 1}).')
        for question in REPRODUCIBILITY:
            workflow.answer(f'reproducibility/{question}', REPRODUCED[i % len(REPRODUCED)])
        workflow.answer('step-relatant', steps[i], steps[(i + 1) % STEPS])
        workflows.append(workflow)
    for i in range(WORKFLOWS):
        workflows[i].block('workflow-to-workflow', {'workflow-relation': 'contains',
                                                    'workflow-relatant': [workflows[(i + 1) % WORKFLOWS]]})
    complete.descriptions(doc, 'workflow', 'processstep', 'algorithm', 'software', 'hardware', 'dataset')
    complete.references(doc, 'software')
