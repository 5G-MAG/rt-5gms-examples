# License: 5G-MAG Public License (v1.0)
# Author: Jordi J. Gimenez (5G-MAG)
# Copyright: (C) 2026 5G-MAG Association
"""Feature 10, AF-based Network Assistance at M5 through the real PCF of an Open5GS core.

The Media Application Provider (the m1-client command line) provisions a Provisioning Session and Policy Templates at M1, the Media Delivery System
operator validates them through the management interface of the Media AF, and a client at M5 (plain HTTP requests, in the role of the Network Assistance
invoker of the Media Session Handler) reads the Service Access Information, creates a Network Assistance Session, asks for a bit rate recommendation and
a delivery boost, updates and destroys the session. The Media AF converts those operations into Npcf_PolicyAuthorization operations on the real PCF
of the core (NRF, SCP, UDR, UDM, AUSF, NSSF, BSF, PCF, SMF, UPF and AMF of Open5GS, with a gNB and a UE that hold a PDU session), and what the PCF
holds is read at the SBI of the PCF, so "the Media AF asked the PCF" is observed there and not assumed.
"""
import json
import os
import re
import time
from typing import Dict

import observe
import stack

TITLE = 'Feature 10: AF-based Network Assistance (Provider, Media AF, real PCF of an Open5GS core)'
SPECIFICATIONS = {'TS 26.510': 'V19.2.0 (M5 Network Assistance and Service Access Information, 5GC policy control for Network Assistance, M1 Policy Templates)',
                  'TS 26.501': 'V19.4.0 (the network assistance feature)', 'TS 29.514': 'V19.8.0 (Npcf_PolicyAuthorization)',
                  'TS 29.571': 'V19.8.0 (ProblemDetails, OpenAPI)'}
NOT_PROVEN = [
    'The notifications of the Network Assistance Session on the MQTT notification channel (TS 26.510 clauses 5.3.4.2, 5.3.4.7 and 10.2: the sub-topic of the session, NOTIFICATION_NETWORK_ASSISTANCE_SESSION, no message after the destroy) are not exercised: no MQTT broker is in this chain '
    '(the broker of the feature on the notification channel is in another branch of this repository). The rows that need it are 3dda116f741c, a9474b1e87e8, 230e0b610edb and f3909f505451.',
    'The uplink variant of the bit rate recommendation (row 461a68d7f1e1, uplinkBitRates of an uplink media delivery session) belongs to uplink media streaming, which is not part of this work.',
    'The 5G core is the Open5GS core of the build tree with a simulated gNB and UE: radio quality of service, a throughput estimation from real traffic and the behaviour of a real UE or RAN are not proven. '
    'The specifications define no throughput estimation (TS 26.501 clause 5.9.2 leaves it to the 5GMSd AF), so the value of a recommendation is checked only against what the clauses bound (the properties, the requested QoS and the limits of the Policy Template).',
    'The NEF alternative (Nnef_AFSessionWithQoS, clause 5.5.4 method B) and the notifications that the PCF sends to the Media AF about the QoS in force (QoS notification control, resources allocation outcome) are not exercised: the Open5GS PCF does not report a QoS change in this run.',
    'The Media Session Handler of the Android client is not run: the client at M5 is a plain HTTP client that builds the requests from the pinned OpenAPI files. M1, M5 and the management interface run over plain HTTP without OAuth 2.0 access tokens.',
    'The Application Identifier and the Packet Flow Description for a flow described by a domain name (clause 5.3.4.2) are checked only as far as the Media AF puts the Application Identifier in the AF application session context; the provisioning of the PFD in the 5G core (Nnef_PFDmanagement) is not run.',
]

ORG = 'org.example.network-assistance'
APP_ID = 'conformance.network-assistance'
ASP_ID = 'asp.example'
UE_PORT_SRC, UE_PORT_DST, DEST_ADDRESS = 50000, 443, '192.0.2.10'
PCF_QOS_REFERENCE = 'test-video'          # a QoS reference of the PCF configuration of vonr.yaml (QoS index 2, which the subscription has a PCC rule for)
BOOST_MIN_DL = '1 Mbps'
BOOST_PERIOD = 20                         # seconds, short so that the end of a boost can be waited for
UE_ADDRESS_HEADER = 'X-Forwarded-For'

# differences between an OpenAPI file and the text of its own clause that this feature meets (the file against the text, not a defect of a component)
SPEC_ISSUES = [
    {'key': 'na-bitrate-desired-required', 'pattern': r"'minimumDesiredBitRate' is a required property",
     'text': 'TS26510_CommonData.yaml (UnidirectionalBitRateSpecification) requires minimumDesiredBitRate, but table 7.3.3.5-1 of TS 26.510 gives it the cardinality 0..1, and clause 5.3.4.4 says that '
             'the optional properties minimumDesiredBitRate, desiredPacketLatency and desiredPacketLoss shall not be included in the ClientPolicySpecification object of a bit rate recommendation. '
             'The tests follow the table and the clause: a recommendation (and the recommendedQoS property of a session) has no minimumDesiredBitRate, and that is not held against the Media AF.'},
]
COLLECTION_SLASH_ISSUE = ('TS26510_Maf_SessionHandling_NetworkAssistance.yaml names the path of the Network Assistance Sessions collection with a slash at the end '
                          '(.../network-assistance-sessions/), table 9.1-1 of TS 26.510 names the path element network-assistance-sessions. The tests send the creation without the slash and '
                          'validate the exchange against the file with it.')
PATCH_ISSUE = ('TS26510_Maf_SessionHandling_NetworkAssistance.yaml gives the request body of PATCH the schema of the whole Network Assistance Session resource, with its required properties, '
               'so a JSON merge patch (RFC 7396) that carries only the properties that change does not validate against it. The tests validate the PUT exchange and the responses, not the body of the merge patch.')
