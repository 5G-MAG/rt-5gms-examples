#!/usr/bin/env python3
"""Bodies and checks for `rig.sh template-gbr` and `rig.sh bdt`. Standard library only; nothing here opens a connection.

  provision.py gbr <name> <max Mbit/s> <guaranteed Mbit/s> [qosReference]   body of the template, notes on stderr
  provision.py bdt <start s from now> <duration s> <Mbit/s> <MB>           body of the template (RIG_NOW: epoch seconds, for tests)
  provision.py name <name> | ids | asp | match <externalReference> | summary   check a name; read a JSON document on stdin

Line 1 of gbr and bdt is the body, line 2 a note. Exit status 2 and a message on stderr for a bad argument. See provision/README.md and provision/AF-GAPS.md.
"""
import json
import os
import re
import sys
import time
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation

BDT_REFERENCE = 'BDT-live'          # externalReference of the live window template
MAX_START = 86399                   # the Media AF creates the PCF policy of a window that starts within bdtLeadTime, default 86400 s (bdt-schedule.c:266)
MAX_DURATION_MIN = 1339             # TS 26.510 table 8.7.3.2-1, bdt-schedule.c:175
NAME = re.compile(r'^[A-Za-z0-9][A-Za-z0-9._-]{0,39}$')
QOS_REF = re.compile(r'^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$')
SAFE_ID = re.compile(r'^[A-Za-z0-9._-]{1,128}$')


class Refusal(ValueError):
    pass


def number(text, what, places, top):
    """A plain positive decimal, no sign, no exponent, no unit; returned as a Decimal."""
    if not isinstance(text, str) or not re.fullmatch(r'\d{1,9}(\.\d{1,%d})?' % places, text):
        raise Refusal('%s must be a plain positive number (digits, optional decimals), got %r' % (what, text))
    value = Decimal(text)
    if value <= 0 or value > top:
        raise Refusal('%s must be above 0 and at most %s, got %s' % (what, top, text))
    return value


def plain(value):
    return format(value.normalize(), 'f')


def whole(text, what, low, high):
    if not isinstance(text, str) or not re.fullmatch(r'\d{1,9}', text):
        raise Refusal('%s must be a whole number of seconds, got %r' % (what, text))
    value = int(text)
    if value < low or value > high:
        raise Refusal('%s must be from %d to %d, got %d' % (what, low, high, value))
    return value


def gbr_body(name, maximum, guaranteed, qos_reference=None):
    """The Policy Template for a flow that is to be guaranteed.

    A Policy Template has no property for a guaranteed bit rate (TS 26.510 tables 7.3.3.3-1 and 7.3.3.4-1). It carries the ceiling
    (maximumAuthorisedBitRate, which also bounds the client's minimumRequestedBitRate) and, optionally, the qosReference of a QoS policy of the PCF.
    The guaranteed rate is the client's minimumRequestedBitRate; it is checked here against the ceiling, not written into the body.
    """
    if not isinstance(name, str) or not NAME.match(name):
        raise Refusal('name must be 1 to 40 characters of letters, digits, dot, underscore, hyphen, starting with a letter or digit, got %r' % (name,))
    top = number(maximum, 'max Mbit/s', 3, Decimal(100000))
    low = number(guaranteed, 'guaranteed Mbit/s', 3, Decimal(100000))
    if low > top:
        raise Refusal('guaranteed %s Mbit/s is above max %s Mbit/s: the AF refuses a minimum above the template ceiling (pcf-mapping.c:248)' % (plain(low), plain(top)))
    if qos_reference is not None and not QOS_REF.match(qos_reference):
        raise Refusal('qosReference must be 1 to 64 characters of letters, digits, dot, underscore, hyphen, got %r' % (qos_reference,))
    component = {'componentReference': 'HD'}
    if qos_reference is not None:
        component['qosReference'] = qos_reference
    down, up = spelling()
    component[down] = {'maximumAuthorisedBitRate': '%s Mbps' % plain(top)}
    component[up] = {'maximumAuthorisedBitRate': '1 Mbps'}
    return {'externalReference': name, 'qoSSpecifications': [component]}, plain(low)


def spelling():
    """The PolicyConstraints property names: text (TS 26.510 table 7.3.3.4-1) or yaml (the Forge yaml and the AF before 57cd4dc), from DLQ and ULQ of rig.sh"""
    return os.environ.get('DLQ') or 'downlinkQoSSpecification', os.environ.get('ULQ') or 'uplinkQoSSpecification'


