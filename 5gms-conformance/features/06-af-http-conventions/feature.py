# License: 5G-MAG Public License (v1.0)
# Author: Jordi J. Gimenez (5G-MAG)
# Copyright: (C) 2026 5G-MAG Association
"""Feature 6, the HTTP conventions of the Media AF as a client sees them (M1, M5 and M3d, HTTP/1.1 and HTTP/2), the HTTP version that the Media AF uses at M3, and the way
the Media AF configures the Media AS over M3d.

The Media Application Provider (the m1-client command line) provisions a Server Certificate, a Content Hosting Configuration with caching, URL signature and a
Server Certificate reference, and a Consumption Reporting Configuration. Plain curl then reads the Media AF over cleartext HTTP/1.1 and HTTP/2 with prior knowledge at M1,
at M5 and at M3d and looks at the headers of every answer; the passive recorder in front of the M3 port of the Media AS shows what the Media AF sends to the Media AS and with
which HTTP version. Everything runs against the real Provider, Media AF, Media AS and Origin (the same chain as feature 1); nothing is a stand-in.
"""
import base64
import datetime
import email.utils
import hashlib
import json
import os
import re
import subprocess
import time
from typing import Dict, List, Optional

TITLE = 'Feature 6: HTTP conventions of the Media AF (M1, M5, M3d), the HTTP version at M3, and the configuration of the Media AS over M3d'
SPECIFICATIONS = {'TS 26.510': 'V19.2.0 (clauses 7.1.1, 7.1.4.2 to 7.1.4.4, 5.2.8.2, 8.8.3.1)', 'TS 26.512': 'V19.3.0 (clauses 6.2.1.2, 6.2.3.3.1, 4.5.4, 7.6.4.2, 7.6.4.5)',
                  'TS 29.500': 'V19.7.1 (clause 5.2.2, HTTP standard headers)', 'TS 29.571': 'V19.8.0 (ProblemDetails, OpenAPI)'}
NOT_PROVEN = [
    'TLS 1.3 and the starting mechanism of HTTP/2 for https (ALPN, RFC 9113 clause 3.2) are run in feature 5; this feature runs the Media AF with cleartext HTTP, where the starting mechanism is the '
    'prior knowledge of RFC 9113 clause 3.3. The Upgrade mechanism of RFC 7540 clause 3.2 is not part of RFC 9113 and is not tested (curl --http2 is answered with HTTP/1.1).',
    'Content Preparation Templates are part of CMMF (excluded from this work): the part of the procedure of clause 4.3 of TS 26.501 that configures the Media AS with templates is not run.',
    'Geo-fencing: the Media AF passes the instruction to the Media AS and the Media AS refuses it for lack of the operator table of address ranges of this install; what the Media AS then does with '
    'a client address is not run (no client location in the namespace, see feature 4).',
    'HTTP/3 at M1, M3 and M5 is not demanded by clause 7.1.1 of TS 26.510. The HTTP version used by the Media AS as a client of M3d (the Media AS may use any supported version) is not run: the '
    'Media AS of this chain is not configured to call the Media AF.',
    'The Media Session Handler is not run: the client of M5 and M3d is curl. Which HTTP version the Media Session Handler of an Android device uses is not shown.',
    'Uplink, data collection, CMMF, RTC, eMBMS and 5MBS delivery are outside this feature.',
]

ORG = 'org.example.conventions'
ORG_GEO = 'org.example.conventions-geo'
ORG_MATCH = 'org.example.conventions-match'
APP_ID = 'conformance.conventions'
ENTRY = 'manifest.mpd'
ENTRY_TYPE = 'application/dash+xml'
SECRET = 'conformance-secret'
NAMES = {'tokenName': 'tok', 'tokenExpiryName': 'exp', 'passphraseName': 'pass', 'ipAddressName': 'ip'}
HTTP_DATE = re.compile(r'^(Mon|Tue|Wed|Thu|Fri|Sat|Sun), \d\d (Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec) \d{4} \d\d:\d\d:\d\d GMT$')
VERSIONS = {'h1': ('--http1.1', 'HTTP/1.1'), 'h2': ('--http2-prior-knowledge', 'HTTP/2')}


def base64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode()


def token_of(url: str, expiry) -> str:
    """the token of the URL signature of the Provider: SHA512(url&exp=expiry&pass=passphrase), base64url encoded"""
    return base64url(hashlib.sha512(('%s&%s=%s&%s=%s' % (url, NAMES['tokenExpiryName'], expiry, NAMES['passphraseName'], SECRET)).encode()).digest())


