# License: 5G-MAG Public License (v1.0)
# Author: Jordi J. Gimenez (5G-MAG)
# Copyright: (C) 2026 5G-MAG Association
"""Feature 3a, consumption reporting and metrics reporting: provisioned at M1, reported at M5.

The Media Application Provider (the m1-client command line) provisions a Consumption Reporting Configuration and Metrics Reporting Configurations at the
Media AF. The Service Access Information that a client reads at M5 (plain curl) lists the configurations and the Media AF addresses to report to. The client
then submits consumption reports and metrics reports to those addresses (plain curl, JSON built from the pinned OpenAPI files) and the Media AF answers
with the status that the clauses give. What the Media AF keeps of an accepted report is read where it keeps it: in the directory of the configuration item
maf.dataCollectionDir (no clause names the place; it is the implementation choice of this Media AF and the only place where a report can be seen).
No Media AS and no Origin are needed: reporting is a function of the Media AF and the Provisioning Session.
"""
import json
import os
import re
import time
import urllib.parse
from typing import Dict, List

TITLE = 'Feature 3a: consumption and metrics reporting (Provider at M1, client at M5, Media AF)'
SPECIFICATIONS = {'TS 26.510': 'V19.2.0 (M1 reporting configurations, Service Access Information, M5 reporting)', 'TS 26.512': 'V19.3.0 (metrics schemes and vocabularies, client data)',
                  'TS 29.571': 'V19.8.0 (ProblemDetails, OpenAPI)'}
NOT_PROVEN = [
    'The Media Session Handler of the Android client is not run: the client at M5 is plain curl with reports that are built from the pinned OpenAPI files. Which of the listed server addresses a client chooses (at random), when it reports (intervals, offsets, thresholds, sampling, location filters) and what it measures are behaviour of the client and are not proven.',
    'Only the JSON metrics report of the CMCD schemes is submitted as a valid report. The XML reports of the 3GPP DASH scheme (QM10) and the VR scheme are not built (their format is in TS 26.247 and TS 26.118, which this feature does not pin); a malformed XML report is submitted to show that it is refused.',
    'Where the Media AF keeps an accepted report is read from maf.dataCollectionDir, which no clause names. The onward path of reports to a data collection function (R4, DCAF) is outside this feature, as are uplink, CMMF, RTC and eMBMS.',
    'The answers 202 (Accepted) and 503 (Service Unavailable) of the submit operations are not provoked: the Media AF stores a report before it answers, and an overloaded endpoint cannot be made to happen reliably in a short run.',
    'M1 and M5 run over plain HTTP without OAuth 2.0 access tokens: authorization and transport security are not exercised.',
]

ORG = 'org.example.reporting'
ORG_PLAIN = 'org.example.reporting-none'          # a Provisioning Session without reporting configurations
APP_ID = 'conformance.reporting'
SESSION_UUID = '6f9619ff-8b86-d011-b42d-00cf4fc964ff'
CMCD_SCHEME = 'urn:3gpp:5gms:metrics:common-media-client-data:session'
CMCD_METRIC = 'urn:3gpp:5gms:event-exposure:common-media-client-data#session/pr'
QM10_SCHEME = 'urn:3GPP:ns:PSS:DASH:QM10'
QM10_METRIC = 'urn:3GPP:ns:PSS:DASH:QM10#AvgThroughput'
JSON_REPORT = 'application/3gpp-media-delivery-metrics-report+json'
XML_REPORT = 'application/3gpdash-qoe-report+xml'


def now() -> str:
    return time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())


def start(chain):
    """only the Media AF: reports are kept in a directory of the run"""
    chain.network()
    chain.reports = os.path.join(chain.work, 'reports')
    chain.start_af(servers=[('127.0.0.50', 17782)], settings={'dataCollectionDir': chain.reports})


