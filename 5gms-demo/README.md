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
| Load and cap | `./rig.sh watch d6`, `./rig.sh load dl 2`, `./rig.sh cap 4` | The downlink follows the load emulator |
| Policy against load | `./protect.sh 12` | Video with load outside the policy filter, with and without a policy (needs a small cell) |
| Background Data Transfer | `./rig.sh bdt 120 120 3 1` | A transfer window set at demo time (needs a Provisioning Session with an ASP id, see `provision/`) |

`AUTO=0 ./rig.sh demo policy` lets the presenter tap the phone buttons. Each run writes `run/<label>.csv`, `.events` and `.png` and screenshots of each step.

## What to say
- A tier is a Policy Template that the app instantiates as a Dynamic Policy Instance (TS 26.510 clause 5.3.3). Deactivate destroys it (clause 5.3.3.5).
- The bit rate recommendation carries a minimum and a maximum, equal when one value is recommended (clause 5.3.4.4). The AF uses configured rates and what the PCF reports; it makes no estimate of the cell.
- A boost answer says whether it was applied (clause 5.3.4.5). The specifications define neither its length nor further criteria; the length here is an AF setting. The boost rises only to the Policy Template ceiling.
- A policy limits only the flow it matches. Protection from load on a congested radio comes from the scheduler of the gNB.

## What not to say
- The 3 Mbit/s of Standard is a limit, not a measurement of the cell. Without a policy the flow gets what the cell gives.
- Launching the app does not activate a policy. The limit starts when Activate is pressed.
- After Deactivate with a Network Assistance session still open, the limit becomes the subscriber's default; the specification is silent on this. Close the player to end the session.

## Files
- `rig.sh`: the demo operations (see the usage lines at its top).
- `dashboard/`: the two pages and their server; `python3 dashboard/test_dashboard.py` runs the tests in mock mode.
- `provision/`: M1 request bodies for templates and BDT (see its README).
- `pfcp-qer.py`, `plot.py`: read the QERs from a PFCP capture; draw a run.
- `rated-load.py`, `unmatched-load.py`, `measure.py`, `renditions.py`, `protect.sh`, `bdt-live.sh`, `bdt-deactivate.sh`: load, measurement and the load-protection and BDT runs.
