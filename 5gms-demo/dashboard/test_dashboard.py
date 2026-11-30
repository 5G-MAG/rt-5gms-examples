#!/usr/bin/env python3
# Automated tests of dashboard/server.py in --mock mode only (no rig, no phone, no sudo). Two mock servers: the demo role on port 8291, the load role on 8292.
# Both use their own run folder (DASH_RUN), so nothing is written to the real run/.
# usage: python3 dashboard/test_dashboard.py
# Teardown uses SIGKILL on purpose: on SIGTERM server.py removes run/dash.run even in mock mode, which would stop the sampler of a real dashboard.
import http.client, json, os, shutil, subprocess, sys, tempfile, time, unittest

HERE = os.path.dirname(os.path.abspath(__file__)); SERVER = HERE + '/server.py'; RUN = os.path.dirname(HERE) + '/run'
DEMO_PORT = int(os.environ.get('DASH_TEST_PORT', 8291)); LOAD_PORT = DEMO_PORT + 1; VIEW_PORT = DEMO_PORT + 2; PORT = DEMO_PORT   # PORT is the port the helpers talk to; the load tests switch it. DASH_TEST_PORT moves both (8291 and 8292 by default)
TMP = None
BUTTONS = ('Operation points', 'Background transfer', 'Activate', 'Deactivate', 'Status', 'Bit rate', 'Delivery boost')
PROC = None; PROC2 = None; PROC3 = None


def req(method, path, body=None, headers=None, raw=None, host=None, port=None):
    # returns (status, bytes); (None, b'') when the server drops the connection
    port = port or PORT; h = {} if host == '' else {'Host': host or '127.0.0.1:%d' % port}; h.update(headers or {})   # host='' sends no Host header
    c = http.client.HTTPConnection('127.0.0.1', port, timeout=10)
    try:
        if raw is None and body is not None: raw = json.dumps(body).encode()
        c.putrequest(method, path, skip_host=True); [c.putheader(k, v) for k, v in h.items()]
        if raw is not None: c.putheader('Content-Length', str(len(raw)))
        c.endheaders(raw if raw is not None else None)
        r = c.getresponse(); return r.status, r.read()
    except (http.client.HTTPException, OSError): return None, b''
    finally: c.close()


def get(path, **kw): return req('GET', path, **kw)


def state(**q):
    qs = '&'.join('%s=%s' % kv for kv in q.items())
    s, b = get('/api/state' + ('?' + qs if qs else '')); assert s == 200, s; return json.loads(b)


def post(body, dash=True, **kw):
    s, b = req('POST', '/api/act', body=body, headers={'X-Dash': '1'} if dash else {}, **kw)
    try: return s, json.loads(b)
    except ValueError: return s, b.decode()


def last_ev():
    ev = state()['events']; return ev[-1][0] if ev else 0


def wait_idle(timeout=30):
    end = time.time() + timeout; calm = 0
    while time.time() < end:
        st = state()
        if st['busy'] == '' and not st['job']['running']: calm += 1
        else: calm = 0
        if calm >= 3: return
        time.sleep(0.1)
    raise AssertionError('server did not become idle')


def wait_demo_end(timeout=15):
    end = time.time() + timeout
    while time.time() < end:
        if not state()['job']['running']: return
        time.sleep(0.2)
    raise AssertionError('demo did not end')


def texts(since): return [e[2] for e in state(ev=since)['events']]


def start(port, role, extra=()):
    s, _ = get('/', port=port)
    if s is not None: raise SystemExit('port %d is already in use' % port)
    env = dict(os.environ, DASH_RUN=TMP)
    p = subprocess.Popen([sys.executable, SERVER, '--mock', '--role', role, '--port', str(port), *extra], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, cwd=HERE, env=env)
    end = time.time() + 15
    while time.time() < end:
        if p.poll() is not None: raise SystemExit('server exited with %s' % p.returncode)
        s, _ = get('/', port=port)
        if s == 200: return p
        time.sleep(0.2)
    p.kill(); raise SystemExit('server did not answer')


