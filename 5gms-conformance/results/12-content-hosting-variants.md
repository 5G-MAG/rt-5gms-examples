# Feature 12: content hosting variants (Server Certificate parties, aliases, refusals, distributions, Service Access Information)

Written by `run.sh` from the real run of 2026-12-31 01:42:37 CET (32 s). Nothing in this file is typed in by hand.

## What was tested

| Item | Version |
|---|---|
| TS 26.510 | V19.2.0 (Provisioning M1: Server Certificates, Content Hosting, Service Access Information M5) |
| TS 26.512 | V19.3.0 (M3d: Server Certificates, Content Hosting; Service Access Information at M3d) |
| TS 26.501 | V19.4.0 (clause 5.4.2: content hosting procedure) |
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
| 1 | The Media AF keeps the Server Certificates of the Media AS in step with M1: it destroys one that M1 does not hold, and creates the ones that M1 has, at identifiers that it nominates | 5.2.4.2, 5.2.4.5 of TS 26.510; 4.5.2.1 to 4.5.2.3, 4.5.2.6, 9.2.2 of TS 26.512 | 14 of 14 | pass | `fd9884c6c5c6`, `4399b5b31795`, `9beb8816da2f`, `5c38b2aa436f`, `046ce1cf043a`, `8c268c8fe6a2`, `7dd3cf0e34e9`, `05a721f7ef9e`, `1c8623c78a56` | c281a6aca89e |
| 2 | The Provider reserves a Server Certificate with domain name aliases, the Media AF refuses a malformed list, a wrong upload (media type, party, certificate) and an update, and accepts the right one | 5.2.4.1, 5.2.4.3, 5.2.4.4, 5.2.4.6, 8.4.3 of TS 26.510 | 17 of 17 | pass | `73774bee099d`, `eee966f632d7`, `e1385c08d08f`, `72524ee536eb`, `fd9884c6c5c6`, `4399b5b31795`, `786c37da2383`, `0a7bbe90e82e`, `a5b6ffe553da` | c281a6aca89e |
| 3 | Only the party that created or reserved a Server Certificate may destroy it: another party gets 405; a certificate in use gets 409; a reservation never uploaded gets 200; afterwards the Media AS has no trace of it | 5.2.4.7 of TS 26.510; 4.5.2.6 of TS 26.512 | 12 of 12 | pass | `e2fdc3b90076`, `76a8eeb73725`, `672511b0cc58`, `a26ed10e3fec`, `7855e5510859`, `8c268c8fe6a2` | c281a6aca89e |
| 4 | A distribution configuration may nominate a domain name alias, when the Content Hosting Configuration is created: it appears in the base URL, in the Service Access Information and at M3, and cannot be changed afterwards | 5.2.8.2, 5.2.8.4, 8.8.3.1 of TS 26.510; 5.4.2 of TS 26.501 | 11 of 11 | pass | `028277e67a74`, `7b3970b3bd39`, `0d4678f7c010` | c281a6aca89e |
| 5 | The Media AF refuses a Content Hosting Configuration that the clauses forbid, and leaves nothing of it at M1 or at the Media AS; one that it cannot accommodate gets 500 naming every property | 5.2.8.2, 8.8.3.1, 8.8.3.2 of TS 26.510; 5.4.2 of TS 26.501 | 28 of 28 | pass | `31386401446a`, `028277e67a74`, `0d4678f7c010`, `33789659af63`, `7504deebd232`, `2d5248e8f714`, `88d3c0bc9473`, `d4906e7f321a`, `b0591ef74bb6`, `286ea60beb02`, `9f1bb5eabade`, `41eda3e625ba`, `05418c7b7838`, `2bc707ebe35e`, `70c6e4b49160`, `b6840ddf943a`, `3fe2689dbcba`, `b368e40d7b0e`, `5200f6a7c833`, `92810f5afe94`, `e00519201e8b` | c281a6aca89e |
| 6 | One Content Hosting Configuration with several distributions that share one ingest, an affinity group, profiles, a nested entry point and geo-fencing: M1, M3, M4 and the Service Access Information follow | 5.2.8.2, 8.8.3.1 of TS 26.510; 5.4.2 of TS 26.501; 4.5.4.3 of TS 26.512 | 14 of 14 | pass | `6c7e66254be5`, `240e1ecfe225`, `3ba92e14c1aa`, `5200f6a7c833`, `92810f5afe94`, `33789659af63`, `237e068c47c3`, `81ecc81eaecb`, `52bc7d6f6c36`, `7faa7fbe6d52`, `bab70eeacdb4`, `b6840ddf943a`, `2bc707ebe35e`, `fcbcd56f6666`, `57dd8fcbe619`, `f747e441a736`, `77834cc48cae`, `41eda3e625ba`, `5ab8b2f01a6c`, `1c2181dec001`, `b0591ef74bb6`, `9f1bb5eabade`, `286ea60beb02` | c281a6aca89e |
| 7 | Geo-fencing: a distribution configuration limits access to the clients of the listed countries: the Media AF gives the zones to the Media AS and the Media AS serves a client in a listed country and refuses one outside | 5.2.8.2, 8.8.3.1, B.1 of TS 26.510; 7.6.4.6 of TS 26.512 | 6 of 6 | pass | `70c6e4b49160`, `2bc707ebe35e`, `b6840ddf943a` | c281a6aca89e |
| 8 | The Service Access Information at M5 can only be retrieved: Create, Update and Destroy elicit 405, and the path elements of the M5 resource structure are routed | 9.1, 9.2.2 of TS 26.510 | 12 of 12 | pass | `89d9863d4bc5`, `ae4a28eabe0d`, `e147ba92b856`, `cbf7fd0df162`, `75f82b7e1143`, `7a4ed1f8388e`, `77347745388a`, `8d533774d873`, `7028e68f7712`, `0f6d6a6b875a`, `0d6dbfc44754` | c281a6aca89e |
| 9 | The Service Access Information at M3d is populated as the clause says: locationReporting present and false, and only the CMCD metrics reporting configurations; the metrics reporting endpoint is routed | 4.5.6 of TS 26.512; 9.1, 9.5.2 of TS 26.510 | 6 of 6 | pass | `5f1cd697eaba`, `b5affdcaee59`, `de4b30505d92`, `99950d75d73c` | c281a6aca89e |
| 10 | The Provider destroys the Provisioning Sessions and the Media AS keeps only what M1 holds: no Server Certificate and no Content Hosting Configuration of these sessions | 5.2.2.6 of TS 26.510; 4.5.2.6 of TS 26.512 | 3 of 3 | pass | `8c268c8fe6a2` | c281a6aca89e |

