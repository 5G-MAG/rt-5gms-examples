# License: 5G-MAG Public License (v1.0)
# Author: Jordi J. Gimenez (5G-MAG)
# Copyright: (C) 2026 5G-MAG Association
"""Feature 4, delivery features at the Media AS (reference point M4d), configured by the Provider at M1 and pushed by the Media AF over M3.

The Media Application Provider (the m1-client command line) creates one Content Hosting Configuration whose distribution configurations carry the delivery
features: caching configurations, path rewrite rules, URL signing, a Server Certificate. The Media AF configures the Media AS over M3 (the same stack as feature 1,
no stand-in); a client (curl, openssl) then requests the content at M4d and the Origin (M2) tells what the Media AS asked of it. Each check is one outcome that a
sentence of a clause demands. The Media AS listens on the default ports of HTTP and HTTPS (80 and 443) of its loopback address, as clause 6.0.2.2 of TS 26.512 asks.
"""
import base64
import hashlib
import json
import os
import re
import subprocess
import time
from typing import Dict, List, Optional, Tuple

TITLE = 'Feature 4: delivery features at M4d (Provider, Media AF, Media AS, Origin, client)'
SPECIFICATIONS = {'TS 26.510': 'V19.2.0 (Content Hosting Configuration, table 8.8.3.1-1)', 'TS 26.512': 'V19.3.0 (M3, M4d, caching, URL signing, ingest)',
                  'TS 29.571': 'V19.8.0 (ProblemDetails, OpenAPI)'}
NOT_PROVEN = [
    'Geo-fencing (geoFencing of a distribution configuration, clause 7.6.4.6 of TS 26.512) is not built: no clause says how the Media AS learns the location of a client (clause 7.6.4.6 only names the controlled vocabulary of table B.1-1 of TS 26.510), and the '
    'namespace has no client location. The Media AS of this build decides from a table of address ranges that the operator supplies, which is an implementation choice that no sentence demands.',
    'CMCD at M4d: no sentence of the pinned clauses makes the Media AS act on a CMCD key; clause 10.5.1 of TS 26.512 puts the requirements on the Media Player, and clause 4.5.9 lets the Media AS report CMCD information to the Media AF at M3d, '
    'which is a data collection function (R4/DCAF excluded) that this lane does not run; nothing at M4d is observable without it.',
    'HTTP/3 at M4d is optional in clause 6.2.1.2 of TS 26.512 (implementations may additionally expose HTTP/2 or HTTP/3 endpoints); curl of this machine has no QUIC; the HTTP/1.1 endpoint (shall) and the negotiation of HTTP/2 (may) are exercised.',
    'The compensation for clock skew between origin and Media AS (clause 7.6.4.2 of TS 26.512 says that the 5GMSd AS shall compensate for any synchronization skew between the origin and its own clock) needs an origin whose clock is wrong; the Origin and the Media AS share the clock of this machine.',
    'The heuristics of intermediate caches and downstream clients (what a Media Player does with the Cache-Control header that the Media AS signals) are not exercised: curl does not cache.',
    'Domain name aliases and CORS (domainNameAlias), Content Preparation Templates, edge resources, multiple service locations, push ingest and low-latency ingest are outside this feature.',
    'The canonical domain names are connected to the address of the Media AS by the client (curl --connect-to); the DNS service of the 5G System is not in the chain.',
    'M1 runs over plain HTTP here (feature 5 runs M1, M5 and M3d with TLS); the requests that the Media AF sends to the Media AS over M3 are read from a passive recorder in front of the M3 port of the Media AS. Uplink, data collection, CMMF, RTC and eMBMS are outside this feature.',
]

ORG = 'org.example.m4d'
APP_ID = 'conformance.m4d'
ENTRY = 'manifest.mpd'
ENTRY_TYPE = 'application/dash+xml'
SECRET = 'conformance-secret'
CANONICAL = lambda distribution, service: '%s.%s.ms.as.3gppservices.org' % (distribution.replace('.', '-'), service.replace('.', '-'))
CLIENT_A, CLIENT_B = '127.0.0.40', '127.0.0.41'          # addresses of the client at M4d, for the check of the IP address in a signed URL
HTTP_PORT, HTTPS_PORT = 80, 443
MAX_AGE = 8                                              # the maxAge in seconds of the distribution 'cttl': long enough for wide margins on a loaded machine, short enough to wait for


def start(chain):
    """the Origin, a Media AS on the default ports of HTTP and HTTPS, the recorder at M3 and the Media AF"""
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


def base64url(data: bytes) -> str:
    """base64url of RFC 4648 clause 5, with the padding of clause 3.2"""
    return base64.urlsafe_b64encode(data).decode()


def token_of(url: str, expiry, passphrase: str, names: Dict[str, str], address: Optional[str] = None) -> str:
    """the authentication token of clause 7.6.4.5 of TS 26.512, calculated here independently of the Provider: SHA512(url&tokenExpiryName=expiry[&ipAddressName=address]&passphraseName=passphrase),
    base64url encoded. It is used to check the token that the Provider's signer makes (u.signer.formula) and to write a URL that the Provider's signer refuses to make (an expiry that is not a number)"""
    text = '%s&%s=%s' % (url, names['tokenExpiryName'], expiry)
    if address is not None:
        text += '&%s=%s' % (names['ipAddressName'], address)
    text += '&%s=%s' % (names['passphraseName'], passphrase)
    return base64url(hashlib.sha512(text.encode()).digest())


