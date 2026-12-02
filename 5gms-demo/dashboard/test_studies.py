#!/usr/bin/env python3
# Tests of the Studies section of the load page: studies.py (study.json and CSV format 1, flagged runs, paths, sizes) and the page script of load.html (script id studyjs, run in node). Made-up values only, no rig,
# no server, no phone. The routes of server.py are tested in test_dashboard.py (TestStudiesRoutes). usage: python3 dashboard/test_studies.py   (the node tests are skipped without node)
import json, os, re, shutil, subprocess, sys, tempfile, unittest

HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import studies

NODE = shutil.which('node'); ID = 'rig-test'
# timeseries: condition a (runs 1, 2 valid; run 3 flagged), condition b (runs 1, 2, repeat 3)
BULK = ['condition,run,second,mbit_per_s,note']
for cond, runs in (('a', {1: 2.0, 2: 4.0, 3: 0.0}), ('b', {1: 6.0, 2: 8.0, 3: 7.0})):
    for run, level in runs.items():
        note = 'measurement failed: no data moved; repeated as run 4' if (cond, run) == ('a', 3) else ('repeat of run 2' if (cond, run) == ('b', 3) else '')
        for second in (1, 2, 3, 4): BULK.append('%s,%d,%d,%s,%s' % (cond, run, second, level + (10.0 if second == 1 else 0.0), note))
PHASES = ['condition,run,phase,mbit_per_s', 'a,1,before,5.0', 'a,1,flood,1.0', 'a,1,after,9.0', 'a,2,before,7.0', 'a,2,flood,3.0', 'a,2,after,11.0', 'b,1,before,4.0', 'b,1,flood,4.0', 'b,1,after,4.0']
MANIFEST = {'format': 1, 'id': ID, 'title': 'Test study', 'date': '2026-11-20', 'origin': 'Measurements on a test rig. Not records of the Media AF.', 'rig': {'cell': 'test cell'}, 'unit': 'Mbit/s',
            'sets': [{'id': 'bulk', 'title': 'Bulk', 'file': 'bulk.csv', 'shape': 'timeseries', 'xLabel': 'second of the run', 'runsPerCondition': 2, 'conditions': [{'id': 'a', 'label': 'No policy'}, {'id': 'b', 'label': 'Policy'}], 'findings': ['A is lower.']},
                     {'id': 'app', 'title': 'App', 'file': 'app.csv', 'shape': 'phases', 'phases': ['before', 'flood', 'after'], 'runsPerCondition': 2, 'conditions': [{'id': 'a', 'label': 'No policy'}, {'id': 'b', 'label': 'Policy'}]}],
            'notes': ['A note.']}


def put(path, text):
    with open(path, 'w') as f: f.write(text)


def write_study(folder, study_id=ID, manifest=None, bulk=None, phases=None):
    # <folder>/<study_id>/study.json, bulk.csv and app.csv; returns the study folder
    d = os.path.join(str(folder), study_id); os.makedirs(d, exist_ok=True)
    for name, text in (('study.json', json.dumps(manifest or MANIFEST)), ('bulk.csv', '\n'.join(bulk or BULK) + '\n'), ('app.csv', '\n'.join(phases or PHASES) + '\n')): put(d + '/' + name, text)
    return d


class Base(unittest.TestCase):
    def setUp(self): self.tmp = tempfile.mkdtemp(prefix='studytest-'); self.folder = os.path.join(self.tmp, 'studies'); os.mkdir(self.folder)
    def tearDown(self): shutil.rmtree(self.tmp, ignore_errors=True)
    def load(self, study_id=ID): return studies.load(self.folder, study_id)
    def err(self, study_id, code):
        with self.assertRaises(studies.StudyError) as c: studies.load(self.folder, study_id)
        self.assertEqual(c.exception.status, code); return str(c.exception)