## Checks that failed

None.

## Rows

A row is proven when every check that names it passed in this run. Row ids, cards, levels and verdicts are those of the requirement packets and the verdict files of the audit (read only).

| Row | Card | Level | Audit verdict | Requirement (cut) | Step | Result | Commit |
|---|---|---|---|---|---|---|---|
| `046ce1cf043a` | 220 | shall | implemented | In each case, the sub-resource path (if any) specified in the second column shall be appended to the URL ba... | 1 | pass | c281a6aca89e |
| `05a721f7ef9e` | 219 | shall | implemented | **Create Server Certificate {afResourceId}.** “Operation: Create Server Certificate / Sub-resource path: {a... | 1 | pass | c281a6aca89e |
| `1c8623c78a56` | 219 | describes | implemented | The resource identifier for each Server Certificate resource is nominated by the 5GMS AF and need not be th... | 1 | pass | c281a6aca89e |
| `4399b5b31795` | 394 | shall | implemented | Both methods shall be supported by implementations of the Media AF.” *(the sentence before it: “… is genera... | 1, 2 | pass | c281a6aca89e |
| `5c38b2aa436f` | 220 | shall | implemented | The request URL shall be that of the Server Certificates collection on the 5GMS AS instance.” *(the sentenc... | 1 | pass | c281a6aca89e |
| `7dd3cf0e34e9` | 220 | shall | implemented | Server Certificate resource representations shall be PEM-encoded X.509 certificate [8] bundles including th... | 1 | pass | c281a6aca89e |
| `8c268c8fe6a2` | 219 | describes | implemented | The 5GMS AF configures Server Certificate resources in the 5GMS AS using the procedures defined in this cla... | 1, 3, 10 | pass | c281a6aca89e |
| `9beb8816da2f` | 219 | shall | implemented | Operation: Enumerate Server Certificates / Allowed HTTP method(s): GET / Description: Used by the 5GMS AF t... | 1 | pass | c281a6aca89e |
| `fd9884c6c5c6` | 394 | may | implemented | The response message body may optionally convey a copy of the X.509 certificate corresponding to the newly... | 1, 2 | pass | c281a6aca89e |
| `0a7bbe90e82e` | 394 | shall | implemented | The Content-Type request header and the body of the HTTP request message shall be as specified in clause 8.... | 2 | pass | c281a6aca89e |
| `72524ee536eb` | 515 | shall | implemented | The HTTP response message shall provide a Certificate Signing Request as specified in clause 8.4.3.1.” *(th... | 2 | pass | c281a6aca89e |
| `73774bee099d` | 515 | shall | implemented | The request URL shall be a well-known sub-resource of the Provisioning Session resource representing its Se... | 2 | pass | c281a6aca89e |
| `786c37da2383` | 394 | shall | implemented | If provided, these domain name aliases shall be included in the returned Certificate Signing Request using... | 2 | pass | c281a6aca89e |
| `a5b6ffe553da` | 515 | shall | implemented | The HTTP GET method shall be used for this purpose, citing the resource identifier of the target Server Cer... | 2 | pass | c281a6aca89e |
| `e1385c08d08f` | 515 | shall | implemented | The request URL shall be a well-known sub-resource of the Provisioning Session resource representing its Se... | 2 | pass | c281a6aca89e |
| `eee966f632d7` | 515 | shall | implemented | Domain name aliases (if any) shall be conveyed in the HTTP request message body, encoded as a JSON [37] arr... | 2 | pass | c281a6aca89e |
| `672511b0cc58` | 515 | shall | implemented | The HTTP DELETE method shall be used for this purpose, citing the resource identifier of the target Server... | 3 | pass | c281a6aca89e |
| `76a8eeb73725` | 394 | describes | implemented | Only the party that created (see clause 5.2.4.2) or reserved (see clause 5.2.4.3) the Server Certificate re... | 3 | pass | c281a6aca89e |
| `7855e5510859` | 76 | shall | implemented | The HTTP DELETE method shall be used for this purpose. | 3 | pass | c281a6aca89e |
| `a26ed10e3fec` | 117 | describes | implemented | **Destroy Content Hosting Configuration content-hosting-configuration.** “Operation name: Destroy Content H... | 3 | pass | c281a6aca89e |
| `e2fdc3b90076` | 394 | shall | implemented | Any attempt by another party to destroy a Server Certificate resource shall elicit the HTTP response 405 (M... | 3 | pass | c281a6aca89e |
| `028277e67a74` | 8 | shall | implemented | Property name: domainNameAlias / Data Type: string / Cardinality: 0..1 / Description: The Media Application... | 4, 5 | pass | c281a6aca89e |
| `0d4678f7c010` | 185 | may | implemented | The Content Hosting Configuration may also reference Server Certificates configured at reference point M3d.... | 4, 5 | pass | c281a6aca89e |
| `7b3970b3bd39` | 8 | shall | implemented | Regarding the configuration(s) of content distribution by the Media AS to the Media Client from reference p... | 4 | pass | c281a6aca89e |
| `05418c7b7838` | 9 | may | implemented | Property name: contentPreparationTemplateId / Data Type: ResourceId / Cardinality: 0..1 / Description: A re... | 5 | pass | c281a6aca89e |
| `286ea60beb02` | 9 | may | implemented | Regarding the configuration(s) of content distribution by the Media AS to the Media Client from reference p... | 5, 6 | pass | c281a6aca89e |
| `2bc707ebe35e` | 9 | shall | implemented | **\/ \/ locators \/ array(string) \/ 1..1 \/ Array of locators from which access to th….** “Property name:... | 5, 6, 7 | pass | c281a6aca89e |
| `2d5248e8f714` | 9 | shall | implemented | **ingestConfiguration IngestConfiguration.** “Property name: ingestConfiguration / Data Type: IngestConfigu... | 5 | pass | c281a6aca89e |
| `31386401446a` | 9 | shall | implemented | If DistributionConfiguration.domainNameAlias is set in the supplied Content Hosting Configuration resource... | 5 | pass | c281a6aca89e |
| `33789659af63` | 14 | shall | implemented | Regarding the configuration(s) of content distribution by the Media AS to the Media Client from reference p... | 5, 6 | pass | c281a6aca89e |
| `3fe2689dbcba` | 6 | shall | implemented | The steps are as follows: In the case where not all requested media formats could be accommodated during th... | 5 | pass | c281a6aca89e |
| `41eda3e625ba` | 9 | shall | implemented | **\/ \/ relativePath \/ RelativeUrl \/ 1..1 \/ A relative path (i.e., without a scheme….** “Property name:... | 5, 6 | pass | c281a6aca89e |
| `5200f6a7c833` | 14 | may | implemented | The Content Hosting Configuration may further specify, through the declaration of affinity groups how refer... | 5, 6 | pass | c281a6aca89e |
| `70c6e4b49160` | 9 | may | implemented | Property name: geoFencing / Data Type: object / Cardinality: 0..1 / Description: Directives limiting access... | 5, 7 | pass | c281a6aca89e |
| `7504deebd232` | 9 | shall | implemented | Property name: protocol / Data Type: Uri / Cardinality: 1..1 / Description: A fully-qualified term identifi... | 5 | pass | c281a6aca89e |
| `88d3c0bc9473` | 9 | shall | implemented | Property name: supplementaryDistributionNetworks / Data Type: array(<DistributionNetworkType, DistributionM... | 5 | pass | c281a6aca89e |
| `92810f5afe94` | 11 | describes | implemented | Reference point M4d service locations associated with distribution configurations within the Content Hostin... | 5, 6 | pass | c281a6aca89e |
| `9f1bb5eabade` | 122 | shall | implemented | **\/ \/ profiles \/ array(Uri) \/ 0..1 \/ An optional list of conformance profile URIs….** “Property name:... | 5, 6 | pass | c281a6aca89e |
| `b0591ef74bb6` | 122 | shall | implemented | **\/ \/ protocol \/ Uri \/ 1..1 \/ A fully-qualified term identifier URI that identifi….** “Property name:... | 5, 6 | pass | c281a6aca89e |
| `b368e40d7b0e` | 6 | shall | implemented | The steps are largely identical to those in clause 5.4.2 with differences highlighted in boldface: In the c... | 5 | pass | c281a6aca89e |
| `b6840ddf943a` | 9 | shall | implemented | **\/ \/ locatorType \/ Uri \/ 1..1 \/ The type of the members of the locators array sh….** “Property name:... | 5, 6, 7 | pass | c281a6aca89e |
| `d4906e7f321a` | 9 | shall not | implemented | **\/ \/ protocol \/ Uri \/ 0..0 \/ This property shall not be present in a distributio….** “Property name:... | 5 | pass | c281a6aca89e |
| `e00519201e8b` | 9 | shall | implemented | Attempting to create a Content Hosting Configuration in the scope of a Provisioning Session of any type oth... | 5 | pass | c281a6aca89e |
| `1c2181dec001` | 163 | may | implemented | Each member of the set may specify additional details to aid selection by the 5GMS Client, including conten... | 6 | pass | c281a6aca89e |
| `237e068c47c3` | 163 | shall | implemented | - Provisioning and content ingest shall support the possibility that different formats may share common med... | 6 | pass | c281a6aca89e |
| `240e1ecfe225` | 9 | describes | implemented | **Create Content Hosting Configuration content-hosting-configuration.** “Operation name: Create Content Hos... | 6 | pass | c281a6aca89e |
| `3ba92e14c1aa` | 76 | describes | implemented | Once a Provisioning Session is established using the API at interface M1d, content hosting can be configure... | 6 | pass | c281a6aca89e |
| `52bc7d6f6c36` | 76 | shall | implemented | The HTTP GET method shall be used for this purpose. | 6 | pass | c281a6aca89e |
| `57dd8fcbe619` | 122 | may | implemented | Property name: entryPoints / Type: array(AbsoluteMediaEntryPoint) / Cardinality: 0..1 / Description: A list... | 6 | pass | c281a6aca89e |
| `5ab8b2f01a6c` | 122 | shall | implemented | **\/ \/ contentType \/ string \/ 1..1 \/ The MIME content type of resource at locator.….** “Property name:... | 6 | pass | c281a6aca89e |
| `6c7e66254be5` | 163 | shall | implemented | - Provisioning and content ingest shall support the ability to serve different formats. | 6 | pass | c281a6aca89e |
| `77834cc48cae` | 9 | describes | implemented | In the case where the entryPoint of a distribution configuration describes a Media Entry Point resource (e.... | 6 | pass | c281a6aca89e |
| `7faa7fbe6d52` | 76 | shall | implemented | **name string.** “Property name: name / Data Type: string / Cardinality: 1..1 / Description: A name for thi... | 6 | pass | c281a6aca89e |
| `81ecc81eaecb` | 76 | describes | implemented | **Retrieve Content Hosting Configuration content-hosting-configuration.** “Operation name: Retrieve Content... | 6 | pass | c281a6aca89e |
| `bab70eeacdb4` | 76 | describes | implemented | Table 8.8.2-1 below specifies the operations and the corresponding HTTP methods that are supported by this... | 6 | pass | c281a6aca89e |
| `f747e441a736` | 163 | shall | implemented | The set shall have at least one member.” *(the sentence before it: “Each entry point is defined by its para... | 6 | pass | c281a6aca89e |
| `fcbcd56f6666` | 424 | describes | implemented | Interactions between a 5GMSd AF and a 5GMSd AS (M3d interactions) take place for content hosting configurat... | 6 | pass | c281a6aca89e |
| `0d6dbfc44754` | 484 | describes | implemented | **consumption-reporting Consumption Reporting endpoint.** “HTTP request path element hierarchy: consumption... | 8 | pass | c281a6aca89e |
| `0f6d6a6b875a` | 484 | describes | implemented | **{provisioningSessionId} Provisioning Session path element.** “HTTP request path element hierarchy: {provi... | 8 | pass | c281a6aca89e |
| `7028e68f7712` | 484 | describes | implemented | **provisioning-sessions Provisioning Sessions collection.** “HTTP request path element hierarchy: provision... | 8 | pass | c281a6aca89e |
| `75f82b7e1143` | 484 | describes | implemented | The Destroy operation is not permitted for members of the Service Access Information resource collection. | 8 | pass | c281a6aca89e |
| `77347745388a` | 484 | describes | implemented | **{externalServiceId} Service Access Information resource.** “HTTP request path element hierarchy: {externa... | 8 | pass | c281a6aca89e |
| `7a4ed1f8388e` | 484 | shall | implemented | Any usage of the HTTP DELETE method in relation to the URLs of its members shall result in the 405 (Method... | 8 | pass | c281a6aca89e |
| `89d9863d4bc5` | 484 | describes | implemented | The Create operation is not permitted for the Service Access Information resource collection. | 8 | pass | c281a6aca89e |
| `8d533774d873` | 484 | describes | implemented | **service-access-information Service Access Information collection.** “HTTP request path element hierarchy:... | 8 | pass | c281a6aca89e |
| `ae4a28eabe0d` | 484 | shall | implemented | Any usage of the HTTP POST method shall result in the HTTP response 405 (Method Not Allowed).” *(the senten... | 8 | pass | c281a6aca89e |
| `cbf7fd0df162` | 484 | shall | implemented | Any usage of the HTTP PUT or PATCH methods in relation to the URLs of its members shall result in the HTTP... | 8 | pass | c281a6aca89e |
| `e147ba92b856` | 484 | describes | implemented | The Update operation is not permitted for members of the Service Access Information resource collection. | 8 | pass | c281a6aca89e |
| `5f1cd697eaba` | 495 | shall | implemented | In this version of the present document, the properties of the Service Access Information resource shall be... | 9 | pass | c281a6aca89e |
| `99950d75d73c` | 484 | describes | implemented | **{metricsReportingConfgurationId} Metrics Reporting operation.** “HTTP request path element hierarchy: {me... | 9 | pass | c281a6aca89e |
| `b5affdcaee59` | 495 | shall | implemented | In this version of the present document, the properties of the Service Access Information resource shall be... | 9 | pass | c281a6aca89e |
| `de4b30505d92` | 484 | describes | implemented | **metrics-reporting Metrics Reporting endpoint collection.** “HTTP request path element hierarchy: metrics-... | 9 | pass | c281a6aca89e |

## Observations that no sentence of the pinned clauses demands

Implementation choices of the components and gaps of the specification that the run saw; they are neither a pass nor a failure.

- step sync, `y.foreign`: a Server Certificate of the Media AS whose identifier does not start with the identifier of a Provisioning Session (it was not made by the Media AF) is kept by the Media AF
- step reserve, `r.malformed.name`: a list with a string that is not a valid domain name is answered 400
- step owner, `o.later.status`: the answer for the identifier of a destroyed Server Certificate is 404
- step alias, `a.cors`: a request at M4d to the alias name http://www.alias-one.example.test/ with Origin https://www.alias-one.example.test is answered 404, Access-Control-Allow-Origin None
- step alias, `a.update.status`: the update that changes a domain name alias is answered 403
- step geo, `g.deny.status`: the Media AS refuses a client outside the listed zones with 403
- step sai-m5, `s.create.allow`: the Allow header of that 405 is None
- step sai-m3d, `m.location.m5`: the locationReporting property of the Service Access Information at M5 is True

## Inconsistencies in the pinned specifications met by this run

The run follows the text of the clause and does not count these against the components.

- `cert-put-405`: TS26510_Maf_Provisioning_ServerCertificates.yaml defines no 405 response (and no body for the default response) for the PUT operation on a Server Certificate, but clause 5.2.4.6 of TS 26.510 says that an attempt to update a Server Certificate with HTTP PUT shall result in 405 (Method Not Allowed) that includes an error message body per clause 7.1.7.
- `chc-baseurl-required`: TS26510_Maf_Provisioning_ContentHosting.yaml (BaseDistributionConfiguration) lists baseURL as required and not read-only, but clause 5.2.8.2 of TS 26.510 says that the baseURL of a distribution configuration in pull mode shall always be omitted from the creation request.
- `sai-urlfilters-required`: TS26510_Maf_SessionHandling_ServiceAccessInformation.yaml (clientMetricsReportingConfigurations) lists urlFilters as required (with minItems 0), but table 9.2.3.1-1 of TS 26.510 gives it the cardinality 0..1, asks for a non-empty list when it is present and says that when it is not specified reporting is done for all media delivery sessions. The tests follow the table: a Client Metrics Reporting Configuration without urlFilters is correct.

## What this test cannot prove here

- The Media AS as a server of the domain name alias: the alias is given to the Media AS at M3 and appears in the base URL, but a request at M4d to the alias name (and the CORS response headers that the Media AS sets for it, clause 8.8.3.1 of TS 26.510) are not tested; they belong to the Media AS side (feature 13 to 15).
- Geo-fencing by tracking area codes or by a positioning source other than the address ranges of the Media AS option geo_ranges_file: the step geo proves the ISO 3166 locators against the one range 127.0.0.0/8 (the client of the chain is always in it) and the country ES.
- Distribution at M10 (push-based distribution to a downstream Media AS, and the upstream or downstream order of provisioning): there is only one Media AS in this feature; the distribution of mode PUSH is shown refused where the clause forbids a property, not provisioned.
- A Content Preparation Template (content processing, CMMF) and DRM: only the refusal of a reference to a template that does not exist is tested.
- Distribution through a supplementary network (eMBMS, 5MBS delivery) is outside this work; the only use of a network type is the refusal of a second entry of the same type (400), which is input to the Media AF, not a delivery.
- A Server Certificate that the Media AF cannot make or provision (500, resource uncreated): nothing in the chain can make the certificate manager fail on request.
- Any step in which the Media AS is down or refuses at M3 (update, destroy and purge when the Media AS cannot be reached): feature 3b covers the creation; the other operations are not run.
- The replacement of a Server Certificate at the Media AS with PUT (clause 4.5.2.5 of TS 26.512) is checked only if the Media AF sends one in this run (no row is proven by it); at M1 a certificate cannot be replaced (clause 5.2.4.6 of TS 26.510).
- Uplink (Media Streamer, 5GMSu, Content Publishing), data collection (R4/DCAF), CMMF, RTC, eMBMS and 5MBS delivery are excluded from this work. The only Provisioning Session that is not of type MS_DOWNLINK is made to show the refusal of a Content Hosting Configuration in it.
