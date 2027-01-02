'''A module for material samples, as somebody else would write it for MaRDMO: the target of the neutral base.

It documents samples (name, short description, mass in gram, the samples they
are taken from) and is made like MaRDMO's own catalogs: a declaration
(``catalog.py``), a handler class that fills in portal items, checks, an
export worker, a query, a preview template and a questionnaire.  It is no
part of MaRDMO and only used by tests/db/test_own_module.py, which says what
already works for such a module and what the shared code still has to learn.
'''