def build(run, world):
    import copy
    import stack
    from observe import M1_ROOT, M3_ROOT, M5_ROOT, M5_ADDRESS
    state: Dict[str, object] = {}
    chain = world.chain
    work = world.work
    m3d_address = '127.0.0.26'

    def cli(label, *arguments):
        return world.m1_cli(label, *arguments)

    def conformance(key_label: str, exchanges, key: str):
        problems = world.conformance_problems(exchanges)
        run.check(key, '%s: every request and response body conforms to the pinned OpenAPI files (%d exchanges)' % (key_label, len(exchanges)),
                  not problems, '; '.join(problems[:4]))

    def negatively(exchanges):
        """the exchanges of a request that is wrong on purpose: only the answer is validated against the OpenAPI files"""
        copies = []
        for exchange in exchanges:
            clone = copy.copy(exchange)
            clone.actor = 'provider-negative'
            copies.append(clone)
        return copies

    def m3_path(call) -> str:
        return call.path[len(M3_ROOT):] if call.path.startswith(M3_ROOT) else call.path

    def write_json(name: str, document) -> str:
        path = os.path.join(work, name)
        with open(path, 'w') as handle:
            json.dump(document, handle)
        return path

    def problem(key: str, label: str, exchange, status: int) -> bool:
        try:
            body = json.loads(exchange.resp_body.decode()) if exchange.resp_body else None
        except ValueError:
            body = None
        return run.check(key, label, exchange.status == status and exchange.content_type == 'application/problem+json' and isinstance(body, dict)
                         and body.get('status', status) == status, '%s, %s, %s' % (exchange.describe(), exchange.content_type, exchange.text[:200]))

    def sai_path(service: str = ORG) -> str:
        return '/service-access-information/%s' % service

    def url_of(interface: str, path: str) -> str:
        if interface == 'm1':
            return 'http://%s:%d%s%s' % (stack.AF_M1, stack.AF_PORT, M1_ROOT, path)
        return 'http://%s:%d%s%s' % (M5_ADDRESS if interface == 'm5' else m3d_address, stack.AF_PORT, M5_ROOT, path)

    def ask(label: str, version: str, method: str, interface: str, path: str, headers: Optional[Dict[str, str]] = None, body: Optional[bytes] = None,
            extra: Optional[List[str]] = None, negative: bool = False):
        """one request of curl at an interface of the Media AF in a version of HTTP (h1: HTTP/1.1, h2: HTTP/2 with prior knowledge); `negative` marks a request that is wrong on purpose.
        The answer carries the protocol that curl saw in its attribute `protocol`"""
        actor = 'provider' if interface == 'm1' else 'm5'
        exchange = world.curl('%s (%s, %s)' % (label, interface, version), method, url_of(interface, path), headers, body, actor=actor + ('-negative' if negative else ''),
                              extra=extra, protocol=VERSIONS[version][0])
        exchange.protocol = world.curl_version
        return exchange

    def resource_list():
        """the resources that the Provider provisioned and that the clients can retrieve: (interface, path, name, media type)"""
        session, certificate = state['session'], state['certificate']
        return [('m1', '/provisioning-sessions/%s' % session, 'Provisioning Session', 'application/json'), ('m1', '/provisioning-sessions', 'the collection of Provisioning Sessions', 'application/json'),
                ('m1', '/provisioning-sessions/%s/content-hosting-configuration' % session, 'Content Hosting Configuration', 'application/json'),
                ('m1', '/provisioning-sessions/%s/certificates/%s' % (session, certificate), 'Server Certificate', 'application/x-pem-file'),
                ('m1', '/provisioning-sessions/%s/consumption-reporting-configuration' % session, 'Consumption Reporting Configuration', 'application/json'),
                ('m5', sai_path(), 'Service Access Information', 'application/json'), ('m3d', sai_path(), 'Service Access Information', 'application/json')]

    def validators(exchange) -> Dict[str, object]:
        """what the answer says about its validators: the entity tag (strong or weak), the Last-Modified date (and whether it is an HTTP-date not later than Date), the max-age"""
        etag = exchange.resp_headers.get('etag', '')
        modified = exchange.resp_headers.get('last-modified', '')
        date = exchange.resp_headers.get('date', '')
        control = exchange.resp_headers.get('cache-control', '')
        found = re.search(r'(?:^|,\s*)max-age=(\d+)(?:,|$)', control)
        stamp = email.utils.parsedate_to_datetime(modified) if HTTP_DATE.match(modified) else None
        now = email.utils.parsedate_to_datetime(date) if HTTP_DATE.match(date) else None
        return {'strong': bool(re.fullmatch(r'"[^"]*"', etag)), 'etag': etag, 'date_ok': stamp is not None, 'modified': modified,
                'not_future': stamp is not None and now is not None and stamp <= now + datetime.timedelta(seconds=1),
                'max_age': int(found.group(1)) if found else None, 'control': control}

    def hosting_document(certificate_id: str, geo: bool = False) -> Dict:
        main = {'distributionId': 'main', 'entryPoint': {'relativePath': ENTRY, 'contentType': ENTRY_TYPE},
                'cachingConfigurations': [{'urlPatternFilter': r'.*\.mpd$', 'cachingDirectives': {'noCache': False, 'maxAge': 30}}],
                'urlSignature': {'urlPattern': '.*', 'tokenName': NAMES['tokenName'], 'passphraseName': NAMES['passphraseName'], 'passphrase': SECRET,
                                 'tokenExpiryName': NAMES['tokenExpiryName'], 'useIPAddress': False}}
        secure = {'distributionId': 'secure', 'entryPoint': {'relativePath': ENTRY, 'contentType': ENTRY_TYPE}, 'certificateId': certificate_id}
        distributions = [main] if geo else [main, secure]
        if geo:
            main['geoFencing'] = {'locatorType': 'urn:3gpp:media-delivery:locator-type:iso3166', 'locators': ['CH']}
        return {'name': 'Conventions content', 'ingestConfiguration': {'mode': 'PULL', 'protocol': 'urn:3gpp:5gms:content-protocol:http-pull',
                                                                         'baseURL': 'http://%s:%d/chan/' % (stack.ORIGIN_HOST, stack.ORIGIN_PORT)},
                'distributionConfigurations': distributions}

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('provision', 'The Provider provisions a Provisioning Session, a Server Certificate, a Content Hosting Configuration (caching, URL signature, certificate) and a Consumption Reporting Configuration',
              '5.2.2.2, 5.2.4.2, 5.2.8.2, 5.2.12.2 of TS 26.510')
    def step_provision(run):
        from cryptography import x509
        from cryptography.hazmat.primitives import serialization
        import tls_fixture
        created = cli('create the Provisioning Session', 'provisioning', 'create', world.m1_address, ORG, APP_ID)
        run.equal('p.session.exit', 'the Provider creates a Provisioning Session (the command line exits with 0)', 0, created.code)
        session = created.last.json().get('provisioningSessionId', '') if created.last.resp_body else ''
        state['session'] = session
        state['create_body'] = created.last.req_body
        world.warm_session = session
        reserved = cli('reserve a Server Certificate', 'certificates', 'create', world.m1_address, session, '--csr')
        run.equal('p.cert.reserve', 'the Provider reserves a Server Certificate (201)', 201, reserved.last.status)
        certificate = reserved.last.location_id()
        state['certificate'] = certificate
        authority = tls_fixture.Authority('Conformance test CA')
        signed = authority.sign_request(x509.load_pem_x509_csr(reserved.last.resp_body))
        pem = os.path.join(work, 'server.pem')
        with open(pem, 'wb') as handle:
            handle.write(signed.public_bytes(serialization.Encoding.PEM))
        uploaded = cli('upload the signed certificate', 'certificates', 'upload', world.m1_address, session, certificate, pem)
        run.equal('p.cert.upload', 'the Provider uploads the signed certificate (204)', 204, uploaded.last.status)
        document = hosting_document(certificate)
        state['hosting_document'] = document
        mark = len(world.m3_calls())
        hosting = cli('create the Content Hosting Configuration', 'hosting', 'create', world.m1_address, session, write_json('hosting.json', document))
        run.equal('p.chc.status', 'the Provider creates the Content Hosting Configuration (201)', 201, hosting.last.status)
        body = hosting.last.json() if hosting.last.resp_body else {}
        state['bases'] = {d['distributionId']: d.get('baseURL', '') for d in body.get('distributionConfigurations', [])}
        world.wait_m3(lambda found: any(c.method == 'POST' and m3_path(c).endswith('/active') for c in found[mark:]))
        consumption = cli('create the Consumption Reporting Configuration', 'consumption', 'create', world.m1_address, session)
        run.equal('p.crc.status', 'the Provider creates the Consumption Reporting Configuration (201)', 201, consumption.last.status)
        state['m1_exchanges'] = created.exchanges + reserved.exchanges + uploaded.exchanges + hosting.exchanges + consumption.exchanges

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('m3d', 'The Media AF configures the Media AS over M3d: the Server Certificate first, then the Content Hosting Configuration with the caching rule and the URL signature; the Media AS answers success, '
                     'and the instructions have their effect at M4d',
              '4.3 and 4.5.4 of TS 26.512; 5.2.8.2 and 8.8.3.1 of TS 26.510; 7.6.4.2 and 7.6.4.5 of TS 26.512', requires=['provision'])
    def step_m3d(run):
        session = state['session']
        certificate = state['certificate']
        document = state['hosting_document']
        calls = world.m3_calls()
        trace = [(c.method, m3_path(c), c.status) for c in calls]
        certificate_posts = [c for c in calls if c.method == 'POST' and m3_path(c).startswith('/certificates/')]
        chc_posts = [c for c in calls if c.method == 'POST' and re.fullmatch(r'/content-hosting-configurations/[^/]+', m3_path(c))]
        chc_id = chc_posts[0].path.rsplit('/', 1)[-1] if chc_posts else ''
        state['chc_id'] = chc_id
        run.check('d.cert', 'the Media AF configures the Server Certificate at the Media AS (POST at a resource identifier that it nominated), and the Media AS answers 201 (Created): success',
                  len(certificate_posts) == 1 and certificate_posts[0].status == 201 and certificate_posts[0].path.endswith('%s:%s' % (session, certificate)), str(trace))
        run.check('d.order', 'the Server Certificate that the Content Hosting Configuration refers to is configured at the Media AS before the Content Hosting Configuration',
                  bool(chc_posts) and bool(certificate_posts) and calls.index(certificate_posts[0]) < calls.index(chc_posts[0]), str(trace))
        run.check('d.chc', 'the Media AF configures the Content Hosting Configuration at the Media AS (POST), and the Media AS answers 201 (Created): the configuration was successful',
                  len(chc_posts) == 1 and chc_posts[0].status == 201, str(trace))
        sent = json.loads(chc_posts[0].req_body.decode()) if chc_posts and chc_posts[0].req_body else {}
        distributions = {d.get('distributionId'): d for d in sent.get('distributionConfigurations', [])}
        wanted = {d['distributionId']: d for d in document['distributionConfigurations']}
        run.check('d.caching', 'the Media AS is instructed to set the caching rule of the Provider: the caching configuration of the distribution reaches the Media AS unchanged',
                  distributions.get('main', {}).get('cachingConfigurations') == wanted['main']['cachingConfigurations'], str(distributions.get('main', {}).get('cachingConfigurations')))
        run.check('d.signature', 'the Media AS is instructed to perform URL signature validation: the URL signature configuration of the distribution reaches the Media AS unchanged',
                  distributions.get('main', {}).get('urlSignature') == wanted['main']['urlSignature'], str(distributions.get('main', {}).get('urlSignature')))
        at_as = '%s:%s' % (session, certificate)
        run.check('d.certificate-ref', 'the distribution that refers to the Server Certificate carries the identifier under which the Media AF configured the certificate at the Media AS (the identifier that it nominated)',
                  distributions.get('secure', {}).get('certificateId') == at_as and any(c.path.endswith('/' + at_as) for c in certificate_posts), str(distributions.get('secure')))
        active = world.m3_get('AS: state of the configuration', '/content-hosting-configurations/%s/active' % chc_id)
        listed = world.m3_get('AS: the Server Certificates it holds', '/certificates')
        run.check('d.as-holds', 'the Media AS holds what it was given: the Server Certificate is listed and the Content Hosting Configuration is active (200 and true)',
                  listed.status == 200 and '%s:%s' % (session, certificate) in listed.json() and active.status == 200 and active.json() is True,
                  '%s %s; %s %s' % (listed.describe(), listed.text[:100], active.describe(), active.text))

        # the instructions have effect at M4d: a request without a token, a signed request, and the caching time of the rule
        entry_url = state['bases']['main'] + ENTRY
        with open(os.path.join(chain.origin_out, ENTRY), 'rb') as handle:
            origin_manifest = handle.read()
        unsigned = world.m4(entry_url)
        run.equal('d.unsigned', 'URL signature validation: a request without a valid token is refused (403)', 403, unsigned.status)
        expiry = int(time.time()) + 600
        signed_url = '%s?%s=%s&%s=%s' % (entry_url, NAMES['tokenExpiryName'], expiry, NAMES['tokenName'], token_of(entry_url, expiry))
        before = len(world.origin_requests())
        first = world.m4(signed_url)
        run.check('d.signed', 'URL signature validation: a request with a valid token is served with the bytes of the Origin', first.status == 200 and first.resp_body == origin_manifest, str(first.status))
        control = first.resp_headers.get('cache-control', '')
        found = re.search(r'max-age=(\d+)', control)
        run.check('d.ttl', 'the caching rule is in force: the time-to-live signalled at M4d is the maxAge of the rule (30 s, or the time left of it)', bool(found) and 0 < int(found.group(1)) <= 30, control)
        second = world.m4(signed_url)
        again = world.origin_requests()[before:]
        run.check('d.cached', 'the caching rule is in force: the second request is answered from the cache (the Origin sees one request)', second.status == 200 and len(again) == 1, str(again))

        conformance('configuration over M3d', state['m1_exchanges'] + world.m3_calls() + [active, listed], 'd.openapi')

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('m3d-refused', 'A configuration that the Media AS cannot take (geo-fencing, for which this install has no table of address ranges): the Media AS answers that it was not successful, and the Media AF answers the '
                             'Provider that it is unable to provision (500) and leaves the configuration uncreated',
              '4.5.4 of TS 26.512; 5.2.8.2 of TS 26.510; 5.4.2 of TS 26.501', requires=['m3d'])
    def step_m3d_refused(run):
        certificate = state['certificate']
        geo_created = cli('create a Provisioning Session for the geo-fenced configuration', 'provisioning', 'create', world.m1_address, ORG_GEO, APP_ID)
        geo_session = geo_created.last.json().get('provisioningSessionId', '') if geo_created.last.resp_body else ''
        mark = len(world.m3_calls())
        started = time.time()
        refused = cli('create a Content Hosting Configuration that the Media AS refuses', 'hosting', 'create', world.m1_address, geo_session, write_json('hosting-geo.json', hosting_document(certificate, True)))
        answered = time.time() - started
        calls = world.wait_m3(lambda found: any(c.method == 'POST' and re.fullmatch(r'/content-hosting-configurations/[^/]+', m3_path(c)) for c in found[mark:]))[mark:]
        attempts = [c for c in calls if c.method == 'POST' and re.fullmatch(r'/content-hosting-configurations/[^/]+', m3_path(c))]
        run.check('d.refused.as', 'the Media AS responds indicating that the configuration was not successful: the Media AF passed the geo-fencing instruction and the answer is a 4xx or 5xx with a ProblemDetails body',
                  bool(attempts) and 'geoFencing' in (attempts[0].req_body or b'').decode() and attempts[0].status >= 400 and attempts[0].resp_headers.get('content-type', '').startswith('application/problem+json'),
                  str([(c.method, m3_path(c), c.status, c.resp_body[:120]) for c in calls]))
        problem('d.refused.af', 'the Media AF is unable to provision the resources: the create operation fails with 500 (Internal Server Error) and an error message body', refused.last, 500)
        time.sleep(1.0)
        shown = world.m1_raw('retrieve the refused configuration', 'GET', '/provisioning-sessions/%s/content-hosting-configuration' % geo_session)
        held = world.m3_get('AS: the Content Hosting Configurations it holds', '/content-hosting-configurations')
        run.check('d.refused.uncreated', 'the Content Hosting Configuration remained in an uncreated state in the Media AF (404 or 410)', shown.status in (404, 410),
                  '%s; the Media AS holds %s after it answered %s; the create operation was answered after %.1f s' % (shown.describe(), held.text[:200], [c.status for c in attempts], answered))
        conformance('the refused configuration', geo_created.exchanges + negatively(refused.exchanges) + [shown, held] + calls, 'd.refused.openapi')

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('m3-version', 'The Media AF uses HTTP at M3 in a version that the Media AS supports: every request of the Media AF is answered over the connection that it started with that version',
              '6.2.1.2 of TS 26.512; 7.1.1 of TS 26.510', requires=['provision'])
    def step_m3_version(run):
        versions = chain.tap.versions()
        used = sorted(set(v for v in versions if v))
        calls = world.m3_calls()
        run.check('v3.seen', 'the recorder saw the Media AF open connections to the Media AS and read the HTTP version that it started them with', bool(versions) and all(versions), str(versions))
        run.check('v3.supported', 'the Media AF uses a supported HTTP protocol version at M3: HTTP/1.1, or HTTP/2 started with prior knowledge (RFC 9113 clause 3.3)',
                  bool(used) and all(v in ('HTTP/1.1', 'HTTP/2 (prior knowledge)') for v in used), str(used))
        run.check('v3.answered', 'every request of the Media AF at M3 was answered by the Media AS in that version (each has a status, none was lost)', bool(calls) and all(c.status for c in calls),
                  str([(c.method, m3_path(c), c.status) for c in calls if not c.status]))
        # the Media AS side: which versions its M3 port accepts, with curl (an observation: no sentence makes the Media AS expose both)
        observed = {}
        for name, flag in (('HTTP/1.1', '--http1.1'), ('HTTP/2 prior knowledge', '--http2-prior-knowledge')):
            completed = subprocess.run(['curl', '-sS', flag, '-m', '15', '-o', '/dev/null', '-w', '%{http_version} %{http_code}', 'http://%s:%d%s/certificates' % (stack.AS_HOST, stack.AS_M3_PORT, M3_ROOT)],
                                       capture_output=True, text=True, timeout=30)
            observed[name] = completed.stdout.strip() or 'no answer: ' + completed.stderr.strip()[:80]
        run.note('v3.as', 'The Media AF started its connections to the Media AS with %s. The M3 port of the Media AS answers curl as follows (HTTP version and status): %s. The clause lets the Media AF use any '
                          'supported version and says nothing on which versions the Media AS exposes at M3.' % (', '.join(used), '; '.join('%s: %s' % kv for kv in observed.items())))

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('versions', 'The Media AF exposes HTTP/1.1 and HTTP/2 endpoints at M1, M5 and M3d: the same resource is served in both versions, with the same representation and the same validators',
              '7.1.1 of TS 26.510; 6.2.1.1 of TS 26.512; 3.3 and 3.4 of RFC 9113', requires=['provision'])
    def step_versions(run):
        session = state['session']
        targets = {'m1': '/provisioning-sessions/%s' % session, 'm5': sai_path(), 'm3d': sai_path()}
        collected = []
        for interface, path in targets.items():
            answers = {}
            for version in VERSIONS:
                answers[version] = ask('retrieve', version, 'GET', interface, path)
                collected.append(answers[version])
            for version, (flag, protocol) in VERSIONS.items():
                run.check('v.%s.%s' % (interface, version), 'the %s endpoint of %s answers the request: 200 (OK) with a JSON body, on a connection that is %s' % (protocol, interface.upper(), protocol),
                          answers[version].status == 200 and answers[version].protocol == protocol and answers[version].content_type == 'application/json', '%s %s' % (answers[version].describe(), answers[version].protocol))
            run.check('v.%s.same' % interface, 'the representation and the validators at %s are those of the resource and not of the protocol: the body, the ETag and the Last-Modified are identical in HTTP/1.1 and HTTP/2' % interface.upper(),
                      answers['h1'].resp_body == answers['h2'].resp_body and bool(answers['h1'].resp_headers.get('etag')) and answers['h1'].resp_headers.get('etag') == answers['h2'].resp_headers.get('etag')
                      and answers['h1'].resp_headers.get('last-modified') == answers['h2'].resp_headers.get('last-modified'),
                      '%s vs %s' % (answers['h1'].resp_headers.get('etag'), answers['h2'].resp_headers.get('etag')))
        m3d_sai = ask('retrieve at M3d', 'h2', 'GET', 'm3d', sai_path())
        m5_sai = ask('retrieve at M5', 'h2', 'GET', 'm5', sai_path())
        run.check('v.m3d.sai', 'the Service Access Information read at M3d is a representation of the same Provisioning Session that M5 serves (same session identifier)',
                  m3d_sai.status == 200 and m5_sai.status == 200 and m3d_sai.json().get('provisioningSessionId') == m5_sai.json().get('provisioningSessionId') == session, m3d_sai.text[:120])
        conformance('retrieval in both versions', collected, 'v.openapi')

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('headers', 'Every answer of the Media AF that carries a resource has a strong entity tag, a Last-Modified date and a max-age, at M1, M5 and M3d, in both versions; the standard headers of the answers '
                         'are the ones that TS 29.500 lists',
              '7.1.1, 7.1.4.2 of TS 26.510; 5.2.2.2 of TS 29.500; 6.2.3.3.1 of TS 26.512', requires=['provision'])
    def step_headers(run):
        session = state['session']
        resources = [(i, p, n) for i, p, n, t in resource_list()]
        bad: List[str] = []
        covered = {'m1': 0, 'm5': 0, 'm3d': 0}
        servers = set()
        for interface, path, what in resources:
            for version, (flag, protocol) in VERSIONS.items():
                answer = ask('retrieve ' + what, version, 'GET', interface, path)
                if answer.status != 200 or not answer.resp_body:
                    bad.append('%s %s %s: %s' % (interface, what, version, answer.describe()))
                    continue
                v = validators(answer)
                length = answer.resp_headers.get('content-length')
                problems = []
                if not v['strong']:
                    problems.append('ETag %r is not a strong entity tag' % v['etag'])
                if not v['date_ok'] or not v['not_future']:
                    problems.append('Last-Modified %r is not an HTTP-date at or before Date' % v['modified'])
                if v['max_age'] is None:
                    problems.append('no max-age in Cache-Control %r' % v['control'])
                if length is not None and int(length) != len(answer.resp_body):
                    problems.append('Content-Length %s but %d bytes' % (length, len(answer.resp_body)))
                if not answer.content_type:
                    problems.append('no Content-Type')
                if problems:
                    bad.append('%s %s %s: %s' % (interface, what, version, '; '.join(problems)))
                else:
                    covered[interface] += 1
                servers.add((interface, answer.resp_headers.get('server', '')))
        run.check('h.m1', 'at M1 every answer with a resource body (Provisioning Session and its collection, Content Hosting Configuration, Server Certificate, Consumption Reporting Configuration) in HTTP/1.1 and HTTP/2 '
                          'has a strong ETag, a Last-Modified HTTP-date not later than Date, a Cache-Control max-age, a Content-Type and a consistent Content-Length', covered['m1'] == 10 and not [b for b in bad if b.startswith('m1')],
                  '; '.join(b for b in bad if b.startswith('m1'))[:600] or '%d answers' % covered['m1'])
        run.check('h.m5', 'at M5 the Service Access Information in HTTP/1.1 and HTTP/2 has a strong ETag, a Last-Modified HTTP-date not later than Date, a Cache-Control max-age, a Content-Type and a consistent Content-Length',
                  covered['m5'] == 2 and not [b for b in bad if b.startswith('m5')], '; '.join(b for b in bad if b.startswith('m5'))[:400] or '%d answers' % covered['m5'])
        run.check('h.m3d', 'at M3d the Service Access Information in HTTP/1.1 and HTTP/2 has a strong ETag, a Last-Modified HTTP-date not later than Date, a Cache-Control max-age, a Content-Type and a consistent Content-Length',
                  covered['m3d'] == 2 and not [b for b in bad if b.startswith('m3d')], '; '.join(b for b in bad if b.startswith('m3d'))[:400] or '%d answers' % covered['m3d'])
        # the answers to the requests that create a resource carry a body as well: the answers that the Provider recorded in the step provision
        recorded = [e for e in state['m1_exchanges'] if e.status in (200, 201) and e.resp_body and e.content_type == 'application/json']
        failing = []
        for e in recorded:
            v = validators(e)
            if not (v['strong'] and v['date_ok'] and v['max_age'] is not None):
                failing.append('%s: ETag %r, Last-Modified %r, Cache-Control %r' % (e.describe(), v['etag'], e.resp_headers.get('last-modified'), v['control']))
        run.check('h.created', 'the answers to the requests that create a resource (Provisioning Session, Content Hosting Configuration, Consumption Reporting Configuration) carry the same three validators',
                  len(recorded) >= 3 and not failing, '; '.join(failing)[:500] or '%d answers' % len(recorded))
        # an error answer: the headers that TS 29.500 lists for it (Allow with 405, Content-Type problem+json)
        unsupported = ask('DELETE the collection', 'h1', 'DELETE', 'm1', '/provisioning-sessions', negative=True)
        allow = [m.strip() for m in unsupported.resp_headers.get('allow', '').split(',') if m.strip()]
        run.check('h.allow', 'a method that the target resource does not support is answered 405 with an Allow header that lists the methods that it supports (clause 5.2.2.2 of TS 29.500: '
                             '"shall be used to indicate methods supported by the target resource")', unsupported.status == 405 and 'GET' in allow and 'POST' in allow and 'DELETE' not in allow,
                  '%s Allow: %s' % (unsupported.describe(), unsupported.resp_headers.get('allow')))
        missing = ask('GET an unknown Provisioning Session', 'h2', 'GET', 'm1', '/provisioning-sessions/no-such-session', negative=True)
        run.check('h.error-type', 'an error answer is a ProblemDetails object with the media type application/problem+json (Content-Type) in HTTP/2 as well',
                  missing.status == 404 and missing.content_type == 'application/problem+json' and missing.protocol == 'HTTP/2', '%s %s' % (missing.describe(), missing.content_type))
        run.check('h.error-validators', 'the answers that carry an error message body (404 and 405 here) also carry a strong entity tag and a Last-Modified HTTP-date (clause 7.1.1: all responses that carry a message body)',
                  all(validators(e)['strong'] and validators(e)['date_ok'] for e in (missing, unsupported)),
                  'ETag %r, Last-Modified %r; ETag %r, Last-Modified %r' % (missing.resp_headers.get('etag'), missing.resp_headers.get('last-modified'), unsupported.resp_headers.get('etag'), unsupported.resp_headers.get('last-modified')))
        run.note('h.error-max-age', 'The error answers carry Cache-Control %r (404) and %r (405). Clause 7.1.4.2 asks for max-age on the answers that carry a resource message body; an error body is not a resource, so max-age is not judged.'
                                    % (missing.resp_headers.get('cache-control'), unsupported.resp_headers.get('cache-control')))
        # request headers that TS 29.500 lists (Accept, Accept-Encoding, User-Agent) are processed in both versions
        plain = ask('retrieve', 'h1', 'GET', 'm1', '/provisioning-sessions/%s' % session)
        body_ok = []
        for version in VERSIONS:
            answer = ask('retrieve with Accept and Accept-Encoding', version, 'GET', 'm1', '/provisioning-sessions/%s' % session,
                         {'Accept': 'application/json', 'Accept-Encoding': 'gzip', 'User-Agent': 'conformance-client/1.0'}, extra=['--compressed'])
            body_ok.append(answer.status == 200 and json.loads(answer.resp_body.decode()) == json.loads(plain.resp_body.decode()))
        run.check('h.request-headers', 'the request headers Accept, Accept-Encoding and User-Agent that TS 29.500 lists are processed in both versions: the answer is 200 and, decoded, the same representation',
                  len(body_ok) == 2 and all(body_ok), str(body_ok))
        m1_server = sorted(s for i, s in servers if i == 'm1')
        m5_server = sorted(s for i, s in servers if i == 'm5')
        form = re.compile(r'^5GMSAF-[^/\s]+/\d+')
        run.check('h.server', 'the Media AF identifies itself at M1 and M5 with a Server response header whose product string has the form 5GMSAF-{FQDN}/{complianceInformation}, the compliance information starting with the release number',
                  bool(m1_server) and bool(m5_server) and all(form.match(s) for s in m1_server + m5_server), 'M1 %s; M5 %s' % (m1_server, m5_server))
        run.note('h.server-fqdn', 'The Server header names %s. Clause 6.2.3.3.1 of TS 26.512 asks for the FQDN of the Media AF exposed to the requesting client; the requests of this run address the Media AF by IP address '
                                  '(no FQDN exists in the private namespace), so the FQDN part is not judged.' % (m1_server[0].split('/')[0] if m1_server else '?'))

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('conditional', 'Conditional requests: If-None-Match and If-Modified-Since on GET (304), and If-Match on POST, PUT, PATCH and DELETE (412 when the tag differs), in both versions',
              '7.1.1, 7.1.4.3 and 7.1.4.4 of TS 26.510; 13.1 and 13.2 of RFC 9110', requires=['provision'])
    def step_conditional(run):
        session = state['session']
        results: Dict[str, List[str]] = {'inm': [], 'inm-other': [], 'ims': [], 'ims-old': []}
        for interface, path, name, media_type in resource_list():
            for version in VERSIONS:
                base = ask('retrieve', version, 'GET', interface, path)
                etag, modified = base.resp_headers.get('etag', ''), base.resp_headers.get('last-modified', '')
                tag = '%s %s %s' % (interface, name, version)
                match = ask('If-None-Match with the current tag', version, 'GET', interface, path, {'If-None-Match': etag})
                if match.status != 304 or match.resp_body:
                    results['inm'].append('%s: %s, %d bytes' % (tag, match.describe(), len(match.resp_body)))
                other = ask('If-None-Match with another tag', version, 'GET', interface, path, {'If-None-Match': '"not-the-current-tag"'})
                if other.status != 200 or other.resp_body != base.resp_body:
                    results['inm-other'].append('%s: %s' % (tag, other.describe()))
                since = ask('If-Modified-Since with the Last-Modified date', version, 'GET', interface, path, {'If-Modified-Since': modified})
                if since.status != 304 or since.resp_body:
                    results['ims'].append('%s: %s, %d bytes' % (tag, since.describe(), len(since.resp_body)))
                old = ask('If-Modified-Since with an old date', version, 'GET', interface, path, {'If-Modified-Since': 'Thu, 01 Jan 2004 00:00:00 GMT'})
                if old.status != 200 or old.resp_body != base.resp_body:
                    results['ims-old'].append('%s: %s' % (tag, old.describe()))
        run.check('c.inm', 'for every resource that the Provider provisioned (five at M1, the Service Access Information at M5 and at M3d), in HTTP/1.1 and HTTP/2, a GET with If-None-Match holding the current entity tag is answered 304 (Not Modified) without a body', not results['inm'], '; '.join(results['inm'])[:500])
        run.check('c.inm-other', 'a GET with If-None-Match holding another tag is answered 200 with the representation (the condition is evaluated, not ignored)', not results['inm-other'], '; '.join(results['inm-other'])[:500])
        run.check('c.ims', 'a GET with If-Modified-Since holding the Last-Modified date is answered 304 (Not Modified) without a body', not results['ims'], '; '.join(results['ims'])[:500])
        run.check('c.ims-old', 'a GET with If-Modified-Since holding an earlier date is answered 200 with the representation', not results['ims-old'], '; '.join(results['ims-old'])[:500])

        # If-Match on the requests that change something (the Consumption Reporting Configuration of the Provisioning Session at M1), in both versions
        resource = '/provisioning-sessions/%s/consumption-reporting-configuration' % session
        refused: List[str] = []
        accepted: List[str] = []
        for version in VERSIONS:
            current = ask('retrieve', version, 'GET', 'm1', resource)
            etag = current.resp_headers.get('etag', '')
            body = json.dumps({'samplePercentage': 60.0 if version == 'h1' else 70.0}).encode()
            wrong = ask('PUT with a wrong If-Match', version, 'PUT', 'm1', resource, {'Content-Type': 'application/json', 'If-Match': '"wrong"'}, body, negative=True)
            unchanged = ask('retrieve after the refused PUT', version, 'GET', 'm1', resource)
            if wrong.status != 412 or unchanged.resp_body != current.resp_body:
                refused.append('PUT %s: %s' % (version, wrong.describe()))
            right = ask('PUT with the current If-Match', version, 'PUT', 'm1', resource, {'Content-Type': 'application/json', 'If-Match': etag}, body)
            changed = ask('retrieve after the PUT', version, 'GET', 'm1', resource)
            if right.status not in (200, 204) or changed.status != 200 or changed.json().get('samplePercentage') != json.loads(body)['samplePercentage'] or changed.resp_headers.get('etag') == etag:
                accepted.append('PUT %s: %s, %s' % (version, right.describe(), changed.resp_headers.get('etag')))
            etag = changed.resp_headers.get('etag', '')
            patch = json.dumps({'reportingInterval': 45 if version == 'h1' else 50}).encode()
            wrong = ask('PATCH with a wrong If-Match', version, 'PATCH', 'm1', resource, {'Content-Type': 'application/merge-patch+json', 'If-Match': '"wrong"'}, patch, negative=True)
            if wrong.status != 412 or ask('retrieve after the refused PATCH', version, 'GET', 'm1', resource).resp_body != changed.resp_body:
                refused.append('PATCH %s: %s' % (version, wrong.describe()))
            right = ask('PATCH with the current If-Match', version, 'PATCH', 'm1', resource, {'Content-Type': 'application/merge-patch+json', 'If-Match': etag}, patch)
            if right.status != 200 or right.json().get('reportingInterval') != json.loads(patch)['reportingInterval']:
                accepted.append('PATCH %s: %s' % (version, right.describe()))
        run.check('c.match-refused', 'a PUT and a PATCH whose If-Match names another entity tag than the current one are refused with 412 (Precondition Failed) and change nothing, in HTTP/1.1 and HTTP/2', not refused, '; '.join(refused)[:500])
        run.check('c.match-accepted', 'a PUT and a PATCH whose If-Match names the current entity tag are executed (the resource changes and has a new entity tag), in HTTP/1.1 and HTTP/2', not accepted, '; '.join(accepted)[:500])

        # POST: the Provisioning Session collection, with the body that the Provider sent (the service identifier replaced by a new one)
        sessions = '/provisioning-sessions'
        template = json.loads(state['create_body'].decode())
        document = {key: (ORG_MATCH if value == ORG else value) for key, value in template.items()}
        post_refused: List[str] = []
        before = ask('list the Provisioning Sessions', 'h1', 'GET', 'm1', sessions)
        for version in VERSIONS:
            posted = ask('POST with a wrong If-Match', version, 'POST', 'm1', sessions, {'Content-Type': 'application/json', 'If-Match': '"wrong"'}, json.dumps(document).encode(), negative=True)
            if posted.status != 412:
                post_refused.append('%s: %s %s' % (version, posted.describe(), posted.text[:100]))
        after = ask('list the Provisioning Sessions after the refused POST', 'h1', 'GET', 'm1', sessions)
        run.check('c.post-refused', 'a POST whose If-Match names an entity tag that the target does not have is refused with 412 and creates nothing, in HTTP/1.1 and HTTP/2', not post_refused and after.json() == before.json(),
                  '%s; list before %s, after %s' % ('; '.join(post_refused), before.text[:80], after.text[:80]))
        right = ask('POST with the current If-Match', 'h2', 'POST', 'm1', sessions, {'Content-Type': 'application/json', 'If-Match': after.resp_headers.get('etag', '')}, json.dumps(document).encode())
        run.check('c.post-accepted', 'a POST whose If-Match names the current entity tag of the target is executed: 201 (Created)', right.status == 201, '%s %s' % (right.describe(), right.text[:120]))

        # DELETE
        delete_refused: List[str] = []
        delete_done: List[str] = []
        for version in VERSIONS:
            wrong = ask('DELETE with a wrong If-Match', version, 'DELETE', 'm1', resource, {'If-Match': '"wrong"'}, negative=True)
            still = ask('retrieve after the refused DELETE', version, 'GET', 'm1', resource)
            if wrong.status != 412 or still.status != 200:
                delete_refused.append('%s: %s, then %s' % (version, wrong.describe(), still.status))
            right = ask('DELETE with the current If-Match', version, 'DELETE', 'm1', resource, {'If-Match': still.resp_headers.get('etag', '')})
            gone = ask('retrieve after the DELETE', version, 'GET', 'm1', resource, negative=True)
            if right.status != 204 or gone.status not in (404, 410):
                delete_done.append('%s: %s, then %s' % (version, right.describe(), gone.status))
            if version == 'h1':
                recreate = cli('create the Consumption Reporting Configuration again', 'consumption', 'create', world.m1_address, session)
                if recreate.last.status != 201:
                    delete_done.append('recreate: %s' % recreate.last.describe())
        run.check('c.delete', 'a DELETE whose If-Match names another entity tag is refused with 412 and the resource stays; with the current tag it is destroyed (204), in HTTP/1.1 and HTTP/2',
                  not delete_refused and not delete_done, '; '.join(delete_refused + delete_done)[:500])
