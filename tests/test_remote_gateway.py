"""Remote gateway (server/remote_gateway.py, fork 2026-12-18): the OpenOrbit client plays on this server through one HTTP(S) port.

- /api/info and /api/saves: the server's saves are listed (no accounts yet);
- /api/join: the server password, the save is added to the game server with the management key (POST /local/add), /api/leave releases it;
- /web8090/...: the web login is passed through with its cookies and redirects;
- /ws/game: a WebSocket bridged to the game port, both ways (websocket.py on both ends).
Fake game and web servers on free ports stand for game.py and web.py.
"""
import json, os, socket, sys, tempfile, threading, unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'server'))
if not os.environ.get('OO_SAVE_DIR'):
    _T = tempfile.mkdtemp(prefix='oo_gw_')
    os.environ['OO_SAVE_DIR'], os.environ['OO_LOG_DIR'] = os.path.join(_T, 'save'), os.path.join(_T, 'logs')

import remote_gateway as GW      # noqa: E402
import websocket as WS           # noqa: E402


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


OPENER = build_opener(ProxyHandler({}), _NoRedirect)
CALLS = []


class FakeGame(BaseHTTPRequestHandler):
    """game.py's local management API (multiplayer.add_local / remove_local)."""
    def log_message(self, *a):
        pass

    def do_POST(self):
        b = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        CALLS.append((self.path, b))
        out = {'session': 'S' * 24, 'uid': 2100000001, 'ongoing': False} if self.path == '/local/add' else {'ok': True}
        data = json.dumps(out).encode()
        self.send_response(200)
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)


class FakeWeb(BaseHTTPRequestHandler):
    """web.py: a page with a cookie, and a redirect."""
    def log_message(self, *a):
        pass

    def do_GET(self):
        if self.path.startswith('/go'):
            self.send_response(302)
            self.send_header('Location', 'http://127.0.0.1:8090/next')
            self.send_header('Content-Length', '0')
            self.end_headers()
            return
        data = ('page %s cookie=%s' % (self.path, self.headers.get('Cookie'))).encode()
        self.send_response(200)
        self.send_header('Set-Cookie', 'dosid=abc')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def http_server(handler):
    s = ThreadingHTTPServer(('127.0.0.1', 0), handler)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s


def echo_server():
    """The game port: echoes what it receives, upper-cased."""
    ls = socket.socket()
    ls.bind(('127.0.0.1', 0))
    ls.listen()

    def run():
        while True:
            c, _ = ls.accept()

            def one(c=c):
                while True:
                    d = c.recv(4096)
                    if not d:
                        break
                    c.sendall(d.upper())
                c.close()
            threading.Thread(target=one, daemon=True).start()
    threading.Thread(target=run, daemon=True).start()
    return ls.getsockname()[1]


