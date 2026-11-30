#!/bin/bash
# tap-text.sh "<button text>": finds the node with that text in a uiautomator dump and taps its centre;
# if it is not on screen, scrolls the panel down a little and looks again (up to 4 times)
for try in 1 2 3 4; do
rm -f /tmp/ui.xml; adb shell rm -f /sdcard/ui.xml; adb shell uiautomator dump /sdcard/ui.xml >/dev/null 2>&1; adb pull /sdcard/ui.xml /tmp/ui.xml >/dev/null 2>&1   # no stale dump after a failed one
python3 - "$1" <<'P' && exit 0
import re,sys,subprocess
x=open('/tmp/ui.xml').read()
for m in re.finditer(r'<node[^>]*text="([^"]*)"[^>]*bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"',x):
    if m[1]==sys.argv[1]:
        cx=(int(m[2])+int(m[4]))//2; cy=(int(m[3])+int(m[5]))//2
        if cy>2150: break
        subprocess.run(['adb','shell','input','tap',str(cx),str(cy)]); print('tapped',sys.argv[1],cx,cy); sys.exit(0)
sys.exit(1)
P
adb shell input swipe 540 1700 540 1300 300; sleep 1
done
echo "not found $1"; exit 1
