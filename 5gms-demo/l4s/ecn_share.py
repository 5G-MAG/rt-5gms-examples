#!/usr/bin/env python3
"""Offline: from a capture of the N3 link (tcpdump -i any -w FILE udp port 2152, in the core namespace) print per second how many inner IPv4
packets carry ECT(0), ECT(1) and CE, and the CE share of the ECN-capable ones, split by the direction of the GTP-U packet (src or dst port is 2152 on both,
so the direction is given by --ue-prefix: an inner packet whose destination is in it is downlink). Also counts the congestion information packets
(G-PDU with the PDU Session Container and no T-PDU). Reads a file only.
usage: ecn_share.py FILE [--ue-prefix 10.45.]
"""
import collections, datetime, struct, sys


def gtpu_inner(p):
    """-> ('tpdu', inner_ip_bytes) | ('no-tpdu', None) | None, for the payload of a UDP datagram that should be GTP-U"""
    if len(p) < 8 or (p[0] >> 5) != 1 or p[1] != 0xFF:
        return None
    pos = 8
    if p[0] & 0x07:
        nxt = p[11]; pos = 12
        while nxt:
            if pos >= len(p) or p[pos] == 0:
                return None
            nxt = p[pos + p[pos] * 4 - 1]
            pos += p[pos] * 4
    return ("tpdu", p[pos:]) if pos < len(p) else ("no-tpdu", None)


def main(argv):
    if len(argv) < 2:
        print(__doc__); return 1
    prefix = "10.45."
    if "--ue-prefix" in argv:
        prefix = argv[argv.index("--ue-prefix") + 1]
    with open(argv[1], "rb") as fh:
        f = fh.read()
    magic = f[:4]
    end = "<" if magic in (b"\xd4\xc3\xb2\xa1", b"\x4d\x3c\xb2\xa1") else ">"
    nano = magic in (b"\x4d\x3c\xb2\xa1", b"\xa1\xb2\x3c\x4d")
    link = struct.unpack(end + "I", f[20:24])[0]
    off = {276: 20, 113: 16, 1: 14, 101: 0}.get(link)
    if off is None:
        raise SystemExit("link type %d not supported" % link)
    bins = collections.defaultdict(lambda: collections.Counter())
    p = 24
    while p + 16 <= len(f):
        s, us, cl, ol = struct.unpack(end + "IIII", f[p:p + 16]); p += 16
        d = f[p:p + cl]; p += cl
        ip = d[off:]
        if len(ip) < 28 or ip[0] >> 4 != 4 or ip[9] != 17:
            continue
        udp = ip[(ip[0] & 15) * 4:]
        if 2152 not in struct.unpack(">HH", udp[:4]):
            continue
        g = gtpu_inner(udp[8:])
        b = bins[s]
        if g is None:
            b["other"] += 1
        elif g[0] == "no-tpdu":
            b["congestion/control G-PDU"] += 1
        elif g[1] and g[1][0] >> 4 == 4:
            inner = g[1]
            dl = ".".join(str(x) for x in inner[16:20]).startswith(prefix)
            e = inner[1] & 3
            k = "dl" if dl else "ul"
            b[k + " pkts"] += 1
            b[k + " " + ("not-ECT", "ECT(1)", "ECT(0)", "CE")[e]] += 1
    tot = collections.Counter()
    for sec in sorted(bins):
        b = bins[sec]; tot.update(b)
        for k in ("dl", "ul"):
            capable = b[k + " ECT(1)"] + b[k + " ECT(0)"] + b[k + " CE"]
            if b[k + " pkts"]:
                print("%s %s pkts %5d  not-ECT %5d  ECT %5d  CE %5d  CE share of ECN-capable %5.1f%%" % (
                    datetime.datetime.fromtimestamp(sec).strftime("%H:%M:%S"), k, b[k + " pkts"], b[k + " not-ECT"], b[k + " ECT(1)"] + b[k + " ECT(0)"], b[k + " CE"],
                    100.0 * b[k + " CE"] / capable if capable else 0.0))
    for k in ("dl", "ul"):
        capable = tot[k + " ECT(1)"] + tot[k + " ECT(0)"] + tot[k + " CE"]
        print("TOTAL %s pkts %d, ECN-capable %d, CE %d, CE share %.2f%%" % (k, tot[k + " pkts"], capable, tot[k + " CE"], 100.0 * tot[k + " CE"] / capable if capable else 0.0))
    print("congestion/control G-PDUs (no T-PDU): %d" % tot["congestion/control G-PDU"])
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
