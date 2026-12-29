# License: 5G-MAG Public License (v1.0)
# Author: Jordi J. Gimenez (5G-MAG)
# Copyright: (C) 2026 5G-MAG Association
"""Feature 1, delivery chain: provision one downlink service at M1 and deliver its content at M4.

The Media Application Provider (the m1-client command line) provisions a Provisioning Session, a Server Certificate and a Content Hosting
Configuration at the Media AF; the Media AF configures the Media AS over M3; the Media AS pulls the content from the Origin (M2) and serves
it to a client at M4. All of them are the real components. Each step follows the clauses of TS 26.510 and TS 26.512, validates the bodies against
the pinned OpenAPI files and asserts the outcome that a sentence of the clause demands. The check keys are mapped to the audit rows that they
prove in rows.json.
"""
import base64
import datetime
import json
import os
import re
import sys
import time
import urllib.parse
import uuid
from typing import Dict, List, Optional

TITLE = 'Feature 1: delivery chain (Provider, Media AF, Media AS, Origin, client)'
SPECIFICATIONS = {'TS 26.510': 'V19.2.0 (Provisioning M1, Media AF)', 'TS 26.512': 'V19.3.0 (M3, M4, ingest)', 'TS 29.571': 'V19.8.0 (ProblemDetails, OpenAPI)'}
NOT_PROVEN = [
    'Media players, decoders and the Android Session Handler are not run: the client at M4 is curl, so playback and the behaviour of a device are not proven.',
    'DRM, key exchange and content protection, uplink, data collection, CMMF, RTC and eMBMS are outside this feature.',
    'RAN quality of service, the 5G core (dynamic policies, network assistance) and the DNS service of the 5G System are not in the chain: the canonical domain name is connected to the address of the Media AS by the client.',
    'The requests that the Media AF sends to the Media AS over M3 are read from a passive recorder in front of the M3 port of the Media AS (plain HTTP/2 without TLS); the Media AS and the Media AF are not told that it is there.',
    'The Media AS listens on the ports 8080 and 8443 of its loopback address in this private namespace (the client is connected there by curl); the default listening ports of HTTP and HTTPS are not exercised.',
    'M1 and M3 run over plain HTTP without OAuth 2.0 access tokens: authorization and transport security of the control interfaces are not exercised.',
    'Only one Media AS instance is deployed, so the aggregation of the answers of several Media AS instances (purge counts, configuration of every instance) is not exercised.',
    'M5 (Service Access Information, consumption reporting, metrics) and M7 are not exercised: no Media Session Handler is in the chain.',
]

ORG = 'org.example.delivery'
APP_ID = 'conformance.app'
DISTRIBUTION = 'dist.main'
SECURE_DISTRIBUTION = 'dist.secure'
ENTRY = 'manifest.mpd'
ENTRY_TYPE = 'application/dash+xml'
CANONICAL = lambda distribution, service: '%s.%s.ms.as.3gppservices.org' % (distribution.replace('.', '-'), service.replace('.', '-'))


def stack_as_host():
    import stack
    return stack.AS_HOST


def stack_as_m3_port():
    import stack
    return stack.AS_M3_PORT


def stack_as_https_port():
    import stack
    return stack.AS_HTTPS_PORT


