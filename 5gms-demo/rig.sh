#!/bin/bash
# rig.sh: operate the 5GMS demos (Dynamic Policy, Network Assistance) on the real network, and the load around them
# usage: rig.sh check | play <point> | tap <button text> | templates | template <name> <Mbit/s>
#        rig.sh load <dl|ul|both> <Mbit/s> [seconds] | load off | cap <Mbit/s> | cap off | mark <step> | watch [label] | plot <label>
#        rig.sh point <name> | shot <name> | pfcp <seconds> <file> | qer <file> | load stop | demo tiers
#        rig.sh demo policy | demo na | demo templates | demo newtier | demo boost      (AUTO=0: the presenter taps the phone buttons, the script waits for Enter)
#        rig.sh point --list   (the Operation points list on the phone, one name per line)
#        rig.sh service-url <3GPP Service URL>   (adb am start VIEW to the Media Session Handler, the one embedded in the sample app or the standalone one, see RIG_SERVICE_URL_COMPONENT; prints the component and the line "Service URL intent: HTTP <n>" that it logs)
#        rig.sh template-gbr <name> <max Mbit/s> <guaranteed Mbit/s> [qosReference] | template-rm <name> | bdt <start s from now> <duration s> <Mbit/s> <MB> | bdt off   (RIG_DRY=1: show the body only; see provision/README.md)
# needs the sudo -n rules of rate.sh (ip netns exec core) and tc. Nothing here restarts the core, the gNB or the 5GMS stack, and the demos need the ladder flag file.
D=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)   # this folder (the scripts); R is the rig folder with log/real5gms.session and the flag files (ladder, policy-text), RIG_DIR
[ -f "${RIG_ENV:-$D/rig.env}" ] && . "${RIG_ENV:-$D/rig.env}"   # see rig.env.example
R=${RIG_DIR:-$D}; export RIG_DIR=$R RIG_DEMO_DIR=$D; RUN=${RIG_RUN:-$D/run}; mkdir -p $RUN   # RIG_RUN: another folder for run/ (the dashboard tests use it)
NS=${RIG_NETNS:-core}; TUN=${RIG_TUN:-ogstun}; UPF=${RIG_UPF_IP:-10.45.0.1}; LOADIP=${RIG_LOAD_IP:-10.45.0.99}   # core namespace, its tunnel interface, the UPF address the phone reaches, the address of the unmatched load
export RIG_NETNS=$NS RIG_TUN=$TUN RIG_UPF_IP=$UPF RIG_LOAD_IP=$LOADIP
[ -n "$ANDROID_SERIAL" ] || ANDROID_SERIAL=$(adb devices 2> /dev/null | awk 'NR>1 && $2=="device" {print $1; exit}'); export ANDROID_SERIAL
core() { sudo -n ip netns exec $NS "$@"; }
# Policy Template property names of PolicyConstraints. text: downlinkQosSpecification and uplinkQosSpecification (TS 26.510 V19.2.0 table 7.3.3.4-1, what
# the Media AF reads from commit 57cd4dc on); yaml: downlinkQoSSpecification and uplinkQoSSpecification (the Forge yaml and the AF before 57cd4dc, which the
# rig AF still is until it is rebuilt). RIG_POLICY_SPELLING=text|yaml, else text when the flag file $R/policy-text exists, else yaml.
case "${RIG_POLICY_SPELLING:-$([ -f $R/policy-text ] && echo text || echo yaml)}" in
  text) DLQ=downlinkQosSpecification; ULQ=uplinkQosSpecification;;
  yaml) DLQ=downlinkQoSSpecification; ULQ=uplinkQoSSpecification;;
  *) echo "RIG_POLICY_SPELLING must be text or yaml"; exit 1;;
