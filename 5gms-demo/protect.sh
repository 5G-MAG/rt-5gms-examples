#!/bin/bash
# does a policy protect the video from load? the video flow (port 8080 of the origin) and an unmatched load flow (10.45.0.99:5005, outside the policy filter)
# run on a cell that is smaller than the offered traffic (gNB config with max_ue_mcs); usage: protect.sh [load Mbit/s, default 12]
cd "$(dirname "$0")"; source ./rig.sh > /dev/null; need_ladder
LOAD=${1:-12}
sum8080() { core ss -tin state established '( sport = :8080 )' 2>/dev/null | grep -o 'bytes_acked:[0-9]*' | cut -d: -f2 | paste -sd+ | bc 2>/dev/null || echo 0; }
load5005() { core ss -tin 2>/dev/null | awk '/10.45.0.99:5005/ {f=1} f && /bytes_acked/ {match($0,/bytes_acked:[0-9]+/); print substr($0,RSTART+12,RLENGTH-12); exit}'; }
phase() { local t0=$(date +%s); printf '%-34s ' "$1"; python3 -I $PWD/measure.py $2 | tr -d '\n'; printf '  '; python3 -I $PWD/renditions.py $t0 $(date +%s); }   # the rendition the player fetched in the window explains the video rate
start_load() { core ip addr add 10.45.0.99/32 dev ogstun 2>/dev/null
  setsid nohup sudo -n ip netns exec core python3 $PWD/unmatched-load.py $LOAD > /dev/null 2>&1 < /dev/null & sleep 1
  adb shell "timeout 300 nc 10.45.0.99 5005 > /dev/null" > /dev/null 2>&1 & }
stop_load() { adb shell "pkill -f '[n]c 10.45.0.99'" 2>/dev/null; core pkill -f '[u]nmatched-load.py'; core ip addr del 10.45.0.99/32 dev ogstun 2>/dev/null; }
trap 'stop_load; load stop' EXIT
F=$RUN/protect-$(date +%H%M).pcap; rm -f $F; pfcp 600 $F; sleep 2
mark base; POINT_TARGETS="Standard=3 Mbps/1 Mbps;Premium=8 Mbps/1 Mbps" play Standard; nap 30
phase "video alone, no policy" 24
start_load; sleep 10; phase "video + load $LOAD, no policy" 32
press points "Operation points" 5; press activate "Activate" 12; phase "video + load, Standard (3)" 32
point Premium; nap 2; press premium "Activate" 12; phase "video + load, Premium (8)" 32
press deactivate "Deactivate" 12; phase "video + load, policy off" 32
echo "QERs:"; sleep 3; qer "$F" 2>&1 | grep -E 'CreateQER|UpdateQER|RemoveQER' | cut -c1-150
