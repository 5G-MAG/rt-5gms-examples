# Feature 1: delivery chain (Provider, Media AF, Media AS, Origin, client)

Written by `run.sh` from the real run of 2026-12-27 23:24:22 CET (68 s). Nothing in this file is typed in by hand.

## What was tested

| Item | Version |
|---|---|
| TS 26.510 | V19.2.0 (Provisioning M1, Media AF) |
| TS 26.512 | V19.3.0 (M3, M4, ingest) |
| TS 29.571 | V19.8.0 (ProblemDetails, OpenAPI) |
| Media Application Provider | work/ut-prov-2 455504ad394f |
| Media AF | work/bugs-maf 46fffd3f7601 |
| Media AS | work/ut-as-2 12fb38c86ce9 |
| Origin | work/origin2 abc8ce05524b |
| conformance tests | work/e2e-1 72141d0a1930 |
| OpenResty | nginx version: openresty/1.31.9.1 |

## Steps

| Step | What the specification demands | Clauses | Checks | Result | Rows proven | Commit |
|---|---|---|---|---|---|---|
| 1 | The Provider creates a Provisioning Session at M1 and reads it back | 5.2.2.1 to 5.2.2.4, 7.1.4.2, 7.1.4.3, 8.2.3.1 of TS 26.510 | 15 of 15 | pass | `dcadfc190070`, `e0045edc0266`, `6d1738a8a3c6`, `47e2f65e8ec0`, `2d4fa0c685bc`, `a702eeba45d3`, `bfab0e147186`, `3f836f36fba3`, `bf0463afd674`, `d6f1fe70abd8`, `ea4a45d049cf`, `7784d3e93a88`, `7db45751296a`, `77e88153d0c7`, `54463ffb3650`, `3e211a2feac8`, `91d65bd07433`, `c7f57dbabb0a` | 72141d0a1930 |
| 2 | The Provider reserves a Server Certificate, uploads the signed certificate, and the Media AF configures it in the Media AS over M3 | 5.2.4.1, 5.2.4.3 to 5.2.4.5, 8.4.3 of TS 26.510; 4.5.2.1 to 4.5.2.3 of TS 26.512 | 21 of 21 | pass | `174191020230`, `94bc64318c73`, `827c30682533`, `37e635f40b85`, `33f5647d21c5`, `6e169605e0e9`, `96b08575e001`, `baa00f95b546`, `b6ea6b9231e8`, `2b403d363ab4`, `d63b82982f76`, `1191a9ca489d`, `b4dc1e5d0a3b`, `e6d234eeaf83`, `cd19984270f9`, `4173ed66ebaf`, `75dae4f10949`, `c5e778ec196e`, `e1c204147a9c`, `486d183a553a`, `bc0bc7687a44`, `3c571f517da8`, `ef18fc3d2750`, `a513dbf010a3`, `0b63663d1bec`, `3a831882dc0c`, `db557a4c4462` | 72141d0a1930 |
| 3 | The Provider creates a Content Hosting Configuration with pull ingest from the Origin; the Media AF configures the Media AS and assigns the canonical domain names | 5.2.8.2, 5.2.8.3, 8.8.3.1 of TS 26.510; 4.5.4.1 to 4.5.4.4, 4.5.4.7, 4.5.4.8, 6.0.2.2, 8.2 of TS 26.512 | 27 of 27 | pass | `63e62c9dbae0`, `ee8f74214a4a`, `3d9e7e44a5c9`, `0f4842a170e7`, `12eef9d4cf89`, `2189d3f29078`, `ddfe5dacbb54`, `89e6a5e58e68`, `cecb0d7034c0`, `f02d808e33a8`, `5ce28799b769`, `26382925dbb5`, `6b06938d4de6`, `5d85fd028b33`, `7db45751296a`, `77e88153d0c7`, `54463ffb3650`, `3e211a2feac8`, `b95337933f86`, `25e0d484a091`, `ea0bc8775fed`, `6be94820dd8a`, `1750bbbba742`, `3ca7e75a3a77`, `035ed9e2b21e`, `56739a907d0d`, `f1604fc0196c`, `77e6281850c2`, `37ff5ba81fc4` | 72141d0a1930 |
| 4 | A client requests the entry point and the segments at M4: the Media AS pulls them from the Origin at M2, serves them and answers repeated requests from its cache | 4.6.1, 8.2, 10.1 of TS 26.512; 5.2.8.2 and 8.8.3.1 of TS 26.510 | 13 of 13 | pass | `bb70d2f86ec1`, `f0477fed4e99`, `be99b52614ba`, `c4fd57984cb5`, `aec9a68a0318`, `90ea8f80d578`, `a8e53626bba9` | 72141d0a1930 |

