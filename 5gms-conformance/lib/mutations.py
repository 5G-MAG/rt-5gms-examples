# License: 5G-MAG Public License (v1.0)
# Author: Jordi J. Gimenez (5G-MAG)
# Copyright: (C) 2026 5G-MAG Association
"""Mutation checks: a component is changed on purpose in a scratch copy (or by its own configuration) and a test of the feature has to fail.

A test that cannot fail proves nothing. Each mutation here makes one component wrong in one way that a sentence of a clause forbids, runs
the steps that cover it, and records which check failed. The repositories of the components are never touched: the Provider and the Media AS are copied
into the scratch directory and the copy is changed; the Media AF is changed through its configuration file, which is a copy too.
"""
import os
import re
import shutil
from typing import Callable, Dict, List, Optional

COPY_IGNORE = shutil.ignore_patterns('.git', '__pycache__', '*.pyc', 'node_modules', 'build', 'docs', 'tests')


class Mutation(object):
    def __init__(self, name: str, component: str, how: str, steps: List[str], expect: List[str], prepare: Callable, feature: str = '01-delivery-chain'):
        self.name, self.component, self.how, self.steps, self.expect, self.prepare, self.feature = name, component, how, steps, expect, prepare, feature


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


def af_validates_without_operator(config, work: str) -> None:
    def edit(text: str) -> str:
        if 'policyTemplateValidation: operator' not in text:
            raise RuntimeError('the mutation does not apply any more: policyTemplateValidation: operator is not in maf.yaml')
        return text.replace('policyTemplateValidation: operator', 'policyTemplateValidation: automatic', 1)
    config.af_edit = edit


def af_without_core_integration(config, work: str) -> None:
    def edit(text: str) -> str:
        if 'open5gsIntegration: true' not in text:
            raise RuntimeError('the mutation does not apply any more: open5gsIntegration: true is not in maf.yaml')
        return text.replace('open5gsIntegration: true', 'open5gsIntegration: false', 1)
    config.af_edit = edit


def pcf_window_elsewhere(config, work: str) -> None:
    def edit(text: str) -> str:
        shifted = re.sub(r'(start|end): "(\d\d):(\d\d)"', lambda m: '%s: "%02d:%s"' % (m.group(1), (int(m.group(2)) + 12) % 24, m.group(3)), text)
        if shifted == text:
            raise RuntimeError('the mutation does not apply any more: the transfer policy window is not in the PCF configuration')
        return shifted
    config.pcf_edit = edit


def provider_asp_key(config, work: str) -> None:
    config.provider_dir = _copy(config.provider_dir, work, 'provider')
    _patch(os.path.join(config.provider_dir, 'lib', 'rt_m1_client', 'client.py'), "send['aspId'] = asp_id", "send['aspIdentifier'] = asp_id")


def af_cannot_keep_reports(config, work: str) -> None:
    def edit(text: str) -> str:
        shifted = re.sub(r'dataCollectionDir:.*', 'dataCollectionDir: /proc/e2e-no-such-directory', text, count=1)
        if shifted == text:
            raise RuntimeError('the mutation does not apply any more: dataCollectionDir is not in maf.yaml')
        return shifted
    config.af_edit = edit


def provider_percentage_key(config, work: str) -> None:
    config.provider_dir = _copy(config.provider_dir, work, 'provider')
    _patch(os.path.join(config.provider_dir, 'src', 'rt_m1_apps', 'm1_client.py'), "crc['samplePercentage'] = args.percentage", "crc['samplePercent'] = args.percentage")


def provider_metrics_update_post(config, work: str) -> None:
    config.provider_dir = _copy(config.provider_dir, work, 'provider')
    _patch(os.path.join(config.provider_dir, 'lib', 'rt_m1_client', 'client.py'),
           "self.__do_request('PUT', f'/provisioning-sessions/{provisioning_session_id}/metrics-reporting-configurations/{metrics_reporting_config_id}'",
           "self.__do_request('POST', f'/provisioning-sessions/{provisioning_session_id}/metrics-reporting-configurations/{metrics_reporting_config_id}'")


def multi_af_one_application_server(config, work: str) -> None:
    def edit(text: str) -> str:
        shortened = re.sub(r'\n\s+- canonicalHostname: 127\.0\.0\.54\n\s+urlPathPrefixFormat:[^\n]*\n\s+m3Port: \d+', '', text, count=1)
        if shortened == text:
            raise RuntimeError('the mutation does not apply any more: the second Application Server is not in maf.yaml')
        return shortened
    config.af_edit = edit


