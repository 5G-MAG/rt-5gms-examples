# Feature 11: update of Dynamic Policy Instances and Policy Templates (Provider, Media AF, real PCF of an Open5GS core)

Written by `run.sh` from the real run of 2026-12-31 01:42:04 CET (26 s). Nothing in this file is typed in by hand.

## What was tested

| Item | Version |
|---|---|
| TS 26.510 | V19.2.0 (M1 Policy Templates, M5 Dynamic Policy and Service Access Information, 5GC policy control) |
| TS 26.512 | V19.3.0 (references) |
| TS 29.554 | V19.2.1 (Npcf_BDTPolicyControl) |
| TS 29.514 | V19.8.0 (Npcf_PolicyAuthorization) |
| TS 29.571 | V19.8.0 (ProblemDetails, PDU Set QoS parameters, OpenAPI) |
| Media Application Provider | work/rev-prov 68183fa95296 |
| Media AF | d30c82c (the daemons are a copy of wt/fix-bind/build at d30c82c, made on 2026-12-31, with the service consumers at ae4fd0d; open5gs-mafd relinked with the mqtt option: libmosquitto 2.0.22, all other objects from the same build) |
| Media AS | work/rev-as2 fb3b30fcfa25 |
| Origin | work/rev-origin 0b7f82a7ba79 |
| conformance tests | work/integrate c281a6aca89e (uncommitted changes) |
| OpenResty | nginx version: openresty/1.31.9.1 |

## Steps

