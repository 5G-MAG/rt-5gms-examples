# 5GMS demo runner

Runs the Release 19 5GMS demos (Dynamic Policy, Network Assistance, Policy Templates, Background Data Transfer) against a live network and shows the effect on the phone's data rate. It is a runner, not a test suite: it drives the 5GMS-aware sample application on an Android phone, calls the Media AF at M1, reads the QoS rules from a PFCP capture and plots what the phone receives.

## Try it without a rig
```bash
git clone -b feature/release-19-uplift https://github.com/5G-MAG/rt-5gms-examples.git
cd rt-5gms-examples/5gms-demo
python3 dashboard/server.py --mock          # demo page on http://127.0.0.1:8190/
python3 dashboard/server.py --mock --role load   # load emulator page, http://127.0.0.1:8191/
```
Mock mode needs only Python 3 and shows the steps and a simulated rate. The real demos need the setup below.

## What it needs
- A running 5G core with a Media AF, Media AS and origin, the phone attached to the radio, and `adb` access to the phone with the 5GMS-aware sample application installed.
- The core in a network namespace named `core`, with `sudo -n ip netns exec core ...` and `tc` allowed for the user that runs the scripts.
- The Provisioning Session id in `$RIG_DIR/log/real5gms.session` and the flag file `$RIG_DIR/ladder` (it makes the demos use the templates Standard 3 and Premium 8 Mbit/s).
- Python 3, `curl` and `adb`. Settings that are specific to a rig go in `rig.env` (see `rig.env.example`).

## Settings
Defaults match a rig where the core runs in the namespace `core` with the tunnel `ogstun` and the UPF at 10.45.0.1 (the Open5GS defaults). Override in `rig.env` or the environment:

| Variable | Default | Meaning |
|---|---|---|
| `ANDROID_SERIAL` | first device adb lists | the phone |
| `RIG_DIR` | this folder | folder with `log/real5gms.session` and the flag files |
| `RIG_M1` | `http://127.0.0.23:7777/3gpp-maf-provisioning/v1/provisioning-sessions` | M1 of the Media AF |
| `RIG_NETNS` | `core` | network namespace of the core |
| `RIG_TUN` | `ogstun` | tunnel interface of the UPF in that namespace |
| `RIG_UPF_IP` | `10.45.0.1` | the address the phone reaches the AF, AS and load server on |
| `RIG_LOAD_IP` | `10.45.0.99` | extra address for the load that a policy does not match |
| `RIG_LOADEMU_URL` | none | API of a running loademu-dashboard (for example `http://localhost:8091/api`): the downlink load comes from it |

**Load from loademu-dashboard.** With `RIG_LOADEMU_URL` set, `./rig.sh load dl <Mbit/s>` (and so the load of the Network Assistance and boost demos and the load page) creates the profile `rig-dl-<rate>` in loademu (`tcp-serve` on the UPF address, port 5003, constant rate), sets loademu's target settings (the phone's address, the UPF address as bind, the core namespace) and applies it; the phone connects to it as before. `load off` clears loademu. Uplink load, and downlink load together with uplink, still come from `rated-load.py`. The demo overwrites the target settings of that loademu, so do not share it with another test at the same time. Checked on 2026-11-30: 2.0 to 2.2 Mbit/s for 2, 4.2 for 4, 0 after off, and the boost demo passes with it.

The ports are fixed: M5 on 7777, M4 on 8080, load on 5003 to 5005.

On a lab machine, the user that runs the scripts needs passwordless `sudo` for `ip netns exec <namespace> ...` (tcpdump, ss, tc and the load server run inside it). `plot.py` also needs `matplotlib` (`pip install -r requirements.txt`); nothing else is outside the Python standard library.

## Start
```bash
cd 5gms-demo
./rig.sh check                              # every line should say yes, running or up
python3 dashboard/server.py                 # demo dashboard, http://127.0.0.1:8190/
python3 dashboard/server.py --role load     # load emulator, http://127.0.0.1:8191/
python3 dashboard/server.py --mock          # try the pages without a rig
```
Open the pages as `127.0.0.1` or `localhost`; other host names are refused. Both servers listen on 127.0.0.1 only.

## Demos
| Demo | Command | Shows |
|---|---|---|
| Quality tiers | `./rig.sh demo policy` | No policy, then Standard (3 Mbit/s), off, then Premium (8 Mbit/s) |
| Both tiers in one session | `./rig.sh demo tiers` | Standard, then Premium chosen in the app |
| Rescue a stall | `./rig.sh demo na` | A bit rate recommendation, competing load, then a delivery boost |
| Policy Templates | `./rig.sh demo templates` | The templates at M1 and the app's operation points (read only) |
| A new tier appears | `./rig.sh demo newtier` | A template is added at M1 while the app runs |
| A boost that ends | `./rig.sh demo boost` | The boost is applied and removed after the configured time |
| Improved QoS (L4S) | `./rig.sh demo l4s` | Premium with L4S and QoS monitoring: ECN-capable traffic to the phone, then a simulated congestion report; prints the share of packets the UPF marks CE before, during and after; then the simulated answer to the QoS monitoring probes (needs the flag files `l4s` and `qosmon`, see below) |
| Load and cap | `./rig.sh watch d6`, `./rig.sh load dl 2`, `./rig.sh cap 4` | The downlink follows the load emulator |
| Policy against load | `./protect.sh 12` | Video with load outside the policy filter, with and without a policy (needs a small cell) |
| Background Data Transfer | `./rig.sh bdt 120 120 3 1` | A transfer window set at demo time (needs a Provisioning Session with an ASP id, see `provision/`) |

