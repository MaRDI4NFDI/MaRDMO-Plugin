'''The fill-in goes level by level: the relatives of all items of a batch are fetched in one batch per kind.

While a batch method fills its items, the pages of their relatives are made
and their batches collected (components.fill.base.level_batch); after the last
item each kind is sent once, so the quantities of three formulas come in one
quantity batch, not in three.  The portal's answers are those of
tests/db/test_hydration.py (recording si_model).
'''
import MaRDMO.model.handlers as model_handlers
from tests.db.conftest import select
from tests.db.test_hydration import CASES

KINDS = ('_fill_model_batch', '_fill_problem_batch', '_fill_field_batch', '_fill_formulation_batch',
         '_fill_task_batch', '_fill_quantity_batch')


def test_the_relatives_of_all_items_of_a_level_come_in_one_batch(project, portal, monkeypatch):
    calls = []
    for name in KINDS:
        real = getattr(model_handlers.Information, name)

        def watched(self, project, items, *args, _name=name, _real=real, **kwargs):
            calls.append((_name, sorted(external_id for _, external_id, _ in items)))
            return _real(self, project, items, *args, **kwargs)
        monkeypatch.setattr(model_handlers.Information, name, watched)
    portal('si_model')
    catalog, qkey, page, external_id, label, description = CASES['si_model']
    select(project(catalog), qkey, page, external_id, f'{label} ({description}) [mardi]')
    assert calls == [
        ('_fill_model_batch', ['mardi:Q6675167']),
        ('_fill_problem_batch', ['mardi:Q6684648']),
        ('_fill_field_batch', ['mardi:Q6684705']),
        # The three formulas of the model in one batch, the quantities of all three in one
        ('_fill_formulation_batch', ['mardi:Q6674290', 'mardi:Q6674295', 'mardi:Q6674410']),
        ('_fill_quantity_batch', ['mardi:Q6534304', 'mardi:Q6673793', 'mardi:Q6673795', 'mardi:Q6673881',
                                  'mardi:Q6673882']),
    ]
