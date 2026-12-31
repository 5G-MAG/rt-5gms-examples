# Feature 3b: two Media ASs behind one Media AF (Provider, Media AF, two Media ASs, Origin, client)

Written by `run.sh` from the real run of 2026-12-31 01:39:07 CET (19 s). Nothing in this file is typed in by hand.

## What was tested

| Item | Version |
|---|---|
| TS 26.510 | V19.2.0 (Provisioning M1, Media AF) |
| TS 26.512 | V19.3.0 (M3, M4, ingest, cache purging) |
| TS 26.501 | V19.4.0 (procedure of content hosting provisioning with several Application Servers) |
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
| 1 | The Provider creates a Content Hosting Configuration: the Media AF configures both Media ASs over M3 and confirms the creation to the Provider only when both have taken it | 5.2.8.2, 5.2.8.3 of TS 26.510; 4.5.4.1 to 4.5.4.4 of TS 26.512; 5.4.2 of TS 26.501 | 10 of 10 | pass | `ed993b90cd70`, `beed5fc13240`, `b95337933f86` | c281a6aca89e |
| 2 | A client reads from each Media AS separately: each pulls from the Origin on its own and keeps its own cache | 4.6.1, 8.2, 10.1 of TS 26.512 | 3 of 3 | pass | - | c281a6aca89e |
| 3 | The Provider purges the cache: the Media AF has both Media ASs purge, and the answer is the total of the cache entries that both purged | 5.2.8.6 of TS 26.510; 7.6.4.3 and 4.5.4.9 of TS 26.512 | 9 of 9 | pass | `34dc3b62e318`, `a4c19fc323ce`, `f533e98d758b`, `70faf6e52551` | c281a6aca89e |
| 4 | The Provider destroys the Content Hosting Configuration: the Media AF removes it from both Media ASs, and neither serves the content any more | 5.2.8.5 of TS 26.510; 4.5.4.5 of TS 26.512 | 6 of 6 | pass | `0f292cb9a624` | c281a6aca89e |
| 5 | One Media AS is not there when a Content Hosting Configuration is created: the creation fails with 500 and an error message body, and nothing is left in the Media AF or in the other Media AS | 5.2.8.2 of TS 26.510; 5.4.2 of TS 26.501; 4.5.4.2 of TS 26.512 | 7 of 7 | pass | `8cfd63772542`, `0f7124e1e52a`, `e0b523a6cd77` | c281a6aca89e |

## Checks that failed

None.

## Rows

A row is proven when every check that names it passed in this run. Row ids, cards, levels and verdicts are those of the requirement packets and the verdict files of the audit (read only).

| Row | Card | Level | Audit verdict | Requirement (cut) | Step | Result | Commit |
|---|---|---|---|---|---|---|---|
| `b95337933f86` | 6 | describes | implemented | This procedure is used by the 5GMSd AF to create a new Content Hosting Configuration resource in the target... | 1 | pass | c281a6aca89e |
| `beed5fc13240` | 6 | shall | implemented | **Create Content Hosting Configuration {afResourceId}.** “Operation: Create Content Hosting Configuration /... | 1 | pass | c281a6aca89e |
| `ed993b90cd70` | 9 | may | implemented | The steps are as follows: 3: Configure 5GMSd AS instance(s): The 5GMSd AF configures the related 5GMSd AS i... | 1 | pass | c281a6aca89e |
| `34dc3b62e318` | 6 | describes | implemented | This procedure is used by the 5GMSd AF to purge one or more content items from the 5GMSd AS cache associate... | 3 | pass | c281a6aca89e |
| `70faf6e52551` | 9 | shall | implemented | If the procedure is successful, the Media AF shall return one of the following response messages: - 204 (No... | 3 | pass | c281a6aca89e |
| `a4c19fc323ce` | 76 | shall | implemented | If the procedure is successful, the Media AF shall return one of the following response messages: - 200 (OK... | 3 | pass | c281a6aca89e |
| `f533e98d758b` | 9 | should | implemented | The resource body should indicate the total number of cache entries purged encoded as a positive JSON integer. | 3 | pass | c281a6aca89e |
| `0f292cb9a624` | 6 | describes | implemented | This procedure is used by the 5GMSd AF to destroy a Content Hosting Configuration resource in the target 5G... | 4 | pass | c281a6aca89e |
| `0f7124e1e52a` | 9 | shall | implemented | In this case, the Content Hosting Configuration resource shall remain in an uncreated state in the Media AF. | 5 | pass | c281a6aca89e |
| `8cfd63772542` | 6 | shall | implemented | If the request is acceptable but the Media AF is unable to provision the resources required by the supplied... | 5 | pass | c281a6aca89e |
| `e0b523a6cd77` | 9 | shall | implemented | The steps are as follows: In case of partial failure, the configuration shall be removed from all 5GMSd AS... | 5 | pass | c281a6aca89e |

## Observations that no sentence of the pinned clauses demands

Implementation choices of the components and gaps of the specification that the run saw; they are neither a pass nor a failure.

- step hosting, `h.time`: The creation with two Media ASs took 0.8 s at M1 (the Media AF answers when the last Media AS has taken the configuration).
- step one-down, `o.time`: The refused creation was answered after 5.0 s.

## Inconsistencies in the pinned specifications met by this run

The run follows the text of the clause and does not count these against the components.

- `chc-baseurl-required`: TS26510_Maf_Provisioning_ContentHosting.yaml (BaseDistributionConfiguration) lists baseURL as required and not read-only, but clause 5.2.8.2 of TS 26.510 says that the baseURL of a distribution configuration in pull mode shall always be omitted from the creation request.
- `m3-purge-200`: TS26512_Mas_Configuration_ContentHosting.yaml lists only 204 (and errors) for the purge operation, but clause 4.5.4.9 of TS 26.512 says that the Media AS returns 200 (OK) when entries were purged and that the resource body should then indicate the number of entries purged as a positive JSON integer.

## What this test cannot prove here

- Two Media AS processes of the same build run on two loopback addresses of one machine: the selection of an Application Server by the Media AF for a Provisioning Session (by location, load or capability) and the steering of a client to one of them (DNS, the 3GPP Service URL) are not exercised; the client names the Media AS that it reads from.
- The Media AF binds every Application Server of its configuration to a Provisioning Session (the clauses leave the choice to the Media AF); a Provisioning Session that is bound to only some of them is not exercised.
- The update of a Content Hosting Configuration and of a Server Certificate with several Media ASs, and an Application Server that answers late or not at all during a purge, are not exercised here (the unit tests of the Media AF cover them with a harness).
- The creation answers 500 when one Application Server cannot take the configuration; the clauses do not say how long the Media AF may wait. The time that it took is recorded, not judged.
- M1, M3 and M4 run over plain HTTP; the requests that the Media AF sends to each Media AS over M3 are read from a passive recorder in front of the M3 port of that Media AS. Uplink, data collection, CMMF, RTC and eMBMS are outside this feature.
