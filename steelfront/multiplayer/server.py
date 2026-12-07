import math
import secrets
import socket
import threading
import time

from steelfront.engine.settings import (AUTH_FAIL_LIMIT, AUTH_FAIL_WINDOW, HANDSHAKE_TIMEOUT, IDLE_TIMEOUT,
                                        MATCH_DURATION, MAX_CLIENTS, MAX_LINE,
                                        MAX_PENDING_HANDSHAKES, MAX_PER_IP, RESPAWN_DELAY, SHELL_LIFETIME,
                                        TICK_INTERVAL, WRECK_DURATION)
from steelfront.armor.model import face_armor, resolve_hit
from steelfront.multiplayer.discovery import make_beacon
from steelfront.multiplayer.protocol import Channel, Link, read_line
from steelfront.physics.collision import circle_rect_collide, ray_circle, ray_rect
from steelfront.util import (KDF_ITERATIONS, clean_text, derive_room_key, load_json_line, log_network_error,
                             log_security_event, make_proof, plain_line, session_keys)
from steelfront.vehicles.catalog import load_catalog
from steelfront.weapons.ammo import ammo_for
from steelfront.version import GAME_VERSION, PROTOCOL_VERSION, RELEASE_CODE

BOT_NAMES = ['Иван', 'Николай', 'Алексей', 'Дмитрий', 'Пётр', 'Сергей', 'Василий', 'Михаил']


