#!/usr/bin/env python3
# Demo dashboard of the 5GMS rig: a local page that runs the demo steps and the load emulator through rig.sh and shows the live rate.
# usage: python3 dashboard/server.py [--role demo|load] [--port 8190|8191] [--mock] [--portal-url http://localhost:8000]     then open http://127.0.0.1:8190/ (demo) or :8191/ (load)
# Two roles of one server: demo runs the app and the scripted demos; load is the load emulator, the cell cap and the Scenario panel, the one place that controls the overload scenario (it needs the core, the gNB and an attached phone, nothing of the 5GMS stack).
# It listens on 127.0.0.1 only and runs a fixed list of rig.sh commands. --mock needs no rig, no phone and no sudo.
# The load page also shows the stored rig measurements (studies from RIG_STUDIES_DIR, default <RIG_DIR>/studies), read only; see studies.py.
# --view-only: the page only shows the live rate; every control is refused (403), and the server runs no rig.sh, adb or capture of its own (only the 1 s counter read in the core namespace).
import argparse, ast, calendar, collections, decimal, glob, http.server, json, os, queue, random, re, signal, socketserver, struct, subprocess, sys, threading, time, urllib.parse, zlib

HERE = os.path.dirname(os.path.abspath(__file__)); R = os.path.dirname(HERE); RUN = os.environ.get('DASH_RUN', R + '/run'); RIG = R + '/rig.sh'   # DASH_RUN: the tests use their own folder
RIGDIR = os.environ.get('RIG_DIR', R)   # as in rig.sh: the folder with the flag files (l4s, qosmon)
import studies
STUDIES_DIR = os.environ.get('RIG_STUDIES_DIR') or studies.default_folder(RIGDIR)   # rig measurements for the Studies section of the load page (read only): one folder for each study, default <rig folder>/studies
ROLE = 'demo'; PFX = 'dash'   # set in main(); PFX names the files of this role in run/
LOAD_ACTS = ('load', 'load_off', 'cap', 'cap_off', 'stop_all', 'mark', 'scn_mode', 'scn_start', 'scn_stop', 'scn_ce', 'scn_congest'); DEMO_ACTS = ('play', 'point', 'tap', 'stop_app', 'reattach', 'mark', 'demo', 'abort', 'pfcp', 'qers', 'l4s_congest', 'l4s_ce', 'l4s_load', 'qmp_answer', 'l4s_load_stop', 'qmp_stop', 'premium_on', 'premium_off', 'service_url', 'bdt_create', 'bdt_off')
def first_device():
    try: o = subprocess.run(['adb', 'devices'], capture_output=True, text=True, timeout=10).stdout.split('\n')[1:]
    except (OSError, subprocess.SubprocessError): return ''
    return next((l.split()[0] for l in o if l.endswith('\tdevice')), '')
SERIAL = os.environ.get('ANDROID_SERIAL') or first_device()
NS, TUN, UPF = os.environ.get('RIG_NETNS', 'core'), os.environ.get('RIG_TUN', 'ogstun'), os.environ.get('RIG_UPF_IP', '10.45.0.1')   # as in rig.sh
BUTTONS = ('Operation points', 'Background transfer', 'Activate', 'Deactivate', 'Status', 'Bit rate', 'Delivery boost')
POINTS = ('Standard', 'Premium')
POINT_NAMES = POINTS + ('BDT-live',)   # `point` also selects the BDT window template that rig.sh bdt creates (bdt-live.sh does the same)
BDT_VOLUME = '--el detail_estimated_transfer_volume 500000'   # the intent extra that bdt-live.sh passes to the app (play), bytes
TARGETS = 'Standard=3 Mbps/1 Mbps;Premium=8 Mbps/1 Mbps'
VIEW_ONLY = False
DEMOS = ('policy', 'tiers', 'na', 'templates', 'newtier', 'boost', 'l4s', 'bdt-live', 'bdt-deactivate')   # the last three before l4s (D3, D4, D5) are scripted in rig.sh and have run on the rig: Project-Records evidence/e2e-all-features-2026-11-24 lists D3 and D4 "PASS (script)" and D5 "boost PASS (script)"; evidence/rehearsal-cmaf-l4s-qosmon-2026-11-30: "D5 boost that ends: PASS on all five checks"
SCRIPT_DEMOS = {'bdt-live': 'bdt-live.sh', 'bdt-deactivate': 'bdt-deactivate.sh'}   # standalone scripts of this folder, not rig.sh demo <name>
LOCK = threading.Lock()
S = {'samples': collections.deque(maxlen=1800), 'events': collections.deque(maxlen=300), 'load': {'dl': 0.0, 'ul': 0.0}, 'cap': None, 'status': {}, 'busy': '',
     'job': {'name': '', 'running': False, 'rc': None, 'log': []}, 'limits': [], 'seq': 0, 'mock': False, 'qers': '', 'pcap': '', 'stop': False, 'pending': 0, 'boot': int(time.time()),
     'm': {'playing': False, 'point': 'Standard', 'limit': None, 'boost_until': 0, 'cong': 0}, 'l4s': None, 'qm': None, 'su': None, 'bdt': None,
     'cv': {'n': 0, 'last': None, 'groups': {}, 'hist': collections.deque(maxlen=20)},
     'scn': {'mode': 'real', 'run': None, 'ce': None, 'standin': None, 'mock_gnb': ''}}   # cv: the client view; last = the last log line as the phone logged it, groups = the latest value of each group, kept here
PROCS = {'l4s_load': {'p': None, 'until': 0}, 'qmp': {'p': None, 'until': 0}}   # the two background stand-ins, so that the page can stop them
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
        dl = video + S['load']['dl'] + scn_mock_extra()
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
                # the fields after the delays, in the order that the 5G-MAG open5gs (lib/pfcp/types.c, ogs_pfcp_build_qos_monitoring_measurement) writes them: congestion information
                # (bits 0x10 DL, 0x20 UL; two octets, hundredths of a percent) then average data rate (bits 0x40 DL, 0x80 UL; five octets, kbit/s)
                for bit, k, n in ((0x10, 'con_dl', 2), (0x20, 'con_ul', 2), (0x40, 'rate_dl', 5), (0x80, 'rate_ul', 5)):
                    if b[0] & bit and pos + n <= len(b): r[k] = int.from_bytes(b[pos:pos + n], 'big'); pos += n
                out = r
    return out

# ---- the client view: the QoS monitoring results that the sample app logs (tag 5GMS-App): "QoS monitoring results of [<id>]: <payload>"
# payload today: the Kotlin toString of QosMonitoringReport (cal-dev DynamicPolicy.kt); later a JSON object (the app log line is to change). Both are accepted.
QOS_FIELDS = {'ulDelays': 'list', 'dlDelays': 'list', 'rtDelays': 'list', 'pdmf': 'bool', 'ulDataRate': 'str', 'dlDataRate': 'str', 'ulAggrDataRate': 'str', 'dlAggrDataRate': 'str', 'ulConInfo': 'int', 'dlConInfo': 'int'}

