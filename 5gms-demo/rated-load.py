#!/usr/bin/env python3
# rated test traffic in the core namespace: port 5003 sends to the phone (downlink), port 5004 reads from the phone (uplink), each connection at a set rate
# the rate in Mbit/s is read from <run dir>/load.dl and <run dir>/load.ul every 20 ms, so rig.sh changes it while the phone stays connected; 0 pauses
# usage: sudo ip netns exec core python3 rated-load.py <run dir>
import os, socket, sys, threading, time
RUN = sys.argv[1] if len(sys.argv) > 1 else os.path.dirname(os.path.abspath(__file__)) + '/run'
ADDR, DOWN, UP, CHUNK = os.environ.get('RIG_UPF_IP', '10.45.0.1'), 5003, 5004, 1400

def rate(name):
    try:
        s = open(RUN + '/' + name).read().strip()
        if s == 'quit': os._exit(0)   # rig.sh load stop
        return float(s or 0) * 125000.0   # bytes per second
    except (OSError, ValueError): return 0.0

def pace(c, name, move):
    # credit grows with the rate and is capped at 0.2 s, so a pause or a change of rate never ends in a burst
    credit, last = 0.0, time.time()
    while True:
        time.sleep(0.02)
        now = time.time(); r = rate(name)
        credit = min(credit + r * (now - last), r * 0.2 + CHUNK); last = now
        while credit >= CHUNK:
            if not move(c): return
            credit -= CHUNK

def send(c):
    try: c.sendall(b'\0' * CHUNK); return True
    except OSError: return False

def read(c):
    try: return bool(c.recv(CHUNK))   # reading slowly lets TCP flow control hold the phone to the rate
    except socket.timeout: return True
    except OSError: return False

def serve(port, name, move):
    s = socket.socket(); s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1); s.bind((ADDR, port)); s.listen(5)
    while True:
        c, _ = s.accept(); c.settimeout(5)
        threading.Thread(target=lambda c=c: (pace(c, name, move), c.close()), daemon=True).start()

threading.Thread(target=serve, args=(DOWN, 'load.dl', send), daemon=True).start()
threading.Thread(target=serve, args=(UP, 'load.ul', read), daemon=True).start()
while True:
    time.sleep(0.5); rate('load.dl')   # also ends the server when the rate file says quit, with no connection open
