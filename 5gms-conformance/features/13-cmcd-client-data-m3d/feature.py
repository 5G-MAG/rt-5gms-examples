# License: 5G-MAG Public License (v1.0)
# Author: Jordi J. Gimenez (5G-MAG)
# Copyright: (C) 2026 5G-MAG Association
"""Feature 13, CMCD client data of M4d requests, reported by the Media AS to the Media AF over M3d.

The Media Application Provider (the m1-client command line) provisions a Content Hosting Configuration with pull ingest from the Origin and Metrics Reporting
Configurations of the CMCD schemes. The Media AF configures the Media AS over M3 (the same stack as feature 1, no stand-in). The Media AS reads the Service
Access Information from the Media AF at M3d, a client (curl) requests the manifest and segments at M4d with CMCD information in the query argument and in the
request headers, and the Media AS reports the CMCD information of those requests to the Media AF at M3d. Nothing is replaced: two passive recorders copy the HTTP/1.1
traffic between the Media AS and the Media AF at M3d and between the Media AS and the Origin at M2d (lib/cmcd_http1tap.py), so that what the Media AS asked and
sent, and what the Origin was asked, are known with their bodies and times. What the Media AF keeps of a report is read where it keeps it (maf.dataCollectionDir).
"""
import datetime
import json
import os
import re
import time
import urllib.parse
import uuid
from typing import Dict, List, Optional

TITLE = 'Feature 13: CMCD client data of M4d requests reported to the Media AF over M3d (Provider, Media AF, Media AS, Origin, client)'
SPECIFICATIONS = {'TS 26.510': 'V19.2.0 (Service Access Information, metrics reporting at M3 and M5, Metrics Reporting Configuration)',
                  'TS 26.512': 'V19.3.0 (M3d procedures, CMCD schemes, client data report format, G.5 CMCD in DASH)',
                  'TS 26.501': 'V19.4.0 (client data collection and in-band reporting, clause 5.13)',
                  'TS 29.571': 'V19.8.0 (ProblemDetails, OpenAPI)'}
NOT_PROVEN = [
    'The Media Player is not run: the client at M4d is curl with CMCD information built by the test from the pinned tables (the CMCD keys and their types, the query argument and the four request headers of the CMCD specification). Which keys a player sends, '
    'when it sends them and which transmission mode it uses (clause 10.5.1 of TS 26.512, the requirements on the Media Player) are not proven.',
    'The CMCD specification itself (CTA-5004) and the CMCD clauses of ISO/IEC 23009-1 are not in the cache of the specifications: the syntax of the query argument and of the headers, and what a server does with a key that it does not know, are read from the way the tests '
    'build the requests, not checked against the text of CTA-5004.',
    'The random choice of clause 5.3.5.1 of TS 26.510 for a samplePercentage between 0 and 100 is not tested (a value 100 always activates and a value 0 never does; nothing in between can be checked by one run). '
    'One of several serverAddresses is chosen at random by the Media AS: the Service Access Information of this chain lists one address, so the random choice is not exercised.',
    'locationFilter (the Media AS cannot know the location of the UE, so it does not report for a configuration with a location filter) and the crossing thresholds (positiveCrossingThresholds, negativeCrossingThresholds) are not exercised: the Provider command line of this chain does not '
    'provision a UE location and the unit tests of the Media AS prove the threshold arithmetic alone.',
    'What the Media AF does with the CMCD information after it has stored the report (post-processing, exposure to the Application Provider or the NWDAF, the Data Collection AF, reference points R4 and R6) is outside this feature: data collection exposure and DCAF are excluded.',
    'The other metrics schemes (the 3GPP DASH scheme, the VR scheme) are reported by the Media Session Handler at M5 and not by the Media AS (feature 3a and the Session Handler lane); only the check that the Media AS does not report for them is made here. Uplink, CMMF, RTC and eMBMS are outside this feature.',
    'M1, M3 and M3d run over plain HTTP without OAuth 2.0 access tokens here (the token of the Media AS at the Media AF is the subject of the authorization step of another feature): authorization is not exercised.',
]

ORG = 'org.example.cmcd'
ORG_OTHER = 'org.example.cmcd-none'               # a Provisioning Session whose only Metrics Reporting Configuration is of the 3GPP DASH scheme: nothing of it is reported by the Media AS
APP_ID = 'conformance.cmcd'
ENTRY = 'manifest.mpd'
ENTRY_TYPE = 'application/dash+xml'
SCHEME = 'urn:3gpp:5gms:metrics:common-media-client-data:'
TERM = 'urn:3gpp:5gms:event-exposure:common-media-client-data#'
QM10_SCHEME = 'urn:3GPP:ns:PSS:DASH:QM10'
QM10_METRIC = 'urn:3GPP:ns:PSS:DASH:QM10#AvgThroughput'
JSON_REPORT = 'application/3gpp-media-delivery-metrics-report+json'
AF_M3D = '127.0.0.26'                             # the M3d address of the Media AF (maf.m3 of its configuration)
M3D_TAP, M3D_TAP_PORT = '127.0.0.57', 17784       # the recorder in front of M3d: the address that the Media AS is given for the Media AF
ORIGIN_TAP = '127.0.0.58'                         # the recorder in front of the Origin: the ingest address that the Provider provisions
SAI_MAX_AGE = 5                                   # seconds: the Cache-Control max-age of the Service Access Information at M3d, so that the Media AS reads it again quickly (its own minimum is 5 s)
IDLE = 12                                         # seconds without a request after which the Media AS takes a media delivery session as ended (session_idle_timeout)