class Gateway(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.saves = tempfile.mkdtemp(prefix='oo_gw_saves_')
        for slot, name, lv in (('mdluffy', 'MDLuffy', 12), ('alt', 'Alt', 3)):
            os.makedirs(os.path.join(cls.saves, slot))
            with open(os.path.join(cls.saves, slot, 'profile.json'), 'w') as fh:
                json.dump({'pilot': {'userName': name, 'level': lv, 'factionId': 2}, 'ship': {'typeId': 10}}, fh)
        os.makedirs(os.path.join(cls.saves, 'empty'))                 # no profile: not a save
        game = http_server(FakeGame)
        web = http_server(FakeWeb)
        GW.GAME = ('127.0.0.1', game.server_address[1])
        GW.CHAT = ('127.0.0.1', echo_server())
        GW.WEB = {'web8090': web.server_address[1], 'web80': web.server_address[1]}
        GW.configure([], env={'OO_GATEWAY': json.dumps({'port': 0, 'address': '127.0.0.1', 'key': 'K', 'password': 'pw',
                                                         'name': 'Test', 'saves': cls.saves, 'main': 'alt'})})
        ready = threading.Event()
        holder = {}
        threading.Thread(target=GW.serve, kwargs={'ready': lambda h: (holder.update(h=h), ready.set())}, daemon=True).start()
        ready.wait(5)
        cls.port = holder['h'].server_address[1]
        cls.base = 'http://127.0.0.1:%d' % cls.port

    def call(self, path, body=None):
        req = Request(self.base + path, data=None if body is None else json.dumps(body).encode(), method='POST' if body is not None else 'GET')
        try:
            with OPENER.open(req, timeout=5) as r:
                return r.status, r.read(), r.headers
        except HTTPError as e:
            return e.code, e.read(), e.headers

    def test_info_and_saves(self):
        code, data, _ = self.call('/api/info')
        info = json.loads(data)
        self.assertEqual((code, info['name'], info['protocol'], info['password']), (200, 'Test', GW.PROTOCOL, True))
        saves = {s['id']: s for s in json.loads(self.call('/api/saves')[1])['saves']}
        self.assertEqual(set(saves), {'mdluffy', 'alt'})
        self.assertEqual((saves['mdluffy']['pilot'], saves['mdluffy']['level'], saves['mdluffy']['company']), ('MDLuffy', 12, 'EIC'))
        self.assertTrue(saves['alt']['main'])

    def test_plugin(self):
        import hashlib
        dll = os.path.join(tempfile.mkdtemp(), 'OpenOrbitPatch.dll')
        with open(dll, 'wb') as fh:
            fh.write(b'MZ plugin')
        old, GW.PLUGIN = GW.PLUGIN, dll
        try:
            self.assertEqual(json.loads(self.call('/api/info')[1])['plugin'], hashlib.sha256(b'MZ plugin').hexdigest())
            self.assertEqual(self.call('/api/plugin')[1], b'MZ plugin')
        finally:
            GW.PLUGIN = old

    def test_join_and_leave(self):
        self.assertEqual(self.call('/api/join', {'save': 'mdluffy', 'password': 'no'})[0], 403)
        self.assertEqual(self.call('/api/join', {'save': 'nope', 'password': 'pw'})[0], 404)
        self.assertEqual(self.call('/api/join', {'save': 'alt', 'password': 'pw'})[0], 409)     # the server's own save
        code, data, _ = self.call('/api/join', {'save': 'mdluffy', 'password': 'pw'})
        out = json.loads(data)
        self.assertEqual((code, out['uid']), (200, 2100000001))
        path, body = CALLS[-1]
        self.assertEqual((path, body['key'], body['record']), ('/local/add', 'K', 'mdluffy'))
        self.assertTrue(body['route'].endswith(os.path.join('mdluffy', 'profile.json')))
        self.assertTrue(next(s for s in json.loads(self.call('/api/saves')[1])['saves'] if s['id'] == 'mdluffy')['open'])
        prof = json.loads(self.call('/api/profile?session=' + out['session'])[1])
        self.assertEqual(prof['profile']['pilot']['userName'], 'MDLuffy')
        self.assertEqual(self.call('/api/leave', {'session': out['session']})[0], 200)
        self.assertEqual(CALLS[-1][0], '/local/remove')
        self.assertEqual(self.call('/api/leave', {'session': out['session']})[0], 404)

    def test_web_login_passed_through(self):
        req = Request(self.base + '/web8090/links.php?x=1', headers={'Cookie': 'PHPSESSID=s1'})
        with OPENER.open(req, timeout=5) as r:
            self.assertEqual(r.read(), b'page /links.php?x=1 cookie=PHPSESSID=s1')
            self.assertEqual(r.headers['Set-Cookie'], 'dosid=abc')
        code, _, headers = self.call('/web80/go')
        self.assertEqual((code, headers['Location']), (302, 'http://127.0.0.1:8090/next'))      # not followed by the gateway

    def test_websocket_bridge(self):
        ws = WS.connect('127.0.0.1', self.port, '/ws/chat')
        ws.send(b'hello')
        self.assertEqual(ws.recv(), b'HELLO')
        big = bytes(range(256)) * 400                    # 100 KB: 64-bit length, masked
        ws.send(big)
        got = b''
        while len(got) < len(big):
            got += ws.recv()
        self.assertEqual(got, big.upper())
        ws.close()


class PanelSide(unittest.TestCase):
    """The panel: Remote access settings (config.py), the gateway started next to a multi-session server and restarted when a remote
    setting changes (processes.Manager.start_gateway / restart_gateway)."""

    def setUp(self):
        sys.path.insert(0, os.path.join(ROOT, 'server', 'panel'))
        import processes as PR
        self.PR = PR

    def test_settings(self):
        from config import PanelConfig
        c = PanelConfig(os.path.join(tempfile.mkdtemp(), 'panel.json'))
        self.assertEqual((c.get('remote_access'), c.get('remote_port'), c.get('remote_password')), (False, 8443, ''))
        c.update({'remote_port': 80, 'remote_access': True})
        self.assertGreaterEqual(c.get('remote_port'), 1024)                 # LIMITS: no privileged port
        self.assertTrue(c.get('remote_access'))

    def test_started_and_restarted(self):
        PR = self.PR
        started, stopped = [], []

        class FakeProcess:
            def __init__(self, name, cmd, console, stop_file, env):
                self.name, self.env, self.alive = name, env, False

            def start(self):
                self.alive = True
                started.append(json.loads(self.env['OO_GATEWAY']))
                return self

            def stop(self, *a):
                self.alive = False
                stopped.append(self.name)
        old = PR.Process, PR.listening
        PR.Process, PR.listening = FakeProcess, lambda port, table=None: False
        try:
            m = PR.Manager(tempfile.mkdtemp(), log=lambda *a: None)
            settings = {'on': True, 'port': 8443}
            m.gateway = lambda slot: json.dumps({'port': settings['port'], 'key': 'K', 'main': slot}) if settings['on'] else None
            m.running = lambda: True
            m.multi, m.slot = True, 'main'
            m.start_gateway('main')
            self.assertEqual(started[-1]['main'], 'main')
            m.start_gateway('main')                                       # already running: not twice
            self.assertEqual(len(started), 1)
            settings['port'] = 9443
            m.restart_gateway()                                           # a remote setting changed: stopped, started with it
            self.assertEqual((stopped, started[-1]['port']), (['gateway'], 9443))
            settings['on'] = False
            m.restart_gateway()                                           # turned off: stopped only
            self.assertEqual((len(stopped), len(started)), (2, 2))
            settings['on'], m.multi = True, False
            m.restart_gateway()                                           # a single-player server: waits for PLAY
            self.assertEqual(len(started), 2)
        finally:
            PR.Process, PR.listening = old


class Frames(unittest.TestCase):
    """websocket.py: the handshake key (RFC 6455's example), ping answered with pong, a fragmented message, close."""

    def test_accept_key(self):
        self.assertEqual(WS.accept_key('dGhlIHNhbXBsZSBub25jZQ=='), 's3pPLMBiTxaQ9kYGzzhZRbK+xOo=')

    def test_ping_fragments_close(self):
        a, b = socket.socketpair()
        srv, cli = WS.WebSocket(a, client=False), WS.WebSocket(b, client=True)
        cli.send(b'', WS.PING)
        srv.send(b'pong?')                                    # the server's reader answers the ping, then gives the data
        cli.send(b'hel', WS.TEXT)
        self.assertEqual(cli.recv(), b'pong?')
        self.assertEqual(srv.recv(), b'hel')
        b.sendall(bytes([0x02, 0x80 | 2]) + b'\0\0\0\0' + b'ab' + bytes([0x80, 0x80 | 2]) + b'\0\0\0\0' + b'cd')   # two frames, masked by 0
        self.assertEqual(srv.recv(), b'abcd')
        cli.close()
        with self.assertRaises(WS.Closed):
            srv.recv()


if __name__ == '__main__':
    unittest.main()


class FakeChannel(BaseHTTPRequestHandler):
    """panel_channel.py: answers with what it was asked (route, record, body)."""
    def log_message(self, *a):
        pass

    def answer(self, body):
        from urllib.parse import parse_qs, urlparse
        u = urlparse(self.path)
        if self.headers.get('X-Anahtar') != 'CK':
            code, out = 403, {'error': 'key'}
        elif u.path == '/skylab':
            code, out = 409, {'error': 'game not connected'}
        else:
            code, out = 200, {'route': u.path, 'q': {k: v[0] for k, v in parse_qs(u.query).items()}, 'body': body}
        data = json.dumps(out).encode()
        self.send_response(code)
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        self.answer(None)

    def do_POST(self):
        self.answer(json.loads(self.rfile.read(int(self.headers['Content-Length']))))


class GameMenus(unittest.TestCase):
    """The panel's in-game menus for the OpenOrbit client (fork 2026-12-20): /menus/ serves the panel page in its remote mode,
    /menus/api/game/* reaches the panel channel for the save joined with the session (?record=), and nothing without a session."""
    @classmethod
    def setUpClass(cls):
        Gateway.setUpClass.__func__(cls)
        ch = http_server(FakeChannel)
        cls.old_key = GW.channel_key
        GW.channel_key = lambda: {'port': ch.server_address[1], 'key': 'CK'}
        with GW.LOCK:
            GW.SESSIONS['T' * 24] = 'mdluffy'

    @classmethod
    def tearDownClass(cls):
        GW.channel_key = cls.old_key
        with GW.LOCK:
            GW.SESSIONS.pop('T' * 24, None)

    call = Gateway.call

    def menu(self, path, body=None, session='T' * 24):
        req = Request(self.base + '/menus/api/' + path, data=None if body is None else json.dumps(body).encode(),
                      method='POST' if body is not None else 'GET', headers={'X-Session': session} if session else {})
        try:
            with OPENER.open(req, timeout=5) as r:
                return r.status, json.loads(r.read())
        except HTTPError as e:
            return e.code, json.loads(e.read())

    def test_page_in_remote_mode(self):
        code, data, h = self.call('/menus/')
        self.assertEqual(code, 200)
        self.assertIn(b'<meta name="remote-menus" content="1">', data)
        self.assertNotIn(b'{{BELIRTEC}}', data)
        self.assertEqual(self.call('/menus/panel.js')[0], 200)
        self.assertEqual(self.call('/menus/fr.json')[0], 200)
        self.assertEqual(self.call('/menus/../remote_gateway.py')[0], 404)
        self.assertEqual(self.call('/menus/%2e%2e/remote_gateway.py')[0], 404)

    def test_menus_reach_the_joined_save(self):
        code, out = self.menu('game/hangar?ship=3&x=1')
        self.assertEqual(code, 200)
        self.assertEqual((out['route'], out['q']), ('/hangar', {'ship': '3', 'record': 'mdluffy'}))
        code, out = self.menu('game/buy', {'lootId': 'ammunition_laser_lcb-10', 'category': 'ammo', 'amount': 1000, 'evil': 1})
        self.assertEqual((code, out['route'], out['q']['record']), (200, '/shop/buy', 'mdluffy'))
        self.assertEqual(out['body'], {'lootId': 'ammunition_laser_lcb-10', 'category': 'ammo', 'amount': 1000, 'level': None})
        self.assertEqual(self.menu('game/auction/bid', {'loot': 'x', 'price': 5})[1]['route'], '/auction/bid')
        self.assertEqual(self.menu('game/skylab')[0], 409)                      # not logged in to the game yet
        self.assertEqual(self.menu('languages')[0], 200)

    def test_auto_mode_only_when_allowed(self):
        """Fork 2026-12-20: Auto Mode of the joined save from the client's menus, only if the admin allowed it (slot.json auto_mode)."""
        from unittest.mock import patch
        p = patch.object(GW.PTH, 'slot_dir', lambda slot, root=None: os.path.join(self.saves, slot))    # the panel's slots: this test's saves
        p.start()
        self.addCleanup(p.stop)
        meta = os.path.join(self.saves, 'mdluffy', 'slot.json')
        with open(meta, 'w') as fh:
            json.dump({'name': 'Mine'}, fh)
        self.assertEqual(self.menu('remote')[1], {'pilot': False})
        self.assertEqual(self.menu('pilot')[0], 403)
        self.assertEqual(self.menu('pilot/start', {'slot': 'mdluffy'})[0], 403)
        with open(meta, 'w') as fh:
            json.dump({'name': 'Mine', 'auto_mode': True}, fh)
        self.assertEqual(self.menu('remote')[1], {'pilot': True})
        code, out = self.menu('pilot?slot=alt')                     # another save asked for: the joined one is answered
        self.assertEqual((code, out['slot']), (200, 'mdluffy'))
        self.assertEqual([k['id'] for k in self.menu('pilot/saves')[1]['saves']], ['mdluffy'])
        code, out = self.menu('pilot/start', {'slot': 'alt'})
        self.assertEqual((code, out['slot'], out['config']['enabled']), (200, 'mdluffy', True))
        self.assertFalse(os.path.exists(os.path.join(self.saves, 'alt', 'pilot.json')))
        self.assertEqual(self.menu('pilot/stop', {})[1]['config']['enabled'], False)

    def test_no_session_no_menus(self):
        self.assertEqual(self.menu('game/shop', session=None)[0], 401)
        self.assertEqual(self.menu('game/shop', session='nope')[0], 401)
        self.assertEqual(self.menu('game/bot/edit', {})[0], 404)               # only the menus' routes
        self.assertEqual(self.menu('game/season')[0], 404)


class DiscordSignIn(unittest.TestCase):
    """Discord sign-in (fork 2026-12-20, remote_accounts.py): a signed token from the callback, only the player's own saves are listed,
    played, renamed and deleted (to the trash); nothing about the player is written but the admin's link in slot.json."""
    @classmethod
    def setUpClass(cls):
        Gateway.setUpClass.__func__(cls)
        cls.trash = tempfile.mkdtemp(prefix='oo_gw_trash_')
        for slot, owner in (('mdluffy', '111111'), ('alt', '222222')):
            with open(os.path.join(cls.saves, slot, 'slot.json'), 'w') as fh:
                json.dump({'name': slot.title(), 'discord': {'id': owner, 'name': 'P' + owner}}, fh)
        GW.CFG.update({'url': 'https://oo.example', 'discord_id': 'APP', 'discord_secret': 'SEC', 'secret': 'S3CRET', 'main': '',
                       'trash': cls.trash})

    @classmethod
    def tearDownClass(cls):
        GW.CFG.update({'url': '', 'discord_id': '', 'discord_secret': '', 'secret': ''})

    call = Gateway.call

    def req(self, path, body=None, token=None, headers=None):
        h = dict(headers or {})
        if token:
            h['Authorization'] = 'Bearer ' + token
        req = Request(self.base + path, data=None if body is None else json.dumps(body).encode(), headers=h,
                      method='POST' if body is not None else 'GET')
        try:
            with OPENER.open(req, timeout=5) as r:
                return r.status, json.loads(r.read() or b'{}')
        except HTTPError as e:
            return e.code, json.loads(e.read() or b'{}')

    def sign_in(self, uid, name):
        from unittest.mock import patch
        st = self.req('/api/auth/start', {})[1]
        self.assertIn('redirect_uri=https%3A%2F%2Foo.example%2Fauth%2Fdiscord%2Fcallback', st['url'])
        self.assertEqual(self.req('/api/auth/poll', {'state': st['state']})[1], {'pending': True})
        with patch.object(GW.ACC, 'discord_user', lambda cid, sec, red, code: {'id': uid, 'name': name} if code == 'C' else None):
            code, page, _h = self.call('/auth/discord/callback?code=C&state=' + st['state'])
        self.assertEqual(code, 200)
        out = self.req('/api/auth/poll', {'state': st['state']})[1]
        self.assertEqual(out['user'], {'id': uid, 'name': name})
        self.assertEqual(self.req('/api/auth/poll', {'state': st['state']})[0], 404)     # given once
        return out['token']

    def test_info_and_no_token(self):
        self.assertEqual(self.req('/api/info')[1]['login'], 'discord')
        self.assertEqual(self.req('/api/saves')[0], 401)
        self.assertEqual(self.req('/api/saves', token='forged.token')[0], 401)
        self.assertEqual(self.req('/api/join', {'save': 'mdluffy', 'password': 'pw'})[0], 401)
        self.assertEqual(self.call('/auth/discord/callback?code=C&state=unknown')[0], 400)

    def test_own_saves_only(self):
        tok = self.sign_in('111111', 'Luffy')
        code, out = self.req('/api/saves', token=tok)
        self.assertEqual(([s['id'] for s in out['saves']], out['user']['id']), (['mdluffy'], '111111'))
        self.assertEqual(self.req('/api/join', {'save': 'alt', 'password': 'pw'}, tok)[0], 404)       # someone else's save
        self.assertEqual(self.req('/api/me', token=tok)[1]['user']['name'], 'Luffy')
        recent = self.req('/api/admin/recent', headers={'X-Key': 'K'})[1]['recent']
        self.assertIn('111111', [u['id'] for u in recent])
        self.assertEqual(self.req('/api/admin/recent', headers={'X-Key': 'no'})[0], 403)

    def test_rename_and_delete(self):
        tok = self.sign_in('222222', 'Other')
        self.assertEqual(self.req('/api/save/rename', {'save': 'mdluffy', 'name': 'Mine'}, tok)[0], 404)
        self.assertEqual(self.req('/api/save/rename', {'save': 'alt', 'name': '  '}, tok)[0], 400)
        self.assertEqual(self.req('/api/save/rename', {'save': 'alt', 'name': 'My alt'}, tok)[0], 200)
        with open(os.path.join(self.saves, 'alt', 'slot.json')) as fh:
            meta = json.load(fh)
        self.assertEqual((meta['name'], meta['discord']['id']), ('My alt', '222222'))         # the link stays
        with GW.LOCK:
            GW.SESSIONS['Z' * 24] = 'alt'
        try:
            self.assertEqual(self.req('/api/save/delete', {'save': 'alt'}, tok)[0], 409)      # being played
        finally:
            with GW.LOCK:
                GW.SESSIONS.pop('Z' * 24)
        self.assertEqual(self.req('/api/save/delete', {'save': 'alt'}, tok)[0], 200)
        self.assertFalse(os.path.exists(os.path.join(self.saves, 'alt')))
        self.assertTrue([n for n in os.listdir(self.trash) if n.startswith('alt_')])           # recoverable from the panel's trash
        self.assertEqual(self.req('/api/saves', token=tok)[1]['saves'], [])

    def test_create_own_save(self):
        """Fork 2026-12-20: a player creates a save from the client, linked to their account; a limit per account, unique pilot names."""
        tok = self.sign_in('333333', 'New')
        self.assertEqual(self.req('/api/info')[1]['create'], 1)
        self.assertEqual(self.req('/api/save/create', {'pilot': 'ab', 'company': 1}, tok)[0], 400)            # names.py: 3-20 characters
        self.assertEqual(self.req('/api/save/create', {'pilot': 'Rookie', 'company': 7}, tok)[0], 400)
        with open(os.path.join(self.saves, 'mdluffy', 'profile.json')) as fh:
            taken = json.load(fh)['pilot']['userName']
        self.assertEqual(self.req('/api/save/create', {'pilot': taken.upper(), 'company': 1}, tok)[0], 409)    # another account's pilot
        code, out = self.req('/api/save/create', {'pilot': 'Rookie', 'company': 2}, tok)
        self.assertEqual(code, 200, out)
        with open(os.path.join(self.saves, out['save'], 'slot.json')) as fh:
            self.assertEqual(json.load(fh)['discord'], {'id': '333333', 'name': 'New'})
        with open(os.path.join(self.saves, out['save'], 'profile.json')) as fh:
            self.assertEqual(json.load(fh)['pilot']['userName'], 'Rookie')
        listed = self.req('/api/saves', token=tok)[1]['saves']
        self.assertEqual([s['id'] for s in listed], [out['save']])
        self.assertTrue(listed[0]['ship_name'] and listed[0]['map'] and listed[0]['credits'] is not None)   # the client's save card
        code, out = self.req('/api/save/create', {'pilot': 'Second', 'company': 2}, tok)
        self.assertEqual((code, out['args']), (409, [1]))                                                      # the limit
        self.assertEqual(self.req('/api/save/create', {'pilot': 'Nobody', 'company': 1})[0], 401)
        GW.CFG['save_limit'] = 0
        try:
            self.assertEqual(self.req('/api/save/create', {'pilot': 'Second', 'company': 2}, tok)[0], 403)
        finally:
            GW.CFG['save_limit'] = 1

    def test_images_from_a_player(self):
        """Fork 2026-12-20: a player's client sends the game images while the server has none (game_images.py)."""
        import io, zipfile
        from unittest.mock import patch
        dest = tempfile.mkdtemp(prefix='oo_gw_img_')
        b = io.BytesIO()
        with zipfile.ZipFile(b, 'w') as z:
            z.writestr('p.png', b'x')
            z.writestr('dizin.json', '{"pages": {}}')
        data = b.getvalue()
        with patch.object(GW.GI, 'folder', lambda: dest):
            self.assertFalse(self.req('/api/info')[1]['images'])
            post = lambda tok: OPENER.open(Request(self.base + '/api/images', data=data, method='POST',
                                                   headers=dict({'Content-Type': 'application/zip'}, **({'Authorization': 'Bearer ' + tok} if tok else {}))), timeout=5)
            with self.assertRaises(HTTPError) as e:
                post(None)
            self.assertEqual(e.exception.code, 401)                    # the Discord sign-in: a signed-in player only
            tok = self.sign_in('444444', 'Img')
            with post(tok) as r:
                self.assertEqual(json.loads(r.read())['files'], 2)
            self.assertTrue(self.req('/api/info')[1]['images'])
            with self.assertRaises(HTTPError) as e:
                post(tok)
            self.assertEqual(e.exception.code, 409)                    # taken once: no one replaces them

    def test_join_keeps_the_clients_auto_login(self):
        from unittest.mock import patch
        tok = self.sign_in('111111', 'Luffy')
        with patch.object(GW, 'game_request', lambda path, body: (200, {'session': 'S' * 24, 'uid': 5})):
            self.assertEqual(self.req('/api/join', {'save': 'mdluffy', 'password': 'pw', 'auto_login': True}, tok)[0], 200)
        with open(os.path.join(self.saves, 'mdluffy', 'slot.json')) as fh:
            self.assertTrue(json.load(fh)['auto_login'])
        with GW.LOCK:
            GW.SESSIONS.pop('S' * 24, None)

    def test_tokens(self):
        import time
        acc = GW.ACC
        t = acc.sign('k', {'id': '5', 'name': 'x'})
        self.assertEqual(acc.verify('k', t), {'id': '5', 'name': 'x'})
        self.assertIsNone(acc.verify('other', t))
        self.assertIsNone(acc.verify('k', t[:-2] + 'AA'))
        self.assertIsNone(acc.verify('k', t, now=time.time() + acc.TOKEN_SEC + 5))
