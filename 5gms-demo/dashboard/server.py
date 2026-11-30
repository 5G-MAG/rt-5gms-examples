#!/usr/bin/env python3
# Demo dashboard of the 5GMS rig: a local page that runs the demo steps and the load emulator through rig.sh and shows the live rate.
# usage: python3 dashboard/server.py [--role demo|load] [--port 8190|8191] [--mock]     then open http://127.0.0.1:8190/ (demo) or :8191/ (load)
# Two roles of one server: demo runs the app and the scripted demos; load is the load emulator and the cell cap only (it needs the core, the gNB and an attached phone, nothing of the 5GMS stack).
# It listens on 127.0.0.1 only and runs a fixed list of rig.sh commands. --mock needs no rig, no phone and no sudo.
# --view-only: the page only shows the live rate; every control is refused (403), and the server runs no rig.sh, adb or capture of its own (only the 1 s counter read in the core namespace).
import argparse, ast, collections, glob, http.server, json, os, queue, random, re, signal, socketserver, struct, subprocess, sys, threading, time, zlib

HERE = os.path.dirname(os.path.abspath(__file__)); R = os.path.dirname(HERE); RUN = os.environ.get('DASH_RUN', R + '/run'); RIG = R + '/rig.sh'   # DASH_RUN: the tests use their own folder
ROLE = 'demo'; PFX = 'dash'   # set in main(); PFX names the files of this role in run/
LOAD_ACTS = ('load', 'load_off', 'cap', 'cap_off', 'stop_all', 'mark'); DEMO_ACTS = ('play', 'point', 'tap', 'stop_app', 'reattach', 'mark', 'demo', 'abort', 'pfcp', 'qers', 'l4s_congest', 'l4s_ce', 'l4s_load', 'qmp_answer')
def first_device():
    try: o = subprocess.run(['adb', 'devices'], capture_output=True, text=True, timeout=10).stdout.split('\n')[1:]
    except (OSError, subprocess.SubprocessError): return ''
    return next((l.split()[0] for l in o if l.endswith('\tdevice')), '')
SERIAL = os.environ.get('ANDROID_SERIAL') or first_device()
NS, TUN, UPF = os.environ.get('RIG_NETNS', 'core'), os.environ.get('RIG_TUN', 'ogstun'), os.environ.get('RIG_UPF_IP', '10.45.0.1')   # as in rig.sh
BUTTONS = ('Operation points', 'Background transfer', 'Activate', 'Deactivate', 'Status', 'Bit rate', 'Delivery boost')
POINTS = ('Standard', 'Premium')
TARGETS = 'Standard=3 Mbps/1 Mbps;Premium=8 Mbps/1 Mbps'
VIEW_ONLY = False
DEMOS = ('policy', 'tiers', 'na', 'templates', 'newtier', 'boost', 'l4s')   # the last three (D3, D4, D5) are scripted in rig.sh, not run on the rig yet
LOCK = threading.Lock()
S = {'samples': collections.deque(maxlen=1800), 'events': collections.deque(maxlen=300), 'load': {'dl': 0.0, 'ul': 0.0}, 'cap': None, 'status': {}, 'busy': '',
     'job': {'name': '', 'running': False, 'rc': None, 'log': []}, 'limits': [], 'seq': 0, 'mock': False, 'qers': '', 'pcap': '', 'stop': False, 'pending': 0, 'boot': int(time.time()),
     'm': {'playing': False, 'point': 'Standard', 'limit': None, 'boost_until': 0, 'cong': 0}, 'l4s': None, 'qm': None}
JOBQ = queue.Queue(); ACT = threading.Lock(); ADB = threading.Lock()

def env():
    e = dict(os.environ); e['ANDROID_SERIAL'] = SERIAL; return e

def event(text):
    with LOCK:
        S['seq'] += 1; S['events'].append([S['seq'], int(time.time()), text])
    if S['mock']: return
    try: open(RUN + '/%s.events' % PFX, 'a').write('%d,%s\n' % (time.time(), text.replace(',', ';').replace('\n', ' ')))
    except OSError: pass

