# License: 5G-MAG Public License (v1.0)
# Author: Jordi J. Gimenez (5G-MAG)
# Copyright: (C) 2026 5G-MAG Association
"""The ways in which a feature drives the chain and looks at it.

Driving: the Provider (the m1-client command line, run unchanged through lib/m1_cli.py), a plain HTTP client for the requests that the
command line cannot make (a wrong media type, a body that is not JSON), curl as the client at M4.
Looking: the exchanges at M1 and M3 are validated against the pinned OpenAPI files, the Media AS is asked for the state it holds
over M3, the Origin log says what the Origin received, the access log of the Media AS says what the Media AF sent over M3.
"""
import base64
import http.client
import json
import os
import re
import subprocess
import time
from typing import Dict, List, Optional, Tuple
from urllib.parse import urlsplit

import openapi_check
import stack

M1_ROOT = '/3gpp-maf-provisioning/v1'
M3_ROOT = '/3gpp-mas-configuration/v1'
M5_ROOT = '/3gpp-maf-session-handling/v1'
MGMT_ROOT = '/5gmag-rt-management/v1'
M5_ADDRESS = '127.0.0.24'                  # the M5 and management addresses of the Media AF (maf.yaml)
MGMT_ADDRESS = '127.0.0.25'
PCF_SBI = '127.0.0.13:7777'                # the PCF of the core (core5g.py)
ANSI = re.compile(r'\x1b\[[0-9;]*m')

# Inconsistencies between an OpenAPI file and the text of its own clause in the pinned versions; a request that follows the text of the clause is
# not held against the Provider, and the inconsistency is reported as a finding about the specification.
KNOWN_SPEC_ISSUES = [
    {'key': 'chc-baseurl-required', 'pattern': r"request does not conform: distributionConfigurations/\d+: 'baseURL' is a required property",
     'text': 'TS26510_Maf_Provisioning_ContentHosting.yaml (BaseDistributionConfiguration) lists baseURL as required and not read-only, but clause 5.2.8.2 of TS 26.510 says '
             'that the baseURL of a distribution configuration in pull mode shall always be omitted from the creation request.'},
    {'key': 'm3-purge-200', 'pattern': r"/purge \(TS26512_Mas_Configuration_ContentHosting\.yaml\): status 200 has no response body",
     'text': 'TS26512_Mas_Configuration_ContentHosting.yaml lists only 204 (and errors) for the purge operation, but clause 4.5.4.9 of TS 26.512 says that the Media AS returns 200 (OK) '
             'when entries were purged and that the resource body should then indicate the number of entries purged as a positive JSON integer.'},
    {'key': 'cert-put-405', 'pattern': r"PUT /3gpp-maf-provisioning/\{apiVersion\}/provisioning-sessions/\{provisioningSessionId\}/certificates/\{certificateId\} \(TS26510_Maf_Provisioning_ServerCertificates\.yaml\): status 405 has no response body",
     'text': 'TS26510_Maf_Provisioning_ServerCertificates.yaml defines no 405 response (and no body for the default response) for the PUT operation on a Server Certificate, but clause 5.2.4.6 of TS 26.510 '
             'says that an attempt to update a Server Certificate with HTTP PUT shall result in 405 (Method Not Allowed) that includes an error message body per clause 7.1.7.'},
    {'key': 'bdt-windows-object', 'pattern': r"bdtSpecification/windows: \[\{",
     'text': 'TS26510_Maf_Provisioning_PolicyTemplates.yaml (BdtPolicySchedule) types windows as one object, but clause 8.7.3.2 of TS 26.510 says array(object) with at least one window specification '
             '(and the file names the bit rate limits aggregatedDownlinkBitRate and aggregatedUplinkBitRate where the clause has aggregateDownlinkBitRateLimit and aggregateUplinkBitRateLimit). '
             'The tests follow the clause; the content of the windows is therefore not checked against the file.'},
    {'key': 'sai-urlfilters-required', 'pattern': r"clientMetricsReportingConfigurations/\d+: 'urlFilters' is a required property",
     'text': 'TS26510_Maf_SessionHandling_ServiceAccessInformation.yaml (clientMetricsReportingConfigurations) lists urlFilters as required (with minItems 0), but table 9.2.3.1-1 of TS 26.510 gives it the cardinality 0..1, '
             'asks for a non-empty list when it is present and says that when it is not specified reporting is done for all media delivery sessions. The tests follow the table: a Client Metrics Reporting Configuration without '
             'urlFilters is correct.'},
    {'key': 'endpoint-address-portnumber', 'pattern': r"(clientEndpointAddress|serverEndpointAddress): 'portNumber' is a required property",
     'text': 'TS26510_CommonData.yaml (EndpointAddress) requires the property portNumber, which the schema does not define; it defines portNumbers (an array with at least one member). Table 7.3.3.11-1 of TS 26.510 gives '
             'portNumbers, array(Uint16), 1..1. The tests follow the table.'},
    {'key': 'consumption-duration-minimum', 'pattern': r"consumptionReportingUnits/\d+/duration: 0 is less than or equal to the minimum of 0",
     'text': 'TS26510_Maf_SessionHandling_ConsumptionReporting.yaml (ConsumptionReportingUnit) makes the minimum of duration exclusive, so that 0 is not allowed. Table 9.6.3.2-1 of TS 26.510 says that the value shall not be negative '
             'and that media consumed for less than 1 second should be reported with duration = 0. The tests follow the table.'},
    {'key': 'metrics-session-provisioing', 'pattern': r"sessions/\d+: 'provisioingSessionId' is a required property",
     'text': 'TS26510_Maf_SessionHandling_MetricsReporting.yaml (MetricsSession) spells the property provisioingSessionId; table 9.5.3.2-2 of TS 26.510 has provisioningSessionId. The tests follow the table.'},
]