def as_ignores_no_cache(config, work: str) -> None:
    config.as_dir = _copy(config.as_dir, work, 'as')
    _patch(os.path.join(config.as_dir, 'src', 'rt_5gms_as', 'proxies', 'openresty.py'), "        if rule['noCache']:\n            if maps:", "        if False:\n            if maps:")


def as_last_caching_rule_applies(config, work: str) -> None:
    config.as_dir = _copy(config.as_dir, work, 'as')
    _patch(os.path.join(config.as_dir, 'src', 'rt_5gms_as', 'proxies', 'openresty.py'),
           "        for rule in self.caching_rules:\n            pattern = rule['pattern']\n            if pattern.startswith('^'):\n                pattern = '^' + regex.escape(self.path_prefix[:-1]) + pattern[1:]\n            ret += f'{prefix}  location ~",
           "        for rule in reversed(self.caching_rules):\n            pattern = rule['pattern']\n            if pattern.startswith('^'):\n                pattern = '^' + regex.escape(self.path_prefix[:-1]) + pattern[1:]\n            ret += f'{prefix}  location ~")


def as_last_rewrite_rule_applies(config, work: str) -> None:
    config.as_dir = _copy(config.as_dir, work, 'as')
    _patch(os.path.join(config.as_dir, 'src', 'rt_5gms_as', 'proxies', 'openresty.py'),
           "        for (regex, replace) in self.rewrite_rules:\n            ret += f'{prefix}  rewrite",
           "        for (regex, replace) in reversed(self.rewrite_rules):\n            ret += f'{prefix}  rewrite")


def as_signature_ignores_expiry(config, work: str) -> None:
    config.as_dir = _copy(config.as_dir, work, 'as')
    _patch(os.path.join(config.as_dir, 'src', 'rt_5gms_as', 'proxies', 'm4daccess.lua'), "or tonumber(expiry) < ngx.time() then", "or tonumber(expiry) < 0 then")


def as_signature_leaves_out_address(config, work: str) -> None:
    config.as_dir = _copy(config.as_dir, work, 'as')
    _patch(os.path.join(config.as_dir, 'src', 'rt_5gms_as', 'proxies', 'm4daccess.lua'), "    if sig.useIPAddress then\n        signed = signed", "    if false then\n        signed = signed")


def as_default_no_cache_true(config, work: str) -> None:
    config.as_dir = _copy(config.as_dir, work, 'as')
    _patch(os.path.join(config.as_dir, 'src', 'rt_5gms_as', 'proxies', 'openresty.py'), "'noCache': bool(no_cache), 'maxAge': max_age,", "'noCache': no_cache is None or bool(no_cache), 'maxAge': max_age,")


def as_ignores_status_filter(config, work: str) -> None:
    config.as_dir = _copy(config.as_dir, work, 'as')
    _patch(os.path.join(config.as_dir, 'src', 'rt_5gms_as', 'proxies', 'openresty.py'), "'statusCodes': sorted(status_codes) if status_codes else None})", "'statusCodes': None})")


def as_ttl_from_last_access(config, work: str) -> None:
    config.as_dir = _copy(config.as_dir, work, 'as')
    _patch(os.path.join(config.as_dir, 'src', 'rt_5gms_as', 'proxies', 'm4daccess.lua'), "        ingested = dict and key and dict:get(key)\n",
           "        ingested = now\n        if dict and key and max_age > 0 then\n            dict:set(key, now, max_age)\n        end\n")


def as_cache_outlives_max_age(config, work: str) -> None:
    config.as_dir = _copy(config.as_dir, work, 'as')
    _patch(os.path.join(config.as_dir, 'src', 'rt_5gms_as', 'proxies', 'openresty.py'), 'proxy_cache_valid {codes} {int(rule["maxAge"])}s;', 'proxy_cache_valid {codes} {int(rule["maxAge"]) * 2}s;')


def as_unmatched_url_gets_last_rule(config, work: str) -> None:
    config.as_dir = _copy(config.as_dir, work, 'as')
    _patch(os.path.join(config.as_dir, 'src', 'rt_5gms_as', 'proxies', 'openresty.py'), "        ret += self.__location_body(prefix, None)\n",
           "        ret += self.__location_body(prefix, self.caching_rules[-1] if self.caching_rules else None)\n")


