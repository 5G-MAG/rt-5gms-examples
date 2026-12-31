# Feature 14: Server Certificate lifecycle (Provider, Media AF, Media AS, TLS client)

Written by `run.sh` from the real run of 2026-12-31 01:44:02 CET (16 s). Nothing in this file is typed in by hand.

## What was tested

| Item | Version |
|---|---|
| TS 26.510 | V19.2.0 (Server Certificate provisioning, clause 5.2.4; Content Hosting provisioning, clause 5.2.8) |
| TS 26.512 | V19.3.0 (Server Certificate configuration at M3, clauses 4.5.2 and 9.2; Content Hosting Configuration at M3, clause 4.5.4) |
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
| 1 | The Provider reserves a Server Certificate, uploads the signed certificate and creates a Content Hosting Configuration that refers to it; the Media AF gives the Media AS the certificate before the configuration over M3 and the Media AS presents the certificate at the service location | 5.2.4.1 to 5.2.4.5, 5.2.8.2 of TS 26.510; 4.5.2.1 to 4.5.2.3, 4.5.4.3, 9.2 of TS 26.512 | 16 of 16 | pass | `c8cd76ac6abf`, `5c38b2aa436f`, `b3492f282a5e`, `7dd3cf0e34e9`, `6bec4e9e01f6`, `0d4678f7c010`, `57d0731615c0`, `046ce1cf043a`, `5e0a775368d6`, `db9e5e326349`, `c630c7f94bda`, `4d404e33d063` | c281a6aca89e |
| 2 | A Server Certificate cannot be updated at M1; the Provider reserves and uploads a second one and updates the Content Hosting Configuration to refer to it: the Media AF follows at M3 and the TLS client sees the new certificate and no longer the old one | 5.2.4.3, 5.2.4.6, 5.2.8.4 of TS 26.510; 4.5.2.3, 4.5.4.5 of TS 26.512 | 13 of 13 | pass | `c630c7f94bda`, `0d4678f7c010`, `4d404e33d063`, `57d0731615c0` | c281a6aca89e |
| 3 | The Media AS answers the operations of the Server Certificates Configuration API: a certificate that exists, a bundle that replaces the one in use or is identical to it, a bundle that is not usable, a certificate that is still referenced, one that never existed | 4.5.2.3, 4.5.2.5, 4.5.2.6, 9.2.2, 9.2.3 of TS 26.512 | 8 of 8 | pass | `b1d43a85dc10`, `ea4673c4ba8e`, `46c32d7665c7`, `7d2744c5433c`, `7dd3cf0e34e9`, `2c8910312ad4`, `f08ea8f55ad9`, `57d0731615c0` | c281a6aca89e |
| 4 | The Provider destroys the Server Certificates: one that was never uploaded, one that nothing refers to any more, one that the configuration refers to (refused), and last the configuration and then its certificate; the Media AF destroys at the Media AS in an order that the Media AS accepts | 5.2.4.7, 5.2.8.5 of TS 26.510; 4.5.2.6, 4.5.4.6 of TS 26.512 | 12 of 12 | pass | `724669f0f4f3`, `7d2744c5433c`, `f08ea8f55ad9`, `2c8910312ad4`, `c8cd76ac6abf`, `57d0731615c0` | c281a6aca89e |

## Checks that failed

None.

## Rows

A row is proven when every check that names it passed in this run. Row ids, cards, levels and verdicts are those of the requirement packets and the verdict files of the audit (read only).

