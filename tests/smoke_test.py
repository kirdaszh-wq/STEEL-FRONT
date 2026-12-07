import math
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault('SDL_VIDEODRIVER', 'dummy')
os.environ.setdefault('SDL_AUDIODRIVER', 'dummy')

import pygame  # noqa: E402

pygame.init()
pygame.display.set_mode((100, 100))


def test_catalog():
    from steelfront.vehicles.catalog import load_catalog, vehicles_by_faction
    from steelfront.weapons.ammo import ammo_for
    for era in ('wwii', 'modern'):
        catalog = load_catalog(era)
        assert len(catalog) >= 10, f'{era}: too few vehicles'
        factions = vehicles_by_faction(era)
        assert len(factions) == 6, f'{era}: expected 6 factions, got {list(factions)}'
        for spec in catalog.values():
            ammo = ammo_for(era, spec.ammo_ids())
            assert ammo, f'{spec.id}: no ammo resolved'
            assert spec.hp > 0 and spec.max_speed > 0 and spec.gun['penetration'] > 0
            assert spec.radius >= 16
    print('catalog: ok')


def test_armor_model():
    from steelfront.armor.model import effective_armor, resolve_hit
    pen, rico = 160.0, 70.0
    result, mult = resolve_hit(100.0, pen, 0.0, rico)
    assert result == 'penetration' and mult > 0
    result, mult = resolve_hit(100.0, pen, 80.0, rico)
    assert result == 'ricochet'
    result, mult = resolve_hit(400.0, pen, 0.0, rico)
    assert result == 'blocked'
    assert effective_armor(100.0, 60.0) > 100.0
    print('armor model: ok')


def make_server(mode='team', bots=0):
    from steelfront.maps.base import load_map
    from steelfront.multiplayer.server import Server
    if mode == 'team':
        map_data = load_map('wwii_eastern_front')
    else:
        map_data = load_map('wwii_eastern_front')
    server = Server(0, None, 'test', '', era='wwii', map_id=map_data.id, mode=mode,
                    map_data=map_data, bots=bots)
    return server


def test_tank_combat():
    server = make_server()
    t1 = server._spawn_tank('host', 'Host', 'wwii_tiger_i', 'red')
    t2 = server._spawn_tank('p2', 'Enemy', 'wwii_t34_85', 'blue')
    assert t1 and t2
    t1.x, t1.y = 1300, 1020
    t2.x, t2.y = 1600, 1020
    t1.hull_angle = 0.0
    t1.turret_angle = 0.0
    t1.controls['turret'] = 0.0

    now = time.monotonic()
    for _ in range(20):
        server._tick(now, 0.05)
        now += 0.05
        if server.shells:
            break
        t1.controls['fire'] = True
        if t1.reload_until > now:
            break
    assert server.shells or t2.hp < t2.max_hp, 'shell was not fired'
    fired = bool(server.shells)
    for _ in range(60):
        server._tick(now, 0.05)
        now += 0.05
        if not server.shells:
            break
    assert t2.hp < t2.max_hp, f'shell hit expected, hp={t2.hp}'
    print(f'tank combat: ok (fired={fired}, enemy hp {t2.max_hp} -> {t2.hp})')

    killed = False
    for volley in range(12):
        t1.reload_until = 0.0
        t1.controls['fire'] = True
        now_local = time.monotonic() + volley * 10
        shell = t1.fire(now_local)
        if shell is None:
            continue
        shell.x, shell.y = t2.x - 60, t2.y
        shell.angle = 0.0
        server._apply_shell_hit(shell, t2, now_local)
        if t2.dead:
            killed = True
            break
    assert killed, 'rear shots should destroy T-34'
    print('tank destruction: ok')