def build(run, world):
    import stack
    from observe import M1_ROOT, M3_ROOT
    state: Dict[str, object] = {}
    world.e3_state = state
    chain = world.chain
    work = world.work

    def cli(label, *arguments):
        return world.m1_cli(label, *arguments)

    def conformance(key_label: str, exchanges, key: str):
        problems = world.conformance_problems(exchanges)
        run.check(key, '%s: every request and response body conforms to the pinned OpenAPI files (%d exchanges)' % (key_label, len(exchanges)),
                  not problems, '; '.join(problems[:4]))

    def m3_path(call) -> str:
        return call.path[len(M3_ROOT):] if call.path.startswith(M3_ROOT) else call.path

    def origin_gets(mark: int, settle: float = 0.25) -> List[Tuple[str, str, int]]:
        """what the Origin has served since the mark (the length of an earlier call of this function without a mark)"""
        return world.origin_requests(settle)[mark:]

    def mark() -> int:
        return len(world.origin_requests(0.25))

    def chunk(name: str) -> bytes:
        with open(os.path.join(chain.origin_out, name), 'rb') as handle:
            return handle.read()

    def url_of(distribution: str, path: str, query: str = '') -> str:
        return state['bases'][distribution] + path + query

    def get(distribution: str, path: str, query: str = '', headers: Optional[List[str]] = None, extra: Optional[List[str]] = None):
        return world.m4(url_of(distribution, path, query), headers=headers, extra=extra)

    def signalled_ttl(exchange) -> Optional[float]:
        """the time-to-live that a response signals: Cache-Control max-age or s-maxage, else Expires minus Date; None when it signals none"""
        control = exchange.resp_headers.get('cache-control', '')
        found = re.search(r's-maxage=(\d+)', control) or re.search(r'max-age=(\d+)', control)
        if found:
            return float(found.group(1))
        if 'expires' in exchange.resp_headers and 'date' in exchange.resp_headers:
            from email.utils import parsedate_to_datetime
            try:
                return (parsedate_to_datetime(exchange.resp_headers['expires']) - parsedate_to_datetime(exchange.resp_headers['date'])).total_seconds()
            except (TypeError, ValueError):
                return None
        return None

    def signals_no_cache(exchange) -> bool:
        control = exchange.resp_headers.get('cache-control', '').lower()
        return 'no-cache' in control or 'no-store' in control or re.search(r'max-age=0\b', control) is not None

    # ---- the Content Hosting Configuration of the feature --------------------------------------------------------------------------------
    names = {'tokenName': 'tok', 'tokenExpiryName': 'exp', 'passphraseName': 'pass', 'ipAddressName': 'ip'}
    sign_dist = lambda use_ip: {'urlPattern': '.*', 'tokenName': names['tokenName'], 'passphraseName': names['passphraseName'], 'passphrase': SECRET,
                                'tokenExpiryName': names['tokenExpiryName'], 'useIPAddress': use_ip, **({'ipAddressName': names['ipAddressName']} if use_ip else {})}
    entry = {'relativePath': ENTRY, 'contentType': ENTRY_TYPE}
    caching_rules = [
        # the first rule that matches a URL applies; the most specific rules come first
        {'urlPatternFilter': r'.*missing-a-.*\.m4s$', 'cachingDirectives': {'noCache': False, 'maxAge': 60, 'statusCodeFilters': [404]}},
        {'urlPatternFilter': r'.*missing-b-.*\.m4s$', 'cachingDirectives': {'noCache': False, 'maxAge': 60}},
        {'urlPatternFilter': r'.*missing-c-.*\.m4s$', 'cachingDirectives': {'noCache': True, 'statusCodeFilters': [404]}},
        {'urlPatternFilter': r'.*stream0-00001\.m4s$', 'cachingDirectives': {'noCache': True}},
        {'urlPatternFilter': r'.*stream1-00001\.m4s$', 'cachingDirectives': {'noCache': False, 'maxAge': 3}},
        {'urlPatternFilter': r'.*\.m4s$', 'cachingDirectives': {'noCache': False, 'maxAge': 120}},
        {'urlPatternFilter': r'.*\.mpd$', 'cachingDirectives': {'noCache': False, 'maxAge': 30}},
    ]
    # distribution configurations of their own, so that each rule below is the only one that can apply to the URLs that its checks request
    default_rules = [{'urlPatternFilter': r'.*\.mpd$', 'cachingDirectives': {'maxAge': 90}}]                                  # noCache is left out: its default is false
    filter_rules = [
        {'urlPatternFilter': r'.*\.m4s$', 'cachingDirectives': {'noCache': True, 'statusCodeFilters': [404]}},
        {'urlPatternFilter': r'.*\.mpd$', 'cachingDirectives': {'noCache': False, 'maxAge': 60, 'statusCodeFilters': [404]}},
    ]
    ttl_rules = [{'urlPatternFilter': r'.*\.m4s$', 'cachingDirectives': {'noCache': False, 'maxAge': MAX_AGE}}]
    nomatch_rules = [{'urlPatternFilter': r'.*stream1-.*\.m4s$', 'cachingDirectives': {'noCache': False, 'maxAge': 60}}]      # matches the segments of one stream only
    rewrite_rules = [
        {'requestPathPattern': '^/video/$', 'mappedPath': '/'},
        {'requestPathPattern': '^/both/$', 'mappedPath': '/'},
        {'requestPathPattern': '^/both/$', 'mappedPath': '/nowhere/'},
        {'requestPathPattern': '^/deep/$', 'mappedPath': '/a/b/'},
    ]
    state['caching_rules'], state['rewrite_rules'] = caching_rules, rewrite_rules

    def hosting_document(certificate_id: str) -> Dict:
        return {
            'name': 'Delivery features',
            'ingestConfiguration': {'mode': 'PULL', 'protocol': 'urn:3gpp:5gms:content-protocol:http-pull', 'baseURL': 'http://%s:%d/chan/' % (stack.ORIGIN_HOST, stack.ORIGIN_PORT)},
            'distributionConfigurations': [
                {'distributionId': 'plain', 'entryPoint': entry},
                {'distributionId': 'cache', 'entryPoint': entry, 'cachingConfigurations': caching_rules},
                {'distributionId': 'cdefault', 'entryPoint': entry, 'cachingConfigurations': default_rules},
                {'distributionId': 'cfilter', 'entryPoint': entry, 'cachingConfigurations': filter_rules},
                {'distributionId': 'cttl', 'entryPoint': entry, 'cachingConfigurations': ttl_rules},
                {'distributionId': 'cnomatch', 'entryPoint': entry, 'cachingConfigurations': nomatch_rules},
                {'distributionId': 'rewrite', 'pathRewriteRules': rewrite_rules},
                {'distributionId': 'sign', 'urlSignature': sign_dist(False)},
                {'distributionId': 'secure', 'entryPoint': entry, 'certificateId': certificate_id},
            ],
        }

    def provider_signature(passphrase: str = SECRET, use_ip: bool = False, signature_names: Optional[Dict[str, str]] = None):
        """the URL signer of the Provider (MediaURLSignature of the Provider that this run uses) for the urlSignature that the Provider sent at M1"""
        import provider_signer
        given = signature_names or names
        return provider_signer.signature(world.config.provider_dir, '.*', given['tokenName'], given['passphraseName'], passphrase, given['tokenExpiryName'], use_ip,
                                         given.get('ipAddressName') if use_ip else None)

    def signed_url(distribution: str, path: str, expiry=None, address: Optional[str] = None, passphrase: str = SECRET, signed_for: Optional[str] = None, base: Optional[str] = None,
                   signature_names: Optional[Dict[str, str]] = None) -> str:
        """the URL that the Provider's application gives to the player: the query is exp=<seconds since 1970>&tok=<base64url token>, made by the signer of the Provider; an address
        makes the token depend on it (useIPAddress true), a passphrase or a path other than the one requested makes a token that the Media AS has to refuse"""
        base = base or state['bases'][distribution]
        given = signature_names or names
        expiry = int(time.time()) + 600 if expiry is None else expiry
        target = base + (signed_for if signed_for is not None else path)
        if not isinstance(expiry, int):
            # the signer of the Provider makes no token for an expiry that is not a number of seconds: the URL of that refusal case is written by hand
            return '%s%s?%s=%s&%s=%s' % (base, path, given['tokenExpiryName'], expiry, given['tokenName'], token_of(target, expiry, passphrase, given, address))
        signer = provider_signature(passphrase, use_ip=address is not None, signature_names=given)
        return '%s%s?%s' % (base, path, signer.query(target, expiry, address))

    def request(url: str, source: str = CLIENT_A):
        return world.m4(url, extra=['--interface', source])

    def extra_session(service: str, distributions: List[Dict]) -> Tuple[str, Dict[str, str], str]:
        """a further Provisioning Session with its own Content Hosting Configuration (pull ingest from the Origin): (session, base URL of each distribution, answer of the creation)"""
        created = cli('create a Provisioning Session for ' + service, 'provisioning', 'create', world.m1_address, service, APP_ID)
        session = created.last.json().get('provisioningSessionId', '') if created.code == 0 and created.last.resp_body else ''
        document = {'name': 'Delivery features, ' + service,
                    'ingestConfiguration': {'mode': 'PULL', 'protocol': 'urn:3gpp:5gms:content-protocol:http-pull', 'baseURL': 'http://%s:%d/chan/' % (stack.ORIGIN_HOST, stack.ORIGIN_PORT)},
                    'distributionConfigurations': distributions}
        path = os.path.join(work, 'hosting-%s.json' % service)
        with open(path, 'w') as handle:
            json.dump(document, handle)
        chc = cli('create the Content Hosting Configuration for ' + service, 'hosting', 'create', world.m1_address, session, path)
        body = chc.last.json() if chc.code == 0 and chc.last.resp_body else {}
        bases = {d['distributionId']: d.get('baseURL', '') for d in body.get('distributionConfigurations', [])}
        world.wait_m3(lambda found: any(c.method == 'POST' and m3_path(c).endswith('/active') and session in c.path for c in found) or len(found) > 400)
        state.setdefault('extra_sessions', []).append(session)
        return session, bases, '%s %s' % (chc.last.describe(), chc.last.text[:160])

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('provision', 'The Provider provisions a Server Certificate and a Content Hosting Configuration with caching, path rewrite and URL signing; the Media AF passes them to the Media AS over M3',
              '5.2.8.2, 5.2.8.3, 8.8.3.1 of TS 26.510; 4.5.4.1 to 4.5.4.4, 6.0.2.2 of TS 26.512')
    def step_provision(run):
        from cryptography import x509
        from cryptography.hazmat.primitives import serialization
        import tls_fixture
        m3_mark = len(world.m3_calls())
        created = cli('create a Provisioning Session', 'provisioning', 'create', world.m1_address, ORG, APP_ID)
        run.equal('p.session', 'the Provider creates a Provisioning Session', 0, created.code)
        session = state['session'] = created.last.json().get('provisioningSessionId', '')
        world.warm_session = session
        reserved = cli('reserve a Server Certificate', 'certificates', 'create', world.m1_address, session, '--csr')
        run.equal('p.cert.reserve', 'the Provider reserves a Server Certificate and receives a Certificate Signing Request', (0, 201), (reserved.code, reserved.last.status))
        certificate_id = state['certificate'] = reserved.last.location_id()
        authority = state['authority'] = tls_fixture.Authority()
        ca_path = authority.write_certificate(os.path.join(work, 'ca.pem'))
        csr = x509.load_pem_x509_csr(reserved.last.resp_body)
        signed = state['signed'] = authority.sign_request(csr)
        pem_path = os.path.join(work, 'server.pem')
        with open(pem_path, 'wb') as handle:
            handle.write(signed.public_bytes(serialization.Encoding.PEM))
        uploaded = cli('upload the signed certificate', 'certificates', 'upload', world.m1_address, session, certificate_id, pem_path)
        run.equal('p.cert.upload', 'the Provider uploads the signed certificate (204)', (0, 204), (uploaded.code, uploaded.last.status))

        document = hosting_document(certificate_id)
        path = os.path.join(work, 'hosting-create.json')
        with open(path, 'w') as handle:
            json.dump(document, handle)
        chc = cli('create the Content Hosting Configuration', 'hosting', 'create', world.m1_address, session, path)
        post = chc.last
        run.check('p.create.status', 'the creation of a Content Hosting Configuration with one distribution configuration for each delivery feature is answered 201 (Created)',
                  chc.code == 0 and post.status == 201, '%s; %s' % (post.describe(), post.text[:200]))
        body = post.json() if post.resp_body else {}
        distributions = {d.get('distributionId'): d for d in body.get('distributionConfigurations', [])}
        state['bases'] = {k: v.get('baseURL', '') for k, v in distributions.items()}
        run.check('p.create.names', 'every distribution configuration is given its canonical domain name {modifiedDistributionId}.{modifiedExternalServiceId}.ms.as.3gppservices.org and a service location base URL on it',
                  set(distributions) == set(d['distributionId'] for d in document['distributionConfigurations'])
                  and all(d.get('canonicalDomainName') == CANONICAL(k, ORG) and re.sub(r'^https?://([^/:]+).*$', r'\1', d.get('baseURL', '')) == CANONICAL(k, ORG)
                          for k, d in distributions.items()), str({k: d.get('baseURL') for k, d in distributions.items()}))
        state['bases']['secure'] = state['bases'].get('secure', '')
        run.check('p.create.echo', 'the properties that the Provider provisioned (caching configurations, path rewrite rules, URL signature, certificate reference) are returned in the representation',
                  all(distributions.get(d['distributionId'], {}).get(key) == d[key] for d in document['distributionConfigurations'] for key in ('cachingConfigurations', 'pathRewriteRules', 'urlSignature', 'certificateId') if key in d),
                  post.text[:300])
        calls = world.wait_m3(lambda found: any(c.method == 'POST' and m3_path(c).endswith('/active') for c in found[m3_mark:]))[m3_mark:]
        chc_calls = [c for c in calls if c.method == 'POST' and re.fullmatch(r'/3gpp-mas-configuration/v1/content-hosting-configurations/[^/]+', c.path)]
        sent = json.loads(chc_calls[0].req_body.decode()) if chc_calls and chc_calls[0].req_body else {}
        state['chc_id'] = chc_calls[0].path.rsplit('/', 1)[-1] if chc_calls else ''
        state['m3_document'] = sent
        held = {d.get('distributionId'): d for d in sent.get('distributionConfigurations', [])}
        run.check('p.m3.create', 'the Media AF creates the Content Hosting Configuration at the Media AS with POST over M3, answered 201 (Created), and activates it',
                  len(chc_calls) == 1 and chc_calls[0].status == 201 and any(c.method == 'POST' and m3_path(c).endswith('/active') and c.status in (202, 204) for c in calls),
                  str([(c.method, m3_path(c), c.status) for c in calls]))
        run.check('p.m3.features', 'the Media AS receives each distribution configuration with the caching configurations, path rewrite rules and URL signature as the Provider provisioned them',
                  all(held.get(d['distributionId'], {}).get(key) == d[key] for d in document['distributionConfigurations'] for key in ('cachingConfigurations', 'pathRewriteRules', 'urlSignature') if key in d),
                  str({k: {x: v.get(x) for x in ('cachingConfigurations', 'pathRewriteRules', 'urlSignature') if x in v} for k, v in held.items()})[:400])
        active = world.m3_get('AS: interrogate the state', '/content-hosting-configurations/%s/active' % state['chc_id'])
        run.check('p.as.active', 'the Media AS holds the configuration as active (200, JSON true)', active.status == 200 and active.json() is True, active.describe() + ' ' + active.text)
        # the service locations on the default ports of HTTP and HTTPS
        reachable = {}
        for port in (HTTP_PORT, HTTPS_PORT):
            try:
                import socket
                socket.create_connection((stack.AS_HOST, port), timeout=3).close()
                reachable[port] = True
            except OSError as err:
                reachable[port] = str(err)
        run.check('p.ports', 'the Media AS exposes its M4 service locations on the default listening ports of HTTP (80) and HTTPS (443)', reachable == {HTTP_PORT: True, HTTPS_PORT: True}, str(reachable))
        conformance('Content Hosting', reserved.exchanges + uploaded.exchanges + chc.exchanges + calls + [active], 'p.openapi')

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('caching', 'Caching configurations at M4d: the URL pattern filter selects the directives (the first match applies), noCache and maxAge decide what the Media AS keeps and signals, '
              'the status code filter limits the directives, and a URL that no pattern matches gets the directives of the origin', '7.6.4.2 of TS 26.512; 8.8.3.1 and 7.3.3.13 of TS 26.510',
              requires=['provision'])
    def step_caching(run):
        # 1. a distribution configuration without caching configurations: no pattern matches, so the directives that the origin sent are applied
        manifest, init = chunk(ENTRY), chunk('init-stream0.m4s')
        m = mark()
        first, second = get('plain', ENTRY), get('plain', ENTRY)
        seen = origin_gets(m)
        run.check('c.up.nocache', 'with no caching configuration the directives of the upstream ingest source apply: a manifest that the Origin marks no-cache is not kept, so the Origin is asked for it again',
                  first.status == 200 and second.status == 200 and first.resp_body == manifest and len([s for s in seen if s[1] == '/chan/' + ENTRY]) == 2, str(seen))
        m = mark()
        first, second = get('plain', 'init-stream0.m4s'), get('plain', 'init-stream0.m4s')
        seen = origin_gets(m)
        run.check('c.up.cached', 'with no caching configuration an object that the Origin marks as cacheable for a year is cached: the Origin is asked for it once',
                  first.status == 200 and second.status == 200 and first.resp_body == init and len(seen) == 1, str(seen))

        # 2. the first matching caching configuration applies
        m = mark()
        a1, a2 = get('cache', 'chunk-stream0-00001.m4s'), get('cache', 'chunk-stream0-00001.m4s')
        seen = origin_gets(m)
        run.check('c.first-match', 'a URL that two patterns match gets the directives of the first one (noCache, listed before the one with maxAge 120): the Origin is asked for it twice',
                  a1.status == 200 and a2.status == 200 and a1.resp_body == chunk('chunk-stream0-00001.m4s') and len(seen) == 2, str(seen))
        run.check('c.nocache.signal', 'a media resource with noCache true is served with a Cache-Control header that tells downstream clients not to cache it (no-cache, no-store or max-age=0)',
                  signals_no_cache(a1) and signals_no_cache(a2), '%r / %r' % (a1.resp_headers.get('cache-control'), a2.resp_headers.get('cache-control')))
        m = mark()
        b1, b2 = get('cache', 'chunk-stream0-00002.m4s'), get('cache', 'chunk-stream0-00002.m4s')
        seen = origin_gets(m)
        run.check('c.maxage.cached', 'a media resource with noCache false and maxAge 120 is cached by the Media AS: the Origin is asked for it once',
                  b1.status == 200 and b2.status == 200 and b1.resp_body == chunk('chunk-stream0-00002.m4s') and len(seen) == 1, str(seen))
        ttl1, ttl2 = signalled_ttl(b1), signalled_ttl(b2)
        run.check('c.maxage.signal', 'the time-to-live period that the Media AS signals at M4d for it is the maxAge of the caching configuration (Cache-Control max-age or Expires; at most 120 s, and the cached answer not much less)',
                  ttl1 is not None and ttl2 is not None and 100 <= ttl1 <= 120 and 100 <= ttl2 <= 120, 'first %r (%r), second %r (%r)' % (ttl1, b1.resp_headers.get('cache-control'), ttl2, b2.resp_headers.get('cache-control')))
        # the caching configuration of the Provider overwrites what the Origin says (the Origin marks a manifest no-cache)
        m = mark()
        c1, c2 = get('cache', ENTRY), get('cache', ENTRY)
        seen = origin_gets(m)
        run.check('c.overwrite', 'the caching directives of the Provider may overwrite those of the origin: a manifest that the Origin marks no-cache is cached for the maxAge of the matching configuration (30 s)',
                  c1.status == 200 and c2.status == 200 and c1.resp_body == manifest and len(seen) == 1, str(seen))
        ttl = signalled_ttl(c1)
        run.check('c.overwrite.signal', 'and it is signalled with that time-to-live (max-age 30)', ttl is not None and 20 <= ttl <= 30, 'ttl %r, Cache-Control %r' % (ttl, c1.resp_headers.get('cache-control')))

        # 3. the status code filter
        for name, kind in (('missing-a-1.m4s', 'filter 404'), ('missing-b-1.m4s', 'no filter'), ('missing-c-1.m4s', 'noCache, filter 404')):
            m = mark()
            r1, r2 = get('cache', name), get('cache', name)
            seen = origin_gets(m)
            state['status_' + kind] = (r1.status, r2.status, len(seen))
        got = state['status_filter 404']
        run.check('c.status.listed', 'directives with statusCodeFilters [404] apply to an origin response with status 404 (maxAge 60: cached, the Origin is asked once; the status reaches the client)',
                  got == (404, 404, 1), str(got))
        got = state['status_no filter']
        run.check('c.status.all', 'directives without statusCodeFilters apply to every origin response status code: the 404 of the Origin is cached for the maxAge too (asked once)',
                  got == (404, 404, 1), str(got))
        got = state['status_noCache, filter 404']
        run.check('c.status.nocache', 'noCache with statusCodeFilters [404] keeps the 404 of the Origin out of the cache: the Origin is asked every time',
                  got == (404, 404, 2), str(got))

        # 4. the time-to-live runs out at the ingest time plus maxAge
        m = mark()
        t0 = time.time()
        d1 = get('cache', 'chunk-stream1-00001.m4s')
        time.sleep(1.0)
        d2 = get('cache', 'chunk-stream1-00001.m4s')
        within = origin_gets(m)
        ttl = signalled_ttl(d1)
        run.check('c.ttl.within', 'a media resource with maxAge 3 is cached for at least that period: the Origin is asked once for two requests one second apart, and the time-to-live signalled is at most 3',
                  d1.status == 200 and d2.status == 200 and len(within) == 1 and ttl is not None and ttl <= 3, '%s ttl %r' % (within, ttl))
        time.sleep(max(0.0, 4.2 - (time.time() - t0)))
        d3 = get('cache', 'chunk-stream1-00001.m4s')
        after = origin_gets(m)
        run.check('c.ttl.stale', 'after ingest time plus maxAge the resource is stale and is not served from the cache of the Media AS: the Origin is asked again (clause says "should not")',
                  d3.status == 200 and d3.resp_body == chunk('chunk-stream1-00001.m4s') and len(after) == 2, str(after))

    # ------------------------------------------------------------------------------------------------------------------------------------
    def origin_cache_control(name: str) -> str:
        """the Cache-Control header that the Origin itself gives for a file (a request to the Origin before the mark of the check that follows)"""
        got = world.http('read the directives of the Origin for ' + name, 'GET', 'http://%s:%d/chan/%s' % (stack.ORIGIN_HOST, stack.ORIGIN_PORT, name), actor='client', record=False)
        return {k.lower(): v for k, v in got.resp_headers.items()}.get('cache-control', '')

    @run.step('caching-default', 'A caching configuration whose cachingDirectives leave out noCache: the default is false, so the Media AS keeps the resource for the maxAge and signals the time-to-live '
              'instead of marking it not to be cached', '7.3.3.13 of TS 26.510; 8.8.3.1 of TS 26.510; 7.6.4.2 of TS 26.512', requires=['provision'])
    def step_caching_default(run):
        manifest = chunk(ENTRY)
        held = {d.get('distributionId'): d for d in state['m3_document'].get('distributionConfigurations', [])}
        received = [c.get('cachingDirectives') for c in held.get('cdefault', {}).get('cachingConfigurations', [])]
        run.note('cd.m3', 'the Media AS received the caching directives %s over M3 for the distribution whose rule leaves out noCache' % json.dumps(received))
        m = mark()
        first, second = get('cdefault', ENTRY), get('cdefault', ENTRY)
        seen = origin_gets(m)
        # the Origin marks the manifest no-cache: only a rule that does not mean noCache true can have it kept
        run.check('cd.cached', 'a caching configuration with maxAge 90 and no noCache is applied as noCache false: a manifest that the Origin marks no-cache is kept by the Media AS, the Origin is asked for it once',
                  first.status == 200 and second.status == 200 and first.resp_body == manifest and len(seen) == 1, str(seen))
        ttl_first, ttl_second = signalled_ttl(first), signalled_ttl(second)
        run.check('cd.signal', 'and the Media AS signals the time-to-live of the rule (at most 90 s, not much less) and does not mark the resource no-cache, no-store or max-age=0',
                  ttl_first is not None and ttl_second is not None and 80 <= ttl_first <= 90 and 80 <= ttl_second <= 90 and not signals_no_cache(first) and not signals_no_cache(second),
                  'first %r (%r), second %r (%r)' % (ttl_first, first.resp_headers.get('cache-control'), ttl_second, second.resp_headers.get('cache-control')))

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('caching-filter', 'The statusCodeFilters of a caching configuration limit its cachingDirectives to those origin status codes: an origin answer with another status code is not given '
              'the directives of the rule, the directives of the origin apply to it', '7.3.3.13 of TS 26.510; 8.8.3.1 of TS 26.510; 7.6.4.2 of TS 26.512', requires=['provision'])
    def step_caching_filter(run):
        manifest, segment, missing_segment, missing_manifest = chunk(ENTRY), 'chunk-stream0-00002.m4s', 'chunk-stream0-00999.m4s', 'missing-manifest.mpd'
        origin_segment, origin_manifest = origin_cache_control(segment), origin_cache_control(ENTRY)
        run.check('cf.origin', 'the Origin marks the media segment cacheable for a long time and the manifest no-cache (the premise of the checks that follow)',
                  'max-age=31536000' in origin_segment and 'no-cache' in origin_manifest, '%r, %r' % (origin_segment, origin_manifest))
        # a rule with noCache true and statusCodeFilters [404]: the 200 of a segment under the same pattern is outside the filter
        m = mark()
        ok_first, ok_second = get('cfilter', segment), get('cfilter', segment)
        seen = origin_gets(m)
        run.check('cf.200.seg', 'a rule with noCache true and statusCodeFilters [404] does not apply to an origin answer 200 under the same pattern: the segment is not marked as not to be cached',
                  ok_first.status == 200 and ok_second.status == 200 and ok_first.resp_body == chunk(segment) and not signals_no_cache(ok_first) and not signals_no_cache(ok_second),
                  'Cache-Control %r and %r; Origin %r' % (ok_first.resp_headers.get('cache-control'), ok_second.resp_headers.get('cache-control'), origin_segment))
        run.check('cf.200.seg.kept', 'and, as the Origin directs for an answer that the rule does not cover (the choice of the test, see the README), the segment is kept by the Media AS: the Origin is asked for it once',
                  len(seen) == 1, str(seen))
        m = mark()
        gone_first, gone_second = get('cfilter', missing_segment), get('cfilter', missing_segment)
        seen = origin_gets(m)
        run.check('cf.404.seg', 'the same rule does apply to an origin answer 404 under that pattern: it is not kept, the Origin is asked every time, and the Media AS marks it so',
                  gone_first.status == 404 and gone_second.status == 404 and len(seen) == 2 and signals_no_cache(gone_first) and signals_no_cache(gone_second),
                  '%s; %r' % (seen, gone_first.resp_headers.get('cache-control')))
        # a rule with maxAge 60, noCache false and statusCodeFilters [404]: the 200 of the manifest, which the Origin marks no-cache, is outside the filter
        m = mark()
        manifest_first, manifest_second = get('cfilter', ENTRY), get('cfilter', ENTRY)
        seen = origin_gets(m)
        ttl_first, ttl_second = signalled_ttl(manifest_first), signalled_ttl(manifest_second)
        run.check('cf.200.mpd', 'a rule with noCache false, maxAge 60 and statusCodeFilters [404] does not apply to an origin answer 200 under the same pattern: the time-to-live of the rule is not signalled for the manifest',
                  manifest_first.status == 200 and manifest_second.status == 200 and manifest_first.resp_body == manifest and (ttl_first is None or ttl_first < 30) and (ttl_second is None or ttl_second < 30),
                  'Cache-Control %r and %r' % (manifest_first.resp_headers.get('cache-control'), manifest_second.resp_headers.get('cache-control')))
        run.check('cf.200.mpd.origin', 'and, as the Origin directs for an answer that the rule does not cover (the choice of the test, see the README), the manifest that the Origin marks no-cache is not kept: the Origin is asked for it twice',
                  len(seen) == 2, '%s; Origin %r' % (seen, origin_manifest))
        m = mark()
        absent_first, absent_second = get('cfilter', missing_manifest), get('cfilter', missing_manifest)
        seen = origin_gets(m)
        run.check('cf.404.mpd', 'the same rule does apply to an origin answer 404 under that pattern: the 404 is kept for the maxAge, the Origin is asked once',
                  absent_first.status == 404 and absent_second.status == 404 and len(seen) == 1, str(seen))

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('caching-nomatch', 'A distribution configuration that has caching configurations, none of which matches the requested URL: the caching directives that were received from the origin apply',
              '7.6.4.2 of TS 26.512; 8.8.3.1 of TS 26.510', requires=['provision'])
    def step_caching_nomatch(run):
        manifest, segment, other_segment = chunk(ENTRY), 'init-stream0.m4s', 'chunk-stream1-00002.m4s'
        origin_segment, origin_manifest = origin_cache_control(segment), origin_cache_control(ENTRY)
        run.check('cn.origin', 'the Origin marks the manifest no-cache and the init segment cacheable for a long time (the premise of the checks that follow)', 'no-cache' in origin_manifest and 'max-age=31536000' in origin_segment,
                  '%r, %r' % (origin_manifest, origin_segment))
        # the one rule of the distribution matches the segments of stream 1: it is in force, which is what makes the other URLs a case of no match
        m = mark()
        rule_first, rule_second = get('cnomatch', other_segment), get('cnomatch', other_segment)
        seen = origin_gets(m)
        ttl_first, ttl_second = signalled_ttl(rule_first), signalled_ttl(rule_second)
        run.check('cn.rule', 'the one caching configuration of the distribution (maxAge 60 for the segments of stream 1) is in force: such a segment is kept and its time-to-live is signalled (at most 60 s, not much less)',
                  rule_first.status == 200 and rule_second.status == 200 and len(seen) == 1 and ttl_first is not None and ttl_second is not None and 40 <= ttl_first <= 60 and 40 <= ttl_second <= 60,
                  '%s; %r %r' % (seen, ttl_first, ttl_second))
        m = mark()
        miss_first, miss_second = get('cnomatch', ENTRY), get('cnomatch', ENTRY)
        seen = origin_gets(m)
        ttl_miss = [signalled_ttl(miss_first), signalled_ttl(miss_second)]
        run.check('cn.manifest', 'a manifest that no caching configuration of the distribution matches gets the directives of the Origin (no-cache): it is not kept by the Media AS, the Origin is asked for it twice, '
                  'and the time-to-live of the other rule (60 s) is not signalled for it',
                  miss_first.status == 200 and miss_second.status == 200 and miss_first.resp_body == manifest and len(seen) == 2 and all(t is None or t < 30 for t in ttl_miss),
                  '%s; Cache-Control %r and %r; Origin %r' % (seen, miss_first.resp_headers.get('cache-control'), miss_second.resp_headers.get('cache-control'), origin_manifest))
        m = mark()
        init_first, init_second = get('cnomatch', segment), get('cnomatch', segment)
        seen = origin_gets(m)
        ttl_init = [signalled_ttl(init_first), signalled_ttl(init_second)]
        run.check('cn.segment', 'a segment that no caching configuration matches gets the directives of the Origin (cacheable for a year): it is kept, the Origin is asked for it once, and the maxAge of the rule that matches other '
                  'URLs (60 s) is not signalled for it',
                  init_first.status == 200 and init_second.status == 200 and init_first.resp_body == chunk(segment) and len(seen) == 1 and all(t is None or t > 60 for t in ttl_init),
                  '%s; Cache-Control %r and %r; Origin %r' % (seen, init_first.resp_headers.get('cache-control'), init_second.resp_headers.get('cache-control'), origin_segment))

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('caching-ttl', 'The maxAge of a caching configuration counts from the time the Media AS ingested the resource, not from the last access: an access at 0.6 times the maxAge does not extend '
              'the period, and the time-to-live that the Media AS signals goes down', '8.8.3.1 of TS 26.510; 7.6.4.2 of TS 26.512', requires=['provision'])
    def step_caching_ttl(run):
        # probes at the ingest, at ingest + 0.6 x maxAge and at ingest + 1.2 x maxAge; a reading of "relative to the last access" would still serve the resource at the third probe (0.6 x maxAge after
        # the second one). The margins are wide because the machine is loaded; a run whose second probe came late (more than 0.6 x maxAge + 1 s after the first answer) is repeated with another segment.
        names_to_try = ['chunk-stream1-00002.m4s', 'chunk-stream1-00003.m4s', 'chunk-stream0-00002.m4s']
        outcome = None
        for attempt, name in enumerate(names_to_try, 1):
            m = mark()
            first = get('cttl', name)
            began = time.time()
            at_ingest = origin_gets(m)
            time.sleep(max(0.0, began + 0.6 * MAX_AGE - time.time()))
            gap_second = time.time() - began
            second = get('cttl', name)
            after_second = origin_gets(m)
            time.sleep(max(0.0, began + 1.2 * MAX_AGE - time.time()))
            gap_third = time.time() - began
            third = get('cttl', name)
            after_third = origin_gets(m)
            outcome = (name, first, second, third, at_ingest, after_second, after_third, gap_second, gap_third)
            if gap_second <= 0.6 * MAX_AGE + 1.0:
                break
        name, first, second, third, at_ingest, after_second, after_third, gap_second, gap_third = outcome
        timing = 'maxAge %d s, probes %.1f s and %.1f s after the first answer, %d attempt(s)' % (MAX_AGE, gap_second, gap_third, attempt)
        ttl_first, ttl_second, ttl_third = signalled_ttl(first), signalled_ttl(second), signalled_ttl(third)
        run.check('ct.hit', 'a resource with maxAge %d is served from the cache of the Media AS at 0.6 times the maxAge after its ingest: the Origin has been asked for it once' % MAX_AGE,
                  first.status == 200 and second.status == 200 and second.resp_body == chunk(name) and len(at_ingest) == 1 and len(after_second) == 1, '%s; %s' % (after_second, timing))
        run.check('ct.signal.down', 'the time-to-live that the Media AS signals is relative to the ingest: it is the maxAge at the ingest and lower, by about the time that has passed, in the answer at 0.6 times the maxAge',
                  ttl_first is not None and ttl_second is not None and MAX_AGE - 2 <= ttl_first <= MAX_AGE and 0 <= ttl_second <= ttl_first - max(1, int(gap_second) - 1),
                  '%s; first %r (%r), second %r (%r)' % (timing, ttl_first, first.resp_headers.get('cache-control'), ttl_second, second.resp_headers.get('cache-control')))
        run.check('ct.stale', 'at 1.2 times the maxAge after the ingest, which is 0.6 times the maxAge after the last access, the resource is stale and the Origin is asked again (the period was not extended by the access in between)',
                  third.status == 200 and third.resp_body == chunk(name) and len(after_third) == 2, '%s; %s' % (after_third, timing))
        run.check('ct.signal.restart', 'the new ingest starts a new period: the answer that the Origin was asked for signals a time-to-live near the maxAge again, higher than that of the answer before it',
                  ttl_third is not None and ttl_second is not None and ttl_third > ttl_second and MAX_AGE - 3 <= ttl_third <= MAX_AGE, '%s; third %r (%r)' % (timing, ttl_third, third.resp_headers.get('cache-control')))

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('rewrite', 'Request path rewrite at M4d: the path rewrite rules are applied in order to the path after the distribution base URL, the first matching rule applies, '
              'the mapped path replaces the matched portion, the leaf is kept and the Origin is asked for the rewritten path', '8.2 of TS 26.512; 8.8.3.1 of TS 26.510', requires=['provision'])
    def step_rewrite(run):
        def served(path: str):
            m = mark()
            got = get('rewrite', path)
            return got, origin_gets(m)

        got, seen = served('video/chunk-stream1-00002.m4s')
        run.check('w.mapped', 'the portion of the request path that requestPathPattern matches (/video/) is replaced with mappedPath (/): the Origin is asked for the ingest base URL and the leaf, and the media resource reaches the client',
                  got.status == 200 and got.resp_body == chunk('chunk-stream1-00002.m4s') and seen == [('GET', '/chan/chunk-stream1-00002.m4s', 200)], '%s %s' % (got.describe(), seen))
        got, seen = served('video/' + ENTRY)
        run.check('w.leaf', 'any leaf path element of the original request is kept after the mapped path: the manifest requested below /video/ is the manifest of the Origin',
                  got.status == 200 and got.resp_body == chunk(ENTRY) and seen == [('GET', '/chan/' + ENTRY, 200)], '%s %s' % (got.describe(), seen))
        got, seen = served('both/chunk-stream1-00003.m4s')
        run.check('w.first', 'when two rules match the path only the first one, in the order of the array, is applied: /both/ is mapped to / and not to /nowhere/',
                  got.status == 200 and got.resp_body == chunk('chunk-stream1-00003.m4s') and seen == [('GET', '/chan/chunk-stream1-00003.m4s', 200)], '%s %s' % (got.describe(), seen))
        got, seen = served('deep/chunk-stream0-00001.m4s')
        run.check('w.deeper', 'a mapped path with several segments (/a/b/) is concatenated with the ingest base URL: the Origin is asked for /chan/a/b/ and the leaf, and its 404 reaches the client',
                  got.status == 404 and seen == [('GET', '/chan/a/b/chunk-stream0-00001.m4s', 404)], '%s %s' % (got.describe(), seen))
        got, seen = served('chunk-stream0-00002.m4s')
        run.check('w.none', 'a request path that no rule matches is mapped by the replacement of the base URL alone: the Origin is asked for the same path below the ingest base URL',
                  got.status == 200 and got.resp_body == chunk('chunk-stream0-00002.m4s') and seen == [('GET', '/chan/chunk-stream0-00002.m4s', 200)], '%s %s' % (got.describe(), seen))
        got, seen = served('other/chunk-stream0-00002.m4s')
        run.check('w.none.dir', 'and so is a path in a directory that no rule matches (/other/ is requested as it is, the Origin has nothing there: 404)',
                  got.status == 404 and seen == [('GET', '/chan/other/chunk-stream0-00002.m4s', 404)], '%s %s' % (got.describe(), seen))
        held = {d.get('distributionId'): d for d in state['m3_document'].get('distributionConfigurations', [])}
        run.check('w.m3', 'the Media AF gave the Media AS the path rewrite rules in the order of the Provider',
                  [(r['requestPathPattern'], r['mappedPath']) for r in held.get('rewrite', {}).get('pathRewriteRules', [])] == [(r['requestPathPattern'], r['mappedPath']) for r in rewrite_rules],
                  str(held.get('rewrite', {}).get('pathRewriteRules')))

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('signing', 'URL signing at M4d: a URL with a valid token and expiry is served, a URL with an absent, malformed, expired or wrong token is refused with 403 before the Origin is asked, '
              'and with useIPAddress the token is bound to the address of the client', '7.6.4.5 of TS 26.512; 8.8.3.1 of TS 26.510', requires=['provision'])
    def step_signing(run):
        target = 'init-stream1.m4s'
        # every URL below that is meant to be valid is made by the signer of the Provider (MediaURLSignature); the token is also calculated here from the clause, so that a Provider and a
        # Media AS that agree with each other and not with the clause cannot pass
        stamp = int(time.time()) + 600
        run.check('u.signer.formula', 'the token that the signer of the Provider makes is the one that the clause describes (SHA-512 over the URL, the expiry, the address when the address is used and the passphrase, '
                  'each with its parameter name, base64url), calculated again here without the Provider, with and without the address',
                  provider_signature().token(url_of('sign', target), stamp) == token_of(url_of('sign', target), stamp, SECRET, names)
                  and provider_signature(use_ip=True).token(url_of('sign', target), stamp, CLIENT_A) == token_of(url_of('sign', target), stamp, SECRET, names, CLIENT_A), 'URL %s' % url_of('sign', target))
        m = mark()
        refused = {}
        refused['absent'] = request(url_of('sign', target))
        good = signed_url('sign', target)
        refused['token-absent'] = request(good.split('&%s=' % names['tokenName'])[0])
        refused['expiry-absent'] = request('%s%s?%s=%s' % (state['bases']['sign'], target, names['tokenName'], good.split('%s=' % names['tokenName'])[-1]))
        refused['token-malformed'] = request('%s%s?%s=%d&%s=%s' % (state['bases']['sign'], target, names['tokenExpiryName'], int(time.time()) + 600, names['tokenName'], '!!not*base64url!!'))
        refused['expiry-malformed'] = request(signed_url('sign', target, expiry='soon'))
        refused['expired'] = request(signed_url('sign', target, expiry=int(time.time()) - 30))
        refused['wrong-secret'] = request(signed_url('sign', target, passphrase='another-secret'))
        refused['other-url'] = request(signed_url('sign', target, signed_for='init-stream0.m4s'))
        tampered = good.replace('%s=%d' % (names['tokenExpiryName'], int(good.split('%s=' % names['tokenExpiryName'])[1].split('&')[0])), '%s=%d' % (names['tokenExpiryName'], int(good.split('%s=' % names['tokenExpiryName'])[1].split('&')[0]) + 1000))
        refused['expiry-tampered'] = request(tampered)
        seen = origin_gets(m)
        for key, label in (('absent', 'a request with no query at all'), ('token-absent', 'a request without the token parameter (step 1)'), ('token-malformed', 'a request whose token is not base64url (step 1)'),
                           ('expiry-absent', 'a request without the expiry parameter (step 2)'), ('expiry-malformed', 'a request whose expiry is not a number of seconds (step 2)'),
                           ('expired', 'a request with a correct token whose expiry has passed (step 2)'), ('wrong-secret', 'a request whose token was computed with another passphrase (step 3)'),
                           ('other-url', 'a request whose token was computed for another URL (step 3)'), ('expiry-tampered', 'a request whose expiry was changed after the token was computed (step 3)')):
            run.equal('u.refused.' + key, '%s is answered with 403 (Forbidden)' % label, 403, refused[key].status)
        run.check('u.terminate', 'a refused request terminates further processing of the M4d request: the Origin was not asked for the media resource by any of the refused requests', seen == [], str(seen))
        m = mark()
        ok = request(good)
        run.check('u.valid', 'a request with the expiry and the token calculated as the clause says (SHA-512 over the URL, the expiry and the passphrase with their parameter names, base64url) is answered 200 (OK) with the media resource',
                  ok.status == 200 and ok.resp_body == chunk(target), '%s %s' % (ok.describe(), origin_gets(m)))
        missing = request(signed_url('sign', 'chunk-stream1-00009.m4s'))
        run.check('u.valid.error', 'a valid token for a resource that the Media AS cannot serve gets the error of the resource (404 for a resource that the Origin does not have), not 403',
                  missing.status == 404, missing.describe())
        again = request(good)
        run.check('u.reuse', 'the same signed URL can be used again before it expires (the token is not a one-time value)', again.status == 200 and again.resp_body == chunk(target), again.describe())

        # the address of the client in the token: a Content Hosting Configuration of its own, with one distribution configuration whose urlSignature has useIPAddress true
        session, bases, answer = extra_session('org.example.m4d-ip', [{'distributionId': 'signip', 'urlSignature': sign_dist(True)}])
        run.check('u.ip.provision', 'the Provider creates a Content Hosting Configuration whose URL signing uses the IP address (useIPAddress true with ipAddressName): 201', bool(bases.get('signip')), answer)
        base = bases.get('signip', '')
        url_ip_a = signed_url('signip', target, address=CLIENT_A, base=base)
        from_a = request(url_ip_a, CLIENT_A)
        from_b = request(url_ip_a, CLIENT_B)
        without_ip = request(signed_url('signip', target, base=base), CLIENT_A)
        for_b = request(signed_url('signip', target, address=CLIENT_B, base=base), CLIENT_A)
        run.check('u.ip.valid', 'with useIPAddress true a token calculated with the public IP address of the client (ipAddressName in the string) is accepted from that address (200)',
                  from_a.status == 200 and from_a.resp_body == chunk(target), from_a.describe())
        run.check('u.ip.other', 'the same URL and token presented from another address are refused with 403 (the address is part of the token calculation)', from_b.status == 403, from_b.describe())
        run.check('u.ip.missing', 'a token calculated without the address is refused with 403 when useIPAddress is true', without_ip.status == 403, without_ip.describe())
        run.check('u.ip.wrong', 'a token calculated with the address of another client is refused with 403', for_b.status == 403, for_b.describe())
        # without useIPAddress the address plays no part
        from_other = request(good, CLIENT_B)
        run.check('u.ip.unused', 'with useIPAddress false the token does not depend on the address of the client: the signed URL of the first client is served to another one', from_other.status == 200, from_other.describe())

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('siblings', 'Two distribution configurations of one Content Hosting Configuration with different URL signatures: each one enforces its own passphrase', '7.6.4.5 of TS 26.512; 8.8.3.1 of TS 26.510',
              requires=['signing'])
    def step_siblings(run):
        first_names = {'tokenName': 'ta', 'tokenExpiryName': 'ea', 'passphraseName': 'pa'}
        second_names = {'tokenName': 'tb', 'tokenExpiryName': 'eb', 'passphraseName': 'pb'}
        one = lambda n, secret: {'urlPattern': '.*', 'tokenName': n['tokenName'], 'passphraseName': n['passphraseName'], 'passphrase': secret, 'tokenExpiryName': n['tokenExpiryName'], 'useIPAddress': False}
        session, bases, answer = extra_session('org.example.m4d-sib', [{'distributionId': 'siga', 'urlSignature': one(first_names, 'secret-of-the-first')},
                                                                     {'distributionId': 'sigb', 'urlSignature': one(second_names, 'secret-of-the-second')}])
        run.check('v.provision', 'the Provider creates a Content Hosting Configuration with two distribution configurations, each with its own URL signature (own passphrase and parameter names): 201', bool(bases.get('siga')) and bool(bases.get('sigb')), answer)
        target = 'init-stream0.m4s'
        wrong = []
        # the clause gives every distribution configuration its own urlSignature: a request is checked against the signature of the distribution that it is addressed to; alternate between the two so
        # that every worker process of the Media AS meets both service locations
        for round_number in range(30):
            for name, names_of, secret, other_names, other_secret in (('siga', first_names, 'secret-of-the-first', second_names, 'secret-of-the-second'),
                                                                     ('sigb', second_names, 'secret-of-the-second', first_names, 'secret-of-the-first')):
                right = world.m4(signed_url(name, target, passphrase=secret, base=bases[name], signature_names=names_of))
                other = world.m4(signed_url(name, target, passphrase=other_secret, base=bases[name], signature_names=other_names))
                if right.status != 200 or other.status != 403:
                    wrong.append('%s: own signature %d, the signature of the other distribution %d' % (name, right.status, other.status))
        run.check('v.own', 'every request is validated against the URL signature of its own distribution configuration: the signature of the distribution is accepted and that of the sibling is refused with 403 (60 pairs of requests)',
                  not wrong, '%d of 60 pairs wrong, for example %s' % (len(wrong), wrong[:3]))
        if wrong:
            run.defect('as-shared-access-rules', 'TS 26.510 V19.2.0 table 8.8.3.1-1: "When present, only correctly signed and valid URLs are permitted to access the content resources within the scope of the enclosing distribution configuration."; '
                       'TS 26.510 V19.2.0 table 8.8.3.1-1: "A string of between 6 and 50 characters to be used as the shared secret between the Media Application Provider and the Media AS for this DistributionConfiguration."; '
                       'TS 26.512 V19.3.0 clause 7.6.4.5: "If the two values differ, the 5GMSd AS shall respond with a 403 (Forbidden) error response message and terminate further processing of the M4d request."',
                       'The Media AS decodes the access rules of a service location (URL signature, geofence, CORS aliases) once per worker process under an identifier made of the provisioning session token and the path prefix (m4daccess.cfg in src/rt_5gms_as/proxies/m4daccess.lua). '
                       'The Media AF gives every distribution configuration of one Content Hosting Configuration the same path prefix, so the rules of the first location that a worker evaluates apply to its siblings in that worker: %d of 60 pairs of requests were answered '
                       'against the signature of the sibling distribution, for example %s.' % (len(wrong), wrong[:3]))

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('invalid', 'The Provider offers delivery feature configurations that the clauses forbid: the Media AF refuses them at M1 and names the property, while the limits themselves are accepted',
              '8.8.3.1 of TS 26.510; 7.6.4.2, 7.6.4.5, 8.2 of TS 26.512')
    def step_invalid(run):
        exchanges = []

        def propose(service: str, distribution: Dict, accepted: bool = False):
            """a Provisioning Session with one distribution configuration, created with the command line and given the Content Hosting Configuration by a request that the clauses may forbid"""
            created = cli('create a Provisioning Session for ' + service, 'provisioning', 'create', world.m1_address, service, APP_ID)
            session = created.last.json().get('provisioningSessionId', '') if created.code == 0 and created.last.resp_body else ''
            document = {'name': 'Delivery features, ' + service, 'distributionConfigurations': [distribution],
                        'ingestConfiguration': {'mode': 'PULL', 'protocol': 'urn:3gpp:5gms:content-protocol:http-pull', 'baseURL': 'http://%s:%d/chan/' % (stack.ORIGIN_HOST, stack.ORIGIN_PORT)}}
            answer = world.m1_raw('create the Content Hosting Configuration for ' + service, 'POST', '/provisioning-sessions/%s/content-hosting-configuration' % session,
                                  {'Content-Type': 'application/json'}, json.dumps(document).encode(), negative=not accepted)
            exchanges.append(answer)
            if accepted and answer.status == 201:
                world.wait_m3(lambda found: any(c.method == 'POST' and m3_path(c).endswith('/active') and session in c.path for c in found) or len(found) > 400)
            if session:
                state.setdefault('extra_sessions', []).append(session)
            return answer

        def refused_for(answer, prop: str) -> bool:
            """refused with 400 (Bad Request) and a ProblemDetails whose invalidParams point at the property"""
            try:
                body = answer.json()
            except ValueError:
                return False
            params = [str(item.get('param', '')) for item in body.get('invalidParams', [])] if isinstance(body, dict) else []
            return answer.status == 400 and answer.content_type == 'application/problem+json' and any(item == prop or item.endswith('/' + prop) for item in params)

        sign = sign_dist(False)
        directives = lambda extra: {'urlPatternFilter': '.*', 'cachingDirectives': dict({'noCache': False, 'maxAge': 5}, **extra)}
        empty_caching = propose('org.example.m4d-n1', {'distributionId': 'd', 'cachingConfigurations': []})
        run.check('n.caching-empty', 'cachingConfigurations present with no member is refused with 400 and the property is named', refused_for(empty_caching, 'cachingConfigurations'), empty_caching.describe() + ' ' + empty_caching.text[:200])
        empty_status = propose('org.example.m4d-n2', {'distributionId': 'd', 'cachingConfigurations': [directives({'statusCodeFilters': []})]})
        run.check('n.status-empty', 'statusCodeFilters present with no item is refused with 400 and the property is named', refused_for(empty_status, 'statusCodeFilters'), empty_status.describe() + ' ' + empty_status.text[:200])
        empty_rules = propose('org.example.m4d-n3', {'distributionId': 'd', 'pathRewriteRules': []})
        run.check('n.rewrite-empty', 'pathRewriteRules present with no member is refused with 400 and the property is named', refused_for(empty_rules, 'pathRewriteRules'), empty_rules.describe() + ' ' + empty_rules.text[:200])
        short = propose('org.example.m4d-n4', {'distributionId': 'd', 'urlSignature': dict(sign, passphrase='x' * 5)})
        run.check('n.pass-short', 'a passphrase of 5 characters is refused with 400 and the property is named (the clause says between 6 and 50 characters)', refused_for(short, 'passphrase'), short.describe() + ' ' + short.text[:200])
        long = propose('org.example.m4d-n5', {'distributionId': 'd', 'urlSignature': dict(sign, passphrase='x' * 51)})
        run.check('n.pass-long', 'a passphrase of 51 characters is refused with 400 and the property is named', refused_for(long, 'passphrase'), long.describe() + ' ' + long.text[:200])
        lower = propose('org.example.m4d-n6', {'distributionId': 'd', 'urlSignature': dict(sign, passphrase='x' * 6)}, accepted=True)
        upper = propose('org.example.m4d-n7', {'distributionId': 'd', 'urlSignature': dict(sign, passphrase='y' * 50)}, accepted=True)
        run.check('n.pass-bounds', 'passphrases of 6 and of 50 characters are accepted (201 for both)', lower.status == 201 and upper.status == 201, '%s; %s' % (lower.describe(), upper.describe()))
        bad_filter = propose('org.example.m4d-n8', {'distributionId': 'd', 'cachingConfigurations': [directives({}) | {'urlPatternFilter': '('}]})
        run.check('n.pattern-bad', 'a urlPatternFilter that is not a regular expression is refused with 400 and the property is named', refused_for(bad_filter, 'urlPatternFilter'), bad_filter.describe() + ' ' + bad_filter.text[:200])
        bad_rule = propose('org.example.m4d-n9', {'distributionId': 'd', 'pathRewriteRules': [{'requestPathPattern': '(', 'mappedPath': '/'}]})
        run.check('n.rewrite-bad', 'a requestPathPattern that is not a regular expression is refused with 400 and the property is named', refused_for(bad_rule, 'requestPathPattern'), bad_rule.describe() + ' ' + bad_rule.text[:200])
        conformance('the proposals', exchanges, 'n.openapi')

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('transport', 'Transport at M4d: the distribution with a Server Certificate answers a TLS handshake with that certificate, HTTP/1.1 is exposed on the default ports with and without TLS, '
              'and the content types of the entry point and of the segments are those of the configuration and of the Origin', '6.0.2.2, 6.2.1.2 of TS 26.512; 8.8.3.1 of TS 26.510', requires=['provision'])
    def step_transport(run):
        ca = os.path.join(work, 'ca.pem')
        host = CANONICAL('secure', ORG)
        base = state['bases']['secure']
        manifest = chunk(ENTRY)
        run.check('t.scheme', 'the service location base URL of the distribution that refers to a Server Certificate is an https URL on its canonical domain name', base == 'https://%s%s' % (host, base[len('https://') + len(host):]) and base.startswith('https://'), base)

        def curl(version: str, url: str, cacert: bool = True, extra: Optional[List[str]] = None) -> Tuple[int, str, bytes, str]:
            """status, negotiated HTTP version and TLS protocol, body, header text"""
            head, body = os.path.join(work, 't.head'), os.path.join(work, 't.body')
            for stale in (head, body):
                if os.path.exists(stale):
                    os.remove(stale)
            command = ['curl', '-sS', '-m', '30', version, '--connect-to', '%s:%d:%s:%d' % (host, HTTPS_PORT, stack.AS_HOST, HTTPS_PORT), '-D', head, '-o', body,
                       '-w', '%{http_version} %{ssl_verify_result} %{http_code}', url] + (['--cacert', ca] if cacert else []) + (extra or [])
            done = subprocess.run(command, capture_output=True, text=True, timeout=60)
            info = done.stdout.strip() or done.stderr.strip()
            data = open(body, 'rb').read() if os.path.exists(body) else b''
            code = int(info.split()[-1]) if done.stdout.strip() else 0
            return code, info, data, done.stderr.strip()

        status, info, data, error = curl('--http1.1', base + ENTRY)
        run.check('t.h1.tls', 'HTTP/1.1 over TLS is exposed at the service location: a request for the entry point with the certificate chain verified for the canonical domain name is answered 200 with the manifest',
                  status == 200 and data == manifest and info.startswith('1.1 0'), '%s %s' % (info, error))
        status, info, data, error = curl('--http2', base + ENTRY)
        run.check('t.h2', 'a client that offers HTTP/2 is answered, whichever protocol version the Media AS negotiates (HTTP/1.1 is the one that the clause demands, HTTP/2 may be exposed in addition)',
                  status == 200 and data == manifest, '%s %s' % (info, error))
        run.note('t.h2.version', 'the Media AS negotiated HTTP version %s for a client that offers HTTP/2 over TLS (clause 6.2.1.2 of TS 26.512: HTTP/2 "may" be exposed in addition to HTTP/1.1)' % info.split()[0])
        done = subprocess.run(['openssl', 's_client', '-connect', '%s:%d' % (stack.AS_HOST, HTTPS_PORT), '-servername', host, '-CAfile', ca, '-verify_hostname', host, '-verify_return_error',
                               '-showcerts'], input='', capture_output=True, text=True, timeout=60)
        text = done.stdout + done.stderr
        blocks = re.findall(r'-----BEGIN CERTIFICATE-----.*?-----END CERTIFICATE-----', text, re.S)
        from cryptography import x509
        presented = x509.load_pem_x509_certificate(blocks[0].encode()) if blocks else None
        protocol = re.search(r'Protocol\s*:\s*(\S+)', text)
        run.check('t.tls', 'a TLS handshake at the service location completes: the Media AS presents the X.509 certificate of the Server Certificate resource that the distribution configuration refers to, valid for the canonical domain name',
                  presented is not None and presented == state['signed'] and 'Verification: OK' in text, text[-300:])
        run.note('t.tls.version', 'the TLS protocol of that handshake is %s (the reference [16] of clause 6.2.1.2 of TS 26.512 is void in the pinned version, so no TLS version is named for M4; clause 7.1.1 of TS 26.510 names TLS 1.3 for the Media AF)' % (protocol.group(1) if protocol else '?'))
        tls13 = subprocess.run(['openssl', 's_client', '-tls1_3', '-connect', '%s:%d' % (stack.AS_HOST, HTTPS_PORT), '-servername', host, '-CAfile', ca, '-verify_hostname', host, '-verify_return_error'],
                               input='', capture_output=True, text=True, timeout=60)
        tls13_text = tls13.stdout + tls13.stderr
        # a failed handshake still prints the protocol that was asked for and "Verification: OK": a negotiated cipher and a peer certificate are required
        tls13_done = 'Verification: OK' in tls13_text and 'no peer certificate available' not in tls13_text and re.search(r'Cipher\s*(?:is|:)\s*TLS_', tls13_text) is not None and 'TLSv1.3' in tls13_text
        run.note('t.tls13', 'a handshake restricted to TLS 1.3 (openssl s_client -tls1_3) %s' % ('completes with the certificate verified' if tls13_done else 'does not complete: ' + (tls13.stdout + tls13.stderr)[-200:]))
        status, info, data, error = curl('--http1.1', base + ENTRY, cacert=False)
        run.check('t.verify', 'a client that does not trust the certificate authority does not get the content (the handshake is refused: no HTTP answer)', status == 0 and not data, '%s %s' % (info, error))
        # cleartext HTTP/1.1 on port 80 for a distribution without a certificate
        plain = get('plain', ENTRY)
        run.check('t.h1.plain', 'HTTP/1.1 is exposed on the default port of HTTP (80): the entry point of a distribution without a certificate is served in cleartext', plain.status == 200 and plain.resp_body == manifest, plain.describe())
        # the content types
        run.check('t.type.entry', 'the entry point is served over TLS with the MIME content type of the entry point of the distribution configuration (application/dash+xml)',
                  get_type(curl, base + ENTRY) == ENTRY_TYPE, 'headers of the entry point')
        seg = curl('--http1.1', base + 'init-stream0.m4s')
        run.check('t.type.segment', 'a segment is served over TLS with the media type that the Origin gave it (video/mp4) and with the bytes of the Origin',
                  seg[0] == 200 and seg[2] == chunk('init-stream0.m4s') and get_type(curl, base + 'init-stream0.m4s') == 'video/mp4', '%s' % seg[1])

    def get_type(curl, url: str) -> str:
        curl('--http1.1', url)
        with open(os.path.join(work, 't.head'), errors='replace') as handle:
            for line in handle.read().replace('\r', '').split('\n'):
                if line.lower().startswith('content-type:'):
                    return line.split(':', 1)[1].strip().split(';')[0].strip()
        return ''

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('destroy', 'The Provider destroys the Provisioning Session: the Media AS serves none of the distributions any more, signed or not',
              '5.2.2.6, 5.2.8.5 of TS 26.510; 4.5.4.6 of TS 26.512', requires=['provision'])
    def step_destroy(run):
        session = state['session']
        before = get('plain', ENTRY)
        run.equal('x.before', 'before the destruction the Media AS serves the entry point', 200, before.status)
        m3_mark = len(world.m3_calls())
        destroyed = cli('destroy the Provisioning Session', 'provisioning', 'delete', world.m1_address, session)
        run.check('x.destroy', 'the Provider destroys the Provisioning Session (204)', destroyed.code == 0 and destroyed.last.status == 204, destroyed.last.describe())
        calls = world.wait_m3(lambda found: any(c.method == 'DELETE' and m3_path(c).startswith('/certificates/') for c in found[m3_mark:]))[m3_mark:]
        run.check('x.m3', 'the Media AF removes the Content Hosting Configuration and the Server Certificate from the Media AS',
                  any(c.method == 'DELETE' and m3_path(c) == '/content-hosting-configurations/%s' % state['chc_id'] and c.status == 204 for c in calls)
                  and any(c.method == 'DELETE' and m3_path(c).startswith('/certificates/') and c.status == 204 for c in calls), str([(c.method, m3_path(c), c.status) for c in calls][-6:]))
        others = [cli('destroy a further Provisioning Session', 'provisioning', 'delete', world.m1_address, other) for other in state.get('extra_sessions', [])]
        run.check('x.others', 'the Provider destroys the Provisioning Sessions that hold the further Content Hosting Configurations of the feature (204 each)', all(o.code == 0 and o.last.status == 204 for o in others),
                  str([o.last.describe() for o in others]))
        gone = {}
        for distribution, path in (('plain', ENTRY), ('cache', 'chunk-stream0-00002.m4s'), ('rewrite', 'video/chunk-stream1-00002.m4s')):
            gone[distribution] = get(distribution, path).status
        gone['sign'] = request(signed_url('sign', 'init-stream1.m4s')).status
        run.check('x.gone', 'the Media AS serves nothing of the destroyed Provisioning Session at M4d: no distribution answers 200 (not even the one with a valid signed URL)', all(s != 200 for s in gone.values()), str(gone))
