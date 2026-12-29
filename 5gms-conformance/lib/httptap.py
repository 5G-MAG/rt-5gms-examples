# License: 5G-MAG Public License (v1.0)
# Author: Jordi J. Gimenez (5G-MAG)
# Copyright: (C) 2026 5G-MAG Association
"""A passive recorder of HTTP/1.1 traffic between a client and a server (the Media Session Handler and the Media AF at M5).

The relay copies the bytes in both directions and, on the side, reads the requests and the answers of the copy: method, target, header fields, body,
status, and the time at which the request and the answer began. The Media AF builds the server addresses of the Service Access Information from the Host
field of the request that it answers. A listener can therefore present another Host field to the Media AF than the one that the client sent (the only
change that the relay makes, and only when asked): the Media AF then lists an address on which the client was not configured, which shows whether the
client uses the address of the Service Access Information. The relay is not a stand-in for a component: it plays no part in the exchange otherwise
(lib/m3tap.py does the same for the HTTP/2 traffic at M3).
"""
import itertools
import socket
import threading
import time
from typing import Dict, List, Optional, Tuple


class _Message(object):
    def __init__(self):
        self.start_line = ''
        self.headers: Dict[str, str] = {}
        self.body = b''
        self.began = 0.0
        self.ended = 0.0


class _Reader(object):
    """one direction of one connection: cuts the bytes into messages"""

    def __init__(self, is_request: bool, on_message, methods: List[str]):
        self.is_request, self.on_message, self.methods = is_request, on_message, methods
        self.buffer = b''
        self.message: Optional[_Message] = None
        self.mode = 'head'          # head, length, chunk-size, chunk-data, chunk-end, until-close
        self.remaining = 0
        self.first_byte = 0.0

    def feed(self, data: bytes) -> None:
        if not self.buffer and not self.first_byte:
            self.first_byte = time.time()
        self.buffer += data
        while self._step():
            pass

    def closed(self) -> None:
        if self.mode == 'until-close' and self.message is not None:
            self._finish()

    def _finish(self) -> None:
        self.message.ended = time.time()
        message, self.message, self.mode, self.first_byte = self.message, None, 'head', 0.0
        self.on_message(message)

    def _step(self) -> bool:
        if self.mode == 'head':
            end = self.buffer.find(b'\r\n\r\n')
            if end < 0:
                return False
            head, self.buffer = self.buffer[:end].decode('latin-1'), self.buffer[end + 4:]
            lines = head.split('\r\n')
            message = _Message()
            message.start_line, message.began = lines[0], self.first_byte or time.time()
            for line in lines[1:]:
                if ':' in line:
                    key, value = line.split(':', 1)
                    message.headers[key.strip().lower()] = value.strip()
            self.message = message
            status = 0
            if not self.is_request:
                parts = lines[0].split()
                status = int(parts[1]) if len(parts) > 1 else 0
                method = self.methods.pop(0) if self.methods else ''
                if 100 <= status < 200 and status != 101:      # an interim answer: the final one follows
                    self.methods.insert(0, method)
                    self.message = None
                    return True
                if method == 'HEAD' or status in (204, 304):
                    self._finish()
                    return True
            else:
                self.methods.append(lines[0].split()[0] if lines[0].split() else '')
            if 'chunked' in message.headers.get('transfer-encoding', '').lower():
                self.mode = 'chunk-size'
            elif 'content-length' in message.headers:
                self.remaining = int(message.headers['content-length'])
                self.mode = 'length'
                if self.remaining == 0:
                    self._finish()
            elif self.is_request:
                self._finish()
            else:
                self.mode = 'until-close'
            return True
        if self.mode == 'length':
            take = min(self.remaining, len(self.buffer))
            if take == 0:
                return False
            self.message.body += self.buffer[:take]
            self.buffer, self.remaining = self.buffer[take:], self.remaining - take
            if self.remaining == 0:
                self._finish()
            return True
        if self.mode == 'until-close':
            self.message.body += self.buffer
            self.buffer = b''
            return False
        if self.mode == 'chunk-size':
            end = self.buffer.find(b'\r\n')
            if end < 0:
                return False
            size = int(self.buffer[:end].split(b';')[0].strip() or b'0', 16)
            self.buffer = self.buffer[end + 2:]
            if size == 0:
                self.mode = 'chunk-end'
                self.remaining = -1
            else:
                self.remaining, self.mode = size, 'chunk-data'
            return True
        if self.mode == 'chunk-data':
            take = min(self.remaining, len(self.buffer))
            if take == 0:
                return False
            self.message.body += self.buffer[:take]
            self.buffer, self.remaining = self.buffer[take:], self.remaining - take
            if self.remaining == 0:
                self.mode = 'chunk-crlf'
            return True
        if self.mode == 'chunk-crlf':
            if len(self.buffer) < 2:
                return False
            self.buffer, self.mode = self.buffer[2:], 'chunk-size'
            return True
        if self.mode == 'chunk-end':                          # the trailer: lines up to an empty one
            end = self.buffer.find(b'\r\n')
            if end < 0:
                return False
            line, self.buffer = self.buffer[:end], self.buffer[end + 2:]
            if line == b'':
                self._finish()
            return True
        return False


