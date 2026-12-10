'''Module containing handlers for the Publication documentation sub-package.

Listens to RDMO model signals to keep publication-related questionnaire state
consistent.  For example, cleans up dependent ``Value`` objects when a
publication set entry is deleted.

A publication is selected by its identifier (#158, #219).  One of the MaRDI
Portal or Wikidata is filled from there at once; a new one (``doi:…``,
``arxiv:…``, ``zbmath:…``) gets its identifier, and its citation is looked up
in the background
(:func:`lookup_publication`): Crossref, DataCite, zbMATH and doi.org take
seconds, which the interview does not wait for.

Provides:

- :class:`Information` — signal receiver class with ``citation`` and
  ``publication_delete`` handler methods; routed via ``router.py``
- :func:`lookup_publication` — the background lookup of a new publication
'''
import logging
import threading

from django.db import connection, transaction
from rdmo.projects.models import Project, Value

from dataclasses import replace

from ...core.constants import BASE_URI, WIKIDATA
from ...core.config import get_items, get_properties, get_questions, get_url
from ...core.properties import get_publication_mapping
from ...core.values import NO_DESCRIPTION, NO_LABEL
from ...sources.sparql import get_sparql_query
from ...sources.sparql import query_sparql
from ..fill.adders import add_basics, add_references, add_relations_flexible
from ...project.baseline import filled_page
from ...core.ids import is_portal_item, is_user_id, publication_identifier
from ...core.values import extract_parts

from .constants import PROPS, routing, ITEMINFOS, CITATIONINFOS, LANGUAGES, JOURNALS, AUTHORS
from .utils import citation_of, clean_background_data
from .entities import Publication
from .worker import (best_citation, merged_identifiers, typed_identifiers, write_citation, write_entrytype,
                     write_identifiers)
from .classes import publication_entrytypes, with_entrytype

logger = logging.getLogger(__name__)

# Every answer MaRDMO writes for a publication, besides its ID and relations
BACKGROUND_DATA = ITEMINFOS | CITATIONINFOS | LANGUAGES | JOURNALS | AUTHORS

# Publications per citation query
CITATION_BATCH = 50


def _query_citations(source, external_ids):
    '''Return ``{external_id: row}`` with the citation query row of each publication.

    Queries *source* (``mardi`` or ``wikidata``) for :data:`CITATION_BATCH`
    publications at a time.  Publications of a failed query are missing.
    '''
    rows = {}
    for start in range(0, len(external_ids), CITATION_BATCH):
        chunk = external_ids[start:start + CITATION_BATCH]
        query = get_sparql_query(
            f'components/publication/queries/doi_from_{source}.sparql'
        ).format(
            ' '.join(f'wd:{external_id.split(":")[1]}' for external_id in chunk),
            scholarly=WIKIDATA['scholarly'],
            **get_items(),
            **get_properties()
        )
        for row in query_sparql(query, get_url(source, 'sparql')):
            key = f"{source}:{row['publication']['value'].rsplit('/', 1)[-1]}"
            # Several DOIs give several rows; the first one is used.  Wikidata gives a row
            # from each of its graphs (#228): the one that has the publication counts
            if key not in rows or (not _has_data(rows[key]) and _has_data(row)):
                rows[key] = row
    return rows


# The placeholders of the citation query where a publication has no label or description
_NOT_PROVIDED = {'label': NO_LABEL, 'description': NO_DESCRIPTION}


def _row_value(row, key):
    '''The *key* (``label``, ``description``) of the citation query *row*; ``None`` where it has none.'''
    value = row.get(key, {}).get('value')
    return value if value and value != _NOT_PROVIDED[key] else None


def _has_data(row):
    '''Whether the citation row *row* has the publication (a DOI or a label), not just its ID.'''
    return bool(row.get('doi')) or row.get('label', {}).get('value') not in (None, NO_LABEL)


def _filter_pub_by_class(data, class_set):
    '''Return a copy of *data* with every relation field filtered to entities in *class_set*.'''
    fields = ['analyzes', 'applies', 'documents', 'invents', 'studies', 'surveys', 'uses']
    return replace(data, **{
        f: [v for v in getattr(data, f) if v.item_class in class_set]
        for f in fields
    })