def setUpModule():
    global PROC, PROC2, PROC3, TMP
    if 8190 in (DEMO_PORT, LOAD_PORT, VIEW_PORT) or 8191 in (DEMO_PORT, LOAD_PORT, VIEW_PORT): raise SystemExit('never the ports of the real dashboards')
    TMP = tempfile.mkdtemp(prefix='dashtest-')
    PROC = start(DEMO_PORT, 'demo'); PROC2 = start(LOAD_PORT, 'load'); PROC3 = start(VIEW_PORT, 'demo', ('--view-only',))


def tearDownModule():
    global PROC, PROC2, PROC3
    for p in (PROC, PROC2, PROC3):
        if p and p.poll() is None:
            p.kill()
            try: p.wait(5)
            except subprocess.TimeoutExpired: pass
    PROC = PROC2 = PROC3 = None
    if TMP: shutil.rmtree(TMP, ignore_errors=True)


class Base(unittest.TestCase):
    def setUp(self): wait_idle()

    def accepted(self, body):
        s, r = post(body); self.assertEqual(s, 200, (body, s, r)); self.assertTrue(r['ok'], (body, r)); return r

    def rejected(self, body):
        # refused (400 bad request, or 200 with ok false) and no effect: no event, no change of load and cap
        before = state(); mark = last_ev()
        s, r = post(body)
        self.assertIn(s, (200, 400), (body, s, r))
        self.assertFalse(isinstance(r, dict) and r.get('ok'), (body, r))
        time.sleep(0.15); after = state()   # a refused action must not even reach the queue
        self.assertEqual(texts(mark), [], body)
        for k in ('load', 'cap', 'busy'): self.assertEqual(before[k], after[k], (k, body))
        self.assertFalse(after['job']['running'])
        return s, r


class TestHttp(Base):
    def test_page(self):
        s, b = get('/'); self.assertEqual(s, 200)
        with open(HERE + '/index.html', 'rb') as f: self.assertEqual(b, f.read())
        self.assertIn(b'<html', b.lower())

    def test_not_found(self):
        self.assertEqual(get('/nope')[0], 404)

    def test_post_without_header(self):
        mark = last_ev()
        s, r = post({'name': 'mark', 'text': 'nohdr'}, dash=False); self.assertEqual(s, 403)
        s, b = req('POST', '/api/act', raw=b'{"name":"mark","text":"nohdr"}', headers={'X-Dash': '0'}); self.assertEqual(s, 403)
        self.assertEqual(texts(mark), [])

    def test_wrong_host(self):
        for h in ('evil.example.com', 'evil.example.com:8291', '10.0.0.5', ''):   # '' = no Host header (HTTP/1.0 style)
            self.assertEqual(get('/', host=h)[0], 403, h)
            self.assertEqual(get('/api/state', host=h)[0], 403, h)
            self.assertEqual(post({'name': 'mark', 'text': 'badhost'}, host=h)[0], 403, h)
        self.assertEqual(get('/', host='localhost:8291')[0], 200)
        self.assertEqual(texts(0).count('mark: badhost'), 0)

    def test_bad_json(self):
        for raw in (b'not json', b'{"name":', b'\xff\xfe'):
            s, b = req('POST', '/api/act', raw=raw, headers={'X-Dash': '1'}); self.assertEqual(s, 400, raw)

    def test_empty_body(self):
        s, r = req('POST', '/api/act', headers={'X-Dash': '1'})
        self.assertIn(s, (200, 400)); self.assertNotIn(b'"ok": true', r)

    def test_json_not_object(self):
        # server.py:268 d.get() on a list raises AttributeError, which is not in the except tuple at line 269: the connection is dropped, no 400
        for raw in (b'[1,2]', b'"x"', b'42'):
            s, b = req('POST', '/api/act', raw=raw, headers={'X-Dash': '1'}); self.assertEqual(s, 400, raw)