def provider_signature_without_passphrase_name(config, work: str) -> None:
    config.provider_dir = _copy(config.provider_dir, work, 'provider')
    _patch(os.path.join(config.provider_dir, 'lib', 'rt_media_configuration', 'media_url_signature.py'), "        parts.append(f'{self.__passphrase_name}={self.__passphrase}')\n",
           "        parts.append(f'{self.__passphrase}')\n")


def _af_text(old: str, new: str, label: str) -> Callable:
    """a mutation of the configuration copy of the Media AF: the first occurrence of `old` is replaced by `new`"""
    def prepare(config, work: str) -> None:
        def edit(text: str) -> str:
            if old not in text:
                raise RuntimeError('the mutation does not apply any more: %s is not in maf.yaml' % label)
            return text.replace(old, new, 1)
        config.af_edit = edit
    return prepare


def _af_shim(name: str) -> Callable:
    """a mutation of the compiled Media AF without a rebuild: the shared library `name` of shim.py is preloaded into the process (it is made in the scratch directory)"""
    def prepare(config, work: str) -> None:
        import shim
        config.af_env['LD_PRELOAD'] = shim.build(name, os.path.join(work, 'shim'))
    return prepare


def broker_allows_anonymous(config, work: str) -> None:
    def edit(text: str) -> str:
        if 'allow_anonymous false' not in text:
            raise RuntimeError('the mutation does not apply any more: allow_anonymous false is not in the broker configuration')
        return text.replace('allow_anonymous false', 'allow_anonymous true', 1)
    config.broker_edit = edit


def af_wrong_token(config, work: str) -> None:
    def edit(text: str) -> str:
        shifted = re.sub(r'(notificationChannel:(?:\n[ ]+[^\n]+)*?\n[ ]+password: )\S+', lambda m: m.group(1) + 'not-the-token', text, count=1)
        if shifted == text:
            raise RuntimeError('the mutation does not apply any more: the notification channel has no password in maf.yaml')
        return shifted
    config.af_edit = edit