class Information:
    '''Class containing functions, querying external sources for specific
       entities and integrating the related metadata into the questionnaire.'''

    def __init__(self):
        '''Load publication questions, publication role mapping, and the base URI.'''
        self.questions           = get_questions('publication')
        self.publication_mapping = get_publication_mapping()
        self.base                = BASE_URI

    def citation(self, instance):
        '''Handle a Publication ID-field save: populate citation metadata.

        A publication of the MaRDI Portal or Wikidata is filled from there
        (:meth:`fill_citation`); a new one selected by its identifier
        (``doi:…``, ``arxiv:…``, ``zbmath:…``; #158, #219) gets it and a
        lookup in the background (:meth:`new_publication`).

        Args:
            instance: RDMO :class:`~rdmo.projects.models.Value` that was just saved.
        '''
        identifier = getattr(instance, 'mardmo_identifier', None) or publication_identifier(instance.text)
        if identifier and identifier[1] and is_user_id(instance.external_id) and instance.snapshot is None:
            self.new_publication(instance.project, instance.set_index, instance.external_id, identifier)
            return
        self.fill_citation(
            project     = instance.project,
            text        = instance.text,
            external_id = instance.external_id,
            set_index   = instance.set_index,
            catalog     = str(getattr(instance.project, 'catalog', '')),
            snapshot    = instance.snapshot,
        )

    def new_publication(self, project, set_index, external_id, identifier):
        '''Give the new publication *set_index* its identifier and look up its citation in the background (#158).

        *identifier* is ``(scheme, identifier)``, e.g. ``('arxiv', '2301.01234')``.
        The answers of a publication the page had before are removed; the
        identifier (an arXiv ID with its DOI) is kept as the publication's
        reference (hidden, read by the checks and the export).  The lookup
        starts once these answers are committed, so it finds them
        (:func:`lookup_publication`).
        '''
        publication = self.questions["Publication"]
        clean_background_data(key_dict=BACKGROUND_DATA, questions=publication, project=project,
                              snapshot=None, set_index=set_index)
        write_identifiers(project, set_index, typed_identifiers(*identifier))
        project_id = project.pk
        transaction.on_commit(lambda: start_lookup(project_id, set_index, external_id, identifier))

    def fill_citation(self, project, text, external_id, set_index, catalog='', snapshot=None):
        '''Populate publication citation metadata from the MaRDI Portal or Wikidata.

        Single-publication case of :meth:`fill_citations`.

        Args:
            project:     RDMO project instance.
            text:        Text of the ID answer (``"Label (Description) [source]"``): the
                         page's name and description where the citation query has none.
            external_id: External ID string in ``"source:id"`` format.
            set_index:   Set-index of the publication page.
            catalog:     Active catalog URI string (used for relation dispatch).
            snapshot:    RDMO snapshot (``None`` for the current snapshot).
        '''
        fallback = extract_parts(text)[:2] if text else None
        self.fill_citations(project, [(fallback, external_id, set_index)], catalog, snapshot)

    def fill_citations(self, project, entries, catalog='', snapshot=None):
        '''Populate citation metadata for several publications at once.

        Cleans any previously stored background data of every entry, then (for
        publications of the MaRDI Portal and Wikidata) fetches the SPARQL
        citation data with one query per source and :data:`CITATION_BATCH`
        publications, writes the page's name and description once (from the
        query, else from the entry's *fallback*, #229), stores references, and
        writes catalog-specific Publication–Entity / Publication–Algorithm /
        Publication–Benchmark/Software relations.

        Args:
            project:  RDMO project instance.
            entries:  Iterable of ``(fallback, external_id, set_index)`` tuples;
                      *fallback* is ``(label, description)``, ``None`` for an
                      answer without text.
            catalog:  Active catalog URI string (used for relation dispatch).
            snapshot: RDMO snapshot (``None`` for the current snapshot).
        '''

        publication = self.questions["Publication"]

        by_source = {}
        for fallback, external_id, set_index in entries:
            clean_background_data(
                key_dict  = ITEMINFOS | CITATIONINFOS | LANGUAGES | JOURNALS | AUTHORS,
                questions = publication,
                project   = project,
                snapshot  = snapshot,
                set_index = set_index
            )

            # Own publications have no citation to query
            if not fallback or not is_portal_item(external_id):
                continue

            source = external_id.split(':')[0]
            by_source.setdefault(source, []).append((fallback, external_id, set_index))

        # The class of each publication, or what it is instead (#224); one query per source
        entrytypes = publication_entrytypes([external_id for publications in by_source.values()
                                             for _, external_id, _ in publications])
        for source, publications in by_source.items():
            rows = _query_citations(source, [external_id for _, external_id, _ in publications])
            for fallback, external_id, set_index in publications:
                if external_id in entrytypes:
                    write_entrytype(project, set_index, entrytypes[external_id])
                row = rows.get(external_id, {})
                # Name and description once, on the publication's tab (set_prefix
                # '') as the preview stores them for publications found by DOI
                add_basics(
                    project     = project,
                    label       = _row_value(row, 'label') or fallback[0],
                    description = _row_value(row, 'description') or fallback[1],
                    questions   = self.questions,
                    item_type   = 'Publication',
                    index       = (set_index, '')
                )
                if external_id in rows:
                    self._write_citation(project, row, source, set_index, catalog)
                # The page is filled: its answers become the item's baseline (#241)
                filled_page(project, self.questions['Publication']['uri'], set_index, external_id)

    def _write_citation(self, project, row, source, set_index, catalog):
        '''Write references and relations of one publication from its query *row*.'''
        publication = self.questions["Publication"]

        # Structure the data
        data = Publication.from_query([row])
        if source == 'wikidata':
            # Some Wikidata publications have their DOI with a leading "/"; the user
            # cannot correct it (a hidden answer), and the portal does not take it
            data.reference = {index: [option, text.lstrip('/')] for index, (option, text) in data.reference.items()}

        add_references(
            project   = project,
            data      = data,
            uri       = f'{BASE_URI}{publication["Reference"]["uri"]}',
            set_index = set_index
        )

        if source != 'mardi':
            return

        catalog_slug = catalog.rsplit('/', 1)[-1]
        items        = get_items()

        for rule in routing().get(catalog_slug, []):
            class_set = {f"mardi:{items[c]}" for c in rule['classes']}
            add_relations_flexible(
                project   = project,
                data      = _filter_pub_by_class(data, class_set),
                props     = {'keys': PROPS[rule['props']], 'mapping': getattr(self, rule['mapping'])},
                index     = {'set_prefix': set_index},
                statement = {
                    'relation': f'{BASE_URI}{publication[rule["relation"]]["uri"]}',
                    'relatant': f'{BASE_URI}{publication[rule["relatant"]]["uri"]}',
                },
            )

    def publication_delete(self, instance):
        '''Handle Publication set deletion: remove hidden citation background data.

        Called by the post-delete router when a Value for the top-level Publication
        set attribute is deleted.  Removes all background citation fields (item info,
        language, journal, author) for the deleted set index.

        Args:
            instance: RDMO :class:`~rdmo.projects.models.Value` that was just deleted.
        '''
        clean_background_data(
            key_dict  = ITEMINFOS | CITATIONINFOS | LANGUAGES | JOURNALS | AUTHORS,
            questions = self.questions["Publication"],
            project   = instance.project,
            snapshot  = instance.snapshot,
            set_index = instance.set_index
        )


