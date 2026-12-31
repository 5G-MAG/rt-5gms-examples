# Feature 2: dynamic policy and Background Data Transfer (Provider, Media AF, real PCF of an Open5GS core)

Written by `run.sh` from the real run of 2026-12-31 01:38:36 CET (30 s). Nothing in this file is typed in by hand.

## What was tested

| Item | Version |
|---|---|
| TS 26.510 | V19.2.0 (M1 Policy Templates, M5 Dynamic Policy and Service Access Information, 5GC policy control) |
| TS 26.512 | V19.3.0 (references) |
| TS 29.554 | V19.2.1 (Npcf_BDTPolicyControl) |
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
| 1 | The 5G core is up: the PCF is registered at the NRF and knows the PDU session of the UE; the Media AF is registered and finds the PCF | 5.5.1, 5.5.3.1 of TS 26.510 | 4 of 4 | pass | - | c281a6aca89e |
| 2 | The Provider creates a Policy Template with a BDT specification; the Media AF creates the Background Data Transfer policy in the real PCF for the window | 5.2.7.2, 5.2.7.3, 8.7.3.1, 8.7.3.2 and 5.5.2 of TS 26.510; clauses 4.2.2 and 5.3.2 of TS 29.554 | 16 of 16 | pass | `2f2c5cd14db3`, `c8adff4b8566`, `6a40a9903bfd`, `f52386346fbd`, `7a8d7057c247`, `59c9ad51066e`, `04c8b99dd66b`, `b6294d3da55f`, `6194e3c79d1d`, `85caffad1ba7`, `4635500b8840`, `532544029623`, `aa7695d70818`, `ef65bdfc35ea`, `15819e775354`, `c7d7041afa23` | c281a6aca89e |
| 3 | A Dynamic Policy Instance cannot instantiate a Policy Template that is not READY; the operator validates, the template becomes READY | 5.2.7.2, 5.2.7.4 and 5.3.3.2 of TS 26.510 | 7 of 7 | pass | `5205eef0d378`, `2bd889a2538c`, `6da2a9f7d16f`, `d5b7a6e1d47b`, `89b4b94dd607` | c281a6aca89e |
| 4 | The Service Access Information at M5 binds the READY Policy Template and offers its BDT window as the PCF will allow it | 5.3.2.1 and 9.2.3.1 of TS 26.510 | 6 of 6 | pass | `016400ea6ef3`, `b4a0663e3821`, `d6962053a5cc`, `312e17ee7df3`, `7dfa0631dc9b`, `20403955eba5`, `c25245d4a717` | c281a6aca89e |
| 5 | A Dynamic Policy Instance of the BDT template is admitted for the offered window; the quota of one UE per window is enforced | 5.3.3.2, 5.3.3.5, 5.5.3.2 and 9.3.3.3 of TS 26.510 | 9 of 9 | pass | `19b37641ee18`, `5ed04ba4d57d`, `d4400233711f`, `2bd889a2538c`, `84a9db8a1bf4` | c281a6aca89e |
| 6 | A QoS Policy Template is validated and instantiated for the UE: the Media AF creates the AF application session context in the real PCF | 5.2.7.1, 5.3.3.2, 5.5.3.1 of TS 26.510; clause 4.2.2 of TS 29.514 | 13 of 13 | pass | `19b37641ee18`, `5ed04ba4d57d`, `367089d6666a`, `991d4828fe9b`, `f6c30d07fd5f`, `db5596f0b076`, `1895d025ce4c`, `a3211b44ee89`, `dc637ddd350e`, `7b7fb6ee4eb7`, `ae54d67feb56`, `586d553e1ef4`, `19123154149a`, `945239713c3b`, `cf2eee5f72a0` | c281a6aca89e |
| 7 | Destroying the Dynamic Policy Instance removes the AF application session context from the PCF | 5.3.3.5 and 5.5.3.1 of TS 26.510 | 6 of 6 | pass | `86f764357cda`, `121b9c14deb7`, `0af871973cd2`, `bca555061f0c`, `84a9db8a1bf4` | c281a6aca89e |
| 8 | Destroying a Policy Template reverts the Dynamic Policy Instances that use it: the context leaves the PCF | 5.2.7.6 of TS 26.510 | 7 of 7 | pass | `44992b89a0d3`, `107a0d2e3ed9` | c281a6aca89e |
| 9 | M1: a Policy Template that breaks the table of its type is refused with 400 and an error message body, and nothing reaches the PCF | 5.2.7.3, 7.1.7, 8.7.3.1 and 8.7.3.2 of TS 26.510 | 13 of 13 | pass | `8340cd50343c`, `0895bdfebb08`, `2ede4af1376d`, `c450d2b5225a`, `2cf12040aaab`, `4abeda2400c3`, `c108786d1941` | c281a6aca89e |
| 10 | M5: Dynamic Policy Instances that are not acceptable or are forbidden are refused and leave nothing in the PCF | 5.3.3.2 and 7.1.7 of TS 26.510 | 14 of 14 | pass | `95a9eeefb84d`, `2bd889a2538c`, `6da2a9f7d16f`, `9e6a40628c2b` | c281a6aca89e |
| 11 | The PCF refuses what the Media AF asks: the Media AF answers 500 and leaves the resource uncreated | 5.2.7.3 and 5.3.3.2 of TS 26.510 | 5 of 5 | pass | `cc54ae23e395`, `820d3639536b`, `9e6a40628c2b`, `6da2a9f7d16f` | c281a6aca89e |
| 12 | The PCF is not there: the create operations fail with 500 and the Media AF goes on answering | 5.2.7.3 and 5.3.3.2 of TS 26.510 | 3 of 3 | pass | `cc54ae23e395`, `9e6a40628c2b` | c281a6aca89e |
| 13 | The held UE is released: what the 5G core did with the policy towards the gNB is recorded | 5.3.3.2 of TS 26.510 (the PCC rule in the 5G System) | 2 of 2 | pass | `1555c5402f27` | c281a6aca89e |

