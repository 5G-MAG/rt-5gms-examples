# License: 5G-MAG Public License (v1.0)
# Author: Jordi J. Gimenez (5G-MAG)
# Copyright: (C) 2026 5G-MAG Association
"""Feature 12, content hosting variants: Server Certificates and their parties, domain name aliases, the refusals and the variants of the Content Hosting Configuration.

The Media AF is started with its own OAuth 2.0 authorization server on plain HTTP and enforces it at M1 only: the Media Application Provider (the unchanged m1-client) is
one party and a rival is another, so that the rule "only the party that created or reserved a Server Certificate may destroy it" can be exercised. The Media AS is given
a Server Certificate that the Media AF never made before the Media AF is told of any Provisioning Session, to see that the Media AF brings the certificates of the Media AS
in step with M1. Content Hosting Configurations are provisioned through the Media AF to the real Media AS and the Origin; M5 and M3d are read with curl.
"""
import json
import os
import re
import time
from typing import Dict, List
from urllib.parse import urlsplit

TITLE = 'Feature 12: content hosting variants (Server Certificate parties, aliases, refusals, distributions, Service Access Information)'
SPECIFICATIONS = {'TS 26.510': 'V19.2.0 (Provisioning M1: Server Certificates, Content Hosting, Service Access Information M5)', 'TS 26.512': 'V19.3.0 (M3d: Server Certificates, Content Hosting; Service Access Information at M3d)',
                  'TS 26.501': 'V19.4.0 (clause 5.4.2: content hosting procedure)', 'TS 29.571': 'V19.8.0 (ProblemDetails, OpenAPI)'}
NOT_PROVEN = [
    'The Media AS as a server of the domain name alias: the alias is given to the Media AS at M3 and appears in the base URL, but a request at M4d to the alias name (and the CORS response headers that the Media AS sets for it, clause 8.8.3.1 of TS 26.510) '
    'are not tested; they belong to the Media AS side (feature 13 to 15).',
    'Geo-fencing by tracking area codes or by a positioning source other than the address ranges of the Media AS option geo_ranges_file: the step geo proves the ISO 3166 locators against the one range 127.0.0.0/8 (the client of the chain is always in it) and the country ES.',
    'Distribution at M10 (push-based distribution to a downstream Media AS, and the upstream or downstream order of provisioning): there is only one Media AS in this feature; the distribution of mode PUSH is shown refused where the clause forbids a property, not provisioned.',
    'A Content Preparation Template (content processing, CMMF) and DRM: only the refusal of a reference to a template that does not exist is tested.',
    'Distribution through a supplementary network (eMBMS, 5MBS delivery) is outside this work; the only use of a network type is the refusal of a second entry of the same type (400), which is input to the Media AF, not a delivery.',
    'A Server Certificate that the Media AF cannot make or provision (500, resource uncreated): nothing in the chain can make the certificate manager fail on request.',
    'Any step in which the Media AS is down or refuses at M3 (update, destroy and purge when the Media AS cannot be reached): feature 3b covers the creation; the other operations are not run.',
    'The replacement of a Server Certificate at the Media AS with PUT (clause 4.5.2.5 of TS 26.512) is checked only if the Media AF sends one in this run (no row is proven by it); at M1 a certificate cannot be replaced (clause 5.2.4.6 of TS 26.510).',
    'Uplink (Media Streamer, 5GMSu, Content Publishing), data collection (R4/DCAF), CMMF, RTC, eMBMS and 5MBS delivery are excluded from this work. The only Provisioning Session that is not of type MS_DOWNLINK is made to show the refusal of a Content Hosting Configuration in it.',
]

APP_ID = 'conformance.variants'
SERVICES = {'sync': 'org.example.f12.sync', 'reserve': 'org.example.f12.reserve', 'owner': 'org.example.f12.owner', 'alias': 'org.example.f12.alias', 'refuse': 'org.example.f12.refuse',
            'uplink': 'org.example.f12.uplink', 'geo': 'org.example.f12.geo', 'variants': 'org.example.f12.variants', 'm3d': 'org.example.f12.metrics', 'm3d2': 'org.example.f12.metrics2'}
ALIASES = ['www.alias-one.example.test', 'cdn.alias-two.example.test']
CMCD_SCHEME = 'urn:3gpp:5gms:metrics:common-media-client-data:session'
CMCD_METRIC = 'urn:3gpp:5gms:event-exposure:common-media-client-data#session/pr'
QM10_SCHEME = 'urn:3GPP:ns:PSS:DASH:QM10'
QM10_METRIC = 'urn:3GPP:ns:PSS:DASH:QM10#AvgThroughput'
M3D_ADDRESS = '127.0.0.26'


def start(chain):
    """the Origin, a Media AS with a Server Certificate of its own that the Media AF never made, the recorder at M3, and the Media AF with OAuth 2.0 at M1 (plain HTTP)"""
    import f12_support as S
    import m3tap
    import stack
    import tls_fixture
    from observe import M3_ROOT
    chain.network()
    chain.start_origin()
    S.start_as(chain, '127.0.0.0/8,ES\n')       # every client of the chain is in Spain (the Media AS needs a table of address ranges to hold geo-fencing)
    chain.tap = m3tap.M3Tap(stack.TAP_HOST, stack.TAP_PORT, stack.AS_HOST, stack.AS_M3_PORT)
    authority = tls_fixture.Authority('Conformance test CA of feature 12')
    stale, foreign = S.new_uuid() + ':stale', 'f12-foreign-certificate'
    bundles = {stale: S.stale_bundle(authority, 'stale.example.test'), foreign: S.stale_bundle(authority, 'foreign.example.test')}
    seeded: Dict[str, int] = {}
    deadline = time.time() + 60
    while time.time() < deadline:
        try:
            seeded = S.seed_certificates(stack.AS_HOST, stack.AS_M3_PORT, M3_ROOT, bundles)
            break
        except OSError:
            time.sleep(0.5)
    chain.f12 = {'authority': authority, 'stale': stale, 'foreign': foreign, 'seed': seeded}
    chain.start_af(extra=S.AUTHORIZATION)


