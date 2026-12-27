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
ANSI = re.compile(r'\x1b\[[0-9;]*m')

# Inconsistencies between an OpenAPI file and the text of its own clause in the pinned versions; a request that follows the text of the clause is
# not held against the Provider, and the inconsistency is reported as a finding about the specification.
KNOWN_SPEC_ISSUES = [
    {'key': 'chc-baseurl-required', 'pattern': r"request does not conform: distributionConfigurations/\d+: 'baseURL' is a required property",
     'text': 'TS26510_Maf_Provisioning_ContentHosting.yaml (BaseDistributionConfiguration) lists baseURL as required and not read-only, but clause 5.2.8.2 of TS 26.510 says '
             'that the baseURL of a distribution configuration in pull mode shall always be omitted from the creation request.'},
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

    def m1_cli(self, label: str, *arguments: str, timeout: int = 90) -> CliResult:
        """run `m1-client <arguments>` of the Provider; the address of the Media AF is put in front of the arguments that take one"""
        env = dict(os.environ)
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

    def m1_raw(self, label: str, method: str, path: str, headers: Optional[Dict[str, str]] = None, body: Optional[bytes] = None) -> Exchange:
        return self.http(label, method, self.m1_base + path, headers, body, actor='provider')

    # -- the Media AS over M3 ---------------------------------------------------------------------------------------------------------------
    def m3_get(self, label: str, path: str) -> Exchange:
        return self.http(label, 'GET', 'http://%s:%d%s%s' % (stack.AS_HOST, stack.AS_M3_PORT, M3_ROOT, path), actor='as-state')

    def as_certificate_files(self) -> List[str]:
        """the files that the Media AS keeps for its server certificates"""
        found: List[str] = []
        for base, _, files in os.walk(os.path.join(self.chain.as_root, 'certificates')):
            found += [os.path.join(base, f) for f in files]
        return sorted(found)

    def m3_calls(self) -> List[Exchange]:
        """what the Media AF has sent to the Media AS over M3 so far, with the answers, in order (from the passive recorder)"""
        found = []
        for e in self.chain.tap.exchanges():
            found.append(Exchange('af to as', 'af', e['method'], 'http://%s:%d%s' % (stack.AS_HOST, stack.AS_M3_PORT, e['path']), e['request_headers'],
                                  e['request_body'], e['status'], e['response_headers'], e['response_body']))
        return found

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
    def m4(self, url: str, headers: Optional[List[str]] = None, method: str = 'GET', extra: Optional[List[str]] = None) -> Exchange:
        """curl for a URL of the service location as the Media AF gave it: the name in the URL is connected to the address of the Media AS"""
        parts = urlsplit(url)
        port = parts.port or (443 if parts.scheme == 'https' else 80)
        target_port = stack.AS_HTTPS_PORT if parts.scheme == 'https' else stack.AS_HTTP_PORT
        head = os.path.join(self.work, 'm4.head')
        body = os.path.join(self.work, 'm4.body')
        command = ['curl', '-s', '--http1.1', '-m', '30', '-X', method, '--connect-to', '%s:%d:%s:%d' % (parts.hostname, port, stack.AS_HOST, target_port),
                   '-D', head, '-o', body]
        for header in headers or []:
            command += ['-H', header]
        command += (extra or []) + [url]
        subprocess.run(command, check=False, timeout=60, capture_output=True)
        with open(head, errors='replace') as handle:
            blocks = [b for b in handle.read().replace('\r', '').split('\n\n') if b.strip()]
        last = blocks[-1].split('\n')
        status = int(last[0].split()[1])
        fields = {}
        for line in last[1:]:
            if ':' in line:
                key, value = line.split(':', 1)
                fields[key.strip().lower()] = value.strip()
        with open(body, 'rb') as handle:
            data = handle.read()
        exchange = Exchange('m4', 'client', method, url, dict(h.split(':', 1) for h in headers or []), b'', status, fields, data)
        self.all_exchanges.append(exchange)
        return exchange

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
            if exchange.actor in ('provider', 'af') and (exchange.path.startswith(M1_ROOT) or exchange.path.startswith(M3_ROOT)):
                found += self.checker.check_request(exchange.method, exchange.path, exchange.req_headers.get('content-type'), exchange.req_body)
                found += self.checker.check_response(exchange.method, exchange.path, exchange.status, exchange.resp_headers, exchange.resp_body)
            elif exchange.actor == 'as-state':
                found += self.checker.check_response(exchange.method, exchange.path, exchange.status, exchange.resp_headers, exchange.resp_body)
            for problem in found:
                issue = next((i for i in KNOWN_SPEC_ISSUES if re.search(i['pattern'], problem)), None)
                if issue is not None:
                    self.spec_issues[issue['key']] = issue['text']
                else:
                    problems.append('%s: %s' % (exchange.describe(), problem))
        return problems
