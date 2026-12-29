# License: 5G-MAG Public License (v1.0)
# Author: Jordi J. Gimenez (5G-MAG)
# Copyright: (C) 2026 5G-MAG Association
"""The checker of the OpenAPI files is a part of the test, so it is tested too: bodies that are right pass, and each way of being wrong is reported.

No component is started. Written to results/selftest.md by `run.sh --selftest`.
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
if os.environ.get('E2E_PYDEPS'):
    sys.path.insert(0, os.environ['E2E_PYDEPS'])

import run_chain  # noqa: E402
import stack  # noqa: E402

M1 = '/3gpp-maf-provisioning/v1'
M3 = '/3gpp-mas-configuration/v1'
JSON = 'application/json'
SESSION = {'provisioningSessionType': 'MS_DOWNLINK', 'externalServiceId': 'org.example.service', 'appId': 'example.app'}
SESSION_RESPONSE = dict(SESSION, provisioningSessionId='7f0d2c64-0000-4000-8000-000000000001')
VALIDATORS = {'ETag': '"abc"', 'Last-Modified': 'Sat, 26 Dec 2026 10:00:00 GMT', 'Cache-Control': 'max-age=60', 'Content-Type': JSON}
CHC = {'name': 'content', 'ingestConfiguration': {'mode': 'PULL', 'protocol': 'urn:3gpp:5gms:content-protocol:http-pull', 'baseURL': 'http://origin.example/chan/'},
       'distributionConfigurations': [{'distributionId': 'd1', 'baseURL': 'http://d1.example/m4d/x/', 'entryPoint': {'relativePath': 'manifest.mpd', 'contentType': 'application/dash+xml'}}]}
CHC_M3 = dict(CHC, externalServiceId='org.example.service')
PROBLEM = {'type': 'about:blank', 'title': 'Not Found', 'status': 404}


def body(value) -> bytes:
    return json.dumps(value).encode()


def build(checker):
    """(what, kind, call, wrong): a request or response of the right kind that has to pass and the same with one thing wrong that has to be reported"""
    def request(method, path, content_type, payload):
        return lambda: checker.check_request(method, path, content_type, payload)

    def response(method, path, status, headers, payload):
        return lambda: checker.check_response(method, path, status, headers, payload)

    sessions = M1 + '/provisioning-sessions'
    one = M1 + '/provisioning-sessions/7f0d2c64-0000-4000-8000-000000000001'
    hosting = one + '/content-hosting-configuration'
    chc_m3 = M3 + '/content-hosting-configurations/7f0d2c64-0000-4000-8000-000000000001'
    wrong_session = dict(SESSION, provisioningSessionType=5)
    no_service = {k: v for k, v in SESSION.items() if k != 'externalServiceId'}
    no_id = {k: v for k, v in SESSION_RESPONSE.items() if k != 'provisioningSessionId'}
    bad_mode = json.loads(json.dumps(CHC))
    bad_mode['ingestConfiguration']['mode'] = 5
    no_entry_type = json.loads(json.dumps(CHC))
    del no_entry_type['distributionConfigurations'][0]['entryPoint']['contentType']
    no_external = {k: v for k, v in CHC_M3.items() if k != 'externalServiceId'}
    with_location = dict(VALIDATORS, Location='http://af.example' + one)
    return [
        ('create a Provisioning Session', 'request', request('POST', sessions, JSON, body(SESSION)), [
            ('a provisioningSessionType that is not a string', request('POST', sessions, JSON, body(wrong_session))),
            ('a required property missing (externalServiceId)', request('POST', sessions, JSON, body(no_service))),
            ('a body that is not JSON', request('POST', sessions, JSON, b'{"appId": ')),
            ('a media type that the operation does not accept', request('POST', sessions, 'text/plain', body(SESSION))),
            ('a method that the path does not have', request('DELETE', sessions, None, b''))]),
        ('Provisioning Session in a response', 'response', response('GET', one, 200, VALIDATORS, body(SESSION_RESPONSE)), [
            ('the identifier of the resource missing from the response', response('GET', one, 200, VALIDATORS, body(no_id))),
            ('a property of the wrong type (appId as a number)', response('GET', one, 200, VALIDATORS, body(dict(SESSION_RESPONSE, appId=5))))]),
        ('creation response', 'response', response('POST', sessions, 201, with_location, body(SESSION_RESPONSE)), [
            ('the Location header that the OpenAPI file requires missing', response('POST', sessions, 201, VALIDATORS, body(SESSION_RESPONSE)))]),
        ('error response', 'response', response('GET', one, 404, {'Content-Type': 'application/problem+json'}, body(PROBLEM)), [
            ('a ProblemDetails whose status is a string', response('GET', one, 404, {'Content-Type': 'application/problem+json'}, body(dict(PROBLEM, status='404'))))]),
        ('create a Content Hosting Configuration at M1', 'request', request('POST', hosting, JSON, body(CHC)), [
            ('an ingest mode that is not a string', request('POST', hosting, JSON, body(bad_mode))),
            ('an entry point without its content type', request('POST', hosting, JSON, body(no_entry_type)))]),
        ('create a Content Hosting Configuration at M3', 'request', request('POST', chc_m3, JSON, body(CHC_M3)), [
            ('the external service identifier missing', request('POST', chc_m3, JSON, body(no_external)))]),
        ('create a Content Preparation Template at M1 (the OpenAPI file lists the media range of any type)', 'request',
         request('POST', one + '/content-preparation-templates', 'application/vnd.example.template+json', body({'replacements': []})), [
            ('a method that the path does not have', request('DELETE', one + '/content-preparation-templates', None, b''))]),
        ('purge response at M1', 'response', response('POST', hosting + '/purge', 200, {'Content-Type': JSON}, b'3'), [
            ('a count below the minimum (0)', response('POST', hosting + '/purge', 200, {'Content-Type': JSON}, b'0')),
            ('a count that is not an integer', response('POST', hosting + '/purge', 200, {'Content-Type': JSON}, b'"many"'))]),
    ]


def main() -> int:
    config = stack.Config()
    checker = run_chain.spec_set(config)
    lines = ['# Self-test of the checker for the OpenAPI files', '',
             'The checker that validates every request and response of M1 and M3 is a part of the test, so it is tested too: a request or response that is right has to pass, and the same one with one thing wrong has to be reported. Written by `run.sh --selftest`; no component is started.', '',
             '| What | Case | Expected | Reported | Result |', '|---|---|---|---|---|']
    failures = 0
    for what, kind, right, wrongs in build(checker):
        problems = right()
        ok = not problems
        failures += 0 if ok else 1
        lines.append('| %s | right %s | no problem | %s | %s |' % (what, kind, ('; '.join(problems)[:140] if problems else 'none'), 'pass' if ok else 'FAIL'))
        for label, wrong in wrongs:
            found = wrong()
            ok = bool(found)
            failures += 0 if ok else 1
            lines.append('| %s | %s | a problem | %s | %s |' % (what, label, ('; '.join(found)[:140].replace('|', '/') if found else 'nothing'), 'reported' if ok else 'NOT REPORTED'))
    lines += ['', '%s' % ('Every wrong case was reported and every right case passed.' if not failures else '%d cases went wrong.' % failures), '']
    path = os.path.join(os.path.dirname(HERE), 'results', 'selftest.md')
    with open(path, 'w') as handle:
        handle.write('\n'.join(lines))
    sys.stdout.write('\n'.join(lines[-2:]) + '\n')
    for line in lines:
        if 'FAIL' in line or 'NOT REPORTED' in line:
            sys.stdout.write(line + '\n')
    return 1 if failures else 0


if __name__ == '__main__':
    sys.exit(main())