BOOST_PATH_ISSUE = ('TS26510_Maf_SessionHandling_NetworkAssistance.yaml and table 9.1-1 of TS 26.510 name the sub-resource of the delivery boost request boost, but table 9.4.2-1 of the same clause 9.4.2 names it boost-request. '
                    'The tests send the request to boost-request (the table of the clause that specifies the operation) and validate the exchange against the file with the path boost.')
RECOMMENDATION_WORDING = ('Clause 5.3.4.4 of TS 26.510 says that the recommended maximum downlink bit rate is indicated in the property maximumBitRate of the downlinkBitRates object; the type '
                          'UnidirectionalBitRateSpecification (table 7.3.3.5-1 and the OpenAPI file) has maximumRequestedBitRate and no maximumBitRate. The tests read maximumRequestedBitRate.')


def start(chain):
    """start what this feature needs: the core with a held UE, then the Media AF with the Open5GS integration, Network Assistance offered and a short boost period"""
    import core5g
    problems = core5g.core_problems(chain.config)
    if problems:
        raise RuntimeError('the 5G core is not complete: ' + '; '.join(problems))
    chain.network()
    chain.core = core5g.Core(chain)
    chain.core.start()
    chain.ue_address = chain.core.start_ue('ims')
    extra = ('policyTemplateValidation: operator\n'
             'ueAddressHeader: %s\n'
             'networkAssistance:\n'
             '  deliveryBoost:\n'
             '    minDlBitRate: %s\n'
             '    boostPeriod: %d' % (UE_ADDRESS_HEADER, BOOST_MIN_DL, BOOST_PERIOD))
    chain.start_af(servers=[('127.0.0.50', 17782)], integration=True, extra=extra, settings={'offerNetworkAssistance': 'true'})


def mbps(value):
    """a bit rate such as '4 Mbps' in bit/s, or None"""
    found = re.match(r'([\d.]+)\s*([KMGT]?)bps', value or '', re.I)
    return None if not found else float(found.group(1)) * {'': 1, 'K': 1e3, 'M': 1e6, 'G': 1e9, 'T': 1e12}[found.group(2).upper()]