# M5 carries only the most recent QosMonitoringReport and each report object holds one group, so a log line may hold one group only. The dashboard keeps the latest of each group
# (with its own time); it never presents the groups as one object that the client received.
GROUPS = {'delay': ('ulDelays', 'dlDelays', 'rtDelays', 'pdmf'), 'rate': ('ulDataRate', 'dlDataRate', 'ulAggrDataRate', 'dlAggrDataRate'), 'congestion': ('ulConInfo', 'dlConInfo')}   # pdmf goes with the delays (implementation choice)

def _num(v):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v != int(v): raise ValueError('not an integer')
    return int(v)

def qos_field(kind, v):
    # a value of the JSON form (or already converted) -> the stored value; ValueError when it does not fit the type of the field
    if v is None: return None
    if kind == 'list': return [_num(x) for x in v] if isinstance(v, list) else [_num(v)]
    if kind == 'bool':
        if not isinstance(v, bool): raise ValueError('not a boolean')
        return v
    if kind == 'int': return _num(v)
    if isinstance(v, bool) or not isinstance(v, (str, int, float)): raise ValueError('not a string')
    return str(v)

def qos_kotlin_value(kind, t):
    t = t.strip()
    if t == 'null': return None
    if kind == 'list':
        if not (t.startswith('[') and t.endswith(']')): raise ValueError('not a list')
        return [int(x) for x in t[1:-1].split(',') if x.strip()]
    if kind == 'bool':
        if t not in ('true', 'false'): raise ValueError('not a boolean')
        return t == 'true'
    if kind == 'int': return int(t)
    return t

def parse_qos_kotlin(payload):
    # QosMonitoringReport(ulDelays=[5], dlDelays=null, pdmf=false, dlDataRate=12 Mbps, ...) -> (report, dropped, unknown); None when it is not that form
    m = re.fullmatch(r'\s*QosMonitoringReport\((.*)\)\s*', payload, re.S)
    if not m: return None
    inner = m.group(1); keys = list(re.finditer(r'(?:^|, )(\w+)=', inner)); rep, dropped, unknown = {}, [], []
    for i, k in enumerate(keys):
        name = k.group(1); raw = inner[k.end():keys[i + 1].start() if i + 1 < len(keys) else len(inner)]
        if name not in QOS_FIELDS: unknown.append(name); continue
        try: v = qos_field(QOS_FIELDS[name], qos_kotlin_value(QOS_FIELDS[name], raw))
        except ValueError: dropped.append(name); continue
        if v is not None: rep[name] = v
    return rep, dropped, unknown

def parse_qos_json(payload):
    # {"rtDelays":[10],"dlDataRate":"12 Mbps",...} -> (report, dropped, unknown); None when it is not a JSON object
    p = payload.strip()
    if not p.startswith('{'): return None
    try: d = json.loads(p)
    except ValueError: return None
    if not isinstance(d, dict): return None
    rep, dropped, unknown = {}, [], []
    for name, raw in d.items():
        if name not in QOS_FIELDS: unknown.append(name); continue
        try: v = qos_field(QOS_FIELDS[name], raw)
        except (ValueError, TypeError): dropped.append(name); continue
        if v is not None: rep[name] = v
    return rep, dropped, unknown

def parse_qos_line(line):
    # one logcat line -> {'id', 'form': 'kotlin' | 'json', 'report', 'dropped', 'unknown', 'epoch'} or None; 'epoch' is the time stamp of `logcat -v epoch` when the line starts with one
    m = re.search(r'QoS monitoring results of \[([^\]]*)\]: (.*)$', line[:4000], re.S)
    if not m: return None
    for form, fn in (('kotlin', parse_qos_kotlin), ('json', parse_qos_json)):
        r = fn(m.group(2))
        if r:
            e = re.match(r'\s*(\d{9,11}\.\d+)\s', line)
            return {'id': m.group(1), 'form': form, 'report': r[0], 'dropped': r[1], 'unknown': r[2], 'epoch': float(e.group(1)) if e else None}
    return None

def ingest_line(line, source, now=None, cutoff=0):
    # the one path for a phone log line (the logcat reader, and the mock generator): parse, keep the last result and a short history
    r = parse_qos_line(line)
    if not r: return False
    t = now = now or time.time()   # t: the time on the clock of this dashboard when the line was read (the phone clock may differ)
    if r['epoch'] and r['epoch'] < cutoff: return False   # a line of the log buffer from before the reader started (cutoff is on the phone clock)
    with LOCK:
        cv = S['cv']; last = cv['last']
        if last and last['phone_t'] == r['epoch'] and r['epoch'] and last['id'] == r['id'] and last['report'] == r['report']: return False   # the same line read again
        cv['n'] += 1; cv['last'] = {'t': t, 'phone_t': r['epoch'], 'id': r['id'], 'form': r['form'], 'source': source, 'report': r['report'], 'dropped': r['dropped']}
        cv['hist'].append(cv['last'])
        for g, names in GROUPS.items():
            part = {k: r['report'][k] for k in names if k in r['report']}
            if part: cv['groups'][g] = {'t': t, 'phone_t': r['epoch'], 'id': r['id'], 'form': r['form'], 'source': source, 'report': part}   # a new report of a group replaces the old one of that group
    return True

def logcat_reader():
    # real mode: follow the phone log for the tag 5GMS-App; the results are logged with the line of DetailActivity.kt. The epoch time stamps drop the old lines of the buffer.
    delay = 5
    while not S['stop']:
        if not SERIAL: time.sleep(10); continue
        rc, out = adb(['shell', 'date', '+%s'], timeout=10)   # the phone clock now: older lines of the log buffer are dropped
        try: cutoff = int(out.strip()) - 2
        except ValueError: time.sleep(10); continue
        p = subprocess.Popen(['adb', '-s', SERIAL, 'logcat', '-v', 'epoch', '-s', '5GMS-App:*'], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, errors='replace')
        got = False
        for line in p.stdout:
            if S['stop']: break
            got = True; ingest_line(line, 'phone log', cutoff=cutoff)
        p.kill(); p.wait(); delay = 5 if got else min(delay * 2, 60)
        for _ in range(delay):
            if S['stop']: return
            time.sleep(1)

# ---- mock results: a plausible result every period, built from the mock state, written as the log line of the app and read by ingest_line (the same path as the phone log)
MOCK_PROFILE = os.environ.get('DASH_MOCK_PROFILE', 'full')   # delay | rate | full: which fields the mock result carries (the real profile is not set from this dashboard)
MOCK_FORMAT = os.environ.get('DASH_MOCK_LOG_FORMAT', 'kotlin')   # kotlin | json
MOCK_PERIOD = float(os.environ.get('DASH_MOCK_PERIOD', '5'))

def qos_kotlin(rep):
    def v(x): return 'null' if x is None else ('[' + ', '.join(str(i) for i in x) + ']' if isinstance(x, list) else str(x).lower() if isinstance(x, bool) else str(x))
    return 'QosMonitoringReport(' + ', '.join('%s=%s' % (k, v(rep.get(k))) for k in QOS_FIELDS) + ')'

def mock_line(t, rep):
    body = json.dumps(rep) if MOCK_FORMAT == 'json' else qos_kotlin(rep)
    ingest_line('%.3f  1  1 I 5GMS-App: QoS monitoring results of [mock-session]: %s' % (t, body), 'mock', t)

