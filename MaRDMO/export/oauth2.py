'''The login at the MaRDI Portal before an export, and the start of the upload.

RDMO 3 runs the OAuth2 authorization-code flow with
:class:`rdmo.services.client.OauthClient`: the export
(:class:`~MaRDMO.main.MaRDMOExportProvider`) sends the user to the portal's
authorization page, the portal calls RDMO's callback
(``/services/oauth/<key>/callback/``), and the client exchanges the code for
a token and calls the export's ``start_upload``.  That starts the upload
(:class:`~MaRDMO.export.upload.Upload`) in the background
(:func:`start_upload`), and the browser shows its progress.

:class:`PortalClient` sends what MaRDMO sent before RDMO 3: the portal's
OAuth consumer has its callback registered, so no ``redirect_uri`` goes
with the requests.
'''

import threading

from django.http import HttpResponseRedirect
from django.urls import reverse
from django.utils import translation
from django.utils.crypto import get_random_string

from rdmo.services.client import OauthClient

from ..core.config import get_provider, get_url
from .store import _progress_store, _register_job_for_session
from .upload import Upload, in_language


class PortalClient(OauthClient):
    '''RDMO's OAuth client with the requests of the MaRDI Portal's consumer (without ``redirect_uri``).'''

    def get_authorize_params(self, state):
        return {'response_type': 'code', 'client_id': self.client_id, 'state': state}

    def get_token_data(self, code):
        return {'client_id': self.client_id, 'client_secret': self.client_secret,
                'grant_type': 'authorization_code', 'code': code}

    def get_refresh_data(self, refresh_token):
        return {'client_id': self.client_id, 'client_secret': self.client_secret,
                'grant_type': 'refresh_token', 'refresh_token': refresh_token}


def credentials():
    '''``(client_id, client_secret)`` of the instance's portal consumer (``MARDMO_PROVIDER['mardi']``), or ``None``.

    Only the export needs them.
    '''
    mardi = get_provider('mardi')
    return mardi.get('oauth2_client_id'), mardi.get('oauth2_client_secret')


def portal_client(plugin):
    '''The :class:`PortalClient` of *plugin* (its state is in the plugin's part of the session).'''
    client_id, client_secret = credentials()
    portal = get_url('mardi', 'uri')
    return PortalClient(
        plugin,
        authorize_url=f'{portal}/w/rest.php/oauth2/authorize',
        token_url=f'{portal}/w/rest.php/oauth2/access_token',
        client_id=client_id,
        client_secret=client_secret,
    )


def start_upload(request, access_token, jsons, dependency, project):
    '''Start the upload of *jsons* with the user's *access_token* in the background.

    The progress of the job is in the cache (:data:`~MaRDMO.export.store._progress_store`),
    and only this session may read it.  The upload's messages are in the
    language of the request.

    Returns:
        A redirect to the progress page of the job.
    '''
    job_id = get_random_string(16)
    _register_job_for_session(request, job_id)
    _progress_store[job_id] = {'progress': 0, 'done': False, 'phase': 'starting', 'error': None}

    upload = Upload(job_id, {'Authorization': f'Bearer {access_token}'})
    thread = threading.Thread(
        target=in_language(translation.get_language(), upload.run),
        args=(request, jsons, dependency, project),
        daemon=True,
    )
    thread.start()
    return HttpResponseRedirect(reverse('show_progress', args=[job_id]))