## Checks that failed

None.

## Rows

A row is proven when every check that names it passed in this run. Row ids, cards, levels and verdicts are those of the requirement packets and the verdict files of the audit (read only).

| Row | Card | Level | Audit verdict | Requirement (cut) | Step | Result | Commit |
|---|---|---|---|---|---|---|---|
| `04c8b99dd66b` | 43 | shall | implemented | The Media AF shall indicate the current state of a Policy Template in the Policy Template resource in machi... | 2 | pass | c281a6aca89e |
| `15819e775354` | 469 | shall | implemented | When a Policy Template is provisioned that specifies a new Background Data Transfer policy by including the... | 2 | pass | c281a6aca89e |
| `2f2c5cd14db3` | 198 | shall | implemented | In that case, it shall return a 201 (Created) HTTP response message and the URL of the newly created resour... | 2 | pass | c281a6aca89e |
| `4635500b8840` | 197 | shall | implemented | When a Policy Template is provisioned that specifies a new Background Data Transfer policy by including the... | 2 | pass | c281a6aca89e |
| `532544029623` | 198 | shall | implemented | If the Policy Template includes the bdtSpecification property, the Media AF shall attempt to create a serie... | 2 | pass | c281a6aca89e |
| `59c9ad51066e` | 363 | may | implemented | **state string enum.** “Property: state / Type: string enum / Cardinality: 1..1 / Usage: C: RO R: RO U: RO... | 2 | pass | c281a6aca89e |
| `6194e3c79d1d` | 205 | shall | implemented | The request URL shall be a well-known sub-resource of the Provisioning Session resource representing its Po... | 2 | pass | c281a6aca89e |
| `6a40a9903bfd` | 205 | shall | implemented | The response message body shall be a representation of the current state of the Policy Template resource (s... | 2 | pass | c281a6aca89e |
| `7a8d7057c247` | 205 | shall | implemented | Policy Templates require Media Delivery System operator verification, and a Policy Template resource that i... | 2 | pass | c281a6aca89e |
| `85caffad1ba7` | 205 | shall | implemented | The HTTP request message body shall be a Policy Template resource representation, as specified in clause 8.... | 2 | pass | c281a6aca89e |
| `aa7695d70818` | 469 | shall | implemented | When a Policy Template is provisioned that specifies a new Background Data Transfer policy by including the... | 2 | pass | c281a6aca89e |
| `b6294d3da55f` | 363 | shall | implemented | **stateReason ProblemDetails.** “Property: stateReason / Type: ProblemDetails / Cardinality: 1..1 / Usage:... | 2 | pass | c281a6aca89e |
| `c7d7041afa23` | 205 | shall | implemented | The individual Background Data Transfer policy associated with each time window shall be created prior to t... | 2 | pass | c281a6aca89e |
| `c8adff4b8566` | 43 | shall | implemented | If the procedure is successful, the Media AF shall generate a resource identifier to uniquely identify the... | 2 | pass | c281a6aca89e |
| `ef65bdfc35ea` | 469 | shall | implemented | When a Policy Template is provisioned that specifies a new Background Data Transfer policy by including the... | 2 | pass | c281a6aca89e |
| `f52386346fbd` | 363 | shall | implemented | **externalReference string.** “Property: externalReference / Type: string / Cardinality: 1..1 / Usage: C: R... | 2 | pass | c281a6aca89e |
| `2bd889a2538c` | 198 | shall | implemented | If the request is acceptable but the Media AF forbids the instantiation of the referenced Policy Template,... | 3, 5, 10 | pass | c281a6aca89e |
| `5205eef0d378` | 43 | shall | implemented | The Media AF shall verify the status of a Policy Template resource prior to allowing a Dynamic Policy Insta... | 3 | pass | c281a6aca89e |
| `6da2a9f7d16f` | 205 | shall | implemented | In this case, the Dynamic Policy Instance resource shall remain in an uncreated state in the Media AF. | 3, 10, 11 | pass | c281a6aca89e |
| `89b4b94dd607` | 198 | shall | implemented | Policy Templates require Media Delivery System operator verification, and a Policy Template resource that i... | 3 | pass | c281a6aca89e |
| `d5b7a6e1d47b` | 205 | shall | implemented | Policy Templates require Media Delivery System operator verification, and a Policy Template resource that i... | 3 | pass | c281a6aca89e |
| `016400ea6ef3` | 122 | shall | implemented | Property name: policyTemplateBindings / Type: array(object) / Cardinality: 1..1 / Description: A list of du... | 4 | pass | c281a6aca89e |
| `20403955eba5` | 210 | may | implemented | **\/ \/ bdtWindows \/ array(BdtWindow) \/ 0..1 \/ A list of Background Data Transfer t….** “Property name:... | 4 | pass | c281a6aca89e |
| `312e17ee7df3` | 122 | shall | implemented | Property name: sdfMethods / Type: array(SdfMethod) / Cardinality: 1..1 / Description: A list of Service Dat... | 4 | pass | c281a6aca89e |
| `7dfa0631dc9b` | 484 | shall | implemented | To support dynamic policy instantiation, Service Access Information shall include a Policy Template Binding... | 4 | pass | c281a6aca89e |
| `b4a0663e3821` | 122 | shall | implemented | **\/ \/ policyTemplateId \/ ResourceId \/ 1..1 \/ The resource identifier of a Policy….** “Property name: p... | 4 | pass | c281a6aca89e |
| `c25245d4a717` | 122 | may | implemented | **dynamicPolicyInvocationConfiguration object.** “Property name: dynamicPolicyInvocationConfiguration / Typ... | 4 | pass | c281a6aca89e |
| `d6962053a5cc` | 122 | shall | implemented | Property name: serverAddresses / Type: array(AbsoluteUrl) / Cardinality: 1..1 / Description: A list of Medi... | 4 | pass | c281a6aca89e |
| `19b37641ee18` | 198 | shall | implemented | In this case, the Media AF shall return a 201 (Created) HTTP response message to the Dynamic Policy invoker... | 5, 6 | pass | c281a6aca89e |
| `5ed04ba4d57d` | 198 | shall | implemented | If the operation is successful, the Media AF shall create a new Dynamic Policy Instance resource. | 5, 6 | pass | c281a6aca89e |
| `84a9db8a1bf4` | 206 | should | implemented | Any subsequent operations citing the resource identifier of a destroyed Dynamic Policy Instance should resu... | 5, 7 | pass | c281a6aca89e |
| `d4400233711f` | 199 | may | implemented | **bdtSpecification ClientBdtSpecification.** “Property name: bdtSpecification / Data type: ClientBdtSpecifi... | 5 | pass | c281a6aca89e |
| `1895d025ce4c` | 199 | shall | implemented | **provisioningSessionId ResourceId.** “Property name: provisioningSessionId / Data type: ResourceId / Cardi... | 6 | pass | c281a6aca89e |
| `19123154149a` | 198 | shall | implemented | Depending on the ApplicationFlowDescription objects in the received Dynamic Policy Instance resource repres... | 6 | pass | c281a6aca89e |
| `367089d6666a` | 205 | shall | implemented | The Dynamic Policy invoker shall use the HTTP POST message for this purpose.” *(the sentence before it: “In... | 6 | pass | c281a6aca89e |
| `586d553e1ef4` | 199 | shall | implemented | When the first Dynamic Policy is created by the Media Session Handler for a particular media delivery sessi... | 6 | pass | c281a6aca89e |
| `7b7fb6ee4eb7` | 199 | shall | implemented | Property name: componentReference / Data type: string / Cardinality: 1..1 / Usage: C: RW R: RO U: RW / Desc... | 6 | pass | c281a6aca89e |
| `945239713c3b` | 199 | shall | implemented | For each of the Dynamic Policy Instances it is managing, the Media AF shall subscribe to the following PCF... | 6 | pass | c281a6aca89e |
| `991d4828fe9b` | 205 | shall | implemented | The response message body shall be a representation of the current state of the Dynamic Policy Instance res... | 6 | pass | c281a6aca89e |
| `a3211b44ee89` | 199 | shall | implemented | **sessionId MediaDeliverySessionId.** “Property name: sessionId / Data type: MediaDeliverySessionId / Cardi... | 6 | pass | c281a6aca89e |
| `ae54d67feb56` | 43 | shall | implemented | If no corresponding AF application session context already exists, the Media AF shall use the Npcf_PolicyAu... | 6 | pass | c281a6aca89e |
| `cf2eee5f72a0` | 199 | shall | implemented | For each of the Dynamic Policy Instances it is managing, the Media AF shall subscribe to the following PCF... | 6 | pass | c281a6aca89e |
| `db5596f0b076` | 199 | shall | implemented | **dynamicPolicyId ResourceId.** “Property name: dynamicPolicyId / Data type: ResourceId / Cardinality: 1..1... | 6 | pass | c281a6aca89e |
| `dc637ddd350e` | 199 | shall | implemented | **policyTemplateId ResourceId.** “Property name: policyTemplateId / Data type: ResourceId / Cardinality: 1.... | 6 | pass | c281a6aca89e |
| `f6c30d07fd5f` | 199 | shall | implemented | **qosEnforcement boolean.** “Property name: qosEnforcement / Data type: boolean / Cardinality: 1..1 / Usage... | 6 | pass | c281a6aca89e |
| `0af871973cd2` | 199 | shall | implemented | As a result, the Media AF shall trigger the appropriate actions towards other Network Functions in the 5G S... | 7 | pass | c281a6aca89e |
| `121b9c14deb7` | 206 | shall | implemented | HTTP GET method shall be used for this purpose, citing the resource identifier of the target Dynamic Policy... | 7 | pass | c281a6aca89e |
| `86f764357cda` | 199 | shall | implemented | If successful, the Media AF shall return a 200 (OK) HTTP response message that includes a representation of... | 7 | pass | c281a6aca89e |
| `bca555061f0c` | 43 | shall | implemented | When a dynamic policy is subsequently destroyed by the Media Session Handler (per clause 4.7.3), the Media... | 7 | pass | c281a6aca89e |
| `107a0d2e3ed9` | 205 | should | implemented | Any subsequent operations citing the resource identifier of a destroyed Policy Template should result in a... | 8 | pass | c281a6aca89e |
| `44992b89a0d3` | 205 | shall | implemented | All currently active media delivery sessions using the destroyed Policy Template shall revert to a default... | 8 | pass | c281a6aca89e |
| `0895bdfebb08` | 197 | shall | inconsistent | **windows array(object).** “Property name: windows / Type: array(object) / Cardinality: 1..1 / Description:... | 9 | pass | c281a6aca89e |
| `2cf12040aaab` | 197 | shall | implemented | Property name: daysInWeek / Type: array(DayOfWeek) / Cardinality: 0..1 / Description: The days of the week... | 9 | pass | c281a6aca89e |
| `2ede4af1376d` | 197 | may | implemented | Property name: duration / Type: DurationMin / Cardinality: 0..1 / Description: The duration of the Backgrou... | 9 | pass | c281a6aca89e |
| `4abeda2400c3` | 197 | may | implemented | Property name: numberOfOccurrences / Type: integer / Cardinality: 0..1 / Description: The number of days th... | 9 | pass | c281a6aca89e |
| `8340cd50343c` | 471 | shall | implemented | At least one of the following properties shall be present: qosSpecification, chargingSpecification, bdtPoli... | 9 | pass | c281a6aca89e |
| `c108786d1941` | 471 | may | implemented | **bdtPolicyId BdtReferenceId.** “Property: bdtPolicyId / Type: BdtReferenceId / Cardinality: 0..1 / Usage:... | 9 | pass | c281a6aca89e |
| `c450d2b5225a` | 197 | may | implemented | Property name: numberOfUes / Type: integer / Cardinality: 0..1 / Description: The maximum number of UEs per... | 9 | pass | c281a6aca89e |
| `95a9eeefb84d` | 198 | shall | implemented | If the supplied Dynamic Policy Instance is not acceptable to the Media AF, the create operation shall fail... | 10 | pass | c281a6aca89e |
| `9e6a40628c2b` | 198 | shall | implemented | If the request is acceptable but the Media AF is unable to provision the resources required by the supplied... | 10, 11, 12 | pass | c281a6aca89e |
| `820d3639536b` | 205 | shall | implemented | In this case, the Policy Template resource shall remain in an uncreated state in the Media AF.” *(the sente... | 11 | pass | c281a6aca89e |
| `cc54ae23e395` | 198 | shall | implemented | If the request is acceptable but the Media AF is unable to provision the resources required by the supplied... | 11, 12 | pass | c281a6aca89e |
| `1555c5402f27` | 198 | describes | implemented | When the Dynamic Policy Instance is successfully instantiated, the Media AF triggers the creation of a corr... | 13 | pass | c281a6aca89e |

## Observations that no sentence of the pinned clauses demands

Implementation choices of the components and gaps of the specification that the run saw; they are neither a pass nor a failure.

- step template-destroy, `bdt-destroy`: clause 5.5.2 says that no operation of Npcf_BDTPolicyControl destroys a Background Data Transfer policy in the PCF. After the destroy of the template the PCF holds 0 of the 1 policies it held (the Media AF deleted its own policy)
- step pcf-down, `pcf-down-delay`: the Media AF answered the create operation of the BDT template 500 after 10.0 s, and the one of the Dynamic Policy Instance after the PCF had been down for a while; the Media AF does not notice that its connection to the PCF has been closed and waits for its own timeout (the same behaviour as D1 of the delivery chain); the command line of the Provider gives up after a shorter time. No sentence of the pinned clauses names a time.
- step n2, `n2`: N2 messages that the gNB of the test program received from the core after the UE registered: PDUSessionResourceModifyRequest: 10, other N2 messages: 0

## Inconsistencies in the pinned specifications met by this run

The run follows the text of the clause and does not count these against the components.

- `bdt-windows-object`: TS26510_Maf_Provisioning_PolicyTemplates.yaml (BdtPolicySchedule) types windows as one object, but clause 8.7.3.2 of TS 26.510 says array(object) with at least one window specification (and the file names the bit rate limits aggregatedDownlinkBitRate and aggregatedUplinkBitRate where the clause has aggregateDownlinkBitRateLimit and aggregateUplinkBitRateLimit). The tests follow the clause; the content of the windows is therefore not checked against the file.

## What this test cannot prove here

- The 5G core is the Open5GS core of the build tree with a simulated gNB and UE (the test program of Open5GS): radio quality of service, real user plane traffic, and the behaviour of a real UE or RAN are not proven.
- What the PCF does with a policy after it holds it (charging, enforcement at the UPF, the N2 signalling of a QoS flow) is the behaviour of Open5GS and is not part of the clauses of the Media AF; it is only read where a sentence of a clause names it.
- The NEF alternative (Nnef_AFSessionWithQoS, Nnef_ChargeableParty) and the Policy Template features that the Open5GS PCF cannot evidence here (charging specification, PDU Set handling, L4S, QoS monitoring) are not exercised.
- The notification channel (MQTT, TS 26.510 clause 10.2) is not exercised: no broker is in the chain, so notifications of Dynamic Policy Instance changes and BDT warning notifications are not proven.
- The Media Session Handler of the Android client is not run: the client at M5 is a plain HTTP client that builds the requests from the pinned OpenAPI files. M1, M5 and the management interface run over plain HTTP without OAuth 2.0 access tokens.
- A Dynamic Policy Instance created by the Media AS at M3d is not supported by TS 26.512 and is not exercised; uplink, data collection, CMMF, RTC and eMBMS are outside this feature.
- The operator validation of a Policy Template is an interface of this Media AF (maf.policyTemplateValidation: operator, 5gmag-rt-management); the specification names the operator and the state machine, not the interface.
