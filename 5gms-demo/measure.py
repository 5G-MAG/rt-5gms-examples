#!/usr/bin/env python3
# measure.py <seconds>: mean rate in kbit/s of the video flow (origin port 8080) and the unmatched load flow (10.45.0.99:5005) towards the phone,
# from the bytes_acked of each connection in the core namespace; a connection that appears or ends in the window counts only for the bytes it acked while seen
import os, re, subprocess, sys, time
secs = int(sys.argv[1])

def snap():
    out = subprocess.run(['sudo', '-n', 'ip', 'netns', 'exec', os.environ.get('RIG_NETNS', 'core'), 'ss', '-tin'], capture_output=True, text=True).stdout.splitlines()
    conns, head = {}, None
    for l in out:
        m = re.match(r'[A-Z-]+\s+\d+\s+\d+\s+(\S+)\s+(\S+)', l)
        if m: head = (m[1], m[2]); continue
        b = re.search(r'bytes_acked:(\d+)', l)
        if b and head:
            conns[head] = int(b[1]); head = None
    return conns

def kind(k):
    if k[0].endswith(':8080'): return 'video'
    if k[0] == os.environ.get('RIG_LOAD_IP', '10.45.0.99') + ':5005': return 'load'

tot = {'video': 0, 'load': 0}; prev = snap(); t0 = time.time()
for _ in range(secs):
    time.sleep(1); cur = snap()
    for k, v in cur.items():
        n = kind(k)
        if n: tot[n] += max(0, v - prev.get(k, 0))
    prev = cur
dt = time.time() - t0
print('video %6d kbit/s   load %6d kbit/s' % (tot['video'] * 8 / dt / 1000, tot['load'] * 8 / dt / 1000))
