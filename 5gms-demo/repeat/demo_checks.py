#!/usr/bin/env python3
# demo_checks.py: parsers and pass criteria of the scripted demos D3 (templates), D4 (newtier) and D5 (boost) of rig.sh.
# rig.sh calls it; everything is computed from the run's own files (templates dumps, the points list read from the phone, the PFCP QERs, the events, the csv).
# Offline only: it reads files and stdin. Its verdicts were PASS on the rig for D3, D4 and D5 (Project-Records evidence/e2e-all-features-2026-11-24: "PASS (script)").
# usage: demo_checks.py tpl-ids < collection.json          prints "id state" per template
#        demo_checks.py tpl-line <id> < template.json      prints "id state externalReference downlinkMbit/s" (one line)
#        demo_checks.py ui-items <ui.xml>                  prints the texts of the CheckedTextView nodes (the open Operation points list)
#        demo_checks.py check-templates --templates F --points F
#        demo_checks.py check-newtier --before F --after F --final F --points-before F --points-after F --events F --qers F [--name Ultra] [--mbps 12]
#        demo_checks.py check-boost --qers F --events F [--csv F]
# The check commands print one line per criterion and end with "RESULT: PASS" or "RESULT: FAIL" (exit 0 or 1). A criterion marked (extra) is shown but does not decide.
import datetime, json, re, sys

def slurp(path, mode='r', **kw):
    with open(path, mode, **kw) as f: return f.read()

# ---- templates at M1
def parse_tpl_ids(text):
    try: d = json.loads(text)
    except ValueError: return []
    return [(x.get('policyTemplateId'), x.get('state', '')) for x in d if isinstance(x, dict) and x.get('policyTemplateId')] if isinstance(d, list) else []

def rate_mbps(s):
    m = re.match(r'\s*([\d.]+)\s*([KMG]?)bps', str(s or ''), re.I)
    if not m: return None
    return float(m[1]) * {'': 1e-6, 'k': 1e-3, 'm': 1.0, 'g': 1e3}[m[2].lower()]

def tpl_line(tid, text):
    try: d = json.loads(text)
    except ValueError: return None
    if not isinstance(d, dict): return None
    ref = str(d.get('externalReference', '?')).replace(' ', '_')
    dl = None
    for q in d.get('qoSSpecifications') or []:
        dl = rate_mbps(((q.get('downlinkQosSpecification') or q.get('downlinkQoSSpecification') or {}).get('maximumAuthorisedBitRate')))
        if dl is not None: break
    return '%s %s %s %s' % (tid, d.get('state', '?'), ref, ('%g' % dl) if dl is not None else '-')

def read_tpl(path):
    out = []
    try: lines = slurp(path).splitlines()
    except OSError: return out
    for l in lines:
        p = l.split()
        if len(p) == 4: out.append({'id': p[0], 'state': p[1], 'ref': p[2], 'dl': None if p[3] == '-' else float(p[3])})
    return out

# ---- the Operation points list on the phone
def ui_items(xml):
    out = []
    for n in re.findall(r'<node ([^>]*)>', xml):
        a = dict(re.findall(r'([\w-]+)="([^"]*)"', n))
        if a.get('class', '').endswith('CheckedTextView') and a.get('text'): out.append(a['text'])
    return out

def read_lines(path):
    try: return [l.strip() for l in slurp(path).splitlines() if l.strip()]
    except OSError: return []

# ---- events and PFCP
def read_events(path):
    out = []
    for l in read_lines(path):
        t, _, n = l.partition(',')
        try: out.append((float(t), n))
        except ValueError: pass
    return out

def event_time(events, name, after=None):
    for t, n in events:
        if n == name and (after is None or t >= after): return t
    return None

def hms_epoch(hms, ref):
    # "HH:MM:SS.mmm" of the day of ref (local time), the day nearest to ref
    h, m, s = hms.split(':'); d = datetime.datetime.fromtimestamp(ref)
    mid = datetime.datetime(d.year, d.month, d.day).timestamp(); t = mid + int(h) * 3600 + int(m) * 60 + float(s)
    while t - ref > 43200: t -= 86400
    while ref - t > 43200: t += 86400
    return t

def qer_changes(text, ref):
    # the output of pfcp-qer.py -> [(epoch, 'CreateQER'|'UpdateQER', qer id, downlink MBR kbit/s)] in capture order; ref: an epoch of the run (picks the day)
    out = []; cur = None
    for line in text.splitlines():
        m = re.match(r'(\d\d:\d\d:\d\d\.\d+) (\w+)', line)
        if m:
            cur = hms_epoch(m[1], ref) if m[2].endswith('Req') else None
            continue
        if cur is None: continue
        m = re.match(r'\s+(Create|Update)QER (\{.*\})', line)
        if not m: continue
        i = re.search(r"'id': (\d+)", m[2]); r = re.search(r"'MBR kbps\(ul,dl\)': \((\d+), (\d+)\)", m[2])
        if i and r: out.append((cur, m[1] + 'QER', int(i[1]), int(r[2])))
    return out

def hhmmss(t): return datetime.datetime.fromtimestamp(t).strftime('%H:%M:%S.%f')[:-3]

def result(rows):
    # rows: (text, ok, required); prints and returns the exit code
    for text, ok, req in rows: print('%-5s %s%s' % ('PASS' if ok else 'FAIL', text, '' if req else ' (extra)'))
    good = all(ok for _, ok, req in rows if req); print('RESULT: ' + ('PASS' if good else 'FAIL')); return 0 if good else 1