def build(run, world):
    state: Dict[str, object] = {}
    chain = world.chain
    work = world.work
    ue = chain.ue_address

    def cli(label, *arguments):
        return world.m1_cli(label, *arguments)

    def write_json(name: str, document) -> str:
        path = os.path.join(work, name)
        with open(path, 'w') as handle:
            json.dump(document, handle)
        return path

    def problems_of(exchanges):
        found = []
        for problem in world.conformance_problems(exchanges):
            issue = next((i for i in SPEC_ISSUES if re.search(i['pattern'], problem)), None)
            if issue is None:
                found.append(problem)
            else:
                world.spec_issues[issue['key']] = issue['text']
        return found

    def conformance(label: str, exchanges, key: str):
        found = problems_of(exchanges)
        run.check(key, '%s: every request and response body conforms to the pinned OpenAPI files (%d exchanges)' % (label, len(exchanges)), not found, '; '.join(found[:4]))

    def view(exchange, url: str, actor: str = ''):
        """the same exchange under the URL that the OpenAPI file names (and, with an actor that only has its answer checked, without the request body), for the validation only"""
        return observe.Exchange(exchange.label, actor or exchange.actor, exchange.method, url, exchange.req_headers, exchange.req_body, exchange.status, exchange.resp_headers, exchange.resp_body)

    def boost_view(exchange):
        """the delivery boost exchange as the OpenAPI file names its path (boost)"""
        return view(exchange, exchange.url.replace('/boost-request', '/boost'))

    def collection_view(exchange):
        """the creation as the OpenAPI file names the collection path (with a slash at the end; table 9.1-1 has no slash)"""
        world.spec_issues.setdefault('na-collection-slash', COLLECTION_SLASH_ISSUE)
        return view(exchange, exchange.url.rstrip('/') + '/')

    def problem(key: str, label: str, exchange, status: int) -> bool:
        try:
            body = json.loads(exchange.resp_body.decode()) if exchange.resp_body else None
        except ValueError:
            body = None
        return run.check(key, label, exchange.status == status and exchange.content_type == 'application/problem+json' and isinstance(body, dict)
                         and body.get('status', status) == status, '%s, %s, %s' % (exchange.describe(), exchange.content_type, exchange.text[:200]))

    def qos_template(reference: str, downlink: str = '5 Mbps', uplink: str = '2 Mbps', **more) -> dict:
        template = {'externalReference': reference, 'qoSSpecifications': [{'componentReference': 'video', 'qosReference': PCF_QOS_REFERENCE,
                    'downlinkQosSpecification': {'maximumAuthorisedBitRate': downlink}, 'uplinkQosSpecification': {'maximumAuthorisedBitRate': uplink}}]}
        template.update(more)
        return template

    def flow(source: str = None, port: int = UE_PORT_SRC) -> dict:
        return {'filterMethod': '5_TUPLE', 'mediaType': 'VIDEO', 'packetFilter': {'direction': 'BIDIRECTIONAL', 'sourceAddress': {'ipv4Addr': source or ue},
                'destinationAddress': {'ipv4Addr': DEST_ADDRESS}, 'sourcePort': port, 'destinationPort': UE_PORT_DST, 'protocolNumber': 6}}

    def rates(downlink: str = '4 Mbps', uplink: str = '1 Mbps') -> dict:
        return {'downlinkBitRates': {'maximumRequestedBitRate': downlink, 'minimumDesiredBitRate': '1 Mbps', 'minimumRequestedBitRate': '1 Mbps'},
                'uplinkBitRates': {'maximumRequestedBitRate': uplink, 'minimumDesiredBitRate': '1 Mbps', 'minimumRequestedBitRate': '1 Mbps'}}

    def session_body(template_id: str = None, component: str = 'video', requested=True, port: int = UE_PORT_SRC, session_id: str = 'na-delivery-session-1', downlink: str = '4 Mbps') -> dict:
        body = {'sessionId': session_id, 'applicationFlowDescription': flow(port=port)}
        if template_id:
            body['policyTemplateId'] = template_id
            body['componentReference'] = component
        if requested:
            body['requestedQoS'] = rates(downlink)
        return body

    def na_path(*more: str) -> str:
        return '/provisioning-sessions/%s/network-assistance-sessions%s' % (state['session'], ''.join('/' + m for m in more))

    def contexts() -> Dict[str, dict]:
        return world.pcf_resources('app')

    def components_of(identifier: str) -> list:
        """the media components of the AF application session context that the PCF holds under that identifier (one request)"""
        exchange = world.pcf('AF application session context at the PCF', 'GET', '/npcf-policyauthorization/v1/app-sessions/' + identifier)
        if exchange.status != 200:
            return []
        return list(exchange.json().get('ascReqData', {}).get('medComponents', {}).values())

    def flow_descriptions(component: dict) -> list:
        return [d for sub in component.get('medSubComps', {}).values() for d in sub.get('fDescs', [])]

    def context_component(identifier: str, port: int = UE_PORT_SRC) -> dict:
        """the media component of the context for the flow of the UE at that port, or an empty one"""
        needle = 'to %s %d' % (ue, port)
        return next((c for c in components_of(identifier) if any(needle in d for d in flow_descriptions(c))), {})

    def recommendation_of(exchange) -> Dict[str, str]:
        body = exchange.json() if exchange.status == 200 else {}
        return rates_of(body)

    def rates_of(body: dict) -> Dict[str, str]:
        down = (body or {}).get('downlinkBitRates', {})
        return {'min': down.get('minimumRequestedBitRate'), 'max': down.get('maximumRequestedBitRate')}

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('core', 'The 5G core is up: the PCF is registered at the NRF and knows the PDU session of the UE; the Media AF is registered and finds the PCF',
              '5.5.1, 5.5.4 of TS 26.510')
    def step_core(run):
        info = world.pcf('the PCF answers at its SBI', 'GET', '/npcf-bdtpolicycontrol/v1/bdtpolicies/1')
        run.check('c.pcf', 'the PCF of the core answers at its SBI (an unknown BDT policy is a 404 ProblemDetails with the cause BDT_POLICY_NOT_FOUND)',
                  info.status == 404 and info.content_type == 'application/problem+json' and info.json().get('cause') == 'BDT_POLICY_NOT_FOUND', info.describe() + ' ' + info.text[:120])
        run.check('c.ue', 'the UE of the gNB test program has an IPv4 address of the PDU session in the core (%s)' % ue, bool(re.fullmatch(r'\d+\.\d+\.\d+\.\d+', ue)), ue)
        run.check('c.sessions', 'the PCF holds the session policy of that UE and no AF application session context yet',
                  (world.pcf_metric('fivegs_pcffunction_pa_policysmassosucc') or 0) >= 1 and not contexts(), 'SM policy associations: %s' % world.pcf_metric('fivegs_pcffunction_pa_policysmassosucc'))

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('provision', 'The Provider provisions a session and Policy Templates; the Service Access Information at M5 offers Network Assistance at the Media AF addresses',
              '5.3.2.3, 5.3.4.1, 9.2.3.1 and 9.4.2 of TS 26.510', requires=['core'])
    def step_provision(run):
        created = cli('create a Provisioning Session with an ASP identifier', 'provisioning', 'create', world.m1_address, ORG, APP_ID, ASP_ID)
        run.equal('p.session', 'the Provider creates a Provisioning Session (the command line exits with 0)', 0, created.code)
        state['session'] = created.last.json().get('provisioningSessionId', '') if created.last.resp_body else ''
        for key, name, document in (('video', 'na-video', qos_template('na-video')), ('low', 'na-low', qos_template('na-low', downlink='512 Kbps', uplink='256 Kbps')),
                                    ('pending', 'na-pending', qos_template('na-pending')),
                                    ('stranger', 'na-stranger', qos_template('na-stranger', chargingSpecification={'permittedUes': ['msisdn-0000000000']}))):
            response = cli('create the Policy Template %s' % name, 'policy', 'create', world.m1_address, state['session'], write_json(name + '.json', document))
            state['template_' + key] = response.last.json().get('policyTemplateId', '') if response.last.status == 201 else ''
            run.equal('p.template.' + key, 'the Provider creates the Policy Template %s (201)' % name, 201, response.last.status)
        for key in ('video', 'low', 'stranger'):
            world.operator_state('the operator validates the Policy Template %s' % key, state['session'], state['template_' + key], 'READY')
        listed = world.m5_json('Service Access Information', 'GET', '/service-access-information/' + ORG)
        body = listed.json() if listed.status == 200 else {}
        configuration = body.get('networkAssistanceConfiguration')
        run.equal('p.sai.status', 'the client reads the Service Access Information: 200 (OK)', 200, listed.status)
        run.check('p.sai.config', 'the Service Access Information has a networkAssistanceConfiguration, because the Media AF offers AF-based Network Assistance',
                  isinstance(configuration, dict), str(body)[:300])
        addresses = (configuration or {}).get('serverAddresses') or []
        run.check('p.sai.address', 'every serverAddresses entry is an opaque URL of the Media AF up to and including the apiVersion path element ({apiRoot}/3gpp-maf-session-handling/v1)',
                  bool(addresses) and all(re.fullmatch(r'https?://[^/]+(/[^?#]*)?/3gpp-maf-session-handling/v1/?', a or '') for a in addresses), str(addresses))
        run.note('sai-slash', 'the clause says that each address is an opaque URL up to and including the apiVersion path element; it does not say whether a slash may follow it. The Media AF gives %s; '
                 'the sub-resource paths of table 9.4.2-1 have no leading slash, so such an address followed by a sub-resource path is a correct URL.' % (addresses[:1],))
        host = '%s:%d' % (observe.M5_ADDRESS, stack.AF_PORT)
        run.check('p.sai.reach', 'the address that the Service Access Information lists reaches the Network Assistance API: it names the M5 address of the Media AF (%s)' % host,
                  any(host in a for a in addresses), str(addresses))
        conformance('the Service Access Information', [listed], 'p.conformance')

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('create', 'A Network Assistance Session is created: 201 with the resource, and the Media AF creates the AF application session context in the real PCF',
              '5.3.4.2, 5.5.4 and 9.4.3.1 of TS 26.510; clause 4.2.2 of TS 29.514', requires=['provision'])
    def step_create(run):
        before = contexts()
        document = session_body(state['template_video'])
        created = world.m5_json('create the Network Assistance Session', 'POST', na_path(), document)
        body = created.json() if created.status == 201 else {}
        state['na'] = body.get('naSessionId', '')
        state['na_body'] = body
        run.equal('n.status', 'the creation returns 201 (Created)', 201, created.status)
        run.check('n.location', 'the URL of the new Network Assistance Session, including its resource identifier, is the value of the Location header',
                  bool(state['na']) and created.resp_headers.get('location', '').rstrip('/').endswith('/network-assistance-sessions/' + str(state['na'])), created.resp_headers.get('location', ''))
        run.check('n.body', 'the response body is the current state of the resource, including the properties that the Media AF assigns: naSessionId, provisioningSessionId, and the sent properties as they were sent',
                  bool(state['na']) and body.get('provisioningSessionId') == state['session'] and body.get('sessionId') == document['sessionId'] and body.get('policyTemplateId') == document['policyTemplateId']
                  and body.get('componentReference') == 'video' and body.get('applicationFlowDescription') == document['applicationFlowDescription'] and body.get('requestedQoS') == document['requestedQoS'], str(body)[:400])
        run.check('n.recommended', 'the Media AF assigns recommendedQoS, the network policy that it currently recommends (a read-only property)', isinstance(body.get('recommendedQoS'), dict), str(body)[:300])
        found = {k: v for k, v in contexts().items() if k not in before}
        run.equal('n.pcf.count', 'the PCF holds one AF application session context for the first Network Assistance Session (created with Npcf_PolicyAuthorization_Create)', 1, len(found))
        context = next(iter(found.values())) if found else {}
        state['context'] = next(iter(found), '')
        request = context.get('ascReqData', {})
        components = request.get('medComponents', {})
        component = next(iter(components.values()), {}) if components else {}
        state['component_before'] = component
        run.check('n.pcf.pdu', 'the context is for the PDU session of the UE: the PCF found the binding of the UE address %s through the BSF and holds the context with that address (ueIpv4)' % ue,
                  request.get('ueIpv4') == ue, 'ueIpv4 %r' % request.get('ueIpv4'))
        descriptions = [d for sub in component.get('medSubComps', {}).values() for d in sub.get('fDescs', [])]
        run.check('n.pcf.flow', 'the flow description in the PCF is the Service Data Flow template of the application flow: the 5-tuple (TCP, %s port %d, UE %s port %d)' % (DEST_ADDRESS, UE_PORT_DST, ue, UE_PORT_SRC),
                  bool(descriptions) and all(DEST_ADDRESS in d and str(UE_PORT_DST) in d and ue in d and str(UE_PORT_SRC) in d and 'tcp' in d for d in descriptions), str(descriptions))
        run.check('n.pcf.qos', 'the context is derived from the Policy Template and the requested QoS: the QoS reference of the component of the template and the requested maximum bit rates (4 Mbps downlink, 1 Mbps uplink)',
                  component.get('qosReference') == PCF_QOS_REFERENCE and component.get('marBwDl') == '4 Mbps' and component.get('marBwUl') == '1 Mbps', str(component)[:300])
        run.check('n.pcf.pduset', 'the PDU Set QoS parameters (pduSetQosDl, pduSetQosUl) of the media component are not populated by the Media AF',
                  'pduSetQosDl' not in component and 'pduSetQosUl' not in component, str(component)[:300])
        run.check('n.pcf.events', 'the Media AF subscribed to the PCF notifications on the context: Service Data Flow QoS notification control and resources allocation outcome (successful and failed)',
                  {e.get('event') for e in (request.get('evSubsc') or {}).get('events', [])} >= {'QOS_NOTIF', 'SUCCESSFUL_RESOURCES_ALLOCATION', 'FAILED_RESOURCES_ALLOCATION'}, str(request.get('evSubsc'))[:300])
        run.note('alt-qos', 'the AF application session context in the PCF %s alternative QoS references (altSerReqs); the Policy Templates of this run all use the one QoS reference %s'
                 % ('holds' if (component.get('altSerReqs') or request.get('altSerReqs')) else 'holds no', PCF_QOS_REFERENCE))
        pcf_exchange = world.pcf('AF application session context at the PCF', 'GET', '/npcf-policyauthorization/v1/app-sessions/' + state['context']) if state['context'] else None
        conformance('the context as the PCF holds it', [pcf_exchange] if pcf_exchange else [], 'n.pcf.conformance')
        conformance('the creation of the Network Assistance Session', [collection_view(created)], 'n.conformance')

    @run.step('retrieve', 'The session is retrieved: 200 with the representation; the operations of the table answer only the methods of the table',
              '5.3.4.3, 9.4.2 and table 9.4.2-1 of TS 26.510', requires=['create'])
    def step_retrieve(run):
        shown = world.m5_json('retrieve the Network Assistance Session', 'GET', na_path(state['na']))
        run.equal('r.status', 'the client retrieves the session: 200 (OK)', 200, shown.status)
        run.check('r.body', 'the body is a representation of the requested resource: the session as it was created, with its identifier', shown.status == 200 and shown.json() == state['na_body'], shown.text[:300])
        collection = world.m5_json('a GET on the collection', 'GET', na_path(), negative=True)
        problem('r.collection', 'the collection of Network Assistance Sessions offers POST only: a GET is 405 (Method Not Allowed) with an error message body', collection, 405)
        run.check('r.collection.allow', 'the 405 answer lists the method that is allowed (POST) in the Allow header', 'POST' in collection.resp_headers.get('allow', ''), collection.resp_headers.get('allow', ''))
        post = world.m5_json('a POST on the session', 'POST', na_path(state['na']), {}, negative=True)
        problem('r.session', 'the session offers GET, PUT, PATCH and DELETE: a POST is 405 with an error message body', post, 405)
        run.check('r.session.allow', 'the 405 answer lists the methods that are allowed in the Allow header', {'GET', 'PUT', 'PATCH', 'DELETE'} <= {m.strip() for m in post.resp_headers.get('allow', '').split(',')}, post.resp_headers.get('allow', ''))
        rec_post = world.m5_json('a POST on the recommendation', 'POST', na_path(state['na'], 'recommendation'), {}, negative=True)
        problem('r.recommendation', 'the bit rate recommendation request offers GET only: a POST is 405 with an error message body', rec_post, 405)
        boost_get = world.m5_json('a GET on the delivery boost request', 'GET', na_path(state['na'], 'boost-request'), negative=True)
        problem('r.boost', 'the delivery boost request offers POST only: a GET is 405 with an error message body', boost_get, 405)
        unknown = world.m5_json('an unknown sub-resource', 'GET', na_path(state['na'], 'no-such-operation'), negative=True)
        problem('r.unknown', 'a sub-resource that the table does not have is 404 (Not Found) with an error message body', unknown, 404)
        conformance('retrieve', [shown], 'r.conformance')

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('recommendation', 'A bit rate recommendation is requested: 200 with a ClientPolicySpecification that is populated as the clause says',
              '5.3.4.4 and 9.4.2 of TS 26.510', requires=['create'])
    def step_recommendation(run):
        answer = world.m5_json('request a bit rate recommendation', 'GET', na_path(state['na'], 'recommendation'))
        body = answer.json() if answer.status == 200 else {}
        state['recommendation'] = recommendation_of(answer)
        run.equal('b.status', 'the Media AF answers the bit rate recommendation request with 200 (OK)', 200, answer.status)
        down = body.get('downlinkBitRates', {})
        run.check('b.downlink', 'for a downlink media delivery session the recommended minimum and maximum downlink bit rates are indicated in minimumRequestedBitRate and in the maximum of the downlinkBitRates object',
                  bool(down.get('minimumRequestedBitRate')) and bool(down.get('maximumRequestedBitRate')), str(body)[:300])
        low, high = mbps(down.get('minimumRequestedBitRate')), mbps(down.get('maximumRequestedBitRate'))
        run.check('b.order', 'the recommended minimum is not above the recommended maximum, and a unique recommended bit rate is set identically in both properties',
                  low is not None and high is not None and low <= high, str(down))
        run.check('b.omitted', 'minimumDesiredBitRate, desiredPacketLatency and desiredPacketLoss are not included in the ClientPolicySpecification object',
                  'minimumDesiredBitRate' not in down and 'minimumDesiredBitRate' not in body.get('uplinkBitRates', {}) and 'desiredPacketLatency' not in body and 'desiredPacketLossRate' not in body and 'desiredPacketLoss' not in body, str(body)[:300])
        run.check('b.uplink', 'the object also carries the mandatory uplinkBitRates, which the invoker ignores for a downlink session', isinstance(body.get('uplinkBitRates'), dict), str(body)[:300])
        run.check('b.bounds', 'the recommendation lies within what the session may have: not above the maximum that the Policy Template authorises (5 Mbps) and, with a requested QoS, not above the requested maximum (4 Mbps)',
                  high is not None and high <= 4e6, str(down))
        world.spec_issues.setdefault('na-recommendation-maximumbitrate', RECOMMENDATION_WORDING)
        retrieved = world.m5_json('retrieve the session again', 'GET', na_path(state['na']))
        run.check('b.in-session', 'the property recommendedQoS of the session is the recommendation that the operation returned',
                  retrieved.status == 200 and rates_of(retrieved.json().get('recommendedQoS')) == state['recommendation'], retrieved.text[:300])
        conformance('the recommendation', [answer], 'b.conformance')

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('boost', 'A delivery boost is requested: the Media AF asks the PCF for the higher bit rate, the recommendation follows, and the boost is temporary',
              '5.3.4.5 and 5.5.4 of TS 26.510; clause 4.0.5 of TS 26.501', requires=['recommendation'])
    def step_boost(run):
        before = state['recommendation']
        asked = world.m5_json('request a delivery boost', 'POST', na_path(state['na'], 'boost-request'))
        started = time.time()
        body = asked.json() if asked.status == 200 else {}
        run.equal('d.status', 'the delivery boost request is answered 200 (OK)', 200, asked.status)
        run.check('d.success', 'the body is an OperationSuccessResponse that says that the delivery boost was applied to the application flow (success true)', body.get('success') is True, asked.text[:200])
        component = context_component(state['context'])
        raised = mbps(component.get('marBwDl'))
        run.check('d.pcf', 'the boost reaches the PCF: the AF application session context asks for a higher maximum bit rate (marBwDl) than before (4 Mbps) and not above what the Policy Template authorises (5 Mbps)',
                  raised is not None and 4e6 < raised <= 5e6, str(component)[:300])
        after = world.m5_json('request a bit rate recommendation during the boost', 'GET', na_path(state['na'], 'recommendation'))
        higher = recommendation_of(after)
        run.check('d.recommendation', 'the bit rate recommendation follows the boost: the recommended maximum is higher than before it', (mbps(higher['max']) or 0) > (mbps(before['max']) or 1e12), '%s -> %s' % (before, higher))
        low = world.m5_json('request a delivery boost for a session whose template authorises less than the boost', 'POST', na_path(), session_body(state['template_low'], requested=False, port=UE_PORT_SRC + 1, session_id='na-delivery-session-2'))
        state['na_low'] = low.json().get('naSessionId', '') if low.status == 201 else ''
        run.equal('d.low.status', 'a session on the Policy Template that authorises 512 kbps is created without a requested QoS (201)', 201, low.status)
        refused = world.m5_json('boost above the template', 'POST', na_path(state['na_low'] or 'none', 'boost-request'), negative=True)
        problem('d.refused', 'a boost that the Media AF refuses (more than the Policy Template authorises) fails with 403 (Forbidden) and an error message body', refused, 403)
        deadline = time.time() + BOOST_PERIOD + 30
        back = None
        while time.time() < deadline:
            back = mbps(context_component(state['context']).get('marBwDl'))
            if back is not None and back <= 4e6:
                break
            time.sleep(1.0)
        run.check('d.temporary', 'the boost is temporary: after the boost period (%d s, an option of the Media AF) the context in the PCF asks for the bit rate of the session again (4 Mbps)' % BOOST_PERIOD,
                  back is not None and back <= 4e6, 'marBwDl after %.0f s: %s' % (time.time() - started, back))
        end = world.m5_json('request a bit rate recommendation after the boost', 'GET', na_path(state['na'], 'recommendation'))
        run.check('d.restored', 'the recommendation is the one of before the boost again', recommendation_of(end) == before, '%s -> %s' % (before, recommendation_of(end)))
        # the boost is validated against the OpenAPI file under its own path name
        problems = problems_of([boost_view(asked)])
        run.check('d.conformance', 'the delivery boost exchange conforms to the pinned OpenAPI file (the path is boost there, boost-request in table 9.4.2-1; recorded under the inconsistencies)', not problems, '; '.join(problems[:3]))
        world.spec_issues.setdefault('na-boost-path', BOOST_PATH_ISSUE)

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('update', 'The session is updated with PUT and PATCH: the PCF follows, a refused update leaves the session as it was, read-only properties are refused',
              '5.3.4.6 and 5.5.4 of TS 26.510', requires=['recommendation'])
    def step_update(run):
        replaced = world.m5_json('replace the requested QoS', 'PUT', na_path(state['na']), session_body(state['template_video'], downlink='3 Mbps'))
        body = replaced.json() if replaced.status == 200 else {}
        run.equal('u.status', 'a successful update returns 200 (OK)', 200, replaced.status)
        run.check('u.body', 'the response body is the current state of the resource: the new requested QoS (3 Mbps), the identifiers unchanged',
                  body.get('naSessionId') == state['na'] and (body.get('requestedQoS') or {}).get('downlinkBitRates', {}).get('maximumRequestedBitRate') == '3 Mbps', replaced.text[:300])
        component = context_component(state['context'])
        run.check('u.pcf', 'the update reaches the PCF: the maximum bit rate of the media component in the AF application session context is the new one (3 Mbps)', component.get('marBwDl') == '3 Mbps', str(component)[:300])
        rec = world.m5_json('recommendation after the update', 'GET', na_path(state['na'], 'recommendation'))
        run.check('u.recommendation', 'the bit rate recommendation follows the update: the recommended maximum is 3 Mbps', recommendation_of(rec)['max'] == '3 Mbps', str(recommendation_of(rec)))
        current = world.m5_json('retrieve', 'GET', na_path(state['na']))
        state['after_put'] = current.json() if current.status == 200 else {}
        same = world.m5_json('a replacement that changes nothing', 'PUT', na_path(state['na']), session_body(state['template_video'], downlink='3 Mbps'))
        run.check('u.nochange', 'an acceptable update that results in no change to the representation is answered 204 (No Content) with an empty body', same.status == 204 and not same.resp_body, '%s %s' % (same.describe(), same.text[:100]))
        patched = world.m5_json('a merge patch', 'PATCH', na_path(state['na']), {'requestedQoS': {'downlinkBitRates': {'maximumRequestedBitRate': '2 Mbps'}}}, content_type='application/merge-patch+json')
        run.check('u.patch', 'PATCH is accepted as an update: 200 (OK) with the new requested maximum (2 Mbps), which the PCF holds as well',
                  patched.status == 200 and patched.json().get('requestedQoS', {}).get('downlinkBitRates', {}).get('maximumRequestedBitRate') == '2 Mbps' and context_component(state['context']).get('marBwDl') == '2 Mbps',
                  '%s %s' % (patched.describe(), patched.text[:200]))
        before_refused = world.m5_json('retrieve', 'GET', na_path(state['na'])).json()
        above = world.m5_json('a requested QoS above the limits of the template', 'PUT', na_path(state['na']), session_body(state['template_video'], downlink='9 Mbps'), negative=True)
        problem('u.refused', 'an update that is not acceptable (a requested maximum above the 5 Mbps that the cited Policy Template authorises) fails with 400 (Bad Request) and an error message body', above, 400)
        run.check('u.kept', 'the session remained in the state immediately prior to the update operation, in the Media AF and at the PCF',
                  world.m5_json('retrieve', 'GET', na_path(state['na'])).json() == before_refused and context_component(state['context']).get('marBwDl') == '2 Mbps', str(before_refused)[:300])
        read_only = world.m5_json('an attempt to change a read-only property', 'PUT', na_path(state['na']), dict(session_body(state['template_video'], downlink='2 Mbps'), naSessionId='another-identifier'), negative=True)
        problem('u.read-only', 'an attempt to modify a read-only property (naSessionId) is rejected with 403 (Forbidden) and an error message body', read_only, 403)
        forbidden = world.m5_json('a Policy Template that does not permit the UE', 'PUT', na_path(state['na']), session_body(state['template_stranger'], downlink='2 Mbps'), negative=True)
        problem('u.forbidden', 'the Media AF forbids the use of the referenced Policy Template (the UE is not permitted in its charging specification): 403 (Forbidden) with an error message body', forbidden, 403)
        run.check('u.forbidden.kept', 'the session remained in the state immediately prior to the update operation', world.m5_json('retrieve', 'GET', na_path(state['na'])).json() == before_refused, '')
        world.spec_issues.setdefault('na-patch-body', PATCH_ISSUE)
        conformance('the updates (the response of the PATCH, and the PUT)', [replaced, view(patched, patched.url, 'm5-negative')], 'u.conformance')

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('refusals', 'Network Assistance Sessions that are not acceptable or are forbidden are refused and leave no session and no context in the PCF',
              '5.3.4.2 and 7.1.7 of TS 26.510', requires=['create'])
    def step_refusals(run):
        before = contexts()
        good = session_body(state['template_video'], port=UE_PORT_SRC + 7, session_id='na-delivery-session-refused')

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
            exchange = world.m5_json(label, 'POST', na_path(), document, negative=True)
            problem(key, label, exchange, status)
        transport = mutate(good, 'applicationFlowDescription', 'mediaTransportParameters', value={'transportProtocol': 'TCP', 'portNumber': 443})
        attempt('x.transport', 'a Network Assistance Session with mediaTransportParameters (the property shall be omitted): 400', transport, 400)
        attempt('x.above', 'a requested QoS outside the limits of the referenced Policy Template (9 Mbps above 5 Mbps): 400', session_body(state['template_video'], downlink='9 Mbps', port=UE_PORT_SRC + 7), 400)
        attempt('x.no-session', 'a request without sessionId: 400', mutate(good, 'sessionId', delete=True), 400)
        attempt('x.no-flow', 'a request without applicationFlowDescription: 400', mutate(good, 'applicationFlowDescription', delete=True), 400)
        attempt('x.both', 'a packetFilter and a domainName together (exactly one shall be populated): 400', mutate(good, 'applicationFlowDescription', 'domainName', value='as.example.com'), 400)
        attempt('x.component', 'a componentReference that the Policy Template does not have: 400', mutate(good, 'componentReference', value='audio'), 400)
        attempt('x.unknown-template', 'a policyTemplateId that names no Policy Template: 400', mutate(good, 'policyTemplateId', value='no-such-template'), 400)
        pending = world.m5_json('a Policy Template that is not READY', 'POST', na_path(), session_body(state['template_pending'], port=UE_PORT_SRC + 7), negative=True)
        run.note('pending', 'the Network Assistance clauses do not say that a Policy Template must be READY before a session may cite it (clause 5.3.4.2 names the forbidden use of a template, with the UE that the '
                 'charging specification does not permit as an example). The Media AF answered %s to a session that cites a template in the state PENDING (it keeps the rule of clause 5.3.3.2 of the Dynamic Policy API).' % pending.describe())
        attempt('x.stranger', 'a Policy Template whose charging specification does not permit the UE: 403 (Forbidden)', session_body(state['template_stranger'], port=UE_PORT_SRC + 7), 403)
        missing = world.m5_json('a Provisioning Session that does not exist', 'POST', '/provisioning-sessions/00000000-0000-4000-8000-000000000000/network-assistance-sessions', good, negative=True)
        problem('x.no-ps', 'a session for a Provisioning Session that does not exist: 404 (Not Found) with an error message body', missing, 404)
        typed = world.m5_raw('another media type', 'POST', na_path(), {'Content-Type': 'text/plain'}, b'x', negative=True)
        problem('x.media-type', 'a body of another media type than application/json: 415 with an error message body', typed, 415)
        syntax = world.m5_raw('a body that is not JSON', 'POST', na_path(), {'Content-Type': 'application/json'}, b'{"sessionId": ', negative=True)
        problem('x.syntax', 'a body that is not JSON: 400 with an error message body', syntax, 400)
        run.check('x.pcf', 'none of the refused requests created an AF application session context in the PCF', contexts() == before, 'contexts: %s' % list(contexts()))
        # an acceptable request that the 5G System cannot serve: the flow of a UE that the core does not know
        unknown_ue = world.m5_json('a flow of a UE that the 5G System has no PDU session for', 'POST', na_path(), dict(good, applicationFlowDescription=flow(source='10.45.7.7')), negative=True)
        problem('x.unknown-ue', 'an acceptable request for a flow of a UE address that the 5G System has no PDU session for: the Media AF is unable to provision the resources: 500 (Internal Server Error) with an error message body', unknown_ue, 500)
        # a QoS reference that the PCF does not know
        unknown_qos = cli('create a Policy Template with a QoS reference that the PCF does not have', 'policy', 'create', world.m1_address, state['session'],
                          write_json('na-unknown-qos.json', dict(qos_template('na-unknown'), qoSSpecifications=[dict(qos_template('na-unknown')['qoSSpecifications'][0], qosReference='no-such-qos-reference')])))
        template = unknown_qos.last.json().get('policyTemplateId', '') if unknown_qos.last.status == 201 else ''
        world.operator_state('the operator validates it', state['session'], template, 'READY')
        refused = world.m5_json('a session whose QoS reference the PCF does not accept', 'POST', na_path(), session_body(template, port=UE_PORT_SRC + 7), negative=True)
        problem('x.pcf-refuses', 'the PCF does not accept the AF application session context: the create operation fails with 500 (Internal Server Error) and an error message body', refused, 500)
        run.check('x.pcf-none', 'the refused creations left no AF application session context in the PCF', contexts() == before, 'contexts: %s' % list(contexts()))
        again = world.m5_json('the flow of the known UE afterwards', 'POST', na_path(), session_body(state['template_video'], port=UE_PORT_SRC + 8, session_id='na-delivery-session-3'))
        run.equal('x.uncreated', 'the refused sessions remained uncreated: an acceptable session for the same UE is created afterwards (201)', 201, again.status)
        state['na3'] = again.json().get('naSessionId', '') if again.status == 201 else ''

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('domain', 'A flow described by the domain name of a Media AS: the context in the PCF carries the Application Identifier of the Provisioning Session, not a flow description',
              '5.3.4.2 and 5.5.4 of TS 26.510', requires=['create'])
    def step_domain(run):
        document = {'sessionId': 'na-delivery-session-domain', 'applicationFlowDescription': {'filterMethod': 'DOMAIN_NAME', 'mediaType': 'VIDEO', 'domainName': 'as.example.com'}}
        without = world.m5_json('a domain name flow from a client whose address the Media AF does not know', 'POST', na_path(), document, negative=True)
        run.note('domain-no-address', 'the clauses do not say where the UE of a flow described by a domain name comes from. Without the header that a trusted proxy fills (%s, maf.ueAddressHeader) the Media AF answered %s'
                 % (UE_ADDRESS_HEADER, without.describe()))
        created = world.m5_raw('create with the proxy header', 'POST', na_path(), {'Content-Type': 'application/json', UE_ADDRESS_HEADER: ue}, json.dumps(document).encode())
        body = created.json() if created.status == 201 else {}
        state['na_domain'] = body.get('naSessionId', '')
        run.equal('f.status', 'a Network Assistance Session whose flow is described by a domain name is created (201) when the address of the UE is known', 201, created.status)
        components = [c for c in components_of(state['context']) if c.get('afAppId')]
        run.check('f.appid', 'the AF application session context carries the Application Identifier of the Provisioning Session (%s) as the reference to the PFD of the domain name' % APP_ID,
                  any(c.get('afAppId') == APP_ID for c in components), 'components with an afAppId: %s' % str(components)[:300])
        run.check('f.noflow', 'the media component of the domain name flow has no flow description (the domain name is not an IP flow template)',
                  bool(components) and all(not flow_descriptions(c) for c in components), str(components)[:300])
        conformance('the domain name flow', [collection_view(created)], 'f.conformance')

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('destroy', 'The sessions are destroyed: 204, the context leaves the PCF with the last session, and the destroyed session is gone',
              '5.3.4.7 and 5.5.4 of TS 26.510', requires=['update', 'refusals', 'boost'])
    def step_destroy(run):
        owners = [state[k] for k in ('na_low', 'na3', 'na_domain') if state.get(k)]
        for identifier in owners:
            world.m5_json('destroy a session', 'DELETE', na_path(identifier))
        held = contexts()
        run.check('y.shared', 'a session that is destroyed while another one of the same media delivery session exists leaves the AF application session context in the PCF', bool(held), 'contexts: %s' % list(held))
        destroyed = world.m5_json('destroy the first session', 'DELETE', na_path(state['na']))
        run.equal('y.status', 'destroying the Network Assistance Session returns 204 (No Content) with an empty body', (204, b''), (destroyed.status, destroyed.resp_body))
        time.sleep(0.5)
        run.check('y.pcf', 'the AF application session context is destroyed in the PCF (the last session of the media delivery session is gone)', not contexts(), 'contexts at the PCF: %s' % list(contexts()))
        gone = world.m5_json('the destroyed session', 'GET', na_path(state['na']), negative=True)
        problem('y.gone', 'a later operation on the destroyed session gets 410 (Gone) or else 404 (Not Found) with an error message body', gone, gone.status if gone.status in (404, 410) else 410)
        twice = world.m5_json('destroy it again', 'DELETE', na_path(state['na']), negative=True)
        run.check('y.twice', 'destroying it again gets 410 (Gone) or else 404 (Not Found) with an error message body', twice.status in (404, 410) and twice.content_type == 'application/problem+json', twice.describe())
        rec = world.m5_json('a recommendation for the destroyed session', 'GET', na_path(state['na'], 'recommendation'), negative=True)
        run.check('y.recommendation', 'a bit rate recommendation for the destroyed session gets 410 (Gone) or else 404 (Not Found) with an error message body', rec.status in (404, 410) and rec.content_type == 'application/problem+json', rec.describe())
        conformance('destroy', [destroyed], 'y.conformance')

    @run.step('template-destroy', 'Destroying a Policy Template reverts the sessions that use it: the context leaves the PCF',
              '5.2.7.6 of TS 26.510', requires=['destroy'])
    def step_template_destroy(run):
        created = world.m5_json('create a session for the template again', 'POST', na_path(), session_body(state['template_video'], session_id='na-delivery-session-4'))
        state['na4'] = created.json().get('naSessionId', '') if created.status == 201 else ''
        run.equal('t.created', 'a session on the Policy Template is created (201)', 201, created.status)
        run.check('t.held', 'the PCF holds the context of that session', len(contexts()) == 1, str(list(contexts())))
        deleted = cli('destroy the Policy Template', 'policy', 'delete', world.m1_address, state['session'], state['template_video'])
        run.check('t.status', 'destroying the Policy Template returns 204 (No Content) with an empty body', deleted.code == 0 and deleted.last.status == 204 and not deleted.last.resp_body, deleted.last.describe())
        time.sleep(0.5)
        run.check('t.pcf', 'the active session reverts to the default network QoS: the AF application session context is gone from the PCF', not contexts(), 'contexts at the PCF: %s' % list(contexts()))
        shown = world.m5_json('the session of the destroyed template', 'GET', na_path(state['na4']), negative=True)
        run.check('t.gone', 'the session that cited the destroyed Policy Template no longer exists: 410 (Gone) or else 404 (Not Found) with an error message body', shown.status in (404, 410) and shown.content_type == 'application/problem+json', shown.describe())

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('n2', 'The held UE is released: what the 5G core did with the policy towards the gNB is recorded',
              '5.5.4 of TS 26.510 (the PCC rule in the 5G System)', requires=['create'])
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
        run.check('z.n2', 'the 5G System acted on the Network Assistance Sessions: the gNB received PDU Session Resource Modify requests for the QoS flow of the PDU session (the PCC rule created by the PCF reached the SMF and the AMF)',
                  bool(modifies) and int(modifies.group(1)) >= 1, text)
