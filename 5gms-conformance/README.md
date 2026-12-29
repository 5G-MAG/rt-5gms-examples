# 5gms-conformance

Feature and standards tests that run **several real components together** and check them against the pinned 3GPP specifications, step by step.

| Feature | What it tests | Steps |
|---|---|---|
| `01-delivery-chain` | A Media Application Provider provisions a service at M1, the Media AF configures the Media AS over M3, the Media AS pulls the content from an Origin (M2) and serves it to a client (M4) | see its results file |
| `02-dynamic-policy` | Dynamic Policy and Background Data Transfer: Policy Templates at M1, Dynamic Policy Instances at M5, through the **real Open5GS PCF** (and its 5G core) with a simulated gNB and UE holding a PDU session; the negative cases (bad requests at M1 and M5, a PCF that refuses, a PCF that is down) | 13 |
| `03a-metrics-consumption` | Consumption Reporting and Metrics Reporting: the configurations at M1, the Service Access Information that carries them, the reports at M5 (accepted, kept, and refused when not provisioned, wrong media type or malformed) | 7 |
| `03b-multiple-application-servers` | Two Media ASs in the `maf.yaml` of one Media AF: the service is hosted on both, both serve M4, the purge total is the sum over the Media ASs (TS 26.512 clause 7.6.4.3), and when one Media AS is down at creation the Media AF answers with the status of the clause and leaves nothing behind | 5 |
| `04-m4d-delivery-features` | The delivery features that the Provider configures at M1 and the Media AF gives the Media AS over M3, observed at M4d with `curl` and at the Origin: caching configurations (first match, noCache and its default, maxAge counted from the ingest, status code filters and the URLs outside them, a distribution whose caching configurations match nothing), request path rewrite, URL signing (token made by the signer of the Provider, expiry, client address), the transport on the default ports with a Server Certificate, and the refusal of configurations that the clauses forbid. Geo-fencing and CMCD are not tested (see the results) | 12 |
| `05-af-transport-security` | The Media AF with TLS 1.3 and its own OAuth 2.0 authorization server switched on: the handshake, HTTP/1.1 and HTTP/2 at M1, M5 and M3d, the token endpoint (client credentials), a request without a token (401), with a token of too small a scope or the wrong method (403), a token that has expired, and the Provider (`m1-client`) provisioning over https with its client credentials | 6 |
| `06-af-http-conventions` | The Media AF as a client sees it at M1, M5 and M3d in HTTP/1.1 and in HTTP/2 (prior knowledge): the same resource and the same validators in both versions, a strong ETag, a Last-Modified date and a max-age on every answer that carries a resource, the standard headers of TS 29.500, the conditional requests (If-None-Match and If-Modified-Since on GET, If-Match on POST, PUT, PATCH and DELETE); the HTTP version that the Media AF uses at M3; the configuration of the Media AS over M3d (Server Certificate, caching rule, URL signature, and a configuration that the Media AS refuses) | 8 |
| `07-bdt-volume-quota` | The quota of a Background Data Transfer window: two Policy Templates with different numbers of UEs and volumes per UE, the numbers read at the SBI of the **real Open5GS PCF**, and Dynamic Policy Instances at M5 admitted until the quota is used and forbidden (403) after that | 3 |
| `08-notification-channel` | The MQTT notification channel with a **real Mosquitto broker** (TLS 1.3, a token as the password): the Media AF connects over TLS with its token, refuses a plain `mqtt://` URL and a broker whose certificate it cannot trust, nominates the broker in the Service Access Information and publishes a change of it as a NotificationMessage with the Payload Format Indicator UTF-8, read by an MQTT 5 client | 4 |
| `09-session-handler-m5` | The client side of M5: the **real Media Session Handler** (the Kotlin library of rt-5gms-media-session-handler, run on the JVM by its own unit test class) against the real Media AF that the Provider has provisioned: Service Access Information retrieval and its conditional re-checks, the media delivery session, consumption reports and QoE metrics reports at the intervals, offset and duration of the configurations, a change, a removal and a new creation of the configuration at M1 while the session runs, the end of the session. A recorder in front of M5 shows what the Media Session Handler sent | 8 |
| `10-network-assistance` | AF-based Network Assistance at M5 through the **real Open5GS PCF**: the Service Access Information that offers it, a Network Assistance Session created, retrieved, updated (PUT and PATCH) and destroyed, the AF application session context that the PCF holds after each, the bit rate recommendation, the delivery boost that is raised and withdrawn, a flow described by a domain name, and the refusals (400, 403, 404, 405, 415, 500); the held UE of the gNB test program records the QoS flow modification | 12 |

Nothing in a chain is a stand-in. The tests start:

| Role | Component | How it is started |
|---|---|---|
| Media Application Provider | `m1-client` of rt-5gms-application-provider (unchanged; a thin wrapper records its HTTP exchanges) | one command per operation |
| Media AF | `open5gs-mafd` of rt-5gms-application-function (a built tree) | daemon, own configuration copy |
| Media AS (one, or two in feature 3b) | `rt_5gms_as` of rt-5gms-application-server with OpenResty | daemon, own work directory |
| Origin | `rt-media-origin` (Node.js, media made by `ffmpeg` at run time) | daemon, VOD channel |
| Client at M4 | `curl` (and `openssl s_client` for TLS) | per request |
| Client at M5 | `curl` with requests built from the pinned OpenAPI files (features 2 and 3a) | per request |
| Client at M5 (feature 9 only) | the **Media Session Handler** of rt-5gms-media-session-handler (its controllers and the incoming message handler, with their own OkHttp and Retrofit clients), run on the JVM by Gradle as the unit test class `AfM5ConformanceTest` (inert unless `FIVEGMAG_AF_M5_URL` is set); a passive recorder (`lib/httptap.py`) in front of the M5 address of the Media AF | one Gradle run per feature run, about 2 minutes of build and 1 minute of scenario on an idle machine |
| 5G core (features 2 and 10) | NRF, SCP, UDR, UDM, AUSF, NSSF, BSF, **PCF**, SMF, UPF, AMF of Open5GS (the built tree of the Media AF, which also holds the daemons), MongoDB, and the `hold` test program of Open5GS (a gNB and a UE with one PDU session) | daemons, own configuration copy; ready in about 6 seconds |
| MQTT broker (feature 8 only) | Eclipse Mosquitto 2.0 (a package that was unpacked without root rights, `MOSQUITTO_ROOT`), started by the test with a TLS 1.3 listener and a password file; three of them, a trusted one and two whose certificate the Media AF cannot trust | daemons, own configuration copy |
| Client of the notification channel (feature 8 only) | paho-mqtt (MQTT 5, `MQTT_PYDEPS`), in the role of the Media Session Handler: it is a test tool and not a component under test; it reads each PUBLISH with its properties | in the process of the test |