def mock_qos_tick(now):
    # the mock UPF report (core view) and one log line per group, each line holds one group like a report of the AF
    m = S['m']
    if not (m['limit'] is not None and m['point'] == 'Premium'): return   # the Premium template carries the QoS monitoring request
    qmp = proc_running('qmp'); pf = {'t': now, 'failure': not qmp}; lines = []
    if qmp: pf.update(dl=4, ul=6, rt=10); lines.append({'dlDelays': [4], 'ulDelays': [6], 'rtDelays': [10]})   # the delays of the stand-in answer (simulated gNB delay 4 ms down, 6 ms up)
    else: lines.append({'pdmf': True})
    if MOCK_PROFILE in ('rate', 'full'):
        last = list(S['samples'])[-5:]
        if last:
            dl = sum(x[1] for x in last) / len(last); ul = sum(x[2] for x in last) / len(last)
            pf.update(rate_dl=int(dl * 1000), rate_ul=int(ul * 1000)); lines.append({'dlDataRate': '%.1f Mbps' % dl, 'ulDataRate': '%.1f Mbps' % ul})
    if MOCK_PROFILE == 'full':   # only the downlink: the stand-in reports downlink congestion
        pf['con_dl'] = int(round(m['cong'] * 100)); lines.append({'dlConInfo': pf['con_dl']})
    with LOCK: S['qm'] = pf
    for i, rep in enumerate(lines): mock_line(now + i * 0.001, rep)

def mock_qos():
    nxt = time.time() + MOCK_PERIOD
    while not S['stop']:
        time.sleep(0.1)
        if time.time() >= nxt: nxt = time.time() + MOCK_PERIOD; mock_qos_tick(time.time())

# ---- the background stand-ins that the page starts and stops (ECN-capable load, probe answer)
def proc_running(k):
    with LOCK:
        e = PROCS[k]
        if e['until'] <= time.time(): return False
        return e['p'] is None or e['p'].poll() is None

def stop_proc(k):
    with LOCK: e = PROCS[k]; p = e['p']; e['until'] = 0; e['p'] = None
    if p and p.poll() is None:
        try: os.killpg(p.pid, signal.SIGTERM)
        except OSError: pass

def start_proc(k, args, secs, extra=None):
    stop_proc(k); p = None
    if not S['mock']: e = env(); e.update(extra or {}); p = subprocess.Popen([RIG] + args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=e, cwd=R, start_new_session=True)
    with LOCK: PROCS[k] = {'p': p, 'until': time.time() + secs}

def proc_info(k):
    with LOCK: u = PROCS[k]['until']
    return {'running': proc_running(k), 'left': max(0, int(u - time.time()))}

def flags():
    # the flag files that the stack script and the demo read: l4s (Policy Templates ask for L4S) and qosmon (they ask for QoS monitoring); in mock mode both count as set
    if S['mock']: return {'l4s': True, 'qosmon': True}
    return {k: os.path.exists(os.path.join(RIGDIR, k)) for k in ('l4s', 'qosmon')}

def profile_info():
    # the QoS monitoring profile is set by the stack script (flag file qosmon: round-trip delay, periodic, every 5 s) when it creates the Policy Templates; nothing in this repo changes it
    f = flags()
    cur = 'delay only' if f['qosmon'] else 'none'
    if S['mock']: cur = {'delay': 'delay only', 'rate': 'delay + data rate'}.get(MOCK_PROFILE, 'delay + data rate + congestion')
    return {'flags': f, 'current': cur, 'options': ['delay only', 'delay + data rate', 'delay + data rate + congestion'], 'changeable': False, 'mock': S['mock']}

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

# ---- links to the Media Application Provider portal (mp-dev management-ui): the tabs that show CMCD, QoE and consumption reports. The tab is in the URL hash (events/src/ui-kit.js UIKit.tabs), the page is /monitor/
# (server.py of the portal: @app.get("/monitor/")). #policies/bdt is the sub-tab BDT of the Policies tab (events/src/policies-view.js init). The base URL is a setting: --portal-url or MP_PORTAL_URL.
PORTAL_DEFAULT = 'http://localhost:8000'
PORTAL_LINKS = (('CMCD', '/monitor/#cmcd', 'CMCD reports, tab CMCD of the Event Consumer'), ('QoE', '/monitor/#qoe', 'QoE metrics reports, tab QoE'),
                ('Consumption', '/monitor/#consumption', 'Consumption reports, tab Consumption'), ('BDT windows', '/monitor/#policies/bdt', 'Background Data Transfer windows, tab Policies, sub-tab BDT'),
                ('Provisioning', '/', 'M1 provisioning page of the portal (Policy Templates, BDT windows, reporting configuration)'))

def portal_base(v):
    # an http or https URL with a host and an optional port, no user information, path, query or fragment; returned without a trailing slash. ValueError otherwise.
    m = re.fullmatch(r'(https?)://([A-Za-z0-9]([A-Za-z0-9.-]{0,251}[A-Za-z0-9])?|\[[0-9A-Fa-f:]+\])(:\d{1,5})?/?', str(v).strip())
    if not m or (m.group(4) and not 1 <= int(m.group(4)[1:]) <= 65535): raise ValueError('the portal URL has to be http(s)://host[:port], got %r' % (v,))
    return str(v).strip().rstrip('/')

def _portal_from_env():
    try: return portal_base(os.environ.get('MP_PORTAL_URL') or PORTAL_DEFAULT)
    except ValueError as ex: print('MP_PORTAL_URL ignored: %s' % ex, file=sys.stderr); return PORTAL_DEFAULT
PORTAL = _portal_from_env()

# What the Improved QoS steps launch the sample app with (rig.sh play, PLAY_L4S): QoS monitoring results consumer and L4S-capable stack (TS 26.512 V19.3.0 clause 4.7.3), else the phone shows nothing.
# APP_EXTRAS in the environment of this server replaces it, an empty one disables it; the default is the one of rig.sh (L4S_APP_EXTRAS, the test compares them).
L4S_APP_EXTRAS = '--ez detail_qos_monitoring true --ez detail_l4s_capable true'
def app_extras_info():
    v = os.environ.get('APP_EXTRAS')
    return {'extras': L4S_APP_EXTRAS if v is None else v, 'source': 'default' if v is None else ('APP_EXTRAS' if v else 'disabled by an empty APP_EXTRAS')}

def portal_info(): return {'base': PORTAL, 'links': [{'label': l, 'url': PORTAL + p, 'title': t} for l, p, t in PORTAL_LINKS]}