def build(run, world):
    import f12_support as S
    import stack
    from cryptography import x509
    from observe import M1_ROOT, M3_ROOT, M5_ROOT
    chain = world.chain
    f12 = chain.f12
    authority = f12['authority']
    work = world.work
    state: Dict[str, object] = {}
    tokens: Dict[str, str] = {}
    sessions: List[str] = []
    ok_exchanges: List = []

    def token(client: str) -> str:
        if not tokens.get(client):
            tokens[client] = S.token_request(stack.AF_M1, stack.AF_PORT, client)[1]
        return tokens[client]

    def cli(label: str, *arguments: str, client: str = S.PROVIDER):
        return world.m1_cli(label, *arguments, env=S.env_of(client))

    def raw(label: str, method: str, path: str, client: str = S.PROVIDER, body=None, ctype: str = '', negative: bool = True):
        headers = {'Authorization': 'Bearer ' + token(client)}
        if ctype:
            headers['Content-Type'] = ctype
        return world.m1_raw(label, method, path, headers, body, negative)

    def m3_path(call) -> str:
        return call.path[len(M3_ROOT):] if call.path.startswith(M3_ROOT) else call.path

    def problem(key: str, label: str, exchange, status: int) -> bool:
        try:
            body = json.loads(exchange.resp_body.decode()) if exchange.resp_body else None
        except ValueError:
            body = None
        return run.check(key, label, exchange.status == status and exchange.content_type == 'application/problem+json' and isinstance(body, dict) and body.get('status', status) == status,
                         '%s, %s, %s' % (exchange.describe(), exchange.content_type, exchange.text[:200]))

    def new_session(label: str, service: str, *more: str):
        made = cli(label, 'provisioning', 'create', world.m1_address, service, APP_ID, *more)
        found = made.last.json().get('provisioningSessionId', '') if made.last.status == 201 and made.last.resp_body else ''
        if found:
            sessions.append(found)
            ok_exchanges.extend(e for e in made.exchanges if e.path.startswith(M1_ROOT) and e.status == 201)
        return found, made

    def cert_path(session: str, certificate: str = '') -> str:
        return '/provisioning-sessions/%s/certificates%s' % (session, '/' + certificate if certificate else '')

    def reserve(label: str, session: str, aliases=(), client: str = S.PROVIDER):
        made = cli(label, 'certificates', 'create', world.m1_address, session, '--csr', *aliases, client=client)
        last = made.last
        csr = None
        if last.status == 201:
            try:
                csr = x509.load_pem_x509_csr(last.resp_body)
            except ValueError:
                csr = None
        return made, last.location_id(), csr

    def pem_file(name: str, certificate) -> str:
        path = os.path.join(work, name)
        with open(path, 'wb') as handle:
            handle.write(S.pem_of(certificate))
        return path

    def provide(label: str, session: str, aliases=()):
        """reserve a Server Certificate, have it signed by the test authority and upload it: (identifier, certificate, CSR, results of the commands)"""
        made, certificate_id, csr = reserve(label, session, aliases)
        signed = authority.sign_request(csr) if csr is not None else None
        up = cli(label + ': upload', 'certificates', 'upload', world.m1_address, session, certificate_id, pem_file('f12-%s.pem' % certificate_id, signed)) if signed is not None else None
        ok_exchanges.extend(e for e in made.exchanges + (up.exchanges if up else []) if e.path.startswith(M1_ROOT) and e.status in (201, 204))
        return certificate_id, signed, csr, made, up

    def hosting(session: str, document: dict, name: str, label: str = 'create the Content Hosting Configuration'):
        return cli(label, 'hosting', 'create', world.m1_address, session, S.write_json(work, name, document))

    def active_after(mark: int, timeout: float = 60.0):
        return world.wait_m3(lambda found: any(c.method == 'POST' and m3_path(c).endswith('/active') for c in found[mark:]), timeout)

    def sai_m5(label: str, service: str):
        return world.m5_raw(label, 'GET', '/service-access-information/' + service)

    def m3d_sai(label: str, service: str):
        return world.http(label, 'GET', 'http://%s:%d%s/service-access-information/%s' % (M3D_ADDRESS, stack.AF_PORT, M5_ROOT, service), actor='m3d')

    def same_certificate(data: bytes, certificate) -> bool:
        try:
            return certificate is not None and x509.load_pem_x509_certificate(data) == certificate
        except ValueError:
            return False

    def host_of(url: str) -> str:
        return urlsplit(url).hostname or ''

    def distributions_of(body: dict) -> Dict[str, dict]:
        return {d.get('distributionId'): d for d in (body or {}).get('distributionConfigurations', [])}

    chc_url = lambda session: '/provisioning-sessions/%s/content-hosting-configuration' % session

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('sync', 'The Media AF keeps the Server Certificates of the Media AS in step with M1: it destroys one that M1 does not hold, and creates the ones that M1 has, at identifiers that it nominates',
              '5.2.4.2, 5.2.4.5 of TS 26.510; 4.5.2.1 to 4.5.2.3, 4.5.2.6, 9.2.2 of TS 26.512')
    def step_sync(run):
        stale, foreign = f12['stale'], f12['foreign']
        run.check('y.seed', 'before the Media AF is told of any Provisioning Session the Media AS holds two Server Certificates that the Media AF never made (one at an identifier of a Provisioning Session that M1 does not hold)',
                  len(f12['seed']) == 2 and all(v == 201 for v in f12['seed'].values()), str(f12['seed']))
        session, made = new_session('create a Provisioning Session', SERVICES['sync'])
        state['sync'] = session
        run.check('y.session', 'the Provider creates a Provisioning Session (201)', bool(session), made.last.describe() + ' ' + made.out[-120:])
        created = cli('create a Server Certificate that the Media AF generates', 'certificates', 'create', world.m1_address, session)
        post = created.last
        certificate = post.location_id()
        state['sync_certificate'] = certificate
        run.check('y.create.request', 'the creation method is a POST to the Server Certificates collection of the Provisioning Session without the csr query parameter and with an empty body',
                  post.method == 'POST' and post.path.split('?')[0] == '%s%s' % (M1_ROOT, cert_path(session)) and '?' not in post.path and not post.req_body, post.describe())
        run.check('y.create.response', 'the Media AF answers 201 (Created) with the URL of the new Server Certificate resource, including its identifier, in the Location header; the body is empty or a copy of the X.509 certificate',
                  post.status == 201 and bool(certificate) and post.resp_headers.get('location', '').endswith('/certificates/' + certificate)
                  and (post.resp_body == b'' or post.resp_body.lstrip().startswith(b'-----BEGIN CERTIFICATE-----')), '%s %s %s' % (post.describe(), post.resp_headers.get('location'), post.resp_body[:40]))
        got = None
        deadline = time.time() + 60
        while time.time() < deadline:
            got = raw('retrieve the certificate that the Media AF generates', 'GET', cert_path(session, certificate), negative=False)
            if got.status != 204:
                break
            time.sleep(1)
        loaded = None
        try:
            loaded = x509.load_pem_x509_certificate(got.resp_body) if got is not None and got.status == 200 else None
        except ValueError:
            loaded = None
        run.check('y.retrieve', 'a Server Certificate created by the Media AF is returned with 200 (OK) as an X.509 certificate in PEM format (application/x-pem-file) once available, and without its private key',
                  loaded is not None and got.content_type == S.PEM_TYPE and b'PRIVATE KEY' not in got.resp_body, '%s %s' % (got.describe() if got else '-', got.resp_body[:60] if got else ''))
        if got is not None and got.status == 200:
            ok_exchanges.append(got)
        identifier = '%s:%s' % (session, certificate)
        state['sync_identifier'] = identifier
        calls = world.wait_m3(lambda found: any(c.method == 'POST' and c.path == '%s/certificates/%s' % (M3_ROOT, identifier) for c in found)
                              and any(c.method == 'DELETE' and c.path == '%s/certificates/%s' % (M3_ROOT, stale) for c in found), 60)
        first = calls[0] if calls else None
        run.check('y.enumerate', 'the first thing that the Media AF does at the Media AS is to retrieve the Server Certificates collection: a GET without a body to the collection under the API root, answered 200 with a JSON array of identifiers that holds those the Media AS has',
                  first is not None and first.method == 'GET' and first.path == M3_ROOT + '/certificates' and not first.req_body and first.status == 200
                  and isinstance(first.json(), list) and stale in first.json(), (first.describe() + ' ' + first.text[:200]) if first else 'no M3 call')
        run.check('y.paths', 'every request of the Media AF to the Media AS cites a sub-resource path appended to the base path of the API (the API root of the Media AS)',
                  bool(calls) and all(c.path.startswith(M3_ROOT + '/') for c in calls), str([c.path for c in calls if not c.path.startswith(M3_ROOT + '/')][:3]))
        deletes = [c for c in calls if c.method == 'DELETE' and c.path == '%s/certificates/%s' % (M3_ROOT, stale)]
        run.check('y.destroy', 'the Media AF destroys the Server Certificate that M1 does not hold: one DELETE of its identifier, answered 204 (No Content) with an empty body, after the enumeration',
                  len(deletes) == 1 and deletes[0].status == 204 and deletes[0].resp_body == b'' and calls.index(deletes[0]) > 0, str([(c.method, m3_path(c), c.status) for c in calls][:8]))
        held = world.m3_get('AS: enumerate the Server Certificates', '/certificates')
        listed = held.json() if held.status == 200 else []
        run.check('y.synced', 'afterwards the Media AS holds the Server Certificate that M1 has and no longer the one that M1 does not hold',
                  held.status == 200 and identifier in listed and stale not in listed, held.describe() + ' ' + held.text[:200])
        junk = world.http('AS: create a Server Certificate from a body that is not a PEM bundle', 'POST', 'http://%s:%d%s/certificates/%s:junk' % (stack.AS_HOST, stack.AS_M3_PORT, M3_ROOT, S.new_uuid()),
                          {'Content-Type': S.PEM_TYPE}, b'this is not a PEM bundle', actor='as-state')
        run.check('y.reject', 'the Media AS refuses a Server Certificate resource representation that is not a PEM-encoded X.509 certificate bundle with its private key (400 with an error message body) and holds nothing of it',
                  junk.status == 400 and junk.content_type == 'application/problem+json' and ':junk' not in world.m3_get('AS: enumerate the Server Certificates', '/certificates').text, junk.describe() + ' ' + junk.text[:120])
        run.note('y.foreign', 'a Server Certificate of the Media AS whose identifier does not start with the identifier of a Provisioning Session (it was not made by the Media AF) is %s by the Media AF' % ('kept' if foreign in listed else 'destroyed'))
        posts = [c for c in calls if c.method == 'POST' and c.path == '%s/certificates/%s' % (M3_ROOT, identifier)]
        bundle = posts[0].req_body if posts else b''
        run.check('y.create', 'the Media AF creates the Server Certificate at the Media AS with a POST at the identifier that it nominated, answered 201 (Created) with an empty body',
                  len(posts) == 1 and posts[0].status == 201 and posts[0].resp_body == b'', str([(c.method, m3_path(c), c.status) for c in calls]))
        loaded_bundle = None
        try:
            loaded_bundle = x509.load_pem_x509_certificate(bundle)
        except ValueError:
            loaded_bundle = None
        run.check('y.bundle', 'the request body is a PEM-encoded X.509 certificate bundle that includes the private key (application/x-pem-file), the certificate being the one of M1',
                  loaded_bundle is not None and loaded is not None and loaded_bundle == loaded and b'PRIVATE KEY' in bundle and posts[0].req_headers.get('content-type', '').startswith(S.PEM_TYPE),
                  (posts[0].req_headers.get('content-type') if posts else '') + ' ' + bundle[:30].decode('ascii', 'replace'))
        run.check('y.identifier', 'the identifier that the Media AF nominates at the Media AS is its own: a single path element made from the Provisioning Session and the certificate, which is not the identifier of the certificate at M1',
                  identifier != certificate and '/' not in identifier and identifier.startswith(session), identifier)
        world.m3_get('AS: enumerate the Server Certificates once more', '/certificates')
        problems = world.conformance_problems(created.exchanges + ([got] if got is not None and got.status == 200 else []) + calls)
        run.check('y.openapi', 'every request and response at M1 and M3 of this step conforms to the pinned OpenAPI files', not problems, '; '.join(problems[:3]))

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('reserve', 'The Provider reserves a Server Certificate with domain name aliases, the Media AF refuses a malformed list, a wrong upload (media type, party, certificate) and an update, and accepts the right one',
              '5.2.4.1, 5.2.4.3, 5.2.4.4, 5.2.4.6, 8.4.3 of TS 26.510')
    def step_reserve(run):
        session, made = new_session('create a Provisioning Session', SERVICES['reserve'])
        state['reserve'] = session
        reserved, certificate, csr = reserve('reserve a Server Certificate with two domain name aliases', session, ALIASES)
        post = reserved.last
        try:
            sent = json.loads(post.req_body.decode()) if post.req_body else None
        except ValueError:
            sent = None
        run.check('r.reserve.request', 'the reservation is a POST to the Server Certificates collection of the Provisioning Session with the csr query parameter and the domain name aliases in the body, a JSON array of strings',
                  post.method == 'POST' and post.path.split('?')[0] == '%s%s' % (M1_ROOT, cert_path(session)) and 'csr' in post.path.split('?')[-1] and sent == ALIASES
                  and post.req_headers.get('content-type', '').startswith('application/json'), '%s %r' % (post.describe(), post.req_body[:80]))
        run.check('r.reserve.response', 'the Media AF answers 201 (Created) with the URL of the reserved Server Certificate in the Location header and a Certificate Signing Request in the body (application/x-pem-file)',
                  post.status == 201 and bool(certificate) and post.resp_headers.get('location', '').endswith('/certificates/' + certificate) and post.content_type == S.PEM_TYPE and csr is not None,
                  '%s %s %s' % (post.describe(), post.resp_headers.get('location'), post.content_type))
        names = S.san_names(csr) if csr is not None else []
        run.check('r.reserve.san', 'the domain name aliases are included in the Certificate Signing Request using the Subject Alternative Name extension',
                  csr is not None and all(a in names for a in ALIASES), 'SAN %r' % names)
        run.check('r.reserve.first', 'the first Subject Alternative Name is the Common Name (the aliases are additional)', csr is not None and bool(names) and names[0] == S.common_name(csr), 'CN %r, SAN %r' % (S.common_name(csr) if csr is not None else '', names))
        run.check('r.reserve.no-key', 'the Media AF does not reveal the private key of the Certificate Signing Request to the Provider', b'PRIVATE KEY' not in post.resp_body and 'PRIVATE KEY' not in reserved.out, '')
        base = cert_path(session) + '?csr=true'
        bad_object = raw('reserve with an alias list that is a JSON object', 'POST', base, body=json.dumps({'alias': ALIASES[0]}).encode(), ctype='application/json')
        problem('r.malformed.object', 'a list of domain names that is not a JSON array is malformed: 400 (Bad Request) with an error message body', bad_object, 400)
        bad_item = raw('reserve with an alias list that holds a number', 'POST', base, body=json.dumps([ALIASES[0], 5]).encode(), ctype='application/json')
        problem('r.malformed.item', 'a list of domain names that holds a value that is not a string is malformed: 400 (Bad Request) with an error message body', bad_item, 400)
        bad_json = raw('reserve with a body that is not JSON', 'POST', base, body=b'[www.alias-one.example.test', ctype='application/json')
        problem('r.malformed.json', 'a body that is not JSON is malformed: 400 (Bad Request) with an error message body', bad_json, 400)
        odd = raw('reserve with a name that is not a domain name', 'POST', base, body=json.dumps(['not a domain name!']).encode(), ctype='application/json')
        run.note('r.malformed.name', 'a list with a string that is not a valid domain name is answered %d' % odd.status)
        # the certificate that the Provider generates from the request
        signed = authority.sign_request(csr) if csr is not None else None
        pem = S.pem_of(signed) if signed is not None else b''
        path = cert_path(session, certificate)
        wrong_type = raw('upload with the wrong media type', 'PUT', path, body=pem, ctype='text/plain')
        run.check('r.upload.type', 'an upload whose Content-Type is not the one that clause 8.4.3.2 gives (application/x-pem-file) is refused with 415 (Unsupported Media Type)', wrong_type.status == 415, wrong_type.describe() + ' ' + wrong_type.text[:120])
        rival_up = raw('upload by another party', 'PUT', path, client=S.RIVAL, body=pem, ctype=S.PEM_TYPE)
        run.check('r.upload.party', 'an upload by a party other than the one that reserved the Server Certificate is refused with 403 (Forbidden)', rival_up.status == 403, rival_up.describe() + ' ' + rival_up.text[:120])
        other_reserved, other, other_csr = reserve('reserve a second Server Certificate', session, ['second.example.test'])
        mismatch = raw('upload a certificate made from another request', 'PUT', path, body=S.pem_of(authority.sign_request(other_csr)) if other_csr is not None else b'', ctype=S.PEM_TYPE)
        run.check('r.upload.mismatch', 'a certificate that does not correspond to the Certificate Signing Request that the Media AF issued for the resource is refused with 403 (Forbidden)', mismatch.status == 403, mismatch.describe() + ' ' + mismatch.text[:120])
        pending = raw('retrieve before the right upload', 'GET', path, negative=False)
        run.check('r.upload.nothing', 'none of the refused uploads populated the resource: it is still without a certificate (204 with an empty body)', pending.status == 204 and pending.resp_body == b'', pending.describe())
        unreserved = raw('upload to a resource that was never reserved', 'PUT', cert_path(session, S.new_uuid()), body=pem, ctype=S.PEM_TYPE)
        run.check('r.upload.unreserved', 'an upload to a Server Certificate resource URL that has not been reserved elicits 404 (Not Found)', unreserved.status == 404, unreserved.describe() + ' ' + unreserved.text[:120])
        uploaded = cli('upload the certificate that the Provider generated', 'certificates', 'upload', world.m1_address, session, certificate, pem_file('f12-reserved.pem', signed)) if signed is not None else None
        up = uploaded.last if uploaded else None
        run.check('r.upload.ok', 'the party that reserved the resource uploads the certificate with PUT: 204 (No Content) with an empty response body',
                  up is not None and up.method == 'PUT' and up.status == 204 and up.resp_body == b'' and up.req_headers.get('content-type', '').startswith(S.PEM_TYPE), up.describe() if up else 'no upload')
        shown = cli('retrieve the certificate with the Provider', 'certificates', 'show', world.m1_address, session, certificate)
        run.check('r.retrieve', 'the Provider retrieves the Server Certificate with GET on its identifier: 200 (OK) with the uploaded X.509 certificate (application/x-pem-file) and without a private key',
                  shown.code == 0 and shown.last.method == 'GET' and shown.last.status == 200 and shown.last.content_type == S.PEM_TYPE 
                  and same_certificate(shown.last.resp_body, signed) and b'PRIVATE KEY' not in shown.last.resp_body, shown.last.describe())
        update = raw('update the Server Certificate', 'PUT', path, body=pem, ctype=S.PEM_TYPE)
        problem('r.update', 'an attempt to update a Server Certificate with PUT results in 405 (Method Not Allowed) with an error message body', update, 405)
        ok_exchanges.extend(e for e in reserved.exchanges + (uploaded.exchanges if uploaded else []) + shown.exchanges if e.path.startswith(M1_ROOT) and e.status in (200, 201, 204))
        problems = world.conformance_problems(ok_exchanges[-6:] + [bad_object, bad_item, bad_json, wrong_type, rival_up, mismatch, unreserved, update])
        run.check('r.openapi', 'the requests and responses of this step conform to the pinned OpenAPI files (an inconsistency of the specification itself is listed as such)', not problems, '; '.join(problems[:3]))

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('owner', 'Only the party that created or reserved a Server Certificate may destroy it: another party gets 405; a certificate in use gets 409; a reservation never uploaded gets 200; afterwards the Media AS has no trace of it',
              '5.2.4.7 of TS 26.510; 4.5.2.6 of TS 26.512')
    def step_owner(run):
        session, made = new_session('create a Provisioning Session', SERVICES['owner'])
        state['owner'] = session
        used, signed, csr, made_used, up = provide('a Server Certificate for the Content Hosting Configuration', session)
        unused, signed_unused, csr_unused, made_unused, up_unused = provide('a second Server Certificate', session)
        reserved, never, never_csr = reserve('reserve a Server Certificate that is never uploaded', session, ['never.example.test'])
        mark = len(world.m3_calls())
        document = S.chc_document([S.distribution('main', certificateId=used)])
        created = hosting(session, document, 'f12-owner-chc.json')
        calls = active_after(mark)
        run.check('o.chc', 'the Provider creates a Content Hosting Configuration that refers to the first Server Certificate (201) and the Media AF configures the Media AS',
                  created.last.status == 201 and any(c.method == 'POST' and m3_path(c).endswith('/active') for c in calls[mark:]), created.last.describe() + ' ' + created.out[-120:])
        identifier = '%s:%s' % (session, used)
        mark = len(world.m3_calls())
        rival = cli('destroy the Server Certificate as another party', 'certificates', 'delete', world.m1_address, session, used, client=S.RIVAL)
        run.check('o.rival.delete', 'an attempt by a party other than the one that created or reserved the Server Certificate to destroy it elicits 405 (Method Not Allowed)', rival.code != 0 and rival.last.method == 'DELETE' and rival.last.status == 405,
                  rival.last.describe() + ' ' + rival.last.text[:120])
        rival_unused = cli('destroy another Server Certificate as another party', 'certificates', 'delete', world.m1_address, session, unused, client=S.RIVAL)
        run.check('o.rival.delete-unused', 'the rule holds for any Server Certificate of the Provisioning Session, not only the one that is in use (405)', rival_unused.code != 0 and rival_unused.last.status == 405, rival_unused.last.describe())
        time.sleep(2)
        kept = raw('retrieve the certificate after the refused destroy', 'GET', cert_path(session, used), negative=False)
        held = world.m3_get('AS: enumerate the Server Certificates', '/certificates')
        after = world.m3_calls()[mark:]
        run.check('o.rival.kept', 'the refused destroy changed nothing: the Server Certificate is still returned at M1, the Media AS still holds it and the Media AF sent no DELETE for it',
                  kept.status == 200 and identifier in (held.json() if held.status == 200 else []) and not any(c.method == 'DELETE' and '/certificates/' in c.path for c in after),
                  '%s %s %s' % (kept.describe(), held.text[:120], [(c.method, m3_path(c)) for c in after][:4]))
        in_use = cli('destroy the Server Certificate that the Content Hosting Configuration refers to', 'certificates', 'delete', world.m1_address, session, used)
        problem('o.in-use', 'a Server Certificate that a Content Hosting Configuration refers to cannot be destroyed: 409 (Conflict) with an error message body', in_use.last, 409)
        reserved_delete = cli('destroy the reservation that was never uploaded', 'certificates', 'delete', world.m1_address, session, never)
        run.check('o.reserved', 'destroying a Server Certificate that has been reserved but never uploaded elicits 200 (OK) with an empty message body',
                  reserved_delete.code == 0 and reserved_delete.last.method == 'DELETE' and reserved_delete.last.status == 200 and reserved_delete.last.resp_body == b'', reserved_delete.last.describe() + ' ' + reserved_delete.last.text[:80])
        later = raw('retrieve the destroyed reservation', 'GET', cert_path(session, never), negative=False)
        run.check('o.later', 'a later operation citing the identifier of a destroyed Server Certificate results in 410 (Gone) or else 404 (Not Found) with an error message body',
                  later.status in (404, 410) and later.content_type == 'application/problem+json', later.describe() + ' ' + later.text[:120])
        run.note('o.later.status', 'the answer for the identifier of a destroyed Server Certificate is %d' % later.status)
        gone = cli('destroy the Content Hosting Configuration', 'hosting', 'delete', world.m1_address, session)
        run.check('o.chc.destroy', 'the Provider destroys the Content Hosting Configuration (200)', gone.last.status == 200, gone.last.describe())
        world.wait_m3(lambda found: any(c.method == 'DELETE' and '/content-hosting-configurations/' in c.path for c in found[mark:]), 40)
        owner = cli('destroy the Server Certificate as its owner', 'certificates', 'delete', world.m1_address, session, used)
        run.check('o.owner.delete', 'the party that created or reserved the Server Certificate destroys it once nothing refers to it: 204 (No Content) with an empty body', owner.code == 0 and owner.last.status == 204 and owner.last.resp_body == b'',
                  owner.last.describe() + ' ' + owner.last.text[:100])
        after = world.wait_m3(lambda found: any(c.method == 'DELETE' and c.path == '%s/certificates/%s' % (M3_ROOT, identifier) for c in found[mark:]), 40)
        removed = [c for c in after[mark:] if c.method == 'DELETE' and c.path == '%s/certificates/%s' % (M3_ROOT, identifier)]
        held = world.m3_get('AS: enumerate the Server Certificates', '/certificates')
        run.check('o.owner.as', 'the Media AF destroys the Server Certificate at the Media AS as well: a DELETE of its identifier answered 204 (No Content), and the Media AS no longer lists it',
                  len(removed) == 1 and removed[0].status == 204 and identifier not in (held.json() if held.status == 200 else []), '%s %s' % ([(c.method, m3_path(c), c.status) for c in after[mark:]][:6], held.text[:160]))
        again = raw('retrieve the destroyed Server Certificate', 'GET', cert_path(session, used), negative=False)
        run.check('o.owner.later', 'afterwards the identifier is no longer valid: 410 (Gone) or else 404 (Not Found) with an error message body', again.status in (404, 410) and again.content_type == 'application/problem+json', again.describe())
        problems = world.conformance_problems([e for e in created.exchanges + made_used.exchanges + gone.exchanges + owner.exchanges if e.status in (200, 201, 204) and e.path.startswith(M1_ROOT) and e.method != 'DELETE'] + after[mark:])
        run.check('o.openapi', 'the requests and responses at M1 (successful ones) and at M3 of this step conform to the pinned OpenAPI files', not problems, '; '.join(problems[:3]))

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('alias', 'A distribution configuration may nominate a domain name alias, when the Content Hosting Configuration is created: it appears in the base URL, in the Service Access Information and at M3, and cannot be changed afterwards',
              '5.2.8.2, 5.2.8.4, 8.8.3.1 of TS 26.510; 5.4.2 of TS 26.501')
    def step_alias(run):
        session, made = new_session('create a Provisioning Session', SERVICES['alias'])
        state['alias'] = session
        certificate, signed, csr, made_cert, up = provide('a Server Certificate with domain name aliases', session, ALIASES)
        names = S.san_names(csr) if csr is not None else []
        wild = ('video.' + names[0][2:]) if names and names[0].startswith('*.') else ''
        state['wild'] = wild
        run.check('a.cert', 'the Server Certificate is reserved with two aliases and uploaded (204); its first Subject Alternative Name is the wildcard that the Media AF assigns from the external service identifier',
                  up is not None and up.last.status == 204 and bool(wild), 'SAN %r' % names)
        wanted = {'one': ALIASES[0], 'two': ALIASES[1], 'wild': wild}
        distributions = [S.distribution(k, certificateId=certificate, domainNameAlias=v) for k, v in wanted.items() if v] + [S.distribution('plain', certificateId=certificate)]
        mark = len(world.m3_calls())
        created = hosting(session, S.chc_document(distributions), 'f12-alias-chc.json')
        post = created.last
        body = post.json() if post.status == 201 and post.resp_body else {}
        found = distributions_of(body)
        state['alias_chc'] = body
        run.check('a.create', 'a Content Hosting Configuration whose distribution configurations nominate different domain name aliases from among the Subject Alternative Names of one Server Certificate (one of them by wildcard matching) is created: 201 (Created)',
                  post.status == 201 and set(found) == {'one', 'two', 'wild', 'plain'} if wild else False, post.describe() + ' ' + post.text[:200])
        for key, value in wanted.items():
            entry = found.get(key, {})
            run.check('a.baseurl.' + key, 'the alias appears in the baseURL assigned by the Media AF instead of the canonical domain name, which is still assigned and is a different name (distribution %s)' % key,
                      bool(value) and host_of(entry.get('baseURL', '')) == value and bool(entry.get('canonicalDomainName')) and entry.get('canonicalDomainName') != value and entry.get('domainNameAlias') == value,
                      '%s %s %s' % (entry.get('baseURL'), entry.get('canonicalDomainName'), entry.get('domainNameAlias')))
        plain = found.get('plain', {})
        run.check('a.baseurl.plain', 'a distribution configuration without an alias has the canonical domain name in its baseURL', host_of(plain.get('baseURL', '')) == plain.get('canonicalDomainName') and bool(plain.get('canonicalDomainName')), str(plain))
        calls = active_after(mark)
        chc_post = [c for c in calls[mark:] if c.method == 'POST' and re.fullmatch(r'/3gpp-mas-configuration/v1/content-hosting-configurations/[^/]+', c.path)]
        sent = json.loads(chc_post[0].req_body.decode()) if chc_post and chc_post[0].req_body else {}
        at_as = distributions_of(sent)
        run.check('a.m3', 'the Media AF gives the Media AS the domain name aliases of the distribution configurations (the Media AS needs them for its CORS response headers)',
                  all(at_as.get(k, {}).get('domainNameAlias') == v for k, v in wanted.items() if v) and 'domainNameAlias' not in at_as.get('plain', {}), str({k: v.get('domainNameAlias') for k, v in at_as.items()}))
        position = lambda method, suffix: next((i for i, c in enumerate(calls[mark:]) if c.method == method and re.search(suffix, c.path)), -1)
        run.check('a.cert-order', 'the Media AF provisions the Server Certificate that the Content Hosting Configuration refers to at the Media AS before it provisions the configuration (the certificate is POSTed at the Media AS first, answered 201)',
                  0 <= position('POST', r'/certificates/') < position('POST', r'/content-hosting-configurations/[^/]+$') or any(c.method == 'POST' and re.search(r'/certificates/', c.path) and c.status == 201 for c in calls[:mark]), str([(c.method, m3_path(c), c.status) for c in calls][-6:]))
        sai = sai_m5('Service Access Information of the aliased service', SERVICES['alias'])
        entry_hosts = [host_of(e.get('locator', '')) for e in ((sai.json() if sai.status == 200 else {}).get('streamingAccess', {}) or {}).get('entryPoints', [])]
        run.check('a.sai', 'the Service Access Information advertises the domain name aliases to the Media Client: the Media Entry Point locators are on the alias names',
                  sai.status == 200 and all(v in entry_hosts for v in wanted.values() if v), 'hosts %s' % entry_hosts)
        cors = world.m4('%sprovisioning-session-%s/manifest.mpd' % ('http://%s/m4d/' % ALIASES[0], session), headers=['Origin: https://%s' % ALIASES[0]])
        run.note('a.cors', 'a request at M4d to the alias name http://%s/ with Origin https://%s is answered %d, Access-Control-Allow-Origin %r' % (ALIASES[0], ALIASES[0], cors.status, cors.resp_headers.get('access-control-allow-origin')))
        changed = json.loads(json.dumps(S.chc_document(distributions)))
        changed['distributionConfigurations'][0]['domainNameAlias'] = ALIASES[1]
        update = cli('update with another domain name alias', 'hosting', 'update', world.m1_address, session, S.write_json(work, 'f12-alias-update.json', changed))
        shown = cli('retrieve after the update', 'hosting', 'show', world.m1_address, session)
        after = distributions_of(shown.last.json() if shown.last.status == 200 else {})
        run.check('a.only-at-creation', 'the domain name alias is nominated when (and only when) the Content Hosting Configuration is created: an update that changes it does not change it (the alias and the baseURL are as created)',
                  after.get('one', {}).get('domainNameAlias') == ALIASES[0] and after.get('one', {}).get('baseURL') == found.get('one', {}).get('baseURL'), '%s -> %s; %s' % (update.last.describe(), update.last.text[:100], after.get('one')))
        run.note('a.update.status', 'the update that changes a domain name alias is answered %d' % update.last.status)
        problems = world.conformance_problems([e for e in made_cert.exchanges + created.exchanges + shown.exchanges if e.status in (200, 201, 204) and e.path.startswith(M1_ROOT)] + [sai])
        run.check('a.openapi', 'the requests and responses at M1 and M5 of this step conform to the pinned OpenAPI files', not problems, '; '.join(problems[:3]))

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('refusals', 'The Media AF refuses a Content Hosting Configuration that the clauses forbid, and leaves nothing of it at M1 or at the Media AS; one that it cannot accommodate gets 500 naming every property',
              '5.2.8.2, 8.8.3.1, 8.8.3.2 of TS 26.510; 5.4.2 of TS 26.501')
    def step_refusals(run):
        session, made = new_session('create a Provisioning Session', SERVICES['refuse'])
        state['refuse'] = session
        certificate, signed, csr, made_cert, up = provide('a Server Certificate', session, ALIASES)
        mark = len(world.m3_calls())
        known = set(c.path for c in world.m3_calls())

        def attempt(label: str, document: dict) -> object:
            return raw(label, 'POST', chc_url(session), body=json.dumps(document).encode(), ctype='application/json')

        def one(**more) -> dict:
            return S.chc_document([S.distribution('main', **more)])

        wrong = attempt('alias that is not a Fully-Qualified Domain Name', one(certificateId=certificate, domainNameAlias='not a valid name!'))
        problem('c.alias.syntax', 'a domainNameAlias that is not a syntactically valid Fully-Qualified Domain Name fails the creation with 400 (Bad Request) and an error message body', wrong, 400)
        no_cert = attempt('alias without a certificate', one(domainNameAlias=ALIASES[0]))
        problem('c.alias.no-certificate', 'a domainNameAlias with no certificateId fails the creation with 400 (Bad Request) and an error message body', no_cert, 400)
        other = attempt('alias that is not in the certificate', one(certificateId=certificate, domainNameAlias='other.example.test'))
        problem('c.alias.not-in-san', 'a domainNameAlias that matches none of the Subject Alternative Names of the referenced Server Certificate fails the creation with 400 (Bad Request) and an error message body', other, 400)
        unknown = attempt('certificate that does not exist', one(certificateId=S.new_uuid()))
        problem('c.cert.unknown', 'a certificateId that does not name a Server Certificate of the Provisioning Session is a reference to an invalid resource: the creation fails with 400 (Bad Request) and an error message body', unknown, 400)
        reserved_only, pending_id, pending_csr = reserve('reserve a Server Certificate that is not uploaded', session, ['pending.example.test'])
        pending = attempt('certificate that was reserved and never uploaded', one(certificateId=pending_id))
        problem('c.cert.pending', 'a certificateId that names a Server Certificate with no X.509 certificate yet (reserved, not uploaded) is not valid: the creation fails with 400 (Bad Request) and an error message body', pending, 400)
        push = attempt('alias in a distribution of mode PUSH', S.chc_document([S.distribution('down', entry=None, mode='PUSH', baseURL='http://downstream.example.test/ingest/', certificateId=certificate, domainNameAlias=ALIASES[0])],
                                                                          ingest={'mode': 'PUSH', 'protocol': S.DASH_IF_INGEST}))
        problem('c.push.alias', 'a distribution configuration of mode PUSH may not have a domainNameAlias (the Media AS is the pushing client): the creation fails with 400 (Bad Request)', push, 400)
        push_entry = attempt('entry point in a distribution of mode PUSH', S.chc_document([S.distribution('down', mode='PUSH', baseURL='http://downstream.example.test/ingest/')], ingest={'mode': 'PUSH', 'protocol': S.DASH_IF_INGEST}))
        problem('c.push.entry', 'a distribution configuration of mode PUSH may not have an entryPoint: the creation fails with 400 (Bad Request)', push_entry, 400)
        push_pull = attempt('distribution of mode PUSH with pull ingest', S.chc_document([S.distribution('down', entry=None, mode='PUSH', baseURL='http://downstream.example.test/ingest/')]))
        problem('c.push.ingest', 'a distribution configuration of mode PUSH needs the push-based ingest method in the Content Hosting Configuration: with pull ingest the creation fails with 400 (Bad Request)', push_pull, 400)
        protocol = attempt('ingest protocol that is not in the vocabulary', S.chc_document([S.distribution('main')], ingest={'mode': 'PULL', 'protocol': 'urn:example:no-such-protocol', 'baseURL': S.ORIGIN_BASE}))
        problem('c.ingest.protocol', 'an ingestConfiguration.protocol that is not a term of the content ingest protocol vocabulary fails the creation with 400 (Bad Request)', protocol, 400)
        missing = attempt('no ingest configuration', {'name': 'No ingest', 'distributionConfigurations': [S.distribution('main')]})
        problem('c.ingest.missing', 'a Content Hosting Configuration without the ingestConfiguration (cardinality 1..1) fails the creation with 400 (Bad Request)', missing, 400)
        pull_base = attempt('pull ingest without a base URL', S.chc_document([S.distribution('main')], ingest={'mode': 'PULL', 'protocol': S.HTTP_PULL}))
        problem('c.ingest.baseurl', 'pull-based ingest needs the ingest baseURL from the Media Application Provider: without it the creation fails with 400 (Bad Request)', pull_base, 400)
        networks = attempt('the same supplementary network twice', one(supplementaryDistributionNetworks=[{'distributionNetworkType': 'DISTRIBUTION_NETWORK_MBS', 'distributionMode': 'MODE_EXCLUSIVE'}, {'distributionNetworkType': 'DISTRIBUTION_NETWORK_MBS', 'distributionMode': 'MODE_DYNAMIC'}]))
        problem('c.networks.twice', 'the same DistributionNetworkType may appear at most once in supplementaryDistributionNetworks: a second one fails the creation with 400 (Bad Request)', networks, 400)
        protocol_entry = S.distribution('main')
        protocol_entry['entryPoint']['protocol'] = 'urn:3gpp:5gms:content-protocol:http-pull'
        with_protocol = attempt('entry point with a protocol', S.chc_document([protocol_entry]))
        problem('c.entry.protocol', 'the protocol property shall not be present in the entry point of a distribution configuration: the creation fails with 400 (Bad Request)', with_protocol, 400)
        empty_profiles = S.distribution('main')
        empty_profiles['entryPoint']['profiles'] = []
        profiles = attempt('entry point with an empty profiles array', S.chc_document([empty_profiles]))
        problem('c.entry.profiles', 'the profiles array of an entry point, when present, has at least one item: an empty one fails the creation with 400 (Bad Request)', profiles, 400)
        for key, path in (('slash', '/manifest.mpd'), ('scheme', 'http://example.test/manifest.mpd')):
            wrong_path = attempt('entry point path that is not relative (%s)' % key, S.chc_document([S.distribution('main', entry=path)]))
            problem('c.entry.relative.' + key, 'the relativePath of an entry point is a relative path, without a scheme or a leading forward slash: %r fails the creation with 400 (Bad Request)' % path, wrong_path, 400)
        template = attempt('template that does not exist', one(contentPreparationTemplateId=S.new_uuid()))
        problem('c.template', 'a reference to a Content Preparation Template that does not exist is a reference to an invalid resource: 400 (Bad Request) with an error message body', template, 400)
        no_locators = attempt('geo-fencing without locators', one(geoFencing={'locatorType': S.ISO3166}))
        problem('c.geo.locators', 'the locators array of geoFencing is required: without it the creation fails with 400 (Bad Request)', no_locators, 400)
        empty_locators = attempt('geo-fencing with no locator', one(geoFencing={'locatorType': S.ISO3166, 'locators': []}))
        problem('c.geo.empty', 'the locators array of geoFencing has at least one member: an empty one fails the creation with 400 (Bad Request)', empty_locators, 400)
        no_type = attempt('geo-fencing without a locator type', one(geoFencing={'locators': ['ES']}))
        problem('c.geo.type', 'the locatorType of geoFencing is required: without it the creation fails with 400 (Bad Request)', no_type, 400)
        failures = [wrong, no_cert, other, unknown, pending, push, push_entry, push_pull, protocol, missing, pull_base, networks, with_protocol, profiles, template, no_locators, empty_locators, no_type]
        # a request that is acceptable but cannot be accommodated: 500 that says which properties
        geo = [S.distribution('first', affinityGroup='g1', geoFencing={'locatorType': S.TRACKING_AREA, 'locators': ['tac-lb01.tac-hb00.tac.5gstac.mnc001.mcc001.3gppnetwork.org']}),
               S.distribution('second', affinityGroup='g2', geoFencing={'locatorType': 'urn:example:vendor-locator-type', 'locators': ['somewhere']})]
        cannot = attempt('distributions that the Media AF cannot accommodate', S.chc_document(geo))
        try:
            invalid = json.loads(cannot.resp_body.decode()).get('invalidParams') or []
        except ValueError:
            invalid = []
        text = json.dumps(invalid)
        problem('c.cannot.status', 'a Content Hosting Configuration that is acceptable but cannot be provisioned fails with 500 (Internal Server Error) and an error message body', cannot, 500)
        named = [str(i.get('param', '')) for i in invalid if isinstance(i, dict)]
        run.check('c.cannot.named', 'the failure response indicates which of the requested distributions could not be accommodated, not only the first: the geo-fencing locator type of each of the two distributions and the affinity groups are named (as JSON pointers)',
                  all(want in named for want in ('/distributionConfigurations/0/geoFencing/locatorType', '/distributionConfigurations/1/geoFencing/locatorType', '/distributionConfigurations/affinityGroup')), '%d entries: %s' % (len(invalid), text[:400]))
        groups = attempt('distributions with different affinity groups', S.chc_document([S.distribution('first', affinityGroup='g1'), S.distribution('second', affinityGroup='g2')]))
        problem('c.affinity.status', 'distributions that declare different affinity groups cannot have their service locations co-located on the one Media AS: the creation fails with 500 (Internal Server Error) and an error message body', groups, 500)
        run.check('c.affinity.named', 'the failure response names the affinityGroup property', 'affinityGroup' in json.dumps((json.loads(groups.resp_body.decode()) if groups.resp_body.startswith(b'{') else {}).get('invalidParams') or []), groups.text[:300])
        shown = cli('retrieve the Content Hosting Configuration after the refusals', 'hosting', 'show', world.m1_address, session)
        run.check('c.nothing.m1', 'a refused creation leaves the Content Hosting Configuration in an uncreated state at M1: there is none to retrieve (404)', shown.last.status == 404, shown.last.describe())
        time.sleep(1)
        after = world.m3_calls()[mark:]
        held = world.m3_get('AS: enumerate the Content Hosting Configurations', '/content-hosting-configurations')
        run.check('c.nothing.m3', 'a refused creation leaves nothing at the Media AS: the Media AF sent no Content Hosting Configuration to it and the Media AS holds none of this Provisioning Session',
                  not any('/content-hosting-configurations/' in c.path and c.method in ('POST', 'PUT') for c in after) and session not in held.text, '%s %s' % ([(c.method, m3_path(c)) for c in after][:5], held.text[:160]))
        # a Provisioning Session that is not of type MS_DOWNLINK
        body = json.dumps({'provisioningSessionType': 'MS_UPLINK', 'externalServiceId': SERVICES['uplink'], 'appId': APP_ID}).encode()
        up_session = raw('a Provisioning Session of another type', 'POST', '/provisioning-sessions', body=body, ctype='application/json', negative=False)
        uplink = up_session.json().get('provisioningSessionId', '') if up_session.status == 201 and up_session.resp_body else ''
        if uplink:
            sessions.append(uplink)
        other_type = None
        if uplink:
            other_type = raw('Content Hosting Configuration in the other Provisioning Session', 'POST', chc_url(uplink), body=json.dumps(one()).encode(), ctype='application/json')
            problem('c.type', 'creating a Content Hosting Configuration in a Provisioning Session of a type other than MS_DOWNLINK fails with 403 (Forbidden) and an error message body', other_type, 403)
        else:
            run.note('c.type', 'the Media AF did not create a Provisioning Session of type MS_UPLINK (%s): the refusal of a Content Hosting Configuration in it is not shown' % up_session.describe())
        problems = world.conformance_problems([e for e in made_cert.exchanges if e.status in (201, 204) and e.path.startswith(M1_ROOT)] + failures + [cannot, groups] + ([other_type] if other_type is not None else []))
        run.check('c.openapi', 'the error responses of this step have the media type and the structure that the pinned OpenAPI files give (ProblemDetails)', not problems, '; '.join(problems[:3]))

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('variants', 'One Content Hosting Configuration with several distributions that share one ingest, an affinity group, profiles, a nested entry point and geo-fencing: M1, M3, M4 and the Service Access Information follow',
              '5.2.8.2, 8.8.3.1 of TS 26.510; 5.4.2 of TS 26.501; 4.5.4.3 of TS 26.512')
    def step_variants(run):
        session, made = new_session('create a Provisioning Session', SERVICES['variants'])
        state['variants'] = session
        profile = 'urn:mpeg:dash:profile:isoff-live:2011'
        dash = S.distribution('dash', affinityGroup='g1', cachingConfigurations=[{'urlPatternFilter': '.*', 'cachingDirectives': {'noCache': False, 'maxAge': 600}}])
        dash['entryPoint']['profiles'] = [profile]
        share = S.distribution('share', affinityGroup='g1')
        hls = S.distribution('hls', entry='hls/master.m3u8', content_type='application/vnd.apple.mpegurl', affinityGroup='g1', geoFencing={'locatorType': S.ISO3166, 'locators': ['ES', 'FR-75']})
        bare = S.distribution('bare', entry=None)
        mark = len(world.m3_calls())
        created = hosting(session, S.chc_document([dash, share, hls, bare]), 'f12-variants-chc.json')
        post = created.last
        body = post.json() if post.status == 201 and post.resp_body else {}
        found = distributions_of(body)
        run.check('v.create', 'a Content Hosting Configuration with four distribution configurations (two formats on one ingested content, a nested entry point, a distribution without an entry point), one affinity group and geo-fencing is created: 201 (Created)',
                  post.status == 201 and set(found) == {'dash', 'share', 'hls', 'bare'}, post.describe() + ' ' + post.text[:200])
        run.check('v.pull-default', 'a distribution configuration without a mode is a distribution at M4 by pull: the Media AF assigns a canonical domain name and a baseURL (an M4 service location) to each of the four',
                  all(d.get('canonicalDomainName') and d.get('baseURL', '').startswith('http') and host_of(d['baseURL']) == d['canonicalDomainName'] for d in found.values()) and len(found) == 4, str({k: v.get('baseURL') for k, v in found.items()}))
        run.check('v.single-ingest', 'the distribution configurations share the single ingestConfiguration of the Content Hosting Configuration (one ingest baseURL, returned unchanged)',
                  body.get('ingestConfiguration', {}).get('baseURL') == S.ORIGIN_BASE and body.get('ingestConfiguration', {}).get('mode') == 'PULL', str(body.get('ingestConfiguration')))
        run.check('v.entry', 'the Media Entry Point of each distribution configuration is returned as nominated: the relative path, the content type and, for the first, the profile',
                  found.get('dash', {}).get('entryPoint') == dash['entryPoint'] and found.get('hls', {}).get('entryPoint') == hls['entryPoint'] and found.get('share', {}).get('entryPoint') == share['entryPoint']
                  and 'entryPoint' not in found.get('bare', {}), str({k: v.get('entryPoint') for k, v in found.items()}))
        shown = cli('retrieve the Content Hosting Configuration', 'hosting', 'show', world.m1_address, session)
        run.check('v.show', 'the Provider retrieves the Content Hosting Configuration with GET (200) and gets the stored representation: the name and the distribution configurations as created, with the values that the Media AF assigned',
                  shown.last.method == 'GET' and shown.last.status == 200 and shown.last.json().get('name') == 'Content hosting variants' and distributions_of(shown.last.json()) == found, shown.last.describe())
        purge_get = raw('GET on the purge sub-resource', 'GET', chc_url(session) + '/purge')
        run.check('v.methods', 'a method that the Content Hosting Provisioning API does not offer on a sub-resource (a GET of the purge operation, which is a POST) is refused with 405 (Method Not Allowed)', purge_get.status == 405, purge_get.describe() + ' ' + purge_get.text[:100])
        calls = active_after(mark)
        chc_post = [c for c in calls[mark:] if c.method == 'POST' and re.fullmatch(r'/3gpp-mas-configuration/v1/content-hosting-configurations/[^/]+', c.path)]
        sent = json.loads(chc_post[0].req_body.decode()) if chc_post and chc_post[0].req_body else {}
        at_as = distributions_of(sent)
        run.check('v.geo', 'a distribution configuration with geo-fencing of the ISO 3166 locator type (a country code and a country subdivision code) is accepted, kept at M1 and given to the Media AS unchanged: the locator type and the locators',
                  found.get('hls', {}).get('geoFencing') == hls['geoFencing'] and at_as.get('hls', {}).get('geoFencing') == hls['geoFencing'], '%s | %s' % (found.get('hls', {}).get('geoFencing'), at_as.get('hls', {}).get('geoFencing')))
        run.check('v.m3', 'the Media AF gives the Media AS the whole Content Hosting Configuration: the one ingest configuration and every distribution configuration with its own entry point and the geo-fencing',
                  len(chc_post) == 1 and chc_post[0].status == 201 and set(at_as) == {'dash', 'share', 'hls', 'bare'} and sent.get('ingestConfiguration', {}).get('baseURL') == S.ORIGIN_BASE
                  and at_as.get('hls', {}).get('geoFencing') == hls['geoFencing'] and at_as.get('dash', {}).get('entryPoint', {}).get('relativePath') == 'manifest.mpd', str(sorted(at_as)) + ' ' + str(at_as.get('hls', {}).get('geoFencing')))
        # M4: two formats on one ingested content
        one, two = found.get('dash', {}), found.get('share', {})
        first = world.m4(one.get('baseURL', 'http://none.invalid/') + 'manifest.mpd')
        second = world.m4(two.get('baseURL', 'http://none.invalid/') + 'manifest.mpd')
        origin = [r for r in world.origin_requests() if r[1] == '/chan/manifest.mpd']
        run.check('v.m4.shared', 'two distribution configurations of one Content Hosting Configuration serve the same ingested media file from their own service locations (the same bytes, fetched from the Origin at the one ingest baseURL)',
                  first.status == 200 and second.status == 200 and first.resp_body == second.resp_body and len(first.resp_body) > 0 and bool(origin), '%s %s origin %s' % (first.describe(), second.describe(), origin[:2]))
        sai = sai_m5('Service Access Information of the variants', SERVICES['variants'])
        info = sai.json() if sai.status == 200 else {}
        entries = (info.get('streamingAccess') or {}).get('entryPoints') or []
        locators = {e.get('locator') for e in entries}
        expected = {found[k].get('baseURL', '') + found[k]['entryPoint']['relativePath'] for k in ('dash', 'share', 'hls') if k in found and 'entryPoint' in found[k]}
        run.check('v.sai.list', 'the Service Access Information lists the Media Entry Points of the distribution configurations, one for each that has an entry point (the one without is not listed)',
                  sai.status == 200 and len(entries) == 3 and locators == expected, '%s %s' % (sai.describe(), sorted(locators)))
        by_locator = {e.get('locator'): e for e in entries}
        base = lambda key: found.get(key, {}).get('baseURL', '')
        run.check('v.sai.locator', 'the locator of a Media Entry Point is the baseURL of its distribution followed by the relativePath unchanged: the Media AF adds no path element in front of the relativePath (including for a nested path)',
                  bool(expected) and expected <= locators and any(l.endswith('/hls/master.m3u8') for l in locators), str(sorted(locators)))
        run.check('v.sai.contenttype', 'every Media Entry Point of the Service Access Information has the contentType of its distribution configuration and none has a protocol (the two are mutually exclusive)',
                  len(entries) == 3 and all(e.get('contentType') and 'protocol' not in e for e in entries)
                  and by_locator.get(base('hls') + 'hls/master.m3u8', {}).get('contentType') == 'application/vnd.apple.mpegurl'
                  and by_locator.get(base('dash') + 'manifest.mpd', {}).get('contentType') == 'application/dash+xml', str(entries))
        run.check('v.sai.profiles', 'the profiles of an entry point are in the Service Access Information only where the configuration has them, as a list with at least one item',
                  by_locator.get(base('dash') + 'manifest.mpd', {}).get('profiles') == [profile] and 'profiles' not in by_locator.get(base('hls') + 'hls/master.m3u8', {})
                  and 'profiles' not in by_locator.get(base('share') + 'manifest.mpd', {}), str(entries))
        problems = world.conformance_problems([e for e in created.exchanges if e.status == 201 and e.path.startswith(M1_ROOT)] + [sai] + calls)
        run.check('v.openapi', 'the requests and responses at M1, M3 and M5 of this step conform to the pinned OpenAPI files', not problems, '; '.join(problems[:3]))

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('geo', 'Geo-fencing: a distribution configuration limits access to the clients of the listed countries: the Media AF gives the zones to the Media AS and the Media AS serves a client in a listed country and refuses one outside',
              '5.2.8.2, 8.8.3.1, B.1 of TS 26.510; 7.6.4.6 of TS 26.512')
    def step_geo(run):
        session, made = new_session('create a Provisioning Session', SERVICES['geo'])
        state['geo'] = session
        mark = len(world.m3_calls())
        document = S.chc_document([S.distribution('open'), S.distribution('allow', geoFencing={'locatorType': S.ISO3166, 'locators': ['ES']}),
                                   S.distribution('deny', geoFencing={'locatorType': S.ISO3166, 'locators': ['FR', 'GB-ENG']})])
        created = hosting(session, document, 'f12-geo-chc.json')
        body = created.last.json() if created.last.status == 201 and created.last.resp_body else {}
        found = distributions_of(body)
        run.check('g.create', 'a Content Hosting Configuration whose distribution configurations limit access to countries (ISO 3166 locator type, country codes and a country subdivision code) is created: 201 (Created), the geo-fencing kept',
                  created.last.status == 201 and found.get('allow', {}).get('geoFencing') == document['distributionConfigurations'][1]['geoFencing']
                  and found.get('deny', {}).get('geoFencing') == document['distributionConfigurations'][2]['geoFencing'] and 'geoFencing' not in found.get('open', {}), created.last.describe() + ' ' + created.last.text[:200])
        calls = active_after(mark)
        chc_post = [c for c in calls[mark:] if c.method == 'POST' and re.fullmatch(r'/3gpp-mas-configuration/v1/content-hosting-configurations/[^/]+', c.path)]
        at_as = distributions_of(json.loads(chc_post[0].req_body.decode()) if chc_post and chc_post[0].req_body else {})
        run.check('g.m3', 'the Media AF gives the Media AS the locator type and the locators of each distribution configuration that has geo-fencing, and the Media AS takes the configuration (201)',
                  len(chc_post) == 1 and chc_post[0].status == 201 and at_as.get('allow', {}).get('geoFencing') == document['distributionConfigurations'][1]['geoFencing']
                  and at_as.get('deny', {}).get('geoFencing') == document['distributionConfigurations'][2]['geoFencing'] and 'geoFencing' not in at_as.get('open', {}),
                  '%s %s' % ([(c.method, m3_path(c), c.status) for c in calls[mark:]][:6], {k: v.get('geoFencing') for k, v in at_as.items()}))
        urls = {k: found.get(k, {}).get('baseURL', 'http://none.invalid/') + 'manifest.mpd' for k in ('open', 'allow', 'deny')}
        got = {k: world.m4(u) for k, u in urls.items()}
        run.check('g.open', 'a distribution configuration without geo-fencing serves the client (200)', got['open'].status == 200 and len(got['open'].resp_body) > 0, got['open'].describe())
        run.check('g.allow', 'the client is in Spain (the address ranges of the Media AS say so): a distribution configuration that lists ES serves it, with the bytes of the Origin (200)',
                  got['allow'].status == 200 and got['allow'].resp_body == got['open'].resp_body, got['allow'].describe())
        run.check('g.deny', 'a distribution configuration that lists other zones (FR, GB-ENG) does not serve the same client: access is refused (a 4xx status) and the media is not served',
                  400 <= got['deny'].status < 500 and got['deny'].resp_body != got['open'].resp_body, '%s %s' % (got['deny'].describe(), got['deny'].text[:100]))
        run.note('g.deny.status', 'the Media AS refuses a client outside the listed zones with %d' % got['deny'].status)
        problems = world.conformance_problems([e for e in created.exchanges if e.status == 201 and e.path.startswith(M1_ROOT)] + calls[mark:])
        run.check('g.openapi', 'the requests and responses at M1 and M3 of this step conform to the pinned OpenAPI files', not problems, '; '.join(problems[:3]))

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('sai-m5', 'The Service Access Information at M5 can only be retrieved: Create, Update and Destroy elicit 405, and the path elements of the M5 resource structure are routed', '9.1, 9.2.2 of TS 26.510')
    def step_sai_m5(run):
        service, session = SERVICES['variants'], state.get('variants', '')
        collection = '/service-access-information'
        member = '%s/%s' % (collection, service)
        post = world.m5_raw('create in the Service Access Information collection', 'POST', collection, {'Content-Type': 'application/json'}, b'{}', negative=True)
        run.check('s.create', 'any usage of the HTTP POST method on the Service Access Information resource collection results in 405 (Method Not Allowed)', post.status == 405, post.describe() + ' ' + post.text[:100])
        run.note('s.create.allow', 'the Allow header of that 405 is %r' % post.resp_headers.get('allow'))
        for key, method in (('put', 'PUT'), ('patch', 'PATCH'), ('delete', 'DELETE')):
            answer = world.m5_raw('%s a member of the Service Access Information collection' % method, method, member, {'Content-Type': 'application/json'} if method != 'DELETE' else None, b'{}' if method != 'DELETE' else None, negative=True)
            run.check('s.' + key, 'any usage of the HTTP %s method in relation to the URL of a member of the Service Access Information collection results in 405 (Method Not Allowed)' % method, answer.status == 405, answer.describe() + ' ' + answer.text[:100])
            run.check('s.%s.allow' % key, 'the 405 names the method that the member does allow: GET', 'GET' in answer.resp_headers.get('allow', '').upper(), 'Allow %r' % answer.resp_headers.get('allow'))
        got = sai_m5('retrieve a member of the Service Access Information collection', service)
        run.check('s.member', 'the member of the collection, named by the external service identifier, is routed and retrieved with GET: 200 (OK) with the Service Access Information', got.status == 200 and isinstance(got.json(), dict) and 'streamingAccess' in got.json(), got.describe())
        listing = world.m5_raw('retrieve the collection', 'GET', collection, negative=True)
        run.check('s.collection', 'the Service Access Information collection is a path element of the M5 resource structure that has no operation: a GET is not served (404 or 405)', listing.status in (404, 405), listing.describe())
        sessions_path = world.m5_raw('retrieve the provisioning-sessions path element', 'GET', '/provisioning-sessions', negative=True)
        run.check('s.sessions', 'the provisioning-sessions path element has no operation of its own at M5: a GET is not served (404 or 405)', sessions_path.status in (404, 405), sessions_path.describe())
        report = world.m5_raw('retrieve the consumption reporting endpoint', 'GET', '/provisioning-sessions/%s/consumption-reporting' % session, negative=True)
        run.check('s.consumption', 'the consumption-reporting endpoint under the Provisioning Session (a path element below {provisioningSessionId}) is routed and offers only POST: a GET gets 405 (Method Not Allowed) that names POST',
                  report.status == 405 and 'POST' in report.resp_headers.get('allow', '').upper(), report.describe() + ' Allow %r' % report.resp_headers.get('allow'))
        problems = world.conformance_problems([got])
        run.check('s.openapi', 'the Service Access Information that is retrieved conforms to the pinned OpenAPI files', not problems, '; '.join(problems[:3]))

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('sai-m3d', 'The Service Access Information at M3d is populated as the clause says: locationReporting present and false, and only the CMCD metrics reporting configurations; the metrics reporting endpoint is routed',
              '4.5.6 of TS 26.512; 9.1, 9.5.2 of TS 26.510')
    def step_sai_m3d(run):
        service = SERVICES['m3d']
        session, made = new_session('create a Provisioning Session with location reporting', service, '-l')
        state['m3d'] = session
        cmcd = cli('create a CMCD Metrics Reporting Configuration', 'metrics', 'create', world.m1_address, session,
                   S.write_json(work, 'f12-metrics-cmcd.json', {'scheme': CMCD_SCHEME, 'samplingPeriod': 5, 'reportingInterval': 20, 'samplePercentage': 75.5, 'reportingStartOffset': 2, 'reportingDuration': 600,
                                                                 'urlFilters': ['.*\\.mpd'], 'sliceScope': [{'sst': 1, 'sd': '000001'}], 'dataNetworkName': 'internet', 'metrics': [CMCD_METRIC],
                                                                 'positiveCrossingThresholds': {CMCD_METRIC: [2.0]}, 'negativeCrossingThresholds': {CMCD_METRIC: [0.5]}}))
        qm10 = cli('create a 3GPP DASH Metrics Reporting Configuration', 'metrics', 'create', world.m1_address, session,
                   S.write_json(work, 'f12-metrics-qm10.json', {'scheme': QM10_SCHEME, 'samplingPeriod': 10, 'metrics': [QM10_METRIC]}))
        cmcd_id = cmcd.last.json().get('metricsReportingConfigurationId', '') if cmcd.last.status == 201 else ''
        run.check('m.created', 'the Provider provisions two Metrics Reporting Configurations (CMCD and 3GPP DASH) in a Provisioning Session that asks for location reporting (201 each)', cmcd.last.status == 201 and qm10.last.status == 201, '%s %s' % (cmcd.last.describe(), qm10.last.describe()))
        at_m5 = sai_m5('Service Access Information at M5', service)
        at_m3d = m3d_sai('Service Access Information at M3d', service)
        info = at_m3d.json() if at_m3d.status == 200 and at_m3d.resp_body else {}
        run.check('m.location', 'the locationReporting property of the Service Access Information at M3d is present and set to false',
                  at_m3d.status == 200 and info.get('locationReporting') is False, at_m3d.describe() + ' ' + at_m3d.text[:200])
        run.note('m.location.m5', 'the locationReporting property of the Service Access Information at M5 is %r' % ((at_m5.json() if at_m5.status == 200 else {}).get('locationReporting')))
        configurations = info.get('clientMetricsReportingConfigurations') or []
        run.check('m.cmcd-only', 'clientMetricsReportingConfigurations at M3d holds one object for the CMCD metrics reporting configuration and none for the other scheme',
                  len(configurations) == 1 and configurations[0].get('scheme') == CMCD_SCHEME and configurations[0].get('metricsReportingConfigurationId') == cmcd_id, str(configurations)[:300])
        session2, made2 = new_session('create a Provisioning Session for a configuration of another scheme', SERVICES['m3d2'])
        qm10_only = cli('create a 3GPP DASH Metrics Reporting Configuration alone', 'metrics', 'create', world.m1_address, session2, os.path.join(work, 'f12-metrics-qm10.json'))
        none = m3d_sai('Service Access Information at M3d without a CMCD configuration', SERVICES['m3d2'])
        run.check('m.none', 'the clientMetricsReportingConfigurations property is left out at M3d when no CMCD metrics reporting configuration is provisioned (here only one of the 3GPP DASH scheme)',
                  qm10_only.last.status == 201 and none.status == 200 and 'clientMetricsReportingConfigurations' not in none.json(), '%s %s' % (none.describe(), none.text[:200]))
        route = world.m5_raw('retrieve the metrics report endpoint', 'GET', '/provisioning-sessions/%s/metrics-reporting/%s' % (session, cmcd_id), negative=True)
        run.check('m.report', 'the metrics reporting endpoint of a Metrics Reporting Configuration under the Provisioning Session is routed and offers only POST: a GET gets 405 (Method Not Allowed) that names POST',
                  route.status == 405 and 'POST' in route.resp_headers.get('allow', '').upper(), route.describe() + ' Allow %r' % route.resp_headers.get('allow'))
        problems = world.conformance_problems([e for e in cmcd.exchanges + qm10.exchanges + qm10_only.exchanges if e.status == 201 and e.path.startswith(M1_ROOT)] + [at_m5])
        run.check('m.openapi', 'the requests and responses at M1 and M5 of this step conform to the pinned OpenAPI files', not problems, '; '.join(problems[:3]))

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('destroy', 'The Provider destroys the Provisioning Sessions and the Media AS keeps only what M1 holds: no Server Certificate and no Content Hosting Configuration of these sessions', '5.2.2.6 of TS 26.510; 4.5.2.6 of TS 26.512')
    def step_destroy(run):
        puts = [c for c in world.m3_calls() if c.method == 'PUT' and '/certificates/' in c.path]
        if puts:
            run.check('p.put', 'when the Media AF replaces a Server Certificate at the Media AS it does so with a PUT to its identifier and a PEM bundle that includes the private key (application/x-pem-file), answered 200 (OK) or 204 (No Content) with an empty body',
                      all(c.req_headers.get('content-type', '').startswith(S.PEM_TYPE) and b'PRIVATE KEY' in c.req_body and c.status in (200, 204) and c.resp_body == b'' for c in puts), str([(m3_path(c), c.status) for c in puts][:4]))
        else:
            run.note('p.none', 'the Media AF sent no PUT to a Server Certificate of the Media AS in this run: the Server Certificates that it holds are not replaced when the Content Hosting Configuration is created')
        failed = []
        for session in sessions:
            done = cli('destroy the Provisioning Session', 'provisioning', 'delete', world.m1_address, session)
            if done.last.status not in (200, 204):
                failed.append(done.last.describe())
        run.check('x.destroy', 'the Provider destroys every Provisioning Session of this feature (204)', not failed and bool(sessions), '; '.join(failed[:3]) or '%d sessions' % len(sessions))
        deadline = time.time() + 90
        certificates: List[str] = []
        chcs: List[str] = []
        while time.time() < deadline:
            held = world.m3_get('AS: enumerate the Server Certificates', '/certificates')
            configured = world.m3_get('AS: enumerate the Content Hosting Configurations', '/content-hosting-configurations')
            certificates = [c for c in (held.json() if held.status == 200 else []) if any(c.startswith(s) for s in sessions)]
            chcs = [c for c in (configured.json() if configured.status == 200 else []) if any(c.startswith(s) for s in sessions)]
            if not certificates and not chcs:
                break
            time.sleep(2)
        run.check('x.synced', 'the Media AF destroys at the Media AS the Server Certificates and the Content Hosting Configurations that M1 no longer has: none of the destroyed Provisioning Sessions is left there', not certificates and not chcs, 'certificates %s, configurations %s' % (certificates, chcs))

