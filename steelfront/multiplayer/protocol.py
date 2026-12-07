import hashlib
import hmac
import json
import queue
import socket
import threading

from steelfront.engine.settings import MAX_LINE_CLIENT
from steelfront.util import load_json_line, log_network_error


class Channel:
    """Подписывает и проверяет сообщения; порядок и повторы ловятся счётчиком."""

    def __init__(self, send_key, recv_key):
        self.send_key = send_key
        self.recv_key = recv_key
        self.send_seq = 0
        self.recv_seq = 0

    def pack(self, obj):
        body = json.dumps(obj, ensure_ascii=False, allow_nan=False, separators=(',', ':')).encode('utf-8')
        mac = hmac.new(self.send_key, self.send_seq.to_bytes(8, 'big') + body, hashlib.sha256).hexdigest()[:32]
        self.send_seq += 1
        return mac.encode('ascii') + b' ' + body + b'\n'

    def unpack(self, line):
        mac, sep, body = line.partition(b' ')
        if not sep or len(mac) != 32:
            raise ValueError('bad frame')
        expected = hmac.new(self.recv_key, self.recv_seq.to_bytes(8, 'big') + body,
                            hashlib.sha256).hexdigest()[:32].encode('ascii')
        if not hmac.compare_digest(mac, expected):
            raise ValueError('bad signature')
        self.recv_seq += 1
        return load_json_line(body)


class Link:
    """Исходящая очередь + поток-писатель: медленный получатель не блокирует игру."""

    def __init__(self, sock, chan):
        self.sock = sock
        self.chan = chan
        self.out = queue.Queue(maxsize=600)
        self.closed = False
        threading.Thread(target=self._writer, daemon=True).start()

    def send(self, obj):
        if self.closed:
            return False
        try:
            self.out.put_nowait(obj)
            return True
        except queue.Full:
            self.close()
            return False

    def kick(self, obj):
        self.send(obj)
        try:
            self.out.put_nowait(None)
        except queue.Full:
            self.close()

    def _writer(self):
        while not self.closed:
            try:
                obj = self.out.get(timeout=0.5)
            except queue.Empty:
                continue
            if obj is None:
                self.close()
                return
            try:
                data = self.chan.pack(obj)
            except (ValueError, TypeError):
                continue
            try:
                self.sock.sendall(data)
            except Exception:
                self.close()
                return

    def close(self):
        if self.closed:
            return
        self.closed = True
        for fn in (lambda: self.sock.shutdown(socket.SHUT_RDWR), self.sock.close):
            try:
                fn()
            except OSError:
                pass


def read_line(sock, buf, deadline, limit=MAX_LINE_CLIENT):
    while b'\n' not in buf:
        if time_monotonic() > deadline or len(buf) > limit:
            raise ConnectionError('handshake timeout or oversize')
        chunk = sock.recv(1024)
        if not chunk:
            raise ConnectionError('closed')
        buf += chunk
    line, rest = buf.split(b'\n', 1)
    return line, rest


def time_monotonic():
    import time
    return time.monotonic()


def log_link_error(where, exc):
    log_network_error(where, exc)