# ---- Service URL control: the intent of Project-Records evidence/service-url-intent-2026-11-17/run.sh, mode anon:
#   adb shell am start -W -a android.intent.action.VIEW -d '<url>' -n com.fivegmag.a5gmsmediasessionhandler/.ServiceUrlActivity
# <url> = http://launch.3gppservices.org/ms/<externalServiceId>?af-host-address=<AF host>:7777[&media-entry-point=<M4 manifest, percent-encoded>][&service-operation-point=..][&content-type=..][&content-id=..]
# Only parameters that ServiceUrlParser.kt of the Media Session Handler reads (PARAM_AF_HOST_ADDRESS, PARAM_MEDIA_ENTRY_POINT, PARAM_SERVICE_OPERATION_POINT, PARAM_CONTENT_TYPE, PARAM_CONTENT_ID) are built;
# the parser reads six more (access-token, estimated-volume, delivery-protocol, multipath-mode, client-data-reporting-mode, profile) that this control does not offer.
# The parser turns media-entry-point together with content-type into an error (table 12.4-1), so this control refuses that combination before it sends anything.
SU_SERVICE_ID = os.environ.get('RIG_SERVICE_ID', 'com.example.realnet')   # externalServiceId of the Provisioning Session (5gms-real.sh and pixel-play.sh create it with this name)
SU_CONTENT_TYPE = 'application/dash+xml'   # the content-type of the evidence run E; the entry point is the DASH manifest as in pixel-play.sh
SU_ID_RE = re.compile(r'[A-Za-z0-9._-]{1,64}')
SU_STATUS_RE = re.compile(r'Service URL intent: HTTP (\d{3})\b')
SU_COMPONENT_RE = re.compile(r'^Service URL component: (\S+) \((.*)\)$', re.M)   # the line that rig.sh service-url prints: which ServiceUrlActivity was used and why
SU_EMBEDDED = 'com.fivegmag.a5gmsdawareapplication/com.fivegmag.a5gmsmediasessionhandler.ServiceUrlActivity'   # the single app setup: the sample app embeds the Media Session Handler library (the owner's choice)


def su_session_id():
    # the Provisioning Session id that 5gms-real.sh writes to $RIG_DIR/log/real5gms.session (mock: a fixed label)
    if S['mock']: return 'mock-session'
    try: v = open(os.path.join(RIGDIR, 'log', 'real5gms.session')).read().strip()
    except OSError: v = ''
    if not re.fullmatch(r'[A-Za-z0-9-]{1,64}', v): raise ValueError('no 5GMS session id ($RIG_DIR/log/real5gms.session is missing)')
    return v

def build_service_url(d):
    # the Service URL for the options of the page; ValueError with the reason when an option is not allowed
    entry, ctype, cid, point = d.get('entry', False), d.get('content_type'), d.get('content_id'), d.get('point')
    if not isinstance(entry, bool): raise ValueError('entry must be true or false')
    if ctype not in (None, '', SU_CONTENT_TYPE): raise ValueError('content_type is not offered')
    if cid not in (None, '') and not (isinstance(cid, str) and SU_ID_RE.fullmatch(cid)): raise ValueError('content_id: 1 to 64 letters, digits, dot, underscore or hyphen')
    if point not in (None, '') and point not in POINTS: raise ValueError('service_operation_point is not offered')
    if entry and ctype: raise ValueError('media-entry-point together with content-type is an error for the Media Session Handler (ServiceUrlParser, table 12.4-1): choose one')
    if not re.fullmatch(r'[A-Za-z0-9.-]{1,253}', UPF): raise ValueError('RIG_UPF_IP is not a host name or IPv4 address')
    q = ['af-host-address=%s:7777' % UPF]
    if entry: q.append('media-entry-point=' + urllib.parse.quote('http://%s:8080/m4d/provisioning-session-%s/manifest.mpd' % (UPF, su_session_id()), safe=''))
    if point: q.append('service-operation-point=' + point)
    if ctype: q.append('content-type=' + urllib.parse.quote(ctype, safe=''))
    if cid: q.append('content-id=' + cid)
    return 'http://launch.3gppservices.org/ms/%s?%s' % (urllib.parse.quote(SU_SERVICE_ID, safe=''), '&'.join(q))

def su_options_text(d):
    o = (['media-entry-point'] if d.get('entry') else []) + ['%s=%s' % (n, d[k]) for k, n in (('point', 'service-operation-point'), ('content_type', 'content-type'), ('content_id', 'content-id')) if d.get(k)]
    return ', '.join(o) or 'af-host-address only'

def parse_service_url_status(text):
    # the HTTP status of the log line that ServiceUrlActivity writes ("Service URL intent: HTTP 200", tag 5GMS-ServiceUrlActivity, evidence run logs); the last one in the text, else None
    m = SU_STATUS_RE.findall(text or ''); return int(m[-1]) if m else None

def parse_service_url_component(text):
    # (component, reason) of the "Service URL component: <package>/<class> (<reason>)" line of rig.sh service-url, else None
    m = SU_COMPONENT_RE.findall(text or ''); return m[-1] if m else None

def service_url_job(url, d):
    # the rig action: rig.sh service-url <url> (real) or a generated log line (mock); both go through parse_service_url_status
    def fn():
        t = time.time()
        if S['mock']:
            time.sleep(0.4); c = os.environ.get('RIG_SERVICE_URL_COMPONENT') or SU_EMBEDDED   # mock: what rig.sh would use with the sample app installed
            rc, out = 0, 'Service URL component: %s (MOCK: simulated, %s)\n%.3f  1  1 I 5GMS-ServiceUrlActivity: Service URL intent: HTTP 200' % (c, 'set by RIG_SERVICE_URL_COMPONENT' if os.environ.get('RIG_SERVICE_URL_COMPONENT') else 'the embedded one of the single app setup', t)
        else: rc, out = rig(['service-url', url], None, 60)
        st = parse_service_url_status(out); comp = parse_service_url_component(out)
        with LOCK: S['su'] = {'t': t, 'url': url, 'status': st, 'mock': S['mock'], 'component': comp[0] if comp else None, 'component_how': comp[1] if comp else None, 'options': {k: d.get(k) for k in ('entry', 'content_type', 'content_id', 'point')}, 'msg': '' if st else (out or '')[-200:]}
        if st: return 'Service URL intent: HTTP %d%s' % (st, ' (MOCK: simulated, no phone was asked)' if S['mock'] else '')
        return 'rc %d %s' % (rc, (out or '')[-200:])
    return fn

# ---- Background Data Transfer: the window template BDT-live at M1 (rig.sh bdt, provision/provision.py bdt) and the scripts bdt-live.sh and bdt-deactivate.sh. The limits are those of provision.py bdt_body.
def _bdt_number(v, name, places, top):
    if isinstance(v, bool) or not isinstance(v, (int, float)): raise ValueError('%s must be a number' % name)
    t = format(decimal.Decimal(str(v)), 'f')
    if not re.fullmatch(r'\d{1,9}(\.\d{1,%d})?' % places, t) or not 0 < decimal.Decimal(t) <= top: raise ValueError('%s must be above 0 and at most %s, with at most %d decimals' % (name, top, places))
    return t

def bdt_args(d):
    # the arguments of rig.sh bdt <start s from now> <duration s> <Mbit/s> <MB>, checked like provision.py; ValueError with the reason
    s, du = d.get('start'), d.get('duration')
    if isinstance(s, bool) or not isinstance(s, int) or not 0 <= s <= 86399: raise ValueError('start: whole seconds from 0 to 86399')
    if isinstance(du, bool) or not isinstance(du, int) or not 60 <= du <= 1339 * 60 or du % 60: raise ValueError('duration: whole minutes, 60 to 80340 s')
    return [str(s), str(du), _bdt_number(d.get('rate'), 'rate', 3, 100000), _bdt_number(d.get('mb'), 'mb', 6, 1000000)]

