# License: 5G-MAG Public License (v1.0)
# Author: Jordi J. Gimenez (5G-MAG)
# Copyright: (C) 2026 5G-MAG Association
"""Feature 7, the quota of a Background Data Transfer window: how many UEs a window admits, and what the real PCF holds for it.

The Service Level Agreement of the Media Application Provider has a quota for the maximum aggregate volume of data that all clients may transfer during a Background Data Transfer
window. The Policy Template of the Provider carries the two numbers from which the quota follows (numberOfUes and estimatedDataVolumePerUe; their product is the estimate of the
maximum data volume of a window instance). This feature uses the same chain as feature 2 (Provider, Media AF, the real Open5GS core with its PCF, a simulated gNB and UE): the
Provider provisions two templates with different numbers, the Media AF passes the numbers to the real PCF, which holds them in its Background Data Transfer policies (read at the SBI of
the PCF, not taken from what the Media AF says), and a client at M5 creates Dynamic Policy Instances until the Media AF forbids the next one.
"""
import importlib.util
import json
import os
import time
from typing import Dict

TITLE = 'Feature 7: quota of a Background Data Transfer window (Provider, Media AF, real PCF of an Open5GS core)'
SPECIFICATIONS = {'TS 26.510': 'V19.2.0 (5.2.7.1, 5.3.3.2, 5.5.2, 8.7.3.1)', 'TS 29.554': 'V19.2.1 (Npcf_BDTPolicyControl)', 'TS 29.571': 'V19.8.0 (ProblemDetails, OpenAPI)'}
NOT_PROVEN = [
    'The volume of data that clients really transfer in a window is counted by the user plane (the UPF of the core, charging) and not by the Media AF or the PCF: a UE that transfers more than its share, and the '
    'refusal of its traffic, are not exercised. The Media AF bounds the volume through the number of UEs that it admits (numberOfUes, whose product with estimatedDataVolumePerUe is the estimate of the clause); '
    'it does not compare the volume that a client estimates with estimatedDataVolumePerUe (the observation of the step admission records what it does).',
    'The Service Level Agreement itself (the quota that the Media Application Provider negotiated with the operator) is an agreement and not an interface: the run shows how the numbers of the Policy Template '
    'reach the PCF and how the Media AF admits instances, not that the quota was negotiated.',
    'The PCF is the Open5GS PCF: what it does when the quota of a policy is exceeded in the user plane is its own behaviour; the notification channel (MQTT) for the warning notifications of Background Data Transfer '
    'is run in feature 8 for the Service Access Information only.',
    'The 5G core is the Open5GS core of the build tree with a simulated gNB and UE: radio quality of service and a real UE are not proven. M1, M5 and the management interface run over plain HTTP without access tokens.',
    'Uplink, data collection, CMMF, RTC, eMBMS and 5MBS delivery are outside this feature.',
]

ORG = 'org.example.bdt-quota'
APP_ID = 'conformance.bdt-quota'
ASP_ID = 'asp.example'
UE_PORT_SRC, UE_PORT_DST, DEST_ADDRESS = 50000, 443, '192.0.2.10'
LARGE = {'name': 'the first template', 'reference': 'bdt-large', 'ues': 3, 'volume': 2000000, 'offset': 0}
SMALL = {'name': 'the second template', 'reference': 'bdt-small', 'ues': 2, 'volume': 500000, 'offset': 3600}


