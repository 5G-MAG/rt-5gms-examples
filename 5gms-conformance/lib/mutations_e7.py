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
    return {m.name: m for m in mutations}