class TestState(Base):
    def test_shape(self):
        st = state()
        for k in ('samples', 'events', 'load', 'cap', 'status', 'busy', 'job', 'qers', 'now', 'mock', 'limits', 'role'): self.assertIn(k, st)
        self.assertTrue(st['mock'])
        self.assertEqual(set(st['load']), {'dl', 'ul'})
        self.assertEqual(set(st['job']), {'name', 'running', 'rc', 'log'})
        self.assertIsInstance(st['samples'], list); self.assertIsInstance(st['events'], list)
        self.assertIsInstance(st['status'], dict); self.assertIsInstance(st['busy'], str); self.assertIsInstance(st['qers'], str)

    def test_status_mock(self):
        end = time.time() + 5
        while time.time() < end and not state()['status']: time.sleep(0.2)
        st = state()['status']; self.assertEqual(st.get('radio'), 'IN_SERVICE'); self.assertTrue(st.get('core'))

    def test_samples_grow(self):
        a = state(); time.sleep(3.2); b = state()
        self.assertGreater(len(b['samples']), 0)
        for s in b['samples']: self.assertEqual(len(s), 3); self.assertTrue(all(isinstance(x, (int, float)) for x in s))
        self.assertGreater(b['samples'][-1][0], a['samples'][-1][0] if a['samples'] else 0)
        self.assertGreaterEqual(len(b['samples']), len(a['samples']) + 2)
        ts = [s[0] for s in b['samples']]; self.assertEqual(ts, sorted(ts))

    def test_since_filter(self):
        a = state(); self.assertTrue(a['samples'])
        t = a['samples'][-1][0]
        self.assertEqual([s for s in state(since=t)['samples'] if s[0] <= t], [])
        self.assertEqual(state(since=10 ** 12)['samples'], [])
        self.assertTrue(state(since='junk')['samples'])   # non-numeric since is treated as 0

    def test_events_filter(self):
        self.accepted({'name': 'mark', 'text': 'evfilter'}); ev = state()['events']
        n = ev[-1][0]; self.assertEqual(state(ev=n)['events'], [])
        self.assertEqual(len(state(ev=n - 1)['events']), 1)
        e = ev[-1]; self.assertEqual(len(e), 3); self.assertEqual(e[2], 'mark: evfilter')

    def test_shot(self):
        s, b = get('/api/shot'); self.assertEqual(s, 200); self.assertEqual(b[:8], b'\x89PNG\r\n\x1a\n'); self.assertEqual(b[-12:-8], b'\x00\x00\x00\x00'); self.assertIn(b'IEND', b[-12:])

    def test_applog(self):
        s, b = get('/api/applog'); self.assertEqual(s, 200); t = b.decode(); self.assertTrue(t.strip()); self.assertIn('POLICY_ACTIVATED', t)


class TestRejected(Base):
    def test_unknown_action(self):
        self.rejected({'name': 'format_disk'}); self.rejected({}); self.rejected({'name': None}); self.rejected({'name': ['load']})

    def test_load_and_cap_not_on_demo(self):
        for body in ({'name': 'load', 'dir': 'dl', 'rate': 5}, {'name': 'load_off'}, {'name': 'cap', 'rate': 5}, {'name': 'cap_off'}, {'name': 'stop_all'}):
            s, r = self.rejected(body); self.assertEqual(r['msg'], 'not available on this dashboard', body)

    def test_bad_point(self):
        for n in ('play', 'point'):
            for p in ('Gold', '', None, 'standard', 'Standard; rm', ['Standard']): self.rejected({'name': n, 'point': p})
            self.rejected({'name': n})

    def test_bad_button(self):
        for b in ('Format', '', None, 'activate', 'Activate; id', 5): self.rejected({'name': 'tap', 'button': b})
        self.rejected({'name': 'tap'})

    def test_bad_mark(self):
        for t in ('', 'a;b', 'x\ny', '<script>', 'café', 'a,b', 'x' * 39 + '!', '$(id)', '`id`', '../x'): self.rejected({'name': 'mark', 'text': t})
        self.rejected({'name': 'mark'})

    def test_bad_l4s_actions(self):
        for pct in (-1, 101, 'x', None, [30]): self.rejected({'name': 'l4s_congest', 'pct': pct})
        for secs in (0, 2, 31, 'x', None): self.rejected({'name': 'l4s_ce', 'secs': secs})
        for secs in (0, 4, 601, 'x', None): self.rejected({'name': 'l4s_load', 'secs': secs})
        self.rejected({'name': 'l4s_congest'}); self.rejected({'name': 'l4s_ce'})
        for secs in (0, 4, 301, 'x', None): self.rejected({'name': 'qmp_answer', 'secs': secs})

    def test_bad_demo(self):
        for d in ('evil', '', None, 'Policy', ['policy'], 'newtier2', 'Boost', 'bdt', 'gbr'): self.rejected({'name': 'demo', 'demo': d})
        self.rejected({'name': 'demo'})

    def test_new_demos_listed_and_page_shows_them(self):
        # D3, D4, D5: accepted by name, announced in /api/state (the page shows their buttons only when the server lists them), and every name in the page is a name the server accepts
        self.assertEqual(state()['demos'], ['policy', 'tiers', 'na', 'templates', 'newtier', 'boost', 'l4s'])
        s, b = get('/'); page = b.decode()
        import re
        for name in re.findall(r'data-newdemo="(\w+)"', page): self.assertIn(name, state()['demos'])
        self.assertEqual(sorted(re.findall(r'data-newdemo="(\w+)"', page)), ['boost', 'newtier', 'templates'])
        for m in re.findall(r'"name":"demo","demo":"(\w+)"', page): self.assertIn(m, state()['demos'])

    def test_abort_without_demo(self):
        s, r = post({'name': 'abort'}); self.assertEqual(s, 200); self.assertFalse(r['ok'])

    def test_mark_long_text_truncated(self):
        # odd but harmless: text longer than 40 chars is truncated to 40, not refused (server.py:207)
        mark = last_ev(); r = self.accepted({'name': 'mark', 'text': 'a' * 60})
        self.assertEqual(texts(mark), ['mark: ' + 'a' * 40])


