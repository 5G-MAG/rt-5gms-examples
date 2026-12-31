# Feature 4: delivery features at M4d (Provider, Media AF, Media AS, Origin, client)

Written by `run.sh` from the real run of 2026-12-31 01:39:55 CET (47 s). Nothing in this file is typed in by hand.

## What was tested

| Item | Version |
|---|---|
| TS 26.510 | V19.2.0 (Content Hosting Configuration, table 8.8.3.1-1) |
| TS 26.512 | V19.3.0 (M3, M4d, caching, URL signing, ingest) |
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
| 1 | The Provider provisions a Server Certificate and a Content Hosting Configuration with caching, path rewrite and URL signing; the Media AF passes them to the Media AS over M3 | 5.2.8.2, 5.2.8.3, 8.8.3.1 of TS 26.510; 4.5.4.1 to 4.5.4.4, 6.0.2.2 of TS 26.512 | 11 of 11 | pass | `9a39d6a4a10d` | c281a6aca89e |
| 2 | Caching configurations at M4d: the URL pattern filter selects the directives (the first match applies), noCache and maxAge decide what the Media AS keeps and signals, the status code filter limits the directives, and a URL that no pattern matches gets the directives of the origin | 7.6.4.2 of TS 26.512; 8.8.3.1 and 7.3.3.13 of TS 26.510 | 13 of 13 | pass | `9e77dff0da07`, `d0fcf7b1c3e4`, `06f192697f91`, `c4fd57984cb5`, `791ad5a8a58e`, `16708585a31f`, `c8eb6452f7fa`, `6e046ce18c01`, `aec9a68a0318`, `e2f143bc4943`, `d23f84246189`, `be99b52614ba`, `7f055ca5df31`, `17deae79cfc3`, `30118d27cbee`, `25ee675d996d`, `cd0ebe82c942` | c281a6aca89e |
| 3 | A caching configuration whose cachingDirectives leave out noCache: the default is false, so the Media AS keeps the resource for the maxAge and signals the time-to-live instead of marking it not to be cached | 7.3.3.13 of TS 26.510; 8.8.3.1 of TS 26.510; 7.6.4.2 of TS 26.512 | 2 of 2 | pass | `16708585a31f`, `c8eb6452f7fa` | c281a6aca89e |
| 4 | The statusCodeFilters of a caching configuration limit its cachingDirectives to those origin status codes: an origin answer with another status code is not given the directives of the rule, the directives of the origin apply to it | 7.3.3.13 of TS 26.510; 8.8.3.1 of TS 26.510; 7.6.4.2 of TS 26.512 | 7 of 7 | pass | `17deae79cfc3`, `30118d27cbee` | c281a6aca89e |
| 5 | A distribution configuration that has caching configurations, none of which matches the requested URL: the caching directives that were received from the origin apply | 7.6.4.2 of TS 26.512; 8.8.3.1 of TS 26.510 | 4 of 4 | pass | `9e77dff0da07` | c281a6aca89e |
| 6 | The maxAge of a caching configuration counts from the time the Media AS ingested the resource, not from the last access: an access at 0.6 times the maxAge does not extend the period, and the time-to-live that the Media AS signals goes down | 8.8.3.1 of TS 26.510; 7.6.4.2 of TS 26.512 | 4 of 4 | pass | `25ee675d996d` | c281a6aca89e |
| 7 | Request path rewrite at M4d: the path rewrite rules are applied in order to the path after the distribution base URL, the first matching rule applies, the mapped path replaces the matched portion, the leaf is kept and the Origin is asked for the rewritten path | 8.2 of TS 26.512; 8.8.3.1 of TS 26.510 | 7 of 7 | pass | `b3f9ddd64eb9` | c281a6aca89e |
| 8 | URL signing at M4d: a URL with a valid token and expiry is served, a URL with an absent, malformed, expired or wrong token is refused with 403 before the Origin is asked, and with useIPAddress the token is bound to the address of the client | 7.6.4.5 of TS 26.512; 8.8.3.1 of TS 26.510 | 20 of 20 | pass | `24d14214b895`, `77bee4c17daa`, `780f9dab71e5`, `583c0eaa7ecf`, `21940561b621`, `108225e304f7`, `888a22d5b177`, `c2ecef10fd81`, `6ac64cc3e535`, `84364f927fb0`, `96c14ef9bb57` | c281a6aca89e |
| 9 | Two distribution configurations of one Content Hosting Configuration with different URL signatures: each one enforces its own passphrase | 7.6.4.5 of TS 26.512; 8.8.3.1 of TS 26.510 | 2 of 2 | pass | `3274d08114c6`, `d09408cf062e` | c281a6aca89e |
| 10 | The Provider offers delivery feature configurations that the clauses forbid: the Media AF refuses them at M1 and names the property, while the limits themselves are accepted | 8.8.3.1 of TS 26.510; 7.6.4.2, 7.6.4.5, 8.2 of TS 26.512 | 9 of 9 | pass | `17deae79cfc3`, `30118d27cbee`, `b3f9ddd64eb9`, `f41c4f81a6a9`, `791ad5a8a58e` | c281a6aca89e |
| 11 | Transport at M4d: the distribution with a Server Certificate answers a TLS handshake with that certificate, HTTP/1.1 is exposed on the default ports with and without TLS, and the content types of the entry point and of the segments are those of the configuration and of the Origin | 6.0.2.2, 6.2.1.2 of TS 26.512; 8.8.3.1 of TS 26.510 | 8 of 8 | pass | `9a39d6a4a10d` | c281a6aca89e |
| 12 | The Provider destroys the Provisioning Session: the Media AS serves none of the distributions any more, signed or not | 5.2.2.6, 5.2.8.5 of TS 26.510; 4.5.4.6 of TS 26.512 | 5 of 5 | pass | - | c281a6aca89e |

