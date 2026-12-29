# License: 5G-MAG Public License (v1.0)
# Author: Jordi J. Gimenez (5G-MAG)
# Copyright: (C) 2026 5G-MAG Association
"""Feature 8, the MQTT notification channel of the Media AF with a real broker.

The broker is Eclipse Mosquitto (a package that was unpacked without root rights, see README.md), configured with a TLS 1.3 listener and a password file: the token of a
client is its password. The Media Application Provider (the m1-client command line) changes a Provisioning Session at M1, the Media AF publishes the changed Service Access Information
to the broker, and a client that plays the Media Session Handler (an MQTT 5 client, paho-mqtt, which is a test tool and not a component under test) subscribes and reads what the broker
delivers, with the properties of each PUBLISH packet. Three more brokers and Media AF processes run before the main one: a Media AF that is configured with a plain mqtt:// broker URL,
and a Media AF that is configured with a broker whose certificate it cannot trust (another certificate authority, and a certificate for another name).
"""
import base64
import datetime
import email.utils
import hashlib
import hmac
import json
import os
import re
import socket
import subprocess
import time
from typing import Dict, List

TITLE = 'Feature 8: MQTT notification channel of the Media AF (real Mosquitto broker, Provider, Media AF, Media Session Handler client)'
SPECIFICATIONS = {'TS 26.510': 'V19.2.0 (clauses 9.2.3.1, 10.2.1, 10.2.2, 10.2.3, 7.1.4.2, A.5.1)', 'TS 29.571': 'V19.8.0 (DateTime, OpenAPI)'}
NOT_PROVEN = [
    'The broker authenticates a client by a password that is the token of the client. Mosquitto of this install has no JWT plugin, so the broker does not verify the signature, the expiry or the claims of a JSON Web Token: '
    'the clause names token-based authentication (JWT) as an example ("such as"), and the run shows that a client without the token and a client with a wrong token are refused and that the Media AF presents its token. That the '
    'broker verifies a JWT is not shown.',
    'Notifications for Dynamic Policy Instances and Network Assistance Sessions (the sub-topics {externalServiceId}/{resourceId}) and the Background Data Transfer cancellation need the 5G core (feature 2) and a Media Session '
    'Handler that created the resources; only the Service Access Information notification on the common topic is run here. The subscription of a client to a sub-topic is run to show that nothing of the Service Access Information '
    'update is published there.',
    'The Media Session Handler of the Android client is not run: the subscriber is an MQTT 5 client of this test (paho-mqtt) that connects with a user name and the token as the password. What the Android client does with the '
    'notificationURL, the broker address that it learns from the Service Access Information, is not shown.',
    'The Media AF process that the run starts is the product code of the build tree with the libmosquitto option switched on (README.md says how); a Media AF built without that option answers a configured notification channel with an error at start.',
    'Uplink, data collection, CMMF, RTC, eMBMS and 5MBS delivery are outside this feature.',
]

ORG = 'org.example.notify'
APP_ID = 'conformance.notify'
A_HOST, B_HOST, C_HOST, PORT = '127.0.0.30', '127.0.0.31', '127.0.0.32', 8883
REASONS = {'NOTIFICATION_REASON_PROVISIONING_UPDATE', 'NOTIFICATION_REASON_BACKGROUND_DATA_TRANSFER_WINDOW_CANCELLATION', 'NOTIFICATION_REASON_QOS_MONITORING_RESULTS'}
TYPES = {'NOTIFICATION_SERVICE_ACCESS_INFORMATION', 'NOTIFICATION_DYNAMIC_POLICY_INSTANCE', 'NOTIFICATION_NETWORK_ASSISTANCE_SESSION'}
NOT_AUTHORIZED = 135


def b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b'=').decode()