def af_without_tls_at_m1(config, work: str) -> None:
    def edit(text: str) -> str:
        shortened = re.sub(r'(\n      - addr: 127\.0\.0\.23\n        port: \d+\n)        tls:\n          key: [^\n]*\n          pem: [^\n]*\n', r'\1', text, count=1)
        if shortened == text:
            raise RuntimeError('the mutation does not apply any more: the tls section of m1 is not in maf.yaml')
        return shortened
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
    Mutation('af-validates-without-operator', 'Media AF',
             'the Media AF validates a new Policy Template by itself (its own configuration switch policyTemplateValidation set to automatic, in a copy of maf.yaml), so a template that the operator has not validated is READY',
             ['operator'], ['o.pending', 'o.refused'], af_validates_without_operator, '02-dynamic-policy'),
    Mutation('af-without-core-integration', 'Media AF',
             'the Media AF does not talk to the 5G core (open5gsIntegration set to false, in a copy of maf.yaml), so it creates no Background Data Transfer policy for a template with a BDT specification',
             ['bdt-template'], ['b.pcf.count'], af_without_core_integration, '02-dynamic-policy'),
    Mutation('pcf-window-elsewhere', 'PCF (Open5GS)',
             'the transfer policies of the PCF are open twelve hours away from the window of the Policy Template, so the PCF has no acceptable transfer policy for it and refuses the Background Data Transfer policy (the PCF configuration of the run is changed)',
             ['bdt-template'], ['b.status', 'b.pcf.count'], pcf_window_elsewhere, '02-dynamic-policy'),
    Mutation('provider-asp-key', 'Media Application Provider',
             'the Provider sends the ASP identifier of a Provisioning Session under another property name (copy of the Provider, one word changed), so the Media AF has no ASP identifier for the Background Data Transfer policy',
             ['bdt-template'], ['b.status', 'b.pcf.count'], provider_asp_key, '02-dynamic-policy'),
    Mutation('af-cannot-keep-reports', 'Media AF',
             'the Media AF cannot write the reports that it accepts (its configuration item dataCollectionDir points to a directory that cannot be created, in a copy of maf.yaml), so it cannot process a report',
             ['consumption-report'], ['r.c.status', 'r.c.kept'], af_cannot_keep_reports, '03a-metrics-consumption'),
    Mutation('provider-percentage-key', 'Media Application Provider',
             'the command that creates or updates a Consumption Reporting Configuration sends the sample percentage under another property name (copy of the Provider, one word changed)',
             ['consumption'], ['c.update.body', 'c.sai.values'], provider_percentage_key, '03a-metrics-consumption'),
    Mutation('provider-metrics-update-post', 'Media Application Provider',
             'the command that updates a Metrics Reporting Configuration sends HTTP POST instead of PUT (copy of the Provider, one word changed)',
             ['metrics'], ['m.update.status', 'm.update.request'], provider_metrics_update_post, '03a-metrics-consumption'),
    Mutation('multi-af-one-application-server', 'Media AF',
             'the Media AF is configured with only the first of the two Application Servers (the second entry of applicationServers is removed from a copy of maf.yaml), so the second Media AS never hears of the configuration or the purge',
             ['purge'], ['h.as.create', 'p.as.request', 'p.sum'], multi_af_one_application_server, '03b-multiple-application-servers'),
    Mutation('multi-as-purge-keeps-entries', 'Media AS',
             'each Media AS counts the matching cache entries and answers as before, but does not delete the cache files (copy of the Media AS, one statement replaced by pass)',
             ['purge'], ['p.refetch'], as_purge_keeps_entries, '03b-multiple-application-servers'),
    Mutation('multi-as-never-caches', 'Media AS',
             'the caching time-to-live is written as 0 s in the OpenResty configuration of each Media AS, so neither keeps anything in its cache (copy of the Media AS)',
             ['m4'], ['m.cached'], as_never_caches, '03b-multiple-application-servers'),
    Mutation('multi-provider-purge-key', 'Media Application Provider',
             'the purge command sends the key regex instead of the key pattern in its application/x-www-form-urlencoded body (copy of the Provider, one word changed)',
             ['purge'], ['p.exit', 'p.sum'], provider_purge_key, '03b-multiple-application-servers'),
    Mutation('m4d-as-never-caches', 'Media AS',
             'the caching time-to-live of the caching configuration is written as 0 s in the OpenResty configuration, so nothing stays in the cache (copy of the Media AS)',
             ['caching'], ['c.maxage.cached'], as_never_caches, '04-m4d-delivery-features'),
    Mutation('m4d-as-ignores-no-cache', 'Media AS',
             'the Media AS treats a caching configuration with noCache true as one without noCache: the resource is kept and no Cache-Control header marks it (copy of the Media AS, one condition replaced by False)',
             ['caching'], ['c.first-match', 'c.nocache.signal'], as_ignores_no_cache, '04-m4d-delivery-features'),
    Mutation('m4d-as-last-caching-rule-applies', 'Media AS',
             'the caching configurations of a distribution configuration are tried from the last to the first, so the last match applies instead of the first (copy of the Media AS, the loop runs over the reversed list)',
             ['caching'], ['c.first-match'], as_last_caching_rule_applies, '04-m4d-delivery-features'),
    Mutation('m4d-as-last-rewrite-rule-applies', 'Media AS',
             'the path rewrite rules are applied from the last to the first, so the last match applies instead of the first (copy of the Media AS, the loop runs over the reversed list)',
             ['rewrite'], ['w.first'], as_last_rewrite_rule_applies, '04-m4d-delivery-features'),
    Mutation('m4d-as-signature-ignores-expiry', 'Media AS',
             'the Media AS no longer refuses a signed URL whose expiry has passed (copy of the Media AS, the comparison with the current time replaced by a comparison with 0)',
             ['signing'], ['u.refused.expired'], as_signature_ignores_expiry, '04-m4d-delivery-features'),
    Mutation('m4d-as-signature-leaves-out-address', 'Media AS',
             'the Media AS leaves the client address out of the token calculation although useIPAddress is true (copy of the Media AS, one condition replaced by false)',
             ['signing'], ['u.ip.valid', 'u.ip.missing'], as_signature_leaves_out_address, '04-m4d-delivery-features'),
    Mutation('m4d-as-default-no-cache-true', 'Media AS',
             'a caching configuration whose cachingDirectives leave out noCache is read as noCache true instead of the default false (copy of the Media AS, one expression changed)',
             ['caching-default'], ['cd.cached', 'cd.signal'], as_default_no_cache_true, '04-m4d-delivery-features'),
    Mutation('m4d-as-ignores-status-filter', 'Media AS',
             'the statusCodeFilters of a caching configuration are dropped when the rule is stored, so its directives apply to every origin status code (copy of the Media AS, one value replaced by None)',
             ['caching-filter'], ['cf.200.seg', 'cf.200.mpd'], as_ignores_status_filter, '04-m4d-delivery-features'),
    Mutation('m4d-as-ttl-from-last-access', 'Media AS',
             'the time-to-live that the Media AS signals counts from the last access and not from the ingest: every answer from the cache restarts the period (copy of the Media AS, Lua file, the stored ingest time is renewed on each answer)',
             ['caching-ttl'], ['ct.signal.down'], as_ttl_from_last_access, '04-m4d-delivery-features'),
    Mutation('m4d-as-cache-outlives-max-age', 'Media AS',
             'the cache keeps a resource for twice its maxAge, so a resource accessed at 0.6 times the maxAge is still served at 1.2 times the maxAge, as it would be if the period ran from the last access (copy of the Media AS, one factor added; nginx cannot restart the validity of an entry on a hit)',
             ['caching-ttl'], ['ct.stale'], as_cache_outlives_max_age, '04-m4d-delivery-features'),
    Mutation('m4d-as-unmatched-url-gets-last-rule', 'Media AS',
             'a URL that no caching configuration of the distribution matches gets the directives of the last caching configuration instead of those of the Origin (copy of the Media AS, the directives of the location outside the pattern locations)',
             ['caching-nomatch'], ['cn.manifest', 'cn.segment'], as_unmatched_url_gets_last_rule, '04-m4d-delivery-features'),
    Mutation('m4d-provider-signature-without-passphrase-name', 'Media Application Provider',
             'the signer of the Provider puts the passphrase into the token without its parameter name (copy of the Provider, one expression changed), so the URLs that it signs are not the ones that the clause describes',
             ['signing'], ['u.signer.formula', 'u.valid'], provider_signature_without_passphrase_name, '04-m4d-delivery-features'),
    Mutation('af-m5-not-enforced', 'Media AF',
             'the Media AF checks the access token at M1 only (enforce: [m1] instead of [m1, m5, m3d] in the authorization section of a copy of maf.yaml), so M5 and M3d answer a request without a token',
             ['m5'], ['m5.none', 'm3d.none'], _af_text('enforce: [m1, m5, m3d]', 'enforce: [m1]', 'the enforce list'), '05-af-transport-security'),
    Mutation('af-m1-not-enforced', 'Media AF',
             'the Media AF checks the access token at M5 and M3d only (enforce: [m5, m3d] in a copy of maf.yaml), so M1 answers a request without a token',
             ['token'], ['o.m1.none', 'o.m1.garbage'], _af_text('enforce: [m1, m5, m3d]', 'enforce: [m5, m3d]', 'the enforce list'), '05-af-transport-security'),
    Mutation('af-token-lifetime-long', 'Media AF',
             'the access tokens of the Media AF live 3600 s instead of 8 s (tokenLifetime in a copy of maf.yaml), so a token is still accepted after the lifetime that the test waits for',
             ['expiry'], ['e.lifetime', 'e.m1'], _af_text('tokenLifetime: 8', 'tokenLifetime: 3600', 'tokenLifetime'), '05-af-transport-security'),
    Mutation('af-reader-all-scopes', 'Media AF',
             'the client that has only the retrieve scope is given every scope (scopes: ["*"] in a copy of maf.yaml), so a token of that client opens operations that its scope does not cover',
             ['token'], ['o.m1.scope', 'o.m1.method.delete'], _af_text('scopes: [provisioning-session_retrieve]', 'scopes: ["*"]', 'the scopes of the reader'), '05-af-transport-security'),
    Mutation('af-without-tls-at-m1', 'Media AF',
             'the Media AF has no tls section at its M1 address (removed from a copy of maf.yaml), so M1 does not answer a TLS handshake',
             ['tls'], ['t.m1.tls13'], af_without_tls_at_m1, '05-af-transport-security'),
    Mutation('http-no-etag', 'Media AF',
             'the Media AF puts no ETag header into any response (a preloaded library replaces the function that stores a header in the response, and drops the header named ETag; the daemon is not edited or rebuilt)',
             ['headers'], ['h.m1', 'h.m5', 'h.m3d', 'h.created'], _af_shim('no-etag'), '06-af-http-conventions'),
    Mutation('http-no-cache-control', 'Media AF',
             'the Media AF puts no Cache-Control header into any response, so no max-age is signalled (a preloaded library drops the header named Cache-Control from the response)',
             ['headers'], ['h.m1', 'h.m5', 'h.m3d'], _af_shim('no-cache-control'), '06-af-http-conventions'),
    Mutation('http-ignore-conditionals', 'Media AF',
             'the Media AF never sees a conditional request header (a preloaded library makes the lookup of a request header by name fail for If-None-Match, If-Modified-Since and If-Match), so every conditional request is treated as an unconditional one',
             ['conditional'], ['c.inm', 'c.ims', 'c.match-refused', 'c.post-refused', 'c.delete'], _af_shim('ignore-conditionals'), '06-af-http-conventions'),
    Mutation('conventions-as-never-caches', 'Media AS',
             'the caching time-to-live of the caching configuration is written as 0 s in the OpenResty configuration, so the Media AS does not keep what the Provider told it to cache (copy of the Media AS)',
             ['m3d'], ['d.cached'], as_never_caches, '06-af-http-conventions'),
    Mutation('quota-af-without-core-integration', 'Media AF',
             'the Media AF does not talk to the 5G core (open5gsIntegration set to false, in a copy of maf.yaml), so the numbers of the window never reach the PCF',
             ['templates'], ['q.bdt-large.count', 'q.pcf.ues.bdt-large'], af_without_core_integration, '07-bdt-volume-quota'),
    Mutation('quota-pcf-window-elsewhere', 'PCF (Open5GS)',
             'the transfer policies of the PCF are open twelve hours away from the windows of the Policy Templates, so the PCF has no acceptable transfer policy for them and refuses the Background Data Transfer policies (the PCF configuration of the run is changed)',
             ['templates'], ['q.bdt-large.count', 'q.pcf.ues.bdt-large'], pcf_window_elsewhere, '07-bdt-volume-quota'),
    Mutation('quota-provider-asp-key', 'Media Application Provider',
             'the Provider sends the ASP identifier of a Provisioning Session under another property name (copy of the Provider, one word changed), so the Media AF has no ASP identifier for the Background Data Transfer policy',
             ['templates'], ['q.bdt-large.count', 'q.pcf.ues.bdt-large'], provider_asp_key, '07-bdt-volume-quota'),
    Mutation('notify-no-payload-format', 'Media AF',
             'the Media AF leaves the Payload Format Indicator out of the PUBLISH packet (a preloaded library replaces the libmosquitto function that adds the property; the daemon is not edited or rebuilt)',
             ['publish'], ['n.pfi'], _af_shim('mqtt-no-payload-format'), '08-notification-channel'),
    Mutation('notify-no-verify', 'Media AF',
             'the Media AF does not verify the certificate of the broker (a preloaded library changes the libmosquitto call that asks for verification into one that does not), so it uses brokers that it cannot trust',
             ['channel'], ['t.untrusted.b', 't.untrusted.c'], _af_shim('mqtt-no-verify'), '08-notification-channel'),
    Mutation('notify-broker-allows-anonymous', 'MQTT broker (Mosquitto)',
             'the broker accepts clients that present no user name and no token (allow_anonymous true in a copy of its configuration)',
             ['broker'], ['a.anonymous'], broker_allows_anonymous, '08-notification-channel'),
    Mutation('notify-af-wrong-token', 'Media AF',
             'the Media AF presents another token than the one of its user (the password in the notificationChannel section of a copy of maf.yaml is changed), so the broker refuses it',
             ['channel'], ['n.af-connected'], af_wrong_token, '08-notification-channel'),
]}


import mutations_e7  # noqa: E402  (features 13 to 15)
MUTATIONS.update(mutations_e7.build(Mutation, _copy, _patch))


import mutations_msh  # noqa: E402  (the mutations of the Media Session Handler, feature 9, are in their own file)
mutations_msh.register(MUTATIONS, Mutation)


import importlib  # noqa: E402

for _module_name in ('mutations_f10', 'mutations_f11', 'mutations_f12'):
    # the mutations of features 10 to 12 are each in their own file (lib/mutations_f<NN>.py defines register(registry, Mutation)); a feature that is not there is skipped
    try:
        importlib.import_module(_module_name).register(MUTATIONS, Mutation)
    except ModuleNotFoundError as _err:
        if _err.name != _module_name:
            raise


def names(feature: str) -> List[str]:
    """the mutations that belong to a feature (its directory name)"""
    return [m.name for m in MUTATIONS.values() if m.feature == feature]


def apply(name: str, config, work: str) -> Mutation:
    mutation = MUTATIONS[name]
    mutation.prepare(config, work)
    return mutation
