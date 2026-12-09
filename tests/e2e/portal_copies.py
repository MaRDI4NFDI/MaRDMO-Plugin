'''Local copies of a documentation's MaRDI Portal items, for the round trip (#242).

The synthetic documentations refer to items of the MaRDI Portal, which the local
Wikibase has not.  For each, :func:`copy_portal_items` creates a minimal item on
the local Wikibase from what the documentation knows: its label and
description (the text of the answer), and, for an item with a page, the
class, community and profile of its section (core.markers.SECTION_MARKERS),
as an item MaRDMO exported would have them.  A publication's copy has its
identifiers too (DOI, arXiv ID, zbMATH numbers), as the portal item has them:
an invalid one of the portal is a hint, not an error (#167).  The portal's
authors and journals in the hidden citation data are copied as well (their
name and description, the markers of authors and journals), and so are
their languages (without markers: MaRDMO never creates a language).  The
documentation then refers to the copies, which stay items of the portal: the
checks treat them as such (hints, no page needed), and the export adds
statements to them.
'''
import requests

from MaRDMO.components.publication.worker import IDENTIFIER_PROPERTIES
from MaRDMO.core.config import get_options, get_properties, get_url
from MaRDMO.core.markers import MARKER_PROPERTIES, PUBLICATION_MARKERS, SECTION_MARKERS
from MaRDMO.core.properties import get_mathmoddb
from MaRDMO.core.values import extract_parts
from MaRDMO.export.payload.bodies import items_url


def catalog_key(documentation):
    '''The key of SECTION_MARKERS for the documentation's catalog.'''
    name = str(documentation.catalog)
    return next(key for key in ('algorithm', 'workflow', 'model') if key in name)


def portal_items(documentation):
    '''``{QID of the portal: (text, section of its page or None)}`` of the documentation's portal items.

    A quantity kind's section is ``quantity kind``: its page is in the quantity
    section, and its answer "quantity or quantity kind" tells (as the export
    decides its markers).
    '''
    kind = get_mathmoddb().get(key='QuantityKind')['url']
    kinds = set(documentation.values.filter(attribute__uri__endswith='/quantity/is-quantity-or-quantity-kind',
                                            option__uri=kind).values_list('set_index', flat=True))
    found = {}
    for value in documentation.values.filter(external_id__startswith='mardi:').select_related('attribute'):
        path = value.attribute.uri.split('/domain/', 1)[1]
        section = path.rsplit('/', 1)[0] if path.endswith('/id') and not value.set_prefix else None
        if section == 'quantity' and value.set_index in kinds:
            section = 'quantity kind'
        text, known = found.get(value.external_id, (None, None))
        found[value.external_id] = (text or value.text, known or section)
    return found


def statements(markers):
    '''The REST statements of the markers (class, community, profile) of a section.'''
    properties = get_properties()
    result = {}
    for kind, qid in markers.qids().items():
        if qid:
            prop = properties[MARKER_PROPERTIES[kind]]
            result.setdefault(prop, []).append({'property': {'id': prop, 'data_type': 'wikibase-item'},
                                                'value': {'type': 'value', 'content': qid}})
    return result


# The copies made in this run, by the portal's QID: the documentations share portal items, and
# all tests share one Wikibase, so an item is copied once
COPIES = {}


def identifiers(documentation, set_index):
    '''The REST statements of the identifiers of the publication page *set_index* (its reference answers).'''
    options = {uri: key for key, uri in get_options().items()}
    properties = get_properties()
    result = {}
    for value in documentation.values.filter(attribute__uri__endswith='/publication/reference', set_index=set_index,
                                             option__isnull=False).select_related('option'):
        name = IDENTIFIER_PROPERTIES.get(options.get(value.option.uri))
        if name and value.text:
            prop = properties[name]
            result.setdefault(prop, []).append({'property': {'id': prop, 'data_type': 'external-id'},
                                                'value': {'type': 'value', 'content': value.text}})
    return result


def text_of(documentation, field, value):
    '''The text of the citation answer *field* (``author/name`` ...) next to the citation answer *value*.'''
    found = documentation.values.filter(attribute__uri__endswith=f'/publication/{field}', set_index=value.set_index,
                                        collection_index=value.collection_index).first()
    text = found.text if found else ''
    return '' if text == 'No Description Provided!' else text


def copy_citation_items(documentation, headers):
    '''Copies of the portal's authors, journals and languages in the hidden citation data; the data refers to them.

    A language has no markers: MaRDMO only refers to the portal's languages,
    it never creates one (e.g. "English", synthetic_publications).
    '''
    for kind in ('author', 'journal', 'language'):
        for value in documentation.values.filter(attribute__uri__endswith=f'/publication/{kind}/id',
                                                 text__startswith='mardi:'):
            if value.text not in COPIES:
                markers = PUBLICATION_MARKERS.get(kind)
                COPIES[value.text] = 'mardi:' + create(headers, text_of(documentation, f'{kind}/name', value),
                                                       text_of(documentation, f'{kind}/description', value),
                                                       statements(markers) if markers else {})
            type(value).objects.filter(pk=value.pk).update(text=COPIES[value.text])


def create(headers, label, description, claims):
    '''A new item on the local Wikibase: its QID.  A namesake of another item (label and
    description) gets a number in its description, as two items of the portal may have the same
    name and description in a documentation.'''
    url = items_url(get_url('mardi', 'uri'))
    for number in range(10):
        item = {'labels': {'en': label} if label else {}, 'statements': claims}
        text = f'{description} ({number + 1})' if number else description
        if text:
            item['descriptions'] = {'en': text}
        answer = requests.post(url, json={'item': item, 'comment': 'MaRDMO end-to-end tests'}, headers=headers,
                               timeout=60)
        if answer.status_code != 422 or 'duplicate' not in answer.text:
            break
    assert answer.status_code == 201, f'{label!r}: {answer.status_code} {answer.text[:300]}'
    return answer.json()['id']


def copy_portal_items(documentation, headers):
    '''Create the copies and let the documentation refer to them: ``{QID of the portal: local QID}``.'''
    markers = SECTION_MARKERS[catalog_key(documentation)]
    pages = {value.external_id: value.set_index for value in documentation.values.filter(
        attribute__uri__endswith='/publication/id', set_prefix='', external_id__startswith='mardi:')}
    copies = {}
    for identifier, (text, section) in portal_items(documentation).items():
        label, description, _ = extract_parts(text or '')
        if description == 'No Description Provided!':
            description = ''
        claims = statements(markers[section]) if section in markers else {}
        if section == 'publication' and identifier in pages:
            claims.update(identifiers(documentation, pages[identifier]))
        if identifier not in COPIES:
            COPIES[identifier] = f'mardi:{create(headers, label, description, claims)}'
        copies[identifier] = COPIES[identifier]
    for value in documentation.values.filter(external_id__startswith='mardi:'):
        type(value).objects.filter(pk=value.pk).update(external_id=copies[value.external_id])
    copy_citation_items(documentation, headers)
    return copies
