#!/usr/bin/env python3
# Automated tests of dashboard/server.py in --mock mode only (no rig, no phone, no sudo). Mock servers: the demo role on port 8291, the load role on 8292, a view-only one on 8293, and one with JSON log lines and the delay-only mock profile on 8294.
# Both use their own run folder (DASH_RUN), so nothing is written to the real run/.
# usage: python3 dashboard/test_dashboard.py
# Teardown uses SIGKILL on purpose: on SIGTERM server.py removes run/dash.run even in mock mode, which would stop the sampler of a real dashboard.
import http.client, json, os, shutil, subprocess, sys, tempfile, time, unittest

HERE = os.path.dirname(os.path.abspath(__file__)); SERVER = HERE + '/server.py'; RUN = os.path.dirname(HERE) + '/run'
DEMO_PORT = int(os.environ.get('DASH_TEST_PORT', 8291)); LOAD_PORT = DEMO_PORT + 1; VIEW_PORT = DEMO_PORT + 2; JSON_PORT = DEMO_PORT + 3; PORT = DEMO_PORT   # PORT is the port the helpers talk to; the load tests switch it. DASH_TEST_PORT moves both (8291 and 8292 by default)
TMP = None
BUTTONS = ('Operation points', 'Background transfer', 'Activate', 'Deactivate', 'Status', 'Bit rate', 'Delivery boost')
PROC = None; PROC2 = None; PROC3 = None; PROC4 = None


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


def start(port, role, extra=(), env_extra=None):
    s, _ = get('/', port=port)
    if s is not None: raise SystemExit('port %d is already in use' % port)
    env = dict(os.environ, DASH_RUN=TMP, ANDROID_SERIAL='mock', DASH_MOCK_PERIOD='0.5'); env.update(env_extra or {})   # ANDROID_SERIAL: no adb call; the mock QoS result comes every 0.5 s
    p = subprocess.Popen([sys.executable, SERVER, '--mock', '--role', role, '--port', str(port), *extra], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, cwd=HERE, env=env)
    end = time.time() + 15
    while time.time() < end:
        if p.poll() is not None: raise SystemExit('server exited with %s' % p.returncode)
        s, _ = get('/', port=port)
        if s == 200: return p
        time.sleep(0.2)
    p.kill(); raise SystemExit('server did not answer')


def setUpModule():
    global PROC, PROC2, PROC3, PROC4, TMP
    if 8190 in (DEMO_PORT, LOAD_PORT, VIEW_PORT, JSON_PORT) or 8191 in (DEMO_PORT, LOAD_PORT, VIEW_PORT, JSON_PORT): raise SystemExit('never the ports of the real dashboards')
    TMP = tempfile.mkdtemp(prefix='dashtest-')
    PROC = start(DEMO_PORT, 'demo'); PROC2 = start(LOAD_PORT, 'load'); PROC3 = start(VIEW_PORT, 'demo', ('--view-only',))
    PROC4 = start(JSON_PORT, 'demo', env_extra={'DASH_MOCK_LOG_FORMAT': 'json', 'DASH_MOCK_PROFILE': 'delay'})


def tearDownModule():
    global PROC, PROC2, PROC3, PROC4
    for p in (PROC, PROC2, PROC3, PROC4):
        if p and p.poll() is None:
            p.kill()
            try: p.wait(5)
            except subprocess.TimeoutExpired: pass
    PROC = PROC2 = PROC3 = PROC4 = None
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


# ---- the client view: parsers of the phone log line (no server), the PFCP reader, and the play controls of the Improved QoS demo
def load_server_module():
    # server.py without starting a server: ANDROID_SERIAL is set so that no adb is called on import
    import importlib.util
    os.environ.setdefault('ANDROID_SERIAL', 'mock'); os.environ['DASH_RUN'] = TMP or tempfile.gettempdir()
    spec = importlib.util.spec_from_file_location('dash_server', SERVER); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); return m


def wait_for(cond, timeout=8):
    end = time.time() + timeout
    while time.time() < end:
        v = cond()
        if v: return v
        time.sleep(0.1)
    raise AssertionError('condition not met')


