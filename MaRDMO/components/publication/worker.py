'''The citation of a publication: looked up by its identifier and written into the questionnaire.

Provides:

- :class:`PublicationRetriever` — fetches citation metadata for a DOI, arXiv
  ID or zbMATH number and writes the results into the questionnaire via the
  adders module
- :func:`best_citation`, :func:`write_citation` — the citation of the most
  trusted source, written into the publication page
- :func:`typed_identifiers`, :func:`merged_identifiers`,
  :func:`lookup_identifier`, :func:`write_identifiers` — the identifiers of
  a publication (#219): its hidden reference answers

The export of publications: :class:`MaRDMO.export.worker.CatalogExport`.
'''

import html
import re
from multiprocessing.pool import ThreadPool
from types import SimpleNamespace

from .constants import ITEMINFOS, CITATIONINFOS, JOURNALS, AUTHORS, LANGUAGES
from .utils import citation_of, clean_background_data
from .classes import publication_entrytypes, with_entrytype
from ...core.markers import PUBLICATION_CLASSES
from .types import not_publication

from rdmo.projects.models import Value

from ...core.constants import BASE_URI
from ...core.config import get_options, get_questions
from ...project.writes import commit_writes, value_editor
from ...core.ids import arxiv_doi, arxiv_id_of_doi, clean_arxiv_id, is_user_id, zbmath_kind, zenodo_record
from ..fill.adders import add_references

# Publications whose citation data is looked up at the same time
CITATION_LOOKUPS_IN_PARALLEL = 3


# Formatting tags in fetched titles (Crossref, DataCite, ...); only these are
# removed, so a title like "a < b and c > d" keeps its text
_FORMATTING_TAG_RE = re.compile(
    r'</?(?:i|b|u|em|strong|sup|sub|scp|tt|sc|span|jats:[a-z-]+|mml:[a-z]+)(?:\s[^<>]*)?/?>',
    re.IGNORECASE,
)


def _single_line(text):
    '''Collapse whitespace (incl. line breaks), remove formatting tags and decode HTML entities in fetched metadata text.

    Crossref/DataCite titles and names occasionally contain line breaks, which
    the MaRDI Portal rejects, formatting tags (``<i>``, ``<sup>``) and HTML
    entities (``&amp;``), which would end up literally in labels.  Users
    cannot edit this background data, so it is normalised when stored instead
    of blocking the export.
    '''
    if not isinstance(text, str):
        return text
    return ' '.join(html.unescape(_FORMATTING_TAG_RE.sub('', text)).split())


# The sources of a citation, in the order they are trusted
CITATION_SOURCES = ('mardi', 'wikidata', 'crossref', 'datacite', 'zbmath', 'doi')


def best_citation(citations):
    '''The citation of the first source in :data:`CITATION_SOURCES` that knows the publication, or ``None``.

    Args:
        citations: The result of :func:`~.utils.get_citation` (``{source: Publication or None}``).
    '''
    return next((citations[source] for source in CITATION_SOURCES if citations.get(source)), None)


# The identifiers of a publication, as option keys of its reference answers, in
# the order they are stored and exported (#219)
PUBLICATION_IDENTIFIERS = ('DOI', 'ARXIV', 'ZBMATH_DE', 'ZBMATH_ZBL')


# The portal property of each identifier; the Zenodo record of a Zenodo DOI is no reference
# answer, it is derived from the DOI (#225)
IDENTIFIER_PROPERTIES = {'DOI': 'DOI', 'ARXIV': 'arXiv ID', 'ZBMATH_DE': 'zbMATH DE Number',
                         'ZBMATH_ZBL': 'zbMATH Open document ID', 'ZENODO': 'Zenodo ID'}


def exported_identifiers(references):
    '''``{option key: text}`` of the identifiers the export writes for a new publication with *references* (#219).

    Every identifier it has; an arXiv paper always its arXiv ID, bare (no
    version, no prefix): other scripts on the MaRDI Portal find preprints by it.
    A Zenodo record also its record ID (``ZENODO``, the portal's "Zenodo ID",
    #225): as the Zenodo importer's items have it, which then takes care of
    the item and finds it again.
    '''
    identifiers = {key: text.strip() for key, text in identifiers_of(references).items() if text.strip()}
    arxiv_id = identifiers.get('ARXIV') or arxiv_id_of_doi(identifiers.get('DOI'))
    if arxiv_id:
        identifiers['ARXIV'] = clean_arxiv_id(arxiv_id)
    exported = {key: identifiers[key] for key in PUBLICATION_IDENTIFIERS if identifiers.get(key)}
    record = zenodo_record(identifiers.get('DOI'))
    if record:
        exported['ZENODO'] = record
    return exported


