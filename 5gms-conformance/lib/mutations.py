# License: 5G-MAG Public License (v1.0)
# Author: Jordi J. Gimenez (5G-MAG)
# Copyright: (C) 2026 5G-MAG Association
"""Mutation checks: a component is changed on purpose in a scratch copy (or by its own configuration) and a test of the feature has to fail.

A test that cannot fail proves nothing. Each mutation here makes one component wrong in one way that a sentence of a clause forbids, runs
the steps that cover it, and records which check failed. The repositories of the components are never touched: the Provider and the Media AS are copied
into the scratch directory and the copy is changed; the Media AF is changed through its configuration file, which is a copy too.
"""
import os
import shutil
from typing import Callable, Dict, List, Optional

COPY_IGNORE = shutil.ignore_patterns('.git', '__pycache__', '*.pyc', 'node_modules', 'build', 'docs', 'tests')


class Mutation(object):
    def __init__(self, name: str, component: str, how: str, steps: List[str], expect: List[str], prepare: Callable):
        self.name, self.component, self.how, self.steps, self.expect, self.prepare = name, component, how, steps, expect, prepare


def _copy(source: str, work: str, name: str) -> str:
    target = os.path.join(work, 'mutant', name)
    shutil.copytree(source, target, ignore=COPY_IGNORE)
    return target


def _patch(path: str, old: str, new: str) -> None:
    with open(path) as handle:
        text = handle.read()
    if old not in text:
        raise RuntimeError('the mutation does not apply any more: %r is not in %s' % (old, path))
    with open(path, 'w') as handle:
        handle.write(text.replace(old, new, 1))


def provider_purge_key(config, work: str) -> None:
    config.provider_dir = _copy(config.provider_dir, work, 'provider')
    _patch(os.path.join(config.provider_dir, 'lib', 'rt_m1_client', 'client.py'), "urllib.parse.urlencode({'pattern': filter_regex", "urllib.parse.urlencode({'regex': filter_regex")


def as_purge_keeps_entries(config, work: str) -> None:
    config.as_dir = _copy(config.as_dir, work, 'as')
    _patch(os.path.join(config.as_dir, 'src', 'rt_5gms_as', 'proxy_factory.py'), "                await aiofiles.os.remove(f)\n", "                pass\n")


def as_never_caches(config, work: str) -> None:
    config.as_dir = _copy(config.as_dir, work, 'as')
    _patch(os.path.join(config.as_dir, 'src', 'rt_5gms_as', 'proxies', 'openresty.py'), 'proxy_cache_valid {codes} {int(rule["maxAge"])}s;', 'proxy_cache_valid {codes} 0s;')


def as_destroyed_is_404(config, work: str) -> None:
    config.as_dir = _copy(config.as_dir, work, 'as')
    _patch(os.path.join(config.as_dir, 'src', 'rt_5gms_as', 'server.py'), "raise ProblemException(status_code=410, title='%s Gone'%what", "raise ProblemException(status_code=404, title='%s Gone'%what")


def af_canonical_name_from_host(config, work: str) -> None:
    def edit(text: str) -> str:
        if 'canonicalDomainNameFromAsHost: false' not in text:
            raise RuntimeError('the mutation does not apply any more: canonicalDomainNameFromAsHost is not in maf.yaml')
        return text.replace('canonicalDomainNameFromAsHost: false', 'canonicalDomainNameFromAsHost: true', 1)
    config.af_edit = edit


MUTATIONS: Dict[str, Mutation] = {m.name: m for m in [
    Mutation('provider-purge-key', 'Media Application Provider',
             'the purge command sends the key regex instead of the key pattern in its application/x-www-form-urlencoded body (copy of the Provider, one word changed)',
             ['purge'], ['p.request', 'p.status'], provider_purge_key),
    Mutation('as-purge-keeps-entries', 'Media AS',
             'the purge counts the matching cache entries and answers as before, but does not delete the cache files (copy of the Media AS, one statement replaced by pass)',
             ['purge'], ['p.refetch'], as_purge_keeps_entries),
    Mutation('as-never-caches', 'Media AS',
             'the caching time-to-live of the caching configuration is written as 0 s in the OpenResty configuration, so nothing stays in the cache (copy of the Media AS)',
             ['m4-delivery'], ['s4.cached'], as_never_caches),
    Mutation('as-destroyed-is-404', 'Media AS',
             'a Content Hosting Configuration or Server Certificate that was destroyed is answered 404 instead of 410 (copy of the Media AS, one status code changed)',
             ['destroy-hosting'], ['d.as.gone'], as_destroyed_is_404),
    Mutation('af-canonical-name-from-host', 'Media AF',
             'the Media AF takes the canonical domain name from the host of the Media AS instead of the rule of the clause (its own configuration switch canonicalDomainNameFromAsHost set to true, in a copy of maf.yaml)',
             ['content-hosting'], ['s3.canonical.main', 's3.canonical.secure'], af_canonical_name_from_host),
]}


def apply(name: str, config, work: str) -> Mutation:
    mutation = MUTATIONS[name]
    mutation.prepare(config, work)
    return mutation
