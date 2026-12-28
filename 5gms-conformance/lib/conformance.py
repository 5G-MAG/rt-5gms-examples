# License: 5G-MAG Public License (v1.0)
# Author: Jordi J. Gimenez (5G-MAG)
# Copyright: (C) 2026 5G-MAG Association
"""A small runner for conformance steps: ordered steps, checks inside a step, a results table written from what really ran.

A check is one observable outcome that a sentence of the specification demands. It carries the identifiers of the audit rows that it
proves (the 12-hex row ids of the requirement packets); a row is proven only when every check that names it has passed.
A step passes when all of its checks passed. A step whose prerequisite step failed is reported as blocked, never as passed.
"""
import json
import os
import time
import traceback
from typing import Callable, Dict, List, Optional, Sequence


class Check(object):
    def __init__(self, key: str, label: str, ok: bool, detail: str, rows: Sequence[str]):
        self.key, self.label, self.ok, self.detail, self.rows = key, label, bool(ok), detail, list(rows)


class Step(object):
    def __init__(self, number: int, key: str, title: str, clauses: str, requires: Sequence[str]):
        self.number, self.key, self.title, self.clauses, self.requires = number, key, title, clauses, list(requires)
        self.checks: List[Check] = []
        self.status = 'pending'            # pass, fail, blocked, error
        self.note = ''
        self.seconds = 0.0

    @property
    def rows(self) -> List[str]:
        seen: List[str] = []
        for check in self.checks:
            for row in check.rows:
                if row not in seen:
                    seen.append(row)
        return seen


class Run(object):
    def __init__(self, title: str, rowmap: Optional[Dict[str, List[str]]] = None):
        self.title = title
        self.rowmap = rowmap or {}
        self.steps: List[Step] = []
        self.current: Optional[Step] = None
        self.defects: List[Dict[str, str]] = []
        self.observations: List[Dict[str, str]] = []

    # -- defining and running -----------------------------------------------------------------------------------------------------------
    def step(self, key: str, title: str, clauses: str, requires: Sequence[str] = ()) -> Callable:
        """decorator: register a step function; the function runs checks through run.check(...)"""
        def register(function: Callable) -> Callable:
            step = Step(len(self.steps) + 1, key, title, clauses, requires)
            step.function = function
            self.steps.append(step)
            return function
        return register

    def check(self, key: str, label: str, ok: bool, detail: str = '') -> bool:
        """key names the check in rows.json (which audit rows it proves); label says what the specification demands"""
        assert self.current is not None, 'check outside a step'
        self.current.checks.append(Check(key, label, ok, detail, self.rowmap.get(key, [])))
        return bool(ok)

    def equal(self, key: str, label: str, expected, actual) -> bool:
        return self.check(key, label, expected == actual, 'expected %r, got %r' % (expected, actual))

    def note(self, key: str, text: str) -> None:
        """something the run saw that no sentence of the pinned clauses demands (an implementation choice of a component, a gap in the specification): it is
        listed in the results and is neither a pass nor a failure"""
        self.observations.append({'step': self.current.key if self.current else '', 'key': key, 'text': text})

    def defect(self, key: str, clause: str, evidence: str) -> None:
        self.defects.append({'step': self.current.key if self.current else '', 'key': key, 'clause': clause, 'evidence': evidence})

    def with_prerequisites(self, keys: Sequence[str]) -> set:
        """the named steps and, transitively, the steps that they require"""
        by_key = {s.key: s for s in self.steps}
        wanted: set = set()
        pending = list(keys)
        while pending:
            key = pending.pop()
            if key in wanted or key not in by_key:
                continue
            wanted.add(key)
            pending.extend(by_key[key].requires)
        return wanted

    def execute(self, only: Optional[Sequence[str]] = None) -> None:
        results: Dict[str, str] = {}
        wanted = self.with_prerequisites(only) if only else None
        for step in self.steps:
            if wanted is not None and step.key not in wanted:
                continue
            blockers = [r for r in step.requires if results.get(r) != 'pass']
            if blockers:
                step.status, step.note = 'blocked', 'not run: step %s did not pass' % ', '.join(blockers)
                results[step.key] = 'blocked'
                continue
            self.current = step
            started = time.time()
            try:
                step.function(self)
                step.status = 'pass' if step.checks and all(c.ok for c in step.checks) else 'fail'
                if not step.checks:
                    step.status, step.note = 'error', 'the step made no check'
            except Exception:
                step.status = 'error'
                step.note = traceback.format_exc(limit=6)
                step.checks.append(Check('step-error', 'the step ran to its end', False, step.note.strip().splitlines()[-1], []))
            step.seconds = time.time() - started
            results[step.key] = step.status
            self.current = None

    # -- results ------------------------------------------------------------------------------------------------------------------------
    def row_results(self) -> Dict[str, Dict]:
        rows: Dict[str, Dict] = {}
        for step in self.steps:
            for check in step.checks:
                for row in check.rows:
                    entry = rows.setdefault(row, {'checks': [], 'ok': True, 'steps': []})
                    entry['checks'].append(check.label)
                    entry['ok'] = entry['ok'] and check.ok
                    if step.key not in entry['steps']:
                        entry['steps'].append(step.key)
        return rows

    def to_json(self) -> Dict:
        return {
            'title': self.title,
            'steps': [{'number': s.number, 'key': s.key, 'title': s.title, 'clauses': s.clauses, 'status': s.status, 'note': s.note,
                       'seconds': round(s.seconds, 1), 'rows': s.rows,
                       'checks': [{'key': c.key, 'label': c.label, 'ok': c.ok, 'detail': c.detail, 'rows': c.rows} for c in s.checks]} for s in self.steps],
            'rows': self.row_results(),
            'defects': self.defects,
            'observations': self.observations,
        }

    def write_json(self, path: str) -> None:
        with open(path, 'w') as handle:
            json.dump(self.to_json(), handle, indent=1)
            handle.write('\n')