def build(run, world):
    from observe import M1_ROOT, M3_ROOT
    state: Dict[str, object] = {}
    chain = world.chain
    work = world.work

    def cli(label, *arguments):
        return world.m1_cli(label, *arguments)

    def conformance(key_label: str, exchanges, key: str):
        problems = world.conformance_problems(exchanges)
        run.check(key, '%s: every request and response body conforms to the pinned OpenAPI files (%d exchanges)' % (key_label, len(exchanges)),
                  not problems, '; '.join(problems[:4]))

    def validators(key: str, label: str, exchange):
        etag = exchange.resp_headers.get('etag', '')
        modified = exchange.resp_headers.get('last-modified', '')
        control = exchange.resp_headers.get('cache-control', '')
        strong = bool(re.fullmatch(r'"[^"]*"', etag))
        run.check(key, '%s: the response carries a strong ETag, a Last-Modified and a Cache-Control max-age' % label,
                  strong and bool(modified) and 'max-age=' in control, 'ETag %r, Last-Modified %r, Cache-Control %r' % (etag, modified, control))

    def hosting_file(name: str, mutate=None) -> str:
        document = {
            'name': 'Conformance content',
            'ingestConfiguration': {'mode': 'PULL', 'protocol': 'urn:3gpp:5gms:content-protocol:http-pull', 'baseURL': 'http://%s:%d/chan/' % ('127.0.0.51', 3344)},
            'distributionConfigurations': [{
                'distributionId': DISTRIBUTION,
                'entryPoint': {'relativePath': ENTRY, 'contentType': ENTRY_TYPE},
                'cachingConfigurations': [{'urlPatternFilter': '.*', 'cachingDirectives': {'noCache': False, 'maxAge': 600}}],
            }],
        }
        if mutate:
            mutate(document)
        path = os.path.join(work, name)
        with open(path, 'w') as handle:
            json.dump(document, handle)
        return path

    def write_json(name: str, document) -> str:
        path = os.path.join(work, name)
        with open(path, 'w') as handle:
            json.dump(document, handle)
        return path

    def problem(key: str, label: str, exchange, status: int) -> bool:
        """an error response: the status, the media type application/problem+json and a ProblemDetails JSON object (the schema is checked with the OpenAPI files)"""
        try:
            body = json.loads(exchange.resp_body.decode()) if exchange.resp_body else None
        except ValueError:
            body = None
        return run.check(key, label, exchange.status == status and exchange.content_type == 'application/problem+json' and isinstance(body, dict)
                         and body.get('status', status) == status, '%s, %s, %s' % (exchange.describe(), exchange.content_type, exchange.text[:160]))

    def m3_path(call) -> str:
        return call.path[len(M3_ROOT):] if call.path.startswith(M3_ROOT) else call.path

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('provisioning-session', 'The Provider creates a Provisioning Session at M1 and reads it back', '5.2.2.1 to 5.2.2.4, 7.1.4.2, 7.1.4.3, 8.2.3.1 of TS 26.510')
    def step_provisioning_session(run):
        listed = cli('list the sessions (empty AF)', 'provisioning', 'list', world.m1_address)
        run.equal('s1.list-empty.exit', 'the Provider lists the collection of a fresh Media AF', 0, listed.code)
        run.check('s1.list-empty', 'the resource body of the enumeration is a JSON array of Provisioning Session identifiers, empty when none exist',
                  listed.last.status == 200 and listed.last.json() == [], listed.last.describe() + ' ' + listed.last.text[:80])
        created = cli('create a Provisioning Session', 'provisioning', 'create', world.m1_address, ORG, APP_ID)
        run.equal('s1.create.exit', 'the Provider creates a Provisioning Session (the command line exits with 0)', 0, created.code)
        request, response = created.last, created.last
        run.equal('s1.create.status', 'a successful creation returns 201 (Created)', 201, response.status)
        body = response.json() if response.resp_body else {}
        session = body.get('provisioningSessionId', '')
        state['session'] = session
        world.warm_session = session
        state['session_url'] = '%s/provisioning-sessions/%s' % (world.m1_base, session)
        run.check('s1.create.location', 'the URL of the new resource, including its resource identifier, is the value of the Location header',
                  bool(session) and response.resp_headers.get('location', '').rstrip('/').endswith('/provisioning-sessions/' + session),
                  'Location %r, identifier %r' % (response.resp_headers.get('location'), session))
        run.check('s1.create.body', 'the response body is the current state of the Provisioning Session: the type, the external service identifier and the application identifier as provisioned',
                  body.get('provisioningSessionType') == 'MS_DOWNLINK' and body.get('externalServiceId') == ORG and body.get('appId') == APP_ID, str(body))
        sent = json.loads(request.req_body.decode()) if request.req_body else {}
        run.check('s1.create.request-no-id', 'the request does not set the identifier that the Media AF assigns (provisioningSessionId is read-only on creation)',
                  'provisioningSessionId' not in sent, str(sent))
        shown = cli('retrieve the session', 'provisioning', 'show', world.m1_address, session)
        run.equal('s1.show.exit', 'the Provider retrieves the Provisioning Session', 0, shown.code)
        run.equal('s1.show.status', 'an existing Provisioning Session is returned with 200 (OK)', 200, shown.last.status)
        run.check('s1.show.body', 'the retrieved representation has the identifier and the properties of the creation',
                  shown.last.json().get('provisioningSessionId') == session and shown.last.json().get('externalServiceId') == ORG, shown.last.text[:200])
        validators('s1.show.validators', 'retrieve', shown.last)
        etag = shown.last.resp_headers.get('etag', '')
        modified = shown.last.resp_headers.get('last-modified', '')
        by_tag = world.m1_raw('conditional GET with the ETag', 'GET', '/provisioning-sessions/' + session, {'If-None-Match': etag})
        run.equal('s1.conditional.etag', 'a conditional GET with the current ETag in If-None-Match is answered 304 (Not Modified)', 304, by_tag.status)
        by_date = world.m1_raw('conditional GET with the date', 'GET', '/provisioning-sessions/' + session, {'If-Modified-Since': modified})
        run.equal('s1.conditional.date', 'a conditional GET with the Last-Modified date in If-Modified-Since is answered 304 (Not Modified)', 304, by_date.status)
        again = cli('list the sessions', 'provisioning', 'list', world.m1_address)
        run.check('s1.list', 'the enumeration contains the identifier of the new Provisioning Session', session in again.out.split(), again.out.strip())
        conformance('Provisioning Session', created.exchanges + shown.exchanges + [by_tag, by_date] + again.exchanges + listed.exchanges, 's1.openapi')

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('server-certificate', 'The Provider reserves a Server Certificate, uploads the signed certificate, and the Media AF configures it in the Media AS over M3',
              '5.2.4.1, 5.2.4.3 to 5.2.4.5, 8.4.3 of TS 26.510; 4.5.2.1 to 4.5.2.3 of TS 26.512', requires=['provisioning-session'])
    def step_server_certificate(run):
        from cryptography import x509
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import ec
        from cryptography.x509.oid import NameOID
        session = state['session']
        reserved = cli('reserve a Server Certificate', 'certificates', 'create', world.m1_address, session, '--csr')
        run.equal('s2.reserve.exit', 'the Provider reserves a Server Certificate and receives a Certificate Signing Request', 0, reserved.code)
        reserve = reserved.last
        run.equal('s2.reserve.status', 'a successful reservation returns 201 (Created)', 201, reserve.status)
        certificate_id = reserve.location_id()
        state['certificate'] = certificate_id
        run.check('s2.reserve.query', 'the reservation is a POST to the Server Certificates collection with the csr query parameter',
                  reserve.method == 'POST' and reserve.path.split('?')[0].endswith('/provisioning-sessions/%s/certificates' % session) and 'csr' in reserve.path.split('?')[-1],
                  reserve.describe())
        run.check('s2.reserve.location', 'the URL of the reserved Server Certificate, including its resource identifier, is returned in the Location header',
                  bool(certificate_id) and reserve.resp_headers.get('location', '').endswith('/certificates/' + certificate_id), str(reserve.resp_headers))
        run.equal('s2.reserve.type', 'the Certificate Signing Request has the MIME content type application/x-pem-file', 'application/x-pem-file', reserve.content_type)
        csr = None
        try:
            csr = x509.load_pem_x509_csr(reserve.resp_body)
        except ValueError as err:
            run.check('s2.reserve.pem', 'the Certificate Signing Request complies with the PEM textual format', False, str(err))
        if csr is not None:
            run.check('s2.reserve.pem', 'the Certificate Signing Request complies with the PEM textual format and its signature is valid',
                      reserve.resp_body.lstrip().startswith(b'-----BEGIN CERTIFICATE REQUEST-----') and csr.is_signature_valid, '')
            names = csr.extensions.get_extension_for_class(x509.SubjectAlternativeName).value.get_values_for_type(x509.DNSName)
            common = csr.subject.get_attributes_for_oid(NameOID.COMMON_NAME)[0].value
            run.check('s2.reserve.san', 'the first Subject Alternative Name of the requested certificate is identical to its Common Name', bool(names) and names[0] == common,
                      'CN %r, SAN %r' % (common, names))
        run.check('s2.reserve.no-key', 'the Media AF does not reveal the private key associated with the Certificate Signing Request to the Provider',
                  b'PRIVATE KEY' not in reserve.resp_body and b'PRIVATE KEY' not in reserved.out.encode(), '')
        before = cli('retrieve before the upload', 'certificates', 'show', world.m1_address, session, certificate_id)
        run.equal('s2.pending.status', 'the response is 204 (No Content) with an empty body until the certificate has been uploaded', (204, b''),
                  (before.last.status, before.last.resp_body))

        # the Provider's certificate authority signs the request (the CA is a test fixture made here, not a component under test)
        ca_key = ec.generate_private_key(ec.SECP256R1())
        ca_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, 'Conformance test CA')])
        now = datetime.datetime.now(datetime.timezone.utc)
        ca_cert = (x509.CertificateBuilder().subject_name(ca_name).issuer_name(ca_name).public_key(ca_key.public_key()).serial_number(x509.random_serial_number())
                   .not_valid_before(now - datetime.timedelta(days=1)).not_valid_after(now + datetime.timedelta(days=30))
                   .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True).sign(ca_key, hashes.SHA256()))
        state['ca_cert'] = ca_cert
        state['ca_key'] = ca_key
        with open(os.path.join(work, 'ca.pem'), 'wb') as handle:
            handle.write(ca_cert.public_bytes(serialization.Encoding.PEM))
        state['sign'] = lambda request: (x509.CertificateBuilder().subject_name(request.subject).issuer_name(ca_name).public_key(request.public_key())
                                         .serial_number(x509.random_serial_number()).not_valid_before(now - datetime.timedelta(days=1))
                                         .not_valid_after(now + datetime.timedelta(days=30))
                                         .add_extension(request.extensions.get_extension_for_class(x509.SubjectAlternativeName).value, critical=False)
                                         .sign(ca_key, hashes.SHA256()))
        signed = state['sign'](csr)
        state['signed'] = signed
        pem_path = os.path.join(work, 'server.pem')
        with open(pem_path, 'wb') as handle:
            handle.write(signed.public_bytes(serialization.Encoding.PEM))
        uploaded = cli('upload the signed certificate', 'certificates', 'upload', world.m1_address, session, certificate_id, pem_path)
        run.equal('s2.upload.exit', 'the Provider uploads the certificate that it generated from the Certificate Signing Request', 0, uploaded.code)
        up = uploaded.last
        run.check('s2.upload.request', 'the upload is a PUT to the Server Certificate resource with the content type application/x-pem-file',
                  up.method == 'PUT' and up.path.endswith('/certificates/' + certificate_id) and up.req_headers.get('content-type', '').startswith('application/x-pem-file'),
                  '%s %s' % (up.describe(), up.req_headers.get('content-type')))
        run.equal('s2.upload.status', 'on success the response is 204 (No Content) with an empty response body', (204, b''), (up.status, up.resp_body))
        after = cli('retrieve after the upload', 'certificates', 'show', world.m1_address, session, certificate_id)
        got = after.last
        run.equal('s2.retrieve.status', 'a Server Certificate populated with an X.509 certificate is returned with 200 (OK)', 200, got.status)
        run.equal('s2.retrieve.type', 'the Server Certificate resource has the MIME content type application/x-pem-file', 'application/x-pem-file', got.content_type)
        same = False
        try:
            same = x509.load_pem_x509_certificate(got.resp_body) == signed
        except ValueError:
            pass
        run.check('s2.retrieve.public', 'the Server Certificate resource is the PEM-formatted X.509 certificate that was uploaded and includes only its public part',
                  same and b'PRIVATE KEY' not in got.resp_body, got.text[:80])
        shown = cli('retrieve the session', 'provisioning', 'show', world.m1_address, session)
        run.check('s2.session-lists', 'the Provisioning Session lists the Server Certificate identifier among its serverCertificateIds',
                  certificate_id in (shown.last.json().get('serverCertificateIds') or []), shown.last.text[:200])

        # the Media AS holds it: asked over M3, and in its store
        identifier = '%s:%s' % (session, certificate_id)
        enumerated = world.m3_get('AS: enumerate the Server Certificates', '/certificates')
        run.check('s2.as.enumerate', 'the Media AS returns a JSON array of Server Certificate resource identifiers that holds the one the Media AF created',
                  enumerated.status == 200 and identifier in enumerated.json(), enumerated.describe() + ' ' + enumerated.text[:160])
        world.wait_m3(lambda calls: any(c.method == 'POST' and m3_path(c).startswith('/certificates/') for c in calls))
        trace = world.m3_trace()
        first_post = next((i for i, t in enumerate(trace) if t[0] == 'POST'), None)
        first_enumeration = next((i for i, t in enumerate(trace) if t[0] == 'GET' and t[1].startswith('/certificates')), None)
        run.check('s2.as.order', 'the Media AF determines the state of the Server Certificates collection of the Media AS before it creates a Server Certificate there',
                  first_enumeration is not None and first_post is not None and first_enumeration < first_post, str(trace[:6]))
        created = [t for t in trace if t[0] == 'POST' and t[1] == '/certificates/' + identifier]
        run.check('s2.as.create', 'the Media AF creates the Server Certificate at the Media AS with POST at a resource identifier that it nominated, answered 201 (Created)',
                  len(created) == 1 and created[0][2] == 201, str(trace))
        files = world.as_certificate_files()
        bundle = b''
        for path in files:
            with open(path, 'rb') as handle:
                data = handle.read()
            if b'BEGIN CERTIFICATE' in data:
                bundle += data
        held = False
        try:
            held = x509.load_pem_x509_certificate(bundle) == signed
        except ValueError:
            pass
        run.check('s2.as.holds', 'the Server Certificate resource of the Media AS is the uploaded X.509 certificate together with its private key (a PEM bundle)',
                  held and b'PRIVATE KEY' in bundle, 'files %s' % [os.path.basename(f) for f in files])
        conformance('Server Certificate', reserved.exchanges + before.exchanges + uploaded.exchanges + after.exchanges + shown.exchanges + [enumerated] + world.m3_calls(), 's2.openapi')

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('content-hosting', 'The Provider creates a Content Hosting Configuration with pull ingest from the Origin; the Media AF configures the Media AS and assigns the canonical domain names',
              '5.2.8.2, 5.2.8.3, 8.8.3.1 of TS 26.510; 4.5.4.1 to 4.5.4.4, 4.5.4.7, 4.5.4.8, 6.0.2.2, 8.2 of TS 26.512', requires=['server-certificate'])
    def step_content_hosting(run):
        session = state['session']
        certificate = state['certificate']

        def two_distributions(document):
            main = document['distributionConfigurations'][0]
            secure = json.loads(json.dumps(main))
            secure['distributionId'] = SECURE_DISTRIBUTION
            secure['certificateId'] = certificate
            document['distributionConfigurations'].append(secure)
        path = hosting_file('hosting-create.json', two_distributions)
        state['hosting_document'] = json.load(open(path))
        created = cli('create the Content Hosting Configuration', 'hosting', 'create', world.m1_address, session, path)
        run.equal('s3.create.exit', 'the Provider creates the Content Hosting Configuration', 0, created.code)
        post = created.last
        run.check('s3.create.request', 'the creation is a POST to the content-hosting-configuration sub-resource of the Provisioning Session with a JSON body',
                  post.method == 'POST' and post.path == '%s/provisioning-sessions/%s/content-hosting-configuration' % (M1_ROOT, session)
                  and post.req_headers.get('content-type', '').startswith('application/json'), post.describe())
        sent = json.loads(post.req_body.decode())
        run.check('s3.create.request-readonly', 'the creation request omits canonicalDomainName and baseURL of the distribution configurations, which the Media AF assigns',
                  all('canonicalDomainName' not in d and 'baseURL' not in d for d in sent['distributionConfigurations']), str(sent['distributionConfigurations']))
        run.equal('s3.create.status', 'a successful creation returns 201 (Created)', 201, post.status)
        run.equal('s3.create.location', 'the request URL is returned as the value of the Location header', post.url, post.resp_headers.get('location', ''))
        body = post.json() if post.resp_body else {}
        state['hosting'] = body
        run.check('s3.create.ingest', 'the ingest baseURL is returned unchanged for pull-based ingest',
                  body.get('ingestConfiguration', {}).get('baseURL') == sent['ingestConfiguration']['baseURL']
                  and body.get('ingestConfiguration', {}).get('mode') == 'PULL', str(body.get('ingestConfiguration')))
        distributions = {d.get('distributionId'): d for d in body.get('distributionConfigurations', [])}
        run.check('s3.create.distributions', 'the response is the Content Hosting Configuration with every distribution configuration and the identification label of each as nominated',
                  set(distributions) == {DISTRIBUTION, SECURE_DISTRIBUTION}, str(sorted(distributions)))
        main = distributions.get(DISTRIBUTION, {})
        secure = distributions.get(SECURE_DISTRIBUTION, {})
        run.check('s3.create.entrypoint', 'the Media Entry Point of the distribution configuration is returned with the relative path and the content type nominated',
                  main.get('entryPoint') == {'relativePath': ENTRY, 'contentType': ENTRY_TYPE}, str(main.get('entryPoint')))
        for key, distribution, entry in (('main', DISTRIBUTION, main), ('secure', SECURE_DISTRIBUTION, secure)):
            wanted = CANONICAL(distribution, ORG)
            run.equal('s3.canonical.' + key, 'the canonical domain name of the distribution %s is {modifiedDistributionId}.{modifiedExternalServiceId}.ms.as.3gppservices.org with every period replaced by a hyphen' % distribution,
                      wanted, entry.get('canonicalDomainName'))
            base = entry.get('baseURL', '')
            host = re.sub(r'^https?://([^/:]+).*$', r'\1', base)
            run.check('s3.baseurl.' + key, 'the Media AF assigns the service location base URL of the distribution %s on its canonical domain name' % distribution,
                      host == wanted and base.endswith('/'), base)
        state['main_base'] = main.get('baseURL', '')
        state['secure_base'] = secure.get('baseURL', '')
        shown = cli('retrieve the Content Hosting Configuration', 'hosting', 'show', world.m1_address, session)
        run.equal('s3.show.status', 'the Content Hosting Configuration is retrieved with 200 (OK)', 200, shown.last.status)
        run.check('s3.show.body', 'the retrieved representation holds the canonical domain names and the base URLs that the Media AF assigned',
                  {d['distributionId']: (d.get('canonicalDomainName'), d.get('baseURL')) for d in shown.last.json().get('distributionConfigurations', [])}
                  == {k: (v.get('canonicalDomainName'), v.get('baseURL')) for k, v in distributions.items()}, shown.last.text[:200])
        validators('s3.show.validators', 'retrieve', shown.last)

        # the Media AS: what the Media AF configured over M3, in what order (the recorder at M3 saw the bytes of both)
        calls = world.wait_m3(lambda found: any(c.method == 'POST' and m3_path(c).endswith('/active') for c in found))
        trace = [(c.method, m3_path(c), c.status) for c in calls]
        chc_calls = [c for c in calls if c.method == 'POST' and re.fullmatch(r'/3gpp-mas-configuration/v1/content-hosting-configurations/[^/]+', c.path)]
        run.check('s3.as.create', 'the Media AF creates the Content Hosting Configuration at the Media AS with POST at a resource identifier that it nominated, answered 201 (Created) with an empty body',
                  len(chc_calls) == 1 and chc_calls[0].status == 201 and chc_calls[0].resp_body == b'', str(trace))
        chc = chc_calls[0] if chc_calls else None
        chc_id = chc.path.rsplit('/', 1)[-1] if chc else ''
        state['chc_id'] = chc_id
        sent_m3 = json.loads(chc.req_body.decode()) if chc and chc.req_body else {}
        state['m3_document'] = sent_m3
        run.check('s3.as.json', 'the Content Hosting Configuration is sent as application/json', bool(chc) and chc.req_headers.get('content-type', '').startswith('application/json'),
                  chc.req_headers.get('content-type') if chc else '')
        cert_calls = [c for c in calls if c.method == 'POST' and c.path.startswith('/3gpp-mas-configuration/v1/certificates/')]
        cert_index = next((i for i, c in enumerate(calls) if c.method == 'POST' and c.path.startswith('/3gpp-mas-configuration/v1/certificates/')), 99)
        chc_index = calls.index(chc) if chc else -1
        run.check('s3.as.order', 'the Media AF configures the Server Certificate that the Content Hosting Configuration refers to before the configuration itself',
                  0 <= cert_index < chc_index, str(trace))
        collection_index = next((i for i, c in enumerate(calls) if c.method == 'GET' and c.path.endswith('/content-hosting-configurations')), 99)
        run.check('s3.as.enumerate', 'the Media AF determines the state of the Content Hosting Configurations collection of the Media AS before it creates a configuration there',
                  collection_index < chc_index, str(trace))
        run.equal('s3.as.external-id', 'the Media AF populates the external service identifier from the parent Provisioning Session', ORG, sent_m3.get('externalServiceId'))
        held_distributions = {d.get('distributionId'): d for d in sent_m3.get('distributionConfigurations', [])}
        run.check('s3.as.distributions', 'the Media AF populates the canonicalDomainName and baseURL of each distribution configuration with the values it has chosen',
                  bool(held_distributions) and {k: (v.get('canonicalDomainName'), v.get('baseURL')) for k, v in held_distributions.items()}
                  == {k: (v.get('canonicalDomainName'), v.get('baseURL')) for k, v in distributions.items()}, str(held_distributions)[:300])
        run.check('s3.as.ingest', 'the ingest configuration that the Media AS receives is the pull ingest of the Provider (mode, protocol and base URL at the Origin)',
                  sent_m3.get('ingestConfiguration') == sent['ingestConfiguration'], str(sent_m3.get('ingestConfiguration')))
        cert_ids = [c.path.rsplit('/', 1)[-1] for c in cert_calls]
        run.check('s3.as.cert-reference', 'the distribution configuration refers to a Server Certificate that exists at the Media AS',
                  held_distributions.get(SECURE_DISTRIBUTION, {}).get('certificateId') in cert_ids, '%s in %s' % (held_distributions.get(SECURE_DISTRIBUTION, {}).get('certificateId'), cert_ids))
        activation = [c for c in calls if c.method == 'POST' and c.path.endswith('/content-hosting-configurations/%s/active' % chc_id)]
        run.check('s3.as.activate', 'the Media AF activates the configuration with POST and a single JSON boolean true as the request body; the Media AS answers 204 (No Content) or 202 (Accepted)',
                  len(activation) >= 1 and activation[-1].req_body.strip() == b'true' and activation[-1].status in (202, 204)
                  and activation[-1].req_headers.get('content-type', '').startswith('application/json'), str([(a.status, a.req_body) for a in activation]))
        listed = world.m3_get('AS: enumerate the Content Hosting Configurations', '/content-hosting-configurations')
        run.check('s3.as.enumerate-holds', 'the Media AS returns a JSON array of Content Hosting Configuration resource identifiers that holds the one created',
                  listed.status == 200 and chc_id in listed.json(), listed.text[:160])
        active = world.m3_get('AS: interrogate the state', '/content-hosting-configurations/%s/active' % chc_id)
        run.check('s3.as.state', 'the state of a known Content Hosting Configuration is returned with 200 (OK) as the JSON boolean true for active',
                  active.status == 200 and active.json() is True, active.describe() + ' ' + active.text)
        conformance('Content Hosting', created.exchanges + shown.exchanges + calls + [listed, active], 's3.openapi')

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('m4-delivery', 'A client requests the entry point and the segments at M4: the Media AS pulls them from the Origin at M2, serves them and answers repeated requests from its cache',
              '4.6.1, 8.2, 10.1 of TS 26.512; 5.2.8.2 and 8.8.3.1 of TS 26.510', requires=['content-hosting'])
    def step_m4_delivery(run):
        base = state['main_base']
        entry_url = base + ENTRY
        with open(os.path.join(chain.origin_out, ENTRY), 'rb') as handle:
            origin_manifest = handle.read()
        before = len(world.origin_requests())
        first = world.m4(entry_url)
        run.equal('s4.entry.status', 'the Media AS responds with a 200 (OK) message to the GET of the Media Entry Point at the URL of the distribution base URL', 200, first.status)
        run.equal('s4.entry.bytes', 'the response includes the requested Media Entry Point resource: the bytes are those that the Origin serves', origin_manifest, first.resp_body)
        run.equal('s4.entry.type', 'the Media Entry Point is served with the MIME content type that the distribution configuration indicates', ENTRY_TYPE, first.content_type)
        pulled = world.origin_requests()[before:]
        run.check('s4.pull', 'a request that the content cache cannot satisfy is transformed into a GET to the ingest base URL with the prefix of the distribution base URL replaced (one GET of the entry point at the Origin)',
                  pulled == [('GET', '/chan/' + ENTRY, 200)], str(pulled))
        control = first.resp_headers.get('cache-control', '')
        run.check('s4.ttl', 'the time-to-live period signalled at M4 is the maxAge of the caching configuration (600 s)', 'max-age=600' in control.replace(' ', ''), control)
        second = world.m4(entry_url)
        run.equal('s4.cached.bytes', 'a second request for the same media resource is answered with the same bytes', origin_manifest, second.resp_body)
        again = world.origin_requests()[before:]
        run.check('s4.cached', 'ingested media resources are cached until the caching time-to-live period has been exceeded: the Origin sees no second request', len(again) == 1, str(again))
        # the segments named by the Media Entry Point: the initialization segments and the first media segment of each representation
        mpd = origin_manifest.decode()
        names = [re.sub(r'\$RepresentationID\$', rid, m).replace('$Number%05d$', '00001') for rid in ('0', '1') for m in re.findall(r'initialization="([^"]+)"', mpd)[:1] + re.findall(r'media="([^"]+)"', mpd)[:1]]
        names = sorted(set(names))
        results = {}
        for name in names:
            got = world.m4(base + name)
            with open(os.path.join(chain.origin_out, name), 'rb') as handle:
                results[name] = (got.status, got.resp_body == handle.read(), got.content_type)
        run.check('s4.segments', 'the segments named by the Media Entry Point are available from the same service location, with the bytes of the Origin',
                  len(names) == 4 and all(r[0] == 200 and r[1] for r in results.values()), str(results))
        run.check('s4.segment-type', 'a segment is served with the media type that the Origin gave it', all(r[2] in ('video/mp4', 'audio/mp4', 'application/octet-stream', 'video/iso.segment', 'audio/iso.segment') for r in results.values()), str(results))
        missing = world.m4(base + 'no-such-object.m4s')
        run.equal('s4.missing', 'a media resource that the Origin does not have is not served: the status of the Origin reaches the client', 404, missing.status)
        elsewhere = world.m4('http://%s/m4d/provisioning-session-%s/%s' % (CANONICAL('no.such.distribution', ORG), state['session'], ENTRY))
        run.check('s4.unknown-host', 'a name that is not the canonical domain name of a provisioned distribution does not serve the content', elsewhere.status != 200 and elsewhere.resp_body != origin_manifest, str(elsewhere.status))

        # the same content over TLS from the distribution that refers to the Server Certificate: the Media AS presents that certificate in the handshake
        import subprocess
        secure_url = state['secure_base'] + ENTRY
        host = CANONICAL(SECURE_DISTRIBUTION, ORG)
        tls = world.m4(secure_url, extra=['--cacert', os.path.join(work, 'ca.pem')])
        run.check('s4.tls.entry', 'the Media Entry Point is served over TLS at the service location of the distribution that refers to the Server Certificate, with a certificate that verifies for its canonical domain name',
                  tls.status == 200 and tls.resp_body == origin_manifest, 'status %s' % tls.status)
        handshake = subprocess.run('echo | openssl s_client -connect %s:%d -servername %s -CAfile %s -verify_return_error -showcerts 2>&1' % (
            stack_as_host(), stack_as_https_port(), host, os.path.join(work, 'ca.pem')), shell=True, capture_output=True, text=True, timeout=60).stdout
        blocks = re.findall(r'-----BEGIN CERTIFICATE-----.*?-----END CERTIFICATE-----', handshake, re.S)
        from cryptography import x509
        presented = x509.load_pem_x509_certificate(blocks[0].encode()) if blocks else None
        run.check('s4.tls.certificate', 'the referenced X.509 certificate is presented by the Media AS in the TLS handshake at M4',
                  presented is not None and presented == state['signed'] and 'Verification: OK' in handshake, handshake[-200:])

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('replace', 'The Provider replaces the Content Hosting Configuration; the Media AF replaces it at the Media AS and the new caching time reaches M4',
              '5.2.8.4 of TS 26.510; 4.5.4.5 and 4.6.1 of TS 26.512', requires=['m4-delivery'])
    def step_replace(run):
        session = state['session']
        chc_id = state['chc_id']
        chc_path = '/content-hosting-configurations/' + chc_id
        before = json.loads(json.dumps(state['hosting']))
        document = json.loads(json.dumps(state['hosting_document']))
        document['name'] = 'Conformance content (replaced)'
        for distribution in document['distributionConfigurations']:
            distribution['cachingConfigurations'][0]['cachingDirectives']['maxAge'] = 300
        state['replacement'] = document
        mark = len(world.m3_calls())
        updated = cli('replace the Content Hosting Configuration', 'hosting', 'update', world.m1_address, session, write_json('hosting-replace.json', document))
        run.equal('r.update.exit', 'the Provider replaces the Content Hosting Configuration', 0, updated.code)
        put = updated.last
        run.check('r.update.request', 'the replacement is an HTTP PUT to the well-known sub-resource of the Provisioning Session with the replacement representation as the request body',
                  put.method == 'PUT' and put.path == '%s/provisioning-sessions/%s/content-hosting-configuration' % (M1_ROOT, session)
                  and json.loads(put.req_body.decode()).get('name') == document['name'], put.describe())
        run.equal('r.update.status', 'an update that changes the resource is answered with 200 (OK)', 200, put.status)
        current = put.json() if put.resp_body else {}
        run.check('r.update.body', 'the response carries the current state of the Content Hosting Configuration: the replacement values, with the canonicalDomainName and baseURL that the Media AF assigned unchanged',
                  current.get('name') == document['name']
                  and all(d['cachingConfigurations'][0]['cachingDirectives']['maxAge'] == 300 for d in current.get('distributionConfigurations', []))
                  and {d['distributionId']: (d['canonicalDomainName'], d['baseURL']) for d in current.get('distributionConfigurations', [])}
                  == {d['distributionId']: (d['canonicalDomainName'], d['baseURL']) for d in before['distributionConfigurations']}, put.text[:300])
        shown = cli('retrieve after the replacement', 'hosting', 'show', world.m1_address, session)
        run.check('r.show', 'a retrieval after the update returns the replaced representation', shown.last.status == 200 and shown.last.json() == current, shown.last.text[:200])

        calls = world.wait_m3(lambda found: any(c.method == 'PUT' and m3_path(c) == chc_path for c in found[mark:]))[mark:]
        trace = [(c.method, m3_path(c), c.status) for c in calls]
        puts = [c for c in calls if c.method == 'PUT' and m3_path(c) == chc_path]
        run.check('r.as.put', 'the Media AF replaces the resource at the Media AS with HTTP PUT at the request URL of the resource; the Media AS answers 200 (OK) with an empty response body',
                  len(puts) == 1 and puts[0].status == 200 and puts[0].resp_body == b'', str(trace))
        sent = json.loads(puts[0].req_body.decode()) if puts and puts[0].req_body else {}
        run.check('r.as.body', 'the replacement representation provided as the request body is the replaced configuration (new name and caching time, same canonical domain names)',
                  sent.get('name') == document['name'] and all(d['cachingConfigurations'][0]['cachingDirectives']['maxAge'] == 300 for d in sent.get('distributionConfigurations', []))
                  and {d['distributionId']: d.get('canonicalDomainName') for d in sent.get('distributionConfigurations', [])}
                  == {d['distributionId']: d['canonicalDomainName'] for d in before['distributionConfigurations']}, str(sent)[:300])
        run.check('r.as.not-recreated', 'the Media AF replaced the resource and did not destroy and recreate it',
                  not [c for c in calls if c.method in ('POST', 'DELETE') and m3_path(c) == chc_path], str(trace))
        active = world.m3_get('AS: state after the replacement', chc_path + '/active')
        run.check('r.as.active', 'the Content Hosting Configuration is still known to the Media AS and active after the replacement', active.status == 200 and active.json() is True, active.describe() + ' ' + active.text)

        # the identical representation again: no change at M1; the identical replacement at M3 is a no-op
        again = cli('replace with the same representation', 'hosting', 'update', world.m1_address, session, write_json('hosting-replace.json', document))
        run.equal('r.noop.exit', 'the Provider repeats the replacement', 0, again.code)
        run.check('r.noop.status', 'an acceptable update that results in no change to the resource representation is answered with 204 (No Content) and an empty body',
                  again.last.status == 204 and again.last.resp_body == b'', again.last.describe() + ' ' + again.last.text[:100])
        if puts:
            identical = world.http('AS: replace with the identical representation', 'PUT', 'http://%s:%d%s%s' % (stack_as_host(), stack_as_m3_port(), M3_ROOT, chc_path),
                                   {'Content-Type': 'application/json'}, puts[0].req_body, actor='as-state')
            run.check('r.as.noop', 'a replacement identical to the current resource representation is answered by the Media AS with 204 (No Content) and an empty response body',
                      identical.status == 204 and identical.resp_body == b'', identical.describe() + ' ' + identical.text[:100])
        else:
            run.check('r.as.noop', 'a replacement identical to the current resource representation is answered by the Media AS with 204 (No Content) and an empty response body', False, 'no PUT was seen')
        # the representation as retrieved (the read-only properties with the values the Media AF assigned) is not an attempt to modify them
        retrieved = shown.last.json()
        unchanged = cli('replace with the retrieved representation', 'hosting', 'update', world.m1_address, session, write_json('hosting-retrieved.json', retrieved))
        run.check('r.readonly-same', 'the representation as retrieved, with canonicalDomainName and baseURL as assigned, is accepted: that is no attempt to modify a read-only property',
                  unchanged.last.status in (200, 204), unchanged.last.describe() + ' ' + unchanged.last.text[:200])

        # M4: the caching time-to-live period that the replacement set is signalled for an object fetched after it
        base = state['main_base']
        name = 'chunk-stream0-00002.m4s'   # a media segment that step m4-delivery did not fetch
        fresh = world.m4(base + name) if os.path.exists(os.path.join(chain.origin_out, name)) else None
        run.check('r.m4.ttl', 'a media resource fetched after the replacement is served with the new caching time-to-live period (max-age=300)',
                  fresh is not None and fresh.status == 200 and 'max-age=300' in fresh.resp_headers.get('cache-control', '').replace(' ', ''),
                  'object %s: %s %s' % (name, fresh.describe() if fresh else '-', fresh.resp_headers.get('cache-control') if fresh else ''))
        entry = world.m4(base + ENTRY)
        with open(os.path.join(chain.origin_out, ENTRY), 'rb') as handle:
            run.check('r.m4.entry', 'the Media Entry Point is still served from the same service location after the replacement, with the bytes of the Origin', entry.status == 200 and entry.resp_body == handle.read(), entry.describe())
        conformance('Replace', updated.exchanges + shown.exchanges + again.exchanges + unchanged.exchanges + calls, 'r.openapi')

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('purge', 'The Provider purges the content hosting cache: the Media AS invalidates the matching media resources and fetches the current version from the Origin at the next request',
              '5.2.8.6 of TS 26.510; 4.5.4.9 of TS 26.512', requires=['replace'])
    def step_purge(run):
        session = state['session']
        chc_id = state['chc_id']
        base = state['main_base']
        entry_url = base + ENTRY
        manifest_path = os.path.join(chain.origin_out, ENTRY)
        with open(manifest_path, 'rb') as handle:
            old = handle.read()
        warm = world.m4(entry_url)
        # a second media resource, fetched now so that it is cached under the caching rules that the replacement of step 5 put in force: a replacement that changes the caching
        # rules makes the Media AS ask the Origin again for what it cached under the old rules, so an object of step 4 is not the object that the purge must leave alone
        world.m4(base + 'init-stream0.m4s')
        origin_before = len(world.origin_requests())
        # the Origin publishes a new version of the Media Entry Point; the Media AS keeps serving the cached one until it is purged
        new = old.rstrip() + b'\n<!-- a new version published after the first request -->\n'
        with open(manifest_path, 'wb') as handle:
            handle.write(new)
        before = world.m4(entry_url)
        run.check('p.cached', 'the Media AS serves the cached version of the Media Entry Point (the old bytes) and does not ask the Origin again before the purge',
                  before.status == 200 and before.resp_body == old and len(world.origin_requests()) == origin_before, before.describe() + ' origin requests %d, was %d' % (len(world.origin_requests()), origin_before))

        world.warm_m3()
        m3_start = mark = len(world.m3_calls())
        pattern = r'.*%s' % re.escape(ENTRY)
        purged = cli('purge the entry point', 'hosting', 'purge', world.m1_address, session, pattern)
        run.equal('p.exit', 'the Provider purges the media resources that match a regular expression', 0, purged.code)
        post = purged.last
        run.check('p.request', 'the purge is an HTTP POST to the purge sub-resource of the Content Hosting Configuration, with the body encoded as application/x-www-form-urlencoded: the key pattern and the regular expression as the value',
                  post.method == 'POST' and post.path.endswith('/provisioning-sessions/%s/content-hosting-configuration/purge' % session)
                  and post.req_headers.get('content-type', '').startswith('application/x-www-form-urlencoded')
                  and urllib.parse.parse_qs(post.req_body.decode()) == {'pattern': [pattern]}, '%s %s %s' % (post.describe(), post.req_headers.get('content-type'), post.req_body))
        count = None
        try:
            count = post.json() if post.resp_body else None
        except ValueError:
            pass
        run.check('p.status', 'some cache entries were purged: 200 (OK) with the total number of cache entries purged as the body',
                  post.status == 200 and isinstance(count, int) and not isinstance(count, bool) and count >= 1, '%s body %r' % (post.describe(), post.text[:60]))
        calls = world.wait_m3(lambda found: any(c.method == 'POST' and m3_path(c).endswith('/purge') for c in found[mark:]))[mark:]
        trace = [(c.method, m3_path(c), c.status) for c in calls]
        at_as = [c for c in calls if c.method == 'POST' and m3_path(c) == '/content-hosting-configurations/%s/purge' % chc_id]
        run.check('p.as.request', 'the Media AF asks the Media AS to purge with HTTP POST at the Content Hosting Configuration, the body one key-value pair (pattern and the regular expression) encoded as application/x-www-form-urlencoded',
                  len(at_as) == 1 and at_as[0].req_headers.get('content-type', '').startswith('application/x-www-form-urlencoded')
                  and urllib.parse.parse_qs(at_as[0].req_body.decode()) == {'pattern': [pattern]}, str(trace))
        as_count = None
        if at_as and at_as[0].resp_body:
            try:
                as_count = json.loads(at_as[0].resp_body.decode())
            except ValueError:
                pass
        run.check('p.as.status', 'the Media AS answers 200 (OK) with the total number of cache entries purged encoded as a positive JSON integer',
                  bool(at_as) and at_as[0].status == 200 and isinstance(as_count, int) and as_count >= 1, str([(c.status, c.resp_body) for c in at_as]))
        run.check('p.count', 'the number that the Media AF reports to the Provider is the number of cache entries that the Media AS purged', count is not None and count == as_count, 'M1 %r, M3 %r' % (count, as_count))

        # the next request for the purged resource fetches the current version from the Origin
        after = world.m4(entry_url)
        fetched = world.origin_requests()[origin_before:]
        run.check('p.refetch', 'a request at M4 for a purged media resource triggers the fetching of the current version from the Origin at M2: the new bytes, and one request at the Origin',
                  after.status == 200 and after.resp_body == new and [f[:2] for f in fetched] == [('GET', '/chan/' + ENTRY)], '%s, %d bytes (new %d, old %d), origin %s' % (after.describe(), len(after.resp_body), len(new), len(old), fetched))
        again = world.m4(entry_url)
        run.check('p.recached', 'the current version is cached again: the next request is answered with the same bytes without a request at the Origin',
                  again.resp_body == new and len(world.origin_requests()) == origin_before + 1, 'origin requests %d' % len(world.origin_requests()))
        elsewhere = world.m4(base + 'init-stream0.m4s')
        run.check('p.others-kept', 'media resources that the regular expression does not match are not purged: an object fetched before is still served from the cache',
                  elsewhere.status == 200 and len(world.origin_requests()) == origin_before + 1, 'origin requests %d' % len(world.origin_requests()))

        # nothing matches: 204 with an empty body
        mark = len(world.m3_calls())
        none = cli('purge, nothing matches', 'hosting', 'purge', world.m1_address, session, '^/no/such/object$')
        run.check('p.none', 'no cache entries were purged because none matched the regular expression: 204 (No Content) with an empty body',
                  none.last.status == 204 and none.last.resp_body == b'', none.last.describe() + ' ' + none.last.text[:80])
        none_at_as = [c for c in world.wait_m3(lambda found: any(c.method == 'POST' and m3_path(c).endswith('/purge') for c in found[mark:]))[mark:] if c.method == 'POST' and m3_path(c).endswith('/purge')]
        run.check('p.as.none', 'the Media AS answers 204 (No Content) with an empty response body when no cache entries matched',
                  len(none_at_as) == 1 and none_at_as[0].status == 204 and none_at_as[0].resp_body == b'', str([(c.status, c.resp_body) for c in none_at_as]))

        # a syntactically malformed regular expression and a malformed body: 400
        bad = cli('purge, malformed regular expression', 'hosting', 'purge', world.m1_address, session, '(unclosed')
        problem('p.bad-regex', 'a regular expression that is syntactically malformed is answered with 400 (Bad Request) and an error message body of type ProblemDetails', bad.last, 400)
        raw = world.m1_raw('purge, body without the key pattern', 'POST', '/provisioning-sessions/%s/content-hosting-configuration/purge' % session,
                           {'Content-Type': 'application/x-www-form-urlencoded'}, b'regex=.*')
        problem('p.bad-body', 'a request message body that is malformed (no key pattern) is answered with 400 (Bad Request) and an error message body of type ProblemDetails', raw, 400)
        conformance('Purge', purged.exchanges + none.exchanges + bad.exchanges + [raw] + world.m3_calls()[m3_start:], 'p.openapi')

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('errors-m1', 'The Media AF refuses what the clauses of M1 say it must refuse, with the status code and an error body of type ProblemDetails',
              '5.2.2.3, 5.2.2.5, 5.2.4.4, 5.2.4.6, 5.2.4.7, 5.2.8.2, 5.2.8.4, 7.1.7 of TS 26.510', requires=['purge'])
    def step_errors_m1(run):
        from cryptography import x509
        from cryptography.hazmat.primitives import serialization
        session = state['session']
        certificate = state['certificate']
        sessions = '/provisioning-sessions'
        unknown = str(uuid.uuid4())
        json_type = {'Content-Type': 'application/json'}
        exchanges = []

        def raw(label, method, path, body=None, headers=None):
            found = world.m1_raw(label, method, path, headers if headers is not None else json_type, body, negative=True)
            exchanges.append(found)
            return found

        unknown_session = raw('retrieve a Provisioning Session that does not exist', 'GET', '%s/%s' % (sessions, unknown))
        problem('n1.unknown', 'a request that cites the identifier of a Provisioning Session that does not exist is answered with 404 (Not Found) and an error message body of type ProblemDetails', unknown_session, 404)
        bad_json = raw('create a Provisioning Session with a body that is not JSON', 'POST', sessions, b'{"provisioningSessionType": ')
        problem('n1.bad-json', 'a request message body that is not well-formed JSON is answered with 400 (Bad Request) and an error message body of type ProblemDetails', bad_json, 400)
        bad_type = raw('create a Provisioning Session with the wrong media type', 'POST', sessions, b'provisioningSessionType=MS_DOWNLINK', {'Content-Type': 'text/plain'})
        problem('n1.media-type', 'a request message body with a media type that the operation does not accept is answered with 415 (Unsupported Media Type) and an error message body of type ProblemDetails', bad_type, 415)
        for method in ('PUT', 'PATCH'):
            refused = raw('%s on a Provisioning Session' % method, method, '%s/%s' % (sessions, session), json.dumps({'appId': 'other.app'}).encode())
            problem('n1.update-session.%s' % method.lower(), 'the update operation is not permitted for a Provisioning Session: an attempt with HTTP %s is answered with 405 (Method Not Allowed) and an error message body of type ProblemDetails' % method, refused, 405)
        duplicate = cli('create a second Provisioning Session with the same external service identifier', 'provisioning', 'create', world.m1_address, ORG, 'other.app')
        listed = cli('list the sessions', 'provisioning', 'list', world.m1_address)
        run.check('n1.duplicate', 'the external service identifier is associated with exactly one Provisioning Session: a second Provisioning Session with the same identifier is refused (4xx with ProblemDetails) and none is created',
                  400 <= duplicate.last.status < 500 and duplicate.last.content_type == 'application/problem+json' and listed.out.split().count(session) == 1 and len(listed.out.split()) == 1,
                  '%s %s; sessions %s' % (duplicate.last.describe(), duplicate.last.text[:120], listed.out.split()))

        # at most one Content Hosting Configuration for a Provisioning Session
        before = cli('retrieve the Content Hosting Configuration', 'hosting', 'show', world.m1_address, session)
        second = cli('create a second Content Hosting Configuration', 'hosting', 'create', world.m1_address, session, hosting_file('hosting-second.json'))
        after = cli('retrieve the Content Hosting Configuration again', 'hosting', 'show', world.m1_address, session)
        run.check('n1.second-chc', 'there is at most one Content Hosting Configuration at a time for a Provisioning Session: a second creation is refused (4xx with ProblemDetails) and the first is unchanged',
                  400 <= second.last.status < 500 and second.last.content_type == 'application/problem+json' and before.last.json() == after.last.json(),
                  '%s %s' % (second.last.describe(), second.last.text[:120]))

        # a replacement that refers to a resource that is not valid, or changes a read-only property
        current = before.last.json()
        invalid = json.loads(json.dumps(current))
        invalid['distributionConfigurations'][1]['certificateId'] = unknown
        bad_ref = cli('replace with a certificate that does not exist', 'hosting', 'update', world.m1_address, session, write_json('hosting-bad-reference.json', invalid))
        problem('n1.update-invalid-reference', 'a replacement that refers to a Server Certificate that does not exist fails with 400 (Bad Request) and an error message body of type ProblemDetails', bad_ref.last, 400)
        changed = json.loads(json.dumps(current))
        changed['distributionConfigurations'][0]['canonicalDomainName'] = 'other.example.ms.as.3gppservices.org'
        read_only = cli('replace with another canonical domain name', 'hosting', 'update', world.m1_address, session, write_json('hosting-read-only.json', changed))
        problem('n1.update-read-only', 'an attempt to modify a read-only property (the canonical domain name of a distribution configuration) is rejected with 403 (Forbidden) and an error message body of type ProblemDetails', read_only.last, 403)
        unchanged = cli('retrieve after the refused replacements', 'hosting', 'show', world.m1_address, session)
        run.check('n1.update-unchanged', 'after a refused replacement the Content Hosting Configuration remains in the state immediately prior to the update operation',
                  unchanged.last.json() == current, unchanged.last.text[:160])

        # Server Certificates: upload that does not belong, update, destroy while referenced, destroy before upload
        reserved = cli('reserve a second Server Certificate', 'certificates', 'create', world.m1_address, session, '--csr')
        second_id = reserved.last.location_id()
        signed_pem = os.path.join(work, 'server.pem')
        mismatch = cli('upload a certificate that does not correspond to the request', 'certificates', 'upload', world.m1_address, session, second_id, signed_pem)
        run.equal('n1.cert-mismatch', 'an X.509 certificate that does not correspond to the Certificate Signing Request issued for the resource is refused with 403 (Forbidden)', 403, mismatch.last.status)
        not_reserved = cli('upload to a Server Certificate that was never reserved', 'certificates', 'upload', world.m1_address, session, unknown, signed_pem)
        run.equal('n1.cert-unreserved', 'an upload to a Server Certificate resource URL that has not been reserved elicits 404 (Not Found)', 404, not_reserved.last.status)
        updated = cli('upload again to an uploaded Server Certificate', 'certificates', 'upload', world.m1_address, session, certificate, signed_pem)
        problem('n1.cert-update', 'the update operation is not permitted for a Server Certificate: an attempt with HTTP PUT is answered with 405 (Method Not Allowed) and an error message body of type ProblemDetails', updated.last, 405)
        referenced = cli('destroy the Server Certificate that a configuration refers to', 'certificates', 'delete', world.m1_address, session, certificate)
        problem('n1.cert-referenced', 'an attempt to destroy a Server Certificate that is referenced by a Content Hosting Configuration is answered with 409 (Conflict) and an error message body of type ProblemDetails', referenced.last, 409)
        still = cli('retrieve the referenced Server Certificate', 'certificates', 'show', world.m1_address, session, certificate)
        run.check('n1.cert-kept', 'the Server Certificate that is referenced remains valid after the refused destruction', still.last.status == 200 and b'BEGIN CERTIFICATE' in still.last.resp_body, still.last.describe())
        discarded = cli('destroy the reserved Server Certificate that was never uploaded', 'certificates', 'delete', world.m1_address, session, second_id)
        run.check('n1.cert-reserved', 'destroying a Server Certificate that has been reserved but never uploaded elicits 200 (OK) with an empty message body',
                  discarded.last.status == 200 and discarded.last.resp_body == b'', '%s, %d bytes' % (discarded.last.describe(), len(discarded.last.resp_body)))
        gone = cli('retrieve the destroyed Server Certificate', 'certificates', 'show', world.m1_address, session, second_id)
        problem('n1.cert-gone', 'an operation that cites the identifier of a destroyed Server Certificate results in 410 (Gone) or else 404 (Not Found) and an error message body of type ProblemDetails', gone.last, gone.last.status if gone.last.status in (404, 410) else 410)
        conformance('Errors at M1', exchanges + duplicate.exchanges + listed.exchanges + before.exchanges + second.exchanges + after.exchanges + bad_ref.exchanges + read_only.exchanges
                    + unchanged.exchanges + reserved.exchanges + mismatch.exchanges + not_reserved.exchanges + updated.exchanges + referenced.exchanges + still.exchanges
                    + discarded.exchanges + gone.exchanges, 'n1.openapi')

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('errors-m3', 'The Media AS refuses what the clauses of M3 say it must refuse, with the status code and a ProblemDetails document',
              '4.5.2.3 to 4.5.2.6, 4.5.4.2 to 4.5.4.9 of TS 26.512', requires=['purge'])
    def step_errors_m3(run):
        chc_id = state['chc_id']
        chc_path = '/content-hosting-configurations/' + chc_id
        calls = world.m3_calls()
        first_certificate = next(c for c in calls if c.method == 'POST' and m3_path(c).startswith('/certificates/'))
        certificate_path = m3_path(first_certificate)
        bundle = first_certificate.req_body
        document = state['m3_document']
        unknown = str(uuid.uuid4())
        sent = []

        def direct(label: str, method: str, path: str, body: Optional[bytes] = None, content_type: Optional[str] = 'application/json'):
            exchange = world.http(label, method, 'http://%s:%d%s%s' % (stack_as_host(), stack_as_m3_port(), M3_ROOT, path),
                                  {'Content-Type': content_type} if content_type and body is not None else {}, body, actor='as-state')
            sent.append(exchange)
            return exchange

        # Content Hosting Configurations
        absent = direct('AS: state of a configuration that never existed', 'GET', '/content-hosting-configurations/%s/active' % unknown)
        problem('n3.chc.unknown', 'a request that cites a Content Hosting Configuration that has never existed is answered with 404 (Not Found) and a ProblemDetails document', absent, 404)
        retrieve = direct('AS: retrieve an individual configuration', 'GET', chc_path)
        run.check('n3.chc.retrieve', 'retrieval of an individual Content Hosting Configuration resource is not permitted at reference point M3: the request is refused (4xx)',
                  400 <= retrieve.status < 500 and retrieve.resp_body.find(b'distributionConfigurations') < 0, retrieve.describe() + ' ' + retrieve.text[:120])
        duplicate = direct('AS: create a configuration that exists', 'POST', chc_path, json.dumps(document).encode())
        problem('n3.chc.duplicate', 'if a Content Hosting Configuration resource already exists at the request URL the Media AS answers 409 (Conflict) with a ProblemDetails document', duplicate, 409)
        invalid = json.loads(json.dumps(document))
        invalid['distributionConfigurations'][-1]['certificateId'] = unknown
        bad_reference = direct('AS: create a configuration that refers to a certificate that does not exist', 'POST', '/content-hosting-configurations/' + unknown, json.dumps(invalid).encode())
        problem('n3.chc.bad-reference', 'if a resource referenced by the supplied Content Hosting Configuration is invalid the create operation fails with 400 (Bad Request) and a ProblemDetails document', bad_reference, 400)
        uncreated = direct('AS: state of the configuration that failed to be created', 'GET', '/content-hosting-configurations/%s/active' % unknown)
        run.check('n3.chc.uncreated', 'after the failed creation the Content Hosting Configuration resource remains in an uncreated state: it is not known to the Media AS',
                  uncreated.status == 404, uncreated.describe())
        replace_unknown = direct('AS: replace a configuration that never existed', 'PUT', '/content-hosting-configurations/' + unknown, json.dumps(document).encode())
        problem('n3.chc.put-unknown', 'a replacement of a Content Hosting Configuration that does not exist is answered with 404 (Not Found) and a ProblemDetails document', replace_unknown, 404)
        replace_invalid = direct('AS: replace with a certificate that does not exist', 'PUT', chc_path, json.dumps(invalid).encode())
        problem('n3.chc.put-bad-reference', 'a replacement that refers to a resource that is invalid fails with 400 (Bad Request) and a ProblemDetails document', replace_invalid, 400)
        identical = direct('AS: replace with the representation that the Media AF sent', 'PUT', chc_path, json.dumps(document).encode())
        still = direct('AS: state after the failed replacement', 'GET', chc_path + '/active')
        run.check('n3.chc.put-unchanged', 'after the failed replacement the target resource remains in the state immediately prior to the update operation: still active',
                  still.status == 200 and still.json() is True, still.describe() + ' ' + still.text)
        delete_unknown = direct('AS: destroy a configuration that never existed', 'DELETE', '/content-hosting-configurations/' + unknown, None)
        problem('n3.chc.delete-unknown', 'the destruction of a Content Hosting Configuration that has never existed is answered with 404 (Not Found) and a ProblemDetails document', delete_unknown, 404)
        purge_unknown = direct('AS: purge a configuration that never existed', 'POST', '/content-hosting-configurations/%s/purge' % unknown, b'pattern=.*', 'application/x-www-form-urlencoded')
        problem('n3.chc.purge-unknown', 'a purge for a Content Hosting Configuration that does not exist is answered with 404 (Not Found) and a ProblemDetails document', purge_unknown, 404)
        purge_regex = direct('AS: purge with a malformed regular expression', 'POST', chc_path + '/purge', b'pattern=%28unclosed', 'application/x-www-form-urlencoded')
        problem('n3.chc.purge-regex', 'a purge request whose regular expression is syntactically malformed is answered with 400 (Bad Request) and a ProblemDetails document', purge_regex, 400)
        purge_body = direct('AS: purge with a malformed body', 'POST', chc_path + '/purge', b'regex=.*', 'application/x-www-form-urlencoded')
        problem('n3.chc.purge-body', 'a purge request whose message body is malformed (no key pattern) is answered with 400 (Bad Request) and a ProblemDetails document', purge_body, 400)
        activate_unknown = direct('AS: activate a configuration that never existed', 'POST', '/content-hosting-configurations/%s/active' % unknown, b'true')
        problem('n3.chc.activate-unknown', 'the activation of a Content Hosting Configuration that does not exist is answered with 404 (Not Found) and a ProblemDetails document', activate_unknown, 404)

        # Server Certificates
        retrieve_certificate = direct('AS: retrieve an individual Server Certificate', 'GET', certificate_path)
        run.check('n3.cert.retrieve', 'retrieval of an individual Server Certificate resource from the Media AS is not permitted at reference point M3: the request is refused (4xx) and no private key is returned',
                  400 <= retrieve_certificate.status < 500 and b'PRIVATE KEY' not in retrieve_certificate.resp_body, retrieve_certificate.describe())
        duplicate_certificate = direct('AS: create a Server Certificate that exists', 'POST', certificate_path, bundle, 'application/x-pem-file')
        problem('n3.cert.duplicate', 'if a Server Certificate resource already exists at the request URL the Media AS answers 409 (Conflict) with a ProblemDetails document', duplicate_certificate, 409)
        replace_certificate = direct('AS: replace a Server Certificate that never existed', 'PUT', '/certificates/' + unknown, bundle, 'application/x-pem-file')
        problem('n3.cert.put-unknown', 'a replacement of a Server Certificate that does not exist is answered with 404 (Not Found) and a ProblemDetails document', replace_certificate, 404)
        delete_referenced = direct('AS: destroy the Server Certificate that a configuration refers to', 'DELETE', certificate_path, None)
        problem('n3.cert.referenced', 'if the Server Certificate is still referenced by a Content Hosting Configuration the Media AS answers 409 (Conflict) with a ProblemDetails document', delete_referenced, 409)
        certificates = direct('AS: enumerate the Server Certificates', 'GET', '/certificates')
        run.check('n3.cert.referenced-kept', 'the Server Certificate that is referenced remains in the collection after the refused destruction',
                  certificates.status == 200 and certificate_path[len('/certificates/'):] in certificates.json(), certificates.text[:160])
        delete_certificate_unknown = direct('AS: destroy a Server Certificate that never existed', 'DELETE', '/certificates/' + unknown, None)
        problem('n3.cert.delete-unknown', 'if no Server Certificate resource has ever existed at the request URL the destruction is answered with 404 (Not Found) and a ProblemDetails document', delete_certificate_unknown, 404)
        scratch = '/certificates/' + str(uuid.uuid4())
        made = direct('AS: create a Server Certificate', 'POST', scratch, bundle, 'application/x-pem-file')
        run.check('n3.cert.scratch', 'a Server Certificate that nothing refers to is created with 201 (Created) and an empty body, and destroyed with 204 (No Content) and an empty body',
                  made.status == 201 and made.resp_body == b'', made.describe())
        removed = direct('AS: destroy it', 'DELETE', scratch, None)
        run.check('n3.cert.scratch-destroy', 'the destruction of a Server Certificate that nothing refers to returns 204 (No Content) with an empty response body',
                  removed.status == 204 and removed.resp_body == b'', removed.describe())
        again = direct('AS: destroy it again', 'DELETE', scratch, None)
        problem('n3.cert.delete-gone', 'the destruction of a Server Certificate that was destroyed is answered with 410 (Gone) and a ProblemDetails document', again, 410)
        recreated = direct('AS: recreate it', 'POST', scratch, bundle, 'application/x-pem-file')
        problem('n3.cert.recreate-gone', 'an attempt to recreate a Server Certificate with the resource identifier of a destroyed one fails: 410 (Gone) and a ProblemDetails document', recreated, 410)
        replaced = direct('AS: replace it', 'PUT', scratch, bundle, 'application/x-pem-file')
        problem('n3.cert.put-gone', 'a replacement of a Server Certificate that was destroyed is answered with 410 (Gone) and a ProblemDetails document', replaced, 410)
        conformance('Errors at M3', sent, 'n3.openapi')

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('m3-idle', 'The Provider purges after the Media AS has closed the idle M3 connection: the Media AF has the purge executed at once and answers',
              '5.2.8.6 of TS 26.510; 4.5.4.9 of TS 26.512', requires=['purge'])
    def step_m3_idle(run):
        session = state['session']
        chc_id = state['chc_id']
        world.warm_m3()
        closed = world.wait_m3_closed(25)
        journal = [what for _, _, what in world.chain.tap.journal[-3:]]
        run.check('i.closed', 'the Media AS closes the M3 connection of the Media AF when it has been idle (its keep-alive time-out): the situation of every operation of the Provider that follows a pause',
                  closed, 'the recorder saw: %s' % journal)
        mark = len(world.m3_calls())
        started = time.time()
        purged = cli('purge after the idle time-out of the M3 connection', 'hosting', 'purge', world.m1_address, session, '^/after-idle$')
        taken = time.time() - started
        at_as = world.wait_m3(lambda found: any(c.method == 'POST' and m3_path(c).endswith('/purge') for c in found[mark:]), 15)[mark:]
        answered = [c for c in at_as if c.method == 'POST' and m3_path(c) == '/content-hosting-configurations/%s/purge' % chc_id]
        run.check('i.answer', 'a purge request that matches no cache entry is answered 204 (No Content) with an empty body, also when the Media AS had closed the idle M3 connection',
                  purged.last.status == 204 and purged.last.resp_body == b'', '%s after %.1f s: %s' % (purged.last.describe(), taken, purged.last.text[:200].replace('\n', ' ')))
        run.check('i.prompt', 'the Media AF has the purge executed at once: the answer reaches the Provider within 3 s of its request and the Media AS has been asked (and answered 204)',
                  taken < 3.0 and len(answered) == 1 and answered[0].status == 204, 'answer after %.1f s; M3 calls %s' % (taken, [(c.method, m3_path(c), c.status) for c in at_as]))
        if not (purged.last.status == 204 and taken < 3.0):
            run.defect('i.answer', '5.2.8.6 of TS 26.510', 'after the Media AS closed the idle M3 connection (recorder journal: %s) the Media AF wrote to it, got a broken pipe, '
                       'retried after its retry interval and answered the Provider %d after %.1f s' % (journal, purged.last.status, taken))
        conformance('Purge after idle', purged.exchanges + at_as, 'i.openapi')

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('destroy-hosting', 'The Provider destroys the Content Hosting Configuration: the Media AF removes it from the Media AS, which no longer serves the content',
              '5.2.8.5 of TS 26.510; 4.5.4.3, 4.5.4.6 and 6.0.2.2 of TS 26.512', requires=['purge'])
    def step_destroy_hosting(run):
        session = state['session']
        chc_id = state['chc_id']
        chc_path = '/content-hosting-configurations/' + chc_id
        base = state['main_base']
        entry_url = base + ENTRY
        certificate = state['certificate']
        serving = world.m4(entry_url)
        run.equal('d.before', 'before the destruction the Media AS serves the Media Entry Point', 200, serving.status)

        mark = len(world.m3_calls())
        destroyed = cli('destroy the Content Hosting Configuration', 'hosting', 'delete', world.m1_address, session)
        run.equal('d.exit', 'the Provider destroys the Content Hosting Configuration', 0, destroyed.code)
        delete = destroyed.last
        run.check('d.request', 'the destruction is an HTTP DELETE citing the well-known sub-resource of the Provisioning Session in the request URL',
                  delete.method == 'DELETE' and delete.path == '%s/provisioning-sessions/%s/content-hosting-configuration' % (M1_ROOT, session), delete.describe())
        if delete.status == 200:
            world.spec_issues['chc-destroy-status'] = ('TS26510_Maf_Provisioning_ContentHosting.yaml lists 204 (and errors) but no 200 for the destruction of a Content Hosting Configuration, while clause 5.2.8.5 of TS 26.510 '
                                                         'says that the Media AF returns a 200 (OK) response message with an empty message body. The Media AF follows the clause.')
        run.check('d.status', 'on success the Media AF returns 200 (OK) with an empty message body', delete.status == 200 and delete.resp_body == b'', '%s, %d bytes' % (delete.describe(), len(delete.resp_body)))

        calls = world.wait_m3(lambda found: any(c.method == 'DELETE' and m3_path(c) == chc_path for c in found[mark:]))[mark:]
        trace = [(c.method, m3_path(c), c.status) for c in calls]
        deletes = [c for c in calls if c.method == 'DELETE' and m3_path(c) == chc_path]
        run.check('d.as.delete', 'the Media AF destroys the resource at the Media AS with HTTP DELETE at the request URL of the resource and an empty request body; the Media AS answers 204 (No Content) with an empty response body',
                  len(deletes) == 1 and deletes[0].req_body == b'' and deletes[0].status == 204 and deletes[0].resp_body == b'', str(trace))
        purges = [i for i, c in enumerate(calls) if c.method == 'POST' and m3_path(c) == chc_path + '/purge']
        delete_index = calls.index(deletes[0]) if deletes else -1
        run.check('d.as.purge', 'the Media AF purges the cached content in the Media AS: the cache of the configuration is purged before the configuration is removed',
                  bool(purges) and purges[0] < delete_index, str(trace))
        run.check('d.as.cert-kept', 'the Server Certificate stays at the Media AS: only the Content Hosting Configuration is removed',
                  not [c for c in calls if c.method == 'DELETE' and m3_path(c).startswith('/certificates/')], str(trace))

        # at the Media AS: not known any more
        listed = world.m3_get('AS: enumerate after the destruction', '/content-hosting-configurations')
        run.check('d.as.enumerate', 'the Content Hosting Configuration is no longer in the collection of the Media AS', listed.status == 200 and chc_id not in listed.json(), listed.text[:160])
        gone = world.m3_get('AS: state of the destroyed configuration', chc_path + '/active')
        problem('d.as.gone', 'a request for a Content Hosting Configuration that was destroyed is answered by the Media AS with 410 (Gone) and a ProblemDetails document', gone, 410)
        recreate = world.http('AS: recreate the destroyed configuration', 'POST', 'http://%s:%d%s%s' % (stack_as_host(), stack_as_m3_port(), M3_ROOT, chc_path),
                              {'Content-Type': 'application/json'}, json.dumps(state['m3_document']).encode(), actor='as-state')
        problem('d.as.recreate', 'an attempt to recreate a Content Hosting Configuration with the resource identifier of a destroyed one fails: 410 (Gone) and a ProblemDetails document', recreate, 410)
        replace = world.http('AS: replace the destroyed configuration', 'PUT', 'http://%s:%d%s%s' % (stack_as_host(), stack_as_m3_port(), M3_ROOT, chc_path),
                             {'Content-Type': 'application/json'}, json.dumps(state['m3_document']).encode(), actor='as-state')
        problem('d.as.put-gone', 'a replacement of a Content Hosting Configuration that was destroyed is answered with 410 (Gone) and a ProblemDetails document', replace, 410)
        purge = world.http('AS: purge the destroyed configuration', 'POST', 'http://%s:%d%s%s/purge' % (stack_as_host(), stack_as_m3_port(), M3_ROOT, chc_path),
                           {'Content-Type': 'application/x-www-form-urlencoded'}, b'pattern=.*', actor='as-state')
        problem('d.as.purge-gone', 'a purge for a Content Hosting Configuration that was destroyed is answered with 410 (Gone) and a ProblemDetails document', purge, 410)

        # at M4: the distribution is not served any more
        after = world.m4(entry_url)
        run.check('d.m4', 'the Media AS does not serve the Media Entry Point of the destroyed Content Hosting Configuration any more (the content distribution is terminated)',
                  after.status != 200 and b'<MPD' not in after.resp_body, '%s, %d bytes' % (after.describe(), len(after.resp_body)))
        secure = world.m4(state['secure_base'] + ENTRY, extra=['--cacert', os.path.join(work, 'ca.pem')])
        run.check('d.m4-secure', 'the distribution that was served over TLS is not served any more either', secure.status != 200 and b'<MPD' not in secure.resp_body, secure.describe())

        # at M1: the resource is gone, the rest of the Provisioning Session is intact
        shown = cli('retrieve the destroyed configuration', 'hosting', 'show', world.m1_address, session)
        problem('d.m1.gone', 'a request for the destroyed Content Hosting Configuration is answered with an error and an error message body of type ProblemDetails (404 or 410)',
                shown.last, shown.last.status if shown.last.status in (404, 410) else 410)
        session_now = cli('retrieve the session', 'provisioning', 'show', world.m1_address, session)
        run.check('d.m1.session', 'the Provisioning Session and its Server Certificate remain after the destruction of the Content Hosting Configuration',
                  session_now.last.status == 200 and certificate in (session_now.last.json().get('serverCertificateIds') or []), session_now.last.text[:200])
        conformance('Destroy', destroyed.exchanges + shown.exchanges + session_now.exchanges + calls + [listed, gone, recreate, replace, purge], 'd.openapi')

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('destroy-session', 'The Provider destroys the Provisioning Session: nothing of it is left in the Media AF or the Media AS',
              '5.2.2.6, 5.2.4.7 of TS 26.510; 4.5.2.6 of TS 26.512', requires=['destroy-hosting'])
    def step_destroy_session(run):
        session = state['session']
        certificate = state['certificate']
        identifier = '%s:%s' % (session, certificate)
        before = world.m3_get('AS: the Server Certificates before', '/certificates')
        held_before = identifier in before.json()
        files_before = world.as_certificate_files()
        listed = cli('list the sessions', 'provisioning', 'list', world.m1_address)
        run.check('s.before', 'before the destruction the Provisioning Session is listed by the Media AF and its Server Certificate is held by the Media AS',
                  session in listed.out.split() and held_before and bool(files_before), 'sessions %s, certificates at the AS %s, files %d' % (listed.out.split(), before.text[:100], len(files_before)))

        mark = len(world.m3_calls())
        destroyed = cli('destroy the Provisioning Session', 'provisioning', 'delete', world.m1_address, session)
        run.equal('s.exit', 'the Provider destroys the Provisioning Session', 0, destroyed.code)
        delete = destroyed.last
        run.check('s.request', 'the destruction is an HTTP DELETE citing the resource identifier of the target Provisioning Session in the request URL',
                  delete.method == 'DELETE' and delete.path == '%s/provisioning-sessions/%s' % (M1_ROOT, session), delete.describe())
        run.check('s.status', 'if the target Provisioning Session exists the Media AF returns 204 (No Content) with an empty message body', delete.status == 204 and delete.resp_body == b'',
                  '%s, %d bytes' % (delete.describe(), len(delete.resp_body)))
        calls = world.wait_m3(lambda found: any(c.method == 'DELETE' and m3_path(c) == '/certificates/' + identifier for c in found[mark:]))[mark:]
        trace = [(c.method, m3_path(c), c.status) for c in calls]
        run.check('s.as.certificate', 'the Media AF releases the resources of the Provisioning Session in the Media AS: it destroys the Server Certificate there with HTTP DELETE; the Media AS answers 204 (No Content) with an empty body',
                  [(c.status, c.resp_body) for c in calls if c.method == 'DELETE' and m3_path(c) == '/certificates/' + identifier] == [(204, b'')], str(trace))
        after = world.m3_get('AS: the Server Certificates after', '/certificates')
        run.check('s.as.empty', 'the Media AS holds no Server Certificate and no Content Hosting Configuration of the Provisioning Session any more',
                  after.status == 200 and identifier not in after.json() and world.m3_get('AS: the Content Hosting Configurations after', '/content-hosting-configurations').json() == [], after.text[:160])
        run.check('s.as.files', 'the private key and the certificate are no longer kept by the Media AS', world.as_certificate_files() == [], str(world.as_certificate_files()))
        run.check('s.as.cache', 'the cached content of the Provisioning Session is purged from the Media AS', not [f for base, _, files in os.walk(os.path.join(chain.as_root, 'cache')) for f in files],
                  str([f for base, _, files in os.walk(os.path.join(chain.as_root, 'cache')) for f in files][:5]))
        tls = world.m4(state['secure_base'] + ENTRY, extra=['--cacert', os.path.join(work, 'ca.pem')])
        run.check('s.m4', 'the Media AS serves nothing of the Provisioning Session at M4 any more', tls.status != 200 and world.m4(state['main_base'] + ENTRY).status != 200, tls.describe())

        # the Media AF: gone for every operation that cites it (410 should, else 404)
        again = cli('destroy the Provisioning Session again', 'provisioning', 'delete', world.m1_address, session)
        shown = cli('retrieve the destroyed Provisioning Session', 'provisioning', 'show', world.m1_address, session)
        hosting = cli('retrieve the Content Hosting Configuration of the destroyed session', 'hosting', 'show', world.m1_address, session)
        shown_certificate = cli('retrieve the Server Certificate of the destroyed session', 'certificates', 'show', world.m1_address, session, certificate)
        for key, what, result in (('s.gone.again', 'a second destruction', again), ('s.gone.session', 'the retrieval of the Provisioning Session', shown),
                                  ('s.gone.hosting', 'the retrieval of its Content Hosting Configuration', hosting), ('s.gone.certificate', 'the retrieval of its Server Certificate', shown_certificate)):
            problem(key, 'an operation that cites the identifier of a destroyed Provisioning Session (%s) results in 410 (Gone) or else 404 (Not Found) and an error message body of type ProblemDetails' % what,
                    result.last, result.last.status if result.last.status in (404, 410) else 410)
        last = cli('list the sessions after the destruction', 'provisioning', 'list', world.m1_address)
        run.check('s.list', 'the Media AF lists no Provisioning Session any more', session not in last.out.split() and last.last.status == 200 and last.last.json() == [], last.last.text[:120])
        conformance('Destroy Provisioning Session', destroyed.exchanges + again.exchanges + shown.exchanges + hosting.exchanges + shown_certificate.exchanges + last.exchanges + [before, after] + calls, 's.openapi')
