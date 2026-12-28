# 5gms-conformance

Feature and standards tests that run **several real components together** and check them against the pinned 3GPP specifications, step by step.
The first feature is the delivery chain: a Media Application Provider provisions a service at M1, the Media AF configures the Media AS over M3, the Media AS pulls the content from an Origin (M2) and serves it to a client (M4).

Nothing in the chain is a stand-in. The tests start:

| Role | Component | How it is started |
|---|---|---|
| Media Application Provider | `m1-client` of rt-5gms-application-provider (unchanged; a thin wrapper records its HTTP exchanges) | one command per operation |
| Media AF | `open5gs-mafd` of rt-5gms-application-function (a built tree) | daemon, own configuration copy |
| Media AS | `rt_5gms_as` of rt-5gms-application-server with OpenResty | daemon, own work directory |
| Origin | `rt-media-origin` (Node.js, media made by `ffmpeg` at run time) | daemon, VOD channel |
| Client at M4 | `curl` (and `openssl s_client` for TLS) | per request |

Everything runs without Docker inside one private user and network namespace (`unshare -Urn`), so the loopback addresses and ports cannot clash with anything else on the machine and nothing is left behind.

## Run it

```
5gms-conformance/run.sh                         # all steps of feature 1
5gms-conformance/run.sh --only m4-delivery      # one step, after the steps that it requires
5gms-conformance/run.sh --keep-work             # keep the scratch directory, with the logs of every component
5gms-conformance/run.sh --mutations             # make a component wrong on purpose, one way after the other, and show that a test fails
5gms-conformance/run.sh --mutations as-never-caches   # one of them
5gms-conformance/run.sh --selftest              # the checker of the OpenAPI files rejects wrong bodies (no component is started)
```

Exit status: 0 when every step passed, 1 when a step failed, 2 when the environment is incomplete (the missing items are listed).
The run takes under a minute on an idle machine. The time limit is `E2E_TIMEOUT` seconds (default 900).

Results are written to `results/<feature>.md` (the table) and `results/<feature>.json`; the mutation checks to `results/mutations.md` and `results/mutations/`, the self-test to `results/selftest.md`; the logs of the components and the exchanges of the run are copied to `results/logs-<feature>/` (not committed).

## Where the other repositories and tools are

Every path comes from the environment. Defaults assume that the repositories sit next to this one (the parent of the checkout of rt-5gms-examples). `E2E_ENV` may name a shell file that sets them.

| Variable | Default | What |
|---|---|---|
| `REPOS` | parent of the examples checkout | directory with the other repositories |
| `AF_BUILD` | `$REPOS/rt-5gms-application-function/build` | built tree of the Media AF (`src/mediaaf/open5gs-mafd`, `tools/self-signed-certmgr`) |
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
| `E2E_WORK` | a new directory under `$TMPDIR` | scratch directory (removed after the run unless given or `--keep-work`) |
| `E2E_NICE` | 5 | niceness of the whole run |

Also on the PATH: `ffmpeg`, `node`, `npm` (only to install the Origin dependencies), `curl`, `openssl`, `unshare`.

Diagnostic switch: `E2E_NO_TAP=1` lets the Media AF talk to the Media AS directly, without the recorder (the checks that read the M3 traffic then fail); it shows that a behaviour seen in a run is not caused by the recorder.

## How a step is written

A step follows the clauses of the pinned specifications (`requirements/specifications.txt`) in order. Each **check** in a step is one observable outcome that a sentence of a clause demands. Every request and response that crosses M1 or M3 is validated against the OpenAPI files of the pinned versions (`lib/openapi_check.py`); the Provider is the unchanged command line, the Media AF to Media AS traffic is read from a passive recorder in front of the M3 port of the Media AS (`lib/m3tap.py`).

`features/<feature>/rows.json` maps the key of each check to the identifiers of the audit rows that the check proves (the requirement packets of the audit are read only). **A row is proven only when every check that names it passed in this run.** The results table is written by the program from what ran; nothing in it is typed in.

A failing step is never weakened to make it pass. A defect of a component is written down with the clause and the evidence and the step stays failing in the table. A difference between an OpenAPI file and the text of its own clause in the pinned versions is not held against the components; it is listed in the results under "Inconsistencies in the pinned specifications" (`KNOWN_SPEC_ISSUES` in `lib/observe.py`, each with a pattern, so that nothing else is let through).

## What the tests cannot prove here

The list is in every results file under "What this test cannot prove here" (`NOT_PROVEN` in the feature). In short: media players and decoders, DRM, the Android Session Handler, device behaviour, RAN quality of service, the 5G core and its DNS, M5 and M7, and everything outside the feature (uplink, data collection, CMMF, RTC, eMBMS).

## Layout

```
run.sh                      one command; makes the namespace
lib/stack.py                starts and stops the components
lib/m3tap.py                passive recorder of the M3 traffic (HTTP/2)
lib/m1_cli.py               runs the unchanged m1-client and records its HTTP exchanges
lib/observe.py              what the tests see: Provider commands, M3, Origin log, M4 requests
lib/openapi_check.py        validation of requests and responses against the pinned OpenAPI files
lib/selftest.py             the checker is tested with right and wrong bodies
lib/mutations.py            the mutation checks: one component made wrong in a scratch copy, a test has to fail
lib/mutation_report.py      results/mutations.md
lib/conformance.py          steps, checks, rows
lib/report.py               the results table
features/01-delivery-chain/ the steps and the check-to-row map
requirements/               pinned specification versions and Python packages
results/                    the table of the last run of each feature
```
