import os
import queue
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from steelfront.engine.settings import PORT
from steelfront.maps.base import load_map
from steelfront.multiplayer.client import Client
from steelfront.multiplayer.server import Server


def wait_for(q, timeout=5.0):
    deadline = time.monotonic() + timeout
    items = []
    while time.monotonic() < deadline:
        try:
            items.append(q.get(timeout=0.2))
        except queue.Empty:
            if items:
                return items
    return items


def main():
    q_server = queue.Queue(maxsize=5000)
    server = Server(0, q_server, 'Тест', 'пароль', era='wwii', map_id='wwii_eastern_front', mode='team')
    port = server.server_sock.getsockname()[1]
    server.start()
    time.sleep(0.2)

    q_client = queue.Queue(maxsize=5000)
    client = Client('127.0.0.1', port, q_client, 'пароль', era='wwii')
    msgs = wait_for(q_client)
    welcome = next((m for m in msgs if m.get('t') == 'welcome'), None)
    assert welcome, f'welcome expected, got {[m.get("t") for m in msgs]}'
    cid = welcome['id']
    print('handshake + welcome: ok, id =', cid)

    client.send({'t': 'join', 'name': 'Тестер', 'vehicle': 'wwii_t34_85', 'team': 'red'})
    msgs = wait_for(q_client, 3.0)
    spawn = next((m for m in msgs if m.get('t') == 'spawn'), None)
    assert spawn and spawn['tank']['id'] == cid, f'spawn expected: {[m.get("t") for m in msgs]}'
    print('join + spawn: ok')

    client.send({'t': 'controls', 'throttle': 1.0, 'steer': 0.0, 'turret': 0.0, 'fire': False, 'ammo': 0})
    time.sleep(0.6)
    client.send({'t': 'controls', 'throttle': 0.0, 'steer': 0.0, 'turret': 0.0, 'fire': False, 'ammo': 0})
    msgs = wait_for(q_client, 2.0)
    syncs = [m for m in msgs if m.get('t') == 'sync']
    assert syncs, 'sync expected'
    me = next((p for p in syncs[-1]['players'] if p['id'] == cid), None)
    assert me, 'player in sync expected'
    assert me['x'] > 160, f'tank should move right, x={me["x"]}'
    you = next((m for m in msgs if m.get('t') == 'you'), None)
    assert you and 'reload_until' in you, 'private state expected'
    print(f'sync + movement: ok (x={me["x"]}, y={me["y"]})')

    era_error_tested = False
    try:
        Client('127.0.0.1', port, queue.Queue(), 'пароль', era='modern')
    except ConnectionError as exc:
        era_error_tested = 'Эпоха' in str(exc) or 'эпоха' in str(exc)
        print('era gate: ok ->', str(exc)[:70])
    assert era_error_tested, 'modern-era client must be rejected by wwii room'

    auth_fail_tested = False
    try:
        Client('127.0.0.1', port, queue.Queue(), 'неверный пароль', era='wwii')
    except ConnectionError:
        auth_fail_tested = True
        print('password auth: ok (wrong password rejected)')
    assert auth_fail_tested, 'wrong password must be rejected'

    client.stop()
    server.stop()
    print('ALL NETWORK TESTS PASSED')


if __name__ == '__main__':
    main()
