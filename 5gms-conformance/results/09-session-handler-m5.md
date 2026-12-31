# Feature 9: the real Media Session Handler against the real Media AF (Provider at M1, Session Handler at M5)

Written by `run.sh` from the real run of 2026-12-31 01:59:25 CET (606 s). Nothing in this file is typed in by hand.

## What was tested

| Item | Version |
|---|---|
| TS 26.510 | V19.2.0 (M1 reporting configurations, Service Access Information, M5 reporting, media delivery session handling at M6d) |
| TS 26.512 | V19.3.0 (media delivery session identifier, M5d procedures of the Media Session Handler) |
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
| 1 | The Provider provisions location reporting, consumption reporting and metrics reporting at M1; the Media AF refuses a negative offset or duration and offers the configuration in the Service Access Information | 5.2.2.2, 5.2.11, 5.2.12, 8.11.3.1 and 9.2.3.1 of TS 26.510 | 9 of 9 | pass | `9298aa20a82a` | c281a6aca89e |
| 2 | The real Media Session Handler runs on the JVM against the Media AF: a service that the Media AF does not know, then a media delivery session, consumption and metrics reporting, a change of the configuration at M1, the end | 5.3.2.3, 5.3.5, 5.3.6 and 11.2.2.1 of TS 26.510 | 5 of 5 | pass | - | c281a6aca89e |
| 3 | The Media Session Handler acquires the Service Access Information at M5 and starts the media delivery session; an unknown service is refused and ends in ERRORED | 5.3.2.3, 9.2.2 and 11.2.2.1 of TS 26.510 | 17 of 17 | pass | `88230986985c`, `f9949540318f`, `fdbbdacb09c4`, `3c9c4a0da7a3`, `1926331b6e28`, `966d6792bfb5`, `13f73e63e0ce`, `717b54b6128f`, `55b45f09dc14`, `09fdddfede39`, `cbee2d6a3c48`, `e2d71b47dd9b`, `712f0446f05b` | c281a6aca89e |
| 4 | The Media Session Handler asks for a consumption report at the start and at every reporting interval with the parameters of the configuration, submits each report to the Media AF, which accepts and keeps it | 5.3.6.1, 5.3.6.2 and 9.6.2 of TS 26.510 | 15 of 15 | pass | `09fdddfede39`, `1a3162b114e9`, `cf4a3480eb25`, `7ddd962b7151`, `a5e7ab90bc46`, `f50a7a3402e2`, `82d447f07bec`, `af3281990e60`, `cc792660d1c1`, `b9b4614259de`, `43f5d7dc1331`, `cb9a085d49eb`, `c160925c7832`, `20dbf89e3998`, `ba6469f9d492` | c281a6aca89e |
| 5 | The Media Session Handler requests and submits QoE metrics reports from the offset of the configuration, for its duration and at its interval; the Media AF accepts and keeps them | 5.3.5.1, 5.3.5.2, 8.11.3.1 and 9.5.2 of TS 26.510 | 10 of 10 | pass | `48525913b52a`, `e44af2ac14f8`, `080560fa0cee`, `6d6027766ecc` | c281a6aca89e |
| 6 | When the Provider changes the reporting interval at M1 the Media Session Handler acquires the updated Service Access Information and reports at the new interval | 5.2.12.4, 5.3.2.3 and 5.3.6.1 of TS 26.510 | 7 of 7 | pass | `e2d71b47dd9b`, `845db868f579`, `82d447f07bec` | c281a6aca89e |
| 7 | When the Provider destroys the Client Consumption Reporting Configuration the Media Session Handler deactivates consumption reporting for the running session; when the Provider creates it again the Media Session Handler activates it | 5.2.12.2, 5.2.12.5, 5.3.2.3 and 5.3.6.1 of TS 26.510 | 12 of 12 | pass | `befa9dc8854c`, `7ddd962b7151`, `f50a7a3402e2`, `a5e7ab90bc46` | c281a6aca89e |
| 8 | The media delivery session ends when the application destroys it, and the run leaves no process behind | 11.2.2.2 of TS 26.510 | 2 of 2 | pass | `6d0511f73446` | c281a6aca89e |

## Checks that failed

None.

## Rows

A row is proven when every check that names it passed in this run. Row ids, cards, levels and verdicts are those of the requirement packets and the verdict files of the audit (read only).