def bdt_flags():
    # the flag file aspid makes 5gms-real.sh create the Provisioning Session with an aspId, which rig.sh bdt needs (realnet/AFTER-REBOOT.md names it as a flag in use); mock: counts as set
    return {'aspid': True} if S['mock'] else {'aspid': os.path.exists(os.path.join(RIGDIR, 'aspid'))}

# the log of the two scripts as the page reads it: a line that starts with @ is a step mark (rig.sh mark prints "HH:MM:SS <name>"), the others are the echo lines of the script; mock mode prints the same shape
MOCK_SCRIPT_LOG = {
    'bdt-live': ('MOCK: simulated run, no phone, no PFCP capture', '@start', '@points', 'activate BEFORE the window', '@info', '@before', 'activate INSIDE the window', '@inside', '@deactivate', 'QERs: mock, none read'),
    'bdt-deactivate': ('MOCK: simulated run, no phone, no PFCP capture', '@start', '@points', 'activate INSIDE the window', '@inside', '@deactivate', 'QERs: mock, none read')}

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
        if button == 'Activate':
            m['limit'] = (S['bdt'] or {}).get('rate', 3) if m['point'] == 'BDT-live' else 3 if m['point'] == 'Standard' else 8; set_limit(m['limit'])   # BDT-live: the rate of the window (mock: also before the window, as the rig does)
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
            script = MOCK_SCRIPT_LOG.get(name) or tuple('mock step ' + x for x in ('base', 'points', 'activate', 'deactivate'))
            for line in script:
                if not job['running']: break
                job['log'].append('%s %s' % (time.strftime('%H:%M:%S'), line[1:]) if line.startswith('@') else line)
                if line == '@inside': S['m']['limit'] = (S['bdt'] or {}).get('rate', 3); set_limit(S['m']['limit'])   # the policy of the script is active inside the window
                if line == '@deactivate' and name in MOCK_SCRIPT_LOG: S['m']['limit'] = None; set_limit(None)
                time.sleep(0.5 if name in MOCK_SCRIPT_LOG else 2)
            job['rc'] = 0
        else:
            p = subprocess.Popen([os.path.join(R, SCRIPT_DEMOS[name])] if name in SCRIPT_DEMOS else [RIG, 'demo', name], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env(), cwd=R, start_new_session=True)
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

# ---- the Scenario of the load page (owner decision 2026-12-01): the one place that controls the overload scenario. The load emulator only creates the overload. Two modes:
# real = the page sets the load and shows what comes back from the radio; standin = the page also sends a simulated congestion report instead of the gNB (stock OCUDU sends none).
SCN_STANDIN_LABEL = 'simulated report instead of the gNB (stock OCUDU sends none; the patched OCUDU sends it)'
SCN_TYPES = {'premium_tcp': 'TCP through the Premium flow (ECN-capable segments, rig.sh l4s load)',
             'default': 'load on the default flow (the existing load emulator: rig.sh load dl, a TCP stream; the existing mechanism has no UDP mode)'}
GNB_LOG = os.environ.get('RIG_GNB_LOG') or os.path.join(RIGDIR, 'log', 'gnb.log')   # the gNB log of the rig folder; the congestion lines need `log: cu_level: info` in the gNB config
GNB_TAIL = 262144   # bytes read from the end of the gNB log
CELL_MOCK_MBIT = 6.0   # mock only: the cell of the radio session (5 MHz) gives the phone about 6 Mbit/s downlink (Project-Records evidence/radio-rehearsal-2026-12-01/RESULT.md)
GNB_CON_RE = re.compile(r'^(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)(\.\d+)?\s.*?DL congestion information sent\. QFI=(\d+) level=(\d+)/10000 fill=(\d+)permille oldest_sdu_age=(\d+)ms', re.M)
CE_RE = re.compile(r'CE (\d+(?:\.\d+)?|--) (\d+) (\d+)')
SCN_MODES = ('real', 'standin')

def parse_gnb_congestion(text):
    # the last "DL congestion information sent. QFI=1 level=6625/10000 fill=15permille oldest_sdu_age=73ms" line of gNB log text (CU-UP logger, info level), else None.
    # The time stamp of the gNB log is UTC (compared with the clock of the rig host); level is of 10000.
    last = None
    for m in GNB_CON_RE.finditer(text or ''):
        lv = int(m.group(4))
        if lv > 10000: continue
        try: t = calendar.timegm(time.strptime(m.group(1), '%Y-%m-%dT%H:%M:%S')) + (float(m.group(2)) if m.group(2) else 0.0)
        except ValueError: continue
        last = {'t': t, 'qfi': int(m.group(3)), 'level': lv, 'pct': lv / 100.0, 'fill_permille': int(m.group(5)), 'oldest_sdu_age_ms': int(m.group(6))}
    return last

def parse_ce_line(text):
    # the last line of `rig.sh l4s ce`: "CE <share %> <ECN-capable packets> <CE packets>" ("CE -- 0 0": no ECN-capable packet seen) -> {'share': float or None, 'capable', 'ce'}, else None
    lines = (text or '').strip().splitlines()
    m = CE_RE.fullmatch(lines[-1].strip()) if lines else None
    return {'share': None if m.group(1) == '--' else float(m.group(1)), 'capable': int(m.group(2)), 'ce': int(m.group(3))} if m else None

_GNB = {'key': None, 'text': None}
def gnb_log_text():
    # the tail of the gNB log, or None when it is not readable; re-read only when the file changed
    try:
        st = os.stat(GNB_LOG); key = (st.st_mtime_ns, st.st_size)
        if _GNB['key'] == key: return _GNB['text']
        with open(GNB_LOG, 'rb') as f: f.seek(max(0, st.st_size - GNB_TAIL)); t = f.read().decode(errors='replace')
    except OSError: key, t = None, None
    _GNB['key'], _GNB['text'] = key, t; return t

def gnb_info():
    # what the gNB log says about congestion; None when this server does not read it. last is None when the log is readable but holds no such line.
    if ROLE != 'load' or VIEW_ONLY: return None
    if S['mock']:
        with LOCK: t = S['scn']['mock_gnb']
        return {'readable': True, 'source': 'MOCK: generated line, parsed like the gNB log', 'last': parse_gnb_congestion(t)}   # mock: the same parser on a generated line
    t = gnb_log_text()
    return {'readable': t is not None, 'source': 'gNB log', 'path': GNB_LOG, 'last': parse_gnb_congestion(t)}

def scn_running():
    with LOCK: r = S['scn']['run']
    if not r or r.get('stopped') or r['until'] <= time.time(): return False
    return r['type'] != 'premium_tcp' or proc_running('l4s_load')

def scn_mock_extra():
    # mock: the Premium TCP load adds its rate to the mock downlink (the default-flow load does so through S['load'])
    r = S['scn']['run']; return r['rate'] if r and r['type'] == 'premium_tcp' and scn_running() else 0.0

def scn_mock_cong_pct():
    # mock only: stand-in mode follows the slider; real mode is a plain model, the share of the offered load that the mock cell (6 Mbit/s) cannot carry
    if S['scn']['mode'] == 'standin': return float(S['m']['cong'])
    r = S['scn']['run']; off = r['rate'] if r and scn_running() else 0.0
    return max(0.0, (off - CELL_MOCK_MBIT) / off * 100.0) if off > 0 else 0.0

