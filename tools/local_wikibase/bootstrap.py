'''Make a freshly started local MaRDI Wikibase ready for MaRDMO's end-to-end tests (#242).

Runs on the host, against portal-compose's dev setup started by the action
``.github/actions/local-wikibase`` (the wiki at http://localhost:8080, its query
service at http://localhost:8989), in this order:

1. the search indices, created again: with the field limit of the settings
   file (MaRDI's 5000 is too low for a new index);
2. an owner-only OAuth 2 consumer with ``client_credentials`` and its token
   (the export's way of editing, without a browser);
3. MaRDMO's vocabulary from the snapshot (``tests/data/local_wikibase``):
   the properties, then the list of the properties the search indexes, then
   the items; the local IDs as ``items_local.json`` and ``properties_local.json``;
4. a job runner (``runJobs.php --wait``; the jobs keep the search index up to date);
5. the query service's prefixes for the local concept URI, so that MaRDMO's
   queries with bare ``wd:``/``wdt:`` work; the query service restarted, and its
   proxy and updater.

Writes to *out*: ``items_local.json``, ``properties_local.json``, ``token``
(the OAuth 2 access token; never printed), ``consumer`` (its key and secret, for a
new token when the old one has expired after an hour; never printed), ``concept_uri``.  Nothing secret
is printed.  Usage::

    python -m tools.local_wikibase.bootstrap --work-dir <dir> --out <dir>
'''
import argparse
import json
import re
import subprocess
import time
from pathlib import Path

import requests

from .snapshot import SNAPSHOT

WIKI = 'http://localhost:8080'
API = f'{WIKI}/w/api.php'
REST = f'{WIKI}/w/rest.php'
SPARQL = 'http://localhost:8989/bigdata/namespace/wdq/sparql'
CONTAINER = 'mardi-wikibase'
PHP = '/var/www/html/w'
AGENT = 'MaRDMO-tests (https://github.com/MaRDI4NFDI/MaRDMO-Plugin)'
# The datatypes whose statements the search indexes (haswbstatement)
INDEXED = ('external-id', 'wikibase-item', 'string')


def maintenance(*command, detach=False):
    '''Run a maintenance command in the wiki's container: ``(exit code, output)``.'''
    done = subprocess.run(['docker', 'exec', *(['-d'] if detach else []), CONTAINER, 'php', *command],
                          capture_output=True, text=True, timeout=900)
    return done.returncode, done.stdout + '\n' + done.stderr


def json_with(output, key):
    '''The first JSON object in *output* that has *key* (MaRDI's JSON log lines may share its line).'''
    decoder = json.JSONDecoder()
    for match in re.finditer(r'\{', output):
        try:
            found, _ = decoder.raw_decode(output[match.start():])
        except ValueError:
            continue
        if isinstance(found, dict) and key in found:
            return found
    return None


def search_indices():
    code, output = maintenance(f'{PHP}/extensions/CirrusSearch/maintenance/UpdateSearchIndexConfig.php',
                               '--startOver')
    if code != 0:
        raise SystemExit(f'Creating the search indices failed:\n{output[-1500:]}')
    print('search indices created')


def access_token(consumer):
    '''A new access token of *consumer* (``{'key', 'secret'}``); the wiki's tokens expire after an hour.'''
    answer = requests.post(f'{REST}/oauth2/access_token', timeout=30, data={
        'grant_type': 'client_credentials', 'client_id': consumer['key'], 'client_secret': consumer['secret']})
    answer.raise_for_status()
    return answer.json()['access_token']


def new_consumer():
    '''A new owner-only OAuth 2 consumer of the admin: ``{'key', 'secret'}``.'''
    code, output = maintenance(
        f'{PHP}/extensions/OAuth/maintenance/createOAuthConsumer.php', '--user', 'admin',
        '--name', 'MaRDMO end-to-end tests', '--description', 'MaRDMO end-to-end tests', '--version', '1.0',
        '--callbackUrl', 'http://localhost/', '--oauthVersion', '2', '--ownerOnly', '--approve',
        '--oauth2GrantTypes', 'client_credentials', '--grants', 'basic', '--grants', 'editpage',
        '--grants', 'createeditmovepage', '--grants', 'highvolume', '--jsonOnSuccess')
    consumer = json_with(output, 'key')
    if code != 0 or not consumer:
        raise SystemExit(f'Creating the OAuth consumer failed (exit {code})')
    return {'key': consumer['key'], 'secret': consumer['secret']}


