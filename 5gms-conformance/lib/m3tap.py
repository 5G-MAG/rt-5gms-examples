# License: 5G-MAG Public License (v1.0)
# Author: Jordi J. Gimenez (5G-MAG)
# Copyright: (C) 2026 5G-MAG Association
"""A passive recorder of the HTTP/2 traffic between the Media AF and the Media AS at M3.

The Media AF is configured to reach the Media AS through this relay. The relay copies the bytes in both directions without changing one of
them (the Media AS sees the connection of the Media AF as it is) and, on the side, reads the HTTP/2 frames of the copy: the header blocks (HPACK)
and the DATA frames of every stream. What the Media AF asked and what the Media AS answered are then known with their bodies, in the order
in which they happened, and can be checked against the OpenAPI files of M3. The relay is not a stand-in for a component: it plays no part in
the exchange.
"""
import itertools
import re
import socket
import struct
import threading
import time
from typing import Dict, List, Optional

from hpack import Decoder

PREFACE = b'PRI * HTTP/2.0\r\n\r\nSM\r\n\r\n'


class Stream(object):
    def __init__(self, seq: int):
        self.seq = seq
        self.request_headers: Dict[str, str] = {}
        self.request_body = b''
        self.request_done = False
        self.response_headers: Dict[str, str] = {}
        self.response_body = b''
        self.response_done = False
        self.final_status: Optional[int] = None


class _Direction(object):
    """Frames of one direction of one connection"""

    def __init__(self, requests: bool, streams: Dict[int, Stream], lock: threading.Lock, order: List[int], counter, journal: List[tuple], connection: int):
        self.requests, self.streams, self.lock, self.order, self.counter = requests, streams, lock, order, counter
        self.journal, self.connection = journal, connection
        self.buffer = b''
        self.preface_left = len(PREFACE) if requests else 0
        self.decoder = Decoder()
        self.partial: Dict[int, bytearray] = {}
        self.partial_end: Dict[int, bool] = {}
        self.version = ''          # the HTTP version that the Media AF starts the connection with (requests direction only), see feed()

    def feed(self, data: bytes) -> None:
        self.buffer += data
        if self.requests and not self.version and len(self.buffer) >= 16:
            # RFC 9113 clause 3.3: an HTTP/2 connection without TLS starts with the connection preface of clause 3.4; HTTP/1.1 starts with a request line
            if self.buffer.startswith(PREFACE[:16]):
                self.version = 'HTTP/2 (prior knowledge)'
            elif re.match(rb'[A-Z]+ \S+ HTTP/1\.[01]\r\n', self.buffer):
                self.version = 'HTTP/1.1'
            else:
                self.version = 'unknown'
        if self.preface_left:
            take = min(self.preface_left, len(self.buffer))
            self.buffer = self.buffer[take:]
            self.preface_left -= take
        while len(self.buffer) >= 9:
            length = int.from_bytes(self.buffer[0:3], 'big')
            if len(self.buffer) < 9 + length:
                return
            kind, flags = self.buffer[3], self.buffer[4]
            stream_id = struct.unpack('>I', self.buffer[5:9])[0] & 0x7fffffff
            payload = self.buffer[9:9 + length]
            self.buffer = self.buffer[9 + length:]
            self._frame(kind, flags, stream_id, payload)

    def _stream(self, stream_id: int) -> Stream:
        with self.lock:
            if stream_id not in self.streams:
                self.streams[stream_id] = Stream(next(self.counter))
                self.order.append(stream_id)
                self.journal.append((time.time(), self.connection, 'stream %d begins (%s)' % (stream_id, 'request' if self.requests else 'answer')))
            return self.streams[stream_id]

    def _frame(self, kind: int, flags: int, stream_id: int, payload: bytes) -> None:
        if stream_id == 0:
            if kind == 7:                              # GOAWAY: the error code tells whether the sender closes the connection on purpose
                self.journal.append((time.time(), self.connection, '%s sent GOAWAY, error code %d' % ('the Media AF' if self.requests else 'the Media AS', int.from_bytes(payload[4:8], 'big'))))
            return
        if kind == 1:                                  # HEADERS
            if flags & 0x8:
                pad = payload[0]
                payload = payload[1:len(payload) - pad]
            if flags & 0x20:
                payload = payload[5:]
            self.partial[stream_id] = bytearray(payload)
            self.partial_end[stream_id] = bool(flags & 0x1)
            if flags & 0x4:
                self._headers(stream_id)
        elif kind == 9 and stream_id in self.partial:  # CONTINUATION
            self.partial[stream_id] += payload
            if flags & 0x4:
                self._headers(stream_id)
        elif kind == 0:                                # DATA
            if flags & 0x8:
                pad = payload[0]
                payload = payload[1:len(payload) - pad]
            stream = self._stream(stream_id)
            if self.requests:
                stream.request_body += payload
            else:
                stream.response_body += payload
            if flags & 0x1:
                self._end(stream)

    def _headers(self, stream_id: int) -> None:
        block = bytes(self.partial.pop(stream_id))
        ended = self.partial_end.pop(stream_id)
        fields = {}
        for name, value in self.decoder.decode(block, raw=False):
            fields[name] = value
        stream = self._stream(stream_id)
        if self.requests:
            stream.request_headers.update(fields)
        else:
            status = int(fields.get(':status', '0') or 0)
            if status >= 200 or stream.final_status is None and status:
                if status >= 200:
                    stream.final_status = status
                    stream.response_headers.update(fields)
        if ended:
            self._end(stream)

    def _end(self, stream: Stream) -> None:
        if self.requests:
            stream.request_done = True
        elif stream.final_status is not None:
            stream.response_done = True


