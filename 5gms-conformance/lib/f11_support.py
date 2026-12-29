# License: 5G-MAG Public License (v1.0)
# Author: Jordi J. Gimenez (5G-MAG)
# Copyright: (C) 2026 5G-MAG Association
"""Helpers of feature 11 (update of Dynamic Policy Instances and Policy Templates): the contexts that the PCF holds, and small readers of what it holds.

Nothing here knows the components under test; the PCF is read at its own SBI through the world of the harness.
"""
import json
import time
from typing import Dict, List, Optional

CONTEXT_ROOT = '/npcf-policyauthorization/v1/app-sessions/'


def hhmm(timestamp: int) -> str:
    return time.strftime('%H:%M', time.gmtime(timestamp))


def iso(timestamp: int) -> str:
    return time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(timestamp))


def pcf_bdt_configuration(base: int) -> str:
    """the Background Data Transfer transfer policies of the PCF: one daily window that contains the occurrences of the templates of this feature"""
    return '''transfer_policies:
  - rating_group: 10
    max_bit_rate_dl: 10000000
    max_bit_rate_ul: 2000000
    window:
      start: "%s"
      end: "%s"
''' % (hhmm(base - 3600), hhmm(base + 3 * 3600))


class Contexts(object):
    """the AF application session contexts that the PCF holds, found by the identifiers that it hands out (1, 2, 3 ...): the Npcf services have no operation
    that lists them. The PCF hands out increasing numbers, so a context that is new is found just above the highest number seen so far."""

    def __init__(self, world, window: int = 8):
        self.world, self.window, self.top = world, window, 0
        self.alive: Dict[str, dict] = {}
        self.exchanges: Dict[str, object] = {}

    def refresh(self) -> Dict[str, dict]:
        alive: Dict[str, dict] = {}
        exchanges: Dict[str, object] = {}
        for key in list(self.alive):
            exchange = self.world.pcf('context %s at the PCF' % key, 'GET', CONTEXT_ROOT + key)
            if exchange.status == 200:
                alive[key] = exchange.json()
                exchanges[key] = exchange
        for number in range(self.top + 1, self.top + 1 + self.window):
            exchange = self.world.pcf('context %d at the PCF' % number, 'GET', CONTEXT_ROOT + str(number))
            if exchange.status == 200:
                alive[str(number)] = exchange.json()
                exchanges[str(number)] = exchange
                self.top = number
        self.alive, self.exchanges = alive, exchanges
        return dict(alive)


def request_data(context: dict) -> dict:
    return (context or {}).get('ascReqData') or {}


def components(context: dict) -> List[dict]:
    """the media components of a context, in the order of their numbers"""
    held = request_data(context).get('medComponents') or {}
    return [held[key] for key in sorted(held, key=lambda k: int(k) if str(k).isdigit() else 0) if isinstance(held[key], dict)]


def component_numbers(context: dict) -> List[str]:
    return sorted((request_data(context).get('medComponents') or {}).keys(), key=lambda k: int(k) if str(k).isdigit() else 0)


def descriptions(component: dict) -> List[str]:
    """the flow descriptions of all the media subcomponents of a media component"""
    found: List[str] = []
    for sub in ((component or {}).get('medSubComps') or {}).values():
        found.extend((sub or {}).get('fDescs') or [])
    return found


def events(context: dict) -> List[str]:
    return sorted({e.get('event') for e in ((request_data(context).get('evSubsc') or {}).get('events') or []) if isinstance(e, dict)})


def flow_in(component: dict, port: int, source: str, destination: str, destination_port: int) -> bool:
    """the component has a flow description of the 5-tuple (TCP, the UE at `port`, the destination at its port)"""
    return any(destination in d and str(destination_port) in d and source in d and str(port) in d and 'tcp' in d for d in descriptions(component))


def without(document: dict, *names: str) -> dict:
    copy = json.loads(json.dumps(document))
    for name in names:
        copy.pop(name, None)
    return copy


def mutated(document, *path, value=None, delete: bool = False):
    """a deep copy of the document with the member at the path set (or deleted)"""
    copy = json.loads(json.dumps(document))
    node = copy
    for step in path[:-1]:
        node = node[step]
    if delete:
        del node[path[-1]]
    else:
        node[path[-1]] = value
    return copy


def body_of(exchange, statuses=(200, 201)) -> dict:
    """the JSON object of a response that has one; an empty dictionary otherwise"""
    try:
        if exchange.status in statuses and exchange.resp_body:
            value = json.loads(exchange.resp_body.decode())
            return value if isinstance(value, dict) else {}
    except ValueError:
        pass
    return {}


def is_problem(exchange, status: int) -> bool:
    """an error response: the status, the problem media type and a body that is a ProblemDetails object whose status (if present) is the status"""
    try:
        body = json.loads(exchange.resp_body.decode()) if exchange.resp_body else None
    except ValueError:
        body = None
    return exchange.status == status and exchange.content_type == 'application/problem+json' and isinstance(body, dict) and body.get('status', status) == status


def pcf_refusal_window(text: str, minutes: int = 90) -> str:
    """the transfer policy window of the PCF configuration with its end earlier by `minutes` (a mutation of the PCF of the run)"""
    import re

    def earlier(match):
        total = (int(match.group(2)) * 60 + int(match.group(3)) - minutes) % (24 * 60)
        return 'end: "%02d:%02d"' % (total // 60, total % 60)
    shifted = re.sub(r'(end): "(\d\d):(\d\d)"', earlier, text, count=1)
    if shifted == text:
        raise RuntimeError('the mutation does not apply any more: the transfer policy window is not in the PCF configuration')
    return shifted


def first(items: List, default=None):
    return items[0] if items else default


def rate(value: Optional[str]) -> Optional[float]:
    """a bit rate such as '4 Mbps' in bit/s; None if it is not one"""
    import re
    number = re.match(r'^\s*([\d.]+)\s*([KMGT]?)bps\s*$', value or '', re.I)
    return None if not number else float(number.group(1)) * {'': 1, 'K': 1e3, 'M': 1e6, 'G': 1e9, 'T': 1e12}[number.group(2).upper()]
