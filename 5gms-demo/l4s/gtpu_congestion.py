#!/usr/bin/env python3
"""Build (and only when told to, send) a GTP-U G-PDU that carries the congestion information of the NG-RAN to the UPF.

The packet is what a gNB sends on N3 (TS 29.281 clause 5.2.2.7, TS 38.415 clause 5.5.2.2): a G-PDU without T-PDU, extension header 0x85 (PDU Session
Container) with an UL PDU SESSION INFORMATION frame (PDU type 1), the New IE flag set, and the UL and/or DL Congestion Information (2 octets each,
hundredths of a percent, 0..10000). The open5gs UPF (src/upf/gtp-path.c, l4s.c) takes the value for the QFI of the frame and ECN-marks that share of the
ECN-capable downlink (DL value) or uplink (UL value) packets of the QoS flow, if its QER carries the ECN marking for L4S indication.

  --dry-run           print and decode the bytes, send nothing (the default when there is no --target)
  --selftest          build, parse and compare, no network
  --target H[:P]  --i-know-this-touches-the-rig   send to H:P (default port 2152), the N3 address of the UPF
Needs the UPF side TEID of the session (the Local F-TEID of the UPF in the PFCP Session Establishment Response; pfcp_probe.py reads it).
"""
import argparse, socket, struct, sys, time

GTPU_PORT = 2152
EXT_PDU_SESSION_CONTAINER = 0x85
PDU_TYPE_UL = 1


def pct_to_hundredths(p):
    v = int(round(float(p) * 100))
    if not 0 <= v <= 10000:
        raise ValueError("a percentage is 0..100 (hundredths 0..10000)")
    return v