class Wiki:
    '''Edits of the Action API with the OAuth 2 token.'''

    def __init__(self, access_token):
        self.session = requests.Session()
        self.session.headers.update({'User-Agent': AGENT, 'Authorization': f'Bearer {access_token}'})
        self.csrf = self.session.get(API, timeout=30, params={
            'action': 'query', 'meta': 'tokens', 'format': 'json'}).json()['query']['tokens']['csrftoken']

    def create(self, kind, entry):
        '''The ID of a new property or item with the snapshot's *entry*.'''
        data = {'labels': {'en': {'language': 'en', 'value': entry['label']}}}
        if entry.get('description'):
            data['descriptions'] = {'en': {'language': 'en', 'value': entry['description']}}
        if kind == 'property':
            data['datatype'] = entry['datatype']
        answer = self.session.post(API, timeout=60, data={
            'action': 'wbeditentity', 'new': kind, 'data': json.dumps(data), 'token': self.csrf, 'bot': 1,
            'format': 'json'}).json()
        if 'entity' not in answer:
            raise SystemExit(f"Creating the {kind} {entry['label']!r} failed: {answer.get('error', answer)}")
        return answer['entity']['id']


def vocabulary(wiki, work_dir, out):
    '''Create the snapshot's properties and items; ``(properties, items)`` by name.'''
    snapshot = json.loads(SNAPSHOT.read_text(encoding='utf-8'))
    properties = {name: wiki.create('property', entry) for name, entry in snapshot['properties'].items()}
    # The search indexes the statements of these properties (the settings file reads the list)
    indexed = sorted(local for name, local in properties.items()
                     if snapshot['properties'][name]['datatype'] in INDEXED)
    (Path(work_dir) / 'settings' / 'search_properties.json').write_text(json.dumps(indexed))
    items = {name: wiki.create('item', entry) for name, entry in snapshot['items'].items()}
    (Path(out) / 'properties_local.json').write_text(json.dumps(properties, indent=1))
    (Path(out) / 'items_local.json').write_text(json.dumps(items, indent=1))
    print(f'vocabulary: {len(properties)} properties, {len(items)} items')
    return properties, items


def job_runner():
    code, _ = maintenance(f'{PHP}/maintenance/run.php', 'runJobs', '--wait', detach=True)
    if code != 0:
        raise SystemExit('Starting the job runner failed')
    print('job runner started')


def prefixes(work_dir, out, qid):
    '''Prefixes for the local concept URI, read from an item's RDF; the query service restarted.'''
    turtle = requests.get(f'{WIKI}/wiki/Special:EntityData/{qid}.ttl', timeout=30).text
    concept = re.search(r'@prefix wd: <([^>]+)>', turtle).group(1)
    conf = Path(work_dir) / 'wdqs' / 'prefixes.conf'
    conf.write_text(conf.read_text().replace('https://portal.mardi4nfdi.de/', concept[:-len('entity/')]))
    (Path(out) / 'concept_uri').write_text(concept)
    subprocess.run(['docker', 'restart', 'wdqs'], check=True, capture_output=True, timeout=300)
    # Its proxy and updater connect to the address the query service had (podman gives it a new one)
    subprocess.run(['docker', 'restart', 'wdqs-proxy', 'wdqs-updater'], check=True, capture_output=True,
                   timeout=300)
    for _ in range(60):
        try:
            answer = requests.post(SPARQL, data={'query': 'SELECT * WHERE { ?s ?p ?o } LIMIT 1'}, timeout=30,
                                   headers={'Accept': 'application/sparql-results+json'})
            if answer.ok:
                print(f'query service ready ({concept})')
                return
        except requests.RequestException:
            pass
        time.sleep(5)
    raise SystemExit('The query service did not come back after its restart')


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n', 1)[0])
    parser.add_argument('--work-dir', required=True, help='the directory of the settings and prefixes mounted')
    parser.add_argument('--out', required=True, help='where the vocabulary files and the token are written')
    arguments = parser.parse_args()
    Path(arguments.out).mkdir(parents=True, exist_ok=True)
    search_indices()
    consumer = new_consumer()
    (Path(arguments.out) / 'consumer').write_text(json.dumps(consumer))
    token = access_token(consumer)
    (Path(arguments.out) / 'token').write_text(token)
    print('OAuth 2 token')
    _, items = vocabulary(Wiki(token), arguments.work_dir, arguments.out)
    job_runner()
    prefixes(arguments.work_dir, arguments.out, next(iter(items.values())))


if __name__ == '__main__':
    main()
