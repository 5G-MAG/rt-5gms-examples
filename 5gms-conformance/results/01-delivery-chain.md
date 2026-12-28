# Feature 1: delivery chain (Provider, Media AF, Media AS, Origin, client)

Written by `run.sh` from the real run of 2026-12-28 11:26:03 CET (28 s). Nothing in this file is typed in by hand.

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
| conformance tests | work/e2e-1 3cd74ab5f3fb (uncommitted changes) |
| OpenResty | nginx version: openresty/1.31.9.1 |

## Steps

| Step | What the specification demands | Clauses | Checks | Result | Rows proven | Commit |
|---|---|---|---|---|---|---|
| 1 | The Provider creates a Provisioning Session at M1 and reads it back | 5.2.2.1 to 5.2.2.4, 7.1.4.2, 7.1.4.3, 8.2.3.1 of TS 26.510 | 15 of 15 | pass | `dcadfc190070`, `e0045edc0266`, `6d1738a8a3c6`, `47e2f65e8ec0`, `2d4fa0c685bc`, `a702eeba45d3`, `bfab0e147186`, `3f836f36fba3`, `bf0463afd674`, `d6f1fe70abd8`, `ea4a45d049cf`, `7784d3e93a88`, `7db45751296a`, `77e88153d0c7`, `54463ffb3650`, `3e211a2feac8`, `91d65bd07433`, `c7f57dbabb0a` | 3cd74ab5f3fb |
| 2 | The Provider reserves a Server Certificate, uploads the signed certificate, and the Media AF configures it in the Media AS over M3 | 5.2.4.1, 5.2.4.3 to 5.2.4.5, 8.4.3 of TS 26.510; 4.5.2.1 to 4.5.2.3 of TS 26.512 | 21 of 21 | pass | `174191020230`, `94bc64318c73`, `827c30682533`, `37e635f40b85`, `33f5647d21c5`, `6e169605e0e9`, `96b08575e001`, `baa00f95b546`, `b6ea6b9231e8`, `2b403d363ab4`, `d63b82982f76`, `1191a9ca489d`, `b4dc1e5d0a3b`, `e6d234eeaf83`, `cd19984270f9`, `4173ed66ebaf`, `75dae4f10949`, `c5e778ec196e`, `e1c204147a9c`, `486d183a553a`, `bc0bc7687a44`, `3c571f517da8`, `ef18fc3d2750`, `a513dbf010a3`, `0b63663d1bec`, `3a831882dc0c`, `db557a4c4462` | 3cd74ab5f3fb |
| 3 | The Provider creates a Content Hosting Configuration with pull ingest from the Origin; the Media AF configures the Media AS and assigns the canonical domain names | 5.2.8.2, 5.2.8.3, 8.8.3.1 of TS 26.510; 4.5.4.1 to 4.5.4.4, 4.5.4.7, 4.5.4.8, 6.0.2.2, 8.2 of TS 26.512 | 27 of 27 | pass | `63e62c9dbae0`, `ee8f74214a4a`, `3d9e7e44a5c9`, `0f4842a170e7`, `12eef9d4cf89`, `2189d3f29078`, `ddfe5dacbb54`, `89e6a5e58e68`, `cecb0d7034c0`, `f02d808e33a8`, `5ce28799b769`, `26382925dbb5`, `6b06938d4de6`, `5d85fd028b33`, `7db45751296a`, `77e88153d0c7`, `54463ffb3650`, `3e211a2feac8`, `b95337933f86`, `25e0d484a091`, `ea0bc8775fed`, `6be94820dd8a`, `1750bbbba742`, `3ca7e75a3a77`, `035ed9e2b21e`, `56739a907d0d`, `f1604fc0196c`, `77e6281850c2`, `37ff5ba81fc4` | 3cd74ab5f3fb |
| 4 | A client requests the entry point and the segments at M4: the Media AS pulls them from the Origin at M2, serves them and answers repeated requests from its cache | 4.6.1, 8.2, 10.1 of TS 26.512; 5.2.8.2 and 8.8.3.1 of TS 26.510 | 13 of 13 | pass | `bb70d2f86ec1`, `f0477fed4e99`, `be99b52614ba`, `c4fd57984cb5`, `aec9a68a0318`, `90ea8f80d578`, `a8e53626bba9` | 3cd74ab5f3fb |
| 5 | The Provider replaces the Content Hosting Configuration; the Media AF replaces it at the Media AS and the new caching time reaches M4 | 5.2.8.4 of TS 26.510; 4.5.4.5 and 4.6.1 of TS 26.512 | 16 of 16 | pass | `b313f0d71ece`, `a7b8344c9972`, `798744bd4f28`, `8ae892ca3074`, `88c5900f13c0`, `3bd0c8e930de`, `ed01de2bddfc`, `f0477fed4e99`, `be99b52614ba`, `c4fd57984cb5`, `aec9a68a0318` | 3cd74ab5f3fb |
| 6 | The Provider purges the content hosting cache: the Media AS invalidates the matching media resources and fetches the current version from the Origin at the next request | 5.2.8.6 of TS 26.510; 4.5.4.9 of TS 26.512 | 15 of 15 | pass | `c892fe8409da`, `ab480f3788b2`, `ad2d35cbde7d`, `a4c19fc323ce`, `0a67b59789ff`, `f533e98d758b`, `34dc3b62e318`, `1b0facc4fc5e`, `8aec503f7dc1`, `722346fa32fc` | 3cd74ab5f3fb |
| 7 | The Media AF refuses what the clauses of M1 say it must refuse, with the status code and an error body of type ProblemDetails | 5.2.2.3, 5.2.2.5, 5.2.4.4, 5.2.4.6, 5.2.4.7, 5.2.8.2, 5.2.8.4, 7.1.7 of TS 26.510 | 18 of 18 | pass | `602175b2ce84`, `ec0e9e806e44`, `fd95b691553c`, `a702eeba45d3`, `3cc3ef46e6eb`, `0faf9692ba82`, `e5a695be0de2`, `d3585afeb75a`, `703c31e459f3`, `b0a1739c4f5f`, `b04f5387176a`, `7fdd342f4b92`, `879bb98ed1ff`, `93fed196a517`, `8f6079fcf2a6` | 3cd74ab5f3fb |
| 8 | The Media AS refuses what the clauses of M3 say it must refuse, with the status code and a ProblemDetails document | 4.5.2.3 to 4.5.2.6, 4.5.4.2 to 4.5.4.9 of TS 26.512 | 25 of 25 | pass | `20b1fcf75809`, `3f939130f487`, `671d7380031b`, `3d63a0856c03`, `4809790fd2c6`, `e33dd731b2c9`, `cf4f887343a5`, `3113fc69e20b`, `5828b404876c`, `9c7855a6a69c`, `775cf972a2cf`, `d184f821df2e`, `3c1e3fb7a170`, `2c0622428e4a`, `60b66d992375`, `8b1ff9aefee4`, `53079a445621` | 3cd74ab5f3fb |
| 9 | The Provider purges after the Media AS has closed the idle M3 connection: the Media AF has the purge executed at once and answers | 5.2.8.6 of TS 26.510; 4.5.4.9 of TS 26.512 | 2 of 4 | FAIL | - | 3cd74ab5f3fb |
| 10 | The Provider destroys the Content Hosting Configuration: the Media AF removes it from the Media AS, which no longer serves the content | 5.2.8.5 of TS 26.510; 4.5.4.3, 4.5.4.6 and 6.0.2.2 of TS 26.512 | 17 of 17 | pass | `b1aef3dcd63a`, `b8864f9b8330`, `f86a673dbd94`, `0f292cb9a624`, `ecf82be97f22`, `1a620825a709`, `a16fe545b891`, `62a1696807cd`, `45012676e585` | 3cd74ab5f3fb |
| 11 | The Provider destroys the Provisioning Session: nothing of it is left in the Media AF or the Media AS | 5.2.2.6, 5.2.4.7 of TS 26.510; 4.5.2.6 of TS 26.512 | 15 of 15 | pass | `60c53d62c59c`, `c0a8843787a7`, `8ac69f578a25`, `be5df237aba6`, `2c0622428e4a`, `8ce1c02d30a2` | 3cd74ab5f3fb |

