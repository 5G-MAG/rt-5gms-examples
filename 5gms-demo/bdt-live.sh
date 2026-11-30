#!/bin/bash
# BDT end to end: a Policy Template with a BDT window (3 Mbit/s, 1 minute) is chosen on the phone and activated before the window (the AF accepts and enforces at once: the text read does not require a wait, DECISIONS-2026-11-24.md item 1) and inside it (the AF should grant and the UPF should get a QER of 3 Mbit/s)
cd "$(dirname "$0")"; source ./rig.sh > /dev/null; need_ladder
shown() { adb shell uiautomator dump /sdcard/u.xml > /dev/null 2>&1; adb pull /sdcard/u.xml $RUN/u.xml > /dev/null 2>&1; python3 -I - $RUN/u.xml <<'P'
import re,sys,html
x=open(sys.argv[1]).read()
for t in re.findall(r'text="([^"]*)"',x):
    t=html.unescape(t).replace('&#10;',' | ')
    if re.search(r'ERROR|error|Background|granted|activated|policy|Policy|volume|window',t) and len(t)>20: print('  app says:',t[:400])
P
}
F=$RUN/bdt-live-$(date +%H%M).pcap; rm -f $F; pfcp 300 $F; sleep 2
./rig.sh bdt off > /dev/null 2>&1
mark start; ./rig.sh bdt 110 120 3 1 2>&1 | grep -E "^note|POST|state"
PLAY_EXTRA="--el detail_estimated_transfer_volume 500000" POINT_TARGETS="Standard=3 Mbps/1 Mbps;Premium=8 Mbps/1 Mbps" play Standard; nap 25
press points "Operation points" 5; point BDT-live; nap 3
echo "activate BEFORE the window $(date +%T)"; press info "Background transfer" 8; shown; press before "Activate" 12; shown; shot before-window
nap 45
echo "activate INSIDE the window $(date +%T)"; press inside "Activate" 12; shown; shot inside-window; nap 30
press deactivate "Deactivate" 12; nap 5
adb shell input keyevent KEYCODE_BACK; nap 5
echo "QERs"; qer $F 2>&1 | grep -E "^[0-9]|CreateQER|UpdateQER|RemoveQER" | cut -c1-200
echo "capture $F"