def identifiers_of(references):
    '''``{option key: text}`` of the identifiers among the reference answers *references* ``{index: [option, text]}``.'''
    options = get_options()
    keys = {options[key]: key for key in PUBLICATION_IDENTIFIERS}
    found = {}
    for option, text in (references or {}).values():
        if option in keys and text:
            found.setdefault(keys[option], text)
    return found


def typed_identifiers(scheme, identifier):
    '''``{option key: text}`` of the identifier the user selected a new publication by.

    An arXiv paper has its DOI too (``10.48550/arXiv.<ID>``).
    '''
    if scheme == 'arxiv':
        return {'DOI': arxiv_doi(identifier), 'ARXIV': identifier}
    if scheme == 'zbmath':
        return {'ZBMATH_ZBL' if zbmath_kind(identifier) == 'zbl' else 'ZBMATH_DE': identifier}
    return {'DOI': identifier}


def merged_identifiers(known, citations):
    '''*known* ``{option key: text}`` with the identifiers the *citations* add, the most trusted source first.

    The known ones stay as they are.  Every source has only the
    publication's own (the arXiv ID of an arXiv paper, the zbMATH numbers
    of a zbMATH document; not those of its preprint or journal version).
    '''
    merged = dict(known)
    for source in CITATION_SOURCES:
        if citations.get(source):
            for key, text in identifiers_of(citations[source].reference).items():
                merged.setdefault(key, text)
    return {key: merged[key] for key in PUBLICATION_IDENTIFIERS if merged.get(key)}


def lookup_identifier(references):
    '''``(scheme, identifier)`` to look up the publication with the reference answers *references* by, or ``None``.

    Its DOI (an arXiv DOI: its arXiv ID), else its arXiv ID, else its zbMATH
    number (DE number first).
    '''
    identifiers = identifiers_of(references)
    if identifiers.get('DOI'):
        arxiv_id = arxiv_id_of_doi(identifiers['DOI'])
        return ('arxiv', arxiv_id) if arxiv_id else ('doi', identifiers['DOI'])
    if identifiers.get('ARXIV'):
        return 'arxiv', identifiers['ARXIV']
    number = identifiers.get('ZBMATH_DE') or identifiers.get('ZBMATH_ZBL')
    return ('zbmath', number) if number else None


def write_identifiers(project, set_index, identifiers):
    '''Make *identifiers* ``{option key: text}`` the reference answers of publication *set_index* (hidden).'''
    publication = get_questions('publication')["Publication"]
    reference = f'{BASE_URI}{publication["Reference"]["uri"]}'
    Value.objects.filter(project=project, snapshot=None, attribute__uri=reference, set_index=set_index).delete()
    options = get_options()
    add_references(project=project, uri=reference, set_index=set_index, data=SimpleNamespace(reference={
        index: [options[key], identifiers[key]] for index, key in enumerate(identifiers)}))


def write_citation(project, set_index, data):
    '''Write the citation *data* (:class:`~MaRDMO.components.publication.entities.Publication`) into the hidden answers of publication *set_index*.

    Name, description, entry type, title, date, volume, issue, pages, and the
    languages, journals and authors, each as one answer (metadata text on one
    line, see :func:`_single_line`).  The preview writes them, and the lookup
    of a new publication in the background (#158).
    '''
    questions = get_questions('publication')["Publication"]
    for uri, data_key in (ITEMINFOS | CITATIONINFOS).items():
        value_editor(project=project, uri=f'{BASE_URI}{questions[uri]["uri"]}',
                     info={'text': _single_line(getattr(data, data_key)), 'set_index': set_index})
    for parts, mapping in ((data.language, LANGUAGES), (data.journal, JOURNALS), (data.authors, AUTHORS)):
        for idx, part in enumerate(parts):
            for uri, data_key in mapping.items():
                value_editor(project=project, uri=f'{BASE_URI}{questions[uri]["uri"]}',
                             info={'text': _single_line(getattr(part, data_key)), 'collection_index': idx,
                                   'set_index': set_index})


