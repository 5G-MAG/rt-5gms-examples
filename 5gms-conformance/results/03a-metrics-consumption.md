# Feature 3a: consumption and metrics reporting (Provider at M1, client at M5, Media AF)

Written by `run.sh` from the real run of 2026-12-31 01:38:47 CET (11 s). Nothing in this file is typed in by hand.

## What was tested

| Item | Version |
|---|---|
| TS 26.510 | V19.2.0 (M1 reporting configurations, Service Access Information, M5 reporting) |
| TS 26.512 | V19.3.0 (metrics schemes and vocabularies, client data) |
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
| 1 | The Provider creates two Provisioning Sessions; before any reporting configuration exists the Service Access Information lists none | 5.2.2.2, 5.3.2.3 and 9.2.3.1 of TS 26.510 | 5 of 5 | pass | `78e86755669a`, `8b8d8fa5df69`, `e7b7dd7d5694` | c281a6aca89e |
| 2 | The Provider creates, reads, updates and refuses a Consumption Reporting Configuration at M1; the Service Access Information at M5 lists it with the Media AF addresses | 5.2.12.2 to 5.2.12.5, 8.12.3.1 and 9.2.3.1 of TS 26.510 | 24 of 24 | pass | `5eb12b629c77`, `f3926f47be31`, `d08532693cda`, `7240b1b047d6`, `8b8d8fa5df69`, `7fd45d98b4c5`, `93595732b82d`, `3b1897e68c34`, `fd3cfc3375b9`, `15c8013b2bf3`, `6c9c3590c350`, `7649b9e8cb38`, `7944e8c1dcfc`, `e8fe6cae2303`, `207f26451592`, `23f8a5b5cd9c`, `d637ac81a664` | c281a6aca89e |
| 3 | The Provider creates, reads, updates and refuses Metrics Reporting Configurations at M1; the Service Access Information at M5 lists them with the Media AF addresses | 5.2.11.2 to 5.2.11.5, 8.11.3.1, 9.2.3.1 of TS 26.510; 7.8.1 and E.2 of TS 26.512 | 18 of 18 | pass | `28a33447c695`, `4f62aa6377b3`, `dc559a0b9705`, `2379db4a88f5`, `4750a18cc526`, `dfff33e2adc1`, `78c2cd7be1e5`, `6a4cfff1c451`, `dc6be17a3483`, `9236e7651c64`, `8c2150034c12`, `bc1aec816f1e`, `71fc2d438dd2`, `1510d0cea098` | c281a6aca89e |
| 4 | The Service Access Information at M5 lists the consumption configuration, the metrics configurations and the Media AF addresses to report to | 5.3.2.3, 9.2.3.1, 9.5.2 and 9.6.2 of TS 26.510 | 15 of 15 | pass | `78e86755669a`, `9298aa20a82a`, `acb130db47b8`, `09b40562d881`, `99294a77af69`, `c6bae07b7b1f`, `e959afac9eb1`, `1b67a239196a`, `1d389a3f49d1`, `c82cae91a580`, `3d3c9f3fd0d4`, `87375ea01794`, `9caa7dcb521f`, `c59f17a62cd6`, `23f8a5b5cd9c`, `7fd45d98b4c5`, `8b8d8fa5df69`, `93595732b82d`, `d637ac81a664`, `b9b4614259de` | c281a6aca89e |
| 5 | A client submits consumption reports to the address in the Service Access Information: accepted with 200, kept by the Media AF; reports that cannot be accepted are refused | 5.3.6.2, 9.6.2, 9.6.3.1 and 9.6.3.2 of TS 26.510 | 17 of 17 | pass | `b84785131641`, `b9b4614259de`, `f5364f9b8288` | c281a6aca89e |
| 6 | A client submits metrics reports to the address in the Service Access Information: accepted with 200, kept by the Media AF; reports that cannot be accepted are refused | 5.3.5.2, 9.5.2, 9.5.3.2 of TS 26.510; 11.4.3 of TS 26.512 | 17 of 17 | pass | `60851f568457`, `d79d0af7d53f`, `e7b7dd7d5694` | c281a6aca89e |
| 7 | The Provider destroys the configurations: the Service Access Information no longer lists them and reports are no longer accepted | 5.2.11.5, 5.2.12.5, 5.3.5.2 and 5.3.6.2 of TS 26.510 | 12 of 12 | pass | `3191299a3092`, `ebdebfea6f91`, `e324d9a02fa3`, `3150d4803e31` | c281a6aca89e |

