#!/usr/bin/env python3
# renditions.py <start epoch> <end epoch>: which video representations the phone fetched in the window, from the AS access log of the running stack
# (ladder of rt-media-origin-ladder.yaml: stream0 1080p 5.0M, stream1 720p 2.5M, stream2 540p 1.2M, stream3 360p 0.6M)
import collections, datetime, glob, os, re, sys
a, b = float(sys.argv[1]), float(sys.argv[2])
log = max(glob.glob('/tmp/tmp.*/as/access.log'), key=os.path.getmtime)
names = {'0': '1080p-5.0M', '1': '720p-2.5M', '2': '540p-1.2M', '3': '360p-0.6M'}
c = collections.Counter()
for l in open(log):
    m = re.search(r'\[(\d+/\w+/\d+:\d+:\d+:\d+) ([+-]\d{4})\].*"GET \S*chunk-stream([0-3])-\d+\.m4s', l)
    if not m or 'MediaStreamHandler' not in l: continue
    t = datetime.datetime.strptime(m[1] + ' ' + m[2], '%d/%b/%Y:%H:%M:%S %z').timestamp()
    if a <= t <= b: c[names[m[3]]] += 1
print('segments', ', '.join(f'{k} {v}' for k, v in sorted(c.items(), reverse=True)) or 'none')
