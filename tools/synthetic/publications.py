'''The synthetic documentation of publications: every way a publication gets into MaRDMO.

Two models of the MaRDI Portal, and publications of every source, each linked
to one of them (every relation of a publication several times):

- new, from Crossref: a journal article (its author on Wikidata by the ORCID
  iD), a book chapter, a conference paper, a monograph, a preprint, and an
  article whose journal is on the portal (by its Wikidata QID: the portal's
  journal has no ISSN);
- new, from DataCite: two Zenodo records (a presentation by its DOI, a poster
  by ``zenodo:``, #225; both exported with their "Zenodo ID") and an arXiv
  preprint by ``arxiv:``;
- on the MaRDI Portal: by DOI, by zbMATH DE number and by Zbl number, and
  the Zenodo importer's item by the DOI of a version (#225);
- on Wikidata: of the classes whose class is a subclass of MaRDI's (#256:
  academic journal article, case report, scholarly chapter, technical report,
  master's thesis), an edited volume and a book review (roots of their own),
  and seg1d, whose authors are ordered by their series ordinals (#264).

The new identifiers were checked on 2026-12-04 to be on neither the portal nor
Wikidata.  It does not use every question of the model catalog: the model
documentation does (tools/synthetic/model.py).
'''
from .writer import Doi, Portal

SIS_MODEL = Portal('Q6675171', 'susceptible infectious susceptible model')
SI_MODEL = Portal('Q6675167', 'susceptible infectious model')

# (tab, publication, relation, model): every relation of a publication in the model catalog several times
PUBLICATIONS = [
    # New, from Crossref
    ('P1', Doi('10.21105/joss.10921'), 'documents', SIS_MODEL),                 # journal article; author on Wikidata
    ('P2', Doi('10.1515/9780295804323-012'), 'studies', SI_MODEL),               # book chapter
    ('P3', Doi('10.21125/iceri.2016.0535'), 'uses', SIS_MODEL),                  # conference paper
    ('P4', Doi('10.5962/bhl.title.55633'), 'surveys', SI_MODEL),                 # monograph
    ('P5', Doi('10.21203/rs.3.rs-4840802/v1'), 'invents', SIS_MODEL),            # preprint (Research Square)
    # Its journal is on the portal (Numerische Mathematik, Q78127) without ISSN: found by its Wikidata QID
    ('P21', Doi('10.1007/s00211-026-01579-7'), 'uses', SI_MODEL),
    # New, from DataCite
    ('P6', Doi('10.5281/zenodo.6569901'), 'documents', SI_MODEL),                # Zenodo presentation
    ('P7', Doi('10.5281/zenodo.10137957', typed='zenodo:10137957'), 'uses', SIS_MODEL),   # Zenodo poster
    ('P8', Doi('10.48550/arXiv.2612.06256', typed='arxiv:2612.06256'), 'studies', SI_MODEL),  # arXiv preprint
    # On the MaRDI Portal
    ('P9', Doi('10.1007/BF01386390', 'mardi:Q78129'), 'surveys', SIS_MODEL),     # Dijkstra, by DOI
    ('P10', Doi('', 'mardi:Q1755889', typed='zbmath:7000289'), 'invents', SI_MODEL),       # by zbMATH DE number
    # by Zbl number (another document: one item may have only one page)
    ('P11', Doi('', 'mardi:Q2061718', typed='zbmath:Zbl 1500.35246'), 'documents', SIS_MODEL),
    ('P12', Doi('10.5281/zenodo.10688674', 'mardi:Q6483241'), 'uses', SI_MODEL),  # the importer's item, version 2
    # On Wikidata
    ('P13', Doi('10.21105/JOSS.08516', 'wikidata:Q140788680'), 'studies', SIS_MODEL),      # academic journal article
    ('P14', Doi('10.1590/ABD1806-4841.20163875', 'wikidata:Q42427700'), 'surveys', SI_MODEL),  # case report
    ('P15', Doi('10.1017/CBO9780511763267.008', 'wikidata:Q124314333'), 'invents', SIS_MODEL),  # scholarly chapter
    ('P16', Doi('10.26616/NIOSHPUB2011195', 'wikidata:Q25930566'), 'documents', SI_MODEL),  # technical report
    ('P17', Doi('10.26021/8878', 'wikidata:Q112866993'), 'uses', SIS_MODEL),               # master's thesis
    ('P18', Doi('10.7765/9781526148889', 'wikidata:Q142280991'), 'studies', SI_MODEL),     # edited volume
    ('P19', Doi('10.1017/S0068113X00001689', 'wikidata:Q58435487'), 'surveys', SIS_MODEL),  # book review
    ('P20', Doi('10.21105/joss.02404', 'wikidata:Q106245557'), 'invents', SI_MODEL),       # seg1d, series ordinals
]


def describe(doc):
    doc.tab('model', 'MM1', SIS_MODEL)
    doc.tab('model', 'MM2', SI_MODEL)
    for tab, publication, relation, model in PUBLICATIONS:
        page = doc.tab('publication', tab, publication)
        page.block('publication-to-entity', {'entity-relation': relation, 'entity-relatant': [model]})
