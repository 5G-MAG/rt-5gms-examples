# Feature 15: Content Preparation Templates (Provider, Media AF, Media AS, Origin, client)

Written by `run.sh` from the real run of 2026-12-31 01:44:18 CET (15 s). Nothing in this file is typed in by hand.

## What was tested

| Item | Version |
|---|---|
| TS 26.510 | V19.2.0 (Content Preparation Template provisioning, clause 5.2.5; Content Hosting provisioning, clause 5.2.8) |
| TS 26.512 | V19.3.0 (Content Preparation Templates at M3, clause 4.5.3; Content Hosting Configuration at M3, clause 4.5.4; M4d, clause 10) |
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
| 1 | The Provider registers a Content Preparation Template at M1, and the Media AF provisions it at the Media AS over M3 with the bytes and the media type that it was given | 5.2.5.1 to 5.2.5.3, 8.5 of TS 26.510; 4.5.3.1 to 4.5.3.4 of TS 26.512 | 15 of 15 | pass | `5fd28865055d`, `8559e897f774`, `cbd9015e70eb`, `ffe675c3b145`, `7e1f9953a4f6`, `e7268aa99d9a`, `00a418dfa765`, `34c8055e9636`, `02f7ee49d3c0`, `061a97368152`, `28f561791375`, `b172888e26b2`, `90fa01655ce4`, `ee83d802999d`, `fceaa4254aa1`, `0ae82bc5a411`, `fcf96de90045`, `bce5b60421b1`, `7b2ddd40b47d` | c281a6aca89e |
| 2 | The Provider creates a Content Hosting Configuration with a distribution that refers to the template and one that does not; the Media AF gives the template to the Media AS first | 5.2.8.2, 8.8.3.1 of TS 26.510; 4.5.3.3, 4.5.4.3 of TS 26.512 | 6 of 6 | pass | `05418c7b7838`, `74e44fd19087`, `8bada6dffbff`, `fceaa4254aa1` | c281a6aca89e |
| 3 | A client requests the Media Entry Point: the Media AS serves the ingested manifest as the template says at the distribution that refers to it, and as it is at the other | 4.5.3.1, 10 of TS 26.512; 5.2.5.1 of TS 26.510; 5.2.2 of TS 26.501 | 11 of 11 | pass | `e28be5542377`, `a06ad0e1dd13`, `dd23d9163cc2`, `5f15cee23eec`, `f088993381c3`, `6de01c3fa108` | c281a6aca89e |
| 4 | The Provider replaces the template at M1: the Media AF replaces it at the Media AS over M3 and the client is served with the new processing; a replacement that changes nothing is a no-op | 5.2.5.4 of TS 26.510; 4.5.3.5 of TS 26.512 | 8 of 8 | pass | `95f9ce10cbdf`, `07d900b48cbf`, `1f80c69b9adb`, `02f7ee49d3c0`, `1fd2ad1b723e`, `5f5b01b92cec`, `07536cede598`, `9c1939c46e09` | c281a6aca89e |
| 5 | A template that a Content Hosting Configuration refers to cannot be destroyed (at M1 and at M3), and the operations that the Media AF does not make are answered as specified | 5.2.5.5 of TS 26.510; 4.5.3.3, 4.5.3.5, 4.5.3.6 of TS 26.512 | 8 of 8 | pass | `43985ce9c397`, `818f48814faa`, `52179aaa8681`, `711865e3954d`, `2db7dff571d4` | c281a6aca89e |
| 6 | The Provider destroys the Content Hosting Configuration and then the template: the Media AF destroys them at the Media AS in that order, and the identifier of the template cannot be created again | 5.2.5.5 of TS 26.510; 4.5.3.3, 4.5.3.5, 4.5.3.6 of TS 26.512 | 10 of 10 | pass | `1c349878d702`, `63c8682ebe4e`, `818f48814faa`, `f9c0b9eb54c2`, `25223bcc0b62`, `7f13c466197d` | c281a6aca89e |

## Checks that failed

None.

## Rows

