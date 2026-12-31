# Feature 6: HTTP conventions of the Media AF (M1, M5, M3d), the HTTP version at M3, and the configuration of the Media AS over M3d

Written by `run.sh` from the real run of 2026-12-31 01:40:27 CET (12 s). Nothing in this file is typed in by hand.

## What was tested

| Item | Version |
|---|---|
| TS 26.510 | V19.2.0 (clauses 7.1.1, 7.1.4.2 to 7.1.4.4, 5.2.8.2, 8.8.3.1) |
| TS 26.512 | V19.3.0 (clauses 6.2.1.2, 6.2.3.3.1, 4.5.4, 7.6.4.2, 7.6.4.5) |
| TS 29.500 | V19.7.1 (clause 5.2.2, HTTP standard headers) |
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
| 1 | The Provider provisions a Provisioning Session, a Server Certificate, a Content Hosting Configuration (caching, URL signature, certificate) and a Consumption Reporting Configuration | 5.2.2.2, 5.2.4.2, 5.2.8.2, 5.2.12.2 of TS 26.510 | 5 of 5 | pass | - | c281a6aca89e |
| 2 | The Media AF configures the Media AS over M3d: the Server Certificate first, then the Content Hosting Configuration with the caching rule and the URL signature; the Media AS answers success, and the instructions have their effect at M4d | 4.3 and 4.5.4 of TS 26.512; 5.2.8.2 and 8.8.3.1 of TS 26.510; 7.6.4.2 and 7.6.4.5 of TS 26.512 | 12 of 12 | pass | `ed993b90cd70` | c281a6aca89e |
| 3 | A configuration that the Media AS cannot take (geo-fencing, for which this install has no table of address ranges): the Media AS answers that it was not successful, and the Media AF answers the Provider that it is unable to provision (500) and leaves the configuration uncreated | 4.5.4 of TS 26.512; 5.2.8.2 of TS 26.510; 5.4.2 of TS 26.501 | 4 of 4 | pass | `ed993b90cd70` | c281a6aca89e |
| 4 | The Media AF uses HTTP at M3 in a version that the Media AS supports: every request of the Media AF is answered over the connection that it started with that version | 6.2.1.2 of TS 26.512; 7.1.1 of TS 26.510 | 3 of 3 | pass | `3298540d7485` | c281a6aca89e |
| 5 | The Media AF exposes HTTP/1.1 and HTTP/2 endpoints at M1, M5 and M3d: the same resource is served in both versions, with the same representation and the same validators | 7.1.1 of TS 26.510; 6.2.1.1 of TS 26.512; 3.3 and 3.4 of RFC 9113 | 11 of 11 | pass | `3954b6bda6f9`, `d69e71cc7a90` | c281a6aca89e |
| 6 | Every answer of the Media AF that carries a resource has a strong entity tag, a Last-Modified date and a max-age, at M1, M5 and M3d, in both versions; the standard headers of the answers are the ones that TS 29.500 lists | 7.1.1, 7.1.4.2 of TS 26.510; 5.2.2.2 of TS 29.500; 6.2.3.3.1 of TS 26.512 | 9 of 9 | pass | `3954b6bda6f9`, `9572f74f8c34`, `3e211a2feac8`, `77e88153d0c7`, `54463ffb3650`, `d69e71cc7a90`, `7db45751296a` | c281a6aca89e |
| 7 | Conditional requests: If-None-Match and If-Modified-Since on GET (304), and If-Match on POST, PUT, PATCH and DELETE (412 when the tag differs), in both versions | 7.1.1, 7.1.4.3 and 7.1.4.4 of TS 26.510; 13.1 and 13.2 of RFC 9110 | 9 of 9 | pass | `3954b6bda6f9`, `19a4e3ab915e`, `91d65bd07433`, `a5e5b390058c` | c281a6aca89e |

## Checks that failed

None.

## Rows

A row is proven when every check that names it passed in this run. Row ids, cards, levels and verdicts are those of the requirement packets and the verdict files of the audit (read only).