def test_side_armor_weaker_than_front():
    from steelfront.armor.model import face_armor
    from steelfront.vehicles.catalog import get_vehicle
    from steelfront.multiplayer.server import shell_to_normal_angle
    spec = get_vehicle('wwii', 'wwii_tiger_i')
    center = (100, 100)
    hit_front = (100 + 30, 100)
    hit_side = (100, 100 + 30)
    armor_f, _, zone_f = face_armor(spec.hull_armor, hit_front, *center, 0.0)
    armor_s, _, zone_s = face_armor(spec.hull_armor, hit_side, *center, 0.0)
    assert zone_f == 'front' and armor_f == 100
    assert zone_s == 'side' and armor_s == 80
    front_ang = shell_to_normal_angle(0.0, 0.0, 'front')
    rear_ang = shell_to_normal_angle(math.pi, 0.0, 'rear')
    assert front_ang < 5 and rear_ang < 5
    print('armor zones: ok')


def test_server_join():
    server = make_server(mode='practice', bots=2)
    server.discovery_running = False
    import threading
    server.server_sock.close()
    server.server_sock = None
    server._tanks = {}
    server._add_bot()
    server._add_bot()
    server._add_bot()
    assert len(server._tanks) == 3
    for _ in range(40):
        server._tick(time.monotonic(), 0.05)
        time.sleep(0.001)
    alive = [t for t in server._tanks.values() if not t.dead]
    assert alive, 'bots should be alive'
    moved = any(abs(t.vel) > 0 or t.controls['fire'] for t in alive)
    assert moved
    print('bot practice: ok')


def test_game_boots():
    from steelfront.game import Game
    game = Game()
    assert game.license_ok, 'source run should skip release check'
    for state in ('menu', 'era', 'faction', 'garage', 'mode', 'room', 'practice_setup',
                  'browser', 'lobby', 'text', 'text_generic'):
        game.state = state
        if state in ('text', 'text_generic'):
            game.text_input = ('name_tmp', 'menu', 15)
            game.name_tmp = ''
        game._draw()
        game.text_input = None
    game.state = 'play'
    game.mode = 'host'
    game.disconnect()
    print('game states render: ok')


def test_battle_flow():
    from steelfront.game import Game
    from steelfront.maps.base import load_map
    game = Game()
    game.profile['name'] = 'Tester'

    def click(idx):
        game.buttons = []
        game._draw()
        game._click(game.buttons[idx].rect.center)

    click(0)
    click(0)
    click(0)
    game._draw()
    click(len(game.buttons) - 1)
    click(2)
    click(2)
    assert game.state == 'play', game.state
    assert game.game_mode == 'practice'

    m = load_map('wwii_eastern_front')
    assert m.speed_factor_at(1300, 930) == 1.3
    assert m.speed_factor_at(1310, 1490) == 0.4

    class Keys:
        def __getitem__(self, key):
            return 1 if key in (pygame.K_w,) else 0

    pygame.key.get_pressed = lambda: Keys()
    pygame.mouse.get_pressed = lambda: (0, 0, 0)
    dust = 0
    for _ in range(200):
        game._process_network()
        game._update(0.016)
        game._draw()
        dust += sum(1 for e in game.effects.effects if e.kind == 'dust')
    assert dust > 0, 'driving should raise dust'
    assert game.you.get('x', 0) > 161, 'tank should move'

    pygame.event.post(pygame.event.Event(pygame.KEYDOWN, {'key': pygame.K_p}))
    game._process_events()
    assert game.paused and game.server.paused
    game._draw()
    pygame.event.post(pygame.event.Event(pygame.KEYDOWN, {'key': pygame.K_p}))
    game._process_events()
    assert not game.paused
    game.disconnect()
    pygame.quit()
    print('battle flow + terrain + pause: ok')


if __name__ == '__main__':
    test_catalog()
    test_armor_model()
    test_tank_combat()
    test_side_armor_weaker_than_front()
    test_server_join()
    test_game_boots()
    test_battle_flow()
    print('ALL SMOKE TESTS PASSED')
