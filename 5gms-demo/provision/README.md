# provision: Policy Templates for the gap 3 and gap 5 demos

Status, 2026-12-01. `rig.sh bdt` and the scripts that use it, `bdt-live.sh` and `bdt-deactivate.sh` (in the folder above), ran on the rig. Project-Records `evidence/e2e-all-features-2026-11-24` lists: "BDT inside the window | bdt-live.sh, bdt-deactivate.sh | Activate inside the window: POLICY_ACTIVATED, CreateQER 3000/3000 QFI 21 and 22, RemoveQER at Deactivate | works"; `evidence/e2e-rel19-2026-11-23` section 5 reports a CreateQER of 3000/3000 kbit/s 7 s after the tap. For `template-gbr` and `template-rm` the files read for this note record no run on the rig (unverified). The offline tests used a fake M1 AF.

Files this README names that are not in this repository: `test_provision.py`, `AF-GAPS.md`, `PROPOSED-5gms-real.patch` (all three exist in `realnet/provision/`) and `DEMO-RUNBOOK.md` (in `realnet/`). `realnet/` is not under version control (see "Real mode" in ../README.md). `provision.py` here and in `realnet/provision/` are identical (`diff`, 2026-12-01). "Run from `realnet/`" is replaced by: run `./rig.sh` from this repository's `5gms-demo/` with `RIG_DIR` pointing at the rig folder (the `rig.sh` in `realnet/` is an older variant with fixed paths).

## Commands (rig.sh)

| Command | What it does |
|---|---|
| `./rig.sh template-gbr <name> <max Mbit/s> <guaranteed Mbit/s> [qosReference]` | Shows the body, POSTs the template to M1, shows the state. The body carries the ceiling (and the qosReference); the guaranteed rate is checked (<= max) and printed as the client target, because a Policy Template has no guaranteed-rate property (AF-GAPS.md). |
| `./rig.sh template-rm <name>` | Finds the template by its externalReference in the Provisioning Session and DELETEs it. Refuses Standard, Premium, HD and BDT unless `RIG_FORCE=1`. (The existing `tpl_rm <id>` of the D4 code deletes by id and needs the id.) |
| `./rig.sh bdt <start s from now> <duration s> <Mbit/s> <MB>` | Computes the UTC start at run time, shows the body, then creates or replaces the template `BDT-live` (POST, or PUT when it exists). Shows the state; INVALID fails the command. |
| `./rig.sh bdt off` | Removes `BDT-live`. Harmless when it is not there. |

`RIG_DRY=1` shows the body and sends nothing (no connection, no sudo). Exit status: 0 ok, 1 failed or refused by the AF, 2 bad argument.

## Rules for the arguments

- `template-gbr`: name 1 to 40 characters (letters, digits, `.` `_` `-`); max and guaranteed plain positive numbers (at most 3 decimals); guaranteed not above max. Sent as `"<max> Mbps"` downlink and `"1 Mbps"` uplink, component `HD`, like `rig.sh template`.
- `bdt`: start 0 to 86399 s; duration 60 to 80340 s and a whole number of minutes (the window duration is DurationMin); rate positive (sent as `aggregateDownlinkBitRateLimit`); MB positive, 1 MB is 1000000 bytes (`estimatedDataVolumePerUe.totalVolume`); one UE.
- The BDT body, for `bdt 120 120 3 1` at 10:00:00 UTC: `{"externalReference":"BDT-live","bdtSpecification":{"startDate":"2026-11-18","endDate":"2026-11-18","windows":[{"startTime":"10:02:00Z","duration":2,"numberOfUes":1,"estimatedDataVolumePerUe":{"totalVolume":1000000},"aggregateDownlinkBitRateLimit":"3 Mbps"}]}}`. Date and time are UTC; startTime is a time of day, so startDate and endDate make it one window.

## Before a live run (needs the other session)

1. Quiet slot: the commands use `sudo -n ip netns exec core` and the AF; agree a slot with whoever else uses the rig (`realnet/DEMO-RUNBOOK.md`, outside this repository).
2. `template-gbr`: a ladder session is enough. Launch the app with the printed target, for example `TARGET_DL="3 Mbps" ./rig.sh play Gold`. Without a qosReference the PCF picks the 5QI from the media type. With one, the PCF needs the profile (AF-GAPS.md, proposal 1) or Activate fails with 400. Check the GBR in the PFCP QER (`./rig.sh pfcp 120 run/x.pcap`, then `./rig.sh qer run/x.pcap`). Remove with `./rig.sh template-rm Gold`.
3. `bdt`: the Provisioning Session needs an aspId. `realnet/5gms-real.sh` (line 133, read 2026-12-01, not run) now creates the session with `"aspId":"asp1"` when the flag file `bdt` or `aspid` exists in the rig folder, and `realnet/AFTER-REBOOT.md` names `ladder` and `aspid` as the flags in use, so the proposal in `PROPOSED-5gms-real.patch` is applied there (line 142 gives only the flag file `bdt` a separate mode, the one that dropped Standard and Premium; `aspid` only adds the aspId). `rig.sh bdt` refuses with the reason when aspId is missing. The open5gs PCF needs no config for BDT (without `bdt.transfer_policies` it offers the desired window itself); the AF needs `open5gsIntegration` on (INVALID otherwise).
4. Watch the window: `GET .../policy-templates/<id>` shows READY when the PCF policy exists; the Service Access Information offers the window (the phone's client, not part of this).
