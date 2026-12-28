# License: 5G-MAG Public License (v1.0)
# Author: Jordi J. Gimenez (5G-MAG)
# Copyright: (C) 2026 5G-MAG Association
"""The program that run.sh starts inside the private network namespace: start the chain, run a feature, write the results, stop the chain.

usage: run_chain.py <feature directory> [--only step,step] [--results <directory>]   (E2E_WORK names the scratch directory, run.sh makes and removes it)
"""
import argparse
import importlib.util
import json
import os
import re
import shutil
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
cfg_pydeps = os.environ.get('E2E_PYDEPS')
if cfg_pydeps:
    sys.path.insert(0, cfg_pydeps)

import conformance  # noqa: E402
import mutations  # noqa: E402
import observe  # noqa: E402
import openapi_check  # noqa: E402
import report  # noqa: E402
import stack  # noqa: E402


def load_feature(directory: str):
    path = os.path.join(directory, 'feature.py')
    spec = importlib.util.spec_from_file_location('feature_' + os.path.basename(directory).replace('-', '_'), path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def spec_set(config: stack.Config) -> openapi_check.Checker:
    """the OpenAPI files of the specifications that requirements/specifications.txt pins"""
    pinned = {}
    with open(os.path.join(os.path.dirname(HERE), 'requirements', 'specifications.txt')) as handle:
        for line in handle:
            if line.strip() and not line.startswith('#'):
                name, version = line.split()
                pinned[name] = os.path.join(config.spec_dir, name, version)
    for name, path in pinned.items():
        if not os.path.isdir(path):
            raise SystemExit('the pinned specification %s is not in %s (SPEC_DIR); fetch it with 3gpp-fetch' % (os.path.basename(os.path.dirname(path)) + ' ' + os.path.basename(path), config.spec_dir))
    d510, d512 = pinned['TS_26.510'], pinned['TS_26.512']
    directories = [d510, d512, pinned['TS_29.571'], pinned['TS_29.122']] + [pinned[k] for k in ('TS_29.554', 'TS_29.514') if k in pinned]
    operations = [f for f in os.listdir(d510) if f.startswith('TS26510_Maf_Provisioning_') or f.startswith('TS26510_Maf_SessionHandling_')] + \
                 [f for f in os.listdir(d512) if f.startswith('TS26512_Mas_Configuration_')]
    operations += [f for k in ('TS_29.554', 'TS_29.514') if k in pinned for f in os.listdir(pinned[k]) if f.endswith('.yaml')]
    return openapi_check.Checker(openapi_check.SpecSet(directories, operations))


def pins(config: stack.Config) -> dict:
    """what was tested: the commit of every component and the versions of the specifications"""
    return {
        'Media Application Provider': stack.git_head(config.provider_dir),
        'Media AF': os.environ.get('AF_COMMIT') or stack.git_head(config.af_build),
        'Media AS': stack.git_head(config.as_dir),
        'Origin': stack.git_head(config.origin_dir),
        'conformance tests': stack.git_head(os.path.dirname(HERE)),
        'OpenResty': os.popen('%s -v 2>&1' % config.nginx).read().strip(),
    }


def mutation_outcome(run, mutation, results: str, pinned: dict, stamp: str) -> int:
    """a mutation check: which checks failed in the mutated run, and whether one of the expected ones is among them"""
    failed = [{'step': s.key, 'key': c.key, 'label': c.label, 'detail': c.detail[:300]} for s in run.steps for c in s.checks if not c.ok]
    caught = [f for f in failed if f['key'] in mutation.expect]
    outcome = {'name': mutation.name, 'feature': mutation.feature, 'component': mutation.component, 'how': mutation.how, 'steps': mutation.steps, 'expected checks': mutation.expect,
               'caught': bool(caught), 'failed checks': failed, 'step results': {s.key: s.status for s in run.steps}, 'run': stamp}
    os.makedirs(os.path.join(results, 'mutations'), exist_ok=True)
    with open(os.path.join(results, 'mutations', mutation.name + '.json'), 'w') as handle:
        json.dump(outcome, handle, indent=1)
        handle.write('\n')
    sys.stdout.write('mutation %s: %s (%d checks failed; expected one of %s)\n' % (mutation.name, 'CAUGHT' if caught else 'MISSED', len(failed), mutation.expect))
    for f in failed[:6]:
        sys.stdout.write('    failed %s: %s\n' % (f['key'], f['label'][:150]))
    return 0 if caught else 1


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('feature')
    parser.add_argument('--only', default='')
    parser.add_argument('--results', default='')
    parser.add_argument('--mutation', default='', help='run with one component made wrong on purpose (see mutations.py)')
    args = parser.parse_args()

    config = stack.Config()
    missing = config.problems()
    if missing:
        sys.stderr.write('The environment is not complete:\n  ' + '\n  '.join(missing) + '\nSee 5gms-conformance/README.md.\n')
        return 2
    work = config.work or tempfile.mkdtemp(prefix='5gms-conformance-', dir=os.environ.get('TMPDIR') or None)
    os.makedirs(work, exist_ok=True)
    config.work = work
    mutation = mutations.apply(args.mutation, config, work) if args.mutation else None
    if mutation is not None and not args.only:
        args.only = ','.join(mutation.steps)
    chain = stack.Stack(config, work)
    feature = load_feature(args.feature)
    results = args.results or os.path.join(os.path.dirname(HERE), 'results')
    os.makedirs(results, exist_ok=True)
    status = 1
    started = time.time()
    try:
        if hasattr(feature, 'start'):
            feature.start(chain)           # a feature that needs another set of components (a 5G core, two Media AS) starts them itself
        else:
            chain.start()
        world = observe.World(config, chain, work, spec_set(config))
        rowmap_path = os.path.join(args.feature, 'rows.json')
        rowmap = json.load(open(rowmap_path)) if os.path.exists(rowmap_path) else {}
        run = conformance.Run(feature.TITLE, rowmap)
        feature.build(run, world)
        run.execute([s for s in args.only.split(',') if s])
        stamp = time.strftime('%Y-%m-%d %H:%M:%S %Z')
        name = os.path.basename(args.feature.rstrip('/'))
        if mutation is not None:
            return mutation_outcome(run, mutation, results, pins(config), stamp)
        run.write_json(os.path.join(results, name + '.json'))
        world.dump(os.path.join(chain.logs, 'exchanges.jsonl'))
        report.write_markdown(run, os.path.join(results, name + '.md'), feature, pins(config), stamp, time.time() - started, world.spec_issues)
        shutil.rmtree(os.path.join(results, 'logs-' + name), ignore_errors=True)
        shutil.copytree(chain.logs, os.path.join(results, 'logs-' + name))
        failed = [s for s in run.steps if s.status != 'pass']
        sys.stdout.write(report.console(run))
        status = 1 if failed else 0
    except Exception as err:
        sys.stderr.write('The run did not complete: %s\n' % err)
        status = 2
        raise
    finally:
        chain.stop()
    return status


if __name__ == '__main__':
    sys.exit(main())
