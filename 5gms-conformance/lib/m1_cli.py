# License: 5G-MAG Public License (v1.0)
# Author: Jordi J. Gimenez (5G-MAG)
# Copyright: (C) 2026 5G-MAG Association
"""Run the m1-client command line of the Media Application Provider unchanged and record what it puts on the wire.

usage: python m1_cli.py <arguments of m1-client>      (E2E_EXCHANGES names the file to append to, E2E_LABEL labels the exchanges)

The command line program is imported and run as it is. The only addition is a wrapper around the send method of the HTTP client that it
uses (httpx), which appends one line of JSON per HTTP exchange: the request (method, URL, headers, body) and the response (status, headers,
body). Nothing in a request or a response is changed, so the Provider talks to the Media AF as it does without this wrapper (the timeout of the client can be raised, see below).
"""
import base64
import json
import os
import sys

import httpx

LOG = os.environ['E2E_EXCHANGES']
LABEL = os.environ.get('E2E_LABEL', '')
_send = httpx.AsyncClient.send


def _b64(data: bytes) -> str:
    return base64.b64encode(data or b'').decode('ascii')


async def _recording_send(self, request, **kwargs):
    response = await _send(self, request, **kwargs)
    await response.aread()
    record = {
        'label': LABEL,
        'actor': 'provider',
        'request': {'method': request.method, 'url': str(request.url), 'headers': dict(request.headers), 'body': _b64(request.content)},
        'response': {'status': response.status_code, 'headers': dict(response.headers), 'body': _b64(response.content)},
    }
    with open(LOG, 'a') as handle:
        handle.write(json.dumps(record) + '\n')
    return response


httpx.AsyncClient.send = _recording_send

# The client of the Provider does not set a timeout, so httpx applies its default of 5 seconds. On a machine at a load average of 40 or more the Media AF needs longer than
# that to reserve a Server Certificate (it starts a script), and the command then ends with exit status 2 before any check could be made. E2E_M1_TIMEOUT (seconds) raises
# the timeout of that client; it is not set by default, so nothing changes unless it is asked for. No request and no response is changed.
_TIMEOUT = os.environ.get('E2E_M1_TIMEOUT')
_init = httpx.AsyncClient.__init__


def _init_with_timeout(self, *args, **kwargs):
    kwargs.setdefault('timeout', float(_TIMEOUT))
    _init(self, *args, **kwargs)


if _TIMEOUT:
    httpx.AsyncClient.__init__ = _init_with_timeout

from rt_m1_apps import m1_client  # noqa: E402  (after the wrapper is in place)

if __name__ == '__main__':
    sys.exit(m1_client.app())
