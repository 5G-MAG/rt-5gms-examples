# License: 5G-MAG Public License (v1.0)
# Author: Jordi J. Gimenez (5G-MAG)
# Copyright: (C) 2026 5G-MAG Association
"""Feature 5, transport security and authorization of the Media AF at M1, M5 and M3d.

The Media AF is started with a TLS certificate on its M1, M5 and M3d addresses (issued by a test authority made at run time) and with its own OAuth 2.0 authorization
server switched on (the `maf.authorization` section of its configuration: the token endpoint is `{apiRoot}/oauth2/token`, the grant is client credentials, the AF
checks the bearer token of every request at M1, M5 and M3d against the scope of the operation). The Media Application Provider (the unchanged m1-client) talks to M1 over
https with its client credentials; the client of M5 and M3d is curl (the Media Session Handler and the Media AS are not run as OAuth clients, see NOT_PROVEN).
"""
import base64
import json
import os
import re
import subprocess
import time
import urllib.parse
from typing import Dict, List, Optional

TITLE = 'Feature 5: transport security and authorization of the Media AF (M1, M5 and M3d)'
SPECIFICATIONS = {'TS 26.510': 'V19.2.0 (clauses 7.1.1, 7.4.2 and 7.4.3)', 'TS 26.501': 'V19.4.0 (clause 5.2.5)', 'TS 29.571': 'V19.8.0 (ProblemDetails, OpenAPI)'}
NOT_PROVEN = [
    'The authorization code grant at M5 (table 7.4.3-1 of TS 26.510, clause 5.2.5.3 of TS 26.501) and an access token that the Media Application Provider issues and that the Media AF verifies with the Provider '
    '(clause 5.2.5.2 of TS 26.501, the audit card 305, row 1ba8422b685c): the Media AF of this build is the authorization server with the client credentials grant only, so there is nothing to run.',
    'CAPIF as the authorization server (clauses 7.4.2 and 7.4.3 of TS 26.510 when CAPIF is used for external API exposure): the mode of the Media AF that registers at a CAPIF core function is not run; there is no '
    'CAPIF core function in the chain.',
    'The Media AS as the client of M3d: the Media AS of this build can obtain a token at the AF, but the chain does not configure it to. M3d is tested with curl in the role of the Media AS, so "the Media AS obtains '
    'a token" is not shown, only that the AF plays both roles at its M3d endpoint.',
    'The Media Session Handler as the client of M5: curl asks for the token and presents it. The Android Session Handler is not run.',
    'That the Media AF refuses cleartext HTTP: clause 7.1.1 of TS 26.510 says that TLS 1.3 shall be supported and that HTTPS "should be used in preference"; no sentence makes a cleartext listener forbidden. The addresses '
    'with a tls section of the configuration answer TLS only (the other features run the Media AF with plain HTTP), which is a property of that configuration and not claimed as a requirement.',
    'The HTTP/2 starting mechanism for cleartext (prior knowledge, RFC 9113 clause 3.3) at M1, M3 and M5: the addresses of this run offer TLS only, so the mechanism for https (ALPN, RFC 9113 clause 3.2) is the one used.',
    'Mutual authentication of the clients by certificate (verify_client_cacert), token revocation, refresh tokens and the renewal of a token by the Provider before it expires are not tested.',
    'Uplink (Media Streamer, 5GMSu, Content Publishing), data collection (R4/DCAF), CMMF, RTC, eMBMS and 5MBS delivery are excluded from this work.',
]

SERVICE = 'org.example.secure'
RAW_SERVICE = 'org.example.secure-raw'
APP_ID = 'conformance.secure'
TOKEN_LIFETIME = 8                      # seconds: short, so that the expiry of a token can be waited for
CLIENTS = {'provider': 'provider-secret-1', 'reader': 'reader-secret-2', 'player': 'player-secret-3'}
M5_ADDRESS, M3D_ADDRESS = '127.0.0.24', '127.0.0.26'
AUTHORIZATION = '''authorization:
  tokenLifetime: %d
  enforce: [m1, m5, m3d]
  clients:
    - clientId: provider
      clientSecret: %s
      scopes: ["*"]
    - clientId: reader
      clientSecret: %s
      scopes: [provisioning-session_retrieve]
    - clientId: player
      clientSecret: %s
      scopes: [service-access-information_retrieve]
''' % (TOKEN_LIFETIME, CLIENTS['provider'], CLIENTS['reader'], CLIENTS['player'])


