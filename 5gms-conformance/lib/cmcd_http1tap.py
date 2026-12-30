# License: 5G-MAG Public License (v1.0)
# Author: Jordi J. Gimenez (5G-MAG)
# Copyright: (C) 2026 5G-MAG Association
"""A passive recorder of the HTTP/1.1 traffic between the Media AS and the Media AF at M3d.

The Media AS is configured to reach the Media AF through this relay (the address of M3d that the Media AS knows is the address of the relay, so the
server addresses that the Media AF puts into the Service Access Information are the address of the relay too). The relay copies the bytes in both
directions without changing one of them and, on the side, reads the HTTP/1.1 messages of the copy: what the Media AS asked (the conditional reads of the
Service Access Information, the metrics reports with their Content-Type and body) and what the Media AF answered, with the time of each request. It
plays no part in the exchange and is not a stand-in for a component. (m3tap.py does the same for the HTTP/2 connection of M3 in the other direction.)
"""
import socket
import threading
import time
from typing import Dict, List, Optional


class _Message(object):
    def __init__(self):
        self.start_line = ''
        self.headers: Dict[str, str] = {}
        self.body = b''
        self.when = 0.0


class _Reader(object):
    """Messages of one direction of one connection, found in the bytes as they arrive"""

    def __init__(self, is_request: bool):
        self.is_request = is_request
        self.buffer = b''
        self.messages: List[_Message] = []
        self.current: Optional[_Message] = None
        self.need = 0              # bytes of body still to come (Content-Length)
        self.chunked = False
        self.first_byte = 0.0

    def feed(self, data: bytes) -> None:
        if not self.buffer and self.current is None:
            self.first_byte = time.time()
        self.buffer += data
        while True:
            if self.current is None:
                end = self.buffer.find(b'\r\n\r\n')
                if end < 0:
                    return
                head, self.buffer = self.buffer[:end].decode('latin-1'), self.buffer[end + 4:]
                lines = head.split('\r\n')
                message = _Message()
                message.start_line = lines[0]
                message.when = self.first_byte or time.time()
                for line in lines[1:]:
                    if ':' in line:
                        name, value = line.split(':', 1)
                        message.headers[name.strip().lower()] = value.strip()
                self.current = message
                self.chunked = 'chunked' in message.headers.get('transfer-encoding', '').lower()
                self.need = int(message.headers.get('content-length', '0') or 0)
                if not self.is_request and message.start_line.split(' ')[1:2] and message.start_line.split(' ')[1].startswith('1'):
                    self._done()                       # an interim answer (1xx) has no body; the final answer follows
                    continue
            if self.chunked:
                if not self._chunks():
                    return
            else:
                if len(self.buffer) < self.need:
                    return
                self.current.body, self.buffer = self.buffer[:self.need], self.buffer[self.need:]
                self._done()

    def _chunks(self) -> bool:
        while True:
            end = self.buffer.find(b'\r\n')
            if end < 0:
                return False
            size = int(self.buffer[:end].split(b';')[0] or b'0', 16)
            if size == 0:
                tail = self.buffer.find(b'\r\n\r\n', end)
                if tail < 0:
                    return False
                self.buffer = self.buffer[tail + 4:]
                self._done()
                return True
            if len(self.buffer) < end + 2 + size + 2:
                return False
            self.current.body += self.buffer[end + 2:end + 2 + size]
            self.buffer = self.buffer[end + 2 + size + 2:]

    def _done(self) -> None:
        self.messages.append(self.current)
        self.current = None
        self.chunked = False
        self.need = 0


class Http1Tap(object):
    def __init__(self, listen_host: str, listen_port: int, target_host: str, target_port: int):
        self.target = (target_host, target_port)
        self.server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.server.bind((listen_host, listen_port))
        self.server.listen(16)
        self.lock = threading.Lock()
        self.pairs: List[tuple] = []             # (request reader, response reader) of each connection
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
            requests, responses = _Reader(True), _Reader(False)
            with self.lock:
                self.pairs.append((requests, responses))
                self.sockets += [client, upstream]
            threading.Thread(target=self._copy, args=(client, upstream, requests), daemon=True).start()
            threading.Thread(target=self._copy, args=(upstream, client, responses), daemon=True).start()

    def _copy(self, source: socket.socket, sink: socket.socket, reader: _Reader) -> None:
        try:
            while True:
                data = source.recv(65536)
                if not data:
                    break
                sink.sendall(data)
                try:
                    with self.lock:
                        reader.feed(data)
                except Exception:
                    pass                          # the recorder never disturbs the traffic
        except OSError:
            pass
        finally:
            for sock in (source, sink):
                try:
                    sock.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass

    def exchanges(self) -> List[Dict]:
        """the completed exchanges so far, in the order in which their requests began; 'time' is the time of the first byte of the request (seconds since 1970)"""
        found = []
        with self.lock:
            for index, (requests, responses) in enumerate(self.pairs):
                for number, request in enumerate(requests.messages):
                    if number >= len(responses.messages):
                        continue
                    response = responses.messages[number]
                    method, path = (request.start_line.split(' ') + ['', ''])[:2]
                    found.append({'method': method, 'path': path, 'request_headers': dict(request.headers), 'request_body': request.body, 'time': request.when,
                                  'status': int((response.start_line.split(' ') + ['0', '0'])[1]), 'response_headers': dict(response.headers), 'response_body': response.body,
                                  'connection': index, 'response_time': response.when})
        return sorted(found, key=lambda e: e['time'])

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