class Exchange(object):
    def __init__(self, label: str, actor: str, method: str, url: str, req_headers: Dict[str, str], req_body: bytes, status: int,
                 resp_headers: Dict[str, str], resp_body: bytes):
        self.label, self.actor, self.method, self.url = label, actor, method, url
        self.req_headers, self.req_body = {k.lower(): v for k, v in req_headers.items()}, req_body
        self.status, self.resp_headers, self.resp_body = status, {k.lower(): v for k, v in resp_headers.items()}, resp_body

    @property
    def path(self) -> str:
        parts = urlsplit(self.url)
        return parts.path + ('?' + parts.query if parts.query else '')

    @property
    def text(self) -> str:
        return self.resp_body.decode('utf-8', 'replace')

    def json(self):
        return json.loads(self.resp_body.decode('utf-8'))

    @property
    def content_type(self) -> str:
        return self.resp_headers.get('content-type', '').split(';')[0].strip()

    def describe(self) -> str:
        return '%s %s -> %d' % (self.method, self.path, self.status)

    def location_id(self) -> str:
        return self.resp_headers.get('location', '').rstrip('/').rsplit('/', 1)[-1]


class CliResult(object):
    def __init__(self, code: int, out: str, exchanges: List[Exchange]):
        self.code, self.out, self.exchanges = code, out, exchanges

    @property
    def last(self) -> Exchange:
        if not self.exchanges:      # the command line got no answer from the Media AF (it timed out or could not connect): status 0 and what it printed
            return Exchange('no answer', 'provider', '-', 'http://none/', {}, b'', 0, {}, ('exit %d: %s' % (self.code, self.out.strip())).encode())
        return self.exchanges[-1]


