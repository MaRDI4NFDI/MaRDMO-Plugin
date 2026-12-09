'''The citation services: the metadata of a publication by its DOI (#198) or zbMATH number (#219).

Crossref, DataCite, the DOI resolver (doi.org), zbMATH Open, and ORCID (the
researchers who list the DOI).  Each function returns the service's answer
or the error of the request; combining them into a citation is the
publication's (:func:`MaRDMO.components.publication.utils.get_citation`).
'''
import logging

import requests

from .http import http_session

logger = logging.getLogger(__name__)


# Timeout (seconds) for each external metadata request (Crossref, DataCite,
# zbMATH, DOI resolver, ORCID); the sources are queried in parallel
REQUEST_TIMEOUT = 10


def get_crossref_data(doi):
    '''Fetch citation metadata for *doi* from the CrossRef REST API.

    Args:
        doi: DOI string.

    Returns:
        :class:`requests.Response` (status 200) on success, or the caught
        :class:`requests.exceptions.RequestException` on failure.
    '''
    try:
        request = http_session().get(
            f"https://api.crossref.org/works/{doi}",
            timeout = REQUEST_TIMEOUT
        )
        request.raise_for_status()
        return request
    except requests.exceptions.RequestException as error:
        return error


def get_datacite_data(doi):
    '''Fetch citation metadata for *doi* from the DataCite REST API.

    Args:
        doi: DOI string.

    Returns:
        :class:`requests.Response` (status 200) on success, or the caught
        :class:`requests.exceptions.RequestException` on failure.
    '''
    try:
        request = http_session().get(
            f"https://api.datacite.org/dois/{doi}",
            timeout = REQUEST_TIMEOUT
        )
        request.raise_for_status()
        return request
    except requests.exceptions.RequestException as error:
        return error


def get_doi_data(doi):
    '''Fetch citation metadata for *doi* from the DOI metadata service.

    Args:
        doi: DOI string.

    Returns:
        :class:`requests.Response` (status 200) on success, or the caught
        :class:`requests.exceptions.RequestException` on failure.
    '''
    try:
        request = http_session().get(
            f"https://citation.doi.org/metadata?doi={doi}",
            headers = {"accept": "application/json"},
            timeout = REQUEST_TIMEOUT
        )
        request.raise_for_status()
        return request
    except requests.exceptions.RequestException as error:
        return error


def get_zbmath_data(doi):
    '''Fetch citation metadata for *doi* from the zbMath Open API.

    Args:
        doi: DOI string.

    Returns:
        :class:`requests.Response` (status 200) on success, or the caught
        :class:`requests.exceptions.RequestException` on failure.
    '''
    try:
        request = http_session().get(
            f"https://api.zbmath.org/v1/document/_structured_search?page=0&results_per_page=100&DOI={doi}",
            timeout = REQUEST_TIMEOUT
        )
        request.raise_for_status()
        return request
    except requests.exceptions.RequestException as error:
        return error


def get_zbmath_document(number):
    '''Fetch the zbMATH Open document with the zbMATH *number*: a DE number (``7000289``) or Zbl number (``1406.35106``).

    A DE number is the document's own address (``/v1/document/<DE>``), a Zbl
    or JFM number is searched (``an:<number>``, one result).

    Returns:
        :class:`requests.Response` (status 200) on success, or the caught
        :class:`requests.exceptions.RequestException` on failure (also when
        zbMATH has no such document).
    '''
    if '.' in number:
        url = 'https://api.zbmath.org/v1/document/_search'
        params = {'search_string': f'an:{number}', 'page': 0, 'results_per_page': 1}
    else:
        url, params = f'https://api.zbmath.org/v1/document/{number}', None
    try:
        request = http_session().get(url, params=params, timeout=REQUEST_TIMEOUT)
        request.raise_for_status()
        return request
    except requests.exceptions.RequestException as error:
        return error


def zbmath_de_number(zbl):
    '''The DE number of the zbMATH document with the Zbl or JFM number *zbl*; ``None`` if zbMATH has none or does not answer.

    The MaRDI Portal has every zbMATH document by its DE number, newer ones
    often without their Zbl number (zbMATH gives it later, #219).
    '''
    response = get_zbmath_document(zbl)
    if getattr(response, 'status_code', None) != 200:
        return None
    try:
        result = response.json().get('result')
    except ValueError:
        return None
    if isinstance(result, list):
        result = result[0] if result else None
    return str(result['id']) if isinstance(result, dict) and result.get('id') else None


def get_orcids(doi):
    '''Query the ORCID public API for researchers associated with *doi*.

    The expanded search returns the names with the ORCID iDs, so no further
    request per researcher is needed.

    Args:
        doi: DOI string used as the ``doi-self`` search criterion.

    Returns:
        :class:`requests.Response` (status 200) containing a JSON payload with
        an ``"expanded-result"`` list of ORCID records on success, or ``None``
        on failure (logged as a warning).
    '''
    try:
        request = http_session().get(
            'https://pub.orcid.org/v3.0/expanded-search/',
            params = {'q': f'doi-self:"{doi}"'},
            headers = {'Accept': 'application/json'},
            timeout = REQUEST_TIMEOUT
        )
        request.raise_for_status()
        return request
    except requests.exceptions.RequestException as error:
        logger.warning("ORCID search for %s failed: %s", doi, error)
        return None
