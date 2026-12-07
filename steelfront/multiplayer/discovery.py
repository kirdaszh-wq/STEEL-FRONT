import json
import socket
import threading
import time

from steelfront.engine.settings import DISCOVERY_PORT, ROOM_BEACON_INTERVAL


class RoomDiscovery:
    def __init__(self):
        self.rooms = {}
        self.lock = threading.Lock()
        self.running = False
        self.sock = None

    def start(self):
        if self.running:
            return
        self.running = True
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            self.sock.bind(('', DISCOVERY_PORT))
        except OSError:
            self.sock.close()
            self.sock = None
        threading.Thread(target=self._listen, daemon=True).start()

    def _listen(self):
        while self.running:
            if self.sock is None:
                time.sleep(0.2)
                continue
            try:
                self.sock.settimeout(0.5)
                data, addr = self.sock.recvfrom(2048)
            except socket.timeout:
                continue
            except OSError:
                break
            try:
                packet = json.loads(data.decode('utf-8'))
            except (ValueError, UnicodeDecodeError):
                continue
            if packet.get('kind') != 'steel_front_room':
                continue
            with self.lock:
                self.rooms[addr[0]] = {
                    'address': addr[0], 'name': str(packet.get('name', ''))[:32],
                    'host': str(packet.get('host', ''))[:20], 'port': int(packet.get('port', 5555)),
                    'players': int(packet.get('players', 0)), 'locked': bool(packet.get('locked')),
                    'game_mode': str(packet.get('game_mode', 'team')), 'era': str(packet.get('era', 'wwii')),
                    'seen': time.monotonic(),
                }

    def list_rooms(self):
        now = time.monotonic()
        with self.lock:
            rooms = [r for r in self.rooms.values() if now - r['seen'] < 6.0]
        rooms.sort(key=lambda r: (r['name'], r['address']))
        return rooms

    def stop(self):
        self.running = False
        if self.sock:
            try:
                self.sock.close()
            except OSError:
                pass
            self.sock = None


def make_beacon(room_name, host_name, port, players, locked, game_mode, era):
    return json.dumps({'kind': 'steel_front_room', 'version': 1, 'name': room_name, 'host': host_name,
                       'port': port, 'players': players, 'locked': locked, 'game_mode': game_mode,
                       'era': era}, ensure_ascii=False).encode('utf-8')