def mock_scn_tick(now):
    # mock results of a running scenario: one dlConInfo line in the app log format (read by ingest_line, as the phone log is) and, in real mode only, one gNB log line (read by parse_gnb_congestion)
    if not scn_running(): return
    pct = scn_mock_cong_pct(); mock_line(now, {'dlConInfo': int(round(pct))})   # an integer on the scale that the radio session saw (0 to 100); not interpreted
    if S['scn']['mode'] == 'real':
        lv = int(round(pct * 100)); ts = time.strftime('%Y-%m-%dT%H:%M:%S', time.gmtime(now)) + '.%06d' % int((now % 1) * 1e6)
        with LOCK: S['scn']['mock_gnb'] = '%s [CU-UP   ] [I] DL congestion information sent. QFI=1 level=%d/10000 fill=%dpermille oldest_sdu_age=%dms' % (ts, lv, int(lv / 10000 * 28), int(20 + lv / 10000 * 80))

def mock_scn():
    nxt = time.time() + MOCK_PERIOD
    while not S['stop']:
        time.sleep(0.1)
        if time.time() >= nxt: nxt = time.time() + MOCK_PERIOD; mock_scn_tick(time.time())

def scn_template_info():
    # read only: this repo cannot read or switch the Policy Template of the rig, so the page says what each result needs. TS 29.514 table 5.6.2.7-1 NOTE 3: a consumer may include either the L4S indication (l4sInd) or the request for congestion measurements (evSubsc), not both.
    return {'changeable': False, 'flags': flags(), 'needs': [
        {'result': 'CE share', 'template': 'Premium template with the L4S preference on (no congestion monitoring)'},
        {'result': 'dlConInfo at the phone', 'template': 'Premium template with congestion monitoring and the L4S preference off'}],
        'rule': 'One template carries L4S or congestion monitoring, not both (TS 29.514 table 5.6.2.7-1 NOTE 3). This page cannot read or switch the template; the flag files only say what the stack script was asked to create.'}

def scn_info():
    # the Scenario part of the state: the run, the mode and the results with their sources (load role only)
    now = time.time(); running = scn_running(); proc_up = proc_running('l4s_load')
    with LOCK:
        sc = S['scn']; run = dict(sc['run']) if sc['run'] else None; ce = dict(sc['ce']) if sc['ce'] else None; standin = dict(sc['standin']) if sc['standin'] else None; mode = sc['mode']
        last10 = [x[1] for x in list(S['samples'])[-10:]]; since = [x[1] for x in S['samples'] if run and x[0] >= run['t0'] + 3]
        g = S['cv']['groups'].get('congestion'); recent = [{'v': h['report']['dlConInfo'], 't': h['t']} for h in S['cv']['hist'] if 'dlConInfo' in h['report']][-8:]
    if run:
        run['running'] = running; run['left'] = max(0, int(run['until'] - now)) if running else 0
        run['ended_early'] = bool(run['type'] == 'premium_tcp' and not run.get('stopped') and run['until'] > now and not proc_up)
    cl = {'dlConInfo': None, 'recent': recent, 'source': 'as received by the client (phone log, tag 5GMS-App)'}
    if g and 'dlConInfo' in g['report']: cl.update(dlConInfo=g['report']['dlConInfo'], t=g['t'], phone_t=g['phone_t'], mock=g['source'] == 'mock')
    return {'mode': mode, 'types': SCN_TYPES, 'run': run, 'standin_label': SCN_STANDIN_LABEL,
            'dl': {'last10': round(sum(last10) / len(last10), 2) if last10 else None, 'run_mean': round(sum(since) / len(since), 2) if since else None, 'source': 'UPF interface counter (ogstun)'},
            'ce': ce, 'client': cl, 'gnb': gnb_info(), 'standin': standin, 'template': scn_template_info()}

def ce_job(secs):
    # rig.sh l4s ce <secs> (real) or a generated "CE ..." line (mock); both go through parse_ce_line and the result is kept for the Scenario panel
    def fn():
        t = time.time()
        if S['mock']:
            time.sleep(0.4); r = S['scn']['run']; pct = scn_mock_cong_pct()
            if r and r['type'] == 'premium_tcp' and scn_running(): cap = int(r['rate'] * 100); out = 'CE %.1f %d %d' % (pct, cap, int(round(cap * pct / 100)))
            else: out = 'CE -- 0 0'
            rc = 0
        else: rc, out = rig(['l4s', 'ce', str(secs)], None, secs + 40)
        r = parse_ce_line(out) if rc == 0 else None
        with LOCK: S['scn']['ce'] = {'t': t, 'secs': secs, 'mock': S['mock'], 'ok': r is not None, 'msg': '' if r else (out or '')[-200:], **(r or {})}
        if r is None: return 'rc %d %s' % (rc, (out or '')[-200:]) if rc else 'no CE line: %s' % (out or '')[-200:]
        return 'ok CE %s %d %d' % ('--' if r['share'] is None else r['share'], r['capable'], r['ce'])
    return fn

def congest_job(pct):
    # rig.sh l4s congest <pct>, the stand-in for the congestion report of a gNB; the result (also a failure: rc 1 and FAILED on stdout) is kept for the Scenario panel
    base = run_rig_action(['l4s', 'congest', '%g' % pct], after=lambda: S['m'].update(cong=pct))
    def fn():
        t = time.time(); msg = base()
        with LOCK: S['scn']['standin'] = {'t': t, 'pct': pct, 'ok': msg == 'ok', 'msg': '' if msg == 'ok' else msg, 'mock': S['mock']}
        return msg
    return fn

def scn_expire(run):
    # the run ends by itself after its duration: the default-flow load is switched off (the Premium sender ends on its own)
    with LOCK:
        if S['scn']['run'] is not run or run.get('stopped'): return
        run['stopped'] = True
    if run['type'] == 'default': enqueue('load off (scenario ended)', run_rig_action(['load', 'off'], after=lambda: S['load'].update(dl=0.0, ul=0.0)))

def scn_start(d):
    t = d.get('type'); assert t in SCN_TYPES; rate = num(d, 'rate', 0.5, 30); secs = int(num(d, 'secs', 5, 600))
    if scn_running(): return False, 'a scenario is running, stop it first'
    with LOCK: prev = S['scn']['run']
    now = time.time(); run = {'id': (prev or {}).get('id', 0) + 1, 'type': t, 'rate': rate, 'secs': secs, 't0': now, 'until': now + secs, 'mode': S['scn']['mode'], 'mock': S['mock']}
    if t == 'premium_tcp':
        with LOCK: S['scn']['run'] = run
        start_proc('l4s_load', ['l4s', 'load', str(secs)], secs, {'L4SRATE': '%g' % rate})   # the existing ECN-capable load; the rate is L4SRATE of rig.sh l4s load
        event('scenario: TCP through the Premium flow at %g Mbit/s for %d s' % (rate, secs)); ok, msg = True, 'started'
    else:
        base = run_rig_action(['load', 'dl', '%g' % rate, str(secs)], after=lambda: S['load'].update(dl=rate))   # the existing load action
        def fn():
            m = base()
            if m != 'ok':
                with LOCK: run['stopped'] = True; run['failed'] = m
            return m
        with LOCK: S['scn']['run'] = run
        ok, msg = enqueue('scenario: load dl %g Mbit/s for %d s' % (rate, secs), fn)
        if not ok:
            with LOCK: S['scn']['run'] = prev
            return False, msg
    tm = threading.Timer(secs, scn_expire, args=(run,)); tm.daemon = True; tm.start()
    return ok, msg

