# License: 5G-MAG Public License (v1.0)
# Author: Jordi J. Gimenez (5G-MAG)
# Copyright: (C) 2026 5G-MAG Association
"""Mutation checks of feature 12 (content hosting variants): a component is made wrong on purpose, in a scratch copy or through its configuration, and a check of the feature has to fail.

`register(registry, Mutation)` is called by mutations.py; the helpers of mutations.py are used where they are needed.
"""
import os

FEATURE = '12-content-hosting-variants'


def register(registry, Mutation):
    from mutations import _copy, _patch

    def af_parties_not_told_apart(config, work: str) -> None:
        """the Media AF does not enforce the authorization at M1, so that it cannot tell the party of a request: every party is the same"""
        def edit(text: str) -> str:
            if 'enforce: [m1]' not in text:
                raise RuntimeError('the mutation does not apply any more: enforce: [m1] is not in maf.yaml')
            return text.replace('enforce: [m1]', 'enforce: [m5]', 1)
        config.af_edit = edit

    def provider_alias_object(config, work: str) -> None:
        """the Provider sends the domain name aliases of a reservation as a JSON object instead of a JSON array of strings"""
        config.provider_dir = _copy(config.provider_dir, work, 'provider')
        _patch(os.path.join(config.provider_dir, 'lib', 'rt_m1_client', 'client.py'), 'body = json.dumps(extra_domain_names)', "body = json.dumps({'aliases': extra_domain_names})")

    def provider_upload_text(config, work: str) -> None:
        """the Provider uploads the signed certificate with the media type text/plain instead of application/x-pem-file"""
        config.provider_dir = _copy(config.provider_dir, work, 'provider')
        _patch(os.path.join(config.provider_dir, 'lib', 'rt_m1_client', 'client.py'), "pem_data, 'application/x-pem-file', accept='*/*')", "pem_data, 'text/plain', accept='*/*')")

    def as_keeps_destroyed_certificate(config, work: str) -> None:
        """the Media AS answers 204 to the destroy of a Server Certificate but keeps it"""
        config.as_dir = _copy(config.as_dir, work, 'as')
        _patch(os.path.join(config.as_dir, 'src', 'rt_5gms_as', 'server.py'), '        try:\n            ctx.deleteCertificate(afResourceId)', '        try:\n            pass')

    def as_ignores_geofencing(config, work: str) -> None:
        """the Media AS lets every client in, whatever the zones of the geo-fencing of the distribution configuration are"""
        config.as_dir = _copy(config.as_dir, work, 'as')
        _patch(os.path.join(config.as_dir, 'src', 'rt_5gms_as', 'proxies', 'm4daccess.lua'), '    return m4daccess.zone_allowed(geo.locators, country)', '    return true')

    for mutation in [
        Mutation('f12-af-parties-not-told-apart', 'Media AF', 'the authorization is not enforced at M1 (a configuration change in the copy of maf.yaml), so every request is of the same party and the party that did not create or reserve a Server Certificate can destroy it and upload to it',
                 ['owner'], ['o.rival.delete'], af_parties_not_told_apart, FEATURE),
        Mutation('f12-provider-alias-object', 'Provider', 'the domain name aliases of a reservation are sent as a JSON object, not as a JSON array of strings (in the copy of the Provider), so the Media AF refuses the reservation',
                 ['reserve'], ['r.reserve.request'], provider_alias_object, FEATURE),
        Mutation('f12-provider-upload-text', 'Provider', 'the signed certificate is uploaded as text/plain, not application/x-pem-file (in the copy of the Provider), so the Media AF refuses the upload with 415',
                 ['reserve'], ['r.upload.ok'], provider_upload_text, FEATURE),
        Mutation('f12-as-keeps-destroyed-certificate', 'Media AS', 'the Media AS answers 204 to the destroy of a Server Certificate and keeps it (in the copy of the Media AS), so the stale certificate is still there after the Media AF has destroyed it',
                 ['sync'], ['y.synced'], as_keeps_destroyed_certificate, FEATURE),
        Mutation('f12-as-ignores-geofencing', 'Media AS', 'the Media AS lets every client in whatever the locators of the geo-fencing are (in the copy of the Media AS), so a client outside the listed zones is served',
                 ['geo'], ['g.deny'], as_ignores_geofencing, FEATURE),
    ]:
        registry[mutation.name] = mutation
