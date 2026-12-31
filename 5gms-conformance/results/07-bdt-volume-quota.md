# Feature 7: quota of a Background Data Transfer window (Provider, Media AF, real PCF of an Open5GS core)

Written by `run.sh` from the real run of 2026-12-31 01:40:38 CET (11 s). Nothing in this file is typed in by hand.

## What was tested

| Item | Version |
|---|---|
| TS 26.510 | V19.2.0 (5.2.7.1, 5.3.3.2, 5.5.2, 8.7.3.1) |
| TS 29.554 | V19.2.1 (Npcf_BDTPolicyControl) |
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
| 1 | The 5G core is up: the PCF answers at its SBI and holds the PDU session of the UE, and it holds no Background Data Transfer policy yet | 5.5.1, 5.5.3.1 of TS 26.510 | 3 of 3 | pass | - | c281a6aca89e |
| 2 | The Provider provisions two Policy Templates with different numbers of UEs and volumes per UE; the Media AF passes the numbers of each window to the real PCF | 5.2.7.1, 5.2.7.2, 5.5.2, 8.7.3.1 of TS 26.510; clause 5.3.2 of TS 29.554 | 17 of 17 | pass | `13526eb697a7` | c281a6aca89e |
| 3 | Dynamic Policy Instances are admitted for a window until its quota is used, and the next one is forbidden (403); the room of a destroyed instance is free again | 5.2.7.1, 5.3.3.2 and 5.3.3.5 of TS 26.510 | 8 of 8 | pass | `13526eb697a7` | c281a6aca89e |

## Checks that failed

None.

## Rows

A row is proven when every check that names it passed in this run. Row ids, cards, levels and verdicts are those of the requirement packets and the verdict files of the audit (read only).

| Row | Card | Level | Audit verdict | Requirement (cut) | Step | Result | Commit |
|---|---|---|---|---|---|---|---|
| `13526eb697a7` | 205 | describes | implemented | Pre-requisites: The 5GMSd Application Provider has negotiated a Service Level Agreement with the 5GMS Syste... | 2, 3 | pass | c281a6aca89e |

## Observations that no sentence of the pinned clauses demands

Implementation choices of the components and gaps of the specification that the run saw; they are neither a pass nor a failure.

- step admission, `q.volume`: A client that estimates 6000000 bytes for its window (the estimatedDataVolumePerUe of the template is 2000000, the product with numberOfUes 3 is 6000000) was answered 201 by the Media AF. The Media AF admits by the number of UEs and the bit rates; the clause calls estimatedDataVolumePerUe an average volume and the product an estimate of the maximum, not a limit that an instance is compared with.

## Inconsistencies in the pinned specifications met by this run

The run follows the text of the clause and does not count these against the components.

- `bdt-windows-object`: TS26510_Maf_Provisioning_PolicyTemplates.yaml (BdtPolicySchedule) types windows as one object, but clause 8.7.3.2 of TS 26.510 says array(object) with at least one window specification (and the file names the bit rate limits aggregatedDownlinkBitRate and aggregatedUplinkBitRate where the clause has aggregateDownlinkBitRateLimit and aggregateUplinkBitRateLimit). The tests follow the clause; the content of the windows is therefore not checked against the file.

## What this test cannot prove here

- The volume of data that clients really transfer in a window is counted by the user plane (the UPF of the core, charging) and not by the Media AF or the PCF: a UE that transfers more than its share, and the refusal of its traffic, are not exercised. The Media AF bounds the volume through the number of UEs that it admits (numberOfUes, whose product with estimatedDataVolumePerUe is the estimate of the clause); it does not compare the volume that a client estimates with estimatedDataVolumePerUe (the observation of the step admission records what it does).
- The Service Level Agreement itself (the quota that the Media Application Provider negotiated with the operator) is an agreement and not an interface: the run shows how the numbers of the Policy Template reach the PCF and how the Media AF admits instances, not that the quota was negotiated.
- The PCF is the Open5GS PCF: what it does when the quota of a policy is exceeded in the user plane is its own behaviour; the notification channel (MQTT) for the warning notifications of Background Data Transfer is run in feature 8 for the Service Access Information only.
- The 5G core is the Open5GS core of the build tree with a simulated gNB and UE: radio quality of service and a real UE are not proven. M1, M5 and the management interface run over plain HTTP without access tokens.
- Uplink, data collection, CMMF, RTC, eMBMS and 5MBS delivery are outside this feature.
