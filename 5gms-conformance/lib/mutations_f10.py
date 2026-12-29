# License: 5G-MAG Public License (v1.0)
# Author: Jordi J. Gimenez (5G-MAG)
# Copyright: (C) 2026 5G-MAG Association
"""Mutation checks of feature 10 (AF-based Network Assistance): the Media AF is made wrong through its own configuration (a copy of maf.yaml)."""
from mutations import _af_text

FEATURE = '10-network-assistance'


def register(registry, Mutation) -> None:
    for mutation in [
        Mutation('na-not-offered', 'Media AF',
                 'the Media AF does not offer Network Assistance (offerNetworkAssistance set to false in a copy of maf.yaml), so the Service Access Information has no networkAssistanceConfiguration',
                 ['provision'], ['p.sai.config'], _af_text('offerNetworkAssistance: true', 'offerNetworkAssistance: false', 'offerNetworkAssistance'), FEATURE),
        Mutation('na-boost-minimum-too-high', 'Media AF',
                 'the minimum bit rate that a delivery boost asks for is 10 Mbps, above the 5 Mbps that the Policy Template authorises (minDlBitRate in a copy of maf.yaml), so the Media AF refuses every boost',
                 ['boost'], ['d.status', 'd.pcf'], _af_text('minDlBitRate: 1 Mbps', 'minDlBitRate: 10 Mbps', 'minDlBitRate'), FEATURE),
        Mutation('na-boost-never-ends', 'Media AF',
                 'the delivery boost lasts 600 s instead of 20 s (boostPeriod in a copy of maf.yaml), so the PCF keeps the raised bit rate past the period that the test waits for',
                 ['boost'], ['d.temporary', 'd.restored'], _af_text('boostPeriod: 20', 'boostPeriod: 600', 'boostPeriod'), FEATURE),
        Mutation('na-ue-header-not-read', 'Media AF',
                 'the Media AF reads the address of the UE from another header than the one that the proxy of the test fills (ueAddressHeader names X-Other-Address in a copy of maf.yaml), so a flow described by a domain name has no UE',
                 ['domain'], ['f.status', 'f.appid'], _af_text('ueAddressHeader: X-Forwarded-For', 'ueAddressHeader: X-Other-Address', 'ueAddressHeader'), FEATURE),
    ]:
        registry[mutation.name] = mutation