class TestAccepted(Base):
    def test_play_and_points(self):
        for p in ('Standard', 'Premium'):
            mark = last_ev(); self.accepted({'name': 'play', 'point': p}); wait_idle()
            self.assertIn('launch the app with %s: ok' % p, texts(mark))
        t0 = int(time.time()); time.sleep(2.5)
        self.assertTrue(any(s[1] > 3 for s in state(since=t0)['samples']), 'video should produce a rate')
        for p in ('Standard', 'Premium'):
            mark = last_ev(); self.accepted({'name': 'point', 'point': p}); wait_idle()
            self.assertIn('select %s in the app: ok' % p, texts(mark))

    def test_taps(self):
        for b in BUTTONS:
            mark = last_ev(); self.accepted({'name': 'tap', 'button': b}); wait_idle()
            self.assertEqual(texts(mark), ['tap %s ...' % b, 'tap %s: ok' % b])

    def test_tap_activate_limits_rate(self):
        self.accepted({'name': 'play', 'point': 'Standard'}); self.accepted({'name': 'tap', 'button': 'Activate'}); wait_idle()
        t0 = int(time.time()); time.sleep(3.5); dl = [s[1] for s in state(since=t0)['samples']]
        self.assertTrue(dl and all(x <= 3 * 1.04 for x in dl), dl)
        self.accepted({'name': 'tap', 'button': 'Deactivate'}); wait_idle()
        self.accepted({'name': 'stop_app'}); wait_idle()
        t0 = int(time.time()); time.sleep(2.5); self.assertTrue(all(s[1] < 0.5 for s in state(since=t0)['samples']))

    def test_limit_line_follows_the_policy(self):
        # the mock limit line stands in for the PFCP one: Activate sets it, a tier switch and Activate change it, Deactivate ends it
        self.accepted({'name': 'play', 'point': 'Standard'}); wait_idle()
        self.accepted({'name': 'tap', 'button': 'Activate'}); wait_idle()
        L = state()['limits']; self.assertEqual(L[-1][1], 3)
        self.accepted({'name': 'point', 'point': 'Premium'}); self.accepted({'name': 'tap', 'button': 'Activate'}); wait_idle()
        self.assertEqual(state()['limits'][-1][1], 8)
        self.accepted({'name': 'tap', 'button': 'Deactivate'}); wait_idle()
        L = state()['limits']; self.assertIsNone(L[-1][1])
        self.assertEqual([x[1] for x in L[-3:]], [3, 8, None])
        self.assertTrue(all(len(x) == 2 and abs(x[0] - time.time()) < 60 for x in L))

    def test_boost_raises_the_limit_line(self):
        self.accepted({'name': 'play', 'point': 'Premium', 'plain': True}); self.accepted({'name': 'tap', 'button': 'Activate'}); self.accepted({'name': 'tap', 'button': 'Delivery boost'}); wait_idle()
        self.assertEqual(state()['limits'][-1][1], 8)
        self.accepted({'name': 'tap', 'button': 'Deactivate'}); self.accepted({'name': 'stop_app'}); wait_idle()

    def test_play_plain_flag_must_be_boolean(self):
        mark = last_ev(); self.accepted({'name': 'play', 'point': 'Standard', 'plain': 'yes'}); wait_idle()
        self.assertIn('launch the app with Standard: ok', texts(mark))

    def test_stop_app_and_reattach(self):
        mark = last_ev(); self.accepted({'name': 'stop_app'}); wait_idle(); self.assertIn('close the app: closed', texts(mark))
        # reattach takes ~50 s on the rig; in mock it should be quick, but only check that it is accepted and ends
        mark = last_ev(); self.accepted({'name': 'reattach'}); wait_idle(60)
        t = texts(mark); self.assertTrue(any(x.startswith('re-attach the phone') and x.endswith('radio IN_SERVICE') for x in t), t)

    def test_mark(self):
        mark = last_ev(); self.accepted({'name': 'mark', 'text': 'Step 1_a-b'}); self.assertEqual(texts(mark), ['mark: Step 1_a-b'])

    def test_l4s_congestion_report_and_ce_share(self):
        mark = last_ev(); self.accepted({'name': 'l4s_congest', 'pct': 0}); self.accepted({'name': 'l4s_ce', 'secs': 10}); wait_idle()
        self.assertIn('l4s ce 10 s: ok CE 0.0 800 0', texts(mark))
        mark = last_ev(); self.accepted({'name': 'l4s_congest', 'pct': 30}); self.accepted({'name': 'l4s_ce', 'secs': 12}); wait_idle()
        self.assertIn('simulated congestion report 30 %: ok', texts(mark)); self.assertIn('l4s ce 12 s: ok CE 30.0 800 240', texts(mark))
        mark = last_ev(); self.accepted({'name': 'l4s_load', 'secs': 30}); wait_idle()
        self.assertIn('ECN-capable load to the phone for 30 s', texts(mark))
        self.accepted({'name': 'l4s_congest', 'pct': 0}); wait_idle()

    def test_qos_monitoring_stand_in_answer(self):
        mark = last_ev(); self.accepted({'name': 'qmp_answer', 'secs': 30}); wait_idle()
        self.assertIn('simulated gNB answer to the QoS monitoring probes for 30 s', texts(mark))
        qm = state()['qm']; self.assertEqual(qm['rt'], 10); self.assertFalse(qm['failure'])

    def test_l4s_marking_follows_premium_policy(self):
        self.accepted({'name': 'play', 'point': 'Standard'}); self.accepted({'name': 'tap', 'button': 'Activate'}); wait_idle()
        self.assertFalse(state()['l4s'])
        self.accepted({'name': 'point', 'point': 'Premium'}); self.accepted({'name': 'tap', 'button': 'Activate'}); wait_idle()
        self.assertTrue(state()['l4s'])
        self.accepted({'name': 'tap', 'button': 'Deactivate'}); wait_idle()
        self.assertFalse(state()['l4s'])

    def test_pfcp_and_qers(self):
        mark = last_ev(); self.accepted({'name': 'pfcp'}); wait_idle(); self.assertTrue(any(x.startswith('PFCP capture') and x.endswith(': mock') for x in texts(mark)), texts(mark))
        self.accepted({'name': 'qers'}); wait_idle(); self.assertIn('CreateQER', state()['qers'])