| Row | Card | Level | Audit verdict | Requirement (cut) | Step | Result | Commit |
|---|---|---|---|---|---|---|---|
| `046ce1cf043a` | 220 | shall | implemented | In each case, the sub-resource path (if any) specified in the second column shall be appended to the URL ba... | 1 | pass | c281a6aca89e |
| `0d4678f7c010` | 185 | may | implemented | The Content Hosting Configuration may also reference Server Certificates configured at reference point M3d.... | 1, 2 | pass | c281a6aca89e |
| `4d404e33d063` | 459 | describes | implemented | Each X.509 server certificate [8] presented by the 5GMSd AS at reference point M4d service locations or at... | 1, 2 | pass | c281a6aca89e |
| `57d0731615c0` | 219 | describes | implemented | This clause defines the Mas_Configuration API invoked by a 5GMS AF on a 5GMS AS instance at reference point... | 1, 2, 3, 4 | pass | c281a6aca89e |
| `5c38b2aa436f` | 220 | shall | implemented | The request URL shall be that of the Server Certificates collection on the 5GMS AS instance.” *(the sentenc... | 1 | pass | c281a6aca89e |
| `5e0a775368d6` | 233 | shall | implemented | with the following components: - {apiSpecificResourceUriPart} shall be set as specified in clause 9. | 1 | pass | c281a6aca89e |
| `6bec4e9e01f6` | 449 | describes | implemented | The Server Certificates Provisioning API is used to provision X.509 [10] server certificates that can be re... | 1 | pass | c281a6aca89e |
| `7dd3cf0e34e9` | 220 | shall | implemented | Server Certificate resource representations shall be PEM-encoded X.509 certificate [8] bundles including th... | 1, 3 | pass | c281a6aca89e |
| `b3492f282a5e` | 218 | describes | implemented | The Server Certificates Configuration API is used to configure X.509 [8] server certificates in a 5GMS AS i... | 1 | pass | c281a6aca89e |
| `c630c7f94bda` | 218 | describes | implemented | All Server Certificate resources are held by the 5GMS AS instance in a flat collection.” *(the sentence bef... | 1, 2 | pass | c281a6aca89e |
| `c8cd76ac6abf` | 218 | shall | implemented | If the operation is successful, the 5GMS AS shall return an HTTP 200 (OK) response. | 1, 4 | pass | c281a6aca89e |
| `db9e5e326349` | 233 | shall | implemented | with the following components: - {apiVersion} shall be set to “v1” in this release. | 1 | pass | c281a6aca89e |
| `2c8910312ad4` | 220 | shall | implemented | In either case the response body shall be a ProblemDetails document as specified in clause 5.2.4.1 of TS 29... | 3, 4 | pass | c281a6aca89e |
| `46c32d7665c7` | 218 | shall | implemented | If the operation is successful, the 5GMS AS shall return an HTTP 200 (OK) response with an empty response b... | 3 | pass | c281a6aca89e |
| `7d2744c5433c` | 218 | shall | implemented | The target resource shall be indicated in the request URL. | 3, 4 | pass | c281a6aca89e |
| `b1d43a85dc10` | 220 | shall | implemented | The response body shall be a ProblemDetails document as specified in clause 5.2.4.1 of TS 29.571 [12]. | 3 | pass | c281a6aca89e |
| `ea4673c4ba8e` | 218 | shall | implemented | If the replacement PEM bundle is identical to the current resource representation the 5GMS AS shall return... | 3 | pass | c281a6aca89e |
| `f08ea8f55ad9` | 219 | describes | implemented | Operation: Destroy Server Certificate / Allowed HTTP method(s): DELETE / Description: Removes the Server Ce... | 3, 4 | pass | c281a6aca89e |
| `724669f0f4f3` | 218 | shall | implemented | The request body shall be empty. | 4 | pass | c281a6aca89e |

## Observations that no sentence of the pinned clauses demands

Implementation choices of the components and gaps of the specification that the run saw; they are neither a pass nor a failure.

- step as-m3, `a.del.body`: a DELETE of a Server Certificate with a request body (which clause 4.5.2.6 of TS 26.512 says shall be empty; the answer to a request that breaks it is not specified) was answered DELETE /3gpp-mas-configuration/v1/certificates/40fbf9be-04b3-41f2-8113-39bd3990f739:41452a30-04b3-41f2-8113-39bd3990f739 -> 413 by the Media AS and the certificate is still there
- step destroy, `d.tls.gone`: after the configuration and the certificate are destroyed a TLS client that connects to the service location of the destroyed distribution gets no certificate (the handshake is refused)

## Inconsistencies in the pinned specifications met by this run

The run follows the text of the clause and does not count these against the components.

- `cert-put-405`: TS26510_Maf_Provisioning_ServerCertificates.yaml defines no 405 response (and no body for the default response) for the PUT operation on a Server Certificate, but clause 5.2.4.6 of TS 26.510 says that an attempt to update a Server Certificate with HTTP PUT shall result in 405 (Method Not Allowed) that includes an error message body per clause 7.1.7.
- `chc-baseurl-required`: TS26510_Maf_Provisioning_ContentHosting.yaml (BaseDistributionConfiguration) lists baseURL as required and not read-only, but clause 5.2.8.2 of TS 26.510 says that the baseURL of a distribution configuration in pull mode shall always be omitted from the creation request.

## What this test cannot prove here

- The Media AF changes a Server Certificate at the Media AS only through the operations of M1, and clause 5.2.4.6 of TS 26.510 forbids the update of a Server Certificate at M1, so nothing in the chain makes the Media AF send a PUT of a certificate bundle to the Media AS. The rows about that operation (a replacement bundle answered 200, an identical bundle answered 204) are proven with requests that the test sends to the Media AS directly, as the Media AF would; the effect (what the TLS client then sees) is read at the real service location.
- The Media AF can also create a certificate itself (the create operation of clause 5.2.4.2 of TS 26.510, the Media Delivery System generates the certificate); the feature uses the reservation and the upload (clauses 5.2.4.3 and 5.2.4.4), which is the method with a Certificate Signing Request, and does not run the other one.
- The revocation of the serial number of a destroyed certificate is the responsibility of the party that reserved the certificate (clause 5.2.4.7 of TS 26.510); the test authority is not a revocation service, so nothing is revoked.
- A Server Certificate that a Content Publishing Configuration refers to (uplink) is outside the work, as are the certificates at the ingest endpoint of a push chain.
- The identifier of a Server Certificate at the Media AS need not be the one of M1 (clause 9.2.1 of TS 26.512); the check that the Media AS presents the certificate of the M1 resource is therefore made by comparing the certificate itself (the DER encoding), not an identifier. The canonical domain names are connected to the address of the Media AS by the client (the TLS client names the server and connects to the address of the Media AS); the DNS service of the 5G System is not in the chain.
- The Media AS answers a DELETE of a Server Certificate that has a request body with 413; the text says only that the body of that request shall be empty (a duty of the Media AF, which the feature checks), so the answer of the Media AS is recorded as an observation, not as a check.
- Time-dependent behaviour of a certificate (its validity period running out, the Media AS presenting an expired certificate) is not exercised: the test authority issues certificates of 30 days.
- Uplink (Media Streamer, 5GMSu, Content Publishing), data collection (R4/DCAF), CMMF, RTC, eMBMS and 5MBS delivery are outside this feature.
