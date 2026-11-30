#!/bin/bash
# BDT policy inside its window, then Deactivate: the QER must be created at Activate and removed at Deactivate (TS 26.510 5.5.3.1: a destroyed dynamic policy destroys the AF application session context)
cd "$(dirname "$0")"; source ./rig.sh > /dev/null; need_ladder
shown() { adb shell uiautomator dump /sdcard/u.xml > /dev/null 2>&1; adb pull /sdcard/u.xml $RUN/u.xml > /dev/null 2>&1; python3 -I - $RUN/u.xml <<'P'
import re,sys,html
x=open(sys.argv[1]).read()
for t in re.findall(r'text="([^"]*)"',x):
    t=html.unescape(t)
    if re.search(r'POLICY_|ERROR|activatePolicy|deactivate|Deactivate',t) and len(t)>20: print('  app says:',t.replace('&#10;',' | ')[:500])
P
}
F=$RUN/bdt-deact-$(date +%H%M).pcap; rm -f $F; pfcp 240 $F; sleep 2
./rig.sh bdt off > /dev/null 2>&1
mark start; ./rig.sh bdt 30 180 3 1 2>&1 | grep -E "^note|POST"
PLAY_EXTRA="--el detail_estimated_transfer_volume 500000" POINT_TARGETS="Standard=3 Mbps/1 Mbps;Premium=8 Mbps/1 Mbps" play Standard; nap 25
press points "Operation points" 5; point BDT-live; nap 3
echo "activate INSIDE the window $(date +%T)"; press inside "Activate" 12; shown
nap 15
echo "deactivate $(date +%T)"; press deactivate "Deactivate" 12; shown
nap 20
adb shell input keyevent KEYCODE_BACK; nap 5
echo "QERs"; qer $F 2>&1 | grep -E "^[0-9]|CreateQER|UpdateQER|RemoveQER|RemovePDR" | cut -c1-200
echo "capture $F"