| Row | Card | Level | Audit verdict | Requirement (cut) | Step | Result | Commit |
|---|---|---|---|---|---|---|---|
| `9298aa20a82a` | 122 | shall | implemented | Property name: metricsReportingConfigurationId / Type: ResourceId / Cardinality: 1..1 / Description: The id... | 1 | pass | c281a6aca89e |
| `09fdddfede39` | 69 | shall | implemented | Furthermore: - Before a media delivery session is started, the consumption reporting entity shall check if... | 3, 4 | pass | c281a6aca89e |
| `13f73e63e0ce` | 211 | shall | implemented | If all of the above actions are successful, the Media Session Handler shall set sessionHandlingState to ACT... | 3 | pass | c281a6aca89e |
| `1926331b6e28` | 376 | shall | implemented | In each case, the sub-resource path specified in the second column shall be appended to the URL base path.”... | 3 | pass | c281a6aca89e |
| `3c9c4a0da7a3` | 484 | describes | implemented | **Retrieve Service Access Information {externalServiceId}.** “Operation name: Retrieve Service Access Infor... | 3 | pass | c281a6aca89e |
| `55b45f09dc14` | 233 | shall | implemented | As such, the media delivery session identifier for 5G Media Streaming shall be a UUID [66].” *(the sentence... | 3 | pass | c281a6aca89e |
| `712f0446f05b` | 376 | shall | implemented | The periodicity of polling for updated Service Access Information shall be guided by the value of the Expir... | 3 | pass | c281a6aca89e |
| `717b54b6128f` | 211 | describes | implemented | The Media Session Handler also offers the explicit createMediaDeliverySession() method, which is used to cr... | 3 | pass | c281a6aca89e |
| `88230986985c` | 211 | shall | implemented | The Media Session Handler shall use the GET method for this purpose, citing the external service identifier... | 3 | pass | c281a6aca89e |
| `966d6792bfb5` | 211 | shall | implemented | This operation shall be used by the Media Session Handler to acquire Service Access Information from the Me... | 3 | pass | c281a6aca89e |
| `cbee2d6a3c48` | 140 | shall | implemented | At applicable reference points, the media delivery session identifier specified in clause 7.3.2 of TS 26.51... | 3 | pass | c281a6aca89e |
| `e2d71b47dd9b` | 371 | shall | implemented | Once it has obtained an initial set of Service Access Information, the Media Session Handler shall periodic... | 3, 6 | pass | c281a6aca89e |
| `f9949540318f` | 484 | shall | implemented | The request message body shall be empty.” *(the sentence before it: “The Media Session Handler shall use th... | 3 | pass | c281a6aca89e |
| `fdbbdacb09c4` | 211 | shall | implemented | If any of the above actions fail, the Media Session Handler shall set sessionHandlingState to ERRORED (see... | 3 | pass | c281a6aca89e |
| `1a3162b114e9` | 66 | shall | implemented | When consumption reporting is active for a given media delivery session, the Media Session Handler shall pe... | 4 | pass | c281a6aca89e |
| `20dbf89e3998` | 66 | describes | implemented | This data type specifies the root object of a consumption report instance document used by the Media Sessio... | 4 | pass | c281a6aca89e |
| `43f5d7dc1331` | 66 | describes | implemented | This operation is used by the Media Session Handler or Media AS (whichever is acting as metrics reporting e... | 4 | pass | c281a6aca89e |
| `7ddd962b7151` | 69 | shall | implemented | The consumption reporting entity shall decide whether to activate the consumption reporting procedure for a... | 4, 7 | pass | c281a6aca89e |
| `82d447f07bec` | 69 | shall | implemented | If the consumption reporting procedure is activated, the consumption reporting entity shall produce and sub... | 4, 6 | pass | c281a6aca89e |
| `a5e7ab90bc46` | 69 | shall | implemented | The consumption reporting entity shall decide whether to activate the consumption reporting procedure for a... | 4, 7 | pass | c281a6aca89e |
| `af3281990e60` | 69 | shall | implemented | Whenever a consumption report is produced, the consumption reporting entity shall reset its consumption rep... | 4 | pass | c281a6aca89e |
| `b9b4614259de` | 69 | shall | implemented | Where the first three path elements shall be substituted by the consumption reporting entity with one of th... | 4 | pass | c281a6aca89e |
| `ba6469f9d492` | 69 | shall | implemented | When the media delivery session comes to an end, the consumption reporting entity shall disable its consump... | 4 | pass | c281a6aca89e |
| `c160925c7832` | 66 | shall | implemented | **sessionId MediaDeliverySessionId.** “Property name: sessionId / Data type: MediaDeliverySessionId / Cardi... | 4 | pass | c281a6aca89e |
| `cb9a085d49eb` | 66 | describes | implemented | The API used by the Media Session Handler to submit consumption reports to the 5GMS AF at reference point M... | 4 | pass | c281a6aca89e |
| `cc792660d1c1` | 69 | shall | implemented | These procedures are used by the Media AS at reference point M3 or else by the Consumption Reporting functi... | 4 | pass | c281a6aca89e |
| `cf4a3480eb25` | 69 | shall | implemented | If the consumption reporting procedure is activated, the consumption reporting entity shall produce and sub... | 4 | pass | c281a6aca89e |
| `f50a7a3402e2` | 64 | shall | implemented | To determine whether and how to send consumption reports to the 5GMSd AF at reference point M5, the Media S... | 4, 7 | pass | c281a6aca89e |
| `080560fa0cee` | 82 | shall | implemented | The HTTP POST method shall be used for this purpose, citing the address of the chosen Media AF in the reque... | 5 | pass | c281a6aca89e |
| `48525913b52a` | 82 | shall | implemented | Metrics reports shall be submitted according to the metrics scheme indicated in each client metrics reporti... | 5 | pass | c281a6aca89e |
| `6d6027766ecc` | 82 | shall | implemented | The Content-Type HTTP request header shall be set in accordance with the specification of the relevant metr... | 5 | pass | c281a6aca89e |
| `e44af2ac14f8` | 82 | may | implemented | Where metrics reporting is not required for the entire duration of a media delivery session, reportingStart... | 5 | pass | c281a6aca89e |
| `845db868f579` | 346 | describes | implemented | 10: The Media Session Handler acquires updated Service Access Information from the 5GMSd AF including updat... | 6 | pass | c281a6aca89e |
| `befa9dc8854c` | 69 | shall | implemented | Furthermore: - During the course of the media delivery session, the consumption reporting entity shall peri... | 7 | pass | c281a6aca89e |
| `6d0511f73446` | 211 | shall | implemented | The Media Session Handler shall send a SESSION_HANDLING_TERMINATED notification (see table 10.2.3-2).” *(Ta... | 8 | pass | c281a6aca89e |

## Observations that no sentence of the pinned clauses demands

Implementation choices of the components and gaps of the specification that the run saw; they are neither a pass nor a failure.

- step run-client, `j.commit`: The Media Session Handler under test is the checkout at <build>/wt/e2e7-msh, commit HEAD 92097782bcc0 (the mutation checks run a copy of it).
- step end, `e.replaced`: Creating the media delivery session of the provisioned service on the Media Stream Handler instance that still held the ERRORED session of the unknown service ended that session with SESSION_HANDLING_TERMINATED ([{'t': 1798678718729, 'kind': 'notification', 'event': 'SESSION_HANDLING_TERMINATED', 'mediaDeliverySessionIdentifier': 'd21c0c0e-a20c-4cef-bc51-a685c53e4254', 'mediaEntryPointUrl': None}]). Clause 11.2.2.1 says nothing about a second creation on an instance that has a session; the Media Session Handler documents this as its implementation choice.

## Inconsistencies in the pinned specifications met by this run

The run follows the text of the clause and does not count these against the components.

- `sai-urlfilters-required`: TS26510_Maf_SessionHandling_ServiceAccessInformation.yaml (clientMetricsReportingConfigurations) lists urlFilters as required (with minItems 0), but table 9.2.3.1-1 of TS 26.510 gives it the cardinality 0..1, asks for a non-empty list when it is present and says that when it is not specified reporting is done for all media delivery sessions. The tests follow the table: a Client Metrics Reporting Configuration without urlFilters is correct.

## What this test cannot prove here

- The Media Stream Handler and the Android platform are not run: the test class plays the application and the Media Stream Handler, and the Android classes (Bundle, Message, Messenger) are the stubs of a unit test. What the Media Player measures and puts into a report, the delivery network information that it adds to a consumption report (a half of the row 62bee5682d95, 5MBS delivery is excluded from this work) and the behaviour of an application that invokes the Media Session Handler (the other half of the row e3463361f018, the identifier is omitted by an application) are not proven.
- The merge of the media delivery session identifier into the consumption report of the Media Player is done by the test class and not by the Media Session Handler: the Media Session Handler does it with `JSONObject(report).put("sessionId", identifier).toString()` of the Android JSON classes, which do nothing in a unit test. The test class stands in for those two calls (with the JSON of Gson) and records the identifier that the Media Session Handler passes to put(). So the identifier in the body of a report is the one that the Media Session Handler chose, but the body itself is built by the test class.
- No Media AS and no Origin are in the chain of this feature: the Media Entry Point is the MPD URL that the application gives, and the Media Session Handler does not find a manifest behind it (its reading of the manifest, features 1 and 4 cover the Media AS).
- The Dynamic Policy, Network Assistance and QoS monitoring procedures of the Media Session Handler are not run: the Dynamic Policy procedures of the Media AF need the real 5G core (feature 2) and the Media Session Handler asks the Android platform for the flow of the media delivery session (the UE address and port of the connection), which a JVM does not have; the Media AF of this build offers no Network Assistance (offerNetworkAssistance is false).
- M5 runs over plain HTTP without OAuth 2.0 access tokens (feature 5 covers authorization and TLS of the Media AF with curl): the Media Session Handler behaviour with access tokens and with CAPIF is not exercised here.
- The answers 202 and 503 of the report operations, and so the storing and retrying of a report that was refused with 503 and the random choice among several Media AF addresses (the Media AF lists one address in the Service Access Information), are not provoked by the Media AF in a short run.
- The XML metrics report is the Media Player's content, a minimal well-formed QoE report document: the Media AF accepts any well-formed XML as a QM10 report, so the content is not proven; only that the Media Session Handler submits what the Media Player gave, with the media type of the scheme, to the address of the configuration.