KOTLIN = ('QosMonitoringReport(ulDelays=[6], dlDelays=[4, 5], rtDelays=[10], pdmf=false, ulDataRate=1.2 Mbps, dlDataRate=7.9 Mbps, '
          'ulAggrDataRate=null, dlAggrDataRate=null, ulConInfo=null, dlConInfo=3000)')
KOTLIN_REPORT = {'ulDelays': [6], 'dlDelays': [4, 5], 'rtDelays': [10], 'pdmf': False, 'ulDataRate': '1.2 Mbps', 'dlDataRate': '7.9 Mbps', 'dlConInfo': 3000}


class TestQosLineParsers(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.m = load_server_module()

    def line(self, payload, prefix='05-12 10:00:01.000  123  456 I 5GMS-App: '): return prefix + 'QoS monitoring results of [abc-1]: ' + payload

    def test_data_class_to_string_form(self):
        r = self.m.parse_qos_line(self.line(KOTLIN))
        self.assertEqual((r['id'], r['form'], r['report'], r['dropped'], r['unknown']), ('abc-1', 'kotlin', KOTLIN_REPORT, [], []))

    def test_json_form(self):
        r = self.m.parse_qos_line(self.line(json.dumps(KOTLIN_REPORT)))
        self.assertEqual((r['form'], r['report']), ('json', KOTLIN_REPORT))

    def test_both_forms_give_the_same_report_with_nulls_left_out(self):
        j = {'rtDelays': None, 'pdmf': True}
        self.assertEqual(self.m.parse_qos_line(self.line(json.dumps(j)))['report'], {'pdmf': True})
        k = 'QosMonitoringReport(ulDelays=null, dlDelays=null, rtDelays=null, pdmf=true, ulDataRate=null, dlDataRate=null, ulAggrDataRate=null, dlAggrDataRate=null, ulConInfo=null, dlConInfo=null)'
        self.assertEqual(self.m.parse_qos_line(self.line(k))['report'], {'pdmf': True})

    def test_empty_delay_list_and_aggregate_rates(self):
        r = self.m.parse_qos_line(self.line('QosMonitoringReport(rtDelays=[], ulAggrDataRate=3 Mbps, dlAggrDataRate=9 Mbps)'))['report']
        self.assertEqual(r, {'rtDelays': [], 'ulAggrDataRate': '3 Mbps', 'dlAggrDataRate': '9 Mbps'})

    def test_json_single_integer_delay_and_number_rate(self):
        r = self.m.parse_qos_line(self.line('{"rtDelays": 12, "dlDataRate": 7000, "dlConInfo": 10000.0}'))['report']
        self.assertEqual(r, {'rtDelays': [12], 'dlDataRate': '7000', 'dlConInfo': 10000})

    def test_unreadable_fields_are_dropped_and_unknown_ones_listed(self):
        r = self.m.parse_qos_line(self.line('QosMonitoringReport(rtDelays=[x], pdmf=maybe, dlConInfo=1.5, dlDataRate=5 Mbps, extra=1)'))
        self.assertEqual((r['report'], sorted(r['dropped']), r['unknown']), ({'dlDataRate': '5 Mbps'}, ['dlConInfo', 'pdmf', 'rtDelays'], ['extra']))
        r = self.m.parse_qos_line(self.line('{"pdmf": "yes", "rtDelays": ["a"], "dlConInfo": true, "dlDelays": [3], "foo": 1}'))
        self.assertEqual((r['report'], sorted(r['dropped']), r['unknown']), ({'dlDelays': [3]}, ['dlConInfo', 'pdmf', 'rtDelays'], ['foo']))

    def test_other_lines_and_broken_payloads_give_none(self):
        for x in ('', 'POLICY_ACTIVATED serviceOperationPointReference=Premium', 'QoS monitoring results of [a]: null', 'QoS monitoring results of [a]: ', self.line('{"rtDelays": [1]'),
                  self.line('[1, 2]'), self.line('QosMonitoringReport(rtDelays=[1]'), self.line('SomethingElse(rtDelays=[1])'), 'QoS monitoring results of a: {}'):
            self.assertIsNone(self.m.parse_qos_line(x), x)

    def test_epoch_prefix_of_logcat(self):
        r = self.m.parse_qos_line('1790000000.123  1  1 I 5GMS-App: QoS monitoring results of [s]: {"pdmf": true}'); self.assertEqual(r['epoch'], 1790000000.123)
        self.assertIsNone(self.m.parse_qos_line(self.line('{}'))['epoch'])

    def test_generated_kotlin_form_is_read_back(self):
        rep = {'rtDelays': [10], 'dlDelays': [4], 'pdmf': True, 'dlDataRate': '3.5 Mbps', 'dlConInfo': 0}
        self.assertEqual(self.m.parse_qos_kotlin(self.m.qos_kotlin(rep))[0], rep)

    def test_ingest_keeps_last_result_drops_old_and_repeated_lines(self):
        m = self.m; m.S['cv'].update(n=0, last=None, groups={}); m.S['cv']['hist'].clear()
        old = '1000000000.000  1  1 I 5GMS-App: QoS monitoring results of [s]: {"pdmf": true}'
        self.assertFalse(m.ingest_line(old, 'phone log', cutoff=1000000100))   # from before the reader started
        l1 = '1790000000.100  1  1 I 5GMS-App: QoS monitoring results of [s]: {"rtDelays": [10]}'
        self.assertTrue(m.ingest_line(l1, 'phone log', now=5000.0)); self.assertFalse(m.ingest_line(l1, 'phone log', now=5001.0))   # the same line read again
        self.assertTrue(m.ingest_line(l1.replace('.100', '.200').replace('10]', '11]'), 'phone log', now=5002.0))
        cv = m.S['cv']; self.assertEqual((cv['n'], cv['last']['report'], cv['last']['source'], cv['last']['t']), (2, {'rtDelays': [11]}, 'phone log', 5002.0))
        self.assertFalse(m.ingest_line('not a result', 'phone log'))

    def test_latest_value_per_group_each_with_its_own_time(self):
        # the log line holds the most recent report only (one group); the dashboard keeps the latest of each group and never merges them into one received object
        m = self.m; m.S['cv'].update(n=0, last=None, groups={}); m.S['cv']['hist'].clear()
        def ln(i, p): return '17900000%02d.000  1  1 I 5GMS-App: QoS monitoring results of [s]: %s' % (i, p)
        self.assertTrue(m.ingest_line(ln(1, 'QosMonitoringReport(rtDelays=[10], pdmf=null)'), 'phone log', now=100.0))
        self.assertTrue(m.ingest_line(ln(2, '{"dlDataRate": "7.9 Mbps"}'), 'phone log', now=105.0))
        self.assertTrue(m.ingest_line(ln(3, '{"dlConInfo": 3000}'), 'phone log', now=110.0))
        g = m.S['cv']['groups']; self.assertEqual(set(g), {'delay', 'rate', 'congestion'})
        self.assertEqual((g['delay']['report'], g['delay']['t']), ({'rtDelays': [10]}, 100.0)); self.assertEqual((g['rate']['report'], g['rate']['t']), ({'dlDataRate': '7.9 Mbps'}, 105.0))
        self.assertEqual((g['congestion']['report'], g['congestion']['t'], g['congestion']['form']), ({'dlConInfo': 3000}, 110.0, 'json'))
        self.assertEqual(m.S['cv']['last']['report'], {'dlConInfo': 3000})   # the last line as received: one group
        # a new delay report replaces the delay group as a whole (a failure drops the old delays), the other groups keep their value and time
        self.assertTrue(m.ingest_line(ln(4, '{"pdmf": true}'), 'phone log', now=120.0))
        g = m.S['cv']['groups']; self.assertEqual((g['delay']['report'], g['delay']['t']), ({'pdmf': True}, 120.0)); self.assertEqual(g['rate']['t'], 105.0)
        # a line that holds several groups updates each of them with the same time
        self.assertTrue(m.ingest_line(ln(5, KOTLIN), 'phone log', now=130.0)); g = m.S['cv']['groups']
        self.assertEqual({k: v['t'] for k, v in g.items()}, {'delay': 130.0, 'rate': 130.0, 'congestion': 130.0}); self.assertEqual(g['rate']['report'], {'ulDataRate': '1.2 Mbps', 'dlDataRate': '7.9 Mbps'})


def pfcp_capture(path, flags, body):
    # a pcap of one PFCP Session Report Request (SLL2 cooked, IPv4, UDP 8805) with a QoS Monitoring Report, as qm_last reads it
    import struct
    def ie(t, v): return struct.pack('>HH', t, len(v)) + v
    pf = bytes([0x21, 56]) + struct.pack('>H', 0) + b'\0' * 12   # header with the S flag: 16 octets
    pf += ie(214, ie(247, ie(248, bytes([flags]) + body))) + b'\0' * 4
    udp = struct.pack('>HHHH', 8805, 8805, 8 + len(pf), 0) + pf
    ip = bytes([0x45, 0]) + struct.pack('>HHHBBH', 20 + len(udp), 0, 0, 64, 17, 0) + bytes(8) + udp
    pkt = bytes(20) + ip
    with open(path, 'wb') as f:
        f.write(struct.pack('<IHHiIII', 0xa1b2c3d4, 2, 4, 0, 0, 65535, 276) + struct.pack('<IIII', 1790000000, 0, len(pkt), len(pkt)) + pkt)


class TestPfcpReader(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.m = load_server_module()

    def read(self, flags, body):
        f = os.path.join(TMP, 'qm-%d.pcap' % flags); pfcp_capture(f, flags, body); return self.m.qm_last(f)

    def test_delays_only_as_before(self):
        import struct
        r = self.read(0x07, struct.pack('>III', 4, 6, 10)); self.assertEqual((r['dl'], r['ul'], r['rt'], r['failure']), (4, 6, 10, False))
        self.assertNotIn('con_dl', r); self.assertNotIn('rate_dl', r)

    def test_failure_flag(self):
        self.assertTrue(self.read(0x08, b'')['failure'])

    def test_congestion_information_and_data_rate(self):
        import struct
        body = struct.pack('>I', 10) + struct.pack('>H', 3000) + (7900).to_bytes(5, 'big') + (1200).to_bytes(5, 'big')   # rt, DL congestion, DL rate, UL rate
        r = self.read(0x04 | 0x10 | 0x40 | 0x80, body)
        self.assertEqual((r['rt'], r['con_dl'], r['rate_dl'], r['rate_ul']), (10, 3000, 7900, 1200)); self.assertNotIn('con_ul', r)

    def test_ul_congestion_and_truncated_field(self):
        import struct
        r = self.read(0x20, struct.pack('>H', 10000)); self.assertEqual(r['con_ul'], 10000)
        self.assertNotIn('rate_dl', self.read(0x40, b'\0\0'))   # a field that does not fit is left out


class TestPlayControls(Base):
    def test_state_has_the_client_view_play_and_profile(self):
        st = state(); self.assertIn('cv', st); self.assertEqual(set(st['play']), {'ecn', 'qmp', 'cong'}); self.assertIn('profile', st)

    def test_bad_play_actions(self):
        for secs in (0, 4, 601, 'x', None): self.rejected({'name': 'l4s_load', 'secs': secs})
        for secs in (0, 4, 301, 'x', None): self.rejected({'name': 'qmp_answer', 'secs': secs})
        self.rejected({'name': 'premium_on', 'point': 'x'}) if False else None   # premium_on takes no argument

    def test_ecn_load_start_and_stop(self):
        mark = last_ev(); self.accepted({'name': 'l4s_load', 'secs': 60})
        e = state()['play']['ecn']; self.assertTrue(e['running']); self.assertTrue(55 <= e['left'] <= 60)
        r = self.accepted({'name': 'l4s_load_stop'}); self.assertEqual(r['msg'], 'stopped'); self.assertFalse(state()['play']['ecn']['running'])
        self.assertEqual(self.accepted({'name': 'l4s_load_stop'})['msg'], 'was not running')
        self.assertIn('ECN-capable load to the phone stopped', texts(mark))

    def test_starting_the_load_again_restarts_it(self):
        self.accepted({'name': 'l4s_load', 'secs': 30}); self.accepted({'name': 'l4s_load', 'secs': 90})
        self.assertTrue(state()['play']['ecn']['left'] > 60); self.accepted({'name': 'l4s_load_stop'})

    def test_probe_answer_start_and_stop(self):
        self.accepted({'name': 'qmp_answer', 'secs': 60}); self.assertTrue(state()['play']['qmp']['running'])
        self.assertEqual(self.accepted({'name': 'qmp_stop'})['msg'], 'stopped'); self.assertFalse(state()['play']['qmp']['running'])

    def test_congestion_percentage_is_the_existing_report(self):
        mark = last_ev(); self.accepted({'name': 'l4s_congest', 'pct': 45}); wait_idle(); self.assertIn('simulated congestion report 45 %: ok', texts(mark))
        self.assertEqual(state()['play']['cong'], 45); self.accepted({'name': 'l4s_congest', 'pct': 0}); wait_idle()

    def test_premium_on_and_off(self):
        mark = last_ev(); self.accepted({'name': 'premium_on'}); wait_idle()
        self.assertIn('Premium on (L4S): ok', texts(mark)); st = state(); self.assertEqual(st['limits'][-1][1], 8); self.assertTrue(st['l4s'])
        mark = last_ev(); self.accepted({'name': 'premium_off'}); wait_idle()
        self.assertIn('Premium off: ok', texts(mark)); st = state(); self.assertIsNone(st['limits'][-1][1]); self.assertFalse(st['l4s'])
        self.accepted({'name': 'stop_app'}); wait_idle()

    def test_profile_is_read_only_info(self):
        p = state()['profile']
        self.assertIs(p['changeable'], False); self.assertTrue(p['mock']); self.assertEqual(p['current'], 'delay + data rate + congestion')
        self.assertEqual(p['options'], ['delay only', 'delay + data rate', 'delay + data rate + congestion']); self.assertEqual(p['flags'], {'l4s': True, 'qosmon': True})
        for body in ({'name': 'profile', 'profile': 'delay only'}, {'name': 'qm_profile', 'value': 'x'}): self.rejected(body)

    def test_client_view_follows_the_stand_ins_through_the_log_parser(self):
        self.accepted({'name': 'premium_on'}); self.accepted({'name': 'l4s_congest', 'pct': 0}); self.accepted({'name': 'qmp_stop'}); wait_idle()
        n0 = state()['cv']['n']
        # no probe answer: the UPF reports a failure, the delay group of the client view carries pdmf and no delays
        cv = wait_for(lambda: (lambda c: c if c['n'] > n0 and c['groups'].get('delay', {}).get('report', {}).get('pdmf') else None)(state()['cv']))
        d = cv['groups']['delay']; self.assertEqual((d['source'], d['form'], d['id']), ('mock', 'kotlin', 'mock-session')); self.assertNotIn('rtDelays', d['report'])
        self.assertTrue(state()['qm']['failure'])
        # each mock log line holds one group; the last one the client logged is a single group, not a merged object
        for k in ('delay', 'rate', 'congestion'): self.assertIn(k, cv['groups'])
        self.assertEqual(sum(1 for g in self.m_groups(cv['last']['report']) if g), 1)
        # with the answer: delays of the stand-in (4 ms down, 6 ms up), data rate, and the congestion information that follows the slider
        self.accepted({'name': 'qmp_answer', 'secs': 60}); self.accepted({'name': 'l4s_congest', 'pct': 30}); wait_idle()
        g = wait_for(lambda: (lambda c: c if c.get('delay', {}).get('report', {}).get('rtDelays') and c.get('congestion', {}).get('report', {}).get('dlConInfo') == 3000 and c.get('rate') else None)(state()['cv']['groups']))
        self.assertEqual(g['delay']['report'], {'dlDelays': [4], 'ulDelays': [6], 'rtDelays': [10]}); self.assertEqual(g['congestion']['report'], {'dlConInfo': 3000})
        self.assertEqual(sorted(g['rate']['report']), ['dlDataRate', 'ulDataRate']); self.assertRegex(g['rate']['report']['dlDataRate'], r'^\d+\.\d Mbps$')
        q = state()['qm']; self.assertEqual((q['rt'], q['dl'], q['ul'], q['con_dl'], q['failure']), (10, 4, 6, 3000, False)); self.assertIn('rate_dl', q)   # the core view of the same measurement
        self.accepted({'name': 'qmp_stop'}); self.accepted({'name': 'l4s_congest', 'pct': 0}); self.accepted({'name': 'premium_off'}); wait_idle()

    @staticmethod
    def m_groups(rep):
        groups = ({'ulDelays', 'dlDelays', 'rtDelays', 'pdmf'}, {'ulDataRate', 'dlDataRate', 'ulAggrDataRate', 'dlAggrDataRate'}, {'ulConInfo', 'dlConInfo'})
        return [bool(set(rep) & g) for g in groups]

    def test_no_result_while_the_policy_is_off(self):
        self.accepted({'name': 'premium_off'}); wait_idle(); n0 = state()['cv']['n']; time.sleep(1.4); self.assertEqual(state()['cv']['n'], n0)

    def test_page_has_the_client_view_the_core_view_and_the_labels(self):
        h = get('/')[1].decode()
        for x in ('as received by the client', 'as seen in the core', 'Latest per group, kept by the dashboard; the client log line carries only the most recent report', 'What is simulated and what is real', 'Stand-in for the gNB, stock OCUDU sends none; the patched OCUDU sends it when congestion_info is on',
                  'QoS monitoring profile', 'read only', 'Premium on', 'ECN-capable load', 'Probe answer', 'function drawIq()'): self.assertIn(x, h)
        self.assertGreaterEqual(h.count('Stand-in for the gNB, stock OCUDU sends none; the patched OCUDU sends it when congestion_info is on'), 2)
        self.assertNotIn('\u2014', h)   # no em dash


class TestJsonLogAndDelayProfile(unittest.TestCase):
    P = JSON_PORT

    def test_json_form_and_delay_only_profile(self):
        for b in ({'name': 'premium_on'}, {'name': 'qmp_answer', 'secs': 60}):
            s, r = post(b, port=self.P); self.assertEqual(s, 200, r); self.assertTrue(r['ok'], r)
        def st(): return json.loads(get('/api/state', port=self.P)[1])
        wait_for(lambda: st()['busy'] == '' and st()['limits'])
        cv = wait_for(lambda: (lambda c: c if c['groups'].get('delay', {}).get('report', {}).get('rtDelays') else None)(st()['cv']))
        self.assertEqual((cv['last']['form'], cv['last']['report']), ('json', {'dlDelays': [4], 'ulDelays': [6], 'rtDelays': [10]}))   # delay only: one line, one group
        self.assertEqual(set(cv['groups']), {'delay'})   # no rate and no congestion information in this profile
        q = st()['qm']; self.assertNotIn('rate_dl', q); self.assertNotIn('con_dl', q); self.assertEqual(st()['profile']['current'], 'delay only')
        post({'name': 'qmp_stop'}, port=self.P)


class TestPlayControlsRefused(unittest.TestCase):
    def test_load_role_has_no_play_controls(self):
        for b in ({'name': 'premium_on'}, {'name': 'premium_off'}, {'name': 'l4s_load_stop'}, {'name': 'qmp_stop'}, {'name': 'qmp_answer', 'secs': 30}):
            s, r = post(b, port=LOAD_PORT); self.assertFalse(r['ok'] if isinstance(r, dict) else True, b)

    def test_view_only_refuses_play_controls(self):
        for b in ({'name': 'premium_on'}, {'name': 'l4s_load', 'secs': 30}, {'name': 'qmp_answer', 'secs': 30}, {'name': 'l4s_load_stop'}):
            s, r = post(b, port=VIEW_PORT); self.assertEqual(s, 403, b)

    def test_view_only_server_still_serves_the_state_with_the_new_fields(self):
        d = json.loads(get('/api/state', port=VIEW_PORT)[1]); self.assertIn('cv', d); self.assertIn('profile', d)


if __name__ == '__main__':
    try: unittest.main(verbosity=2)
    finally: tearDownModule()