class TestQueue(Base):
    def test_actions_run_in_order(self):
        mark = last_ev()
        for body in ({'name': 'tap', 'button': 'Bit rate'}, {'name': 'tap', 'button': 'Activate'}, {'name': 'tap', 'button': 'Status'}, {'name': 'tap', 'button': 'Deactivate'}, {'name': 'stop_app'}):
            self.accepted(body)
        self.assertNotEqual(state()['busy'], '')
        wait_idle()
        want = ['tap Bit rate', 'tap Activate', 'tap Status', 'tap Deactivate', 'close the app']
        exp = []
        for w in want: exp += [w + ' ...', w + (': closed' if w == 'close the app' else ': ok')]
        self.assertEqual(texts(mark), exp)

    def test_event_seq_and_time(self):
        mark = last_ev(); self.accepted({'name': 'mark', 'text': 'a'}); self.accepted({'name': 'mark', 'text': 'b'})
        ev = state(ev=mark)['events']; self.assertEqual([e[0] for e in ev], [mark + 1, mark + 2])
        self.assertTrue(all(abs(e[1] - time.time()) < 10 for e in ev))

    def test_busy_shown(self):
        self.accepted({'name': 'tap', 'button': 'Status'}); self.accepted({'name': 'tap', 'button': 'Status'})
        seen = set(); end = time.time() + 3
        while time.time() < end and len(seen) < 2:
            seen.add(state()['busy'] != ''); time.sleep(0.05)
        self.assertIn(True, seen); wait_idle(); self.assertEqual(state()['busy'], '')