Everything runs without Docker inside one private user and network namespace (`unshare -Urn`), so the loopback addresses and ports cannot clash with anything else on the machine and nothing is left behind. Every process is started under `nice` and stopped by its pid at the end of the run.

## Run it

```
5gms-conformance/run.sh                                      # all steps of feature 1 (the default)
5gms-conformance/run.sh --feature features/02-dynamic-policy # all steps of another feature
5gms-conformance/run.sh --all                                # every feature in turn, each in a namespace of its own
5gms-conformance/run.sh --only m4-delivery                   # one step, after the steps that it requires
5gms-conformance/run.sh --keep-work                          # keep the scratch directory, with the logs of every component
5gms-conformance/run.sh --mutations                          # make a component wrong on purpose, one way after the other, and show that a test fails (the mutations of the feature)
5gms-conformance/run.sh --feature features/03b-multiple-application-servers --mutations multi-as-never-caches   # one of them
5gms-conformance/run.sh --feature features/09-session-handler-m5   # the real Media Session Handler against the real Media AF (needs MSH_DIR and ANDROID_HOME, see below)
5gms-conformance/run.sh --feature features/09-session-handler-m5 --mutations   # the mutations of feature 9: each one compiles a changed copy of the Media Session Handler
5gms-conformance/run.sh --selftest                           # the checker of the OpenAPI files rejects wrong bodies (no component is started)
```

Exit status: 0 when every step passed, 1 when a step failed, 2 when the environment is incomplete (the missing items are listed).
A feature takes under a minute on an idle machine (the duration of the last run is in the header of each results file); `--all` takes a few minutes. The time limit is `E2E_TIMEOUT` seconds (default 900).

Results are written to `results/<feature>.md` (the table) and `results/<feature>.json`; the mutation checks of all features to `results/mutations.md` (one table, a column for the feature) and `results/mutations/`, the self-test to `results/selftest.md`; the logs of the components and the exchanges of the run are copied to `results/logs-<feature>/` (not committed).

## Where the other repositories and tools are

Every path comes from the environment. Defaults assume that the repositories sit next to this one (the parent of the checkout of rt-5gms-examples). `E2E_ENV` may name a shell file that sets them.

| Variable | Default | What |
|---|---|---|
| `REPOS` | parent of the examples checkout | directory with the other repositories |
| `AF_BUILD` | `$REPOS/rt-5gms-application-function/build` | built tree of the Media AF (`src/mediaaf/open5gs-mafd`, `tools/self-signed-certmgr`); for feature 2 also the Open5GS daemons (`src/*/open5gs-*d`) and `tests/hold/hold` of the same build, and the `vonr.yaml` of the Open5GS tests |
| `AF_COMMIT` | read from the git checkout above `AF_BUILD` | the commit of the Media AF, for the header of the results, when `AF_BUILD` is a copy of a build and not a git checkout |
| `MONGOD` | `mongod` on the PATH | MongoDB for the core of feature 2 (a private data directory in the scratch directory) |
| `AF_LD_LIBRARY_PATH` | empty | extra directories for the shared libraries of the Media AF (those under `AF_BUILD` are found by the tests) |
| `AS_DIR` | `$REPOS/rt-5gms-application-server` | the Media AS sources |
| `PROVIDER_DIR` | `$REPOS/rt-5gms-application-provider/python` | the Provider (`src/rt_m1_apps`) |
| `ORIGIN_DIR` | `$REPOS/rt-media-origin` | the Origin |
| `ORIGIN_NODE_MODULES` | `$ORIGIN_DIR/node_modules`, else installed from its `package-lock.json` into the scratch directory | Node.js dependencies of the Origin |
| `OPENRESTY` | the prefix of `openresty` on the PATH | OpenResty (needs `nginx/sbin/nginx`) |
| `ASVENV` | `python3` | virtual environment whose Python has the packages of the Media AS and of the Provider |
| `E2E_PYDEPS` | installed into the scratch directory when `jsonschema`, `referencing` or `yaml` are missing | directory with those packages |
| `SPEC_DIR` | `~/.local/share/standards/3gpp/Rel-19` | cache of the specifications (`3gpp-fetch`); the versions are pinned in `requirements/specifications.txt` |
| `AUDIT_DIR` | `~/Standards2Deployments/baseline/5gmag/.audit` | requirement packets and verdicts, read only, for the row table; without it the rows are listed by id only |
| `MOSQUITTO_ROOT` | empty (`mosquitto` and `mosquitto_passwd` on the PATH) | directory with an unpacked mosquitto package (`usr/sbin/mosquitto`, `usr/bin/mosquitto_passwd`, `usr/lib/x86_64-linux-gnu`); only feature 8 uses it. `apt-get download mosquitto libmosquitto1 libwebsockets19 libdlt2` and `dpkg -x` unpack the packages without root rights |
| `MQTT_PYDEPS` | `paho` importable | directory made with `pip install --target <dir> paho-mqtt` (feature 8) |
| `E2E_WORK` | a new directory under `$TMPDIR` | scratch directory (removed after the run unless given or `--keep-work`) |
| `E2E_NICE` | 5 | niceness of the whole run |
| `E2E_WAIT_FACTOR` | 1 | factor on every wait for a component (Origin, Media AS, Media AF, MongoDB, 5G core) to listen; set 4 on a machine under a heavy load, where a startup that is slow would otherwise end a run (or a mutation check) with a step error |
| `E2E_M1_TIMEOUT` | not set | timeout in seconds of the HTTP client of the Provider command line (httpx applies 5 s when nothing is set); on a machine at a load average of 40 or more the Media AF needs longer than that to reserve a Server Certificate and the command ends with exit status 2 before the first check. Nothing else in a request or a response changes |

