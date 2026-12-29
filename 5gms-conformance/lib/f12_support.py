# License: 5G-MAG Public License (v1.0)
# Author: Jordi J. Gimenez (5G-MAG)
# Copyright: (C) 2026 5G-MAG Association
"""Helpers of feature 12 (content hosting variants): the OAuth 2.0 parties of the Media AF at M1, the Server Certificate material, the Content Hosting
Configuration documents and the Media AS that is made to hold a certificate before the Media AF has told it anything.

Nothing here is a component under test: the test authority and the stale certificate are fixtures made at run time.
"""
import base64
import http.client
import json
import os
import uuid
from typing import Dict, List, Optional, Tuple

PROVIDER = 'provider'
RIVAL = 'rival'
SECRETS = {PROVIDER: 'f12-provider-secret', RIVAL: 'f12-rival-secret'}
# the Media AF tells the parties of M1 apart by their OAuth 2.0 client identifier; M5 and M3d stay open so that curl can play the Media Session Handler and the Media AS
AUTHORIZATION = '''authorization:
  tokenLifetime: 3600
  enforce: [m1]
  clients:
    - clientId: %s
      clientSecret: %s
      scopes: ["*"]
    - clientId: %s
      clientSecret: %s
      scopes: ["*"]
''' % (PROVIDER, SECRETS[PROVIDER], RIVAL, SECRETS[RIVAL])

ORIGIN_BASE = 'http://127.0.0.51:3344/chan/'
HTTP_PULL = 'urn:3gpp:5gms:content-protocol:http-pull'
DASH_IF_INGEST = 'urn:3gpp:5gms:content-protocol:dash-if-ingest'
ISO3166 = 'urn:3gpp:media-delivery:locator-type:iso3166'
TRACKING_AREA = 'urn:3gpp:media-delivery:locator-type:trackingAreaCode'
PEM_TYPE = 'application/x-pem-file'


def env_of(client: str) -> Dict[str, str]:
    """what the unchanged Provider reads to ask for its access token"""
    return {'RT_M1_OAUTH_CLIENT_ID': client, 'RT_M1_OAUTH_CLIENT_SECRET': SECRETS[client]}


def basic(client: str) -> str:
    return 'Basic ' + base64.b64encode(('%s:%s' % (client, SECRETS[client])).encode()).decode()


def token_request(host: str, port: int, client: str) -> Tuple[int, str]:
    """the access token of a client (client credentials grant at {apiRoot}/oauth2/token): (status, token or '')"""
    connection = http.client.HTTPConnection(host, port, timeout=30)
    connection.request('POST', '/oauth2/token', body='grant_type=client_credentials', headers={'Content-Type': 'application/x-www-form-urlencoded', 'Authorization': basic(client)})
    response = connection.getresponse()
    data = response.read()
    connection.close()
    try:
        return response.status, str(json.loads(data.decode()).get('access_token', ''))
    except ValueError:
        return response.status, ''


def san_names(csr) -> List[str]:
    from cryptography import x509
    return csr.extensions.get_extension_for_class(x509.SubjectAlternativeName).value.get_values_for_type(x509.DNSName)


def common_name(csr) -> str:
    from cryptography import x509
    from cryptography.x509.oid import NameOID
    return csr.subject.get_attributes_for_oid(NameOID.COMMON_NAME)[0].value


def pem_of(certificate) -> bytes:
    from cryptography.hazmat.primitives import serialization
    return certificate.public_bytes(serialization.Encoding.PEM)


def stale_bundle(authority, name: str) -> bytes:
    """a PEM bundle (the private key and the certificate) for a Server Certificate that the Media AF never made"""
    key_pem, certificate_pem = authority.issue(name, names=[name])
    return key_pem + certificate_pem


