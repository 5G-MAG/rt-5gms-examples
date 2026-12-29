# License: 5G-MAG Public License (v1.0)
# Author: Jordi J. Gimenez (5G-MAG)
# Copyright: (C) 2026 5G-MAG Association
"""Feature 14, the lifecycle of a Server Certificate across M1, M3 and M4d.

The Media Application Provider (the m1-client command line) reserves a Server Certificate, uploads the certificate that it had signed from the Certificate Signing Request of
the Media AF, and creates a Content Hosting Configuration that refers to it. The Media AF gives the certificate and the configuration to the Media AS over M3; a TLS client
(openssl s_client) then sees which certificate the Media AS presents at the service location of M4d. The feature follows the replacement of a certificate the way clause 5.2.4.6
of TS 26.510 prescribes (a second certificate is reserved, the Content Hosting Configuration is updated to refer to it), the order in which the Media AF has to destroy the
old certificate, and the answers of the Media AS to the requests of the clauses of the Server Certificates Configuration API (a replacement bundle, a bundle that is not
usable, a certificate that is still referenced, a destroyed or a never existing certificate). The Media AF changes a certificate at the Media AS only through the operations
that M1 offers, and M1 has no update of a certificate, so the requests that the Media AF does not make (the replacement of a bundle by PUT) are sent to the Media AS
directly, and the answer and what the TLS client then sees are checked. Everything that the Media AF sends is read from the passive recorder in front of the M3 port of the Media AS.
"""
import json
import os
import re
import subprocess
import urllib.parse
from typing import Dict, List, Optional

TITLE = 'Feature 14: Server Certificate lifecycle (Provider, Media AF, Media AS, TLS client)'
SPECIFICATIONS = {'TS 26.510': 'V19.2.0 (Server Certificate provisioning, clause 5.2.4; Content Hosting provisioning, clause 5.2.8)',
                  'TS 26.512': 'V19.3.0 (Server Certificate configuration at M3, clauses 4.5.2 and 9.2; Content Hosting Configuration at M3, clause 4.5.4)',
                  'TS 29.571': 'V19.8.0 (ProblemDetails, OpenAPI)'}
NOT_PROVEN = [
    'The Media AF changes a Server Certificate at the Media AS only through the operations of M1, and clause 5.2.4.6 of TS 26.510 forbids the update of a Server Certificate at M1, so nothing in the chain makes the Media AF send a PUT of '
    'a certificate bundle to the Media AS. The rows about that operation (a replacement bundle answered 200, an identical bundle answered 204) are proven with requests that the test sends to the Media AS directly, as the Media AF would; '
    'the effect (what the TLS client then sees) is read at the real service location.',
    'The Media AF can also create a certificate itself (the create operation of clause 5.2.4.2 of TS 26.510, the Media Delivery System generates the certificate); the feature uses the reservation and the upload (clauses 5.2.4.3 and 5.2.4.4), which '
    'is the method with a Certificate Signing Request, and does not run the other one.',
    'The revocation of the serial number of a destroyed certificate is the responsibility of the party that reserved the certificate (clause 5.2.4.7 of TS 26.510); the test authority is not a revocation service, so nothing is revoked.',
    'A Server Certificate that a Content Publishing Configuration refers to (uplink) is outside the work, as are the certificates at the ingest endpoint of a push chain.',
    'The identifier of a Server Certificate at the Media AS need not be the one of M1 (clause 9.2.1 of TS 26.512); the check that the Media AS presents the certificate of the M1 resource is therefore made by comparing the certificate itself (the DER encoding), '
    'not an identifier. The canonical domain names are connected to the address of the Media AS by the client (the TLS client names the server and connects to the address of the Media AS); the DNS service of the 5G System is not in the chain.',
    'The Media AS answers a DELETE of a Server Certificate that has a request body with 413; the text says only that the body of that request shall be empty (a duty of the Media AF, which the feature checks), so the answer of the Media AS is recorded as an observation, not as a check.',
    'Time-dependent behaviour of a certificate (its validity period running out, the Media AS presenting an expired certificate) is not exercised: the test authority issues certificates of 30 days.',
    'Uplink (Media Streamer, 5GMSu, Content Publishing), data collection (R4/DCAF), CMMF, RTC, eMBMS and 5MBS delivery are outside this feature.',
]

ORG = 'org.example.certlife'
APP_ID = 'conformance.certlife'
ENTRY = 'manifest.mpd'
ENTRY_TYPE = 'application/dash+xml'
CANONICAL = lambda distribution, service: '%s.%s.ms.as.3gppservices.org' % (distribution.replace('.', '-'), service.replace('.', '-'))
HTTP_PORT, HTTPS_PORT = 80, 443
M3_BASE = '/3gpp-mas-configuration/v1'
M5_ADDRESS, M3D_ADDRESS = '127.0.0.24', '127.0.0.26'
PEM_BLOCK = re.compile(r'-----BEGIN ([A-Z0-9 ]+)-----.*?-----END \1-----', re.S)


