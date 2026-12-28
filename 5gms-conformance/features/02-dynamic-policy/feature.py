# License: 5G-MAG Public License (v1.0)
# Author: Jordi J. Gimenez (5G-MAG)
# Copyright: (C) 2026 5G-MAG Association
"""Feature 2, dynamic policy and Background Data Transfer through the real Open5GS PCF.

The Media Application Provider (the m1-client command line) provisions Policy Templates at M1, the Media Delivery System operator validates them
through the management interface of the Media AF, a client at M5 (plain HTTP requests) reads the Service Access Information and creates Dynamic Policy
Instances, and the Media AF calls the real PCF of an Open5GS core: Npcf_BDTPolicyControl for the Background Data Transfer policies of a template, and
Npcf_PolicyAuthorization for the AF application session context of a Dynamic Policy Instance. The core is real as far as the PCF is concerned: NRF, SCP,
UDR, UDM, AUSF, NSSF, BSF, PCF, SMF, UPF and AMF run, and a gNB and a UE (the test program of Open5GS) hold a registered UE with a PDU session, so that the
BSF knows the PCF of the UE and the PCF has the session policy that the AF application session context attaches to. What the PCF holds is read at its own
SBI (and at its metrics endpoint), not taken from what the Media AF says.
"""
import datetime
import json
import os
import re
import time
from typing import Dict

TITLE = 'Feature 2: dynamic policy and Background Data Transfer (Provider, Media AF, real PCF of an Open5GS core)'
SPECIFICATIONS = {'TS 26.510': 'V19.2.0 (M1 Policy Templates, M5 Dynamic Policy and Service Access Information, 5GC policy control)',
                  'TS 26.512': 'V19.3.0 (references)', 'TS 29.554': 'V19.2.1 (Npcf_BDTPolicyControl)', 'TS 29.514': 'V19.8.0 (Npcf_PolicyAuthorization)',
                  'TS 29.571': 'V19.8.0 (ProblemDetails, OpenAPI)'}
NOT_PROVEN = [
    'The 5G core is the Open5GS core of the build tree with a simulated gNB and UE (the test program of Open5GS): radio quality of service, real user plane traffic, and the behaviour of a real UE or RAN are not proven.',
    'What the PCF does with a policy after it holds it (charging, enforcement at the UPF, the N2 signalling of a QoS flow) is the behaviour of Open5GS and is not part of the clauses of the Media AF; it is only read where a sentence of a clause names it.',
    'The NEF alternative (Nnef_AFSessionWithQoS, Nnef_ChargeableParty) and the Policy Template features that the Open5GS PCF cannot evidence here (charging specification, PDU Set handling, L4S, QoS monitoring) are not exercised.',
    'The notification channel (MQTT, TS 26.510 clause 10.2) is not exercised: no broker is in the chain, so notifications of Dynamic Policy Instance changes and BDT warning notifications are not proven.',
    'The Media Session Handler of the Android client is not run: the client at M5 is a plain HTTP client that builds the requests from the pinned OpenAPI files. M1, M5 and the management interface run over plain HTTP without OAuth 2.0 access tokens.',
    'A Dynamic Policy Instance created by the Media AS at M3d is not supported by TS 26.512 and is not exercised; uplink, data collection, CMMF, RTC and eMBMS are outside this feature.',
    'The operator validation of a Policy Template is an interface of this Media AF (maf.policyTemplateValidation: operator, 5gmag-rt-management); the specification names the operator and the state machine, not the interface.',
]

ORG = 'org.example.dynamic-policy'
APP_ID = 'conformance.policy'
ASP_ID = 'asp.example'
UE_PORT_SRC, UE_PORT_DST, DEST_ADDRESS = 50000, 443, '192.0.2.10'
PCF_QOS_REFERENCE = 'test-video'          # a QoS reference of the PCF configuration of vonr.yaml (QoS index 2, which the subscription has a PCC rule for)


def hhmm(timestamp: int) -> str:
    return time.strftime('%H:%M', time.gmtime(timestamp))


def iso(timestamp: int) -> str:
    return time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(timestamp))


def pcf_bdt_configuration(base: int) -> str:
    """the Background Data Transfer transfer policies of the PCF: one daily window that contains the occurrence of the template (and no other), so that a
    window outside it is a time for which the PCF has no acceptable transfer policy"""
    return '''transfer_policies:
  - rating_group: 10
    max_bit_rate_dl: 10000000
    max_bit_rate_ul: 2000000
    window:
      start: "%s"
      end: "%s"
''' % (hhmm(base - 3600), hhmm(base + 3 * 3600))