# ---- D3: what the provider set up
def check_templates(templates, points):
    qos = [t for t in templates if t['dl'] is not None]; rows = []
    for name, mbps in (('Standard', 3), ('Premium', 8)):
        hit = [t for t in templates if t['ref'] == name and t['state'] == 'READY' and t['dl'] == mbps]
        rows.append(('M1 lists %s READY at %d Mbit/s' % (name, mbps), bool(hit), True))
    for name in ('Standard', 'Premium'): rows.append(('Operation points on the phone lists %s' % name, name in points, True))
    ready = sorted(t['ref'] for t in qos if t['state'] == 'READY')
    rows.append(('phone list %s equals the READY templates of M1 %s' % (sorted(points), ready), sorted(points) == ready, False))
    return rows

# ---- D4: a new tier appears
def check_newtier(before, after, final, points_before, points_after, events, qers, name='Ultra', mbps=12):
    rows = []
    rows.append(('premise: %s is not at M1 and not on the phone before' % name, not any(t['ref'] == name for t in before) and name not in points_before, True))
    rows.append(('M1 lists %s READY after the POST' % name, any(t['ref'] == name and t['state'] == 'READY' for t in after), True))
    rows.append(('Operation points on the phone lists %s (list: %s)' % (name, ', '.join(points_after) or 'empty'), name in points_after, True))
    t0 = event_time(events, 'ultra'); t1 = event_time(events, 'deactivate', t0) if t0 else None
    got = []
    if t0 and t1:
        got = [(t, k, q, v) for t, k, q, v in qer_changes(qers, t0) if t0 - 1 <= t <= t1 + 1]
    hit = [x for x in got if x[3] == int(mbps * 1000)]
    rows.append(('PFCP: a QER of %d kbit/s downlink between Activate and Deactivate (seen: %s)' % (mbps * 1000, [x[3] for x in got] or 'none'), bool(hit), False))
    ids = lambda ts: sorted(t['id'] for t in ts)
    rows.append(('AF left as found: templates at the end equal the templates at the start (%d and %d)' % (len(before), len(final)), bool(final) and ids(before) == ids(final), True))
    return rows

# ---- D5: a boost that ends
def mean_dl(csv, a, b):
    v = []
    try: lines = slurp(csv).splitlines()
    except OSError: return None
    for l in lines:
        p = l.split(',')
        if len(p) == 4 and p[2] == 'dl':
            try:
                if a <= float(p[0]) < b: v.append(float(p[3]))
            except ValueError: pass
    return sum(v) / len(v) if v else None

def check_boost(qers, events, csv=None):
    t0 = event_time(events, 'boost'); rows = []
    if t0 is None: return [('the event boost is in the events file', False, True)]
    ch = qer_changes(qers, t0); last = {}; up = down = None
    for i, (t, k, q, v) in enumerate(ch):
        prev = last.get(q); last[q] = v
        if up is None and k == 'UpdateQER' and t >= t0 - 1 and prev is not None and v > prev: up = (t, q, prev, v)
        elif up is not None and down is None and q == up[1] and v < up[3]: down = (t, q, up[3], v)
    rows.append(('PFCP UpdateQER up after the boost%s' % (': %d to %d kbit/s at %s, %.1f s after the tap' % (up[2], up[3], hhmmss(up[0]), up[0] - t0) if up else ' (none seen)'), up is not None, True))
    if up:
        rows.append(('PFCP UpdateQER down after it%s' % (': %d to %d kbit/s at %s' % (down[2], down[3], hhmmss(down[0])) if down else ' (none seen)'), down is not None, True))
    if up and down:
        dt = down[0] - up[0]
        rows.append(('boost length %.3f s, expected 20 s +- 1 s' % dt, 19.0 <= dt <= 21.0, True))
        rows.append(('limit back at the value before the boost (%d kbit/s)' % up[2], down[3] == up[2], True))
        if csv:
            a = mean_dl(csv, up[0] - 12, up[0] - 2); b = mean_dl(csv, up[0] + 2, down[0]); c = mean_dl(csv, down[0] + 2, down[0] + 12)
            f = lambda x: '--' if x is None else '%.1f' % x
            rows.append(('mean downlink Mbit/s: 10 s before %s, during the boost %s, 10 s after %s' % (f(a), f(b), f(c)), True, False))
    return rows

def main(a):
    if not a: print(__doc__); return 1
    c = a[0]
    def opt(name, default=None):
        return a[a.index(name) + 1] if name in a else default
    if c == 'tpl-ids':
        for i, s in parse_tpl_ids(sys.stdin.read()): print(i, s or '?')
        return 0
    if c == 'tpl-line':
        l = tpl_line(a[1], sys.stdin.read())
        if l: print(l)
        return 0
    if c == 'ui-items':
        for t in ui_items(slurp(a[1])): print(t)
        return 0
    if c == 'check-templates':
        return result(check_templates(read_tpl(opt('--templates')), read_lines(opt('--points'))))
    if c == 'check-newtier':
        return result(check_newtier(read_tpl(opt('--before')), read_tpl(opt('--after')), read_tpl(opt('--final')), read_lines(opt('--points-before')), read_lines(opt('--points-after')),
                                    read_events(opt('--events')), slurp(opt('--qers')) if opt('--qers') else '', opt('--name', 'Ultra'), float(opt('--mbps', 12))))
    if c == 'check-boost':
        try: q = slurp(opt('--qers'))
        except OSError: q = ''
        return result(check_boost(q, read_events(opt('--events')), opt('--csv')))
    print('unknown command', c); return 1

if __name__ == '__main__': sys.exit(main(sys.argv[1:]))