| Step | What the specification demands | Clauses | Checks | Result | Rows proven | Commit |
|---|---|---|---|---|---|---|
| 1 | The 5G core is up; the Provider creates the Provisioning Session and a QoS Policy Template; the operator validates it | 5.2.7.2, 5.2.7.3 and 5.5.1 of TS 26.510 | 7 of 7 | pass | `d9a8e7f4166d` | c281a6aca89e |
| 2 | A Dynamic Policy Instance is created for the UE: the PCF holds the AF application session context derived from its flow and its requested QoS | 5.3.3.2 and 5.5.3.1 of TS 26.510; clause 4.2.2 of TS 29.514 | 9 of 9 | pass | `62ed1eeafd76`, `1cfe6f857909`, `2fa293dee19e`, `2816479a7222`, `ec59d716f0d7`, `a1ed0269f4d2`, `f50553427b92`, `5b446f48f5f4`, `0c27c3377c54`, `19a9b129dd93`, `1f1296dad4ff`, `a592925df3a9`, `489c1cd6f506`, `ace6af1ebd39` | c281a6aca89e |
| 3 | M5: a PUT replaces the Dynamic Policy Instance and the AF application session context at the PCF follows; the same PUT again changes nothing | 5.3.3.4 and 9.3.2 of TS 26.510; clause 4.2.3 of TS 29.514 | 11 of 11 | pass | `61183d71bfca`, `e990a2b60414`, `1cfe6f857909`, `58e2dc5e624e`, `5e9f8443c013`, `fff564ecd382`, `e1e9f82cdd2a`, `4ed316cb5231`, `1f1296dad4ff`, `62ed1eeafd76` | c281a6aca89e |
| 4 | M5: a PATCH modifies the Dynamic Policy Instance and the AF application session context at the PCF follows | 5.3.3.4 of TS 26.510; clause 4.2.3 of TS 29.514 | 5 of 5 | pass | `4571e559df08`, `e990a2b60414`, `1cfe6f857909`, `58e2dc5e624e` | c281a6aca89e |
| 5 | A second instance with two application flow bindings joins the session: every binding is its own media component; an update that removes a binding removes its media component | 5.3.3.2, 5.3.3.4 and 5.5.3.1 of TS 26.510; clause 4.2.3 of TS 29.514 | 9 of 9 | pass | `0e374a216a3b`, `8550b1867011`, `489c1cd6f506` | c281a6aca89e |
| 6 | M5: an update that is not acceptable, or forbidden, or aimed at a read-only property, is refused and leaves the instance and the PCF context as they were | 5.3.3.4, 7.1.7 and 9.3.3.1 of TS 26.510 | 24 of 24 | pass | `9c39b45818c0`, `a6401910f47e`, `fd7f6b637835`, `e500aa8609d3`, `1f1296dad4ff`, `90fa3c39374b`, `365629366f2f`, `4ed316cb5231`, `46ca372722d2`, `cbec450c5f68`, `04321023c7a6`, `de49ddb71064`, `5b446f48f5f4`, `0c27c3377c54`, `19a9b129dd93`, `2a80c1907b29` | c281a6aca89e |
| 7 | M5: an update that the PCF refuses is answered 500 and leaves the instance and the PCF context as they were; the instance can be updated afterwards | 5.3.3.4 of TS 26.510; clause 4.2.3 of TS 29.514 | 5 of 5 | pass | `2a80c1907b29` | c281a6aca89e |
| 8 | M1: the Provider updates a Policy Template; its state goes back to PENDING, it cannot be instantiated until the operator validates it again; its state cannot be changed | 5.2.7.2, 5.2.7.4 and 5.2.7.5 of TS 26.510 | 19 of 19 | pass | `fb7f22f2a468`, `564bf4623e5a`, `4f399c02bdf6`, `f72fbbea7b99`, `db00cfddd6e4`, `dc525e42e6ca`, `191e5b6fe7b1`, `6d35cafd3270` | c281a6aca89e |
| 9 | M1: a Policy Template that breaks the table of its type is refused with 400 and an error message body | 5.2.7.3, 7.3.3.4, 7.3.3.7 and 8.7.3.1 of TS 26.510 | 8 of 8 | pass | `fc1b4643e9a6`, `66f79dd542bf`, `0fc8ef7495c5`, `756c5da98448`, `a592925df3a9`, `340368131a12` | c281a6aca89e |
| 10 | M1: a Policy Template is destroyed in any state; an update takes a SUSPENDED Policy Template back to PENDING; every create gets a new identifier | 5.2.7.2, 5.2.7.3, 5.2.7.5 and 5.2.7.6 of TS 26.510 | 14 of 14 | pass | `41f4304547a2`, `9841a02e5d2a`, `4f399c02bdf6`, `2296bad2d1f0`, `d88a0ebaa20d` | c281a6aca89e |
| 11 | M1: the update of a Policy Template with a BDT specification needs the PCF: a window it accepts is updated, a window it refuses leaves the template as it was | 5.2.7.5, 5.5.2 of TS 26.510; clauses 4.2.2 and 5.3.2 of TS 29.554 | 12 of 12 | pass | `680cd59d5dcb`, `eb5195736558`, `e23674a5ab5e`, `15fc63b02f9b`, `eabe0c555cec` | c281a6aca89e |
| 12 | M1 and M5: the application session contexts of a Policy Template (slice, data network) restrict where its instances can be created and are validated | 5.2.7.1, 5.3.3.2 and 8.7.3.1 of TS 26.510; clause 9.3.3.1 of TS 26.510 | 9 of 9 | pass | `5e35558129fc`, `c66763ff0254`, `f1f76dfab7a0`, `e4871a14f008`, `a153aa49042c` | c281a6aca89e |
| 13 | N5: the PDU Set QoS parameters of the media component are the larger of the limit of the Policy Template and the desired value, with the handling information of the limit; an update follows | 5.5.3.3.1, 5.5.3.3.2 and 7.3.3.3 of TS 26.510; clause 5.6.2.7 of TS 29.514 | 11 of 11 | pass | `2aa154f0c037`, `9a4ae20b74d3`, `7d25fff3ec27`, `44b896f77d44`, `1db4d22403bc`, `ad1c83fe3a44`, `24a2a7bfef59`, `3a5d1a364dc0`, `0e5e873f876d`, `1d4324546ac4`, `191c63c0ca0c` | c281a6aca89e |
| 14 | N5: the expedited transfer indication reaches the media component only for a template that requires its marking, and the bit rates have to be the same in both directions | 5.5.3.3.3 and 7.3.3.6 of TS 26.510 | 6 of 6 | pass | `0df186dfcca9`, `ace6af1ebd39` | c281a6aca89e |
| 15 | N5: ECN marking for L4S and QoS monitoring are asked for only where the Policy Template prefers them; the media component and the subscription at the PCF carry the request | 5.2.7.1, 5.3.3.2, 5.3.3.3A.1, 5.3.3.3A.2 and 5.5.3.4 of TS 26.510 | 10 of 10 | pass | `b30f0cf41895`, `2816479a7222` | c281a6aca89e |
| 16 | M5: after the instance is destroyed an update gets 404 or 410, and the media components of the instance leave the context | 5.3.3.4 and 5.3.3.5 of TS 26.510 | 7 of 7 | pass | `e0b65bddaf7e`, `58e2dc5e624e`, `1cfe6f857909` | c281a6aca89e |
| 17 | The PCF is not there: an update of a Dynamic Policy Instance fails with 500 and the instance remains in the state immediately prior to the update | 5.3.3.4 of TS 26.510 | 3 of 3 | pass | - | c281a6aca89e |
| 18 | The held UE is released: what the 5G core did with the policy towards the gNB is recorded | 5.3.3.4 of TS 26.510 (the PCC rule in the 5G System) | 1 of 1 | pass | - | c281a6aca89e |

