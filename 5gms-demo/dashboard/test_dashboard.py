#!/usr/bin/env python3
# Automated tests of dashboard/server.py in --mock mode only (no rig, no phone, no sudo). Mock servers: the demo role on port 8291, the load role on 8292, a view-only one on 8293, and one with JSON log lines and the delay-only mock profile on 8294.
# Both use their own run folder (DASH_RUN), so nothing is written to the real run/.
# usage: python3 dashboard/test_dashboard.py
# Teardown uses SIGKILL on purpose: on SIGTERM server.py removes run/dash.run even in mock mode, which would stop the sampler of a real dashboard.
import http.client, json, os, shutil, subprocess, sys, tempfile, time, unittest
import test_studies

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
    env = dict(os.environ, DASH_RUN=TMP, ANDROID_SERIAL='mock', DASH_MOCK_PERIOD='0.5'); [env.pop(k, None) for k in ('MP_PORTAL_URL', 'RIG_SERVICE_ID', 'RIG_UPF_IP', 'APP_EXTRAS', 'RIG_SERVICE_URL_COMPONENT')]; env.update(env_extra or {})   # ANDROID_SERIAL: no adb call; the mock QoS result comes every 0.5 s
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
    PROC4 = start(JSON_PORT, 'demo', env_extra={'DASH_MOCK_LOG_FORMAT': 'json', 'DASH_MOCK_PROFILE': 'delay', 'MP_PORTAL_URL': 'http://portal.example:9000/'})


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
        self.assertEqual(state()['demos'], ['policy', 'tiers', 'na', 'templates', 'newtier', 'boost', 'l4s', 'bdt-live', 'bdt-deactivate'])
        s, b = get('/'); page = b.decode()
        import re
        for name in re.findall(r'data-newdemo="(\w+)"', page): self.assertIn(name, state()['demos'])
        self.assertEqual(sorted(re.findall(r'data-newdemo="(\w+)"', page)), ['boost', 'newtier', 'templates'])
        for m in re.findall(r'"name":"demo","demo":"([\w-]+)"', page): self.assertIn(m, state()['demos'])
        self.assertNotIn('not run yet', page)   # D3, D4, D5 ran on the rig (Project-Records evidence e2e-all-features-2026-11-24)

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
    [os.environ.pop(k, None) for k in ('MP_PORTAL_URL', 'RIG_SERVICE_ID', 'RIG_UPF_IP', 'APP_EXTRAS', 'RIG_SERVICE_URL_COMPONENT')]; os.environ.setdefault('ANDROID_SERIAL', 'mock'); os.environ['DASH_RUN'] = TMP or tempfile.gettempdir()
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


class TestImprovedQosLaunch(Base):
    def test_state_names_the_launch_extras(self):
        a = state()['app_extras']; self.assertEqual((a['extras'], a['source']), ('--ez detail_qos_monitoring true --ez detail_l4s_capable true', 'default'))

    def test_play_with_the_l4s_flag_is_accepted_and_the_flag_must_be_boolean(self):
        mark = last_ev(); self.accepted({'name': 'play', 'point': 'Premium', 'l4s': True}); self.accepted({'name': 'play', 'point': 'Premium', 'l4s': 'yes'}); wait_idle()
        self.assertEqual(texts(mark).count('launch the app with Premium: ok'), 2); self.accepted({'name': 'stop_app'}); wait_idle()

    def test_page_launches_the_improved_qos_demo_with_the_flag_and_explains_why(self):
        h = get('/')[1].decode()
        for x in ("{name:'play',point:'Premium',l4s:true}", 'App launch extras', 'TS 26.512 clause 4.7.3', 'APP_EXTRAS in the server environment', 'function failSince(', 'FAILED: '): self.assertIn(x, h)
        self.assertNotIn('\u2014', h)


class TestPlayControlsRefused(unittest.TestCase):
    def test_load_role_has_no_play_controls(self):
        for b in ({'name': 'premium_on'}, {'name': 'premium_off'}, {'name': 'l4s_load_stop'}, {'name': 'qmp_stop'}, {'name': 'qmp_answer', 'secs': 30}):
            s, r = post(b, port=LOAD_PORT); self.assertFalse(r['ok'] if isinstance(r, dict) else True, b)

    def test_view_only_refuses_play_controls(self):
        for b in ({'name': 'premium_on'}, {'name': 'l4s_load', 'secs': 30}, {'name': 'qmp_answer', 'secs': 30}, {'name': 'l4s_load_stop'}):
            s, r = post(b, port=VIEW_PORT); self.assertEqual(s, 403, b)

    def test_view_only_server_still_serves_the_state_with_the_new_fields(self):
        d = json.loads(get('/api/state', port=VIEW_PORT)[1]); self.assertIn('cv', d); self.assertIn('profile', d)


# ---- Service URL control, BDT tab and the portal links
MP_DEV = os.environ.get('MP_DEV_DIR', os.path.expanduser('~/work-5gms-rel19/mp-dev'))   # a checkout of rt-media-application-provider, for the check that the linked tabs exist (skipped without it)
EVIDENCE_URL = 'http://launch.3gppservices.org/ms/com.example.realnet?af-host-address=10.45.0.1:7777'   # run A of Project-Records evidence/service-url-intent-2026-11-17