## Checks that failed

None.

## Rows

A row is proven when every check that names it passed in this run. Row ids, cards, levels and verdicts are those of the requirement packets and the verdict files of the audit (read only).

| Row | Card | Level | Audit verdict | Requirement (cut) | Step | Result | Commit |
|---|---|---|---|---|---|---|---|
| `9a39d6a4a10d` | 227 | shall | implemented | The 5GMS AS shall expose all service locations at reference point M4 via the default listening port number(... | 1, 11 | pass | c281a6aca89e |
| `06f192697f91` | 5 | shall | implemented | The 5GMSd AS shall use the DistributionConfiguration.CachingConfigurations[ ].urlPatternFilter property of... | 2 | pass | c281a6aca89e |
| `16708585a31f` | 5 | shall | implemented | **\/ \/ \/ noCache \/ boolean \/ 0..1 \/ If set to true, indicates that the media res….** “Property name: n... | 2, 3 | pass | c281a6aca89e |
| `17deae79cfc3` | 9 | shall | implemented | **\/ \/ \/ statusCodeFilters \/ array(integer) \/ 0..1 \/ The set of HTTP origin resp….** “Property name: s... | 2, 4, 10 | pass | c281a6aca89e |
| `25ee675d996d` | 10 | describes | implemented | The maxAge value applies relative to the time when a transport resource was ingested by the 5GMSd AS, defin... | 2, 6 | pass | c281a6aca89e |
| `30118d27cbee` | 227 | shall | implemented | Property name: statusCodeFilters / Data type: array(integer) / Cardinality: 0..1 / Description: The set of... | 2, 4, 10 | pass | c281a6aca89e |
| `6e046ce18c01` | 9 | may | implemented | A distribution configuration defined within the Content Hosting Configuration may specify caching rules to... | 2 | pass | c281a6aca89e |
| `791ad5a8a58e` | 5 | shall | implemented | **\/ \/ urlPatternFilter \/ string \/ 1..1 \/ A pattern used to match media resource U….** “Property name:... | 2, 10 | pass | c281a6aca89e |
| `7f055ca5df31` | 5 | shall | implemented | **\/ \/ cachingDirectives \/ object \/ 1..1 \/ If a urlPatternFilter applies to a reso….** “Property name:... | 2 | pass | c281a6aca89e |
| `9e77dff0da07` | 3 | shall | implemented | In case no caching configuration is identified as a match, the 5GMSd AS shall apply the caching directives... | 2, 5 | pass | c281a6aca89e |
| `aec9a68a0318` | 5 | shall | implemented | A caching directive shall indicate that a matching transport resource is: - To be cached for maxAge seconds... | 2 | pass | c281a6aca89e |
| `be99b52614ba` | 227 | shall | implemented | Property name: maxAge / Data type: Unit32 / Cardinality: 0..1 / Description: The caching time-to-live perio... | 2 | pass | c281a6aca89e |
| `c4fd57984cb5` | 5 | shall | implemented | A caching directive shall indicate that a matching transport resource is: - Not to be cached by the 5GMSd A... | 2 | pass | c281a6aca89e |
| `c8eb6452f7fa` | 227 | shall | implemented | Property name: noCache / Data type: boolean / Cardinality: 0..1 / Description: If set to true, media resour... | 2, 3 | pass | c281a6aca89e |
| `cd0ebe82c942` | 3 | should not | implemented | At the time t_ingest + maxAge, the transport resource is considered stale and should not be served from the... | 2 | pass | c281a6aca89e |
| `d0fcf7b1c3e4` | 10 | shall | implemented | In the case where a distribution configuration has multiple caching configurations and a transport resource... | 2 | pass | c281a6aca89e |
| `d23f84246189` | 3 | may | implemented | The maxAge value may be signalled by the 5GMSd AS at reference point M4d service locations using the Expire... | 2 | pass | c281a6aca89e |
| `e2f143bc4943` | 227 | shall | implemented | **cachingDirectives object.** “Property name: cachingDirectives / Data type: object / Cardinality: 1..1 / D... | 2 | pass | c281a6aca89e |
| `b3f9ddd64eb9` | 5 | shall | implemented | Property name: pathRewriteRules / Data Type: array(PathRewriteRule) / Cardinality: 0..1 / Description: An o... | 7, 10 | pass | c281a6aca89e |
| `108225e304f7` | 3 | shall | implemented | For all transport resources requested at reference point M4d that match the regular expression specified in... | 8 | pass | c281a6aca89e |
| `21940561b621` | 76 | shall | implemented | The expiry time shall be the string representation of the number of seconds from 1970-01-01T00:00:00Z UTC u... | 8 | pass | c281a6aca89e |
| `24d14214b895` | 76 | shall | implemented | Given the above, the authentication token shall be calculated as: token := SHA512(url&UrlSignature.tokenExp... | 8 | pass | c281a6aca89e |
| `583c0eaa7ecf` | 76 | shall | implemented | The expiry time of the signed URL, tokenExpiry, shall be included as an additional query parameter in the U... | 8 | pass | c281a6aca89e |
| `6ac64cc3e535` | 9 | shall | implemented | **\/ \/ passphraseName \/ string \/ 1..1 \/ The name of the token parameter to be used….** “Property name:... | 8 | pass | c281a6aca89e |
| `77bee4c17daa` | 3 | shall | implemented | For all transport resources requested at reference point M4d that match the regular expression specified in... | 8 | pass | c281a6aca89e |
| `780f9dab71e5` | 3 | shall | implemented | For all transport resources requested at reference point M4d that match the regular expression specified in... | 8 | pass | c281a6aca89e |
| `84364f927fb0` | 9 | may | implemented | **\/ \/ ipAddressName \/ string \/ 0..1 \/ The name of the token parameter that is enc….** “Property name:... | 8 | pass | c281a6aca89e |
| `888a22d5b177` | 3 | shall | implemented | For all transport resources requested at reference point M4d that match the regular expression specified in... | 8 | pass | c281a6aca89e |
| `96c14ef9bb57` | 6 | shall | implemented | **\/ \/ useIPAddress \/ boolean \/ 1..1 \/ If set to true, the IP address of the Media….** “Property name:... | 8 | pass | c281a6aca89e |
| `c2ecef10fd81` | 9 | shall | implemented | The parameter name for the passphrase to be used in the authentication token shall be provided by passphras... | 8 | pass | c281a6aca89e |
| `3274d08114c6` | 9 | shall | implemented | The shared secret shall be provided in the urlSignature.passphrase property of the Content Hosting Configur... | 9 | pass | c281a6aca89e |
| `d09408cf062e` | 5 | may | implemented | Property name: urlSignature / Data Type: object / Cardinality: 0..1 / Description: Defines the URL signing... | 9 | pass | c281a6aca89e |
| `f41c4f81a6a9` | 9 | shall | implemented | **\/ \/ passphrase \/ string \/ 1..1 \/ A string of between 6 and 50 characters to be….** “Property name: p... | 10 | pass | c281a6aca89e |

## Observations that no sentence of the pinned clauses demands

Implementation choices of the components and gaps of the specification that the run saw; they are neither a pass nor a failure.

- step caching-default, `cd.m3`: the Media AS received the caching directives [{"maxAge": 90}] over M3 for the distribution whose rule leaves out noCache
- step transport, `t.h2.version`: the Media AS negotiated HTTP version 1.1 for a client that offers HTTP/2 over TLS (clause 6.2.1.2 of TS 26.512: HTTP/2 "may" be exposed in addition to HTTP/1.1)
- step transport, `t.tls.version`: the TLS protocol of that handshake is TLSv1.3 (the reference [16] of clause 6.2.1.2 of TS 26.512 is void in the pinned version, so no TLS version is named for M4; clause 7.1.1 of TS 26.510 names TLS 1.3 for the Media AF)
- step transport, `t.tls13`: a handshake restricted to TLS 1.3 (openssl s_client -tls1_3) completes with the certificate verified

## Inconsistencies in the pinned specifications met by this run

The run follows the text of the clause and does not count these against the components.

- `chc-baseurl-required`: TS26510_Maf_Provisioning_ContentHosting.yaml (BaseDistributionConfiguration) lists baseURL as required and not read-only, but clause 5.2.8.2 of TS 26.510 says that the baseURL of a distribution configuration in pull mode shall always be omitted from the creation request.

## What this test cannot prove here

- Geo-fencing (geoFencing of a distribution configuration, clause 7.6.4.6 of TS 26.512) is not built: no clause says how the Media AS learns the location of a client (clause 7.6.4.6 only names the controlled vocabulary of table B.1-1 of TS 26.510), and the namespace has no client location. The Media AS of this build decides from a table of address ranges that the operator supplies, which is an implementation choice that no sentence demands.
- CMCD at M4d: no sentence of the pinned clauses makes the Media AS act on a CMCD key; clause 10.5.1 of TS 26.512 puts the requirements on the Media Player, and clause 4.5.9 lets the Media AS report CMCD information to the Media AF at M3d, which is a data collection function (R4/DCAF excluded) that this lane does not run; nothing at M4d is observable without it.
- HTTP/3 at M4d is optional in clause 6.2.1.2 of TS 26.512 (implementations may additionally expose HTTP/2 or HTTP/3 endpoints); curl of this machine has no QUIC; the HTTP/1.1 endpoint (shall) and the negotiation of HTTP/2 (may) are exercised.
- The compensation for clock skew between origin and Media AS (clause 7.6.4.2 of TS 26.512 says that the 5GMSd AS shall compensate for any synchronization skew between the origin and its own clock) needs an origin whose clock is wrong; the Origin and the Media AS share the clock of this machine.
- The heuristics of intermediate caches and downstream clients (what a Media Player does with the Cache-Control header that the Media AS signals) are not exercised: curl does not cache.
- Domain name aliases and CORS (domainNameAlias), Content Preparation Templates, edge resources, multiple service locations, push ingest and low-latency ingest are outside this feature.
- The canonical domain names are connected to the address of the Media AS by the client (curl --connect-to); the DNS service of the 5G System is not in the chain.
- M1 runs over plain HTTP here (feature 5 runs M1, M5 and M3d with TLS); the requests that the Media AF sends to the Media AS over M3 are read from a passive recorder in front of the M3 port of the Media AS. Uplink, data collection, CMMF, RTC and eMBMS are outside this feature.
