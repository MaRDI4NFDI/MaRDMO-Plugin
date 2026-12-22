'''Signals of MaRDMO for tools that work with it (MaRDMO-LLM).'''
from django.dispatch import Signal

document_imported = Signal()
'''Sent when a MaRDMO document was written into a project (also when some items could not be filled in).

Arguments: ``project`` (the project) and ``source``: the tag the tool gave
:func:`MaRDMO.documents.offer`, ``None`` for an uploaded document.  Sent from
the import's background thread, with ``send_robust``: a failing receiver is
logged and does not stop the import.
'''