def write_entrytype(project, set_index, entrytype):
    '''Write the Entrytype of publication *set_index*: its class, or what it is instead (#224).'''
    questions = get_questions('publication')["Publication"]
    value_editor(project=project, uri=f'{BASE_URI}{questions["Entrytype"]["uri"]}',
                 info={'text': entrytype, 'set_index': set_index})


class PublicationRetriever:
    '''Retrieve Metadata from MaRDI Portal, Wikidata, and other
       sources like Crossref, DataCite, zbMath, DOI, and ORCid for Workflow,
       Model, and Algorithm documentation.'''

    # Get Publication-related Questions
    questions = get_questions('publication')

    def get_information(self, project, snapshot, answers):
        '''Look up and store the citations that new and Wikidata publications are missing (#158).

        The export creates both, with their citation.  A new publication
        (``user:`` ID, selected by its DOI) gets it in the background when it
        is selected; one whose lookup failed or has not finished, those of
        imported projects, and the Wikidata publications (selected, or added
        with a Wikidata item) get it here.  Publications of the MaRDI Portal
        need none.  Nothing here changes the ID of a publication.

        Args:
            project:  RDMO project instance.
            snapshot: RDMO snapshot (``None`` for the current snapshot).
            answers:  Top-level answers dict; the caller reads the answers
                      again to show what was stored.

        Returns:
            *answers*, unchanged.
        '''
        if snapshot is None:
            self._catch_up_entrytypes(project, answers)
        for key, citations in self._lookup_citations(answers).items():
            data = with_entrytype(best_citation(citations))
            if data is None:
                continue
            # What its selection found not to be a publication stays so (#224)
            stored = answers['publication'][key].get('entrytype')
            if not_publication(stored) and snapshot is None:
                data.entrytype = stored
            clean_background_data(
                key_dict  = ITEMINFOS | CITATIONINFOS | LANGUAGES | JOURNALS | AUTHORS,
                questions = self.questions["Publication"],
                project   = project,
                snapshot  = snapshot,
                set_index = key
            )
            write_citation(project, key, data)
            publication = answers['publication'][key]
            if is_user_id(publication.get('ID')) and snapshot is None:
                # A new publication gets the identifiers the sources know (#219)
                known = identifiers_of(publication.get('reference'))
                merged = merged_identifiers(known, citations)
                if merged != known:
                    write_identifiers(project, key, merged)
        return answers

    @staticmethod
    def _catch_up_entrytypes(project, answers):
        '''Tell the Entrytype of the portal and Wikidata publications that have none yet, and store it (#224).

        Publications selected before #224 have none, or the label of their
        Wikidata class; one query per source for all of them.  One whose
        source does not answer is asked again at the next preview.
        '''
        publications = answers.get('publication', {})
        missing = {key: publication['ID'] for key, publication in publications.items()
                   if (publication.get('ID') or '').startswith(('mardi:', 'wikidata:'))
                   and publication.get('entrytype') not in PUBLICATION_CLASSES
                   and not not_publication(publication.get('entrytype'))}
        if not missing:
            return
        found = publication_entrytypes(list(missing.values()))
        for key, identifier in missing.items():
            if identifier in found:
                write_entrytype(project, key, found[identifier])
                publications[key]['entrytype'] = found[identifier]

    @staticmethod
    def _lookup_citations(answers):
        '''Look up the citations of the new and Wikidata publications with an identifier and no citation yet, in parallel.

        Without citation means without title (a Wikidata publication has its
        name and description already).

        Returns:
            Dict mapping the publication's set index to the result of
            :func:`~.utils.get_citation`.
        '''
        identifiers = {
            key: identifier
            for key, publication in answers.get('publication', {}).items()
            if (is_user_id(publication.get('ID')) or (publication.get('ID') or '').startswith('wikidata:'))
            and not publication.get('title')
            and (identifier := lookup_identifier(publication.get('reference')))
        }
        if not identifiers:
            return {}
        commit_writes()
        with ThreadPool(min(CITATION_LOOKUPS_IN_PARALLEL, len(identifiers))) as pool:
            results = pool.starmap(citation_of, identifiers.values())
        return dict(zip(identifiers, results, strict=True))