def build(teid, qfi, ul=None, dl=None, seq=None):
    """The datagram payload. ul, dl: hundredths of a percent (0..10000) or None (field absent). At least one of them."""
    if ul is None and dl is None:
        raise ValueError("give --ul and/or --dl")
    for v in (ul, dl):
        if v is not None and not 0 <= v <= 10000:
            raise ValueError("congestion value 0..10000")
    if not 0 <= qfi <= 63:
        raise ValueError("QFI 0..63")
    if not 0 <= teid < 2 ** 32:
        raise ValueError("TEID is 32 bits")
    flags = (0x02 if ul is not None else 0) | (0x04 if dl is not None else 0)   # New IE Flags octet: bit 1 UL, bit 2 DL congestion information
    frame = bytes([PDU_TYPE_UL << 4, 0x40 | qfi, flags])                         # octet 1: PDU type 1, QMP 0, delays 0, SNP 0; octet 2: N3/N9 0, New IE flag 1, QFI
    if ul is not None:
        frame += struct.pack(">H", ul)
    if dl is not None:
        frame += struct.pack(">H", dl)
    # extension header: length octet (units of 4 octets, counting itself and the next-extension-type octet), frame, padding, next extension type (0)
    total = 1 + len(frame) + 1
    pad = (-total) % 4
    ext = bytes([(total + pad) // 4]) + frame + bytes(pad) + b"\x00"
    # mandatory header (8) + the sequence number, N-PDU number and next extension header type octets (4) + the extension header
    body = struct.pack(">HBB", 0 if seq is None else seq, 0, EXT_PDU_SESSION_CONTAINER) + ext
    flags0 = 0x30 | 0x04 | (0x02 if seq is not None else 0)                     # version 1, PT 1, E; S when a sequence number is given
    return struct.pack(">BBHI", flags0, 0xFF, len(body), teid) + body


def parse(data):
    """Independent parser written from TS 29.281 clause 5.1 and TS 38.415 figure 5.5.2.2-1, not from the open5gs code. Returns a dict."""
    if len(data) < 8:
        raise ValueError("short")
    f, mtype, length, teid = struct.unpack(">BBHI", data[:8])
    out = {"version": f >> 5, "pt": (f >> 4) & 1, "e": (f >> 2) & 1, "s": (f >> 1) & 1, "pn": f & 1, "type": mtype, "teid": teid, "length": length,
           "ul": None, "dl": None, "qfi": None, "pdu_type": None, "tpdu": b""}
    if length != len(data) - 8:
        raise ValueError("length field %d, datagram has %d after the mandatory header" % (length, len(data) - 8))
    pos = 8
    if f & 0x07:
        seq, npdu, nxt = struct.unpack(">HBB", data[pos:pos + 4]); pos += 4
        out["seq"] = seq
        while nxt:
            elen = data[pos] * 4
            if elen == 0 or pos + elen > len(data):
                raise ValueError("bad extension header length")
            content, nxt_new = data[pos + 1:pos + elen - 1], data[pos + elen - 1]
            if nxt == EXT_PDU_SESSION_CONTAINER:
                c = content
                out["pdu_type"] = c[0] >> 4
                out["qmp"] = bool(c[0] & 0x08)
                out["qfi"] = c[1] & 0x3F
                if out["pdu_type"] == PDU_TYPE_UL:
                    p = 2
                    if c[0] & 0x08: p += 24                      # QMP: three time stamps
                    if c[0] & 0x04: p += 4                       # DL delay result
                    if c[0] & 0x02: p += 4                       # UL delay result
                    if c[0] & 0x01: p += 3                       # UL QFI sequence number
                    if c[1] & 0x80: p += 4                       # N3/N9 delay result
                    if c[1] & 0x40:
                        flags = c[p]; p += 1
                        if flags & 0x01: p += 1                  # D1 UL PDCP delay result
                        if flags & 0x02: out["ul"] = struct.unpack(">H", c[p:p + 2])[0]; p += 2
                        if flags & 0x04: out["dl"] = struct.unpack(">H", c[p:p + 2])[0]; p += 2
            pos += elen
            nxt = nxt_new
    out["tpdu"] = data[pos:]
    return out


def describe(data):
    d = parse(data)
    ul = "-" if d["ul"] is None else "%.2f%%" % (d["ul"] / 100)
    dl = "-" if d["dl"] is None else "%.2f%%" % (d["dl"] / 100)
    return "%d octets: %s\nGTP-U v%d type 0x%02x TEID 0x%08x  PDU Session Container: PDU type %s QFI %s  UL congestion %s  DL congestion %s  T-PDU %d octets" % (
        len(data), data.hex(), d["version"], d["type"], d["teid"], d["pdu_type"], d["qfi"], ul, dl, len(d["tpdu"]))


def selftest():
    n = 0
    for teid in (0, 1, 0x10e2, 0xFFFFFFFF):
        for qfi in (1, 2, 63):
            for ul, dl in ((None, 0), (None, 2500), (None, 10000), (0, None), (1, None), (2500, 10000), (0, 0), (9574, 42)):
                for seq in (None, 7):
                    b = build(teid, qfi, ul, dl, seq)
                    assert len(b) % 4 == 0, "datagram is a whole number of 4 octets"
                    d = parse(b)
                    assert (d["teid"], d["qfi"], d["ul"], d["dl"], d["pdu_type"], d["type"], d["tpdu"]) == (teid, qfi, ul, dl, 1, 0xFF, b""), (teid, qfi, ul, dl)
                    n += 1
    for bad in ((1, 64, None, 1), (1, 1, 10001, None), (1, 1, None, None), (2 ** 32, 1, None, 1)):
        try:
            build(*bad)
        except ValueError:
            continue
        raise AssertionError("accepted %r" % (bad,))
    assert pct_to_hundredths("95.74") == 9574 and pct_to_hundredths(100) == 10000 and pct_to_hundredths(0) == 0
    print("selftest ok: %d packets built and parsed" % n)


def parse_target(s):
    host, sep, port = s.rpartition(":")
    if not sep:
        return s, GTPU_PORT
    return host, int(port)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--teid", type=lambda x: int(x, 0), help="TEID of the UPF for the PDU session (decimal or 0x..)")
    ap.add_argument("--qfi", type=int, help="QoS flow identifier")
    ap.add_argument("--dl", type=float, metavar="PERCENT", help="DL congestion information: percent of DL packets to ECN-mark (0..100, two decimals)")
    ap.add_argument("--ul", type=float, metavar="PERCENT", help="UL congestion information (0..100)")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--target", metavar="HOST[:PORT]", help="where to send (no default); port 2152 if omitted")
    ap.add_argument("--bind", metavar="ADDR", help="source address (a UDP socket bound to it, port from --bind-port)")
    ap.add_argument("--bind-port", type=int, default=0)
    ap.add_argument("--repeat-for", type=float, default=0, metavar="SECONDS", help="send again every --interval for this long (the UPF keeps the last value, so one packet is enough)")
    ap.add_argument("--interval", type=float, default=1.0)
    ap.add_argument("--i-know-this-touches-the-rig", action="store_true")
    a = ap.parse_args(argv)

    if a.selftest:
        selftest()
        return 0
    if a.teid is None or a.qfi is None:
        ap.error("--teid and --qfi are needed")
    ul = None if a.ul is None else pct_to_hundredths(a.ul)
    dl = None if a.dl is None else pct_to_hundredths(a.dl)
    data = build(a.teid, a.qfi, ul, dl)
    print(describe(data))
    if a.dry_run or not a.target:
        print("dry run: nothing sent" if a.dry_run else "no --target: nothing sent")
        return 0
    if not a.i_know_this_touches_the_rig:
        print("refusing to send: --target needs --i-know-this-touches-the-rig", file=sys.stderr)
        return 2
    host, port = parse_target(a.target)
    sk = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    if a.bind or a.bind_port:
        sk.bind((a.bind or "", a.bind_port))
    end = time.monotonic() + a.repeat_for
    sent = 0
    while True:
        sk.sendto(data, (host, port))
        sent += 1
        if time.monotonic() + a.interval > end:
            break
        time.sleep(a.interval)
    print("sent %d datagram(s) to %s:%d" % (sent, host, port))
    return 0


if __name__ == "__main__":
    sys.exit(main())
