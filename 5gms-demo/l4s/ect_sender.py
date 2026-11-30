#!/usr/bin/env python3
"""UDP sender with an ECN-capable IP header (ECT(1) by default), to give the UPF something to mark for the D8 demo. Sends only to --target and only with
--i-know-this-touches-the-rig. Rate in Mbit/s, duration in seconds. --dry-run prints what it would do. --selftest sends to 127.0.0.1 and reads the ECN bits back.
The receiver (the phone) needs no listener: unmatched UDP is dropped (an ICMP port unreachable may come back; harmless).

--proto tcp (added after the first rig run, 2026-11-19): the PCC rule of the Dynamic Policy has the SDF filter "permit out tcp from <AS address> to <UE>", so
UDP never reaches the PDR and QER of the L4S flow and is never marked. With --proto tcp the sender writes bare ACK segments (raw socket, needs root: run it
as the runbook does, under sudo ip netns exec core) from --src (the filter's source address, 10.45.0.1) with the same ToS ECN bits. The phone answers each
with a small RST (uplink, harmless); the segments carry no real connection.
"""
import argparse, socket, struct, sys, time


def make_socket(ecn):
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.setsockopt(socket.IPPROTO_IP, socket.IP_TOS, ecn & 3)     # the two low bits of the ToS octet are the ECN field: 1 = ECT(1), 2 = ECT(0)
    return s


def csum(b):
    if len(b) % 2: b += b"\0"
    t = sum(struct.unpack("!%dH" % (len(b) // 2), b))
    while t >> 16: t = (t & 0xFFFF) + (t >> 16)
    return ~t & 0xFFFF


def tcp_segment(src, dst, sport, dport, seq, payload):
    """A bare ACK segment with a valid checksum (the IP header is added by the kernel on a raw socket)."""
    hdr = struct.pack("!HHIIBBHHH", sport, dport, seq & 0xFFFFFFFF, 1, 5 << 4, 0x10, 65535, 0, 0)
    pseudo = socket.inet_aton(src) + socket.inet_aton(dst) + struct.pack("!BBH", 0, 6, len(hdr) + len(payload))
    c = csum(pseudo + hdr + payload)
    return hdr[:16] + struct.pack("!H", c) + hdr[18:] + payload


def make_raw_socket(ecn, src):
    s = socket.socket(socket.AF_INET, socket.SOCK_RAW, socket.IPPROTO_TCP)
    s.setsockopt(socket.IPPROTO_IP, socket.IP_TOS, ecn & 3)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4096)    # nobody reads it: the phone's RSTs come back to this raw socket too
    s.bind((src, 0))
    return s


def selftest():
    rx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    rx.bind(("127.0.0.1", 0)); rx.settimeout(2)
    rx.setsockopt(socket.IPPROTO_IP, socket.IP_RECVTOS, 1)
    for ecn in (1, 2):
        tx = make_socket(ecn)
        tx.sendto(b"x" * 100, rx.getsockname())
        data, anc, fl, addr = rx.recvmsg(2048, 64)
        tos = [struct.unpack("B", d[:1])[0] for lvl, typ, d in anc if lvl == socket.IPPROTO_IP and typ == socket.IP_TOS]
        assert tos and tos[0] & 3 == ecn, (ecn, tos)
        tx.close()
    print("selftest ok: ECT(1) and ECT(0) read back on loopback")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--target", metavar="HOST:PORT"); ap.add_argument("--rate", type=float, default=2.0, help="Mbit/s")
    ap.add_argument("--seconds", type=float, default=20); ap.add_argument("--ecn", type=int, choices=(1, 2), default=1, help="1 = ECT(1) (L4S), 2 = ECT(0)")
    ap.add_argument("--proto", choices=("udp", "tcp"), default="udp", help="tcp: bare ACK segments for an SDF filter on TCP (raw socket, root)")
    ap.add_argument("--src", default="10.45.0.1", help="--proto tcp: source address (the one of the SDF filter)")
    ap.add_argument("--size", type=int, default=1200); ap.add_argument("--dry-run", action="store_true"); ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--i-know-this-touches-the-rig", action="store_true")
    a = ap.parse_args(argv)
    if a.selftest:
        selftest(); return 0
    if not a.target:
        print("no --target: nothing sent"); return 0
    host, _, port = a.target.rpartition(":")
    what = "UDP datagrams" if a.proto == "udp" else "TCP ACK segments from %s (raw socket)" % a.src
    print("would send %.2f Mbit/s of %d octet %s with ECN %s to %s for %.0f s" % (a.rate, a.size, what, ("ECT(1)", "ECT(0)")[a.ecn - 1], a.target, a.seconds))
    if a.dry_run: return 0
    if not a.i_know_this_touches_the_rig:
        print("refusing to send: --target needs --i-know-this-touches-the-rig", file=sys.stderr); return 2
    s = make_socket(a.ecn) if a.proto == "udp" else make_raw_socket(a.ecn, a.src)
    gap = a.size * 8 / (a.rate * 1e6)
    t0 = nxt = time.monotonic(); n = 0
    while time.monotonic() - t0 < a.seconds:
        if a.proto == "udp": s.sendto(bytes(a.size), (host, int(port)))
        else: s.sendto(tcp_segment(a.src, host, 40000, int(port), n * a.size, bytes(a.size)), (host, 0))
        n += 1
        nxt += gap
        d = nxt - time.monotonic()
        if d > 0: time.sleep(d)
    print("sent %d %s" % (n, "datagrams" if a.proto == "udp" else "segments"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
