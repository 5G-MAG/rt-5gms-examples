# License: 5G-MAG Public License (v1.0)
# Author: Jordi J. Gimenez (5G-MAG)
# Copyright: (C) 2026 5G-MAG Association
"""Feature 3b, two Media ASs behind one Media AF: provisioning, delivery, purge, destruction and a failure at the creation.

The Media AF is configured with two Application Servers (applicationServers of maf.yaml: two Media AS processes of the real Media AS, at two loopback
addresses, each behind its own passive recorder at M3). The Media Application Provider (the m1-client command line) provisions one Content Hosting
Configuration; the Media AF has to configure both Media ASs, the Provider's purge has to reach both and the answer to it has to be the total of what both purged,
and when one Media AS is not there a creation has to fail and leave nothing in the other. A client at M4 (curl) reads from each Media AS separately,
which pulls from the Origin (M2) on its own.
"""
import json
import os
import re
import time
import urllib.parse
from typing import Dict, List

TITLE = 'Feature 3b: two Media ASs behind one Media AF (Provider, Media AF, two Media ASs, Origin, client)'
SPECIFICATIONS = {'TS 26.510': 'V19.2.0 (Provisioning M1, Media AF)', 'TS 26.512': 'V19.3.0 (M3, M4, ingest, cache purging)', 'TS 26.501': 'V19.4.0 (procedure of content hosting provisioning with several Application Servers)',
                  'TS 29.571': 'V19.8.0 (ProblemDetails, OpenAPI)'}
NOT_PROVEN = [
    'Two Media AS processes of the same build run on two loopback addresses of one machine: the selection of an Application Server by the Media AF for a Provisioning Session (by location, load or capability) and the steering of a client to one of them (DNS, the 3GPP Service URL) are not exercised; the client names the Media AS that it reads from.',
    'The Media AF binds every Application Server of its configuration to a Provisioning Session (the clauses leave the choice to the Media AF); a Provisioning Session that is bound to only some of them is not exercised.',
    'The update of a Content Hosting Configuration and of a Server Certificate with several Media ASs, and an Application Server that answers late or not at all during a purge, are not exercised here (the unit tests of the Media AF cover them with a harness).',
    'The creation answers 500 when one Application Server cannot take the configuration; the clauses do not say how long the Media AF may wait. The time that it took is recorded, not judged.',
    'M1, M3 and M4 run over plain HTTP; the requests that the Media AF sends to each Media AS over M3 are read from a passive recorder in front of the M3 port of that Media AS. Uplink, data collection, CMMF, RTC and eMBMS are outside this feature.',
]

ORG = 'org.example.multi-as'
APP_ID = 'conformance.multi-as'
DISTRIBUTION = 'dist.main'
ENTRY = 'manifest.mpd'
ENTRY_TYPE = 'application/dash+xml'
CANONICAL = lambda distribution, service: '%s.%s.ms.as.3gppservices.org' % (distribution.replace('.', '-'), service.replace('.', '-'))


def start(chain):
    """the Origin, two Media ASs, a recorder in front of each, and the Media AF that lists both"""
    import m3tap
    import stack
    chain.network()
    chain.start_origin()
    chain.start_as()
    chain.start_as('as2', stack.AS2_HOST, stack.AS2_HTTP_PORT, stack.AS2_HTTPS_PORT)
    chain.tap = m3tap.M3Tap(stack.TAP_HOST, stack.TAP_PORT, stack.AS_HOST, stack.AS_M3_PORT)
    chain.extra_taps['as2'] = m3tap.M3Tap(stack.TAP2_HOST, stack.TAP_PORT, stack.AS2_HOST, stack.AS_M3_PORT)
    chain.start_af(servers=[(stack.TAP_HOST, stack.TAP_PORT), (stack.TAP2_HOST, stack.TAP_PORT)])