def scn_stop():
    with LOCK: r = S['scn']['run']; st = S['scn']['standin']
    out = []
    if r and not r.get('stopped'):
        with LOCK: r['stopped'] = True
    if r and r['type'] == 'premium_tcp': was = proc_running('l4s_load'); stop_proc('l4s_load'); out.append('Premium load stopped' if was else 'Premium load was not running'); event('scenario: stopped')
    elif r and r['type'] == 'default':
        ok, msg = enqueue('load off (scenario stopped)', run_rig_action(['load', 'off'], after=lambda: S['load'].update(dl=0.0, ul=0.0))); out.append('load off queued' if ok else 'load off NOT queued: ' + msg)
    else: out.append('no scenario was running')
    if st and st['ok'] and st['pct'] > 0:   # the UPF keeps the last congestion report of the stand-in
        ok, msg = enqueue('simulated congestion report 0 %', congest_job(0)); out.append('stand-in report cleared (0 %)' if ok else 'stand-in report NOT cleared: ' + msg)
    return True, '; '.join(out)

def scn_end_default():
    # the Off button of the load controls ends a default-flow scenario run too
    with LOCK:
        r = S['scn']['run']
        if r and r['type'] == 'default': r['stopped'] = True

def scn_end_all():
    with LOCK:
        r = S['scn']['run']
        if r: r['stopped'] = True

