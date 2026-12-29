'''What prevents the export: problems of the checks and of the export's own checks (#152).

A problem of a MaRDI Portal item that the export does not need solved is a
hint (#167): something the portal item lacks, or an invalid value it has
already.  Hints do not prevent the export; the preview lists them as
optional.

Symbols of a formula without a quantity are a question to the user (#367),
neither a problem nor a hint: a :class:`Problem` with ``symbols``.

A :class:`Problem` names its section and page (a :class:`~MaRDMO.project.pages.PageRef`,
or none for a problem of the whole documentation); as text it reads as the
checks have always reported it: "Formula (Page F4): Missing Short Description".

The section stays English (it groups the problems and names the checks);
it is translated where it is shown.  The message is translated by the check
that finds it, in the language of the request.
'''
from dataclasses import dataclass
import json

from django.utils.translation import gettext as _, gettext_lazy

from ..project.pages import PageRef

# First line of the error page of an export that is stopped
HEADER = gettext_lazy('Following aspects prevented the export:')


@dataclass(frozen=True)
class Problem:
    '''A problem of the documentation that prevents the export.

    Attributes:
        section: The section as the user reads it ("Formula"); for a problem
                 of the export's own checks, the check ("MaRDI Portal").
        page:    The page, or ``None``.
        message: What is wrong.
        field:   The answer that is wrong (e.g. ``"Description"``), if known.
        hint:    Only a hint: the portal item could be completed (#167).
        symbols: The symbols of the page's formula that no symbol table
                 defines (#367): the user confirms them or adds them to a table.
    '''
    section: str
    page: PageRef | None
    message: str
    field: str | None = None
    hint: bool = False
    symbols: tuple = ()

    @property
    def symbols_json(self):
        '''The symbols as the form of the preview posts them.'''
        return json.dumps(self.symbols)

    def __str__(self):
        if self.page is None:
            return f'{_(self.section)}: {self.message}'
        return _('{section} (Page {tab}): {message}').format(
            section=_(self.section), tab=self.page.tab, message=self.message)


def report_lines(problems):
    '''The error page's lines: :data:`HEADER` and every problem as text, or ``[]`` (hints are left out).'''
    problems = [problem for problem in problems if not problem.hint]
    return [str(HEADER), *map(str, problems)] if problems else []


def attach(data, problems):
    '''Give every page of *data* its problems: ``page['Problems'] = {field: [message]}``, hints in ``page['Hints']``.

    The preview shows them where the page shows the field (template tag
    ``marks``) and the rest at the end of the page (``remaining_marks``), so
    its red marks are the problems of the checks (#152) and its blue marks
    the hints (#167).  Problems without page (the export's own checks) are
    only listed at the top.

    Args:
        data:     Top-level answers dict; mutated in place.
        problems: :class:`Problem` list.

    Returns:
        *data*.
    '''
    for problem in problems:
        page = problem.page
        entry = (data.get(page.section) or {}).get(page.index) if page is not None else None
        if isinstance(entry, dict):
            key = 'Hints' if problem.hint else 'Problems'
            entry.setdefault(key, {}).setdefault(problem.field or '', []).append(problem.message)
    return data
