"""Fork (user request 2026-12-20, branch server-only): the panel as a dedicated server (panel.py --server-only, --host, OO_PANEL_PASSWORD).

- open to the network, the panel asks a password on its sign-in page; until then a page goes to /login and the API answers 401, a wrong
  password is refused, the right one gives a cookie that opens the panel (and its token-protected API);
- a POST from another site is refused even when signed in;
- the dedicated server hides the game client's warnings (no client on this computer).
"""
import http.client
import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if not os.environ.get('OO_SAVE_DIR'):
    _tmp = tempfile.mkdtemp(prefix='oo_sm_')
    os.environ['OO_SAVE_DIR'], os.environ['OO_LOG_DIR'] = os.path.join(_tmp, 'save'), os.path.join(_tmp, 'logs')
sys.path.insert(0, str(ROOT / 'server'))
sys.path.insert(0, str(ROOT / 'server' / 'panel'))
import panel as PN  # noqa: E402


class SignIn(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.patch = mock.patch.object(PN, 'PASSWORD', 'hunter2')
        cls.patch.start()
        PN.LOGINS.clear()
        cls.srv = PN.Server(('127.0.0.1', 0), PN.Handler)
        cls.srv.daemon_threads = True
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.port = cls.srv.server_address[1]

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.patch.stop()

    def req(self, method, path, body=None, headers=None):
        c = http.client.HTTPConnection('127.0.0.1', self.port, timeout=10)
        h = {'Host': 'unraid.lan:8077'}                     # another address than 127.0.0.1: allowed with the password
        h.update(headers or {})
        c.request(method, path, body=body, headers=h)
        r = c.getresponse()
        out = (r.status, dict(r.getheaders()), r.read())
        c.close()
        return out

    def test_sign_in(self):
        code, h, _ = self.req('GET', '/')
        self.assertEqual((code, h.get('Location')), (303, '/login'))
        self.assertEqual(self.req('GET', '/api/state')[0], 401)
        code, _, page = self.req('GET', '/login')
        self.assertEqual(code, 200)
        self.assertIn(b'name="password"', page)
        form = {'Content-Type': 'application/x-www-form-urlencoded'}
        with mock.patch.object(PN.time, 'sleep', lambda s: None):
            self.assertEqual(self.req('POST', '/login', 'password=nope', form)[0], 403)
        self.assertEqual(self.req('POST', '/login', 'password=hunter2', dict(form, Origin='https://evil.example'))[0], 403)
        code, h, _ = self.req('POST', '/login', 'password=hunter2', form)
        self.assertEqual(code, 303)
        cookie = h['Set-Cookie'].split(';')[0]
        self.assertTrue(cookie.startswith('oo_panel=') and 'HttpOnly' in h['Set-Cookie'])
        code, _, page = self.req('GET', '/', headers={'Cookie': cookie})
        self.assertEqual(code, 200)
        token = page.split(b'name="panel-token" content="')[1].split(b'"')[0].decode()
        self.assertEqual(self.req('GET', '/api/panel_settings', headers={'Cookie': cookie, 'X-Panel-Token': token})[0], 200)
        self.assertEqual(self.req('GET', '/api/panel_settings', headers={'Cookie': 'oo_panel=forged', 'X-Panel-Token': token})[0], 401)
        self.assertEqual(self.req('POST', '/api/panel_settings', '{}', {'Cookie': cookie, 'X-Panel-Token': token,
                                                                        'Origin': 'https://evil.example'})[0], 403)
        self.assertEqual(self.req('POST', '/api/panel_settings', '{"values": {}}', {'Cookie': cookie, 'X-Panel-Token': token,
                                                                                    'Origin': 'https://unraid.lan:8077'})[0], 200)   # behind HTTPS


class DedicatedServer(unittest.TestCase):
    def test_no_client_warnings(self):
        with mock.patch.object(PN, 'SERVER_ONLY', False):
            self.assertTrue(any(w.get('page') == 'client' for w in PN.warnings(folder='/nowhere')))
        with mock.patch.object(PN, 'SERVER_ONLY', True):
            self.assertFalse(any(w.get('page') == 'client' for w in PN.warnings(folder='/nowhere')))

    def test_settings_say_it(self):
        with mock.patch.object(PN, 'SERVER_ONLY', True):
            self.assertTrue(PN.h_get('/api/panel_settings', {})['server_only'])


class HostSave(unittest.TestCase):
    """Fork 2026-12-20: the dedicated server makes its own save (host_save), keeps it active, never offers it to a player."""
    def setUp(self):
        import config as PC
        import saves as SV
        d = tempfile.mkdtemp(prefix='oo_host_')
        self.cfg = PC.PanelConfig(os.path.join(d, 'panel.json'))
        self.store = SV.Saves(self.cfg, root=os.path.join(d, 'slots'), trash=os.path.join(d, 'trash'))
        for p in (mock.patch.object(PN, 'SAV', self.store), mock.patch.object(PN, 'CFG', self.cfg), mock.patch.object(PN, 'SERVER_ONLY', True),
                  mock.patch.object(PN, 'gateway_recent', lambda: [])):
            p.start()
            self.addCleanup(p.stop)

    def test_made_once_and_kept_active(self):
        host = PN.host_save()
        self.assertTrue(host and self.store.meta(host)['host'])
        self.assertEqual(self.store.active(), host)
        player = self.store.create('Luffy', 'Luffy', 2)
        self.assertEqual(PN.host_save(), host)                       # not made again
        self.assertEqual(len(self.store.slots()), 2)
        self.assertEqual([s['id'] for s in PN.api_manage()['saves']], [player])     # never linked to a player
        with self.assertRaises(PN.Error):
            PN.h_post('/api/saves/active', {'id': player})
        self.assertFalse(any(w.get('page') == 'saves' and w['type'] == 'error' for w in PN.warnings(folder='/nowhere')))


if __name__ == '__main__':
    unittest.main()