class TestDemo(Base):
    def tearDown(self):
        post({'name': 'abort'}); time.sleep(0.3)

    def test_demo_blocks_other_actions_and_abort(self):
        for d in ('policy', 'tiers', 'na', 'templates', 'newtier', 'boost'):
            wait_idle(); wait_demo_end(12)
            mark = last_ev(); r = self.accepted({'name': 'demo', 'demo': d}); self.assertEqual(r['msg'], 'started')
            st = state(); self.assertTrue(st['job']['running']); self.assertEqual(st['job']['name'], d)
            for body in ({'name': 'play', 'point': 'Standard'}, {'name': 'point', 'point': 'Premium'}, {'name': 'tap', 'button': 'Status'}, {'name': 'stop_app'},
                         {'name': 'reattach'}, {'name': 'pfcp'}, {'name': 'qers'}):
                s, r = post(body); self.assertEqual(s, 200, body); self.assertFalse(r['ok'], body); self.assertEqual(r['msg'], 'a scripted demo is running', body)
            s, r = post({'name': 'demo', 'demo': 'policy'}); self.assertFalse(r['ok'])
            self.assertEqual(state()['load'], {'dl': 0.0, 'ul': 0.0}); self.assertIsNone(state()['cap'])
            self.assertEqual(state()['busy'], '')
            time.sleep(2.5); self.assertTrue(state()['job']['log'])
            r = self.accepted({'name': 'abort'}); self.assertEqual(r['msg'], 'aborted')
            self.assertFalse(state()['job']['running'])
            s, r = post({'name': 'abort'}); self.assertFalse(r['ok'])
            t = texts(mark); self.assertIn('scripted demo %s started' % d, t)
            # other actions work again right after the abort
            self.accepted({'name': 'mark', 'text': 'after abort'}); self.accepted({'name': 'tap', 'button': 'Status'}); wait_idle()
            wait_demo_end(12); time.sleep(2.2)   # let the aborted mock thread end (see test_abort_then_new_demo)

    def test_demo_finishes(self):
        mark = last_ev(); self.accepted({'name': 'demo', 'demo': 'policy'}); wait_demo_end(15)
        st = state(); self.assertEqual(st['job']['rc'], 0); self.assertEqual(len(st['job']['log']), 4)
        self.assertIn('scripted demo policy finished, rc 0', texts(mark))

    def test_demo_refused_while_actions_queued(self):
        self.accepted({'name': 'tap', 'button': 'Status'}); self.accepted({'name': 'tap', 'button': 'Status'})
        s, r = post({'name': 'demo', 'demo': 'policy'}); self.assertFalse(r['ok']); self.assertFalse(state()['job']['running'])
        wait_idle()

    def test_abort_then_new_demo(self):
        # server.py:136-147: the mock demo thread of an aborted demo keeps running and, after a new demo starts, it
        # sees S['job']['running'] True again, so it goes on logging steps into the new job and ends it early.
        wait_demo_end(12); self.accepted({'name': 'demo', 'demo': 'policy'}); self.accepted({'name': 'abort'})
        self.accepted({'name': 'demo', 'demo': 'tiers'})
        end = time.time() + 12
        while time.time() < end and state()['job']['running']: time.sleep(0.2)
        time.sleep(1); log = state()['job']['log']
        self.assertEqual(len(log), 4, log)   # one thread = 4 steps; two threads wrote more