def token(subject: str, secret: bytes) -> str:
    """a token in the form of a JSON Web Token (RFC 7519, HS256) for a client: the broker keeps it as the password of the client and does not verify it as a token"""
    now = int(time.time())
    head = b64url(json.dumps({'alg': 'HS256', 'typ': 'JWT'}, separators=(',', ':')).encode())
    claims = b64url(json.dumps({'sub': subject, 'iss': 'conformance-test', 'iat': now, 'exp': now + 86400}, separators=(',', ':')).encode())
    signature = b64url(hmac.new(secret, ('%s.%s' % (head, claims)).encode(), hashlib.sha256).digest())
    return '%s.%s.%s' % (head, claims, signature)


def notification_config(url: str, user: str, password: str, ca: str) -> str:
    return '''notificationChannel:
  brokerUrl: %s
  username: %s
  password: %s
  caFile: %s
  serviceAccessInformation:
    authority: 127.0.0.24:17781
    tls: false
''' % (url, user, password, ca)


def start(chain):
    """three brokers (a trusted one, one with a certificate of another authority, one with a certificate for another name), the Media AF that refuses a plain mqtt:// URL, the Media AF that
    cannot trust the second and the third broker, and then the Media AF with the trusted broker"""
    import broker
    import tls_fixture
    problems = broker.Broker.problems(chain.config)
    if problems:
        raise RuntimeError('no real broker: ' + '; '.join(problems))
    chain.network()
    work = chain.work
    notes: Dict[str, object] = {}
    chain.notify = notes
    trusted, other = tls_fixture.Authority('Notification CA'), tls_fixture.Authority('Other CA')
    ca = trusted.write_certificate(os.path.join(work, 'ca.pem'))
    notes['ca'] = ca
    notes['af_token'] = token('maf', os.urandom(32))
    notes['handler_token'] = token('handler', os.urandom(32))

    def make(name: str, host: str, authority, common_name: str, names, addresses, users):
        key, pem = authority.issue(common_name, names=names, addresses=addresses)
        key_path, pem_path = tls_fixture.write_pair(work, 'broker-' + name, key, pem)
        return broker.Broker(chain, name, host, PORT, key_path, pem_path, users)

    users = {'maf': notes['af_token'], 'handler': notes['handler_token']}
    notes['a'] = make('a', A_HOST, trusted, 'broker-a.test', ['broker-a.test'], [A_HOST], users)
    notes['b'] = make('b', B_HOST, other, 'broker-b.test', ['broker-b.test'], [B_HOST], {'maf': notes['af_token']})
    notes['c'] = make('c', C_HOST, trusted, 'somewhere-else.test', ['somewhere-else.test'], [], {'maf': notes['af_token']})
    for name in ('a', 'b', 'c'):
        notes[name].start()

    # a Media AF that is configured with a plain mqtt:// broker: it has to refuse at start (it must not run)
    chain.start_af(servers=[('127.0.0.50', 17782)], extra=notification_config('mqtt://%s:%d' % (A_HOST, 1883), 'maf', notes['af_token'], ca), name='af-plain', wait=False)
    process = chain.processes['af-plain']
    try:
        process.wait(60)
    except subprocess.TimeoutExpired:
        pass
    notes['plain_exit'] = process.poll()
    chain.stop_process('af-plain')

    # a Media AF whose broker has a certificate that it cannot trust
    for name, host in (('b', B_HOST), ('c', C_HOST)):
        chain.start_af(servers=[('127.0.0.50', 17782)], extra=notification_config('mqtts://%s:%d' % (host, PORT), 'maf', notes['af_token'], ca), name='af-' + name)
        deadline = time.time() + 45
        while time.time() < deadline and 'New connection from' not in notes[name].log():
            time.sleep(0.5)
        time.sleep(4)          # a client that has refused the certificate tries again after its reconnect delay; no session may ever start
        chain.stop_process('af-' + name)
        notes[name].save_log()

    chain.start_af(servers=[('127.0.0.50', 17782)], extra=notification_config('mqtts://%s:%d' % (A_HOST, PORT), 'maf', notes['af_token'], ca))