esac
export DLQ ULQ
nap() { sleep "$1" & wait $!; }   # a sleep that a trap can interrupt
M1=${RIG_M1:-http://127.0.0.23:7777/3gpp-maf-provisioning/v1/provisioning-sessions}
J='Content-Type: application/json'

check() {
  ok() { printf '%-30s %s\n' "$1" "$2"; }
  core true 2>/dev/null && ok "sudo ip netns exec $NS" yes || ok "sudo ip netns exec $NS" "NO (sudo -n rule missing)"
  pgrep -f 'apps/gnb/gnb' > /dev/null && ok "gNB" running || ok "gNB" "NOT running"
  adb get-state 2>/dev/null | grep -q device && ok "phone ($ANDROID_SERIAL)" "on adb" || ok "phone ($ANDROID_SERIAL)" "NOT on adb"
  [ -s $R/log/real5gms.session ] && ok "5GMS session id" "$(cat $R/log/real5gms.session)" || ok "5GMS session id" "missing (5gms-real.sh not run)"
  for p in 7777 8080; do core ss -lnt 2>/dev/null | grep -q ":$p " && ok "listener :$p" up || ok "listener :$p" "NOT listening"; done
  flags=; for f in specmode ladder ladder.off bdt l4s qosmon; do [ -e $R/$f ] && flags="$flags $f"; done; ok "flag files" "${flags:- none}"
  [ -e $R/ladder ] && ok "demo mode" "ladder (Standard 3, Premium 8 Mbit/s)" || ok "demo mode" "NOT ladder: the demos need the flag file ladder"
  core tc qdisc show dev $TUN 2>/dev/null | head -1 | sed "s/^/qdisc on $TUN                /"
}

# the sample app as pixel-play.sh starts it, with the Service Operation Point named (the app has no chooser: it takes this extra, else the first point)
# the target rates of pixel-play.sh (3 and 1 Mbit/s) stay as they are
# APP_EXTRAS (environment): more intent extras for the launch, appended by pixel-play.sh; unset = none, except that PLAY_L4S=1 (set by demo l4s and by the dashboard's Improved QoS steps)
# makes the default L4S_APP_EXTRAS: the app registers a QoS monitoring results consumer and declares an L4S-capable stack. Why (TS 26.512 V19.3.0 clause 4.7.3): the Media Session Handler
# sets l4SRequired or qoSMonitoringRequired in the Dynamic Policy request only if the player is L4S-capable or can consume QoS monitoring results; without the extras the phone shows nothing.
# APP_EXTRAS set to another value replaces the default, set but empty disables it. The extra names are those of the sample app (tooling, not from a spec).
L4S_APP_EXTRAS='--ez detail_qos_monitoring true --ez detail_l4s_capable true'
play() {
  local s ex=${APP_EXTRAS-} rep=" -e detail_service_operation_point ${1:-Standard}"
  [ -z "${APP_EXTRAS+x}" ] && [ "$PLAY_L4S" = 1 ] && ex=$L4S_APP_EXTRAS
  [ -n "$PLAY_EXTRA" ] && rep="$rep $PLAY_EXTRA"   # more intent extras, e.g. --el detail_estimated_transfer_volume 500000
  [ -n "$POINT_TARGETS" ] && rep="$rep -e detail_point_targets \\\"$POINT_TARGETS\\\""   # POINT_TARGETS="Standard=3 Mbps/1 Mbps;Premium=8 Mbps/1 Mbps": a target for each point
  s=$(<$D/pixel-play.sh); s=${s/" -e detail_title "/"$rep -e detail_title "}
  s=${s/"detail_target_downlink_bit_rate \\\"3 Mbps"/"detail_target_downlink_bit_rate \\\"${TARGET_DL:-3 Mbps}"}
  APP_EXTRAS=$ex bash <(printf '%s\n' "$s") < /dev/null
}

# the AF answers 405 to a GET of the policy-templates collection (TS 26.510 clause 8.7 defines no such operation): the ids are the
# policyTemplateIds of the Provisioning Session (table 8.2.3.1-1), each template is read by its id
session_tpl_ids() { core curl -s --http1.1 $M1/$(cat $R/log/real5gms.session) | python3 -I -c 'import sys,json;print(*json.load(sys.stdin).get("policyTemplateIds",[]),sep="\n")'; }
templates() { local id; for id in $(session_tpl_ids); do core curl -s --http1.1 $M1/$(cat $R/log/real5gms.session)/policy-templates/$id; echo; done; }
# a new tier at M1: the phone lists it after the next Operation points
template() { core curl -s -o /dev/null -w "policy template $1 %{http_code}\n" --http1.1 -X POST -H "$J" \
  -d '{"externalReference":"'$1'","qoSSpecifications":[{"componentReference":"HD","'$DLQ'":{"maximumAuthorisedBitRate":"'$2' Mbps"},"'$ULQ'":{"maximumAuthorisedBitRate":"1 Mbps"}}]}' \
  $M1/$(cat $R/log/real5gms.session)/policy-templates; }

# Policy Templates for the gap 3 (guaranteed rate) and gap 5 (live BDT window) demos, see provision/README.md. RIG_DRY=1: show the body, send nothing.
# RIG_M1_BASE and RIG_SESSION exist for the mock tests only: a plain curl to a private 127.0.0.1 port; the AF port 7777 is refused
PROV=$D/provision
m1url() {
  local b=$M1 s=${RIG_SESSION:-$(cat $R/log/real5gms.session 2>/dev/null)}
  [ -n "$s" ] || { echo "no 5GMS session id (log/real5gms.session missing)" >&2; return 1; }
  if [ -n "$RIG_M1_BASE" ]; then
    [[ "$RIG_M1_BASE" =~ ^http://127\.0\.0\.1:([0-9]+)/ ]] && [ "${BASH_REMATCH[1]}" != 7777 ] || { echo "RIG_M1_BASE has to be http://127.0.0.1:<private port>/... and not port 7777: refused" >&2; return 1; }
    b=${RIG_M1_BASE%/}
  fi
  echo "$b/$s"
}
m1curl() { if [ -n "$RIG_M1_BASE" ]; then curl -s --http1.1 --max-time 10 "$@"; else core curl -s --http1.1 --max-time 10 "$@"; fi; }
# m1req <method> <url> [json body]: sets HTTP_CODE (000: no answer) and HTTP_BODY
m1req() {
  local out
  out=$(m1curl -w $'\n%{http_code}' -X "$1" ${3:+-H "$J" -d "$3"} "$2")
  HTTP_CODE=${out##*$'\n'}; HTTP_BODY=${out%$'\n'*}
  [ -n "$HTTP_CODE" ] || HTTP_CODE=000
}
# tpl_find <session url> <externalReference>: prints the policyTemplateId; status 1 when there is none, 2 when the session cannot be read
tpl_find() {
  local id
  m1req GET "$1"; [ "$HTTP_CODE" = 200 ] || { echo "GET of the Provisioning Session gave $HTTP_CODE" >&2; return 2; }
  for id in $(printf '%s' "$HTTP_BODY" | python3 -I $PROV/provision.py ids); do
    m1req GET "$1/policy-templates/$id"
    [ "$HTTP_CODE" = 200 ] && printf '%s' "$HTTP_BODY" | python3 -I $PROV/provision.py match "$2" && { echo "$id"; return 0; }
  done
  return 1
}
# tpl_send <externalReference> <body> [replace]: POST; with replace, a template of that name is replaced with PUT. Then the state is shown (INVALID: status 1)
tpl_send() {
  local url id verb=POST rc t=0 s
  url=$(m1url) || return 1
  if [ -n "$3" ]; then
    id=$(tpl_find "$url" "$1"); rc=$?
    case $rc in 0) verb=PUT;; 1) ;; *) return 1;; esac
  fi
  if [ $verb = PUT ]; then m1req PUT "$url/policy-templates/$id" "$2"; [ "$HTTP_CODE" = 404 ] && verb=POST; fi
  [ $verb = POST ] && m1req POST "$url/policy-templates" "$2"
  echo "policy template $1 $verb $HTTP_CODE"
  case $HTTP_CODE in 200|201|204) ;; *) printf '%s' "$HTTP_BODY" | head -c 400; echo; return 1;; esac
  id=$(tpl_find "$url" "$1") || { echo "sent, but the template is not in the session"; return 1; }
  while :; do
    m1req GET "$url/policy-templates/$id"; s=$(printf '%s' "$HTTP_BODY" | python3 -I $PROV/provision.py summary)
    case "$s" in *state=PENDING*) [ $t -ge ${RIG_SETTLE:-10} ] && break; nap 1; t=$((t+1));; *) break;; esac
  done
  echo "$s"; case "$s" in *state=INVALID*) return 1;; esac
}
# show_body <provision.py output>: line 1 is the body, line 2 a note
show_body() { echo "body: ${1%%$'\n'*}"; [ "$1" != "${1%%$'\n'*}" ] && echo "${1#*$'\n'}"; return 0; }
# template-gbr: the template for a guaranteed flow (what it can and cannot carry: provision/AF-GAPS.md)
template_gbr() {
  local out
  [ $# -ge 3 ] && [ $# -le 4 ] || { echo "usage: rig.sh template-gbr <name> <max Mbit/s> <guaranteed Mbit/s> [qosReference]"; return 2; }
  out=$(python3 -I $PROV/provision.py gbr "$@") || return 2
  show_body "$out"; [ -n "$RIG_DRY" ] && { echo "RIG_DRY: not sent"; return 0; }
  tpl_send "$1" "${out%%$'\n'*}"
}
# template-rm <name>: destroys the template of that externalReference (the demo tiers need Standard and Premium, so they are protected)
template_rm() {
  local url id rc
  [ $# = 1 ] || { echo "usage: rig.sh template-rm <name>"; return 2; }
  python3 -I $PROV/provision.py name "$1" || return 2
  case "$1" in Standard|Premium|HD|BDT) [ -n "$RIG_FORCE" ] || { echo "refused: $1 belongs to the provisioning of the demos (RIG_FORCE=1 to remove it)"; return 2; };; esac
  [ -n "$RIG_DRY" ] && { echo "RIG_DRY: would DELETE the policy template $1"; return 0; }
  url=$(m1url) || return 1
  id=$(tpl_find "$url" "$1"); rc=$?
  case $rc in 0) ;; 1) echo "no policy template $1 in the session"; [ -n "$MISSING_OK" ] && return 0; return 1;; *) return 1;; esac
  m1req DELETE "$url/policy-templates/$id"; echo "policy template $1 DELETE $HTTP_CODE"; [ "$HTTP_CODE" = 204 ]
}
# bdt <start s from now> <duration s> <Mbit/s> <MB> | bdt off: the live Background Data Transfer window (template BDT-live, replaced when it exists)
bdt() {
  local out url asp
  if [ "$1" = off ] && [ $# = 1 ]; then MISSING_OK=1 template_rm BDT-live; return $?; fi
  [ $# = 4 ] || { echo "usage: rig.sh bdt <start s from now> <duration s (whole minutes)> <Mbit/s> <MB> | rig.sh bdt off"; return 2; }
  out=$(python3 -I $PROV/provision.py bdt "$@") || return 2
  show_body "$out"; [ -n "$RIG_DRY" ] && { echo "RIG_DRY: not sent"; return 0; }
  url=$(m1url) || return 1
  m1req GET "$url"; [ "$HTTP_CODE" = 200 ] || { echo "not sent: GET of the Provisioning Session gave $HTTP_CODE"; return 1; }
  asp=$(printf '%s' "$HTTP_BODY" | python3 -I $PROV/provision.py asp)
  [ -n "$asp" ] || { echo "not sent: the Provisioning Session has no aspId, and the AF cannot ask the PCF for a BDT policy without it (provision/README.md, PROPOSED-5gms-real.patch)"; return 1; }
  tpl_send BDT-live "${out%%$'\n'*}" replace
}

# service-url <url>: the intent of Project-Records evidence/service-url-intent-2026-11-17/run.sh (mode anon): the Media Session Handler's ServiceUrlActivity takes the URL, answers
# with an HTTP status as the activity result and logs "Service URL intent: HTTP <n>" (tag 5GMS-ServiceUrlActivity). The status is read from that log line, from the lines newer than the call (phone clock).
# Which ServiceUrlActivity (tooling choice, not from a spec): RIG_SERVICE_URL_COMPONENT=<package>/<activity class> if set; else the one embedded in the sample app (the single app setup:
# the app embeds the Media Session Handler library, no second app) when the sample app is installed, also when the standalone Media Session Handler is installed too; else the standalone one.
# Both log the same line with the same tag. The component used is printed ("Service URL component: ...").
# Exit status: 0 a status was read (also 501 or 502: they are answers), 1 none within SERVICE_URL_WAIT seconds (default 15), 2 not a Service URL of the form that the dashboard builds
# or a component that is not <package>/<class>.
SU_EMBEDDED=com.fivegmag.a5gmsdawareapplication/com.fivegmag.a5gmsmediasessionhandler.ServiceUrlActivity
SU_STANDALONE=com.fivegmag.a5gmsmediasessionhandler/.ServiceUrlActivity
service_url() {
  local u=$1 t0 i st comp how pk
  local re='^https?://launch\.3gppservices\.org/ms/[A-Za-z0-9._%-]+\?[A-Za-z0-9._~:/?%=&-]+$'
  [[ "$u" =~ $re ]] || { echo "not a Service URL for the service ms (characters outside the set that the dashboard builds)" >&2; return 2; }
  if [ -n "$RIG_SERVICE_URL_COMPONENT" ]; then
    [[ "$RIG_SERVICE_URL_COMPONENT" =~ ^[A-Za-z0-9._]+/[A-Za-z0-9._]+$ ]] || { echo "RIG_SERVICE_URL_COMPONENT must be <package>/<activity class> (letters, digits, dot, underscore)" >&2; return 2; }
    comp=$RIG_SERVICE_URL_COMPONENT; how="set by RIG_SERVICE_URL_COMPONENT"
  fi
  t0=$(adb shell date +%s 2> /dev/null | tr -d '\r'); [[ "$t0" =~ ^[0-9]+$ ]] || { echo "no answer from the phone (adb)" >&2; return 1; }
  if [ -z "$comp" ]; then
    pk=$(adb shell pm list packages 2> /dev/null | tr -d '\r')
    if grep -qx 'package:com.fivegmag.a5gmsdawareapplication' <<< "$pk"; then comp=$SU_EMBEDDED; how="embedded in the sample app (single app setup), auto-detected"
    elif grep -qx 'package:com.fivegmag.a5gmsmediasessionhandler' <<< "$pk"; then comp=$SU_STANDALONE; how="standalone Media Session Handler, auto-detected (the sample app is not installed)"
    else comp=$SU_STANDALONE; how="standalone Media Session Handler, default (neither package found on the phone)"; fi
  fi
  echo "Service URL component: $comp ($how)"
  adb shell am start -W -a android.intent.action.VIEW -d "'$u'" -n $comp > $RUN/service-url.am 2>&1
  for i in $(seq 1 ${SERVICE_URL_WAIT:-15}); do
    st=$(adb logcat -d -v epoch -s 5GMS-ServiceUrlActivity:I 2> /dev/null | tr -d '\r' | awk -v t=$t0 '$1+0 >= t && /Service URL intent: HTTP [0-9][0-9][0-9]$/ {s=$NF} END {print s}')
    [ -n "$st" ] && { echo "Service URL intent: HTTP $st"; return 0; }
    sleep 1
  done
  echo "Service URL intent: no status in ${SERVICE_URL_WAIT:-15} s (see $RUN/service-url.am)"; return 1
}

mark() { echo "$(date +%s),$1" >> $RUN/$(cat $RUN/label 2>/dev/null || echo current).events; echo "$(date +%T) $1"; }

# RIG_LOADEMU_URL (for example http://localhost:8091/api): the downlink load comes from loademu-dashboard (profile tcp-serve on the UPF address, port 5003, the phone connects to it
# as before) instead of rated-load.py; the uplink load always comes from rated-load.py
loademu_dl() {   # <Mbit/s>: create or update the profile rig-dl-<rate>, set the target settings, apply it; the phone's connection is renewed by the caller
  local r=$1 n=rig-dl-${1//./p} ue; ue=$(ue_ip); [ -n "$ue" ] || { echo "no UE address" >&2; return 1; }
  curl -s -m 10 -X POST $RIG_LOADEMU_URL/settings -H 'content-type: application/json' -d "{\"target\":\"$ue\",\"bind\":\"$UPF\",\"target_port\":\"5003\",\"netns\":\"$NS\"}" > /dev/null &&
  curl -s -m 10 -X POST $RIG_LOADEMU_URL/profiles -H 'content-type: application/json' -d "{\"name\":\"$n\",\"description\":\"5gms-demo downlink load\",\"protocol\":\"tcp-serve\",\"shape\":\"constant\",\"rate_mbit\":$r,\"port\":5003}" > /dev/null &&
  curl -s -m 10 -X POST $RIG_LOADEMU_URL/apply -H 'content-type: application/json' -d "{\"profile\":\"$n\"}" > /dev/null
}
loademu_clear() { [ -n "$RIG_LOADEMU_URL" ] && curl -s -m 10 -X POST $RIG_LOADEMU_URL/clear > /dev/null; }
# load <dl|ul|both> <Mbit/s> [seconds]: rated traffic through the phone's session; the server in the core namespace paces it, and a second call only changes the rate
load() {
  if [ "$1" = off ]; then
    echo 0 > $RUN/load.dl; echo 0 > $RUN/load.ul; loademu_clear; timeout 10 adb shell "pkill -f '[n]c $UPF 500[34]'" > /dev/null 2>&1; mark load-off; return
  fi
  if [ "$1" = stop ]; then   # also ends the server in the core namespace (it exits when load.dl says quit)
    echo quit > $RUN/load.dl; echo 0 > $RUN/load.ul; loademu_clear; timeout 10 adb shell "pkill -f '[n]c $UPF 500[34]'" > /dev/null 2>&1; mark load-stop; return
  fi
  local d=$1 r=$2 secs=${3:-600}
  client() { adb shell "ps -A -o ARGS | grep -q '[n]c $UPF $1'" || { adb shell "timeout $secs nc $UPF $1 $2" > /dev/null 2>&1 & }; }
  if [ -n "$RIG_LOADEMU_URL" ] && [ "$d" = dl ]; then   # downlink only: loademu serves the load; with an uplink load rated-load.py serves both (it owns port 5003 too)
    timeout 10 adb shell "pkill -f '[n]c $UPF 5003'" > /dev/null 2>&1   # a changed rate restarts the profile, so the phone's old connection ends
    loademu_dl $r || return 1
    sleep 1; client 5003 "> /dev/null"; echo $r > $RUN/load.dl; mark "load-$d-$r"; return
  fi
  [ "$(cat $RUN/load.dl 2> /dev/null)" = quit ] && echo 0 > $RUN/load.dl   # a left-over quit from load stop would end the new server at once
  core ss -lnt 2> /dev/null | grep -q ':5003 ' && core ss -lnt 2> /dev/null | grep -q ':5004 ' || {
    setsid nohup sudo -n ip netns exec $NS python3 $D/rated-load.py $RUN > $RUN/rated.log 2>&1 < /dev/null & sleep 2
    core ss -lnt 2> /dev/null | grep -q ':5004 ' || { echo "rated-load.py did not start:"; tail -3 $RUN/rated.log; return 1; }
  }
  [ $d != ul ] && { echo $r > $RUN/load.dl; client 5003 "> /dev/null"; }
  [ $d != dl ] && { echo $r > $RUN/load.ul; client 5004 "< /dev/zero"; }
  mark "load-$d-$r"
}

# cap <Mbit/s>|off: an emulated smaller cell: the downlink on ogstun is shaped in the core namespace (the uplink is not); replaces a root qdisc that is already there
cap() {
  if [ "$1" = off ]; then core tc qdisc del dev $TUN root 2> /dev/null; mark cap-off
  else core tc qdisc replace dev $TUN root tbf rate ${1}mbit burst 64kb latency 100ms && mark "cap-$1"; fi
}

# watch [label]: one line per second, the phone's rate through the UPF (ogstun counters in the core namespace) and the load set; with a label the samples
# go to run/<label>.csv in the format of rate.sh, and mark writes run/<label>.events, so plot can draw the run (QUIET=1: no lines on screen)
watch() {
  local label=$1 f=/sys/class/net/$TUN/statistics
  [ -n "$label" ] && { echo $label > $RUN/label; : > $RUN/$label.csv; : > $RUN/$label.events; }
  touch $RUN/watch.run   # the loop in the core namespace ends by itself within a second once this file is removed
  core bash -c "d=\$(cat $f/tx_bytes); u=\$(cat $f/rx_bytes); while sleep 1 && [ -e $RUN/watch.run ]; do d2=\$(cat $f/tx_bytes); u2=\$(cat $f/rx_bytes); echo \$(date +%s) \$(( (d2-d)*8 )) \$(( (u2-u)*8 )); d=\$d2; u=\$u2; done" |
  while read t dl ul; do
    [ -n "$label" ] && printf '%s,%s,dl,%d.%03d\n%s,%s,ul,%d.%03d\n' $t $label $((dl/1000000)) $((dl%1000000/1000)) $t $label $((ul/1000000)) $((ul%1000000/1000)) >> $RUN/$label.csv
    [ -z "$QUIET" ] && printf '%s  down %3d.%02d  up %3d.%02d Mbit/s   load dl %s ul %s\n' "$(date -d @$t +%T)" $((dl/1000000)) $((dl%1000000/10000)) $((ul/1000000)) $((ul%1000000/10000)) "$(cat $RUN/load.dl 2>/dev/null || echo 0)" "$(cat $RUN/load.ul 2>/dev/null || echo 0)"
  done
}

# plot <label>: the png of a run with plot.py of this folder (its dashed limit line is fixed at 3 Mbit/s after activate and 5 after rec)
plot() { E2E_DIR=$RUN python3 $D/plot.py "$1" && echo "$RUN/$1.png"; }

# one step of a demo: the event is marked and the button is tapped (AUTO=0: the presenter taps it, then Enter), then the demo waits <seconds>
# pfcp <seconds> <file>: a PFCP capture in the core namespace that ends by itself (-G -W 1); timeout cannot stop tcpdump here. qer <file>: its QERs
pfcp() { core tcpdump -U -i any -G ${1:-60} -W 1 -w "$2" udp port 8805 > /dev/null 2>&1 & }   # -U: the file can be read while it runs (the dashboard's limit line)
qer() { python3 -I $D/pfcp-qer.py "$1"; }
# point <name>: choose a Service Operation Point in the app's spinner (press Operation points first; the dropdown items are CheckedTextView nodes)
point() {
  local f=$RUN/ui.xml xy
  uidump() { rm -f $f; adb shell rm -f /sdcard/ui.xml; adb shell uiautomator dump /sdcard/ui.xml > /dev/null 2>&1; adb pull /sdcard/ui.xml $f > /dev/null 2>&1; [ -s $f ] || { sleep 2; adb shell uiautomator dump /sdcard/ui.xml > /dev/null 2>&1; adb pull /sdcard/ui.xml $f > /dev/null 2>&1; }; }   # no stale file, one retry
  uiq() { python3 -I - $f "$@" <<'P'
import re,sys
x=open(sys.argv[1]).read(); mode=sys.argv[2]
for n in re.findall(r'<node ([^>]*)>',x):
    a=dict(re.findall(r'([\w-]+)="([^"]*)"',n)); m=re.match(r'\[(\d+),(\d+)\]\[(\d+),(\d+)\]',a.get('bounds',''))
    if not m: continue
    cx,cy=(int(m[1])+int(m[3]))//2,(int(m[2])+int(m[4]))//2
    if mode=='spinner' and a.get('resource-id','').endswith('policyPointSpinner'): print(cx,cy); break
    if mode=='item' and a.get('class','').endswith('CheckedTextView') and a.get('text')==sys.argv[3]: print(cx,cy); break
P
  }
  for try in 1 2 3; do uidump; xy=$(uiq spinner); [ -n "$xy" ] && break; adb shell input swipe 540 1300 540 1800 300; sleep 1; done   # tap-text scrolls the panel down, so scroll back up
  [ -n "$xy" ] || { echo "spinner not on screen: press Operation points first" >&2; return 1; }
  adb shell input tap $xy; sleep 2; uidump
  if [ "$1" = --list ]; then   # the open dropdown: its names on stdout, a screenshot, then the dropdown is closed again
    shot ${POINT_SHOT:-points-open}; python3 -I $D/repeat/demo_checks.py ui-items $f; mark points-listed > /dev/null; adb shell input keyevent KEYCODE_BACK; return 0
  fi
  xy=$(uiq item "$1"); [ -n "$xy" ] || { echo "point $1 is not in the list" >&2; adb shell input keyevent KEYCODE_BACK; return 1; }
  adb shell input tap $xy; mark "point-$1"
}
shot() { adb exec-out screencap -p > $RUN/$(cat $RUN/label 2> /dev/null || echo current)-$1.png; }   # shot <name>: the phone screen, for the rendition label
press() { local n=${3:-10} out; if [ "${AUTO:-1}" = 1 ]; then mark "$1"; out=$($D/tap-text.sh "$2"); echo "$out"; case "$out" in *"not found"*) echo "TAP FAILED: $2";; esac; else read -r -p "tap '$2' on the phone, then Enter " _; mark "$1"; fi; nap $((n-2)); shot "$1"; nap 2; }
need_ladder() { [ -e $R/ladder ] || { echo "not in ladder mode (flag file ladder missing): the templates Standard and Premium do not exist"; exit 1; }; }
cleanup() { trap '' INT TERM HUP; rm -f $RUN/watch.run; pkill -P $WATCH 2> /dev/null; kill $WATCH 2> /dev/null; load stop; rm -f $RUN/label; }
# a demo needs a phone in service: three airplane-mode toggles, else it stops (a demo run without service taps buttons that are not there)
phone_ready() {
  local i
  for i in 1 2 3; do
    [ "$(adb shell dumpsys telephony.registry | grep -m1 -o 'mDataRegState=[0-9]')" = mDataRegState=0 ] && return 0
    echo "phone out of service, airplane toggle $i"; adb shell cmd connectivity airplane-mode enable; sleep 4; adb shell cmd connectivity airplane-mode disable; sleep 40
  done
  echo "the phone has no service: restart the gNB (restart-gnb.sh gnb_x310_ocudu.yml) and run the demo again" >&2; return 1
}
start_run() { rm -f $RUN/watch.run; sleep 1.2; QUIET=1 watch "$1" & WATCH=$!; trap cleanup EXIT; trap 'exit 1' INT TERM HUP; sleep 3; }

# Dynamic Policy: no policy, Standard (3 Mbit/s), off again, then Premium (8 Mbit/s) in a new session; the app takes its point at launch, so Premium restarts it
# (TS 26.510 5.3.3.4 defines an update of the instance for a switch while playing; the client does not call it yet)
demo_policy() {
  need_ladder; local label=policy-$(date +%H%M); start_run $label; pfcp 420 $RUN/$label.pcap   # the PFCP capture that the plot reads the QER limit from
  mark base; play Standard; nap 25
  press points "Operation points" 5
  press activate "Activate" 40
  press deactivate "Deactivate" 15
  mark premium-start; TARGET_DL="8 Mbps" play Premium; nap 20   # the launch target overrides the template (PFCP: 3 Mbps target gave an 3000 kbit/s QER under Premium)
  press points "Operation points" 5
  press premium "Activate" 40
  press deactivate "Deactivate" 10
  plot $label
}

# Dynamic Policy tiers in one session (needs the APK with the point selector and detail_point_targets): Standard at 3 Mbit/s, then Premium at 8 Mbit/s with another Activate
# (the session handler replaces the policy with PUT, TS 26.510 5.3.3.4)
demo_tiers() {
  need_ladder; local label=tiers-$(date +%H%M); start_run $label; pfcp 420 $RUN/$label.pcap   # the PFCP capture that the plot reads the QER limit from
  mark base; POINT_TARGETS="Standard=3 Mbps/1 Mbps;Premium=8 Mbps/1 Mbps" play Standard; nap 25
  press points "Operation points" 5
  press activate "Activate" 30
  point Premium || exit 1; nap 2
  press premium "Activate" 35
  press deactivate "Deactivate" 15
  plot $label
}

# Network Assistance: Premium template at a 3 Mbit/s target, a recommendation, 2 Mbit/s of competing load, then a delivery boost (the boost lasts the AF's boostPeriod, 20 s in the config)
demo_na() {
  need_ladder; local label=na-$(date +%H%M); start_run $label; pfcp 420 $RUN/$label.pcap   # the PFCP capture that the plot reads the QER limit from
  mark base; play Premium; nap 25   # the Premium template (8 Mbit/s ceiling) with the launch target of 3 Mbit/s: the boost has room to rise (PFCP: UpdateQER 3000 to 8000 kbit/s)
  press points "Operation points" 5
  press activate "Activate" 20
  press rec "Bit rate" 15
  load dl ${LOADRATE:-2} 600; nap 25
  press boost "Delivery boost" 5
  press rec2 "Bit rate" 12   # the player lifts its cap only from this reply (8 Mbit/s), not from the notification that follows the boost
  nap 15
  load off; nap 5
  press deactivate "Deactivate" 10
  echo "after Deactivate the QER of the Network Assistance session is set to the subscriber's 10 Mbit/s (PFCP), not removed; the specification is silent on it: close the player to end the session"
  plot $label
}

# ---- D3, D4, D5 (scripted; run on the rig, PASS (script) in Project-Records evidence/e2e-all-features-2026-11-24, D5 again in evidence/rehearsal-cmaf-l4s-qosmon-2026-11-30). The pass criteria are computed by repeat/demo_checks.py from the run's own files (run/<label>.*) and written to run/<label>.result
DC=$D/repeat/demo_checks.py
ptpl() { echo $M1/$(cat $R/log/real5gms.session)/policy-templates; }
tpl_ids() { local id; for id in $(session_tpl_ids); do core curl -s --http1.1 $(ptpl)/$id | python3 -I $DC tpl-line $id | awk '{print $1, $2}'; done; }
# tpl_dump <file>: one line per Policy Template at M1: id state externalReference downlink-Mbit/s (the collection lists only id and state, so each template is read)
tpl_dump() { local id out=$1.tmp; : > $out; for id in $(tpl_ids | cut -d' ' -f1); do core curl -s --http1.1 $(ptpl)/$id | python3 -I $DC tpl-line $id >> $out; done; mv $out $1; }
tpl_rm() { core curl -s -o /dev/null -w "policy template $1 removed: %{http_code}\n" --http1.1 -X DELETE $(ptpl)/$1; }
# verdict <label> <demo_checks.py args>: the criteria on screen and in run/<label>.result; the exit code is 1 on FAIL
verdict() { local label=$1; shift; python3 -I $DC "$@" > $RUN/$label.result; local rc=$?; cat $RUN/$label.result; return $rc; }
# removes the template NT_REF (default Ultra) that was not in the snapshot NT_BEFORE, so the AF is left as found; safe to call twice and on abort
newtier_cleanup() {
  [ -n "$NT_REF" ] && [ -s "$NT_BEFORE" ] || return 0
  local id; tpl_dump $NT_BEFORE.now
  for id in $(awk -v t=$NT_REF '$3==t {print $1}' $NT_BEFORE.now); do grep -q "^$id " $NT_BEFORE || tpl_rm $id; done
  rm -f $NT_BEFORE.now
}

# D3 What the provider set up: the Policy Templates at M1 (Standard 3, Premium 8 Mbit/s), then Operation points on the phone lists the same names. Nothing is changed at the AF. About 1.5 min.
demo_templates() {
  need_ladder; local label=templates-$(date +%H%M) rc=0 B; B=$RUN/$label; start_run $label
  mark base; tpl_dump $B.templates; mark templates-read; cat $B.templates
  POINT_TARGETS="Standard=3 Mbps/1 Mbps;Premium=8 Mbps/1 Mbps" play Standard; nap 25
  press points "Operation points" 5
  POINT_SHOT=points-open point --list > $B.points
  verdict $label check-templates --templates $B.templates --points $B.points || rc=1
  plot $label; exit $rc
}

# D4 A new tier appears: the provider adds Ultra (12 Mbit/s) at M1 while the app runs; Operation points lists it after the next press; Activate gives a 12 Mbit/s QER. The template is removed at the end
# (and on abort), so the AF is left as found. ULTRA=<Mbit/s> changes the rate. If the running app does not list Ultra after the press, the app is relaunched with `play Ultra` and the list is read again. About 3 min.
demo_newtier() {
  need_ladder; local label=newtier-$(date +%H%M) rc=0 B t=Ultra i m=${ULTRA:-12}; B=$RUN/$label; start_run $label; pfcp 300 $B.pcap; sleep 2
  tpl_dump $B.templates-before; [ -s $B.templates-before ] || { echo "no Policy Template read at M1: AF or session missing"; exit 1; }
  awk -v t=$t '$3==t {f=1} END {exit !f}' $B.templates-before && { echo "template $t exists already: not touching it"; exit 1; }
  NT_REF=$t; NT_BEFORE=$B.templates-before; trap 'trap "" INT TERM HUP; newtier_cleanup; cleanup' EXIT
  local pt="Standard=3 Mbps/1 Mbps;Premium=8 Mbps/1 Mbps;$t=$m Mbps/1 Mbps"
  mark base; POINT_TARGETS="$pt" play Standard; nap 25
  press points "Operation points" 5
  POINT_SHOT=points-before-open point --list > $B.points-before
  mark template-add; template $t $m
  for i in $(seq 1 20); do tpl_dump $B.templates-after; awk -v t=$t '$3==t && $2=="READY" {f=1} END {exit !f}' $B.templates-after && break; sleep 2; done   # the SAI lists a template only when it is READY
  mark template-ready
  press points2 "Operation points" 5
  POINT_SHOT=points-after-open point --list > $B.points-after
  if ! grep -qx $t $B.points-after; then
    mark relaunch; POINT_TARGETS="$pt" TARGET_DL="$m Mbps" play $t; nap 25
    press points3 "Operation points" 5
    POINT_SHOT=points-relaunch-open point --list > $B.points-after
  fi
  point $t; nap 2
  press ultra "Activate" 35
  press deactivate "Deactivate" 15
  newtier_cleanup; mark template-removed; tpl_dump $B.templates-final
  sleep 3; qer $B.pcap > $B.qers 2>&1
  verdict $label check-newtier --before $B.templates-before --after $B.templates-after --final $B.templates-final --points-before $B.points-before --points-after $B.points-after \
    --events $B.events --qers $B.qers --name $t --mbps $m || rc=1
  plot $label; exit $rc
}

# D5 A boost that ends: Premium template at a 3 Mbit/s target, 2 Mbit/s of competing load, one Delivery boost; the PFCP capture of the run must show UpdateQER up and then down 20 s +- 1 s later. About 3 min.
demo_boost() {
  need_ladder; local label=boost-$(date +%H%M) rc=0 B; B=$RUN/$label; start_run $label; pfcp 240 $B.pcap; sleep 2
  mark base; play Premium; nap 25   # as demo_na: the launch target of 3 Mbit/s under the 8 Mbit/s template, so the boost has room to rise
  press points "Operation points" 5
  press activate "Activate" 20
  press rec "Bit rate" 15
  load dl ${LOADRATE:-2} 600; nap 25
  press boost "Delivery boost" 5
  press rec2 "Bit rate" 12
  nap 10; mark boost-over   # at least 29 s after the tap: the boost (20 s) has ended
  load off; nap 5
  press deactivate "Deactivate" 10
  sleep 3; qer $B.pcap > $B.qers 2>&1
  verdict $label check-boost --qers $B.qers --events $B.events --csv $B.csv || rc=1
  echo "after Deactivate the QER of the Network Assistance session is set to the subscriber's 10 Mbit/s (PFCP), not removed: close the player to end the session"
  plot $label; exit $rc
}

# ---- Improved QoS, L4S: the UPF ECN-marks CE on the share of ECN-capable downlink packets that the NG-RAN reports as congestion. OCUDU sends no such report, so `l4s congest`
# sends the UL PDU SESSION INFORMATION frame of a gNB (a stand-in: say so). The marking in the UPF is real. Needs the flag file l4s and a stack started with it, so that the
# Policy Templates carry l4SEnablementPreference.
#   l4s probe [pfcp pcap]       TEID and QFI of the L4S QER (EML4S) from a PFCP capture that covers the Activate
#   l4s congest <percent>       the stand-in congestion report, 0 ends it (the UPF keeps the last value)
#   l4s ce <seconds>            CE share of the ECN-capable downlink packets on N3, measured with a capture: prints "CE <share %> <ECN-capable> <CE>"
#   l4s qmp <seconds>           the stand-in answer of a gNB to the QoS monitoring probes of the UPF (simulated gNB delay 4 ms down, 6 ms up)
#   l4s load <seconds>          ECN-capable TCP segments from the UPF address to the phone (the filter of the PCC rule is tcp from the UPF address to the UE)
L4S=${RIG_L4S_DIR:-$D/l4s}; N3IF=${RIG_N3_IF:-veth-core}; N3UPF=${RIG_N3_UPF:-10.200.0.2}; N3GNB=${RIG_N3_GNB:-10.200.0.1}; UEPFX=${RIG_UE_PREFIX:-10.45.}
ue_ip() { adb shell ip -4 addr 2> /dev/null | grep -o "inet ${UEPFX//./\\.}[0-9.]*" | head -1 | cut -d' ' -f2; }
# l4s_pick <eml4s|any> [capture]: "<UPF TEID> <QFI>" of a QER of the PFCP capture, else status 1. eml4s: the QER with the EML4S indication (the newest). any: the stand-in choice of
# l4s congest when there is none, the most recently created non-default QER (CreateQER, QFI other than 1, the QFI of the default QoS flow on this rig), with the UPF TEID of the PDR created after it.
l4s_pick() {
  local f=${2:-${L4S_PFCP:-$(ls -t $RUN/*.pcap 2> /dev/null | grep -v "/ce-" | head -1)}}; [ -s "$f" ] || { echo "no PFCP capture in $RUN" >&2; return 1; }   # L4S_PFCP: the capture of this demo; ce-*.pcap are N3 captures
  python3 -I $L4S/pfcp_probe.py "$f" 2> /dev/null | python3 -I -c '
import re, sys
mode = sys.argv[1]
qfi = teid = out = None
for l in sys.stdin:
    m = re.search(r"qfi=(\d+).*EML4S", l) if mode == "eml4s" else re.search(r"CreateQER .*qfi=(\d+)", l)
    if m and (mode == "eml4s" or m.group(1) != "1"): qfi, teid = m.group(1), None
    m = re.search(r"F-TEID (0x[0-9a-f]+)", l)
    if m and qfi and teid is None: teid = m.group(1); out = (teid, qfi)
if out: print(*out)
else: sys.exit(1)' "$1"
}
l4s_probe() { l4s_pick eml4s "$1"; }
# l4s congest <percent> [repeat s]: the stand-in for the congestion report of a gNB. Exit status 1, with the reason on stdout, when no QER is found or the frame was not sent.
l4s_congest() {
  local pct=${1:?percent} rep=${2:-0} te qf; read -r te qf < <(l4s_pick eml4s) || true
  if [ -z "$te" ]; then
    read -r te qf < <(l4s_pick any) || true
    [ -n "$te" ] && echo "QER without EML4S: QFI $qf (stand-in: the most recently created non-default QER and its UPF TEID $te; the Policy Template has no L4S preference)"
  fi
  [ -n "$te" ] || { echo "FAILED: no QER with a UPF TEID in the PFCP captures, nothing was sent (is the PFCP capture running, the policy active, the stack restarted?)"; return 1; }
  python3 -I $L4S/gtpu_congestion.py --teid $te --qfi $qf --dl $pct --target $N3UPF:2152 --bind $N3GNB --i-know-this-touches-the-rig $([ "$rep" -gt 0 ] && echo --repeat-for $rep --interval 2) || { echo "FAILED: the stand-in congestion frame was not sent"; return 1; }
  mark "congestion-$pct"
}
l4s_ce() {
  local s=${1:-10} f=$RUN/ce-$(date +%H%M%S).pcap
  core tcpdump -U -i $N3IF -s 200 -G $s -W 1 -w $f udp port 2152 > /dev/null 2>&1
  python3 -I $L4S/ecn_share.py $f --ue-prefix $UEPFX | python3 -I -c '
import re, sys
for l in sys.stdin:
    m = re.match(r"TOTAL dl pkts \d+, ECN-capable (\d+), CE (\d+), CE share ([\d.]+)%", l)
    if m: print("CE", m.group(3), m.group(1), m.group(2)); break
else: print("CE -- 0 0")'
}
l4s_load() {
  local ue=$(ue_ip); [ -n "$ue" ] || { echo "no UE address" >&2; return 1; }
  core python3 -I $L4S/ect_sender.py --proto tcp --src $UPF --target $ue:5005 --rate ${L4SRATE:-2} --seconds ${1:-60} --i-know-this-touches-the-rig
}
# a new PDU session: an earlier Network Assistance or Dynamic Policy session of the app stays on the old one (force-stopping the app does not end it) and, with the same filter and
# a lower precedence value, would take the traffic away from the rule of the next demo
reattach_phone() { adb shell cmd connectivity airplane-mode enable; sleep 4; adb shell cmd connectivity airplane-mode disable; sleep 45; phone_ready; }
l4s_teid() {   # the UPF Local F-TEID of the newest PFCP capture that has one
  local f te; for f in ${L4S_PFCP:+$L4S_PFCP} $(ls -t $RUN/*.pcap 2> /dev/null | grep -v '/ce-\|qmp'); do
    te=$(python3 -I $L4S/pfcp_probe.py "$f" 2> /dev/null | grep -o 'F-TEID 0x[0-9a-f]*' | tail -1 | cut -d' ' -f2); [ -n "$te" ] && { echo $te; return 0; }
  done; return 1
}
# the stand-in answer of a gNB to the QoS monitoring probes of the UPF (OCUDU unpacks the probe but sends no answer): the template must ask for QoS monitoring (flag file qosmon)
l4s_qmp() {
  local te; te=$(l4s_teid) || { echo "no UPF TEID in the PFCP captures" >&2; return 1; }
  core python3 -I $L4S/qmp_responder.py --teid $te --iface $N3IF --upf $N3UPF --gnb $N3GNB --seconds ${1:-30} --i-know-this-touches-the-rig | tail -1
}
l4s_cmd() { case "$1" in probe) l4s_probe "$2";; congest) l4s_congest "$2" "$3";; qmp) l4s_qmp "$2";; ce) l4s_ce "$2";; load) l4s_load "$2";; *) echo "l4s probe [pcap] | congest <percent> [repeat s] | ce <seconds> | load <seconds>"; return 1;; esac; }

# Improved QoS demo: Premium with L4S, ECN-capable traffic to the phone, then the stand-in congestion report. Prints the CE share before, during and after.
demo_l4s() {
  need_ladder; [ -e $R/l4s ] || { echo "flag file l4s missing: the Policy Templates have no l4SEnablementPreference (touch $R/l4s, restart the stack)"; exit 1; }
  local label=l4s-$(date +%H%M) B LP failed=; B=$RUN/$label; export PLAY_L4S=1; start_run $label; pfcp 400 $B.pcap; export L4S_PFCP=$B.pcap; sleep 2
  mark reattach; reattach_phone || exit 1
  mark base; TARGET_DL="8 Mbps" play Premium; nap 20
  press points "Operation points" 5
  press activate "Activate" 15
  l4s_load 80 > $B.sender.log 2>&1 & LP=$!
  nap 3; mark ce-before; l4s_ce 10 | tee $B.ce-before
  l4s_congest 30 || failed="$failed congestion-30"; nap 2; l4s_ce 12 | tee $B.ce-during
  l4s_congest 0 || failed="$failed congestion-0"; nap 2; l4s_ce 10 | tee $B.ce-after
  mark qmp; l4s_qmp 25 | tee $B.qmp
  wait $LP 2> /dev/null
  press deactivate "Deactivate" 10
  sleep 3; qer $B.pcap > $B.qers 2>&1; l4s_probe $B.pcap > $B.l4s 2>&1
  echo "the congestion report is a stand-in for a gNB (OCUDU sends none); the ECN marking in the UPF is real"
  plot $label
  # a failed stand-in step is not silent: the CE shares above then say nothing about congestion
  [ -z "$failed" ] || { echo "SUMMARY: FAILED step(s):$failed (stand-in congestion report not sent, see the lines marked FAILED above)"; exit 1; }
  echo "SUMMARY: all steps ran"
}

case "$1" in
  check) check;; play) play "$2";; tap) $D/tap-text.sh "$2";; templates) templates;; template) template "$2" "$3";; template-gbr) template_gbr "${@:2}";; template-rm) template_rm "${@:2}";; bdt) bdt "${@:2}";; service-url) service_url "$2";;
  load) load "$2" "$3" "$4";; cap) cap "$2";; mark) mark "$2";; watch) watch "$2";; plot) plot "$2";; shot) shot "$2";; point) point "$2";; pfcp) pfcp "$2" "$3";; qer) qer "$2";;
  l4s) l4s_cmd "${@:2}";;
  demo) phone_ready || exit 1; if declare -F demo_$2 > /dev/null; then demo_$2; else echo "demo policy | demo tiers | demo na | demo templates | demo newtier | demo boost | demo l4s"; exit 1; fi;;
  *) sed -n 2,8p $0;;
esac
