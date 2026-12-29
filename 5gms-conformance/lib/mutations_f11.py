# License: 5G-MAG Public License (v1.0)
# Author: Jordi J. Gimenez (5G-MAG)
# Copyright: (C) 2026 5G-MAG Association
"""The mutations of feature 11 (update of Dynamic Policy Instances and Policy Templates): each makes one component wrong, by its configuration or by a copy of it,
and the check that names what it breaks has to fail. lib/mutations.py loads this file and calls register(registry, Mutation)."""
import os

FEATURE = '11-dynamic-policy-update'


def register(registry, Mutation):
    from mutations import _copy, _patch, _af_text

    def provider_update_is_post(config, work: str) -> None:
        config.provider_dir = _copy(config.provider_dir, work, 'provider')
        _patch(os.path.join(config.provider_dir, 'lib', 'rt_m1_client', 'client.py'),
               "result = await self.__do_request('PUT',\n                f'/provisioning-sessions/{provisioning_session_id}/policy-templates/{policy_template_id}',\n                json.dumps(self.policyTemplateBody(policy_template))",
               "result = await self.__do_request('POST',\n                f'/provisioning-sessions/{provisioning_session_id}/policy-templates/{policy_template_id}',\n                json.dumps(self.policyTemplateBody(policy_template))")

    def pcf_window_ends_early(config, work: str) -> None:
        import f11_support

        def edit(text: str) -> str:
            return f11_support.pcf_refusal_window(text, 90)
        config.pcf_edit = edit

    mutations = [
        Mutation('provider-policy-update-post', 'Media Application Provider',
                 'the update command of the Provider sends its request with the POST method instead of PUT (copy of the Provider, one word changed), so the Media AF does not take it as an update of the Policy Template',
                 ['template-update'], ['t.update.exit', 't.update.status'], provider_update_is_post, FEATURE),
        Mutation('af-update-validates-automatically', 'Media AF',
                 'the Media AF validates a Policy Template by itself (its own configuration switch policyTemplateValidation set to automatic, in a copy of maf.yaml), so a template that was updated is READY again at once and can be instantiated',
                 ['template-update'], ['t.instantiate', 't.instance-update'], _af_text('policyTemplateValidation: operator', 'policyTemplateValidation: automatic', 'policyTemplateValidation: operator'), FEATURE),
        Mutation('pcf-window-ends-early', 'PCF (Open5GS)',
                 'the transfer policy window of the PCF ends 90 minutes earlier, so the window that the Provider moves the BDT Policy Template to is outside it and the PCF refuses the Background Data Transfer policy of the update (the PCF configuration of the run is changed)',
                 ['bdt-update'], ['u.status', 'u.pcf'], pcf_window_ends_early, FEATURE),
        Mutation('af-without-l4s-support', 'Media AF',
                 'the Media AF is told that the Application Servers do not support ECN marking for L4S (mediaAsSupportsL4s set to false, in a copy of maf.yaml), so a Policy Template that prefers L4S is refused',
                 ['n5-l4s-qos'], ['l.template', 'l.instance'], _af_text('mediaAsSupportsL4s: true', 'mediaAsSupportsL4s: false', 'mediaAsSupportsL4s: true'), FEATURE),
    ]
    for mutation in mutations:
        registry[mutation.name] = mutation