def build(run, world):
    import stack
    from observe import M1_ROOT, M3_ROOT
    state: Dict[str, object] = {}
    chain = world.chain
    work = world.work
    AS = {'as1': ('', stack.AS_HOST), 'as2': ('as2', stack.AS2_HOST)}       # name: (recorder, address)

    def cli(label, *arguments):
        return world.m1_cli(label, *arguments)

    def conformance(key_label: str, exchanges, key: str):
        problems = world.conformance_problems(exchanges)
        run.check(key, '%s: every request and response body conforms to the pinned OpenAPI files (%d exchanges)' % (key_label, len(exchanges)),
                  not problems, '; '.join(problems[:4]))

    def problem(key: str, label: str, exchange, status: int) -> bool:
        try:
            body = json.loads(exchange.resp_body.decode()) if exchange.resp_body else None
        except ValueError:
            body = None
        return run.check(key, label, exchange.status == status and exchange.content_type == 'application/problem+json' and isinstance(body, dict)
                         and body.get('status', status) == status, '%s, %s, %s' % (exchange.describe(), exchange.content_type, exchange.text[:160]))

    def m3_path(call) -> str:
        return call.path[len(M3_ROOT):] if call.path.startswith(M3_ROOT) else call.path

    def calls_of(name: str, since: int = 0):
        return world.m3_calls(AS[name][0])[since:]

    def marks():
        return {name: len(world.m3_calls(recorder)) for name, (recorder, _) in AS.items()}

    def hosting_document() -> str:
        document = {
            'name': 'Conformance content on two Media ASs',
            'ingestConfiguration': {'mode': 'PULL', 'protocol': 'urn:3gpp:5gms:content-protocol:http-pull', 'baseURL': 'http://%s:%d/chan/' % ('127.0.0.51', 3344)},
            'distributionConfigurations': [{
                'distributionId': DISTRIBUTION,
                'entryPoint': {'relativePath': ENTRY, 'contentType': ENTRY_TYPE},
                'cachingConfigurations': [{'urlPatternFilter': '.*', 'cachingDirectives': {'noCache': False, 'maxAge': 600}}],
            }],
        }
        path = os.path.join(work, 'hosting-%d.json' % len(os.listdir(work)))
        with open(path, 'w') as handle:
            json.dump(document, handle)
        return path

    def purge_calls(calls, chc_id: str):
        return [c for c in calls if c.method == 'POST' and m3_path(c) == '/content-hosting-configurations/%s/purge' % chc_id]

    def count_of(call):
        try:
            value = json.loads(call.resp_body.decode()) if call.resp_body else None
        except ValueError:
            return None
        return value if isinstance(value, int) and not isinstance(value, bool) else None

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('hosting', 'The Provider creates a Content Hosting Configuration: the Media AF configures both Media ASs over M3 and confirms the creation to the Provider only when both have taken it',
              '5.2.8.2, 5.2.8.3 of TS 26.510; 4.5.4.1 to 4.5.4.4 of TS 26.512; 5.4.2 of TS 26.501', requires=[])
    def step_hosting(run):
        created = cli('create a Provisioning Session', 'provisioning', 'create', world.m1_address, ORG, APP_ID)
        run.equal('h.session', 'the Provider creates a Provisioning Session (the command line exits with 0)', 0, created.code)
        session = state['session'] = created.last.json().get('provisioningSessionId', '')
        world.warm_session = session
        started = time.time()
        chc = cli('create the Content Hosting Configuration', 'hosting', 'create', world.m1_address, session, hosting_document())
        took = time.time() - started
        post = chc.last
        run.equal('h.exit', 'the Provider creates the Content Hosting Configuration (the command line exits with 0)', 0, chc.code)
        run.equal('h.status', 'a successful creation returns 201 (Created)', 201, post.status)
        body = post.json() if post.status == 201 else {}
        state['hosting'] = body
        main = {d.get('distributionId'): d for d in body.get('distributionConfigurations', [])}.get(DISTRIBUTION, {})
        state['base'] = main.get('baseURL', '')
        run.check('h.base', 'the Media AF assigns the service location base URL of the distribution on its canonical domain name',
                  re.sub(r'^https?://([^/:]+).*$', r'\1', state['base']) == CANONICAL(DISTRIBUTION, ORG) and state['base'].endswith('/'), state['base'])

        # at the moment of the 201 both Media ASs have taken the configuration: no waiting for the M3 recorders
        def creations():
            return {name: [c for c in calls_of(name) if c.method == 'POST' and re.fullmatch(r'/3gpp-mas-configuration/v1/content-hosting-configurations/[^/]+', c.path)] for name in AS}
        found = first_look = creations()
        deadline = time.time() + 5            # the recorder notes an answer a moment after it has passed it on
        while not all(found[n] for n in AS) and time.time() < deadline:
            time.sleep(0.2)
            found = creations()
        run.check('h.as.create', 'the Media AF creates the Content Hosting Configuration at each of the two Media ASs with POST at a resource identifier that it nominated; each answers 201 (Created) with an empty body',
                  all(len(found[n]) == 1 and found[n][0].status == 201 and found[n][0].resp_body == b'' for n in AS), str({n: [(c.path, c.status) for c in cs] for n, cs in found.items()}))
        run.check('h.confirmed', 'the creation is confirmed to the Provider after both Media ASs have taken the configuration: at the moment of the 201 at M1 both recorders had already seen the answer 201 of their Media AS',
                  all(first_look[n] and first_look[n][0].status == 201 for n in AS) and post.status == 201, '%.1f s' % took)
        ids = {n: found[n][0].path.rsplit('/', 1)[-1] if found[n] else '' for n in AS}
        state['ids'] = ids
        documents = {n: json.loads(found[n][0].req_body.decode()) if found[n] and found[n][0].req_body else {} for n in AS}
        run.check('h.as.same', 'the two Media ASs receive the same Content Hosting Configuration (the ingest configuration, the distribution configurations and the external service identifier)',
                  documents['as1'] == documents['as2'] and documents['as1'].get('externalServiceId') == ORG and bool(documents['as1'].get('distributionConfigurations')),
                  str({n: str(d)[:160] for n, d in documents.items()}))
        for name, (recorder, address) in AS.items():
            activation = [c for c in calls_of(name) if c.method == 'POST' and c.path.endswith('/content-hosting-configurations/%s/active' % ids[name])]
            listed = world.m3_get('AS %s: enumerate the Content Hosting Configurations' % name, '/content-hosting-configurations', address)
            run.check('h.as.%s' % name, 'Media AS %s (%s) holds the Content Hosting Configuration and has it activated: the AF activated it with POST of the boolean true (202 or 204), the Media AS lists it' % (name, address),
                      bool(activation) and activation[-1].req_body.strip() == b'true' and activation[-1].status in (202, 204) and listed.status == 200 and ids[name] in listed.json(),
                      '%s; %s' % ([(a.status, a.req_body) for a in activation], listed.text[:120]))
        run.note('h.time', 'The creation with two Media ASs took %.1f s at M1 (the Media AF answers when the last Media AS has taken the configuration).' % took)
        conformance('creation with two Media ASs', created.exchanges + chc.exchanges + calls_of('as1') + calls_of('as2'), 'h.openapi')

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('m4', 'A client reads from each Media AS separately: each pulls from the Origin on its own and keeps its own cache',
              '4.6.1, 8.2, 10.1 of TS 26.512', requires=['hosting'])
    def step_m4(run):
        base = state['base']
        with open(os.path.join(chain.origin_out, ENTRY), 'rb') as handle:
            manifest = handle.read()
        mpd = manifest.decode()
        init = re.sub(r'\$RepresentationID\$', '0', re.findall(r'initialization="([^"]+)"', mpd)[0])
        chunk = re.sub(r'\$RepresentationID\$', '0', re.findall(r'media="([^"]+)"', mpd)[0]).replace('$Number%05d$', '00001')
        state['objects'] = {'as1': [ENTRY, init, chunk], 'as2': [ENTRY, init]}      # the first Media AS holds three media resources, the second two
        before = len(world.origin_requests())
        results = {}
        for name, (recorder, address) in AS.items():
            for resource in state['objects'][name]:
                got = world.m4(base + resource, as_host=address)
                with open(os.path.join(chain.origin_out, resource), 'rb') as handle:
                    results[(name, resource)] = (got.status, got.resp_body == handle.read())
        run.check('m.serve', 'each Media AS serves the media resources that the client asks it for, with the bytes of the Origin (the Media Entry Point and the segments)',
                  all(status == 200 and same for status, same in results.values()) and len(results) == 5, str(results))
        pulled = world.origin_requests()[before:]
        names = sorted(p[1] for p in pulled)
        wanted = sorted('/chan/' + r for rs in state['objects'].values() for r in rs)
        run.check('m.pull', 'each Media AS pulls what it does not have from the Origin on its own: the Origin saw the Media Entry Point and the initialization segment twice (once for each Media AS) and the media segment once',
                  names == wanted, str(names))
        again = {name: world.m4(base + ENTRY, as_host=address) for name, (recorder, address) in AS.items()}
        later = world.origin_requests()[before:]
        run.check('m.cached', 'each Media AS answers a repeated request for the Media Entry Point from its own cache: the Origin sees no further request',
                  all(a.status == 200 and a.resp_body == manifest for a in again.values()) and len(later) == len(pulled), str(later[len(pulled):]))

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('purge', 'The Provider purges the cache: the Media AF has both Media ASs purge, and the answer is the total of the cache entries that both purged',
              '5.2.8.6 of TS 26.510; 7.6.4.3 and 4.5.4.9 of TS 26.512', requires=['m4'])
    def step_purge(run):
        session = state['session']
        base = state['base']
        ids = state['ids']
        with open(os.path.join(chain.origin_out, ENTRY), 'rb') as handle:
            manifest = handle.read()
        mark = marks()
        purged = cli('purge everything', 'hosting', 'purge', world.m1_address, session, '.*')
        post = purged.last
        run.equal('p.exit', 'the Provider purges the media resources that match a regular expression (the command line exits with 0)', 0, purged.code)
        asked = {name: purge_calls(calls_of(name, mark[name]), ids[name]) for name in AS}
        run.check('p.as.request', 'the Media AF asks each of the two Media ASs once to purge: POST at the Content Hosting Configuration of that Media AS with the one key-value pair pattern, encoded as application/x-www-form-urlencoded',
                  all(len(asked[n]) == 1 and asked[n][0].req_headers.get('content-type', '').startswith('application/x-www-form-urlencoded')
                      and urllib.parse.parse_qs(asked[n][0].req_body.decode()) == {'pattern': ['.*']} for n in AS), str({n: [(c.path, c.req_body) for c in cs] for n, cs in asked.items()}))
        counts = {n: (count_of(asked[n][0]) if asked[n] and asked[n][0].status == 200 else None) for n in AS}
        run.check('p.as.counts', 'each Media AS answers 200 (OK) with the number of cache entries that it purged, a positive JSON integer',
                  all(isinstance(counts[n], int) and counts[n] >= 1 for n in AS), str({n: [(c.status, c.resp_body) for c in cs] for n, cs in asked.items()}))
        run.check('p.distinct', 'the two numbers are different (the Media ASs held different numbers of entries), so that a total cannot be mistaken for the answer of one of them',
                  counts['as1'] is not None and counts['as2'] is not None and counts['as1'] != counts['as2'], str(counts))
        got = None
        try:
            got = post.json() if post.resp_body else None
        except ValueError:
            pass
        total = (counts['as1'] or 0) + (counts['as2'] or 0)
        run.check('p.sum', 'the answer to the Provider is 200 (OK) and its body is the total number of cache entries purged in all Media AS instances (the sum of the two answers: %s)' % total,
                  post.status == 200 and isinstance(got, int) and got == total and total > 0, '%s body %r, the Media ASs purged %s' % (post.describe(), post.text[:60], counts))

        # both Media ASs did purge: each one fetches again from the Origin
        before = len(world.origin_requests())
        refetched = {name: world.m4(base + ENTRY, as_host=address) for name, (recorder, address) in AS.items()}
        fetched = world.origin_requests()[before:]
        run.check('p.refetch', 'after the purge both Media ASs fetch the Media Entry Point from the Origin again (two requests at the Origin) and serve the current bytes',
                  all(r.status == 200 and r.resp_body == manifest for r in refetched.values()) and [f[:2] for f in fetched] == [('GET', '/chan/' + ENTRY)] * 2, str(fetched))

        # an object that only the first Media AS holds: the total is what that Media AS purged, the other one answered 204
        for name, (recorder, address) in AS.items():
            for resource in state['objects'][name][1:]:
                world.m4(base + resource, as_host=address)
        chunk = state['objects']['as1'][2]
        mark = marks()
        only = cli('purge an object that only the first Media AS holds', 'hosting', 'purge', world.m1_address, session, '.*%s' % re.escape(chunk))
        asked = {name: purge_calls(calls_of(name, mark[name]), ids[name]) for name in AS}
        statuses = {n: [c.status for c in asked[n]] for n in AS}
        one = count_of(asked['as1'][0]) if asked['as1'] and asked['as1'][0].status == 200 else None
        run.check('p.only', 'only the first Media AS held a matching entry: it answers 200 with its number, the other answers 204 (No Content), and the answer to the Provider is 200 with the number of the one that purged',
                  statuses == {'as1': [200], 'as2': [204]} and one is not None and only.last.status == 200 and only.last.json() == one, '%s, M1 %s %r' % (statuses, only.last.status, only.last.text[:40]))
        mark = marks()
        none = cli('purge, nothing matches', 'hosting', 'purge', world.m1_address, session, '^/no/such/object$')
        asked = {name: purge_calls(calls_of(name, mark[name]), ids[name]) for name in AS}
        run.check('p.none', 'no entry matched in either Media AS (each answered 204): the answer to the Provider is 204 (No Content) with an empty body',
                  all(len(asked[n]) == 1 and asked[n][0].status == 204 for n in AS) and none.last.status == 204 and none.last.resp_body == b'', '%s %s' % (none.last.describe(), {n: [c.status for c in cs] for n, cs in asked.items()}))
        conformance('purge with two Media ASs', purged.exchanges + only.exchanges + none.exchanges + calls_of('as1') + calls_of('as2'), 'p.openapi')

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('destroy', 'The Provider destroys the Content Hosting Configuration: the Media AF removes it from both Media ASs, and neither serves the content any more',
              '5.2.8.5 of TS 26.510; 4.5.4.5 of TS 26.512', requires=['purge'])
    def step_destroy(run):
        session = state['session']
        base = state['base']
        ids = state['ids']
        mark = marks()
        destroyed = cli('destroy the Content Hosting Configuration', 'hosting', 'delete', world.m1_address, session)
        run.check('d.status', 'the destruction is acknowledged with 200 (OK) and an empty body', destroyed.code == 0 and destroyed.last.status == 200 and destroyed.last.resp_body == b'', destroyed.last.describe())
        removed = {}
        for name, (recorder, address) in AS.items():
            calls = calls_of(name, mark[name])
            deadline = time.time() + 30
            while not [c for c in calls if c.method == 'DELETE' and m3_path(c) == '/content-hosting-configurations/' + ids[name]] and time.time() < deadline:
                time.sleep(0.25)
                calls = calls_of(name, mark[name])
            removed[name] = [c for c in calls if c.method == 'DELETE' and m3_path(c) == '/content-hosting-configurations/' + ids[name]]
        run.check('d.as.delete', 'the Media AF destroys the resource at each Media AS with HTTP DELETE; each Media AS answers 204 (No Content) with an empty response body',
                  all(len(removed[n]) == 1 and removed[n][0].status == 204 and removed[n][0].resp_body == b'' for n in AS), str({n: [(c.status, c.resp_body) for c in cs] for n, cs in removed.items()}))
        for name, (recorder, address) in AS.items():
            listed = world.m3_get('AS %s: enumerate after the destruction' % name, '/content-hosting-configurations', address)
            gone = world.m3_get('AS %s: state of the destroyed configuration' % name, '/content-hosting-configurations/%s/active' % ids[name], address)
            served = world.m4(base + ENTRY, as_host=address)
            run.check('d.as.%s' % name, 'Media AS %s no longer holds the configuration (not in the collection, 410 for its identifier) and does not serve the Media Entry Point (%s)' % (name, address),
                      listed.status == 200 and ids[name] not in listed.json() and gone.status == 410 and served.status != 200 and b'<MPD' not in served.resp_body,
                      '%s; %s; %s' % (listed.text[:80], gone.describe(), served.describe()))
        shown = cli('retrieve the destroyed configuration', 'hosting', 'show', world.m1_address, session)
        run.check('d.m1.gone', 'a request for the destroyed Content Hosting Configuration is answered with 404 or 410 and an error message body', shown.last.status in (404, 410) and shown.last.content_type == 'application/problem+json', shown.last.describe())
        conformance('destruction with two Media ASs', destroyed.exchanges + shown.exchanges + calls_of('as1', mark['as1']) + calls_of('as2', mark['as2']), 'd.openapi')

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('one-down', 'One Media AS is not there when a Content Hosting Configuration is created: the creation fails with 500 and an error message body, and nothing is left in the Media AF or in the other Media AS',
              '5.2.8.2 of TS 26.510; 5.4.2 of TS 26.501; 4.5.4.2 of TS 26.512', requires=['destroy'])
    def step_one_down(run):
        ids = state['ids']
        process = chain.processes['as2']
        process.terminate()
        try:
            process.wait(20)
        except Exception:
            process.kill()
            process.wait()
        del chain.processes['as2']
        run.check('o.down', 'the second Media AS is stopped (its process was started by this run and is ended by its pid)', not stack_port_open(stack.AS2_HOST, stack.AS_M3_PORT), 'M3 port of the second Media AS')
        created = cli('create a Provisioning Session', 'provisioning', 'create', world.m1_address, ORG + '.down', APP_ID)
        other = created.last.json().get('provisioningSessionId', '')
        mark = marks()
        started = time.time()
        attempt = world.m1_raw('create the Content Hosting Configuration with one Media AS down', 'POST', '/provisioning-sessions/%s/content-hosting-configuration' % other,
                               {'Content-Type': 'application/json'}, open(hosting_document(), 'rb').read())
        took = time.time() - started
        problem('o.status', 'the create operation fails with 500 (Internal Server Error) and an error message body (the Media AF cannot provision the Content Hosting Configuration at one of its Application Servers)', attempt, 500)
        run.note('o.time', 'The refused creation was answered after %.1f s.' % took)
        shown = world.m1_raw('retrieve the Content Hosting Configuration that was not created', 'GET', '/provisioning-sessions/%s/content-hosting-configuration' % other)
        run.check('o.uncreated', 'the Content Hosting Configuration remains in an uncreated state in the Media AF: it cannot be retrieved (404 or 410)', shown.status in (404, 410), shown.describe())
        # the Media AS that was reachable has taken the configuration and has it removed again (the configuration is removed from the instances that succeeded)
        deadline = time.time() + 40
        created_at_first = []
        listed = None
        while time.time() < deadline:
            created_at_first = [c for c in calls_of('as1', mark['as1']) if c.method == 'POST' and re.fullmatch(r'/3gpp-mas-configuration/v1/content-hosting-configurations/[^/]+', c.path)]
            listed = world.m3_get('AS as1: enumerate after the failed creation', '/content-hosting-configurations')
            if created_at_first and listed.status == 200 and listed.json() == []:
                break
            time.sleep(0.5)
        new_id = created_at_first[0].path.rsplit('/', 1)[-1] if created_at_first else ''
        trace = [(c.method, m3_path(c), c.status) for c in calls_of('as1', mark['as1'])]
        run.check('o.removed', 'the configuration that the first Media AS had taken is removed from it again: the Media AS holds no Content Hosting Configuration', bool(new_id) and listed is not None and listed.status == 200 and new_id not in listed.json(), '%s; %s' % (trace, listed.text if listed else ''))
        # the recorder writes an exchange down after the Media AS has answered it: the removal can be gone from the enumeration a moment before the DELETE is on record
        removal = []
        record_deadline = time.time() + 15
        while time.time() < record_deadline:
            removal = [c for c in calls_of('as1', mark['as1']) if c.method == 'DELETE' and m3_path(c) == '/content-hosting-configurations/' + new_id]
            if removal:
                break
            time.sleep(0.25)
        trace = [(c.method, m3_path(c), c.status) for c in calls_of('as1', mark['as1'])]
        run.check('o.delete', 'the Media AF removed it with HTTP DELETE, answered 204 (No Content)', len(removal) == 1 and removal[0].status == 204, str(trace))
        again = cli('the Media AF goes on answering', 'provisioning', 'show', world.m1_address, other)
        run.check('o.alive', 'the Provisioning Session is intact and the Media AF goes on answering M1 requests', again.last.status == 200, again.last.describe())
        conformance('the creation with one Media AS down', created.exchanges + [attempt, shown] + again.exchanges + calls_of('as1', mark['as1']), 'o.openapi')


def stack_port_open(host: str, port: int) -> bool:
    import socket
    try:
        socket.create_connection((host, port), timeout=1).close()
        return True
    except OSError:
        return False