def start(chain):
    """the Origin, a Media AS and the recorder at M3 (so that a Content Hosting Configuration can be made), and the Media AF with TLS and OAuth 2.0 switched on"""
    import m3tap
    import stack
    import tls_fixture
    chain.network()
    chain.start_origin()
    chain.start_as()
    chain.tap = m3tap.M3Tap(stack.TAP_HOST, stack.TAP_PORT, stack.AS_HOST, stack.AS_M3_PORT)
    authority = tls_fixture.Authority('Conformance test CA of the Media AF')
    key_pem, certificate_pem = authority.issue('maf.conformance.test', names=['maf.conformance.test'], addresses=[stack.AF_M1, M5_ADDRESS, M3D_ADDRESS])
    directory = os.path.join(chain.work, 'af-tls')
    key_path, pem_path = tls_fixture.write_pair(directory, 'maf', key_pem, certificate_pem)
    chain.e5 = {'ca': authority.write_certificate(os.path.join(directory, 'ca.pem')), 'key': key_path, 'pem': pem_path}
    previous = chain.config.af_edit

    def edit(text: str) -> str:
        block = '        tls:\n          key: %s\n          pem: %s\n' % (key_path, pem_path)
        for address in (stack.AF_M1, M5_ADDRESS, M3D_ADDRESS):
            text, count = re.subn(r'(\n      - addr: %s\n        port: \d+\n)' % re.escape(address), lambda m: m.group(1) + block, text, count=1)
            if count != 1:
                raise RuntimeError('maf.yaml has no address %s in its m1, m5 or m3 section' % address)
        return previous(text) if previous is not None else text
    chain.config.af_edit = edit
    chain.start_af(extra=AUTHORIZATION)