def seed_certificates(host: str, port: int, root: str, bundles: Dict[str, bytes]) -> Dict[str, int]:
    """give the Media AS Server Certificates directly at M3 (not through the Media AF): {identifier: status of the POST}"""
    found: Dict[str, int] = {}
    for identifier, bundle in bundles.items():
        connection = http.client.HTTPConnection(host, port, timeout=30)
        connection.request('POST', '%s/certificates/%s' % (root, identifier), body=bundle, headers={'Content-Type': PEM_TYPE})
        response = connection.getresponse()
        response.read()
        found[identifier] = response.status
        connection.close()
    return found


def new_uuid() -> str:
    return str(uuid.uuid4())


def chc_document(distributions: List[dict], name: str = 'Content hosting variants', ingest: Optional[dict] = None) -> dict:
    """a Content Hosting Configuration with pull ingest from the Origin and the distributions given"""
    return {'name': name, 'ingestConfiguration': ingest if ingest is not None else {'mode': 'PULL', 'protocol': HTTP_PULL, 'baseURL': ORIGIN_BASE},
            'distributionConfigurations': distributions}


def distribution(identifier: str, entry: Optional[str] = 'manifest.mpd', content_type: str = 'application/dash+xml', **more) -> dict:
    found: dict = {'distributionId': identifier}
    if entry is not None:
        found['entryPoint'] = {'relativePath': entry, 'contentType': content_type}
    found.update(more)
    return found


def write_json(directory: str, name: str, document) -> str:
    path = os.path.join(directory, name)
    with open(path, 'w') as handle:
        json.dump(document, handle)
    return path


def start_as(chain, geo_ranges: str) -> str:
    """start the Media AS of the chain as stack.start_as does (the same configuration and command), with the option geo_ranges_file that maps the addresses of the clients
    to countries, which the Media AS needs to hold a Content Hosting Configuration with geo-fencing. Returns the path of the file."""
    import stack
    from stack import AS_HOST, AS_HTTP_PORT, AS_HTTPS_PORT, AS_M3_PORT
    root = chain.as_root
    for sub in ('log', 'run', 'temp'):
        os.makedirs(os.path.join(root, sub), exist_ok=True)
    ranges = os.path.join(chain.work, 'geo-ranges.csv')
    with open(ranges, 'w') as handle:
        handle.write(geo_ranges)
    configuration = os.path.join(root, 'as.conf')
    with open(configuration, 'w') as handle:
        handle.write('''[DEFAULT]
log_dir = {d}/log
run_dir = {d}/run
[5gms_as]
cache_dir = {d}/cache
docroot = {d}/docroots
certificates_cache = {d}/certificates
m3_listen = {host}
m3_port = {m3}
listen_address = {host}
http_port = {http}
https_port = {https}
geo_ranges_file = {geo}
[5gms_as.nginx]
config_file = {d}/nginx.conf
root_temp = {d}/temp
resolvers = 127.0.0.1
'''.format(d=root, host=AS_HOST, m3=AS_M3_PORT, http=AS_HTTP_PORT, https=AS_HTTPS_PORT, geo=ranges))
    env = dict(os.environ)
    env['PATH'] = os.path.dirname(chain.config.nginx) + os.pathsep + os.path.join(chain.config.openresty, 'bin') + os.pathsep + env.get('PATH', '')
    env['OPENRESTY_NGINX'] = chain.config.nginx
    env['PYTHONPATH'] = os.path.join(chain.config.as_dir, 'src')
    argv = ['unshare', '-U', '--map-user=%d' % chain.config.real_uid, '--map-group=%d' % chain.config.real_gid, 'nice', chain.config.python, '-m', 'rt_5gms_as.app', '-c', configuration]
    process = chain._start('as', argv, env, cwd=chain.config.as_dir)
    if not (stack.wait_port(AS_HOST, AS_M3_PORT, 60, process) and stack.wait_port(AS_HOST, AS_HTTP_PORT, 60, process)):
        raise RuntimeError('the Media AS did not listen; see %s' % os.path.join(chain.logs, 'as.log'))
    return ranges
