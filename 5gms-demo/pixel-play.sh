#!/bin/bash
# starts the sample application on the Pixel against the real 5GMS side (session id from log/real5gms.session) and presses Play
D=${RIG_DEMO_DIR:-$(cd "$(dirname "$0")" && pwd)}; R=${RIG_DIR:-$D}   # rig.sh runs this file through process substitution, so it passes its own folder   # ANDROID_SERIAL and RIG_DIR come from rig.sh or the environment
ID=$(cat $R/log/real5gms.session)
B=http://${RIG_UPF_IP:-10.45.0.1}:8080/m4d/provisioning-session-$ID
DASHEP='{"locator":"'$B'/manifest.mpd","contentType":"application/dash+xml","profiles":["urn:mpeg:dash:profile:isoff-live:2011"]}'
HLSEP='{"locator":"'$B'/master.m3u8","contentType":"application/vnd.apple.mpegurl"}'
case "${ENTRIES:-dash}" in hls) EPS=$HLSEP;; both) EPS=$HLSEP,$DASHEP;; *) EPS=$DASHEP;; esac
JSON='{"externalServiceId":"com.example.realnet","name":"real5g","entryPoints":['$EPS']}'
adb shell am force-stop com.fivegmag.a5gmsdawareapplication; adb logcat -c
adb shell "am start -n com.fivegmag.a5gmsdawareapplication/.DetailActivity -e detail_service_list_entry_json '$JSON' -e detail_m5_base_url http://${RIG_UPF_IP:-10.45.0.1}:7777/3gpp-maf-session-handling/v1/ -e detail_title real5g --ez detail_use_create_media_delivery_session ${CREATE:-true} -e detail_component_reference ${COMP:-HD} -e detail_target_downlink_bit_rate \"3 Mbps\" -e detail_target_uplink_bit_rate \"1 Mbps\" ${VOLUME:+--el detail_estimated_transfer_volume $VOLUME} ${APP_EXTRAS}" > /dev/null
sleep ${PLAY_WAIT:-5}; $D/tap-text.sh "Play"
