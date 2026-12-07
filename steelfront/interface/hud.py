import math

import pygame

from steelfront.interface.theme import (ACCENT, ACCENT_BRIGHT, BLUE, DANGER, GREEN, PANEL, RED, TEXT,
                                        TEXT_DIM, fonts, text)


class HUD:
    def __init__(self, game):
        self.game = game

    def draw(self, surface, you, players, scores, time_left):
        fonts_dict = fonts()
        w, h = surface.get_size()
        self._draw_bottom_panel(surface, you, fonts_dict, w, h)
        self._draw_top_panel(surface, scores, time_left, fonts_dict, w)
        self._draw_team_lists(surface, players, fonts_dict, w)
        self._draw_killfeed(surface, fonts_dict)
        if you.get('dead'):
            respawn_in = max(0.0, you.get('respawn_at', 0) - self.game.time_monotonic())
            if respawn_in > 0:
                text(surface, f'Уничтожен. Возрождение через {respawn_in:.0f} с', 'title', DANGER,
                     (w // 2, h // 2 - 40), center=True)
            else:
                text(surface, 'Ожидание возрождения...', 'title', TEXT, (w // 2, h // 2 - 40), center=True)
        if self.game.hit_marker > 0:
            self._draw_hit_marker(surface, w, h)
        if self.game.damage_direction is not None:
            self._draw_damage_direction(surface, w, h)
        if self.game.minimap_enabled:
            self._draw_minimap(surface, players, you, w, h)

    def _draw_bottom_panel(self, surface, you, fonts_dict, w, h):
        panel = pygame.Rect(16, h - 92, 330, 76)
        pygame.draw.rect(surface, PANEL, panel, border_radius=8)
        pygame.draw.rect(surface, ACCENT, panel, 2, border_radius=8)
        name = self.game.vehicle_name
        text(surface, name or '—', 'ui', ACCENT_BRIGHT, (panel.x + 12, panel.y + 8))
        hp = max(0, int(you.get('hp', 0)))
        max_hp = max(1, int(you.get('max_hp', 1)))
        text(surface, f'{hp} / {max_hp}', 'small', TEXT, (panel.x + 12, panel.y + 34))
        bar = pygame.Rect(panel.x + 96, panel.y + 36, 210, 14)
        pygame.draw.rect(surface, (20, 20, 20), bar)
        ratio = hp / max_hp
        color = GREEN if ratio > 0.5 else (210, 170, 60) if ratio > 0.25 else RED
        pygame.draw.rect(surface, color, (bar.x, bar.y, int(bar.w * ratio), bar.h))
        pygame.draw.rect(surface, (70, 70, 60), bar, 1)
        reload_ratio = self.game.reload_ratio()
        if reload_ratio < 1.0:
            rbar = pygame.Rect(panel.x + 12, panel.y + 58, 294, 8)
            pygame.draw.rect(surface, (20, 20, 20), rbar)
            pygame.draw.rect(surface, ACCENT, (rbar.x, rbar.y, int(rbar.w * reload_ratio), rbar.h))
        else:
            text(surface, 'Орудие готово', 'tiny', TEXT_DIM, (panel.x + 12, panel.y + 56), shadow=False)
        ammo = pygame.Rect(w - 216, h - 92, 200, 76)
        pygame.draw.rect(surface, PANEL, ammo, border_radius=8)
        pygame.draw.rect(surface, ACCENT, ammo, 2, border_radius=8)
        text(surface, 'Боеприпас', 'small', ACCENT_BRIGHT, (ammo.x + 12, ammo.y + 6))
        ammo_list = self.game.ammo_list
        for i, ammo in enumerate(ammo_list[:3]):
            selected = i == self.game.ammo_index
            color = ACCENT_BRIGHT if selected else TEXT_DIM
            count = self.game.ammo_counts.get(ammo.id, 0)
            prefix = f'{i + 1}. {ammo.short}'
            text(surface, f'{prefix}  x{count}', 'small', color, (ammo.x + 12, ammo.y + 28 + i * 16), shadow=False)

    def _draw_top_panel(self, surface, scores, time_left, fonts_dict, w):
        minutes = int(time_left) // 60
        seconds = int(time_left) % 60
        panel = pygame.Rect(w // 2 - 170, 10, 340, 46)
        pygame.draw.rect(surface, PANEL, panel, border_radius=8)
        pygame.draw.rect(surface, ACCENT, panel, 2, border_radius=8)
        text(surface, f'{minutes}:{seconds:02d}', 'ui', TEXT, (w // 2, panel.centery), center=True)
        red_score = scores.get('red', 0)
        blue_score = scores.get('blue', 0)
        if self.game.game_mode in ('team', 'practice'):
            text(surface, str(red_score), 'title', RED, (panel.x + 60, panel.centery), center=True)
            text(surface, str(blue_score), 'title', BLUE, (panel.right - 60, panel.centery), center=True)
            text(surface, 'Счёт', 'tiny', TEXT_DIM, (panel.x + 12, panel.centery), center=True)
            text(surface, 'Счёт', 'tiny', TEXT_DIM, (panel.right - 12, panel.centery), center=True)
        else:
            kills = self.game.my_kills
            text(surface, 'Свободный бой', 'small', TEXT_DIM, (w // 2, panel.bottom + 12), center=True)
            text(surface, f'Фраги: {kills}', 'small', ACCENT_BRIGHT, (w // 2, panel.bottom + 30), center=True)

    def _draw_team_lists(self, surface, players, fonts_dict, w):
        reds = [p for p in players if p.get('team') == 'red']
        blues = [p for p in players if p.get('team') == 'blue']
        if not reds and not blues:
            return
        for column, group, color in ((0, reds, RED), (1, blues, BLUE)):
            base_x = 16 if column == 0 else w - 236
            pygame.draw.rect(surface, PANEL, (base_x, 64, 220, 22 + 18 * max(1, len(group))), border_radius=6)
            head = 'Красные' if column == 0 else 'Синие'
            text(surface, head, 'small', color, (base_x + 10, 68), shadow=False)
            for i, p in enumerate(group[:8]):
                status = '†' if p.get('dead') else ''
                name = f"{p.get('name', '')[:14]} {status}"
                you_mark = ' <' if p.get('id') == self.game.local_id else ''
                text(surface, f'{name}{you_mark}', 'tiny',
                     TEXT if not p.get('dead') else TEXT_DIM, (base_x + 10, 88 + i * 18), shadow=False)

    def _draw_killfeed(self, surface, fonts_dict):
        y = 66
        now = self.game.time_monotonic()
        for entry in self.game.killfeed:
            if entry['until'] < now:
                continue
            label = fonts_dict['small'].render(entry['text'], True, TEXT)
            rect = label.get_rect()
            bg = pygame.Rect(0, 0, rect.w + 16, rect.h + 6)
            bg.midleft = (16, y + rect.h // 2)
            pygame.draw.rect(surface, (20, 24, 20), bg, border_radius=4)
            surface.blit(label, (bg.x + 8, bg.y + 3))
            y += bg.h + 4

    def _draw_hit_marker(self, surface, w, h):
        cx, cy = w // 2, h // 2
        t = self.game.hit_marker
        color = ACCENT_BRIGHT if self.game.hit_marker_kind == 'pen' else TEXT_DIM
        for dx, dy in ((-1, -1), (1, -1), (-1, 1), (1, 1)):
            r = 14 - (1 - t) * 6
            pygame.draw.line(surface, color,
                             (cx + dx * r, cy + dy * r), (cx + dx * (r - 7), cy + dy * (r - 7)), 3)

    def _draw_damage_direction(self, surface, w, h):
        angle = self.game.damage_direction
        strength = max(0.0, min(1.0, self.game.damage_indicator))
        cx, cy = w // 2, h // 2
        radius = 150
        dx = math.cos(angle) * radius
        dy = math.sin(angle) * radius
        pygame.draw.line(surface, (220, 70, 60), (cx + dx * 0.85, cy + dy * 0.85), (cx + dx, cy + dy),
                         max(2, int(6 * strength)))

    def _draw_minimap(self, surface, players, you, w, h):
        game = self.game
        map_data = game.current_map
        size = 190
        scale = size / max(map_data.width, map_data.height)
        panel = pygame.Rect(w - size - 16, h - size - 108, int(map_data.width * scale), int(map_data.height * scale))
        pygame.draw.rect(surface, (18, 22, 18), panel)
        pygame.draw.rect(surface, ACCENT, panel, 2)
        for obstacle in map_data.raw_obstacles:
            rect = pygame.Rect(panel.x + obstacle['x'] * scale, panel.y + obstacle['y'] * scale,
                               max(2, obstacle['w'] * scale), max(2, obstacle['h'] * scale))
            pygame.draw.rect(surface, (70, 78, 68), rect)
        for p in players:
            if p.get('dead'):
                continue
            color = RED if p.get('team') == 'red' else BLUE if p.get('team') == 'blue' else (230, 200, 90)
            if p.get('id') == game.local_id:
                color = ACCENT_BRIGHT
            pygame.draw.circle(surface, color,
                               (int(panel.x + p['x'] * scale), int(panel.y + p['y'] * scale)), 4)
            turret = p.get('turret', 0.0)
            x = panel.x + p['x'] * scale
            y = panel.y + p['y'] * scale
            pygame.draw.line(surface, color, (x, y),
                             (x + math.cos(turret) * 8, y + math.sin(turret) * 8), 2)
