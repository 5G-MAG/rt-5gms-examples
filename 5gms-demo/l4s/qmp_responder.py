#!/usr/bin/env python3
"""Stand-in for the answer of an NG-RAN node to the QoS monitoring packet of the UPF (TS 38.415 clause 5.5.2, TS 29.281 clause 5.2.2.7).

The UPF sends a DL PDU SESSION INFORMATION frame with the QMP field set and its sending time stamp (t1) to the gNB. A gNB that supports packet delay
monitoring answers with an UL PDU SESSION INFORMATION frame: the repeated DL sending time stamp (t1), the DL receiving time stamp (t2), the UL sending time
stamp (t3) and, optionally, its own DL and UL delay results. OCUDU unpacks the frame but sends no answer, so without this stand-in the UPF reports a
measurement failure every period.

Run it inside the core namespace as root (sudo -n ip netns exec core python3 -I qmp_responder.py ...). It reads the packets of --iface (AF_PACKET), and for
every such probe it sends the answer from --gnb to --upf, port 2152, to the TEID of the UPF for the PDU session. The delay results of the gNB (--dl-ms,
--ul-ms) are simulated values; the time stamps are real (this host's clock), so the transport part of the delay is real.
  --selftest   build and parse an answer, no network
Sends only to --upf and only with --i-know-this-touches-the-rig.
"""
import argparse, socket, struct, sys, time

NTP_EPOCH = 2208988800


def ntp64(t=None):
    t = time.time() if t is None else t
    sec = int(t) + NTP_EPOCH
    return (sec << 32) | int((t - int(t)) * (1 << 32))


def frame_ul(qfi, t1, t2, t3, dl_ms, ul_ms):
    """UL PDU SESSION INFORMATION frame (TS 38.415 figure 5.5.2.2-1): octet 1 type 1, QMP, DL delay indication, UL delay indication; octet 2 QFI."""
    return bytes([(1 << 4) | 0x08 | (0x04 if dl_ms is not None else 0) | (0x02 if ul_ms is not None else 0), qfi & 0x3F]) + struct.pack(">QQQ", t1, t2, t3) \
        + (struct.pack(">I", dl_ms) if dl_ms is not None else b"") + (struct.pack(">I", ul_ms) if ul_ms is not None else b"")


def gtpu(teid, frame):
    total = 1 + len(frame) + 1
    pad = (-total) % 4
    ext = bytes([(total + pad) // 4]) + frame + bytes(pad) + b"\x00"
    body = struct.pack(">HBB", 0, 0, 0x85) + ext
    return struct.pack(">BBHI", 0x34, 0xFF, len(body), teid) + body


def parse_probe(g):
    """-> (qfi, t1) when g is a GTP-U G-PDU with a DL PDU SESSION INFORMATION frame that has QMP set, else None."""
    if len(g) < 12 or g[1] != 0xFF or not g[0] & 0x04:
        return None
    pos, nxt = 12, g[11]
    while nxt and pos < len(g):
        ln = g[pos] * 4
        if nxt == 0x85 and ln >= 4:
            f = g[pos + 1:pos + ln - 1]
            if f[0] >> 4 == 0 and f[0] & 0x08 and len(f) >= 10:
                at = 2 + (1 if f[1] & 0x80 else 0)
                return f[1] & 0x3F, struct.unpack(">Q", f[at:at + 8])[0]
        nxt = g[pos + ln - 1]
        pos += ln
    return None


def selftest():
    t1 = ntp64(); t2 = ntp64(time.time() + 0.001); t3 = ntp64(time.time() + 0.002)
    pkt = gtpu(0x1234, frame_ul(3, t1, t2, t3, 4, 6))
    assert pkt[1] == 0xFF and pkt[0] == 0x34 and struct.unpack(">I", pkt[4:8])[0] == 0x1234
    f = pkt[12 + 1:]
    assert f[0] == 0x1E and f[1] == 3 and struct.unpack(">QQQ", f[2:26]) == (t1, t2, t3) and struct.unpack(">II", f[26:34]) == (4, 6)
    probe = struct.pack(">BBHI", 0x34, 0xFF, 0, 0x99) + struct.pack(">HBB", 0, 0, 0x85) + bytes([3, 0x08, 0x05]) + struct.pack(">Q", t1) + bytes([0, 0, 0]) + b"\x00"
    assert parse_probe(probe) == (5, t1), parse_probe(probe)
    print("selftest ok")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--iface", default="veth-core"); ap.add_argument("--upf", default="10.200.0.2"); ap.add_argument("--gnb", default="10.200.0.1")
    ap.add_argument("--teid", type=lambda x: int(x, 0), help="TEID of the UPF for the PDU session (Local F-TEID, pfcp_probe.py)")
    ap.add_argument("--dl-ms", type=int, default=4, help="simulated DL delay result of the gNB in ms"); ap.add_argument("--ul-ms", type=int, default=6, help="simulated UL delay result in ms")
    ap.add_argument("--seconds", type=float, default=60); ap.add_argument("--selftest", action="store_true"); ap.add_argument("--i-know-this-touches-the-rig", action="store_true")
    a = ap.parse_args(argv)
    if a.selftest: return selftest()
    if a.teid is None or not a.i_know_this_touches_the_rig:
        print("needs --teid and --i-know-this-touches-the-rig", file=sys.stderr); return 2
    rx = socket.socket(socket.AF_PACKET, socket.SOCK_RAW, socket.htons(0x0003)); rx.bind((a.iface, 0)); rx.settimeout(0.5)   # ETH_P_ALL: a socket bound to IP only does not see outgoing frames
    tx = socket.socket(socket.AF_INET, socket.SOCK_RAW, socket.IPPROTO_RAW)
    upf, gnb = socket.inet_aton(a.upf), socket.inet_aton(a.gnb)
    end = time.time() + a.seconds; seen = answered = packets = gtp = 0
    while time.time() < end:
        try: p = rx.recv(4096)
        except socket.timeout: continue
        t2 = ntp64(); packets += 1
        if len(p) < 42 or p[12:14] != b"\x08\x00" or p[23] != 17 or p[26:30] != upf or p[30:34] != gnb or struct.unpack(">H", p[36:38])[0] != 2152: continue
        gtp += 1
        probe = parse_probe(p[42:])
        if not probe: continue
        seen += 1
        qfi, t1 = probe
        payload = gtpu(a.teid, frame_ul(qfi, t1, t2, ntp64(), a.dl_ms, a.ul_ms))
        udp = struct.pack(">HHHH", 2152, 2152, 8 + len(payload), 0) + payload
        ip = struct.pack(">BBHHHBBH4s4s", 0x45, 0, 20 + len(udp), 0, 0, 64, 17, 0, gnb, upf) + udp
        # IP header checksum
        s = sum(struct.unpack(">10H", ip[:20])); s = (s & 0xFFFF) + (s >> 16); s = (s & 0xFFFF) + (s >> 16)
        ip = ip[:10] + struct.pack(">H", ~s & 0xFFFF) + ip[12:]
        tx.sendto(ip, (a.upf, 0)); answered += 1
        print("probe QFI %d t1 %.3f answered (simulated gNB delay %d ms down, %d ms up)" % (qfi, (t1 >> 32) - NTP_EPOCH + (t1 & 0xFFFFFFFF) / 2 ** 32, a.dl_ms, a.ul_ms), flush=True)
    print("packets read %d, GTP-U from the UPF to the gNB %d, probes seen %d, answered %d" % (packets, gtp, seen, answered))
    return 0


if __name__ == "__main__":
    sys.exit(main())