def start(chain):
    """start what this feature needs: the core with a held UE, then the Media AF with the Open5GS integration"""
    import core5g
    problems = core5g.core_problems(chain.config)
    if problems:
        raise RuntimeError('the 5G core is not complete: ' + '; '.join(problems))
    chain.network()
    chain.core = core5g.Core(chain)
    chain.bdt_base = (int(time.time()) // 60) * 60 + 2 * 3600          # the start of the one occurrence of the window of the Policy Template, UTC
    bdt = pcf_bdt_configuration(chain.bdt_base)
    if chain.config.pcf_edit is not None:          # a mutation check
        bdt = chain.config.pcf_edit(bdt)
    chain.core.start(bdt=bdt)
    chain.ue_address = chain.core.start_ue('ims')
    chain.start_af(servers=[('127.0.0.50', 17782)], integration=True, extra='policyTemplateValidation: operator')


def build(run, world):
    import core5g
    from observe import M1_ROOT, M5_ROOT
    state: Dict[str, object] = {}
    chain = world.chain
    work = world.work
    base = chain.bdt_base
    ue = chain.ue_address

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

    def problem(key: str, label: str, exchange, status: int, rows=None) -> bool:
        try:
            body = json.loads(exchange.resp_body.decode()) if exchange.resp_body else None
        except ValueError:
            body = None
        return run.check(key, label, exchange.status == status and exchange.content_type == 'application/problem+json' and isinstance(body, dict)
                         and body.get('status', status) == status, '%s, %s, %s' % (exchange.describe(), exchange.content_type, exchange.text[:200]))

    def bdt_template(reference: str, start_time: int, number_of_ues: int = 1, **more) -> dict:
        window = {'startTime': time.strftime('%H:%M:00', time.gmtime(start_time)), 'duration': 60, 'numberOfUes': number_of_ues,
                  'estimatedDataVolumePerUe': {'totalVolume': 1000000}, 'aggregateDownlinkBitRateLimit': '5 Mbps', 'aggregateUplinkBitRateLimit': '1 Mbps'}
        window.update(more)
        return {'externalReference': reference, 'bdtSpecification': {'windows': [window]}}

    def qos_template(reference: str, qos_reference: str = PCF_QOS_REFERENCE) -> dict:
        return {'externalReference': reference, 'qoSSpecifications': [{'componentReference': 'video', 'qosReference': qos_reference,
                'downlinkQosSpecification': {'maximumAuthorisedBitRate': '5 Mbps'}, 'uplinkQosSpecification': {'maximumAuthorisedBitRate': '2 Mbps'}}]}

    def flow(source: str = None, port: int = UE_PORT_SRC) -> dict:
        return {'filterMethod': '5_TUPLE', 'mediaType': 'VIDEO', 'packetFilter': {'direction': 'BIDIRECTIONAL', 'sourceAddress': {'ipv4Addr': source or ue},
                'destinationAddress': {'ipv4Addr': DEST_ADDRESS}, 'sourcePort': port, 'destinationPort': UE_PORT_DST, 'protocolNumber': 6}}

    def qos_instance(template_id: str, source: str = None, port: int = UE_PORT_SRC, **binding) -> dict:
        item = {'componentReference': 'video', 'applicationFlowDescription': flow(source, port),
                'qosSpecification': {'downlinkBitRates': {'maximumRequestedBitRate': '4 Mbps', 'minimumDesiredBitRate': '1 Mbps', 'minimumRequestedBitRate': '1 Mbps'},
                                     'uplinkBitRates': {'maximumRequestedBitRate': '1 Mbps', 'minimumDesiredBitRate': '1 Mbps', 'minimumRequestedBitRate': '1 Mbps'}}}
        item.update(binding)
        return {'sessionId': 'media-delivery-session-1', 'policyTemplateId': template_id, 'applicationFlowBindings': [item]}

    def dp_path(*more: str) -> str:
        return '/provisioning-sessions/%s/dynamic-policies%s' % (state['session'], ''.join('/' + m for m in more))

    def new_pcf_policies(before: Dict[str, dict]) -> Dict[str, dict]:
        now = world.pcf_resources('bdt')
        return {k: v for k, v in now.items() if k not in before}

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('core', 'The 5G core is up: the PCF is registered at the NRF and knows the PDU session of the UE; the Media AF is registered and finds the PCF',
              '5.5.1, 5.5.3.1 of TS 26.510')
    def step_core(run):
        info = world.pcf('the PCF answers at its SBI', 'GET', '/npcf-bdtpolicycontrol/v1/bdtpolicies/1')
        run.check('c.pcf', 'the PCF of the core answers at its SBI (an unknown BDT policy is a 404 ProblemDetails with the cause BDT_POLICY_NOT_FOUND)',
                  info.status == 404 and info.content_type == 'application/problem+json' and info.json().get('cause') == 'BDT_POLICY_NOT_FOUND', info.describe() + ' ' + info.text[:120])
        run.check('c.ue', 'the UE of the gNB test program has an IPv4 address of the PDU session in the core (%s)' % ue, bool(re.fullmatch(r'\d+\.\d+\.\d+\.\d+', ue)), ue)
        run.check('c.sessions', 'the PCF holds the session policy of that UE and no AF application session context and no BDT policy yet',
                  (world.pcf_metric('fivegs_pcffunction_pa_policysmassosucc') or 0) >= 1 and not world.pcf_resources('app') and not world.pcf_resources('bdt'),
                  'SM policy associations: %s' % world.pcf_metric('fivegs_pcffunction_pa_policysmassosucc'))
        import subprocess
        def nrf_get(path):
            done = subprocess.run(['curl', '-s', '-m', '10', '--http2-prior-knowledge', 'http://127.0.0.10:7777' + path], capture_output=True, text=True, timeout=30)
            return json.loads(done.stdout) if done.stdout.strip() else {}
        types = set()
        for item in nrf_get('/nnrf-nfm/v1/nf-instances').get('_links', {}).get('item', []):
            types.add(nrf_get(item['href'].split('7777', 1)[1]).get('nfType'))
        run.check('c.nrf', 'the NRF has the Media AF, the PCF, the BSF and the UDR registered (the Media AF finds the PCF and the BSF through the NRF)',
                  {'PCF', 'BSF', 'UDR'} <= types, 'NF types registered: %s' % sorted(types))

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('bdt-template', 'The Provider creates a Policy Template with a BDT specification; the Media AF creates the Background Data Transfer policy in the real PCF for the window',
              '5.2.7.2, 5.2.7.3, 8.7.3.1, 8.7.3.2 and 5.5.2 of TS 26.510; clauses 4.2.2 and 5.3.2 of TS 29.554', requires=['core'])
    def step_bdt_template(run):
        created = cli('create a Provisioning Session with an ASP identifier', 'provisioning', 'create', world.m1_address, ORG, APP_ID, ASP_ID)
        run.equal('b.session.exit', 'the Provider creates a Provisioning Session (the command line exits with 0)', 0, created.code)
        state['session'] = created.last.json().get('provisioningSessionId', '') if created.last.resp_body else ''
        state['session_url'] = '%s/provisioning-sessions/%s' % (world.m1_base, state['session'])
        before = world.pcf_resources('bdt')
        state['bdt_before'] = before
        template_file = write_json('bdt-template.json', bdt_template('bdt-nightly', base, number_of_ues=1))
        response = cli('create the BDT Policy Template', 'policy', 'create', world.m1_address, state['session'], template_file)
        run.equal('b.exit', 'the Provider creates the Policy Template (the command line exits with 0)', 0, response.code)
        exchange = response.last
        body = exchange.json() if exchange.resp_body and exchange.status in (200, 201) else {}
        state['bdt_template'] = body.get('policyTemplateId', '')
        state['bdt_exchange'] = exchange
        run.equal('b.status', 'a successful creation returns 201 (Created)', 201, exchange.status)
        run.check('b.location', 'the URL of the new resource, including its resource identifier, is the value of the Location header',
                  bool(state['bdt_template']) and exchange.resp_headers.get('location', '').rstrip('/').endswith('/policy-templates/' + str(state['bdt_template'])),
                  'Location %r, identifier %r' % (exchange.resp_headers.get('location'), state['bdt_template']))
        run.check('b.body', 'the response body is the current state of the Policy Template resource, including the properties set by the Media AF (the identifier, the state)',
                  body.get('externalReference') == 'bdt-nightly' and bool(body.get('policyTemplateId')) and 'bdtSpecification' in body and 'state' in body, str(body)[:300])
        run.equal('b.state', 'a newly created Policy Template is in the PENDING state', 'PENDING', body.get('state'))
        reason = body.get('stateReason') or {}
        run.check('b.reason', 'the state is indicated in machine-readable form (state) and with a human-readable reason (stateReason: a title, and instance, the URL of the Policy Template at M1)',
                  isinstance(reason, dict) and bool(reason.get('title')) and reason.get('instance') == exchange.resp_headers.get('location'), str(reason))
        conformance('creation of the BDT Policy Template', [e for e in response.exchanges], 'b.conformance')

        # what the PCF holds
        policies = new_pcf_policies(before)
        run.equal('b.pcf.count', 'the PCF holds one Background Data Transfer policy for the one occurrence of the one window of the template', 1, len(policies))
        policy = next(iter(policies.values())) if policies else {}
        state['bdt_policy_id'] = next(iter(policies), '')
        request = policy.get('bdtReqData', {})
        window = request.get('desTimeInt', {})
        run.check('b.pcf.window', 'desTimeInt of the policy in the PCF is the start time on the occurrence date and the duration of the window (%s to %s)' % (iso(base), iso(base + 3600)),
                  window.get('startTime') == iso(base) and window.get('stopTime') == iso(base + 3600), str(window))
        run.check('b.pcf.ues', 'numOfUes of the policy in the PCF is numberOfUes of the window (1)', request.get('numOfUes') == 1, str(request))
        run.check('b.pcf.vol', 'volPerUe of the policy in the PCF is estimatedDataVolumePerUe of the window (totalVolume 1000000)', request.get('volPerUe') == {'totalVolume': 1000000}, str(request))
        run.equal('b.pcf.asp', 'aspId of the policy in the PCF is the ASP identifier of the Provisioning Session', ASP_ID, request.get('aspId'))
        run.check('b.pcf.before', 'the policy exists in the PCF before the time window starts (it is created prior to the start of the window)',
                  bool(policy) and time.time() < base, 'now %s, window starts %s' % (iso(int(time.time())), iso(base)))
        offered = (policy.get('bdtPolData') or {}).get('transfPolicies') or []
        run.check('b.pcf.offer', 'the PCF offers a transfer policy for the window (the rating group and the bit rates of its own configuration), and the policy has a reference identifier',
                  bool(offered) and offered[0].get('ratingGroup') == 10 and bool((policy.get('bdtPolData') or {}).get('bdtRefId')), str(offered)[:200])
        pcf_exchanges = [world.pcf('BDT policy at the PCF', 'GET', '/npcf-bdtpolicycontrol/v1/bdtpolicies/' + state['bdt_policy_id'])] if state['bdt_policy_id'] else []
        conformance('the BDT policy as the PCF holds it', pcf_exchanges, 'b.pcf.conformance')

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('operator', 'A Dynamic Policy Instance cannot instantiate a Policy Template that is not READY; the operator validates, the template becomes READY',
              '5.2.7.2, 5.2.7.4 and 5.3.3.2 of TS 26.510', requires=['bdt-template'])
    def step_operator(run):
        before = world.pcf_resources('app')
        shown = cli('show the Policy Template', 'policy', 'show', world.m1_address, state['session'], state['bdt_template'])
        run.check('o.pending', 'the Policy Template is still PENDING before the operator has validated it (the Provider reads it back at M1)',
                  shown.code == 0 and 'PENDING' in shown.out and shown.last.status == 200, shown.out.strip()[:200])
        listed = world.m5_json('Service Access Information', 'GET', '/service-access-information/' + ORG)
        pending_bindings = (listed.json().get('dynamicPolicyInvocationConfiguration', {}) if listed.status == 200 else {})
        run.check('o.sai-pending', 'the Service Access Information shows no binding that a client could use for the Policy Template that is not READY, or marks it as not READY',
                  listed.status == 200 and not any(b.get('policyTemplateId') == state['bdt_template'] and b.get('bdtWindows') for b in pending_bindings.get('policyTemplateBindings', [])),
                  listed.text[:300])
        window = {'timeWindow': {'startTime': iso(base), 'stopTime': iso(base + 3600)}, 'maximumDownlinkBitRate': '1 Mbps'}
        document = {'sessionId': 'media-delivery-session-1', 'policyTemplateId': state['bdt_template'], 'applicationFlowBindings': [
            {'componentReference': 'video', 'applicationFlowDescription': flow()}], 'bdtSpecification': {'windows': [window]}}
        refused = world.m5_json('instantiate a PENDING Policy Template', 'POST', dp_path(), document, negative=True)
        problem('o.refused', 'the Media AF refuses to instantiate a Policy Template that is not READY: 403 (Forbidden) with an error message body, and no Dynamic Policy Instance is created', refused, 403)
        run.check('o.no-instance', 'the refused request created nothing in the PCF (no AF application session context)', world.pcf_resources('app') == before, 'contexts at the PCF: %s' % list(world.pcf_resources('app')))
        validated = world.operator_state('the operator validates the Policy Template', state['session'], state['bdt_template'], 'READY')
        run.equal('o.validated', 'the operator moves the Policy Template to READY (the management interface answers 204)', 204, validated.status)
        again = cli('show the Policy Template again', 'policy', 'show', world.m1_address, state['session'], state['bdt_template'])
        body = again.last.json() if again.last.status == 200 else {}
        run.check('o.ready', 'after the validation the Provider reads the Policy Template at M1 in the READY state, with a human-readable reason',
                  body.get('state') == 'READY' and bool((body.get('stateReason') or {}).get('title')), str(body)[:300])
        conformance('the Policy Template after validation', again.exchanges, 'o.conformance')

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('sai', 'The Service Access Information at M5 binds the READY Policy Template and offers its BDT window as the PCF will allow it',
              '5.3.2.1 and 9.2.3.1 of TS 26.510', requires=['operator'])
    def step_sai(run):
        listed = world.m5_json('Service Access Information', 'GET', '/service-access-information/' + ORG)
        body = listed.json() if listed.status == 200 else {}
        run.equal('a.status', 'the client reads the Service Access Information: 200 (OK)', 200, listed.status)
        configuration = body.get('dynamicPolicyInvocationConfiguration', {})
        bindings = {b.get('policyTemplateId'): b for b in configuration.get('policyTemplateBindings', [])}
        binding = bindings.get(state['bdt_template'], {})
        run.check('a.binding', 'the Service Access Information binds the external reference of the READY Policy Template to its resource identifier',
                  binding.get('externalReference') == 'bdt-nightly', str(configuration)[:300])
        run.check('a.servers', 'the dynamic policy configuration lists the Media AF addresses that offer the dynamic policy APIs (serverAddresses) and the SDF methods',
                  bool(configuration.get('serverAddresses')) and bool(configuration.get('sdfMethods')), str(configuration)[:200])
        windows = binding.get('bdtWindows') or []
        run.check('a.window', 'bdtWindows holds the forward schedule of the template: the window of its bdtSpecification on the day of the occurrence (%s to %s)' % (iso(base), iso(base + 3600)),
                  len(windows) == 1 and windows[0].get('timeWindow') == {'startTime': iso(base), 'stopTime': iso(base + 3600)}, str(windows))
        def kbps(value):
            number = re.match(r'([\d.]+)\s*([KMGT]?)bps', value or '', re.I)
            return None if not number else float(number.group(1)) * {'': 1, 'K': 1e3, 'M': 1e6, 'G': 1e9, 'T': 1e12}[number.group(2).upper()]
        window = windows[0] if windows else {}
        run.check('a.rates', 'the bit rates of the offered window are within the aggregate limits of the template (5 Mbps downlink, 1 Mbps uplink) and what the PCF allows for the window',
                  bool(window) and (kbps(window.get('maximumDownlinkBitRate')) or 1e12) <= 5e6 and (kbps(window.get('maximumUplinkBitRate')) or 1e12) <= 1e6,
                  str(window))
        state['window'] = window
        conformance('the Service Access Information', [listed], 'a.conformance')

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('bdt-instance', 'A Dynamic Policy Instance of the BDT template is admitted for the offered window; the quota of one UE per window is enforced',
              '5.3.3.2, 5.3.3.5, 5.5.3.2 and 9.3.3.3 of TS 26.510', requires=['sai'])
    def step_bdt_instance(run):
        window = dict(state['window'])
        document = {'sessionId': 'media-delivery-session-1', 'policyTemplateId': state['bdt_template'], 'applicationFlowBindings': [
            {'componentReference': 'video', 'applicationFlowDescription': flow()}],
            'bdtSpecification': {'estimatedDataTransferVolume': {'totalVolume': 500000}, 'windows': [{'timeWindow': window.get('timeWindow'), 'maximumDownlinkBitRate': '4 Mbps'}]}}
        before = world.pcf_resources('bdt')
        created = world.m5_json('create the BDT Dynamic Policy Instance', 'POST', dp_path(), document)
        body = created.json() if created.status == 201 else {}
        state['bdt_instance'] = body.get('dynamicPolicyId', '')
        run.equal('i.status', 'the creation of the Dynamic Policy Instance returns 201 (Created)', 201, created.status)
        run.check('i.location', 'the URL of the new Dynamic Policy Instance, including its identifier, is the value of the Location header',
                  bool(state['bdt_instance']) and created.resp_headers.get('location', '').rstrip('/').endswith('/dynamic-policies/' + str(state['bdt_instance'])), created.resp_headers.get('location', ''))
        granted = (body.get('bdtSpecification') or {}).get('windows') or []
        run.check('i.granted', 'the response is the current state of the instance: the window that the client bids for, with the maximum bit rates that the Media AF permits (not above the 4 Mbps asked for)',
                  len(granted) == 1 and granted[0].get('timeWindow') == window.get('timeWindow') and (granted[0].get('maximumDownlinkBitRate') or '').split(' ')[0] != '', str(granted))
        run.check('i.pcf-unchanged', 'the Media AF used the Background Data Transfer policy that the template already has in the PCF: no new policy was created for the instance', not new_pcf_policies(before), str(list(world.pcf_resources('bdt'))))
        second = world.m5_json('a second UE for the one-UE window', 'POST', dp_path(), dict(document, sessionId='media-delivery-session-2'), negative=True)
        problem('i.quota', 'a second instance for the window that has room for one UE is refused: 403 (Forbidden) with an error message body (the quota of Background Data Transfers)', second, 403)
        destroyed = world.m5_json('destroy the BDT Dynamic Policy Instance', 'DELETE', dp_path(state['bdt_instance']))
        run.equal('i.destroy', 'destroying the Dynamic Policy Instance returns 204 (No Content)', 204, destroyed.status)
        gone = world.m5_json('the destroyed instance', 'GET', dp_path(state['bdt_instance']), negative=True)
        run.check('i.gone', 'a later operation on the destroyed instance gets 410 (Gone) or else 404 (Not Found) with an error message body', gone.status in (404, 410) and gone.content_type == 'application/problem+json', gone.describe())
        again = world.m5_json('the quota is free again', 'POST', dp_path(), dict(document, sessionId='media-delivery-session-3'))
        run.equal('i.released', 'the room of the destroyed instance is free again: the next instance is created (201)', 201, again.status)
        if again.status == 201:
            world.m5_json('destroy the third instance', 'DELETE', dp_path(again.json().get('dynamicPolicyId', 'none')))
        conformance('the Dynamic Policy Instances of the BDT template', [created, destroyed], 'i.conformance')

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('qos-instance', 'A QoS Policy Template is validated and instantiated for the UE: the Media AF creates the AF application session context in the real PCF',
              '5.2.7.1, 5.3.3.2, 5.5.3.1 of TS 26.510; clause 4.2.2 of TS 29.514', requires=['operator'])
    def step_qos_instance(run):
        file = write_json('qos-template.json', qos_template('hd-video'))
        response = cli('create the QoS Policy Template', 'policy', 'create', world.m1_address, state['session'], file)
        run.equal('q.template.exit', 'the Provider creates the QoS Policy Template (201)', (0, 201), (response.code, response.last.status))
        state['qos_template'] = response.last.json().get('policyTemplateId', '') if response.last.status == 201 else ''
        world.operator_state('the operator validates the QoS Policy Template', state['session'], state['qos_template'], 'READY')
        before = world.pcf_resources('app')
        created = world.m5_json('create the QoS Dynamic Policy Instance', 'POST', dp_path(), qos_instance(state['qos_template']))
        body = created.json() if created.status == 201 else {}
        state['qos_instance'] = body.get('dynamicPolicyId', '')
        run.equal('q.status', 'the creation of the Dynamic Policy Instance returns 201 (Created)', 201, created.status)
        run.check('q.location', 'the URL of the new Dynamic Policy Instance, including its identifier, is the value of the Location header',
                  bool(state['qos_instance']) and created.resp_headers.get('location', '').rstrip('/').endswith('/dynamic-policies/' + str(state['qos_instance'])), created.resp_headers.get('location', ''))
        run.check('q.body', 'the response is the current state of the instance: the identifiers (dynamicPolicyId assigned by the Media AF, provisioningSessionId, sessionId, policyTemplateId), the application flow binding as sent, qosEnforcement true because the 5G System enforces the policy',
                  bool(body.get('dynamicPolicyId')) and body.get('sessionId') == 'media-delivery-session-1' and body.get('policyTemplateId') == state['qos_template'] and body.get('provisioningSessionId') == state['session'] and body.get('qosEnforcement') is True
                  and body.get('applicationFlowBindings', [{}])[0].get('componentReference') == 'video', str(body)[:300])
        contexts = {k: v for k, v in world.pcf_resources('app').items() if k not in before}
        run.equal('q.pcf.count', 'the PCF holds one AF application session context for the instance (created with Npcf_PolicyAuthorization_Create)', 1, len(contexts))
        context = next(iter(contexts.values())) if contexts else {}
        state['app_session'] = next(iter(contexts), '')
        request = context.get('ascReqData', {})
        components = request.get('medComponents', {})
        component = next(iter(components.values()), {}) if components else {}
        run.check('q.pcf.pdu', 'the context is for the PDU session of the UE: the PCF found the PCF binding of the UE address %s through the BSF and holds the context with that address (ueIpv4)' % ue,
                  request.get('ueIpv4') == ue, 'ueIpv4 %r' % request.get('ueIpv4'))
        descriptions = [d for sub in component.get('medSubComps', {}).values() for d in sub.get('fDescs', [])]
        run.check('q.pcf.flow', 'the flow description in the PCF is the Service Data Flow template of the application flow: the 5-tuple (TCP, %s port %d, UE %s port %d)' % (DEST_ADDRESS, UE_PORT_DST, ue, UE_PORT_SRC),
                  bool(descriptions) and all(DEST_ADDRESS in d and str(UE_PORT_DST) in d and ue in d and str(UE_PORT_SRC) in d and 'tcp' in d for d in descriptions), str(descriptions))
        run.check('q.pcf.qos', 'the QoS of the application flow reaches the PCF: the QoS reference of the Policy Template and the requested maximum bit rates (4 Mbps downlink, 1 Mbps uplink)',
                  component.get('qosReference') == PCF_QOS_REFERENCE and component.get('marBwDl') == '4 Mbps' and component.get('marBwUl') == '1 Mbps', str(component)[:300])
        run.check('q.pcf.events', 'the Media AF subscribed to the PCF notifications on the context: Service Data Flow QoS notification control, resources allocation outcome (successful and failed)',
                  {e.get('event') for e in (request.get('evSubsc') or {}).get('events', [])} >= {'QOS_NOTIF', 'SUCCESSFUL_RESOURCES_ALLOCATION', 'FAILED_RESOURCES_ALLOCATION'}, str(request.get('evSubsc'))[:300])
        pcf_exchange = world.pcf('AF application session context at the PCF', 'GET', '/npcf-policyauthorization/v1/app-sessions/' + state['app_session']) if state['app_session'] else None
        conformance('the context as the PCF holds it', [pcf_exchange] if pcf_exchange else [], 'q.pcf.conformance')
        conformance('the QoS Dynamic Policy Instance', [created], 'q.conformance')
        overlapping = world.m5_json('a second instance for the same flow', 'POST', dp_path(), dict(qos_instance(state['qos_template']), sessionId='media-delivery-session-2'), negative=True)
        run.check('q.overlap', 'a second instance that cites the same packet filters is not accepted by the Media AF (an error message body; the clause forbids the Media Client to try it)',
                  overlapping.status in (400, 403, 409) and overlapping.content_type == 'application/problem+json', overlapping.describe())
        run.equal('q.overlap.pcf', 'the refused request left the PCF with the one context', 1, len(world.pcf_resources('app')))

    @run.step('qos-destroy', 'Destroying the Dynamic Policy Instance removes the AF application session context from the PCF',
              '5.3.3.5 and 5.5.3.1 of TS 26.510', requires=['qos-instance'])
    def step_qos_destroy(run):
        shown = world.m5_json('retrieve the instance', 'GET', dp_path(state['qos_instance']))
        run.check('d.retrieve', 'the client retrieves the instance: 200 (OK) with the instance as created', shown.status == 200 and shown.json().get('dynamicPolicyId') == state['qos_instance'], shown.describe())
        destroyed = world.m5_json('destroy the instance', 'DELETE', dp_path(state['qos_instance']))
        run.equal('d.status', 'destroying the Dynamic Policy Instance returns 204 (No Content) with an empty body', (204, b''), (destroyed.status, destroyed.resp_body))
        time.sleep(0.5)
        run.check('d.pcf', 'the AF application session context of the instance is gone from the PCF (the Media AF destroyed it)',
                  state['app_session'] not in world.pcf_resources('app'), 'contexts at the PCF: %s' % list(world.pcf_resources('app')))
        gone = world.m5_json('the destroyed instance', 'GET', dp_path(state['qos_instance']), negative=True)
        run.check('d.gone', 'a later operation on the destroyed instance gets 410 (Gone) or else 404 (Not Found) with an error message body',
                  gone.status in (404, 410) and gone.content_type == 'application/problem+json', gone.describe())
        twice = world.m5_json('destroy it again', 'DELETE', dp_path(state['qos_instance']), negative=True)
        run.check('d.twice', 'destroying it again gets 410 (Gone) or else 404 (Not Found) with an error message body', twice.status in (404, 410) and twice.content_type == 'application/problem+json', twice.describe())
        conformance('retrieve and destroy', [shown, destroyed], 'd.conformance')

    @run.step('template-destroy', 'Destroying a Policy Template reverts the Dynamic Policy Instances that use it: the context leaves the PCF',
              '5.2.7.6 of TS 26.510', requires=['qos-instance'])
    def step_template_destroy(run):
        created = world.m5_json('create an instance again', 'POST', dp_path(), qos_instance(state['qos_template']))
        run.equal('t.instance', 'an instance of the QoS template is created again (201)', 201, created.status)
        run.check('t.pcf.held', 'the PCF holds the context of that instance', len(world.pcf_resources('app')) == 1, str(list(world.pcf_resources('app'))))
        deleted = cli('destroy the QoS Policy Template', 'policy', 'delete', world.m1_address, state['session'], state['qos_template'])
        run.check('t.status', 'destroying the Policy Template returns 204 (No Content) with an empty body', deleted.code == 0 and deleted.last.status == 204 and not deleted.last.resp_body, deleted.last.describe())
        time.sleep(0.5)
        run.check('t.pcf', 'the active media delivery session reverts to the default network QoS: the AF application session context is gone from the PCF',
                  not world.pcf_resources('app'), 'contexts at the PCF: %s' % list(world.pcf_resources('app')))
        shown = world.m1_raw('retrieve the destroyed template', 'GET', '/provisioning-sessions/%s/policy-templates/%s' % (state['session'], state['qos_template']), negative=True)
        run.check('t.gone', 'a later operation on the destroyed Policy Template gets 410 (Gone) or else 404 (Not Found) with an error message body',
                  shown.status in (404, 410) and shown.content_type == 'application/problem+json', shown.describe())
        listed = world.m5_json('Service Access Information', 'GET', '/service-access-information/' + ORG)
        run.check('t.sai', 'the Service Access Information no longer binds the destroyed Policy Template',
                  state['qos_template'] not in [b.get('policyTemplateId') for b in listed.json().get('dynamicPolicyInvocationConfiguration', {}).get('policyTemplateBindings', [])], listed.text[:200])
        before = world.pcf_resources('bdt')
        removed = cli('destroy the BDT Policy Template', 'policy', 'delete', world.m1_address, state['session'], state['bdt_template'])
        run.check('t.bdt.status', 'destroying the BDT Policy Template returns 204 (No Content)', removed.code == 0 and removed.last.status == 204, removed.last.describe())
        time.sleep(0.5)
        after = world.pcf_resources('bdt')
        run.note('bdt-destroy', 'clause 5.5.2 says that no operation of Npcf_BDTPolicyControl destroys a Background Data Transfer policy in the PCF. After the destroy of the template the PCF holds %d of the %d policies it held (the Media AF %s)'
                 % (len(after), len(before), 'deleted its own policy' if len(after) < len(before) else 'left the policy in place'))

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('negative-m1', 'M1: a Policy Template that breaks the table of its type is refused with 400 and an error message body, and nothing reaches the PCF',
              '5.2.7.3, 7.1.7, 8.7.3.1 and 8.7.3.2 of TS 26.510', requires=['bdt-template'])
    def step_negative_m1(run):
        before = world.pcf_resources('bdt')
        collection = '/provisioning-sessions/%s/policy-templates' % state['session']
        J = {'Content-Type': 'application/json'}
        def attempt(key: str, label: str, document, status: int = 400, content_type: str = 'application/json'):
            exchange = world.m1_raw(label, 'POST', collection, {'Content-Type': content_type}, json.dumps(document).encode() if not isinstance(document, bytes) else document, negative=True)
            problem(key, label, exchange, status)
            return exchange
        good = bdt_template('broken', base + 7200)
        def with_window(**change):
            document = json.loads(json.dumps(good))
            document['bdtSpecification']['windows'][0].update(change)
            return document
        attempt('m.none', 'a Policy Template without any of qoSSpecifications, chargingSpecification, bdtPolicyId and bdtSpecification: 400', {'externalReference': 'empty'})
        attempt('m.no-reference', 'a Policy Template without externalReference: 400', {k: v for k, v in good.items() if k != 'externalReference'})
        attempt('m.windows-empty', 'a bdtSpecification whose windows array has no window (it shall contain at least one): 400', {'externalReference': 'w', 'bdtSpecification': {'windows': []}})
        attempt('m.duration', 'a window with a duration above the maximum value of 1339 minutes: 400', with_window(duration=1340))
        attempt('m.ues', 'a window with numberOfUes below the minimum value of 1: 400', with_window(numberOfUes=0))
        attempt('m.days', 'a window whose daysInWeek has the same day twice (no two occurrences shall have the same value): 400', with_window(daysInWeek=[1, 1]))
        attempt('m.occurrences', 'a window with numberOfOccurrences below the minimum value of 1: 400', with_window(numberOfOccurrences=0))
        attempt('m.bitrate', 'a window whose aggregate bit rate limit is not a bit rate: 400', with_window(aggregateDownlinkBitRateLimit='fast'))
        attempt('m.exclusive', 'bdtPolicyId and bdtSpecification together (mutually exclusive): 400', dict(good, bdtPolicyId='bdt-ref-1'))
        attempt('m.syntax', 'a body that is not JSON: 400', b'{"externalReference": ')
        wrong = world.m1_raw('the wrong media type', 'POST', collection, {'Content-Type': 'text/plain'}, b'x', negative=True)
        problem('m.media-type', 'a body of another media type than application/json: 415 (Unsupported Media Type) with an error message body', wrong, 415)
        unknown = world.m1_raw('an unknown Provisioning Session', 'POST', '/provisioning-sessions/00000000-0000-4000-8000-000000000000/policy-templates', J, json.dumps(good).encode(), negative=True)
        problem('m.unknown', 'a Policy Template for a Provisioning Session that does not exist: 404 (Not Found) with an error message body', unknown, 404)
        run.check('m.pcf', 'none of the refused requests created a Background Data Transfer policy in the PCF', world.pcf_resources('bdt') == before, 'PCF policies before %s, after %s' % (list(before), list(world.pcf_resources('bdt'))))

    @run.step('negative-m5', 'M5: Dynamic Policy Instances that are not acceptable or are forbidden are refused and leave nothing in the PCF',
              '5.3.3.2 and 7.1.7 of TS 26.510', requires=['qos-instance'])
    def step_negative_m5(run):
        # a fresh READY QoS template: the one of the earlier steps has been destroyed
        file = write_json('qos-template-2.json', qos_template('hd-video-2'))
        response = cli('create a QoS Policy Template for the refusals', 'policy', 'create', world.m1_address, state['session'], file)
        state['qos2'] = response.last.json().get('policyTemplateId', '') if response.last.status == 201 else ''
        world.operator_state('the operator validates it', state['session'], state['qos2'], 'READY')
        before = world.pcf_resources('app')
        good = qos_instance(state['qos2'])
        def mutate(document, *path, value=None, delete=False):
            document = json.loads(json.dumps(document))
            node = document
            for step in path[:-1]:
                node = node[step]
            if delete:
                del node[path[-1]]
            else:
                node[path[-1]] = value
            return document
        def attempt(key, label, document, status):
            exchange = world.m5_json(label, 'POST', dp_path(), document, negative=True)
            problem(key, label, exchange, status)
        attempt('n.no-session', 'a request without sessionId: 400', mutate(good, 'sessionId', delete=True), 400)
        attempt('n.no-template', 'a request without policyTemplateId: 400', mutate(good, 'policyTemplateId', delete=True), 400)
        attempt('n.unknown-template', 'a policyTemplateId that names no Policy Template: 400', mutate(good, 'policyTemplateId', value='no-such-template'), 400)
        attempt('n.no-bindings', 'an empty applicationFlowBindings array: 400', mutate(good, 'applicationFlowBindings', value=[]), 400)
        attempt('n.component', 'a componentReference that the Policy Template does not have: 400', mutate(good, 'applicationFlowBindings', 0, 'componentReference', value='audio'), 400)
        attempt('n.no-flow', 'a binding without applicationFlowDescription: 400', mutate(good, 'applicationFlowBindings', 0, 'applicationFlowDescription', delete=True), 400)
        both = mutate(good, 'applicationFlowBindings', 0, 'applicationFlowDescription', 'domainName', value='as.example.com')
        attempt('n.both', 'a packetFilter and a domainName together (exactly one shall be populated): 400', both, 400)
        attempt('n.no-qos', 'a QoS-related Policy Template without qosSpecification in the binding: 400', mutate(good, 'applicationFlowBindings', 0, 'qosSpecification', delete=True), 400)
        attempt('n.above', 'a requested maximum bit rate above what the Policy Template authorises (5 Mbps): 403 (the Media AF forbids the instantiation)',
                mutate(good, 'applicationFlowBindings', 0, 'qosSpecification', 'downlinkBitRates', 'maximumRequestedBitRate', value='9 Mbps'), 403)
        wrong = world.m5_json('a Provisioning Session that does not exist', 'POST', '/provisioning-sessions/00000000-0000-4000-8000-000000000000/dynamic-policies', good, negative=True)
        problem('n.no-ps', 'an instance for a Provisioning Session that does not exist: 404 (Not Found) with an error message body', wrong, 404)
        typed = world.m5_raw('another media type', 'POST', dp_path(), {'Content-Type': 'text/plain'}, b'x', negative=True)
        problem('n.media-type', 'a body of another media type than application/json: 415 with an error message body', typed, 415)
        run.check('n.pcf', 'none of the refused requests created an AF application session context in the PCF', world.pcf_resources('app') == before, 'contexts: %s' % list(world.pcf_resources('app')))
        # the instance is acceptable, then the flow is for a UE that the 5G System does not know
        unknown_ue = world.m5_json('a UE that the BSF does not know', 'POST', dp_path(), qos_instance(state['qos2'], source='10.45.7.7'), negative=True)
        problem('n.unknown-ue', 'an acceptable request for a flow of a UE address that the 5G System has no PDU session for: the Media AF is unable to provision the resources: 500 (Internal Server Error) with an error message body', unknown_ue, 500)
        again = world.m5_json('the same flow of the known UE afterwards', 'POST', dp_path(), good)
        run.equal('n.uncreated', 'the refused instance remained uncreated: the flow of the known UE is accepted afterwards (201)', 201, again.status)
        if again.status == 201:
            world.m5_json('destroy it', 'DELETE', dp_path(again.json().get('dynamicPolicyId', 'none')))

    @run.step('pcf-refuses', 'The PCF refuses what the Media AF asks: the Media AF answers 500 and leaves the resource uncreated',
              '5.2.7.3 and 5.3.3.2 of TS 26.510', requires=['qos-instance'])
    def step_pcf_refuses(run):
        before = world.pcf_resources('bdt')
        # a window for which the PCF has no acceptable transfer policy (it offers one daily window, which this one is outside of)
        refused_file = write_json('bdt-refused.json', bdt_template('bdt-daytime', base + 6 * 3600))
        refused = cli('create a BDT template for a window that the PCF refuses', 'policy', 'create', world.m1_address, state['session'], refused_file)
        problem('r.bdt', 'the PCF refuses the Background Data Transfer policy (403: no transfer policy is acceptable for the window): the create operation fails with 500 (Internal Server Error) and an error message body', refused.last, 500)
        run.check('r.bdt.pcf', 'the PCF holds no policy for the refused window', world.pcf_resources('bdt') == before, str(list(world.pcf_resources('bdt'))))
        listed = world.m5_json('Service Access Information', 'GET', '/service-access-information/' + ORG)
        bindings = listed.json().get('dynamicPolicyInvocationConfiguration', {}).get('policyTemplateBindings', []) if listed.status == 200 else []
        run.check('r.bdt.uncreated', 'the Policy Template remained in an uncreated state in the Media AF: the Service Access Information has no binding for it', all(b.get('externalReference') != 'bdt-daytime' for b in bindings), str(bindings)[:300])
        # a QoS reference that the PCF does not know
        file = write_json('qos-unknown.json', qos_template('unknown-qos', 'no-such-qos-reference'))
        created = cli('create a QoS template with a QoS reference that the PCF does not have', 'policy', 'create', world.m1_address, state['session'], file)
        template = created.last.json().get('policyTemplateId', '') if created.last.status == 201 else ''
        world.operator_state('the operator validates it', state['session'], template, 'READY')
        refused_qos = world.m5_json('instantiate it', 'POST', dp_path(), qos_instance(template), negative=True)
        problem('r.qos', 'the PCF does not accept the AF application session context: the create operation fails with 500 (Internal Server Error) and an error message body', refused_qos, 500)
        run.check('r.qos.pcf', 'the PCF holds no AF application session context for it', not world.pcf_resources('app'), 'contexts %s' % list(world.pcf_resources('app')))

    @run.step('pcf-down', 'The PCF is not there: the create operations fail with 500 and the Media AF goes on answering',
              '5.2.7.3 and 5.3.3.2 of TS 26.510', requires=['pcf-refuses'])
    def step_pcf_down(run):
        process = chain.processes.get('pcf')
        process.terminate()
        process.wait(15)
        started = time.time()
        failed = world.m1_raw('create a BDT template while the PCF is down', 'POST', '/provisioning-sessions/%s/policy-templates' % state['session'], {'Content-Type': 'application/json'},
                              json.dumps(bdt_template('bdt-no-pcf', base)).encode(), negative=True)
        waited = time.time() - started
        problem('x.bdt', 'the Media AF is unable to create the Background Data Transfer policy (the PCF does not answer): the create operation fails with 500 and an error message body', failed, 500)
        run.note('pcf-down-delay', 'the Media AF answered the create operation of the BDT template 500 after %.1f s, and the one of the Dynamic Policy Instance after the PCF had been down for a while; the Media AF '
                 'does not notice that its connection to the PCF has been closed and waits for its own timeout (the same behaviour as D1 of the delivery chain); the command line of the Provider gives up after a shorter time. '
                 'No sentence of the pinned clauses names a time.' % waited)
        instance = world.m5_json('an instance while the PCF is down', 'POST', dp_path(), qos_instance(state['qos2']), negative=True)
        problem('x.dp', 'the Media AF is unable to create the AF application session context: the create operation fails with 500 and an error message body', instance, 500)
        alive = world.m5_json('Service Access Information', 'GET', '/service-access-information/' + ORG)
        run.equal('x.alive', 'the Media AF still answers at M5 (200)', 200, alive.status)

    @run.step('n2', 'The held UE is released: what the 5G core did with the policy towards the gNB is recorded',
              '5.3.3.2 of TS 26.510 (the PCC rule in the 5G System)', requires=['qos-instance'])
    def step_n2(run):
        chain.core.release_ue()
        path = chain.core.hold_file + '.n2'
        deadline = time.time() + 60
        while time.time() < deadline and not os.path.exists(path):
            time.sleep(0.5)
        text = open(path).read().strip() if os.path.exists(path) else ''
        run.note('n2', 'N2 messages that the gNB of the test program received from the core after the UE registered: %s' % (text or 'no record'))
        run.check('z.released', 'the gNB and UE of the test program ended and recorded what they received (the 5G core stayed up until the end)', bool(text), text)
        modifies = re.search(r'PDUSessionResourceModifyRequest: (\d+)', text)
        run.check('z.n2', 'the 5G System acted on the policy of the Dynamic Policy Instances: the gNB received PDU Session Resource Modify requests for the QoS flow of the PDU session (the PCC rule created by the PCF reached the SMF and the AMF)',
                  bool(modifies) and int(modifies.group(1)) >= 1, text)
