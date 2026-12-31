# Feature 13: CMCD client data of M4d requests reported to the Media AF over M3d (Provider, Media AF, Media AS, Origin, client)

Written by `run.sh` from the real run of 2026-12-31 01:43:46 CET (68 s). Nothing in this file is typed in by hand.

## What was tested

| Item | Version |
|---|---|
| TS 26.510 | V19.2.0 (Service Access Information, metrics reporting at M3 and M5, Metrics Reporting Configuration) |
| TS 26.512 | V19.3.0 (M3d procedures, CMCD schemes, client data report format, G.5 CMCD in DASH) |
| TS 26.501 | V19.4.0 (client data collection and in-band reporting, clause 5.13) |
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
| 1 | The Provider provisions a Content Hosting Configuration (pull ingest from the Origin) and Metrics Reporting Configurations of the CMCD schemes; the Media AF configures the Media AS over M3 | 5.2.2, 5.2.8, 5.2.11 and 8.11.3.1 of TS 26.510; 4.5.4 and 7.8.1 of TS 26.512 | 5 of 5 | pass | - | c281a6aca89e |
| 2 | The Media AS reads the Service Access Information of the Media AF at M3d, finds the CMCD configurations in it and polls it again with a conditional request | 4.5.6 and 4.5.9 of TS 26.512; 5.3.2.3 and 5.3.5.1 of TS 26.510 | 7 of 7 | pass | `886ac48292d4`, `f05be60186d3`, `f8787f1e7b57`, `fbbb35cc944f` | c281a6aca89e |
| 3 | Clients request the manifest and segments at M4d with CMCD information; the Media AS reports it to the Media AF at M3d as the configurations ask (classes, keys, sampling, window, interval, end of the session) | 10.5.1, 11.4.3.3 of TS 26.512; 5.3.5.1, 5.3.5.2, 9.5.3.2 and 8.11.3.1 of TS 26.510; 4.5.9 of TS 26.512 | 51 of 51 | pass | `304ea9b7c7f4`, `af43401e6909`, `67e99efbe569`, `ebe6a0e51051`, `e76225f3ade5`, `23392a79d2c9`, `ca741d3718a1`, `438ed1be1f2a`, `da2d3afd0b63`, `45399da036fc`, `99dbca7ae586`, `7f7fee61d1cf`, `a098d47d0549`, `e59eaa71dfa8`, `641dba06b978`, `49a6d841761b`, `280c20330665`, `fd26878667ea`, `2b4d5f130bc4`, `3eb237821376`, `57980e7f54f8`, `0b7e433337db`, `c688987c5b97`, `bf2aef95a827`, `e972a4923a53`, `0a48a0fba06b`, `886ac48292d4`, `12f0565ae1d5`, `2f56b58d1d6c`, `4c8ed66a3b0f`, `df3224c5aa64`, `5ba41dffc915`, `631b306746a5`, `ecb56c939a14`, `1c433cc86ef1`, `de81a43cfd63`, `f4a4dcd6b8a3`, `216fa7950f78`, `eec6fe2e1fb0`, `71bfc30fc293`, `dfa7f8188839`, `c44792a69333`, `174e0d4ac8a2`, `a94d0aed517a`, `da0f16456fbe`, `9326d2fd8912`, `94326185e0cf`, `31fe8b54a7f9`, `5bcb0d3f8fb6`, `8cdfe5539c69`, `930e33acbee3`, `0fe8b81a8b0e`, `09038f468274`, `724b0316a465`, `3188e844e076`, `cb2b2b3bd9b5`, `18f22eb2332a`, `14784eab4e7c`, `9cffa38b6cb6`, `26f0950f7dc0`, `c4010581f81c`, `e89485f51dbe` | c281a6aca89e |
| 4 | While a media delivery session is open the Provider removes one Metrics Reporting Configuration and adds another: the Media AS notices it at its next read and stops reporting the one and starts reporting the other | 5.3.5.1 of TS 26.510; 4.5.6 of TS 26.512 | 6 of 6 | pass | `99dbca7ae586`, `fbbb35cc944f` | c281a6aca89e |

## Checks that failed

None.

## Rows

A row is proven when every check that names it passed in this run. Row ids, cards, levels and verdicts are those of the requirement packets and the verdict files of the audit (read only).

