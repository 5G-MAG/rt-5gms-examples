# License: 5G-MAG Public License (v1.0)
# Author: Jordi J. Gimenez (5G-MAG)
# Copyright: (C) 2026 5G-MAG Association
"""Mutation checks of features 13, 14 and 15 (see mutations.py for how a mutation works: a component is changed in a scratch copy, a check has to fail).

mutations.py calls build() with its own Mutation class and its two helpers, so that this file needs no import of it.
"""
import os
from typing import Dict


def build(Mutation, copy, patch) -> Dict:
    def as_file(*parts):
        return os.path.join('src', 'rt_5gms_as', *parts)

    def in_as(relative: str, old: str, new: str):
        def prepare(config, work: str) -> None:
            config.as_dir = copy(config.as_dir, work, 'as')
            patch(os.path.join(config.as_dir, relative), old, new)
        return prepare

    def in_provider(relative: str, old: str, new: str):
        def prepare(config, work: str) -> None:
            config.provider_dir = copy(config.provider_dir, work, 'provider')
            patch(os.path.join(config.provider_dir, relative), old, new)
        return prepare

    certificates = '14-server-certificate-lifecycle'
    mutations = [
        Mutation('cert-as-destroy-ignores-references', 'Media AS',
                 'the Media AS no longer notices that a Content Hosting Configuration refers to a Server Certificate (the test of a reference in the copy of the Media AS always says no), so it destroys a certificate that is in use',
                 ['as-m3'], ['a.del.referenced'], in_as(as_file('context.py'), '    def __certificateInUse(self, certificate_id: str):\n', '    def __certificateInUse(self, certificate_id: str):\n        return False\n'), certificates),
        Mutation('cert-as-replace-keeps-bundle', 'Media AS',
                 'the replacement of a Server Certificate at M3 stores the bundle that was there before instead of the one in the request (copy of the Media AS), so the answer is no-op and the TLS client still sees the old certificate',
                 ['as-m3'], ['a.put.changed'], in_as(as_file('server.py'), 'changed = ctx.updateCertificate(afResourceId, body)', 'changed = ctx.updateCertificate(afResourceId, previous)'), certificates),
        Mutation('cert-as-destroyed-is-404', 'Media AS',
                 'the Media AS answers 404 where it answers 410 for a destroyed resource (copy of the Media AS, one status replaced)',
                 ['destroy'], ['d.as.gone'], in_as(as_file('server.py'), "raise ProblemException(status_code=410, title='%s Gone'%what", "raise ProblemException(status_code=404, title='%s Gone'%what"), certificates),
        Mutation('cert-provider-upload-media-type', 'Media Application Provider',
                 'the Provider uploads the signed certificate with the media type text/plain instead of application/x-pem-file (copy of the Provider, one word changed)',
                 ['provision'], ['p.upload'], in_provider(os.path.join('lib', 'rt_m1_client', 'client.py'), "pem_data, 'application/x-pem-file', accept='*/*')", "pem_data, 'text/plain', accept='*/*')"), certificates),
    ]
    templates = '15-content-preparation-templates'
    mutations += [
        Mutation('template-as-processing-off', 'Media AS',
                 'the Media AS no longer reads the processing that a Content Preparation Template describes (the lookup of the template of a distribution in the copy of the Media AS always finds none), so every manifest is served as ingested',
                 ['serve'], ['s.processed', 's.license'], in_as(as_file('context.py'), '        found = self.contentPreparationTemplates().get(template_id)\n', '        found = None\n'), templates),
        Mutation('template-as-destroy-ignores-references', 'Media AS',
                 'the destruction of a Content Preparation Template at the Media AS no longer asks whether a Content Hosting Configuration refers to it, so it destroys a template that is in use (copy of the Media AS, one condition made false)',
                 ['references'], ['r.m3.conflict'], in_as(as_file('server.py'), '        if ctx.isContentPreparationTemplateInUse(afResourceId):\n', '        if False and ctx.isContentPreparationTemplateInUse(afResourceId):\n'), templates),
        Mutation('template-as-identical-put-is-200', 'Media AS',
                 'the Media AS answers a replacement that is identical to the template that it holds as a change (200, and the web proxy is reloaded) instead of 204 (copy of the Media AS, the no-op answer removed)',
                 ['references'], ['r.noop'], in_as(as_file('server.py'), "        if not changed:\n            raise NoProblemException(status_code=204, media_type='application/json')\n        # a distribution that refers to the template",
                                                   "        if False:\n            raise NoProblemException(status_code=204, media_type='application/json')\n        # a distribution that refers to the template"), templates),
        Mutation('template-as-replacement-ignored', 'Media AS',
                 'the Media AS keeps the template that it holds when it is given a replacement (the store is given the previous template, copy of the Media AS), so the answer says that nothing changed and the client is served with the old processing',
                 ['update'], ['u.m3.put', 'u.served'], in_as(as_file('server.py'), 'changed = store.put(afResourceId, payload, media_type)', 'changed = store.put(afResourceId, *previous)'), templates),
        Mutation('template-as-destroyed-can-be-created', 'Media AS',
                 'the Media AS no longer remembers that a template was destroyed, so the identifier is created again (copy of the Media AS, the answer 410 of the creation removed)',
                 ['destroy'], ['x.gone.post'], in_as(as_file('server.py'), '        if store.wasDestroyed(afResourceId):\n            raise ProblemException(status_code=410, title=\'Content Preparation Template Gone\'',
                                                     '        if False and store.wasDestroyed(afResourceId):\n            raise ProblemException(status_code=410, title=\'Content Preparation Template Gone\''), templates),
        Mutation('template-provider-wrong-media-type', 'Media Application Provider',
                 'the Provider registers the template with the media type text/plain instead of the one it is given (copy of the Provider, one word changed)',
                 ['provision'], ['p.create.request'], in_provider(os.path.join('lib', 'rt_m1_client', 'client.py'),
                                                                   "content-preparation-templates',\n                                         template, content_type, accept='*/*')", "content-preparation-templates',\n                                         template, 'text/plain', accept='*/*')"), templates),
    ]
    cmcd = '13-cmcd-client-data-m3d'
    mutations += [
        Mutation('cmcd-as-ignores-metrics-list', 'Media AS',
                 'the Media AS reports every key of a class of CMCD information, whatever the metrics property of the configuration lists (the test of the list in the copy of the Media AS removed)',
                 ['report'], ['k.metrics'], in_as(as_file('m3d.py'), "if keys is not None and key not in keys and not (cmcd_class == 'session' and key == 'sid'):",
                                                  "if False and keys is not None and key not in keys and not (cmcd_class == 'session' and key == 'sid'):"), cmcd),
        Mutation('cmcd-as-reports-zero-percent', 'Media AS',
                 'the Media AS activates a configuration whatever its sample percentage says (the test of the percentage in the copy of the Media AS removed), so a configuration with 0 percent is reported',
                 ['report'], ['r.never'], in_as(as_file('m3d.py'), 'return config.sample_percentage >= 100 or self.__random() * 100 < config.sample_percentage', 'return True'), cmcd),
        Mutation('cmcd-as-no-end-of-session-report', 'Media AS',
                 'the Media AS does not send the samples that it holds when a media delivery session has ended (the end of the session no longer triggers a report in the copy of the Media AS)',
                 ['report'], ['r.final'], in_as(as_file('m3d.py'), 'if samples and (ended or config.duration == 0 or (config.interval and', 'if samples and (False or config.duration == 0 or (config.interval and'), cmcd),
        Mutation('cmcd-as-sid-not-required', 'Media AS',
                 'the Media AS reports a request that has CMCD information without the key sid under an anonymous session (the refusal of such a request in the copy of the Media AS removed)',
                 ['report'], ['k.sid'], in_as(as_file('m3d.py'), "        if sid is None:\n            # the report needs the media delivery session identifier (TS 26.512 clause 10.5.1: the CMCD key sid)\n            return\n",
                                               "        sid = sid or 'anonymous'\n"), cmcd),
        Mutation('cmcd-as-media-type-without-version', 'Media AS',
                 'the Media AS submits its reports with the media type application/3gpp-media-delivery-metrics-report+json and no version parameter (copy of the Media AS, the parameter removed)',
                 ['report'], ['r.type'], in_as(as_file('m3d.py'), "REPORT_MEDIA_TYPE = 'application/3gpp-media-delivery-metrics-report+json;version=Rel19'", "REPORT_MEDIA_TYPE = 'application/3gpp-media-delivery-metrics-report+json'"), cmcd),
        Mutation('cmcd-as-forwards-query-to-origin', 'Media AS',
                 'the Media AS passes the CMCD query argument of a request on to the Origin (the removal of the argument in the web proxy of the copy of the Media AS removed)',
                 ['report'], ['t.origin-clean'], in_as(as_file('proxies', 'openresty.py'), 'ngx.var.args = ngx.re.gsub(args, "(^|&)CMCD=[^&]*", "", "jo")', 'ngx.var.args = args'), cmcd),
        Mutation('cmcd-as-window-ignored', 'Media AS',
                 'the Media AS takes a sample whatever the reporting start offset and duration of the configuration say (the window test in the copy of the Media AS removed)',
                 ['report'], ['r.window'], in_as(as_file('m3d.py'), 'elif offset < config.start_offset or (config.duration is not None and offset > config.start_offset + config.duration):', 'elif False:'), cmcd),
        Mutation('cmcd-provider-drops-metrics-list', 'Media Application Provider',
                 'the Provider leaves the metrics property out of the Metrics Reporting Configuration that it creates (copy of the Provider), so the Service Access Information that the Media AS reads carries no key list',
                 ['sai'], ['s.configs'], in_provider(os.path.join('lib', 'rt_m1_client', 'client.py'), "metrics-reporting-configurations', json.dumps(self.__writable_metrics_reporting(metrics_reporting_config)), 'application/json')",
                                                        "metrics-reporting-configurations', json.dumps({k: v for k, v in self.__writable_metrics_reporting(metrics_reporting_config).items() if k != 'metrics'}), 'application/json')"), cmcd),
    ]
    return {m.name: m for m in mutations}
