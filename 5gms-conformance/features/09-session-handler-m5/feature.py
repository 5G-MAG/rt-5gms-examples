# License: 5G-MAG Public License (v1.0)
# Author: Jordi J. Gimenez (5G-MAG)
# Copyright: (C) 2026 5G-MAG Association
"""Feature 9, the client side of M5: the real Media Session Handler against the real Media AF.

Features 1 to 5 prove the network side with curl in the place of the client at M5. Here the client is the real code of the Media Session Handler
(rt-5gms-media-session-handler, a library for Android): its unit test class AfM5ConformanceTest runs on the JVM, with the real controllers and the real
OkHttp and Retrofit clients, against the real Media AF that the Media Application Provider (the m1-client command line) has provisioned. The Media AF is
reached through a passive recorder (lib/httptap.py), which sees every request that the Media Session Handler sends and every answer, including the reports,
because the Media AF builds the server addresses of the Service Access Information from the Host field of the request that it answers.

The application and the Media Stream Handler are played by the test class (the Media Session Handler has no other peer on the JVM): it creates the media
delivery session for an MPD URL, reports the playback states, and answers each request of the Media Session Handler for a consumption report or for QoE
metrics with a report. The Media AF, the Provider and the Media Session Handler are the real components; what is checked is what goes over M1 and M5 and
what the Media AF keeps, never what the test class says about itself, except for what only the Media Session Handler knows (what it hands to the Media
Stream Handler, what it holds).
"""
import json
import os
import re
import time
from typing import Dict, List

TITLE = 'Feature 9: the real Media Session Handler against the real Media AF (Provider at M1, Session Handler at M5)'
SPECIFICATIONS = {'TS 26.510': 'V19.2.0 (M1 reporting configurations, Service Access Information, M5 reporting, media delivery session handling at M6d)',
                  'TS 26.512': 'V19.3.0 (media delivery session identifier, M5d procedures of the Media Session Handler)',
                  'TS 29.571': 'V19.8.0 (ProblemDetails, OpenAPI)'}
NOT_PROVEN = [
    'The Media Stream Handler and the Android platform are not run: the test class plays the application and the Media Stream Handler, and the Android classes (Bundle, Message, Messenger) are the stubs of a unit test. What the Media Player measures and puts into a report, '
    'the delivery network information that it adds to a consumption report (a half of the row 62bee5682d95, 5MBS delivery is excluded from this work) and the behaviour of an application that invokes the Media Session Handler (the other half of the row e3463361f018, the identifier is omitted by an application) are not proven.',
    'The merge of the media delivery session identifier into the consumption report of the Media Player is done by the test class and not by the Media Session Handler: the Media Session Handler does it with `JSONObject(report).put("sessionId", identifier).toString()` of the Android JSON classes, which do nothing in a unit test. '
    'The test class stands in for those two calls (with the JSON of Gson) and records the identifier that the Media Session Handler passes to put(). So the identifier in the body of a report is the one that the Media Session Handler chose, but the body itself is built by the test class.',
    'No Media AS and no Origin are in the chain of this feature: the Media Entry Point is the MPD URL that the application gives, and the Media Session Handler does not find a manifest behind it (its reading of the manifest, features 1 and 4 cover the Media AS).',
    'The Dynamic Policy, Network Assistance and QoS monitoring procedures of the Media Session Handler are not run: the Dynamic Policy procedures of the Media AF need the real 5G core (feature 2) and the Media Session Handler asks the Android platform for the flow of the media delivery session '
    '(the UE address and port of the connection), which a JVM does not have; the Media AF of this build offers no Network Assistance (offerNetworkAssistance is false).',
    'M5 runs over plain HTTP without OAuth 2.0 access tokens (feature 5 covers authorization and TLS of the Media AF with curl): the Media Session Handler behaviour with access tokens and with CAPIF is not exercised here.',
    'The answers 202 and 503 of the report operations, and so the storing and retrying of a report that was refused with 503 and the random choice among several Media AF addresses (the Media AF lists one address in the Service Access Information), are not provoked by the Media AF in a short run.',
    'The XML metrics report is the Media Player\'s content, a minimal well-formed QoE report document: the Media AF accepts any well-formed XML as a QM10 report, so the content is not proven; only that the Media Session Handler submits what the Media Player gave, with the media type of the scheme, to the address of the configuration.',
]

ORG = 'org.example.session-handler'
APP_ID = 'conformance.session-handler'
QM10_SCHEME = 'urn:3GPP:ns:PSS:DASH:QM10'
QM10_METRIC = 'urn:3GPP:ns:PSS:DASH:QM10#AvgThroughput'
XML_REPORT = 'application/3gpdash-qoe-report+xml'
MPD_URL = 'http://media.example.org/m4d/provisioning-session-x/manifest.mpd'
UNKNOWN_SERVICE = 'no.such.service.example'
M5_TAP_HOST = '127.0.0.55'     # the address that the Media Session Handler is given for M5
REPORT_HOST = '127.0.0.56'      # the address that the Media AF lists in the Service Access Information (the recorder presents it as the Host)
CONSUMPTION_INTERVAL = 2
UPDATED_INTERVAL = 4
PLAYER_ANSWER = 0.4     # seconds that the test class takes to answer a request for a report (PLAYER_ANSWER_MS of the test class)
SLACK = 1.5             # seconds of delay that a loaded machine may add to a timer
METRICS_INTERVAL = 2
METRICS_OFFSET = 3
METRICS_DURATION = 6
UUID = re.compile(r'[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}')


def start(chain):
    """the Media AF only (reporting is a function of the Media AF and the Provisioning Session) and the recorder in front of its M5 address"""
    import httptap
    import observe
    import stack
    chain.network()
    chain.reports = os.path.join(chain.work, 'reports')
    # m5ServiceAccessInformation is the max-age of the Service Access Information: short, so that the Media Session Handler checks for an update within seconds
    chain.start_af(servers=[('127.0.0.50', 17782)], settings={'dataCollectionDir': chain.reports, 'm5ServiceAccessInformation': '2'})
    # two addresses in front of the Media AF: the Media Session Handler is configured with the first; the recorder presents the second as the Host of every request,
    # so that the Media AF lists the second in the Service Access Information. A client that submits its reports to the address of the Service Access Information
    # goes to the second one; a client that keeps to the address that it was given goes to the first.
    chain.m5_tap = httptap.HttpTap(observe.M5_ADDRESS, stack.AF_PORT)
    chain.m5_tap.listen(M5_TAP_HOST, stack.AF_PORT, '%s:%d' % (REPORT_HOST, stack.AF_PORT))
    chain.m5_tap.listen(REPORT_HOST, stack.AF_PORT)