def build(run, world):
    import broker
    from observe import M5_ADDRESS
    chain = world.chain
    notes = chain.notify
    a = notes['a']
    state: Dict[str, object] = {}

    def cli(label, *arguments):
        return world.m1_cli(label, *arguments)

    def af_log(name: str = 'af') -> str:
        with open(os.path.join(chain.logs, name + '.log'), errors='replace') as handle:
            return re.sub(r'\x1b\[[0-9;]*m', '', handle.read())

    def clients(log: str) -> List[str]:
        """the MQTT clients that a broker accepted, from its own log: (protocol version, user name)"""
        return re.findall(r"New client connected from \S+ as \S+ \(p(\d), c\d, k\d+, u'([^']*)'\)", log)

    def instant(date_time: str) -> datetime.datetime:
        return datetime.datetime.fromisoformat(date_time.replace('Z', '+00:00'))

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('broker', 'The real broker is a trusted one for the notification channel: it speaks only TLS 1.3, and it authenticates every client by its token (no token and a wrong token are refused)',
              '10.2.1 of TS 26.510', requires=[])
    def step_broker(run):
        # the listener speaks TLS 1.3 only
        plain = socket.create_connection((A_HOST, PORT), timeout=10)
        plain.sendall(bytes([0x10, 0x0d, 0x00, 0x04]) + b'MQTT' + bytes([0x05, 0x02, 0x00, 0x3c, 0x00, 0x00, 0x00]))
        plain.settimeout(5)
        try:
            answer = plain.recv(16)
        except (socket.timeout, OSError):
            answer = b''
        plain.close()
        run.check('b.plain', 'the broker gives no MQTT answer to a client that does not use TLS (the CONNECT packet is not accepted on the TLS listener)', answer[:1] != b'\x20', repr(answer))
        tls13 = subprocess.run(['openssl', 's_client', '-connect', '%s:%d' % (A_HOST, PORT), '-tls1_3', '-CAfile', notes['ca'], '-verify_return_error', '-brief'], input=b'', capture_output=True, timeout=30)
        tls12 = subprocess.run(['openssl', 's_client', '-connect', '%s:%d' % (A_HOST, PORT), '-tls1_2', '-CAfile', notes['ca'], '-brief'], input=b'', capture_output=True, timeout=30)
        out13, out12 = tls13.stderr + tls13.stdout, tls12.stderr + tls12.stdout
        run.check('b.tls13', 'the broker completes a TLS 1.3 handshake with a certificate of the trusted authority and does not complete a TLS 1.2 handshake',
                  tls13.returncode == 0 and b'TLSv1.3' in out13 and b'TLSv1.2' not in out12, out13[:160].decode(errors='replace') + ' | ' + out12[:160].decode(errors='replace'))
        code, error = broker.attempt(chain.config, A_HOST, PORT, notes['ca'], None, None)
        run.check('a.anonymous', 'a client that presents no user name and no token is refused by the broker (CONNACK reason code 135, Not authorized)', code == NOT_AUTHORIZED, 'CONNACK %s %s' % (code, error))
        code, error = broker.attempt(chain.config, A_HOST, PORT, notes['ca'], 'handler', notes['handler_token'] + 'x')
        run.check('a.wrong', 'a client that presents a wrong token is refused by the broker (CONNACK reason code 135)', code == NOT_AUTHORIZED, 'CONNACK %s %s' % (code, error))
        code, error = broker.attempt(chain.config, A_HOST, PORT, notes['ca'], 'handler', notes['handler_token'])
        run.check('a.handler', 'a client that presents its own token is accepted by the broker (CONNACK reason code 0)', code == 0, 'CONNACK %s %s' % (code, error))

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('channel', 'The Media AF uses the trusted broker with MQTT over TLS and its token, refuses a plain broker URL, and does not talk to a broker whose certificate it cannot trust',
              '10.2.1 of TS 26.510', requires=['broker'])
    def step_channel(run):
        deadline = time.time() + 60
        while time.time() < deadline and not any(user == 'maf' for _, user in clients(a.log())):
            time.sleep(0.5)
        log = af_log()
        seen = clients(a.log())
        run.check('n.af-connected', 'the Media AF supports the MQTT notification channel: it connects to the broker over TLS (the listener speaks TLS 1.3 only) with MQTT 5 as the client that holds the token (user maf)',
                  ('5', 'maf') in seen and 'notification channel: connected to mqtts://%s:%d' % (A_HOST, PORT) in log, 'broker log: %s; Media AF: %s' % (seen, [l for l in log.splitlines() if 'notification' in l][:3]))
        exit_code = notes['plain_exit']
        plain_log = af_log('af-plain')
        run.check('t.plain-refused', 'the notification channel is MQTT over TLS: a Media AF that is configured with a plain mqtt:// broker URL refuses to start (it exits with an error and names mqtts://)',
                  exit_code not in (None, 0) and 'mqtts://' in plain_log and 'MQTT over TLS' in plain_log, 'exit code %s; %s' % (exit_code, [l for l in plain_log.splitlines() if 'notificationChannel' in l][:2]))
        for name, what in (('b', 'a certificate that another certificate authority issued'), ('c', 'a certificate for another name')):
            blog = notes[name].log()
            attempts = len(re.findall(r'New connection from', blog))
            run.check('t.untrusted.%s' % name, 'the Media AF does not use a broker that it cannot trust: the broker with %s saw the Media AF connect and no MQTT client ever started a session' % what,
                      attempts >= 1 and not clients(blog), '%d TCP connections, MQTT clients %s' % (attempts, clients(blog)))
        run.check('t.untrusted.log', 'the Media AF that cannot trust the broker keeps running and does not start the channel: its log never says that it is connected',
                  all('notification channel: connected' not in af_log('af-' + name) for name in ('b', 'c')), str([l for l in af_log('af-b').splitlines() if 'notification' in l][:2]))

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('sai', 'The Service Access Information at M5 carries the URL of the channel that the Media AF nominates', '10.2.1 and 9.2.3.1 of TS 26.510', requires=['channel'])
    def step_sai(run):
        created = cli('create the Provisioning Session', 'provisioning', 'create', world.m1_address, ORG, APP_ID)
        run.equal('s.session', 'the Provider creates a Provisioning Session (the command line exits with 0)', 0, created.code)
        state['session'] = created.last.json().get('provisioningSessionId', '') if created.last.resp_body else ''
        sai = world.m5_json('Service Access Information', 'GET', '/service-access-information/' + ORG)
        body = sai.json() if sai.status == 200 else {}
        run.check('s.url', 'the Service Access Information nominates the MQTT endpoint in notificationURL, a URL of the broker that the Media AF uses (mqtts://%s:%d)' % (A_HOST, PORT),
                  sai.status == 200 and body.get('notificationURL') == 'mqtts://%s:%d' % (A_HOST, PORT), '%s %s' % (sai.describe(), sai.text[:200]))
        run.check('s.url.tls', 'the notificationURL is an absolute URL with a TLS scheme (the notification channel is MQTT over TLS)', bool(re.match(r'(mqtts|ssl|wss)://[^/]+', body.get('notificationURL', ''))), body.get('notificationURL', ''))
        problems = world.conformance_problems(created.exchanges + [sai])
        run.check('s.openapi', 'the Service Access Information conforms to the pinned OpenAPI file (%d exchanges)' % (len(created.exchanges) + 1), not problems, '; '.join(problems[:3]))

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('publish', 'A change of the Service Access Information is published to the common topic as a NotificationMessage in an MQTT PUBLISH with the Payload Format Indicator UTF-8, and a client that '
                         'subscribed receives it',
              '10.2.1 to 10.2.3 of TS 26.510; 7.1.4.2 of TS 26.510', requires=['sai'])
    def step_publish(run):
        handler = broker.Subscriber(chain.config, A_HOST, PORT, notes['ca'], 'handler', notes['handler_token'])
        sub_topics = broker.Subscriber(chain.config, A_HOST, PORT, notes['ca'], 'handler', notes['handler_token'])
        try:
            run.check('m.subscribe', 'the Media Session Handler subscribes to the {externalServiceId} topic (and another client to the sub-topics {externalServiceId}/+)',
                      handler.connect() and handler.subscribe(ORG) and sub_topics.connect() and sub_topics.subscribe(ORG + '/+'), 'CONNACK %s %s' % (handler.connect_code, handler.connect_error))
            exchanges = []
            checked: List[Dict] = []
            for label, arguments in (('create the Consumption Reporting Configuration', ('consumption', 'create', world.m1_address, state['session'])),
                                     ('update the Consumption Reporting Configuration', ('consumption', 'update', world.m1_address, state['session'], '-i', '30', '-p', '50.5', '-a'))):
                before = len(handler.messages)
                changed = cli(label, *arguments)
                exchanges += changed.exchanges
                # the notifications of one change: wait for the first, then for the others that follow it closely, and take the last (the state after the change)
                handler.wait_for(before + 1, 30)
                time.sleep(3)
                sai = world.m5_json('Service Access Information after: ' + label, 'GET', '/service-access-information/' + ORG)
                exchanges.append(sai)
                new = handler.messages[before:]
                checked.append({'label': label, 'messages': new, 'sai': sai})
            first, second = checked
            run.check('m.publish', 'every change of the Service Access Information was published: the subscriber received at least one MQTT PUBLISH after each change (%d and %d)' % (len(first['messages']), len(second['messages'])),
                      bool(first['messages']) and bool(second['messages']), str([(c['label'], len(c['messages'])) for c in checked]))
            last = [c['messages'][-1] if c['messages'] else None for c in checked]
            sai_documents = [c['sai'] for c in checked]
            bodies: List[dict] = []
            for message in last:
                try:
                    bodies.append(json.loads(message.payload.decode('utf-8')) if message else {})
                except (UnicodeDecodeError, ValueError):
                    bodies.append({})
            run.check('m.topic', 'the Topic of each PUBLISH is the externalServiceId of the Provisioning Session (Topic = externalServiceId; the Service Access Information update is published to the common topic)',
                      all(m is not None and m.topic == ORG for m in last) and all(all(x.topic == ORG for x in c['messages']) for c in checked), str([(m.topic if m else None) for m in last]))
            run.check('m.subtopic', 'nothing of the Service Access Information update is published to a sub-topic: the client that subscribed to {externalServiceId}/+ received nothing', not sub_topics.messages, str([m.topic for m in sub_topics.messages]))
            run.check('m.utf8', 'the Payload of each PUBLISH is UTF-8 text that is a JSON object (the NotificationMessage)', all(m is not None for m in last) and all(isinstance(b, dict) and b for b in bodies), str([m.payload[:60] if m else None for m in last]))
            run.check('n.pfi', 'the Payload Format Indicator property of each PUBLISH indicates UTF-8 encoding of the Payload field (value 1)', all(m is not None and m.payload_format == 1 for m in last) and all(all(x.payload_format == 1 for x in c['messages']) for c in checked),
                      str([[x.payload_format for x in c['messages']] for c in checked]))
            schema_problems = []
            for body in bodies:
                schema_problems += world.checker.specs.problems('TS26510_Notifications.yaml', '/components/schemas/NotificationMessage', body, 'response')
            run.check('m.schema', 'each notification message conforms to the NotificationMessage definition of the pinned OpenAPI file (Annex A.5.1): type and reason present, exactly one of the three resource properties', not schema_problems and all(bodies), '; '.join(schema_problems[:3]))
            run.check('m.type', 'the type is one of the values of table 10.2.3-2, and it is NOTIFICATION_SERVICE_ACCESS_INFORMATION for a change of the Service Access Information',
                      all(b.get('type') in TYPES and b.get('type') == 'NOTIFICATION_SERVICE_ACCESS_INFORMATION' for b in bodies) and bool(bodies), str([b.get('type') for b in bodies]))
            run.check('m.reason', 'the reason is one of the values of table 10.2.3-3 (a change by the Provider is NOTIFICATION_REASON_PROVISIONING_UPDATE)',
                      all(b.get('reason') in REASONS for b in bodies) and all(b.get('reason') == 'NOTIFICATION_REASON_PROVISIONING_UPDATE' for b in bodies), str([b.get('reason') for b in bodies]))
            run.check('m.property', 'exactly one of serviceAccessInformation, dynamicPolicy and networkAssistanceSession is present, and it is serviceAccessInformation for the type NOTIFICATION_SERVICE_ACCESS_INFORMATION',
                      all(sum(k in b for k in ('serviceAccessInformation', 'dynamicPolicy', 'networkAssistanceSession')) == 1 and 'serviceAccessInformation' in b for b in bodies) and bool(bodies), str([sorted(b) for b in bodies]))
            run.check('m.etag', 'entityTag is the strong entity tag that the Media AF signals in the ETag header at M5 for the same Service Access Information',
                      all(b.get('entityTag') == s.resp_headers.get('etag') and bool(re.fullmatch(r'"[^"]*"', b.get('entityTag', ''))) for b, s in zip(bodies, sai_documents)) and bool(bodies),
                      str([(b.get('entityTag'), s.resp_headers.get('etag')) for b, s in zip(bodies, sai_documents)]))
            same_instant = []
            for b, s in zip(bodies, sai_documents):
                try:
                    same_instant.append(instant(b['lastModified']) == email.utils.parsedate_to_datetime(s.resp_headers['last-modified']))
                except (KeyError, ValueError, TypeError):
                    same_instant.append(False)
            run.check('m.modified', 'lastModified is the date-time of the Last-Modified header that the Media AF signals at M5 for the same Service Access Information (the same instant)', bool(same_instant) and all(same_instant),
                      str([(b.get('lastModified'), s.resp_headers.get('last-modified')) for b, s in zip(bodies, sai_documents)]))
            run.check('m.resource', 'the serviceAccessInformation of the notification is the Service Access Information that a client reads at M5 after the change (the same representation)',
                      all(b.get('serviceAccessInformation') == s.json() for b, s in zip(bodies, sai_documents)) and bool(bodies), str([b.get('serviceAccessInformation') for b in bodies])[:300])
            run.check('m.differs', 'the two changes gave two different notifications: the second has another entity tag and carries the updated Client Consumption Reporting Configuration (reportingInterval 30)',
                      bool(bodies) and bodies[0].get('entityTag') != bodies[1].get('entityTag')
                      and (bodies[1].get('serviceAccessInformation', {}).get('clientConsumptionReportingConfiguration') or {}).get('reportingInterval') == 30, str([b.get('entityTag') for b in bodies]))
            run.note('m.count', 'The subscriber received %d notification(s) for the creation and %d for the update of the Consumption Reporting Configuration (the Media AF publishes when the Service Access Information it would serve changes).' % (len(first['messages']), len(second['messages'])))
            run.note('m.modified-format', 'lastModified is typed DateTime (RFC 3339, whole seconds) and the Last-Modified header is an HTTP-date (RFC 9110, whole seconds); the two cannot be written the same, so the test compares the instants.')
        finally:
            handler.close()
            sub_topics.close()
            for name in ('a', 'b', 'c'):
                notes[name].save_log()
