'''The wide synthetic documentation of publications: real-world data, as messy as it comes.

Sixty-one publications of the last 0.8.0 test, linked to three models of the
MaRDI Portal.  tools/synthetic/publications.py has every way a publication gets
into MaRDMO; this one has the variety of what the sources hold and of what a
user pastes:

- Crossref types beyond articles (dissertation, report, proceedings without
  authors, encyclopedia entries) and articles with 129 authors, authors without family name, TeX,
  HTML, non-Latin and accented titles, a doubled ISSN;
- DataCite repositories beyond Zenodo (figshare, TIB, KIT, DepositOnce,
  ETH, WIAS, Refubium) and their types of text (thesis, working paper,
  poster, conference article), versioned DOIs and record links (software,
  data sets and the like are refused as publications, #224);
- arXiv IDs with version, as links (abstract and PDF), with "arXiv:", of the
  old scheme with its subject class;
- zbMATH JFM and Zbl numbers, ``an:``, links, DE numbers, and a Zbl number
  the portal only knows by its DE number (MaRDMO asks zbMATH for it);
- DOIs pasted as links (doi.org, dx.doi.org), in upper case, and an arXiv
  DOI, of publications on the portal;
- Wikidata publications of further classes (doctoral thesis, conference
  paper, preprint, encyclopedia article, retracted article, news), with
  authors as items, as name strings or both, 295 authors, a DOI with
  ``<``, ``>`` and ``;``;
- a publication of the other publication documentation (the round trip
  exports that one first: here it is on the portal).

The new identifiers were checked on 2026-12-09 to be on neither the portal
nor Wikidata, those of the portal and Wikidata to be there.
'''
from .writer import Doi, Portal, Wikidata

SIS_MODEL = Portal('Q6675171', 'susceptible infectious susceptible model')
SI_MODEL = Portal('Q6675167', 'susceptible infectious model')
# The portal's logistic equation (Q7283716) has no model profile: the dropdown offers its Wikidata twin,
# the preview the portal item ("Use this item")
LOGISTIC = Wikidata('Q736352', 'logistic equation')
MODELS = (SIS_MODEL, SI_MODEL, LOGISTIC)
RELATIONS = ('documents', 'studies', 'uses', 'surveys', 'invents')


def arxiv(identifier, typed):
    '''A new arXiv preprint, typed as *typed*.'''
    return Doi(f'10.48550/arXiv.{identifier}', typed=f'arxiv:{typed}')