A row is proven when every check that names it passed in this run. Row ids, cards, levels and verdicts are those of the requirement packets and the verdict files of the audit (read only).

| Row | Card | Level | Audit verdict | Requirement (cut) | Step | Result | Commit |
|---|---|---|---|---|---|---|---|
| `00a418dfa765` | 30 | shall | implemented | The response message body shall be a representation of the current state of the Content Preparation Templat... | 1 | pass | c281a6aca89e |
| `02f7ee49d3c0` | 138 | shall | implemented | If the operation is successful, the Media AF shall respond with 200 (OK) and shall provide a representation... | 1, 4 | pass | c281a6aca89e |
| `061a97368152` | 98 | shall | implemented | The Content-Type response header shall have the same value as that supplied when the Content Preparation Te... | 1 | pass | c281a6aca89e |
| `0ae82bc5a411` | 27 | describes | implemented | The resource identifier for each Content Preparation Template resource is nominated by the 5GMS AF and need... | 1 | pass | c281a6aca89e |
| `28f561791375` | 27 | describes | implemented | This procedure is used by the 5GMS AF to create a new Content Preparation Template resource in the target 5... | 1 | pass | c281a6aca89e |
| `34c8055e9636` | 29 | describes | implemented | This operation is used by the Media Application Provider to retrieve the current state of a Content Prepara... | 1 | pass | c281a6aca89e |
| `5fd28865055d` | 29 | describes | implemented | This operation is used by the Media Application Provider to register a new Content Preparation Template wit... | 1 | pass | c281a6aca89e |
| `7b2ddd40b47d` | 27 | describes | implemented | This procedure is used by the 5GMS AF to determine the configuration state of the Content Preparation Templ... | 1 | pass | c281a6aca89e |
| `7e1f9953a4f6` | 30 | shall | implemented | The request URL shall be a well-known sub-resource of the Provisioning Session resource representing its Co... | 1 | pass | c281a6aca89e |
| `8559e897f774` | 29 | shall | implemented | The Media Application Provider shall use the HTTP POST method to upload a new Content Preparation Template... | 1 | pass | c281a6aca89e |
| `90fa01655ce4` | 27 | shall | implemented | The 5GMS AF shall nominate the resource identifier to be used to identify the new resource in the Content P... | 1 | pass | c281a6aca89e |
| `b172888e26b2` | 27 | shall | implemented | **Create Content Preparation Template {afResourceId}.** “Operation: Create Content Preparation Template / S... | 1 | pass | c281a6aca89e |
| `bce5b60421b1` | 30 | shall | implemented | The request URL shall be that of the Content Preparation Templates collection on the 5GMS AS instance.” *(t... | 1 | pass | c281a6aca89e |
| `cbd9015e70eb` | 30 | shall | implemented | The HTTP request message body shall be a Content Preparation Template as specified in clause 8.5.3.” *(the... | 1 | pass | c281a6aca89e |
| `e7268aa99d9a` | 138 | shall | implemented | Upon successful creation, the Media AF shall respond with a 201 (Created) response message and the URL of t... | 1 | pass | c281a6aca89e |
| `ee83d802999d` | 30 | shall | implemented | A representation of the resource shall be provided as the request body. | 1 | pass | c281a6aca89e |
| `fceaa4254aa1` | 136 | describes | implemented | The 5GMSd AS instance(s) confirm successful provisioning to the 5GMSd AF. | 1, 2 | pass | c281a6aca89e |
| `fcf96de90045` | 30 | shall | implemented | The representation of Content Preparation Template resources shall be the same as that specified in clause... | 1 | pass | c281a6aca89e |
| `ffe675c3b145` | 98 | shall | implemented | The MIME content type of the Content Preparation Template shall be supplied in the Content-Type HTTP reques... | 1 | pass | c281a6aca89e |
| `05418c7b7838` | 9 | may | implemented | Property name: contentPreparationTemplateId / Data Type: ResourceId / Cardinality: 0..1 / Description: A re... | 2 | pass | c281a6aca89e |
| `74e44fd19087` | 134 | may | implemented | A Distribution Configuration may reference Server Certificates for presentation at reference point M4d and/... | 2 | pass | c281a6aca89e |
| `8bada6dffbff` | 76 | shall | implemented | These processing tasks shall be specified in a Content Preparation Template resource referenced from a dist... | 2 | pass | c281a6aca89e |
| `5f15cee23eec` | 136 | may | implemented | For downlink media streaming, the 5GMSd AS may be required to process content ingested at reference point M... | 3 | pass | c281a6aca89e |
| `6de01c3fa108` | 31 | shall | implemented | If content preparation is employed for DRM encryption by the 5GMS AS, the following parameters need to be s... | 3 | pass | c281a6aca89e |
| `a06ad0e1dd13` | 28 | describes | implemented | The 5GMSd AS processes the ingested media based on the media processing workflow configured by the Content... | 3 | pass | c281a6aca89e |
| `dd23d9163cc2` | 28 | may | implemented | For downlink media delivery, the Media AS may be required to process content ingested at reference point M2... | 3 | pass | c281a6aca89e |
| `e28be5542377` | 136 | describes | implemented | If it does not already have a copy of the requested media cached, the 5GMSd AS fetches the media from the 5... | 3 | pass | c281a6aca89e |
| `f088993381c3` | 136 | describes | implemented | The 5GMSd AS serves the requested media to the 5GMSd Client after successful media processing. | 3 | pass | c281a6aca89e |
| `07536cede598` | 30 | shall | implemented | The replacement resource representation shall be provided as the request body. | 4 | pass | c281a6aca89e |
| `07d900b48cbf` | 171 | shall | implemented | The HTTP PATCH or HTTP PUT methods shall be used for this purpose. | 4 | pass | c281a6aca89e |
| `1f80c69b9adb` | 171 | shall | implemented | If the operation is otherwise successful, the Media AF shall return a 200 (OK) HTTP response message and sh... | 4 | pass | c281a6aca89e |
| `1fd2ad1b723e` | 27 | describes | implemented | This procedure is used by the 5GMS AF to replace a Content Preparation Template resource in the target 5GMS... | 4 | pass | c281a6aca89e |
| `5f5b01b92cec` | 27 | shall | implemented | Operation: Update Content Preparation Template / Allowed HTTP method(s): PUT / Description: Used by the 5GM... | 4 | pass | c281a6aca89e |
| `95f9ce10cbdf` | 30 | shall | implemented | The replacement Content Preparation Template resource representation shall be provided in the body of the H... | 4 | pass | c281a6aca89e |
| `9c1939c46e09` | 30 | should | implemented | If the HTTP request is acceptable but the operation results in no change to the resource representation, a... | 4 | pass | c281a6aca89e |
| `2db7dff571d4` | 28 | shall | implemented | If the replacement Content Preparation Template is identical to the current resource representation the 5GM... | 5 | pass | c281a6aca89e |
| `43985ce9c397` | 30 | shall | implemented | If the Content Preparation Template is still referenced by a Content Hosting Configuration or Content Publi... | 5 | pass | c281a6aca89e |
| `52179aaa8681` | 28 | shall | implemented | If the target Content Preparation Template resource is still referenced by a Content Hosting Configuration... | 5 | pass | c281a6aca89e |
| `711865e3954d` | 28 | shall | implemented | If a Content Preparation Template resource already exists at the request URL an HTTP 409 (Conflict) error r... | 5 | pass | c281a6aca89e |
| `818f48814faa` | 27 | shall | implemented | Operation: Destroy Content Preparation Template / Allowed HTTP method(s): DELETE / Description: Removes the... | 5, 6 | pass | c281a6aca89e |
| `1c349878d702` | 27 | shall | implemented | If the operation is successful, the Media AF shall return a 204 (No Content) response message with an empty... | 6 | pass | c281a6aca89e |
| `25223bcc0b62` | 28 | should | implemented | If a Content Preparation Template resource previously existed at the request URL and was destroyed an HTTP... | 6 | pass | c281a6aca89e |
| `63c8682ebe4e` | 27 | describes | implemented | This procedure is used by the 5GMS AF to destroy a Content Preparation Template resource in the target 5GMS... | 6 | pass | c281a6aca89e |
| `7f13c466197d` | 30 | shall | implemented | Any subsequent attempt to recreate a Content Preparation Template resource with the same resource identifie... | 6 | pass | c281a6aca89e |
| `f9c0b9eb54c2` | 28 | should | implemented | If a Content Preparation Template resource previously existed at the request URL and was destroyed using th... | 6 | pass | c281a6aca89e |

## Observations that no sentence of the pinned clauses demands

Implementation choices of the components and gaps of the specification that the run saw; they are neither a pass nor a failure.

- step provision, `the status that the Media AS gives to the retrieval of one template at M3 (the text says only that it is not permitted)`: GET /3gpp-mas-configuration/v1/content-preparation-templates/4ad0d8ce-04b3-41f2-b9d8-a9524af1d573 -> 405
- step update, `what the Media AF sends to the Media AS for a replacement that changes nothing`: []
- step destroy, `what the Media AF answers at M1 to the retrieval of a destroyed template (the text is silent)`: GET /3gpp-maf-provisioning/v1/provisioning-sessions/4a8a4fee-04b3-41f2-b9d8-a9524af1d573/content-preparation-templates/4ad0d8ce-04b3-41f2-b9d8-a9524af1d573 -> 404

## Inconsistencies in the pinned specifications met by this run

The run follows the text of the clause and does not count these against the components.

- `chc-baseurl-required`: TS26510_Maf_Provisioning_ContentHosting.yaml (BaseDistributionConfiguration) lists baseURL as required and not read-only, but clause 5.2.8.2 of TS 26.510 says that the baseURL of a distribution configuration in pull mode shall always be omitted from the creation request.
- `m3-purge-200`: TS26512_Mas_Configuration_ContentHosting.yaml lists only 204 (and errors) for the purge operation, but clause 4.5.4.9 of TS 26.512 says that the Media AS returns 200 (OK) when entries were purged and that the resource body should then indicate the number of entries purged as a positive JSON integer.

## What this test cannot prove here

- The format of a Content Preparation Template is not specified (clause 4.5.3.1 of TS 26.512, clause 8.5.3 of TS 26.510 leaves it to the MIME content type), so what the Media AS does with a template is an implementation choice: a list of text replacements applied to the manifests that it serves at M4d, and a license acquisition URL written where a manifest has the placeholder $LicenseUrl$. The checks of the processing prove that this chain does what its own format says (the expected text is computed from the template in the test, not read from the Media AS); no specification sentence says that a particular manifest has to change in a particular way.
- No packager, encoder, transcoder or DRM server is in the chain: the processing is the one of text, so the generation of segments, the encryption of media and the delivery of keys to a player are not proven. The Origin is the one of the chain (DASH, one video and one audio representation).
- The MIME content types that the Media AF understands are its own choice (clause 5.2.5.2 of TS 26.510): the Media AF of this chain understands the one of the Media AS used here and the one of the encoder configuration of CMMF. The refusal of a type that it does not understand (415) and the other refusals of the operations of clauses 5.2.5.2 and 5.2.5.4 of TS 26.510 (403, 500) are not exercised in this chain.
- The requests that the Media AF never makes in this chain (the creation of a template that exists, the replacement by an identical template, the replacement or destruction of a template that does not exist, the creation of a destroyed identifier) are sent to the Media AS by the test, as the Media AF would; the answers are checked, and so is what they leave behind.
- Clause 4.5.3.4 of TS 26.512 says that the retrieval of one template at M3 is not permitted but not by which status, so the feature records the answer and checks only that the template is not returned.
- Content Preparation Templates of a Content Publishing Configuration (uplink), the encoder configuration media type of CMMF, M10 and the pull of content from another Media AS are outside this feature, as are RTC, eMBMS, data collection and 5MBS delivery.
- The Media AS is reached at the default addresses of the chain by curl: the canonical domain name of the distribution is connected to the Media AS by the client, the DNS service of the 5G System is not in the chain. M1 and M3 run without OAuth 2.0.