def build(run, world):
    import stack
    from observe import M1_ROOT, M5_ROOT, M5_ADDRESS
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
        run.check(key, '%s: every request and response body conforms to the pinned OpenAPI files (%d exchanges)' % (key_label, len(exchanges)),
                  not problems, '; '.join(problems[:4]))

    def problem(key: str, label: str, exchange, status: int) -> bool:
        try:
            body = json.loads(exchange.resp_body.decode()) if exchange.resp_body else None
        except ValueError:
            body = None
        return run.check(key, label, exchange.status == status and exchange.content_type == 'application/problem+json' and isinstance(body, dict)
                         and body.get('status', status) == status, '%s, %s, %s' % (exchange.describe(), exchange.content_type, exchange.text[:200]))

    def negatively(exchanges):
        """the exchanges of a request that is wrong on purpose: only the answer is validated against the OpenAPI files"""
        import copy
        copies = []
        for exchange in exchanges:
            clone = copy.copy(exchange)
            clone.actor = 'provider-negative'
            copies.append(clone)
        return copies

    def stored(session: str, kind: str) -> Dict[str, bytes]:
        """the reports of a class that the Media AF keeps for a Provisioning Session: file name to content"""
        directory = os.path.join(chain.reports, session, kind)
        found: Dict[str, bytes] = {}
        if os.path.isdir(directory):
            for name in sorted(os.listdir(directory)):
                with open(os.path.join(directory, name), 'rb') as handle:
                    found[name] = handle.read()
        return found

    def sai(label: str = 'Service Access Information', service: str = ORG):
        return world.curl(label, 'GET', 'http://%s:%d%s/service-access-information/%s' % (M5_ADDRESS, stack.AF_PORT, M5_ROOT, service), actor='m5')

    def consumption_url(base: str, session: str) -> str:
        return '%sprovisioning-sessions/%s/consumption-reporting' % (base, session)

    def metrics_url(base: str, session: str, identifier: str) -> str:
        return '%sprovisioning-sessions/%s/metrics-reporting/%s' % (base, session, identifier)

    def consumption_report(client: str = 'client-1', **more) -> dict:
        unit = {'mediaConsumed': 'video-1', 'startTime': now(), 'duration': 10}
        document = {'reportingClientId': client, 'sessionId': SESSION_UUID, 'mediaPlayerEntry': 'https://media.example.org/m4d/provisioning-session-x/manifest.mpd', 'consumptionReportingUnits': [unit]}
        document.update(more)
        return document

    def metrics_report(session: str, client: str = 'client-1', **more) -> dict:
        sample = {'sampleTimestamp': now(), 'mediaStreamingClientData': {'requestUrl': 'https://media.example.org/m4d/segment-1.m4s', 'cmcdSessionInfo': {'sid': SESSION_UUID, 'pr': 1.0}}}
        document = {'reportTimestamp': now(), 'sessions': [{'clientId': client, 'provisioningSessionId': session, 'sessionId': SESSION_UUID, 'samples': [sample]}]}
        document.update(more)
        return document

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('sessions', 'The Provider creates two Provisioning Sessions; before any reporting configuration exists the Service Access Information lists none',
              '5.2.2.2, 5.3.2.3 and 9.2.3.1 of TS 26.510', requires=[])
    def step_sessions(run):
        first = cli('create the Provisioning Session', 'provisioning', 'create', world.m1_address, ORG, APP_ID)
        run.equal('s.create.exit', 'the Provider creates a Provisioning Session (the command line exits with 0)', 0, first.code)
        state['session'] = first.last.json().get('provisioningSessionId', '') if first.last.resp_body else ''
        other = cli('create the Provisioning Session without reporting', 'provisioning', 'create', world.m1_address, ORG_PLAIN, APP_ID)
        run.equal('s.create2.exit', 'the Provider creates a second Provisioning Session that will get no reporting configuration', 0, other.code)
        state['plain'] = other.last.json().get('provisioningSessionId', '') if other.last.resp_body else ''
        state['url'] = '%s/provisioning-sessions/%s' % (world.m1_base, state['session'])
        before = sai('Service Access Information before the configurations')
        body = before.json() if before.status == 200 else {}
        run.check('s.sai.none', 'the Service Access Information of a Provisioning Session without reporting configurations has neither a Client Consumption Reporting Configuration nor Client Metrics Reporting Configurations (both are present only if activated)',
                  before.status == 200 and 'clientConsumptionReportingConfiguration' not in body and 'clientMetricsReportingConfigurations' not in body, before.describe() + ' ' + before.text[:200])
        refused_metrics = world.curl('a report before any configuration exists', 'POST', metrics_url('http://%s:%d%s/' % (M5_ADDRESS, stack.AF_PORT, M5_ROOT), state['session'], 'unknown'),
                                     {'Content-Type': JSON_REPORT}, json.dumps(metrics_report(state['session'])).encode(), actor='m5-negative')
        problem('s.report.none', 'a report for a Provisioning Session for which metrics reporting is not provisioned is refused with 403 (Forbidden) and an error message body', refused_metrics, 403)
        conformance('the Service Access Information before the configurations', first.exchanges + other.exchanges + [before], 's.openapi')

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('consumption', 'The Provider creates, reads, updates and refuses a Consumption Reporting Configuration at M1; the Service Access Information at M5 lists it with the Media AF addresses',
              '5.2.12.2 to 5.2.12.5, 8.12.3.1 and 9.2.3.1 of TS 26.510', requires=['sessions'])
    def step_consumption(run):
        session = state['session']
        resource = '/provisioning-sessions/%s/consumption-reporting-configuration' % session
        created = cli('create the Consumption Reporting Configuration (no parameter)', 'consumption', 'create', world.m1_address, session)
        run.equal('c.create.exit', 'the Provider activates consumption reporting with a Consumption Reporting Configuration (the command line exits with 0)', 0, created.code)
        post = created.last
        run.check('c.create.request', 'the creation is a POST to the well-known sub-resource consumption-reporting-configuration of the Provisioning Session with a JSON body',
                  post.method == 'POST' and post.path == M1_ROOT + resource and post.req_headers.get('content-type', '').startswith('application/json'), post.describe())
        run.equal('c.create.status', 'a successful creation returns 201 (Created)', 201, post.status)
        run.equal('c.create.location', 'the request URL is returned as the value of the Location header', post.url, post.resp_headers.get('location', ''))
        run.check('c.create.body', 'the response body is a representation of the current state of the Consumption Reporting Configuration resource (a JSON object)',
                  post.status == 201 and isinstance(post.json(), dict), post.text[:200])
        defaults = sai('Service Access Information with the configuration of no parameter')
        client = (defaults.json() if defaults.status == 200 else {}).get('clientConsumptionReportingConfiguration') or {}
        run.check('c.sai.present', 'the Service Access Information has a Client Consumption Reporting Configuration, present because consumption reporting is activated for the Provisioning Session',
                  defaults.status == 200 and isinstance(client, dict) and bool(client), defaults.text[:300])
        run.check('c.sai.defaults', 'the parameters that the Provider omitted get their defaults in the Client Consumption Reporting Configuration: samplePercentage 100.0 and accessReporting false',
                  client.get('samplePercentage') == 100 and client.get('accessReporting') is False and 'reportingInterval' not in client, str(client))
        again = cli('create the Consumption Reporting Configuration again', 'consumption', 'create', world.m1_address, session, '-i', '5')
        refused = again.last
        run.check('c.create.second', 'there is at most one Consumption Reporting Configuration for a Provisioning Session: a second creation is refused with a client error and an error message body',
                  400 <= refused.status < 500 and refused.content_type == 'application/problem+json', refused.describe() + ' ' + refused.text[:160])
        unchanged = world.m1_raw('retrieve after the refused creation', 'GET', resource)
        run.check('c.create.second-unchanged', 'the refused creation changed nothing: the configuration is as it was', unchanged.status == 200 and unchanged.json() == post.json(), unchanged.text[:200])

        # a configuration that the Media AF does not support is refused at creation and leaves the resource uncreated (the second Provisioning Session)
        plain = state['plain']
        # the command line of the Provider refuses a percentage above 100 before it sends anything, so the request that the Media AF has to refuse is sent as it is
        bad = world.m1_raw('create a Consumption Reporting Configuration with a sample percentage above 100', 'POST', '/provisioning-sessions/%s/consumption-reporting-configuration' % plain,
                           {'Content-Type': 'application/json'}, b'{"samplePercentage":150}', negative=True)
        problem('c.create.bad', 'a Consumption Reporting Configuration that is not supported is refused with 400 (Bad Request) and an error message body', bad, 400)
        gone = world.m1_raw('retrieve after the refused creation (second session)', 'GET', '/provisioning-sessions/%s/consumption-reporting-configuration' % plain)
        run.check('c.create.uncreated', 'the refused creation left the Consumption Reporting Configuration in an uncreated state', gone.status in (404, 410), gone.describe())

        # update: every parameter can be changed (the Provider uses PUT)
        updated = cli('update the Consumption Reporting Configuration', 'consumption', 'update', world.m1_address, session, '-i', '30', '-p', '50.5', '-a')
        put = updated.last
        run.check('c.update.request', 'the update is a PUT to the Consumption Reporting Configuration with a JSON body', put.method == 'PUT' and put.path == M1_ROOT + resource, put.describe())
        run.equal('c.update.status', 'a successful update returns 200 (OK)', 200, put.status)
        run.check('c.update.body', 'the response body is a representation of the current state: all three parameters are updated (reportingInterval 30, samplePercentage 50.5, accessReporting true)',
                  put.status == 200 and put.json() == {'reportingInterval': 30, 'samplePercentage': 50.5, 'accessReporting': True}, put.text[:200])
        shown = cli('show the Consumption Reporting Configuration', 'consumption', 'show', world.m1_address, session)
        run.check('c.show', 'the Provider retrieves the Consumption Reporting Configuration with 200 (OK) and the representation of the current state',
                  shown.code == 0 and shown.last.status == 200 and shown.last.json() == put.json(), shown.last.describe() + ' ' + shown.last.text[:200])
        same = world.m1_raw('the same update again', 'PUT', resource, {'Content-Type': 'application/json'}, json.dumps(put.json()).encode())
        run.check('c.update.nochange', 'an acceptable update that results in no change is answered with 204 (No Content) and an empty body', same.status == 204 and same.resp_body == b'', same.describe() + ' ' + same.text[:80])
        before = world.m1_raw('retrieve before the refused updates', 'GET', resource).json()
        too_high = world.m1_raw('update with a sample percentage above 100', 'PUT', resource, {'Content-Type': 'application/json'}, b'{"samplePercentage":150}', negative=True)
        problem('c.update.bad', 'an update that the Media AF does not accept is refused with 400 (Bad Request) and an error message body', too_high, 400)
        zero = world.m1_raw('update with a reporting interval of zero', 'PUT', resource, {'Content-Type': 'application/json'}, b'{"reportingInterval":0}', negative=True)
        problem('c.update.zero', 'a reporting interval that is not greater than zero is refused with 400 (Bad Request) and an error message body', zero, 400)
        after = world.m1_raw('retrieve after the refused updates', 'GET', resource)
        run.check('c.update.kept', 'the refused updates left the resource in the state immediately prior to the update operation', after.status == 200 and after.json() == before, after.text[:200])
        patched = world.m1_raw('update with HTTP PATCH', 'PATCH', resource, {'Content-Type': 'application/merge-patch+json'}, b'{"reportingInterval":45}')
        run.check('c.patch', 'an update with HTTP PATCH is accepted (the clause names PATCH and PUT): 200 (OK) and the new reportingInterval in the representation',
                  patched.status == 200 and patched.json().get('reportingInterval') == 45, patched.describe() + ' ' + patched.text[:200])
        after_patch = patched.json() if patched.status == 200 else {}
        if after_patch.get('accessReporting') != before.get('accessReporting'):
            run.note('c.patch.merge', 'A JSON merge patch that names only reportingInterval changed accessReporting as well: before the patch the Media AF held %r, after it %r (samplePercentage %r before, %r after). '
                     'The media type application/merge-patch+json leaves the members that the patch does not name as they are (RFC 7396); the clause says that the replacement representation is in the body of the request, '
                     'so it is not clear that the clause demands merge semantics. Reported as a candidate defect of the Media AF.' % (before.get('accessReporting'), after_patch.get('accessReporting'), before.get('samplePercentage'), after_patch.get('samplePercentage')))
        # back to the values that the later steps rely on
        restored = cli('restore the Consumption Reporting Configuration', 'consumption', 'update', world.m1_address, session, '-i', '30', '-p', '50.5', '-a')
        run.equal('c.restore', 'the Provider sets the configuration that the reports are submitted under (200)', 200, restored.last.status)
        listed = sai('Service Access Information with the updated configuration')
        client = (listed.json() if listed.status == 200 else {}).get('clientConsumptionReportingConfiguration') or {}
        state['sai'] = listed.json() if listed.status == 200 else {}
        run.check('c.sai.values', 'the Client Consumption Reporting Configuration carries the provisioned values: reportingInterval 30, samplePercentage 50.5, accessReporting true',
                  client.get('reportingInterval') == 30 and client.get('samplePercentage') == 50.5 and client.get('accessReporting') is True, str(client))
        addresses = client.get('serverAddresses') or []
        run.check('c.sai.servers', 'serverAddresses lists at least one Media AF address, each an absolute http or https URL that ends in a slash (an opaque base URL)',
                  bool(addresses) and all(re.fullmatch(r'https?://[^/?#]+/\S*/', a) for a in addresses), str(addresses))
        state['consumption_base'] = addresses[0] if addresses else ''
        conformance('consumption reporting configuration at M1 and M5', created.exchanges + again.exchanges + [bad] + updated.exchanges + shown.exchanges
                    + [unchanged, gone, same, too_high, zero, after, patched, defaults, listed], 'c.openapi')

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('metrics', 'The Provider creates, reads, updates and refuses Metrics Reporting Configurations at M1; the Service Access Information at M5 lists them with the Media AF addresses',
              '5.2.11.2 to 5.2.11.5, 8.11.3.1, 9.2.3.1 of TS 26.510; 7.8.1 and E.2 of TS 26.512', requires=['sessions'])
    def step_metrics(run):
        session = state['session']
        base_path = '/provisioning-sessions/%s/metrics-reporting-configurations' % session
        full = {'scheme': CMCD_SCHEME, 'samplingPeriod': 5, 'reportingInterval': 20, 'samplePercentage': 75.5, 'reportingStartOffset': 2, 'reportingDuration': 600,
                'urlFilters': ['.*\\.mpd'], 'sliceScope': [{'sst': 1, 'sd': '000001'}], 'dataNetworkName': 'internet', 'metrics': [CMCD_METRIC],
                'positiveCrossingThresholds': {CMCD_METRIC: [2.0]}, 'negativeCrossingThresholds': {CMCD_METRIC: [0.5]}}
        state['full'] = full
        created = cli('create the Metrics Reporting Configuration (CMCD scheme)', 'metrics', 'create', world.m1_address, session, write_json('metrics-cmcd.json', full))
        run.equal('m.create.exit', 'the Provider creates a Metrics Reporting Configuration (the command line exits with 0)', 0, created.code)
        post = created.last
        body = post.json() if post.status == 201 else {}
        state['metrics_id'] = body.get('metricsReportingConfigurationId', '')
        run.check('m.create.request', 'the creation is a POST to the well-known sub-resource metrics-reporting-configurations of the Provisioning Session with a JSON body',
                  post.method == 'POST' and post.path == M1_ROOT + base_path and post.req_headers.get('content-type', '').startswith('application/json'), post.describe())
        run.equal('m.create.status', 'a successful creation returns 201 (Created)', 201, post.status)
        run.check('m.create.location', 'the resource URL of the new Metrics Reporting Configuration, including its resource identifier, is the value of the Location header',
                  bool(state['metrics_id']) and post.resp_headers.get('location', '').endswith('%s/%s' % (base_path, state['metrics_id'])), 'Location %r, id %r' % (post.resp_headers.get('location'), state['metrics_id']))
        run.check('m.create.body', 'the response body is a representation of the current state of the resource, including the identifier that the Media AF assigned, with the values that were provisioned',
                  bool(state['metrics_id']) and all(body.get(k) == v for k, v in full.items()), str(body)[:400])
        second = dict(scheme=QM10_SCHEME, samplingPeriod=10, metrics=[QM10_METRIC])
        two = cli('create a second Metrics Reporting Configuration (3GPP DASH scheme)', 'metrics', 'create', world.m1_address, session, write_json('metrics-qm10.json', second))
        state['qm10_id'] = two.last.json().get('metricsReportingConfigurationId', '') if two.last.status == 201 else ''
        run.check('m.create.different', 'the operation may be performed several times in a Provisioning Session: the second resource has a different identifier',
                  two.last.status == 201 and bool(state['qm10_id']) and state['qm10_id'] != state['metrics_id'], '%s and %s' % (state['metrics_id'], state['qm10_id']))
        count_before = len(((sai('Service Access Information before the refusals').json()).get('clientMetricsReportingConfigurations')) or [])
        unsupported_scheme = cli('create with a scheme that is not supported', 'metrics', 'create', world.m1_address, session, write_json('metrics-bad-scheme.json', dict(full, scheme='urn:example:unknown-scheme')))
        problem('m.create.scheme', 'a metrics scheme that the Media AF does not support is refused with 400 (Bad Request) and an error message body', unsupported_scheme.last, 400)
        unsupported_metric = cli('create with a metric that is not supported', 'metrics', 'create', world.m1_address, session,
                                 write_json('metrics-bad-metric.json', dict(full, metrics=['urn:3gpp:5gms:event-exposure:common-media-client-data#session/no-such-key'])))
        problem('m.create.metric', 'a metric that the Media AF does not support for the scheme is refused with 400 (Bad Request) and an error message body', unsupported_metric.last, 400)
        count_after = len(((sai('Service Access Information after the refusals').json()).get('clientMetricsReportingConfigurations')) or [])
        run.check('m.create.uncreated', 'the refused creations left the resources uncreated: the Service Access Information lists the same number of configurations as before (%d)' % count_before,
                  count_before == 2 and count_after == count_before, '%s before, %s after' % (count_before, count_after))

        shown = cli('show the Metrics Reporting Configuration', 'metrics', 'show', world.m1_address, session, state['metrics_id'])
        raw = world.m1_raw('retrieve the Metrics Reporting Configuration', 'GET', '%s/%s' % (base_path, state['metrics_id']))
        run.check('m.show', 'the Provider retrieves the target Metrics Reporting Configuration with 200 (OK) and its representation in the body',
                  shown.code == 0 and raw.status == 200 and raw.json() == body, raw.describe() + ' ' + raw.text[:200])
        changed = dict(full, reportingInterval=25, samplePercentage=60)
        updated = cli('update the Metrics Reporting Configuration', 'metrics', 'update', world.m1_address, session, state['metrics_id'], write_json('metrics-update.json', changed))
        put = updated.last
        run.check('m.update.request', 'the update is a PUT to the Metrics Reporting Configuration with a JSON body', put.method == 'PUT' and put.path.endswith('%s/%s' % (base_path, state['metrics_id'])), put.describe())
        run.equal('m.update.status', 'a successful update returns 200 (OK)', 200, put.status)
        run.check('m.update.body', 'the representation of the current state shows the updated values (reportingInterval 25, samplePercentage 60) and the same identifier',
                  put.status == 200 and put.json().get('reportingInterval') == 25 and put.json().get('samplePercentage') == 60 and put.json().get('metricsReportingConfigurationId') == state['metrics_id'], put.text[:300])
        held = world.m1_raw('retrieve before the refused updates', 'GET', '%s/%s' % (base_path, state['metrics_id'])).json()
        bad_scheme = world.m1_raw('update with a scheme that is not supported', 'PUT', '%s/%s' % (base_path, state['metrics_id']), {'Content-Type': 'application/json'},
                                  json.dumps(dict(changed, scheme='urn:example:unknown-scheme')).encode())
        problem('m.update.scheme', 'an update with a metrics scheme that the Media AF does not support is refused with 400 (Bad Request) and an error message body', bad_scheme, 400)
        read_only = world.m1_raw('update that changes the identifier', 'PUT', '%s/%s' % (base_path, state['metrics_id']), {'Content-Type': 'application/json'},
                                 json.dumps(dict(changed, metricsReportingConfigurationId='another-identifier')).encode())
        problem('m.update.readonly', 'an attempt to modify the read-only identifier is rejected with 403 (Forbidden) and an error message body', read_only, 403)
        kept = world.m1_raw('retrieve after the refused updates', 'GET', '%s/%s' % (base_path, state['metrics_id']))
        run.check('m.update.kept', 'the refused updates left the resource in the state immediately prior to the update operation', kept.status == 200 and kept.json() == held, kept.text[:300])
        restored = cli('set the values that the reports are submitted under', 'metrics', 'update', world.m1_address, session, state['metrics_id'], write_json('metrics-restore.json', full))
        run.equal('m.restore', 'the Provider sets the configuration that the reports are submitted under (200)', 200, restored.last.status)
        conformance('metrics reporting configurations at M1', created.exchanges + two.exchanges + unsupported_scheme.exchanges + unsupported_metric.exchanges + shown.exchanges + [raw]
                    + updated.exchanges + [bad_scheme, read_only, kept] + restored.exchanges, 'm.openapi')

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('sai', 'The Service Access Information at M5 lists the consumption configuration, the metrics configurations and the Media AF addresses to report to',
              '5.3.2.3, 9.2.3.1, 9.5.2 and 9.6.2 of TS 26.510', requires=['consumption', 'metrics'])
    def step_sai(run):
        listed = sai('Service Access Information with both kinds of configuration')
        body = listed.json() if listed.status == 200 else {}
        state['sai'] = body
        run.equal('i.status', 'the Service Access Information is returned with 200 (OK)', 200, listed.status)
        run.check('i.session', 'the Service Access Information names the Provisioning Session and its type', body.get('provisioningSessionId') == state['session'] and body.get('provisioningSessionType') == 'MS_DOWNLINK', str(body)[:200])
        configurations = {c.get('metricsReportingConfigurationId'): c for c in body.get('clientMetricsReportingConfigurations') or []}
        run.check('i.metrics.present', 'clientMetricsReportingConfigurations is present because metrics reporting is provisioned and contains one entry for each Metrics Reporting Configuration (2)',
                  set(configurations) == {state['metrics_id'], state['qm10_id']}, str(sorted(configurations)))
        cmcd = configurations.get(state['metrics_id'], {})
        full = state['full']
        run.equal('i.metrics.id', 'metricsReportingConfigurationId is the same as the identifier provisioned at M1', state['metrics_id'], cmcd.get('metricsReportingConfigurationId'))
        run.equal('i.metrics.scheme', 'scheme is the URI of the metrics scheme that reports use', CMCD_SCHEME, cmcd.get('scheme'))
        run.check('i.metrics.timing', 'reportingInterval, reportingStartOffset, reportingDuration and samplePercentage are those of the Metrics Reporting Configuration (20, 2, 600, 75.5)',
                  (cmcd.get('reportingInterval'), cmcd.get('reportingStartOffset'), cmcd.get('reportingDuration'), cmcd.get('samplePercentage')) == (20, 2, 600, 75.5), str(cmcd))
        run.check('i.metrics.scope', 'sliceScope, dataNetworkName and urlFilters are those of the Metrics Reporting Configuration',
                  cmcd.get('sliceScope') == full['sliceScope'] and cmcd.get('dataNetworkName') == 'internet' and cmcd.get('urlFilters') == full['urlFilters'], str(cmcd))
        run.check('i.metrics.metrics', 'metrics lists the metrics to report, and the crossing thresholds are those of the Metrics Reporting Configuration',
                  cmcd.get('metrics') == [CMCD_METRIC] and cmcd.get('positiveCrossingThresholds') == full['positiveCrossingThresholds']
                  and cmcd.get('negativeCrossingThresholds') == full['negativeCrossingThresholds'], str(cmcd))
        run.check('i.metrics.sampling', 'the sampling period of the Metrics Reporting Configuration is carried (5)', cmcd.get('samplingPeriod') == 5, str(cmcd))
        qm10 = configurations.get(state['qm10_id'], {})
        run.check('i.metrics.second', 'the second entry carries the scheme and the metric of the second configuration, and samplePercentage 100.0 because the Provider omitted it',
                  qm10.get('scheme') == QM10_SCHEME and qm10.get('metrics') == [QM10_METRIC] and qm10.get('samplePercentage') == 100, str(qm10))
        servers = [c.get('serverAddresses') or [] for c in configurations.values()]
        run.check('i.metrics.servers', 'every Client Metrics Reporting Configuration has serverAddresses with at least one opaque base URL',
                  all(s and all(re.fullmatch(r'https?://[^/?#]+/\S*/', a) for a in s) for s in servers) and len(servers) == 2, str(servers))
        state['metrics_base'] = (cmcd.get('serverAddresses') or [''])[0]
        consumption = body.get('clientConsumptionReportingConfiguration') or {}
        run.check('i.consumption', 'the Client Consumption Reporting Configuration is present with serverAddresses, reportingInterval, samplePercentage and accessReporting',
                  bool(consumption.get('serverAddresses')) and consumption.get('reportingInterval') == 30 and consumption.get('samplePercentage') == 50.5 and consumption.get('accessReporting') is True, str(consumption))
        run.check('i.bases', 'the Media AF addresses are the base URLs of the M5 API of this Media AF: the endpoints of the following steps are built from them',
                  state['metrics_base'] == state['consumption_base'] and state['consumption_base'].startswith('http://127.0.0.24:') and state['consumption_base'].endswith('/3gpp-maf-session-handling/v1/'),
                  '%s and %s' % (state['consumption_base'], state['metrics_base']))
        other = sai('Service Access Information of the session without configurations', ORG_PLAIN)
        run.check('i.plain', 'the Service Access Information of the other Provisioning Session shows no reporting configuration', other.status == 200 and 'clientConsumptionReportingConfiguration' not in other.json()
                  and 'clientMetricsReportingConfigurations' not in other.json(), other.text[:200])
        conformance('Service Access Information', [listed, other], 'i.openapi')

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('consumption-report', 'A client submits consumption reports to the address in the Service Access Information: accepted with 200, kept by the Media AF; reports that cannot be accepted are refused',
              '5.3.6.2, 9.6.2, 9.6.3.1 and 9.6.3.2 of TS 26.510', requires=['sai'])
    def step_consumption_report(run):
        session = state['session']
        url = consumption_url(state['consumption_base'], session)
        json_type = {'Content-Type': 'application/json'}
        first_body = json.dumps(consumption_report('client-1')).encode()
        first = world.curl('submit a consumption report', 'POST', url, json_type, first_body)
        run.equal('r.c.status', 'the Media AF acknowledges the successful processing of a consumption report with 200 (OK)', 200, first.status)
        run.equal('r.c.empty', 'the response message has an empty body', b'', first.resp_body)
        if first.status == 200:
            world.spec_issues['m5-report-status'] = ('TS26510_Maf_SessionHandling_ConsumptionReporting.yaml and TS26510_Maf_SessionHandling_MetricsReporting.yaml list 202 and 204 (and errors) for the submission of a report and not 200, '
                                                     'but clauses 5.3.5.2 and 5.3.6.2 of TS 26.510 say that the Media AF shall return a 200 (OK) HTTP response message with an empty body to acknowledge the successful processing of the report. '
                                                     'The Media AF follows the clauses and so do the tests.')
        run.note('r.where', 'No clause names the place where the Media AF keeps an accepted report; this Media AF writes one file per report below maf.dataCollectionDir/<provisioning session>/consumption_reports or metrics_reports, and the tests read them there.')
        run.check('r.c.url', 'the report was submitted to the Media AF address of the Service Access Information followed by the Provisioning Session and consumption-reporting (the format of the reporting procedure)',
                  first.url == '%sprovisioning-sessions/%s/consumption-reporting' % (state['consumption_base'], session), first.url)
        kept = stored(session, 'consumption_reports')
        run.check('r.c.kept', 'the report is where the Media AF keeps reports (maf.dataCollectionDir): one file with the bytes of the report',
                  list(kept.values()) == [first_body], '%d files: %s' % (len(kept), sorted(kept)))
        full = consumption_report('client-2', consumptionReportingUnits=[
            {'mediaConsumed': 'video-1', 'startTime': now(), 'duration': 10, 'clientEndpointAddress': {'domainName': 'ue.example.org', 'portNumbers': [49152]},
             'serverEndpointAddress': {'domainName': 'media.example.org', 'portNumbers': [443]}, 'sliceInfo': {'sst': 1, 'sd': '000001'}, 'dataNetworkName': 'internet',
             'locations': [{'locationIdentifierType': 'NCGI', 'location': '3150000001'}]},
            {'mediaConsumed': 'audio-1', 'startTime': now(), 'duration': 0}])
        second = world.curl('submit a consumption report with the optional properties', 'POST', url, json_type, json.dumps(full).encode())
        run.equal('r.c.full', 'a consumption report with several consumption reporting units and their optional properties (endpoint addresses, slice, data network, location) is accepted with 200 (OK)', 200, second.status)
        kept = stored(session, 'consumption_reports')
        run.check('r.c.kept2', 'both reports are kept as separate files, the second with the bytes that were submitted', len(kept) == 2 and json.dumps(full).encode() in kept.values(), '%d files' % len(kept))

        bad: List[tuple] = []

        def refuse(key: str, label: str, status: int, body: bytes, content_type: str = 'application/json', method: str = 'POST', target: str = url):
            exchange = world.curl(label, method, target, {'Content-Type': content_type} if body else {}, body or None, actor='m5-negative')
            bad.append((key, exchange))
            problem(key, label, exchange, status)
        refuse('r.c.syntax', 'a consumption report that is not JSON is refused with 400 (Bad Request) and an error message body', 400, b'{"reportingClientId": ')
        refuse('r.c.missing', 'a consumption report without the mandatory sessionId is refused with 400 (Bad Request) and an error message body', 400,
               json.dumps({k: v for k, v in consumption_report().items() if k != 'sessionId'}).encode())
        refuse('r.c.type', 'a consumption report whose reportingClientId is not a string is refused with 400 (Bad Request) and an error message body', 400, json.dumps(consumption_report(client=5)).encode())
        refuse('r.c.entry', 'a consumption report whose mediaPlayerEntry is not an absolute http or https URL is refused with 400 (Bad Request) and an error message body', 400,
               json.dumps(consumption_report(mediaPlayerEntry='not a url')).encode())
        refuse('r.c.unit', 'a consumption report with a reporting unit that lacks its duration is refused with 400 (Bad Request) and an error message body', 400,
               json.dumps(consumption_report(consumptionReportingUnits=[{'mediaConsumed': 'video-1', 'startTime': now()}])).encode())
        refuse('r.c.media-type', 'a consumption report that is not submitted as application/json is refused with 415 (Unsupported Media Type) and an error message body', 415,
               json.dumps(consumption_report()).encode(), 'text/plain')
        refuse('r.c.method', 'the only HTTP method that the endpoint supports is POST: a GET is refused with 405 (Method Not Allowed)', 405, b'', method='GET')
        refuse('r.c.none', 'a report for a Provisioning Session for which consumption reporting is not provisioned is refused with 403 (Forbidden) and an error message body', 403,
               json.dumps(consumption_report()).encode(), target=consumption_url(state['consumption_base'], state['plain']))
        refuse('r.c.unknown', 'a report for a Provisioning Session that does not exist is refused with 403 (Forbidden): consumption reporting is not provisioned for it', 403,
               json.dumps(consumption_report()).encode(), target=consumption_url(state['consumption_base'], 'no-such-session'))
        run.check('r.c.not-kept', 'a refused report is not processed: the Media AF keeps exactly the two accepted reports, and nothing for the sessions that are not provisioned',
                  len(stored(session, 'consumption_reports')) == 2 and not stored(state['plain'], 'consumption_reports') and not stored('no-such-session', 'consumption_reports'), '%d files' % len(stored(session, 'consumption_reports')))
        conformance('consumption reports', [first, second] + [e for _, e in bad], 'r.c.openapi')

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('metrics-report', 'A client submits metrics reports to the address in the Service Access Information: accepted with 200, kept by the Media AF; reports that cannot be accepted are refused',
              '5.3.5.2, 9.5.2, 9.5.3.2 of TS 26.510; 11.4.3 of TS 26.512', requires=['sai'])
    def step_metrics_report(run):
        session = state['session']
        url = metrics_url(state['metrics_base'], session, state['metrics_id'])
        headers = {'Content-Type': JSON_REPORT}
        first_body = json.dumps(metrics_report(session, 'client-1')).encode()
        first = world.curl('submit a metrics report', 'POST', url, headers, first_body)
        run.equal('r.m.status', 'the Media AF acknowledges the successful processing of a metrics report with 200 (OK)', 200, first.status)
        run.equal('r.m.empty', 'the response message has an empty body', b'', first.resp_body)
        run.check('r.m.url', 'the report was submitted to the Media AF address of the Service Access Information followed by the Provisioning Session, metrics-reporting and the metrics reporting configuration identifier',
                  first.url == '%sprovisioning-sessions/%s/metrics-reporting/%s' % (state['metrics_base'], session, state['metrics_id']), first.url)
        kept = stored(session, 'metrics_reports')
        run.check('r.m.kept', 'the report is where the Media AF keeps reports (maf.dataCollectionDir): one file with the bytes of the report', list(kept.values()) == [first_body], '%d files: %s' % (len(kept), sorted(kept)))
        sample_two = {'sampleTimestamp': now(), 'sliceInfo': {'sst': 1, 'sd': '000001'}, 'dataNetworkName': 'internet',
                      'mediaStreamingClientData': {'requestUrl': 'https://media.example.org/m4d/segment-2.m4s', 'cmcdSessionInfo': {'sid': SESSION_UUID, 'cid': 'content-1', 'v': 1, 'pr': 1.0}}}
        two = json.loads(json.dumps(metrics_report(session, 'client-2')))
        two['sessions'][0]['contentId'] = 'content-1'
        two['sessions'][0]['samples'].append(sample_two)
        second = world.curl('submit a metrics report with several samples', 'POST', url, headers, json.dumps(two).encode())
        run.equal('r.m.full', 'a metrics report with the optional properties and several samples is accepted with 200 (OK)', 200, second.status)
        run.check('r.m.kept2', 'both reports are kept as separate files, the second with the bytes that were submitted', len(stored(session, 'metrics_reports')) == 2 and json.dumps(two).encode() in stored(session, 'metrics_reports').values(), '%d files' % len(stored(session, 'metrics_reports')))

        bad: List[tuple] = []

        def refuse(key: str, label: str, status: int, body: bytes, content_type: str = JSON_REPORT, method: str = 'POST', target: str = url):
            exchange = world.curl(label, method, target, {'Content-Type': content_type} if body else {}, body or None, actor='m5-negative')
            bad.append((key, exchange))
            problem(key, label, exchange, status)
        refuse('r.m.syntax', 'a metrics report that is not JSON is refused with 400 (Bad Request) and an error message body', 400, b'{"reportTimestamp": ')
        refuse('r.m.missing', 'a metrics report without the mandatory reportTimestamp is refused with 400 (Bad Request) and an error message body', 400,
               json.dumps({k: v for k, v in metrics_report(session).items() if k != 'reportTimestamp'}).encode())
        no_client = metrics_report(session)
        del no_client['sessions'][0]['clientId']
        refuse('r.m.client', 'a metrics report whose session has no clientId is refused with 400 (Bad Request) and an error message body', 400, json.dumps(no_client).encode())
        no_data = metrics_report(session)
        del no_data['sessions'][0]['samples'][0]['mediaStreamingClientData']
        refuse('r.m.data', 'a metrics report whose sample carries no client data is refused with 400 (Bad Request) and an error message body', 400, json.dumps(no_data).encode())
        refuse('r.m.xml', 'a report that is not well-formed XML, submitted as a QoE report of the 3GPP DASH scheme, is refused with 400 (Bad Request) and an error message body', 400,
               b'<ReceptionReport><QoeReport>', XML_REPORT, target=metrics_url(state['metrics_base'], session, state['qm10_id']))
        refuse('r.m.media-type', 'a report with a MIME content type that is consistent with none of the provisioned metrics schemes is refused with 415 (Unsupported Media Type) and an error message body', 415,
               json.dumps(metrics_report(session)).encode(), 'text/plain')
        refuse('r.m.method', 'the only HTTP method that the endpoint supports is POST: a GET is refused with 405 (Method Not Allowed)', 405, b'', method='GET')
        refuse('r.m.none', 'a report for a Provisioning Session for which metrics reporting is not provisioned is refused with 403 (Forbidden) and an error message body', 403,
               json.dumps(metrics_report(state['plain'])).encode(), target=metrics_url(state['metrics_base'], state['plain'], state['metrics_id']))
        refuse('r.m.unknown', 'a report for a metrics reporting configuration identifier that is not provisioned is refused with 403 (Forbidden) and an error message body', 403,
               json.dumps(metrics_report(session)).encode(), target=metrics_url(state['metrics_base'], session, 'no-such-configuration'))
        run.check('r.m.not-kept', 'a refused report is not processed: the Media AF keeps exactly the two accepted reports, and nothing for the other session',
                  len(stored(session, 'metrics_reports')) == 2 and not stored(state['plain'], 'metrics_reports'), '%d files' % len(stored(session, 'metrics_reports')))
        conformance('metrics reports', [first, second] + [e for _, e in bad], 'r.m.openapi')

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('deactivate', 'The Provider destroys the configurations: the Service Access Information no longer lists them and reports are no longer accepted',
              '5.2.11.5, 5.2.12.5, 5.3.5.2 and 5.3.6.2 of TS 26.510', requires=['consumption-report', 'metrics-report'])
    def step_deactivate(run):
        session = state['session']
        n_consumption, n_metrics = len(stored(session, 'consumption_reports')), len(stored(session, 'metrics_reports'))
        gone = cli('destroy the first Metrics Reporting Configuration', 'metrics', 'delete', world.m1_address, session, state['metrics_id'])
        run.check('x.m.status', 'the destruction of a Metrics Reporting Configuration is acknowledged with 204 (No Content)', gone.code == 0 and gone.last.method == 'DELETE' and gone.last.status == 204, gone.last.describe())
        again = world.m1_raw('retrieve the destroyed Metrics Reporting Configuration', 'GET', '/provisioning-sessions/%s/metrics-reporting-configurations/%s' % (session, state['metrics_id']))
        run.check('x.m.gone', 'a subsequent operation that cites the destroyed Metrics Reporting Configuration results in 410 (Gone) or else 404 (Not Found) with an error message body',
                  again.status in (404, 410) and again.content_type == 'application/problem+json', again.describe())
        listed = sai('Service Access Information after the first destruction')
        left = [c.get('metricsReportingConfigurationId') for c in (listed.json().get('clientMetricsReportingConfigurations') or [])]
        run.check('x.m.sai', 'the Service Access Information lists only the Metrics Reporting Configuration that remains', left == [state['qm10_id']], str(left))
        refused = world.curl('a metrics report for the destroyed configuration', 'POST', metrics_url(state['metrics_base'], session, state['metrics_id']), {'Content-Type': JSON_REPORT},
                             json.dumps(metrics_report(session)).encode(), actor='m5-negative')
        problem('x.m.report', 'a metrics report for the destroyed configuration is refused with 403 (Forbidden): the configuration is no longer provisioned', refused, 403)
        run.check('x.m.not-kept', 'the Media AF keeps no further metrics report', len(stored(session, 'metrics_reports')) == n_metrics, '%d files, was %d' % (len(stored(session, 'metrics_reports')), n_metrics))
        last = cli('destroy the second Metrics Reporting Configuration', 'metrics', 'delete', world.m1_address, session, state['qm10_id'])
        listed = sai('Service Access Information with no metrics configuration')
        run.check('x.m.none', 'with the last Metrics Reporting Configuration destroyed the Service Access Information has no clientMetricsReportingConfigurations', last.last.status == 204 and 'clientMetricsReportingConfigurations' not in listed.json(), listed.text[:200])

        removed = cli('destroy the Consumption Reporting Configuration', 'consumption', 'delete', world.m1_address, session)
        run.check('x.c.status', 'the destruction of the Consumption Reporting Configuration is acknowledged with 204 (No Content)', removed.code == 0 and removed.last.method == 'DELETE' and removed.last.status == 204, removed.last.describe())
        after = world.m1_raw('retrieve the destroyed Consumption Reporting Configuration', 'GET', '/provisioning-sessions/%s/consumption-reporting-configuration' % session)
        run.check('x.c.gone', 'a subsequent operation on the destroyed Consumption Reporting Configuration results in 404 (Not Found) or 410 (Gone) with an error message body',
                  after.status in (404, 410) and after.content_type == 'application/problem+json', after.describe())
        listed = sai('Service Access Information with no configuration')
        body = listed.json()
        run.check('x.c.sai', 'the Service Access Information has no Client Consumption Reporting Configuration any more', listed.status == 200 and 'clientConsumptionReportingConfiguration' not in body, listed.text[:200])
        late = world.curl('a consumption report after the destruction', 'POST', consumption_url(state['consumption_base'], session), {'Content-Type': 'application/json'}, json.dumps(consumption_report()).encode(), actor='m5-negative')
        problem('x.c.report', 'a consumption report after the destruction is refused with 403 (Forbidden): consumption reporting is no longer provisioned', late, 403)
        run.check('x.c.not-kept', 'the Media AF keeps no further consumption report', len(stored(session, 'consumption_reports')) == n_consumption, '%d files, was %d' % (len(stored(session, 'consumption_reports')), n_consumption))
        conformance('the destruction of the configurations', gone.exchanges + [again, listed] + last.exchanges + removed.exchanges + [after], 'x.openapi')