## Checks that failed

None.

## Rows

A row is proven when every check that names it passed in this run. Row ids, cards, levels and verdicts are those of the requirement packets and the verdict files of the audit (read only).

| Row | Card | Level | Audit verdict | Requirement (cut) | Step | Result | Commit |
|---|---|---|---|---|---|---|---|
| `d9a8e7f4166d` | 162 | describes | implemented | The default state of a newly created Policy Template resource is PENDING. | 1 | pass | c281a6aca89e |
| `0c27c3377c54` | 233 | may | implemented | **destinationPort Uint16.** “Property name: destinationPort / Data type: Uint16 / Cardinality: 0..1 / Descr... | 2, 6 | pass | c281a6aca89e |
| `19a9b129dd93` | 233 | may | implemented | **protocolNumber Uint8.** “Property name: protocolNumber / Data type: Uint8 / Cardinality: 0..1 / Descripti... | 2, 6 | pass | c281a6aca89e |
| `1cfe6f857909` | 162 | describes | implemented | Table 9.3.2-1 below specifies the operations and the corresponding HTTP methods that are supported by this... | 2, 3, 4, 16 | pass | c281a6aca89e |
| `1f1296dad4ff` | 233 | shall | implemented | **downlinkBitRates UnidirectionalBitRateSpecification.** “Property name: downlinkBitRates / Data type: Unid... | 2, 3, 6 | pass | c281a6aca89e |
| `2816479a7222` | 198 | shall | implemented | It is an error to create a Dynamic Policy with this feature required unless the qoSMonitoringConfiguration... | 2, 15 | pass | c281a6aca89e |
| `2fa293dee19e` | 206 | describes | implemented | Operation name: Create Dynamic Policy resource / Allowed HTTP methods: POST / Description: Create a new Dyn... | 2 | pass | c281a6aca89e |
| `489c1cd6f506` | 233 | may | implemented | **mediaType MediaType.** “Property name: mediaType / Data type: MediaType / Cardinality: 0..1 / Description... | 2, 5 | pass | c281a6aca89e |
| `5b446f48f5f4` | 233 | may | implemented | **sourcePort Uint16.** “Property name: sourcePort / Data type: Uint16 / Cardinality: 0..1 / Description: So... | 2, 6 | pass | c281a6aca89e |
| `62ed1eeafd76` | 484 | describes | implemented | **dynamic-policies Dynamic Policies collection.** “HTTP request path element hierarchy: dynamic-policies /... | 2, 3 | pass | c281a6aca89e |
| `a1ed0269f4d2` | 233 | may | implemented | **sourceAddress IpAddr.** “Property name: sourceAddress / Data type: IpAddr / Cardinality: 0..1 / Descripti... | 2 | pass | c281a6aca89e |
| `a592925df3a9` | 223 | may | implemented | **qosReference string.** “Property name: qosReference / Data type: string / Cardinality: 0..1 / Description... | 2, 9 | pass | c281a6aca89e |
| `ace6af1ebd39` | 119 | shall | implemented | When the Media AF directly invokes the Npcf_PolicyAuthorization service at reference point N5 according to... | 2, 14 | pass | c281a6aca89e |
| `ec59d716f0d7` | 162 | shall | implemented | The information in the AppSessionContextReqData shall be derived from the application flow descriptions in... | 2 | pass | c281a6aca89e |
| `f50553427b92` | 233 | may | implemented | **destinationAddress IpAddr.** “Property name: destinationAddress / Data type: IpAddr / Cardinality: 0..1 /... | 2 | pass | c281a6aca89e |
| `4ed316cb5231` | 233 | shall | implemented | **uplinkBitRates UnidirectionalBitRateSpecification.** “Property name: uplinkBitRates / Data type: Unidirec... | 3, 6 | pass | c281a6aca89e |
| `58e2dc5e624e` | 484 | describes | implemented | **{dynamicPolicyId} Dynamic Policy resource.** “HTTP request path element hierarchy: {dynamicPolicyId} / De... | 3, 4, 16 | pass | c281a6aca89e |
| `5e9f8443c013` | 162 | shall | implemented | The sub-resource path specified in the second column shall be appended to the URL base path.” *(the sentenc... | 3 | pass | c281a6aca89e |
| `61183d71bfca` | 206 | describes | implemented | **Update Dynamic Policy resource {dynamicPolicyId}.** “Operation name: Update Dynamic Policy resource / Sub... | 3 | pass | c281a6aca89e |
| `e1e9f82cdd2a` | 206 | describes | implemented | **Retrieve Dynamic Policy resource {dynamicPolicyId}.** “Operation name: Retrieve Dynamic Policy resource /... | 3 | pass | c281a6aca89e |
| `e990a2b60414` | 206 | shall | implemented | The HTTP PATCH or HTTP PUT methods shall be used for this purpose, citing the resource identifier of an exi... | 3, 4 | pass | c281a6aca89e |
| `fff564ecd382` | 206 | shall | implemented | The replacement Dynamic Policy Instance resource representation shall be provided in the body of the HTTP r... | 3 | pass | c281a6aca89e |
| `4571e559df08` | 206 | describes | implemented | **Update Dynamic Policy resource {dynamicPolicyId}.** “Operation name: Update Dynamic Policy resource / Sub... | 4 | pass | c281a6aca89e |
| `0e374a216a3b` | 198 | may | implemented | If the Dynamic Policy invoker needs to instantiate several dynamic policies, it may invoke this operation a... | 5 | pass | c281a6aca89e |
| `8550b1867011` | 162 | describes | implemented | The dynamic policy API allows separate handling of Service Data Flows within the same PDU Session.” *(the s... | 5 | pass | c281a6aca89e |
| `04321023c7a6` | 233 | may | implemented | **packetFilter IpPacketFilterSet.** “Property name: packetFilter / Data type: IpPacketFilterSet / Cardinali... | 6 | pass | c281a6aca89e |
| `2a80c1907b29` | 206 | shall | implemented | In this case, the Dynamic Policy Instance resource shall remain in the state immediately prior to the updat... | 6, 7 | pass | c281a6aca89e |
| `365629366f2f` | 233 | may | implemented | **uplinkQosSpecification UnidirectionalQosSpecification.** “Property name: uplinkQosSpecification / Data ty... | 6 | pass | c281a6aca89e |
| `46ca372722d2` | 233 | shall | implemented | **filterMethod SdfMethod.** “Property name: filterMethod / Data type: SdfMethod / Cardinality: 1..1 / Descr... | 6 | pass | c281a6aca89e |
| `90fa3c39374b` | 198 | describes | implemented | The Media AF is responsible for enforcing these constraints.” *(the sentence before it: “The application fl... | 6 | pass | c281a6aca89e |
| `9c39b45818c0` | 206 | shall | implemented | **componentReference string.** “Property name: componentReference / Data type: string / Cardinality: 1..1 /... | 6 | pass | c281a6aca89e |
| `a6401910f47e` | 206 | shall | implemented | **applicationFlowDescription ApplicationFlowDescription.** “Property name: applicationFlowDescription / Dat... | 6 | pass | c281a6aca89e |
| `cbec450c5f68` | 233 | shall | implemented | Exactly one of the following properties shall be populated: packetFilter, domainName. | 6 | pass | c281a6aca89e |
| `de49ddb71064` | 223 | shall | implemented | **direction string.** “Property name: direction / Data type: string / Cardinality: 1..1 / Description: Pack... | 6 | pass | c281a6aca89e |
| `e500aa8609d3` | 233 | may | implemented | **downlinkQosSpecification UnidirectionalQosSpecification.** “Property name: downlinkQosSpecification / Dat... | 6 | pass | c281a6aca89e |
| `fd7f6b637835` | 233 | shall | implemented | **maximumRequestedBitRate BitRate.** “Property name: maximumRequestedBitRate / Data type: BitRate / Cardina... | 6 | pass | c281a6aca89e |
| `191e5b6fe7b1` | 198 | shall | implemented | Attempts to modify read-only properties of the target Policy Template resource, such as its state, shall be... | 8 | pass | c281a6aca89e |
| `4f399c02bdf6` | 205 | shall | implemented | Any update to the Policy Template resource shall automatically change its state back to PENDING, which make... | 8, 10 | pass | c281a6aca89e |
| `564bf4623e5a` | 162 | may | implemented | All available properties except state may be updated.” *(the sentence before it: “This operation is invoked... | 8 | pass | c281a6aca89e |
| `6d35cafd3270` | 162 | describes | implemented | If all mandatory property values have been provided, the Policy Template resource is eligible for validatio... | 8 | pass | c281a6aca89e |
| `db00cfddd6e4` | 198 | shall | implemented | If the operation is successful, the Media AF shall return a 200 (OK) response that includes a representatio... | 8 | pass | c281a6aca89e |
| `dc525e42e6ca` | 205 | shall | implemented | Accordingly, any attempt to instantiate the Policy Template (see clause 5.4.3) shall fail.” *(the sentence... | 8 | pass | c281a6aca89e |
| `f72fbbea7b99` | 205 | shall | implemented | The HTTP GET method shall be used for this purpose, citing the resource identifier of the target Policy Tem... | 8 | pass | c281a6aca89e |
| `fb7f22f2a468` | 198 | shall | implemented | If the operation is otherwise successful, the Media AF shall return a 200 (OK) response message that includ... | 8 | pass | c281a6aca89e |
| `0fc8ef7495c5` | 233 | shall | implemented | **componentReference string.** “Property name: componentReference / Data type: string / Cardinality: 1..1 /... | 9 | pass | c281a6aca89e |
| `340368131a12` | 233 | shall | implemented | **permittedUes array(Gpsi).** “Property name: permittedUes / Data type: array(Gpsi) / Cardinality: 0..1 / D... | 9 | pass | c281a6aca89e |
| `66f79dd542bf` | 205 | shall | implemented | Each member of the array describes the QoS limits of an application service component that a Media Client i... | 9 | pass | c281a6aca89e |
| `756c5da98448` | 233 | shall | implemented | At least one of the following properties shall be populated: qosReference, downlinkQosSpecification, uplink... | 9 | pass | c281a6aca89e |
| `fc1b4643e9a6` | 205 | shall | implemented | When a Policy Template is intended to influence the network QoS of Service Data Flows used for media delive... | 9 | pass | c281a6aca89e |
| `2296bad2d1f0` | 162 | may | implemented | A Policy Template resource may be destroyed when it is in any of the abovementioned states. | 10 | pass | c281a6aca89e |
| `41f4304547a2` | 198 | describes | implemented | Each such resource is assigned a different Policy Template identifier by the Media AF.” *(the sentence befo... | 10 | pass | c281a6aca89e |
| `9841a02e5d2a` | 205 | may | implemented | Policy Templates require Media Delivery System operator verification, and a Policy Template resource that i... | 10 | pass | c281a6aca89e |
| `d88a0ebaa20d` | 205 | shall | implemented | The HTTP DELETE method shall be used for this purpose, citing the resource identifier of the target Policy... | 10 | pass | c281a6aca89e |
| `15fc63b02f9b` | 198 | shall | implemented | In this case, the Policy Template resource in the Media AF shall remain in the state immediately prior to t... | 11 | pass | c281a6aca89e |
| `680cd59d5dcb` | 205 | may | implemented | When a Policy Template is intended to be used for Background Data Transfer, the properties of a new Backgro... | 11 | pass | c281a6aca89e |
| `e23674a5ab5e` | 198 | shall | implemented | If the request is acceptable but the Media AF is unable to provision the resources required by the supplied... | 11 | pass | c281a6aca89e |
| `eabe0c555cec` | 205 | may | implemented | The 5GMS System operator may have provisioned a Background Data Transfer Policy in the PCF based on the Ser... | 11 | pass | c281a6aca89e |
| `eb5195736558` | 205 | describes | implemented | Pre-requisites: The 5GMSd Application Provider has negotiated a Service Level Agreement with the 5GMS Syste... | 11 | pass | c281a6aca89e |
| `5e35558129fc` | 471 | may | implemented | Property: sliceInfo / Type: Snssai / Cardinality: 0..1 / Usage: C: RW R: RW U: RW / Description: A Network... | 12 | pass | c281a6aca89e |
| `a153aa49042c` | 212 | may | implemented | Multiple Network Slice and/or Data Network tuples may be provisioned if the Policy Template allows media to... | 12 | pass | c281a6aca89e |
| `c66763ff0254` | 471 | shall | implemented | **applicationSessionContexts array(object).** “Property: applicationSessionContexts / Type: array(object) /... | 12 | pass | c281a6aca89e |
| `e4871a14f008` | 205 | shall | implemented | When a Policy Template requires media to be delivered in specific Data Network(s) and/or network slice(s) a... | 12 | pass | c281a6aca89e |
| `f1f76dfab7a0` | 471 | may | implemented | Property: dnn / Type: Dnn / Cardinality: 0..1 / Usage: C: RW R: RW U: RW / Description: A Data Network on w... | 12 | pass | c281a6aca89e |
| `0e5e873f876d` | 206 | shall | implemented | When the Media AF directly invokes the Npcf_PolicyAuthorization service at reference point N5 according to... | 13 | pass | c281a6aca89e |
| `191c63c0ca0c` | 206 | shall | implemented | When the Media AF directly invokes the Npcf_PolicyAuthorization service at reference point N5 according to... | 13 | pass | c281a6aca89e |
| `1d4324546ac4` | 206 | shall | implemented | When the Media AF directly invokes the Npcf_PolicyAuthorization service at reference point N5 according to... | 13 | pass | c281a6aca89e |
| `1db4d22403bc` | 206 | shall | implemented | When the Media AF directly invokes the Npcf_PolicyAuthorization service at reference point N5 according to... | 13 | pass | c281a6aca89e |
| `24a2a7bfef59` | 206 | shall | implemented | When the Media AF directly invokes the Npcf_PolicyAuthorization service at reference point N5 according to... | 13 | pass | c281a6aca89e |
| `2aa154f0c037` | 122 | may | implemented | **\/ \/ pduSetMarking \/ boolean \/ 0..1 \/ If true, indicates that PDU Set marking ap….** “Property name:... | 13 | pass | c281a6aca89e |
| `3a5d1a364dc0` | 206 | shall | implemented | When the Media AF directly invokes the Npcf_PolicyAuthorization service at reference point N5 according to... | 13 | pass | c281a6aca89e |
| `44b896f77d44` | 206 | shall | implemented | When the Media AF directly invokes the Npcf_PolicyAuthorization service at reference point N5 according to... | 13 | pass | c281a6aca89e |
| `7d25fff3ec27` | 206 | shall | implemented | When the Media AF directly invokes the Npcf_PolicyAuthorization service at reference point N5 according to... | 13 | pass | c281a6aca89e |
| `9a4ae20b74d3` | 206 | shall | implemented | When the Media AF directly invokes the Npcf_PolicyAuthorization service at reference point N5 according to... | 13 | pass | c281a6aca89e |
| `ad1c83fe3a44` | 206 | shall | implemented | When the Media AF directly invokes the Npcf_PolicyAuthorization service at reference point N5 according to... | 13 | pass | c281a6aca89e |
| `0df186dfcca9` | 212 | shall | implemented | The body of the HTTP POST message shall be a Dynamic Policy Instance resource representation that includes... | 14 | pass | c281a6aca89e |
| `b30f0cf41895` | 212 | shall | implemented | The steps are as follows: 2: QoS request. The 5GMSd AF requests QoS handling using e.g. the Nnef_AfSessionW... | 15 | pass | c281a6aca89e |
| `e0b65bddaf7e` | 206 | describes | implemented | **Destroy Dynamic Policy resource {dynamicPolicyId}.** “Operation name: Destroy Dynamic Policy resource / S... | 16 | pass | c281a6aca89e |

## Observations that no sentence of the pinned clauses demands

Implementation choices of the components and gaps of the specification that the run saw; they are neither a pass nor a failure.

- step instance-patch, `merge-patch-schema`: the request body of the PATCH operation in the OpenAPI file of the Dynamic Policy API is the DynamicPolicy schema, whose required properties (sessionId, policyTemplateId, applicationFlowBindings) a merge patch that names only the changed members does not have; the checks validate the answer, not that request
- step instance-patch, `json-patch`: a PATCH with a JSON Patch document (application/json-patch+json) on the instance was answered 200; the media component then had marBwDl 4 Mbps. The clause names the PATCH method and no patch media type.
- step template-update, `ongoing`: the Dynamic Policy Instance that was in force when the Policy Template was updated kept its AF application session context at the PCF (the clause says that the update makes the template temporarily unusable by ongoing media delivery sessions and names no change of the context)
- step bdt-update, `bdt-ref-id`: the update that cites the bdtRefId (fb66679a-04b2-41f2-8f72-91baee47a211) of the BDT policy as bdtPolicyId was answered 200 and the template was then INVALID; the PCF answers 404 to its Get operation at that identifier, because it addresses the policy resource by the identifier that the PCF assigned (5). The data type of bdtPolicyId in the Policy Template is BdtReferenceId (TS 29.122), the Get operation of TS 29.554 takes the {bdtPolicyId} of the resource: the clause names one and not the other
- step bdt-update, `unknown-bdt-policy`: an update that cites a BDT policy that the PCF does not have was answered 200 and the template was then INVALID (stateReason {"detail": "the PCF could not give the Background Data Transfer policy of the template", "instance": "http://127.0.0.23:17781/3gpp-maf-provisioning/v1/provisioning-sessions/f595b816-04b2-41f2-b183-39f); clause 5.2.7.5 names the 500 for a Media AF that is unable to provision the resources; the Media AF retrieves the policy after it has answered, and the state INVALID is how it says that the template cannot be used
- step n5-pdu-set, `below-limit`: an update that desires a delay budget (900) below the limit of the template (1500) was answered 403; the clause names no refusal of it, the Media AF refuses a value that the template does not permit
- step n5-l4s-qos, `l4s-enabled`: the response says l4SEnabled True; the binding of the template in the Service Access Information says l4SEnablementPreference True
- step n5-l4s-qos, `qos-monitoring`: the instance that requires QoS monitoring was answered 201; qoSMonitoringEnabled False; the context at the PCF subscribes to ['FAILED_RESOURCES_ALLOCATION', 'L4S_SUPP', 'QOS_NOTIF', 'SUCCESSFUL_RESOURCES_ALLOCATION'] and has the media component {"qosReference": "test-video", "fStatus": "ENABLED", "marBwDl": "4 Mbps", "marBwUl": "1 Mbps", "medCompN": 11, "medSubComps": {"1": {"fNum": 1, "fDescs": ["permit out tcp from 192.0.2.10 443 to 10.45.0.2 50052", "permit in tcp from 10.45.0.2 50052 to 192.0.2.10 443"], "fStatus": "ENABLED", "marBwDl": "4 Mbps", "marBwUl": "1 Mbps"}}, "medType": "VIDEO", "minDesBwDl": "1 Mbps", "minDesBwUl": "1 Mbps; the binding in the Service Access Information says qoSMonitoringEnablementPreference True
- step pcf-down, `pcf-down-delay`: the Media AF answered the update 500 after 0.0 s; no sentence of the pinned clauses names a time
- step n2, `n2`: N2 messages that the gNB of the test program received from the core after the UE registered: PDUSessionResourceModifyRequest: 20, other N2 messages: 0

## Inconsistencies in the pinned specifications met by this run

The run follows the text of the clause and does not count these against the components.

- `bdt-windows-object`: TS26510_Maf_Provisioning_PolicyTemplates.yaml (BdtPolicySchedule) types windows as one object, but clause 8.7.3.2 of TS 26.510 says array(object) with at least one window specification (and the file names the bit rate limits aggregatedDownlinkBitRate and aggregatedUplinkBitRate where the clause has aggregateDownlinkBitRateLimit and aggregateUplinkBitRateLimit). The tests follow the clause; the content of the windows is therefore not checked against the file.

## What this test cannot prove here

- The 5G core is the Open5GS core of the build tree with a simulated gNB and UE (the test program of Open5GS): radio quality of service, real user plane traffic, and the behaviour of a real UE or RAN are not proven. What the PCF does with a policy after it holds it (charging, enforcement at the UPF, the N2 signalling of a QoS flow) is the behaviour of Open5GS; it is read only where a sentence of a clause names it.
- The notification channel (MQTT, TS 26.510 clause 10.2) is not exercised: no broker is in the chain, so the notification of an update of a Dynamic Policy Instance and the BDT warning notifications are not proven.
- The enablement status that the PCF reports (l4SEnabled, qoSMonitoringEnabled, the QoS monitoring results) needs a notification from the PCF to the Media AF that the PCF of this core does not send for these cases, so the response properties that carry it are read as the Media AF gives them and not proven against the PCF.
- The refusal of a Policy Template that prefers L4S when the Media AS does not support ECN marking for L4S is a configuration of the Media AF (mediaAsSupportsL4s); it is shown by the mutation run of this feature, not by a step.
- The NEF alternative (Nnef_AFSessionWithQoS) and the Policy Template features that this PCF cannot evidence (the charging specification at the SMF, multiplexed media flows) are not exercised; uplink, data collection, CMMF, RTC and eMBMS are outside this feature.
- The operator validation of a Policy Template is an interface of this Media AF (maf.policyTemplateValidation: operator, 5gmag-rt-management); the specification names the operator and the state machine, not the interface.
- The Media Session Handler of the Android client is not run: the client at M5 is a plain HTTP client that builds the requests from the pinned OpenAPI files. M1, M5 and the management interface run over plain HTTP without OAuth 2.0 access tokens.