class Server:
    """Авторитетный сервер: физика танков, снаряды, броня и урон считаются здесь.
    Клиент присылает только намерения (газ, руль, башня, выстрел)."""

    def __init__(self, port, host_queue, room_name='Комната', room_password='', era='wwii',
                 map_id='wwii_eastern_front', mode='team', map_data=None, bots=0):
        self.port = port
        self.room_name = clean_text(room_name, 32) or 'Комната'
        self.locked = bool(room_password)
        self.salt = secrets.token_bytes(16)
        self.room_key = derive_room_key(room_password, self.salt)
        self.host_name = 'Хост'
        self.host_queue = host_queue
        self.running = True
        self.paused = False
        self.discovery_running = False
        self.discovery_sock = None
        self.clients = {}
        self.priv = {}
        self.used_names = set()
        self.lock = threading.RLock()
        self.adm_lock = threading.Lock()
        self.ip_conns = {}
        self.auth_fails = {}
        self.pending_handshakes = 0
        self.next_id = 1
        self.local_id = 'host'
        self.era = era
        self.catalog = load_catalog(era)
        self.map_id = map_id
        if map_data is None:
            from steelfront.maps.base import load_map
            map_data = load_map(map_id)
        self.map_data = map_data
        self.mode = mode if mode in ('team', 'ffa', 'practice') else 'team'
        self.bots_requested = max(0, min(8, int(bots))) if self.mode == 'practice' else 0
        self._tanks = {}
        self.shells = []
        self.wrecks = []
        self.destructibles = {}
        self.obstacle_hp = {}
        self.match_started = time.monotonic()
        self.match_over = False
        self.scores = {'red': 0, 'blue': 0, 'solo': {}}
        self.team_toggle = 0
        self.bot_counter = 0
        self.last_ping = 0.0

        if self.map_data is not None:
            for obstacle in self.map_data.raw_obstacles:
                if obstacle.get('hp'):
                    key = (obstacle['x'], obstacle['y'], obstacle['w'], obstacle['h'])
                    self.destructibles[key] = int(obstacle['hp'])
                    self.obstacle_hp[key] = int(obstacle['hp'])

        self.handlers = {'controls': self._h_controls, 'join': self._h_join}
        self.server_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.server_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.server_sock.bind(('0.0.0.0', port))
        self.server_sock.listen(64)
        self.server_sock.settimeout(0.5)

    # ---------- рассылка ----------
    def put_host(self, obj):
        try:
            self.host_queue.put_nowait(obj)
        except Exception:
            pass

    def _deliver(self, pid, obj):
        if pid == self.local_id:
            self.put_host(obj)
        else:
            link = self.clients.get(pid)
            if link:
                link.send(obj)

    def emit(self, obj, to=None, exclude=None):
        with self.lock:
            if to is not None:
                self._deliver(to, obj)
                return
            for pid in list(self._tanks):
                if pid != exclude:
                    self._deliver(pid, obj)

    def set_host_vehicle(self, name, vehicle_id, team):
        name = clean_text(name, 20) or 'Хост'
        self.host_name = name
        tank = self._spawn_tank(self.local_id, name, vehicle_id, team)
        return tank

    # ---------- жизненный цикл ----------
    def start(self):
        threading.Thread(target=self._accept_loop, daemon=True).start()
        threading.Thread(target=self._tick_loop, daemon=True).start()
        self.discovery_running = True
        threading.Thread(target=self._discovery_loop, daemon=True).start()
        for _ in range(self.bots_requested):
            self._add_bot()

    def _discovery_loop(self):
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.discovery_sock = sock
        try:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            while self.running and self.discovery_running:
                with self.lock:
                    count = len([t for t in self._tanks.values() if not self.priv.get(t.id, {}).get('bot')])
                packet = make_beacon(self.room_name, self.host_name, self.port, count,
                                     self.locked, self.mode, self.era)
                for target in ('255.255.255.255', '26.255.255.255'):
                    try:
                        sock.sendto(packet, (target, 5556))
                    except OSError:
                        pass
                time.sleep(1.5)
        finally:
            try:
                sock.close()
            except OSError:
                pass

    def stop(self):
        self.running = False
        self.discovery_running = False
        try:
            if self.discovery_sock:
                self.discovery_sock.close()
        except Exception:
            pass
        try:
            self.server_sock.close()
        except Exception:
            pass
        with self.lock:
            for link in list(self.clients.values()):
                link.close()
            self.clients.clear()

    # ---------- приём соединений ----------
    def _admit(self, ip):
        now = time.monotonic()
        with self.adm_lock:
            fails = [t for t in self.auth_fails.get(ip, []) if now - t < AUTH_FAIL_WINDOW]
            if fails:
                self.auth_fails[ip] = fails
            else:
                self.auth_fails.pop(ip, None)
            if len(fails) >= AUTH_FAIL_LIMIT:
                return False
            if self.ip_conns.get(ip, 0) >= MAX_PER_IP or self.pending_handshakes >= MAX_PENDING_HANDSHAKES:
                return False
            self.ip_conns[ip] = self.ip_conns.get(ip, 0) + 1
            self.pending_handshakes += 1
        return True

    def _accept_loop(self):
        while self.running:
            try:
                sock, addr = self.server_sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            if not self._admit(addr[0]):
                try:
                    sock.close()
                except OSError:
                    pass
                continue
            threading.Thread(target=self._serve, args=(sock, addr), daemon=True).start()

    def _serve(self, sock, addr):
        ip = addr[0]
        link = None
        cid = None
        pending = True
        try:
            sock.settimeout(HANDSHAKE_TIMEOUT)
            try:
                sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            except OSError:
                pass
            sn = secrets.token_hex(16)
            sock.sendall(plain_line({'t': 'challenge', 'nonce': sn, 'salt': self.salt.hex(), 'iter': KDF_ITERATIONS}))
            deadline = time.monotonic() + HANDSHAKE_TIMEOUT
            line, rest = read_line(sock, b'', deadline, 2048)
            hello = load_json_line(line)
            if hello.get('t') != 'hello':
                raise ValueError('bad handshake')
            if hello.get('release_code') != RELEASE_CODE:
                sock.sendall(plain_line({'t': 'license_error', 'message': 'Установите лицензионную версию STEEL FRONT.'}))
                log_security_event(f'client rejected: invalid release code from {ip}')
                return
            if hello.get('game_version') != GAME_VERSION or hello.get('protocol') != PROTOCOL_VERSION:
                sock.sendall(plain_line({'t': 'version_error', 'required': GAME_VERSION,
                                         'message': 'Версия клиента не совпадает с сервером. Обновите игру.'}))
                return
            if hello.get('era') != self.era:
                sock.sendall(plain_line({'t': 'era_error', 'required': self.era,
                                         'message': 'Эпоха комнаты не совпадает с выбранной у вас. Смешение эпох запрещено.'}))
                return
            cn = hello.get('cnonce')
            proof = hello.get('proof')
            if not (isinstance(cn, str) and len(cn) == 32 and all(c in '0123456789abcdef' for c in cn)
                    and isinstance(proof, str)):
                raise ValueError('bad hello')
            expected = make_proof(self.room_key, sn, cn)
            if not hmac_compare(proof, expected):
                with self.adm_lock:
                    self.auth_fails.setdefault(ip, []).append(time.monotonic())
                sock.sendall(plain_line({'t': 'auth_error', 'error': 'Неверный пароль комнаты'}))
                return
            c2s, s2c = session_keys(self.room_key, sn, cn)
            chan = Channel(s2c, c2s)
            with self.lock:
                if len(self.clients) >= MAX_CLIENTS:
                    sock.sendall(plain_line({'t': 'security_notice', 'reason': 'Комната заполнена'}))
                    return
                cid = f'p{self.next_id}'
                self.next_id += 1
                sock.settimeout(IDLE_TIMEOUT)
                link = Link(sock, chan)
                self.clients[cid] = link
                link.send({'t': 'welcome', 'id': cid, 'era': self.era, 'map': self.map_id,
                           'game_mode': self.mode, 'match_started': self.match_started,
                           'match_duration': MATCH_DURATION,
                           'players': [tank.public_state() for tank in self._tanks.values()],
                           'wrecks': list(self.wrecks)})
            with self.adm_lock:
                self.pending_handshakes -= 1
                pending = False
            self._client_loop(cid, sock, link, chan, rest)
        except (OSError, ConnectionError, ValueError, UnicodeDecodeError) as exc:
            if cid is not None:
                log_network_error(f'client {cid} ({ip})', exc)
        except Exception as exc:
            log_network_error(f'client handler ({ip})', exc)
        finally:
            with self.adm_lock:
                if pending:
                    self.pending_handshakes -= 1
                self.ip_conns[ip] = max(0, self.ip_conns.get(ip, 1) - 1)
                if not self.ip_conns[ip]:
                    self.ip_conns.pop(ip, None)
            if cid is not None:
                self._drop(cid)
            if link:
                link.close()
            else:
                try:
                    sock.close()
                except OSError:
                    pass

    def _client_loop(self, cid, sock, link, chan, buf):
        bucket, last = 150.0, time.monotonic()
        while self.running and not link.closed:
            while b'\n' in buf:
                line, buf = buf.split(b'\n', 1)
                if not line:
                    continue
                if len(line) > MAX_LINE:
                    raise ValueError('line too long')
                now = time.monotonic()
                bucket = min(150.0, bucket + (now - last) * 120.0)
                last = now
                bucket -= 1
                if bucket < 0:
                    raise ConnectionError('message flood')
                msg = chan.unpack(line)
                try:
                    self.handle_message(cid, msg)
                except Exception as exc:
                    log_network_error(f'handle_message {cid}', exc)
            if len(buf) > MAX_LINE:
                raise ValueError('line too long')
            data = sock.recv(4096)
            if not data:
                break
            buf += data

    def _drop(self, cid):
        with self.lock:
            self.clients.pop(cid, None)
            if cid in self._tanks:
                self._remove_tank(cid)
                self.emit({'t': 'remove', 'id': cid})

    def _flag(self, cid, reason):
        log_security_event(f'{cid}: {reason}')

    # ---------- танки ----------
    def _spawn_tank(self, pid, name, vehicle_id, team, bot=False):
        if vehicle_id not in self.catalog:
            return None
        spec = self.catalog[vehicle_id]
        ammo = ammo_for(self.era, spec.ammo_ids())
        from steelfront.vehicles.tank import Tank
        index = len(self._tanks) % 4
        spawn = self.map_data.spawn_for(team, index)
        tank = Tank(pid, name, spec, spawn[0], spawn[1], team, ammo)
        self._tanks[pid] = tank
        self.priv[pid] = {'bot': bot, 'last_controls': 0.0, 'ai_target': None, 'ai_tick': 0}
        self.emit({'t': 'spawn', 'tank': tank.public_state()})
        return tank

    def _remove_tank(self, pid):
        self._tanks.pop(pid, None)
        self.priv.pop(pid, None)

    def _add_bot(self):
        import random
        self.bot_counter += 1
        name = f'[AI] {BOT_NAMES[self.bot_counter % len(BOT_NAMES)]} {self.bot_counter}'
        teams = ['red', 'blue']
        team = teams[self.bot_counter % 2]
        vehicle = random.choice(list(self.catalog.values()))
        tank = self._spawn_tank(f'b{self.bot_counter}', name, vehicle.id, team, bot=True)
        if tank:
            tank.controls['turret'] = tank.hull_angle

    def _h_join(self, cid, msg, now):
        name = clean_text(msg.get('name', ''), 20) or 'Игрок'
        if cid not in self.clients and cid != self.local_id:
            return
        vehicle_id = str(msg.get('vehicle', ''))
        team = msg.get('team')
        if team not in ('red', 'blue', 'solo'):
            team = 'solo' if self.mode in ('ffa', 'practice') else ('red' if self.team_toggle % 2 == 0 else 'blue')
            self.team_toggle += 1
        if self.mode in ('ffa', 'practice'):
            team = 'solo'
        with self.lock:
            if cid in self._tanks:
                return
            name = self._unique_name(name)
            tank = self._spawn_tank(cid, name, vehicle_id, team)
            if tank is None:
                self._flag(cid, f'bad vehicle {vehicle_id!r} for era {self.era}')
                link = self.clients.get(cid)
                if link:
                    link.kick({'t': 'vehicle_error', 'message': 'Техника недоступна в этой эпохе'})
            else:
                link = self.clients.get(cid)
                if link:
                    link.send({'t': 'you', 'id': cid, 'vehicle': vehicle_id, 'team': team,
                               'ammo_counts': dict(tank.ammo_counts)})

    def _unique_name(self, name):
        if name not in self.used_names:
            self.used_names.add(name)
            return name
        base = name
        counter = 2
        while f'{base} {counter}' in self.used_names:
            counter += 1
        name = f'{base} {counter}'
        self.used_names.add(name)
        return name

    def _h_controls(self, cid, msg, now):
        tank = self._tanks.get(cid)
        if tank is None or tank.dead:
            return
        throttle = msg.get('throttle', 0.0)
        steer = msg.get('steer', 0.0)
        turret = msg.get('turret')
        if not isinstance(throttle, (int, float)) or not isinstance(steer, (int, float)):
            self._flag(cid, 'bad controls types')
            return
        if not (-1.0 <= float(throttle) <= 1.0) or not (-1.0 <= float(steer) <= 1.0):
            self._flag(cid, 'controls out of range')
            return
        if turret is not None and not isinstance(turret, (int, float)):
            return
        tank.set_controls(msg, now)
        self.priv[cid]['last_controls'] = now

    def handle_message(self, cid, msg):
        if not isinstance(msg, dict):
            return
        t = msg.get('t')
        now = time.monotonic()
        if t == 'join':
            self._h_join(cid, msg, now)
        elif t == 'controls':
            self._h_controls(cid, msg, now)
        else:
            self._flag(cid, f'unknown message type {t!r}')

    # ---------- симуляция ----------
    def _tick_loop(self):
        last = time.monotonic()
        while self.running:
            now = time.monotonic()
            dt = now - last
            last = now
            if dt <= 0:
                time.sleep(0.005)
                continue
            if self.paused:
                last = now
                time.sleep(0.02)
                continue
            try:
                self._tick(now, min(dt, 0.1))
            except Exception as exc:
                log_network_error('server tick', exc)
            sleep_for = TICK_INTERVAL - (time.monotonic() - now)
            if sleep_for > 0:
                time.sleep(sleep_for)

    def _tick(self, now, dt):
        tanks = self._tanks
        if self.mode == 'practice':
            if len([t for t in tanks.values() if self.priv.get(t.id, {}).get('bot')]) < self.bots_requested:
                self._add_bot()
            self._update_bots(tanks, now)
        map_rects = self.map_data.movement_rects()
        for tank in tanks.values():
            if tank.dead:
                if tank.respawn_at and now >= tank.respawn_at and self.mode != 'practice':
                    spawn = self.map_data.spawn_for(tank.team, len(tanks) % 4)
                    tank.respawn(spawn[0], spawn[1], now)
                    self.emit({'t': 'spawn', 'tank': tank.public_state()})
                continue
            tank.update_physics(dt, map_rects, now, self.map_data.speed_factor_at(tank.x, tank.y))
            if tank.controls.get('fire'):
                shell = tank.fire(now)
                if shell:
                    self.shells.append(shell)
                    self.emit({'t': 'fx', 'kind': 'muzzle', 'x': shell.x, 'y': shell.y, 'angle': shell.angle})
        self._update_shells(tanks, now)
        self._update_wrecks(now)
        self._broadcast_sync(now)

    def _update_shells(self, tanks, now):
        alive = []
        for shell in self.shells:
            shell.age += TICK_INTERVAL
            if shell.age > SHELL_LIFETIME:
                continue
            steps = 4
            hit = False
            prev = (shell.x, shell.y)
            for step in range(steps):
                dx = math.cos(shell.angle) * shell.speed * TICK_INTERVAL / steps
                dy = math.sin(shell.angle) * shell.speed * TICK_INTERVAL / steps
                shell.x += dx
                shell.y += dy
                target = self._shell_hits_tank(shell, prev, tanks)
                if target is not None:
                    self._apply_shell_hit(shell, target, now)
                    hit = True
                    break
                obstacle_hit = self._shell_hits_obstacle(shell)
                if obstacle_hit is not None:
                    self._apply_obstacle_hit(shell, obstacle_hit, now)
                    hit = True
                    break
            if not hit:
                alive.append(shell)
        self.shells = alive

    def _shell_hits_tank(self, shell, prev, tanks):
        best = None
        shooter = tanks.get(shell.owner)
        for tank in tanks.values():
            if tank.id == shell.owner or tank.dead:
                continue
            if shooter is not None and tank.team != 'solo' and tank.team == shooter.team:
                continue
            hit_t = ray_circle(prev[0], prev[1], math.cos(shell.angle), math.sin(shell.angle),
                               tank.x, tank.y, tank.radius, shell.speed * TICK_INTERVAL)
            if hit_t is not None and (best is None or hit_t < best[0]):
                best = (hit_t, tank)
        return best[1] if best else None

    def _shell_hits_obstacle(self, shell):
        for rect in self.map_data.shell_rects():
            hit_t = ray_rect(shell.x, shell.y, math.cos(shell.angle), math.sin(shell.angle), rect, shell.speed * TICK_INTERVAL)
            if hit_t is not None:
                return (rect, hit_t)
        return None

    def _apply_obstacle_hit(self, shell, hit, now):
        rect, _dist = hit
        px = shell.x
        py = shell.y
        key = tuple(rect)
        if key in self.destructibles:
            self.destructibles[key] -= shell.damage
            if self.destructibles[key] <= 0:
                self.emit({'t': 'fx', 'kind': 'explosion', 'x': rect[0] + rect[2] / 2, 'y': rect[1] + rect[3] / 2,
                           'r': max(rect[2], rect[3]) * 0.7})
                self.emit({'t': 'destroyed_obstacle', 'rect': list(rect)})
                self.destructibles.pop(key, None)
                self.map_data.raw_obstacles = [o for o in self.map_data.raw_obstacles
                                               if (o.get('x'), o.get('y'), o.get('w'), o.get('h')) != key]
            else:
                self.emit({'t': 'fx', 'kind': 'blocked', 'x': px, 'y': py, 'angle': shell.angle})
        else:
            self.emit({'t': 'fx', 'kind': 'blocked', 'x': px, 'y': py, 'angle': shell.angle})

    def _apply_shell_hit(self, shell, target, now):
        shooter = self._tanks.get(shell.owner)
        turret_center = (target.x + math.cos(target.turret_angle) * 2, target.y + math.sin(target.turret_angle) * 2)
        turret_radius = target.spec.sprite.get('turret', {}).get('l', 26) * 0.5
        dist_to_turret = math.hypot(shell.x - turret_center[0], shell.y - turret_center[1])
        if turret_radius > 0 and dist_to_turret <= turret_radius:
            profile = target.spec.turret_armor
            zone_angle = target.turret_angle
        else:
            profile = target.spec.hull_armor
            zone_angle = target.hull_angle
        base_armor, local_angle, zone = face_armor(profile, (shell.x, shell.y), target.x, target.y, zone_angle)
        angle = shell_to_normal_angle(shell.angle, zone_angle, zone)
        result, mult = resolve_hit(base_armor, shell.penetration, angle, shell.rico_angle)
        kind = {'penetration': 'penetration', 'ricochet': 'ricochet', 'blocked': 'blocked'}[result]
        self.emit({'t': 'fx', 'kind': kind, 'x': shell.x, 'y': shell.y, 'angle': shell.angle})
        if result == 'penetration':
            dmg = shell.damage * mult
            if shell.splash:
                for tank in list(self._tanks.values()):
                    if tank.dead or tank.id == shell.owner:
                        continue
                    d = math.hypot(tank.x - shell.x, tank.y - shell.y)
                    if d <= shell.splash and tank is not target:
                        self._damage(tank, dmg * 0.4 * (1 - d / shell.splash), shell, now)
            killed = self._damage(target, dmg, shell, now)
            if shooter:
                link = self.clients.get(shell.owner)
                if link:
                    link.send({'t': 'hit', 'result': result, 'damage': int(dmg), 'zone': zone})
                elif shell.owner == self.local_id:
                    self.put_host({'t': 'hit', 'result': result, 'damage': int(dmg), 'zone': zone})
            if killed and shooter:
                shooter.kills += 1
                self._add_score(shooter.team)
                self.emit({'t': 'kill', 'killer': shooter.name, 'victim': target.name,
                           'killer_id': shooter.id, 'victim_id': target.id,
                           'weapon': shell.ammo.name})

    def _damage(self, tank, dmg, shell, now):
        killed = tank.take_damage(dmg, now)
        if killed:
            self.emit({'t': 'fx', 'kind': 'explosion', 'x': tank.x, 'y': tank.y, 'r': 80})
            self.wrecks.append({'x': tank.x, 'y': tank.y, 'hull': tank.hull_angle,
                                'vehicle': tank.spec.id, 'until': now + WRECK_DURATION})
            tank.respawn_at = now + RESPAWN_DELAY
            priv = self.priv.get(tank.id)
            if priv and not priv.get('bot'):
                link = self.clients.get(tank.id)
                if link:
                    link.send({'t': 'destroyed', 'respawn_in': RESPAWN_DELAY})
        return killed

    def _add_score(self, team):
        if team in ('red', 'blue'):
            self.scores[team] += 1
        else:
            self.scores['solo'] = self.scores.get('solo', {})

    def _update_wrecks(self, now):
        self.wrecks = [w for w in self.wrecks if w['until'] > now]
    def _update_bots(self, tanks, now):
        for tank in tanks.values():
            priv = self.priv.get(tank.id)
            if not priv or not priv.get('bot'):
                continue
            if tank.dead:
                continue
            enemies = [t for t in tanks.values() if t.id != tank.id and not t.dead
                       and (tank.team == 'solo' or t.team != tank.team)]
            if not enemies:
                tank.controls['throttle'] = 0.0
                tank.controls['fire'] = False
                continue
            target = min(enemies, key=lambda t: math.hypot(t.x - tank.x, t.y - tank.y))
            dist = math.hypot(target.x - tank.x, target.y - tank.y)
            angle_to = math.atan2(target.y - tank.y, target.x - tank.x)
            tank.controls['turret'] = angle_to
            desired_dist = 380.0
            if dist > desired_dist * 1.2:
                turn = math.atan2(math.sin(angle_to - tank.hull_angle), math.cos(angle_to - tank.hull_angle))
                tank.controls['steer'] = max(-1.0, min(1.0, turn * 2.0))
                tank.controls['throttle'] = 1.0 if abs(turn) < 1.2 else 0.3
            elif dist < desired_dist * 0.5:
                tank.controls['throttle'] = -0.4
                tank.controls['steer'] = 0.3
            else:
                tank.controls['throttle'] = 0.2
                tank.controls['steer'] = math.sin(now * 0.7 + hash(tank.id) % 7) * 0.4
            diff = abs((angle_to - tank.turret_angle + math.pi) % (2 * math.pi) - math.pi)
            tank.controls['fire'] = diff < 0.06 and dist < 900

    def _broadcast_sync(self, now):
        tanks = getattr(self, '_tanks', {})
        state = {
            't': 'sync',
            'players': [tank.public_state() for tank in tanks.values()],
            'time_left': max(0.0, MATCH_DURATION - (now - self.match_started)),
            'scores': self._public_scores(),
            'shells': [{'x': round(s.x, 1), 'y': round(s.y, 1), 'angle': round(s.angle, 2),
                        'color': list(s.ammo.color)} for s in self.shells],
            'wrecks': [{'x': w['x'], 'y': w['y'], 'hull': w['hull'], 'vehicle': w['vehicle']} for w in self.wrecks],
        }
        self.emit(state)
        for tank in tanks.values():
            priv = self.priv.get(tank.id)
            if priv and not priv.get('bot'):
                link = self.clients.get(tank.id)
                if link:
                    link.send({'t': 'you', 'id': tank.id, 'hp': tank.hp, 'max_hp': tank.spec.hp,
                               'reload_until': tank.reload_until, 'ammo_counts': dict(tank.ammo_counts),
                               'ammo_index': tank.ammo_index, 'dead': tank.dead,
                               'respawn_at': tank.respawn_at})

    def _public_scores(self):
        scores = {'red': self.scores['red'], 'blue': self.scores['blue']}
        solo = {t.id: t.kills for t in self._tanks.values() if t.team == 'solo'}
        if solo:
            scores['solo'] = solo
        return scores


def shell_to_normal_angle(shell_angle, zone_angle, zone):
    """Угол встречи снаряда с нормалью брони (0° — фронтальное попадание)."""
    if zone == 'front':
        normal = zone_angle
    elif zone == 'rear':
        normal = zone_angle + math.pi
    else:
        side_a = zone_angle + math.pi / 2
        side_b = zone_angle - math.pi / 2
        da = abs((shell_angle - side_a + math.pi) % (2 * math.pi) - math.pi)
        db = abs((shell_angle - side_b + math.pi) % (2 * math.pi) - math.pi)
        normal = side_a if da <= db else side_b
    diff = abs((shell_angle - normal + math.pi) % (2 * math.pi) - math.pi)
    return math.degrees(min(diff, math.pi - diff))


def hmac_compare(a, b):
    import hmac as _hmac
    return _hmac.compare_digest(a.encode('utf-8'), b.encode('ascii'))