class TestServiceUrlParsers(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.m = load_server_module(); cls.m.S['mock'] = True

    def test_status_of_the_log_line(self):
        f = self.m.parse_service_url_status
        self.assertEqual(f('11-17 14:46:14.671 28293 28293 I 5GMS-ServiceUrlActivity: Service URL intent: HTTP 200'), 200)   # a line of the evidence logs
        self.assertEqual(f('1700000000.123  1  1 I 5GMS-ServiceUrlActivity: Service URL intent: HTTP 501\r\n'), 501)
        self.assertEqual(f('Service URL intent: HTTP 502'), 502)
        self.assertEqual(f('Service URL intent: HTTP 200\nService URL intent: HTTP 501'), 501)   # the last one
        for t in ('', None, 'Service URL intent: no status in 15 s', 'Service URL intent: HTTP 20', 'Service URL intent: HTTP 2000', 'service url intent: http 200', 'HTTP 200'):
            self.assertIsNone(f(t), t)

    def test_url_as_in_the_evidence(self):
        b = self.m.build_service_url
        self.assertEqual(b({}), EVIDENCE_URL)   # run A
        self.assertEqual(b({'entry': True, 'content_id': 'news-42'}), EVIDENCE_URL + '&media-entry-point=http%3A%2F%2F10.45.0.1%3A8080%2Fm4d%2Fprovisioning-session-mock-session%2Fmanifest.mpd&content-id=news-42')   # run C, session id of the mock
        self.assertEqual(b({'content_type': 'application/dash+xml', 'content_id': 'news-42'}), EVIDENCE_URL + '&content-type=application%2Fdash%2Bxml&content-id=news-42')   # run E
        self.assertIn('&service-operation-point=Standard', b({'entry': True, 'point': 'Standard', 'content_id': 'news-42'}))   # run D

    def test_only_parameters_that_the_parser_reads(self):
        # PARAM_* of ServiceUrlParser.kt (msh-dev), the ones this control builds
        import re
        reads = {'af-host-address', 'media-entry-point', 'service-operation-point', 'content-type', 'content-id'}
        url = self.m.build_service_url({'entry': True, 'point': 'Premium', 'content_id': 'a.b_c-1'}); names = set(re.findall(r'[?&]([a-z-]+)=', url))
        self.assertTrue(names <= reads, names); self.assertEqual(names, {'af-host-address', 'media-entry-point', 'service-operation-point', 'content-id'})
        self.assertEqual(set(re.findall(r'[?&]([a-z-]+)=', self.m.build_service_url({'content_type': 'application/dash+xml'}))), {'af-host-address', 'content-type'})

    def test_refusals(self):
        b = self.m.build_service_url
        for d in ({'entry': True, 'content_type': 'application/dash+xml'},   # the parser makes media-entry-point with content-type an error
                  {'entry': 1}, {'entry': 'yes'}, {'content_type': 'video/mp4'}, {'content_id': 'a b'}, {'content_id': 'x&access-token=1'}, {'content_id': "x'"}, {'content_id': 'x' * 65}, {'content_id': 7},
                  {'point': 'Gold'}, {'point': 'BDT-live'}, {'point': 'Standard&x=1'}):
            with self.assertRaises(ValueError, msg=d): b(d)

    def test_url_characters_are_those_that_rig_sh_accepts(self):
        import re
        rx = re.compile(r'^https?://launch\.3gppservices\.org/ms/[A-Za-z0-9._%-]+\?[A-Za-z0-9._~:/?%=&-]+$')   # the pattern of service_url() in rig.sh
        for d in ({}, {'entry': True, 'content_id': 'news-42', 'point': 'Premium'}, {'content_type': 'application/dash+xml', 'content_id': 'a.b_c'}): self.assertRegex(self.m.build_service_url(d), rx)

    def test_session_id_is_needed_in_rig_mode(self):
        m = self.m; m.S['mock'] = False; old = m.RIGDIR
        try:
            with tempfile.TemporaryDirectory() as d:
                m.RIGDIR = d
                with self.assertRaises(ValueError): m.build_service_url({'entry': True})
                self.assertEqual(m.build_service_url({}), EVIDENCE_URL)   # session only: no session id needed
                os.makedirs(d + '/log'); open(d + '/log/real5gms.session', 'w').write('4186ca1a-ed6d-41f1-9f5c-8bdfbb22b7a5\n')
                self.assertIn('provisioning-session-4186ca1a-ed6d-41f1-9f5c-8bdfbb22b7a5%2Fmanifest.mpd', m.build_service_url({'entry': True}))
                open(d + '/log/real5gms.session', 'w').write('../x\n')
                with self.assertRaises(ValueError): m.build_service_url({'entry': True})
        finally: m.S['mock'] = True; m.RIGDIR = old

    def test_portal_base(self):
        f = self.m.portal_base
        self.assertEqual(f('http://localhost:8000'), 'http://localhost:8000'); self.assertEqual(f('https://portal.example.org/'), 'https://portal.example.org'); self.assertEqual(f(' http://10.0.0.5:8001/ '), 'http://10.0.0.5:8001')
        for v in ('', 'localhost:8000', 'ftp://x', 'http://u:p@x', 'http://x/path', 'http://x:99999', 'http://x?y=1', 'http://x#a', 'javascript:alert(1)', 'http://x y', None):
            with self.assertRaises(ValueError, msg=v): f(v)

    def test_portal_links(self):
        info = self.m.portal_info(); links = {l['label']: l['url'] for l in info['links']}
        self.assertEqual(info['base'], 'http://localhost:8000')
        for k, tab in (('CMCD', '#cmcd'), ('QoE', '#qoe'), ('Consumption', '#consumption')): self.assertEqual(links[k], 'http://localhost:8000/monitor/' + tab)

    def test_bdt_arguments_like_provision_py(self):
        f = self.m.bdt_args
        self.assertEqual(f({'start': 110, 'duration': 120, 'rate': 3, 'mb': 1}), ['110', '120', '3', '1'])   # rig.sh bdt 110 120 3 1
        self.assertEqual(f({'start': 0, 'duration': 80340, 'rate': 2.5, 'mb': 0.5}), ['0', '80340', '2.5', '0.5'])
        for d in ({'start': -1, 'duration': 120, 'rate': 3, 'mb': 1}, {'start': 86400, 'duration': 120, 'rate': 3, 'mb': 1}, {'start': 1.5, 'duration': 120, 'rate': 3, 'mb': 1}, {'start': '1', 'duration': 120, 'rate': 3, 'mb': 1},
                  {'start': 1, 'duration': 59, 'rate': 3, 'mb': 1}, {'start': 1, 'duration': 90, 'rate': 3, 'mb': 1}, {'start': 1, 'duration': 80400, 'rate': 3, 'mb': 1},
                  {'start': 1, 'duration': 120, 'rate': 0, 'mb': 1}, {'start': 1, 'duration': 120, 'rate': -1, 'mb': 1}, {'start': 1, 'duration': 120, 'rate': 3.0001, 'mb': 1}, {'start': 1, 'duration': 120, 'rate': True, 'mb': 1},
                  {'start': 1, 'duration': 120, 'rate': 'x', 'mb': 1}, {'start': 1, 'duration': 120, 'rate': 100001, 'mb': 1}, {'start': 1, 'duration': 120, 'rate': 3, 'mb': 0}, {'start': 1, 'duration': 120, 'rate': 3, 'mb': None}, {'duration': 120, 'rate': 3, 'mb': 1}):
            with self.assertRaises(ValueError, msg=d): f(d)


class TestRigServiceUrl(unittest.TestCase):
    # rig.sh service-url against a fake adb on PATH: the command line is the one of the evidence run.sh, the status is read from the log lines newer than the call
    FAKE = """#!/bin/bash
case "$*" in
  *"shell date +%s"*) date +%s;;
  *"pm list packages"*) printf '%b' "$FAKE_PACKAGES";;
  *"shell am start"*) echo "Status: ok"; echo "$*" >> "$FAKE_ADB_LOG";;
  *"logcat -d"*) printf '1.000  1  1 I 5GMS-ServiceUrlActivity: Service URL intent: HTTP 999\\r\\n'; [ -n "$FAKE_STATUS" ] && printf '%s.123  1  1 I 5GMS-ServiceUrlActivity: Service URL intent: HTTP %s\\r\\n' $(( $(date +%s) + 1 )) "$FAKE_STATUS";;
esac
"""

    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.mkdtemp(prefix='fakeadb-')
        with open(cls.dir + '/adb', 'w') as f: f.write(cls.FAKE)
        os.chmod(cls.dir + '/adb', 0o755)

    @classmethod
    def tearDownClass(cls): shutil.rmtree(cls.dir, ignore_errors=True)

    EMBEDDED = 'com.fivegmag.a5gmsdawareapplication/com.fivegmag.a5gmsmediasessionhandler.ServiceUrlActivity'; STANDALONE = 'com.fivegmag.a5gmsmediasessionhandler/.ServiceUrlActivity'
    APP = 'package:com.fivegmag.a5gmsdawareapplication\\r\\n'; MSH = 'package:com.fivegmag.a5gmsmediasessionhandler\\r\\n'; OTHER = 'package:com.android.settings\\r\\n'   # pm list packages lines (printf %b in the fake adb)

    def rig(self, url, status='', wait='2', packages='', component=None):
        env = dict(os.environ, PATH=self.dir + ':' + os.environ['PATH'], ANDROID_SERIAL='fake', FAKE_STATUS=status, FAKE_ADB_LOG=self.dir + '/log', FAKE_PACKAGES=packages, SERVICE_URL_WAIT=wait, RIG_ENV='/dev/null', RIG_RUN=self.dir + '/run')
        env.pop('RIG_SERVICE_URL_COMPONENT', None)
        if component is not None: env['RIG_SERVICE_URL_COMPONENT'] = component
        p = subprocess.run([os.path.dirname(HERE) + '/rig.sh', 'service-url', url], capture_output=True, text=True, env=env, timeout=60); return p.returncode, p.stdout.strip(), p.stderr.strip()

    def test_status_is_the_log_line(self):
        for st in ('200', '501', '502'):
            rc, out, err = self.rig(EVIDENCE_URL, st); self.assertEqual((rc, out.splitlines()[-1]), (0, 'Service URL intent: HTTP ' + st), err)   # the line before it names the component

    def test_intent_as_in_the_evidence(self):
        open(self.dir + '/log', 'w').close(); self.rig(EVIDENCE_URL, '200')
        with open(self.dir + '/log') as f: logged = f.read().strip()
        self.assertEqual(logged,
                         "shell am start -W -a android.intent.action.VIEW -d '%s' -n %s" % (EVIDENCE_URL, self.STANDALONE))   # no package list: the standalone one, as before

    def used(self, **kw):
        # the component that the am start line carries, and the component line of the output
        open(self.dir + '/log', 'w').close(); rc, out, err = self.rig(EVIDENCE_URL, '200', **kw)
        with open(self.dir + '/log') as f: logged = f.read().strip()
        self.assertEqual((rc, out.splitlines()[-1]), (0, 'Service URL intent: HTTP 200'), err)
        comp = logged.rsplit(' -n ', 1)[1]; line = out.splitlines()[0]; self.assertTrue(line.startswith('Service URL component: %s (' % comp), line); return comp, line

    def test_component_embedded_when_only_the_sample_app_is_installed(self):
        comp, line = self.used(packages=self.OTHER + self.APP); self.assertEqual(comp, self.EMBEDDED); self.assertIn('single app setup', line)

    def test_component_standalone_when_only_the_standalone_handler_is_installed(self):
        comp, line = self.used(packages=self.OTHER + self.MSH); self.assertEqual(comp, self.STANDALONE); self.assertIn('standalone', line)

    def test_component_embedded_is_preferred_when_both_are_installed(self):
        for pk in (self.APP + self.MSH, self.MSH + self.APP): self.assertEqual(self.used(packages=pk)[0], self.EMBEDDED)

    def test_component_default_when_neither_package_is_listed(self):
        comp, line = self.used(packages=self.OTHER); self.assertEqual(comp, self.STANDALONE); self.assertIn('neither package', line)
        self.assertEqual(self.used(packages='')[0], self.STANDALONE)   # no package list at all

    def test_package_names_must_match_in_full(self):
        self.assertEqual(self.used(packages='package:com.fivegmag.a5gmsdawareapplication.test\\r\\n' + self.MSH)[0], self.STANDALONE)

    def test_component_can_be_set_and_wins_over_the_packages(self):
        comp, line = self.used(packages=self.APP + self.MSH, component='org.example.msh/.UrlActivity'); self.assertEqual(comp, 'org.example.msh/.UrlActivity'); self.assertIn('RIG_SERVICE_URL_COMPONENT', line)
        self.assertEqual(self.used(packages=self.MSH, component=self.EMBEDDED)[0], self.EMBEDDED)
        self.assertEqual(self.used(packages=self.APP, component='')[0], self.EMBEDDED)   # empty = not set: auto-detect

    def test_bad_component_is_refused_before_am_start(self):
        for c in ('noslash', 'a/b;id', 'a/b c', 'a/$b', "a/b'c", '/x', 'a/'):
            open(self.dir + '/log', 'w').close(); rc, out, err = self.rig(EVIDENCE_URL, '200', packages=self.APP, component=c); self.assertEqual(rc, 2, c); self.assertIn('RIG_SERVICE_URL_COMPONENT', err)
            with open(self.dir + '/log') as f: self.assertEqual(f.read(), '', c)

    def test_no_status_is_a_failure_and_old_lines_do_not_count(self):
        rc, out, err = self.rig(EVIDENCE_URL, ''); self.assertEqual(rc, 1); self.assertIn('no status', out)   # the fake log holds an old HTTP 999 line

    def test_other_urls_are_refused_before_adb(self):
        open(self.dir + '/log', 'w').close()
        for u in ('http://evil.example/ms/x?a=b', "http://launch.3gppservices.org/ms/x?a='b", 'http://launch.3gppservices.org/ms/x?a=b;id', 'http://launch.3gppservices.org/ms/x', 'http://launch.3gppservices.org/ms/x?a=b c', 'file:///x'):
            rc, out, err = self.rig(u, '200'); self.assertEqual(rc, 2, u)
        with open(self.dir + '/log') as f: self.assertEqual(f.read(), '')


DEMO_DIR = os.path.dirname(HERE)


def rig_copy(prefix):
    # a throwaway copy of the scripts that rig.sh play and the demo need, with a tap-text.sh that taps nothing, so that no real /tmp/ui.xml and no phone is touched; returns the folder
    d = tempfile.mkdtemp(prefix=prefix)
    for f in ('rig.sh', 'pixel-play.sh'): shutil.copy(DEMO_DIR + '/' + f, d + '/' + f)
    with open(d + '/tap-text.sh', 'w') as f: f.write('#!/bin/bash\necho "tapped $1 (fake)"\n')
    for f in os.listdir(d): os.chmod(d + '/' + f, 0o755)
    os.makedirs(d + '/log'); open(d + '/log/real5gms.session', 'w').write('sess-1\n')
    return d


class TestRigAppExtras(unittest.TestCase):
    # rig.sh play (pixel-play.sh) against a fake adb: the extras of the am start line. Default none; PLAY_L4S=1 (demo l4s, the dashboard's Improved QoS steps) adds QoS monitoring + L4S capable; APP_EXTRAS overrides, empty disables
    L4S = '--ez detail_qos_monitoring true --ez detail_l4s_capable true'
    FAKE = '#!/bin/bash\ncase "$*" in *"shell am start"*) echo "$*" >> "$FAKE_ADB_LOG";; esac\n'

    @classmethod
    def setUpClass(cls):
        cls.dir = rig_copy('rigplay-'); cls.bin = tempfile.mkdtemp(prefix='fakeadb-')
        with open(cls.bin + '/adb', 'w') as f: f.write(cls.FAKE)
        os.chmod(cls.bin + '/adb', 0o755)

    @classmethod
    def tearDownClass(cls): shutil.rmtree(cls.dir, ignore_errors=True); shutil.rmtree(cls.bin, ignore_errors=True)

    def start_line(self, play_l4s=None, extras=None, script='rig'):
        env = dict(os.environ, PATH=self.bin + ':' + os.environ['PATH'], ANDROID_SERIAL='fake', FAKE_ADB_LOG=self.bin + '/log', RIG_ENV='/dev/null', RIG_RUN=self.dir + '/run', RIG_DIR=self.dir, PLAY_WAIT='0')
        for k in ('APP_EXTRAS', 'PLAY_L4S'): env.pop(k, None)
        if play_l4s: env['PLAY_L4S'] = play_l4s
        if extras is not None: env['APP_EXTRAS'] = extras
        open(self.bin + '/log', 'w').close()
        cmd = [self.dir + '/rig.sh', 'play', 'Premium'] if script == 'rig' else [self.dir + '/pixel-play.sh']
        p = subprocess.run(cmd, capture_output=True, text=True, env=env, timeout=60, cwd=self.dir); self.assertEqual(p.returncode, 0, p.stderr)
        with open(self.bin + '/log') as f: lines = f.read().strip().splitlines()
        self.assertEqual(len(lines), 1, lines); return lines[0]

    def test_no_extras_by_default(self):
        l = self.start_line(); self.assertNotIn('detail_qos_monitoring', l); self.assertNotIn('detail_l4s_capable', l); self.assertTrue(l.rstrip().endswith('"1 Mbps"') or l.rstrip().endswith("1 Mbps\""), l)

    def test_l4s_demo_launches_qos_monitoring_and_l4s_capable(self):
        l = self.start_line(play_l4s='1'); self.assertTrue(l.endswith(' ' + self.L4S) or (' ' + self.L4S) in l, l)
        self.assertIn('--ez detail_qos_monitoring true', l); self.assertIn('--ez detail_l4s_capable true', l); self.assertIn('detail_service_operation_point Premium', l)

    def test_app_extras_override_the_default(self):
        l = self.start_line(play_l4s='1', extras='--ez detail_qos_monitoring true'); self.assertIn('--ez detail_qos_monitoring true', l); self.assertNotIn('detail_l4s_capable', l)

    def test_empty_app_extras_disable_the_default(self):
        l = self.start_line(play_l4s='1', extras=''); self.assertNotIn('detail_qos_monitoring', l); self.assertNotIn('detail_l4s_capable', l)

    def test_other_demos_use_app_extras_alone(self):
        l = self.start_line(extras='--ez detail_qos_monitoring true'); self.assertIn('--ez detail_qos_monitoring true', l); self.assertNotIn('detail_l4s_capable', l)   # the documented switch

    def test_pixel_play_appends_app_extras_to_the_am_start_line(self):
        l = self.start_line(extras='--ez detail_foo true', script='pixel-play'); self.assertTrue(l.endswith('--ez detail_foo true'), l)
        self.assertNotIn('detail_foo', self.start_line(script='pixel-play'))

    def test_the_default_is_the_one_of_the_dashboard(self):
        import re
        m = re.search(r"^L4S_APP_EXTRAS='([^']*)'", open(DEMO_DIR + '/rig.sh').read(), re.M); self.assertEqual(m.group(1), self.L4S)
        self.assertEqual(load_server_module().L4S_APP_EXTRAS, self.L4S)


class TestRigL4sCongest(unittest.TestCase):
    # rig.sh l4s congest and demo l4s with stubs for the PFCP reader and the frame sender (RIG_L4S_DIR); nothing touches a network
    HEAD = '12:00:00.000 SessionEstablishmentRequest seid=0x0\n    CreateQER id=1 qfi=1 gate(ul,dl)=(\'open\', \'open\') MBR kbps(ul,dl)=(1000000, 1000000) GBR kbps(ul,dl)=None indications=-\n12:00:00.001 SessionEstablishmentResponse seid=0x3e\n    Created PDR 2: UPF Local F-TEID 0x0000c9fe (51710) addr 10.200.0.2\n'
    def qer(kind, qfi, ind, teid): return ('12:01:00.000 SessionModificationRequest seid=0xfdc\n    %s id=%d qfi=%d gate(ul,dl)=(\'open\', \'open\') MBR kbps(ul,dl)=(1000, 8000) GBR kbps(ul,dl)=(1000, 8000) indications=%s\n12:01:00.001 SessionModificationResponse seid=0x3e\n    Created PDR 6: UPF Local F-TEID 0x%08x (%d) addr 10.200.0.2\n') % (kind, qfi, qfi, ind, teid, teid)
    PROBE = '#!/usr/bin/env python3\nimport sys; sys.stdout.write(open(sys.argv[1] + ".txt").read())\n'   # the "capture" x.pcap holds nothing; x.pcap.txt holds the text that pfcp_probe.py would print
    SEND = '#!/usr/bin/env python3\nimport os, sys; open(os.environ["FAKE_SEND_LOG"], "a").write(" ".join(sys.argv[1:]) + "\\n"); sys.exit(int(os.environ.get("FAKE_SEND_RC", "0")))\n'
    qer = staticmethod(qer)

    @classmethod
    def setUpClass(cls):
        cls.dir = rig_copy('rigl4s-'); cls.l4s = cls.dir + '/stubs'; os.makedirs(cls.l4s); cls.rundir = cls.dir + '/run'; os.makedirs(cls.rundir)
        for n, c in (('pfcp_probe.py', cls.PROBE), ('gtpu_congestion.py', cls.SEND)):
            with open(cls.l4s + '/' + n, 'w') as f: f.write(c)
        open(cls.rundir + '/x.pcap', 'w').write('not empty')

    @classmethod
    def tearDownClass(cls): shutil.rmtree(cls.dir, ignore_errors=True)

    def congest(self, text, rc='0'):
        with open(self.rundir + '/x.pcap.txt', 'w') as f: f.write(text)
        log = self.dir + '/send.log'; open(log, 'w').close()
        env = dict(os.environ, ANDROID_SERIAL='fake', RIG_ENV='/dev/null', RIG_RUN=self.rundir, RIG_DIR=self.dir, RIG_L4S_DIR=self.l4s, FAKE_SEND_LOG=log, FAKE_SEND_RC=rc, L4S_PFCP=self.rundir + '/x.pcap')   # the demo tests leave newer captures in the folder
        p = subprocess.run([self.dir + '/rig.sh', 'l4s', 'congest', '30'], capture_output=True, text=True, env=env, timeout=60, cwd=self.dir)
        with open(log) as f: sent = f.read().strip().splitlines()
        return p.returncode, p.stdout.strip(), p.stderr.strip(), sent

    def test_eml4s_qer_is_used_as_before(self):
        rc, out, err, sent = self.congest(self.HEAD + self.qer('CreateQER', 2, "['EML4S']", 0x1234))
        self.assertEqual(rc, 0, err); self.assertNotIn('without EML4S', out); self.assertEqual(len(sent), 1); self.assertIn('--teid 0x00001234 --qfi 2 --dl 30', sent[0])

    def test_without_eml4s_the_newest_non_default_qer_is_used_and_said(self):
        rc, out, err, sent = self.congest(self.HEAD + self.qer('CreateQER', 2, '-', 0x1111) + self.qer('CreateQER', 3, '-', 0x2222))
        self.assertEqual(rc, 0, err); self.assertIn('QER without EML4S: QFI 3', out); self.assertIn('stand-in', out)
        self.assertEqual(len(sent), 1); self.assertIn('--teid 0x00002222 --qfi 3 --dl 30', sent[0])

    def test_eml4s_wins_over_a_newer_qer_without_it(self):
        rc, out, err, sent = self.congest(self.HEAD + self.qer('CreateQER', 2, "['EML4S']", 0x1111) + self.qer('CreateQER', 3, '-', 0x2222))
        self.assertEqual(rc, 0, err); self.assertNotIn('without EML4S', out); self.assertIn('--qfi 2 ', sent[0])

    def test_only_the_default_qer_is_no_qer_for_the_stand_in(self):
        rc, out, err, sent = self.congest(self.HEAD); self.assertEqual(rc, 1); self.assertIn('FAILED', out); self.assertIn('nothing was sent', out); self.assertEqual(sent, [])

    def test_no_qer_at_all_fails_loudly_on_stdout(self):
        rc, out, err, sent = self.congest(''); self.assertEqual(rc, 1); self.assertIn('FAILED: no QER', out); self.assertEqual(sent, [])

    def test_a_sender_failure_is_a_failure(self):
        rc, out, err, sent = self.congest(self.HEAD + self.qer('CreateQER', 2, "['EML4S']", 0x1234), rc='3'); self.assertEqual(rc, 1); self.assertIn('FAILED: the stand-in congestion frame was not sent', out)

    def test_l4s_probe_keeps_its_meaning(self):
        # probe prints the EML4S QER only: "TEID QFI" or status 1
        for text, want in ((self.HEAD + self.qer('CreateQER', 2, "['EML4S']", 0x1234), (0, '0x00001234 2')), (self.HEAD + self.qer('CreateQER', 2, '-', 0x1234), (1, ''))):
            with open(self.rundir + '/x.pcap.txt', 'w') as f: f.write(text)
            env = dict(os.environ, ANDROID_SERIAL='fake', RIG_ENV='/dev/null', RIG_RUN=self.rundir, RIG_DIR=self.dir, RIG_L4S_DIR=self.l4s, L4S_PFCP=self.rundir + '/x.pcap')
            p = subprocess.run([self.dir + '/rig.sh', 'l4s', 'probe'], capture_output=True, text=True, env=env, timeout=60, cwd=self.dir); self.assertEqual((p.returncode, p.stdout.strip()), want)

    def demo(self, text, rc='0'):
        # demo_l4s with every phone, capture and load step stubbed out; the real l4s_congest runs against the stubs
        with open(self.rundir + '/x.pcap.txt', 'w') as f: f.write(text)
        open(self.dir + '/l4s', 'w').close(); log = self.dir + '/send.log'; open(log, 'w').close()
        env = dict(os.environ, ANDROID_SERIAL='fake', RIG_ENV='/dev/null', RIG_RUN=self.rundir, RIG_DIR=self.dir, RIG_L4S_DIR=self.l4s, FAKE_SEND_LOG=log, FAKE_SEND_RC=rc, L4S_PFCP='', D=self.dir)
        script = 'source %s/rig.sh > /dev/null 2>&1; need_ladder(){ :; }; start_run(){ :; }; pfcp(){ echo x > "$2"; cp "$RUN/x.pcap.txt" "$2.txt"; }; reattach_phone(){ :; }; play(){ echo "play $1 PLAY_L4S=$PLAY_L4S"; }; press(){ :; }; l4s_load(){ :; }; l4s_ce(){ echo CE; }; l4s_qmp(){ :; }; qer(){ :; }; plot(){ :; }; nap(){ :; }; sleep(){ :; }; demo_l4s' % self.dir
        p = subprocess.run(['bash', '-c', script], capture_output=True, text=True, env=env, timeout=60, cwd=self.dir); return p.returncode, p.stdout

    def test_demo_marks_failed_steps_in_the_output_and_summary(self):
        rc, out = self.demo(''); self.assertEqual(rc, 1)
        self.assertIn('FAILED: no QER', out); self.assertIn('SUMMARY: FAILED step(s): congestion-30 congestion-0', out); self.assertNotIn('all steps ran', out)
        self.assertIn('play Premium PLAY_L4S=1', out)   # the demo launches the app QoS-monitoring and L4S capable (default extras of rig.sh play)

    def test_demo_without_failures_says_so(self):
        rc, out = self.demo(self.HEAD + self.qer('CreateQER', 2, "['EML4S']", 0x1234)); self.assertEqual(rc, 0, out); self.assertIn('SUMMARY: all steps ran', out); self.assertNotIn('FAILED', out)

    def test_demo_with_the_stand_in_fallback_runs_and_says_which_qer(self):
        rc, out = self.demo(self.HEAD + self.qer('CreateQER', 2, '-', 0x1234)); self.assertEqual(rc, 0, out); self.assertIn('QER without EML4S: QFI 2', out); self.assertIn('SUMMARY: all steps ran', out)


class TestComponentAndExtrasInTheServer(unittest.TestCase):
    EMBEDDED = 'com.fivegmag.a5gmsdawareapplication/com.fivegmag.a5gmsmediasessionhandler.ServiceUrlActivity'

    @classmethod
    def setUpClass(cls): cls.m = load_server_module(); cls.m.S['mock'] = True

    def test_component_line_parser(self):
        f = self.m.parse_service_url_component
        self.assertEqual(f('Service URL component: a.b/.C (embedded in the sample app (single app setup), auto-detected)\nService URL intent: HTTP 200'), ('a.b/.C', 'embedded in the sample app (single app setup), auto-detected'))
        self.assertIsNone(f('Service URL intent: HTTP 200')); self.assertIsNone(f(None))

    def test_mock_job_uses_the_embedded_component_and_follows_the_setting(self):
        old = os.environ.pop('RIG_SERVICE_URL_COMPONENT', None)
        try:
            for env, want in ((None, self.EMBEDDED), ('org.example.msh/.UrlActivity', 'org.example.msh/.UrlActivity')):
                if env: os.environ['RIG_SERVICE_URL_COMPONENT'] = env
                else: os.environ.pop('RIG_SERVICE_URL_COMPONENT', None)
                r = self.m.service_url_job(EVIDENCE_URL, {})(); su = self.m.S['su']
                self.assertEqual(r, 'Service URL intent: HTTP 200 (MOCK: simulated, no phone was asked)'); self.assertEqual((su['status'], su['component']), (200, want)); self.assertIn('MOCK', su['component_how'])
        finally:
            os.environ.pop('RIG_SERVICE_URL_COMPONENT', None)
            if old is not None: os.environ['RIG_SERVICE_URL_COMPONENT'] = old

    def test_app_extras_info_follows_the_environment(self):
        old = os.environ.pop('APP_EXTRAS', None)
        try:
            self.assertEqual(self.m.app_extras_info(), {'extras': '--ez detail_qos_monitoring true --ez detail_l4s_capable true', 'source': 'default'})
            os.environ['APP_EXTRAS'] = '--ez detail_qos_monitoring true'; self.assertEqual(self.m.app_extras_info(), {'extras': '--ez detail_qos_monitoring true', 'source': 'APP_EXTRAS'})
            os.environ['APP_EXTRAS'] = ''; i = self.m.app_extras_info(); self.assertEqual(i['extras'], ''); self.assertIn('disabled', i['source'])
        finally:
            os.environ.pop('APP_EXTRAS', None)
            if old is not None: os.environ['APP_EXTRAS'] = old


class TestServiceUrl(Base):
    def test_state_has_the_new_fields(self):
        st = state()
        for k in ('su', 'bdt', 'portal', 'su_defaults'): self.assertIn(k, st)
        self.assertEqual(st['su_defaults'], {'service_id': 'com.example.realnet', 'af': '10.45.0.1:7777'})

    def test_preview_endpoint(self):
        s, b = get('/api/service-url'); self.assertEqual(s, 200); self.assertEqual(json.loads(b), {'ok': True, 'url': EVIDENCE_URL})
        s, b = get('/api/service-url?entry=1&content_id=news-42&point=Premium'); r = json.loads(b)
        self.assertTrue(r['ok']); self.assertIn('media-entry-point=http%3A%2F%2F10.45.0.1%3A8080%2Fm4d%2Fprovisioning-session-mock-session%2Fmanifest.mpd&service-operation-point=Premium&content-id=news-42', r['url'])
        r = json.loads(get('/api/service-url?content_type=dash')[1]); self.assertTrue(r['ok']); self.assertTrue(r['url'].endswith('&content-type=application%2Fdash%2Bxml'))
        for q in ('entry=1&content_type=dash', 'content_id=a%20b', 'content_id=x%26y', 'point=Gold', 'content_type=video%2Fmp4'):
            r = json.loads(get('/api/service-url?' + q)[1]); self.assertFalse(r['ok'], q); self.assertTrue(r['msg'], q)

    def test_preview_has_the_host_check(self):
        self.assertEqual(get('/api/service-url', host='evil.example.com')[0], 403)

    def test_send_in_mock_mode_is_labelled(self):
        mark = last_ev(); r = self.accepted({'name': 'service_url', 'entry': False}); wait_idle()
        t = texts(mark); self.assertEqual(t[0], 'Service URL (af-host-address only) ...')
        self.assertEqual(t[1], 'Service URL (af-host-address only): Service URL intent: HTTP 200 (MOCK: simulated, no phone was asked)')
        su = state()['su']; self.assertEqual((su['status'], su['mock'], su['url']), (200, True, EVIDENCE_URL)); self.assertEqual(su['component'], TestComponentAndExtrasInTheServer.EMBEDDED); self.assertIn('single app setup', su['component_how']); self.assertEqual(su['options'], {'entry': False, 'content_type': None, 'content_id': None, 'point': None})

    def test_send_with_options(self):
        mark = last_ev(); self.accepted({'name': 'service_url', 'entry': True, 'content_id': 'news-42', 'point': 'Standard'}); wait_idle()
        self.assertIn('Service URL (media-entry-point, service-operation-point=Standard, content-id=news-42): Service URL intent: HTTP 200 (MOCK: simulated, no phone was asked)', texts(mark))
        want = json.loads(get('/api/service-url?entry=1&content_id=news-42&point=Standard')[1])['url']; self.assertEqual(state()['su']['url'], want)   # what is sent is what the preview shows

    def test_bad_requests_are_refused_without_effect(self):
        for body in ({'name': 'service_url', 'entry': True, 'content_type': 'application/dash+xml'}, {'name': 'service_url', 'entry': 'yes'}, {'name': 'service_url', 'content_id': 'a b'},
                     {'name': 'service_url', 'point': 'Gold'}, {'name': 'service_url', 'content_type': 'text/html'}, {'name': 'service_url', 'url': 'http://evil.example/'}, {'name': 'service_url', 'content_id': ['x']}):
            s, r = post(body)
            if body.get('url'):   # an unknown key is ignored: the URL is always built here, never taken from the request
                self.assertTrue(r['ok']); wait_idle(); self.assertEqual(state()['su']['url'], EVIDENCE_URL); continue
            self.assertFalse(r['ok'] if isinstance(r, dict) else True, body); self.assertEqual(s, 200)

    def test_refused_requests_do_not_queue(self):
        mark = last_ev(); s, r = post({'name': 'service_url', 'entry': True, 'content_type': 'application/dash+xml'}); self.assertFalse(r['ok']); self.assertIn('media-entry-point together with content-type', r['msg'])
        time.sleep(0.2); self.assertEqual(texts(mark), [])

    def test_page_has_the_control(self):
        h = get('/')[1].decode()
        for x in ('RIG_SERVICE_URL_COMPONENT', 'single app setup', 'u.component', 'data-demo="su"', 'id="suplay"', 'id="suGo"', 'Service URL intent: HTTP', 'am start -W -a android.intent.action.VIEW', 'mock: simulated, no phone asked', 'anonymous invoker', 'function drawSu()'): self.assertIn(x, h)
        self.assertNotIn('\u2014', h)

    def test_load_role_and_view_only(self):
        s, r = post({'name': 'service_url'}, port=LOAD_PORT); self.assertFalse(r['ok'] if isinstance(r, dict) else True)
        self.assertEqual(get('/api/service-url', port=LOAD_PORT)[0], 404)
        self.assertEqual(post({'name': 'service_url'}, port=VIEW_PORT)[0], 403)


class TestBdt(Base):
    def test_window_create_and_off(self):
        t0 = time.time(); mark = last_ev(); self.accepted({'name': 'bdt_create', 'start': 110, 'duration': 120, 'rate': 3, 'mb': 1}); wait_idle()
        self.assertIn('BDT window 110 s from now, 2 min, 3 Mbit/s, 1 MB: ok', texts(mark))
        b = state()['bdt']; w = b['window']; self.assertTrue(b['flags']['aspid']); self.assertTrue(w['mock'])
        self.assertEqual((w['duration'], w['rate'], w['mb']), (120, 3.0, 1.0)); self.assertEqual(w['end_at'] - w['start_at'], 120); self.assertTrue(t0 + 109 <= w['start_at'] <= time.time() + 111)
        mark = last_ev(); self.accepted({'name': 'bdt_off'}); wait_idle(); self.assertIn('BDT window off: ok', texts(mark)); self.assertIsNone(state()['bdt']['window'])

    def test_bad_window_arguments(self):
        for body in ({'name': 'bdt_create'}, {'name': 'bdt_create', 'start': 10, 'duration': 90, 'rate': 3, 'mb': 1}, {'name': 'bdt_create', 'start': 90000, 'duration': 120, 'rate': 3, 'mb': 1},
                     {'name': 'bdt_create', 'start': 10, 'duration': 120, 'rate': 0, 'mb': 1}, {'name': 'bdt_create', 'start': 10, 'duration': 120, 'rate': 3, 'mb': 'a'}, {'name': 'bdt_create', 'start': '10', 'duration': 120, 'rate': 3, 'mb': 1}):
            s, r = post(body); self.assertFalse(r['ok'] if isinstance(r, dict) else True, body)

    def test_bdt_template_point_only_for_point(self):
        mark = last_ev(); self.accepted({'name': 'point', 'point': 'BDT-live'}); wait_idle(); self.assertIn('select BDT-live in the app: ok', texts(mark))
        self.rejected({'name': 'play', 'point': 'BDT-live'})
        for p in ('BDT', 'bdt-live', 'BDT-live; id', 'BDT-live2'): self.rejected({'name': 'point', 'point': p})
        self.accepted({'name': 'point', 'point': 'Standard'}); wait_idle()

    def test_play_with_volume_and_activate_under_the_window(self):
        self.accepted({'name': 'bdt_create', 'start': 5, 'duration': 120, 'rate': 4, 'mb': 1})
        mark = last_ev(); self.accepted({'name': 'play', 'point': 'Standard', 'bdt': True}); wait_idle(); self.assertIn('launch the app with Standard (BDT volume): ok', texts(mark))
        self.accepted({'name': 'point', 'point': 'BDT-live'}); self.accepted({'name': 'tap', 'button': 'Activate'}); wait_idle()
        self.assertEqual(state()['limits'][-1][1], 4)   # the rate of the window (mock: also before the window opens, as the rig does)
        self.accepted({'name': 'tap', 'button': 'Deactivate'}); self.accepted({'name': 'bdt_off'}); self.accepted({'name': 'stop_app'}); wait_idle(); self.assertIsNone(state()['limits'][-1][1])

    def test_scripts_run_through_the_demo_path_in_mock_mode(self):
        for name, marks in (('bdt-live', ['start', 'points', 'info', 'before', 'inside', 'deactivate']), ('bdt-deactivate', ['start', 'points', 'inside', 'deactivate'])):
            mark = last_ev(); self.accepted({'name': 'demo', 'demo': name}); wait_demo_end(30)
            st = state(); self.assertEqual((st['job']['name'], st['job']['rc']), (name, 0)); log = st['job']['log']
            self.assertIn('MOCK: simulated run, no phone, no PFCP capture', log[0])
            import re
            self.assertEqual([m.group(1) for l in log for m in [re.match(r'^\d\d:\d\d:\d\d (\S+)$', l)] if m], marks)   # the marks that the page follows
            t = texts(mark); self.assertIn('scripted demo %s started' % name, t); self.assertIn('scripted demo %s finished, rc 0' % name, t)

    def test_scripts_exist_and_are_executable(self):
        for f in ('bdt-live.sh', 'bdt-deactivate.sh'): self.assertTrue(os.access(os.path.join(os.path.dirname(HERE), f), os.X_OK), f)
        m = load_server_module(); self.assertEqual(m.SCRIPT_DEMOS, {'bdt-live': 'bdt-live.sh', 'bdt-deactivate': 'bdt-deactivate.sh'}); self.assertTrue(set(m.SCRIPT_DEMOS) <= set(m.DEMOS))

    def test_page_has_the_bdt_tab_and_labels(self):
        h = get('/')[1].decode()
        for x in ('data-demo="bd"', 'id="bdplay"', 'id="bdGo"', 'bdt_off', 'Simulated (mock mode)', 'Computed here from the time of the call', 'function drawBd()',
                  'shall be created prior to the start of that time window', 'No sentence makes the Media AF refuse an Activate before the window or delay the enforcement'): self.assertIn(x, h)
        self.assertNotIn('\u2014', h)

    def test_load_role_and_view_only(self):
        for body in ({'name': 'bdt_create', 'start': 10, 'duration': 120, 'rate': 3, 'mb': 1}, {'name': 'bdt_off'}):
            s, r = post(body, port=LOAD_PORT); self.assertFalse(r['ok'] if isinstance(r, dict) else True); self.assertEqual(post(body, port=VIEW_PORT)[0], 403)
        self.assertEqual(post({'name': 'demo', 'demo': 'bdt-live'}, port=VIEW_PORT)[0], 403)


class TestPortalLinks(unittest.TestCase):
    def test_default_base_is_localhost_8000(self):
        p = json.loads(get('/api/state')[1])['portal']; self.assertEqual(p['base'], 'http://localhost:8000')
        self.assertEqual({l['label']: l['url'] for l in p['links']}['CMCD'], 'http://localhost:8000/monitor/#cmcd')

    def test_base_is_configurable_by_environment(self):
        p = json.loads(get('/api/state', port=JSON_PORT)[1])['portal']; self.assertEqual(p['base'], 'http://portal.example:9000')   # trailing slash dropped
        self.assertEqual({l['label']: l['url'] for l in p['links']}['Consumption'], 'http://portal.example:9000/monitor/#consumption')

    def test_bad_portal_url_on_the_command_line_is_refused(self):
        env = dict(os.environ, DASH_RUN=TMP, ANDROID_SERIAL='mock')
        for v in ('javascript:alert(1)', 'http://x/path', 'localhost:8000'):
            p = subprocess.run([sys.executable, SERVER, '--mock', '--port', str(DEMO_PORT + 9), '--portal-url', v], capture_output=True, text=True, env=env, timeout=20); self.assertEqual(p.returncode, 2, v); self.assertIn('portal URL', p.stderr)

    def test_page_shows_the_links(self):
        h = get('/')[1].decode()
        for x in ('id="portalLinks"', 'function drawPortal()', 'rel="noopener"', 'MP_PORTAL_URL'): self.assertIn(x, h)

    @unittest.skipUnless(os.path.isfile(MP_DEV + '/management-ui/events/templates/monitor.html'), 'no checkout of rt-media-application-provider (MP_DEV_DIR)')
    def test_the_linked_tabs_and_the_page_exist_in_the_portal(self):
        import re
        m = load_server_module(); html = open(MP_DEV + '/management-ui/events/templates/monitor.html').read(); srv = open(MP_DEV + '/management-ui/server.py').read()
        tabs = set(re.findall(r'id="tab-\w+" data-tab="([\w-]+)"', html)); subtabs = set(re.findall(r'id="pol-tab-\w+" data-tab="([\w-]+)"', html))
        self.assertIn('@app.get("/monitor/")', srv); self.assertIn('@app.get("/")', srv)
        for label, path, _ in m.PORTAL_LINKS:
            if path == '/': continue
            self.assertTrue(path.startswith('/monitor/#'), path); parts = path.split('#')[1].split('/')
            self.assertIn(parts[0], tabs, path)
            if len(parts) > 1: self.assertIn(parts[1], subtabs, path)


# ---- the Scenario panel of the load page: parsers, the stand-in and the run controls, mock mode through the same code paths
GNB_LINES = ('2026-12-01T13:06:45.165518 [CU-UP   ] [I] DL congestion information sent. QFI=1 level=625/10000 fill=0permille oldest_sdu_age=25ms\n'
             '2026-12-01T13:08:18.776619 [CU-UP   ] [I] DL congestion information sent. QFI=1 level=6625/10000 fill=15permille oldest_sdu_age=73ms\n')   # the form of raw/gnb-congestion-sent-sample.txt of the radio rehearsal


class TestScenarioParsers(unittest.TestCase):
    def setUp(self): self.m = load_server_module()   # a fresh module, so no state of another test is left

    def test_gnb_congestion_line(self):
        r = self.m.parse_gnb_congestion(GNB_LINES)   # the last line wins
        self.assertEqual((r['qfi'], r['level'], r['pct'], r['fill_permille'], r['oldest_sdu_age_ms']), (1, 6625, 66.25, 15, 73))
        import calendar; self.assertAlmostEqual(r['t'], calendar.timegm((2026, 12, 1, 13, 8, 18)) + 0.776619, 5)   # the gNB log is UTC

    def test_gnb_congestion_other_lines_and_bad_values(self):
        self.assertIsNone(self.m.parse_gnb_congestion('')); self.assertIsNone(self.m.parse_gnb_congestion(None))
        self.assertIsNone(self.m.parse_gnb_congestion('2026-12-01T13:18:57.888141 [RF      ] [W] Real-time failure in RF: late\n'))
        self.assertIsNone(self.m.parse_gnb_congestion('2026-12-01T13:08:18.776619 [CU-UP   ] [I] DL congestion information sent. QFI=1 level=10001/10000 fill=15permille oldest_sdu_age=73ms\n'))
        part = 'ation sent. QFI=1 level=1/10000 fill=0permille oldest_sdu_age=1ms\n'   # the first line of a tail read can start in the middle
        self.assertIsNone(self.m.parse_gnb_congestion(part)); self.assertEqual(self.m.parse_gnb_congestion(part + GNB_LINES)['level'], 6625)
        self.assertEqual(self.m.parse_gnb_congestion(GNB_LINES + '2026-12-01T13:08:19 [RF      ] [W] late\n')['level'], 6625)   # a later other line does not hide it
        self.assertEqual(self.m.parse_gnb_congestion('2026-12-01T13:08:18 [CU-UP   ] [I] DL congestion information sent. QFI=2 level=0/10000 fill=0permille oldest_sdu_age=0ms')['t'] % 1, 0)   # no fraction

    def test_ce_line(self):
        self.assertEqual(self.m.parse_ce_line('CE 29.3 3534 1036'), {'share': 29.3, 'capable': 3534, 'ce': 1036})
        self.assertEqual(self.m.parse_ce_line('CE 0 120 0\n'), {'share': 0.0, 'capable': 120, 'ce': 0})
        self.assertEqual(self.m.parse_ce_line('CE -- 0 0'), {'share': None, 'capable': 0, 'ce': 0})   # no ECN-capable packet seen
        self.assertEqual(self.m.parse_ce_line('tcpdump: listening\n08:00:00 congestion-30\nCE 41.89 12087 5063'), {'share': 41.89, 'capable': 12087, 'ce': 5063})
        for bad in ('', None, 'FAILED: no QER', 'CE x 1 2', 'CE 5 6', 'CE 5 6 7 8', 'CE 5 6 7\nnoise'): self.assertIsNone(self.m.parse_ce_line(bad), bad)

    def test_gnb_log_tail_is_read_and_cached(self):
        m = self.m; f = tempfile.mkdtemp(prefix='gnblog-') + '/gnb.log'
        try:
            with open(f, 'w') as h: h.write(GNB_LINES + 'x' * 10 + '\n' + ('2026-12-01T13:18:57.888141 [RF      ] [W] Real-time failure in RF: late\n' * 6000))   # more than the tail: the congestion lines are out of reach
            m.GNB_LOG = f; m._GNB.update(key=None, text=None); t = m.gnb_log_text()
            self.assertLessEqual(len(t), m.GNB_TAIL); self.assertIsNone(m.parse_gnb_congestion(t))
            with open(f, 'a') as h: h.write('2026-12-01T13:20:00.000000 [CU-UP   ] [I] DL congestion information sent. QFI=1 level=10000/10000 fill=28permille oldest_sdu_age=129ms\n')
            self.assertEqual(m.parse_gnb_congestion(m.gnb_log_text())['level'], 10000)   # the file changed: read again
            first = m._GNB['key']; m.gnb_log_text(); self.assertEqual(m._GNB['key'], first)
            m.GNB_LOG = f + '.missing'; self.assertIsNone(m.gnb_log_text())
        finally: shutil.rmtree(os.path.dirname(f), ignore_errors=True)

    def test_gnb_info_real_mode_says_unreadable_or_gives_the_last_line(self):
        m = self.m; m.S['mock'] = False; m.ROLE = 'load'; m.VIEW_ONLY = False
        try:
            m.GNB_LOG = '/nonexistent/gnb.log'; m._GNB.update(key=None, text=None); g = m.gnb_info()
            self.assertEqual((g['readable'], g['last'], g['source']), (False, None, 'gNB log'))
            f = tempfile.mkdtemp(prefix='gnblog-') + '/gnb.log'
            with open(f, 'w') as h: h.write(GNB_LINES)
            m.GNB_LOG = f
            g = m.gnb_info(); self.assertEqual((g['readable'], g['last']['level'], g['source']), (True, 6625, 'gNB log')); shutil.rmtree(os.path.dirname(f))
            m.VIEW_ONLY = True; self.assertIsNone(m.gnb_info())   # a view-only server reads no log
            m.VIEW_ONLY = False; m.ROLE = 'demo'; self.assertIsNone(m.gnb_info())
        finally: m.S['mock'] = False; m.ROLE = 'demo'; m.VIEW_ONLY = False

    def test_ce_job_reads_the_last_line_of_rig_sh_and_keeps_the_result(self):
        m = self.m; m.S['mock'] = False; seen = []
        def rig(args, extra=None, timeout=120): seen.append((args, timeout)); return 0, 'tcpdump: listening on veth-core\nCE 12.5 100 13'
        m.rig = rig
        msg = m.ce_job(10)(); self.assertEqual(msg, 'ok CE 12.5 100 13'); self.assertEqual(seen, [(['l4s', 'ce', '10'], 50)])
        ce = m.S['scn']['ce']; self.assertEqual((ce['share'], ce['capable'], ce['ce'], ce['ok'], ce['mock'], ce['secs']), (12.5, 100, 13, True, False, 10))
        m.rig = lambda *a, **k: (0, 'CE -- 0 0'); self.assertEqual(m.ce_job(5)(), 'ok CE -- 0 0'); self.assertIsNone(m.S['scn']['ce']['share'])
        m.rig = lambda *a, **k: (1, 'tcpdump: permission denied'); msg = m.ce_job(5)(); self.assertTrue(msg.startswith('rc 1 '), msg); self.assertFalse(m.S['scn']['ce']['ok']); self.assertIn('permission denied', m.S['scn']['ce']['msg'])
        m.rig = lambda *a, **k: (0, 'no line here'); msg = m.ce_job(5)(); self.assertTrue(msg.startswith('no CE line'), msg); self.assertFalse(m.S['scn']['ce']['ok'])

    def test_congest_job_failure_is_kept_loud_and_changes_nothing(self):
        m = self.m; m.S['mock'] = False; m.S['m']['cong'] = 0; seen = []
        def rig(args, extra=None, timeout=120): seen.append(args); return 1, 'FAILED: no QER with a UPF TEID in the PFCP captures, nothing was sent'
        m.rig = rig; msg = m.congest_job(30)()
        self.assertEqual(seen, [['l4s', 'congest', '30']]); self.assertTrue(msg.startswith('rc 1 FAILED: no QER'), msg)
        s = m.S['scn']['standin']; self.assertFalse(s['ok']); self.assertIn('FAILED: no QER', s['msg']); self.assertEqual(s['pct'], 30); self.assertEqual(m.S['m']['cong'], 0)
        m.rig = lambda *a, **k: (0, 'ok'); self.assertEqual(m.congest_job(45)(), 'ok'); s = m.S['scn']['standin']; self.assertEqual((s['ok'], s['pct'], s['msg'], m.S['m']['cong']), (True, 45, '', 45))

    def test_premium_start_passes_the_rate_as_l4srate_to_rig_sh_l4s_load(self):
        import unittest.mock as um
        m = self.m; m.S['mock'] = False; m.S['scn'].update(run=None); calls = []
        class P:
            pid = 4242
            def poll(self): return None
        def popen(args, **kw): calls.append((args, kw.get('env', {}))); return P()
        with um.patch.object(m.subprocess, 'Popen', popen), um.patch.object(m.os, 'killpg') as kp:
            ok, msg = m.scn_start({'type': 'premium_tcp', 'rate': 12, 'secs': 60}); self.assertEqual((ok, msg), (True, 'started'))
            self.assertEqual(calls[0][0], [m.RIG, 'l4s', 'load', '60']); self.assertEqual(calls[0][1]['L4SRATE'], '12')
            self.assertEqual(m.scn_start({'type': 'premium_tcp', 'rate': 3, 'secs': 60}), (False, 'a scenario is running, stop it first'))
            ok, msg = m.scn_stop(); self.assertTrue(ok); self.assertIn('Premium load stopped', msg); kp.assert_called_once()   # the sender is ended by its process group
            self.assertEqual(kp.call_args[0][0], 4242)
        m.S['mock'] = True

    def test_default_start_uses_the_existing_load_action_and_a_failure_ends_the_run(self):
        m = self.m; m.S['mock'] = False; m.ROLE = 'load'; m.S['scn'].update(run=None); seen = []
        try:
            m.rig = lambda args, extra=None, timeout=120: (seen.append(args), (0, ''))[1]
            self.assertEqual(m.act({'name': 'scn_start', 'type': 'default', 'rate': 7, 'secs': 20}), (True, 'queued'))
            label, fn = m.JOBQ.get_nowait(); self.assertIn('load dl 7 Mbit/s', label); m.S['pending'] = 0; self.assertEqual(fn(), 'ok')
            self.assertEqual(seen, [['load', 'dl', '7', '20']]); self.assertEqual(m.S['load']['dl'], 7); self.assertTrue(m.scn_running())
            m.act({'name': 'scn_stop'}); label, fn = m.JOBQ.get_nowait(); m.S['pending'] = 0; fn(); self.assertEqual(seen[-1], ['load', 'off']); self.assertEqual(m.S['load']['dl'], 0.0); self.assertFalse(m.scn_running())
            m.rig = lambda args, extra=None, timeout=120: (1, 'boom'); m.act({'name': 'scn_start', 'type': 'default', 'rate': 7, 'secs': 20})
            label, fn = m.JOBQ.get_nowait(); m.S['pending'] = 0; self.assertTrue(fn().startswith('rc 1 boom')); self.assertFalse(m.scn_running()); self.assertIn('rc 1 boom', m.S['scn']['run']['failed'])
        finally: m.S['mock'] = True; m.ROLE = 'demo'


class TestScenario(LoadBase):
    # the mock load server (LOAD_PORT): a 12 Mbit/s load on the mock cell of 6 Mbit/s gives the plain mock model 50 %
    def tearDown(self):
        post({'name': 'scn_stop'}); wait_idle(); post({'name': 'scn_mode', 'mode': 'real'}); wait_idle(); post({'name': 'stop_all'}); wait_idle()
        self.assertEqual(state()['scn']['mode'], 'real')

    def scn(self): return state()['scn']

    def test_state_has_the_scenario_with_real_mode_as_the_default(self):
        s = self.scn()
        for k in ('mode', 'types', 'run', 'standin_label', 'dl', 'ce', 'client', 'gnb', 'standin', 'template'): self.assertIn(k, s)
        self.assertEqual(s['mode'], 'real'); self.assertEqual(s['standin_label'], 'simulated report instead of the gNB (stock OCUDU sends none; the patched OCUDU sends it)')
        self.assertEqual(set(s['types']), {'premium_tcp', 'default'}); self.assertIn('no UDP mode', s['types']['default'])
        self.assertIn('as received by the client', s['client']['source']); self.assertEqual(s['dl']['source'], 'UPF interface counter (ogstun)')
        t = s['template']; self.assertIs(t['changeable'], False); self.assertEqual(t['flags'], {'l4s': True, 'qosmon': True}); self.assertIn('NOTE 3', t['rule'])
        self.assertEqual([n['result'] for n in t['needs']], ['CE share', 'dlConInfo at the phone'])
        self.assertIn('L4S preference on', t['needs'][0]['template']); self.assertIn('L4S preference off', t['needs'][1]['template'])

    def test_scenario_is_on_the_load_dashboard_only(self):
        self.assertIsNone(json.loads(get('/api/state', port=DEMO_PORT)[1])['scn'])
        for b in ({'name': 'scn_mode', 'mode': 'real'}, {'name': 'scn_start', 'type': 'default', 'rate': 5, 'secs': 10}, {'name': 'scn_stop'}, {'name': 'scn_ce', 'secs': 5}, {'name': 'scn_congest', 'pct': 5}):
            s, r = post(b, port=DEMO_PORT); self.assertEqual((s, r['ok'], r['msg']), (200, False, 'not available on this dashboard'), b)

    def test_page_has_the_panel_and_the_labels(self):
        h = get('/')[1].decode()
        for x in ('id="scn"', 'Real gNB', 'Stand-in', 'Policy Template mode needed', 'shown as received, not interpreted', 'UPF ECN marking', 'gNB congestion level', 'DL rate of the offered load', 'simulated report instead of the gNB (stock OCUDU sends none; the patched OCUDU sends it)',
                  'The load emulator only creates the overload', 'decided by the gNB', 'FAILED', 'function drawScn()', "name:'scn_start'", "name:'scn_congest'", "name:'scn_stop'", 'data-nolock'): self.assertIn(x, h)
        self.assertNotIn('\u2014', h)   # no em dash
        self.assertLess(h.index('id="scn"'), h.index('<h2>Load</h2>')); self.assertIn('id="rCap"', h); self.assertIn('id="loadBtn"', h)   # the existing controls are still there

    def test_mode_switch_and_bad_modes(self):
        self.assertEqual(self.accepted({'name': 'scn_mode', 'mode': 'standin'})['msg'], 'mode standin'); self.assertEqual(self.scn()['mode'], 'standin')
        self.assertEqual(self.accepted({'name': 'scn_mode', 'mode': 'real'})['msg'], 'mode real'); self.assertEqual(self.scn()['mode'], 'real')
        for mode in ('simulated', '', None, 'REAL', ['real'], 5): self.rejected({'name': 'scn_mode', 'mode': mode})
        self.rejected({'name': 'scn_mode'}); self.assertEqual(self.scn()['mode'], 'real')

    def test_bad_start_stop_ce_and_congest(self):
        run0 = self.scn()['run']
        for t in ('udp', '', None, 'TCP', ['default'], 5): self.rejected({'name': 'scn_start', 'type': t, 'rate': 5, 'secs': 10})
        for rate in (0, 0.4, 30.1, -1, 'x', None, 'nan', 'inf'): self.rejected({'name': 'scn_start', 'type': 'default', 'rate': rate, 'secs': 10})
        for secs in (0, 4, 601, -5, 'x', None, 'nan'): self.rejected({'name': 'scn_start', 'type': 'default', 'rate': 5, 'secs': secs})
        self.rejected({'name': 'scn_start', 'type': 'default'}); self.rejected({'name': 'scn_start'})
        for secs in (0, 2, 31, 'x', None): self.rejected({'name': 'scn_ce', 'secs': secs})
        self.rejected({'name': 'scn_ce'}); self.assertEqual(self.scn()['run'], run0)
        self.accepted({'name': 'scn_mode', 'mode': 'standin'})
        for pct in (-1, 101, 'x', None, [30], 'nan'): self.rejected({'name': 'scn_congest', 'pct': pct})
        self.rejected({'name': 'scn_congest'})

    def test_the_stand_in_is_refused_in_real_mode_and_sends_nothing(self):
        before = self.scn()['standin']; self.assertEqual(self.scn()['mode'], 'real'); s, r = self.rejected({'name': 'scn_congest', 'pct': 30})
        self.assertEqual(r['msg'], 'stand-in mode is off: in real gNB mode the congestion report comes from the gNB'); self.assertEqual(self.scn()['standin'], before)

    def test_premium_run_real_mode_results_with_their_sources(self):
        mark = last_ev(); r = self.accepted({'name': 'scn_start', 'type': 'premium_tcp', 'rate': 12, 'secs': 60}); self.assertEqual(r['msg'], 'started')
        run = self.scn()['run']; self.assertEqual((run['type'], run['rate'], run['secs'], run['mode'], run['running'], run['mock']), ('premium_tcp', 12.0, 60, 'real', True, True)); self.assertTrue(55 <= run['left'] <= 60)
        self.assertTrue(state()['play']['ecn']['running'])   # the existing ECN-capable load runs
        self.assertEqual(self.rejected({'name': 'scn_start', 'type': 'default', 'rate': 3, 'secs': 10})[1]['msg'], 'a scenario is running, stop it first')
        # the results come through the same paths as the real ones: the log parser (dlConInfo), the gNB log parser, the rate counter
        s = wait_for(lambda: (lambda c: c if c['client']['dlConInfo'] is not None and c['gnb']['last'] and c['dl']['run_mean'] else None)(self.scn()))
        self.assertEqual(s['client']['dlConInfo'], 50); self.assertIs(s['client']['mock'], True)
        g = s['gnb']; self.assertEqual((g['last']['level'], g['last']['pct'], g['last']['qfi']), (5000, 50.0, 1)); self.assertTrue(g['source'].startswith('MOCK')); self.assertTrue(g['readable'])
        self.assertGreater(s['dl']['run_mean'], 10); self.assertIn('scenario: TCP through the Premium flow at 12 Mbit/s for 60 s', texts(mark))
        self.accepted({'name': 'scn_ce', 'secs': 10}); wait_idle()
        ce = self.scn()['ce']; self.assertEqual((ce['ok'], ce['share'], ce['capable'], ce['ce'], ce['mock'], ce['secs']), (True, 50.0, 1200, 600, True, 10)); self.assertIn('CE share 10 s: ok CE 50.0 1200 600', texts(mark))
        self.assertEqual(self.accepted({'name': 'scn_stop'})['msg'], 'Premium load stopped'); run = self.scn()['run']; self.assertFalse(run['running']); self.assertEqual(run['left'], 0)
        self.assertFalse(state()['play']['ecn']['running'])

    def test_a_low_load_does_not_congest_the_mock_cell(self):
        self.accepted({'name': 'scn_start', 'type': 'premium_tcp', 'rate': 4, 'secs': 30})
        s = wait_for(lambda: (lambda c: c if c['client']['dlConInfo'] is not None else None)(self.scn())); self.assertEqual(s['client']['dlConInfo'], 0)
        self.accepted({'name': 'scn_ce', 'secs': 3}); wait_idle(); self.assertEqual(self.scn()['ce']['share'], 0.0)
        self.accepted({'name': 'scn_stop'})

    def test_ce_without_a_premium_run_says_no_ecn_capable_packets(self):
        self.accepted({'name': 'scn_ce', 'secs': 3}); wait_idle(); ce = self.scn()['ce']; self.assertEqual((ce['ok'], ce['share'], ce['capable']), (True, None, 0))

    def test_default_flow_run_uses_the_load_emulator_and_ends_by_itself(self):
        mark = last_ev(); self.accepted({'name': 'scn_start', 'type': 'default', 'rate': 5, 'secs': 5}); wait_idle()
        self.assertEqual(state()['load']['dl'], 5.0); self.assertTrue(self.scn()['run']['running']); self.assertIn('scenario: load dl 5 Mbit/s for 5 s: ok', texts(mark))
        wait_for(lambda: not self.scn()['run']['running'], 10); wait_for(lambda: state()['load']['dl'] == 0.0, 10)   # the timer switched the load off
        wait_idle(); self.assertIn('load off (scenario ended): ok', texts(mark))

    def test_stop_ends_a_default_flow_run(self):
        self.accepted({'name': 'scn_start', 'type': 'default', 'rate': 5, 'secs': 60}); wait_idle(); self.assertEqual(state()['load']['dl'], 5.0)
        self.assertEqual(self.accepted({'name': 'scn_stop'})['msg'], 'load off queued'); wait_idle(); self.assertEqual(state()['load']['dl'], 0.0); self.assertFalse(self.scn()['run']['running'])
        self.assertEqual(self.accepted({'name': 'scn_stop'})['msg'], 'load off queued'); wait_idle()   # a stopped run: stopping again is harmless

    def test_stop_without_a_run_and_the_existing_controls_end_the_run(self):
        self.accepted({'name': 'scn_stop'}); wait_idle()
        self.accepted({'name': 'scn_start', 'type': 'default', 'rate': 5, 'secs': 60}); wait_idle(); self.accepted({'name': 'load_off'}); wait_idle(); self.assertFalse(self.scn()['run']['running'])   # the Off button
        self.accepted({'name': 'scn_start', 'type': 'premium_tcp', 'rate': 5, 'secs': 60}); self.assertTrue(self.scn()['run']['running'])
        self.accepted({'name': 'stop_all'}); wait_idle(); self.assertFalse(self.scn()['run']['running']); self.assertFalse(state()['play']['ecn']['running'])   # Stop load and cap

    def test_the_existing_load_and_cap_controls_still_work_beside_the_scenario(self):
        self.accepted({'name': 'load', 'dir': 'dl', 'rate': 3}); self.accepted({'name': 'cap', 'rate': 4}); wait_idle(); st = state(); self.assertEqual((st['load']['dl'], st['cap']), (3.0, 4.0))

    def test_stand_in_mode_sends_the_report_and_labels_it(self):
        mark = last_ev(); self.accepted({'name': 'scn_mode', 'mode': 'standin'}); self.accepted({'name': 'scn_start', 'type': 'premium_tcp', 'rate': 12, 'secs': 60})
        self.accepted({'name': 'scn_congest', 'pct': 40}); wait_idle(); si = self.scn()['standin']
        self.assertEqual((si['pct'], si['ok'], si['msg'], si['mock']), (40, True, '', True)); self.assertIn('simulated congestion report 40 %: ok', texts(mark))
        # in stand-in mode the results follow the slider, and the gNB log line of real mode is not shown
        s = wait_for(lambda: (lambda c: c if c['client']['dlConInfo'] == 40 else None)(self.scn())); self.assertEqual(s['mode'], 'standin'); self.assertIsNone(s['gnb']['last'])
        self.accepted({'name': 'scn_ce', 'secs': 3}); wait_idle(); self.assertEqual(self.scn()['ce']['share'], 40.0)

    def test_stop_and_the_switch_to_real_clear_the_stand_in_report(self):
        mark = last_ev(); self.accepted({'name': 'scn_mode', 'mode': 'standin'}); self.accepted({'name': 'scn_congest', 'pct': 25}); wait_idle(); self.assertEqual(self.scn()['standin']['pct'], 25)
        r = self.accepted({'name': 'scn_mode', 'mode': 'real'}); self.assertIn('stand-in report cleared (0 %)', r['msg']); wait_idle(); self.assertEqual(self.scn()['standin']['pct'], 0)
        self.accepted({'name': 'scn_mode', 'mode': 'standin'}); self.accepted({'name': 'scn_congest', 'pct': 60}); wait_idle()
        self.accepted({'name': 'scn_start', 'type': 'premium_tcp', 'rate': 3, 'secs': 30}); r = self.accepted({'name': 'scn_stop'}); self.assertIn('stand-in report cleared (0 %)', r['msg']); wait_idle()
        self.assertEqual(self.scn()['standin']['pct'], 0); self.assertEqual([t for t in texts(mark) if t.startswith('simulated congestion report') and t.endswith(': ok')], ['simulated congestion report 25 %: ok', 'simulated congestion report 0 %: ok', 'simulated congestion report 60 %: ok', 'simulated congestion report 0 %: ok'])

    def test_a_scenario_is_refused_while_a_demo_runs(self):
        flag = TMP + '/demo.running'
        with open(flag, 'w') as h: h.write(str(os.getpid()))
        try:
            run0 = self.scn()['run']; s, r = post({'name': 'scn_start', 'type': 'default', 'rate': 5, 'secs': 10}); self.assertEqual((s, r['ok'], r['msg']), (200, False, 'a scripted demo is running')); self.assertEqual(self.scn()['run'], run0)
            s, r = post({'name': 'scn_ce', 'secs': 5}); self.assertFalse(r['ok'])
        finally: os.remove(flag)

    def test_demo_dashboard_congest_still_works_and_records_the_result(self):
        # the Improved QoS control of the demo page goes through the same job; mock mode
        global PORT
        PORT = DEMO_PORT
        try:
            mark = last_ev(); self.accepted({'name': 'l4s_congest', 'pct': 20}); wait_idle(); self.assertIn('simulated congestion report 20 %: ok', texts(mark)); self.accepted({'name': 'l4s_congest', 'pct': 0}); wait_idle()
        finally: PORT = LOAD_PORT


class TestScenarioViewOnly(unittest.TestCase):
    def test_a_view_only_load_server_refuses_the_controls_and_reads_no_log(self):
        port = DEMO_PORT + 8; p = start(port, 'load', ('--view-only',))
        try:
            s, b = get('/api/state', port=port); d = json.loads(b); self.assertTrue(d['view_only']); self.assertIsNone(d['scn']['gnb'])
            for b in ({'name': 'scn_start', 'type': 'default', 'rate': 5, 'secs': 10}, {'name': 'scn_stop'}, {'name': 'scn_mode', 'mode': 'standin'}, {'name': 'scn_ce', 'secs': 5}, {'name': 'scn_congest', 'pct': 5}):
                s, r = post(b, port=port); self.assertEqual(s, 403, b)
        finally:
            p.kill(); p.wait(5)


class TestStudiesRoutes(unittest.TestCase):
    # the stored rig measurements on the load page: read only routes of the load role, the folder from RIG_STUDIES_DIR, else <RIG_DIR>/studies; made-up studies in a temporary folder
    def test_the_load_role_lists_and_serves_studies_read_only_and_the_demo_role_does_not(self):
        root = os.path.join(TMP, 'studies-a'); test_studies.write_study(root); port = DEMO_PORT + 9; p = start(port, 'load', env_extra={'RIG_STUDIES_DIR': root})
        try:
            s, b = get('/api/studies', port=port); self.assertEqual(s, 200); d = json.loads(b); self.assertEqual((d['folder'], d['error'], [x['id'] for x in d['studies']]), (root, None, [test_studies.ID]))
            s, b = get('/api/studies/' + test_studies.ID, port=port); self.assertEqual(s, 200); d = json.loads(b); self.assertEqual((d['title'], len(d['sets']), len(d['sets'][0]['rows'])), ('Test study', 2, 24))
            self.assertEqual(sum(1 for r in d['sets'][0]['rows'] if r['failed']), 4)
            for path in ('/api/studies/..', '/api/studies/%2e%2e', '/api/studies/a%2Fb', '/api/studies/..%2F..%2Fetc'): self.assertIn(get(path, port=port)[0], (400, 404), path)
            self.assertEqual(get('/api/studies/nope', port=port)[0], 404); self.assertEqual(get('/api/studies/' + test_studies.ID + '/study.json', port=port)[0], 400)
            s, b = req('POST', '/api/studies', body={'name': 'x'}, headers={'X-Dash': '1'}, port=port); self.assertFalse(json.loads(b)['ok'])   # no write route: a POST goes to the action handler, which refuses an unknown action
            self.assertEqual(get('/api/studies', host='evil.example', port=port)[0], 403); self.assertEqual(get('/api/studies', headers={'Sec-Fetch-Site': 'cross-site'}, port=port)[0], 403)
            s, b = get('/', port=port); self.assertEqual(s, 200); self.assertIn(b'id="study"', b); self.assertIn(b'Rig measurement', b)
        finally: p.kill(); p.wait(5)
        self.assertEqual(get('/api/studies', port=DEMO_PORT)[0], 404); self.assertNotIn(b'id="study"', get('/', port=DEMO_PORT)[1])

    def test_the_default_folder_is_studies_under_the_rig_folder_and_a_missing_one_is_one_line(self):
        rig = os.path.join(TMP, 'rig-b'); test_studies.write_study(os.path.join(rig, 'studies'), 'mine'); port = DEMO_PORT + 9; p = start(port, 'load', env_extra={'RIG_DIR': rig, 'RIG_STUDIES_DIR': ''})
        try: d = json.loads(get('/api/studies', port=port)[1]); self.assertEqual((d['folder'], [x['id'] for x in d['studies']]), (os.path.join(rig, 'studies'), ['mine']))
        finally: p.kill(); p.wait(5)
        p = start(port, 'load', env_extra={'RIG_STUDIES_DIR': os.path.join(TMP, 'nowhere')})
        try: self.assertEqual(json.loads(get('/api/studies', port=port)[1]), {'folder': os.path.join(TMP, 'nowhere'), 'error': 'Studies folder not found', 'studies': []}); self.assertEqual(get('/api/studies/x', port=port)[0], 404)
        finally: p.kill(); p.wait(5)

    def test_a_view_only_load_server_still_shows_the_studies(self):
        root = os.path.join(TMP, 'studies-c'); test_studies.write_study(root); port = DEMO_PORT + 9; p = start(port, 'load', ('--view-only',), env_extra={'RIG_STUDIES_DIR': root})
        try: self.assertEqual(get('/api/studies/' + test_studies.ID, port=port)[0], 200)
        finally: p.kill(); p.wait(5)



if __name__ == '__main__':
    try: unittest.main(verbosity=2)
    finally: tearDownModule()