def bdt_body(start, duration, mbps, megabytes, now=None):
    """The Policy Template of one Background Data Transfer window, absolute times in UTC computed from `now`.

    Shapes follow the text of TS 26.510 and the Media AF, not the yaml (register R-016, R-017, R-018): windows is an array, the limit is
    aggregateDownlinkBitRateLimit. Only bdtSpecification is sent (R-021: bdtPolicyId and bdtSpecification are exclusive in the text).
    startTime is a time of day, so startDate and endDate pin the window to one day. duration is DurationMin: minutes.
    """
    offset = whole(start, 'start (s from now)', 0, MAX_START)
    seconds = whole(duration, 'duration (s)', 1, MAX_DURATION_MIN * 60)
    if seconds % 60:
        raise Refusal('duration must be a whole number of minutes (60, 120, ...): the window duration of the Policy Template is DurationMin, minutes '
                      '(TS 26.510 table 8.7.3.2-1, bdt-schedule.c:306), got %d s' % seconds)
    rate = number(mbps, 'Mbit/s', 3, Decimal(100000))
    volume = number(megabytes, 'MB', 6, Decimal(1000000)) * 1000000
    if volume != volume.to_integral_value():
        raise Refusal('MB must give a whole number of bytes (1 MB is 1000000 bytes), got %s' % megabytes)
    when = datetime.fromtimestamp((time.time() if now is None else now) + offset, timezone.utc)
    window = {
        'startTime': when.strftime('%H:%M:%SZ'),
        'duration': seconds // 60,
        'numberOfUes': 1,
        'estimatedDataVolumePerUe': {'totalVolume': int(volume)},
        'aggregateDownlinkBitRateLimit': '%s Mbps' % plain(rate),
    }
    day = when.strftime('%Y-%m-%d')
    return {'externalReference': BDT_REFERENCE, 'bdtSpecification': {'startDate': day, 'endDate': day, 'windows': [window]}}


def dump(body):
    return json.dumps(body, separators=(',', ':'))


def read_stdin():
    try:
        value = json.loads(sys.stdin.read())
    except ValueError:
        return {}
    return value if isinstance(value, dict) else {}


def main(argv):
    command, args = (argv[1], argv[2:]) if len(argv) > 1 else ('', [])
    try:
        if command == 'gbr' and len(args) in (3, 4):
            body, guaranteed = gbr_body(*args)
            print(dump(body))
            print('note: the template carries the ceiling only; the guaranteed rate is the client target of %s Mbit/s '
                  '(minimumRequestedBitRate), for example TARGET_DL="%s Mbps" ./rig.sh play %s' % (guaranteed, guaranteed, args[0]))
        elif command == 'bdt' and len(args) == 4:
            now = os.environ.get('RIG_NOW')
            body = bdt_body(*args, now=float(now) if now else None)
            spec = body['bdtSpecification']
            window = spec['windows'][0]
            print(dump(body))
            print('note: window %s %s for %d min, aggregate limit %s, %d bytes per UE' % (
                spec['startDate'], window['startTime'], window['duration'], window['aggregateDownlinkBitRateLimit'],
                window['estimatedDataVolumePerUe']['totalVolume']))
        elif command == 'name' and len(args) == 1:
            if not NAME.match(args[0]):
                raise Refusal('name must be 1 to 40 characters of letters, digits, dot, underscore, hyphen, starting with a letter or digit, got %r' % args[0])
        elif command == 'ids':
            ids = read_stdin().get('policyTemplateIds')
            for item in ids if isinstance(ids, list) else []:
                if isinstance(item, str) and SAFE_ID.match(item):
                    print(item)
        elif command == 'asp':
            asp = read_stdin().get('aspId')
            print(asp if isinstance(asp, str) else '')
        elif command == 'match' and len(args) == 1:
            return 0 if read_stdin().get('externalReference') == args[0] else 1
        elif command == 'summary':
            doc = read_stdin()
            reason = doc.get('stateReason') if isinstance(doc.get('stateReason'), dict) else {}
            print('id=%s state=%s%s' % (doc.get('policyTemplateId', '?'), doc.get('state', '?'),
                                         ' reason=%s' % reason.get('detail') if reason.get('detail') and doc.get('state') == 'INVALID' else ''))
        else:
            print('usage: provision.py gbr|bdt|name|ids|asp|match|summary (see the header of the file)', file=sys.stderr)
            return 2
    except Refusal as err:
        print('refused: %s' % err, file=sys.stderr)
        return 2
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