The Media AF of feature 8 has to be built with the meson option `mqtt` (libmosquitto): a Media AF without it exits at start when `maf.notificationChannel` is configured. The tests of this repository ran with a copy of the daemons in which `open5gs-mafd` was relinked with `-lmosquitto` and `mqtt-notify.c` compiled with `-DMEDIAAF_HAVE_MQTT` (the only file that depends on the option); the daemon was not otherwise changed.
| `MSH_DIR` | `$REPOS/rt-5gms-media-session-handler` | feature 9: the checkout of the Media Session Handler that has the test class `AfM5ConformanceTest` (library/src/test/.../conformance) |
| `ANDROID_HOME` (or `ANDROID_SDK_ROOT`) | none | feature 9: the Android SDK that the Gradle build of the Media Session Handler needs |
| `MSH_GRADLE_ARGS` | empty | feature 9: further Gradle arguments, for example `--offline -Dmaven.repo.local=...` for a machine without network |
| `MSH_GRADLE_LOCK` | empty | feature 9: a lock file; the Gradle run is wrapped in `flock -w 7200 <file>` so that machines that share one Gradle cache run one build at a time |
| `MSH_GRADLE_LOCK_WAIT` | 7200 | feature 9: seconds that the Gradle run waits for the lock file (`flock -w`); raise it, together with `E2E_JVM_START_TIMEOUT` and `E2E_TIMEOUT`, on a machine where many builds queue for the lock |
| `E2E_JVM_START_TIMEOUT`, `E2E_JVM_END_TIMEOUT` | 1500, 600 | feature 9: seconds to wait for the test class to reach its first point (build and the lock included) and for it to end |

Also on the PATH: `ffmpeg`, `node`, `npm` (only to install the Origin dependencies), `curl`, `openssl`, `unshare`. Feature 2 needs the 5G core pieces above; `run.sh` lists what is missing and exits with 2.

Diagnostic switch: `E2E_NO_TAP=1` lets the Media AF talk to the Media AS directly, without the recorder (the checks that read the M3 traffic then fail); it shows that a behaviour seen in a run is not caused by the recorder.

## How a step is written

A step follows the clauses of the pinned specifications (`requirements/specifications.txt`) in order. Each **check** in a step is one observable outcome that a sentence of a clause demands. Every request and response that crosses M1 or M3 is validated against the OpenAPI files of the pinned versions (`lib/openapi_check.py`); the Provider is the unchanged command line, the Media AF to Media AS traffic is read from a passive recorder in front of the M3 port of the Media AS (`lib/m3tap.py`).

Features 2 and 3a also validate the exchanges at M5 and at the management interface, and read the 5G core: the Policy Authorization and Background Data Transfer policies that the Media AF creates are read at the SBI of the real PCF (TS 29.514, TS 29.554), so that "the Media AF asked the PCF" is observed at the PCF and not assumed. Feature 3b reads the M3 traffic of each Media AS through its own recorder.

`features/<feature>/rows.json` maps the key of each check to the identifiers of the audit rows that the check proves (the requirement packets of the audit are read only). **A row is proven only when every check that names it passed in this run.** The results table is written by the program from what ran; nothing in it is typed in.

A failing step is never weakened to make it pass. A defect of a component is written down with the clause and the evidence and the step stays failing in the table. A difference between an OpenAPI file and the text of its own clause in the pinned versions is not held against the components; it is listed in the results under "Inconsistencies in the pinned specifications" (`KNOWN_SPEC_ISSUES` in `lib/observe.py`, each with a pattern, so that nothing else is let through).

## Choices made where the specifications are silent

These are decisions of the tests, not requirements. Each is also marked in the results of the feature that uses it.

