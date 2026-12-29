# License: 5G-MAG Public License (v1.0)
# Author: Jordi J. Gimenez (5G-MAG)
# Copyright: (C) 2026 5G-MAG Association
"""Feature 11, the update of Dynamic Policy Instances and of Policy Templates, and what the Media AF gives the PCF, through the real PCF of an Open5GS core.

The stack is the one of feature 2: a real Open5GS core (NRF, SCP, UDR, UDM, AUSF, NSSF, BSF, PCF, SMF, UPF, AMF) with a gNB and a UE of the test program of Open5GS
that holds a registered UE with a PDU session, the Media AF with the Open5GS integration, the Provider (the m1-client command line) and a client at M5 (plain HTTP
requests). What the PCF holds is read at its own SBI. This feature is about what changes after the creation: a client at M5 replaces (PUT) and modifies (PATCH) a
Dynamic Policy Instance and the AF application session context at the PCF follows; an update that is refused, or that the PCF refuses, leaves the instance and the
context as they were; the Provider updates a Policy Template at M1 (PUT, PATCH), the template goes back to PENDING and cannot be instantiated until the operator
validates it again; an update of a template with a Background Data Transfer specification needs the PCF; and the content that the Media AF puts in the AF
application session context (PDU Set QoS, expedited transfer, L4S, QoS monitoring, slice and data network).
"""
import json
import os
import re
import time
import uuid
from typing import Dict

TITLE = 'Feature 11: update of Dynamic Policy Instances and Policy Templates (Provider, Media AF, real PCF of an Open5GS core)'
SPECIFICATIONS = {'TS 26.510': 'V19.2.0 (M1 Policy Templates, M5 Dynamic Policy and Service Access Information, 5GC policy control)',
                  'TS 26.512': 'V19.3.0 (references)', 'TS 29.554': 'V19.2.1 (Npcf_BDTPolicyControl)', 'TS 29.514': 'V19.8.0 (Npcf_PolicyAuthorization)',
                  'TS 29.571': 'V19.8.0 (ProblemDetails, PDU Set QoS parameters, OpenAPI)'}
NOT_PROVEN = [
    'The 5G core is the Open5GS core of the build tree with a simulated gNB and UE (the test program of Open5GS): radio quality of service, real user plane traffic, and the behaviour of a real UE or RAN are not proven. What the PCF does with a policy after it holds it (charging, enforcement at the UPF, the N2 signalling of a QoS flow) is the behaviour of Open5GS; it is read only where a sentence of a clause names it.',
    'The notification channel (MQTT, TS 26.510 clause 10.2) is not exercised: no broker is in the chain, so the notification of an update of a Dynamic Policy Instance and the BDT warning notifications are not proven.',
    'The enablement status that the PCF reports (l4SEnabled, qoSMonitoringEnabled, the QoS monitoring results) needs a notification from the PCF to the Media AF that the PCF of this core does not send for these cases, so the response properties that carry it are read as the Media AF gives them and not proven against the PCF.',
    'The refusal of a Policy Template that prefers L4S when the Media AS does not support ECN marking for L4S is a configuration of the Media AF (mediaAsSupportsL4s); it is shown by the mutation run of this feature, not by a step.',
    'The NEF alternative (Nnef_AFSessionWithQoS) and the Policy Template features that this PCF cannot evidence (the charging specification at the SMF, multiplexed media flows) are not exercised; uplink, data collection, CMMF, RTC and eMBMS are outside this feature.',
    'The operator validation of a Policy Template is an interface of this Media AF (maf.policyTemplateValidation: operator, 5gmag-rt-management); the specification names the operator and the state machine, not the interface.',
    'The Media Session Handler of the Android client is not run: the client at M5 is a plain HTTP client that builds the requests from the pinned OpenAPI files. M1, M5 and the management interface run over plain HTTP without OAuth 2.0 access tokens.',
]

ORG = 'org.example.policy-update'
APP_ID = 'conformance.policy-update'
ASP_ID = 'asp.example'
UE_PORT_SRC, UE_PORT_DST, DEST_ADDRESS = 50000, 443, '192.0.2.10'
PCF_QOS_REFERENCE = 'test-video'          # a QoS reference of the PCF configuration of vonr.yaml (QoS index 2, which the subscription has a PCC rule for)
UUID_FORM = re.compile(r'^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$')


