'''Local copies of a documentation's MaRDI Portal items, for the round trip (#242).

The synthetic documentations refer to items of the MaRDI Portal, which the local
Wikibase has not.  For each, :func:`copy_portal_items` creates a minimal item on
the local Wikibase from what the documentation knows: its label and
description (the text of the answer), and, for an item with a page, the
class, community and profile of its section (core.markers.SECTION_MARKERS),
as an item MaRDMO exported would have them.  The documentation then refers to
the copies, which stay items of the portal: the checks treat them as such
(hints, no page needed), and the export adds statements to them.  The IDs of
the portal's authors and journals in the hidden citation data are left out
(the export takes them as new ones).
'''
import requests
from django.db.models import Q

from MaRDMO.core.config import get_properties, get_url
from MaRDMO.core.markers import MARKER_PROPERTIES, SECTION_MARKERS
from MaRDMO.core.values import extract_parts
from MaRDMO.export.payload.bodies import items_url


def catalog_key(documentation):
    '''The key of SECTION_MARKERS for the documentation's catalog.'''
    name = str(documentation.catalog)
    return next(key for key in ('algorithm', 'workflow', 'model') if key in name)


def portal_items(documentation):
    '''``{QID of the portal: (text, section of its page or None)}`` of the documentation's portal items.'''
    found = {}
    for value in documentation.values.filter(external_id__startswith='mardi:').select_related('attribute'):
        path = value.attribute.uri.split('/domain/', 1)[1]
        section = path.rsplit('/', 1)[0] if path.endswith('/id') and not value.set_prefix else None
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


def create(headers, label, description, claims):
    '''A new item on the local Wikibase: its QID.  A namesake (label and description) gets the old QID in its description.'''
    url = items_url(get_url('mardi', 'uri'))
    item = {'labels': {'en': label} if label else {}, 'statements': claims}
    if description:
        item['descriptions'] = {'en': description}
    answer = requests.post(url, json={'item': item, 'comment': 'MaRDMO end-to-end tests'}, headers=headers,
                           timeout=60)
    if answer.status_code == 422 and description:
        item['descriptions'] = {'en': f'{description} (copy)'}
        answer = requests.post(url, json={'item': item}, headers=headers, timeout=60)
    assert answer.status_code == 201, f'{label!r}: {answer.status_code} {answer.text[:300]}'
    return answer.json()['id']


def copy_portal_items(documentation, headers):
    '''Create the copies and let the documentation refer to them: ``{QID of the portal: local QID}``.'''
    markers = SECTION_MARKERS[catalog_key(documentation)]
    copies = {}
    for identifier, (text, section) in portal_items(documentation).items():
        label, description, _ = extract_parts(text or '')
        if description == 'No Description Provided!':
            description = ''
        claims = statements(markers[section]) if section in markers else {}
        copies[identifier] = f'mardi:{create(headers, label, description, claims)}'
    for value in documentation.values.filter(external_id__startswith='mardi:'):
        type(value).objects.filter(pk=value.pk).update(external_id=copies[value.external_id])
    documentation.values.filter(Q(attribute__uri__endswith='/publication/author/id') |
                                Q(attribute__uri__endswith='/publication/journal/id'),
                                text__startswith='mardi:').update(text='')
    return copies