## Checks that failed

None.

## Rows

A row is proven when every check that names it passed in this run. Row ids, cards, levels and verdicts are those of the requirement packets and the verdict files of the audit (read only).

| Row | Card | Level | Audit verdict | Requirement (cut) | Step | Result | Commit |
|---|---|---|---|---|---|---|---|
| `78e86755669a` | 122 | may | implemented | **clientMetricsReportingConfigurations array(object).** “Property name: clientMetricsReportingConfiguration... | 1, 4 | pass | c281a6aca89e |
| `8b8d8fa5df69` | 122 | may | implemented | Property name: clientConsumptionReportingConfiguration / Type: object / Cardinality: 0..1 / Description: Pr... | 1, 2, 4 | pass | c281a6aca89e |
| `e7b7dd7d5694` | 78 | shall | implemented | If metrics reporting is not provisioned for the Provisioning Session in question, the Media AF shall return... | 1, 6 | pass | c281a6aca89e |
| `15c8013b2bf3` | 69 | shall | implemented | The replacement Consumption Reporting Configuration resource representation shall be provided in the body o... | 2 | pass | c281a6aca89e |
| `207f26451592` | 69 | shall | implemented | In this case, the Consumption Reporting Configuration resource shall remain in the state immediately prior... | 2 | pass | c281a6aca89e |
| `23f8a5b5cd9c` | 122 | shall | implemented | **\/ \/ reportingInterval \/ DurationSec \/ 0..1 \/ The time interval, expressed in ....** “Property name:... | 2, 4 | pass | c281a6aca89e |
| `3b1897e68c34` | 64 | shall | implemented | If the supplied Consumption Reporting Configuration is not supported by the Media AF, the create operation... | 2 | pass | c281a6aca89e |
| `5eb12b629c77` | 69 | shall | implemented | The request URL shall be a well-known sub-resource of the Provisioning Session resource, as specified in cl... | 2 | pass | c281a6aca89e |
| `6c9c3590c350` | 64 | shall | implemented | If the operation is otherwise successful, the Media AF shall return a 200 (OK) HTTP response message that i... | 2 | pass | c281a6aca89e |
| `7240b1b047d6` | 64 | shall | implemented | The response message body shall be a representation of the current state of the Consumption Reporting Confi... | 2 | pass | c281a6aca89e |
| `7649b9e8cb38` | 69 | may | implemented | All available parameters may be updated.” *(the sentence before it: “This operation is invoked by the Media... | 2 | pass | c281a6aca89e |
| `7944e8c1dcfc` | 64 | shall | implemented | If successful, the Media AF shall return a 200 (OK) HTTP response message that includes a representation of... | 2 | pass | c281a6aca89e |
| `7fd45d98b4c5` | 122 | shall | implemented | **\/ \/ accessReporting \/ boolean \/ 1..1 \/ Indicates whether the consumption report….** “Property name:... | 2, 4 | pass | c281a6aca89e |
| `93595732b82d` | 122 | shall | implemented | **\/ \/ samplePercentage \/ Percentage \/ 1..1 \/ The percentage of media delivery ses….** “Property name:... | 2, 4 | pass | c281a6aca89e |
| `d08532693cda` | 64 | shall | implemented | Upon successful creation of the resource, the Media AF shall return a 201 (Created) response message and th... | 2 | pass | c281a6aca89e |
| `d637ac81a664` | 122 | shall | implemented | **\/ \/ serverAddresses \/ array(AbsoluteUrl) \/ 1..1 \/ A list of Media AF addresses….** “Property name: s... | 2, 4 | pass | c281a6aca89e |
| `e8fe6cae2303` | 64 | shall | implemented | If the supplied Consumption Reporting Configuration is not acceptable to the Media AF, the update operation... | 2 | pass | c281a6aca89e |
| `f3926f47be31` | 69 | shall | implemented | The HTTP request message body shall be a Consumption Reporting Configuration resource representation, as sp... | 2 | pass | c281a6aca89e |
| `fd3cfc3375b9` | 69 | shall | implemented | In this case, the Consumption Reporting Configuration resource shall remain in an uncreated state in the Me... | 2 | pass | c281a6aca89e |
| `1510d0cea098` | 78 | shall | implemented | In this case, the Metrics Reporting Configuration resource in the Media AF shall remain in the state immedi... | 3 | pass | c281a6aca89e |
| `2379db4a88f5` | 82 | shall | implemented | The response message body shall be a representation of the current state of the Metrics Reporting Configura... | 3 | pass | c281a6aca89e |
| `28a33447c695` | 82 | shall | implemented | The request URL shall be a well-known sub-resource of the Provisioning Session resource representing its Me... | 3 | pass | c281a6aca89e |
| `4750a18cc526` | 78 | describes | implemented | Each such resource is assigned a different Metrics Reporting Configuration identifier by the Media AF.” *(t... | 3 | pass | c281a6aca89e |
| `4f62aa6377b3` | 82 | shall | implemented | The HTTP request message body shall be a Metrics Reporting Configuration resource representation, as specif... | 3 | pass | c281a6aca89e |
| `6a4cfff1c451` | 82 | shall | implemented | The HTTP GET method shall be used for this purpose, citing the resource identifier of the target Metrics Re... | 3 | pass | c281a6aca89e |
| `71fc2d438dd2` | 78 | shall | implemented | Attempts to modify read-only properties of the target Metrics Reporting Configuration resource shall be rej... | 3 | pass | c281a6aca89e |
| `78c2cd7be1e5` | 82 | shall | implemented | In this case, the Metrics Reporting Configuration resource shall remain in an uncreated state in the Media AF. | 3 | pass | c281a6aca89e |
| `8c2150034c12` | 82 | may | implemented | All available properties may be updated. | 3 | pass | c281a6aca89e |
| `9236e7651c64` | 82 | shall | implemented | The replacement Metric Reporting Configuration resource representation shall be provided in the body of the... | 3 | pass | c281a6aca89e |
| `bc1aec816f1e` | 78 | shall | implemented | If the metrics scheme or any of the metrics cited in the supplied Metrics Reporting Configuration is not su... | 3 | pass | c281a6aca89e |
| `dc559a0b9705` | 78 | shall | implemented | Upon successful creation of the resource, the Media AF shall return a 201 (Created) response message and th... | 3 | pass | c281a6aca89e |
| `dc6be17a3483` | 78 | shall | implemented | If successful, the Media AF shall return a 200 (OK) HTTP response message that includes a representation of... | 3 | pass | c281a6aca89e |
| `dfff33e2adc1` | 78 | shall | implemented | If the metrics scheme or any of the metrics cited in the supplied Metrics Reporting Configuration is not su... | 3 | pass | c281a6aca89e |
| `09b40562d881` | 122 | shall | implemented | Property name: samplePercentage / Type: Percentage / Cardinality: 1..1 / Description: The percentage of med... | 4 | pass | c281a6aca89e |
| `1b67a239196a` | 122 | shall | implemented | Property name: urlFilters / Type: array(string) / Cardinality: 0..1 / Description: A non-empty list of Medi... | 4 | pass | c281a6aca89e |
| `1d389a3f49d1` | 122 | shall | implemented | Property name: dataNetworkName / Type: Dnn / Cardinality: 0..1 / Description: The name of the Data Network... | 4 | pass | c281a6aca89e |
| `3d3c9f3fd0d4` | 122 | shall | implemented | Property name: positiveCrossingThresholds / Type: map(Uri -> array(Float)) / Cardinality: 0..1 / Descriptio... | 4 | pass | c281a6aca89e |
| `87375ea01794` | 122 | shall | implemented | Property name: negativeCrossingThresholds / Type: map(Uri -> array(Float)) / Cardinality: 0..1 / Descriptio... | 4 | pass | c281a6aca89e |
| `9298aa20a82a` | 122 | shall | implemented | Property name: metricsReportingConfigurationId / Type: ResourceId / Cardinality: 1..1 / Description: The id... | 4 | pass | c281a6aca89e |
| `99294a77af69` | 122 | shall | implemented | Property name: reportingInterval / Type: DurationSec / Cardinality: 0..1 / Description: The time interval,... | 4 | pass | c281a6aca89e |
| `9caa7dcb521f` | 122 | shall | implemented | Property name: metrics / Type: array(Uri) / Cardinality: 0..1 / Description: A list of one or more QoE metr... | 4 | pass | c281a6aca89e |
| `acb130db47b8` | 122 | shall | implemented | Property name: scheme / Type: Uri / Cardinality: 1..1 / Description: A URI identifying the metrics scheme t... | 4 | pass | c281a6aca89e |
| `b9b4614259de` | 69 | shall | implemented | Where the first three path elements shall be substituted by the consumption reporting entity with one of th... | 4, 5 | pass | c281a6aca89e |
| `c59f17a62cd6` | 210 | shall | implemented | Property name: serverAddresses / Type: array(AbsoluteUrl) / Cardinality: 1..1 / Description: A list of Medi... | 4 | pass | c281a6aca89e |
| `c6bae07b7b1f` | 122 | shall | implemented | Property name: reportingDuration / Type: DurationSec / Cardinality: 0..1 / Description: The period of time... | 4 | pass | c281a6aca89e |
| `c82cae91a580` | 122 | shall | implemented | Property name: sliceScope / Type: array(Snssai) / Cardinality: 0..1 / Description: The set of network slice... | 4 | pass | c281a6aca89e |
| `e959afac9eb1` | 122 | shall | implemented | Property name: reportingStartOffset / Type: DurationSec / Cardinality: 0..1 / Description: The time offset... | 4 | pass | c281a6aca89e |
| `b84785131641` | 64 | shall | implemented | If the operation is otherwise successful, the Media AF shall return a 200 (OK) HTTP response message with a... | 5 | pass | c281a6aca89e |
| `f5364f9b8288` | 64 | shall | implemented | If consumption reporting is not provisioned for the Provisioning Session in question, the Media AF shall re... | 5 | pass | c281a6aca89e |
| `60851f568457` | 78 | shall | implemented | If the operation is otherwise successful, the Media AF shall return a 200 (OK) HTTP response message with a... | 6 | pass | c281a6aca89e |
| `d79d0af7d53f` | 78 | shall | implemented | If the HTTP request message indicates a MIME content type in the Content-Type request header that is not co... | 6 | pass | c281a6aca89e |
| `3150d4803e31` | 64 | shall | implemented | As a result, the Media AF shall release any associated resources, purge any cached data, and remove any cor... | 7 | pass | c281a6aca89e |
| `3191299a3092` | 82 | shall | implemented | The HTTP DELETE method shall be used for this purpose, citing the resource identifier of the target Metrics... | 7 | pass | c281a6aca89e |
| `e324d9a02fa3` | 78 | shall | implemented | As a result, the Media AF shall release any associated resources, discard any pending metrics reports, and... | 7 | pass | c281a6aca89e |
| `ebdebfea6f91` | 82 | should | implemented | Any subsequent operations citing the resource identifier of a destroyed Metrics Reporting Configuration sho... | 7 | pass | c281a6aca89e |

## Observations that no sentence of the pinned clauses demands

Implementation choices of the components and gaps of the specification that the run saw; they are neither a pass nor a failure.

- step consumption, `c.patch.merge`: A JSON merge patch that names only reportingInterval changed accessReporting as well: before the patch the Media AF held True, after it False (samplePercentage 50.5 before, 50.5 after). The media type application/merge-patch+json leaves the members that the patch does not name as they are (RFC 7396); the clause says that the replacement representation is in the body of the request, so it is not clear that the clause demands merge semantics. Reported as a candidate defect of the Media AF.
- step consumption-report, `r.where`: No clause names the place where the Media AF keeps an accepted report; this Media AF writes one file per report below maf.dataCollectionDir/<provisioning session>/consumption_reports or metrics_reports, and the tests read them there.

## Inconsistencies in the pinned specifications met by this run

The run follows the text of the clause and does not count these against the components.

- `consumption-duration-minimum`: TS26510_Maf_SessionHandling_ConsumptionReporting.yaml (ConsumptionReportingUnit) makes the minimum of duration exclusive, so that 0 is not allowed. Table 9.6.3.2-1 of TS 26.510 says that the value shall not be negative and that media consumed for less than 1 second should be reported with duration = 0. The tests follow the table.
- `endpoint-address-portnumber`: TS26510_CommonData.yaml (EndpointAddress) requires the property portNumber, which the schema does not define; it defines portNumbers (an array with at least one member). Table 7.3.3.11-1 of TS 26.510 gives portNumbers, array(Uint16), 1..1. The tests follow the table.
- `m5-report-status`: TS26510_Maf_SessionHandling_ConsumptionReporting.yaml and TS26510_Maf_SessionHandling_MetricsReporting.yaml list 202 and 204 (and errors) for the submission of a report and not 200, but clauses 5.3.5.2 and 5.3.6.2 of TS 26.510 say that the Media AF shall return a 200 (OK) HTTP response message with an empty body to acknowledge the successful processing of the report. The Media AF follows the clauses and so do the tests.
- `metrics-session-provisioing`: TS26510_Maf_SessionHandling_MetricsReporting.yaml (MetricsSession) spells the property provisioingSessionId; table 9.5.3.2-2 of TS 26.510 has provisioningSessionId. The tests follow the table.
- `sai-urlfilters-required`: TS26510_Maf_SessionHandling_ServiceAccessInformation.yaml (clientMetricsReportingConfigurations) lists urlFilters as required (with minItems 0), but table 9.2.3.1-1 of TS 26.510 gives it the cardinality 0..1, asks for a non-empty list when it is present and says that when it is not specified reporting is done for all media delivery sessions. The tests follow the table: a Client Metrics Reporting Configuration without urlFilters is correct.

## What this test cannot prove here

- The Media Session Handler of the Android client is not run: the client at M5 is plain curl with reports that are built from the pinned OpenAPI files. Which of the listed server addresses a client chooses (at random), when it reports (intervals, offsets, thresholds, sampling, location filters) and what it measures are behaviour of the client and are not proven.
- Only the JSON metrics report of the CMCD schemes is submitted as a valid report. The XML reports of the 3GPP DASH scheme (QM10) and the VR scheme are not built (their format is in TS 26.247 and TS 26.118, which this feature does not pin); a malformed XML report is submitted to show that it is refused.
- Where the Media AF keeps an accepted report is read from maf.dataCollectionDir, which no clause names. The onward path of reports to a data collection function (R4, DCAF) is outside this feature, as are uplink, CMMF, RTC and eMBMS.
- The answers 202 (Accepted) and 503 (Service Unavailable) of the submit operations are not provoked: the Media AF stores a report before it answers, and an overloaded endpoint cannot be made to happen reliably in a short run.
- M1 and M5 run over plain HTTP without OAuth 2.0 access tokens: authorization and transport security are not exercised.