def build(run, world):
    import stack
    from observe import M1_ROOT, M5_ROOT, M3_ROOT
    chain = world.chain
    ca = chain.e5['ca']
    state: Dict[str, object] = {}
    world.e5_state = state
    port = stack.AF_PORT
    endpoints = {'m1': stack.AF_M1, 'm5': M5_ADDRESS, 'm3d': M3D_ADDRESS}
    token_client = {'m1': 'provider', 'm5': 'player', 'm3d': 'player'}
    ok_exchanges: List = []                 # the exchanges that must conform to the pinned OpenAPI files (the refused ones are wrong on purpose)

    def m3_path(call) -> str:
        return call.path[len(M3_ROOT):] if call.path.startswith(M3_ROOT) else call.path

    def https(label: str, method: str, interface: str, path: str, headers: Optional[Dict[str, str]] = None, body: Optional[bytes] = None, protocol: str = '--http1.1',
              actor: str = 'client', trust: bool = True):
        """one request of curl over TLS 1.3 to an address of the Media AF (the certificate chain is verified with the test authority unless `trust` is false)"""
        extra = ['--tlsv1.3'] + (['--cacert', ca] if trust else [])
        return world.curl(label, method, 'https://%s:%d%s' % (endpoints[interface], port, path), headers, body, actor=actor, extra=extra, protocol=protocol)

    def handshake(text: str) -> str:
        """the protocol of a completed handshake in the output of openssl s_client, '' when there was none (a failed handshake still prints the protocol that was asked for and
        "Verification: OK", so a cipher and a peer certificate are required)"""
        done = 'Verification: OK' in text and 'no peer certificate available' not in text and re.search(r'Cipher\s*(?:is|:)\s*TLS_', text) is not None
        found = re.search(r'Protocol\s*:\s*(\S+)', text)
        return found.group(1) if done and found else ''

    def basic(client: str, secret: str) -> str:
        return 'Basic ' + base64.b64encode(('%s:%s' % (client, secret)).encode()).decode()

    def ask_token(interface: str, client: Optional[str] = None, secret: Optional[str] = None, scope: Optional[str] = None, grant: str = 'client_credentials', protocol: str = '--http1.1'):
        client = client or token_client[interface]
        fields = {'grant_type': grant}
        if scope:
            fields['scope'] = scope
        return https('token request at %s for %s' % (interface, client), 'POST', interface, '/oauth2/token',
                     {'Content-Type': 'application/x-www-form-urlencoded', 'Authorization': basic(client, CLIENTS[client] if secret is None else secret)},
                     urllib.parse.urlencode(fields).encode(), protocol)

    def body_of(exchange) -> Dict:
        try:
            found = json.loads(exchange.resp_body.decode())
        except ValueError:
            return {}
        return found if isinstance(found, dict) else {}

    def token_of(exchange) -> str:
        value = body_of(exchange).get('access_token')
        return value if isinstance(value, str) else ''

    def get_token(interface: str, client: Optional[str] = None):
        """a token as a client gets it: (token, time before the request)"""
        before = time.time()
        return token_of(ask_token(interface, client)), before

    def bearer(token: str) -> Dict[str, str]:
        return {'Authorization': 'Bearer ' + token}

    def challenge(exchange) -> str:
        return exchange.resp_headers.get('www-authenticate', '')

    json_type = {'Content-Type': 'application/json'}
    session_body = lambda service: json.dumps({'provisioningSessionType': 'MS_DOWNLINK', 'externalServiceId': service, 'appId': APP_ID}).encode()
    sai_path = lambda service: '%s/service-access-information/%s' % (M5_ROOT, service)
    provider_env = {'RT_M1_OAUTH_CLIENT_ID': 'provider', 'RT_M1_OAUTH_CLIENT_SECRET': CLIENTS['provider'], 'RT_M1_TLS_CA_BUNDLE': ca}
    m1_url = 'https://%s:%d' % (stack.AF_M1, port)

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('tls', 'TLS 1.3 is supported at M1, M5 and M3d, and the endpoints answer both HTTP/1.1 and HTTP/2', '7.1.1 of TS 26.510')
    def step_tls(run):
        for interface, address in endpoints.items():
            done = subprocess.run(['openssl', 's_client', '-tls1_3', '-connect', '%s:%d' % (address, port), '-CAfile', ca, '-verify_ip', address, '-verify_return_error', '-alpn', 'h2,http/1.1'],
                                  input='', capture_output=True, text=True, timeout=60)
            text = done.stdout + done.stderr
            run.check('t.%s.tls13' % interface, 'a TLS 1.3 handshake (openssl s_client -tls1_3) at %s completes (a cipher is negotiated) and the certificate of the Media AF verifies for its address' % interface.upper(),
                      handshake(text) == 'TLSv1.3', text[-300:].replace('\n', ' '))
            run.check('t.%s.alpn' % interface, 'the Media AF at %s selects HTTP/2 when the client offers it with ALPN (h2, http/1.1)' % interface.upper(), 'ALPN protocol: h2' in text, text[-300:].replace('\n', ' '))
            one = ask_token(interface, protocol='--http1.1')
            run.check('t.%s.h1' % interface, 'HTTP/1.1 over TLS 1.3 is answered at %s: the token request is answered 200 with an access token, in HTTP/1.1' % interface.upper(),
                      one.status == 200 and world.curl_version == 'HTTP/1.1' and bool(token_of(one)), '%s %s %s' % (world.curl_version, one.describe(), one.text[:120]))
            two = ask_token(interface, protocol='--http2')
            run.check('t.%s.h2' % interface, 'HTTP/2 over TLS 1.3 is answered at %s: the token request is answered 200 with an access token, in HTTP/2' % interface.upper(),
                      two.status == 200 and world.curl_version == 'HTTP/2' and bool(token_of(two)), '%s %s %s' % (world.curl_version, two.describe(), two.text[:120]))
        untrusted = https('a client that does not trust the authority', 'POST', 'm1', '/oauth2/token', trust=False)
        run.check('t.untrusted', 'a client that does not trust the authority that issued the certificate gets no HTTP answer (the TLS handshake fails)', untrusted.status == 0, untrusted.text[:200])
        older = subprocess.run(['openssl', 's_client', '-tls1_2', '-connect', '%s:%d' % (stack.AF_M1, port), '-CAfile', ca, '-verify_return_error'], input='', capture_output=True, text=True, timeout=60)
        run.note('t.tls12', 'a handshake restricted to TLS 1.2 at M1 %s (clause 7.1.1 of TS 26.510 demands TLS 1.3 support and does not forbid an older version)' %
                 ('completes' if handshake(older.stdout + older.stderr) == 'TLSv1.2' else 'is refused'))

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('token', 'OAuth 2.0 at M1: the Media AF issues an access token with the client credentials grant and checks it as resource server (no token 401, wrong scope or method 403)',
              '7.4.1 and 7.4.2 of TS 26.510', requires=['tls'])
    def step_token(run):
        before = time.time()
        issued = ask_token('m1')
        body = body_of(issued)
        run.check('o.token', 'the Media Application Provider obtains an access token from the Media AF with the client credentials grant: 200, a Bearer access token and its lifetime in seconds',
                  issued.status == 200 and bool(body.get('access_token')) and str(body.get('token_type', '')).lower() == 'bearer' and float(body.get('expires_in', 0)) > 0,
                  '%s %s' % (issued.describe(), issued.text[:200]))
        state['expires_in'] = body.get('expires_in')
        wrong = ask_token('m1', secret='not-the-secret')
        run.check('o.badsecret', 'a token request with a wrong client secret is refused with 401 and error invalid_client', wrong.status == 401 and body_of(wrong).get('error') == 'invalid_client', '%s %s' % (wrong.describe(), wrong.text[:200]))
        grant = ask_token('m1', grant='password')
        run.check('o.badgrant', 'a grant type other than client credentials is refused with 400 and error unsupported_grant_type', grant.status == 400 and body_of(grant).get('error') == 'unsupported_grant_type',
                  '%s %s' % (grant.describe(), grant.text[:200]))
        scope = ask_token('m1', client='reader', scope='provisioning-session_create')
        run.check('o.badscope', 'a token request for a scope that the client does not have is refused with 400 and error invalid_scope', scope.status == 400 and body_of(scope).get('error') == 'invalid_scope',
                  '%s %s' % (scope.describe(), scope.text[:200]))
        none = https('provisioning session without a token', 'POST', 'm1', M1_ROOT + '/provisioning-sessions', json_type, session_body(RAW_SERVICE))
        run.check('o.m1.none', 'a request at M1 without an access token is refused with 401 and a WWW-Authenticate challenge of the Bearer scheme', none.status == 401 and challenge(none).startswith('Bearer'),
                  '%s %s' % (none.describe(), challenge(none)))
        garbage = https('provisioning session with a token that is none', 'POST', 'm1', M1_ROOT + '/provisioning-sessions', dict(json_type, **bearer('not-an-access-token')), session_body(RAW_SERVICE))
        run.check('o.m1.garbage', 'a request at M1 with a token that the Media AF did not issue is refused with 401 and the Bearer challenge with error invalid_token',
                  garbage.status == 401 and challenge(garbage).startswith('Bearer') and 'invalid_token' in challenge(garbage), '%s %s' % (garbage.describe(), challenge(garbage)))
        reader, reader_at = get_token('m1', 'reader')
        low = https('provisioning session with a token of too small a scope', 'POST', 'm1', M1_ROOT + '/provisioning-sessions', dict(json_type, **bearer(reader)), session_body(RAW_SERVICE))
        run.check('o.m1.scope', 'a request at M1 with a valid token whose scope does not include the operation (provisioning-session_create) is refused with 403 and the Bearer challenge with error insufficient_scope',
                  low.status == 403 and 'insufficient_scope' in challenge(low), '%s %s' % (low.describe(), challenge(low)))
        provider, provider_at = get_token('m1', 'provider')
        listing = https('the list of Provisioning Sessions', 'GET', 'm1', M1_ROOT + '/provisioning-sessions', bearer(provider))
        run.check('o.m1.nothing', 'the refused requests created nothing: the list of Provisioning Sessions is empty', listing.status == 200 and listing.resp_body.strip() in (b'[]', b'[ ]'), '%s %s' % (listing.describe(), listing.text[:120]))
        ok = https('provisioning session with a token of the right scope', 'POST', 'm1', M1_ROOT + '/provisioning-sessions', dict(json_type, **bearer(provider)), session_body(RAW_SERVICE), actor='provider')
        created = body_of(ok).get('provisioningSessionId', '')
        run.check('o.m1.ok', 'a request at M1 with a valid token that carries the scope of the operation succeeds (201, the Provisioning Session)', ok.status == 201 and bool(created), '%s %s' % (ok.describe(), ok.text[:200]))
        ok_exchanges.append(ok)
        state['raw_session'] = created
        again = https('the same token used again', 'GET', 'm1', M1_ROOT + '/provisioning-sessions/' + created, bearer(provider), actor='provider')
        run.check('o.m1.reuse', 'the same access token is accepted again before it expires', again.status == 200, again.describe())
        ok_exchanges.append(again)
        read = https('a read with a token of the retrieve scope', 'GET', 'm1', M1_ROOT + '/provisioning-sessions/' + created, bearer(reader))
        run.check('o.m1.method.get', 'a token with the scope provisioning-session_retrieve is enough to read the Provisioning Session (200)', read.status == 200, '%s %s' % (read.describe(), challenge(read)))
        wipe = https('a delete with a token of the retrieve scope', 'DELETE', 'm1', M1_ROOT + '/provisioning-sessions/' + created, bearer(reader))
        run.check('o.m1.method.delete', 'the same token is not enough to destroy it: the authorization considers the HTTP method (403 insufficient_scope)', wipe.status == 403 and 'insufficient_scope' in challenge(wipe),
                  '%s %s' % (wipe.describe(), challenge(wipe)))
        state['m1_token'], state['m1_token_at'] = provider, provider_at
        state['issued_at'] = before

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('provider', 'The Media Application Provider (m1-client) provisions over https with OAuth 2.0 client credentials: it asks for the token, presents it, and is refused with a wrong secret or too small a scope',
              '7.1.1, 7.4.2 of TS 26.510', requires=['token'])
    def step_provider(run):
        created = world.m1_cli('create a Provisioning Session over https with an access token', 'provisioning', 'create', m1_url, SERVICE, APP_ID, env=provider_env)
        exchanges = created.exchanges
        token_calls = [e for e in exchanges if e.path.endswith('/oauth2/token')]
        last = created.last
        session = last.json().get('provisioningSessionId', '') if created.code == 0 and last.resp_body else ''
        state['session'] = session
        run.check('p.create', 'the Provider asks for a token (client credentials, 200) and presents it as a Bearer token over https: the Provisioning Session is created (201)',
                  created.code == 0 and last.status == 201 and last.url.startswith('https://') and last.req_headers.get('authorization', '').startswith('Bearer ')
                  and bool(token_calls) and token_calls[0].status == 200 and bool(session), '%s %s' % (last.describe(), created.out[-200:]))
        ok_exchanges.extend(e for e in exchanges if e.status in (200, 201) and e.path.startswith(M1_ROOT))
        document = {'name': 'Secure', 'ingestConfiguration': {'mode': 'PULL', 'protocol': 'urn:3gpp:5gms:content-protocol:http-pull', 'baseURL': 'http://%s:%d/chan/' % (stack.ORIGIN_HOST, stack.ORIGIN_PORT)},
                    'distributionConfigurations': [{'distributionId': 'plain', 'entryPoint': {'relativePath': 'manifest.mpd', 'contentType': 'application/dash+xml'}}]}
        path = os.path.join(world.work, 'hosting-secure.json')
        with open(path, 'w') as handle:
            json.dump(document, handle)
        mark = len(world.m3_calls())
        hosting = world.m1_cli('create the Content Hosting Configuration over https', 'hosting', 'create', m1_url, session, path, env=provider_env)
        world.wait_m3(lambda found: any(c.method == 'POST' and m3_path(c).endswith('/active') for c in found[mark:]) or len(found) > mark + 40)
        run.check('p.hosting', 'the operations that follow use the token as well: the Content Hosting Configuration is created (201) and the Media AF configures the Media AS over M3',
                  hosting.code == 0 and hosting.last.status == 201 and any(c.method == 'POST' and m3_path(c).startswith('/content-hosting-configurations') for c in world.m3_calls()[mark:]), '%s %s' % (hosting.last.describe(), hosting.out[-200:]))
        ok_exchanges.extend(e for e in hosting.exchanges if e.status in (200, 201) and e.path.startswith(M1_ROOT))
        wrong = world.m1_cli('create with a wrong client secret', 'provisioning', 'create', m1_url, SERVICE + '-wrong', APP_ID, env=dict(provider_env, RT_M1_OAUTH_CLIENT_SECRET='not-the-secret'))
        run.check('p.wrong-secret', 'with a wrong client secret the token endpoint answers 401, the Provider stops (exit status not 0) and no Provisioning Session is created',
                  wrong.code != 0 and wrong.last.status == 401 and not any(e.path.startswith(M1_ROOT) for e in wrong.exchanges), '%s %s' % (wrong.last.describe(), wrong.out[-200:]))
        reader_env = dict(provider_env, RT_M1_OAUTH_CLIENT_ID='reader', RT_M1_OAUTH_CLIENT_SECRET=CLIENTS['reader'])
        small = world.m1_cli('create with a client of the retrieve scope', 'provisioning', 'create', m1_url, SERVICE + '-small', APP_ID, env=reader_env)
        run.check('p.scope', 'a client that has only the retrieve scope gets its token, but the creation is refused with 403 and the Provider reports the failure (exit status not 0)',
                  small.code != 0 and small.last.status == 403, '%s %s' % (small.last.describe(), small.out[-200:]))
        untrusted = world.m1_cli('create without the certificate authority', 'provisioning', 'create', m1_url, SERVICE + '-untrusted', APP_ID,
                                 env={k: v for k, v in provider_env.items() if k != 'RT_M1_TLS_CA_BUNDLE'})
        run.check('p.untrusted', 'a Provider that does not trust the authority of the certificate does not get an answer (exit status not 0, nothing sent after the handshake)', untrusted.code != 0 and not untrusted.exchanges,
                  untrusted.out[-200:])
        listed = world.m1_cli('list the Provisioning Sessions', 'provisioning', 'list', m1_url, env=provider_env)
        run.check('p.none-else', 'none of the refused commands created a Provisioning Session: the two sessions of this feature are all there is', listed.code == 0 and len(listed.last.json() or []) == 2, '%s %s' % (listed.last.describe(), listed.out[-200:]))
        problems = world.conformance_problems(ok_exchanges)
        run.check('p.openapi', 'every accepted request and response at M1 conforms to the pinned OpenAPI files (%d exchanges)' % len(ok_exchanges), not problems, '; '.join(problems[:4]))

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('m5', 'OAuth 2.0 at M5 and M3d: the same rules for the Media Session Handler (and the Media AS): no token 401, a token of another scope 403, the right token 200', '7.4.3 of TS 26.510',
              requires=['provider'])
    def step_m5(run):
        for interface in ('m5', 'm3d'):
            tag = interface.upper()
            issued = ask_token(interface)
            body = body_of(issued)
            run.check('%s.token' % interface, 'the Media AF issues a token at %s with the client credentials grant: 200, a Bearer access token' % tag,
                      issued.status == 200 and bool(body.get('access_token')) and str(body.get('token_type', '')).lower() == 'bearer', '%s %s' % (issued.describe(), issued.text[:200]))
            none = https('service access information without a token at ' + tag, 'GET', interface, sai_path(SERVICE))
            run.check('%s.none' % interface, 'a request at %s without an access token is refused with 401 and a WWW-Authenticate challenge of the Bearer scheme' % tag,
                      none.status == 401 and challenge(none).startswith('Bearer'), '%s %s' % (none.describe(), challenge(none)))
            reader, _ = get_token(interface, 'reader')
            low = https('service access information with the wrong scope at ' + tag, 'GET', interface, sai_path(SERVICE), bearer(reader))
            run.check('%s.scope' % interface, 'a valid token whose scope does not include the operation (service-access-information_retrieve) is refused at %s with 403 and error insufficient_scope' % tag,
                      low.status == 403 and 'insufficient_scope' in challenge(low), '%s %s' % (low.describe(), challenge(low)))
            player, player_at = get_token(interface, 'player')
            read = https('service access information with a valid token at ' + tag, 'GET', interface, sai_path(SERVICE), bearer(player), actor='m5')
            run.check('%s.ok' % interface, 'a valid token with the scope service-access-information_retrieve gets the Service Access Information at %s (200, a JSON object)' % tag,
                      read.status == 200 and bool(body_of(read)), '%s %s' % (read.describe(), read.text[:160]))
            ok_exchanges.append(read)
            state['%s_token' % interface], state['%s_token_at' % interface] = player, player_at
        cross = https('a token of the player at M1', 'GET', 'm1', M1_ROOT + '/provisioning-sessions/' + str(state['session']), bearer(str(state['m5_token'])))
        run.check('m5.cross', 'the token of the client of M5 does not open M1: the same token is refused at M1 with 403 (the targeted resource decides)', cross.status == 403 and 'insufficient_scope' in challenge(cross),
                  '%s %s' % (cross.describe(), challenge(cross)))
        problems = world.conformance_problems([e for e in ok_exchanges if e.path.startswith(M5_ROOT)])
        run.check('m5.openapi', 'the Service Access Information that the Media AF gives at M5 and M3d conforms to the pinned OpenAPI files', not problems, '; '.join(problems[:4]))

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('expiry', 'An access token stops working when its lifetime has passed, at M1 and at M5, and a new token works', '7.4.2, 7.4.3 of TS 26.510', requires=['m5'])
    def step_expiry(run):
        newest = max(float(state['m1_token_at']), float(state['m5_token_at']), float(state['m3d_token_at']))
        wait = newest + TOKEN_LIFETIME + 1.5 - time.time()
        if wait > 0:
            time.sleep(wait)
        run.check('e.lifetime', 'the lifetime that the Media AF reports for its access tokens (expires_in) is the one that it is configured with (%d s)' % TOKEN_LIFETIME, state.get('expires_in') == TOKEN_LIFETIME, 'expires_in %r' % state.get('expires_in'))
        m1 = https('a token that has expired at M1', 'GET', 'm1', M1_ROOT + '/provisioning-sessions/' + str(state['session']), bearer(str(state['m1_token'])))
        run.check('e.m1', 'a token that was valid at M1 is refused after its lifetime (%d s) with 401 and the Bearer challenge with error invalid_token' % TOKEN_LIFETIME,
                  m1.status == 401 and 'invalid_token' in challenge(m1), '%s %s' % (m1.describe(), challenge(m1)))
        m5 = https('a token that has expired at M5', 'GET', 'm5', sai_path(SERVICE), bearer(str(state['m5_token'])))
        run.check('e.m5', 'a token that was valid at M5 is refused after its lifetime with 401 and error invalid_token', m5.status == 401 and 'invalid_token' in challenge(m5), '%s %s' % (m5.describe(), challenge(m5)))
        m3d = https('a token that has expired at M3d', 'GET', 'm3d', sai_path(SERVICE), bearer(str(state['m3d_token'])))
        run.check('e.m3d', 'a token that was valid at M3d is refused after its lifetime with 401 and error invalid_token', m3d.status == 401 and 'invalid_token' in challenge(m3d), '%s %s' % (m3d.describe(), challenge(m3d)))
        fresh, _ = get_token('m1', 'provider')
        again = https('a new token at M1', 'GET', 'm1', M1_ROOT + '/provisioning-sessions/' + str(state['session']), bearer(fresh))
        run.check('e.renew', 'a new token obtained after the expiry works again (200)', again.status == 200, again.describe())

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('destroy', 'The Provider destroys the Provisioning Sessions over https with its token, and the Media AF has nothing of them left', '5.2.2.6 of TS 26.510', requires=['provider'])
    def step_destroy(run):
        done = world.m1_cli('destroy the Provisioning Session', 'provisioning', 'delete', m1_url, str(state['session']), env=provider_env)
        run.check('x.destroy', 'the Provider destroys the Provisioning Session over https with a token (204)', done.code == 0 and done.last.status == 204, '%s %s' % (done.last.describe(), done.out[-200:]))
        other = world.m1_cli('destroy the other Provisioning Session', 'provisioning', 'delete', m1_url, str(state['raw_session']), env=provider_env)
        run.check('x.other', 'and the Provisioning Session that was made with curl (204)', other.code == 0 and other.last.status == 204, '%s %s' % (other.last.describe(), other.out[-200:]))
        listed = world.m1_cli('list what is left', 'provisioning', 'list', m1_url, env=provider_env)
        run.check('x.gone', 'nothing is left at M1: the list of Provisioning Sessions is empty', listed.code == 0 and listed.last.json() == [], '%s %s' % (listed.last.describe(), listed.out[-200:]))