| Row | Card | Level | Audit verdict | Requirement (cut) | Step | Result | Commit |
|---|---|---|---|---|---|---|---|
| `ed993b90cd70` | 9 | may | implemented | The steps are as follows: 3: Configure 5GMSd AS instance(s): The 5GMSd AF configures the related 5GMSd AS i... | 2, 3 | pass | c281a6aca89e |
| `3298540d7485` | 226 | may | implemented | The 5GMS AF may use any supported HTTP protocol version at reference point M3. | 4 | pass | c281a6aca89e |
| `3954b6bda6f9` | 226 | shall | implemented | Implementations of the 5GMS AF shall comply with clause 7.1.1 of TS 26.510 [56]. | 5, 6, 7 | pass | c281a6aca89e |
| `d69e71cc7a90` | 210 | shall | implemented | If successful, the Media AF shall reply with a 200 (OK) HTTP response message that includes a representatio... | 5, 6 | pass | c281a6aca89e |
| `3e211a2feac8` | 226 | shall | implemented | All responses from the Media AF that carry a resource message body shall include: - a strong entity tag for... | 6 | pass | c281a6aca89e |
| `54463ffb3650` | 377 | shall | implemented | All responses from the Media AF that carry a resource message body shall include: - a predicted time-to-liv... | 6 | pass | c281a6aca89e |
| `77e88153d0c7` | 377 | shall | implemented | All responses from the Media AF that carry a resource message body shall include: - a resource modification... | 6 | pass | c281a6aca89e |
| `7db45751296a` | 377 | shall | implemented | All responses from the Media AF that carry a message body shall provide a strong entity tag in the form of... | 6 | pass | c281a6aca89e |
| `9572f74f8c34` | 223 | shall | implemented | Standard HTTP headers shall be used in accordance with clause 5.2.2 of TS 29.500 [30] for both HTTP/1.1 [26... | 6 | pass | c281a6aca89e |
| `19a4e3ab915e` | 233 | shall | implemented | All endpoints exposed at reference points M1, M3 and M5 shall support the conditional HTTP requests If-None... | 7 | pass | c281a6aca89e |
| `91d65bd07433` | 377 | shall | implemented | All API endpoints on the Media AF that expose the HTTP GET method shall support conditional requests using... | 7 | pass | c281a6aca89e |
| `a5e5b390058c` | 377 | shall | implemented | All API endpoints on the Media AF that expose the HTTP POST, PUT, PATCH or DELETE methods shall support con... | 7 | pass | c281a6aca89e |

## Observations that no sentence of the pinned clauses demands

Implementation choices of the components and gaps of the specification that the run saw; they are neither a pass nor a failure.

- step m3-version, `v3.as`: The Media AF started its connections to the Media AS with HTTP/2 (prior knowledge). The M3 port of the Media AS answers curl as follows (HTTP version and status): HTTP/1.1: 1.1 200; HTTP/2 prior knowledge: 2 200. The clause lets the Media AF use any supported version and says nothing on which versions the Media AS exposes at M3.
- step headers, `h.error-max-age`: The error answers carry Cache-Control None (404) and None (405). Clause 7.1.4.2 asks for max-age on the answers that carry a resource message body; an error body is not a resource, so max-age is not judged.
- step headers, `h.server-fqdn`: The Server header names 5GMSAF-127.0.0.22. Clause 6.2.3.3.1 of TS 26.512 asks for the FQDN of the Media AF exposed to the requesting client; the requests of this run address the Media AF by IP address (no FQDN exists in the private namespace), so the FQDN part is not judged.

## Inconsistencies in the pinned specifications met by this run

The run follows the text of the clause and does not count these against the components.

- `chc-baseurl-required`: TS26510_Maf_Provisioning_ContentHosting.yaml (BaseDistributionConfiguration) lists baseURL as required and not read-only, but clause 5.2.8.2 of TS 26.510 says that the baseURL of a distribution configuration in pull mode shall always be omitted from the creation request.

## What this test cannot prove here

- TLS 1.3 and the starting mechanism of HTTP/2 for https (ALPN, RFC 9113 clause 3.2) are run in feature 5; this feature runs the Media AF with cleartext HTTP, where the starting mechanism is the prior knowledge of RFC 9113 clause 3.3. The Upgrade mechanism of RFC 7540 clause 3.2 is not part of RFC 9113 and is not tested (curl --http2 is answered with HTTP/1.1).
- Content Preparation Templates are part of CMMF (excluded from this work): the part of the procedure of clause 4.3 of TS 26.501 that configures the Media AS with templates is not run.
- Geo-fencing: the Media AF passes the instruction to the Media AS and the Media AS refuses it for lack of the operator table of address ranges of this install; what the Media AS then does with a client address is not run (no client location in the namespace, see feature 4).
- HTTP/3 at M1, M3 and M5 is not demanded by clause 7.1.1 of TS 26.510. The HTTP version used by the Media AS as a client of M3d (the Media AS may use any supported version) is not run: the Media AS of this chain is not configured to call the Media AF.
- The Media Session Handler is not run: the client of M5 and M3d is curl. Which HTTP version the Media Session Handler of an Android device uses is not shown.
- Uplink, data collection, CMMF, RTC, eMBMS and 5MBS delivery are outside this feature.
