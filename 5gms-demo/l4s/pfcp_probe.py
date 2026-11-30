#!/usr/bin/env python3
"""Read a PFCP capture (tcpdump -i any -w FILE udp port 8805, as `rig.sh pfcp` makes it) offline and print what the stub tools need:

  - the UPF side TEID (Local F-TEID of each Created PDR in the Session Establishment/Modification Response) = the TEID for gtpu_congestion.py
  - each QER: id, QFI, gate, MBR, GBR and QER Indications (EML4S = ECN marking for L4S, TS 29.244 clause 8.2.216, IE type 319)
Read only; opens a file, never a socket. Complements pfcp-qer.py of the demo folder (which does not show the F-TEID or the QER Indications).
"""
import datetime, struct, sys

MT = {50: "SessionEstablishmentRequest", 51: "SessionEstablishmentResponse", 52: "SessionModificationRequest", 53: "SessionModificationResponse"}
NAMES = {7: "CreateQER", 14: "UpdateQER"}
IND_BITS = ((0x01, "IQFISN"), (0x02, "EDBMI"), (0x04, "EML4S"), (0x08, "PDUSM"), (0x10, "DBSMI"), (0x20, "TNBMI"))


def ies(b):
    i = 0
    while i + 4 <= len(b):
        t, l = struct.unpack(">HH", b[i:i + 4])
        yield t, b[i + 4:i + 4 + l]
        i += 4 + l


def rate(v):
    return int.from_bytes(v[0:5], "big"), int.from_bytes(v[5:10], "big")


def parse_qer(kind, b):
    d = {"kind": kind}
    for t, v in ies(b):
        if t == 109: d["id"] = int.from_bytes(v[:4], "big")
        elif t == 124: d["qfi"] = v[0] & 0x3F
        elif t == 25: d["gate"] = ("open" if (v[0] >> 2) & 3 == 0 else "closed", "open" if v[0] & 3 == 0 else "closed")   # UL, DL
        elif t == 26: d["mbr_kbps"] = rate(v)
        elif t == 27: d["gbr_kbps"] = rate(v)
        elif t == 319: d["indications"] = [n for bit, n in IND_BITS if v[0] & bit]
    return d


def parse_created_pdr(b):
    d = {}
    for t, v in ies(b):
        if t == 56: d["pdr"] = int.from_bytes(v[:2], "big")
        elif t == 21:
            fl = v[0]
            if not fl & 0x04:                                   # no CHOOSE: TEID and address follow
                d["teid"] = int.from_bytes(v[1:5], "big")
                p = 5
                if fl & 0x01: d["ipv4"] = ".".join(str(x) for x in v[p:p + 4]); p += 4
                if fl & 0x02: d["ipv6"] = v[p:p + 16].hex()
    return d


def messages(path):
    with open(path, "rb") as fh:
        f = fh.read()
    magic = f[:4]
    end = "<" if magic in (b"\xd4\xc3\xb2\xa1", b"\x4d\x3c\xb2\xa1") else ">"
    nano = magic in (b"\x4d\x3c\xb2\xa1", b"\xa1\xb2\x3c\x4d")
    link = struct.unpack(end + "I", f[20:24])[0]
    p = 24
    while p + 16 <= len(f):
        s, us, cl, ol = struct.unpack(end + "IIII", f[p:p + 16]); p += 16
        d = f[p:p + cl]; p += cl
        off = {276: 20, 113: 16, 1: 14, 101: 0}.get(link)
        if off is None:
            raise SystemExit("link type %d not supported" % link)
        ip = d[off:]
        if not ip or ip[0] >> 4 != 4 or ip[9] != 17:
            continue
        ihl = (ip[0] & 15) * 4
        udp = ip[ihl:]
        pf = udp[8:]
        if len(pf) < 8:
            continue
        flags, mt = pf[0], pf[1]
        if mt not in MT:
            continue
        has_seid = bool(flags & 1)
        seid = int.from_bytes(pf[4:12], "big") if has_seid else None
        body = pf[16 if has_seid else 8:]
        ts = datetime.datetime.fromtimestamp(s + (us / 1e9 if nano else us / 1e6)).strftime("%H:%M:%S.%f")[:-3]
        yield ts, mt, seid, body


def analyse(path):
    """-> list of (ts, message name, seid, [qers], [created pdrs], cp_fseid)"""
    out = []
    for ts, mt, seid, body in messages(path):
        qers, pdrs, fseid = [], [], None
        for t, v in ies(body):
            if t in NAMES: qers.append(parse_qer(NAMES[t], v))
            elif t == 8: pdrs.append(parse_created_pdr(v))
            elif t == 57 and fseid is None: fseid = int.from_bytes(v[1:9], "big")
        if qers or pdrs:
            out.append((ts, MT[mt], seid, qers, pdrs, fseid))
    return out


def main(argv):
    if len(argv) != 2:
        print(__doc__)
        return 1
    for ts, name, seid, qers, pdrs, fseid in analyse(argv[1]):
        print("%s %s%s" % (ts, name, "" if seid is None else " seid=0x%x" % seid))
        for q in qers:
            ind = q.get("indications")
            print("    %-9s id=%s qfi=%s gate(ul,dl)=%s MBR kbps(ul,dl)=%s GBR kbps(ul,dl)=%s indications=%s" % (
                q["kind"], q.get("id"), q.get("qfi"), q.get("gate"), q.get("mbr_kbps"), q.get("gbr_kbps"), ind if ind is not None else "-"))
        for d in pdrs:
            if "teid" in d:
                print("    Created PDR %s: UPF Local F-TEID 0x%08x (%d) addr %s" % (d.get("pdr"), d["teid"], d["teid"], d.get("ipv4") or d.get("ipv6")))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
