import math
import queue
import time

import pygame

from steelfront.engine.settings import FPS, HEIGHT, MATCH_DURATION, PORT, WIDTH
from steelfront.effects.effects import EffectManager
from steelfront.eras.registry import era_factions, load_eras, load_factions
from steelfront.interface import world_view
from steelfront.interface.garage import draw_garage
from steelfront.interface.hud import HUD
from steelfront.interface.theme import (ACCENT, ACCENT_BRIGHT, BLUE, DANGER, PANEL, RED, TEXT, TEXT_DIM,
                                        Button, fonts, text)
from steelfront.multiplayer.client import Client
from steelfront.multiplayer.discovery import RoomDiscovery
from steelfront.multiplayer.server import Server
from steelfront.progression.stats import load_profile, record_battle, save_profile
from steelfront.release import verify_official_release
from steelfront.util import clamp
from steelfront.vehicles.catalog import get_vehicle, load_catalog, vehicles_by_faction
from steelfront.weapons.ammo import ammo_for
from steelfront.maps.base import load_map, maps_for_era

MENU_BUTTONS = pygame.Rect(0, 0, 380, 56)


class Game:
    def __init__(self):
        pygame.init()
        self.screen = pygame.display.set_mode((WIDTH, HEIGHT))
        pygame.display.set_caption('STEEL FRONT — 2D танковый шутер')
        self.license_ok = verify_official_release()
        self.clock = pygame.time.Clock()
        self.running = True
        self.state = 'menu'
        self.profile = load_profile()
        self.profile.setdefault('era', 'wwii')
        self.eras = load_eras()
        self.factions = load_factions()
        self.era = self.profile.get('era', 'wwii')
        self.faction = self.profile.get('vehicle', '') or None
        self.selected_vehicle = self._restore_vehicle()
        self.mode = 'team'
        self.game_mode = 'team'
        self.room_name_text = 'Комната'
        self.room_password_text = ''
        self.bots_count = 3
        self.map_index = 0
        self.error = ''

        self.net_queue = queue.Queue(maxsize=5000)
        self.server = None
        self.client = None
        self.discovery = None
        self.local_id = None
        self.players = []
        self.scores = {}
        self.time_left = MATCH_DURATION
        self.current_map = None
        self.effects = EffectManager()
        self.hud = HUD(self)
        self.killfeed = []
        self.my_kills = 0
        self.hit_marker = 0.0
        self.hit_marker_kind = 'pen'
        self.damage_direction = None
        self.damage_indicator = 0.0
        self.minimap_enabled = True
        self.paused = False
        self._last_positions = {}
        self._dust_timer = 0.0
        self.camera = [0, 0]
        self.you = {}
        self.ammo_list = []
        self.ammo_counts = {}
        self.ammo_index = 0
        self.reload_until = 0.0
        self.vehicle_name = ''
        self.trigger_held = False
        self.last_controls_sent = 0.0
        self.text_input = None
        self.room_list = []
        self.selected_room = None
        self.join_team = 'red'
        self.battle_recorded = False
        self._mouse_pos = (0, 0)
        self.buttons = []
        self.time_monotonic = time.monotonic

    # ---------- вспомогательное ----------
    def _restore_vehicle(self):
        vehicle_id = self.profile.get('vehicle', '')
        if vehicle_id:
            try:
                spec = get_vehicle(self.era, vehicle_id)
                self.faction = spec.faction
                return spec.id
            except KeyError:
                pass
        return None

    def vehicle_spec(self):
        if not self.selected_vehicle:
            return None
        try:
            return get_vehicle(self.era, self.selected_vehicle)
        except KeyError:
            return None

    def add_kill(self, message):
        self.killfeed.append({'text': message, 'until': time.monotonic() + 6})
        if len(self.killfeed) > 8:
            self.killfeed.pop(0)

    def disconnect(self):
        if self.discovery:
            self.discovery.stop()
            self.discovery = None
        if self.server:
            self.server.stop()
            self.server = None
        if self.client:
            self.client.stop()
            self.client = None
        if not self.battle_recorded and self.local_id and self.state == 'play':
            self.battle_recorded = True
            record_battle(self.profile, self.my_kills, 0)
        self.local_id = None
        self.players = []
        self.you = {}
        self.effects.clear()
        self.killfeed = []
        self.battle_recorded = False
        self.state = 'menu'

    # ---------- сеть ----------
    def send_net(self, obj):
        if self.mode == 'host' and self.server:
            self.server.handle_message(self.local_id, obj)
        elif self.mode == 'client' and self.client:
            self.client.send(obj)

    def start_host(self, discover=True):
        maps = maps_for_era(self.era)
        self.map_index = clamp(self.map_index, 0, len(maps) - 1)
        map_data = maps[self.map_index]
        self.disconnect()
        self.net_queue = queue.Queue(maxsize=5000)
        mode = self.mode
        self.game_mode = mode
        self.server = Server(PORT, self.net_queue, self.room_name_text, self.room_password_text,
                             era=self.era, map_id=map_data.id, mode=mode, map_data=map_data,
                             bots=self.bots_count if mode == 'practice' else 0)
        self.server.discovery_running = discover
        self.mode = 'host'
        self.local_id = 'host'
        spec = self.vehicle_spec()
        team = 'solo' if mode in ('ffa', 'practice') else 'red'
        tank = self.server.set_host_vehicle(self.profile['name'] or 'Хост', spec.id, team)
        self.server.start()
        if not discover:
            self.server.discovery_running = False
        self.current_map = map_data
        self.vehicle_name = spec.name
        self.ammo_list = tank.ammo_types
        self.ammo_counts = dict(tank.ammo_counts)
        self.you = dict(tank.public_state())
        self.you['respawn_at'] = 0.0
        self.state = 'play'
        self.battle_recorded = False

    def start_client(self, address, password=''):
        host, _, port = address.partition(':')
        try:
            port = int(port or PORT)
        except ValueError:
            port = PORT
        self.error = ''
        self.state = 'connecting'
        room_era = self.selected_room.get('era', self.era) if self.selected_room else self.era
        self.era = room_era
        try:
            self.disconnect()
            self.net_queue = queue.Queue(maxsize=5000)
            self.client = Client(host, port, self.net_queue, password, era=room_era)
        except (OSError, ConnectionError, ValueError) as exc:
            self.client = None
            self.state = 'browser'
            self.error = f'Не удалось подключиться: {exc}'
            return
        self.mode = 'client'
        self.battle_recorded = False

    # ---------- главный цикл ----------
    def run(self):
        while self.running:
            dt = self.clock.tick(FPS) / 1000.0
            dt = min(dt, 0.1)
            self._process_network()
            self._process_events()
            self._update(dt)
            self._draw()
            pygame.display.flip()
        self.disconnect()
        pygame.quit()

    def _process_network(self):
        while True:
            try:
                msg = self.net_queue.get_nowait()
            except queue.Empty:
                break
            self._handle_net(msg)

    def _handle_net(self, msg):
        t = msg.get('t')
        if t == 'sync':
            self.players = msg.get('players', [])
            self.scores = msg.get('scores', {})
            self.time_left = msg.get('time_left', 0.0)
            for player in self.players:
                if player.get('id') == self.local_id:
                    self.you.update(player)
        elif t == 'fx':
            self.effects.add_message(msg)
        elif t == 'shells':
            pass
        elif t == 'you':
            self.you.update(msg)
            if 'ammo_counts' in msg:
                self.ammo_counts = dict(msg['ammo_counts'])
            if 'ammo_index' in msg:
                self.ammo_index = msg['ammo_index']
            if 'reload_until' in msg:
                self.reload_until = msg['reload_until']
        elif t == 'kill':
            self.add_kill(f"{msg.get('killer', '?')} уничтожил {msg.get('victim', '?')} ({msg.get('weapon', '')})")
            if msg.get('killer_id') == self.local_id:
                self.my_kills += 1
        elif t == 'hit':
            self.hit_marker = 1.0
            self.hit_marker_kind = 'pen' if msg.get('result') == 'penetration' else 'fail'
        elif t == 'destroyed':
            self.add_kill('Ваш танк уничтожен')
        elif t == 'spawn':
            tank = msg.get('tank', {})
            if tank.get('id') == self.local_id:
                self.you.update(tank)
        elif t == 'welcome':
            self.local_id = msg.get('id')
            self.game_mode = msg.get('game_mode', self.game_mode)
            self.current_map = load_map(msg.get('map'))
            self.time_left = msg.get('match_duration', MATCH_DURATION)
            self.players = msg.get('players', [])
            self.state = 'lobby'
            self.error = ''
        elif t == 'remove':
            pid = msg.get('id')
            self.players = [p for p in self.players if p.get('id') != pid]
        elif t == 'destroyed_obstacle':
            if self.current_map:
                rect = tuple(msg.get('rect', []))
                self.current_map.raw_obstacles = [o for o in self.current_map.raw_obstacles
                                                  if (o.get('x'), o.get('y'), o.get('w'), o.get('h')) != rect]
        elif t in ('license_error', 'version_error', 'era_error', 'auth_error', 'vehicle_error', 'security_notice'):
            self.error = str(msg.get('message') or msg.get('error') or msg.get('reason') or 'Отказ сервера')
            if self.client:
                self.client.stop()
                self.client = None
            self.state = 'browser' if t != 'vehicle_error' else 'lobby'

    def _process_events(self):
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                self.running = False
            elif event.type == pygame.KEYDOWN:
                self._key_down(event)
            elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                self._click(event.pos)
            elif event.type == pygame.MOUSEWHEEL and self.state == 'garage':
                pass
            if event.type in (pygame.MOUSEBUTTONDOWN, pygame.MOUSEMOTION):
                self._mouse_pos = pygame.mouse.get_pos()

    def _key_down(self, event):
        if self.text_input is not None:
            attr, next_state, limit = self.text_input
            if event.key == pygame.K_RETURN:
                value = getattr(self, attr).strip()
                if value or attr != 'profile_name_tmp':
                    self.text_input = None
                    self.state = next_state
            elif event.key == pygame.K_ESCAPE:
                self.text_input = None
                self.state = next_state
            elif event.key == pygame.K_BACKSPACE:
                setattr(self, attr, getattr(self, attr)[:-1])
            elif event.unicode and event.unicode.isprintable() and len(getattr(self, attr)) < limit:
                setattr(self, attr, getattr(self, attr) + event.unicode)
            return
        if self.state == 'play':
            if event.key == pygame.K_ESCAPE:
                self.disconnect()
            elif event.key == pygame.K_p and self.mode == 'host' and self.game_mode == 'practice':
                self.paused = not self.paused
                if self.server:
                    self.server.paused = self.paused
            elif event.key == pygame.K_TAB:
                self.minimap_enabled = not self.minimap_enabled
            elif pygame.K_1 <= event.key <= pygame.K_9:
                idx = event.key - pygame.K_1
                if idx < len(self.ammo_list):
                    self.ammo_index = idx
        elif self.state == 'menu' and event.key == pygame.K_ESCAPE:
            self.running = False

    def _click(self, pos):
        for button in self.buttons:
            if button.rect.collidepoint(pos):
                if button.enabled:
                    button.action()
                return

    def _update(self, dt):
        self.effects.update(dt)
        self.hit_marker = max(0.0, self.hit_marker - dt * 1.6)
        self.damage_indicator = max(0.0, self.damage_indicator - dt)
        now = time.monotonic()
        if self.state == 'play':
            if self.paused:
                return
            self._spawn_dust(dt)
            self._send_controls(now)
            self._update_camera()

    def _spawn_dust(self, dt):
        self._dust_timer -= dt
        if self._dust_timer > 0:
            return
        self._dust_timer = 0.07
        positions = {}
        if self.you and not self.you.get('dead'):
            positions[self.local_id] = (self.you.get('x', 0), self.you.get('y', 0))
        for player in self.players:
            pid = player.get('id')
            if pid and not player.get('dead'):
                positions[pid] = (player.get('x', 0), player.get('y', 0))
        for pid, (x, y) in positions.items():
            last = self._last_positions.get(pid)
            if last is None:
                continue
            moved = math.hypot(x - last[0], y - last[1])
            if moved < 1.0:
                continue
            angle = math.atan2(y - last[1], x - last[0])
            bx = x - math.cos(angle) * 26
            by = y - math.sin(angle) * 26
            self.effects.add('dust', bx, by, ttl=0.55)
        self._last_positions = positions

    def _send_controls(self, now):
        if self.mode not in ('host', 'client') or not self.you:
            return
        if now - self.last_controls_sent < 0.05:
            return
        self.last_controls_sent = now
        if self.mode == 'host' and self.server:
            tank = self.server._tanks.get(self.local_id)
            if tank:
                self.reload_until = tank.reload_until
                self.ammo_counts = dict(tank.ammo_counts)
        keys = pygame.key.get_pressed()
        throttle = 0.0
        if keys[pygame.K_w] or keys[pygame.K_UP]:
            throttle += 1.0
        if keys[pygame.K_s] or keys[pygame.K_DOWN]:
            throttle -= 1.0
        steer = 0.0
        if keys[pygame.K_a] or keys[pygame.K_LEFT]:
            steer -= 1.0
        if keys[pygame.K_d] or keys[pygame.K_RIGHT]:
            steer += 1.0
        mx, my = pygame.mouse.get_pos()
        world_x = mx + self.camera[0]
        world_y = my + self.camera[1]
        turret = math.atan2(world_y - self.you.get('y', 0), world_x - self.you.get('x', 0))
        if not self.you.get('dead'):
            self.send_net({'t': 'controls', 'throttle': throttle, 'steer': steer,
                           'turret': turret, 'fire': bool(pygame.mouse.get_pressed()[0]),
                           'ammo': self.ammo_index})
        else:
            self.send_net({'t': 'controls', 'throttle': 0, 'steer': 0, 'turret': turret, 'fire': False,
                           'ammo': self.ammo_index})

    def _update_camera(self):
        target_x = self.you.get('x', 0) - WIDTH / 2
        target_y = self.you.get('y', 0) - HEIGHT / 2
        if self.current_map:
            target_x = clamp(target_x, 0, max(0, self.current_map.width - WIDTH))
            target_y = clamp(target_y, 0, max(0, self.current_map.height - HEIGHT))
        self.camera[0] += (target_x - self.camera[0]) * 0.18
        self.camera[1] += (target_y - self.camera[1]) * 0.18

    def reload_ratio(self):
        if not self.you:
            return 1.0
        spec = self.vehicle_spec()
        if spec is None:
            return 1.0
        tank = self.server._tanks.get(self.local_id) if self.server else None
        if tank:
            remaining = tank.reload_until - time.monotonic()
            total = spec.gun.get('reload', 5.0)
            return clamp(1.0 - remaining / max(0.1, total), 0.0, 1.0)
        client_reload = self.you.get('reload_until', 0.0)
        remaining = client_reload - time.monotonic()
        if remaining <= 0:
            return 1.0
        return clamp(1.0 - remaining / spec.gun.get('reload', 5.0), 0.0, 1.0)

    # ---------- отрисовка ----------
    def _draw(self):
        self.buttons = []
        getattr(self, f"_draw_{self.state}", self._draw_menu)()

    def _draw_menu(self):
        surface = self.screen
        surface.fill((20, 24, 20))
        w, h = surface.get_size()
        text(surface, 'STEEL FRONT', 'big', ACCENT_BRIGHT, (w // 2, 120), center=True)
        text(surface, '2D танковый шутер · Вторая мировая и современность', 'small', TEXT_DIM,
             (w // 2, 170), center=True)
        nick = self.profile['name'] or 'Задайте ник'
        text(surface, f'Ник: {nick} (изменить: N)', 'ui', TEXT, (w // 2, 220), center=True)
        stats = self.profile
        text(surface, f"Боёв: {stats.get('battles', 0)}   Фрагов: {stats.get('kills', 0)}   Лучший бой: {stats.get('best_kills', 0)}",
             'small', TEXT_DIM, (w // 2, 248), center=True)
        buttons = [
            Button((w // 2 - 190, 300, 380, 56), 'Играть', lambda: self._goto('era')),
            Button((w // 2 - 190, 370, 380, 56), 'Ангар', self._goto_garage),
            Button((w // 2 - 190, 440, 380, 56), 'Поиск комнат (LAN)', self._goto_browser),
            Button((w // 2 - 190, 510, 380, 56), 'Выход', lambda: setattr(self, 'running', False)),
        ]
        self._draw_buttons(surface, buttons)
        if self.error:
            text(surface, self.error, 'small', DANGER, (w // 2, 600), center=True)

    def _goto(self, state):
        self.error = ''
        if state == 'era' and not self.profile['name']:
            self.text_input = ('name_tmp', 'menu', 15)
            self.name_tmp = self.profile['name']
            self.state = 'text'
            return
        self.state = state

    def _goto_garage(self):
        if not self.profile['name']:
            self.text_input = ('name_tmp', 'garage', 15)
            self.name_tmp = self.profile['name']
            self.state = 'text'
            return
        if not self.faction:
            self.state = 'era'
        else:
            self.state = 'garage'

    def _goto_browser(self):
        if not self.profile['name']:
            self.text_input = ('name_tmp', 'menu', 15)
            self.name_tmp = self.profile['name']
            self.state = 'text'
            return
        self.discovery = RoomDiscovery()
        try:
            self.discovery.start()
        except OSError as exc:
            self.error = f'Не удалось запустить поиск: {exc}'
        self.room_list = []
        self.state = 'browser'

    def _draw_text(self):
        surface = self.screen
        surface.fill((20, 24, 20))
        attr, next_state, limit = self.text_input
        w, h = surface.get_size()
        text(surface, 'Введите ник', 'title', ACCENT_BRIGHT, (w // 2, 240), center=True)
        box = pygame.Rect(w // 2 - 180, 300, 360, 52)
        pygame.draw.rect(surface, PANEL, box, border_radius=6)
        pygame.draw.rect(surface, ACCENT, box, 2, border_radius=6)
        value = getattr(self, attr, '')
        label = value + ('|' if (int(time.monotonic() * 2) % 2) else '')
        text(surface, label or '...', 'ui', TEXT, box.center, center=True)
        text(surface, 'Enter — подтвердить, Esc — отмена', 'small', TEXT_DIM, (w // 2, 380), center=True)

    def _draw_era(self):
        surface = self.screen
        surface.fill((20, 24, 20))
        w, h = surface.get_size()
        text(surface, 'Выберите эпоху', 'title', ACCENT_BRIGHT, (w // 2, 140), center=True)
        buttons = []
        for i, (era_id, era) in enumerate(self.eras.items()):
            buttons.append(Button((w // 2 - 260, 220 + i * 90, 520, 70), era['name'],
                                  lambda eid=era_id: self._choose_era(eid), hint=era.get('description', '')))
        buttons.append(Button((w // 2 - 130, h - 90, 260, 48), 'Назад', lambda: self._goto('menu')))
        self._draw_buttons(surface, buttons)

    def _choose_era(self, era_id):
        self.era = era_id
        self.profile['era'] = era_id
        save_profile(self.profile)
        self.selected_vehicle = None
        self.state = 'faction'

    def _draw_faction(self):
        surface = self.screen
        surface.fill((20, 24, 20))
        w, h = surface.get_size()
        text(surface, f'{self.eras[self.era]["name"]} — выберите государство', 'title', ACCENT_BRIGHT,
             (w // 2, 110), center=True)
        pairs = era_factions(self.factions, self.era)
        buttons = []
        per_row = 3
        for i, (fid, faction) in enumerate(pairs):
            col = i % per_row
            row = i // per_row
            buttons.append(Button((w // 2 - 410 + col * 280, 180 + row * 110, 260, 90),
                                  faction['name'], lambda f=fid: self._choose_faction(f)))
        buttons.append(Button((w // 2 - 130, h - 90, 260, 48), 'Назад', lambda: setattr(self, 'state', 'era')))
        self._draw_buttons(surface, buttons)

    def _choose_faction(self, faction_id):
        self.faction = faction_id
        vehicles = vehicles_by_faction(self.era).get(faction_id, [])
        if vehicles and not self._vehicle_in_faction(self.selected_vehicle):
            self.selected_vehicle = vehicles[0].id
        self.state = 'garage'

    def _vehicle_in_faction(self, vehicle_id):
        if not vehicle_id:
            return False
        try:
            return get_vehicle(self.era, vehicle_id).faction == self.faction
        except KeyError:
            return False

    def _draw_garage(self):
        surface = self.screen
        surface.fill((20, 24, 20))
        w, h = surface.get_size()
        text(surface, 'Ангар', 'title', ACCENT_BRIGHT, (w // 2, 50), center=True)
        vehicles = vehicles_by_faction(self.era).get(self.faction, [])
        if not vehicles:
            self.state = 'faction'
            return
        list_rect = pygame.Rect(40, 100, 330, h - 220)
        pygame.draw.rect(surface, PANEL, list_rect, border_radius=8)
        pygame.draw.rect(surface, ACCENT, list_rect, 2, border_radius=8)
        for i, vehicle in enumerate(vehicles[:10]):
            item = pygame.Rect(list_rect.x + 10, list_rect.y + 10 + i * 64, list_rect.w - 20, 56)
            selected = vehicle.id == self.selected_vehicle
            color = ACCENT if selected else (46, 54, 46)
            pygame.draw.rect(surface, color, item, border_radius=6)
            label_color = (24, 22, 16) if selected else TEXT
            text(surface, vehicle.name, 'ui', label_color, (item.x + 12, item.y + 6), shadow=not selected)
            text(surface, f'{vehicle.cls} · {vehicle.year}', 'tiny', label_color,
                 (item.x + 12, item.y + 32), shadow=not selected)
            item_btn = Button(item, '', lambda v=vehicle: self._select_vehicle(v))
            item_btn.enabled = True
            item_btn.hover = item.collidepoint(self._mouse_pos)
            self.buttons.append(item_btn)
        spec = self.vehicle_spec()
        if spec:
            colors = self.factions.get(spec.faction, {}).get('colors')
            preview_rect = pygame.Rect(410, 100, w - 470, h - 230)
            pygame.draw.rect(surface, PANEL, preview_rect, border_radius=8)
            pygame.draw.rect(surface, (70, 76, 66), preview_rect, 2, border_radius=8)
            draw_garage(surface, spec, colors, preview_rect)
        buttons = [
            Button((40, h - 100, 200, 52), 'Назад', lambda: setattr(self, 'state', 'faction')),
            Button((w - 260, h - 100, 220, 52), 'Выбрать технику', self._vehicle_selected),
        ]
        self._draw_buttons(surface, buttons)

    def _select_vehicle(self, vehicle):
        self.selected_vehicle = vehicle.id
        self.profile['vehicle'] = vehicle.id
        save_profile(self.profile)

    def _vehicle_selected(self):
        if not self.selected_vehicle:
            self.error = 'Выберите технику'
            return
        self.error = ''
        self.state = 'mode'

    def _draw_mode(self):
        surface = self.screen
        surface.fill((20, 24, 20))
        w, h = surface.get_size()
        text(surface, 'Режим игры', 'title', ACCENT_BRIGHT, (w // 2, 120), center=True)
        buttons = [
            Button((w // 2 - 220, 200, 440, 60), 'Командный бой', lambda: self._choose_mode('team')),
            Button((w // 2 - 220, 280, 440, 60), 'Свободный бой', lambda: self._choose_mode('ffa')),
            Button((w // 2 - 220, 360, 440, 60), 'Тренировка с ботами', lambda: self._choose_mode('practice')),
            Button((w // 2 - 130, h - 90, 260, 48), 'Назад', lambda: setattr(self, 'state', 'garage')),
        ]
        self._draw_buttons(surface, buttons)

    def _choose_mode(self, mode):
        self.mode = mode
        self.game_mode = mode
        if mode == 'practice':
            self.state = 'practice_setup'
        else:
            self.state = 'room'

    def _draw_room(self):
        surface = self.screen
        surface.fill((20, 24, 20))
        w, h = surface.get_size()
        text(surface, 'Создание комнаты', 'title', ACCENT_BRIGHT, (w // 2, 120), center=True)
        maps = maps_for_era(self.era)
        rows = [
            ('Название комнаты', 'room_name_text', 'room_name'),
            ('Пароль (пусто — без пароля)', 'room_password_text', 'room_password'),
        ]
        y = 200
        for label, attr, kind in rows:
            text(surface, label, 'small', TEXT_DIM, (w // 2 - 250, y))
            box = pygame.Rect(w // 2 - 250, y + 26, 500, 46)
            pygame.draw.rect(surface, PANEL, box, border_radius=6)
            pygame.draw.rect(surface, ACCENT, box, 2, border_radius=6)
            value = getattr(self, attr) or ('...' if kind == 'room_password' else '')
            text(surface, value, 'ui', TEXT, (box.x + 12, box.y + 10))
            self.buttons.append(Button(box, '', lambda a=attr, n='room', l=32: self._begin_text_input(a, n, l)))
            self.buttons[-1].hover = box.collidepoint(self._mouse_pos)
            y += 92
        map_data = maps[self.map_index % len(maps)]
        text(surface, f'Карта: {map_data.name}  (M — сменить)', 'ui', TEXT, (w // 2 - 250, y + 4))
        buttons = [
            Button((w // 2 - 220, h - 140, 440, 56), 'Создать комнату', self._create_room),
            Button((w // 2 - 130, h - 70, 260, 48), 'Назад', lambda: setattr(self, 'state', 'mode')),
        ]
        self._draw_buttons(surface, buttons)

    def _draw_practice_setup(self):
        surface = self.screen
        surface.fill((20, 24, 20))
        w, h = surface.get_size()
        text(surface, 'Тренировка', 'title', ACCENT_BRIGHT, (w // 2, 120), center=True)
        text(surface, f'Ботов: {self.bots_count}   (+/-)', 'ui', TEXT, (w // 2, 220), center=True)
        buttons = [
            Button((w // 2 - 260, 280, 200, 56), '-', lambda: self._change_bots(-1)),
            Button((w // 2 + 60, 280, 200, 56), '+', lambda: self._change_bots(1)),
            Button((w // 2 - 220, 400, 440, 56), 'Начать тренировку', self._create_room),
            Button((w // 2 - 130, h - 90, 260, 48), 'Назад', lambda: setattr(self, 'state', 'mode')),
        ]
        self._draw_buttons(surface, buttons)

    def _change_bots(self, delta):
        self.bots_count = max(1, min(8, self.bots_count + delta))

    def _begin_text_input(self, attr, next_state, limit):
        self.text_input = (attr, next_state, limit)
        self.state = 'text_generic'

    def _create_room(self):
        maps = maps_for_era(self.era)
        self.map_index = self.map_index % len(maps)
        self.start_host(discover=self.mode != 'practice')

    def _draw_browser(self):
        surface = self.screen
        surface.fill((20, 24, 20))
        w, h = surface.get_size()
        text(surface, 'Комнаты в локальной сети', 'title', ACCENT_BRIGHT, (w // 2, 90), center=True)
        if self.discovery:
            self.room_list = self.discovery.list_rooms()
        y = 160
        for room in self.room_list[:8]:
            item = pygame.Rect(w // 2 - 340, y, 680, 56)
            locked = ' 🔒' if room['locked'] else ''
            label = f"{room['name']}{locked}  ·  {room['host']}  ·  {room['players']} чел.  ·  {self.eras.get(room['era'], {}).get('name', room['era'])}  ·  {room['game_mode']}"
            pygame.draw.rect(surface, PANEL, item, border_radius=6)
            pygame.draw.rect(surface, ACCENT, item, 2, border_radius=6)
            text(surface, label, 'ui', TEXT, (item.x + 16, item.y + 14))
            self.buttons.append(Button(item, '', lambda r=room: self._choose_room(r)))
            self.buttons[-1].hover = item.collidepoint(self._mouse_pos)
            y += 66
        buttons = [
            Button((w // 2 - 130, h - 90, 260, 48), 'Назад', self._close_browser),
            Button((w // 2 - 130, h - 150, 260, 48), 'Подключиться по IP', self._begin_ip_input),
        ]
        if self.error:
            text(surface, self.error, 'small', DANGER, (w // 2, h - 200), center=True)
        self._draw_buttons(surface, buttons)

    def _close_browser(self):
        if self.discovery:
            self.discovery.stop()
            self.discovery = None
        self.state = 'menu'

    def _begin_ip_input(self):
        self.text_input = ('ip_text', 'browser', 40)
        self.ip_text = ''
        self.state = 'text_generic'

    def _choose_room(self, room):
        self.selected_room = room
        if room['locked']:
            self.text_input = ('join_password_text', 'join_password', 32)
            self.join_password_text = ''
            self.state = 'text_generic_join'
        else:
            self._join_selected()

    def _join_selected(self):
        room = self.selected_room
        if not room:
            return
        self.start_client(f"{room['address']}:{room['port']}", self.join_password_text)

    def _draw_text_generic(self):
        surface = self.screen
        surface.fill((20, 24, 20))
        attr, next_state, limit = self.text_input
        w, h = surface.get_size()
        titles = {'room_name': 'Название комнаты', 'room_password': 'Пароль комнаты', 'ip_text': 'Адрес сервера (host:port)'}
        text(surface, titles.get(attr, 'Ввод'), 'title', ACCENT_BRIGHT, (w // 2, 240), center=True)
        box = pygame.Rect(w // 2 - 200, 300, 400, 52)
        pygame.draw.rect(surface, PANEL, box, border_radius=6)
        pygame.draw.rect(surface, ACCENT, box, 2, border_radius=6)
        value = getattr(self, attr, '')
        text(surface, value + '|', 'ui', TEXT, box.center, center=True)
        text(surface, 'Enter — подтвердить, Esc — отмена', 'small', TEXT_DIM, (w // 2, 380), center=True)

    def _draw_text_generic_join(self):
        self._draw_text_generic()

    def _draw_lobby(self):
        surface = self.screen
        surface.fill((20, 24, 20))
        w, h = surface.get_size()
        era_name = self.eras.get(self.era, {}).get('name', self.era)
        text(surface, f'Комната: {self.selected_room["name"] if self.selected_room else "сервер"}  ·  {era_name}',
             'title', ACCENT_BRIGHT, (w // 2, 60), center=True)
        vehicles_by = vehicles_by_faction(self.era)
        factions = era_factions(self.factions, self.era)
        list_rect = pygame.Rect(40, 110, 340, h - 230)
        pygame.draw.rect(surface, PANEL, list_rect, border_radius=8)
        pygame.draw.rect(surface, ACCENT, list_rect, 2, border_radius=8)
        y = list_rect.y + 8
        for fid, faction in factions:
            text(surface, faction['name'], 'small', ACCENT, (list_rect.x + 12, y))
            y += 24
            for vehicle in vehicles_by.get(fid, [])[:5]:
                item = pygame.Rect(list_rect.x + 10, y, list_rect.w - 20, 40)
                selected = vehicle.id == self.selected_vehicle
                pygame.draw.rect(surface, ACCENT if selected else (46, 54, 46), item, border_radius=6)
                color = (24, 22, 16) if selected else TEXT
                text(surface, vehicle.name, 'small', color, (item.x + 10, item.y + 8), shadow=not selected)
                self.buttons.append(Button(item, '', lambda v=vehicle: self._select_vehicle(v)))
                self.buttons[-1].hover = item.collidepoint(self._mouse_pos)
                y += 46
        spec = self.vehicle_spec()
        if spec:
            colors = self.factions.get(spec.faction, {}).get('colors')
            preview_rect = pygame.Rect(410, 110, w - 470, h - 260)
            pygame.draw.rect(surface, PANEL, preview_rect, border_radius=8)
            draw_garage(surface, spec, colors, preview_rect)
        if self.selected_room and self.selected_room.get('game_mode') in ('team', 'practice'):
            team_buttons = [
                Button((w - 520, h - 150, 230, 48), 'За красных', lambda: self._join_room('red')),
                Button((w - 270, h - 150, 230, 48), 'За синих', lambda: self._join_room('blue')),
            ]
        else:
            team_buttons = [Button((w - 400, h - 150, 360, 48), 'В бой', lambda: self._join_room('solo'))]
        buttons = team_buttons + [Button((40, h - 100, 200, 52), 'Отключиться', self.disconnect)]
        self._draw_buttons(surface, buttons)

    def _join_room(self, team):
        if not self.selected_vehicle:
            self.error = 'Выберите технику'
            return
        self.join_team = team
        spec = self.vehicle_spec()
        self.send_net({'t': 'join', 'name': self.profile['name'] or 'Игрок',
                       'vehicle': spec.id, 'team': team})
        self.vehicle_name = spec.name
        self.ammo_list = ammo_for(self.era, spec.ammo_ids())
        self.state = 'play'
        self.battle_recorded = False

    def _draw_connecting(self):
        surface = self.screen
        surface.fill((20, 24, 20))
        w, h = surface.get_size()
        text(surface, 'Подключение...', 'title', ACCENT_BRIGHT, (w // 2, h // 2 - 40), center=True)
        text(surface, 'Esc — отмена', 'small', TEXT_DIM, (w // 2, h // 2 + 20), center=True)
        if self.error:
            text(surface, self.error, 'small', DANGER, (w // 2, h // 2 + 60), center=True)

    def _draw_license_error(self):
        surface = self.screen
        surface.fill((16, 18, 16))
        w, h = surface.get_size()
        text(surface, 'STEEL FRONT', 'big', ACCENT_BRIGHT, (w // 2, 235), center=True)
        text(surface, 'Не пройдена проверка release.json. Установите лицензионную версию игры.',
             'ui', DANGER, (w // 2, 340), center=True)
        text(surface, 'Нажмите Q для выхода.', 'small', TEXT_DIM, (w // 2, 400), center=True)

    def _draw_play(self):
        surface = self.screen
        if self.current_map is None:
            surface.fill((20, 24, 20))
            return
        world_view.draw_ground(surface, self.current_map, self.camera)
        world_view.draw_obstacles(surface, self.current_map, self.camera)
        catalog = load_catalog(self.era)
        wrecks = [{'x': p['x'], 'y': p['y'], 'hull': p.get('hull', 0), 'vehicle': p.get('vehicle')}
                  for p in self.players if p.get('dead')]
        world_view.draw_wrecks(surface, wrecks, catalog, self.factions, self.camera)
        for player in self.players:
            if player.get('id') == self.local_id:
                continue
            spec = catalog.get(player.get('vehicle'))
            if spec is None:
                continue
            colors = self.factions.get(spec.faction, {}).get('colors')
            marker = RED if player.get('team') == 'red' else BLUE if player.get('team') == 'blue' else (230, 200, 90)
            world_view.draw_tank(surface, player, spec, colors, self.camera, marker=marker)
        me = next((p for p in self.players if p.get('id') == self.local_id), None)
        spec = self.vehicle_spec()
        if me and spec and not me.get('dead'):
            colors = self.factions.get(spec.faction, {}).get('colors')
            world_view.draw_tank(surface, me, spec, colors, self.camera, marker=ACCENT_BRIGHT)
            mx, my = pygame.mouse.get_pos()
            world = (mx + self.camera[0], my + self.camera[1])
            world_view.draw_range_indicator(surface, me, world, self.camera)
        if self.server:
            shells = self.server.shells
            shell_states = [{'x': s.x, 'y': s.y, 'angle': s.angle, 'color': list(s.ammo.color)} for s in shells]
            world_view.draw_shells(surface, shell_states, self.camera)
        self.effects.draw(surface, self.camera)
        you_state = dict(self.you)
        if self.you.get('respawn_at'):
            you_state['respawn_at'] = self.you['respawn_at']
        self.hud.draw(surface, you_state, self.players, self.scores, self.time_left)
        if self.error:
            text(surface, self.error, 'small', DANGER, (WIDTH // 2, 70), center=True)
        if self.paused:
            overlay = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
            overlay.fill((10, 12, 10, 140))
            surface.blit(overlay, (0, 0))
            text(surface, 'ПАУЗА', 'title', ACCENT_BRIGHT, (WIDTH // 2, HEIGHT // 2 - 20), center=True)
            text(surface, 'P — продолжить, Esc — выход в меню', 'small', TEXT, (WIDTH // 2, HEIGHT // 2 + 26), center=True)

    # ---------- вспомогательные UI ----------
    def _draw_buttons(self, surface, buttons):
        for button in buttons:
            button.hover = button.rect.collidepoint(self._mouse_pos)
            button.draw(surface, fonts())
            self.buttons.append(button)


def main():
    game = Game()
    if not game.license_ok:
        game.state = 'license_error'
        while game.running:
            dt = game.clock.tick(FPS) / 1000.0
            for event in pygame.event.get():
                if event.type == pygame.QUIT or (event.type == pygame.KEYDOWN and event.key == pygame.K_q):
                    game.running = False
            game._draw()
            pygame.display.flip()
        pygame.quit()
        return
    game.run()