# every CMCD key of tables 11.4.3.3.2-1 to 11.4.3.3.2-4 with a value of the type of its table (the type is the one of CTA-5004: a String is in quotation marks, a Token, an Integer and a
# Decimal are not, a Boolean is a bare key)
FULL_KEYS = {
    'session': {'v': 1, 'sid': 'x', 'cid': 'content-42', 'st': 'v', 'sf': 'd', 'pr': 1.5},
    'object': {'ot': 'v', 'd': 2000, 'br': 300, 'tb': 600},
    'request': {'su': True, 'mtp': 5000, 'dl': 1500, 'bl': 3200, 'nor': 'chunk-stream0-00002.m4s', 'nrr': '0-1023'},
    'status': {'rtp': 4500, 'bs': True},
}
STRING_KEYS = {'sid', 'cid', 'nor', 'nrr'}
HEADER_OF = {'session': 'CMCD-Session', 'object': 'CMCD-Object', 'request': 'CMCD-Request', 'status': 'CMCD-Status'}
PROPERTY_OF = {'session': 'cmcdSessionInfo', 'object': 'cmcdObjectInfo', 'request': 'cmcdRequestInfo', 'status': 'cmcdStatusInfo'}
SID_A, SID_B, SID_D = str(uuid.uuid4()), str(uuid.uuid4()), str(uuid.uuid4())          # the CMCD sid of the media delivery sessions of the clients
CID_A, CID_B, CID_D = 'content-A', 'content-B', 'content-D'
KEY_TYPES = {'v': 'integer', 'sid': 'string', 'cid': 'string', 'st': 'token', 'sf': 'token', 'pr': 'decimal', 'ot': 'token', 'd': 'integer', 'br': 'integer', 'tb': 'integer', 'su': 'boolean',
             'mtp': 'integer', 'dl': 'integer', 'bl': 'integer', 'nor': 'string', 'nrr': 'string', 'rtp': 'integer', 'bs': 'boolean'}
# the Metrics Reporting Configurations of the CMCD schemes: each exercises one rule of clause 5.3.5.1 of TS 26.510 for one class of CMCD information
CONFIGS = {
    'periodic': {'scheme': SCHEME + 'session', 'samplingPeriod': 1, 'reportingInterval': 5, 'samplePercentage': 100},
    'object-all': {'scheme': SCHEME + 'object', 'samplingPeriod': 1, 'samplePercentage': 100},
    'object-window': {'scheme': SCHEME + 'object', 'samplingPeriod': 1, 'samplePercentage': 100, 'reportingStartOffset': 3, 'reportingDuration': 4, 'metrics': [TERM + 'object/ot', TERM + 'object/br']},
    'request-once': {'scheme': SCHEME + 'request', 'samplingPeriod': 1, 'samplePercentage': 100, 'reportingStartOffset': 3, 'reportingDuration': 0},
    'status-all': {'scheme': SCHEME + 'status', 'samplingPeriod': 1, 'samplePercentage': 100},
    'status-never': {'scheme': SCHEME + 'status', 'samplingPeriod': 1, 'samplePercentage': 0},
    'segments': {'scheme': SCHEME + 'session', 'samplingPeriod': 1, 'samplePercentage': 100, 'urlFilters': ['.*\\.m4s$']},
}


def cmcd_value(key: str, value) -> str:
    """one CMCD key-value pair as it is written in a query argument or a header: String in quotation marks, Boolean true as a bare key"""
    if value is True:
        return key
    if key in STRING_KEYS:
        return '%s="%s"' % (key, value)
    return '%s=%s' % (key, value)


def cmcd_pairs(keys: Dict[str, object]) -> str:
    """the keys in alphabetical order, as CTA-5004 clause 3.1 recommends"""
    return ','.join(cmcd_value(k, keys[k]) for k in sorted(keys))


def query_of(classes: Dict[str, Dict[str, object]]) -> str:
    merged: Dict[str, object] = {}
    for keys in classes.values():
        merged.update(keys)
    return 'CMCD=' + urllib.parse.quote(cmcd_pairs(merged), safe='')


def headers_of(classes: Dict[str, Dict[str, object]]) -> List[str]:
    return ['%s: %s' % (HEADER_OF[c], cmcd_pairs(keys)) for c, keys in classes.items() if keys]


def start(chain):
    """the Origin behind a recorder, the Media AS with the section of M3d, a recorder in front of M3d, the recorder at M3 and the Media AF"""
    import m3tap
    import stack
    from cmcd_http1tap import Http1Tap
    chain.network()
    chain.reports = os.path.join(chain.work, 'reports')
    chain.start_origin()
    taps = chain.cmcd_taps = {
        'origin': Http1Tap(ORIGIN_TAP, stack.ORIGIN_PORT, stack.ORIGIN_HOST, stack.ORIGIN_PORT),
        'm3d': Http1Tap(M3D_TAP, M3D_TAP_PORT, AF_M3D, stack.AF_PORT),
    }
    # The Unix socket of the web proxy and the Media AS is short-pathed: the path of a socket is limited to about 100 characters
    socket_dir = os.environ.get('TMPDIR') or chain.work
    socket_path = os.path.join(socket_dir if len(socket_dir) < 60 else chain.work, 'm3d-%d.sock' % os.getpid())
    chain.cmcd_socket = socket_path
    original = chain._start

    def start_with_m3d(name, argv, env, cwd=None):
        if name == 'as':
            # the configuration file of the Media AS is the last argument; the section of M3d is appended before the Media AS starts
            with open(argv[-1], 'a') as handle:
                handle.write('[5gms_as.m3d]\naf_url = http://%s:%d\nsamples_socket = %s\nsession_idle_timeout = %d\n' % (M3D_TAP, M3D_TAP_PORT, socket_path, IDLE))
        return original(name, argv, env, cwd)
    chain._start = start_with_m3d
    try:
        chain.start_as()
    finally:
        chain._start = original
    chain.tap = m3tap.M3Tap(stack.TAP_HOST, stack.TAP_PORT, stack.AS_HOST, stack.AS_M3_PORT)
    chain.start_af(settings={'dataCollectionDir': chain.reports, 'm5ServiceAccessInformation': str(SAI_MAX_AGE)})
    stop = chain.stop

    def stop_all():
        stop()
        for tap in taps.values():
            tap.close()
        try:
            os.unlink(socket_path)
        except OSError:
            pass
    chain.stop = stop_all


