# Feature 10: AF-based Network Assistance (Provider, Media AF, real PCF of an Open5GS core)

Written by `run.sh` from the real run of 2026-12-31 01:41:37 CET (37 s). Nothing in this file is typed in by hand.

## What was tested

| Item | Version |
|---|---|
| TS 26.510 | V19.2.0 (M5 Network Assistance and Service Access Information, 5GC policy control for Network Assistance, M1 Policy Templates) |
| TS 26.501 | V19.4.0 (the network assistance feature) |
| TS 29.514 | V19.8.0 (Npcf_PolicyAuthorization) |
| TS 29.571 | V19.8.0 (ProblemDetails, OpenAPI) |
| Media Application Provider | work/rev-prov 68183fa95296 |
| Media AF | d30c82c (the daemons are a copy of wt/fix-bind/build at d30c82c, made on 2026-12-31, with the service consumers at ae4fd0d; open5gs-mafd relinked with the mqtt option: libmosquitto 2.0.22, all other objects from the same build) |
| Media AS | work/rev-as2 fb3b30fcfa25 |
| Origin | work/rev-origin 0b7f82a7ba79 |
| conformance tests | work/integrate c281a6aca89e (uncommitted changes) |
| OpenResty | nginx version: openresty/1.31.9.1 |

## Steps

| Step | What the specification demands | Clauses | Checks | Result | Rows proven | Commit |
|---|---|---|---|---|---|---|
| 1 | The 5G core is up: the PCF is registered at the NRF and knows the PDU session of the UE; the Media AF is registered and finds the PCF | 5.5.1, 5.5.4 of TS 26.510 | 3 of 3 | pass | - | c281a6aca89e |
| 2 | The Provider provisions a session and Policy Templates; the Service Access Information at M5 offers Network Assistance at the Media AF addresses | 5.3.2.3, 5.3.4.1, 9.2.3.1 and 9.4.2 of TS 26.510 | 10 of 10 | pass | `b89a807350cc`, `075036cbb43f` | c281a6aca89e |
| 3 | A Network Assistance Session is created: 201 with the resource, and the Media AF creates the AF application session context in the real PCF | 5.3.4.2, 5.5.4 and 9.4.3.1 of TS 26.510; clause 4.2.2 of TS 29.514 | 12 of 12 | pass | `788fae717453`, `f9e05a2ec316`, `255ab742e7a7`, `c9384f7e1960`, `5f009c6eb87f`, `c0fbeab58faa`, `8b955be4f394` | c281a6aca89e |
| 4 | The session is retrieved: 200 with the representation; the operations of the table answer only the methods of the table | 5.3.4.3, 9.4.2 and table 9.4.2-1 of TS 26.510 | 10 of 10 | pass | `bbdd1bf3d726`, `be2d7abb746d`, `32e859a5182f`, `491d73de082e`, `f38a4740ffea`, `f9e05a2ec316`, `c88b7b252f90`, `18c7d7d072f8`, `37c297c541d5`, `fb7505cfaf6a`, `a0d2dd0f1579` | c281a6aca89e |
| 5 | A bit rate recommendation is requested: 200 with a ClientPolicySpecification that is populated as the clause says | 5.3.4.4 and 9.4.2 of TS 26.510 | 8 of 8 | pass | `2b91480f6e7f`, `18c7d7d072f8`, `37c297c541d5`, `491d73de082e`, `ba1681c2e9f8` | c281a6aca89e |
| 6 | A delivery boost is requested: the Media AF asks the PCF for the higher bit rate, the recommendation follows, and the boost is temporary | 5.3.4.5 and 5.5.4 of TS 26.510; clause 4.0.5 of TS 26.501 | 9 of 9 | pass | `47bc7663b36a`, `fb7505cfaf6a`, `a0d2dd0f1579`, `491d73de082e` | c281a6aca89e |
| 7 | The session is updated with PUT and PATCH: the PCF follows, a refused update leaves the session as it was, read-only properties are refused | 5.3.4.6 and 5.5.4 of TS 26.510 | 12 of 12 | pass | `656d53924bf6`, `fa3a55db6823`, `dcd1eda79bd3`, `f38a4740ffea`, `189923622864` | c281a6aca89e |
| 8 | Network Assistance Sessions that are not acceptable or are forbidden are refused and leave no session and no context in the PCF | 5.3.4.2 and 7.1.7 of TS 26.510 | 16 of 16 | pass | `eb6d22291437`, `255ab742e7a7`, `4bcc03167b52` | c281a6aca89e |
| 9 | A flow described by the domain name of a Media AS: the context in the PCF carries the Application Identifier of the Provisioning Session, not a flow description | 5.3.4.2 and 5.5.4 of TS 26.510 | 4 of 4 | pass | `c0fbeab58faa` | c281a6aca89e |
| 10 | The sessions are destroyed: 204, the context leaves the PCF with the last session, and the destroyed session is gone | 5.3.4.7 and 5.5.4 of TS 26.510 | 7 of 7 | pass | `841577581f16`, `66f237ec1bba`, `f38a4740ffea`, `fec590b94cc5` | c281a6aca89e |
| 11 | Destroying a Policy Template reverts the sessions that use it: the context leaves the PCF | 5.2.7.6 of TS 26.510 | 5 of 5 | pass | - | c281a6aca89e |
| 12 | The held UE is released: what the 5G core did with the policy towards the gNB is recorded | 5.5.4 of TS 26.510 (the PCC rule in the 5G System) | 2 of 2 | pass | - | c281a6aca89e |