class LoadBase(Base):
    # the load role: a second mock server; the helpers talk to LOAD_PORT while these tests run
    @classmethod
    def setUpClass(cls):
        global PORT; PORT = LOAD_PORT

    @classmethod
    def tearDownClass(cls):
        global PORT; PORT = DEMO_PORT


class TestLoadRole(LoadBase):
    def test_page_is_the_load_page(self):
        s, b = get('/'); self.assertEqual(s, 200)
        with open(HERE + '/load.html', 'rb') as f: self.assertEqual(b, f.read())
        self.assertEqual(state()['role'], 'load'); self.assertFalse(state()['demo_running'])

    def test_demo_actions_refused(self):
        for body in ({'name': 'play', 'point': 'Standard'}, {'name': 'tap', 'button': 'Activate'}, {'name': 'demo', 'demo': 'tiers'}, {'name': 'reattach'},
                     {'name': 'stop_app'}, {'name': 'pfcp'}, {'name': 'qers'}, {'name': 'point', 'point': 'Premium'}, {'name': 'abort'}):
            s, r = self.rejected(body); self.assertEqual(r['msg'], 'not available on this dashboard', body)

    def test_phone_endpoints_not_found(self):
        self.assertEqual(get('/api/shot')[0], 404); self.assertEqual(get('/api/applog')[0], 404)

    def test_load_out_of_range(self):
        for rate in (999, 30.01, -1, 'abc', None, 'nan', 'inf', 1e9): self.rejected({'name': 'load', 'dir': 'dl', 'rate': rate})
        self.rejected({'name': 'load', 'dir': 'dl'})
        self.assertEqual(state()['load'], {'dl': 0.0, 'ul': 0.0})

    def test_load_bad_dir(self):
        for dr in ('sideways', '', None, 'DL', 5): self.rejected({'name': 'load', 'dir': dr, 'rate': 5})
        self.rejected({'name': 'load', 'rate': 5})

    def test_cap_out_of_range(self):
        for rate in (0, 0.5, 41, 999, -3, 'x', None): self.rejected({'name': 'cap', 'rate': rate})
        self.rejected({'name': 'cap'}); self.assertIsNone(state()['cap'])

    def test_load_dirs_and_state(self):
        mark = last_ev()
        self.accepted({'name': 'load', 'dir': 'dl', 'rate': 7}); wait_idle(); self.assertEqual(state()['load'], {'dl': 7.0, 'ul': 0.0})
        self.accepted({'name': 'load', 'dir': 'ul', 'rate': 2.5}); wait_idle(); self.assertEqual(state()['load'], {'dl': 7.0, 'ul': 2.5})
        self.accepted({'name': 'load', 'dir': 'both', 'rate': 30}); wait_idle(); self.assertEqual(state()['load'], {'dl': 30.0, 'ul': 30.0})
        self.accepted({'name': 'load', 'dir': 'both', 'rate': 0}); wait_idle(); self.assertEqual(state()['load'], {'dl': 0.0, 'ul': 0.0})
        self.accepted({'name': 'load', 'dir': 'dl', 'rate': '4'}); wait_idle(); self.assertEqual(state()['load']['dl'], 4.0)
        self.accepted({'name': 'load_off'}); wait_idle(); self.assertEqual(state()['load'], {'dl': 0.0, 'ul': 0.0})
        t = texts(mark); self.assertIn('load dl 7 Mbit/s: ok', t); self.assertIn('load ul 2.5 Mbit/s: ok', t); self.assertIn('load both 30 Mbit/s: ok', t); self.assertIn('load off: ok', t)

    def test_cap_and_state(self):
        for r in (12, 1, 40, 2.5):
            self.accepted({'name': 'cap', 'rate': r}); wait_idle(); self.assertEqual(state()['cap'], float(r))
        self.accepted({'name': 'cap_off'}); wait_idle(); self.assertIsNone(state()['cap'])

    def test_cap_limits_samples(self):
        self.accepted({'name': 'load', 'dir': 'dl', 'rate': 30}); self.accepted({'name': 'cap', 'rate': 5}); wait_idle()
        t0 = int(time.time()); time.sleep(3.5)
        dl = [s[1] for s in state(since=t0)['samples']]; self.assertTrue(dl)
        self.assertTrue(all(0 < x <= 5 * 1.04 for x in dl), dl)
        self.accepted({'name': 'stop_all'}); wait_idle()

    def test_stop_all(self):
        self.accepted({'name': 'load', 'dir': 'both', 'rate': 9}); self.accepted({'name': 'cap', 'rate': 9}); wait_idle()
        st = state(); self.assertEqual(st['load'], {'dl': 9.0, 'ul': 9.0}); self.assertEqual(st['cap'], 9.0)
        self.accepted({'name': 'stop_all'}); wait_idle()
        st = state(); self.assertEqual(st['load'], {'dl': 0.0, 'ul': 0.0}); self.assertIsNone(st['cap'])