class M3Tap(object):
    def __init__(self, listen_host: str, listen_port: int, target_host: str, target_port: int):
        self.target = (target_host, target_port)
        self.server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.server.bind((listen_host, listen_port))
        self.server.listen(16)
        self.lock = threading.Lock()
        self.connections: List[Dict[int, Stream]] = []
        self.orders: List[List[int]] = []
        self.journal: List[tuple] = []          # (time, connection, what happened), for the diagnosis of a failed run
        self.directions: List[_Direction] = []  # the request direction of each connection, in the order of the connections (it knows the HTTP version of the connection)
        self.sequence: List[tuple] = []          # (connection index, stream id) in the order of the first byte of the request
        self.counter = itertools.count(1)
        self.running = True
        self.sockets: List[socket.socket] = []
        threading.Thread(target=self._accept, daemon=True).start()

    def _accept(self) -> None:
        while self.running:
            try:
                client, _ = self.server.accept()
            except OSError:
                return
            try:
                upstream = socket.create_connection(self.target, timeout=10)
                upstream.settimeout(None)
            except OSError:
                client.close()
                continue
            streams: Dict[int, Stream] = {}
            order: List[int] = []
            with self.lock:
                self.connections.append(streams)
                self.orders.append(order)
                self.sockets += [client, upstream]
            index = len(self.connections) - 1
            self.journal.append((time.time(), index, 'the Media AF connects'))
            requests = _Direction(True, streams, self.lock, order, self.counter, self.journal, index)
            responses = _Direction(False, streams, self.lock, order, self.counter, self.journal, index)
            self.directions.append(requests)
            threading.Thread(target=self._copy, args=(client, upstream, requests, 'the Media AF'), daemon=True).start()
            threading.Thread(target=self._copy, args=(upstream, client, responses, 'the Media AS'), daemon=True).start()

    @staticmethod
    def _copy(source: socket.socket, sink: socket.socket, direction: _Direction, who: str) -> None:
        try:
            while True:
                data = source.recv(65536)
                if not data:
                    direction.journal.append((time.time(), direction.connection, '%s closes the connection' % who))
                    break
                sink.sendall(data)
                try:
                    direction.feed(data)
                except Exception:
                    pass                      # the recorder never disturbs the traffic
        except OSError as err:
            direction.journal.append((time.time(), direction.connection, 'copy from %s failed: %s' % (who, err)))
        finally:
            for sock in (source, sink):
                try:
                    sock.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass

    def versions(self) -> List[str]:
        """the HTTP version with which the Media AF started each connection to the Media AS, in the order of the connections ('' until the first bytes came)"""
        return [d.version for d in self.directions]

    def exchanges(self) -> List[Dict]:
        """the completed exchanges so far, in the order in which their requests began"""
        found = []
        with self.lock:
            for index, order in enumerate(self.orders):
                for stream_id in order:
                    stream = self.connections[index][stream_id]
                    if stream.request_done and stream.response_done:
                        found.append({'method': stream.request_headers.get(':method', ''), 'path': stream.request_headers.get(':path', ''),
                                      'request_headers': dict(stream.request_headers), 'request_body': stream.request_body,
                                      'status': stream.final_status, 'response_headers': dict(stream.response_headers),
                                      'response_body': stream.response_body, 'connection': index, 'stream': stream_id, 'seq': stream.seq})
        return sorted(found, key=lambda e: e['seq'])

    def close(self) -> None:
        self.running = False
        try:
            self.server.close()
        except OSError:
            pass
        for sock in self.sockets:
            try:
                sock.close()
            except OSError:
                pass