class World(object):
    """The running chain, seen from the test"""

    def __init__(self, config: stack.Config, chain: stack.Stack, work: str, checker: openapi_check.Checker):
        self.config, self.chain, self.work, self.checker = config, chain, work, checker
        self.exchange_log = os.path.join(work, 'exchanges.jsonl')
        open(self.exchange_log, 'w').close()
        self.seen = 0
        self.all_exchanges: List[Exchange] = []
        self.m1_base = 'http://%s:%d%s' % (stack.AF_M1, stack.AF_PORT, M1_ROOT)
        self.m1_address = '%s:%d' % (stack.AF_M1, stack.AF_PORT)
        self.spec_issues: Dict[str, str] = {}
        self.curl_version = ''          # the protocol of the status line of the last answer that curl() got (HTTP/1.1, HTTP/2)
        self.warm_session = ''          # the Provisioning Session that warm_m3 purges (set by the feature)

    # -- the Provider ---------------------------------------------------------------------------------------------------------------------
    def _read_exchanges(self) -> List[Exchange]:
        found: List[Exchange] = []
        with open(self.exchange_log) as handle:
            lines = handle.readlines()
        for line in lines[self.seen:]:
            record = json.loads(line)
            request, response = record['request'], record['response']
            found.append(Exchange(record['label'], record['actor'], request['method'], request['url'], request['headers'],
                                  base64.b64decode(request['body']), response['status'], response['headers'], base64.b64decode(response['body'])))
        self.seen = len(lines)
        self.all_exchanges.extend(found)
        return found

    def m1_cli(self, label: str, *arguments: str, timeout: int = 90, env: Optional[Dict[str, str]] = None) -> CliResult:
        """run `m1-client <arguments>` of the Provider; the address of the Media AF is put in front of the arguments that take one"""
        env = dict(os.environ, **(env or {}))
        provider = self.config.provider_dir
        env['PYTHONPATH'] = os.pathsep.join([os.path.join(provider, 'src'), os.path.join(provider, 'lib')] + ([self.config.pydeps] if self.config.pydeps else []))
        env['E2E_EXCHANGES'] = self.exchange_log
        env['E2E_LABEL'] = label
        completed = subprocess.run(['nice', self.config.python, os.path.join(stack.HERE, 'm1_cli.py')] + list(arguments), env=env, cwd=provider,
                                   capture_output=True, text=True, timeout=timeout)
        return CliResult(completed.returncode, completed.stdout + completed.stderr, self._read_exchanges())

    def http(self, label: str, method: str, url: str, headers: Optional[Dict[str, str]] = None, body: Optional[bytes] = None, actor: str = 'client',
             record: bool = True) -> Exchange:
        """one HTTP/1.1 request with the standard library, for what the command line of the Provider cannot send"""
        parts = urlsplit(url)
        connection = http.client.HTTPConnection(parts.hostname, parts.port, timeout=30)
        target = parts.path + ('?' + parts.query if parts.query else '')
        connection.request(method, target, body=body, headers=headers or {})
        response = connection.getresponse()
        data = response.read()
        exchange = Exchange(label, actor, method, url, dict(headers or {}), body or b'', response.status, dict(response.getheaders()), data)
        connection.close()
        if record:
            self.all_exchanges.append(exchange)
        return exchange

    def m1_raw(self, label: str, method: str, path: str, headers: Optional[Dict[str, str]] = None, body: Optional[bytes] = None, negative: bool = False) -> Exchange:
        """a request that the command line of the Provider cannot send; `negative` marks a request that is wrong on purpose (only its answer is validated)"""
        return self.http(label, method, self.m1_base + path, headers, body, actor='provider-negative' if negative else 'provider')

    # -- the Media AS over M3 ---------------------------------------------------------------------------------------------------------------
    def m3_get(self, label: str, path: str, host: str = '') -> Exchange:
        return self.http(label, 'GET', 'http://%s:%d%s%s' % (host or stack.AS_HOST, stack.AS_M3_PORT, M3_ROOT, path), actor='as-state')

    def as_certificate_files(self) -> List[str]:
        """the files that the Media AS keeps for its server certificates"""
        found: List[str] = []
        for base, _, files in os.walk(os.path.join(self.chain.as_root, 'certificates')):
            found += [os.path.join(base, f) for f in files]
        return sorted(found)

    def m3_calls(self, name: str = '') -> List[Exchange]:
        """what the Media AF has sent to the Media AS over M3 so far, with the answers, in order (from the passive recorder). name: a further Media AS
        of the stack (its recorder is in chain.extra_taps), by default the first one"""
        found = []
        tap = self.chain.extra_taps.get(name) if name else self.chain.tap
        host = {'as2': stack.AS2_HOST}.get(name, stack.AS_HOST)
        if tap is None:          # a feature without a Media AS has no recorder
            return found
        for e in tap.exchanges():
            found.append(Exchange('af to as', 'af', e['method'], 'http://%s:%d%s' % (host, stack.AS_M3_PORT, e['path']), e['request_headers'],
                                  e['request_body'], e['status'], e['response_headers'], e['response_body']))
        return found

    def wait_m3(self, test, timeout: float = 40.0) -> List[Exchange]:
        """the M3 calls seen so far, once `test(calls)` holds or the time is up. The Media AF provisions the Media AS in the background
        after it has answered the Provider (and tries again after a failure, 5 s by default), so a test that needs a call of the
        Media AF waits for it, within a limit, and then looks at what really happened."""
        deadline = time.time() + timeout
        while True:
            calls = self.m3_calls()
            if test(calls) or time.time() >= deadline:
                return calls
            time.sleep(0.25)

    def m3_closed(self) -> bool:
        """whether the last thing that happened on the M3 connection of the Media AF is that the Media AS closed it"""
        journal = list(self.chain.tap.journal)
        return bool(journal) and 'closes the connection' in journal[-1][2]

    def wait_m3_closed(self, timeout: float = 20.0) -> bool:
        """wait until the Media AS has closed the M3 connection (it does so when the connection has been idle for its keep-alive time)"""
        deadline = time.time() + timeout
        while not self.m3_closed():
            if time.time() >= deadline:
                return False
            time.sleep(0.25)
        return True

    def warm_m3(self, timeout: float = 30.0) -> None:
        """make sure that the M3 connection of the Media AF is fresh before a step that needs an immediate answer: the Provider purges nothing (a pattern that
        matches no cache entry); if the Media AS had closed the idle connection the Media AF needs its retry interval for that request (see the step m3-idle),
        and this waits until the Media AS has answered it"""
        mark = len(self.m3_calls())
        self.m1_cli('warm up the M3 connection', 'hosting', 'purge', self.m1_address, self.warm_session, '^/warm-up$')
        self.wait_m3(lambda calls: any(c.method == 'POST' and c.path.endswith('/purge') for c in calls[mark:]), timeout)

    def m3_trace(self) -> List[Tuple[str, str, int]]:
        """the same as (method, path below the API root, status)"""
        return [(e.method, e.path[len(M3_ROOT):] if e.path.startswith(M3_ROOT) else e.path, e.status) for e in self.m3_calls()]

    # -- the Origin -------------------------------------------------------------------------------------------------------------------------
    def origin_requests(self, settle: float = 0.6) -> List[Tuple[str, str, int]]:
        """what the Origin has served so far, from its own log: (method, path, status); the log is written a moment after the answer"""
        time.sleep(settle)
        found = []
        with open(os.path.join(self.chain.logs, 'origin.log'), errors='replace') as handle:
            for line in handle:
                match = re.match(r'(GET|HEAD) (/%s/\S*) (\d{3}) ' % stack.ORIGIN_CHANNEL, ANSI.sub('', line))
                if match:
                    found.append((match.group(1), match.group(2), int(match.group(3))))
        return found

    # -- the client at M4 -------------------------------------------------------------------------------------------------------------------
    def m4(self, url: str, headers: Optional[List[str]] = None, method: str = 'GET', extra: Optional[List[str]] = None, as_host: str = '') -> Exchange:
        """curl for a URL of the service location as the Media AF gave it: the name in the URL is connected to the address of the Media AS"""
        parts = urlsplit(url)
        port = parts.port or (443 if parts.scheme == 'https' else 80)
        second = as_host == stack.AS2_HOST
        target_port = (stack.AS2_HTTPS_PORT if second else stack.AS_HTTPS_PORT) if parts.scheme == 'https' else (stack.AS2_HTTP_PORT if second else stack.AS_HTTP_PORT)
        head = os.path.join(self.work, 'm4.head')
        body = os.path.join(self.work, 'm4.body')
        command = ['curl', '-sS', '--http1.1', '-m', '30', '-X', method, '--connect-to', '%s:%d:%s:%d' % (parts.hostname, port, as_host or stack.AS_HOST, target_port),
                   '-D', head, '-o', body]
        for header in headers or []:
            command += ['-H', header]
        command += (extra or []) + [url]
        for stale in (head, body):
            if os.path.exists(stale):
                os.remove(stale)
        completed = subprocess.run(command, check=False, timeout=60, capture_output=True)
        blocks = []
        if os.path.exists(head):
            with open(head, errors='replace') as handle:
                blocks = [b for b in handle.read().replace('\r', '').split('\n\n') if b.strip()]
        if not blocks:
            # no HTTP answer at all (for example the TLS handshake failed): status 0 and what curl said
            exchange = Exchange('m4', 'client', method, url, dict(h.split(':', 1) for h in headers or []), b'', 0, {}, ('curl exit %d: %s' % (completed.returncode, completed.stderr.decode(errors='replace').strip())).encode())
            self.all_exchanges.append(exchange)
            return exchange
        last = blocks[-1].split('\n')
        status = int(last[0].split()[1])
        fields = {}
        for line in last[1:]:
            if ':' in line:
                key, value = line.split(':', 1)
                fields[key.strip().lower()] = value.strip()
        data = b''
        if os.path.exists(body):
            with open(body, 'rb') as handle:
                data = handle.read()
        exchange = Exchange('m4', 'client', method, url, dict(h.split(':', 1) for h in headers or []), b'', status, fields, data)
        self.all_exchanges.append(exchange)
        return exchange

    def curl(self, label: str, method: str, url: str, headers: Optional[Dict[str, str]] = None, body: Optional[bytes] = None, actor: str = 'm5',
             extra: Optional[List[str]] = None, protocol: str = '--http1.1') -> Exchange:
        """the client at M5 as plain curl: one request to the URL it is given (the Media Session Handler is not run, see the feature), recorded as an exchange.
        extra: further arguments of curl (for example --cacert), protocol: the HTTP version to ask for (--http1.1 or --http2); the version of the answer is in self.curl_version"""
        head = os.path.join(self.work, 'curl.head')
        data_file = os.path.join(self.work, 'curl.body')
        sent = os.path.join(self.work, 'curl.sent')
        command = ['curl', '-sS', protocol, '-m', '30', '-X', method, '-D', head, '-o', data_file] + list(extra or [])
        for key, value in (headers or {}).items():
            command += ['-H', '%s: %s' % (key, value)]
        if body is not None:
            with open(sent, 'wb') as handle:
                handle.write(body)
            command += ['--data-binary', '@' + sent]
        command.append(url)
        for stale in (head, data_file):
            if os.path.exists(stale):
                os.remove(stale)
        completed = subprocess.run(command, check=False, timeout=60, capture_output=True)
        blocks = []
        if os.path.exists(head):
            with open(head, errors='replace') as handle:
                blocks = [b for b in handle.read().replace('\r', '').split('\n\n') if b.strip()]
        if not blocks:
            exchange = Exchange(label, actor, method, url, dict(headers or {}), body or b'', 0, {}, ('curl exit %d: %s' % (completed.returncode, completed.stderr.decode(errors='replace').strip())).encode())
            self.all_exchanges.append(exchange)
            return exchange
        last = blocks[-1].split('\n')
        self.curl_version = last[0].split()[0] if last[0].split() else ''
        fields = {}
        for line in last[1:]:
            if ':' in line:
                key, value = line.split(':', 1)
                fields[key.strip().lower()] = value.strip()
        answer = b''
        if os.path.exists(data_file):
            with open(data_file, 'rb') as handle:
                answer = handle.read()
        exchange = Exchange(label, actor, method, url, dict(headers or {}), body or b'', int(last[0].split()[1]), fields, answer)
        self.all_exchanges.append(exchange)
        return exchange

    # -- M5 (the client of the Media AF: plain HTTP requests in these tests) and the management interface of the operator ---------------------------------
    def m5_raw(self, label: str, method: str, path: str, headers: Optional[Dict[str, str]] = None, body: Optional[bytes] = None, negative: bool = False) -> Exchange:
        """a request at reference point M5 (the path starts at the API root /3gpp-maf-session-handling/v1); `negative` marks a request that is wrong on purpose"""
        return self.http(label, method, 'http://%s:%d%s%s' % (M5_ADDRESS, stack.AF_PORT, M5_ROOT, path), headers, body, actor='m5-negative' if negative else 'm5')

    def m5_json(self, label: str, method: str, path: str, document=None, negative: bool = False, content_type: str = 'application/json') -> Exchange:
        body = None if document is None else json.dumps(document).encode()
        return self.m5_raw(label, method, path, {'Content-Type': content_type} if body is not None else None, body, negative)

    def operator_state(self, label: str, session: str, template: str, state: str) -> Exchange:
        """the Media Delivery System operator validates (or suspends) a Policy Template through the management interface of the Media AF (clause 5.2.7.2:
        the operator is not a reference point of the Provider, the interface is the one of this Media AF)"""
        url = 'http://%s:%d%s/provisioning-sessions/%s/policy-templates/%s/state' % (MGMT_ADDRESS, stack.AF_PORT, MGMT_ROOT, session, template)
        return self.http(label, 'PUT', url, {'Content-Type': 'application/json'}, json.dumps({'state': state}).encode(), actor='operator', record=True)

    # -- the PCF of the core, read at its own SBI -----------------------------------------------------------------------------------------------------
    def pcf(self, label: str, method: str, path: str) -> Exchange:
        """one request to the SBI of the PCF (HTTP/2 with prior knowledge, as the Open5GS network functions talk to each other)"""
        head = os.path.join(self.work, 'pcf.head')
        body = os.path.join(self.work, 'pcf.body')
        for stale in (head, body):
            if os.path.exists(stale):
                os.remove(stale)
        url = 'http://%s%s' % (PCF_SBI, path)
        subprocess.run(['curl', '-sS', '--http2-prior-knowledge', '-m', '10', '-X', method, '-D', head, '-o', body, url], check=False, timeout=30, capture_output=True)
        status, fields = 0, {}
        if os.path.exists(head):
            blocks = [b for b in open(head, errors='replace').read().replace('\r', '').split('\n\n') if b.strip()]
            if blocks:
                lines = blocks[-1].split('\n')
                status = int(lines[0].split()[1])
                for line in lines[1:]:
                    if ':' in line:
                        key, value = line.split(':', 1)
                        fields[key.strip().lower()] = value.strip()
        data = open(body, 'rb').read() if os.path.exists(body) else b''
        exchange = Exchange(label, 'pcf-state', method, url, {}, b'', status, fields, data)
        return exchange

    def pcf_resources(self, kind: str, limit: int = 12, record: bool = True) -> Dict[str, dict]:
        """what the PCF holds: its Background Data Transfer policies (kind 'bdt') or its AF application session contexts (kind 'app'), found by the identifiers
        that it hands out (1, 2, 3 ...): the Npcf services have no operation that lists them"""
        root = '/npcf-bdtpolicycontrol/v1/bdtpolicies/' if kind == 'bdt' else '/npcf-policyauthorization/v1/app-sessions/'
        found: Dict[str, dict] = {}
        for number in range(1, limit + 1):
            exchange = self.pcf('%s %d at the PCF' % (kind, number), 'GET', root + str(number))
            if exchange.status == 200:
                found[str(number)] = exchange.json()
                if record:
                    self.all_exchanges.append(exchange)
        return found

    def pcf_metric(self, name: str) -> Optional[float]:
        """a gauge or counter of the metrics endpoint of the PCF (Prometheus text format); None if it is not there"""
        completed = subprocess.run(['curl', '-sS', '-m', '10', 'http://127.0.0.13:9090/metrics'], check=False, timeout=30, capture_output=True, text=True)
        total = None
        for line in completed.stdout.splitlines():
            if line.startswith(name + ' ') or line.startswith(name + '{'):
                total = (total or 0.0) + float(line.rsplit(' ', 1)[1])
        return total

    def dump(self, path: str) -> None:
        """every exchange of the run, readable, for the people who look at a result (bodies cut at 4000 characters)"""
        def text(data: bytes) -> str:
            return data.decode('utf-8', 'replace')[:4000]
        with open(path, 'w') as handle:
            for e in self.all_exchanges + self.m3_calls():
                handle.write(json.dumps({'actor': e.actor, 'label': e.label, 'method': e.method, 'url': e.url, 'request_headers': e.req_headers, 'request_body': text(e.req_body),
                                         'status': e.status, 'response_headers': e.resp_headers, 'response_body': text(e.resp_body)}) + '\n')

    # -- validation -------------------------------------------------------------------------------------------------------------------------
    def conformance_problems(self, exchanges: List[Exchange]) -> List[str]:
        """every request and response that crosses M1 (Provider to Media AF) or M3 (Media AF to Media AS, and the answers of the Media AS)
        against the pinned OpenAPI files. A problem that is a known inconsistency of the specification itself (the OpenAPI file against the
        text of its clause) is not counted against the components; it is listed in self.spec_issues and shown in the results."""
        problems: List[str] = []
        for exchange in exchanges:
            found: List[str] = []
            if exchange.actor in ('provider', 'af', 'm5') and (exchange.path.startswith(M1_ROOT) or exchange.path.startswith(M3_ROOT) or exchange.path.startswith(M5_ROOT)):
                found += self.checker.check_request(exchange.method, exchange.path, exchange.req_headers.get('content-type'), exchange.req_body)
                found += self.checker.check_response(exchange.method, exchange.path, exchange.status, exchange.resp_headers, exchange.resp_body)
            elif exchange.actor in ('as-state', 'provider-negative', 'm5-negative', 'pcf-state'):
                if exchange.status >= 400 and self.checker.specs.find(exchange.method, exchange.path) is None:
                    continue    # a method that the OpenAPI file does not define for the path: its error answer has no operation to be checked against
                found += self.checker.check_response(exchange.method, exchange.path, exchange.status, exchange.resp_headers, exchange.resp_body)
            for problem in found:
                issue = next((i for i in KNOWN_SPEC_ISSUES if re.search(i['pattern'], problem)), None)
                if issue is not None:
                    self.spec_issues[issue['key']] = issue['text']
                else:
                    problems.append('%s: %s' % (exchange.describe(), problem))
        return problems