## Checks that failed

| Step | Check | What was seen |
|---|---|---|
| 9 | a purge request that matches no cache entry is answered 204 (No Content) with an empty body, also when the Media AS had closed the idle M3 connection | POST /3gpp-maf-provisioning/v1/provisioning-sessions/069fd4ea-02a9-41f2-82eb-affb53fd837c/content-hosting-configuration/purge -> 500 after 5.2 s: { 	"type":	"/3gpp-maf-provisioning/v1", 	"title":	"The cache purge is not complete.", 	"status":	500, 	"detail":	"The Application Servers did not answer in time", 	"instance":	"/provisioning-sessions/ |
| 9 | the Media AF has the purge executed at once: the answer reaches the Provider within 3 s of its request and the Media AS has been asked (and answered 204) | answer after 5.2 s; M3 calls [('POST', '/content-hosting-configurations/069fd4ea-02a9-41f2-82eb-affb53fd837c/purge', 204)] |

## Rows

A row is proven when every check that names it passed in this run. Row ids, cards, levels and verdicts are those of the requirement packets and the verdict files of the audit (read only).

| Row | Card | Level | Audit verdict | Requirement (cut) | Step | Result | Commit |
|---|---|---|---|---|---|---|---|
| `2d4fa0c685bc` | 461 | shall | implemented | Prior to configuring media delivery features specified in subsequent clauses of the present document, the M... | 1 | pass | 3cd74ab5f3fb |
| `3e211a2feac8` | 226 | shall | implemented | All responses from the Media AF that carry a resource message body shall include: - a strong entity tag for... | 1, 3 | pass | 3cd74ab5f3fb |
| `3f836f36fba3` | 464 | shall | implemented | The 5GMS Application Provider shall use the operations specified in clause 5.2.2 of TS 26.510 [56] at refer... | 1 | pass | 3cd74ab5f3fb |
| `47e2f65e8ec0` | 194 | shall | implemented | The Media Application Provider shall use the HTTP POST method to create a new Provisioning Session.” *(the... | 1 | pass | 3cd74ab5f3fb |
| `54463ffb3650` | 377 | shall | implemented | All responses from the Media AF that carry a resource message body shall include: - a predicted time-to-liv... | 1, 3 | pass | 3cd74ab5f3fb |
| `6d1738a8a3c6` | 469 | shall | implemented | The array shall contain only resource identifiers for Provisioning Sessions that the Media Application Prov... | 1 | pass | 3cd74ab5f3fb |
| `7784d3e93a88` | 197 | shall | implemented | If the target Provisioning Session exists, the Media AF shall return an HTTP 200 (OK) response with a repre... | 1 | pass | 3cd74ab5f3fb |
| `77e88153d0c7` | 377 | shall | implemented | All responses from the Media AF that carry a resource message body shall include: - a resource modification... | 1, 3 | pass | 3cd74ab5f3fb |
| `7db45751296a` | 377 | shall | implemented | All responses from the Media AF that carry a message body shall provide a strong entity tag in the form of... | 1, 3 | pass | 3cd74ab5f3fb |
| `91d65bd07433` | 377 | shall | implemented | All API endpoints on the Media AF that expose the HTTP GET method shall support conditional requests using... | 1 | pass | 3cd74ab5f3fb |
| `a702eeba45d3` | 461 | shall | implemented | The Media Application Provider shall nominate a globally unique external service identifier that will be us... | 1, 7 | pass | 3cd74ab5f3fb |
| `bf0463afd674` | 197 | shall | implemented | Upon successful creation, the Media AF shall return a 201 (Created) response message that includes the reso... | 1 | pass | 3cd74ab5f3fb |
| `bfab0e147186` | 194 | shall | implemented | Prior to configuring content hosting, dynamic policies, or reporting, the 5GMS Application Provider shall c... | 1 | pass | 3cd74ab5f3fb |
| `c7f57dbabb0a` | 461 | describes | implemented | This procedure is used by the Media Application Provider to enumerate the current set of Provisioning Sessi... | 1 | pass | 3cd74ab5f3fb |
| `d6f1fe70abd8` | 469 | shall | implemented | The response message body shall be a representation of the current state of the Provisioning Session resour... | 1 | pass | 3cd74ab5f3fb |
| `dcadfc190070` | 469 | shall | implemented | The array shall be empty if no Provisioning Sessions visible to the invoker currently exist in the collecti... | 1 | pass | 3cd74ab5f3fb |
| `e0045edc0266` | 469 | shall | implemented | The resource body shall be a JSON array of Provisioning Session resource identifiers.” *(the sentence befor... | 1 | pass | 3cd74ab5f3fb |
| `ea4a45d049cf` | 469 | shall | implemented | The HTTP GET method shall be used for this purpose, citing the resource identifier of the target Provisioni... | 1 | pass | 3cd74ab5f3fb |
| `0b63663d1bec` | 218 | shall | implemented | If the operation is successful, the 5GMS AS shall return an HTTP 201 (Created) response with an empty respo... | 2 | pass | 3cd74ab5f3fb |
| `1191a9ca489d` | 394 | shall | implemented | Under no circumstances shall the Media AF reveal the private key associated with a Certificate Signing Requ... | 2 | pass | 3cd74ab5f3fb |
| `174191020230` | 509 | describes | implemented | This operation is used by the Media Application Provider to solicit a Certificate Signing Request (CSR) fro... | 2 | pass | 3cd74ab5f3fb |
| `2b403d363ab4` | 511 | may | implemented | Both fields may include a single wildcard ("*") character at the start to indicate applicability to several... | 2 | pass | 3cd74ab5f3fb |
| `33f5647d21c5` | 237 | shall | implemented | Upon successful creation of the resource, the Media AF shall return a 201 (Created) response message and th... | 2 | pass | 3cd74ab5f3fb |
| `37e635f40b85` | 509 | shall | implemented | The Media Application Provider shall use the HTTP POST method to create a new Server Certificate. | 2 | pass | 3cd74ab5f3fb |
| `3a831882dc0c` | 219 | describes | implemented | Each Server Certificate resource at reference point M3 is represented by a PEM-formatted X.509 certificate... | 2 | pass | 3cd74ab5f3fb |
| `3c571f517da8` | 219 | describes | implemented | This procedure is used by the 5GMS AF to create a new Server Certificate resource in the target 5GMS AS ins... | 2 | pass | 3cd74ab5f3fb |
| `4173ed66ebaf` | 359 | shall | implemented | The resource shall include only the public parts of the X.509 certificate [10].” *(the sentence before it:... | 2 | pass | 3cd74ab5f3fb |
| `486d183a553a` | 220 | shall | implemented | The array shall be empty if no Server Certificate resources currently exist in the collection.” *(the sente... | 2 | pass | 3cd74ab5f3fb |
| `6e169605e0e9` | 469 | describes | implemented | **Reserve Server Certificate certificates?csr.** “Operation name: Reserve Server Certificate / Sub-resource... | 2 | pass | 3cd74ab5f3fb |
| `75dae4f10949` | 363 | shall not | implemented | In particular, the private key shall not be included.” *(the sentence before it: “The resource shall includ... | 2 | pass | 3cd74ab5f3fb |
| `827c30682533` | 238 | shall | implemented | The Media Application Provider shall use the HTTP POST method to create a new Server Certificate resource i... | 2 | pass | 3cd74ab5f3fb |
| `94bc64318c73` | 509 | describes | implemented | In this case, the certificate's Common Name (CN) is assigned in a domain under the control of the Media App... | 2 | pass | 3cd74ab5f3fb |
| `96b08575e001` | 363 | shall | implemented | The MIME content type shall be application/x-pem-file. | 2 | pass | 3cd74ab5f3fb |
| `a513dbf010a3` | 220 | shall | implemented | A representation of the resource, in the form of a PEM-formatted X.509 certificate bundle that includes the... | 2 | pass | 3cd74ab5f3fb |
| `b4dc1e5d0a3b` | 394 | shall | implemented | On success, the HTTP response 204 (No Content) shall be returned with an empty response body and afterwards... | 2 | pass | 3cd74ab5f3fb |
| `b6ea6b9231e8` | 511 | should | implemented | The first Subject Alternative Name (subjectAltName) extension field of the certificate should be identical... | 2 | pass | 3cd74ab5f3fb |
| `baa00f95b546` | 363 | shall | implemented | The Certificate Signing Request shall comply with the Privacy-Enhanced Mail (PEM) textual format specified... | 2 | pass | 3cd74ab5f3fb |
| `bc0bc7687a44` | 219 | describes | implemented | This procedure is used by the 5GMS AF to determine the configuration state of the Server Certificates colle... | 2 | pass | 3cd74ab5f3fb |
| `c5e778ec196e` | 363 | may | implemented | **serverCertificateIds array(ResourceId).** “Property name: serverCertificateIds / Type: array(ResourceId)... | 2 | pass | 3cd74ab5f3fb |
| `cd19984270f9` | 237 | shall | implemented | If the requested resource exists and is populated with an X.509 certificate [10], the Media AF shall return... | 2 | pass | 3cd74ab5f3fb |
| `d63b82982f76` | 511 | may | implemented | The CN and subjectAltName fields may include a single wildcard ("*") character at the start to indicate app... | 2 | pass | 3cd74ab5f3fb |
| `db557a4c4462` | 218 | shall | implemented | The replacement resource representation, in the form of a PEM-formatted X.509 certificate bundle that inclu... | 2 | pass | 3cd74ab5f3fb |
| `e1c204147a9c` | 220 | shall | implemented | The resource body shall be a JSON array of Server Certificate resource identifiers.” *(the sentence before... | 2 | pass | 3cd74ab5f3fb |
| `e6d234eeaf83` | 515 | shall | implemented | On success, the HTTP response 204 (No Content) shall be returned with an empty response body. | 2 | pass | 3cd74ab5f3fb |
| `ef18fc3d2750` | 219 | shall | implemented | The 5GMS AF shall nominate the resource identifier to be used to identify the new resource in the Server Ce... | 2 | pass | 3cd74ab5f3fb |
| `035ed9e2b21e` | 11 | shall | implemented | The 5GMSd AF shall populate the externalServiceIdentifier property with the external service identifier fro... | 3 | pass | 3cd74ab5f3fb |
| `0f4842a170e7` | 11 | shall | implemented | Regarding the configuration(s) of content distribution by the Media AS to the Media Client from reference p... | 3 | pass | 3cd74ab5f3fb |
| `12eef9d4cf89` | 6 | shall | implemented | Regarding the configuration(s) of content distribution by the Media AS to the Media Client from reference p... | 3 | pass | 3cd74ab5f3fb |
| `1750bbbba742` | 220 | should | implemented | The corresponding APIs specified in clause 9 should be used to realise these procedures.” *(the sentence be... | 3 | pass | 3cd74ab5f3fb |
| `2189d3f29078` | 9 | shall | implemented | The response message body shall be a representation of the current state of the Content Hosting Configurati... | 3 | pass | 3cd74ab5f3fb |
| `25e0d484a091` | 6 | shall | implemented | The 5GMSd AF shall nominate the resource identifier to be used to identify the new resource in the Content... | 3 | pass | 3cd74ab5f3fb |
| `26382925dbb5` | 9 | shall | implemented | Regarding the configuration(s) of content distribution by the Media AS to the Media Client from reference p... | 3 | pass | 3cd74ab5f3fb |
| `37ff5ba81fc4` | 5 | shall | implemented | If the Content Hosting Configuration is known to the 5GMSd AS, the HTTP 200 (OK) response shall be returned... | 3 | pass | 3cd74ab5f3fb |
| `3ca7e75a3a77` | 6 | describes | implemented | This procedure is used by the 5GMSd AF to determine the configuration state of the Content Hosting Configur... | 3 | pass | 3cd74ab5f3fb |
| `3d9e7e44a5c9` | 9 | shall | implemented | The HTTP request message body shall be a Content Hosting Configuration resource representation, as specifie... | 3 | pass | 3cd74ab5f3fb |
| `56739a907d0d` | 6 | shall | implemented | The 5GMSd AF shall populate the canonicalDomainName and baseURL properties of each distribution configurati... | 3 | pass | 3cd74ab5f3fb |
| `5ce28799b769` | 9 | shall | implemented | Regarding the configuration(s) of content distribution by the Media AS to the Media Client from reference p... | 3 | pass | 3cd74ab5f3fb |
| `5d85fd028b33` | 6 | shall | implemented | If the operation is successful, the Media AF shall return a 200 (OK) response message that includes a repre... | 3 | pass | 3cd74ab5f3fb |
| `63e62c9dbae0` | 8 | describes | implemented | This operation is used by the Media Application Provider at reference point M1 to activate the Content Host... | 3 | pass | 3cd74ab5f3fb |
| `6b06938d4de6` | 6 | shall | implemented | Regarding the configuration(s) of content distribution by the Media AS to the Media Client from reference p... | 3 | pass | 3cd74ab5f3fb |
| `6be94820dd8a` | 219 | should | implemented | The procedures at reference point M3 defined in the following clauses should be used by the 5GMS AF to conf... | 3 | pass | 3cd74ab5f3fb |
| `77e6281850c2` | 9 | shall | implemented | The request body shall be a single JSON boolean indicating the desired state of the target resource: true f... | 3 | pass | 3cd74ab5f3fb |
| `89e6a5e58e68` | 8 | shall | implemented | Regarding the configuration of content ingest by the Media AS from the Media Application Provider at refere... | 3 | pass | 3cd74ab5f3fb |
| `b95337933f86` | 6 | describes | implemented | This procedure is used by the 5GMSd AF to create a new Content Hosting Configuration resource in the target... | 3 | pass | 3cd74ab5f3fb |
| `cecb0d7034c0` | 9 | shall | implemented | Regarding the configuration(s) of content distribution by the Media AS to the Media Client from reference p... | 3 | pass | 3cd74ab5f3fb |
| `ddfe5dacbb54` | 6 | shall | implemented | If the operation is successful, the Media AF shall return a 201 (Created) HTTP response message, and the re... | 3 | pass | 3cd74ab5f3fb |
| `ea0bc8775fed` | 5 | shall | implemented | If the operation is successful, the 5GMSd AS shall return an HTTP 201 (Created) response with an empty resp... | 3 | pass | 3cd74ab5f3fb |
| `ee8f74214a4a` | 9 | shall | implemented | The request URL shall be a well-known sub-resource of the Provisioning Session resource, as specified in cl... | 3 | pass | 3cd74ab5f3fb |
| `f02d808e33a8` | 13 | shall | implemented | Regarding the configuration(s) of content distribution by the Media AS to the Media Client from reference p... | 3 | pass | 3cd74ab5f3fb |
| `f1604fc0196c` | 6 | describes | implemented | The format of the Content Hosting Configuration resource representation at reference point M3d is as specif... | 3 | pass | 3cd74ab5f3fb |
| `90ea8f80d578` | 182 | shall | implemented | A media resource shall be made available at reference point M4 as one or more transport resources where eac... | 4 | pass | 3cd74ab5f3fb |
| `a8e53626bba9` | 10 | shall | implemented | Property name: certificateId / Data Type: ResourceId / Cardinality: 0..1 / Description: A reference to a Se... | 4 | pass | 3cd74ab5f3fb |
| `aec9a68a0318` | 5 | shall | implemented | A caching directive shall indicate that a matching transport resource is: - To be cached for maxAge seconds... | 4, 5 | pass | 3cd74ab5f3fb |
| `bb70d2f86ec1` | 291 | shall | implemented | On success, the 5GMSd AS shall respond with a 200 (OK) message that includes the requested Media Player Ent... | 4 | pass | 3cd74ab5f3fb |
| `be99b52614ba` | 227 | shall | implemented | Property name: maxAge / Data type: Unit32 / Cardinality: 0..1 / Description: The caching time-to-live perio... | 4, 5 | pass | 3cd74ab5f3fb |
| `c4fd57984cb5` | 5 | shall | implemented | A caching directive shall indicate that a matching transport resource is: - Not to be cached by the 5GMSd A... | 4, 5 | pass | 3cd74ab5f3fb |
| `f0477fed4e99` | 5 | shall | implemented | **\/ \/ \/ maxAge \/ Uint32 \/ 0..1 \/ The caching time-to-live period, expressed in….** “Property name: ma... | 4, 5 | pass | 3cd74ab5f3fb |
| `3bd0c8e930de` | 5 | shall | implemented | If the operation is successful, the 5GMSd AS shall return an HTTP 200 (OK) response with an empty response... | 5 | pass | 3cd74ab5f3fb |
| `798744bd4f28` | 9 | shall | implemented | The replacement Content Hosting Configuration resource representation shall be provided in the body of the... | 5 | pass | 3cd74ab5f3fb |
| `88c5900f13c0` | 6 | describes | implemented | This procedure is used by the 5GMSd AF to replace a Content Hosting Configuration resource in the target 5G... | 5 | pass | 3cd74ab5f3fb |
| `8ae892ca3074` | 117 | shall | implemented | If the operation is otherwise successful, the Media AF shall return a 200 (OK) HTTP response message and sh... | 5 | pass | 3cd74ab5f3fb |
| `a7b8344c9972` | 76 | may | implemented | All writeable properties except domainNameAlias may be updated.” *(the sentence before it: “This operation... | 5 | pass | 3cd74ab5f3fb |
| `b313f0d71ece` | 102 | describes | implemented | This operation is invoked by the Media Application Provider to modify the properties of an existing Content... | 5 | pass | 3cd74ab5f3fb |
| `ed01de2bddfc` | 5 | shall | implemented | If the replacement Content Hosting Configuration is identical to the current resource representation the 5G... | 5 | pass | 3cd74ab5f3fb |
| `0a67b59789ff` | 5 | shall | implemented | If the purge request is otherwise acceptable to the 5GMSd AS, but no cache entries were purged because none... | 6 | pass | 3cd74ab5f3fb |
| `1b0facc4fc5e` | 9 | shall | implemented | The request body shall be a single key–value pair encoded per the application/x-www-form-urlencoded MIME co... | 6 | pass | 3cd74ab5f3fb |
| `1fbd2469c4ba` | 120 | shall | implemented | On receiving a purge request, the Media AF shall immediately invalidate all media resources in the Media AS... | 6, 9 | FAIL | 3cd74ab5f3fb |
| `34dc3b62e318` | 6 | describes | implemented | This procedure is used by the 5GMSd AF to purge one or more content items from the 5GMSd AS cache associate... | 6 | pass | 3cd74ab5f3fb |
| `70faf6e52551` | 9 | shall | implemented | If the procedure is successful, the Media AF shall return one of the following response messages: - 204 (No... | 6, 9 | FAIL | 3cd74ab5f3fb |
| `722346fa32fc` | 76 | shall | implemented | The HTTP response 400 (Bad Request) shall be returned in the case where the request message body – or the r... | 6 | pass | 3cd74ab5f3fb |
| `8aec503f7dc1` | 9 | shall | implemented | The key shall be the string pattern and the value shall be a regular expression [5] identifying the media r... | 6 | pass | 3cd74ab5f3fb |
| `a4c19fc323ce` | 76 | shall | implemented | If the procedure is successful, the Media AF shall return one of the following response messages: - 200 (OK... | 6 | pass | 3cd74ab5f3fb |
| `ab480f3788b2` | 117 | shall | implemented | The HTTP POST method shall be used for this purpose with a regular expression describing the media resource... | 6 | pass | 3cd74ab5f3fb |
| `ad2d35cbde7d` | 76 | shall | implemented | The message request body shall be encoded using the application/x-www-form-urlencoded MIME content type as... | 6 | pass | 3cd74ab5f3fb |
| `c892fe8409da` | 117 | describes | implemented | This operation is used by the Media Application Provider to purge content from the Media AS Content Hosting... | 6 | pass | 3cd74ab5f3fb |
| `f533e98d758b` | 9 | should | implemented | The resource body should indicate the total number of cache entries purged encoded as a positive JSON integer. | 6 | pass | 3cd74ab5f3fb |
| `0faf9692ba82` | 6 | shall | implemented | Attempts to modify read-only properties of the target Content Hosting Configuration resource, such as the c... | 7 | pass | 3cd74ab5f3fb |
| `3cc3ef46e6eb` | 9 | shall | implemented | If any resources referenced by the supplied Content Hosting Configuration resource representation are inval... | 7 | pass | 3cd74ab5f3fb |
| `602175b2ce84` | 233 | shall | implemented | Error messages shall be conveyed to the API client using an HTTP response body of type ProblemDetails, as s... | 7 | pass | 3cd74ab5f3fb |
| `703c31e459f3` | 511 | shall | implemented | The Media AF shall also verify that the X.509 certificate uploaded corresponds to the Certificate Signing R... | 7 | pass | 3cd74ab5f3fb |
| `7fdd342f4b92` | 515 | shall | implemented | Any attempt to do so using the HTTP PUT method shall result in the HTTP response 405 (Method Not Allowed) t... | 7 | pass | 3cd74ab5f3fb |
| `879bb98ed1ff` | 515 | shall | implemented | The HTTP response 409 (Conflict) shall be returned with an error message body per clause 7.1.7 if an attemp... | 7 | pass | 3cd74ab5f3fb |
| `8f6079fcf2a6` | 515 | should | implemented | Any subsequent operations citing the resource identifier of a destroyed Server Certificate should result in... | 7 | pass | 3cd74ab5f3fb |
| `93fed196a517` | 394 | shall | implemented | Attempting to destroy a Server Certificate resource that has been reserved but never uploaded shall elicit... | 7 | pass | 3cd74ab5f3fb |
| `b04f5387176a` | 515 | describes | implemented | The Update operation is not permitted for the Server Certificate resource. | 7 | pass | 3cd74ab5f3fb |
| `b0a1739c4f5f` | 515 | shall | implemented | Attempting to upload an X.509 certificate to a Server Certificate resource URL that has not been reserved u... | 7 | pass | 3cd74ab5f3fb |
| `d3585afeb75a` | 394 | shall | implemented | If there is a mismatch, the HTTP response 403 (Forbidden) shall be returned.” *(the sentence before it: “Th... | 7 | pass | 3cd74ab5f3fb |
| `e5a695be0de2` | 9 | shall | implemented | In this case, the Content Hosting Configuration resource shall remain in the state immediately prior to the... | 7 | pass | 3cd74ab5f3fb |
| `ec0e9e806e44` | 469 | shall | implemented | Any attempt to do so using the HTTP PUT or PATCH methods shall result in the HTTP response 405 (Method Not... | 7 | pass | 3cd74ab5f3fb |
| `fd95b691553c` | 461 | describes | implemented | The Update operation is not permitted for the Provisioning Sessions resource. | 7 | pass | 3cd74ab5f3fb |
| `20b1fcf75809` | 5 | shall | implemented | Otherwise, if no resource exists at the request URL an HTTP 404 (Not Found) error response shall be returne... | 8 | pass | 3cd74ab5f3fb |
| `2c0622428e4a` | 218 | shall | implemented | If the operation is successful, the 5GMS AS shall return an HTTP 204 (No Content) response with an empty re... | 8, 11 | pass | 3cd74ab5f3fb |
| `3113fc69e20b` | 218 | describes | implemented | Retrieval of individual Server Certificate resources from the 5GMS AS is not permitted at reference point M3. | 8 | pass | 3cd74ab5f3fb |
| `3c1e3fb7a170` | 219 | describes | implemented | This procedure is used by the 5GMS AF to destroy a Server Certificate resource in the target 5GMS AS instance. | 8 | pass | 3cd74ab5f3fb |
| `3d63a0856c03` | 9 | shall | implemented | In this case, the Content Hosting Configuration resource shall remain in an uncreated state in the target 5... | 8 | pass | 3cd74ab5f3fb |
| `3f939130f487` | 5 | shall | implemented | If a Content Hosting Configuration resource already exists at the request URL an HTTP 409 (Conflict) error... | 8 | pass | 3cd74ab5f3fb |
| `4809790fd2c6` | 5 | shall | implemented | If any resources referenced by the replacement Content Hosting Configuration resource representation are in... | 8 | pass | 3cd74ab5f3fb |
| `53079a445621` | 220 | shall | implemented | Any subsequent attempt to recreate a Server Certificate resource with the same resource identifier shall fa... | 8 | pass | 3cd74ab5f3fb |
| `5828b404876c` | 218 | shall | implemented | If a Server Certificate resource already exists at the request URL an HTTP 409 (Conflict) error response sh... | 8 | pass | 3cd74ab5f3fb |
| `60b66d992375` | 218 | should | implemented | If a Server Certificate resource previously existed at the request URL and was destroyed using this procedu... | 8 | pass | 3cd74ab5f3fb |
| `671d7380031b` | 9 | shall | implemented | If any resources referenced by the supplied Content Hosting Configuration resource representation are inval... | 8 | pass | 3cd74ab5f3fb |
| `775cf972a2cf` | 218 | shall | implemented | If the target Server Certificate resource is still referenced by a Content Hosting Configuration or Content... | 8 | pass | 3cd74ab5f3fb |
| `8b1ff9aefee4` | 218 | should | implemented | If a Server Certificate resource previously existed at the request URL and was destroyed an HTTP 410 (Gone)... | 8 | pass | 3cd74ab5f3fb |
| `9c7855a6a69c` | 218 | shall | implemented | Otherwise, if no resource exists at the request URL an HTTP 404 (Not Found) error response shall be returne... | 8 | pass | 3cd74ab5f3fb |
| `cf4f887343a5` | 5 | shall | implemented | If the request message body – or the regular expression contained in it – are found by the 5GMSd AS to be s... | 8 | pass | 3cd74ab5f3fb |
| `d184f821df2e` | 218 | shall | implemented | If no server certificate resource has ever existed at the request URL an HTTP 404 (Not Found) error respons... | 8 | pass | 3cd74ab5f3fb |
| `e33dd731b2c9` | 9 | shall | implemented | In this case, the target Content Hosting Configuration resource shall remain in the state immediately prior... | 8 | pass | 3cd74ab5f3fb |
| `0f292cb9a624` | 6 | describes | implemented | This procedure is used by the 5GMSd AF to destroy a Content Hosting Configuration resource in the target 5G... | 10 | pass | 3cd74ab5f3fb |
| `1a620825a709` | 6 | shall | implemented | As a result, the Media AF shall release any associated network resources, purge any cached content in the M... | 10 | pass | 3cd74ab5f3fb |
| `45012676e585` | 5 | should | implemented | If a Content Hosting Configuration resource previously existed at the request URL and was destroyed an HTTP... | 10 | pass | 3cd74ab5f3fb |
| `62a1696807cd` | 9 | shall | implemented | Any subsequent attempt to recreate a Content Hosting Configuration resource with the same resource identifi... | 10 | pass | 3cd74ab5f3fb |
| `a16fe545b891` | 5 | should | implemented | If a Content Hosting Configuration resource previously existed at the request URL and was destroyed an HTTP... | 10 | pass | 3cd74ab5f3fb |
| `b1aef3dcd63a` | 8 | describes | implemented | This operation is used by the Media Application Provider to destroy a Content Hosting Configuration resourc... | 10 | pass | 3cd74ab5f3fb |
| `b8864f9b8330` | 9 | shall | implemented | The HTTP DELETE method shall be used for this purpose, citing the well-known sub-resource of the target Pro... | 10 | pass | 3cd74ab5f3fb |
| `ecf82be97f22` | 5 | shall | implemented | If the operation is successful, the 5GMSd AS shall return an HTTP 204 (No Content) response with an empty r... | 10 | pass | 3cd74ab5f3fb |
| `f86a673dbd94` | 6 | shall | implemented | If the procedure is successful, the Media AF shall return a 200 (OK) HTTP response message with an empty me... | 10 | pass | 3cd74ab5f3fb |
| `60c53d62c59c` | 461 | describes | implemented | This operation is used by the Media Application Provider to destroy an existing Provisioning Session. | 11 | pass | 3cd74ab5f3fb |
| `8ac69f578a25` | 197 | shall | implemented | If the target Provisioning Session resource exists, the Media AF shall return a 204 (No Content) HTTP respo... | 11 | pass | 3cd74ab5f3fb |
| `8ce1c02d30a2` | 469 | should | implemented | Any subsequent operations citing the resource identifier of a destroyed Provisioning Session should result... | 11 | pass | 3cd74ab5f3fb |
| `be5df237aba6` | 197 | shall | implemented | The Media AF shall release any associated resources in the Media AF and Media AS, purge any cached data, an... | 11 | pass | 3cd74ab5f3fb |
| `c0a8843787a7` | 197 | shall | implemented | The Media AF shall use the HTTP DELETE method for this purpose, citing the resource identifier of the targe... | 11 | pass | 3cd74ab5f3fb |

## Defects of the components found by this run

- step m3-idle, i.answer, 5.2.8.6 of TS 26.510: after the Media AS closed the idle M3 connection (recorder journal: ['stream 27 begins (request)', 'the Media AS closes the connection', 'the Media AF closes the connection']) the Media AF wrote to it, got a broken pipe, retried after its retry interval and answered the Provider 500 after 5.2 s

## Inconsistencies in the pinned specifications met by this run

The run follows the text of the clause and does not count these against the components.

- `cert-put-405`: TS26510_Maf_Provisioning_ServerCertificates.yaml defines no 405 response (and no body for the default response) for the PUT operation on a Server Certificate, but clause 5.2.4.6 of TS 26.510 says that an attempt to update a Server Certificate with HTTP PUT shall result in 405 (Method Not Allowed) that includes an error message body per clause 7.1.7.
- `chc-baseurl-required`: TS26510_Maf_Provisioning_ContentHosting.yaml (BaseDistributionConfiguration) lists baseURL as required and not read-only, but clause 5.2.8.2 of TS 26.510 says that the baseURL of a distribution configuration in pull mode shall always be omitted from the creation request.
- `chc-destroy-status`: TS26510_Maf_Provisioning_ContentHosting.yaml lists 204 (and errors) but no 200 for the destruction of a Content Hosting Configuration, while clause 5.2.8.5 of TS 26.510 says that the Media AF returns a 200 (OK) response message with an empty message body. The Media AF follows the clause.
- `m3-purge-200`: TS26512_Mas_Configuration_ContentHosting.yaml lists only 204 (and errors) for the purge operation, but clause 4.5.4.9 of TS 26.512 says that the Media AS returns 200 (OK) when entries were purged and that the resource body should then indicate the number of entries purged as a positive JSON integer.

## What this test cannot prove here

- Media players, decoders and the Android Session Handler are not run: the client at M4 is curl, so playback and the behaviour of a device are not proven.
- DRM, key exchange and content protection, uplink, data collection, CMMF, RTC and eMBMS are outside this feature.
- RAN quality of service, the 5G core (dynamic policies, network assistance) and the DNS service of the 5G System are not in the chain: the canonical domain name is connected to the address of the Media AS by the client.
- The requests that the Media AF sends to the Media AS over M3 are read from a passive recorder in front of the M3 port of the Media AS (plain HTTP/2 without TLS); the Media AS and the Media AF are not told that it is there.
- The Media AS listens on the ports 8080 and 8443 of its loopback address in this private namespace (the client is connected there by curl); the default listening ports of HTTP and HTTPS are not exercised.
- M1 and M3 run over plain HTTP without OAuth 2.0 access tokens: authorization and transport security of the control interfaces are not exercised.
- Only one Media AS instance is deployed, so the aggregation of the answers of several Media AS instances (purge counts, configuration of every instance) is not exercised.
- M5 (Service Access Information, consumption reporting, metrics) and M7 are not exercised: no Media Session Handler is in the chain.