def build(run, world):
    import stack
    from observe import Exchange, M1_ROOT, M3_ROOT, M5_ROOT
    state: Dict[str, object] = {}
    world.e7_state = state
    chain = world.chain
    work = world.work
    taps = chain.cmcd_taps

    def cli(label, *arguments):
        return world.m1_cli(label, *arguments)

    def write_json(name: str, document) -> str:
        path = os.path.join(work, name)
        with open(path, 'w') as handle:
            json.dump(document, handle)
        return path

    def conformance(key_label: str, exchanges, key: str):
        problems = world.conformance_problems(exchanges)
        run.check(key, '%s: every request and response body conforms to the pinned OpenAPI files (%d exchanges)' % (key_label, len(exchanges)), not problems, '; '.join(problems[:4]))

    def m3d_calls(since: float = 0.0) -> List[Dict]:
        """what the Media AS sent to the Media AF at M3d so far (from the recorder), after the time `since`"""
        return [e for e in taps['m3d'].exchanges() if e['time'] >= since]

    def as_exchange(call: Dict) -> Exchange:
        return Exchange('as to af', 'm5', call['method'], 'http://%s%s' % (M3D_TAP, call['path']), call['request_headers'], call['request_body'], call['status'],
                        call['response_headers'], call['response_body'])

    def reports(since: float = 0.0) -> List[Dict]:
        """the metrics reports that the Media AS submitted: (call, configuration identifier, parsed body)"""
        found = []
        for call in m3d_calls(since):
            match = re.fullmatch(r'/3gpp-maf-session-handling/v1/provisioning-sessions/([^/]+)/metrics-reporting/([^/?]+)', call['path'])
            if call['method'] == 'POST' and match:
                try:
                    body = json.loads(call['request_body'].decode())
                except ValueError:
                    body = None
                found.append({'call': call, 'session': match.group(1), 'config': match.group(2), 'body': body, 'time': call['time']})
        return found

    def stored(session: str) -> Dict[str, bytes]:
        directory = os.path.join(chain.reports, session, 'metrics_reports')
        found: Dict[str, bytes] = {}
        if os.path.isdir(directory):
            for name in sorted(os.listdir(directory)):
                with open(os.path.join(directory, name), 'rb') as handle:
                    found[name] = handle.read()
        return found

    def origin_calls(since: float = 0.0) -> List[Dict]:
        return [e for e in taps['origin'].exchanges() if e['time'] >= since]

    wait_factor = float(os.environ.get('E2E_WAIT_FACTOR', '1') or 1)

    def request_keys(sid: Optional[str], n: int) -> Dict[str, Dict[str, object]]:
        """the CMCD information of the n-th request of a client: every key of the four tables, with values that differ from one request to the next (sid is left out when it is None)"""
        cid = {SID_A: CID_A, SID_B: CID_B, SID_D: CID_D}.get(sid, 'content-C')
        session = {'v': 1, 'cid': cid, 'st': 'v' if n % 2 else 'l', 'sf': 'd' if n % 2 else 'h', 'pr': 1.5 if n % 2 else 0.5}
        if sid:
            session['sid'] = sid
        return {'session': session,
                'object': {'ot': ['m', 'v', 'a', 'm', 'i'][n % 5], 'd': 2000 + n, 'br': 300 + n, 'tb': 600 + n},
                'request': {'su': True, 'mtp': 5000 + n, 'dl': 1500 + n, 'bl': 3200 + n, 'nor': 'chunk-stream0-%05d.m4s' % (n + 1), 'nrr': '0-%d' % (1023 + n)},
                'status': {'rtp': 4500 + n, 'bs': True}}

    def request_with(url: str, sid: Optional[str], n: int, how: str, extra: Optional[Dict[str, object]] = None, name: str = ''):
        """one request of a client at M4d: the CMCD information in the query argument ('query'), in the four request headers ('headers') or none ('none')"""
        classes = request_keys(sid, n) if how != 'none' else {}
        when = time.time()
        if how == 'query':
            merged: Dict[str, object] = {}
            for keys in classes.values():
                merged.update(keys)
            merged.update(extra or {})
            answer = world.m4(url + '?CMCD=' + urllib.parse.quote(cmcd_pairs(merged), safe=''))
        elif how == 'headers':
            answer = world.m4(url, headers=headers_of(classes))
        else:
            answer = world.m4(url)
        return {'name': name, 'sid': sid, 'n': n, 'how': how, 'url': url, 'when': when, 'done': time.time(), 'keys': classes, 'answer': answer}

    def collected(since: float, names: Dict[str, str]) -> List[Dict]:
        """the reports that the Media AS submitted after `since`, with the name of the configuration that each belongs to"""
        return [dict(r, name=names.get(r['config'], r['config'])) for r in reports(since) if isinstance(r['body'], dict)]

    def full_sai() -> Optional[Dict]:
        wanted = set(state['ids'].values())
        for call in reversed(sai_reads()):
            if holds(call, wanted):
                return sai_body(call)
        return None

    def is_report_time(post: Dict) -> bool:
        try:
            parse_time(post['body'].get('reportTimestamp', ''))
            return isinstance(post['body'].get('sessions'), list)
        except (ValueError, AttributeError):
            return False

    # ------------------------------------------------------------------------------------------------------------------------------------
    def wait_until(test, seconds: float) -> bool:
        deadline = time.time() + seconds * wait_factor
        while time.time() < deadline:
            if test():
                return True
            time.sleep(0.5)
        return bool(test())

    def parse_time(text: str) -> float:
        """an RFC 3339 date-time as seconds since 1970 (the form that the Media AS writes: ...Z)"""
        return datetime.datetime.fromisoformat(text.replace('Z', '+00:00')).timestamp()

    def sai_reads(since: float = 0.0) -> List[Dict]:
        return [c for c in m3d_calls(since) if c['method'] == 'GET' and c['path'].startswith('/3gpp-maf-session-handling/v1/service-access-information/')]

    def sai_body(call: Dict):
        try:
            return json.loads(call['response_body'].decode()) if call['status'] == 200 else None
        except ValueError:
            return None

    def holds(call: Dict, wanted: set, unwanted: set = frozenset()) -> bool:
        body = sai_body(call)
        found = {c.get('metricsReportingConfigurationId') for c in (body or {}).get('clientMetricsReportingConfigurations', [])}
        return body is not None and wanted <= found and not (unwanted & found)

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('provision', 'The Provider provisions a Content Hosting Configuration (pull ingest from the Origin) and Metrics Reporting Configurations of the CMCD schemes; the Media AF configures the Media AS over M3',
              '5.2.2, 5.2.8, 5.2.11 and 8.11.3.1 of TS 26.510; 4.5.4 and 7.8.1 of TS 26.512')
    def step_provision(run):
        created = cli('create the Provisioning Session', 'provisioning', 'create', world.m1_address, ORG, APP_ID)
        run.equal('p.session', 'the Provider creates a Provisioning Session tagged with an external service identifier', 0, created.code)
        session = state['session'] = created.last.json().get('provisioningSessionId', '') if created.last.resp_body else ''
        world.warm_session = session
        document = {'name': 'CMCD client data', 'ingestConfiguration': {'mode': 'PULL', 'protocol': 'urn:3gpp:5gms:content-protocol:http-pull', 'baseURL': 'http://%s:%d/chan/' % (ORIGIN_TAP, stack.ORIGIN_PORT)},
                    'distributionConfigurations': [{'distributionId': 'cmcd', 'entryPoint': {'relativePath': ENTRY, 'contentType': ENTRY_TYPE}}]}
        m3_mark = len(world.m3_calls())
        chc = cli('create the Content Hosting Configuration', 'hosting', 'create', world.m1_address, session, write_json('hosting.json', document))
        run.equal('p.chc', 'the Provider creates the Content Hosting Configuration (201)', (0, 201), (chc.code, chc.last.status))
        body = chc.last.json() if chc.last.status == 201 else {}
        state['base'] = (body.get('distributionConfigurations') or [{}])[0].get('baseURL', '')
        world.wait_m3(lambda found: any(c.method == 'POST' and c.path.endswith('/active') for c in found[m3_mark:]))
        state['configs'], state['ids'] = CONFIGS, {}
        made = []
        for name, configuration in CONFIGS.items():
            result = cli('create the Metrics Reporting Configuration ' + name, 'metrics', 'create', world.m1_address, session, write_json('metrics-%s.json' % name, configuration))
            made.append(result)
            state['ids'][name] = result.last.json().get('metricsReportingConfigurationId', '') if result.last.status == 201 else ''
        run.check('p.metrics', 'the Provider creates one Metrics Reporting Configuration for each of the CMCD schemes of the table of schemes (session, object, request, status): 201 each (%d)' % len(CONFIGS),
                  all(r.last.status == 201 for r in made) and all(state['ids'].values()), str(state['ids']))
        qm10 = cli('create the Metrics Reporting Configuration of the 3GPP DASH scheme', 'metrics', 'create', world.m1_address, session,
                   write_json('metrics-qm10.json', {'scheme': QM10_SCHEME, 'samplingPeriod': 10, 'metrics': [QM10_METRIC]}))
        state['qm10'] = qm10.last.json().get('metricsReportingConfigurationId', '') if qm10.last.status == 201 else ''
        run.equal('p.qm10', 'the Provider also provisions a Metrics Reporting Configuration of the 3GPP DASH scheme in the same Provisioning Session (201)', 201, qm10.last.status)
        conformance('provisioning', created.exchanges + chc.exchanges + [e for r in made for e in r.exchanges] + qm10.exchanges, 'p.openapi')

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('sai', 'The Media AS reads the Service Access Information of the Media AF at M3d, finds the CMCD configurations in it and polls it again with a conditional request',
              '4.5.6 and 4.5.9 of TS 26.512; 5.3.2.3 and 5.3.5.1 of TS 26.510', requires=['provision'])
    def step_sai(run):
        ids = state['ids']
        wanted = set(ids.values())
        found = wait_until(lambda: any(holds(c, wanted) for c in sai_reads()), 90)
        reads = sai_reads()
        full = next((c for c in reads if holds(c, wanted)), None)
        first = reads[0] if reads else None
        run.check('s.get', 'the Media AS asks the Media AF for the Service Access Information of the external service identifier of the Content Hosting Configuration with GET, and the Media AF answers 200 (OK)',
                  first is not None and first['path'].rstrip('/').endswith('/service-access-information/' + ORG) and first['status'] == 200, str([(c['path'], c['status']) for c in reads[:3]]))
        run.check('s.found', 'the Service Access Information that the Media AS reads holds the client metrics reporting configurations that the Provider provisioned (all %d of the CMCD schemes)' % len(wanted), found, 'waited for the identifiers %s' % sorted(wanted))
        body = sai_body(full) if full else {}
        body = body or {}
        listed = {c.get('metricsReportingConfigurationId'): c for c in body.get('clientMetricsReportingConfigurations', [])}
        run.check('s.content', 'the Service Access Information of M3d identifies the Provisioning Session and its type, has locationReporting false and the streaming access, and nothing of the other features',
                  body.get('provisioningSessionId') == state['session'] and body.get('provisioningSessionType') == 'MS_DOWNLINK' and body.get('locationReporting') is False
                  and bool((body.get('streamingAccess') or {}).get('entryPoints')) and set(body) <= {'provisioningSessionId', 'provisioningSessionType', 'locationReporting', 'streamingAccess', 'clientMetricsReportingConfigurations'},
                  str(sorted(body)))
        run.check('s.cmcd-only', 'the client metrics reporting configurations of M3d are those of the CMCD schemes of the table of schemes only: the configuration of the 3GPP DASH scheme is not among them',
                  bool(listed) and state['qm10'] not in listed and all(str(c.get('scheme', '')).startswith(SCHEME) for c in listed.values()), str({k: v.get('scheme') for k, v in listed.items()}))
        same = True
        detail = []
        for name, configuration in CONFIGS.items():
            held = listed.get(ids[name], {})
            for key, value in configuration.items():
                if held.get(key) != value:
                    same = False
                    detail.append('%s.%s: %r not %r' % (name, key, held.get(key), value))
            if not held.get('serverAddresses'):
                same = False
                detail.append(name + ': no serverAddresses')
        run.check('s.configs', 'each configuration reaches the Media AS as it was provisioned (scheme, sampling period, sample percentage, reporting interval, start offset, duration, metrics, URL filters) with the address of the Media AF to report to',
                  same and len(listed) == len(CONFIGS), '; '.join(detail[:4]))
        before = len(sai_reads())
        again = wait_until(lambda: any(c['status'] == 304 and c['request_headers'].get('if-none-match') for c in sai_reads()[before - 1:]), 40)
        conditional = [c for c in sai_reads() if c['status'] == 304]
        etags = {c['response_headers'].get('etag') for c in sai_reads() if c['status'] == 200}
        run.check('s.cond', 'the Media AS polls the Service Access Information again during its media delivery sessions with a conditional request (If-None-Match with the entity tag of the last answer) and the Media AF answers 304 (Not Modified) while nothing changed',
                  again and all(c['request_headers'].get('if-none-match') in etags for c in conditional), str([(c['status'], c['request_headers'].get('if-none-match', '')[:12]) for c in sai_reads()[-4:]]))
        conformance('Service Access Information at M3d', [as_exchange(c) for c in reads], 's.openapi')

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('report', 'Clients request the manifest and segments at M4d with CMCD information; the Media AS reports it to the Media AF at M3d as the configurations ask (classes, keys, sampling, window, interval, end of the session)',
              '10.5.1, 11.4.3.3 of TS 26.512; 5.3.5.1, 5.3.5.2, 9.5.3.2 and 8.11.3.1 of TS 26.510; 4.5.9 of TS 26.512', requires=['sai'])
    def step_report(run):
        base = state['base']
        ids = state['ids']
        by_id = {v: k for k, v in ids.items()}
        manifest = open(os.path.join(chain.origin_out, ENTRY), 'rb').read()
        origin_before = len(origin_calls())
        done = []                    # what the clients sent: the request, when, and the answer

        def send(name: str, session: Optional[str], n: int, how: str, target: str, extra: Optional[Dict[str, object]] = None):
            record = request_with(base + target, session, n, how, extra, name)
            done.append(record)
            return record

        def at(start: float, offset: float):
            delay = start + offset - time.time()
            if delay > 0:
                time.sleep(delay)

        segment = 'chunk-stream0-00001.m4s'
        t0 = time.time()
        a1 = send('A1', SID_A, 1, 'query', ENTRY)
        at(t0, 0.3)
        b1 = send('B1', SID_B, 1, 'headers', ENTRY)
        at(t0, 1.5)
        a2 = send('A2', SID_A, 2, 'headers', segment)
        at(t0, 4.0)
        a3 = send('A3', SID_A, 3, 'query', ENTRY, {'com.example-zz': 7})
        c1 = send('C1', None, 1, 'query', ENTRY)          # CMCD information without the key sid
        n1 = send('N1', None, 0, 'none', ENTRY)              # no CMCD information at all
        at(t0, 4.5)
        b2 = send('B2', SID_B, 2, 'headers', ENTRY)
        at(t0, 8.5)
        a4 = send('A4', SID_A, 4, 'query', ENTRY)
        last = a4['done']
        run.check('t.m4', 'the Media AS delivers the requested media at M4d whatever CMCD information the request carries (query argument, request headers, none, no session identifier): 200 and the bytes of the Origin',
                  all(r['answer'].status == 200 and r['answer'].resp_body == (manifest if r['url'].endswith(ENTRY) else open(os.path.join(chain.origin_out, segment), 'rb').read()) for r in done),
                  str([(r['name'], r['answer'].status) for r in done]))
        pulls = [c for c in origin_calls(t0 - 1) if c['method'] == 'GET']
        run.check('t.pull', 'the requested data that the Media AS does not have is requested from the Application Provider at M2d: the Origin saw the requests',
                  any(c['path'].split('?')[0].endswith('/' + ENTRY) for c in pulls) and any(c['path'].split('?')[0].endswith('/' + segment) for c in pulls), str([c['path'] for c in pulls][:6]))
        run.check('t.origin-clean', 'CMCD information conveyed to the Media AS at M4d is not included in the requests to the Application Provider at M2d: none of the requests that the Origin saw has the query argument or a request header of CMCD',
                  bool(pulls) and not [c for c in pulls if 'CMCD' in c['path'].upper() or [h for h in c['request_headers'] if h.startswith('cmcd')]], str([(c['path'], sorted(c['request_headers'])) for c in pulls if 'cmcd' in c['path'].lower() or [h for h in c['request_headers'] if h.startswith('cmcd')]][:3]))

        # what the Media AS sends: one report per configuration and media delivery session, at the intervals and at the end of the session
        expected = {'periodic': {SID_A: [a1, a2, a3, a4], SID_B: [b1, b2]}, 'object-all': {SID_A: [a1, a2, a3, a4], SID_B: [b1, b2]}, 'object-window': {SID_A: [a3], SID_B: [b2]},
                    'request-once': {SID_A: [a3], SID_B: [b2]}, 'status-all': {SID_A: [a1, a2, a3, a4], SID_B: [b1, b2]}, 'segments': {SID_A: [a2]}}
        wait_until(lambda: time.time() >= last + IDLE + 3 and {(p['name'], s.get('sessionId')) for p in collected(t0 - 1, by_id) for s in p['body'].get('sessions', [])} >= {(n, s) for n, per in expected.items() for s in per}, IDLE + 60)
        settle = time.time()
        time.sleep(IDLE / 2 + 1)                                  # a longer time than the reporting interval has passed: no timer fires any more
        posts = collected(t0 - 1, by_id)
        late = [p for p in posts if p['time'] > settle]
        gathered: Dict[tuple, List[Dict]] = {}
        for p in posts:
            for session_object in (p['body'] or {}).get('sessions', []):
                gathered.setdefault((p['name'], session_object.get('sessionId')), []).append({'post': p, 'session': session_object})
        reported = {name for name, _ in gathered}
        run.check('r.sent', 'the Media AS submits a metrics report for each configuration of a CMCD scheme that is activated (sample percentage 100) and has samples, and none for the configuration with sample percentage 0 or for the one of the 3GPP DASH scheme',
                  reported == {n for n in expected} and state['qm10'] not in {p['config'] for p in posts}, 'reported %s, expected %s' % (sorted(reported), sorted(expected)))
        run.check('r.never', 'a configuration whose sample percentage is 0 is never activated: no report for it, whatever the clients send',
                  'status-never' not in reported and ids['status-never'] not in {p['config'] for p in posts}, str(sorted(reported)))
        run.check('r.session-split', 'the sessions array of a report conveys one media delivery session each: each configuration is reported for the media delivery sessions that had samples for it and for no other',
                  {key[1] for key in gathered if key[0] == 'periodic'} == {SID_A, SID_B} and {key[1] for key in gathered if key[0] == 'segments'} == {SID_A}, str(sorted((k[0], k[1][:8]) for k in gathered)))
        run.check('r.type', 'every report is submitted with the media type application/3gpp-media-delivery-metrics-report+json whose version parameter is Rel19, by POST',
                  bool(posts) and all(p['call']['method'] == 'POST' and p['call']['request_headers'].get('content-type', '').replace(' ', '').lower() == JSON_REPORT + ';version=rel19' for p in posts),
                  str({p['call']['request_headers'].get('content-type') for p in posts}))
        addresses = {a for c in (full_sai() or {}).get('clientMetricsReportingConfigurations', []) for a in c.get('serverAddresses', [])}
        run.check('r.url', 'the report is addressed to a server address of the client metrics reporting configuration, below which it cites the Provisioning Session and the Metrics Reporting Configuration (provisioning-sessions/{id}/metrics-reporting/{id})',
                  bool(posts) and bool(addresses) and all(any(('http://%s%s' % (M3D_TAP + ':%d' % M3D_TAP_PORT, p['call']['path'])).startswith(a.rstrip('/') + '/provisioning-sessions/%s/metrics-reporting/%s' % (state['session'], p['config'])) for a in addresses) for p in posts),
                  str([p['call']['path'] for p in posts][:3]) + ' ' + str(sorted(addresses)))
        run.check('r.answer', 'the Media AF acknowledges each report with 200 (OK) and an empty body (or 202)', bool(posts) and all(p['call']['status'] in (200, 202) and p['call']['response_body'] == b'' for p in posts),
                  str([p['call']['status'] for p in posts]))
        run.check('r.envelope', 'the report has the reportTimestamp (date-time of its compilation) and the sessions array, each session the identifiers of the client (clientId and sessionId: the CMCD sid), the Provisioning Session, the content identifier (the CMCD cid) and the samples',
                  bool(posts) and all(is_report_time(p) and all(s.get('clientId') in (SID_A, SID_B) and s.get('sessionId') == s.get('clientId') and s.get('provisioningSessionId') == state['session'] and isinstance(s.get('samples'), list) and s.get('samples')
                                                                for s in p['body']['sessions']) for p in posts), str([(p['name'], list(p['body'])) for p in posts][:3]))
        run.check('r.content-id', 'the content identifier of the session is the CMCD key cid of its requests (content-A and content-B), populated in contentId of the session object',
                  bool(posts) and all(s.get('contentId') == {SID_A: CID_A, SID_B: CID_B}.get(s['sessionId']) for p in posts for s in p['body']['sessions']), str([s.get('contentId') for p in posts for s in p['body']['sessions']][:4]))
        run.check('r.no-empty', 'no report is submitted without a sample: the array of samples of every session is not empty',
                  bool(posts) and all(s.get('samples') for p in posts for s in p['body']['sessions']), '')

        # the samples: what each one says about its request, per configuration and session
        problems = []
        order: Dict[tuple, List[Dict]] = {}
        for key, entries in gathered.items():
            samples = sorted((sample for e in entries for sample in e['session'].get('samples', [])), key=lambda s: s.get('sampleTimestamp', ''))
            order[key] = samples
        for name, per_session in expected.items():
            for sid, requests in per_session.items():
                samples = order.get((name, sid), [])
                if len(samples) != len(requests):
                    problems.append('%s %s: %d samples, %d requests' % (name, sid[:4], len(samples), len(requests)))
        run.check('r.samples', 'a configuration is reported with the requests that it asks for, each once: all requests of a session for a configuration without window, filter and single report; those that the offset, the duration, the single report and the URL filter select for the others',
                  not problems, '; '.join(problems[:6]))
        timestamps_ok = True
        stamp_detail = []
        for name, per_session in expected.items():
            for sid, requests in per_session.items():
                for sample, request in zip(order.get((name, sid), []), requests):
                    try:
                        moment = parse_time(sample.get('sampleTimestamp', ''))
                    except ValueError:
                        moment = 0.0
                    if not request['when'] - 0.5 <= moment <= request['done'] + 1.5:
                        timestamps_ok = False
                        stamp_detail.append('%s %s %s' % (name, request['name'], sample.get('sampleTimestamp')))
        run.check('r.sample-time', 'the sampleTimestamp of a sample is the date-time at which the request was sampled: between the request of the client and the end of its answer',
                  timestamps_ok and bool(order), '; '.join(stamp_detail[:4]))
        urls_ok = all(sample.get('mediaStreamingClientData', {}).get('requestUrl') == request['url'] for name, per_session in expected.items() for sid, requests in per_session.items()
                      for sample, request in zip(order.get((name, sid), []), requests))
        run.check('r.sample-url', 'the mediaStreamingClientData of a sample has the absolute URL of the request at M4d, without the CMCD query argument', urls_ok and bool(order), '')
        shapes = all(set(sample) <= {'sampleTimestamp', 'mediaStreamingClientData'} and 'mediaStreamingClientData' in sample and
                     any(p in sample['mediaStreamingClientData'] for p in PROPERTY_OF.values()) for samples in order.values() for sample in samples)
        run.check('r.sample-data', 'every sample has mediaStreamingClientData with at least one of cmcdSessionInfo, cmcdObjectInfo, cmcdRequestInfo and cmcdStatusInfo', shapes and bool(order), '')
        class_of = {'periodic': 'session', 'object-all': 'object', 'object-window': 'object', 'request-once': 'request', 'status-all': 'status', 'segments': 'session'}
        classes_ok = True
        for name, cls in class_of.items():
            for key, samples in order.items():
                if key[0] != name:
                    continue
                for sample in samples:
                    carried = {c for c, p in PROPERTY_OF.items() if p in sample['mediaStreamingClientData']}
                    if carried != {cls}:
                        classes_ok = False
        run.check('r.classes', 'a report carries the class of CMCD information that its configuration names and no other: session, object, request and status information in their own reports', classes_ok and bool(order), '')
        for cls in ('session', 'object', 'request', 'status'):
            carried = [s for (name, _), samples in order.items() if class_of.get(name) == cls for s in samples if PROPERTY_OF[cls] in s['mediaStreamingClientData']]
            run.check('r.class.' + cls, 'the CMCD %s information is reported as %s' % (cls, PROPERTY_OF[cls]), bool(carried), 'samples: %d' % len(carried))

        # the keys: each key of the tables with the type and the value that the client sent, in the query argument and in request headers
        key_problems: Dict[str, List[str]] = {}
        for cls, config_name in (('session', 'periodic'), ('object', 'object-all'), ('request', 'request-once'), ('status', 'status-all')):
            for sid in (SID_A, SID_B):
                requests = expected[config_name].get(sid, [])
                samples = order.get((config_name, sid), [])
                for sample, request in zip(samples, requests):
                    info = sample.get('mediaStreamingClientData', {}).get(PROPERTY_OF[cls], {})
                    for key, value in request['keys'][cls].items():
                        got = info.get(key)
                        if got != value or type(got) is not type(value):
                            key_problems.setdefault(key, []).append('%s %s via %s: %r not %r' % (config_name, request['name'], request['how'], got, value))
                    extra_keys = set(info) - set(request['keys'][cls])
                    if extra_keys:
                        key_problems.setdefault('<extra>', []).append('%s %s: %s' % (config_name, request['name'], sorted(extra_keys)))
        for cls, keys in FULL_KEYS.items():
            for key in keys:
                run.check('k.' + key, 'the CMCD key %s (class %s, type %s) is reported with the value and the type that the client sent, whether it came in the query argument or in a request header' % (key, cls, KEY_TYPES[key]),
                          bool(order) and key not in key_problems and any(sa for sa in order.values()), '; '.join(key_problems.get(key, [])[:3]))
        run.check('k.listed', 'only the keys of the tables are reported: the key that the client sent in addition (a custom key) is left out of every report', '<extra>' not in key_problems and bool(order), '; '.join(key_problems.get('<extra>', [])[:3]))
        window = [s for (n, _), samples in order.items() if n == 'object-window' for s in samples]
        run.check('k.metrics', 'the keys that a configuration lists in its metrics property are the keys that are reported: the object information of the configuration that lists ot and br has these two keys and no other',
                  bool(window) and all(set(s['mediaStreamingClientData'].get('cmcdObjectInfo', {})) == {'ot', 'br'} for s in window), str([s['mediaStreamingClientData'].get('cmcdObjectInfo') for s in window][:2]))
        total = sum(len(samples) for (name, _), samples in order.items() if name == 'object-all')
        run.check('k.sid', 'a request with CMCD information but without the key sid is not reported (the session of a report is identified by the sid): the object information of the configuration without a window holds the six requests of the two clients and nothing for the request C1, and none for the request N1 that had no CMCD information',
                  total == 6 and bool(posts), 'object-all samples: %d' % total)

        # the timing of the reports
        def posts_of(name: str, sid: str) -> List[Dict]:
            return sorted((p for p in posts if p['name'] == name and any(s.get('sessionId') == sid for s in p['body'].get('sessions', []))), key=lambda p: p['time'])
        periodic_a = posts_of('periodic', SID_A)
        timers_ok = bool(periodic_a) and periodic_a[0]['time'] >= a1['when'] + CONFIGS['periodic']['reportingInterval'] - 0.1
        for previous, following in zip(periodic_a, periodic_a[1:]):
            timers_ok = timers_ok and following['time'] >= previous['time'] + CONFIGS['periodic']['reportingInterval'] - 0.2
        in_session = all(p['time'] < a4['when'] + IDLE for p in periodic_a)
        run.check('r.interval', 'the reports of a configuration with a reporting interval are sent at that interval: the first one when the interval has passed since the start of the media delivery session, the next ones one interval after the previous report (the timer starts again at each report)',
                  timers_ok and len(periodic_a) >= 2, str([round(p['time'] - a1['when'], 1) for p in periodic_a]))
        covered = [sample.get('sampleTimestamp') for p in periodic_a for s in p['body']['sessions'] if s['sessionId'] == SID_A for sample in s['samples']]
        run.check('r.interval-samples', 'each report of the interval holds the samples taken since the previous report, none twice and none lost: the four requests of the session are in the periodic reports once each, a sample not after the time of its report',
                  len(covered) == 4 and len(set(covered)) == 4 and all(parse_time(sample['sampleTimestamp']) <= p['time'] + 0.5 for p in periodic_a for s in p['body']['sessions'] for sample in s['samples']), str(covered))
        final_posts = [p for p in posts if p['name'] in ('object-all', 'status-all')]
        run.check('r.final', 'at the end of the media delivery session the samples still held are reported: a configuration without a reporting interval is reported once the session has been idle (no request for the idle time of the Media AS), not before',
                  bool(final_posts) and all(p['time'] >= (a4['when'] if any(s['sessionId'] == SID_A for s in p['body']['sessions']) else b2['when']) + IDLE - 0.5 for p in final_posts)
                  and all(p['time'] < a4['done'] + IDLE + 30 for p in final_posts), str([round(p['time'] - a4['done'], 1) for p in final_posts]))
        offset_a = [p for p in posts if p['name'] == 'request-once' and any(s['sessionId'] == SID_A for s in p['body']['sessions'])]
        run.check('r.window', 'the reportingStartOffset and the reportingDuration select the samples: with an offset of 3 s and a duration of 4 s only the request that came in that window of the media delivery session is reported (and not the ones before it and after it)',
                  bool(window) and all(parse_time(s['sampleTimestamp']) - a1['when'] >= 2.5 and parse_time(s['sampleTimestamp']) - a1['when'] <= 7.5 for s in order.get(('object-window', SID_A), [])) and len(order.get(('object-window', SID_A), [])) == 1,
                  str([round(parse_time(s['sampleTimestamp']) - a1['when'], 1) for s in order.get(('object-window', SID_A), [])]))
        run.check('r.single', 'a reportingDuration of zero gives a single report at the reportingStartOffset: one report with the first sample after the offset, and no other for that session although later requests came',
                  len(offset_a) == 1 and len(order.get(('request-once', SID_A), [])) == 1 and offset_a[0]['time'] < a4['when'] + 1.0, str([(round(p['time'] - a1['when'], 1)) for p in offset_a]))
        run.check('r.filter', 'the URL filters of a configuration restrict the requests that are reported: the configuration with the filter for segments is reported for the request of the segment and not for the requests of the manifest',
                  len(order.get(('segments', SID_A), [])) == 1 and ('segments', SID_B) not in order and order.get(('segments', SID_A), [{}])[0].get('mediaStreamingClientData', {}).get('requestUrl', '').endswith(segment), '')
        run.check('r.after', 'when the session has ended the timers are disabled: no report comes after the final one, and none is submitted for a session without samples',
                  not late and in_session, 'late: %s' % [(p['name'], round(p['time'] - settle, 1)) for p in late])
        stored_now = stored(state['session'])
        decoded = sorted(json.dumps(json.loads(v.decode()), sort_keys=True) for v in stored_now.values())
        sent = sorted(json.dumps(p['body'], sort_keys=True) for p in posts)
        run.check('r.stored', 'the Media AF keeps what the Media AS reported: one stored report for each report submitted, with the same content', decoded == sent and bool(posts), '%d stored, %d submitted' % (len(decoded), len(sent)))
        state['posts'] = posts
        state['done'] = done
        conformance('the metrics reports at M3d', [as_exchange(p['call']) for p in posts], 'r.openapi')

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('change', 'While a media delivery session is open the Provider removes one Metrics Reporting Configuration and adds another: the Media AS notices it at its next read and stops reporting the one and starts reporting the other',
              '5.3.5.1 of TS 26.510; 4.5.6 of TS 26.512', requires=['report'])
    def step_change(run):
        base = state['base']
        ids = state['ids']
        session = state['session']
        origin_marks = time.time()
        d1 = request_with(base + ENTRY, SID_D, 1, 'query')
        removed = cli('remove the configuration of the status information', 'metrics', 'delete', world.m1_address, session, ids['status-all'])
        added = cli('add a configuration of the request information', 'metrics', 'create', world.m1_address, session, write_json('metrics-late.json', {'scheme': SCHEME + 'request', 'samplingPeriod': 1, 'samplePercentage': 100}))
        late_id = added.last.json().get('metricsReportingConfigurationId', '') if added.last.status == 201 else ''
        state['late'] = late_id
        run.check('c.m1', 'the Provider removes the Metrics Reporting Configuration of the status information (204 or 200) and adds one for the request information (201)',
                  removed.code == 0 and added.last.status == 201 and bool(late_id), '%s, %s' % (removed.last.describe(), added.last.describe()))
        wanted = {late_id}
        seen = wait_until(lambda: any(holds(c, wanted, {ids['status-all']}) for c in sai_reads(origin_marks)), 60)
        run.check('c.read', 'the Media AS reads the Service Access Information again and gets the changed list of configurations: the new one is in it and the removed one is not',
                  seen, str([(c['status'], c['response_headers'].get('etag', '')[:10]) for c in sai_reads(origin_marks)][-4:]))
        time.sleep(1.5)
        d2 = request_with(base + ENTRY, SID_D, 2, 'headers')
        wait_until(lambda: time.time() >= d2['done'] + IDLE + 2 and any(p['config'] == late_id for p in collected(origin_marks, {v: k for k, v in ids.items()} | {late_id: 'late'})), IDLE + 40)
        time.sleep(1.5)
        posts = collected(origin_marks, {v: k for k, v in ids.items()} | {late_id: 'late'})
        mine = [p for p in posts if any(s.get('sessionId') == SID_D for s in p['body'].get('sessions', []))]
        by_name = {}
        for p in mine:
            by_name.setdefault(p['name'], []).extend(sample for s in p['body']['sessions'] if s['sessionId'] == SID_D for sample in s['samples'])
        run.check('c.added', 'the configuration that was added while the session was open is activated for it: the request that the client sent after the Media AS had read it is reported for it',
                  'late' in by_name and len(by_name['late']) >= 1 and by_name['late'][-1].get('mediaStreamingClientData', {}).get('cmcdRequestInfo', {}).get('bl') == d2['keys']['request']['bl'], str({k: len(v) for k, v in by_name.items()}))
        run.check('c.removed', 'the configuration that was removed while the session was open is deactivated for it: the request that the client sent after the Media AS had read the new list is not reported for it',
                  all(sample.get('mediaStreamingClientData', {}).get('cmcdStatusInfo', {}).get('rtp') != d2['keys']['status']['rtp'] for sample in by_name.get('status-all', [])), str({k: len(v) for k, v in by_name.items()}))
        run.check('c.unchanged', 'the other configurations of the session are not disturbed by the change: the object information is reported for both requests of the session',
                  len(by_name.get('object-all', [])) == 2, str({k: len(v) for k, v in by_name.items()}))
        conformance('the reports of the changed configurations', [as_exchange(p['call']) for p in mine], 'c.openapi')

    def collected(since: float, names: Dict[str, str]) -> List[Dict]:
        return [dict(r, name=names.get(r['config'], r['config'])) for r in reports(since) if r['body'] is not None and isinstance(r['body'], dict)]