## Checks that failed

None.

## Rows

A row is proven when every check that names it passed in this run. Row ids, cards, levels and verdicts are those of the requirement packets and the verdict files of the audit (read only).

| Row | Card | Level | Audit verdict | Requirement (cut) | Step | Result | Commit |
|---|---|---|---|---|---|---|---|
| `2d4fa0c685bc` | 461 | shall | implemented | Prior to configuring media delivery features specified in subsequent clauses of the present document, the M... | 1 | pass | 72141d0a1930 |
| `3e211a2feac8` | 226 | shall | implemented | All responses from the Media AF that carry a resource message body shall include: - a strong entity tag for... | 1, 3 | pass | 72141d0a1930 |
| `3f836f36fba3` | 464 | shall | implemented | The 5GMS Application Provider shall use the operations specified in clause 5.2.2 of TS 26.510 [56] at refer... | 1 | pass | 72141d0a1930 |
| `47e2f65e8ec0` | 194 | shall | implemented | The Media Application Provider shall use the HTTP POST method to create a new Provisioning Session.” *(the... | 1 | pass | 72141d0a1930 |
| `54463ffb3650` | 377 | shall | implemented | All responses from the Media AF that carry a resource message body shall include: - a predicted time-to-liv... | 1, 3 | pass | 72141d0a1930 |
| `6d1738a8a3c6` | 469 | shall | implemented | The array shall contain only resource identifiers for Provisioning Sessions that the Media Application Prov... | 1 | pass | 72141d0a1930 |
| `7784d3e93a88` | 197 | shall | implemented | If the target Provisioning Session exists, the Media AF shall return an HTTP 200 (OK) response with a repre... | 1 | pass | 72141d0a1930 |
| `77e88153d0c7` | 377 | shall | implemented | All responses from the Media AF that carry a resource message body shall include: - a resource modification... | 1, 3 | pass | 72141d0a1930 |
| `7db45751296a` | 377 | shall | implemented | All responses from the Media AF that carry a message body shall provide a strong entity tag in the form of... | 1, 3 | pass | 72141d0a1930 |
| `91d65bd07433` | 377 | shall | implemented | All API endpoints on the Media AF that expose the HTTP GET method shall support conditional requests using... | 1 | pass | 72141d0a1930 |
| `a702eeba45d3` | 461 | shall | implemented | The Media Application Provider shall nominate a globally unique external service identifier that will be us... | 1 | pass | 72141d0a1930 |
| `bf0463afd674` | 197 | shall | implemented | Upon successful creation, the Media AF shall return a 201 (Created) response message that includes the reso... | 1 | pass | 72141d0a1930 |
| `bfab0e147186` | 194 | shall | implemented | Prior to configuring content hosting, dynamic policies, or reporting, the 5GMS Application Provider shall c... | 1 | pass | 72141d0a1930 |
| `c7f57dbabb0a` | 461 | describes | implemented | This procedure is used by the Media Application Provider to enumerate the current set of Provisioning Sessi... | 1 | pass | 72141d0a1930 |
| `d6f1fe70abd8` | 469 | shall | implemented | The response message body shall be a representation of the current state of the Provisioning Session resour... | 1 | pass | 72141d0a1930 |
| `dcadfc190070` | 469 | shall | implemented | The array shall be empty if no Provisioning Sessions visible to the invoker currently exist in the collecti... | 1 | pass | 72141d0a1930 |
| `e0045edc0266` | 469 | shall | implemented | The resource body shall be a JSON array of Provisioning Session resource identifiers.” *(the sentence befor... | 1 | pass | 72141d0a1930 |
| `ea4a45d049cf` | 469 | shall | implemented | The HTTP GET method shall be used for this purpose, citing the resource identifier of the target Provisioni... | 1 | pass | 72141d0a1930 |
| `0b63663d1bec` | 218 | shall | implemented | If the operation is successful, the 5GMS AS shall return an HTTP 201 (Created) response with an empty respo... | 2 | pass | 72141d0a1930 |
| `1191a9ca489d` | 394 | shall | implemented | Under no circumstances shall the Media AF reveal the private key associated with a Certificate Signing Requ... | 2 | pass | 72141d0a1930 |
| `174191020230` | 509 | describes | implemented | This operation is used by the Media Application Provider to solicit a Certificate Signing Request (CSR) fro... | 2 | pass | 72141d0a1930 |
| `2b403d363ab4` | 511 | may | implemented | Both fields may include a single wildcard ("*") character at the start to indicate applicability to several... | 2 | pass | 72141d0a1930 |
| `33f5647d21c5` | 237 | shall | implemented | Upon successful creation of the resource, the Media AF shall return a 201 (Created) response message and th... | 2 | pass | 72141d0a1930 |
| `37e635f40b85` | 509 | shall | implemented | The Media Application Provider shall use the HTTP POST method to create a new Server Certificate. | 2 | pass | 72141d0a1930 |
| `3a831882dc0c` | 219 | describes | implemented | Each Server Certificate resource at reference point M3 is represented by a PEM-formatted X.509 certificate... | 2 | pass | 72141d0a1930 |
| `3c571f517da8` | 219 | describes | implemented | This procedure is used by the 5GMS AF to create a new Server Certificate resource in the target 5GMS AS ins... | 2 | pass | 72141d0a1930 |
| `4173ed66ebaf` | 359 | shall | implemented | The resource shall include only the public parts of the X.509 certificate [10].” *(the sentence before it:... | 2 | pass | 72141d0a1930 |
| `486d183a553a` | 220 | shall | implemented | The array shall be empty if no Server Certificate resources currently exist in the collection.” *(the sente... | 2 | pass | 72141d0a1930 |
| `6e169605e0e9` | 469 | describes | implemented | **Reserve Server Certificate certificates?csr.** “Operation name: Reserve Server Certificate / Sub-resource... | 2 | pass | 72141d0a1930 |
| `75dae4f10949` | 363 | shall not | implemented | In particular, the private key shall not be included.” *(the sentence before it: “The resource shall includ... | 2 | pass | 72141d0a1930 |
| `827c30682533` | 238 | shall | implemented | The Media Application Provider shall use the HTTP POST method to create a new Server Certificate resource i... | 2 | pass | 72141d0a1930 |
| `94bc64318c73` | 509 | describes | implemented | In this case, the certificate's Common Name (CN) is assigned in a domain under the control of the Media App... | 2 | pass | 72141d0a1930 |
| `96b08575e001` | 363 | shall | implemented | The MIME content type shall be application/x-pem-file. | 2 | pass | 72141d0a1930 |
| `a513dbf010a3` | 220 | shall | implemented | A representation of the resource, in the form of a PEM-formatted X.509 certificate bundle that includes the... | 2 | pass | 72141d0a1930 |
| `b4dc1e5d0a3b` | 394 | shall | implemented | On success, the HTTP response 204 (No Content) shall be returned with an empty response body and afterwards... | 2 | pass | 72141d0a1930 |
| `b6ea6b9231e8` | 511 | should | implemented | The first Subject Alternative Name (subjectAltName) extension field of the certificate should be identical... | 2 | pass | 72141d0a1930 |
| `baa00f95b546` | 363 | shall | implemented | The Certificate Signing Request shall comply with the Privacy-Enhanced Mail (PEM) textual format specified... | 2 | pass | 72141d0a1930 |
| `bc0bc7687a44` | 219 | describes | implemented | This procedure is used by the 5GMS AF to determine the configuration state of the Server Certificates colle... | 2 | pass | 72141d0a1930 |
| `c5e778ec196e` | 363 | may | implemented | **serverCertificateIds array(ResourceId).** “Property name: serverCertificateIds / Type: array(ResourceId)... | 2 | pass | 72141d0a1930 |
| `cd19984270f9` | 237 | shall | implemented | If the requested resource exists and is populated with an X.509 certificate [10], the Media AF shall return... | 2 | pass | 72141d0a1930 |
| `d63b82982f76` | 511 | may | implemented | The CN and subjectAltName fields may include a single wildcard ("*") character at the start to indicate app... | 2 | pass | 72141d0a1930 |
| `db557a4c4462` | 218 | shall | implemented | The replacement resource representation, in the form of a PEM-formatted X.509 certificate bundle that inclu... | 2 | pass | 72141d0a1930 |
| `e1c204147a9c` | 220 | shall | implemented | The resource body shall be a JSON array of Server Certificate resource identifiers.” *(the sentence before... | 2 | pass | 72141d0a1930 |
| `e6d234eeaf83` | 515 | shall | implemented | On success, the HTTP response 204 (No Content) shall be returned with an empty response body. | 2 | pass | 72141d0a1930 |
| `ef18fc3d2750` | 219 | shall | implemented | The 5GMS AF shall nominate the resource identifier to be used to identify the new resource in the Server Ce... | 2 | pass | 72141d0a1930 |
| `035ed9e2b21e` | 11 | shall | implemented | The 5GMSd AF shall populate the externalServiceIdentifier property with the external service identifier fro... | 3 | pass | 72141d0a1930 |
| `0f4842a170e7` | 11 | shall | implemented | Regarding the configuration(s) of content distribution by the Media AS to the Media Client from reference p... | 3 | pass | 72141d0a1930 |
| `12eef9d4cf89` | 6 | shall | implemented | Regarding the configuration(s) of content distribution by the Media AS to the Media Client from reference p... | 3 | pass | 72141d0a1930 |
| `1750bbbba742` | 220 | should | implemented | The corresponding APIs specified in clause 9 should be used to realise these procedures.” *(the sentence be... | 3 | pass | 72141d0a1930 |
| `2189d3f29078` | 9 | shall | implemented | The response message body shall be a representation of the current state of the Content Hosting Configurati... | 3 | pass | 72141d0a1930 |
| `25e0d484a091` | 6 | shall | implemented | The 5GMSd AF shall nominate the resource identifier to be used to identify the new resource in the Content... | 3 | pass | 72141d0a1930 |
| `26382925dbb5` | 9 | shall | implemented | Regarding the configuration(s) of content distribution by the Media AS to the Media Client from reference p... | 3 | pass | 72141d0a1930 |
| `37ff5ba81fc4` | 5 | shall | implemented | If the Content Hosting Configuration is known to the 5GMSd AS, the HTTP 200 (OK) response shall be returned... | 3 | pass | 72141d0a1930 |
| `3ca7e75a3a77` | 6 | describes | implemented | This procedure is used by the 5GMSd AF to determine the configuration state of the Content Hosting Configur... | 3 | pass | 72141d0a1930 |
| `3d9e7e44a5c9` | 9 | shall | implemented | The HTTP request message body shall be a Content Hosting Configuration resource representation, as specifie... | 3 | pass | 72141d0a1930 |
| `56739a907d0d` | 6 | shall | implemented | The 5GMSd AF shall populate the canonicalDomainName and baseURL properties of each distribution configurati... | 3 | pass | 72141d0a1930 |
| `5ce28799b769` | 9 | shall | implemented | Regarding the configuration(s) of content distribution by the Media AS to the Media Client from reference p... | 3 | pass | 72141d0a1930 |
| `5d85fd028b33` | 6 | shall | implemented | If the operation is successful, the Media AF shall return a 200 (OK) response message that includes a repre... | 3 | pass | 72141d0a1930 |
| `63e62c9dbae0` | 8 | describes | implemented | This operation is used by the Media Application Provider at reference point M1 to activate the Content Host... | 3 | pass | 72141d0a1930 |
| `6b06938d4de6` | 6 | shall | implemented | Regarding the configuration(s) of content distribution by the Media AS to the Media Client from reference p... | 3 | pass | 72141d0a1930 |
| `6be94820dd8a` | 219 | should | implemented | The procedures at reference point M3 defined in the following clauses should be used by the 5GMS AF to conf... | 3 | pass | 72141d0a1930 |
| `77e6281850c2` | 9 | shall | implemented | The request body shall be a single JSON boolean indicating the desired state of the target resource: true f... | 3 | pass | 72141d0a1930 |
| `89e6a5e58e68` | 8 | shall | implemented | Regarding the configuration of content ingest by the Media AS from the Media Application Provider at refere... | 3 | pass | 72141d0a1930 |
| `b95337933f86` | 6 | describes | implemented | This procedure is used by the 5GMSd AF to create a new Content Hosting Configuration resource in the target... | 3 | pass | 72141d0a1930 |
| `cecb0d7034c0` | 9 | shall | implemented | Regarding the configuration(s) of content distribution by the Media AS to the Media Client from reference p... | 3 | pass | 72141d0a1930 |
| `ddfe5dacbb54` | 6 | shall | implemented | If the operation is successful, the Media AF shall return a 201 (Created) HTTP response message, and the re... | 3 | pass | 72141d0a1930 |
| `ea0bc8775fed` | 5 | shall | implemented | If the operation is successful, the 5GMSd AS shall return an HTTP 201 (Created) response with an empty resp... | 3 | pass | 72141d0a1930 |
| `ee8f74214a4a` | 9 | shall | implemented | The request URL shall be a well-known sub-resource of the Provisioning Session resource, as specified in cl... | 3 | pass | 72141d0a1930 |
| `f02d808e33a8` | 13 | shall | implemented | Regarding the configuration(s) of content distribution by the Media AS to the Media Client from reference p... | 3 | pass | 72141d0a1930 |
| `f1604fc0196c` | 6 | describes | implemented | The format of the Content Hosting Configuration resource representation at reference point M3d is as specif... | 3 | pass | 72141d0a1930 |
| `90ea8f80d578` | 182 | shall | implemented | A media resource shall be made available at reference point M4 as one or more transport resources where eac... | 4 | pass | 72141d0a1930 |
| `a8e53626bba9` | 10 | shall | implemented | Property name: certificateId / Data Type: ResourceId / Cardinality: 0..1 / Description: A reference to a Se... | 4 | pass | 72141d0a1930 |
| `aec9a68a0318` | 5 | shall | implemented | A caching directive shall indicate that a matching transport resource is: - To be cached for maxAge seconds... | 4 | pass | 72141d0a1930 |
| `bb70d2f86ec1` | 291 | shall | implemented | On success, the 5GMSd AS shall respond with a 200 (OK) message that includes the requested Media Player Ent... | 4 | pass | 72141d0a1930 |
| `be99b52614ba` | 227 | shall | implemented | Property name: maxAge / Data type: Unit32 / Cardinality: 0..1 / Description: The caching time-to-live perio... | 4 | pass | 72141d0a1930 |
| `c4fd57984cb5` | 5 | shall | implemented | A caching directive shall indicate that a matching transport resource is: - Not to be cached by the 5GMSd A... | 4 | pass | 72141d0a1930 |
| `f0477fed4e99` | 5 | shall | implemented | **\/ \/ \/ maxAge \/ Uint32 \/ 0..1 \/ The caching time-to-live period, expressed in….** “Property name: ma... | 4 | pass | 72141d0a1930 |

## Inconsistencies in the pinned specifications met by this run

The run follows the text of the clause and does not count these against the components.

- `chc-baseurl-required`: TS26510_Maf_Provisioning_ContentHosting.yaml (BaseDistributionConfiguration) lists baseURL as required and not read-only, but clause 5.2.8.2 of TS 26.510 says that the baseURL of a distribution configuration in pull mode shall always be omitted from the creation request.

## What this test cannot prove here

- Media players, decoders and the Android Session Handler are not run: the client at M4 is curl, so playback and the behaviour of a device are not proven.
- DRM, key exchange and content protection, uplink, data collection, CMMF, RTC and eMBMS are outside this feature.
- RAN quality of service, the 5G core (dynamic policies, network assistance) and the DNS service of the 5G System are not in the chain: the canonical domain name is connected to the address of the Media AS by the client.
- The requests that the Media AF sends to the Media AS over M3 are read from a passive recorder in front of the M3 port of the Media AS (plain HTTP/2 without TLS); the Media AS and the Media AF are not told that it is there.
- M5 (Service Access Information, consumption reporting, metrics) and M7 are not exercised: no Media Session Handler is in the chain.