- **Where a Media AF keeps a report (feature 3a).** No clause names the storage of an accepted Consumption or Metrics Report. The Media AF of rt-5gms-application-function writes each accepted report as a file below `maf.dataCollectionDir/<provisioning session>/consumption_reports` or `metrics_reports`, and the test reads that directory. The tests use `dataCollectionDir` as given in the configuration copy; another Media AF would need another way to look (see `World` in `lib/observe.py`).
- **Success status of a report at M5.** The clauses of TS 26.510 for the reporting operations let the Media AF answer 200 with an empty body; the OpenAPI files list 202 and 204. The tests follow the clauses and list the difference under the specification inconsistencies.
- **Refused reports.** TS 26.510 clause 7.1.6 defers to TS 29.501 clause 4.8.1 and TS 29.500 clause 5.2.7.2. The tests expect 403 when the Provisioning Session has no such reporting provisioned, 415 for a wrong media type and 400 for a malformed body. 400 rests on "should" in TS 29.500 together with the 400 of the OpenAPI file, so a Media AF that answers another 4xx for a malformed body is reported, but the check names the basis.
- **Metrics reports (feature 3a).** The positive case uses the JSON CMCD scheme. The XML scheme (3GPP QM10) is used only as a malformed body.
- **Policy Template validation by the operator (feature 2).** The specification names the operator and the state machine of a Policy Template, not the interface. The tests run the Media AF with `policyTemplateValidation: operator` and drive the validation through the management interface `5gmag-rt-management` of this Media AF.
- **Background Data Transfer window (feature 2).** The Open5GS PCF takes its transfer policies from its configuration (a daily window). The tests write one window that contains the one occurrence of the Policy Template (and no other time), so that a window outside it is a time for which the PCF has no acceptable policy. The Provisioning Session carries an `aspId`, because the Media AF needs it for the Background Data Transfer request.
- **bdtPolData.** Three audit rows (a0cc3b2f0dcc, c674b2a37f5d, 2b77a73d086f, the properties of the bdtPolData object in the create request to the PCF) carry the audit verdict inconsistent, and the Media AF does not send bdtPolData in a create. They are not claimed. The check `b.pcf.offer` reads the transfer policy that the PCF offers, and does not name them.
- **Two Media ASs (feature 3b).** The nginx of the Media AS listens on every address, so the second Media AS gets its own M4 ports (8081 and 8444); the M3 port is the same, as the Media ASs are bound per loopback address (127.0.0.50 and 127.0.0.53, with a recorder in front of each at 127.0.0.52 and 127.0.0.54). The service is checked on every Media AS, not on the first one only.
- **Default ports (feature 4).** TS 26.512 clause 6.0.2.2 puts the M4 service locations on the default ports of HTTP and HTTPS. The tests run in a private namespace in which the privileged port limit is lowered (`/proc/sys/net/ipv4/ip_unprivileged_port_start` is set to 0 inside the namespace only), so that the Media AS binds 80 and 443 and the service location base URLs carry no port.
- **What the Origin says about caching (feature 4).** A URL that no caching configuration matches gets "the caching directives that were received from the upstream ingest source". The checks `c.up.nocache` and `c.up.cached` therefore depend on what the Origin of rt-media-origin sends: a manifest with `no-cache` and a segment with `public, max-age=31536000, immutable`. A different Origin needs different expectations; the checks read the Cache-Control of the Origin before they judge.
- **Time-to-live signalled by the Media AS (feature 4).** The clause lets the Media AS signal the maxAge with Expires, max-age or s-maxage ("may"). The tests accept any of the three and read the value. Table 8.8.3.1-1 of TS 26.510 says that the time-to-live "shall be calculated relative to the time it was ingested", so the step `caching-ttl` reads the value in an answer from the cache at 0.6 times the maxAge (maxAge 8 s, probes at the ingest, at 0.6 and at 1.2 times the maxAge, wide margins because the machine is loaded) and requires it to be lower than the value at the ingest by about the time that has passed. An implementation that signals the full maxAge in every answer would fail that check; this is the reading of the test, and the clause does not say how the signalled value is to be derived. A second probe that came more than 1 s late is repeated with another segment.
- **HTTP version and TLS at M4 (feature 4).** HTTP/1.1 is required; HTTP/2 and HTTP/3 are "may". The test offers HTTP/2 and records the version that the Media AS chose (an observation, not a check). HTTP/3 is not tested. The TLS reference of clause 6.2.1.2 of TS 26.512 is void in the pinned version, so no TLS version is demanded at M4; the version negotiated is recorded as an observation.
- **Rows with a push branch (feature 4).** Rows whose text has a push-based half (requestPathPattern and mappedPath of table 8.8.3.1-1, certificateId, the HTTP/1.1 endpoints at M2, M4 and M10) are exercised in pull mode only, because the push ingest belongs to uplink content publishing, which is not part of this work. They are not named in `rows.json`, so the results do not claim them.
- **Caching directives outside a status code filter, and URLs that no caching configuration matches (feature 4).** The clause says to which origin status codes the directives of a rule with `statusCodeFilters` apply, and, for a URL that no rule matches, that the directives of the upstream ingest source apply; it does not say what applies to a status code outside the filter. The steps `caching-filter` and `caching-nomatch` use separate distribution configurations, so that one rule is the only one in play. A check that names the audit rows asks only what a sentence demands: the rule of the filter is not applied to an answer outside it (a segment is not marked not to be cached, the maxAge of the rule is not signalled for a manifest) and, for a URL without a match, the Origin directive decides what is kept (the manifest that the Origin marks no-cache is asked for again; the segment that the Origin marks cacheable is asked for once). The two checks that go one step further for an answer outside the filter (`cf.200.seg.kept`, `cf.200.mpd.origin`) apply the rule for a URL without a match by analogy; they are a choice of the tests and name no row. The tests do not compare the Cache-Control that the Media AS sends with the one of the Origin: by default the origin header fields are assumed not to be forwarded (clause 7.6.4.2 of TS 26.512, originCacheHeaders).
- **The token of a signed URL (feature 4).** Every URL that is meant to be valid in the step `signing` is made by the Provider: the tests load `MediaURLSignature` of the Provider that the run uses (`PROVIDER_DIR`, or the scratch copy of a mutation check) through `lib/provider_signer.py` and call its `token` and `query`; no code of the Provider is copied here. The token is also calculated again in the test from the clause (`u.signer.formula`), so that a Provider and a Media AS that agree with each other and not with the clause cannot pass. Two refusal cases are written by hand because the signer of the Provider refuses to make them: a token for an expiry that is not a number of seconds (`soon`), and the corruption of a URL after it was signed.
- **Per-distribution URL signatures (feature 4).** Step 5 asks the Media AS for the rule of the clause, that each distribution configuration enforces its own signature. It failed against the Media AS before the fix of the shared access rules of sibling distributions (the rules were kept per worker under the session and the path prefix that the siblings share) and it passes against the Media AS with the fix; when it fails, the defect is written into the results with the clauses and the evidence.
- **How the authorization of the Media AF is switched on (feature 5).** The Media AF is started from a copy of its `maf.yaml` with a `tls` section (`key`, `pem`) under its M1, M5 and M3d (`m3`) addresses, with a certificate that a test authority made at run time (`lib/tls_fixture.py`) issued for those three addresses, and with the section `maf.authorization`: `tokenLifetime: 8` (seconds, short so that an expiry can be waited for), `enforce: [m1, m5, m3d]` and three clients, `provider` (every scope), `reader` (`provisioning-session_retrieve` only) and `player` (`service-access-information_retrieve` only). The Provider gets its credentials from `RT_M1_OAUTH_CLIENT_ID` and `RT_M1_OAUTH_CLIENT_SECRET` and the authority from `RT_M1_TLS_CA_BUNDLE`; nothing in the Provider is changed. Without that section the Media AF accepts every request, which is what features 1 to 4 run.
- **Token endpoint and bearer token (feature 5).** Clauses 7.4.2 and 7.4.3 of TS 26.510 name RFC 6749 and the client credentials grant; the OpenAPI files give the token URL only as a placeholder. The path `/oauth2/token` below the scheme and authority of the endpoint, the HTTP Basic client authentication, the Bearer scheme for the access token (RFC 6750), and the answers 401 with a `WWW-Authenticate` challenge, 403 with `error="insufficient_scope"` and 400 with the error codes of RFC 6749 clause 5.2 are what the Media AF and the Provider share; the clauses name none of them, so the checks name RFC 6749 and RFC 6750 as their basis.
- **Scope names (feature 5).** The scope of an operation is the one that the OpenAPI definitions of the Media AF name (for example `provisioning-session_create`). The clause demands that the Media AF decides "in terms of at least the targeted resource and HTTP method"; the scope names are not in the clause.
- **The clients of M5 and M3d (feature 5).** curl asks for the token and presents it in the role of the Media Session Handler (M5) and of the Media AS (M3d). The Media AS of this build can obtain a token at the Media AF, but the chain does not configure it to, so the tests show that the Media AF plays the authorization server and the resource server at those addresses, not that the Media AS obtains a token.
- **HTTP/2 at M1, M5 and M3d (feature 6).** Clause 7.1.1 of TS 26.510 demands HTTP/1.1 and HTTP/2 and the starting mechanisms of RFC 9113 clause 3. The tests run the Media AF with cleartext HTTP, where the mechanism is the prior knowledge of clause 3.3 (`curl --http2-prior-knowledge`); the starting mechanism for https (ALPN, clause 3.2) is run in feature 5. The Upgrade of RFC 7540 is not part of RFC 9113 and is not tested; `curl --http2` against a cleartext port is answered with HTTP/1.1.
- **Which resources feature 6 asks (conditional requests).** "All API endpoints on the Media AF that expose the HTTP GET method" is a statement about every endpoint; the tests ask the resources that the Provider has provisioned: five at M1 (Provisioning Session and the collection, Content Hosting Configuration, Server Certificate, Consumption Reporting Configuration), the Service Access Information at M5 and at M3d, in both versions. If-Match is tried on PUT and PATCH of the Consumption Reporting Configuration, on POST at the collection of Provisioning Sessions and on DELETE of the Consumption Reporting Configuration. The rows are claimed for those endpoints.
- **Validators of an error answer (feature 6).** Clause 7.1.1 says "All responses from the Media AF that carry a message body", clause 7.1.4.2 says "a resource message body". The tests demand a strong ETag and a Last-Modified date on a 404 and a 405 ProblemDetails answer (the weaker sentence) and the max-age on the answers that carry a resource; the Cache-Control of an error answer is written as an observation.
- **The FQDN in the Server header (feature 6).** The product string of the Media AF is `5GMSAF-{FQDN}/{complianceInformation}`; the tests address the Media AF by IP address (no DNS name exists in the namespace), so the form is checked and the FQDN is not. The row that names the FQDN (5dfa330b897d) is not claimed.
- **HTTP version at M3 (feature 6).** The recorder in front of the M3 port reads the first bytes of each connection of the Media AF: the connection preface of RFC 9113 clause 3.4 is HTTP/2 with prior knowledge, a request line is HTTP/1.1. The Media AS answers curl in both versions (an observation, the clause says nothing on what the Media AS exposes).
- **The quota of a window (feature 7).** The Service Level Agreement names a quota for the maximum aggregate volume of a Background Data Transfer window. The Policy Template carries numberOfUes and estimatedDataVolumePerUe, whose product the clause calls an estimate of the maximum volume of a window. The tests read the two numbers at the real PCF and show that the Media AF admits instances up to numberOfUes and then answers 403 (clause 5.3.3.2: "the quota for Background Data Transfers has been exceeded"). The Media AF does not compare the volume that a client estimates with estimatedDataVolumePerUe; the observation records what it did. What the user plane counts is not in the chain.
- **The tokens of the broker (feature 8).** The broker of this install has no JWT plugin: each client has a user name and its token as the password (the token is a JSON Web Token in form, HS256, and the broker does not verify it as one). A client without a token and a client with a wrong token are refused (CONNACK 135), which shows token-based authentication, not that the broker checks a JWT signature or expiry.
- **Trusted broker (feature 8).** The Media AF is given the certificate of one authority (`caFile`). A Media AF that is configured with a broker whose certificate is from another authority, or is for another name, must not start a session. The test reads the broker's own log: the TCP connection of the Media AF is seen and no MQTT client is accepted.
- **lastModified of a notification (feature 8).** The property is a DateTime (RFC 3339) and the Last-Modified header an HTTP-date; "the same value" is read as the same instant.
- **The client of feature 9 plays the application and the Media Stream Handler.** The Media Session Handler has no other peer on the JVM. The test class registers a client, names the Media AF at M5, creates the media delivery session as `createMediaDeliverySession()` does, reports the playback states, and answers each request of the Media Session Handler for a consumption report or for QoE metrics with a report that it makes up (one reporting unit; a minimal well-formed `ReceptionReport` of the 3GPP DASH scheme). The Android classes (`Bundle`, `Message`, `Messenger`) are the stubs of a unit test. What the Media Player measures, what it puts into a report and the behaviour of an application are therefore not proven; the Media Session Handler's own behaviour (what it asks, when, what it submits and where, what it holds and tells the application) is.
- **Negative offset and duration are sent raw (feature 9).** The Provider (`m1-client`) validates a Metrics Reporting Configuration before it sends it and ends with a `ValueError` when `reportingStartOffset` or `reportingDuration` is negative (table 8.11.3-1: "The value shall not be negative"), so the two requests that show that the Media AF refuses them too are built by the test (`world.m1_raw`, as the other features do for their negative cases). The Metrics Reporting Configurations that a Media AF holds cannot be listed at M1 (the collection answers 405), so what is left behind is read from the Service Access Information.
- **The JSON merge of a consumption report is the test class's (feature 9).** The Media Session Handler adds the media delivery session identifier to the report of the Media Player with `JSONObject(report).put("sessionId", identifier).toString()`; the Android JSON classes do nothing in a unit test, so the test class stands in for those two calls with the JSON of Gson and records the identifier that the Media Session Handler passes. The identifier in a submitted report is the one that the Media Session Handler chose; the body around it is the test class's merge.
- **The Media AF alone in the chain of feature 9.** No Media AS and no Origin: the Media Entry Point is the MPD URL that the application gives, and the manifest is never fetched. The Media AF runs with `m5ServiceAccessInformation: 2` (the max-age of the Service Access Information, 2 s, so that the Media Session Handler checks for an update within seconds) and `dataCollectionDir` (where it keeps the reports, as in feature 3a).
- **The recorder in front of M5 and the Host field (feature 9).** The Media AF builds the server addresses of the Service Access Information from the Host field of the request that it answers. The Media Session Handler is given `127.0.0.55`; the recorder passes the bytes on unchanged except that it presents `127.0.0.56` as the Host, so the Media AF lists `127.0.0.56`, where a second listener of the recorder waits. A Media Session Handler that submits its reports to the address that the Service Access Information lists reaches the second listener; one that keeps to the address that it was given reaches the first. The result of a run shows which one each request reached. The recorder is the only change to the traffic, and only to that field.
- **Plain HTTP at M5 in feature 9.** The Media Session Handler runs without an access token and without TLS; features 5 and 3a cover those at the Media AF. The Media Session Handler with OAuth 2.0 access tokens is not exercised.
- **Time bounds in feature 9.** The intervals are 2 s (consumption and metrics), 4 s after the update, the offset 3 s and the duration 6 s; the Media Stream Handler takes 0.4 s to answer a request for a report; the checks allow a timer to be late by 1.5 s (a machine under load) and never early. The check `c.reset` separates a timer that restarts when the report arrives from one that runs on: the answer time (0.4 s) is longer than the lateness that a restart can hide.
- **A report in flight when the configuration is destroyed (feature 9).** The test class announces the point `remove` when the player has handed over the third report after the update, while the Media Session Handler may still be sending it, and the Provider then destroys the configuration at M1. A report that reaches the Media AF in that moment, or later and before the Media Session Handler has found the removal (its next check of the Service Access Information, at most max-age 2 s), is a legal race, not a defect. The checks judge such a report apart (`c.post.flight`): 200 with an empty body if it came first, otherwise 403 with a problem details body and not kept, as clause 5.3.6.2 of TS 26.510 requires when consumption reporting is not provisioned. The race does not occur in every run, and the Media AF's 403 in the other case is then a result in itself.
- **One run per checkout of the Media Session Handler (feature 9).** The test result file of Gradle and the check that no Gradle process is left behind (step `end`) are per checkout: the check finds every Gradle process whose command line names `MSH_DIR`. Two runs at the same time against one checkout therefore disturb each other (the second run's build is reported as a leftover of the first). The mutation checks of the Media Session Handler build a scratch copy and are not affected; the mutation of the Media AF uses the checkout.
- **The JVM in the namespace.** `run.sh` makes a user and network namespace in which the user is root; Gradle there looks for `/root/.gradle`. The Gradle run is therefore started in a nested user namespace that maps back to the ordinary user (`unshare -U --map-user=<uid>`), still in the network namespace of the run.
- **Network Assistance offered, and the boost (feature 10).** The Media AF is started with `offerNetworkAssistance: true` and the section `networkAssistance.deliveryBoost` (`minDlBitRate: 1 Mbps`, `boostPeriod: 20`). The clauses leave the duration and the network QoS of a delivery boost to the Media Delivery System (clause 11.4.1.2 of TS 26.510, NOTE); the test checks that the PCF is asked for a higher maximum bit rate than the session had and not more than the Policy Template authorises, that the recommendation follows, and that the boost ends after the period that this Media AF is configured with. The value of the period is the one of the configuration, not of a clause.
- **The UE of a flow described by a domain name (feature 10).** No clause says where the UE of such a flow comes from. The Media AF takes it from the header that `maf.ueAddressHeader` names (a trusted proxy fills it); the test sends `X-Forwarded-For` and records, as an observation, what the Media AF answers without it.
- **Policy Template state at M5 (feature 10).** Clause 5.3.4.2 names a forbidden template (the UE not permitted in the charging specification) but does not say that a template must be READY. The answer to a session that cites a PENDING template is an observation, not a check.
- **Bit rate recommendation (feature 10).** No clause says how the Media AF derives the value of a recommendation. The test checks what the clause bounds: the properties that shall and shall not be there, minimum not above maximum, the maximum not above the requested maximum and the template limit, and the effect of a boost and of an update.
- **Throughput of the 5G System (feature 10).** The Open5GS PCF and the simulated gNB do not report a QoS change in the run, so the recommendation that follows a report of the 5G System (clause 5.9.2 of TS 26.501) is not tested.
- **Time to answer.** No clause names a time. A slow answer (for example 10 seconds after the PCF went away) is written in the results as an observation and does not fail a check.

## Known differences between an OpenAPI file and its own clause

The OpenAPI files validate every body. Where an OpenAPI file of the pinned version contradicts the text of its clause, the tests follow the clause and the difference is listed in the results under "Inconsistencies in the pinned specifications" (`KNOWN_SPEC_ISSUES` in `lib/observe.py`). Each entry has a pattern, so that nothing else is let through:

| Key | File and clause |
|---|---|
| `chc-baseurl-required` | TS26510_Maf_Provisioning_ContentHosting.yaml requires `baseURL`; clause 5.2.8.2 says it is omitted in pull mode |
| `m3-purge-200` | TS26512_Mas_Configuration_ContentHosting.yaml has no 200 for purge; clause 4.5.4.9 says 200 |
| `cert-put-405` | TS26510_Maf_Provisioning_ServerCertificates.yaml has no 405 for PUT; clause 5.2.4.6 says 405 |
| `bdt-windows-object` | TS26510_Maf_Provisioning_PolicyTemplates.yaml (BdtPolicySchedule) types `windows` as one object, and names other bit rate limits; clause 8.7.3.2 says an array |
| `sai-urlfilters-required` | the Service Access Information file requires `urlFilters`; table 9.2.3.1-1 says 0..1 |
| `endpoint-address-portnumber` | TS26510_CommonData.yaml (EndpointAddress) requires `portNumber`, which it does not define; table 7.3.3.11-1 has `portNumbers` |
| `consumption-duration-minimum` | the Consumption Reporting file excludes 0 for `duration`; table 9.6.3.2-1 says not negative, and 0 for under one second |
| `metrics-session-provisioing` | the Metrics Reporting file spells `provisioioningSessionId`; table 9.5.3.2-2 has `provisioningSessionId` |
| `m5-report-status` | 200 with no body at M5; the files list 202 and 204 (registered by feature 3a when it is seen) |
| `na-bitrate-desired-required` | the common data file requires `minimumDesiredBitRate` in `UnidirectionalBitRateSpecification`; table 7.3.3.5-1 says 0..1, and clause 5.3.4.4 says it shall not be in a bit rate recommendation (registered by feature 10) |
| `na-boost-path` | the Network Assistance file and table 9.1-1 name the sub-resource `boost`; table 9.4.2-1 names `boost-request` (feature 10 sends to `boost-request` and validates against the file with `boost`) |
| `na-recommendation-maximumbitrate` | clause 5.3.4.4 names `maximumBitRate` in `downlinkBitRates`; the type has `maximumRequestedBitRate` (feature 10 reads `maximumRequestedBitRate`; the row that names `maximumBitRate` is not claimed) |

The audit verdict of one row of feature 3b (`e0b523a6cd77`, removal after a partial failure) says not applicable; it dates from before the multi Media AS code of the Media AF. The tests prove the row, and `.audit/` is not edited from here.

## Mutation checks

A test that cannot fail proves nothing. `run.sh --mutations` makes one component wrong on purpose, runs the feature, and requires that a check fails; the check that failed is written to `results/mutations.md`. A mutation never touches a repository: the Provider, the Media AS and the Media Session Handler are changed in a copy in the scratch directory (a Media Session Handler mutation compiles the copy and runs its test class, so it costs a Gradle build), the Media AF and the PCF by their configuration (`maf.yaml`, the Open5GS PCF configuration). The mutations are in `lib/mutations.py` and, for feature 9, `lib/mutations_msh.py`:

| Feature | Mutation | What is made wrong |
|---|---|---|
| 1 | `provider-purge-key`, `as-purge-keeps-entries`, `as-never-caches`, `as-destroyed-is-404`, `af-canonical-name-from-host` | see `lib/mutations.py` and `results/mutations.md` |
| 2 | `af-validates-without-operator` | the Media AF validates a new Policy Template by itself (`policyTemplateValidation: automatic` in a copy of `maf.yaml`) |
| 2 | `af-without-core-integration` | the Media AF does not talk to the core (`open5gsIntegration: false` in a copy of `maf.yaml`) |
| 2 | `pcf-window-elsewhere` | the transfer window of the PCF is twelve hours away from the window of the template (the PCF configuration of the run) |
| 2 | `provider-asp-key` | the Provider sends the ASP identifier under another property name (copy of the Provider) |
| 3a | `af-cannot-keep-reports` | `dataCollectionDir` points to a directory that cannot be created (copy of `maf.yaml`) |
| 3a | `provider-percentage-key` | the Provider sends the sample percentage under another property name (copy of the Provider) |
| 3a | `provider-metrics-update-post` | the Provider updates a Metrics Reporting Configuration with POST instead of PUT (copy of the Provider) |
| 3b | `multi-af-one-application-server` | the second Application Server entry is removed from a copy of `maf.yaml` |
| 3b | `multi-as-purge-keeps-entries` | each Media AS counts the matching entries on purge and does not delete the cache files (copy of the Media AS) |
| 3b | `multi-as-never-caches` | the caching time-to-live is 0 s in the OpenResty configuration of each Media AS (copy of the Media AS) |
| 3b | `multi-provider-purge-key` | the purge command sends the key `regex` instead of `pattern` (copy of the Provider) |
| 4 | `m4d-as-never-caches` | the time-to-live of the caching configuration is 0 s in the OpenResty configuration (copy of the Media AS) |
| 4 | `m4d-as-ignores-no-cache` | a caching configuration with noCache true is treated as one without it (copy of the Media AS, one condition replaced by False) |
| 4 | `m4d-as-last-caching-rule-applies` | the caching configurations are tried from the last to the first (copy of the Media AS) |
| 4 | `m4d-as-last-rewrite-rule-applies` | the path rewrite rules are applied from the last to the first (copy of the Media AS) |
| 4 | `m4d-as-signature-ignores-expiry` | a signed URL whose expiry has passed is no longer refused (copy of the Media AS, Lua file) |
| 4 | `m4d-as-signature-leaves-out-address` | the client address is left out of the token calculation although useIPAddress is true (copy of the Media AS, Lua file) |
| 4 | `m4d-as-default-no-cache-true` | a caching configuration that leaves out noCache is read as noCache true (copy of the Media AS, one expression changed) |
| 4 | `m4d-as-ignores-status-filter` | the statusCodeFilters are dropped when a caching rule is stored, so its directives apply to every origin status code (copy of the Media AS) |
| 4 | `m4d-as-ttl-from-last-access` | the time-to-live that the Media AS signals restarts at every answer from the cache (copy of the Media AS, Lua file) |
| 4 | `m4d-as-cache-outlives-max-age` | the cache keeps a resource for twice its maxAge, which looks the same at the probes as a period that runs from the last access (copy of the Media AS; nginx cannot restart the validity of an entry on a hit, so the period is made longer instead) |
| 4 | `m4d-as-unmatched-url-gets-last-rule` | a URL that no caching configuration matches gets the directives of the last one (copy of the Media AS) |
| 4 | `m4d-provider-signature-without-passphrase-name` | the signer of the Provider leaves the parameter name of the passphrase out of the token (copy of the Provider) |
| 5 | `af-m5-not-enforced` | the Media AF checks the access token at M1 only (`enforce: [m1]` in a copy of `maf.yaml`) |
| 5 | `af-m1-not-enforced` | the Media AF checks the access token at M5 and M3d only (`enforce: [m5, m3d]`) |
| 5 | `af-token-lifetime-long` | the access tokens live 3600 s instead of 8 s (`tokenLifetime` in a copy of `maf.yaml`) |
| 5 | `af-reader-all-scopes` | the client that has only the retrieve scope is given every scope (a copy of `maf.yaml`) |
| 5 | `af-without-tls-at-m1` | the `tls` section of the M1 address is removed from a copy of `maf.yaml` |
| 6 | `http-no-etag` | the Media AF puts no ETag header into any response (a preloaded library replaces `ogs_hash_set_debug`, which stores a header; `lib/shim.py`) |
| 6 | `http-no-cache-control` | the Media AF puts no Cache-Control header into any response (the same library) |
| 6 | `http-ignore-conditionals` | the lookup of a request header by name never finds If-None-Match, If-Modified-Since or If-Match (a preloaded `strcasecmp`) |
| 6 | `conventions-as-never-caches` | the caching time-to-live is 0 s in the OpenResty configuration (copy of the Media AS) |
| 7 | `quota-af-without-core-integration` | the Media AF does not talk to the core (`open5gsIntegration: false` in a copy of `maf.yaml`), so the numbers of the window never reach the PCF |
| 7 | `quota-pcf-window-elsewhere` | the transfer window of the PCF is twelve hours away from the windows of the templates |
| 7 | `quota-provider-asp-key` | the Provider sends the ASP identifier under another property name (copy of the Provider) |
| 8 | `notify-no-payload-format` | the Media AF leaves the Payload Format Indicator out of the PUBLISH (a preloaded libmosquitto function) |
| 8 | `notify-no-verify` | the Media AF does not verify the certificate of the broker (a preloaded libmosquitto function) |
| 8 | `notify-broker-allows-anonymous` | the broker accepts clients without a user name and a token (`allow_anonymous true` in a copy of its configuration) |
| 8 | `notify-af-wrong-token` | the Media AF presents another token than the one of its user (a copy of `maf.yaml`) |
| 9 | `sh-consumption-interval-doubled` | the interval timer of consumption reporting counts twice the `reportingInterval` (copy of the Media Session Handler, one number) |
| 9 | `sh-reports-to-the-m5-address` | consumption reports go to the address of M5 that the application gave, not to the `serverAddresses` of the Service Access Information (copy of the Media Session Handler) |
| 9 | `sh-recheck-without-condition` | the check for updated Service Access Information does not cite the entity tag under `If-None-Match` (copy of the Media Session Handler, a header name) |
| 9 | `sh-no-session-citation` | the requests at M5 do not carry `CMCD-Session` (copy of the Media Session Handler) |
| 9 | `sh-metrics-before-the-offset` | the metrics reporting window is open from the start whatever the `reportingStartOffset` (copy of the Media Session Handler) |
| 9 | `sh-keeps-reporting-when-removed` | consumption reporting is not stopped when the configuration is removed from the Service Access Information (copy of the Media Session Handler) |
| 9 | `af-cannot-keep-session-handler-reports` | `dataCollectionDir` points to a directory that cannot be created (copy of `maf.yaml`) |
| 10 | `na-not-offered` | the Media AF does not offer Network Assistance (`offerNetworkAssistance: false` in a copy of `maf.yaml`) |
| 10 | `na-boost-minimum-too-high` | the minimum bit rate of a delivery boost is 10 Mbps, above what the Policy Template authorises (`minDlBitRate` in a copy of `maf.yaml`) |
| 10 | `na-boost-never-ends` | the boost lasts 600 s instead of 20 s (`boostPeriod` in a copy of `maf.yaml`) |
| 10 | `na-ue-header-not-read` | the Media AF reads the UE address from another header than the proxy fills (`ueAddressHeader` in a copy of `maf.yaml`) |

The mutations of the compiled Media AF (features 6 and 8) are made without a rebuild: a small shared library is compiled in the scratch directory and put into `LD_PRELOAD` of the daemon, so that one library function does something else. The daemon is not edited. The mutations of feature 7 all make the numbers of the quota fail to reach the PCF; no mutation of the compiled Media AF changes its admission, so the checks `q.admit.*` and `q.exceeded.*` are not shown to fail by a mutation.

## What the tests cannot prove here

The list is in every results file under "What this test cannot prove here" (`NOT_PROVEN` in the feature). In short: media players and decoders, DRM, the Android platform (feature 9 runs the Media Session Handler library on the JVM, not on a device), device behaviour, RAN quality of service, the 5G core as a product (the Open5GS core with a simulated gNB and UE is used, nothing about a real RAN), the notification of Dynamic Policy Instances and Network Assistance Sessions on the MQTT sub-topics (only the Service Access Information on the common topic is run, feature 8), JWT verification by a broker, M7, OAuth 2.0 access tokens, and everything outside the features (uplink, data collection, CMMF, RTC, eMBMS).

## Layout

```
run.sh                      one command; makes the namespace
lib/stack.py                starts and stops the components (Media AF, one or two Media ASs, Origin, recorders)
lib/core5g.py               starts and stops the Open5GS core and the held UE (features 2 and 10)
lib/run_chain.py            runs a feature in the namespace: the start hook of the feature, the steps, the report
lib/m3tap.py                passive recorder of the M3 traffic (HTTP/2)
lib/httptap.py              passive recorder of HTTP/1.1 traffic, with an optional Host to present to the server (M5, feature 9)
lib/jvm_client.py           runs the Media Session Handler on the JVM with Gradle (its test class AfM5ConformanceTest), synchronises with it by files and reads what it observed (feature 9)
lib/m1_cli.py               runs the unchanged m1-client and records its HTTP exchanges
lib/observe.py              what the tests see: Provider commands, M3, M5, the management interface, the PCF, Origin log, M4 requests
lib/openapi_check.py        validation of requests and responses against the pinned OpenAPI files
lib/selftest.py             the checker is tested with right and wrong bodies
lib/tls_fixture.py          a test certificate authority and the certificates it signs (features 4 and 5)
lib/provider_signer.py      the URL signer of the Provider, loaded from the Provider of the run (feature 4)
lib/broker.py               a real Mosquitto broker (TLS listener, password file) and the MQTT 5 client that reads what it delivers (feature 8)
lib/shim.py                 shared libraries that are preloaded into the Media AF for a mutation without a rebuild (features 6 and 8)
lib/mutations.py            the mutation checks: one component made wrong in a scratch copy, a test has to fail
lib/mutations_msh.py        the mutations of feature 9 (the Media Session Handler in a scratch copy)
lib/mutations_f10.py        the mutation checks of feature 10 (and mutations_f11.py, mutations_f12.py for features 11 and 12), registered by lib/mutations.py
lib/mutation_report.py      results/mutations.md
lib/conformance.py          steps, checks, rows
lib/report.py               the results table
features/<feature>/         feature.py (the steps) and rows.json (the check-to-row map) of each feature
requirements/               pinned specification versions and Python packages
results/                    the table of the last run of each feature
```