`AUTO=0 ./rig.sh demo policy` lets the presenter tap the phone buttons. Each run writes `run/<label>.csv`, `.events` and `.png` and screenshots of each step.

## What to say
- A tier is a Policy Template that the app instantiates as a Dynamic Policy Instance (TS 26.510 clause 5.3.3). Deactivate destroys it (clause 5.3.3.5).
- The bit rate recommendation carries a minimum and a maximum, equal when one value is recommended (clause 5.3.4.4). The AF uses configured rates and what the PCF reports; it makes no estimate of the cell.
- A boost answer says whether it was applied (clause 5.3.4.5). The specifications define neither its length nor further criteria; the length here is an AF setting. The boost rises only to the Policy Template ceiling.
- A policy limits only the flow it matches. Protection from load on a congested radio comes from the scheduler of the gNB.

## Improved QoS demo (L4S and QoS monitoring)
- The Policy Templates must ask for L4S and for QoS monitoring: create the flag files `$RIG_DIR/l4s` and `$RIG_DIR/qosmon` and restart the 5GMS stack, so the templates carry `l4SEnablementPreference` and a `qoSMonitoringConfiguration` (round-trip delay, periodic, every 5 s). The stack script of the rig has to read the flag files; the demo only checks `l4s`.
- The demo re-attaches the phone first: an earlier Network Assistance or Dynamic Policy session of the app stays on the PDU session after the app is closed, and with the same filter and a lower precedence value it takes the traffic away from the new rule.
- The UPF ECN-marks CE on the share of ECN-capable downlink packets that the NG-RAN reports as congestion. A gNB that sends no such report (OCUDU does not) needs a stand-in: `./rig.sh l4s congest <percent>` sends the congestion report of a gNB to the UPF. Say that it is simulated; the marking in the UPF is real.
- `./rig.sh l4s load <seconds>` sends ECN-capable traffic to the phone, `./rig.sh l4s ce <seconds>` measures the CE share on N3, `./rig.sh l4s probe` shows the TEID and QFI of the L4S rule, `./rig.sh l4s qmp <seconds>` answers the QoS monitoring probes (needs the flag `qosmon`). The tools are in `l4s/`.
- QoS monitoring: the UPF sends a probe on N3 and expects the answer of the gNB with time stamps. OCUDU unpacks the probe but sends no answer, so without help the UPF reports a measurement failure every period. `./rig.sh l4s qmp <seconds>` runs `l4s/qmp_responder.py`, a stand-in that answers like a gNB (simulated gNB delay 4 ms down and 6 ms up; the time stamps are real). The reports of the UPF, the AF notification (`NOTIFICATION_REASON_QOS_MONITORING_RESULTS` with `rtDelays` or `pdmf`) and the dashboard card show the result. The probe answer is simulated.
- The demo shows the marking path in the UPF. It does not show that a real gNB reports congestion, nor that an L4S sender slows down on CE marks.
- N3 settings (defaults for a rig with the UPF at 10.200.0.2 on `veth-core`): `RIG_N3_IF`, `RIG_N3_UPF`, `RIG_N3_GNB`, `RIG_UE_PREFIX`.

## What not to say
- The 3 Mbit/s of Standard is a limit, not a measurement of the cell. Without a policy the flow gets what the cell gives.
- Launching the app does not activate a policy. The limit starts when Activate is pressed.
- After Deactivate with a Network Assistance session still open, the limit becomes the subscriber's default; the specification is silent on this. Close the player to end the session.

## Files
- `rig.sh`: the demo operations (see the usage lines at its top).
- `dashboard/`: the two pages and their server; `python3 dashboard/test_dashboard.py` runs the tests in mock mode.
- `provision/`: M1 request bodies for templates and BDT (see its README).
- `pfcp-qer.py`, `plot.py`: read the QERs from a PFCP capture; draw a run.
- `l4s/`: the L4S tools (ECN-capable sender, congestion report stand-in, CE counter, PFCP reader).
- `rated-load.py`, `unmatched-load.py`, `measure.py`, `renditions.py`, `protect.sh`, `bdt-live.sh`, `bdt-deactivate.sh`: load, measurement and the load-protection and BDT runs.