## Checks that failed

None.

## Rows

A row is proven when every check that names it passed in this run. Row ids, cards, levels and verdicts are those of the requirement packets and the verdict files of the audit (read only).

| Row | Card | Level | Audit verdict | Requirement (cut) | Step | Result | Commit |
|---|---|---|---|---|---|---|---|
| `075036cbb43f` | 122 | shall | implemented | Property name: serverAddresses / Type: array(AbsoluteUrl) / Cardinality: 1..1 / Description: A list of Medi... | 2 | pass | c281a6aca89e |
| `b89a807350cc` | 122 | may | implemented | **networkAssistanceConfiguration object.** “Property name: networkAssistanceConfiguration / Type: object /... | 2 | pass | c281a6aca89e |
| `255ab742e7a7` | 41 | shall | implemented | The POST HTTP method shall be used for this purpose and the request message body shall be a Network Assista... | 3, 8 | pass | c281a6aca89e |
| `5f009c6eb87f` | 103 | shall | implemented | The information in the AppSessionContextReqData shall be derived from the application flow descriptions in... | 3 | pass | c281a6aca89e |
| `788fae717453` | 103 | shall | implemented | Operation name: Create Network Assistance Session resource / Allowed HTTP method(s): POST / Description: Pr... | 3 | pass | c281a6aca89e |
| `8b955be4f394` | 41 | shall | implemented | The POST HTTP method shall be used for this purpose and the request message body shall be a Network Assista... | 3 | pass | c281a6aca89e |
| `c0fbeab58faa` | 38 | shall | implemented | Depending on the ApplicationFlowDescripton objects in the received Network Assistance Session resource repr... | 3, 9 | pass | c281a6aca89e |
| `c9384f7e1960` | 41 | shall | implemented | The response message body shall be a representation of the current state of the Network Assistance Session... | 3 | pass | c281a6aca89e |
| `f9e05a2ec316` | 484 | describes | implemented | **network-assistance-sessions Network Assistance Sessions collection.** “HTTP request path element hierarch... | 3, 4 | pass | c281a6aca89e |
| `18c7d7d072f8` | 484 | describes | implemented | **recommendation Bit rate recommendation request operation.** “HTTP request path element hierarchy: recomme... | 4, 5 | pass | c281a6aca89e |
| `32e859a5182f` | 41 | describes | implemented | Operation name: Retrieve Network Assistance Session resource / Sub-resource path: {naSessionId} / Allowed H... | 4 | pass | c281a6aca89e |
| `37c297c541d5` | 41 | describes | implemented | **Bit rate recommendation request {naSessionId}/recommendation.** “Operation name: Bit rate recommendation... | 4, 5 | pass | c281a6aca89e |
| `491d73de082e` | 103 | shall | implemented | In each case, the sub-resource path specified in the second column of the table shall be appended to the UR... | 4, 5, 6 | pass | c281a6aca89e |
| `a0d2dd0f1579` | 41 | describes | implemented | **Delivery boost request {naSessionId}/boost-request.** “Operation name: Delivery boost request / Sub-resou... | 4, 6 | pass | c281a6aca89e |
| `bbdd1bf3d726` | 41 | shall | implemented | The HTTP GET method shall be used for this purpose, citing the resource identifier of the target Network As... | 4 | pass | c281a6aca89e |
| `be2d7abb746d` | 103 | may | implemented | The following procedures are followed by the Media Session Handler or Media AS (whichever is acting as Netw... | 4 | pass | c281a6aca89e |
| `c88b7b252f90` | 103 | describes | implemented | Table 9.4.2-1 below specifies the operations and the corresponding HTTP methods that are supported by this... | 4 | pass | c281a6aca89e |
| `f38a4740ffea` | 484 | describes | implemented | **{naSessionId} Network Assistance Session resource.** “HTTP request path element hierarchy: {naSessionId}... | 4, 7, 10 | pass | c281a6aca89e |
| `fb7505cfaf6a` | 484 | describes | implemented | **boost Delivery boost request operation.** “HTTP request path element hierarchy: boost / Description: Deli... | 4, 6 | pass | c281a6aca89e |
| `2b91480f6e7f` | 41 | may | implemented | The following procedures are followed by the Media Session Handler or Media AS (whichever is acting as Netw... | 5 | pass | c281a6aca89e |
| `ba1681c2e9f8` | 41 | shall not | implemented | The optional properties minimumDesiredBitRate, desiredPacketLatency and desiredPacketLoss shall not be incl... | 5 | pass | c281a6aca89e |
| `47bc7663b36a` | 41 | may | implemented | The following procedures are followed by the Media Session Handler or Media AS (whichever is acting as Netw... | 6 | pass | c281a6aca89e |
| `189923622864` | 41 | shall | implemented | In this case, the Network Assistance Session resource shall remain in the state immediately prior to the up... | 7 | pass | c281a6aca89e |
| `656d53924bf6` | 41 | describes | implemented | Operation name: Update Network Assistance Session resource / Sub-resource path: {naSessionId} / Allowed HTT... | 7 | pass | c281a6aca89e |
| `dcd1eda79bd3` | 103 | may | implemented | The following procedures are followed by the Media Session Handler or Media AS (whichever is acting as Netw... | 7 | pass | c281a6aca89e |
| `fa3a55db6823` | 41 | shall | implemented | The HTTP PUT or PATCH methods shall be used for this purpose, citing the resource identifier of an existing... | 7 | pass | c281a6aca89e |
| `4bcc03167b52` | 41 | shall | implemented | In this case, the Network Assistance Session resource shall remain in an uncreated state in the Media AF. | 8 | pass | c281a6aca89e |
| `eb6d22291437` | 41 | shall | implemented | The POST HTTP method shall be used for this purpose and the request message body shall be a Network Assista... | 8 | pass | c281a6aca89e |
| `66f237ec1bba` | 41 | describes | implemented | **Destroy Network Assistance Session {naSessionId}.** “Operation name: Destroy Network Assistance Session /... | 10 | pass | c281a6aca89e |
| `841577581f16` | 41 | shall | implemented | The HTTP DELETE method shall be used for this purpose, citing the resource identifier of the target Network... | 10 | pass | c281a6aca89e |
| `fec590b94cc5` | 41 | should | implemented | Any subsequent operations citing the resource identifier of a destroyed Network Assistance Session should r... | 10 | pass | c281a6aca89e |

## Observations that no sentence of the pinned clauses demands

Implementation choices of the components and gaps of the specification that the run saw; they are neither a pass nor a failure.

- step provision, `sai-slash`: the clause says that each address is an opaque URL up to and including the apiVersion path element; it does not say whether a slash may follow it. The Media AF gives ['http://127.0.0.24:17781/3gpp-maf-session-handling/v1/']; the sub-resource paths of table 9.4.2-1 have no leading slash, so such an address followed by a sub-resource path is a correct URL.
- step create, `alt-qos`: the AF application session context in the PCF holds no alternative QoS references (altSerReqs); the Policy Templates of this run all use the one QoS reference test-video
- step refusals, `pending`: the Network Assistance clauses do not say that a Policy Template must be READY before a session may cite it (clause 5.3.4.2 names the forbidden use of a template, with the UE that the charging specification does not permit as an example). The Media AF answered POST /3gpp-maf-session-handling/v1/provisioning-sessions/debf285c-04b2-41f2-b6a1-033232de8a36/network-assistance-sessions -> 403 to a session that cites a template in the state PENDING (it keeps the rule of clause 5.3.3.2 of the Dynamic Policy API).
- step domain, `domain-no-address`: the clauses do not say where the UE of a flow described by a domain name comes from. Without the header that a trusted proxy fills (X-Forwarded-For, maf.ueAddressHeader) the Media AF answered POST /3gpp-maf-session-handling/v1/provisioning-sessions/debf285c-04b2-41f2-b6a1-033232de8a36/network-assistance-sessions -> 500
- step n2, `n2`: N2 messages that the gNB of the test program received from the core after the UE registered: PDUSessionResourceModifyRequest: 10, other N2 messages: 0

## Inconsistencies in the pinned specifications met by this run

The run follows the text of the clause and does not count these against the components.

- `na-bitrate-desired-required`: TS26510_CommonData.yaml (UnidirectionalBitRateSpecification) requires minimumDesiredBitRate, but table 7.3.3.5-1 of TS 26.510 gives it the cardinality 0..1, and clause 5.3.4.4 says that the optional properties minimumDesiredBitRate, desiredPacketLatency and desiredPacketLoss shall not be included in the ClientPolicySpecification object of a bit rate recommendation. The tests follow the table and the clause: a recommendation (and the recommendedQoS property of a session) has no minimumDesiredBitRate, and that is not held against the Media AF.
- `na-boost-path`: TS26510_Maf_SessionHandling_NetworkAssistance.yaml and table 9.1-1 of TS 26.510 name the sub-resource of the delivery boost request boost, but table 9.4.2-1 of the same clause 9.4.2 names it boost-request. The tests send the request to boost-request (the table of the clause that specifies the operation) and validate the exchange against the file with the path boost.
- `na-collection-slash`: TS26510_Maf_SessionHandling_NetworkAssistance.yaml names the path of the Network Assistance Sessions collection with a slash at the end (.../network-assistance-sessions/), table 9.1-1 of TS 26.510 names the path element network-assistance-sessions. The tests send the creation without the slash and validate the exchange against the file with it.
- `na-patch-body`: TS26510_Maf_SessionHandling_NetworkAssistance.yaml gives the request body of PATCH the schema of the whole Network Assistance Session resource, with its required properties, so a JSON merge patch (RFC 7396) that carries only the properties that change does not validate against it. The tests validate the PUT exchange and the responses, not the body of the merge patch.
- `na-recommendation-maximumbitrate`: Clause 5.3.4.4 of TS 26.510 says that the recommended maximum downlink bit rate is indicated in the property maximumBitRate of the downlinkBitRates object; the type UnidirectionalBitRateSpecification (table 7.3.3.5-1 and the OpenAPI file) has maximumRequestedBitRate and no maximumBitRate. The tests read maximumRequestedBitRate.

## What this test cannot prove here

- The notifications of the Network Assistance Session on the MQTT notification channel (TS 26.510 clauses 5.3.4.2, 5.3.4.7 and 10.2: the sub-topic of the session, NOTIFICATION_NETWORK_ASSISTANCE_SESSION, no message after the destroy) are not exercised: no MQTT broker is in this chain (the broker of the feature on the notification channel is in another branch of this repository). The rows that need it are 3dda116f741c, a9474b1e87e8, 230e0b610edb and f3909f505451.
- The uplink variant of the bit rate recommendation (row 461a68d7f1e1, uplinkBitRates of an uplink media delivery session) belongs to uplink media streaming, which is not part of this work.
- The 5G core is the Open5GS core of the build tree with a simulated gNB and UE: radio quality of service, a throughput estimation from real traffic and the behaviour of a real UE or RAN are not proven. The specifications define no throughput estimation (TS 26.501 clause 5.9.2 leaves it to the 5GMSd AF), so the value of a recommendation is checked only against what the clauses bound (the properties, the requested QoS and the limits of the Policy Template).
- The NEF alternative (Nnef_AFSessionWithQoS, clause 5.5.4 method B) and the notifications that the PCF sends to the Media AF about the QoS in force (QoS notification control, resources allocation outcome) are not exercised: the Open5GS PCF does not report a QoS change in this run.
- The Media Session Handler of the Android client is not run: the client at M5 is a plain HTTP client that builds the requests from the pinned OpenAPI files. M1, M5 and the management interface run over plain HTTP without OAuth 2.0 access tokens.
- The Application Identifier and the Packet Flow Description for a flow described by a domain name (clause 5.3.4.2) are checked only as far as the Media AF puts the Application Identifier in the AF application session context; the provisioning of the PFD in the 5G core (Nnef_PFDmanagement) is not run.
