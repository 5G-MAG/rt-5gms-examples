# License: 5G-MAG Public License (v1.0)
# Author: Jordi J. Gimenez (5G-MAG)
# Copyright: (C) 2026 5G-MAG Association
"""results/mutations.md from the outcomes of the mutation runs (results/mutations/*.json) and the results of the unmutated run."""
import glob
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def main() -> int:
    results = os.path.join(ROOT, 'results')
    control = {}
    for path in glob.glob(os.path.join(results, '*.json')):
        with open(path) as handle:
            data = json.load(handle)
        for step in data.get('steps', []):
            control[(os.path.basename(path)[:-5], step['key'])] = step['status']
    outcomes = []
    for path in sorted(glob.glob(os.path.join(results, 'mutations', '*.json'))):
        with open(path) as handle:
            outcomes.append(json.load(handle))
    out = ['# Mutation checks', '',
           'A test that cannot fail proves nothing. Each line makes one component wrong in one way that a clause forbids (in a scratch copy of the component or through its own configuration; the repositories are not touched), runs the steps that cover it and records which check failed. Written by `run.sh --mutations` from the real runs.', '',
           '| Mutation | Feature | Component | How the component was made wrong | Steps run | Unmutated run | Check that failed (expected) | Result |', '|---|---|---|---|---|---|---|---|']
    for o in outcomes:
        failed = [f for f in o['failed checks'] if f['key'] in o['expected checks']]
        first = failed[0] if failed else None
        out.append('| `%s` | %s | %s | %s | %s | %s | %s | %s |' % (
            o['name'], o.get('feature', '01-delivery-chain'), o['component'], o['how'].replace('|', '/'), ', '.join(o['steps']),
            ', '.join('%s %s' % (s, control.get((o.get('feature', '01-delivery-chain'), s), '?')) for s in o['steps']),
            ('`%s` in step %s: %s' % (first['key'], first['step'], first['label'].replace('|', '/')[:160])) if first else 'none of %s' % o['expected checks'],
            'caught' if o['caught'] else 'MISSED'))
    out.append('')
    caught = sum(1 for o in outcomes if o['caught'])
    out.append('%d of %d mutations caught.' % (caught, len(outcomes)))
    out.append('')
    for o in outcomes:
        others = [f for f in o['failed checks'] if f['key'] not in o['expected checks']]
        if others:
            out.append('`%s` also failed: %s' % (o['name'], '; '.join('`%s`' % f['key'] for f in others[:8])))
    out.append('')
    with open(os.path.join(results, 'mutations.md'), 'w') as handle:
        handle.write('\n'.join(out))
    sys.stdout.write('\n'.join(out[-4:]) + '\n')
    return 0


if __name__ == '__main__':
    sys.exit(main())