PUBLICATIONS = [
    # --- New, from Crossref: types
    Doi('10.70675/2876e7dcza217z4a39zb280z106fad3c3caa'),      # dissertation, a DOI of letters and z
    Doi('10.2172/2585972'),                                     # report (OSTI), some authors with ORCID iD
    Doi('10.55277/researchhub.n7sooh91'),                       # report, title "Research Article Titleー## …"
    Doi('10.22541/au.175225950.03002018/v1'),                   # posted content (Authorea), version in the DOI
    Doi('10.1063/12.0043998'),                                  # proceedings article (AIP), series ISSN
    Doi('10.1142/14740'),                                       # monograph (World Scientific), short DOI
    Doi('10.17537/icmbb26'),                                    # proceedings volume without authors
    Doi('10.1017/9781009701464'),                               # edited book
    Doi('10.53347/rid-213170'),                                 # encyclopedia entry (Radiopaedia)
    # --- New, from Crossref: articles
    Doi('10.7554/eLife.81916'),                                 # 129 authors (European COVID-19 Forecast Hub)
    Doi('10.33140/amlai.06.01.05'),                             # authors without family name
    Doi('10.1140/epjp/s13360-026-07315-2',                      # TeX in the title ($$(2+1)$$), pasted as a link
        typed='doi:https://doi.org/10.1140/epjp/s13360-026-07315-2'),
    Doi('10.47390/ts-v4i5y2026n10'),                            # Uzbek title in capitals, with ‘
    Doi('10.58225/mpmma.2026.1054'),                            # the same ISSN twice, "NAVIER—STOKES"
    Doi('10.1007/s10958-026-08662-2',                           # title in capitals, DOI typed in capitals
        typed='doi:10.1007/S10958-026-08662-2'),
    Doi('10.3917/pls.589.0008', typed='doi: https://dx.doi.org/10.3917/pls.589.0008'),  # French, dx link
    Doi('10.21711/2319023x2026/pmo1404'),                       # Portuguese, "Equações"
    # --- New, from DataCite
    Doi('10.5281/zenodo.25011807', typed='zenodo:https://zenodo.org/records/25011807'),  # preprint, record link
    Doi('10.5281/zenodo.25009192'),                             # journal article, title in capitals
    Doi('10.5281/zenodo.25014295', typed='zenodo:25014295'),     # dissertation, by record ID
    Doi('10.5281/zenodo.25005360'),                             # conference paper, five authors
    Doi('10.5281/zenodo.25010205'),                             # report
    Doi('10.5281/zenodo.25000707'),                             # book
    Doi('10.5281/zenodo.23472213'),                             # poster (Text)
    Doi('10.6084/m9.figshare.35068627.v2'),                     # preprint (figshare), version in the DOI
    Doi('10.34657/43967'),                                      # master's thesis (TIB)
    Doi('10.34657/39947'),                                      # working paper (TIB), German title
    Doi('10.5445/ir/1000200280'),                               # conference article (KIT), eight authors
    Doi('10.14279/depositonce-27001'),                          # doctoral thesis (TU Berlin)
    Doi('10.3929/ethz-c-000810764'),                            # working paper (ETH), "Rózsa: …"
    Doi('10.3929/ethz-c-000794449'),                            # working paper (ETH)
    Doi('10.20347/wias.preprint.3316'),                         # preprint (WIAS Berlin)
    Doi('10.17169/refubium-54808'),                             # article (Refubium, FU Berlin), German title
    # --- New, from arXiv
    arxiv('2611.13372', '2611.13372v3'),                        # third version, cross-listed
    arxiv('2612.00447', 'https://arxiv.org/abs/2612.00447'),    # link to the abstract
    arxiv('2611.36497', 'https://arxiv.org/pdf/2611.36497v1.pdf'),  # link to the PDF of a version
    arxiv('2612.12322', 'arXiv:2612.12322'),                    # "arXiv:" pasted after the prefix
    arxiv('math/0601001', 'math.QA/0601001'),                   # old scheme, with its subject class
    # --- On the MaRDI Portal
    Doi('', 'mardi:Q7458649', typed='arxiv:2611.23288'),        # by arXiv ID (the portal imports arXiv)
    Doi('', 'mardi:Q102015', typed='arxiv:1706.03762'),         # on the portal and Wikidata: the portal's
    Doi('', 'mardi:Q7447594', typed='doi:10.48550/arXiv.2611.01091'),  # by its arXiv DOI
    Doi('10.1137/24m1657626', 'mardi:Q6939919', typed='doi:10.1137/24M1657626'),  # DOI in capitals
    Doi('10.1080/17442508.2025.2513367', 'mardi:Q6925493',      # pasted as a link; "<i>" in the title
        typed='doi:https://doi.org/10.1080/17442508.2025.2513367'),
    Doi('', 'mardi:Q5911328', typed='zbmath:JFM 36.0430.01'),   # JFM number (1905)
    Doi('', 'mardi:Q6883312', typed='zbmath:Zbl 1582.92154'),   # Zbl number the portal has only by DE number
    Doi('', 'mardi:Q7314845', typed='zbmath:8240421'),          # DE number
    Doi('', 'mardi:Q4079002', typed='zbmath:an:0317.65026'),    # "an:"
    Doi('', 'mardi:Q2599515', typed='zbmath:https://zbmath.org/?q=an:64.1226.01'),  # link, JFM, French
    # --- On Wikidata
    Doi('10.11606/T.45.2026.TDE-18062026-135539', 'wikidata:Q140607715'),  # doctoral thesis (USP)
    Doi('10.1115/IMECE2021-68452', 'wikidata:Q112235969'),      # conference paper, authors as items
    Doi('10.18653/V1/2024.ACL-LONG.320', 'wikidata:Q131457969'),  # conference paper, authors as name strings
    Doi('10.1101/2020.02.18.20024315', 'wikidata:Q88974621'),   # preprint (medRxiv), items and name strings
    Doi('10.1002/9780470114209.CH22', 'wikidata:Q87825364'),    # encyclopedia article
    Doi('10.7554/ELIFE.12248', 'wikidata:Q36585931'),           # retracted article, "RETRACTED: …"
    Doi('10.1073/PNAS.2113561119', 'wikidata:Q123097196'),      # 295 authors
    Doi('10.1002/(SICI)1097-0258(19980430)17:8<857::AID-SIM777>3.0.CO;2-E', 'wikidata:Q28271313'),  # SICI DOI
    Doi('10.1038/D41586-026-02922-6', 'wikidata:Q141497442'),   # news (Nature)
    Doi('10.2139/SSRN.5921182', 'wikidata:Q142148495'),         # preprint (SSRN)
    Doi('', 'wikidata:Q99178595', typed='arxiv:math/0211159'),  # by an arXiv ID of the old scheme, no DOI
    # --- Of the other publication documentation (on the portal once that one is exported)
    Doi('10.21105/joss.10921'),
]


def describe(doc):
    for number, model in enumerate(MODELS):
        doc.tab('model', f'MM{number + 1}', model)
    for number, publication in enumerate(PUBLICATIONS):
        page = doc.tab('publication', f'P{number + 1}', publication)
        page.block('publication-to-entity', {'entity-relation': RELATIONS[number % len(RELATIONS)],
                                             'entity-relatant': [MODELS[number % len(MODELS)]]})
