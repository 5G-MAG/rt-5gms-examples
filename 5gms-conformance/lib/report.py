# License: 5G-MAG Public License (v1.0)
# Author: Jordi J. Gimenez (5G-MAG)
# Copyright: (C) 2026 5G-MAG Association
"""The results table: written from what really ran, never from what was meant to run."""
import glob
import json
import os
from typing import Dict, Optional

AUDIT_DIR_DEFAULT = os.path.expanduser('~/Standards2Deployments/baseline/5gmag/.audit')
STATUS_WORD = {'pass': 'pass', 'fail': 'FAIL', 'blocked': 'blocked', 'error': 'ERROR', 'pending': 'not run'}


def audit_rows() -> Dict[str, Dict[str, str]]:
    """row id -> card, level, verdict, requirement text; read only, empty if the audit packets are not on this machine"""
    audit = os.environ.get('AUDIT_DIR', AUDIT_DIR_DEFAULT)
    found: Dict[str, Dict[str, str]] = {}
    for packet in glob.glob(os.path.join(audit, 'packets', '*.json')):
        with open(packet) as handle:
            data = json.load(handle)
        verdicts = {}
        path = os.path.join(audit, 'verdicts', '%s.json' % data['issue'])
        if os.path.exists(path):
            with open(path) as handle:
                verdicts = {r['id']: r.get('verdict', '') for r in json.load(handle).get('rows', [])}
        for case in data['cases']:
            found[case['id']] = {'card': str(data['issue']), 'level': case.get('level', ''), 'verdict': verdicts.get(case['id'], ''),
                                 'text': ' '.join(case['text'].split())}
    return found


def _short(text: str, limit: int = 110) -> str:
    return text if len(text) <= limit else text[:limit - 3].rstrip() + '...'


def console(run) -> str:
    lines = []
    for step in run.steps:
        passed = sum(1 for c in step.checks if c.ok)
        lines.append('step %d %-8s %s (%d of %d checks)' % (step.number, STATUS_WORD.get(step.status, step.status), step.title, passed, len(step.checks)))
        for check in step.checks:
            if not check.ok:
                lines.append('      FAIL %s%s' % (check.label, ': ' + check.detail if check.detail else ''))
    rows = run.row_results()
    lines.append('rows proven: %d of %d named' % (sum(1 for r in rows.values() if r['ok']), len(rows)))
    return '\n'.join(lines) + '\n'


def write_markdown(run, path: str, feature, pins: Dict[str, str], stamp: str, seconds: float, spec_issues: Optional[Dict[str, str]] = None) -> None:
    audit = audit_rows()
    rows = run.row_results()
    commit = pins.get('conformance tests', '').split(' ')[1] if ' ' in pins.get('conformance tests', '') else ''
    out = []
    out.append('# %s' % run.title)
    out.append('')
    out.append('Written by `run.sh` from the real run of %s (%.0f s). Nothing in this file is typed in by hand.' % (stamp, seconds))
    out.append('')
    out.append('## What was tested')
    out.append('')
    out.append('| Item | Version |')
    out.append('|---|---|')
    for name, value in getattr(feature, 'SPECIFICATIONS', {}).items():
        out.append('| %s | %s |' % (name, value))
    for name, value in pins.items():
        out.append('| %s | %s |' % (name, value))
    out.append('')
    out.append('## Steps')
    out.append('')
    out.append('| Step | What the specification demands | Clauses | Checks | Result | Rows proven | Commit |')
    out.append('|---|---|---|---|---|---|---|')
    for step in run.steps:
        passed = sum(1 for c in step.checks if c.ok)
        proven = [r for r in step.rows if rows[r]['ok']]
        out.append('| %d | %s | %s | %d of %d | %s | %s | %s |' % (step.number, step.title, step.clauses, passed, len(step.checks), STATUS_WORD.get(step.status, step.status),
                                                              ', '.join('`%s`' % r for r in proven) or '-', commit))
    out.append('')
    failing = [(s, c) for s in run.steps for c in s.checks if not c.ok]
    out.append('## Checks that failed')
    out.append('')
    if not failing:
        out.append('None.')
    else:
        out.append('| Step | Check | What was seen |')
        out.append('|---|---|---|')
        for step, check in failing:
            out.append('| %d | %s | %s |' % (step.number, check.label.replace('|', '/'), (check.detail or '').replace('|', '/').replace('\n', ' ')[:400]))
    out.append('')
    blocked = [s for s in run.steps if s.status == 'blocked']
    if blocked:
        out.append('Blocked steps: ' + '; '.join('%d (%s)' % (s.number, s.note) for s in blocked))
        out.append('')
    out.append('## Rows')
    out.append('')
    out.append('A row is proven when every check that names it passed in this run. Row ids, cards, levels and verdicts are those of the requirement packets and the verdict files of the audit (read only).')
    out.append('')
    out.append('| Row | Card | Level | Audit verdict | Requirement (cut) | Step | Result | Commit |')
    out.append('|---|---|---|---|---|---|---|---|')
    for row in sorted(rows, key=lambda r: (min(run_step_numbers(run, rows[r])), r)):
        info = audit.get(row, {})
        out.append('| `%s` | %s | %s | %s | %s | %s | %s | %s |' % (row, info.get('card', '?'), info.get('level', '?'), info.get('verdict', '?'),
                                                                    _short(info.get('text', 'not in the packets on this machine')).replace('|', '/'),
                                                                    ', '.join(str(n) for n in run_step_numbers(run, rows[row])), 'pass' if rows[row]['ok'] else 'FAIL', commit))
    out.append('')
    if run.defects:
        out.append('## Defects of the components found by this run')
        out.append('')
        for defect in run.defects:
            out.append('- step %s, %s, %s: %s' % (defect['step'], defect['key'], defect['clause'], defect['evidence']))
        out.append('')
    if getattr(run, 'observations', None):
        out.append('## Observations that no sentence of the pinned clauses demands')
        out.append('')
        out.append('Implementation choices of the components and gaps of the specification that the run saw; they are neither a pass nor a failure.')
        out.append('')
        for item in run.observations:
            out.append('- step %s, `%s`: %s' % (item['step'], item['key'], item['text']))
        out.append('')
    if spec_issues:
        out.append('## Inconsistencies in the pinned specifications met by this run')
        out.append('')
        out.append('The run follows the text of the clause and does not count these against the components.')
        out.append('')
        for key, text in sorted(spec_issues.items()):
            out.append('- `%s`: %s' % (key, text))
        out.append('')
    stray = getattr(feature, 'NOT_PROVEN', [])
    if stray:
        out.append('## What this test cannot prove here')
        out.append('')
        for item in stray:
            out.append('- ' + item)
        out.append('')
    with open(path, 'w') as handle:
        handle.write('\n'.join(out))


def run_step_numbers(run, entry) -> list:
    keys = entry['steps']
    return [s.number for s in run.steps if s.key in keys] or [0]