class TestDemoGuard(LoadBase):
    # the demo dashboard writes run/demo.running (its pid) while a scripted demo runs; the load role then refuses
    FLAG = property(lambda self: TMP + '/demo.running')

    def tearDown(self):
        try: os.remove(self.FLAG)
        except OSError: pass

    def test_refused_while_a_demo_runs(self):
        open(self.FLAG, 'w').write(str(os.getpid()))   # a live pid
        self.assertTrue(state()['demo_running'])
        for body in ({'name': 'load', 'dir': 'dl', 'rate': 5}, {'name': 'cap', 'rate': 5}, {'name': 'load_off'}, {'name': 'stop_all'}):
            s, r = post(body); self.assertEqual(s, 200); self.assertFalse(r['ok'], body); self.assertEqual(r['msg'], 'a scripted demo is running')
        self.assertEqual(state()['load'], {'dl': 0.0, 'ul': 0.0})
        os.remove(self.FLAG); self.assertFalse(state()['demo_running'])
        self.accepted({'name': 'load', 'dir': 'dl', 'rate': 3}); wait_idle(); self.accepted({'name': 'stop_all'}); wait_idle()

    def test_stale_flag_is_ignored(self):
        p = subprocess.Popen([sys.executable, '-c', 'pass']); p.wait()   # a pid that no longer exists
        open(self.FLAG, 'w').write(str(p.pid)); self.assertFalse(state()['demo_running'])
        self.accepted({'name': 'load', 'dir': 'dl', 'rate': 3}); wait_idle(); self.accepted({'name': 'stop_all'}); wait_idle()
        open(self.FLAG, 'w').write('junk'); self.assertFalse(state()['demo_running'])


class TestViewOnly(unittest.TestCase):
    # the server started with --view-only: every control is refused, the phone routes are refused, the state says so, and the pages disable their controls
    P = VIEW_PORT

    def test_state_says_view_only_and_the_normal_servers_do_not(self):
        s, b = get('/api/state', port=self.P); self.assertEqual(s, 200); self.assertIs(json.loads(b)['view_only'], True)
        self.assertIs(state()['view_only'], False)

    def test_every_control_is_refused_and_nothing_runs(self):
        for body in ({'name': 'tap', 'button': 'Activate'}, {'name': 'load', 'dl': 5}, {'name': 'demo', 'which': 'policy'}, {}):
            s, r = post(body, port=self.P)
            self.assertEqual(s, 403, body); self.assertFalse(r['ok']); self.assertIn('view only', r['msg'])
        s, b = get('/api/state', port=self.P); d = json.loads(b)
        self.assertFalse(d['job']['running']); self.assertEqual(d['busy'], '')

    def test_the_phone_routes_are_refused(self):
        for u in ('/api/shot', '/api/applog'):
            s, _ = get(u, port=self.P); self.assertEqual(s, 403, u)

    def test_the_page_disables_its_controls_when_the_state_says_view_only(self):
        for name in ('index.html', 'load.html'):
            h = open(os.path.join(HERE, name), encoding='utf-8').read()
            self.assertIn('function viewOnly()', h, name); self.assertIn('if(d.view_only)viewOnly();', h, name)
            self.assertIn("querySelectorAll('button,input,select,textarea')", h, name)

    def test_the_server_page_is_served(self):
        s, b = get('/', port=self.P); self.assertEqual(s, 200); self.assertIn(b'viewOnly', b)


if __name__ == '__main__':
    try: unittest.main(verbosity=2)
    finally: tearDownModule()
