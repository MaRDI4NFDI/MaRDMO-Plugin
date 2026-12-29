'''The symbols of a formula the user confirmed to stand for no quantity (#367), stored as answers of the project.

A letter of a formula that no symbol table defines (``SymbolsUnknown``,
:mod:`MaRDMO.model.symbols`) may be a quantity the user forgot, or an index, a
function name or an integration variable: MaRDMO cannot tell.  The preview
asks, and the user adds the symbol to a table or confirms it.  The
confirmation is a record of :mod:`MaRDMO.project.records`: one answer of the
project for the attribute :data:`ATTRIBUTE`, which no question asks, its text
the item's ID and the confirmed symbols as JSON, its external ID
``symbols:<section>:<page>``.

- Per symbol and page: a symbol that comes into the formula later is asked
  for again, only this one.
- :func:`confirm` forgets the symbols the formula no longer has.
- A page switched to another item, or deleted, loses its record.  A copied
  tab is an item of its own and is asked for again.
- :func:`unconfirm` takes the confirmation of a page back.

Without the attribute (the questionnaire of this MaRDMO version is not
imported, :func:`available`) nothing can be confirmed, so the symbols do not
stop the export then (:mod:`MaRDMO.export.pipeline`); ``manage.py check`` warns
(:func:`MaRDMO.checks.check_symbols_attribute`).
'''
import json

from rdmo.domain.models import Attribute

from ..core.constants import BASE_URI
from .records import PageRecords

__all__ = ['ATTRIBUTE', 'apply', 'available', 'confirm', 'unconfirm']

# The attribute of the confirmations' answers (in the questionnaire's attributes.xml, no question)
ATTRIBUTE = f'{BASE_URI}domain/mardmo-confirmed-symbols'


def available():
    '''Whether a confirmation can be stored: the questionnaire has the attribute.'''
    return Attribute.objects.filter(uri=ATTRIBUTE).exists()


def _loads(text):
    '''``(item ID, [symbols])`` of the JSON *text*; ``('', [])`` if it does not have the shape MaRDMO writes.'''
    try:
        data = json.loads(text or '')
    except (ValueError, TypeError):
        return '', []
    if not isinstance(data, dict):
        return '', []
    item, symbols = data.get('item'), data.get('symbols')
    if not (isinstance(item, str) and item and isinstance(symbols, list)
            and all(isinstance(symbol, str) for symbol in symbols)):
        return '', []
    return item, symbols


def apply(project, answers):
    '''Take the confirmed symbols out of the ``SymbolsUnknown`` of the pages of *answers* (mutated in place).

    Those the formula has go into ``SymbolsConfirmed`` of the page
    (``{'section', 'page', 'item', 'symbols'}``), which the preview shows.
    '''
    pages = {(section, index): page for section, entries in answers.items() if isinstance(entries, dict)
             for index, page in entries.items() if isinstance(page, dict) and page.get('SymbolsUnknown')}
    if not pages:
        return answers
    records = STORE.safely(lambda: dict(STORE.entries(project.pk).values_list('external_id', 'text'))) or {}
    for (section, index), page in pages.items():
        item, symbols = _loads(records.get(STORE.external_id(section, index)))
        if not item or item != page.get('ID'):
            continue
        confirmed = [symbol for symbol in page['SymbolsUnknown'] if symbol in symbols]
        if confirmed:
            page['SymbolsConfirmed'] = {'section': section, 'page': index, 'item': item, 'symbols': confirmed}
            page['SymbolsUnknown'] = [symbol for symbol in page['SymbolsUnknown'] if symbol not in symbols]
    return answers


def confirm(project, section, index, page, symbols):
    '''Confirm those of *symbols* that no table defines on the page *index* of *section*; ``False`` if not stored.

    *page* are the page's answers as :func:`apply` left them.  Symbols
    confirmed before stay, unless the formula no longer has them.
    '''
    kept = (page.get('SymbolsConfirmed') or {}).get('symbols', [])
    confirmed = kept + [symbol for symbol in page.get('SymbolsUnknown') or [] if symbol in symbols]
    text = json.dumps({'item': page['ID'], 'symbols': confirmed}, ensure_ascii=False)
    return bool(STORE.safely(STORE.save, project.pk, section, index, text))


def unconfirm(project, section, index):
    '''Take back what was confirmed on the page *index* of *section*: its symbols are asked for again.'''
    def delete():
        entry = STORE.entry(project.pk, section, index)
        if entry is not None:
            entry.delete()
    STORE.safely(delete)


class _SymbolRecords(PageRecords):
    '''The confirmed symbols of the pages: a page keeps them while it holds the item they were confirmed for.'''

    def forget(self, entry, value, deleted):
        return deleted or _loads(entry.text)[0] != (value.external_id or '')


STORE = _SymbolRecords(ATTRIBUTE, 'symbols', 'which symbols stand for no quantity')
'''The records of the confirmed symbols (:mod:`MaRDMO.project.records`).'''
