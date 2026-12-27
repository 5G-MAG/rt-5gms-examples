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


def stack_as_https_port():
    import stack
    return stack.AS_HTTPS_PORT


def build(run, world):
    from observe import M1_ROOT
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
        calls = world.m3_calls()
        trace = [(c.method, c.path[len('/3gpp-mas-configuration/v1'):], c.status) for c in calls]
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