| Row | Card | Level | Audit verdict | Requirement (cut) | Step | Result | Commit |
|---|---|---|---|---|---|---|---|
| `886ac48292d4` | 81 | shall | implemented | Furthermore: - Before a media delivery session is started, the metrics reporting entity shall check if the... | 2, 3 | pass | c281a6aca89e |
| `f05be60186d3` | 141 | describes | implemented | 1c: The 5GMSd AF also configures the 5GMSd AS to extract client data from media requests at reference point... | 2 | pass | c281a6aca89e |
| `f8787f1e7b57` | 141 | describes | implemented | Figure 5.13.2-1 illustrates a scenario where client data collection and in-band reporting by the 5GMSd AS i... | 2 | pass | c281a6aca89e |
| `fbbb35cc944f` | 81 | shall | implemented | Furthermore: - During the course of the media delivery session, the metrics reporting entity shall periodic... | 2, 4 | pass | c281a6aca89e |
| `09038f468274` | 247 | may | implemented | **rtp integer.** “Property name: rtp / Type: integer / Cardinality: 0..1 / Description: Requested throughpu... | 3 | pass | c281a6aca89e |
| `0a48a0fba06b` | 133 | shall | implemented | **samples array(MetricsSample).** “Property name: samples / Type: array(MetricsSample) / Cardinality: 1..1... | 3 | pass | c281a6aca89e |
| `0b7e433337db` | 133 | shall | implemented | **sessionId MediaDeliverySessionId.** “Property name: sessionId / Type: MediaDeliverySessionId / Cardinalit... | 3 | pass | c281a6aca89e |
| `0fe8b81a8b0e` | 247 | may | implemented | **nrr string.** “Property name: nrr / Type: string / Cardinality: 0..1 / Description: Next range request. [... | 3 | pass | c281a6aca89e |
| `12f0565ae1d5` | 133 | shall | implemented | **sampleTimestamp DateTime.** “Property name: sampleTimestamp / Type: DateTime / Cardinality: 1..1 / Descri... | 3 | pass | c281a6aca89e |
| `14784eab4e7c` | 82 | shall | implemented | **reportingStartOffset DurationSec.** “Property name: reportingStartOffset / Type: DurationSec / Cardinalit... | 3 | pass | c281a6aca89e |
| `174e0d4ac8a2` | 247 | may | implemented | **ot CmcdObjectType.** “Property name: ot / Type: CmcdObjectType / Cardinality: 0..1 / Description: Object... | 3 | pass | c281a6aca89e |
| `18f22eb2332a` | 81 | shall | implemented | If the metrics reporting procedure is activated for a particular Client Metrics Reporting Configuration, th... | 3 | pass | c281a6aca89e |
| `1c433cc86ef1` | 141 | may | implemented | **cmcdRequestInfo CmcdRequestInfo.** “Property name: cmcdRequestInfo / Type: CmcdRequestInfo / Cardinality:... | 3 | pass | c281a6aca89e |
| `216fa7950f78` | 247 | shall | implemented | **sid string.** “Property name: sid / Type: string / Cardinality: 1..1 / Description: Media delivery sessio... | 3 | pass | c281a6aca89e |
| `23392a79d2c9` | 142 | describes | implemented | 5f: The 5GMSd AS reports the requested client data to the 5GMSd AF via reference point M3d. | 3 | pass | c281a6aca89e |
| `26f0950f7dc0` | 82 | shall | implemented | **reportingDuration DurationSec.** “Property name: reportingDuration / Type: DurationSec / Cardinality: 0..... | 3 | pass | c281a6aca89e |
| `280c20330665` | 81 | describes | implemented | These procedures are used by the Media AS at reference point M3 or else by the Metrics Reporting functions... | 3 | pass | c281a6aca89e |
| `2b4d5f130bc4` | 133 | shall | implemented | **sessions array(MetricsSession).** “Property name: sessions / Type: array(MetricsSession) / Cardinality: 1... | 3 | pass | c281a6aca89e |
| `2f56b58d1d6c` | 142 | shall | implemented | For DASH-based downlink media streaming sessions, the following applies for the reporting of client data by... | 3 | pass | c281a6aca89e |
| `304ea9b7c7f4` | 142 | describes | implemented | 5d: The 5GMSd AS delivers the requested media data to the Media Player at reference point M4d. | 3 | pass | c281a6aca89e |
| `3188e844e076` | 142 | shall | implemented | A 5GMSd AS offering CMCD-based client reporting shall support: This includes for example: - The ability to... | 3 | pass | c281a6aca89e |
| `31fe8b54a7f9` | 247 | may | implemented | **mtp integer.** “Property name: mtp / Type: integer / Cardinality: 0..1 / Description: Measured throughput... | 3 | pass | c281a6aca89e |
| `3eb237821376` | 133 | shall | implemented | **clientId string.** “Property name: clientId / Type: string / Cardinality: 1..1 / Description: Reporting c... | 3 | pass | c281a6aca89e |
| `438ed1be1f2a` | 142 | describes | implemented | 5b: The 5GMSd AS extracts and processes client data from this request. | 3 | pass | c281a6aca89e |
| `45399da036fc` | 133 | may | implemented | (The QoE metrics may, for example, be relayed from in-band client data reports received from the 5GMSd Clie... | 3 | pass | c281a6aca89e |
| `49a6d841761b` | 82 | shall | implemented | Metrics reports shall be submitted by the metrics reporting entity in a format specified by the metrics sch... | 3 | pass | c281a6aca89e |
| `4c8ed66a3b0f` | 133 | may | implemented | **mediaStreamingClientData MediaStreamingClientData.** “Property name: mediaStreamingClientData / Type: Med... | 3 | pass | c281a6aca89e |
| `57980e7f54f8` | 133 | shall | implemented | **provisioningSessionId ResourceId.** “Property name: provisioningSessionId / Type: ResourceId / Cardinalit... | 3 | pass | c281a6aca89e |
| `5ba41dffc915` | 142 | shall | implemented | - If one or more of the metrics schemes specified in table 7.8.1-1 is indicated in the client metrics repor... | 3 | pass | c281a6aca89e |
| `5bcb0d3f8fb6` | 247 | may | implemented | **dl integer.** “Property name: dl / Type: integer / Cardinality: 0..1 / Description: Deadline expressed in... | 3 | pass | c281a6aca89e |
| `631b306746a5` | 141 | may | implemented | **cmcdSessionInfo CmcdSessionInfo.** “Property name: cmcdSessionInfo / Type: CmcdSessionInfo / Cardinality:... | 3 | pass | c281a6aca89e |
| `641dba06b978` | 131 | shall | implemented | Metrics reports shall be submitted to the 5GMS AF in a format specified by the metrics reporting scheme in... | 3 | pass | c281a6aca89e |
| `67e99efbe569` | 142 | shall not | implemented | CMCD information conveyed to the 5GMSd AS at reference point M4d (see clause 10.5) shall not be included in... | 3 | pass | c281a6aca89e |
| `71bfc30fc293` | 247 | may | implemented | **st CmcdStreamType.** “Property name: st / Type: CmcdStreamType / Cardinality: 0..1 / Description: Stream... | 3 | pass | c281a6aca89e |
| `724b0316a465` | 247 | may | implemented | **bs boolean.** “Property name: bs / Type: boolean / Cardinality: 0..1 / Description: Buffer starvation. [T... | 3 | pass | c281a6aca89e |
| `7f7fee61d1cf` | 133 | shall | implemented | QoE metrics reports following the syntax of this reporting envelope shall be identified with the MIME media... | 3 | pass | c281a6aca89e |
| `8cdfe5539c69` | 247 | may | implemented | **bl integer.** “Property name: bl / Type: integer / Cardinality: 0..1 / Description: Buffer length express... | 3 | pass | c281a6aca89e |
| `930e33acbee3` | 247 | may | implemented | **nor RelativeUri.** “Property name: nor / Type: RelativeUri / Cardinality: 0..1 / Description: Next object... | 3 | pass | c281a6aca89e |
| `9326d2fd8912` | 247 | may | implemented | **tb integer.** “Property name: tb / Type: integer / Cardinality: 0..1 / Description: Top bit rate expresse... | 3 | pass | c281a6aca89e |
| `94326185e0cf` | 247 | may | implemented | **su boolean.** “Property name: su / Type: boolean / Cardinality: 0..1 / Description: Start-up. [Table 11.4... | 3 | pass | c281a6aca89e |
| `99dbca7ae586` | 81 | shall | implemented | The metrics reporting entity shall decide whether to activate the metrics reporting procedure for a particu... | 3, 4 | pass | c281a6aca89e |
| `9cffa38b6cb6` | 81 | shall | implemented | If the metrics reporting procedure is activated for a particular Client Metrics Reporting Configuration, th... | 3 | pass | c281a6aca89e |
| `a098d47d0549` | 133 | shall | implemented | QoE metrics reports following the syntax of this reporting envelope shall be identified with the MIME media... | 3 | pass | c281a6aca89e |
| `a94d0aed517a` | 247 | may | implemented | **d integer.** “Property name: d / Type: integer / Cardinality: 0..1 / Description: Object duration express... | 3 | pass | c281a6aca89e |
| `af43401e6909` | 142 | describes | implemented | The 5GMSd AS checks if the requested data is already cached and if not, requests the data from the upstream... | 3 | pass | c281a6aca89e |
| `bf2aef95a827` | 133 | may | implemented | **contentId string.** “Property name: contentId / Type: string / Cardinality: 0..1 / Description: Identifyi... | 3 | pass | c281a6aca89e |
| `c4010581f81c` | 142 | shall | implemented | A 5GMSd AS offering CMCD-based client reporting shall support: This includes for example: - The ability to... | 3 | pass | c281a6aca89e |
| `c44792a69333` | 247 | may | implemented | **pr number.** “Property name: pr / Type: number / Cardinality: 0..1 / Description: Playback rate. [Table 1... | 3 | pass | c281a6aca89e |
| `c688987c5b97` | 82 | shall | implemented | Metrics schemes specified by 3GPP shall make provision to convey the media delivery session identifier in t... | 3 | pass | c281a6aca89e |
| `ca741d3718a1` | 81 | shall | implemented | The metrics reporting entity shall decide whether to activate the metrics reporting procedure for a particu... | 3 | pass | c281a6aca89e |
| `cb2b2b3bd9b5` | 81 | shall | implemented | If the metrics reporting procedure is activated for a particular Client Metrics Reporting Configuration, th... | 3 | pass | c281a6aca89e |
| `da0f16456fbe` | 247 | may | implemented | **br integer.** “Property name: br / Type: integer / Cardinality: 0..1 / Description: Encoded bit rate expr... | 3 | pass | c281a6aca89e |
| `da2d3afd0b63` | 142 | describes | implemented | Client data is initially sent to the 5GMSd AS via reference point M4d, and from there provided to the 5GMSd... | 3 | pass | c281a6aca89e |
| `de81a43cfd63` | 141 | may | implemented | **cmcdStatusInfo CmcdStatusInfo.** “Property name: cmcdStatusInfo / Type: CmcdStatusInfo / Cardinality: 0..... | 3 | pass | c281a6aca89e |
| `df3224c5aa64` | 133 | shall | implemented | At least one of the following properties shall be present in a MetricsSample object: mediaStreamingClientData. | 3 | pass | c281a6aca89e |
| `dfa7f8188839` | 247 | may | implemented | **sf CmcdStramingFormat.** “Property name: sf / Type: CmcdStramingFormat / Cardinality: 0..1 / Description:... | 3 | pass | c281a6aca89e |
| `e59eaa71dfa8` | 131 | shall | implemented | The Content-Type HTTP request header shall be set in accordance with the relevant metrics reporting scheme... | 3 | pass | c281a6aca89e |
| `e76225f3ade5` | 142 | describes | implemented | These procedures are used by the metrics reporting function of the 5GMSd AS to submit QoE metrics reports (... | 3 | pass | c281a6aca89e |
| `e89485f51dbe` | 81 | shall | implemented | When the media delivery session comes to an end, the metrics reporting entity shall disable its reporting i... | 3 | pass | c281a6aca89e |
| `e972a4923a53` | 142 | shall | implemented | A 5GMSd AS offering CMCD-based client reporting shall support: This includes for example: - The ability to... | 3 | pass | c281a6aca89e |
| `ebe6a0e51051` | 142 | shall | implemented | To determine whether and how to send metrics reports to the 5GMSd AF at reference point M3d, the 5GMSd AS s... | 3 | pass | c281a6aca89e |
| `ecb56c939a14` | 141 | may | implemented | **cmcdObjectInfo CmcdObjectInfo.** “Property name: cmcdObjectInfo / Type: CmcdObjectInfo / Cardinality: 0..... | 3 | pass | c281a6aca89e |
| `eec6fe2e1fb0` | 247 | may | implemented | **cid string.** “Property name: cid / Type: string / Cardinality: 0..1 / Description: Content identifier. [... | 3 | pass | c281a6aca89e |
| `f4a4dcd6b8a3` | 142 | may | implemented | **v integer.** “Property name: v / Type: integer / Cardinality: 0..1 / Description: CMCD specification vers... | 3 | pass | c281a6aca89e |
| `fd26878667ea` | 133 | shall | implemented | **reportTimestamp DateTime.** “Property name: reportTimestamp / Type: DateTime / Cardinality: 1..1 / Descri... | 3 | pass | c281a6aca89e |

## Inconsistencies in the pinned specifications met by this run

The run follows the text of the clause and does not count these against the components.

- `chc-baseurl-required`: TS26510_Maf_Provisioning_ContentHosting.yaml (BaseDistributionConfiguration) lists baseURL as required and not read-only, but clause 5.2.8.2 of TS 26.510 says that the baseURL of a distribution configuration in pull mode shall always be omitted from the creation request.
- `metrics-session-provisioing`: TS26510_Maf_SessionHandling_MetricsReporting.yaml (MetricsSession) spells the property provisioingSessionId; table 9.5.3.2-2 of TS 26.510 has provisioningSessionId. The tests follow the table.
- `sai-urlfilters-required`: TS26510_Maf_SessionHandling_ServiceAccessInformation.yaml (clientMetricsReportingConfigurations) lists urlFilters as required (with minItems 0), but table 9.2.3.1-1 of TS 26.510 gives it the cardinality 0..1, asks for a non-empty list when it is present and says that when it is not specified reporting is done for all media delivery sessions. The tests follow the table: a Client Metrics Reporting Configuration without urlFilters is correct.

## What this test cannot prove here

- The Media Player is not run: the client at M4d is curl with CMCD information built by the test from the pinned tables (the CMCD keys and their types, the query argument and the four request headers of the CMCD specification). Which keys a player sends, when it sends them and which transmission mode it uses (clause 10.5.1 of TS 26.512, the requirements on the Media Player) are not proven.
- The CMCD specification itself (CTA-5004) and the CMCD clauses of ISO/IEC 23009-1 are not in the cache of the specifications: the syntax of the query argument and of the headers, and what a server does with a key that it does not know, are read from the way the tests build the requests, not checked against the text of CTA-5004.
- The random choice of clause 5.3.5.1 of TS 26.510 for a samplePercentage between 0 and 100 is not tested (a value 100 always activates and a value 0 never does; nothing in between can be checked by one run). One of several serverAddresses is chosen at random by the Media AS: the Service Access Information of this chain lists one address, so the random choice is not exercised.
- locationFilter (the Media AS cannot know the location of the UE, so it does not report for a configuration with a location filter) and the crossing thresholds (positiveCrossingThresholds, negativeCrossingThresholds) are not exercised: the Provider command line of this chain does not provision a UE location and the unit tests of the Media AS prove the threshold arithmetic alone.
- What the Media AF does with the CMCD information after it has stored the report (post-processing, exposure to the Application Provider or the NWDAF, the Data Collection AF, reference points R4 and R6) is outside this feature: data collection exposure and DCAF are excluded.
- The other metrics schemes (the 3GPP DASH scheme, the VR scheme) are reported by the Media Session Handler at M5 and not by the Media AS (feature 3a and the Session Handler lane); only the check that the Media AS does not report for them is made here. Uplink, CMMF, RTC and eMBMS are outside this feature.
- M1, M3 and M3d run over plain HTTP without OAuth 2.0 access tokens here (the token of the Media AS at the Media AF is the subject of the authorization step of another feature): authorization is not exercised.