def build(run, world):
    import jvm_client
    import observe
    import stack
    from observe import Exchange, M5_ROOT
    state: Dict[str, object] = {}
    chain = world.chain
    work = world.work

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

    def problem(key: str, label: str, exchange, status: int) -> bool:
        try:
            body = json.loads(exchange.resp_body.decode()) if exchange.resp_body else None
        except ValueError:
            body = None
        return run.check(key, label, exchange.status == status and exchange.content_type == 'application/problem+json' and isinstance(body, dict)
                         and body.get('status', status) == status, '%s, %s, %s' % (exchange.describe(), exchange.content_type, exchange.text[:200]))

    def stored(session: str, kind: str) -> Dict[str, bytes]:
        """the reports that the Media AF keeps for a Provisioning Session: file name to content"""
        directory = os.path.join(chain.reports, session, kind)
        found: Dict[str, bytes] = {}
        if os.path.isdir(directory):
            for name in sorted(os.listdir(directory)):
                with open(os.path.join(directory, name), 'rb') as handle:
                    found[name] = handle.read()
        return found

    def sai_direct(label: str = 'Service Access Information at the Media AF'):
        """what the Media AF answers at M5, read by the test itself (not through the recorder: the recorder holds only what the Media Session Handler sent)"""
        return world.curl(label, 'GET', 'http://%s:%d%s/service-access-information/%s' % (observe.M5_ADDRESS, stack.AF_PORT, M5_ROOT, ORG), actor='m5')

    def tapped() -> List[Exchange]:
        """every exchange of the Media Session Handler with the Media AF, from the recorder, with the time of the request in seconds"""
        found = []
        for e in chain.m5_tap.exchanges():
            exchange = Exchange('session handler', 'm5', e['method'], 'http://%s%s' % (e['listener'], e['target']), e['request_headers'], e['request_body'], e['status'],
                                e['response_headers'], e['response_body'])
            exchange.began, exchange.ended = e['request_began'], e['response_ended']
            exchange.listener = e['listener']
            found.append(exchange)
        return found

    def sai_path(service: str) -> str:
        return '%s/service-access-information/%s' % (M5_ROOT, service)

    def events(kind: str) -> List[dict]:
        return jvm_client.of_kind(state['events'], kind)

    def seconds(event: dict) -> float:
        return event['t'] / 1000.0

    def gaps(times: List[float]) -> List[float]:
        return [round(b - a, 2) for a, b in zip(times, times[1:])]

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('provision', 'The Provider provisions location reporting, consumption reporting and metrics reporting at M1; the Media AF refuses a negative offset or duration and offers the configuration in the Service Access Information',
              '5.2.2.2, 5.2.11, 5.2.12, 8.11.3.1 and 9.2.3.1 of TS 26.510', requires=[])
    def step_provision(run):
        created = cli('create the Provisioning Session with location reporting', 'provisioning', 'create', world.m1_address, ORG, APP_ID, '-l')
        run.equal('p.session.exit', 'the Provider creates a Provisioning Session that requires location reporting (the command line exits with 0)', 0, created.code)
        state['session'] = created.last.json().get('provisioningSessionId', '') if created.last.resp_body else ''
        consumption = cli('create the Consumption Reporting Configuration', 'consumption', 'create', world.m1_address, state['session'], '-i', str(CONSUMPTION_INTERVAL), '-p', '100', '-a')
        run.equal('p.consumption', 'the Provider activates consumption reporting with an interval of %d s, every client and access reporting (201 Created)' % CONSUMPTION_INTERVAL, 201, consumption.last.status)
        metrics_document = {'scheme': QM10_SCHEME, 'samplingPeriod': 1, 'reportingInterval': METRICS_INTERVAL, 'reportingStartOffset': METRICS_OFFSET,
                            'reportingDuration': METRICS_DURATION, 'samplePercentage': 100, 'metrics': [QM10_METRIC]}
        metrics = cli('create the Metrics Reporting Configuration', 'metrics', 'create', world.m1_address, state['session'], write_json('metrics-qm10.json', metrics_document))
        run.equal('p.metrics', 'the Provider creates a Metrics Reporting Configuration of the 3GPP DASH scheme with reportingStartOffset %d and reportingDuration %d (201 Created)' % (METRICS_OFFSET, METRICS_DURATION),
                  201, metrics.last.status)
        state['metrics_id'] = metrics.last.json().get('metricsReportingConfigurationId', '') if metrics.last.status == 201 else ''
        def configured() -> List[str]:
            """the identifiers of the metrics configurations that the Media AF offers in the Service Access Information (the Media AF has no operation to list them at M1)"""
            offered = sai_direct('the metrics configurations in the Service Access Information')
            return sorted(c.get('metricsReportingConfigurationId', '') for c in (offered.json() if offered.status == 200 else {}).get('clientMetricsReportingConfigurations') or [])

        before = configured()
        base_path = '/provisioning-sessions/%s/metrics-reporting-configurations' % state['session']
        json_type = {'Content-Type': 'application/json'}
        negative_offset = world.m1_raw('create a Metrics Reporting Configuration with a negative offset', 'POST', base_path, json_type, json.dumps(dict(metrics_document, reportingStartOffset=-1)).encode(), negative=True)
        problem('p.offset.negative', 'a negative reportingStartOffset is refused with 400 (Bad Request) and an error message body: the value shall not be negative', negative_offset, 400)
        negative_duration = world.m1_raw('create a Metrics Reporting Configuration with a negative duration', 'POST', base_path, json_type, json.dumps(dict(metrics_document, reportingDuration=-1)).encode(), negative=True)
        problem('p.duration.negative', 'a negative reportingDuration is refused with 400 (Bad Request) and an error message body: the value shall not be negative', negative_duration, 400)
        after = configured()
        run.check('p.refused.uncreated', 'the refused creations left nothing behind: the Service Access Information offers the one metrics configuration that was created and no other',
                  before == after and before == [state['metrics_id']], '%s before, %s after' % (before, after))
        listed = sai_direct('Service Access Information after the provisioning')
        body = listed.json() if listed.status == 200 else {}
        state['sai'] = body
        state['sai_headers'] = listed.resp_headers
        consumption_configuration = body.get('clientConsumptionReportingConfiguration') or {}
        configurations = {c.get('metricsReportingConfigurationId'): c for c in body.get('clientMetricsReportingConfigurations') or []}
        configuration = configurations.get(state['metrics_id'], {})
        run.check('p.sai.consumption', 'the Service Access Information carries the Client Consumption Reporting Configuration of the Provider (interval %d, every client, access reporting) and locationReporting true' % CONSUMPTION_INTERVAL,
                  listed.status == 200 and consumption_configuration.get('reportingInterval') == CONSUMPTION_INTERVAL and consumption_configuration.get('samplePercentage') == 100
                  and consumption_configuration.get('accessReporting') is True and body.get('locationReporting') is True, str(body)[:300])
        run.check('p.sai.metrics', 'the Service Access Information carries the Client Metrics Reporting Configuration with the interval, offset and duration that the Provider set (%d, %d, %d)' % (METRICS_INTERVAL, METRICS_OFFSET, METRICS_DURATION),
                  (configuration.get('reportingInterval'), configuration.get('reportingStartOffset'), configuration.get('reportingDuration')) == (METRICS_INTERVAL, METRICS_OFFSET, METRICS_DURATION), str(configuration))
        conformance('provisioning for the Media Session Handler', created.exchanges + consumption.exchanges + metrics.exchanges + [negative_offset, negative_duration, listed], 'p.openapi')

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('run-client', 'The real Media Session Handler runs on the JVM against the Media AF: a service that the Media AF does not know, then a media delivery session, consumption and metrics reporting, a change of the configuration at M1, the end',
              '5.3.2.3, 5.3.5, 5.3.6 and 11.2.2.1 of TS 26.510', requires=['provision'])
    def step_run_client(run):
        problems = jvm_client.problems(world.config)
        if problems:
            run.check('j.environment', 'the Media Session Handler can be run on the JVM (%s)' % '; '.join(problems), False, '; '.join(problems))
            return
        client = jvm_client.JvmClient(world.config, work, chain.logs)
        state['jvm'] = client
        run.note('j.commit', 'The Media Session Handler under test is the checkout at %s, commit %s (the mutation checks run a copy of it).' % (client.directory, stack.git_head(client.directory)))
        base = 'http://%s:%d%s/' % (M5_TAP_HOST, stack.AF_PORT, M5_ROOT)
        started = time.time()
        client.start({'FIVEGMAG_AF_M5_URL': base, 'FIVEGMAG_AF_SERVICE_ID': ORG, 'FIVEGMAG_AF_MPD_URL': MPD_URL})
        reached = client.wait_ready('update', float(os.environ.get('E2E_JVM_START_TIMEOUT', '1500')))
        run.check('j.point', 'the Media Session Handler runs its session against the Media AF up to the point where the Provider changes the configuration (Gradle started it in %.0f s)' % (time.time() - started),
                  reached, 'the test did not reach the point; see the Gradle log')
        if reached:
            state['update_time'] = time.time()
            updated = cli('update the Consumption Reporting Configuration', 'consumption', 'update', world.m1_address, state['session'], '-i', str(UPDATED_INTERVAL), '-p', '100', '-a')
            state['update'] = updated
            client.go('update')
            if client.wait_ready('remove', 120):
                state['remove_time'] = time.time()
                state['remove'] = cli('destroy the Consumption Reporting Configuration', 'consumption', 'delete', world.m1_address, state['session'])
                client.go('remove')
                if client.wait_ready('add', 120):
                    state['add_time'] = time.time()
                    state['add'] = cli('create the Consumption Reporting Configuration again', 'consumption', 'create', world.m1_address, state['session'], '-i', str(CONSUMPTION_INTERVAL), '-p', '100', '-a')
                    client.go('add')
        code = client.wait(float(os.environ.get('E2E_JVM_END_TIMEOUT', '600')))
        client.stop()
        run.equal('j.gradle', 'Gradle ran the test class of the Media Session Handler to its end and exited with 0', 0, code)
        results = client.junit()
        run.check('j.junit', 'the test of the Media Session Handler ran (it was not skipped) and passed', results and all(v == 'passed' for v in results.values()), '%s %s' % (results, client.junit_failure()))
        state['events'] = client.observed()
        run.check('j.observed', 'the test left its observations (what the Media Session Handler handed to the Media Stream Handler and held)', len(state['events']) > 10, '%d events' % len(state['events']))
        state['m5'] = tapped()
        with open(os.path.join(chain.logs, 'm5-recorder.jsonl'), 'w') as handle:
            for e in chain.m5_tap.exchanges():
                handle.write(json.dumps({k: (v.decode('latin-1') if isinstance(v, bytes) else v) for k, v in e.items()}) + '\n')
        run.check('j.recorded', 'the recorder in front of the Media AF saw the requests of the Media Session Handler', len(state['m5']) > 5, '%d exchanges' % len(state['m5']))

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('session', 'The Media Session Handler acquires the Service Access Information at M5 and starts the media delivery session; an unknown service is refused and ends in ERRORED',
              '5.3.2.3, 9.2.2 and 11.2.2.1 of TS 26.510', requires=['run-client'])
    def step_session(run):
        exchanges = state['m5']
        gets = [e for e in exchanges if e.method == 'GET' and e.path == sai_path(ORG)]
        unknown = [e for e in exchanges if e.path == sai_path(UNKNOWN_SERVICE)]
        run.check('s.unknown.request', 'for a service that the Media AF does not know the Media Session Handler asks the Media AF once with GET service-access-information/{externalServiceId} (empty body)',
                  len(unknown) == 1 and unknown[0].method == 'GET' and unknown[0].req_body == b'', str([e.describe() for e in unknown]))
        problem('s.unknown.answer', 'the Media AF refuses the unknown service with 404 (Not Found) and an error message body', unknown[0] if unknown else Exchange('none', 'm5', '-', 'http://none/', {}, b'', 0, {}, b''), 404)
        starts = events('session-start')
        failed = next((s for s in starts if s.get('service') == UNKNOWN_SERVICE), {})
        run.check('s.unknown.state', 'the media delivery session of the unknown service does not start: the Media Session Handler reports that the creation did not succeed and its state is ERRORED',
                  failed.get('succeeded') is False and failed.get('state') == 'ERRORED', str(failed))
        errors = [n for n in events('notification') if n.get('event') == 'ERROR_SESSION_HANDLING']
        run.check('s.unknown.notified', 'the application is told with the notification ERROR_SESSION_HANDLING', len(errors) == 1, str(errors))
        first = gets[0] if gets else None
        run.check('s.first', 'the first request for the service is a GET of service-access-information/{externalServiceId} under the base URL of the Media AF with an empty body and no condition (there is no copy to revalidate)',
                  first is not None and first.req_body == b'' and 'if-none-match' not in first.req_headers and 'if-modified-since' not in first.req_headers, first.describe() if first else 'no request')
        run.equal('s.first.status', 'the Media AF answers the retrieval with 200 (OK)', 200, first.status if first else 0)
        run.check('s.first.body', 'the Service Access Information that the Media AF sent names the Provisioning Session of the Provider',
                  first is not None and first.status == 200 and first.json().get('provisioningSessionId') == state['session'], first.text[:200] if first else '')
        offered = first.json() if first is not None and first.status == 200 else {}
        state['first_sai'] = offered
        base = 'http://%s:%d%s/' % (REPORT_HOST, stack.AF_PORT, M5_ROOT)
        addresses = list((offered.get('clientConsumptionReportingConfiguration') or {}).get('serverAddresses') or [])
        for configuration in offered.get('clientMetricsReportingConfigurations') or []:
            addresses += configuration.get('serverAddresses') or []
        run.check('s.addresses', 'setup: the Media AF lists the address that the recorder presented to it (%s) as the address of the reporting configurations, and not the address that the Media Session Handler was given (%s)' % (REPORT_HOST, M5_TAP_HOST),
                  len(addresses) == 2 and all(a == base for a in addresses), str(addresses))
        started = next((s for s in starts if s.get('service') == ORG), {})
        run.check('s.started', 'the media delivery session of the provisioned service starts: the state is ACTIVE', started.get('succeeded') is True and started.get('state') == 'ACTIVE', str(started))
        identifier = started.get('mediaDeliverySessionIdentifier') or ''
        state['identifier'] = identifier
        activated = [n for n in events('notification') if n.get('event') == 'SESSION_HANDLING_ACTIVATED']
        run.check('s.activated', 'the application is told with SESSION_HANDLING_ACTIVATED, with the media delivery session identifier and the Media Entry Point URL',
                  len(activated) == 1 and activated[0].get('mediaDeliverySessionIdentifier') == identifier and activated[0].get('mediaEntryPointUrl') == MPD_URL, str(activated))
        playback = (events('trigger-playback') or [{}])[0]
        state['playback'] = playback
        run.check('s.playback', 'the Media Access Function is given the media delivery session identifier of the session and the Media Entry Point (the MPD URL of the application) in the playback request',
                  bool(UUID.fullmatch(identifier)) and playback.get('mediaDeliverySessionIdentifier') == identifier and [e.get('locator') for e in playback.get('entryPoints') or []] == [MPD_URL], str(playback)[:300])
        held = (events('held-service-access-information') or [{}])[0].get('information') or {}
        state['held'] = held
        configuration = (held.get('clientConsumptionReportingConfiguration') or {})
        metrics = [c for c in held.get('clientMetricsReportingConfigurations') or [] if c.get('metricsReportingConfigurationId') == state['metrics_id']]
        run.check('s.held', 'the Media Session Handler holds the Service Access Information of the Media AF as the Provider provisioned it: the Provisioning Session, the consumption reporting interval and access reporting, location reporting, and the metrics configuration with its offset and duration',
                  held.get('provisioningSessionId') == state['session'] and configuration.get('reportingInterval') == CONSUMPTION_INTERVAL and configuration.get('accessReporting') is True and held.get('locationReporting') is True
                  and len(metrics) == 1 and (metrics[0].get('reportingStartOffset'), metrics[0].get('reportingDuration')) == (METRICS_OFFSET, METRICS_DURATION), str(held)[:400])
        own = [e for e in exchanges if e.began >= (first.began if first else 0)]
        cites = [e.req_headers.get('cmcd-session', '') for e in own]
        run.check('s.cite', 'every request of the media delivery session at M5 cites the media delivery session identifier of the Media Session Handler (CMCD-Session with the key sid): %d requests' % len(own),
                  bool(own) and all(c == 'sid="%s"' % identifier for c in cites), str(sorted(set(cites))))
        etag = first.resp_headers.get('etag', '') if first else ''
        rechecks = [e for e in gets[1:] if e.began < state['update_time']] if 'update_time' in state else gets[1:]
        run.check('s.recheck', 'while the Service Access Information is unchanged the Media Session Handler checks for an update with a conditional GET that cites the entity tag and the modification time of its copy, and the Media AF answers 304 (Not Modified)',
                  bool(etag) and bool(rechecks) and all(e.req_headers.get('if-none-match') == etag and e.req_headers.get('if-modified-since') == first.resp_headers.get('last-modified') and e.status == 304 for e in rechecks),
                  'etag %r, %s' % (etag, [(e.req_headers.get('if-none-match'), e.req_headers.get('if-modified-since'), e.status) for e in rechecks[:3]]))
        answered = [e for e in gets if e.status in (200, 304)]
        run.check('s.maxage', 'every successful answer of the Media AF to the retrieval carries Cache-Control with max-age or Expires, which guide the checks of the Media Session Handler (%d answers)' % len(answered),
                  bool(answered) and all('max-age=' in e.resp_headers.get('cache-control', '') or e.resp_headers.get('expires') for e in answered), str([(e.status, e.resp_headers.get('cache-control'), e.resp_headers.get('expires')) for e in answered[:3]]))
        gaps_of_checks = gaps([first.began] + [e.began for e in rechecks]) if first else []
        run.check('s.recheck.time', 'the checks come when the time to live of the answer has elapsed (max-age of the Media AF) and not sooner',
                  bool(gaps_of_checks) and all(g >= 1.8 for g in gaps_of_checks), 'max-age %r, gaps %s' % (first.resp_headers.get('cache-control') if first else '', gaps_of_checks[:5]))
        conformance('the Service Access Information at M5', [e for e in exchanges if e.method == 'GET'], 's.openapi')

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('consumption', 'The Media Session Handler asks for a consumption report at the start and at every reporting interval with the parameters of the configuration, submits each report to the Media AF, which accepts and keeps it',
              '5.3.6.1, 5.3.6.2 and 9.6.2 of TS 26.510', requires=['session'])
    def step_consumption(run):
        exchanges = state['m5']
        identifier = state['identifier']
        ready = (events('ready') or [{'t': 0}])[0]
        asks = events('ask-consumption-report')
        first_ask = asks[0] if asks else {}
        run.check('c.playback', 'before the playback starts the Media Access Function is told what consumption reporting needs: accessReporting and locationReporting of the configuration (true and true)',
                  (state['playback'].get('consumptionRequest') or {}) == {'accessReporting': True, 'locationReporting': True}, str(state['playback'].get('consumptionRequest')))
        run.check('c.start', 'a consumption report is asked for at the start of consumption (the first request comes within a second of the player being ready) with the parameters of the configuration',
                  bool(asks) and 0 <= seconds(first_ask) - seconds(ready) <= 1.5 and first_ask.get('accessReporting') is True and first_ask.get('locationReporting') is True, '%s after ready %s' % (first_ask, round(seconds(first_ask) - seconds(ready), 2) if asks else '-'))
        updated_at = state['update_time'] if 'update_time' in state else float('inf')
        before_update = [seconds(a) for a in asks if seconds(a) < updated_at]
        spacing = gaps(before_update)
        run.check('c.interval', 'a consumption report is asked for at every reporting interval of the configuration (%d s): the requests of the first part of the session are %d to %.1f s apart (the interval restarts when a report arrives)' % (CONSUMPTION_INTERVAL, CONSUMPTION_INTERVAL, CONSUMPTION_INTERVAL + PLAYER_ANSWER + SLACK),
                  len(spacing) >= 2 and all(CONSUMPTION_INTERVAL <= g <= CONSUMPTION_INTERVAL + PLAYER_ANSWER + SLACK for g in spacing[:3]), 'gaps %s' % spacing)
        delivered_at = {d.get('number'): seconds(d) for d in events('deliver-consumption-report')}
        restarts = [round(seconds(b) - delivered_at[a['number']], 2) for a, b in zip(asks, asks[1:]) if seconds(b) < updated_at and a['number'] in delivered_at]
        run.check('c.reset', 'whenever a consumption report is produced the interval timer is reset and counts down again: the next request comes one interval (%d s) after the report, not one interval after the previous request (the player takes %.1f s to answer)' % (CONSUMPTION_INTERVAL, PLAYER_ANSWER),
                  len(restarts) >= 2 and all(CONSUMPTION_INTERVAL - 0.3 <= g <= CONSUMPTION_INTERVAL + 0.6 for g in restarts[:4]), 'time from the report to the next request: %s' % restarts)
        posts = [e for e in exchanges if e.method == 'POST' and '/consumption-reporting' in e.path]
        listed = list((state['first_sai'].get('clientConsumptionReportingConfiguration') or {}).get('serverAddresses') or [])
        expected = '%sprovisioning-sessions/%s/consumption-reporting/' % (listed[0], state['session']) if listed else ''
        run.check('c.post.where', 'each consumption report is submitted with POST to the address that the Service Access Information lists, then provisioning-sessions/{Provisioning Session}/consumption-reporting/, and not to the address that the Media Session Handler was given for M5 (%d reports)' % len(posts),
                  bool(posts) and bool(expected) and all('http://%s%s' % (e.listener, e.path) == expected for e in posts), '%s; %s' % (expected, sorted({'http://%s%s' % (e.listener, e.path) for e in posts})))
        run.check('c.post.json', 'the report is a JSON document (application/json) that carries the media delivery session identifier of the session as sessionId',
                  bool(posts) and all(e.req_headers.get('content-type', '').startswith('application/json') and e.req_body and json.loads(e.req_body.decode()).get('sessionId') == identifier for e in posts),
                  str([(e.req_headers.get('content-type'), e.req_body[:120]) for e in posts[:2]]))
        delivered = events('deliver-consumption-report')
        removed_at = state['remove_time'] if 'remove_time' in state else float('inf')
        given = [d for d in delivered if seconds(d) < removed_at - 1.0]       # a report that is in flight when the configuration is destroyed is not counted
        run.check('c.post.count', 'every report that the Media Stream Handler gave is submitted once, and the Media Session Handler submits nothing else (the reports of the first part of the session, up to the destruction of the configuration)',
                  len(given) >= 3 and len(posts) >= len(given) and len([e for e in posts if e.began < removed_at - 1.0]) == len(given), '%d given, %d submitted before the destruction' % (len(given), len([e for e in posts if e.began < removed_at - 1.0])))
        run.check('c.post.content', 'the reports are submitted as the Media Stream Handler gave them, with the session identifier added (same unit, same client, same entry)',
                  len(posts) >= len(given) and all({k: v for k, v in json.loads(p.req_body.decode()).items() if k != 'sessionId'} == json.loads(d['report']) for p, d in zip(posts, given)),
                  str([p.req_body[:100] for p in posts[:1]]))
        added_at = state['add_time'] if 'add_time' in state else float('inf')
        in_flight = [e for e in posts if removed_at - 1.0 <= e.began < added_at]      # submitted within a second of the destruction at M1, or after it and before the Media Session Handler has found it
        settled = [e for e in posts if e not in in_flight]
        run.check('c.post.status', 'the Media AF acknowledges each report with 200 (OK) and an empty body (a report that was in flight when the Provider destroyed the configuration is judged by c.post.flight)', bool(settled) and all(e.status == 200 and e.resp_body == b'' for e in settled), str([(e.status, e.resp_body[:50]) for e in settled]))
        refused = [e for e in in_flight if e.status == 403]
        processed = [e for e in posts if e not in refused]
        kept = stored(state['session'], 'consumption_reports')
        run.check('c.stored', 'the Media AF keeps every report that it accepted and nothing else: one file per submission with the bytes that the Media Session Handler sent (leaving out a report that it refused with 403 after the destruction of the configuration)',
                  sorted(kept.values()) == sorted(e.req_body for e in processed) and len(kept) == len(processed), '%d files, %d submissions, %d of them refused after the destruction' % (len(kept), len(posts), len(refused)))
        run.check('c.post.flight', 'a report that reaches the Media AF within a second of the destruction of the configuration, or after it and before the Media Session Handler has found it, is acknowledged with 200 (OK) if it came first, otherwise refused with 403 (Forbidden) and a problem details body, and then it is not kept (%d reports in flight, %d refused)' % (len(in_flight), len(refused)),
                  all((e.status == 200 and e.resp_body == b'') or (e.status == 403 and p.get('status') == 403 and p.get('title') and p.get('detail') and e.req_body not in kept.values()) for e, p in zip(in_flight, [(e.json() or {}) if e.status == 403 else {} for e in in_flight])),
                  str([(e.status, e.resp_body[:120]) for e in in_flight]))
        notified = [n for n in events('notification') if n.get('event') == 'NEW_CONSUMPTION_REPORT']
        run.check('c.notified', 'the application is told of each accepted report with NEW_CONSUMPTION_REPORT', len(notified) == len(processed), '%d notifications, %d accepted reports' % (len(notified), len(processed)))
        end = next((e for e in events('player-state') if e.get('state') == 'ENDED'), None)
        after = (events('after-the-end') or [{}])[0]
        run.check('c.stop', 'when the media delivery session comes to an end the interval timer is disabled: no further request for a report during the 5 s after the end',
                  bool(after) and after.get('asksAtTheEnd') == after.get('asksFiveSecondsLater') and end is not None, str(after))
        late = [e for e in posts if end is not None and e.began > seconds(end) + 1.0]
        run.check('c.stop.posts', 'no report is submitted after the end of the session (apart from one in flight)', end is not None and not late, '%d late submissions' % len(late))
        conformance('the consumption reports at M5', posts, 'c.openapi')

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('metrics', 'The Media Session Handler requests and submits QoE metrics reports from the offset of the configuration, for its duration and at its interval; the Media AF accepts and keeps them',
              '5.3.5.1, 5.3.5.2, 8.11.3.1 and 9.5.2 of TS 26.510', requires=['session'])
    def step_metrics(run):
        exchanges = state['m5']
        configuration_id = state['metrics_id']
        ready = (events('ready') or [{'t': 0}])[0]
        playback = state['playback'].get('qoeMetricsRequests') or []
        request = next((r for r in playback if r.get('configurationId') == configuration_id), {})
        run.check('m.playback', 'the Media Player is asked to create a metrics collection job for the configuration of the Service Access Information, with its scheme, its metrics, its sampling period and its reporting interval',
                  request.get('scheme') == QM10_SCHEME and request.get('metrics') == [QM10_METRIC] and request.get('samplingPeriod') == 1 and request.get('reportingInterval') == METRICS_INTERVAL, str(request))
        asks = events('ask-metrics-report')
        elapsed = [round(seconds(a) - seconds(ready), 2) for a in asks]
        slack = PLAYER_ANSWER + SLACK
        run.check('m.offset', 'no metrics are requested before the reportingStartOffset of the configuration (%d s after the start of the media delivery session) and the first request comes at the first interval after it' % METRICS_OFFSET,
                  bool(elapsed) and elapsed[0] >= METRICS_OFFSET - 0.3 and elapsed[0] <= METRICS_OFFSET + METRICS_INTERVAL + 1.5, 'requests at %s s after ready' % elapsed)
        run.check('m.duration', 'no metrics are requested after the reportingDuration (%d s) measured from the reporting start point has ended, and at least two are requested in the window' % METRICS_DURATION,
                  len(elapsed) >= 2 and all(e <= METRICS_OFFSET + METRICS_DURATION + 0.5 for e in elapsed), 'requests at %s s after ready' % elapsed)
        run.check('m.interval', 'the requests come at the reporting interval of the configuration (%d s): %d to %.1f s apart' % (METRICS_INTERVAL, METRICS_INTERVAL, METRICS_INTERVAL + slack),
                  len(elapsed) >= 2 and all(METRICS_INTERVAL <= g <= METRICS_INTERVAL + slack for g in gaps(elapsed)), 'gaps %s' % gaps(elapsed))
        posts = [e for e in exchanges if e.method == 'POST' and '/metrics-reporting/' in e.path]
        delivered = events('deliver-metrics-report')
        configured = {c.get('metricsReportingConfigurationId'): c for c in state['first_sai'].get('clientMetricsReportingConfigurations') or []}.get(configuration_id, {})
        listed = list(configured.get('serverAddresses') or [])
        expected = '%sprovisioning-sessions/%s/metrics-reporting/%s' % (listed[0], state['session'], configuration_id) if listed else ''
        run.check('m.post.where', 'each report is submitted with POST to the address that the configuration lists, then provisioning-sessions/{Provisioning Session}/metrics-reporting/{configuration identifier}, and not to the address that the Media Session Handler was given for M5',
                  bool(posts) and bool(expected) and all('http://%s%s' % (e.listener, e.path) == expected for e in posts), '%s; %s' % (expected, sorted({'http://%s%s' % (e.listener, e.path) for e in posts})))
        run.check('m.post.type', 'the media type of the report is the one of the scheme (application/3gpdash-qoe-report+xml) and the body is the report that the Media Stream Handler gave',
                  len(posts) == len(delivered) and len(posts) >= 2 and all(e.req_headers.get('content-type', '').split(';')[0] == XML_REPORT and e.req_body.decode() == d['report'] for e, d in zip(posts, delivered)),
                  '%d submitted, %d given, %s' % (len(posts), len(delivered), [e.req_headers.get('content-type') for e in posts[:2]]))
        run.check('m.post.status', 'the Media AF acknowledges each report with 200 (OK) and an empty body', bool(posts) and all(e.status == 200 and e.resp_body == b'' for e in posts), str([(e.status, e.resp_body[:50]) for e in posts]))
        kept = stored(state['session'], 'metrics_reports')
        run.check('m.stored', 'the Media AF keeps every report that it accepted, with the bytes that the Media Session Handler sent', sorted(kept.values()) == sorted(e.req_body for e in posts) and len(kept) == len(posts),
                  '%d files, %d submissions' % (len(kept), len(posts)))
        window = [e for e in posts if seconds({'t': e.began * 1000}) - seconds(ready) > METRICS_OFFSET + METRICS_DURATION + 1.5]
        run.check('m.window', 'no report is submitted after the window of the configuration has closed (offset plus duration, %d s)' % (METRICS_OFFSET + METRICS_DURATION), not window, '%d late submissions' % len(window))
        conformance('the metrics reports at M5', posts, 'm.openapi')

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('update', 'When the Provider changes the reporting interval at M1 the Media Session Handler acquires the updated Service Access Information and reports at the new interval',
              '5.2.12.4, 5.3.2.3 and 5.3.6.1 of TS 26.510', requires=['session'])
    def step_update(run):
        exchanges = state['m5']
        updated = state.get('update')
        run.check('u.m1', 'the Provider updates the reporting interval at M1 (200 OK) while the session runs', updated is not None and updated.last.status == 200 and updated.last.json().get('reportingInterval') == UPDATED_INTERVAL,
                  updated.last.describe() + ' ' + updated.last.text[:150] if updated else 'no update')
        gets = [e for e in exchanges if e.method == 'GET' and e.path == sai_path(ORG)]
        held_before = [e for e in gets if e.status == 200 and e.began < state.get('update_time', 0)]
        etag_before = held_before[-1].resp_headers.get('etag', '') if held_before else ''
        changed = [e for e in gets if e.status == 200 and state.get('update_time', 0) < e.began < state.get('remove_time', float('inf'))]
        run.check('u.etag', 'the Service Access Information that the Media AF sends after the update is a new one: the new reporting interval and an entity tag that differs from the one before',
                  bool(changed) and bool(changed[0].resp_headers.get('etag')) and changed[0].resp_headers.get('etag') != etag_before
                  and (changed[0].json().get('clientConsumptionReportingConfiguration') or {}).get('reportingInterval') == UPDATED_INTERVAL, 'before %r, after %r' % (etag_before, changed[0].resp_headers.get('etag') if changed else None))
        run.check('u.fetched', 'the Media Session Handler finds the update with its next check: a conditional GET that cites the old entity tag is answered with 200 (OK) and the new Service Access Information',
                  bool(changed) and bool(etag_before) and changed[0].req_headers.get('if-none-match') == etag_before and (changed[0].json().get('clientConsumptionReportingConfiguration') or {}).get('reportingInterval') == UPDATED_INTERVAL,
                  str([(e.req_headers.get('if-none-match'), e.status) for e in gets[-4:]]))
        later = [e for e in gets if changed and changed[0].began < e.began < state.get('remove_time', float('inf'))]
        run.check('u.etag.next', 'the checks after the update cite the new entity tag of the Media AF and are answered with 304', bool(later) and all(e.req_headers.get('if-none-match') == changed[0].resp_headers.get('etag') and e.status == 304 for e in later),
                  str([(e.req_headers.get('if-none-match'), e.status) for e in later[:3]]))
        held = (events('held-service-access-information-after-update') or [{}])[0].get('information') or {}
        run.check('u.held', 'the Media Session Handler holds the updated configuration: reportingInterval %d' % UPDATED_INTERVAL, (held.get('clientConsumptionReportingConfiguration') or {}).get('reportingInterval') == UPDATED_INTERVAL, str(held)[:300])
        asks_after = [a for a in events('ask-consumption-report') if state.get('update_time', 0) < seconds(a) < state.get('remove_time', float('inf'))]
        delivered_at = {d.get('number'): seconds(d) for d in events('deliver-consumption-report')}
        found_at = changed[0].ended if changed else float('inf')
        # the timer takes the interval of the configuration that the Media Session Handler holds when a report is produced; a report that the player hands over before the update was found still restarts the timer with the old interval
        restarts = [round(seconds(b) - delivered_at[a['number']], 2) for a, b in zip(asks_after, asks_after[1:]) if a['number'] in delivered_at and delivered_at[a['number']] > found_at + 0.3]
        run.check('u.interval', 'the Media Session Handler asks for the reports at the new interval (%d s) once it has the update: from every report that the player hands over after the update was found, the next request comes one new interval later (and not after the old interval of %d s)' % (UPDATED_INTERVAL, CONSUMPTION_INTERVAL),
                  len(restarts) >= 1 and all(UPDATED_INTERVAL - 0.3 <= g <= UPDATED_INTERVAL + 0.6 for g in restarts), 'gaps between the requests after the update %s; from a report after the update was found to the next request %s' % (gaps([seconds(a) for a in asks_after]), restarts))
        conformance('the update at M5', [e for e in exchanges if e.method == 'GET'], 'u.openapi')

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('reconfigure', 'When the Provider destroys the Client Consumption Reporting Configuration the Media Session Handler deactivates consumption reporting for the running session; when the Provider creates it again the Media Session Handler activates it',
              '5.2.12.2, 5.2.12.5, 5.3.2.3 and 5.3.6.1 of TS 26.510', requires=['session'])
    def step_reconfigure(run):
        exchanges = state['m5']
        gets = [e for e in exchanges if e.method == 'GET' and e.path == sai_path(ORG)]
        removed = state.get('remove')
        added = state.get('add')
        run.check('x.remove.m1', 'the Provider destroys the Consumption Reporting Configuration at M1 while the session runs (204 No Content)', removed is not None and removed.last.status == 204,
                  removed.last.describe() + ' ' + removed.last.text[:150] if removed else 'no removal')
        gone = [e for e in gets if e.status == 200 and e.began > state.get('remove_time', float('inf')) and e.began < state.get('add_time', float('inf'))]
        run.check('x.remove.fetched', 'the Media Session Handler finds the removal with its next check of the Service Access Information: a conditional GET is answered with 200 (OK) and a Service Access Information without a Client Consumption Reporting Configuration',
                  bool(gone) and not (gone[0].json() or {}).get('clientConsumptionReportingConfiguration'), str([(e.status, str(e.json())[:120]) for e in gone[:2]]))
        after = (events('held-service-access-information-after-removal') or [{}])[0]
        run.check('x.remove.held', 'the Media Session Handler no longer holds a Client Consumption Reporting Configuration', after.get('configurationHeld') is False, str(after))
        stopped = [n for n in events('notification') if n.get('event') == 'CONSUMPTION_REPORTING_STOPPED' and seconds(n) > state.get('remove_time', float('inf')) and seconds(n) < state.get('add_time', float('inf'))]
        run.check('x.remove.stopped', 'the consumption reporting procedure is deactivated for the running session: the application is told with CONSUMPTION_REPORTING_STOPPED', len(stopped) == 1, str(stopped))
        quiet = (events('after-removal') or [{}])[0]
        run.check('x.remove.quiet', 'no consumption report is asked for during the eight seconds after the Media Session Handler has the change (four reporting intervals)',
                  bool(quiet) and quiet.get('asksAtTheRemoval') == quiet.get('asksEightSecondsLater'), str(quiet))
        sent = [e for e in exchanges if e.method == 'POST' and '/consumption-reporting' in e.path and state.get('remove_time', float('inf')) + 6 < e.began < state.get('add_time', float('inf'))]
        run.check('x.remove.posts', 'no consumption report is submitted while the configuration is destroyed (from six seconds after its destruction)', not sent, '%d submissions' % len(sent))
        run.check('x.add.m1', 'the Provider creates the Consumption Reporting Configuration again at M1 (201 Created)', added is not None and added.last.status == 201, added.last.describe() + ' ' + added.last.text[:150] if added else 'no creation')
        fetched = [e for e in gets if e.status == 200 and e.began > state.get('add_time', float('inf'))]
        run.check('x.add.fetched', 'the Media Session Handler finds the new configuration with its next check: a conditional GET is answered with 200 (OK) and a Service Access Information with a Client Consumption Reporting Configuration',
                  bool(fetched) and bool((fetched[0].json() or {}).get('clientConsumptionReportingConfiguration')), str([(e.status, str(e.json())[:120]) for e in fetched[:2]]))
        activated = [n for n in events('notification') if n.get('event') == 'CONSUMPTION_REPORTING_ACTIVATED' and seconds(n) > state.get('add_time', float('inf'))]
        run.check('x.add.activated', 'the consumption reporting procedure is activated for the running session: the application is told with CONSUMPTION_REPORTING_ACTIVATED', len(activated) == 1, str(activated))
        later = [e for e in exchanges if e.method == 'POST' and '/consumption-reporting' in e.path and e.began > state.get('add_time', float('inf'))]
        run.check('x.add.reports', 'reports are submitted again, to the address of the new configuration (at least two)', len(later) >= 2 and all(e.status == 200 for e in later), '%d submissions after the creation' % len(later))
        asks = [seconds(a) for a in events('ask-consumption-report') if seconds(a) > state.get('add_time', float('inf'))]
        run.check('x.add.interval', 'the requests for reports come at the interval of the new configuration (%d s) and not at the interval of the destroyed one (%d s)' % (CONSUMPTION_INTERVAL, UPDATED_INTERVAL),
                  len(gaps(asks)) >= 1 and all(CONSUMPTION_INTERVAL <= g <= CONSUMPTION_INTERVAL + PLAYER_ANSWER + SLACK for g in gaps(asks)[:3]), 'gaps %s' % gaps(asks))
        conformance('the removal and the creation at M1 and the checks at M5', [x for x in (removed.exchanges if removed else [])] + [x for x in (added.exchanges if added else [])] + [e for e in exchanges if e.method == 'GET'], 'x.openapi')

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('end', 'The media delivery session ends when the application destroys it, and the run leaves no process behind', '11.2.2.2 of TS 26.510', requires=['session'])
    def step_end(run):
        destroyed = (events('destroyed') or [{}])[0]
        terminated = [n for n in events('notification') if n.get('event') == 'SESSION_HANDLING_TERMINATED' and n.get('mediaDeliverySessionIdentifier') == state['identifier']]
        run.check('e.terminated', 'destroyMediaDeliverySession() releases the session: the application is told once with SESSION_HANDLING_TERMINATED for its identifier and the Media Entry Point URL, and the state is no longer ACTIVE',
                  len(terminated) == 1 and terminated[0].get('mediaEntryPointUrl') == MPD_URL and destroyed.get('state') != 'ACTIVE', '%s %s' % (terminated, destroyed))
        replaced = [n for n in events('notification') if n.get('event') == 'SESSION_HANDLING_TERMINATED' and n.get('mediaDeliverySessionIdentifier') != state['identifier']]
        run.note('e.replaced', 'Creating the media delivery session of the provisioned service on the Media Stream Handler instance that still held the ERRORED session of the unknown service ended that session with SESSION_HANDLING_TERMINATED (%s). '
                 'Clause 11.2.2.1 says nothing about a second creation on an instance that has a session; the Media Session Handler documents this as its implementation choice.' % (replaced,))
        left = state['jvm'].leftovers() if 'jvm' in state else ['no client']
        run.check('e.clean', 'no process of the Gradle run is left behind', not left, str(left))