def start_lookup(project_id, set_index, external_id, identifier):
    '''Start :func:`lookup_publication` in a thread of its own (the interview does not wait for it).'''
    threading.Thread(target=lookup_publication, args=(project_id, set_index, external_id, identifier),
                     daemon=True).start()


def lookup_publication(project_id, set_index, external_id, identifier):
    '''Look up the citation of the new publication *set_index* by its identifier and write it (#158, #219).

    *identifier* is ``(scheme, identifier)``.  Asks every source
    (:func:`~.utils.citation_of`: the MaRDI Portal, Wikidata, Crossref,
    DataCite, zbMATH, doi.org, ORCID for the authors), then writes the
    citation of the most trusted one into the publication's hidden answers
    (:func:`~.worker.write_citation`) and the identifiers the sources know
    (a zbMATH document's DOI, an arXiv paper's arXiv ID), not its ID nor any
    relation.  Nothing is written if no source knows the publication, or if
    the page has another publication by now (changed or deleted while the
    lookup ran); the preview fills a missing citation later.  Runs in a
    thread of its own: it closes its database connection at the end.
    '''
    scheme, typed = identifier
    try:
        def unchanged(project):
            publication = get_questions('publication')["Publication"]
            return Value.objects.filter(
                project=project, snapshot=None, attribute__uri=f'{BASE_URI}{publication["ID"]["uri"]}',
                set_prefix='', set_index=set_index, external_id=external_id,
            ).exists() and Value.objects.filter(
                project=project, snapshot=None, attribute__uri=f'{BASE_URI}{publication["Reference"]["uri"]}',
                set_index=set_index, text=typed,
            ).exists()
        look_up_citation(project_id, set_index, identifier, unchanged)
    except Exception:  # pylint: disable=broad-exception-caught
        # A thread of its own: nobody would see the error otherwise
        logger.exception('Could not look up the publication %s:%s', scheme, typed)
    finally:
        connection.close()


def look_up_citation(project_id, set_index, identifier, still=None):
    '''Look up the citation of the publication *set_index* by its identifier and write it; ``True`` if written.

    What :func:`lookup_publication` does, in the calling thread: asks every
    source (:func:`~.utils.citation_of`) and writes the citation of the most
    trusted one and the identifiers the sources know into the publication's
    hidden answers.  *still*, if given, is asked with the project just
    before the writing: if it says no, nothing is written.  Used by
    :func:`MaRDMO.services.publication` too.
    '''
    scheme, typed = identifier
    citations = citation_of(scheme, typed)
    data = with_entrytype(best_citation(citations)) if citations else None
    if data is None:
        logger.info('No source knows the publication %s:%s', scheme, typed)
        return False
    project = Project.objects.filter(pk=project_id).first()
    if project is None or (still is not None and not still(project)):
        return False
    publication = get_questions('publication')["Publication"]
    clean_background_data(key_dict=BACKGROUND_DATA, questions=publication, project=project,
                          snapshot=None, set_index=set_index)
    write_citation(project, set_index, data)
    write_identifiers(project, set_index, merged_identifiers(typed_identifiers(scheme, typed), citations))
    return True
