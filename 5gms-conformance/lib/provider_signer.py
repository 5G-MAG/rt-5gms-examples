# License: 5G-MAG Public License (v1.0)
# Author: Jordi J. Gimenez (5G-MAG)
# Copyright: (C) 2026 5G-MAG Association
"""The URL signer of the Media Application Provider, called from the tests.

The Provider supplies the player with the authentication token of a signed M4d URL (MediaURLSignature of rt_media_configuration). The tests do not
calculate that token again: they load the class from the Provider that the run uses (PROVIDER_DIR, or the scratch copy of a mutation check) and ask it for the
token and the query. Nothing of the Provider is copied into this repository.
"""
import os
import sys
from typing import Optional

_loaded = {}


def signature(provider_dir: str, url_pattern: str, token_name: str, passphrase_name: str, passphrase: str, token_expiry_name: str, use_ip_address: bool,
              ip_address_name: Optional[str] = None):
    """a MediaURLSignature of the Provider in `provider_dir` (the directory that holds src and lib)"""
    if provider_dir not in _loaded:
        for sub in ('lib', 'src'):
            path = os.path.join(provider_dir, sub)
            if path not in sys.path:
                sys.path.insert(0, path)
        from rt_media_configuration.media_url_signature import MediaURLSignature
        _loaded[provider_dir] = MediaURLSignature
    return _loaded[provider_dir](url_pattern, token_name, passphrase_name, passphrase, token_expiry_name, use_ip_address, ip_address_name=ip_address_name)