def _feature2():
    """feature 2 of this directory (the 5G core with a held UE, and the Media AF with the Open5GS integration)"""
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), '02-dynamic-policy', 'feature.py')
    spec = importlib.util.spec_from_file_location('feature_02_dynamic_policy_shared', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def start(chain):
    _feature2().start(chain)


def build(run, world):
    import re
    from observe import M1_ROOT
    two = _feature2()
    iso = two.iso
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

    def problem(key: str, label: str, exchange, status: int) -> bool:
        try:
            body = json.loads(exchange.resp_body.decode()) if exchange.resp_body else None
        except ValueError:
            body = None
        return run.check(key, label, exchange.status == status and exchange.content_type == 'application/problem+json' and isinstance(body, dict)
                         and body.get('status', status) == status, '%s, %s, %s' % (exchange.describe(), exchange.content_type, exchange.text[:200]))

    def template(spec: Dict) -> dict:
        start_time = base + spec['offset']
        window = {'startTime': time.strftime('%H:%M:00', time.gmtime(start_time)), 'duration': 60, 'numberOfUes': spec['ues'],
                  'estimatedDataVolumePerUe': {'totalVolume': spec['volume']}, 'aggregateDownlinkBitRateLimit': '6 Mbps', 'aggregateUplinkBitRateLimit': '2 Mbps'}
        return {'externalReference': spec['reference'], 'bdtSpecification': {'windows': [window]}}

    def flow(number: int) -> dict:
        """the application flow of one instance: every instance has a flow of its own (the Media AF forbids an instance whose flow overlaps that of another one)"""
        return {'filterMethod': '5_TUPLE', 'mediaType': 'VIDEO', 'packetFilter': {'direction': 'BIDIRECTIONAL', 'sourceAddress': {'ipv4Addr': ue},
                'destinationAddress': {'ipv4Addr': DEST_ADDRESS}, 'sourcePort': UE_PORT_SRC + number, 'destinationPort': UE_PORT_DST, 'protocolNumber': 6}}

    counter = [0]

    def instance(template_id: str, window: dict, number: int, volume: int) -> dict:
        """a Dynamic Policy Instance of a template (number is only for the label: every instance gets the next session identifier and the next application flow of the run)"""
        counter[0] += 1
        number = counter[0]
        return {'sessionId': 'media-delivery-session-%d' % number, 'policyTemplateId': template_id, 'applicationFlowBindings': [{'componentReference': 'video', 'applicationFlowDescription': flow(number)}],
                'bdtSpecification': {'estimatedDataTransferVolume': {'totalVolume': volume}, 'windows': [{'timeWindow': window.get('timeWindow')}]}}

    def dp_path(*more: str) -> str:
        return '/provisioning-sessions/%s/dynamic-policies%s' % (state['session'], ''.join('/' + m for m in more))

    def new_pcf_policies(before: Dict[str, dict]) -> Dict[str, dict]:
        return {k: v for k, v in world.pcf_resources('bdt').items() if k not in before}

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('core', 'The 5G core is up: the PCF answers at its SBI and holds the PDU session of the UE, and it holds no Background Data Transfer policy yet',
              '5.5.1, 5.5.3.1 of TS 26.510')
    def step_core(run):
        info = world.pcf('the PCF answers at its SBI', 'GET', '/npcf-bdtpolicycontrol/v1/bdtpolicies/1')
        run.check('k.pcf', 'the PCF of the core answers at its SBI (an unknown BDT policy is a 404 ProblemDetails with the cause BDT_POLICY_NOT_FOUND)',
                  info.status == 404 and info.content_type == 'application/problem+json' and info.json().get('cause') == 'BDT_POLICY_NOT_FOUND', info.describe() + ' ' + info.text[:120])
        run.check('k.ue', 'the UE of the gNB test program has an IPv4 address of the PDU session in the core (%s)' % ue, bool(re.fullmatch(r'\d+\.\d+\.\d+\.\d+', ue)), ue)
        run.check('k.empty', 'the PCF holds no Background Data Transfer policy before the Provider provisions a template', not world.pcf_resources('bdt'), str(list(world.pcf_resources('bdt'))))

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('templates', 'The Provider provisions two Policy Templates with different numbers of UEs and volumes per UE; the Media AF passes the numbers of each window to the real PCF',
              '5.2.7.1, 5.2.7.2, 5.5.2, 8.7.3.1 of TS 26.510; clause 5.3.2 of TS 29.554', requires=['core'])
    def step_templates(run):
        created = cli('create a Provisioning Session with an ASP identifier', 'provisioning', 'create', world.m1_address, ORG, APP_ID, ASP_ID)
        run.equal('q.session', 'the Provider creates a Provisioning Session (the command line exits with 0)', 0, created.code)
        state['session'] = created.last.json().get('provisioningSessionId', '') if created.last.resp_body else ''
        exchanges = list(created.exchanges)
        policies: Dict[str, dict] = {}
        for spec in (LARGE, SMALL):
            before = world.pcf_resources('bdt')
            response = cli('create the Policy Template of ' + spec['name'], 'policy', 'create', world.m1_address, state['session'], write_json('template-%s.json' % spec['reference'], template(spec)))
            exchanges += response.exchanges
            body = response.last.json() if response.last.status == 201 else {}
            spec['id'] = body.get('policyTemplateId', '')
            run.check('q.%s.created' % spec['reference'], 'the Provider creates the Policy Template of %s with numberOfUes %d and estimatedDataVolumePerUe %d (201)' % (spec['name'], spec['ues'], spec['volume']),
                      response.last.status == 201 and bool(spec['id']), response.last.describe() + ' ' + response.last.text[:160])
            new = new_pcf_policies(before)
            policies[spec['reference']] = next(iter(new.values())) if len(new) == 1 else {}
            spec['pcf'] = next(iter(new), '')
            run.equal('q.%s.count' % spec['reference'], 'the PCF holds one new Background Data Transfer policy for the window of %s' % spec['name'], 1, len(new))
        for spec in (LARGE, SMALL):
            request = policies[spec['reference']].get('bdtReqData', {})
            run.check('q.pcf.ues.%s' % spec['reference'], 'the PCF holds numOfUes %d for the window of %s (the numberOfUes of the template)' % (spec['ues'], spec['name']), request.get('numOfUes') == spec['ues'], str(request))
            run.check('q.pcf.vol.%s' % spec['reference'], 'the PCF holds volPerUe with totalVolume %d for the window of %s (the estimatedDataVolumePerUe of the template)' % (spec['volume'], spec['name']),
                      request.get('volPerUe') == {'totalVolume': spec['volume']}, str(request))
            window = request.get('desTimeInt', {})
            start_time = base + spec['offset']
            run.check('q.pcf.window.%s' % spec['reference'], 'the policy of %s is for its own window (%s to %s)' % (spec['name'], iso(start_time), iso(start_time + 3600)),
                      window.get('startTime') == iso(start_time) and window.get('stopTime') == iso(start_time + 3600), str(window))
        product = {k: (v.get('bdtReqData', {}).get('numOfUes') or 0) * ((v.get('bdtReqData', {}).get('volPerUe') or {}).get('totalVolume') or 0) for k, v in policies.items()}
        run.check('q.pcf.product', 'the maximum aggregate volume of a window (numOfUes times volPerUe) at the PCF is %d for the first window and %d for the second: the two quotas differ and follow the templates'
                  % (LARGE['ues'] * LARGE['volume'], SMALL['ues'] * SMALL['volume']),
                  product == {LARGE['reference']: LARGE['ues'] * LARGE['volume'], SMALL['reference']: SMALL['ues'] * SMALL['volume']}, str(product))
        for spec in (LARGE, SMALL):
            validated = world.operator_state('the operator validates ' + spec['name'], state['session'], spec['id'], 'READY')
            run.equal('q.%s.ready' % spec['reference'], 'the operator moves the Policy Template of %s to READY (204)' % spec['name'], 204, validated.status)
        listed = world.m5_json('Service Access Information', 'GET', '/service-access-information/' + ORG)
        bindings = {b.get('policyTemplateId'): b for b in (listed.json().get('dynamicPolicyInvocationConfiguration', {}) if listed.status == 200 else {}).get('policyTemplateBindings', [])}
        for spec in (LARGE, SMALL):
            windows = bindings.get(spec['id'], {}).get('bdtWindows') or []
            start_time = base + spec['offset']
            run.check('q.sai.%s' % spec['reference'], 'the Service Access Information offers the window of %s (%s to %s)' % (spec['name'], iso(start_time), iso(start_time + 3600)),
                      len(windows) == 1 and windows[0].get('timeWindow') == {'startTime': iso(start_time), 'stopTime': iso(start_time + 3600)}, str(windows))
            spec['window'] = windows[0] if windows else {}
        conformance('the Policy Templates and the Service Access Information', exchanges + [listed], 'q.conformance')

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('admission', 'Dynamic Policy Instances are admitted for a window until its quota is used, and the next one is forbidden (403); the room of a destroyed instance is free again',
              '5.2.7.1, 5.3.3.2 and 5.3.3.5 of TS 26.510', requires=['templates'])
    def step_admission(run):
        pcf_before = world.pcf_resources('bdt')
        for spec in (LARGE, SMALL):
            made = []
            exchanges = []
            for number in range(1, spec['ues'] + 1):
                created = world.m5_json('instance %d of %s' % (number, spec['name']), 'POST', dp_path(), instance(spec['id'], spec['window'], number, spec['volume']))
                exchanges.append(created)
                made.append(created.json().get('dynamicPolicyId', '') if created.status == 201 else '')
            run.check('q.admit.%s' % spec['reference'], 'the window of %s admits %d instances, one for each UE of its quota, each created with 201 (Created)' % (spec['name'], spec['ues']),
                      all(made) and len(set(made)) == spec['ues'], str([e.describe() for e in exchanges]))
            spec['instances'] = made
            over = world.m5_json('one instance more than the quota of %s' % spec['name'], 'POST', dp_path(), instance(spec['id'], spec['window'], spec['ues'] + 1, spec['volume']), negative=True)
            problem('q.exceeded.%s' % spec['reference'], 'the instance beyond the quota of %s is forbidden: 403 (Forbidden) with an error message body (the quota for Background Data Transfers has been exceeded)' % spec['name'], over, 403)
        # the quotas are separate: the window of the first template is full and the window of the second one is full, and each refused request left no instance
        run.check('q.pcf.unchanged', 'the Media AF used the Background Data Transfer policies that the templates already have in the PCF: the instances created no new policy', not new_pcf_policies(pcf_before), str(list(world.pcf_resources('bdt'))))
        # the room of a destroyed instance is free again, for the first window
        destroyed = world.m5_json('destroy an instance of the first window', 'DELETE', dp_path(LARGE['instances'][0]))
        run.equal('q.release.destroy', 'destroying a Dynamic Policy Instance returns 204 (No Content)', 204, destroyed.status)
        again = world.m5_json('the room is free again', 'POST', dp_path(), instance(LARGE['id'], LARGE['window'], LARGE['ues'] + 2, LARGE['volume']))
        run.equal('q.release.create', 'the room of the destroyed instance is free again: the next instance of the first window is created (201)', 201, again.status)
        run.check('q.release.separate', 'the quota of the second window was not changed by the instances of the first: it is still full (403 for one more)',
                  world.m5_json('one more for the second window', 'POST', dp_path(), instance(SMALL['id'], SMALL['window'], 9, SMALL['volume']), negative=True).status == 403, '')
        # an observation: what the Media AF does with an estimate above estimatedDataVolumePerUe (the clause calls the volumes estimates)
        for dynamic in LARGE['instances'][1:] + [again.json().get('dynamicPolicyId', '') if again.status == 201 else ''] + SMALL['instances']:
            if dynamic:
                world.m5_json('destroy an instance', 'DELETE', dp_path(dynamic))
        greedy = world.m5_json('an instance that estimates more than the volume of a UE', 'POST', dp_path(), instance(LARGE['id'], LARGE['window'], 20, 3 * LARGE['volume']))
        run.note('q.volume', 'A client that estimates %d bytes for its window (the estimatedDataVolumePerUe of the template is %d, the product with numberOfUes %d is %d) was answered %d by the Media AF. The Media AF '
                             'admits by the number of UEs and the bit rates; the clause calls estimatedDataVolumePerUe an average volume and the product an estimate of the maximum, not a limit that an instance is '
                             'compared with.' % (3 * LARGE['volume'], LARGE['volume'], LARGE['ues'], LARGE['ues'] * LARGE['volume'], greedy.status))
        if greedy.status == 201:
            world.m5_json('destroy the instance', 'DELETE', dp_path(greedy.json().get('dynamicPolicyId', '')))
