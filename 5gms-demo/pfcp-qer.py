#!/usr/bin/env python3
# prints the QERs (id, gate, MBR, GBR, QFI, averaging window) of the PFCP session messages in a pcap taken with tcpdump -i any (SLL2) on udp port 8805
import struct, sys, datetime
G = {1:'CreatePDR',2:'PDI',3:'CreateFAR',6:'CreateURR',7:'CreateQER',9:'UpdatePDR',10:'UpdateFAR',13:'UpdateURR',14:'UpdateQER',15:'RemovePDR'}
MT = {50:'SessionEstablishmentReq',51:'SessionEstablishmentRsp',52:'SessionModificationReq',53:'SessionModificationRsp',54:'SessionDeletionReq'}
def ies(b):
    i = 0
    while i + 4 <= len(b):
        t, l = struct.unpack('>HH', b[i:i+4]); yield t, b[i+4:i+4+l]; i += 4 + l
def br(v): return (int.from_bytes(v[0:5],'big'), int.from_bytes(v[5:10],'big'))
def qer(b, kind):
    d = {}
    for t, v in ies(b):
        if t == 109: d['id'] = int.from_bytes(v[:4],'big')
        elif t == 25: d['gate(ul,dl)'] = ((v[0]>>2)&3, v[0]&3)
        elif t == 26: d['MBR kbps(ul,dl)'] = br(v)
        elif t == 27: d['GBR kbps(ul,dl)'] = br(v)
        elif t == 124: d['qfi'] = v[0] & 0x3f
        elif t == 157: d['avgwin ms'] = int.from_bytes(v[:4],'big')
        elif t == 28: d['corr'] = int.from_bytes(v[:4],'big')
    return kind, d
def pdr(b, kind):
    d = {'sdf': []}
    for t, v in ies(b):
        if t == 56: d['pdr'] = int.from_bytes(v[:2],'big')
        elif t == 29: d['prec'] = int.from_bytes(v[:4],'big')
        elif t == 109: d['qer'] = int.from_bytes(v[:4],'big')
        elif t == 2:
            for t2, v2 in ies(v):
                if t2 == 23:
                    fl = v2[0]; i = 2
                    if fl & 1:
                        n = int.from_bytes(v2[i:i+2],'big'); d['sdf'].append(v2[i+2:i+2+n].decode(errors='replace'))
                elif t2 == 20: d['src_if'] = v2[0] & 15
    return kind, d
def walk(b):
    for t, v in ies(b):
        if t in (7, 14): yield qer(v, G[t])
        elif t in (1, 9): yield pdr(v, G[t])
def main(path):
    f = open(path,'rb').read(); magic = f[:4]; end = '<' if magic in (b'\xd4\xc3\xb2\xa1', b'\x4d\x3c\xb2\xa1') else '>'
    nano = magic in (b'\x4d\x3c\xb2\xa1', b'\xa1\xb2\x3c\x4d'); link = struct.unpack(end+'I', f[20:24])[0]; p = 24
    while p + 16 <= len(f):
        s, us, cl, ol = struct.unpack(end+'IIII', f[p:p+16]); p += 16; d = f[p:p+cl]; p += cl
        off = 20 if link == 276 else 16
        ip = d[off:]; 
        if not ip or ip[0]>>4 != 4: continue
        ihl = (ip[0]&15)*4; udp = ip[ihl:]; pf = udp[8:]
        if len(pf) < 8: continue
        flags = pf[0]; mt = pf[1]
        if mt not in MT: continue
        hl = 16 if flags & 1 else 8
        body = pf[hl:]
        out = list(walk(body))
        names = {15:'RemovePDR',16:'RemoveFAR',17:'RemoveURR',18:'RemoveQER',19:'RemoveBAR'}
        for t, v in ies(body):
            if t in names:
                # a grouped Remove IE holds the identifier IE (Remove QER: QER ID 4 bytes, Remove PDR: PDR ID 2 bytes); the first bytes of the group are that IE's header
                inner = list(ies(v)); iv = inner[0][1] if inner else b''
                out.append((names[t], {'id': int.from_bytes(iv, 'big') if t in (15, 18) else v.hex()}))
        if not out: continue
        ts = datetime.datetime.fromtimestamp(s + (us/1e9 if nano else us/1e6)).strftime('%H:%M:%S.%f')[:-3]
        print(ts, MT[mt])
        for kind, q in out: print('   ', kind, q)
main(sys.argv[1])