def start(chain):
    """the Origin, a Media AS on the default ports of HTTP and HTTPS, the recorder at M3 and the Media AF (as feature 4)"""
    import m3tap
    import stack
    chain.network()
    # the ports below 1024: the namespace is the private one of this run, so the limit for unprivileged binding is lowered there only (the Media AS runs as an ordinary user)
    with open('/proc/sys/net/ipv4/ip_unprivileged_port_start', 'w') as handle:
        handle.write('0')
    stack.AS_HTTP_PORT, stack.AS_HTTPS_PORT = HTTP_PORT, HTTPS_PORT
    chain.start_origin()
    chain.start_as('as', stack.AS_HOST, HTTP_PORT, HTTPS_PORT)
    chain.tap = m3tap.M3Tap(stack.TAP_HOST, stack.TAP_PORT, stack.AS_HOST, stack.AS_M3_PORT)
    chain.start_af()


def build(run, world):
    import stack
    from cryptography import x509
    from cryptography.hazmat.primitives import serialization
    import tls_fixture
    state: Dict[str, object] = {}
    chain = world.chain
    work = world.work
    host = CANONICAL('secure', ORG)

    def cli(label, *arguments):
        return world.m1_cli(label, *arguments)

    def conformance(key_label: str, exchanges, key: str):
        problems = world.conformance_problems(exchanges)
        run.check(key, '%s: every request and response body conforms to the pinned OpenAPI files (%d exchanges)' % (key_label, len(exchanges)), not problems, '; '.join(problems[:4]))

    def chunk(name: str) -> bytes:
        with open(os.path.join(chain.origin_out, name), 'rb') as handle:
            return handle.read()

    def m3_path(call) -> str:
        return call.path.split('?')[0]

    def m3_id(call) -> str:
        return urllib.parse.unquote(m3_path(call).rstrip('/').rsplit('/', 1)[-1])

    def certificate_calls(calls, method: Optional[str] = None):
        """what the Media AF sent about a Server Certificate: the collection and one certificate below it"""
        return [c for c in calls if re.fullmatch(re.escape(M3_BASE) + r'/certificates(/[^/]+)?/?', m3_path(c)) and (method is None or c.method == method)]

    def first_certificate(pem: bytes) -> Optional[x509.Certificate]:
        found = re.search(rb'-----BEGIN CERTIFICATE-----.*?-----END CERTIFICATE-----', pem or b'', re.S)
        return x509.load_pem_x509_certificate(found.group(0)) if found else None

    def labels(pem: bytes) -> List[str]:
        return [m.group(1) for m in PEM_BLOCK.finditer((pem or b'').decode('ascii', 'replace'))]

    def tls() -> Dict[str, object]:
        """what a TLS client sees at the service location of the distribution that refers to a Server Certificate: the certificate that the Media AS presents and whether
        the chain to the test authority verifies for the canonical domain name"""
        ca = os.path.join(work, 'ca.pem')
        done = subprocess.run(['openssl', 's_client', '-connect', '%s:%d' % (stack.AS_HOST, HTTPS_PORT), '-servername', host, '-CAfile', ca, '-verify_hostname', host,
                               '-verify_return_error', '-showcerts'], input='', capture_output=True, text=True, timeout=60)
        text = done.stdout + done.stderr
        blocks = re.findall(r'-----BEGIN CERTIFICATE-----.*?-----END CERTIFICATE-----', text, re.S)
        return {'certificate': x509.load_pem_x509_certificate(blocks[0].encode()) if blocks else None, 'verified': 'Verification: OK' in text, 'text': text[-400:]}

    def serial_of(certificate) -> str:
        return '%x' % certificate.serial_number if certificate is not None else 'none'

    def entry_point(base: str):
        head = os.path.join(work, 'cl.head')
        body = os.path.join(work, 'cl.body')
        for stale in (head, body):
            if os.path.exists(stale):
                os.remove(stale)
        done = subprocess.run(['curl', '-sS', '--http1.1', '-m', '30', '--connect-to', '%s:%d:%s:%d' % (host, HTTPS_PORT, stack.AS_HOST, HTTPS_PORT), '--cacert', os.path.join(work, 'ca.pem'),
                               '-D', head, '-o', body, '-w', '%{http_code}', base + ENTRY], capture_output=True, text=True, timeout=60)
        data = open(body, 'rb').read() if os.path.exists(body) else b''
        return (int(done.stdout.strip()) if done.stdout.strip().isdigit() else 0), data

    def as_m3(label: str, method: str, path: str, body: Optional[bytes] = None, content_type: Optional[str] = None):
        """a request that the test sends to the M3 port of the Media AS itself (the Media AF does not make it); the exchange is validated against the OpenAPI file of M3"""
        headers = {'Content-Type': content_type} if content_type else {}
        return world.http(label, method, 'http://%s:%d%s%s' % (stack.AS_HOST, stack.AS_M3_PORT, M3_BASE, path), headers, body, actor='as-state')

    def as_list(label: str):
        return as_m3(label, 'GET', '/certificates')

    def is_problem(exchange, status: int) -> bool:
        try:
            body = json.loads(exchange.resp_body.decode()) if exchange.resp_body else None
        except ValueError:
            body = None
        return exchange.status == status and exchange.content_type == 'application/problem+json' and isinstance(body, dict) and body.get('status', status) == status

    def problem_or_empty(exchange) -> str:
        return '%s %s' % (exchange.describe(), exchange.text[:160])

    def m3_mark() -> int:
        return len(world.m3_calls())

    def chc_document(first_certificate_id: str, other: Optional[str] = None) -> Dict:
        entry = {'relativePath': ENTRY, 'contentType': ENTRY_TYPE}
        return {'name': 'Server Certificate lifecycle',
                'ingestConfiguration': {'mode': 'PULL', 'protocol': 'urn:3gpp:5gms:content-protocol:http-pull', 'baseURL': 'http://%s:%d/chan/' % (stack.ORIGIN_HOST, stack.ORIGIN_PORT)},
                'distributionConfigurations': [{'distributionId': 'secure', 'entryPoint': entry, 'certificateId': first_certificate_id},
                                               {'distributionId': 'plain', 'entryPoint': entry}]}

    def write_json(name: str, document) -> str:
        path = os.path.join(work, name)
        with open(path, 'w') as handle:
            json.dump(document, handle)
        return path

    def reserve_and_upload(label: str):
        """a Server Certificate reserved at M1 (with a Certificate Signing Request) and the certificate that the test authority signed for it, uploaded: (id, signed certificate, exchanges)"""
        reserved = cli('reserve a Server Certificate (%s)' % label, 'certificates', 'create', world.m1_address, state['session'], '--csr')
        identifier = reserved.last.location_id()
        csr = x509.load_pem_x509_csr(reserved.last.resp_body)
        signed = state['authority'].sign_request(csr)
        pem_path = os.path.join(work, 'server-%s.pem' % label)
        with open(pem_path, 'wb') as handle:
            handle.write(signed.public_bytes(serialization.Encoding.PEM))
        uploaded = cli('upload the signed certificate (%s)' % label, 'certificates', 'upload', world.m1_address, state['session'], identifier, pem_path)
        return identifier, signed, csr, reserved, uploaded

    def m1_certificate(identifier: str):
        return world.m1_raw('retrieve Server Certificate %s' % identifier, 'GET', '/provisioning-sessions/%s/certificates/%s' % (state['session'], identifier), negative=True)

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('provision', 'The Provider reserves a Server Certificate, uploads the signed certificate and creates a Content Hosting Configuration that refers to it; the Media AF gives the Media AS the certificate before '
              'the configuration over M3 and the Media AS presents the certificate at the service location', '5.2.4.1 to 5.2.4.5, 5.2.8.2 of TS 26.510; 4.5.2.1 to 4.5.2.3, 4.5.4.3, 9.2 of TS 26.512')
    def step_provision(run):
        mark = m3_mark()
        created = cli('create a Provisioning Session', 'provisioning', 'create', world.m1_address, ORG, APP_ID)
        run.equal('p.session', 'the Provider creates a Provisioning Session', 0, created.code)
        session = state['session'] = created.last.json().get('provisioningSessionId', '')
        world.warm_session = session
        state['authority'] = tls_fixture.Authority()
        state['authority'].write_certificate(os.path.join(work, 'ca.pem'))
        identifier, signed, csr, reserved, uploaded = reserve_and_upload('a')
        state['a'], state['a_signed'] = identifier, signed
        run.check('p.reserve', 'the reservation of a Server Certificate is answered 201 (Created) with the URL of the resource in Location and a Certificate Signing Request in PEM',
                  reserved.code == 0 and reserved.last.status == 201 and bool(identifier) and b'CERTIFICATE REQUEST' in reserved.last.resp_body, reserved.last.describe())
        run.check('p.upload', 'the upload of the signed certificate is answered 204 (No Content) with an empty body', uploaded.code == 0 and uploaded.last.status == 204 and not uploaded.last.resp_body,
                  uploaded.last.describe())
        retrieved = m1_certificate(identifier)
        shown = first_certificate(retrieved.resp_body)
        run.check('p.m1.retrieve', 'the retrieval of the uploaded Server Certificate is answered 200 (OK) with the certificate that the Provider uploaded, as application/x-pem-file',
                  retrieved.status == 200 and shown == signed and retrieved.content_type == 'application/x-pem-file', retrieved.describe())
        run.check('p.m1.nokey', 'no response of M1 about the Server Certificate includes a private key (the Certificate Signing Request is returned, the key that belongs to it never is)',
                  all(b'PRIVATE KEY' not in e.resp_body for e in reserved.exchanges + uploaded.exchanges + [retrieved]), 'the responses of reserve, upload and retrieve')
        document = chc_document(identifier)
        chc = cli('create the Content Hosting Configuration', 'hosting', 'create', world.m1_address, session, write_json('hosting-create.json', document))
        body = chc.last.json() if chc.code == 0 and chc.last.resp_body else {}
        state['chc_body'] = body
        distributions = {d.get('distributionId'): d for d in body.get('distributionConfigurations', [])}
        state['bases'] = {k: v.get('baseURL', '') for k, v in distributions.items()}
        state['canonical'] = {k: v.get('canonicalDomainName') for k, v in distributions.items()}
        run.check('p.create', 'the Content Hosting Configuration that refers to the Server Certificate by certificateId is created (201), and the canonical domain name of the distribution is on the domain of the certificate',
                  chc.code == 0 and chc.last.status == 201 and distributions.get('secure', {}).get('certificateId') == identifier and state['canonical'].get('secure') == host,
                  '%s %s' % (chc.last.describe(), chc.last.text[:200]))
        calls = world.wait_m3(lambda found: any(c.method == 'POST' and m3_path(c).endswith('/active') for c in found[mark:]))[mark:]
        state['chc_id'] = next((m3_id(c) for c in calls if c.method == 'POST' and re.fullmatch(re.escape(M3_BASE) + r'/content-hosting-configurations/[^/]+', m3_path(c))), '')
        posts = certificate_calls(calls, 'POST')
        post = posts[0] if posts else None
        state['a_m3'] = m3_id(post) if post else ''
        listing = [c for c in certificate_calls(calls, 'GET') if m3_path(c).rstrip('/') == M3_BASE + '/certificates']
        first = listing[0] if listing else None
        run.check('p.m3.list', 'the Media AF asks the Media AS for the Server Certificates collection with GET, and the Media AS answers 200 (OK) with a JSON array that is empty because no Server Certificate exists yet',
                  first is not None and first.status == 200 and first.json() == [], '%s %s' % (first.describe() if first else 'no GET of the collection', first.text[:80] if first else ''))
        bundle = post.req_body if post else b''
        run.check('p.m3.create', 'the Media AF creates the Server Certificate at the Media AS with POST below the certificates collection, naming the resource in the request URL; the request body is the PEM bundle with the '
                  'X.509 certificate that the Provider uploaded and its private key (application/x-pem-file); the answer is 201 (Created) with an empty body',
                  post is not None and len(posts) == 1 and post.status == 201 and not post.resp_body and post.req_headers.get('content-type', '').split(';')[0] == 'application/x-pem-file'
                  and first_certificate(bundle) == signed and any(label.endswith('PRIVATE KEY') for label in labels(bundle)), post.describe() if post else 'no POST of a certificate')
        index_post = calls.index(post) if post else -1
        chc_posts = [c for c in calls if c.method == 'POST' and re.fullmatch(re.escape(M3_BASE) + r'/content-hosting-configurations/[^/]+', m3_path(c))]
        sent = json.loads(chc_posts[0].req_body.decode()) if chc_posts and chc_posts[0].req_body else {}
        held = {d.get('distributionId'): d for d in sent.get('distributionConfigurations', [])}
        run.check('p.m3.chc', 'the Media AF creates the Content Hosting Configuration after the Server Certificate that it refers to, and the certificateId of the distribution is the identifier under which the Server Certificate was created at the Media AS '
                  '(the creation is answered 201, which it could not be for a reference that is not valid)',
                  post is not None and len(chc_posts) == 1 and calls.index(chc_posts[0]) > index_post and chc_posts[0].status == 201 and held.get('secure', {}).get('certificateId') == state['a_m3'] and bool(state['a_m3']),
                  'POST of the certificate at %d, of the configuration at %s, certificateId %r' % (index_post, [calls.index(c) for c in chc_posts], held.get('secure', {}).get('certificateId')))
        sub = [c for c in calls if m3_path(c).startswith(M3_BASE)]
        run.check('p.api.base', 'every request of the Media AF to the Media AS (the Server Certificates, the Content Hosting Configurations, the Content Preparation Templates and the Content Publishing Configurations that it enumerates) is made below '
                  '{apiRoot}/3gpp-mas-configuration/v1 with the sub-resource path appended, and the Media AS answers them (no 404 for a resource that exists)',
                  bool(calls) and len(sub) == len(calls) and all(re.fullmatch(re.escape(M3_BASE) + r'/(certificates|content-hosting-configurations|content-preparation-templates|content-publishing-configurations)(/[^/]+(/(active|purge))?)?/?',
                                                                              m3_path(c)) for c in calls) and all(c.status in (200, 201, 204) for c in calls), str([(c.method, m3_path(c)[len(M3_BASE):], c.status) for c in calls][:12]))
        listed = as_list('the Server Certificates that the Media AS holds')
        run.check('p.as.list', 'the Media AS lists the Server Certificates it holds as one flat JSON array of resource identifiers (200), and the identifier is the one that the Media AF nominated',
                  listed.status == 200 and listed.content_type == 'application/json' and listed.json() == [state['a_m3']], listed.describe() + ' ' + listed.text[:120])
        presented = tls()
        state['tls_a'] = presented
        run.check('p.tls', 'the Media AS presents the X.509 certificate of the Server Certificate resource that the distribution refers to at its service location (TLS, the chain verified for the canonical domain name)',
                  presented['certificate'] == signed and presented['verified'], presented['text'])
        run.check('p.tls.m1', 'the certificate that the Media AS presents is the one that the Server Certificate resource represents at M1 (the same certificate, not only the same name)',
                  presented['certificate'] is not None and presented['certificate'] == first_certificate(retrieved.resp_body), '%s against %s' % (serial_of(presented['certificate']), serial_of(shown)))
        state['entry_bytes'] = chunk(ENTRY)
        status, data = entry_point(state['bases']['secure'])
        run.check('p.serve', 'the entry point is served over TLS with the certificate (200 and the bytes of the Origin)', status == 200 and data == state['entry_bytes'], 'status %s, %d bytes' % (status, len(data)))
        sai = '/service-access-information/%s' % ORG
        at_m5 = world.curl('Service Access Information at M5', 'GET', 'http://%s:%d/3gpp-maf-session-handling/v1%s' % (M5_ADDRESS, stack.AF_PORT, sai))
        at_m3d = world.curl('Service Access Information at M3d', 'GET', 'http://%s:%d/3gpp-maf-session-handling/v1%s' % (M3D_ADDRESS, stack.AF_PORT, sai))
        run.check('p.v1', 'the endpoints of the Media AF at M5 and M3d are served with the API version v1 in the URL (the Service Access Information is answered 200 at both), as the Media AS is at M3',
                  at_m5.status == 200 and at_m3d.status == 200, '%s; %s' % (at_m5.describe(), at_m3d.describe()))
        state['m3_start'] = mark
        conformance('Server Certificate and Content Hosting Configuration', created.exchanges + reserved.exchanges + uploaded.exchanges + [retrieved] + chc.exchanges + calls + [listed], 'p.openapi')

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('renew', 'A Server Certificate cannot be updated at M1; the Provider reserves and uploads a second one and updates the Content Hosting Configuration to refer to it: the Media AF follows at M3 and the TLS client '
              'sees the new certificate and no longer the old one', '5.2.4.3, 5.2.4.6, 5.2.8.4 of TS 26.510; 4.5.2.3, 4.5.4.5 of TS 26.512', requires=['provision'])
    def step_renew(run):
        session = state['session']
        a, a_m3 = state['a'], state['a_m3']
        put = world.m1_raw('update a Server Certificate with PUT', 'PUT', '/provisioning-sessions/%s/certificates/%s' % (session, a), {'Content-Type': 'application/x-pem-file'},
                           state['a_signed'].public_bytes(serialization.Encoding.PEM), negative=True)
        run.check('r.put405', 'an attempt to update a Server Certificate with PUT is answered 405 (Method Not Allowed) with an error message body (the replacement is made by a new Server Certificate)',
                  is_problem(put, 405), problem_or_empty(put))
        mark = m3_mark()
        b, b_signed, b_csr, b_reserved, b_uploaded = reserve_and_upload('b')
        state['b'], state['b_signed'] = b, b_signed
        run.check('r.second', 'the Provider reserves a second Server Certificate (a new identifier) and uploads the certificate signed for it (201 and 204)',
                  b_reserved.last.status == 201 and bool(b) and b != a and b_uploaded.last.status == 204, '%s; %s' % (b_reserved.last.describe(), b_uploaded.last.describe()))
        calls = world.wait_m3(lambda found: any(c.method in ('POST', 'PUT') and certificate_calls([c]) and m3_id(c) != a_m3 for c in found[mark:]))[mark:]
        posts = [c for c in certificate_calls(calls, 'POST') if m3_id(c) != a_m3]
        post = posts[0] if posts else None
        state['b_m3'] = m3_id(post) if post else ''
        run.check('r.m3.create', 'the Media AF creates the second Server Certificate at the Media AS as soon as it is available, with a resource identifier of its own below the collection, 201 and an empty body',
                  post is not None and len(posts) == 1 and post.status == 201 and not post.resp_body and state['b_m3'] != a_m3 and first_certificate(post.req_body) == b_signed, post.describe() if post else 'no POST of a second certificate')
        listed = as_list('the Server Certificates after the second one')
        run.check('r.as.list', 'the Media AS holds both Server Certificates in its flat collection and lists both identifiers',
                  listed.status == 200 and isinstance(listed.json(), list) and sorted(listed.json()) == sorted([a_m3, state['b_m3']]), listed.describe() + ' ' + listed.text[:160])
        before = tls()
        run.check('r.tls.unreferenced', 'a Server Certificate that no Content Hosting Configuration refers to is not presented: the TLS client still sees the first certificate',
                  before['certificate'] == state['a_signed'] and before['verified'], before['text'])
        # a reference that is not valid is refused and leaves the configuration as it was
        wrong = json.loads(json.dumps(state['chc_body']))
        for distribution in wrong['distributionConfigurations']:
            if distribution['distributionId'] == 'secure':
                distribution['certificateId'] = 'not-a-certificate-of-this-session'
        invalid = world.m1_raw('update the Content Hosting Configuration with a certificateId that is not valid', 'PUT', '/provisioning-sessions/%s/content-hosting-configuration' % session,
                               {'Content-Type': 'application/json'}, json.dumps(wrong).encode(), negative=True)
        still = tls()
        run.check('r.badref', 'an update of the Content Hosting Configuration that refers to a Server Certificate that is not valid fails with 400 (Bad Request) and an error message body, and the configuration remains in the state before '
                  'the update (the TLS client still sees the first certificate)', is_problem(invalid, 400) and still['certificate'] == state['a_signed'], '%s; presented %s' % (problem_or_empty(invalid), serial_of(still['certificate'])))
        after_invalid = world.m3_calls()[mark + len(calls):]
        # the update that refers to the new certificate
        document = json.loads(json.dumps(state['chc_body']))
        for distribution in document['distributionConfigurations']:
            if distribution['distributionId'] == 'secure':
                distribution['certificateId'] = b
        mark2 = m3_mark()
        update = cli('update the Content Hosting Configuration to refer to the second certificate', 'hosting', 'update', world.m1_address, session, write_json('hosting-update.json', document))
        calls2 = world.wait_m3(lambda found: any(c.method in ('PUT', 'POST') and re.fullmatch(re.escape(M3_BASE) + r'/content-hosting-configurations/[^/]+', m3_path(c)) for c in found[mark2:]))[mark2:]
        shown = cli('show the Content Hosting Configuration', 'hosting', 'show', world.m1_address, session)
        current = json.loads(shown.last.resp_body.decode()) if shown.last.resp_body else {}
        distributions = {d.get('distributionId'): d for d in current.get('distributionConfigurations', [])}
        run.check('r.update', 'the update of the Content Hosting Configuration is accepted (200 with the current state or 204), the distribution now refers to the second Server Certificate and its canonical domain name is unchanged (it is read-only)',
                  update.code == 0 and update.last.status in (200, 204) and distributions.get('secure', {}).get('certificateId') == b and distributions.get('secure', {}).get('canonicalDomainName') == state['canonical']['secure'],
                  '%s; %s' % (update.last.describe(), {k: (v.get('certificateId'), v.get('canonicalDomainName')) for k, v in distributions.items()}))
        puts = [c for c in calls2 if c.method == 'PUT' and re.fullmatch(re.escape(M3_BASE) + r'/content-hosting-configurations/[^/]+', m3_path(c))]
        sent = json.loads(puts[0].req_body.decode()) if puts and puts[0].req_body else {}
        held = {d.get('distributionId'): d for d in sent.get('distributionConfigurations', [])}
        run.check('r.m3.put', 'the Media AF replaces the Content Hosting Configuration at the Media AS with PUT naming it in the request URL; the distribution refers to the identifier under which the second certificate was created; the Media AS answers 200 with an empty body',
                  len(puts) == 1 and m3_id(puts[0]) == state['chc_id'] and puts[0].status == 200 and not puts[0].resp_body and held.get('secure', {}).get('certificateId') == state['b_m3'],
                  '%s; certificateId %r' % ([(c.method, m3_path(c)[len(M3_BASE):], c.status) for c in calls2], held.get('secure', {}).get('certificateId')))
        presented = tls()
        state['tls_b'] = presented
        run.check('r.tls.new', 'after the update the Media AS presents the certificate of the second Server Certificate (the chain verified for the canonical domain name) and no longer the first one',
                  presented['certificate'] == state['b_signed'] and presented['verified'] and presented['certificate'] != state['a_signed'], '%s, not %s' % (serial_of(presented['certificate']), serial_of(state['a_signed'])))
        retrieved = m1_certificate(b)
        run.check('r.tls.m1', 'the certificate that the Media AS presents is the one that the second Server Certificate resource represents at M1',
                  presented['certificate'] is not None and presented['certificate'] == first_certificate(retrieved.resp_body), '%s; %s' % (serial_of(presented['certificate']), retrieved.describe()))
        status, data = entry_point(state['bases']['secure'])
        run.check('r.serve', 'the service location serves the entry point (200 and the bytes of the Origin) over the new certificate', status == 200 and data == state['entry_bytes'], 'status %s, %d bytes' % (status, len(data)))
        kept = as_list('the Server Certificates after the update')
        run.check('r.as.keeps', 'the update of the Content Hosting Configuration destroys nothing: the Media AS still holds both Server Certificates until the Provider destroys the old one',
                  kept.status == 200 and sorted(kept.json()) == sorted([a_m3, state['b_m3']]) and not [c for c in calls2 if c.method == 'DELETE'], kept.describe() + ' ' + kept.text[:160])
        conformance('the replacement of the certificate', [put, update.last, b_reserved.last, b_uploaded.last, invalid, retrieved] + calls + calls2 + [listed, kept], 'r.openapi')

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('as-m3', 'The Media AS answers the operations of the Server Certificates Configuration API: a certificate that exists, a bundle that replaces the one in use or is identical to it, a bundle that is not usable, '
              'a certificate that is still referenced, one that never existed', '4.5.2.3, 4.5.2.5, 4.5.2.6, 9.2.2, 9.2.3 of TS 26.512', requires=['renew'])
    def step_as_m3(run):
        a_m3, b_m3 = state['a_m3'], state['b_m3']
        calls = world.m3_calls()
        b_post = next(c for c in certificate_calls(calls, 'POST') if m3_id(c) == b_m3)
        bundle = b_post.req_body
        listing = lambda label: sorted(as_list(label).json())
        ids = sorted([a_m3, b_m3])
        pem = 'application/x-pem-file'
        duplicate = as_m3('create a Server Certificate that exists', 'POST', '/certificates/' + b_m3, bundle, pem)
        run.check('a.dup', 'the creation of a Server Certificate at a URL where one exists is answered 409 (Conflict) with a ProblemDetails body, and nothing changes',
                  is_problem(duplicate, 409) and listing('the certificates after the duplicate') == ids, problem_or_empty(duplicate))
        same = as_m3('replace a Server Certificate with the identical bundle', 'PUT', '/certificates/' + b_m3, bundle, pem)
        run.check('a.put.same', 'a replacement PEM bundle that is identical to the current one is answered 204 (No Content) with an empty body (a no-op)', same.status == 204 and not same.resp_body, same.describe() + ' ' + same.text[:80])
        key_pem, certificate_pem = state['authority'].issue(first_dns(state), names=csr_names(state))
        changed_bundle = state['valid_bundle'] = certificate_pem + key_pem
        changed = as_m3('replace a Server Certificate with another bundle', 'PUT', '/certificates/' + b_m3, changed_bundle, pem)
        after = tls()
        new_certificate = x509.load_pem_x509_certificate(certificate_pem)
        state['changed_certificate'] = new_certificate
        run.check('a.put.changed', 'a replacement bundle for a Server Certificate that exists is answered 200 (OK) with an empty body, the resource is the one named in the request URL, and the TLS client then sees the new certificate at '
                  'the service location that refers to it', changed.status == 200 and not changed.resp_body and after['certificate'] == new_certificate and after['verified'], '%s; presented %s' % (changed.describe(), serial_of(after['certificate'])))
        others = listing('the certificates after the replacement')
        run.check('a.put.target', 'the replacement changed the resource named in the request URL and no other: both identifiers are still there, and the first certificate (which the update of the previous step no longer refers to) is not the one presented',
                  others == ids and after['certificate'] != state['a_signed'], 'ids %s, presented %s' % (others, serial_of(after['certificate'])))
        garbage = as_m3('replace a Server Certificate with a body that is not a PEM bundle', 'PUT', '/certificates/' + b_m3, b'this is not a certificate', pem)
        no_key = as_m3('replace a Server Certificate with a certificate and no private key', 'PUT', '/certificates/' + b_m3, certificate_pem, pem)
        unchanged = tls()
        run.check('a.put.refused', 'a body that is not a PEM-encoded X.509 certificate bundle that includes the private key (what clause 4.5.2.5 says the AF shall provide) is refused with 400 (Bad Request, the status that the OpenAPI definition of the operation gives; the text names no status for it) and a ProblemDetails body, and the certificate in use is the one before',
                  is_problem(garbage, 400) and is_problem(no_key, 400) and unchanged['certificate'] == new_certificate, '%s; %s; presented %s' % (problem_or_empty(garbage), problem_or_empty(no_key), serial_of(unchanged['certificate'])))
        missing = as_m3('replace a Server Certificate that never existed', 'PUT', '/certificates/never-existed', bundle, pem)
        run.check('a.put.404', 'a replacement of a Server Certificate that has never existed is answered 404 (Not Found) with a ProblemDetails body', is_problem(missing, 404), problem_or_empty(missing))
        referenced = as_m3('destroy a Server Certificate that a Content Hosting Configuration refers to', 'DELETE', '/certificates/' + b_m3)
        presented = tls()
        run.check('a.del.referenced', 'the destruction of a Server Certificate that a Content Hosting Configuration still refers to is an error: 409 (Conflict) with a ProblemDetails body, and the certificate is still there and still presented',
                  is_problem(referenced, 409) and listing('the certificates after the refused destroy') == ids and presented['certificate'] == new_certificate, '%s; presented %s' % (problem_or_empty(referenced), serial_of(presented['certificate'])))
        with_body = as_m3('destroy a Server Certificate with a request body', 'DELETE', '/certificates/' + a_m3, b'{}', 'application/json')
        run.note('a.del.body', 'a DELETE of a Server Certificate with a request body (which clause 4.5.2.6 of TS 26.512 says shall be empty; the answer to a request that breaks it is not specified) was answered %s by the Media AS and the certificate %s' %
                 (with_body.describe(), 'is still there' if a_m3 in listing('the certificates after a DELETE with a body') else 'was destroyed'))
        conformance('the answers of the Media AS', [duplicate, same, changed, garbage, no_key, missing, referenced, with_body], 'a.openapi')

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('destroy', 'The Provider destroys the Server Certificates: one that was never uploaded, one that nothing refers to any more, one that the configuration refers to (refused), and last the configuration and then its '
              'certificate; the Media AF destroys at the Media AS in an order that the Media AS accepts', '5.2.4.7, 5.2.8.5 of TS 26.510; 4.5.2.6, 4.5.4.6 of TS 26.512', requires=['as-m3'])
    def step_destroy(run):
        session = state['session']
        a, b, a_m3, b_m3 = state['a'], state['b'], state['a_m3'], state['b_m3']
        # a certificate that was reserved and never uploaded
        reserved = cli('reserve a Server Certificate that stays without a certificate', 'certificates', 'create', world.m1_address, session, '--csr')
        c = reserved.last.location_id()
        pending = m1_certificate(c)
        run.check('d.pending', 'the retrieval of a Server Certificate that was reserved and has not been uploaded is answered 204 (No Content) with an empty body, and the Media AS is given nothing for it (it holds no certificate)',
                  pending.status == 204 and not pending.resp_body and len(as_list('the certificates with a reservation').json()) == 2, pending.describe())
        discarded = cli('destroy the reservation', 'certificates', 'delete', world.m1_address, session, c)
        run.check('d.reserved', 'the destruction of a Server Certificate that was reserved and never uploaded is answered 200 (OK) with an empty body', discarded.last.status == 200 and not discarded.last.resp_body, discarded.last.describe())
        # the certificate that the configuration refers to cannot be destroyed
        mark = m3_mark()
        refused = cli('destroy the Server Certificate that the Content Hosting Configuration refers to', 'certificates', 'delete', world.m1_address, session, b)
        run.check('d.m1.referenced', 'the destruction of a Server Certificate that a Content Hosting Configuration currently refers to is answered 409 (Conflict) with an error message body, and the Media AF sends nothing to the Media AS about it',
                  is_problem(refused.last, 409) and not [x for x in world.m3_calls()[mark:] if x.method == 'DELETE'], '%s; %s' % (problem_or_empty(refused.last), [(x.method, m3_path(x)) for x in world.m3_calls()[mark:]]))
        # the certificate that nothing refers to any more
        destroyed = cli('destroy the first Server Certificate', 'certificates', 'delete', world.m1_address, session, a)
        calls = world.wait_m3(lambda found: any(x.method == 'DELETE' for x in found[mark:]))[mark:]
        deletes = [x for x in calls if x.method == 'DELETE']
        run.check('d.m1.destroy', 'the destruction of a Server Certificate that nothing refers to is answered 204 (No Content) with an empty body', destroyed.last.status == 204 and not destroyed.last.resp_body, destroyed.last.describe())
        run.check('d.m3.destroy', 'the Media AF destroys that Server Certificate at the Media AS with DELETE naming it in the request URL and with an empty request body; the answer is 204 (No Content) with an empty body, and the other certificate stays',
                  len(deletes) == 1 and certificate_calls(deletes) == deletes and m3_id(deletes[0]) == a_m3 and not deletes[0].req_body and deletes[0].status == 204 and not deletes[0].resp_body
                  and as_list('the certificates after the destroy').json() == [b_m3], str([(x.method, m3_path(x)[len(M3_BASE):], x.status) for x in calls]))
        gone = m1_certificate(a)
        run.check('d.m1.gone', 'an operation on the identifier of a destroyed Server Certificate at M1 gets 410 (Gone) or else 404 (Not Found) with an error message body', gone.status in (404, 410) and gone.content_type == 'application/problem+json', problem_or_empty(gone))
        again = as_m3('destroy the destroyed Server Certificate again', 'DELETE', '/certificates/' + a_m3)
        replace = as_m3('replace the destroyed Server Certificate', 'PUT', '/certificates/' + a_m3, state['valid_bundle'], 'application/x-pem-file')
        recreate = as_m3('create the destroyed Server Certificate again', 'POST', '/certificates/' + a_m3, state['valid_bundle'], 'application/x-pem-file')
        never = as_m3('destroy a Server Certificate that never existed', 'DELETE', '/certificates/never-existed')
        run.check('d.as.gone', 'at the Media AS the identifier of a destroyed Server Certificate gets 410 (Gone) for a destroy, a replacement and a creation, and one that never existed gets 404 (Not Found), each with a ProblemDetails body',
                  is_problem(again, 410) and is_problem(replace, 410) and is_problem(recreate, 410) and is_problem(never, 404), '%s; %s; %s; %s' % (again.describe(), replace.describe(), recreate.describe(), never.describe()))
        # the configuration first, then the certificate: both destroyed at once at M1
        mark = m3_mark()
        hosting = cli('destroy the Content Hosting Configuration', 'hosting', 'delete', world.m1_address, session)
        last = cli('destroy the second Server Certificate at once', 'certificates', 'delete', world.m1_address, session, b)
        calls = world.wait_m3(lambda found: any(x.method == 'DELETE' and certificate_calls([x]) for x in found[mark:]))[mark:]
        chc_deletes = [i for i, x in enumerate(calls) if x.method == 'DELETE' and re.fullmatch(re.escape(M3_BASE) + r'/content-hosting-configurations/[^/]+', m3_path(x))]
        cert_deletes = [i for i, x in enumerate(calls) if x.method == 'DELETE' and certificate_calls([x])]
        run.check('d.m1.last', 'the Provider destroys the Content Hosting Configuration (200) and then, at once, the Server Certificate that it referred to (204): M1 no longer holds a reference, so the destruction is accepted',
                  hosting.last.status == 200 and last.last.status == 204, '%s; %s' % (hosting.last.describe(), last.last.describe()))
        run.check('d.m3.order', 'the Media AF destroys the Content Hosting Configuration at the Media AS before it destroys the Server Certificate that the configuration referred to, and the Media AS accepts both (204): a certificate that is still referenced is '
                  'never the subject of a DELETE', len(chc_deletes) == 1 and len(cert_deletes) == 1 and chc_deletes[0] < cert_deletes[0] and calls[chc_deletes[0]].status == 204 and calls[cert_deletes[0]].status == 204 and m3_id(calls[cert_deletes[0]]) == b_m3
                  and not calls[cert_deletes[0]].req_body, str([(x.method, m3_path(x)[len(M3_BASE):], x.status) for x in calls]))
        empty = as_list('the certificates after everything is destroyed')
        run.check('d.as.empty', 'with no Server Certificate left the Media AS answers the enumeration with 200 (OK) and an empty JSON array', empty.status == 200 and empty.json() == [], empty.describe() + ' ' + empty.text[:80])
        presented = tls()
        run.note('d.tls.gone', 'after the configuration and the certificate are destroyed a TLS client that connects to the service location of the destroyed distribution %s' % ('gets no certificate (the handshake is refused)' if presented['certificate'] is None else 'is still shown a certificate (%s)' % serial_of(presented['certificate'])))
        session_gone = cli('destroy the Provisioning Session', 'provisioning', 'delete', world.m1_address, session)
        run.check('d.session', 'the Provider destroys the Provisioning Session (204)', session_gone.last.status == 204, session_gone.last.describe())
        conformance('the destruction', [pending, discarded.last, refused.last, destroyed.last, gone, again, replace, recreate, never, hosting.last, last.last, empty] + calls, 'd.openapi')

    def first_dns(current) -> str:
        names = csr_names(current)
        return names[0] if names else host

    def csr_names(current) -> List[str]:
        signed = current['a_signed']
        san = signed.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
        return list(san.get_values_for_type(x509.DNSName))