class TestStudyFiles(Base):
    def test_a_valid_study_is_listed_and_its_rows_are_parsed(self):
        write_study(self.folder)
        self.assertEqual(studies.listing(self.folder), {'folder': self.folder, 'error': None, 'studies': [{'id': ID, 'title': 'Test study', 'date': '2026-11-20', 'sets': 2, 'error': None}]})
        s = self.load(); self.assertEqual((s['id'], s['unit'], s['notes'], s['rig']), (ID, 'Mbit/s', ['A note.'], {'cell': 'test cell'})); self.assertTrue(s['origin'].startswith('Measurements on a test rig'))
        bulk, app = s['sets']
        self.assertEqual((bulk['id'], bulk['shape'], bulk['xLabel'], bulk['error'], len(bulk['rows'])), ('bulk', 'timeseries', 'second of the run', None, 24)); self.assertEqual(bulk['findings'], ['A is lower.'])
        self.assertEqual(bulk['rows'][0], {'condition': 'a', 'run': 1, 'second': 1.0, 'value': 12.0, 'failed': False})
        self.assertEqual((app['shape'], app['phases'], len(app['rows'])), ('phases', ['before', 'flood', 'after'], 9)); self.assertEqual(app['rows'][0], {'condition': 'a', 'run': 1, 'phase': 'before', 'value': 5.0, 'failed': False})

    def test_a_flagged_run_is_marked_in_every_row_and_a_repeat_is_not(self):
        write_study(self.folder); rows = self.load()['sets'][0]['rows']; failed = [r for r in rows if r['failed']]
        self.assertEqual({(r['condition'], r['run']) for r in failed}, {('a', 3)}); self.assertEqual(len(failed), 4); self.assertTrue(failed[0]['note'].startswith('measurement failed'))
        repeat = [r for r in rows if r.get('note') == 'repeat of run 2']; self.assertEqual(len(repeat), 4); self.assertFalse(any(r['failed'] for r in repeat))

    def test_a_missing_folder_is_one_line_and_the_default_is_under_the_rig_folder(self):
        gone = os.path.join(self.tmp, 'nowhere'); self.assertEqual(studies.listing(gone), {'folder': gone, 'error': 'Studies folder not found', 'studies': []})
        with self.assertRaises(studies.StudyError) as c: studies.load(gone, ID)
        self.assertEqual(c.exception.status, 404); self.assertEqual(studies.default_folder('/rig'), '/rig/studies'); self.assertEqual(studies.listing('')['error'], 'No studies folder set')

    def test_a_corrupt_study_json_costs_that_study_only(self):
        write_study(self.folder); put(write_study(self.folder, 'broken') + '/study.json', '{not json'); write_study(self.folder, 'wrong-format', manifest=dict(MANIFEST, format=2))
        by = {s['id']: s for s in studies.listing(self.folder)['studies']}; self.assertEqual(sorted(by), ['broken', 'rig-test', 'wrong-format'])
        self.assertEqual((by['broken']['error'], by['broken']['title'], by['broken']['sets']), ('study.json is not valid JSON', 'broken', 0)); self.assertTrue(by['wrong-format']['error'].startswith('study.json format 2')); self.assertIsNone(by['rig-test']['error'])
        self.assertEqual(self.err('broken', 422), 'study.json is not valid JSON'); self.assertEqual(self.load()['id'], ID)

    def test_a_corrupt_csv_is_one_line_on_its_set_and_the_other_set_is_drawn(self):
        for content, line in (('condition,run,second\na,1,1\n', 'the CSV file has no column mbit_per_s'), ('condition,run,second,mbit_per_s\na,1,1,abc\n', 'line 2: mbit_per_s is not a number'),
                              ('condition,run,second,mbit_per_s\na,1,1,nan\n', 'line 2: mbit_per_s is not a finite number'), ('condition,run,second,mbit_per_s\na,x,1,1\n', 'line 2: run is not a whole number'),
                              ('condition,run,second,mbit_per_s\nz,1,1,1\n', "line 2: condition 'z' is not declared in the set"), ('condition,run,second,mbit_per_s\na,1,1\n', 'line 2: wrong number of columns')):
            with self.subTest(line):
                write_study(self.folder, bulk=content.rstrip('\n').split('\n')); sets = self.load()['sets']
                self.assertEqual(sets[0]['error'], 'bulk.csv: ' + line); self.assertEqual(sets[0]['rows'], []); self.assertNotIn('\n', sets[0]['error']); self.assertIsNone(sets[1]['error']); self.assertEqual(len(sets[1]['rows']), 9)

    def test_an_undeclared_phase_a_missing_file_and_a_file_that_leaves_the_folder_are_errors_of_the_set(self):
        outside = os.path.join(self.tmp, 'secret.csv'); put(outside, '\n'.join(BULK) + '\n')
        m = json.loads(json.dumps(MANIFEST)); m['sets'][0]['file'] = '../secret.csv'; m['sets'].append(dict(MANIFEST['sets'][0], id='gone', file='gone.csv'))
        d = write_study(self.folder, phases=['condition,run,phase,mbit_per_s', 'a,1,during,1'], manifest=m); os.symlink(outside, d + '/link.csv'); m['sets'].append(dict(MANIFEST['sets'][0], id='link', file='link.csv'))
        write_study(self.folder, manifest=m, phases=['condition,run,phase,mbit_per_s', 'a,1,during,1']); sets = self.load()['sets']
        self.assertEqual((sets[0]['error'], sets[0]['rows']), ('the file of the set is not a plain file name', [])); self.assertEqual(sets[1]['error'], "app.csv: line 2: phase 'during' is not declared in the set")
        self.assertEqual(sets[2]['error'], 'gone.csv not found in the study folder'); self.assertEqual(sets[3]['error'], 'link.csv not found in the study folder')   # a symbolic link out of the study folder is not followed

    def test_an_id_that_is_not_a_folder_name_is_refused(self):
        write_study(self.folder)
        for i in ('..', '.', 'a/b', '../..', '.hidden', 'a b', 'x' * 200, '', None, 5):
            with self.subTest(i): self.assertEqual(self.err(i, 400), 'Invalid study id')
        self.assertEqual(self.err('nope', 404), 'Study not found')

    def test_a_study_folder_that_is_a_symbolic_link_out_of_the_studies_folder_is_neither_listed_nor_read(self):
        outside = os.path.join(self.tmp, 'elsewhere'); write_study(outside); os.symlink(outside + '/' + ID, self.folder + '/escape'); write_study(self.folder, 'inside'); os.symlink(self.folder + '/inside', self.folder + '/alias')
        self.assertEqual([s['id'] for s in studies.listing(self.folder)['studies']], ['inside']); self.assertEqual(self.err('escape', 404), 'Study not found'); self.assertEqual(self.err('alias', 404), 'Study not found'); self.assertEqual(self.load('inside')['id'], 'inside')

    def test_the_studies_folder_itself_may_be_a_symbolic_link(self):
        real = os.path.join(self.tmp, 'real'); write_study(real); link = os.path.join(self.tmp, 'link'); os.symlink(real, link)
        self.assertEqual([s['id'] for s in studies.listing(link)['studies']], [ID]); self.assertEqual(studies.load(link, ID)['id'], ID)

    def test_sizes_are_capped(self):
        write_study(self.folder, bulk=['condition,run,second,mbit_per_s'] + ['a,1,%d,1' % i for i in range(studies.MAX_ROWS + 1)]); self.assertEqual(self.load()['sets'][0]['error'], 'bulk.csv: more than %d rows' % studies.MAX_ROWS)
        put(write_study(self.folder, 'big') + '/study.json', ' ' * (studies.MAX_JSON_BYTES + 1)); self.assertEqual({s['id']: s['error'] for s in studies.listing(self.folder)['studies']}['big'], 'study.json is larger than 200 KB')
        put(write_study(self.folder, 'bigcsv') + '/bulk.csv', 'condition,run,second,mbit_per_s\n' + 'a' * (studies.MAX_CSV_BYTES + 1)); self.assertEqual(self.load('bigcsv')['sets'][0]['error'], 'bulk.csv: bulk.csv is larger than 2048 KB')
        m = dict(MANIFEST, sets=[dict(MANIFEST['sets'][0], id='s%d' % i) for i in range(studies.MAX_SETS + 5)]); write_study(self.folder, 'many', manifest=m); self.assertEqual(len(self.load('many')['sets']), studies.MAX_SETS)


