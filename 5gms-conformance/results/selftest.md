# Self-test of the checker for the OpenAPI files

The checker that validates every request and response of M1 and M3 is a part of the test, so it is tested too: a request or response that is right has to pass, and the same one with one thing wrong has to be reported. Written by `run.sh --selftest`; no component is started.

| What | Case | Expected | Reported | Result |
|---|---|---|---|---|
| create a Provisioning Session | right request | no problem | none | pass |
| create a Provisioning Session | a provisioningSessionType that is not a string | a problem | POST /3gpp-maf-provisioning/{apiVersion}/provisioning-sessions (TS26510_Maf_Provisioning_ProvisioningSessions.yaml): request does not confor | reported |
| create a Provisioning Session | a required property missing (externalServiceId) | a problem | POST /3gpp-maf-provisioning/{apiVersion}/provisioning-sessions (TS26510_Maf_Provisioning_ProvisioningSessions.yaml): request does not confor | reported |
| create a Provisioning Session | a body that is not JSON | a problem | POST /3gpp-maf-provisioning/{apiVersion}/provisioning-sessions (TS26510_Maf_Provisioning_ProvisioningSessions.yaml): the request body is not | reported |
| create a Provisioning Session | a media type that the operation does not accept | a problem | POST /3gpp-maf-provisioning/{apiVersion}/provisioning-sessions (TS26510_Maf_Provisioning_ProvisioningSessions.yaml): media type 'text/plain' | reported |
| create a Provisioning Session | a method that the path does not have | a problem | no operation of the pinned OpenAPI files matches DELETE /3gpp-maf-provisioning/v1/provisioning-sessions | reported |
| Provisioning Session in a response | right response | no problem | none | pass |
| Provisioning Session in a response | the identifier of the resource missing from the response | a problem | GET /3gpp-maf-provisioning/{apiVersion}/provisioning-sessions/{provisioningSessionId} (TS26510_Maf_Provisioning_ProvisioningSessions.yaml):  | reported |
| Provisioning Session in a response | a property of the wrong type (appId as a number) | a problem | GET /3gpp-maf-provisioning/{apiVersion}/provisioning-sessions/{provisioningSessionId} (TS26510_Maf_Provisioning_ProvisioningSessions.yaml):  | reported |
| creation response | right response | no problem | none | pass |
| creation response | the Location header that the OpenAPI file requires missing | a problem | POST /3gpp-maf-provisioning/{apiVersion}/provisioning-sessions (TS26510_Maf_Provisioning_ProvisioningSessions.yaml): the response header Loc | reported |
| error response | right response | no problem | none | pass |
| error response | a ProblemDetails whose status is a string | a problem | GET /3gpp-maf-provisioning/{apiVersion}/provisioning-sessions/{provisioningSessionId} (TS26510_Maf_Provisioning_ProvisioningSessions.yaml):  | reported |
| create a Content Hosting Configuration at M1 | right request | no problem | none | pass |
| create a Content Hosting Configuration at M1 | an ingest mode that is not a string | a problem | POST /3gpp-maf-provisioning/{apiVersion}/provisioning-sessions/{provisioningSessionId}/content-hosting-configuration (TS26510_Maf_Provisioni | reported |
| create a Content Hosting Configuration at M1 | an entry point without its content type | a problem | POST /3gpp-maf-provisioning/{apiVersion}/provisioning-sessions/{provisioningSessionId}/content-hosting-configuration (TS26510_Maf_Provisioni | reported |
| create a Content Hosting Configuration at M3 | right request | no problem | none | pass |
| create a Content Hosting Configuration at M3 | the external service identifier missing | a problem | POST /3gpp-mas-configuration/{apiVersion}/content-hosting-configurations/{afResourceId} (TS26512_Mas_Configuration_ContentHosting.yaml): req | reported |
| create a Content Preparation Template at M1 (the OpenAPI file lists the media range of any type) | right request | no problem | none | pass |
| create a Content Preparation Template at M1 (the OpenAPI file lists the media range of any type) | a method that the path does not have | a problem | no operation of the pinned OpenAPI files matches DELETE /3gpp-maf-provisioning/v1/provisioning-sessions/7f0d2c64-0000-4000-8000-000000000001 | reported |
| purge response at M1 | right response | no problem | none | pass |
| purge response at M1 | a count below the minimum (0) | a problem | POST /3gpp-maf-provisioning/{apiVersion}/provisioning-sessions/{provisioningSessionId}/content-hosting-configuration/purge (TS26510_Maf_Prov | reported |
| purge response at M1 | a count that is not an integer | a problem | POST /3gpp-maf-provisioning/{apiVersion}/provisioning-sessions/{provisioningSessionId}/content-hosting-configuration/purge (TS26510_Maf_Prov | reported |

Every wrong case was reported and every right case passed.