def add_sample(t, dl, ul):
    if not (0 <= dl <= 1000 and 0 <= ul <= 1000): return   # a first sample of a failing counter
    with LOCK: S['samples'].append([t, round(dl, 3), round(ul, 3)])
    if S['mock']: return
    try: open(RUN + '/%s.csv' % PFX, 'a').write('%d,dash,dl,%.3f\n%d,dash,ul,%.3f\n' % (t, dl, t, ul))
    except OSError: pass

def rig(args, extra=None, timeout=120):
    e = env(); e.update(extra or {})
    p = subprocess.Popen([RIG] + args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=e, cwd=R, start_new_session=True)
    try: out, _ = p.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        try: os.killpg(p.pid, signal.SIGTERM)
        except OSError: pass
        try: p.communicate(timeout=5)
        except subprocess.TimeoutExpired: pass
        return 124, 'timed out'
    return p.returncode, (out or '').strip()

def adb(args, timeout=15, binary=False):
    try:
        p = subprocess.run(['adb', '-s', SERIAL] + args, capture_output=True, timeout=timeout)
        return p.returncode, (p.stdout if binary else p.stdout.decode(errors='replace'))
    except (subprocess.TimeoutExpired, OSError): return 124, b'' if binary else ''

# ---- sampler: the rate through the UPF, one sample per second (counters of ogstun in the core namespace; the loop ends when the flag file is removed)
def sampler_real():
    flag = RUN + '/%s.run' % PFX; f = '/sys/class/net/%s/statistics' % TUN; delay = 5
    while not S['stop']:
        open(flag, 'w').close()
        loop = ('d=$(cat %s/tx_bytes); u=$(cat %s/rx_bytes); while sleep 1 && [ -e %s ]; do d2=$(cat %s/tx_bytes); u2=$(cat %s/rx_bytes); '
                'echo $(date +%%s) $(( (d2-d)*8 )) $(( (u2-u)*8 )); d=$d2; u=$u2; done') % (f, f, flag, f, f)
        p = subprocess.Popen(['sudo', '-n', 'ip', 'netns', 'exec', NS, 'bash', '-c', loop], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        got = False
        for line in p.stdout:
            try: t, dl, ul = line.split(); add_sample(int(t), int(dl) / 1e6, int(ul) / 1e6); got = True
            except ValueError: pass
        p.wait(); delay = 5 if got else min(delay * 2, 60)
        if not S['stop']: event('rate sampler stopped, retrying in %d s' % delay); time.sleep(delay)

def sampler_mock():
    while not S['stop']:
        time.sleep(1); m = S['m']; now = time.time()
        video = random.uniform(3.5, 6.5) if m['playing'] else 0.0
        lim = m['limit']
        if m['boost_until'] > now: lim = 8
        dl = video + S['load']['dl']
        for cap in (lim, S['cap']):
            if cap is not None: dl = min(dl, cap * random.uniform(0.96, 1.03))
        add_sample(int(now), dl, 0.1 + S['load']['ul'] * 0.95 if S['load']['ul'] else 0.1)

# ---- limit in force: [time, downlink limit in Mbit/s or None] each time it changes
def set_limit(v):
    with LOCK:
        if S['limits'] and S['limits'][-1][1] == v: return
        S['limits'] = (S['limits'] + [[time.time(), v]])[-200:]

QERPY = os.path.join(R, 'pfcp-qer.py')   # the parser of rig.sh qer

def parse_qers(text, now):
    # the lines of pfcp-qer.py: "HH:MM:SS.mmm SessionModificationReq" then "    CreateQER {...}" / "UpdateQER {...}" / "RemoveQER ..." -> [[epoch, Mbit/s or None]]
    mid = time.mktime(time.strptime(time.strftime('%Y-%m-%d', time.localtime(now)), '%Y-%m-%d')); out = []; cur = None
    for line in text.splitlines():
        m = re.match(r'(\d\d):(\d\d):(\d\d\.\d+) (\w+)', line)
        if m:
            cur = mid + int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
            if cur > now + 120: cur -= 86400
            if not m.group(4).endswith('Req'): cur = None
            continue
        if cur is None: continue
        m = re.match(r'\s+(?:Create|Update)QER (\{.*\})', line)
        if m:
            try: v = ast.literal_eval(m.group(1))['MBR kbps(ul,dl)'][1] / 1000.0
            except (ValueError, SyntaxError, KeyError, IndexError, TypeError): continue
            if not out or out[-1][1] != v: out.append([cur, v])
        elif re.match(r'\s+RemoveQER', line):
            if not out or out[-1][1] is not None: out.append([cur, None])
    return out

def qm_last(path):
    # the last QoS Monitoring Report of the Session Report Requests of a PFCP capture (TS 29.244 clause 8.2.171): the measurement flags octet, then DL, UL and RT delay in ms; bit 4 is a failure
    try: d = open(path, 'rb').read()
    except OSError: return None
    def ies(b):
        i = 0
        while i + 4 <= len(b):
            t, l = struct.unpack('>HH', b[i:i + 4]); yield t, b[i + 4:i + 4 + l]; i += 4 + l
    off, out = 24, None
    while off + 16 <= len(d):
        ts, _, cl, _ = struct.unpack('<IIII', d[off:off + 16]); p = d[off + 16:off + 16 + cl]; off += 16 + cl
        if len(p) < 48 or p[20] >> 4 != 4: continue   # cooked capture (SLL2): the IPv4 header follows 20 octets
        u = p[20 + (p[20] & 15) * 4:]
        if len(u) < 12 or 8805 not in struct.unpack('>HH', u[:4]): continue
        pf = u[8:]; hl = 16 if pf[0] & 1 else 8
        if pf[1] != 56: continue
        for t, v in ies(pf[hl:]):
            if t != 214: continue
            for x, y in ies(v):
                if x != 247: continue
                m = dict(ies(y)); b = m.get(248, b'')
                if not b: continue
                r = {'t': ts, 'failure': bool(b[0] & 8)}; pos = 1
                for bit, k in ((1, 'dl'), (2, 'ul'), (4, 'rt')):
                    if b[0] & bit and pos + 4 <= len(b): r[k] = struct.unpack('>I', b[pos:pos + 4])[0]; pos += 4
                out = r
    return out

def limits_real():
    # a rolling PFCP capture in the core namespace (packet-buffered, ends by itself after 10 min), read every 2 s; a new file keeps the state of the old one
    f = None; started = 0; base = []
    while not S['stop']:
        now = time.time()
        if not f or now - started > 570:
            with LOCK: base = list(S['limits'])
            f = '%s/limits-%d.pcap' % (RUN, now); started = now; rig(['pfcp', '600', f], timeout=20)
            for old in sorted(glob.glob(RUN + '/limits-*.pcap'))[:-2]:
                try: os.remove(old)
                except OSError: pass
        try:
            p = subprocess.run([sys.executable, '-I', QERPY, f], capture_output=True, text=True, timeout=15)
            steps = [x for x in parse_qers(p.stdout, time.time()) if x[0] >= started - 1]
            with LOCK: S['limits'] = (base + steps)[-200:]
            q = subprocess.run([sys.executable, '-I', os.path.join(R, 'l4s', 'pfcp_probe.py'), f], capture_output=True, text=True, timeout=15)   # the QER Indications: EML4S is the ECN marking for L4S
            qs = [l for l in q.stdout.splitlines() if re.match(r'\s+(Create|Update)QER ', l)]
            with LOCK: S['l4s'] = ('EML4S' in qs[-1]) if qs else None
            with LOCK: S['qm'] = qm_last(f)
        except (subprocess.TimeoutExpired, OSError): pass
        for _ in range(2):
            if S['stop']: return
            time.sleep(1)

# ---- status: the pre-flight of rig.sh check and the radio state of the phone, every 10 s
def status_once():
    if S['mock']:
        st = {'core': True, 'gnb': True, 'adb': True, 'm5': True, 'origin': True, 'ladder': True, 'radio': 'IN_SERVICE', 'ping': True, 'session': 'mock'}
    else:
        rc, out = rig(['check'], timeout=40); st = {}
        for line in out.splitlines():
            m = re.match(r'(.+?)\s{2,}(.*)', line)
            if not m: continue
            k, v = m.group(1).strip(), m.group(2).strip()
            if k.startswith('sudo ip netns'): st['core'] = v == 'yes'
            elif k == 'gNB': st['gnb'] = v == 'running'
            elif k.startswith('phone'): st['adb'] = v == 'on adb'
            elif k == '5GMS session id': st['session'] = v
            elif k == 'listener :7777': st['m5'] = v == 'up'
            elif k == 'listener :8080': st['origin'] = v == 'up'
            elif k == 'demo mode': st['ladder'] = v.startswith('ladder')
        rc, out = adb(['shell', 'dumpsys telephony.registry'], timeout=15)
        m = re.search(r'mDataRegState=\d\((\w+)\)', out); st['radio'] = m.group(1) if m else 'unknown'
        rc, out = adb(['shell', 'ping -c 1 -W 2 ' + UPF], timeout=10); st['ping'] = rc == 0 and ' 0% packet loss' in out
    with LOCK: S['status'] = st

def status_loop():
    while not S['stop']:
        try:
            status_once()
            if not S['mock']: read_state()   # load and cap may have been set from the other dashboard
        except Exception as ex: event('status check failed: %s' % ex)
        for _ in range(10):
            if S['stop']: return
            time.sleep(1)

# ---- actions: one worker runs them one at a time; a scripted demo is a separate process and blocks the others
def worker():
    while not S['stop']:
        try: label, fn = JOBQ.get(timeout=1)
        except queue.Empty: continue
        with ACT: S['busy'] = label
        event(label + ' ...')
        try: msg = fn()
        except Exception as ex: msg = 'error: %s' % ex
        event(label + ': ' + (msg or 'done'))
        with ACT: S['busy'] = ''; S['pending'] -= 1

def demo_flag():
    return RUN + '/demo.running'

def demo_elsewhere():
    # the flag of the demo dashboard holds its pid; a flag left by a dead server does not count
    try: pid = int(open(demo_flag()).read().strip()); os.kill(pid, 0); return True
    except (OSError, ValueError): return False

def enqueue(label, fn):
    with ACT:
        if S['job']['running']: return False, 'a scripted demo is running'
        if ROLE == 'load' and demo_elsewhere(): return False, 'a scripted demo is running'
        S['pending'] += 1
    JOBQ.put((label, fn)); return True, 'queued'

def run_rig_action(args, extra=None, timeout=120, after=None):
    def fn():
        if S['mock']: time.sleep(0.4); r = (0, '')
        else: r = rig(args, extra, timeout)
        if after and r[0] == 0: after()   # the state shown follows only what worked
        return 'ok' if r[0] == 0 else 'rc %d %s' % (r[0], r[1][-200:])
    return fn

def run_rig_value(args, timeout=120, mock=None):
    # like run_rig_action, but the last output line of rig.sh goes into the event ("ok CE 29.3 3534 1036"): the page reads the CE share from it
    def fn():
        if S['mock']: time.sleep(0.4); return 'ok ' + mock() if mock else 'ok'
        r = rig(args, None, timeout)
        return ('ok ' + (r[1].strip().splitlines() or [''])[-1]) if r[0] == 0 else 'rc %d %s' % (r[0], r[1][-200:])
    return fn

def mock_ce():
    c = S['m']['cong']
    return 'CE %.1f 800 %d' % (c, int(8 * c))

def mock_tap(button):
    m = S['m']
    def f():
        if button == 'Activate': m['limit'] = 3 if m['point'] == 'Standard' else 8; set_limit(m['limit'])
        elif button == 'Deactivate': m['limit'] = None; m['boost_until'] = 0; set_limit(None)
        elif button == 'Delivery boost' and m['point'] == 'Premium':
            m['boost_until'] = time.time() + 20; set_limit(8)
            def back():
                time.sleep(20)
                if m['limit'] is not None and not S['stop']: set_limit(m['limit'])
            threading.Thread(target=back, daemon=True).start()
    return f

def start_demo(name):
    with ACT:
        if S['job']['running']: return False, 'a scripted demo is already running'
        if S['pending']: return False, 'wait until the queued actions are done'
        S['job'] = {'name': name, 'running': True, 'rc': None, 'log': []}
    event('scripted demo %s started' % name)
    job = S['job']
    if not S['mock']:
        try: open(demo_flag(), 'w').write(str(os.getpid()))
        except OSError: pass
    def run():
      try:
        if S['mock']:
            for i, line in enumerate(('base', 'points', 'activate', 'deactivate')):
                if not job['running']: break
                job['log'].append('mock step ' + line); time.sleep(2)
            job['rc'] = 0
        else:
            p = subprocess.Popen([RIG, 'demo', name], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env(), cwd=R, start_new_session=True)
            job['pid'] = p.pid
            for line in p.stdout: job['log'] = (job['log'] + [line.rstrip()])[-200:]
            job['rc'] = p.wait()
      except Exception as ex:
        job['log'].append('error: %s' % ex); job['rc'] = 1
      finally:
        job['running'] = False; event('scripted demo %s finished, rc %s' % (name, job['rc']))
        if not S['mock']:
            try: os.remove(demo_flag())
            except OSError: pass
    threading.Thread(target=run, daemon=True).start(); return True, 'started'

def abort_demo():
    j = S['job']
    if not j['running']: return False, 'no demo is running'
    if S['mock']: j['running'] = False; return True, 'aborted'
    try: os.killpg(j['pid'], signal.SIGTERM)
    except (OSError, KeyError): return False, 'could not signal the demo'
    return True, 'abort sent'

def num(d, key, lo, hi):
    v = float(d.get(key)); assert lo <= v <= hi, key; return v

def act(d):
    n = d.get('name'); m = S['m']
    if n not in (LOAD_ACTS if ROLE == 'load' else DEMO_ACTS): return False, 'not available on this dashboard'
    if n == 'load':
        dr = d.get('dir'); assert dr in ('dl', 'ul', 'both'); r = num(d, 'rate', 0, 30)
        def after():
            if dr != 'ul': S['load']['dl'] = r
            if dr != 'dl': S['load']['ul'] = r
        return enqueue('load %s %g Mbit/s' % (dr, r), run_rig_action(['load', dr, '%g' % r, '3600'], after=after))
    if n == 'load_off':
        def after(): S['load'].update(dl=0.0, ul=0.0)
        return enqueue('load off', run_rig_action(['load', 'off'], after=after))
    if n == 'cap':
        r = num(d, 'rate', 1, 40)
        def after(): S['cap'] = r
        return enqueue('cap %g Mbit/s' % r, run_rig_action(['cap', '%g' % r], after=after))
    if n == 'cap_off':
        def after(): S['cap'] = None
        return enqueue('cap off', run_rig_action(['cap', 'off'], after=after))
    if n == 'stop_all':
        def fn():
            if not S['mock']: rig(['load', 'off']); rig(['cap', 'off'])
            S['load'].update(dl=0.0, ul=0.0); S['cap'] = None; return 'load and cap off'
        return enqueue('stop load and cap', fn)
    if n == 'play':
        p = d.get('point'); assert p in POINTS; plain = d.get('plain') is True   # plain: no launch targets, as demo na does
        def after():
            m.update(playing=True, point=p, limit=None, boost_until=0)
            if S['mock']: set_limit(None)
        return enqueue('launch the app with %s' % p, run_rig_action(['play', p], extra=None if plain else {'POINT_TARGETS': TARGETS}, timeout=120, after=after))
    if n == 'point':
        p = d.get('point'); assert p in POINTS
        def after(): m['point'] = p
        return enqueue('select %s in the app' % p, run_rig_action(['point', p], after=after))
    if n == 'tap':
        b = d.get('button'); assert b in BUTTONS
        return enqueue('tap %s' % b, run_rig_action(['tap', b], after=mock_tap(b) if S['mock'] else None))
    if n == 'stop_app':
        def fn():
            if not S['mock']: adb(['shell', 'am', 'force-stop', 'com.fivegmag.a5gmsdawareapplication'])
            m.update(playing=False, limit=None, boost_until=0)
            if S['mock']: set_limit(None)
            return 'closed'
        return enqueue('close the app', fn)
    if n == 'reattach':
        def fn():
            if not S['mock']:
                adb(['shell', 'cmd', 'connectivity', 'airplane-mode', 'enable']); time.sleep(4)
                for _ in range(3):
                    if adb(['shell', 'cmd', 'connectivity', 'airplane-mode', 'disable'])[0] == 0: break
                    time.sleep(2)
                time.sleep(45)
            status_once(); return 'radio %s' % S['status'].get('radio')
        return enqueue('re-attach the phone (about 50 s)', fn)
    if n == 'mark':
        t = str(d.get('text', ''))[:40]; assert re.fullmatch(r'[A-Za-z0-9 _-]+', t); event('mark: ' + t); return True, 'marked'
    if n == 'demo':
        assert d.get('demo') in DEMOS; return start_demo(d['demo'])
    if n == 'l4s_congest':   # a stand-in for the congestion report of a gNB: say so on the page
        pct = num(d, 'pct', 0, 100)
        def after(): S['m']['cong'] = pct
        return enqueue('simulated congestion report %g %%' % pct, run_rig_action(['l4s', 'congest', '%g' % pct], after=after))
    if n == 'l4s_ce':
        secs = int(num(d, 'secs', 3, 30)); return enqueue('l4s ce %d s' % secs, run_rig_value(['l4s', 'ce', str(secs)], timeout=secs + 40, mock=mock_ce))
    if n == 'qmp_answer':   # a stand-in for the answer of a gNB to the QoS monitoring probes of the UPF
        secs = int(num(d, 'secs', 5, 300))
        if S['mock']:
            with LOCK: S['qm'] = {'t': time.time(), 'failure': False, 'rt': 10}
        else: subprocess.Popen([RIG, 'l4s', 'qmp', str(secs)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=env(), cwd=R, start_new_session=True)
        event('simulated gNB answer to the QoS monitoring probes for %d s' % secs); return True, 'started'
    if n == 'l4s_load':   # ECN-capable traffic to the phone, in the background
        secs = int(num(d, 'secs', 5, 600))
        if not S['mock']: subprocess.Popen([RIG, 'l4s', 'load', str(secs)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=env(), cwd=R, start_new_session=True)
        event('ECN-capable load to the phone for %d s' % secs); return True, 'started'
    if n == 'abort': return abort_demo()
    if n == 'pfcp':
        f = '%s/dash-%d.pcap' % (RUN, time.time()); S['pcap'] = f
        return enqueue('PFCP capture for 5 minutes', run_rig_action(['pfcp', '300', f]) if not S['mock'] else (lambda: 'mock'))
    if n == 'qers':
        def fn():
            if S['mock']: S['qers'] = 'mock: CreateQER MBR (1000,3000)'; return 'ok'
            if not S['pcap']: return 'no capture started from here'
            rc, out = rig(['qer', S['pcap']], timeout=30)
            S['qers'] = '\n'.join(l for l in out.splitlines() if re.search(r'Req$|CreateQER|UpdateQER|RemoveQER', l))[-1500:] or 'nothing yet (the capture file is written when it ends)'
            return 'ok'
        return enqueue('read the QERs of the capture', fn)
    return False, 'unknown action'

# ---- the app log box and the phone screen
def applog():
    if S['mock']: return 'POLICY_ACTIVATED serviceOperationPointReference=%s (mock)' % S['m']['point']
    if S['busy'] or S['job']['running'] or not ADB.acquire(blocking=False): return 'The phone is busy with an action. Try again in a moment.'
    try:
        adb(['shell', 'rm', '-f', '/sdcard/dash.xml']); adb(['shell', 'uiautomator', 'dump', '/sdcard/dash.xml'], timeout=20)
        rc, x = adb(['shell', 'cat', '/sdcard/dash.xml'], timeout=15)
    finally: ADB.release()
    m = re.search(r'resource-id="[^"]*policyLog"[^>]*text="([^"]*)"|text="([^"]*)"[^>]*resource-id="[^"]*policyLog"', x)
    if not m: return 'The log box is not on the screen. Scroll the phone panel down, or tap Status.'
    import html
    return html.unescape(m.group(1) or m.group(2)).replace('&#10;', '\n')

def mock_png():
    w, h = 270, 600
    rows = b''.join(b'\x00' + bytes(v for x in range(w) for v in (30 + y // 10, 40 + x // 8, 70)) for y in range(h))
    def chunk(t, data): c = struct.pack('>I', len(data)) + t + data; return c + struct.pack('>I', zlib.crc32(t + data) & 0xffffffff)
    return b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 2, 0, 0, 0)) + chunk(b'IDAT', zlib.compress(rows)) + chunk(b'IEND', b'')

class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def ok_host(self):
        h = self.headers.get('Host', '').split(':')[0]; return h in ('127.0.0.1', 'localhost')
    def send(self, code, body, ctype='application/json', extra=None):
        if isinstance(body, str): body = body.encode()
        self.send_response(code); self.send_header('Content-Type', ctype); self.send_header('Content-Length', str(len(body))); self.send_header('Cache-Control', 'no-store')
        self.end_headers(); self.wfile.write(body)
    def do_GET(self):
        sf = self.headers.get('Sec-Fetch-Site'); nav = self.path.split('?')[0] == '/' and self.headers.get('Sec-Fetch-Mode') == 'navigate'  # the link from the other dashboard (other port) is same-site
        if not self.ok_host() or sf not in (None, 'same-origin', 'none') and not (nav and sf == 'same-site'): return self.send(403, 'bad host', 'text/plain')
        u = self.path.split('?')[0]; q = dict(x.split('=', 1) for x in self.path.split('?', 1)[1].split('&') if '=' in x) if '?' in self.path else {}
        if u == '/': return self.send(200, open(HERE + ('/load.html' if ROLE == 'load' else '/index.html'), 'rb').read(), 'text/html; charset=utf-8')
        if u == '/api/state':
            since = int(q.get('since', 0)) if q.get('since', '0').isdigit() else 0; ev = int(q.get('ev', 0)) if q.get('ev', '0').isdigit() else 0
            with LOCK:
                d = {'now': int(time.time()), 'mock': S['mock'], 'samples': [s for s in S['samples'] if s[0] > since][-1800:], 'events': [e for e in S['events'] if e[0] > ev],
                     'load': S['load'], 'cap': S['cap'], 'status': S['status'], 'busy': S['busy'] or ('queued' if S['pending'] else ''), 'boot': S['boot'], 'job': {k: S['job'][k] for k in ('name', 'running', 'rc')} | {'log': S['job']['log'][-12:]},
                     'qers': S['qers'], 'qm': S['qm'], 'l4s': (S['m']['limit'] is not None and S['m']['point'] == 'Premium') if S['mock'] else (S['l4s'] if S['limits'] and S['limits'][-1][1] is not None else None), 'limits': S['limits'][-60:], 'role': ROLE, 'view_only': VIEW_ONLY, 'demo_running': ROLE == 'load' and demo_elsewhere(), 'demos': list(DEMOS)}
            return self.send(200, json.dumps(d))
        if VIEW_ONLY and u in ('/api/shot', '/api/applog'): return self.send(403, 'view only', 'text/plain')
        if ROLE == 'load' and u in ('/api/shot', '/api/applog'): return self.send(404, 'not found', 'text/plain')
        if u == '/api/shot':
            if S['mock']: return self.send(200, mock_png(), 'image/png')
            if S['busy'] or S['job']['running'] or not ADB.acquire(blocking=False): return self.send(503, 'busy', 'text/plain')
            try: rc, png = adb(['exec-out', 'screencap', '-p'], timeout=12, binary=True)
            finally: ADB.release()
            return self.send(200, png, 'image/png') if rc == 0 and png[:4] == b'\x89PNG' else self.send(503, 'no screen', 'text/plain')
        if u == '/api/applog': return self.send(200, applog(), 'text/plain; charset=utf-8')
        self.send(404, 'not found', 'text/plain')
    def do_POST(self):
        if not self.ok_host() or self.headers.get('X-Dash') != '1': return self.send(403, 'forbidden', 'text/plain')
        if VIEW_ONLY: return self.send(403, json.dumps({'ok': False, 'msg': 'view only: the controls are disabled'}))
        try:
            n = int(self.headers.get('Content-Length', 0)); assert 0 <= n <= 4096
            d = json.loads(self.rfile.read(n) or b'{}'); ok, msg = act(d)
        except (ValueError, AssertionError, TypeError, KeyError, AttributeError): return self.send(400, json.dumps({'ok': False, 'msg': 'bad request'}))
        self.send(200, json.dumps({'ok': ok, 'msg': msg}))

class T(socketserver.ThreadingMixIn, http.server.HTTPServer): daemon_threads = True; allow_reuse_address = True

def read_state():
    for k, f in (('dl', 'load.dl'), ('ul', 'load.ul')):
        try: v = open(RUN + '/' + f).read().strip(); S['load'][k] = float(v) if v not in ('', 'quit') else 0.0
        except (OSError, ValueError): pass
    try:
        p = subprocess.run(['sudo', '-n', 'ip', 'netns', 'exec', NS, 'tc', 'qdisc', 'show', 'dev', TUN], capture_output=True, text=True, timeout=10)
        m = re.search(r'tbf .*?rate ([\d.]+)Mbit', p.stdout); S['cap'] = float(m.group(1)) if m else None
    except (subprocess.TimeoutExpired, OSError): pass

def main():
    global ROLE, PFX, VIEW_ONLY
    ap = argparse.ArgumentParser(); ap.add_argument('--role', choices=('demo', 'load'), default='demo'); ap.add_argument('--port', type=int); ap.add_argument('--mock', action='store_true'); ap.add_argument('--view-only', action='store_true'); a = ap.parse_args()
    VIEW_ONLY = a.view_only; ROLE = a.role; PFX = 'dash' if ROLE == 'demo' else 'dashload'; a.port = a.port or (8190 if ROLE == 'demo' else 8191)
    S['mock'] = a.mock; os.makedirs(RUN, exist_ok=True)
    srv = T(('127.0.0.1', a.port), H)   # bind first: a port in use ends here, before any thread or flag file
    if not a.mock and not VIEW_ONLY: read_state()
    def guard(fn):
        def g():
            try: fn()
            except Exception as ex: event('%s crashed: %s' % (fn.__name__, ex))
        return g
    threads = (sampler_mock if a.mock else sampler_real,) if VIEW_ONLY else (worker, status_loop, sampler_mock if a.mock else sampler_real) + ((limits_real,) if ROLE == 'demo' and not a.mock else ())
    for f in threads: threading.Thread(target=guard(f), daemon=True).start()
    def bye(*_):
        S['stop'] = True
        j = S['job']
        if j.get('running') and j.get('pid'):
            try: os.killpg(j['pid'], signal.SIGTERM)
            except OSError: pass
        if not S['mock']:
            for f in (RUN + '/%s.run' % PFX, demo_flag() if ROLE == 'demo' else None):   # the loop in the core namespace ends within a second
                if not f: continue
                try: os.remove(f)
                except OSError: pass
        os._exit(0)
    signal.signal(signal.SIGINT, bye); signal.signal(signal.SIGTERM, bye); signal.signal(signal.SIGHUP, bye)
    print('%s dashboard on http://127.0.0.1:%d/%s' % (ROLE, a.port, ('  (mock mode)' if a.mock else '') + ('  (view only)' if VIEW_ONLY else '')), flush=True)
    srv.serve_forever()

main()
