# Feature 5: transport security and authorization of the Media AF (M1, M5 and M3d)

Written by `run.sh` from the real run of 2026-12-31 01:40:14 CET (19 s). Nothing in this file is typed in by hand.

## What was tested

| Item | Version |
|---|---|
| TS 26.510 | V19.2.0 (clauses 7.1.1, 7.4.2 and 7.4.3) |
| TS 26.501 | V19.4.0 (clause 5.2.5) |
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
| 1 | TLS 1.3 is supported at M1, M5 and M3d, and the endpoints answer both HTTP/1.1 and HTTP/2 | 7.1.1 of TS 26.510 | 13 of 13 | pass | `ceda11fb4042` | c281a6aca89e |
| 2 | OAuth 2.0 at M1: the Media AF issues an access token with the client credentials grant and checks it as resource server (no token 401, wrong scope or method 403) | 7.4.1 and 7.4.2 of TS 26.510 | 12 of 12 | pass | `515df5363275`, `e94feb524cfa`, `2a2cc25fdcf1`, `5d0c8af7ef65`, `31a743cfbc02` | c281a6aca89e |
| 3 | The Media Application Provider (m1-client) provisions over https with OAuth 2.0 client credentials: it asks for the token, presents it, and is refused with a wrong secret or too small a scope | 7.1.1, 7.4.2 of TS 26.510 | 7 of 7 | pass | `515df5363275`, `2a2cc25fdcf1` | c281a6aca89e |
| 4 | OAuth 2.0 at M5 and M3d: the same rules for the Media Session Handler (and the Media AS): no token 401, a token of another scope 403, the right token 200 | 7.4.3 of TS 26.510 | 10 of 10 | pass | `b757ab73e58c`, `550fd179e000`, `0ff46647b87a`, `5d0c8af7ef65`, `31a743cfbc02`, `58b533c5e607` | c281a6aca89e |
| 5 | An access token stops working when its lifetime has passed, at M1 and at M5, and a new token works | 7.4.2, 7.4.3 of TS 26.510 | 5 of 5 | pass | - | c281a6aca89e |
| 6 | The Provider destroys the Provisioning Sessions over https with its token, and the Media AF has nothing of them left | 5.2.2.6 of TS 26.510 | 3 of 3 | pass | - | c281a6aca89e |

## Checks that failed

None.

## Rows

A row is proven when every check that names it passed in this run. Row ids, cards, levels and verdicts are those of the requirement packets and the verdict files of the audit (read only).

| Row | Card | Level | Audit verdict | Requirement (cut) | Step | Result | Commit |
|---|---|---|---|---|---|---|---|
| `ceda11fb4042` | 223 | shall | implemented | In both protocol versions, TLS version 1.3 [29] shall be supported and HTTPS interactions should be used on... | 1 | pass | c281a6aca89e |
| `2a2cc25fdcf1` | 237 | shall | implemented | Otherwise, when the OAuth 2.0 [47] framework is used for authorisation of Maf_Provisioning service operatio... | 2, 3 | pass | c281a6aca89e |
| `31a743cfbc02` | 237 | shall | implemented | Based on the content of the supplied access token, the Media AF shall determine whether the API invoker is... | 2, 4 | pass | c281a6aca89e |
| `515df5363275` | 237 | should | implemented | Access to the Maf_Provisioning API of the Media AF should be authorised by means of the OAuth 2.0 protocol... | 2, 3 | pass | c281a6aca89e |
| `5d0c8af7ef65` | 237 | shall | implemented | The Media AF shall enable secure provision of information in the Media Delivery System by authenticated and... | 2, 4 | pass | c281a6aca89e |
| `e94feb524cfa` | 237 | may | implemented | Aligned with the provisions for securing northbound APIs defined in TS 33.122 [34], access to the provision... | 2 | pass | c281a6aca89e |
| `0ff46647b87a` | 237 | shall | implemented | Otherwise, when the OAuth 2.0 [47] framework is used to authorise API invocations of Maf_SessionHandling se... | 4 | pass | c281a6aca89e |
| `550fd179e000` | 237 | shall | implemented | Access to the Maf_SessionHandling API of the Media AF shall be authorised by means of the OAuth 2.0 protoco... | 4 | pass | c281a6aca89e |
| `58b533c5e607` | 237 | shall | implemented | Otherwise, when the OAuth 2.0 [47] framework is used to authorise API invocations of Maf_SessionHandling se... | 4 | pass | c281a6aca89e |
| `b757ab73e58c` | 237 | may | implemented | Aligned with the provisions for securing southbound APIs defined in TS 23.222 [33] access to the media sess... | 4 | pass | c281a6aca89e |

## Observations that no sentence of the pinned clauses demands

Implementation choices of the components and gaps of the specification that the run saw; they are neither a pass nor a failure.

- step tls, `t.tls12`: a handshake restricted to TLS 1.2 at M1 is refused (clause 7.1.1 of TS 26.510 demands TLS 1.3 support and does not forbid an older version)

## Inconsistencies in the pinned specifications met by this run

The run follows the text of the clause and does not count these against the components.

- `chc-baseurl-required`: TS26510_Maf_Provisioning_ContentHosting.yaml (BaseDistributionConfiguration) lists baseURL as required and not read-only, but clause 5.2.8.2 of TS 26.510 says that the baseURL of a distribution configuration in pull mode shall always be omitted from the creation request.

## What this test cannot prove here

- The authorization code grant at M5 (table 7.4.3-1 of TS 26.510, clause 5.2.5.3 of TS 26.501) and an access token that the Media Application Provider issues and that the Media AF verifies with the Provider (clause 5.2.5.2 of TS 26.501, the audit card 305, row 1ba8422b685c): the Media AF of this build is the authorization server with the client credentials grant only, so there is nothing to run.
- CAPIF as the authorization server (clauses 7.4.2 and 7.4.3 of TS 26.510 when CAPIF is used for external API exposure): the mode of the Media AF that registers at a CAPIF core function is not run; there is no CAPIF core function in the chain.
- The Media AS as the client of M3d: the Media AS of this build can obtain a token at the AF, but the chain does not configure it to. M3d is tested with curl in the role of the Media AS, so "the Media AS obtains a token" is not shown, only that the AF plays both roles at its M3d endpoint.
- The Media Session Handler as the client of M5: curl asks for the token and presents it. The Android Session Handler is not run.
- That the Media AF refuses cleartext HTTP: clause 7.1.1 of TS 26.510 says that TLS 1.3 shall be supported and that HTTPS "should be used in preference"; no sentence makes a cleartext listener forbidden. The addresses with a tls section of the configuration answer TLS only (the other features run the Media AF with plain HTTP), which is a property of that configuration and not claimed as a requirement.
- The HTTP/2 starting mechanism for cleartext (prior knowledge, RFC 9113 clause 3.3) at M1, M3 and M5: the addresses of this run offer TLS only, so the mechanism for https (ALPN, RFC 9113 clause 3.2) is the one used.
- Mutual authentication of the clients by certificate (verify_client_cacert), token revocation, refresh tokens and the renewal of a token by the Provider before it expires are not tested.
- Uplink (Media Streamer, 5GMSu, Content Publishing), data collection (R4/DCAF), CMMF, RTC, eMBMS and 5MBS delivery are excluded from this work.