def start(chain):
    """start what this feature needs: the core with a held UE, then the Media AF with the Open5GS integration and an Application Server that supports L4S"""
    import core5g
    import f11_support as sup
    problems = core5g.core_problems(chain.config)
    if problems:
        raise RuntimeError('the 5G core is not complete: ' + '; '.join(problems))
    chain.network()
    chain.core = core5g.Core(chain)
    chain.bdt_base = (int(time.time()) // 60) * 60 + 2 * 3600          # the start of the window of the first Background Data Transfer template, UTC
    bdt = sup.pcf_bdt_configuration(chain.bdt_base)
    if chain.config.pcf_edit is not None:          # a mutation check
        bdt = chain.config.pcf_edit(bdt)
    chain.core.start(bdt=bdt)
    chain.ue_address = chain.core.start_ue('ims')
    chain.start_af(servers=[('127.0.0.50', 17782)], integration=True, extra='policyTemplateValidation: operator\nmediaAsSupportsL4s: true')


def build(run, world):
    import f11_support as sup
    state: Dict[str, object] = {}
    chain = world.chain
    work = world.work
    base = chain.bdt_base
    ue = chain.ue_address
    contexts = sup.Contexts(world)
    JSON = {'Content-Type': 'application/json'}
    MERGE = 'application/merge-patch+json'

    # ---- requests and documents ---------------------------------------------------------------------------------------------------
    def cli(label, *arguments):
        return world.m1_cli(label, *arguments)

    def write_json(name: str, document) -> str:
        path = os.path.join(work, name)
        with open(path, 'w') as handle:
            json.dump(document, handle)
        return path

    def conformance(label: str, exchanges, key: str):
        found = [e for e in exchanges if e is not None]
        problems = world.conformance_problems(found)
        run.check(key, '%s: every request and response body conforms to the pinned OpenAPI files (%d exchanges)' % (label, len(found)), not problems, '; '.join(problems[:4]))

    def problem(key: str, label: str, exchange, status: int) -> bool:
        return run.check(key, label, sup.is_problem(exchange, status), '%s, %s, %s' % (exchange.describe(), exchange.content_type, exchange.text[:200]))

    def collection() -> str:
        return '/provisioning-sessions/%s/policy-templates' % state['session']

    def template_path(template_id: str) -> str:
        return '%s/%s' % (collection(), template_id)

    def dp_path(*more: str) -> str:
        return '/provisioning-sessions/%s/dynamic-policies%s' % (state['session'], ''.join('/' + m for m in more))

    def flow(port: int = UE_PORT_SRC, transport: str = None, media_type: str = 'VIDEO', direction: str = 'BIDIRECTIONAL') -> dict:
        description = {'filterMethod': '5_TUPLE', 'mediaType': media_type, 'packetFilter': {'direction': direction, 'sourceAddress': {'ipv4Addr': ue},
                       'destinationAddress': {'ipv4Addr': DEST_ADDRESS}, 'sourcePort': port, 'destinationPort': UE_PORT_DST, 'protocolNumber': 6}}
        if transport:
            description['mediaTransportParameters'] = {'transportProto': transport}
        if media_type is None:
            del description['mediaType']
        return description

    def binding(port: int = UE_PORT_SRC, dl: str = '4 Mbps', ul: str = '1 Mbps', transport: str = None, media_type: str = 'VIDEO', direction: str = 'BIDIRECTIONAL', **qos_more) -> dict:
        qos = {'downlinkBitRates': {'maximumRequestedBitRate': dl, 'minimumDesiredBitRate': '1 Mbps', 'minimumRequestedBitRate': '1 Mbps'},
               'uplinkBitRates': {'maximumRequestedBitRate': ul, 'minimumDesiredBitRate': '1 Mbps', 'minimumRequestedBitRate': '1 Mbps'}}
        qos.update(qos_more)
        return {'componentReference': 'video', 'applicationFlowDescription': flow(port, transport, media_type, direction), 'qosSpecification': qos}

    def instance(template_id: str, bindings=None, session: str = 'media-delivery-session-1', **more) -> dict:
        document = {'sessionId': session, 'policyTemplateId': template_id, 'applicationFlowBindings': bindings if bindings is not None else [binding()]}
        document.update(more)
        return document

    def qos_template(reference: str, qos_reference: str = PCF_QOS_REFERENCE, dl: str = '5 Mbps', ul: str = '2 Mbps', template_more=None, **component) -> dict:
        item = {'componentReference': 'video', 'qosReference': qos_reference, 'downlinkQosSpecification': {'maximumAuthorisedBitRate': dl},
                'uplinkQosSpecification': {'maximumAuthorisedBitRate': ul}}
        item.update(component)
        document = {'externalReference': reference, 'qoSSpecifications': [item]}
        document.update(template_more or {})
        return document

    def bdt_template(reference: str, start_time: int, number_of_ues: int = 1) -> dict:
        window = {'startTime': time.strftime('%H:%M:00', time.gmtime(start_time)), 'duration': 60, 'numberOfUes': number_of_ues,
                  'estimatedDataVolumePerUe': {'totalVolume': 1000000}, 'aggregateDownlinkBitRateLimit': '5 Mbps', 'aggregateUplinkBitRateLimit': '1 Mbps'}
        return {'externalReference': reference, 'bdtSpecification': {'windows': [window]}}

    def create_template(label: str, document, ready: bool = True):
        """the Provider creates a Policy Template through a request that this feature writes (raw M1), and the operator validates it; returns (identifier, exchange)"""
        exchange = world.m1_raw(label, 'POST', collection(), JSON, json.dumps(document).encode())
        identifier = sup.body_of(exchange).get('policyTemplateId', '') if exchange.status == 201 else ''
        if ready and identifier:
            world.operator_state('the operator validates %s' % label, state['session'], identifier, 'READY')
        return identifier, exchange

    def read_instance(identifier: str, label: str = 'retrieve the Dynamic Policy Instance'):
        return world.m5_json(label, 'GET', dp_path(identifier))

    def new_contexts(before: Dict[str, dict]) -> Dict[str, dict]:
        now = contexts.refresh()
        return {k: v for k, v in now.items() if k not in before}

    def find(port: int):
        """the context (and its media component) that has the flow of the UE at this source port: the instances of one Provisioning Session and one UE share one context"""
        for context in contexts.refresh().values():
            for item in sup.components(context):
                if sup.flow_in(item, port, ue, DEST_ADDRESS, UE_PORT_DST):
                    return context, item
        return {}, {}

    def make_instance(label: str, document: dict):
        """create a Dynamic Policy Instance; returns (identifier, exchange, the contexts that appeared at the PCF)"""
        before = dict(contexts.alive)
        created = world.m5_json(label, 'POST', dp_path(), document)
        identifier = sup.body_of(created).get('dynamicPolicyId', '') if created.status == 201 else ''
        return identifier, created, new_contexts(before)

    def drop_instance(identifier: str):
        if identifier:
            world.m5_json('destroy the Dynamic Policy Instance', 'DELETE', dp_path(identifier))
            time.sleep(0.3)
            contexts.refresh()

    def patient(function, *arguments, **keywords):
        """a request that may not be answered in the time of the HTTP client of the harness (30 s): the answer, or None"""
        try:
            return function(*arguments, **keywords)
        except OSError as error:
            run.note('no-answer', 'no answer to a request in time: %s' % error)
            return None

    def bdt_policies() -> Dict[str, dict]:
        return world.pcf_resources('bdt', 30, False)

    def bdt_trail(policies: Dict[str, dict]) -> str:
        """the BDT policies of the PCF as identifier and window"""
        return ', '.join('%s: %s' % (k, ((v.get('bdtReqData') or {}).get('desTimeInt') or {}).get('startTime')) for k, v in sorted(policies.items())) or 'none'

    def bdt_windows(policies: Dict[str, dict]) -> list:
        """the windows of the BDT policies of the PCF, without the identifiers of the resources"""
        return sorted((((v.get('bdtReqData') or {}).get('desTimeInt') or {}).get('startTime'), ((v.get('bdtReqData') or {}).get('desTimeInt') or {}).get('stopTime')) for v in policies.values())

    def sai_binding(template_id: str) -> dict:
        listed = world.m5_json('Service Access Information', 'GET', '/service-access-information/' + ORG)
        found = (listed.json().get('dynamicPolicyInvocationConfiguration', {}) if listed.status == 200 and listed.resp_body else {}).get('policyTemplateBindings', [])
        return next((b for b in found if b.get('policyTemplateId') == template_id), {})

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('core', 'The 5G core is up; the Provider creates the Provisioning Session and a QoS Policy Template; the operator validates it',
              '5.2.7.2, 5.2.7.3 and 5.5.1 of TS 26.510', requires=[])
    def step_core(run):
        info = world.pcf('the PCF answers at its SBI', 'GET', '/npcf-bdtpolicycontrol/v1/bdtpolicies/1')
        run.check('c.pcf', 'the PCF of the core answers at its SBI (an unknown BDT policy is a 404 ProblemDetails with the cause BDT_POLICY_NOT_FOUND)',
                  info.status == 404 and info.content_type == 'application/problem+json' and info.json().get('cause') == 'BDT_POLICY_NOT_FOUND', info.describe() + ' ' + info.text[:120])
        run.check('c.ue', 'the UE of the gNB test program has an IPv4 address of the PDU session in the core (%s)' % ue, bool(re.fullmatch(r'\d+\.\d+\.\d+\.\d+', ue)), ue)
        run.check('c.empty', 'the PCF holds no AF application session context and no BDT policy yet', not contexts.refresh() and not world.pcf_resources('bdt', 4), 'contexts: %s' % list(contexts.alive))
        created = cli('create a Provisioning Session with an ASP identifier', 'provisioning', 'create', world.m1_address, ORG, APP_ID, ASP_ID)
        run.equal('c.session', 'the Provider creates a Provisioning Session (the command line exits with 0)', 0, created.code)
        state['session'] = created.last.json().get('provisioningSessionId', '') if created.last.resp_body else ''
        file = write_json('qos-template.json', qos_template('hd-video'))
        response = cli('create the QoS Policy Template', 'policy', 'create', world.m1_address, state['session'], file)
        body = sup.body_of(response.last)
        state['qos'] = body.get('policyTemplateId', '')
        run.check('q.created', 'the Provider creates the Policy Template (the command line exits with 0, 201)', response.code == 0 and response.last.status == 201 and bool(state['qos']), response.last.describe())
        run.equal('q.pending', 'a newly created Policy Template is in the PENDING state', 'PENDING', body.get('state'))
        validated = world.operator_state('the operator validates the QoS Policy Template', state['session'], state['qos'], 'READY')
        run.equal('q.ready', 'the operator moves the Policy Template to READY (the management interface answers 204)', 204, validated.status)

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('baseline', 'A Dynamic Policy Instance is created for the UE: the PCF holds the AF application session context derived from its flow and its requested QoS',
              '5.3.3.2 and 5.5.3.1 of TS 26.510; clause 4.2.2 of TS 29.514', requires=['core'])
    def step_baseline(run):
        identifier, created, fresh = make_instance('create the Dynamic Policy Instance', instance(state['qos']))
        state['i1'] = identifier
        body = sup.body_of(created)
        state['i1_body'] = body
        run.equal('b.status', 'the creation of the Dynamic Policy Instance returns 201 (Created)', 201, created.status)
        run.check('b.enforce', 'the response is the current state of the instance, and qosEnforcement is true once the PCF accepted a policy that asks for QoS (the 5G System enforces it)',
                  bool(identifier) and body.get('policyTemplateId') == state['qos'] and body.get('qosEnforcement') is True, str(body)[:300])
        run.equal('b.ctx.count', 'the PCF holds one AF application session context for the instance', 1, len(fresh))
        state['ctx'] = next(iter(fresh), '')
        context = next(iter(fresh.values()), {})
        state['ctx1'] = context
        component = sup.first(sup.components(context), {})
        run.check('b.pcf.pdu', 'the context is for the PDU session of the UE (the PCF found the binding of %s through the BSF)' % ue, sup.request_data(context).get('ueIpv4') == ue, str(sup.request_data(context))[:200])
        run.check('b.pcf.flow', 'the media component of the context has the flow description that the Media AF derived from the application flow description of the instance (the 5-tuple)',
                  sup.flow_in(component, UE_PORT_SRC, ue, DEST_ADDRESS, UE_PORT_DST), str(sup.descriptions(component)))
        run.check('b.pcf.qos', 'the media component has the QoS reference of the Policy Template and the maximum requested bit rates of the instance (4 Mbps downlink, 1 Mbps uplink)',
                  component.get('qosReference') == PCF_QOS_REFERENCE and component.get('marBwDl') == '4 Mbps' and component.get('marBwUl') == '1 Mbps', str(component)[:300])
        run.equal('b.pcf.media-type', 'the media type of the application flow (VIDEO) is the media type of the media component', 'VIDEO', component.get('medType'))
        run.check('b.pcf.no-exp', 'the media component has no expTranInd: the Policy Template does not require the marking of the expedited transfer indication', 'expTranInd' not in component, str(component)[:300])
        conformance('the instance and the context as the PCF holds it', [created] + list(contexts.exchanges.values()), 'b.conformance')

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('instance-put', 'M5: a PUT replaces the Dynamic Policy Instance and the AF application session context at the PCF follows; the same PUT again changes nothing',
              '5.3.3.4 and 9.3.2 of TS 26.510; clause 4.2.3 of TS 29.514', requires=['baseline'])
    def step_put(run):
        before = contexts.refresh()
        replacement = instance(state['qos'], [binding(dl='3 Mbps', ul='2 Mbps')])
        put = world.m5_json('replace the instance (PUT)', 'PUT', dp_path(state['i1']), replacement)
        body = sup.body_of(put)
        run.equal('p.status', 'the PUT that names the identifier of the instance in the URL is accepted: 200 (OK)', 200, put.status)
        run.check('p.body', 'the response is a representation of the current state of the instance: the same identifier and session, the bit rates of the replacement (3 Mbps, 2 Mbps)',
                  body.get('dynamicPolicyId') == state['i1'] and body.get('sessionId') == 'media-delivery-session-1' and body.get('policyTemplateId') == state['qos']
                  and sup.first(body.get('applicationFlowBindings', []), {}).get('qosSpecification', {}).get('downlinkBitRates', {}).get('maximumRequestedBitRate') == '3 Mbps'
                  and sup.first(body.get('applicationFlowBindings', []), {}).get('qosSpecification', {}).get('uplinkBitRates', {}).get('maximumRequestedBitRate') == '2 Mbps', str(body)[:300])
        shown = read_instance(state['i1'])
        run.check('p.get', 'the replacement is what the client retrieves afterwards: the replacement representation is the body of the PUT', shown.status == 200 and sup.body_of(shown) == body, shown.describe() + ' ' + shown.text[:200])
        after = contexts.refresh()
        run.check('p.pcf.same', 'the PCF still holds the one context (the update changed it, it created no other)', list(after) == list(before) == [state['ctx']], 'before %s after %s' % (list(before), list(after)))
        component = sup.first(sup.components(after.get(state['ctx'], {})), {})
        run.check('p.pcf.qos', 'the media component in the context follows the update: marBwDl 3 Mbps and marBwUl 2 Mbps, with the QoS reference of the template',
                  component.get('marBwDl') == '3 Mbps' and component.get('marBwUl') == '2 Mbps' and component.get('qosReference') == PCF_QOS_REFERENCE, str(component)[:300])
        run.check('p.pcf.flow', 'the flow description in the context is still the 5-tuple of the application flow',
                  sup.flow_in(component, UE_PORT_SRC, ue, DEST_ADDRESS, UE_PORT_DST) and len(sup.components(after.get(state['ctx'], {}))) == 1, str(sup.descriptions(component)))
        state['i1_body'] = body
        again = world.m5_json('the same replacement again (PUT)', 'PUT', dp_path(state['i1']), replacement)
        run.check('p.same', 'a request that is acceptable but results in no change to the resource representation is answered 204 (No Content) with an empty body', again.status == 204 and not again.resp_body, again.describe() + ' ' + again.text[:100])
        run.check('p.same.pcf', 'the PCF context is as it was after the request that changed nothing', contexts.refresh() == after, 'contexts %s' % list(contexts.alive))
        post = world.m5_json('POST on the instance', 'POST', dp_path(state['i1']), replacement, negative=True)
        run.check('m.post-instance', 'a method that table 9.3.2-1 does not allow on an instance (POST) is refused with 405 (Method Not Allowed), and the Allow header names GET, PUT, PATCH and DELETE',
                  post.status == 405 and all(m in post.resp_headers.get('allow', '') for m in ('GET', 'PUT', 'PATCH', 'DELETE')), '%s %s' % (post.describe(), post.resp_headers.get('allow')))
        collection_put = world.m5_json('PUT on the collection', 'PUT', dp_path(), replacement, negative=True)
        run.check('m.put-collection', 'a method that table 9.3.2-1 does not allow on the collection (PUT) is refused with 405 (Method Not Allowed), and the Allow header names POST',
                  collection_put.status == 405 and 'POST' in collection_put.resp_headers.get('allow', ''), '%s %s' % (collection_put.describe(), collection_put.resp_headers.get('allow')))
        conformance('replace and retrieve', [put, shown] + list(contexts.exchanges.values()), 'p.conformance')

    @run.step('instance-patch', 'M5: a PATCH modifies the Dynamic Policy Instance and the AF application session context at the PCF follows',
              '5.3.3.4 of TS 26.510; clause 4.2.3 of TS 29.514', requires=['instance-put'])
    def step_patch(run):
        patch = {'applicationFlowBindings': [binding(dl='3 Mbps', ul='1 Mbps')]}
        # a merge patch is partial by nature, and the body schema of the PATCH operation in the OpenAPI file (DynamicPolicy, with required properties) cannot take a partial body: the
        # request is sent as one that is not validated against it (only the answer is), and the difference is listed as an observation
        modified = world.m5_json('modify the instance (PATCH, merge patch)', 'PATCH', dp_path(state['i1']), patch, negative=True, content_type=MERGE)
        run.note('merge-patch-schema', 'the request body of the PATCH operation in the OpenAPI file of the Dynamic Policy API is the DynamicPolicy schema, whose required properties (sessionId, policyTemplateId, applicationFlowBindings) a merge patch that names only the changed members does not have; the checks validate the answer, not that request')
        body = sup.body_of(modified)
        run.equal('h.status', 'a PATCH that names the identifier of the instance in the URL is accepted: 200 (OK) with the current state of the resource', 200, modified.status)
        run.check('h.body', 'the modified property is changed (uplink 1 Mbps) and the properties that the patch does not name are as they were (the identifier, the session, the template, the downlink 3 Mbps)',
                  body.get('dynamicPolicyId') == state['i1'] and body.get('sessionId') == 'media-delivery-session-1' and body.get('policyTemplateId') == state['qos']
                  and sup.first(body.get('applicationFlowBindings', []), {}).get('qosSpecification', {}).get('uplinkBitRates', {}).get('maximumRequestedBitRate') == '1 Mbps'
                  and sup.first(body.get('applicationFlowBindings', []), {}).get('qosSpecification', {}).get('downlinkBitRates', {}).get('maximumRequestedBitRate') == '3 Mbps', str(body)[:300])
        after = contexts.refresh()
        component = sup.first(sup.components(after.get(state['ctx'], {})), {})
        run.check('h.pcf', 'the media component in the context follows the modification: marBwUl 1 Mbps, marBwDl still 3 Mbps, in the same context',
                  list(after) == [state['ctx']] and component.get('marBwUl') == '1 Mbps' and component.get('marBwDl') == '3 Mbps', str(component)[:300])
        state['i1_body'] = body
        wrong_type = world.m5_json('PATCH with another media type', 'PATCH', dp_path(state['i1']), patch, negative=True, content_type='text/plain')
        problem('h.media-type', 'a PATCH body of a media type that the Media AF does not accept (text/plain) is refused with 415 (Unsupported Media Type) and an error message body', wrong_type, 415)
        pointer = [{'op': 'replace', 'path': '/applicationFlowBindings/0/qosSpecification/downlinkBitRates/maximumRequestedBitRate', 'value': '4 Mbps'}]
        by_pointer = world.m5_json('modify the instance (PATCH, JSON Patch)', 'PATCH', dp_path(state['i1']), pointer, content_type='application/json-patch+json')
        component2 = sup.first(sup.components(contexts.refresh().get(state['ctx'], {})), {})
        run.note('json-patch', 'a PATCH with a JSON Patch document (application/json-patch+json) on the instance was answered %d; the media component then had marBwDl %s. The clause names the PATCH method and no patch media type.'
                 % (by_pointer.status, component2.get('marBwDl')))
        if by_pointer.status == 200:
            state['i1_body'] = sup.body_of(by_pointer)
        conformance('modify', [modified] + list(contexts.exchanges.values()), 'h.conformance')

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('second-instance', 'A second instance with two application flow bindings joins the session: every binding is its own media component; an update that removes a binding removes its media component',
              '5.3.3.2, 5.3.3.4 and 5.5.3.1 of TS 26.510; clause 4.2.3 of TS 29.514', requires=['instance-patch'])
    def step_second(run):
        before = contexts.refresh()
        i1_before = sup.body_of(read_instance(state['i1']))
        two = instance(state['qos'], [binding(port=50001), binding(port=50002, media_type='AUDIO'), binding(port=50003, media_type=None)])
        identifier, created, fresh = make_instance('create a second instance with two bindings', two)
        state['i2'] = identifier
        run.check('s.status', 'a second Dynamic Policy Instance for the same media delivery session is created (201) with an identifier of its own', created.status == 201 and bool(identifier) and identifier != state['i1'], created.describe() + ' ' + created.text[:200])
        after = contexts.refresh()
        context = after.get(state['ctx'], {})
        run.check('s.one-context', 'the instances of one Provisioning Session for the same UE share the one AF application session context at the PCF (no second context)', list(after) == [state['ctx']] and not fresh, 'contexts %s' % list(after))
        parts = sup.components(context)
        run.equal('s.components', 'the context holds four media components: the one of the first instance and one for each of the three application flow bindings of the second', 4, len(parts))
        run.check('s.flows', 'each binding of the second instance has its own media component with the 5-tuple of its own flow (ports 50001, 50002 and 50003)',
                  all(sum(1 for c in parts if sup.flow_in(c, port, ue, DEST_ADDRESS, UE_PORT_DST)) == 1 for port in (50001, 50002, 50003)), str([sup.descriptions(c) for c in parts]))
        types = {port: next((c.get('medType') for c in parts if sup.flow_in(c, port, ue, DEST_ADDRESS, UE_PORT_DST)), None) for port in (50001, 50002, 50003)}
        run.check('s.media-type', 'the media type of an application flow is the media type of its media component (AUDIO for the flow that says audio), and video when the flow has none',
                  types == {50001: 'VIDEO', 50002: 'AUDIO', 50003: 'VIDEO'}, str(types))
        run.check('s.first-unchanged', 'the first instance and its media component are as they were', sup.body_of(read_instance(state['i1'])) == i1_before and
                  any(sup.flow_in(c, UE_PORT_SRC, ue, DEST_ADDRESS, UE_PORT_DST) and c.get('marBwUl') == '1 Mbps' for c in parts), str(i1_before)[:200])
        numbers_before = sup.component_numbers(context)
        one = instance(state['qos'], [binding(port=50001)])
        removed = world.m5_json('replace the second instance with one binding (PUT)', 'PUT', dp_path(identifier), one)
        run.equal('s.remove.status', 'a PUT that leaves out two of the three bindings is accepted: 200 (OK)', 200, removed.status)
        after_remove = contexts.refresh().get(state['ctx'], {})
        parts = sup.components(after_remove)
        run.check('s.remove.pcf', 'the media components of the bindings that were left out are gone from the context, the other two stay (the update follows at the PCF)',
                  len(parts) == 2 and not any(sup.flow_in(c, 50002, ue, DEST_ADDRESS, UE_PORT_DST) or sup.flow_in(c, 50003, ue, DEST_ADDRESS, UE_PORT_DST) for c in parts) and any(sup.flow_in(c, 50001, ue, DEST_ADDRESS, UE_PORT_DST) for c in parts)
                  and any(sup.flow_in(c, UE_PORT_SRC, ue, DEST_ADDRESS, UE_PORT_DST) for c in parts), 'numbers before %s, after %s, flows %s' % (numbers_before, sup.component_numbers(after_remove), [sup.descriptions(c) for c in parts]))
        state['i2_body'] = sup.body_of(removed)
        conformance('the second instance', [created, removed] + list(contexts.exchanges.values()), 's.conformance')

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('instance-refused', 'M5: an update that is not acceptable, or forbidden, or aimed at a read-only property, is refused and leaves the instance and the PCF context as they were',
              '5.3.3.4, 7.1.7 and 9.3.3.1 of TS 26.510', requires=['second-instance'])
    def step_refused(run):
        i1_before = sup.body_of(read_instance(state['i1']))
        ctx_before = contexts.refresh()
        good = instance(state['qos'], [binding(dl='3 Mbps', ul='1 Mbps')])

        def attempt(key, label, method, document, status, path=None, content_type='application/json'):
            exchange = world.m5_json(label, method, path or dp_path(state['i1']), document, negative=True, content_type=content_type)
            problem(key, label, exchange, status)
            return exchange
        attempt('r.ro-session', 'a PUT that changes the sessionId (read-only on update) is rejected with 403 (Forbidden) and an error message body', 'PUT', sup.mutated(good, 'sessionId', value='another-session'), 403)
        attempt('r.ro-id', 'a PATCH that changes the dynamicPolicyId (read-only) is rejected with 403 (Forbidden) and an error message body', 'PATCH', {'dynamicPolicyId': 'another-identifier'}, 403, content_type=MERGE)
        attempt('r.ro-enforcement', 'a PATCH that changes qosEnforcement (read-only, populated by the Media AF) is rejected with 403 (Forbidden) and an error message body', 'PATCH', {'qosEnforcement': False}, 403, content_type=MERGE)
        attempt('r.empty', 'a replacement whose applicationFlowBindings array has no member (it shall contain at least one) is not acceptable: 400 (Bad Request) and an error message body', 'PUT', sup.mutated(good, 'applicationFlowBindings', value=[]), 400)
        attempt('r.component', 'a replacement whose componentReference names no component of the Policy Template is not acceptable: 400 (Bad Request) and an error message body',
                'PUT', sup.mutated(good, 'applicationFlowBindings', 0, 'componentReference', value='audio'), 400)
        attempt('r.no-flow', 'a replacement whose binding has no applicationFlowDescription is not acceptable: 400 (Bad Request) and an error message body',
                'PUT', sup.mutated(good, 'applicationFlowBindings', 0, 'applicationFlowDescription', delete=True), 400)
        attempt('r.above', 'a replacement that asks for a maximum bit rate above what the Policy Template authorises (9 Mbps against 5 Mbps) is forbidden: 403 (Forbidden) and an error message body',
                'PUT', sup.mutated(good, 'applicationFlowBindings', 0, 'qosSpecification', 'downlinkBitRates', 'maximumRequestedBitRate', value='9 Mbps'), 403)
        attempt('r.overlap-put', 'a replacement whose application flow overlaps the flow of another instance (port 50001, held by the second instance) is forbidden: 403 (Forbidden) and an error message body',
                'PUT', instance(state['qos'], [binding(port=50001)]), 403)
        attempt('r.above-ul', 'a replacement that asks for an uplink maximum bit rate above what the Policy Template authorises (3 Mbps against 2 Mbps) is forbidden: 403 (Forbidden) and an error message body',
                'PUT', sup.mutated(good, 'applicationFlowBindings', 0, 'qosSpecification', 'uplinkBitRates', 'maximumRequestedBitRate', value='3 Mbps'), 403)
        attempt('r.no-component', 'a binding without componentReference (required in every application flow binding) is not acceptable: 400 (Bad Request) and an error message body',
                'PUT', sup.mutated(good, 'applicationFlowBindings', 0, 'componentReference', delete=True), 400)
        attempt('r.filter-method', 'a filterMethod that is not one of the SDF methods is not acceptable: 400 (Bad Request) and an error message body',
                'PUT', sup.mutated(good, 'applicationFlowBindings', 0, 'applicationFlowDescription', 'filterMethod', value='NO_SUCH_METHOD'), 400)
        attempt('r.both-flow', 'an application flow description with both a packetFilter and a domainName (exactly one shall be populated) is not acceptable: 400 (Bad Request) and an error message body',
                'PUT', sup.mutated(good, 'applicationFlowBindings', 0, 'applicationFlowDescription', 'domainName', value='as.example.com'), 400)
        attempt('r.neither-flow', 'an application flow description with neither a packetFilter nor a domainName is not acceptable: 400 (Bad Request) and an error message body',
                'PUT', sup.mutated(good, 'applicationFlowBindings', 0, 'applicationFlowDescription', 'packetFilter', delete=True), 400)
        for key, member, text in (('r.no-direction', 'direction', 'direction'), ('r.no-sport', 'sourcePort', 'source port (required for TCP)'),
                                  ('r.no-dport', 'destinationPort', 'destination port (required for TCP)'), ('r.no-proto', 'protocolNumber', 'protocol number (required for a 5_TUPLE filter)'),
                                  ('r.no-source', 'sourceAddress', 'source address')):
            attempt(key, 'a packet filter without its %s is not acceptable: 400 (Bad Request) and an error message body' % text,
                    'PUT', sup.mutated(good, 'applicationFlowBindings', 0, 'applicationFlowDescription', 'packetFilter', member, delete=True), 400)
        attempt('r.unknown-template', 'a replacement that names a Policy Template that does not exist is not acceptable: 400 (Bad Request) and an error message body', 'PUT', sup.mutated(good, 'policyTemplateId', value='no-such-template'), 400)
        attempt('r.unknown', 'a PUT on a Dynamic Policy Instance that does not exist is answered 404 (Not Found) with an error message body', 'PUT', good, 404, path=dp_path('00000000-0000-4000-8000-000000000000'))
        attempt('r.media-type', 'a PUT body of another media type than application/json is refused with 415 (Unsupported Media Type) and an error message body', 'PUT', good, 415, content_type='text/plain')
        attempt('r.overlap-post', 'a new instance whose application flow overlaps the flow of an instance that exists is forbidden: 403 (Forbidden) and an error message body',
                'POST', instance(state['qos'], [binding(port=50001)], session='media-delivery-session-3'), 403, path=dp_path())
        i1_after = sup.body_of(read_instance(state['i1']))
        run.check('r.unchanged', 'every refused update left the Dynamic Policy Instance in the state immediately prior to the update operation (the retrieved instance is as it was)', i1_after == i1_before and bool(i1_after), 'before %s after %s' % (str(i1_before)[:200], str(i1_after)[:200]))
        run.check('r.pcf.unchanged', 'every refused update left the AF application session context at the PCF as it was', contexts.refresh() == ctx_before, 'contexts %s' % list(contexts.alive))

    @run.step('pcf-refuses', 'M5: an update that the PCF refuses is answered 500 and leaves the instance and the PCF context as they were; the instance can be updated afterwards',
              '5.3.3.4 of TS 26.510; clause 4.2.3 of TS 29.514', requires=['baseline'])
    def step_pcf_refuses(run):
        identifier, created = create_template('the template with a QoS reference that the PCF does not have', qos_template('unknown-qos', 'no-such-qos-reference'))
        state['unknown_qos'] = identifier
        run.check('x.template', 'the Policy Template with the QoS reference that the PCF does not know is created and validated (the Media AF cannot know the references of the PCF)', created.status == 201 and bool(identifier), created.describe())
        i1_before = sup.body_of(read_instance(state['i1']))
        ctx_before = contexts.refresh()
        refused = world.m5_json('replace the instance with one whose template the PCF refuses', 'PUT', dp_path(state['i1']), instance(identifier, [binding(dl='3 Mbps', ul='1 Mbps')]), negative=True)
        problem('x.status', 'the request is acceptable but the PCF refuses the update of the AF application session context: the update fails with 500 (Internal Server Error) and an error message body', refused, 500)
        run.check('x.unchanged', 'the Dynamic Policy Instance remained in the state immediately prior to the update operation (it still names the first template)',
                  sup.body_of(read_instance(state['i1'])) == i1_before and i1_before.get('policyTemplateId') == state['qos'], str(i1_before)[:200])
        run.check('x.pcf.unchanged', 'the AF application session context at the PCF is as it was (what the PCF refused is not in it)', contexts.refresh() == ctx_before, 'contexts %s' % list(contexts.alive))
        later = world.m5_json('a valid update afterwards', 'PUT', dp_path(state['i1']), instance(state['qos'], [binding(dl='2 Mbps', ul='1 Mbps')]))
        run.check('x.recovers', 'the instance is not stuck: a valid update afterwards is accepted (200 or 204)', later.status in (200, 204), later.describe() + ' ' + later.text[:200])
        world.m1_raw('destroy the template', 'DELETE', template_path(identifier) if identifier else collection() + '/none')

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('template-update', 'M1: the Provider updates a Policy Template; its state goes back to PENDING, it cannot be instantiated until the operator validates it again; its state cannot be changed',
              '5.2.7.2, 5.2.7.4 and 5.2.7.5 of TS 26.510', requires=['baseline'])
    def step_template_update(run):
        shown = cli('show the Policy Template', 'policy', 'show', world.m1_address, state['session'], state['qos'])
        run.check('t.ready', 'the Policy Template is READY before the update (the Provider reads it back at M1)', shown.code == 0 and 'READY' in shown.out, shown.out.strip()[:200])
        changed = qos_template('hd-video', dl='6 Mbps')
        updated = cli('update the Policy Template (PUT)', 'policy', 'update', world.m1_address, state['session'], state['qos'], write_json('qos-template-update.json', changed))
        exchange = updated.last
        body = sup.body_of(exchange)
        run.check('t.update.exit', 'the Provider updates the Policy Template (the command line exits with 0)', updated.code == 0 and 'updated successfully' in updated.out, '%s %s' % (updated.code, updated.out.strip()[:200]))
        run.check('t.update.status', 'an update that changes the Policy Template is answered 200 (OK) with a representation of the updated resource', exchange.method == 'PUT' and exchange.status == 200 and body.get('policyTemplateId') == state['qos'], exchange.describe() + ' ' + exchange.text[:200])
        run.check('t.update.body', 'the representation has the property that the update changed (6 Mbps downlink)',
                  sup.first(body.get('qoSSpecifications', []), {}).get('downlinkQosSpecification', {}).get('maximumAuthorisedBitRate') == '6 Mbps', str(body)[:300])
        run.equal('t.update.pending', 'the update changed the state of the Policy Template back to PENDING', 'PENDING', body.get('state'))
        again = cli('show the Policy Template after the update', 'policy', 'show', world.m1_address, state['session'], state['qos'])
        got = sup.body_of(again.last)
        run.check('t.get', 'the Provider retrieves the Policy Template (the command line exits with 0): 200 (OK) with the updated representation, state PENDING',
                  again.code == 0 and again.last.status == 200 and got.get('state') == 'PENDING' and got.get('externalReference') == 'hd-video', '%s %s' % (again.last.describe(), again.out.strip()[:200]))
        # the update made the template unusable for new and ongoing sessions
        before_ctx = contexts.refresh()
        i1_before = sup.body_of(read_instance(state['i1']))
        refused = world.m5_json('instantiate the Policy Template that is PENDING', 'POST', dp_path(), instance(state['qos'], [binding(port=50011)], session='media-delivery-session-4'), negative=True)
        problem('t.instantiate', 'an attempt to instantiate the Policy Template, which is PENDING after the update, fails: 403 (Forbidden) and an error message body', refused, 403)
        replace = world.m5_json('update an instance of the Policy Template that is PENDING', 'PUT', dp_path(state['i1']), instance(state['qos'], [binding(dl='4 Mbps', ul='1 Mbps')]), negative=True)
        problem('t.instance-update', 'an update of the Dynamic Policy Instance that names the Policy Template, which is PENDING after the update, is forbidden: 403 (Forbidden) and an error message body', replace, 403)
        run.check('t.instance-kept', 'the refused request left the instance and the PCF context as they were',
                  sup.body_of(read_instance(state['i1'])) == i1_before and contexts.refresh() == before_ctx, str(contexts.alive.keys()))
        run.note('ongoing', 'the Dynamic Policy Instance that was in force when the Policy Template was updated kept its AF application session context at the PCF (the clause says that the update makes the template temporarily unusable by ongoing media delivery sessions and names no change of the context)')
        # no change: 204
        same = cli('update with the same representation', 'policy', 'update', world.m1_address, state['session'], state['qos'], write_json('qos-template-update.json', changed))
        run.check('t.same', 'an update that results in no change to the representation is answered 204 (No Content) with an empty body, and the template stays PENDING',
                  same.code == 0 and same.last.status == 204 and not same.last.resp_body and sup.body_of(world.m1_raw('retrieve', 'GET', template_path(state['qos']))).get('state') == 'PENDING', same.last.describe())
        # read-only properties
        current = sup.body_of(world.m1_raw('retrieve the Policy Template', 'GET', template_path(state['qos'])))
        replacement = sup.without(current, 'policyTemplateId', 'state', 'stateReason')

        def refuse(key, label, method, document, headers):
            exchange = world.m1_raw(label, method, template_path(state['qos']), headers, json.dumps(document).encode(), negative=True)
            problem(key, label, exchange, 403)
        refuse('t.ro-state', 'a PUT that changes the state (READY while PENDING) is rejected with 403 (Forbidden) and an error message body', 'PUT', dict(replacement, state='READY'), JSON)
        refuse('t.ro-id', 'a PUT that changes the policyTemplateId is rejected with 403 (Forbidden) and an error message body', 'PUT', dict(replacement, policyTemplateId=str(uuid.uuid4())), JSON)
        refuse('t.ro-reason', 'a PATCH that changes the stateReason is rejected with 403 (Forbidden) and an error message body', 'PATCH', {'stateReason': {'title': 'set by the Provider'}}, {'Content-Type': MERGE})
        refuse('t.ro-patch', 'a PATCH that changes the state is rejected with 403 (Forbidden) and an error message body', 'PATCH', {'state': 'READY'}, {'Content-Type': MERGE})
        after_refusals = sup.body_of(world.m1_raw('retrieve the Policy Template', 'GET', template_path(state['qos'])))
        run.check('t.ro-kept', 'the refused requests changed nothing: the Policy Template is as it was, in the PENDING state', after_refusals == current and current.get('state') == 'PENDING', str(after_refusals)[:200])
        # a PATCH changes a property
        renamed = world.m1_raw('modify the Policy Template (PATCH)', 'PATCH', template_path(state['qos']), {'Content-Type': MERGE}, json.dumps({'externalReference': 'hd-video-renamed'}).encode())
        renamed_body = sup.body_of(renamed)
        run.check('t.patch', 'a PATCH that changes the externalReference (any property except state may be updated) is answered 200 (OK) with the updated representation; the template is PENDING',
                  renamed.status == 200 and renamed_body.get('externalReference') == 'hd-video-renamed' and renamed_body.get('state') == 'PENDING', renamed.describe() + ' ' + renamed.text[:200])
        # the operator validates again
        validated = world.operator_state('the operator validates the updated Policy Template', state['session'], state['qos'], 'READY')
        ready = cli('show the Policy Template', 'policy', 'show', world.m1_address, state['session'], state['qos'])
        run.check('t.revalidated', 'the updated Policy Template, in PENDING with all mandatory properties present, is eligible for revalidation: the operator moves it to READY',
                  validated.status == 204 and sup.body_of(ready.last).get('state') == 'READY', '%s %s' % (validated.describe(), ready.out.strip()[:100]))
        usable = world.m5_json('update the instance after the revalidation', 'PUT', dp_path(state['i1']), instance(state['qos'], [binding(dl='4 Mbps', ul='1 Mbps')]))
        run.check('t.usable', 'the Policy Template can be instantiated again: the update of the instance is accepted (200) and the context at the PCF follows (marBwDl 4 Mbps)',
                  usable.status == 200 and sup.first(sup.components(contexts.refresh().get(state['ctx'], {})), {}).get('marBwDl') == '4 Mbps', usable.describe() + ' ' + usable.text[:200])
        conformance('the update of the Policy Template', updated.exchanges + again.exchanges, 't.conformance')

    @run.step('template-validation', 'M1: a Policy Template that breaks the table of its type is refused with 400 and an error message body',
              '5.2.7.3, 7.3.3.4, 7.3.3.7 and 8.7.3.1 of TS 26.510', requires=['core'])
    def step_validation(run):
        def attempt(key, label, document):
            exchange = world.m1_raw(label, 'POST', collection(), JSON, json.dumps(document).encode(), negative=True)
            problem(key, label, exchange, 400)
        good = qos_template('broken')
        attempt('v.none', 'a Policy Template without any of qoSSpecifications, chargingSpecification, bdtPolicyId and bdtSpecification is not acceptable: 400', {'externalReference': 'empty'})
        attempt('v.empty', 'a Policy Template with an empty qoSSpecifications array is not acceptable: 400', dict(good, qoSSpecifications=[]))
        attempt('v.no-component', 'a PolicyConstraints object without componentReference is not acceptable: 400', sup.mutated(good, 'qoSSpecifications', 0, 'componentReference', delete=True))
        twice = json.loads(json.dumps(good))
        twice['qoSSpecifications'].append(dict(twice['qoSSpecifications'][0]))
        attempt('v.unique', 'two PolicyConstraints objects with the same componentReference (it has to be unique in the array) are not acceptable: 400', twice)
        attempt('v.nothing', 'a PolicyConstraints object with none of qosReference, downlinkQosSpecification and uplinkQosSpecification is not acceptable: 400',
                {'externalReference': 'nothing', 'qoSSpecifications': [{'componentReference': 'video'}]})
        attempt('v.ues-empty', 'a chargingSpecification whose permittedUes has no member is not acceptable: 400', {'externalReference': 'ues', 'chargingSpecification': {'permittedUes': []}})
        attempt('v.ues-gpsi', 'a chargingSpecification whose permittedUes member is not a GPSI (a number, not a string) is not acceptable: 400', {'externalReference': 'ues', 'chargingSpecification': {'permittedUes': [41790000001]}})
        valid = world.m1_raw('a chargingSpecification with a GPSI', 'POST', collection(), JSON, json.dumps({'externalReference': 'ues-ok', 'chargingSpecification': {'permittedUes': ['msisdn-41790000001']}}).encode())
        run.check('v.ues-ok', 'a chargingSpecification whose permittedUes has a member that is a GPSI is accepted (201)', valid.status == 201, valid.describe() + ' ' + valid.text[:200])
        if valid.status == 201:
            world.m1_raw('destroy the template', 'DELETE', template_path(sup.body_of(valid).get('policyTemplateId', 'none')))

    @run.step('template-states', 'M1: a Policy Template is destroyed in any state; an update takes a SUSPENDED Policy Template back to PENDING; every create gets a new identifier',
              '5.2.7.2, 5.2.7.3, 5.2.7.5 and 5.2.7.6 of TS 26.510', requires=['core'])
    def step_states(run):
        made = {}
        for name in ('pending', 'ready', 'suspended', 'invalid', 'resumed'):
            made[name], exchange = create_template('create the Policy Template for the state %s' % name, qos_template('state-' + name), ready=False)
            run.check('z.created.' + name, 'the Policy Template for the state %s is created (201)' % name, exchange.status == 201 and bool(made[name]), exchange.describe())
        run.check('z.uuid', 'every create of a Policy Template gets a new identifier: the five identifiers are distinct UUIDs', len(set(made.values())) == 5 and all(UUID_FORM.match(v or '') for v in made.values()), str(made))
        for name, wanted in (('ready', 'READY'), ('suspended', 'READY'), ('resumed', 'READY'), ('invalid', 'INVALID')):
            world.operator_state('the operator sets %s' % wanted, state['session'], made[name], wanted)
        world.operator_state('the operator suspends the Policy Template', state['session'], made['suspended'], 'SUSPENDED')
        world.operator_state('the operator suspends the Policy Template', state['session'], made['resumed'], 'SUSPENDED')
        reached = {}
        for name in made:
            reached[name] = sup.body_of(world.m1_raw('retrieve the Policy Template', 'GET', template_path(made[name]))).get('state')
        run.check('z.states', 'the Policy Templates are in the states PENDING, READY, SUSPENDED, INVALID and SUSPENDED', reached == {'pending': 'PENDING', 'ready': 'READY', 'suspended': 'SUSPENDED', 'invalid': 'INVALID', 'resumed': 'SUSPENDED'}, str(reached))
        file = write_json('state-update.json', qos_template('state-resumed', dl='4 Mbps'))
        updated = cli('update the SUSPENDED Policy Template', 'policy', 'update', world.m1_address, state['session'], made['resumed'], file)
        run.check('z.resumed', 'an update of any property of a SUSPENDED Policy Template changes its state back to PENDING, for a new validation',
                  updated.code == 0 and sup.body_of(updated.last).get('state') == 'PENDING', '%s %s' % (updated.last.describe(), updated.last.text[:200]))
        for name in ('pending', 'ready', 'suspended', 'invalid', 'resumed'):
            deleted = cli('destroy the Policy Template (state %s)' % name, 'policy', 'delete', world.m1_address, state['session'], made[name])
            run.check('z.destroy.' + name, 'a Policy Template that is %s is destroyed: the Provider exits with 0 and the answer is 204 (No Content) with an empty body' % (reached[name] if name != 'resumed' else 'PENDING (updated)'),
                      deleted.code == 0 and deleted.last.status == 204 and not deleted.last.resp_body, deleted.last.describe())
        gone = world.m1_raw('retrieve a destroyed Policy Template', 'GET', template_path(made['ready']), negative=True)
        run.check('z.gone', 'a later operation on a destroyed Policy Template gets 410 (Gone) or else 404 (Not Found) with an error message body', gone.status in (404, 410) and gone.content_type == 'application/problem+json', gone.describe())

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('bdt-update', 'M1: the update of a Policy Template with a BDT specification needs the PCF: a window it accepts is updated, a window it refuses leaves the template as it was',
              '5.2.7.5, 5.5.2 of TS 26.510; clauses 4.2.2 and 5.3.2 of TS 29.554', requires=['core'])
    def step_bdt(run):
        before = bdt_policies()
        file = write_json('bdt-first.json', bdt_template('bdt-update', base))
        created = cli('create the BDT Policy Template', 'policy', 'create', world.m1_address, state['session'], file)
        state['bdt'] = sup.body_of(created.last).get('policyTemplateId', '')
        run.check('u.created', 'the Provider creates the BDT Policy Template (201) and the PCF holds one policy for the window', created.code == 0 and created.last.status == 201 and len(bdt_policies()) == len(before) + 1, created.last.describe())
        first_policies = {k: v for k, v in bdt_policies().items() if k not in before}
        world.operator_state('the operator validates the BDT template', state['session'], state['bdt'], 'READY')
        # an update to another window that the PCF accepts
        start_two = base + 5400
        updated = cli('update the BDT Policy Template to a window the PCF accepts', 'policy', 'update', world.m1_address, state['session'], state['bdt'], write_json('bdt-second.json', bdt_template('bdt-update', start_two)))
        body = sup.body_of(updated.last)
        run.check('u.status', 'an update of the window that the PCF accepts is answered 200 (OK) with the updated representation: the window of the update, state PENDING',
                  updated.code == 0 and updated.last.status == 200 and body.get('state') == 'PENDING' and sup.first(body.get('bdtSpecification', {}).get('windows', []), {}).get('startTime', '').startswith(time.strftime('%H:%M', time.gmtime(start_two))),
                  updated.last.describe() + ' ' + updated.last.text[:300])
        now = bdt_policies()
        added = {k: v for k, v in now.items() if k not in before and k not in first_policies}
        policy = sup.first(list(added.values()), {})
        window = (policy.get('bdtReqData') or {}).get('desTimeInt', {})
        run.check('u.pcf', 'the PCF holds a Background Data Transfer policy for the window of the update (%s to %s): the windows of the specification give the occurrences from which the Media AF creates the policies' % (sup.iso(start_two), sup.iso(start_two + 3600)),
                  len(added) == 1 and window.get('startTime') == sup.iso(start_two) and window.get('stopTime') == sup.iso(start_two + 3600), str(window))
        world.operator_state('the operator validates the updated BDT template', state['session'], state['bdt'], 'READY')
        binding_after = sai_binding(state['bdt'])
        run.check('u.sai', 'the Service Access Information offers the window of the updated specification (the window held in the Policy Template is the one of its bdtSpecification)',
                  [w.get('timeWindow') for w in binding_after.get('bdtWindows', [])] == [{'startTime': sup.iso(start_two), 'stopTime': sup.iso(start_two + 3600)}], str(binding_after)[:300])
        # an update to a window that the PCF refuses
        template_before = world.m1_raw('retrieve the BDT Policy Template', 'GET', template_path(state['bdt']))
        policies_before = bdt_policies()
        outside = bdt_template('bdt-update', base + 6 * 3600)
        refused = cli('update the BDT Policy Template to a window the PCF refuses', 'policy', 'update', world.m1_address, state['session'], state['bdt'], write_json('bdt-outside.json', outside))
        problem('u.refused', 'the PCF refuses the Background Data Transfer policy of the update (no transfer policy is acceptable for the window): the update fails with 500 (Internal Server Error) and an error message body', refused.last, 500)
        template_after = world.m1_raw('retrieve the BDT Policy Template', 'GET', template_path(state['bdt']))
        run.check('u.kept', 'the Policy Template remained in the state immediately prior to the update operation: the same representation (the window, the READY state) and the same entity tag',
                  sup.body_of(template_after) == sup.body_of(template_before) and sup.body_of(template_after).get('state') == 'READY' and template_after.resp_headers.get('etag') == template_before.resp_headers.get('etag'),
                  'before %s after %s etag %s %s' % (template_before.text[:200], template_after.text[:200], template_before.resp_headers.get('etag'), template_after.resp_headers.get('etag')))
        policies_after = bdt_policies()
        run.check('u.pcf-kept', 'the refused update left the PCF with a policy for the same window as before (the policy of the template that is put back is requested again, so its resource identifier may be new)', bdt_windows(policies_after) == bdt_windows(policies_before),
                  'before %s; after %s; first policies %s; added %s' % (bdt_trail(policies_before), bdt_trail(policies_after), bdt_trail(first_policies), bdt_trail(added)))
        patched = patient(world.m1_raw, 'modify the BDT Policy Template to a window the PCF refuses (PATCH)', 'PATCH', template_path(state['bdt']), {'Content-Type': MERGE},
                          json.dumps({'bdtSpecification': outside['bdtSpecification']}).encode(), negative=True)
        run.check('u.refused-patch', 'the same refusal for a PATCH: 500 (Internal Server Error) and an error message body', patched is not None and sup.is_problem(patched, 500),
                  'no answer in time' if patched is None else '%s %s' % (patched.describe(), patched.text[:200]))
        template_patched = world.m1_raw('retrieve the BDT Policy Template', 'GET', template_path(state['bdt']))
        run.check('u.kept-patch', 'after the refused PATCH the Policy Template is as it was (the READY state, the same representation and entity tag)',
                  sup.body_of(template_patched) == sup.body_of(template_before) and template_patched.resp_headers.get('etag') == template_before.resp_headers.get('etag'), template_patched.text[:200])
        # an update that cites a BDT policy that the PCF holds: the Get operation addresses the policy by the identifier of its resource at the PCF
        # the policy that a template cites is one that the Media AF did not make for this template (the Media AF deletes the policies that it made for a template when the template stops needing them):
        # the policy that another template made in the PCF
        known = set(bdt_policies())
        other, other_created = create_template('the BDT Policy Template whose policy is cited', bdt_template('bdt-cited', base + 2 * 3600))
        current_policies = {k: v for k, v in bdt_policies().items() if k not in known}
        run.check('u.other', 'a second BDT Policy Template (a window two hours on) is created (201) and the PCF holds one more policy', other_created.status == 201 and len(current_policies) == 1, '%s %s' % (other_created.describe(), bdt_trail(current_policies)))
        reference = next(iter(current_policies), '')
        ref_id = (sup.first(list(current_policies.values()), {}).get('bdtPolData') or {}).get('bdtRefId', '')
        by_ref_id = world.m1_raw('update the BDT Policy Template to cite the bdtRefId of the BDT policy', 'PUT', template_path(state['bdt']), JSON, json.dumps({'externalReference': 'bdt-update', 'bdtPolicyId': ref_id}).encode())
        after_ref_id = sup.body_of(world.m1_raw('retrieve the BDT Policy Template', 'GET', template_path(state['bdt'])))
        run.note('bdt-ref-id', 'the update that cites the bdtRefId (%s) of the BDT policy as bdtPolicyId was answered %d and the template was then %s; the PCF answers 404 to its Get operation at that identifier, because it addresses the policy resource by the identifier that the PCF assigned (%s). '
                 'The data type of bdtPolicyId in the Policy Template is BdtReferenceId (TS 29.122), the Get operation of TS 29.554 takes the {bdtPolicyId} of the resource: the clause names one and not the other' % (ref_id, by_ref_id.status, after_ref_id.get('state'), reference))
        cites = world.m1_raw('update the BDT Policy Template to cite a BDT policy of the PCF', 'PUT', template_path(state['bdt']), JSON, json.dumps({'externalReference': 'bdt-update', 'bdtPolicyId': reference}).encode())
        validated_again = world.operator_state('the operator validates the template', state['session'], state['bdt'], 'READY')
        cited = sai_binding(state['bdt'])
        first_window = (sup.first(list(current_policies.values()), {}).get('bdtReqData') or {}).get('desTimeInt', {})
        run.check('u.cite', 'a Policy Template that carries the identifier of a BDT policy that exists in the PCF takes its window: the Service Access Information offers the window of that policy (%s to %s)' % (sup.iso(base + 7200), sup.iso(base + 7200 + 3600)),
                  bool(reference) and cites.status == 200 and validated_again.status == 204 and [w.get('timeWindow') for w in cited.get('bdtWindows', [])] == [{'startTime': first_window.get('startTime'), 'stopTime': first_window.get('stopTime')}],
                  '%s %s validated %s window %s binding %s' % (cites.describe(), cites.text[:200], validated_again.status, first_window, str(cited)[:200]))
        unknown = world.m1_raw('update the template to cite a BDT policy that the PCF does not have', 'PUT', template_path(state['bdt']), JSON, json.dumps({'externalReference': 'bdt-update', 'bdtPolicyId': 'no-such-reference'}).encode(), negative=True)
        after_unknown = sup.body_of(world.m1_raw('retrieve the BDT Policy Template', 'GET', template_path(state['bdt'])))
        run.note('unknown-bdt-policy', 'an update that cites a BDT policy that the PCF does not have was answered %d and the template was then %s (stateReason %s); clause 5.2.7.5 names the 500 for a Media AF that is unable to provision the resources; the Media AF retrieves the policy after it has answered, and the state INVALID is how it says that the template cannot be used'
                 % (unknown.status, after_unknown.get('state'), json.dumps(after_unknown.get('stateReason'))[:200]))
        world.m1_raw('destroy the BDT template', 'DELETE', template_path(state['bdt']))
        world.m1_raw('destroy the second BDT template', 'DELETE', template_path(other)) if other else None
        conformance('the update of the BDT Policy Template', updated.exchanges, 'u.conformance')

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('session-context', 'M1 and M5: the application session contexts of a Policy Template (slice, data network) restrict where its instances can be created and are validated',
              '5.2.7.1, 5.3.3.2 and 8.7.3.1 of TS 26.510; clause 9.3.3.1 of TS 26.510', requires=['core'])
    def step_session_context(run):
        member = {'sliceInfo': {'sst': 1}, 'dnn': 'ims'}
        identifier, created = create_template('the template restricted to a slice and a data network', qos_template('restricted', template_more={'applicationSessionContexts': [member]}))
        run.check('c.template', 'a Policy Template with one application session context that names a slice and a data network is created (201)', created.status == 201 and bool(identifier), created.describe() + ' ' + created.text[:200])
        before = dict(contexts.refresh())

        def attempt(key, label, **more):
            exchange = world.m5_json(label, 'POST', dp_path(), instance(identifier, [binding(port=50020)], session='media-delivery-session-sc', **more), negative=True)
            problem(key, label, exchange, 403)
        attempt('c.slice', 'an instance on a slice that none of the application session contexts of the template names (sst 2) is forbidden: 403 (Forbidden) and an error message body', sliceInfo={'sst': 2}, dataNetworkName='ims')
        attempt('c.dnn', 'an instance in a data network that none of the application session contexts of the template names (internet) is forbidden: 403 (Forbidden) and an error message body', sliceInfo={'sst': 1}, dataNetworkName='internet')
        run.check('c.refused-pcf', 'the refused requests created nothing at the PCF', contexts.refresh() == before, 'contexts %s' % list(contexts.alive))
        inside, accepted, fresh = make_instance('an instance inside the application session context', instance(identifier, [binding(port=50020)], session='media-delivery-session-sc', sliceInfo={'sst': 1}, dataNetworkName='ims'))
        body = sup.body_of(accepted)
        run.check('c.inside', 'an instance on the slice and in the data network that the member names (both properties of the member match) is created (201) and the response carries the slice and the data network',
                  accepted.status == 201 and body.get('sliceInfo') == {'sst': 1} and body.get('dataNetworkName') == 'ims', accepted.describe() + ' ' + accepted.text[:300])
        drop_instance(inside)
        member_less = world.m1_raw('a template with an application session context that names neither', 'POST', collection(), JSON, json.dumps(qos_template('no-members', template_more={'applicationSessionContexts': [{}]})).encode(), negative=True)
        problem('c.member', 'an application session context that has neither sliceInfo nor dnn (at least one shall be given) is not acceptable: 400 (Bad Request) and an error message body', member_less, 400)
        several = write_json('several-contexts.json', qos_template('several', template_more={'applicationSessionContexts': [{'dnn': 'internet'}, {'sliceInfo': {'sst': 1}, 'dnn': 'ims'}]}))
        provider = cli('create the Policy Template with several application session contexts', 'policy', 'create', world.m1_address, state['session'], several)
        several_body = sup.body_of(provider.last)
        run.check('c.several', 'the Provider sets several application session contexts (a slice and data network tuple each): the template is created (201) and keeps both members',
                  provider.code == 0 and provider.last.status == 201 and len(several_body.get('applicationSessionContexts', [])) == 2, '%s %s' % (provider.last.describe(), provider.last.text[:300]))
        second_member = write_json('several-bad.json', qos_template('several-bad', template_more={'applicationSessionContexts': [{'dnn': 'internet'}, {}]}))
        bad = world.m1_raw('a template whose second member has neither', 'POST', collection(), JSON, open(second_member, 'rb').read(), negative=True)
        problem('c.every', 'every member of applicationSessionContexts is validated: a template whose second member names neither a slice nor a data network is not acceptable: 400 (Bad Request)', bad, 400)
        world.m1_raw('destroy the template', 'DELETE', template_path(identifier))
        if several_body.get('policyTemplateId'):
            world.m1_raw('destroy the template', 'DELETE', template_path(several_body['policyTemplateId']))
        conformance('the Policy Template with several application session contexts', provider.exchanges, 'c.conformance')

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('n5-pdu-set', 'N5: the PDU Set QoS parameters of the media component are the larger of the limit of the Policy Template and the desired value, with the handling information of the limit; an update follows',
              '5.5.3.3.1, 5.5.3.3.2 and 7.3.3.3 of TS 26.510; clause 5.6.2.7 of TS 29.514', requires=['core'])
    def step_pdu_set(run):
        limits = {'pduSetDelayBudget': 1500, 'pduSetErrRate': '1E-2', 'pduSetHandlingInfo': 'ALL_PDUS_NEEDED'}
        downlink_limited, created = create_template('the template with PDU Set QoS limits in the downlink', qos_template('pdu-downlink', pduSetMarking=True, downlinkQosSpecification={'maximumAuthorisedBitRate': '5 Mbps', 'pduSetQosLimits': limits}))
        run.check('d.template', 'a Policy Template with PDU Set QoS limits in the downlink and PDU Set marking is created (201)', created.status == 201 and bool(downlink_limited), created.describe() + ' ' + created.text[:300])
        plain, created_plain = create_template('the template without PDU Set marking', qos_template('pdu-plain'))
        marked = sai_binding(downlink_limited)
        unmarked = sai_binding(plain)
        run.check('d.marking', 'pduSetMarking of the binding in the Service Access Information is true for the template that requires PDU Set marking and omitted (false) for the one that does not',
                  marked.get('pduSetMarking') is True and not unmarked.get('pduSetMarking'), 'marked %s unmarked %s' % (marked.get('pduSetMarking'), unmarked.get('pduSetMarking')))
        desired_dl = {'pduSetDelayBudget': 2000, 'pduSetErrRate': '5E-2', 'pduSetHandlingInfo': 'ALL_PDUS_NOT_NEEDED'}
        desired_ul = {'pduSetDelayBudget': 3000, 'pduSetErrRate': '4E-2', 'pduSetHandlingInfo': 'ALL_PDUS_NOT_NEEDED'}
        bound = binding(port=50030, transport='RTP', desiredDownlinkPduSetQosParameters=desired_dl, desiredUplinkPduSetQosParameters=desired_ul)
        identifier, created_instance, fresh = make_instance('create the instance that desires PDU Set QoS', instance(downlink_limited, [bound], session='media-delivery-session-pdu'))
        run.check('d.instance', 'the instance that desires PDU Set QoS parameters in both directions, on a flow with media transport parameters (RTP), is created (201)', created_instance.status == 201 and bool(identifier), created_instance.describe() + ' ' + created_instance.text[:300])
        context, component = find(50030)
        run.check('d.dl-limited', 'with limits in the downlink, pduSetQosDl is the larger delay budget (2000) and the larger error rate (5E-2) of the limit and the desired value, and the handling information is the one of the limit (ALL_PDUS_NEEDED)',
                  component.get('pduSetQosDl') == {'pduSetDelayBudget': 2000, 'pduSetErrRate': '5E-2', 'pduSetHandlingInfo': 'ALL_PDUS_NEEDED'}, str(component.get('pduSetQosDl')))
        run.check('d.ul-plain', 'without limits in the uplink, pduSetQosUl is built from the desired uplink PDU Set QoS parameters alone', component.get('pduSetQosUl') == desired_ul, str(component.get('pduSetQosUl')))
        run.check('d.proto', 'protoDescDl and protoDescUl of the media component are the media transport parameters of the flow (RTP), as both directions desire PDU Set QoS parameters',
                  (component.get('protoDescDl') or {}).get('transportProto') == 'RTP' and (component.get('protoDescUl') or {}).get('transportProto') == 'RTP', '%s %s' % (component.get('protoDescDl'), component.get('protoDescUl')))
        # an update that desires other values follows at the PCF
        later_dl = {'pduSetDelayBudget': 1500, 'pduSetErrRate': '1E-2', 'pduSetHandlingInfo': 'ALL_PDUS_NOT_NEEDED'}
        update = binding(port=50030, transport='RTP', desiredDownlinkPduSetQosParameters=later_dl, desiredUplinkPduSetQosParameters=desired_ul)
        replaced = world.m5_json('replace the instance with other desired PDU Set QoS parameters', 'PUT', dp_path(identifier), instance(downlink_limited, [update], session='media-delivery-session-pdu'))
        context, component = find(50030)
        run.check('d.update', 'an update of the desired downlink values to the limits themselves (1500, 1E-2) is accepted (200) and the context follows: pduSetQosDl is the limit, with the handling information of the limit',
                  replaced.status == 200 and component.get('pduSetQosDl') == {'pduSetDelayBudget': 1500, 'pduSetErrRate': '1E-2', 'pduSetHandlingInfo': 'ALL_PDUS_NEEDED'}, '%s %s' % (replaced.describe(), component.get('pduSetQosDl')))
        below = world.m5_json('desire a delay budget below the limit', 'PUT', dp_path(identifier), instance(downlink_limited, [binding(port=50030, transport='RTP', desiredDownlinkPduSetQosParameters={'pduSetDelayBudget': 900, 'pduSetErrRate': '1E-2', 'pduSetHandlingInfo': 'ALL_PDUS_NEEDED'})],
                                                                                                               session='media-delivery-session-pdu'), negative=True)
        run.note('below-limit', 'an update that desires a delay budget (900) below the limit of the template (1500) was answered %d; the clause names no refusal of it, the Media AF refuses a value that the template does not permit' % below.status)
        drop_instance(identifier)
        # the uplink limits
        uplink_limited, _ = create_template('the template with PDU Set QoS limits in the uplink', qos_template('pdu-uplink', uplinkQosSpecification={'maximumAuthorisedBitRate': '2 Mbps', 'pduSetQosLimits': {'pduSetDelayBudget': 2500, 'pduSetErrRate': '3E-2', 'pduSetHandlingInfo': 'ALL_PDUS_NEEDED'}}))
        wanted_dl = {'pduSetDelayBudget': 1000, 'pduSetErrRate': '1E-3', 'pduSetHandlingInfo': 'ALL_PDUS_NOT_NEEDED'}
        bound = binding(port=50031, transport='RTP', desiredDownlinkPduSetQosParameters=wanted_dl, desiredUplinkPduSetQosParameters=desired_ul)
        identifier, created_instance, fresh = make_instance('create the instance for the template with uplink limits', instance(uplink_limited, [bound], session='media-delivery-session-pdu2'))
        context, component = find(50031)
        run.check('d.ul-instance', 'the instance for the template with uplink limits is created (201)', created_instance.status == 201 and bool(identifier), created_instance.describe() + ' ' + created_instance.text[:300])
        run.check('d.ul-limited', 'with limits in the uplink, pduSetQosUl is the larger delay budget (3000) and the larger error rate (4E-2) of the limit and the desired value, and the handling information is the one of the limit (ALL_PDUS_NEEDED)',
                  component.get('pduSetQosUl') == {'pduSetDelayBudget': 3000, 'pduSetErrRate': '4E-2', 'pduSetHandlingInfo': 'ALL_PDUS_NEEDED'}, str(component.get('pduSetQosUl')))
        run.check('d.dl-plain', 'without limits in the downlink, pduSetQosDl is built from the desired downlink PDU Set QoS parameters alone', component.get('pduSetQosDl') == wanted_dl, str(component.get('pduSetQosDl')))
        drop_instance(identifier)
        for template_id in (downlink_limited, plain, uplink_limited):
            world.m1_raw('destroy the template', 'DELETE', template_path(template_id)) if template_id else None
        conformance('the instance with PDU Set QoS', [created_instance] + list(contexts.exchanges.values()), 'd.conformance')

    @run.step('n5-expedited', 'N5: the expedited transfer indication reaches the media component only for a template that requires its marking, and the bit rates have to be the same in both directions',
              '5.5.3.3.3 and 7.3.3.6 of TS 26.510', requires=['core'])
    def step_expedited(run):
        marked, created = create_template('the template that requires the marking of the expedited transfer indication', qos_template('expedited', downlinkExpeditedTransferIndicationMarkingRequired=True, dl='5 Mbps', ul='5 Mbps'))
        run.check('e.template', 'a Policy Template that requires the marking of the expedited transfer indication is created (201) and the Service Access Information binds it with the requirement for the invoker and the Media AS',
                  created.status == 201 and sai_binding(marked).get('downlinkExpeditedTransferIndicationMarkingRequired') is True, created.describe() + ' ' + str(sai_binding(marked))[:200])
        unequal = world.m5_json('an expedited flow with different bit rates', 'POST', dp_path(), instance(marked, [binding(port=50040, dl='4 Mbps', ul='1 Mbps', transport='RTP', downlinkExpeditedTransferIndication=True)], session='media-delivery-session-exp'), negative=True)
        problem('e.unequal', 'the expedited transfer indication with different downlink and uplink bit rates is not acceptable: 400 (Bad Request) and an error message body (the bit rates shall be set to the same values)', unequal, 400)
        identifier, created_instance, fresh = make_instance('create the expedited instance', instance(marked, [binding(port=50040, dl='4 Mbps', ul='4 Mbps', transport='RTP', downlinkExpeditedTransferIndication=True)], session='media-delivery-session-exp'))
        context, component = find(50040)
        run.check('e.instance', 'the expedited instance with the same bit rates in the two directions is created (201)', created_instance.status == 201 and bool(identifier), created_instance.describe() + ' ' + created_instance.text[:300])
        run.check('e.marked', 'the media component at the PCF has expTranInd true: the template requires the marking and the instance carries the indication', component.get('expTranInd') is True, str(component)[:300])
        # an update that withdraws the indication
        replaced = world.m5_json('replace the instance without the indication', 'PUT', dp_path(identifier), instance(marked, [binding(port=50040, dl='4 Mbps', ul='1 Mbps', transport='RTP', downlinkExpeditedTransferIndication=False)], session='media-delivery-session-exp'))
        context, component = find(50040)
        run.check('e.update', 'an update that withdraws the indication (false, with other bit rates) is accepted (200) and the media component at the PCF no longer has expTranInd true',
                  replaced.status == 200 and component.get('expTranInd') in (None, False), '%s %s' % (replaced.describe(), str(component)[:300]))
        drop_instance(identifier)
        world.m1_raw('destroy the template', 'DELETE', template_path(marked)) if marked else None
        conformance('the expedited instance', [created_instance] + list(contexts.exchanges.values()), 'e.conformance')

    @run.step('n5-l4s-qos', 'N5: ECN marking for L4S and QoS monitoring are asked for only where the Policy Template prefers them; the media component and the subscription at the PCF carry the request',
              '5.2.7.1, 5.3.3.2, 5.3.3.3A.1, 5.3.3.3A.2 and 5.5.3.4 of TS 26.510', requires=['core'])
    def step_l4s(run):
        plain, _ = create_template('the template without L4S and QoS monitoring', qos_template('plain'))
        wanted, created = create_template('the template that prefers L4S', qos_template('l4s', template_more={'l4SEnablementPreference': True}))
        run.check('l.template', 'a Policy Template that prefers ECN marking for L4S (l4SEnablementPreference true) is created (201) for an Application Server that supports it', created.status == 201 and bool(wanted), created.describe() + ' ' + created.text[:300])
        refused = world.m5_json('l4SRequired for a template that does not prefer L4S', 'POST', dp_path(), instance(plain, [binding(port=50050, l4SRequired=True)], session='media-delivery-session-l4s'), negative=True)
        problem('l.refused', 'an instance that requires L4S for a Policy Template that does not prefer it is an error: 400 (Bad Request) and an error message body', refused, 400)
        refused_qm = world.m5_json('qoSMonitoringRequired for a template without a QoS monitoring configuration', 'POST', dp_path(), instance(plain, [binding(port=50050, qoSMonitoringRequired=True)], session='media-delivery-session-l4s'), negative=True)
        problem('q.refused', 'an instance that requires QoS monitoring for a Policy Template without a qoSMonitoringConfiguration is an error: 400 (Bad Request) and an error message body', refused_qm, 400)
        identifier, created_instance, fresh = make_instance('create the instance that requires L4S', instance(wanted, [binding(port=50051, l4SRequired=True), binding(port=50053, direction='DOWNLINK', l4SRequired=True)], session='media-delivery-session-l4s'))
        context, component = find(50051)
        _, downlink_component = find(50053)
        run.check('l.instance', 'the instance that requires L4S, for the template that prefers it, is created (201)', created_instance.status == 201 and bool(identifier), created_instance.describe() + ' ' + created_instance.text[:300])
        run.check('l.pcf', 'the media components at the PCF ask for ECN marking for L4S in the direction of the flow: l4sInd UL_DL for the bidirectional flow, DL for the downlink flow',
                  component.get('l4sInd') == 'UL_DL' and downlink_component.get('l4sInd') == 'DL', 'l4sInd %s and %s' % (component.get('l4sInd'), downlink_component.get('l4sInd')))
        run.check('l.joined-events', 'the context subscribes to the L4S enablement (the event L4S_SUPP) although it was made for an earlier instance of the Provisioning Session that did not ask for ECN marking for L4S',
                  'L4S_SUPP' in sup.events(context), 'events %s' % sup.events(context))
        run.note('l4s-enabled', 'the response says l4SEnabled %s; the binding of the template in the Service Access Information says l4SEnablementPreference %s' % (sup.body_of(created_instance).get('l4SEnabled'), sai_binding(wanted).get('l4SEnablementPreference')))
        drop_instance(identifier)
        # the same request for a Provisioning Session that has no other instance: its instance makes the context
        own = cli('create a second Provisioning Session, in which the instance that requires L4S makes the context', 'provisioning', 'create', world.m1_address, ORG + '.l4s', APP_ID, ASP_ID)
        saved_session = state['session']
        state['session'] = own.last.json().get('provisioningSessionId', '') if own.last.resp_body else ''
        try:
            own_wanted, _ = create_template('the template that prefers L4S in the second Provisioning Session', qos_template('l4s-own', template_more={'l4SEnablementPreference': True}))
            own_identifier, own_created, own_fresh = make_instance('create the instance that requires L4S and makes the context', instance(own_wanted, [binding(port=50054, l4SRequired=True)], session='media-delivery-session-l4s-own'))
            own_context, own_component = find(50054)
            run.check('l.own-pcf', 'the instance that makes its own context has l4sInd UL_DL in the media component and the context subscribes to the L4S enablement (the event L4S_SUPP)',
                      own_created.status == 201 and own_component.get('l4sInd') == 'UL_DL' and 'L4S_SUPP' in sup.events(own_context), '%s l4sInd %s events %s' % (own_created.describe(), own_component.get('l4sInd'), sup.events(own_context)))
            drop_instance(own_identifier)
        finally:
            state['session'] = saved_session
        monitored, created_qm = create_template('the template with a QoS monitoring configuration', qos_template('monitored', template_more={'qoSMonitoringConfiguration': {'reqQosMonParams': ['DOWNLINK'], 'repFreqs': ['EVENT_TRIGGERED'], 'waitTime': 1}}))
        run.check('q.template', 'a Policy Template with a qoSMonitoringConfiguration is created (201)', created_qm.status == 201 and bool(monitored), created_qm.describe() + ' ' + created_qm.text[:300])
        empty = world.m1_raw('a QoS monitoring configuration with an empty array', 'POST', collection(), JSON, json.dumps(qos_template('empty-monitoring', template_more={'qoSMonitoringConfiguration': {'reqQosMonParams': [], 'repFreqs': ['EVENT_TRIGGERED'], 'waitTime': 1}})).encode(), negative=True)
        problem('q.empty', 'a qoSMonitoringConfiguration with an array that has no member (reqQosMonParams) is not acceptable: 400 (Bad Request) and an error message body', empty, 400)
        identifier, created_instance, fresh = make_instance('create the instance that requires QoS monitoring', instance(monitored, [binding(port=50052, qoSMonitoringRequired=True)], session='media-delivery-session-qm'))
        context, component = find(50052)
        run.note('qos-monitoring', 'the instance that requires QoS monitoring was answered %d; qoSMonitoringEnabled %s; the context at the PCF subscribes to %s and has the media component %s; the binding in the Service Access Information says qoSMonitoringEnablementPreference %s'
                 % (created_instance.status, sup.body_of(created_instance).get('qoSMonitoringEnabled'), sup.events(context), json.dumps(component)[:400], sai_binding(monitored).get('qoSMonitoringEnablementPreference')))
        drop_instance(identifier)
        for template_id in (plain, wanted, monitored):
            world.m1_raw('destroy the template', 'DELETE', template_path(template_id)) if template_id else None
        conformance('the instance that requires L4S', [created_instance] + list(contexts.exchanges.values()), 'l.conformance')

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('destroyed', 'M5: after the instance is destroyed an update gets 404 or 410, and the media components of the instance leave the context',
              '5.3.3.4 and 5.3.3.5 of TS 26.510', requires=['second-instance'])
    def step_destroyed(run):
        before = contexts.refresh()
        gone_id = state['i2']
        destroyed = world.m5_json('destroy the second instance', 'DELETE', dp_path(gone_id))
        run.check('g.destroy', 'destroying the Dynamic Policy Instance returns 204 (No Content) with an empty body', destroyed.status == 204 and not destroyed.resp_body, destroyed.describe())
        time.sleep(0.5)
        after = contexts.refresh()
        run.check('g.pcf', 'the media components of the destroyed instance are gone from the context; the context of the first instance is still there with its own media component',
                  list(after) == [state['ctx']] and len(sup.components(after[state['ctx']])) == 1 and len(sup.components(before[state['ctx']])) == 2, 'before %s after %s' % (sup.component_numbers(before.get(state['ctx'], {})), sup.component_numbers(after.get(state['ctx'], {}))))
        good = instance(state['qos'], [binding(port=50001)])
        for method, document, content_type in (('PUT', good, 'application/json'), ('PATCH', {'applicationFlowBindings': good['applicationFlowBindings']}, MERGE), ('GET', None, 'application/json')):
            exchange = world.m5_json('%s on the destroyed instance' % method, method, dp_path(gone_id), document, negative=True, content_type=content_type)
            run.check('g.' + method.lower(), 'a later %s on the destroyed Dynamic Policy Instance gets 410 (Gone) or else 404 (Not Found) with an error message body' % method,
                      exchange.status in (404, 410) and exchange.content_type == 'application/problem+json', exchange.describe())
        last = world.m5_json('destroy the first instance', 'DELETE', dp_path(state['i1']))
        time.sleep(0.5)
        run.check('g.last', 'destroying the last instance of the session removes the AF application session context from the PCF', last.status == 204 and not contexts.refresh(), '%s contexts %s' % (last.describe(), list(contexts.alive)))
        conformance('destroy', [destroyed, last], 'g.conformance')

    @run.step('pcf-down', 'The PCF is not there: an update of a Dynamic Policy Instance fails with 500 and the instance remains in the state immediately prior to the update',
              '5.3.3.4 of TS 26.510', requires=['core'])
    def step_pcf_down(run):
        template, _ = create_template('the template for the instance before the PCF goes', qos_template('before-pcf-down'))
        identifier, created, fresh = make_instance('create an instance before the PCF goes', instance(template, [binding(port=50060)], session='media-delivery-session-down'))
        run.check('k.created', 'an instance is created while the PCF is there (201)', created.status == 201 and bool(identifier), created.describe() + ' ' + created.text[:200])
        before = sup.body_of(read_instance(identifier))
        process = chain.processes.get('pcf')
        process.terminate()
        process.wait(15)
        started = time.time()
        refused = patient(world.m5_json, 'update the instance while the PCF is down', 'PUT', dp_path(identifier), instance(template, [binding(port=50060, dl='2 Mbps', ul='1 Mbps')], session='media-delivery-session-down'), negative=True)
        waited = time.time() - started
        run.check('k.status', 'the Media AF is unable to provision the update (the PCF does not answer): the update fails with 500 (Internal Server Error) and an error message body',
                  refused is not None and sup.is_problem(refused, 500), 'no answer within %.0f s' % waited if refused is None else '%s %s' % (refused.describe(), refused.text[:200]))
        run.note('pcf-down-delay', 'the Media AF answered the update 500 after %.1f s; no sentence of the pinned clauses names a time' % waited)
        after = sup.body_of(read_instance(identifier))
        run.check('k.unchanged', 'the Dynamic Policy Instance remained in the state immediately prior to the update operation', after == before and bool(after), 'before %s after %s' % (str(before)[:200], str(after)[:200]))

    @run.step('n2', 'The held UE is released: what the 5G core did with the policy towards the gNB is recorded',
              '5.3.3.4 of TS 26.510 (the PCC rule in the 5G System)', requires=['core'])
    def step_n2(run):
        chain.core.release_ue()
        path = chain.core.hold_file + '.n2'
        deadline = time.time() + 60
        while time.time() < deadline and not os.path.exists(path):
            time.sleep(0.5)
        text = open(path).read().strip() if os.path.exists(path) else ''
        run.note('n2', 'N2 messages that the gNB of the test program received from the core after the UE registered: %s' % (text or 'no record'))
        run.check('z.released', 'the gNB and UE of the test program ended and recorded what they received (the 5G core stayed up until the end)', bool(text), text)
