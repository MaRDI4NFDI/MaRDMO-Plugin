'''The collector of a level (components.fill.base): what a batch method's items lead to is sent after it, once per kind.'''
import MaRDMO.components.fill.base as base


class Filler:
    def __init__(self):
        self.sent = []

    @base.level_batch
    def batch(self, items, children=None):
        '''Fills *items*; for each, asks for the batch of its *children* of each kind (a dict).'''
        for item in items:
            for kind, found in (children or {}).get(item, {}).items():
                base._later(kind, lambda chunk, _kind=kind: self.sent.append((_kind, list(chunk))), found)
        return 'done'


def test_the_batches_of_a_level_are_sent_after_its_last_item_once_per_kind_in_order():
    filler = Filler()
    assert filler.batch(['F1', 'F2'], {'F1': {'quantity': ['Q1', 'Q2'], 'formula': ['F3']},
                                       'F2': {'quantity': ['Q3'], 'publication': ['P1']}}) == 'done'
    assert filler.sent == [('quantity', ['Q1', 'Q2', 'Q3']), ('formula', ['F3']), ('publication', ['P1'])]


def test_a_large_level_is_sent_in_chunks():
    filler = Filler()
    filler.batch(['F1'], {'F1': {'quantity': [f'Q{n}' for n in range(120)]}})
    assert [len(chunk) for _, chunk in filler.sent] == [50, 50, 20]


def test_outside_a_batch_method_a_batch_is_sent_at_once():
    sent = []
    base._later('quantity', sent.append, ['Q1'])
    assert sent == [['Q1']]


def test_what_is_sent_collects_its_own_level():
    '''A batch sent by a level is a batch method itself: its items' relatives are its own next level.'''
    order = []

    class Nested:
        @base.level_batch
        def batch(self, items, depth=0):
            order.append((depth, list(items)))
            if depth < 2:
                for item in items:
                    base._later('next', lambda chunk, _d=depth: self.batch(chunk, _d + 1), [f'{item}.a', f'{item}.b'])

    Nested().batch(['A', 'B'])
    assert order == [(0, ['A', 'B']), (1, ['A.a', 'A.b', 'B.a', 'B.b']),
                     (2, ['A.a.a', 'A.a.b', 'A.b.a', 'A.b.b', 'B.a.a', 'B.a.b', 'B.b.a', 'B.b.b'])]