class _HostRewriter(object):
    """changes the Host field of each request head that goes to the server and leaves every other byte as it is (a body is passed on by its Content-Length)"""

    def __init__(self, host: str):
        self.host = host
        self.buffer = b''
        self.mode = 'head'
        self.remaining = 0
        self.passthrough = False

    def feed(self, data: bytes) -> bytes:
        if self.passthrough:
            return data
        out = b''
        self.buffer += data
        while True:
            if self.mode == 'head':
                end = self.buffer.find(b'\r\n\r\n')
                if end < 0:
                    break
                lines = self.buffer[:end].decode('latin-1').split('\r\n')
                self.buffer = self.buffer[end + 4:]
                length, chunked, changed = 0, False, [lines[0]]
                for line in lines[1:]:
                    key = line.split(':', 1)[0].strip().lower()
                    if key == 'host':
                        line = 'Host: %s' % self.host
                    elif key == 'content-length':
                        length = int(line.split(':', 1)[1].strip())
                    elif key == 'transfer-encoding' and 'chunked' in line.lower():
                        chunked = True
                    changed.append(line)
                out += ('\r\n'.join(changed) + '\r\n\r\n').encode('latin-1')
                if chunked:                       # not rewritten from here on: a request in chunks is not expected of the clients that this relay serves
                    self.passthrough = True
                    out += self.buffer
                    self.buffer = b''
                    break
                self.remaining = length
                self.mode = 'body' if length else 'head'
            else:
                take = min(self.remaining, len(self.buffer))
                out += self.buffer[:take]
                self.buffer = self.buffer[take:]
                self.remaining -= take
                if self.remaining:
                    break
                self.mode = 'head'
        return out


class HttpTap(object):
    """the relay in front of one server; one or more addresses to listen on (listen), each with an optional Host field to present to the server instead of the one of the client"""

    def __init__(self, target_host: str, target_port: int):
        self.target = (target_host, target_port)
        self.servers: List[socket.socket] = []
        self.lock = threading.Lock()
        self.counter = itertools.count(1)
        self.pending: Dict[int, List[Tuple[int, _Message]]] = {}      # connection -> requests that have no answer yet
        self.listeners: Dict[int, str] = {}                           # connection -> the address on which the client connected
        self.done: List[Dict] = []
        self.requests_seen: List[Dict] = []                           # requests in the order in which they began, answered or not
        self.connections = 0
        self.running = True
        self.sockets: List[socket.socket] = []

    def listen(self, host: str, port: int, present_host: Optional[str] = None) -> None:
        """accept connections on host:port; present_host, if given, replaces the Host field of every request on its way to the server"""
        server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        server.bind((host, port))
        server.listen(16)
        self.servers.append(server)
        threading.Thread(target=self._accept, args=(server, '%s:%d' % (host, port), present_host), daemon=True).start()

    def _accept(self, server: socket.socket, address: str, present_host: Optional[str]) -> None:
        while self.running:
            try:
                client, _ = server.accept()
            except OSError:
                return
            try:
                upstream = socket.create_connection(self.target, timeout=10)
                upstream.settimeout(None)
            except OSError:
                client.close()
                continue
            with self.lock:
                self.connections += 1
                connection = self.connections
                self.sockets += [client, upstream]
                self.pending[connection] = []
                self.listeners[connection] = address
            methods: List[str] = []
            requests = _Reader(True, lambda m, c=connection: self._request(c, m), methods)
            answers = _Reader(False, lambda m, c=connection: self._answer(c, m), methods)
            rewriter = _HostRewriter(present_host) if present_host else None
            threading.Thread(target=self._copy, args=(client, upstream, requests, rewriter), daemon=True).start()
            threading.Thread(target=self._copy, args=(upstream, client, answers, None), daemon=True).start()

    def _request(self, connection: int, message: _Message) -> None:
        with self.lock:
            number = next(self.counter)
            self.pending[connection].append((number, message))
            self.requests_seen.append({'seq': number, 'connection': connection, 'start': message.start_line, 'began': message.began})

    def _answer(self, connection: int, message: _Message) -> None:
        with self.lock:
            if not self.pending[connection]:
                return
            number, request = self.pending[connection].pop(0)
            parts = request.start_line.split(' ')
            status = int(message.start_line.split()[1]) if len(message.start_line.split()) > 1 else 0
            self.done.append({'seq': number, 'connection': connection, 'listener': self.listeners.get(connection, ''), 'method': parts[0], 'target': parts[1] if len(parts) > 1 else '',
                              'request_headers': dict(request.headers), 'request_body': request.body, 'request_began': request.began, 'request_ended': request.ended,
                              'status': status, 'response_headers': dict(message.headers), 'response_body': message.body,
                              'response_began': message.began, 'response_ended': message.ended})

    @staticmethod
    def _copy(source: socket.socket, sink: socket.socket, reader: _Reader, rewriter: Optional[_HostRewriter]) -> None:
        try:
            while True:
                data = source.recv(65536)
                if not data:
                    break
                try:
                    reader.feed(data)         # read before the bytes go on: the answer must not overtake the note of its request
                except Exception:
                    pass                      # the recorder never disturbs the traffic
                forwarded = rewriter.feed(data) if rewriter is not None else data
                if forwarded:
                    sink.sendall(forwarded)
        except OSError:
            pass
        finally:
            try:
                reader.closed()
            except Exception:
                pass
            for sock in (source, sink):
                try:
                    sock.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass

    def exchanges(self) -> List[Dict]:
        """the completed exchanges so far, in the order in which their requests began"""
        with self.lock:
            return sorted(self.done, key=lambda e: e['seq'])

    def close(self) -> None:
        self.running = False
        for server in self.servers:
            try:
                server.close()
            except OSError:
                pass
        for sock in self.sockets:
            try:
                sock.close()
            except OSError:
                pass
