# throughput of the phone through the UPF with the Dynamic Policy and Network Assistance steps marked: plot.py <label> -> <label>.png
# The dashed red line is the downlink maximum bit rate of each QER that the UPF holds, read from the PFCP capture <label>.pcap of the run (Create, Update
# and Remove of the QER messages). Without a capture there is no line: nothing is drawn that was not measured.
import sys, csv, subprocess, re, datetime
import matplotlib; matplotlib.use('Agg')
import matplotlib.pyplot as plt
import os; S = (os.environ.get('E2E_DIR') or os.path.join(os.path.dirname(os.path.abspath(__file__)), 'run')).rstrip('/') + '/'
label = sys.argv[1]
rows = [r for r in csv.reader(open(S + label + '.csv')) if len(r) == 4]
ev = [r for r in csv.reader(open(S + label + '.events')) if len(r) == 2]
t0 = min(int(r[0]) for r in rows + ev)
def qer_segments():
    # [(start s, end s, Mbit/s)] per QER lifetime from the PFCP capture (time of day in the local zone, as pfcp-qer.py prints it)
    pcap = S + label + '.pcap'
    if not os.path.exists(pcap): return None
    out = subprocess.run([sys.executable, '-I', os.path.join(os.path.dirname(os.path.abspath(__file__)), 'pfcp-qer.py'), pcap], capture_output=True, text=True).stdout
    day = datetime.datetime.fromtimestamp(t0).date(); now = None; live = {}; segs = []
    def at(hms): return datetime.datetime.combine(day, datetime.datetime.strptime(hms, '%H:%M:%S.%f').time()).timestamp() - t0
    for line in out.splitlines():
        m = re.match(r'(\d\d:\d\d:\d\d\.\d+) ', line)
        if m: now = at(m[1]); continue
        m = re.match(r"\s+(CreateQER|UpdateQER) (\{.*\})", line)
        if m and now is not None:
            d = eval(m[2], {}, {}); q = d.get('id'); mbr = d.get('MBR kbps(ul,dl)')
            if q in live: segs.append((live[q][0], now, live[q][1]))
            if mbr: live[q] = (now, mbr[1] / 1000.0)
            continue
        m = re.match(r"\s+RemoveQER \{'id': (\d+)\}", line)
        if m and now is not None and int(m[1]) in live:
            q = int(m[1]); segs.append((live[q][0], now, live[q][1])); del live[q]
    end = max(int(r[0]) - t0 for r in rows) + 2
    segs += [(a, end, v) for a, v in live.values()]
    return segs
SEGS = qer_segments()
fig, ax = plt.subplots(figsize=(11, 4.5))
for d, c, name in (('dl', '#0a84c6', 'downlink (UPF to phone)'), ('ul', '#e08a1e', 'uplink (phone to UPF)')):
    pts = sorted((int(r[0]) - t0, float(r[3]), r[1]) for r in rows if r[2] == d)
    # one line per measurement window; the last sample of a window is the end of the test connection and is left out
    wins = {}
    for x, y, lab in pts: wins.setdefault(lab, []).append((x, y))
    first = True
    for lab, w in wins.items():
        w = w[:-1] if len(w) > 3 else w
        ax.plot([p[0] for p in w], [p[1] for p in w], marker='o', ms=3, lw=1.2, color=c, label=name if first else None); first = False
evs = [(int(t) - t0, st) for t, st in ev]
names = {'base': 'no policy', 'points': 'operation points', 'activate': 'Activate HD', 'rec': 'Network Assistance session', 'boost': 'delivery boost', 'deactivate': 'Deactivate'}
top = max([float(r[3]) for r in rows] + [6]) * 1.08
for i, (x, st) in enumerate(evs):
    ax.axvline(x, color='#888', ls='--', lw=0.8)
    ax.text(x + 0.3, top * 0.99, names.get(st, st), rotation=90, va='top', fontsize=8, color='#444')
for k, (a, b, v) in enumerate(SEGS or []):
    ax.plot([a, b], [v, v], color='#c0392b', ls=(0, (4, 3)), lw=1.4, label='maximum bit rate of the QER in the UPF (PFCP)' if k == 0 else None)
top = max(top, max([v for _, _, v in SEGS or []] + [0]) * 1.08)
ax.set_ylim(-0.3, top); ax.set_xlabel('seconds'); ax.set_ylabel('Mbit/s')
ax.set_title('Phone throughput through the UPF: Dynamic Policy and Network Assistance')
ax.legend(loc='upper right'); ax.grid(alpha=0.25)
fig.tight_layout(); fig.savefig(S + label + '.png', dpi=130)