def scn_set_mode(mode):
    assert mode in SCN_MODES
    with LOCK: st = S['scn']['standin']; S['scn']['mode'] = mode
    msg = 'mode ' + mode
    if S['mock']:
        with LOCK: S['scn']['mock_gnb'] = ''   # mock: lines of the other mode are not kept
    if mode == 'real' and st and st['ok'] and st['pct'] > 0:   # the UPF keeps the last report of the stand-in: clear it, a real run must not start on it
        ok, m = enqueue('simulated congestion report 0 %', congest_job(0)); msg += '; stand-in report cleared (0 %)' if ok else '; WARNING: the stand-in report of %g %% was NOT cleared: %s' % (st['pct'], m)
    return True, msg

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
        def after(): S['load'].update(dl=0.0, ul=0.0); scn_end_default()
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
            S['load'].update(dl=0.0, ul=0.0); S['cap'] = None; stop_proc('l4s_load'); scn_end_all(); return 'load and cap off'
        return enqueue('stop load and cap', fn)
    if n == 'play':
        p = d.get('point'); assert p in POINTS; plain = d.get('plain') is True   # plain: no launch targets, as demo na does
        bdt = d.get('bdt') is True   # the estimated transfer volume of bdt-live.sh, for the BDT window demo
        def after():
            m.update(playing=True, point=p, limit=None, boost_until=0)
            if S['mock']: set_limit(None)
        extra = None if plain else {'POINT_TARGETS': TARGETS}
        if bdt: extra = dict(extra or {}, PLAY_EXTRA=BDT_VOLUME)
        if d.get('l4s') is True: extra = dict(extra or {}, PLAY_L4S='1')   # the Improved QoS steps: the app launches QoS-monitoring and L4S capable unless APP_EXTRAS says otherwise (rig.sh play)
        return enqueue('launch the app with %s%s' % (p, ' (BDT volume)' if bdt else ''), run_rig_action(['play', p], extra=extra, timeout=120, after=after))
    if n == 'point':
        p = d.get('point'); assert p in POINT_NAMES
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
        return enqueue('simulated congestion report %g %%' % pct, congest_job(pct))
    if n == 'scn_mode': return scn_set_mode(d.get('mode'))
    if n == 'scn_start': return scn_start(d)
    if n == 'scn_stop': return scn_stop()
    if n == 'scn_ce':   # the CE share of the UPF marking, measured on N3 (rig.sh l4s ce)
        secs = int(num(d, 'secs', 3, 30)); return enqueue('CE share %d s' % secs, ce_job(secs))
    if n == 'scn_congest':   # only in stand-in mode: the same report as l4s_congest, which is a stand-in for the gNB
        if S['scn']['mode'] != 'standin': return False, 'stand-in mode is off: in real gNB mode the congestion report comes from the gNB'
        pct = num(d, 'pct', 0, 100); return enqueue('simulated congestion report %g %%' % pct, congest_job(pct))
    if n == 'l4s_ce':
        secs = int(num(d, 'secs', 3, 30)); return enqueue('l4s ce %d s' % secs, run_rig_value(['l4s', 'ce', str(secs)], timeout=secs + 40, mock=mock_ce))
    if n == 'qmp_answer':   # a stand-in for the answer of a gNB to the QoS monitoring probes of the UPF
        secs = int(num(d, 'secs', 5, 300))
        start_proc('qmp', ['l4s', 'qmp', str(secs)], secs)
        if S['mock']:
            with LOCK: S['qm'] = {'t': time.time(), 'failure': False, 'dl': 4, 'ul': 6, 'rt': 10}
        event('simulated gNB answer to the QoS monitoring probes for %d s' % secs); return True, 'started'
    if n == 'qmp_stop':
        was = proc_running('qmp'); stop_proc('qmp'); event('simulated gNB answer to the QoS monitoring probes stopped'); return True, 'stopped' if was else 'was not running'
    if n == 'l4s_load':   # ECN-capable traffic to the phone, in the background
        secs = int(num(d, 'secs', 5, 600))
        start_proc('l4s_load', ['l4s', 'load', str(secs)], secs)
        event('ECN-capable load to the phone for %d s' % secs); return True, 'started'
    if n == 'l4s_load_stop':
        was = proc_running('l4s_load'); stop_proc('l4s_load'); event('ECN-capable load to the phone stopped'); return True, 'stopped' if was else 'was not running'
    if n == 'premium_on':   # Premium with L4S: launch the app with Premium (unless it runs with it), open the operation points, Activate; the template asks for L4S
        def fn():
            if S['mock']:
                time.sleep(0.4); m.update(playing=True, point='Premium', limit=8, boost_until=0); set_limit(8); return 'ok'
            steps = [] if (m['playing'] and m['point'] == 'Premium') else [(['play', 'Premium'], {'POINT_TARGETS': TARGETS, 'PLAY_L4S': '1'}, 120)]
            steps += [(['tap', 'Operation points'], None, 60), (['tap', 'Activate'], None, 60)]
            for a, x, t in steps:
                r = run_rig_action(a, x, t)()
                if r != 'ok': return r
                if a[0] == 'play': m.update(playing=True, point='Premium', limit=None, boost_until=0)
            return 'ok'
        return enqueue('Premium on (L4S)', fn)
    if n == 'premium_off':
        def fn():
            if S['mock']: time.sleep(0.4); m.update(limit=None, boost_until=0); set_limit(None); return 'ok'
            return run_rig_action(['tap', 'Deactivate'])()
        return enqueue('Premium off', fn)
    if n == 'service_url':   # the intent of the evidence run.sh through rig.sh (adb am start VIEW); the answer is the log line of ServiceUrlActivity
        try: url = build_service_url(d)
        except ValueError as ex: return False, str(ex)
        return enqueue('Service URL (%s)' % su_options_text(d), service_url_job(url, d))
    if n == 'bdt_create':   # the window template BDT-live at M1: rig.sh bdt; the window shown is computed here from the time of the call (the AF holds the real one)
        try: a = bdt_args(d)
        except ValueError as ex: return False, str(ex)
        t0 = time.time()
        def after():
            with LOCK: S['bdt'] = {'created': t0, 'start_at': t0 + int(a[0]), 'end_at': t0 + int(a[0]) + int(a[1]), 'duration': int(a[1]), 'rate': float(a[2]), 'mb': float(a[3]), 'mock': S['mock']}
        return enqueue('BDT window %s s from now, %d min, %s Mbit/s, %s MB' % (a[0], int(a[1]) // 60, a[2], a[3]), run_rig_action(['bdt'] + a, timeout=60, after=after))
    if n == 'bdt_off':
        def after():
            with LOCK: S['bdt'] = None
        return enqueue('BDT window off', run_rig_action(['bdt', 'off'], timeout=60, after=after))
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
            ecn, qmp, pinfo = proc_info('l4s_load'), proc_info('qmp'), profile_info()   # these take LOCK themselves
            scn = scn_info() if ROLE == 'load' else None
            with LOCK:
                d = {'now': int(time.time()), 'mock': S['mock'], 'samples': [s for s in S['samples'] if s[0] > since][-1800:], 'events': [e for e in S['events'] if e[0] > ev],
                     'load': S['load'], 'cap': S['cap'], 'status': S['status'], 'busy': S['busy'] or ('queued' if S['pending'] else ''), 'boot': S['boot'], 'job': {k: S['job'][k] for k in ('name', 'running', 'rc')} | {'log': S['job']['log'][-12:]},
                     'qers': S['qers'], 'qm': S['qm'], 'l4s': (S['m']['limit'] is not None and S['m']['point'] == 'Premium') if S['mock'] else (S['l4s'] if S['limits'] and S['limits'][-1][1] is not None else None), 'limits': S['limits'][-60:], 'cv': {'n': S['cv']['n'], 'last': S['cv']['last'], 'groups': dict(S['cv']['groups']), 'hist': list(S['cv']['hist'])[-8:]}, 'play': {'ecn': ecn, 'qmp': qmp, 'cong': S['m']['cong']}, 'app_extras': app_extras_info(), 'profile': pinfo, 'role': ROLE, 'view_only': VIEW_ONLY, 'demo_running': ROLE == 'load' and demo_elsewhere(), 'demos': list(DEMOS), 'su': S['su'], 'bdt': {'window': S['bdt'], 'flags': bdt_flags()}, 'portal': portal_info(), 'scn': scn, 'su_defaults': {'service_id': SU_SERVICE_ID, 'af': '%s:7777' % UPF}}
            return self.send(200, json.dumps(d))
        if u == '/api/studies' or u.startswith('/api/studies/'):   # the stored rig measurements, read only (load role only; the files are read each time, nothing is kept)
            if ROLE != 'load': return self.send(404, 'not found', 'text/plain')
            if u == '/api/studies': return self.send(200, json.dumps(studies.listing(STUDIES_DIR)))
            try: return self.send(200, json.dumps(studies.load(STUDIES_DIR, urllib.parse.unquote(u[len('/api/studies/'):]))))
            except studies.StudyError as ex: return self.send(ex.status, json.dumps({'detail': str(ex)}))
        if u == '/api/service-url':   # the Service URL for the options in the query (entry=1, content_type=dash, content_id, point); read only, nothing is sent to the phone
            if ROLE == 'load': return self.send(404, 'not found', 'text/plain')
            o = {k: v[-1] for k, v in urllib.parse.parse_qs(self.path.split('?', 1)[1] if '?' in self.path else '').items()}
            try: url = build_service_url({'entry': o.get('entry') == '1', 'content_type': SU_CONTENT_TYPE if o.get('content_type') == 'dash' else (o.get('content_type') or None), 'content_id': o.get('content_id') or None, 'point': o.get('point') or None})
            except ValueError as ex: return self.send(200, json.dumps({'ok': False, 'msg': str(ex)}))
            return self.send(200, json.dumps({'ok': True, 'url': url}))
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
    global ROLE, PFX, VIEW_ONLY, PORTAL
    ap = argparse.ArgumentParser(); ap.add_argument('--role', choices=('demo', 'load'), default='demo'); ap.add_argument('--port', type=int); ap.add_argument('--mock', action='store_true'); ap.add_argument('--view-only', action='store_true'); ap.add_argument('--portal-url', help='base URL of the Media Application Provider portal for the links (default http://localhost:8000, or MP_PORTAL_URL)'); a = ap.parse_args()
    if a.portal_url:
        try: PORTAL = portal_base(a.portal_url)
        except ValueError as ex: ap.error(str(ex))
    VIEW_ONLY = a.view_only; ROLE = a.role; PFX = 'dash' if ROLE == 'demo' else 'dashload'; a.port = a.port or (8190 if ROLE == 'demo' else 8191)
    S['mock'] = a.mock; os.makedirs(RUN, exist_ok=True)
    srv = T(('127.0.0.1', a.port), H)   # bind first: a port in use ends here, before any thread or flag file
    if not a.mock and not VIEW_ONLY: read_state()
    def guard(fn):
        def g():
            try: fn()
            except Exception as ex: event('%s crashed: %s' % (fn.__name__, ex))
        return g
    threads = (sampler_mock if a.mock else sampler_real,) if VIEW_ONLY else (worker, status_loop, sampler_mock if a.mock else sampler_real) + (((mock_qos,) if a.mock else (limits_real, logcat_reader)) if ROLE == 'demo' else ((mock_scn,) if a.mock else (logcat_reader,)))
    for f in threads: threading.Thread(target=guard(f), daemon=True).start()
    def bye(*_):
        S['stop'] = True
        j = S['job']
        if j.get('running') and j.get('pid'):
            try: os.killpg(j['pid'], signal.SIGTERM)
            except OSError: pass
        for k in PROCS: stop_proc(k)   # the stand-ins do not outlive the dashboard
        if not S['mock']:
            for f in (RUN + '/%s.run' % PFX, demo_flag() if ROLE == 'demo' else None):   # the loop in the core namespace ends within a second
                if not f: continue
                try: os.remove(f)
                except OSError: pass
        os._exit(0)
    signal.signal(signal.SIGINT, bye); signal.signal(signal.SIGTERM, bye); signal.signal(signal.SIGHUP, bye)
    print('%s dashboard on http://127.0.0.1:%d/%s' % (ROLE, a.port, ('  (mock mode)' if a.mock else '') + ('  (view only)' if VIEW_ONLY else '')), flush=True)
    srv.serve_forever()

if __name__ == '__main__': main()   # importable by the tests (parsers) without starting a server
