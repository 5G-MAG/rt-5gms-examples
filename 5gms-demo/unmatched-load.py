#!/usr/bin/env python3
# a paced downlink sender from 10.45.0.99 (not 10.45.0.1), so a policy filter on 10.45.0.1 does not match it; rate in Mbit/s from argv[1]
import os, socket, sys, time
r = float(sys.argv[1]) * 125000.0; CH = 1400
s = socket.socket(); s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1); s.bind((os.environ.get('RIG_LOAD_IP', '10.45.0.99'), 5005)); s.listen(1)
c, _ = s.accept(); credit, last = 0.0, time.time()
while True:
    time.sleep(0.02); now = time.time(); credit = min(credit + r * (now - last), r * 0.2 + CH); last = now
    while credit >= CH:
        try: c.sendall(b'\0' * CH)
        except OSError: sys.exit(0)
        credit -= CH
