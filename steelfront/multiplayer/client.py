import hashlib
import queue
import secrets
import socket
import threading
import time

from steelfront.engine.settings import HANDSHAKE_TIMEOUT, IDLE_TIMEOUT, MAX_LINE_CLIENT
from steelfront.multiplayer.protocol import Channel, Link, read_line
from steelfront.util import (KDF_ITERATIONS, clean_text, int_in, load_json_line, log_network_error,
                             make_proof, plain_line, session_keys)
from steelfront.version import GAME_VERSION, PROTOCOL_VERSION, RELEASE_CODE


class Client:
    def __init__(self, host, port, incoming_queue, password='', era='wwii'):
        self.incoming_queue = incoming_queue
        self.running = True
        self.era = era
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.settimeout(4)
        try:
            self.sock.connect((host, port))
            self.sock.settimeout(HANDSHAKE_TIMEOUT)
            deadline = time.monotonic() + HANDSHAKE_TIMEOUT + 5
            line, rest = read_line(self.sock, b'', deadline, 2048)
            challenge = load_json_line(line)
            if challenge.get('t') != 'challenge':
                raise ConnectionError('Неверный ответ сервера')
            sn = str(challenge.get('nonce', ''))
            iterations = int_in(challenge.get('iter'), KDF_ITERATIONS, KDF_ITERATIONS)
            salt = bytes.fromhex(str(challenge.get('salt', '')))
            if not (len(sn) == 32 and all(c in '0123456789abcdef' for c in sn)) or len(salt) != 16:
                raise ConnectionError('Неверный ответ сервера')
            room_key = hashlib.pbkdf2_hmac('sha256', password.encode('utf-8'), salt, iterations)
            cn = secrets.token_hex(16)
            self.sock.sendall(plain_line({'t': 'hello', 'game_version': GAME_VERSION, 'protocol': PROTOCOL_VERSION,
                                          'release_code': RELEASE_CODE, 'era': era,
                                          'cnonce': cn, 'proof': make_proof(room_key, sn, cn)}))
            line, rest = read_line(self.sock, rest, time.monotonic() + HANDSHAKE_TIMEOUT, MAX_LINE_CLIENT)
            if line[:1] == b'{':
                err = load_json_line(line)
                raise ConnectionError(clean_text(err.get('message') or err.get('error') or err.get('reason') or 'Отказ сервера', 160))
            c2s, s2c = session_keys(room_key, sn, cn)
            chan = Channel(c2s, s2c)
            first = chan.unpack(line)
            self.incoming_queue.put_nowait(first)
        except Exception:
            try:
                self.sock.close()
            except OSError:
                pass
            raise
        self.sock.settimeout(IDLE_TIMEOUT)
        self.link = Link(self.sock, chan)
        self.chan = chan
        threading.Thread(target=self._recv_loop, args=(rest,), daemon=True).start()

    def send(self, obj):
        if not self.link.send(obj):
            self.running = False

    def stop(self):
        self.running = False
        self.link.close()

    def _recv_loop(self, buf):
        try:
            while self.running and not self.link.closed:
                while b'\n' in buf:
                    line, buf = buf.split(b'\n', 1)
                    if not line:
                        continue
                    if len(line) > MAX_LINE_CLIENT:
                        raise ValueError('line too long')
                    msg = self.chan.unpack(line)
                    try:
                        self.incoming_queue.put_nowait(msg)
                    except queue.Full:
                        pass
                if len(buf) > MAX_LINE_CLIENT:
                    raise ValueError('line too long')
                data = self.sock.recv(4096)
                if not data:
                    break
                buf += data
        except Exception as exc:
            if self.running:
                log_network_error('client receive error', exc)
        self.running = False
        self.link.close()