RUNNER = r'''
const vm = require('vm'), fs = require('fs');
const input = JSON.parse(fs.readFileSync(0, 'utf8')); const ctx = {}; vm.createContext(ctx); vm.runInContext(input.script + '\nthis.Study = Study;', ctx);
const out = {}; const Study = ctx.Study; const set = input.study.sets[input.set];
%s
console.log(JSON.stringify(out));
'''


def page_script():
    with open(HERE + '/load.html', encoding='utf-8') as f: h = f.read()
    return re.search(r'<script id="studyjs">(.*?)</script>', h, re.S).group(1)


@unittest.skipUnless(NODE, 'node is not installed')
class TestPageScript(Base):
    def study(self): write_study(self.folder); return self.load()
    def run_js(self, body, study=None, i=0):
        p = subprocess.run([NODE, '-e', RUNNER % body], input=json.dumps({'script': page_script(), 'study': study or self.study(), 'set': i}), capture_output=True, text=True, timeout=60); self.assertEqual(p.returncode, 0, p.stderr); return json.loads(p.stdout)

    def test_the_model_leaves_a_flagged_run_out_of_the_means_and_keeps_a_repeat(self):
        o = self.run_js("const m = Study.model(set); out.c = m.conditions.map(c => ({id: c.id, runs: c.runs.map(r => r.run), used: c.used.map(r => r.run), flagged: c.flagged.map(r => r.run), n: c.stat.n, mean: c.stat.mean, sd: c.stat.sd, s1: c.series[0]})); out.flagged = m.flagged;")
        a, b = o['c']; self.assertEqual((a['runs'], a['used'], a['flagged'], a['n']), ([1, 2, 3], [1, 2], [3], 2)); self.assertEqual((b['runs'], b['used'], b['flagged'], b['n']), ([1, 2, 3], [1, 2, 3], [], 3)); self.assertEqual(o['flagged'], 1)
        self.assertAlmostEqual(a['mean'], 5.5); self.assertAlmostEqual(a['sd'], 2 ** .5)   # per-run means 4.5 and 6.5 (run 3 is flagged); the sample sd of the two
        self.assertEqual(a['s1'], {'x': 1, 'y': 13.0, 'n': 2})   # the flagged run is not in the mean at second 1: (12 + 14) / 2

    def test_in_a_phases_set_a_flagged_run_is_kept_for_the_dots_and_left_out_of_the_mean(self):
        m = json.loads(json.dumps(MANIFEST)); ph = [PHASES[0] + ',note'] + [r + ',' for r in PHASES[1:]] + ['a,3,before,0.0,measurement failed: x', 'a,3,flood,0.0,measurement failed: x', 'a,3,after,0.0,measurement failed: x']; write_study(self.folder, manifest=m, phases=ph)
        o = self.run_js("const m = Study.model(set); out.a = m.conditions[0].phases.map(p => ({phase: p.phase, n: p.stat.n, mean: p.stat.mean, values: p.values.map(v => [v.run, v.failed])}));", self.load(), 1)
        self.assertEqual([x['mean'] for x in o['a']], [6.0, 2.0, 10.0]); self.assertEqual(o['a'][0]['values'], [[1, False], [2, False], [3, True]]); self.assertEqual(o['a'][0]['n'], 2)

    def test_a_warm_up_leaves_the_first_seconds_out_of_the_per_run_means_but_keeps_them_in_the_line(self):
        m = json.loads(json.dumps(MANIFEST)); m['sets'][0]['warmUpSeconds'] = 1; write_study(self.folder, manifest=m)
        o = self.run_js("const m = Study.model(set); out.mean = m.conditions[0].runs.map(r => r.mean); out.stat = m.conditions[0].stat.mean; out.first = m.conditions[0].series[0].x; out.warm = m.warm; out.card = Study.card(input.study, set, Study.colours(input.study), false);", self.load())
        self.assertEqual(o['mean'], [2.0, 4.0, 0.0]); self.assertAlmostEqual(o['stat'], 3.0); self.assertEqual((o['first'], o['warm']), (1, 1)); self.assertIn('first 1 s left out', o['card'])

    def test_the_card_has_the_rig_chip_with_the_origin_the_flag_chip_and_the_runs_toggle(self):
        o = self.run_js("const c = Study.colours(input.study); out.off = Study.card(input.study, set, c, false); out.on = Study.card(input.study, set, c, true);")
        self.assertIn('class="chip rig"', o['off']); self.assertIn('title="Measurements on a test rig. Not records of the Media AF."', o['off']); self.assertIn('Rig measurement', o['off']); self.assertIn('1 flagged run', o['off']); self.assertIn('run 3 flagged', o['off'])
        self.assertEqual(o['off'].count('<polyline'), 2); self.assertEqual(o['on'].count('<polyline'), 2 + 6); self.assertEqual(o['on'].count('stroke-dasharray="4 3"'), 1)   # a line for each condition; the toggle adds the runs, the flagged one dashed
        self.assertIn('class="stRuns"', o['off']); self.assertNotIn(' checked', o['off']); self.assertIn(' checked', o['on']); self.assertIn('Flagged run', o['on']); self.assertNotIn('Flagged run', o['off'])

    def test_the_bars_have_a_dot_for_each_run_and_a_cross_for_a_flagged_run(self):
        ph = [PHASES[0] + ',note'] + [r + ',' for r in PHASES[1:]] + ['a,3,before,0.0,measurement failed: x']; write_study(self.folder, phases=ph)
        o = self.run_js("out.card = Study.card(input.study, set, Study.colours(input.study), false);", self.load(), 1); c = o['card']
        self.assertEqual(c.count('<rect'), 6); self.assertEqual(c.count('<circle'), 9); self.assertEqual(c.count('<line x1') - c.count('stroke="var(--line)"'), 2); self.assertIn('flagged, left out of the mean', c)

    def test_a_condition_has_the_same_colour_in_both_cards_and_in_the_table(self):
        o = self.run_js("const c = Study.colours(input.study); out.c = c; out.cards = input.study.sets.map(s => Study.card(input.study, s, c, false));"); self.assertEqual(sorted(o['c']), ['a', 'b']); self.assertNotEqual(o['c']['a'], o['c']['b'])
        for card in o['cards']:
            for col in o['c'].values(): self.assertIn('background:%s' % col, card)

    def test_the_table_has_the_runs_used_the_mean_of_the_run_means_and_the_sd(self):
        t = self.run_js("const m = Study.model(set); out.t = Study.table(input.study, set, m, Study.colours(input.study));")['t']
        self.assertIn('<td class="n" title="used: 1, 2">2</td>', t); self.assertIn('5.50', t); self.assertIn('<th class="n" title="Mean of the per-run means', t); self.assertIn('SD', t)

    def test_text_from_the_files_is_escaped(self):
        m = json.loads(json.dumps(MANIFEST)); m['title'] = '<img src=x onerror=alert(1)>'; m['sets'][0]['title'] = '"><script>x</script>'; m['sets'][0]['conditions'][0]['label'] = '<b>"x"</b>'; m['origin'] = '"onmouseover="y'; write_study(self.folder, manifest=m)
        o = self.run_js("out.card = Study.card(input.study, set, Study.colours(input.study), true); out.chip = Study.rigChip(input.study.origin);", self.load())
        for k in ('card', 'chip'):
            for bad in ('<img', '<script', '<b>', '"onmouseover'): self.assertNotIn(bad, o[k], k)
        self.assertIn('&lt;b&gt;&quot;x&quot;&lt;/b&gt;', o['card'])

    def test_a_set_with_an_error_is_one_line_and_has_no_chart(self):
        write_study(self.folder, bulk=['condition,run,second\na,1,1']); o = self.run_js("out.card = Study.card(input.study, set, Study.colours(input.study), false);", self.load())
        self.assertIn('bulk.csv: the CSV file has no column mbit_per_s', o['card']); self.assertNotIn('<svg', o['card'])

    def test_the_axis_reaches_the_largest_value_and_a_flat_set_still_draws(self):
        o = self.run_js("out.t = [Study.ticks(0, 14.35, 5), Study.ticks(0, 0.5, 5), Study.ticks(1, 20, 8), Study.ticks(3, 3, 5)];"); self.assertEqual(o['t'][0], [0, 5, 10]); self.assertEqual(o['t'][3], [3]); self.assertEqual(o['t'][2], [5, 10, 15, 20])
        m = json.loads(json.dumps(MANIFEST)); write_study(self.folder, manifest=m, bulk=['condition,run,second,mbit_per_s', 'a,1,1,0', 'a,1,2,0', 'b,1,1,0', 'b,1,2,0']); o = self.run_js("out.card = Study.card(input.study, set, Study.colours(input.study), false);", self.load())
        self.assertIn('<polyline', o['card']); self.assertNotIn('NaN', o['card']); self.assertNotIn('Infinity', o['card'])


if __name__ == '__main__':
    unittest.main(verbosity=2)
