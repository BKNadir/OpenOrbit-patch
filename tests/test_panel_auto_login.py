"""Fork (user report 2026-12-17): "Log in automatically" from the panel and the client opened again after a crash.

- web.auto_start: on for every save with the panel's auto_login (panel.json), otherwise the save's Settings > Gameplay box as before;
- panel.crash_relaunch: a client that ended with an error code (the 32-bit client out of address space: 0xC0000005) opens again while the
  servers run; not after a normal exit, not with the option off, not when the window closed, the servers are off or a launch is running;
  the crashed session's client.log is kept as client.crash.log;
- the panel settings (defaults and cleaning) and the Server page switches with their translations.
"""
import json
import os
import sys
import tempfile
import threading
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PANEL_DIR = ROOT / 'server' / 'panel'
if not os.environ.get('OO_SAVE_DIR'):                     # a direct run: never the real save
    _tmp = tempfile.mkdtemp(prefix='oo_al_')
    os.environ['OO_SAVE_DIR'], os.environ['OO_LOG_DIR'] = os.path.join(_tmp, 'save'), os.path.join(_tmp, 'logs')
sys.path.insert(0, str(ROOT / 'server'))
sys.path.insert(0, str(PANEL_DIR))
import panel as PN  # noqa: E402
import config as PC  # noqa: E402
import paths as PTH  # noqa: E402


def web_auto_start():
    import ast
    src = (ROOT / 'server' / 'web.py').read_text(encoding='utf8')
    tree = ast.parse(src)
    tree.body = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'auto_start']
    ns = {'json': json, 'os': os, 'PROFILE_PATH': None, 'default_profile': lambda: '/nonexistent'}
    exec(compile(tree, 'web.py', 'exec'), ns)
    return ns['auto_start']


class AutoLogin(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix='oo_al_web_')
        self.panel, self.old = os.path.join(self.dir, 'panel.json'), PTH.PANEL
        PTH.PANEL = self.panel
        self.prof = os.path.join(self.dir, 'profile.json')

    def tearDown(self):
        PTH.PANEL = self.old

    def write(self, path, d):
        with open(path, 'w', encoding='utf8') as f:
            json.dump(d, f)

    def test_the_clients_choice_for_its_save(self):
        """Fork 2026-12-20: the OpenOrbit client's "Log in automatically" (remote_gateway.join writes slot.json auto_login)."""
        auto_start = web_auto_start()
        self.write(self.prof, {'settings': {'gameplaySettingsModule': {'notSet': False, 'autoStart': False}}})
        self.assertFalse(auto_start(self.prof))
        self.write(os.path.join(self.dir, 'slot.json'), {'name': 'x', 'auto_login': True})
        self.assertTrue(auto_start(self.prof))
        self.write(os.path.join(self.dir, 'slot.json'), {'name': 'x', 'auto_login': False})
        self.assertFalse(auto_start(self.prof))

    def test_panel_option_wins(self):
        auto_start = web_auto_start()
        self.write(self.prof, {'settings': {'gameplaySettingsModule': {'notSet': False, 'autoStart': False}}})
        self.assertFalse(auto_start(self.prof))                       # no panel.json: the save decides
        self.write(self.panel, {'auto_login': False})
        self.assertFalse(auto_start(self.prof))
        self.write(self.panel, {'auto_login': True})
        self.assertTrue(auto_start(self.prof))
        self.assertTrue(auto_start('/nonexistent/profile.json'))      # even a save that cannot be read

    def test_game_box_still_works(self):
        auto_start = web_auto_start()
        self.write(self.panel, {'auto_login': False})
        self.write(self.prof, {'settings': {'gameplaySettingsModule': {'notSet': False, 'autoStart': True}}})
        self.assertTrue(auto_start(self.prof))
        self.write(self.prof, {'settings': {'gameplaySettingsModule': {'notSet': True, 'autoStart': True}}})
        self.assertFalse(auto_start(self.prof))
        with open(self.panel, 'w') as f:
            f.write('{broken')
        self.assertFalse(auto_start(self.prof))

    def test_settings(self):
        self.assertIs(PC.DEFAULTS['auto_login'], False)
        self.assertIs(PC.DEFAULTS['relaunch_after_crash'], True)
        self.assertIs(PC.clean('auto_login', 1), True)
        self.assertIs(PC.clean('relaunch_after_crash', 0), False)


class CrashRelaunch(unittest.TestCase):
    def setUp(self):
        self.saved = (PN.MANAGER, PN.MULTI, PN.launch, PN.CRASH_RELAUNCH_SEC, PN.CFG, PN.STATE['window_closed'], PN.STATE['play']['running'])
        self.launched = threading.Event()
        self.logs = []
        self.mgr = types.SimpleNamespace(last_client={'code': 3221225477, 'early': False}, running=lambda: True, log=self.logs.append)
        PN.MANAGER, PN.MULTI = self.mgr, types.SimpleNamespace(live=lambda: False)
        PN.launch = lambda *a, **k: self.launched.set()
        PN.CRASH_RELAUNCH_SEC = 0
        self.cfg = {'relaunch_after_crash': True}
        PN.CFG = types.SimpleNamespace(get=lambda key: self.cfg[key])     # PanelConfig.get takes the key only (live bug 2026-12-17)
        PN.STATE['window_closed'], PN.STATE['play']['running'] = False, False

    def tearDown(self):
        (PN.MANAGER, PN.MULTI, PN.launch, PN.CRASH_RELAUNCH_SEC, PN.CFG, PN.STATE['window_closed'], PN.STATE['play']['running']) = self.saved

    def test_crash_opens_the_client_again(self):
        os.makedirs(PTH.LOGS, exist_ok=True)
        with open(os.path.join(PTH.LOGS, 'client.log'), 'w') as f:
            f.write('last words')
        self.assertTrue(PN.crash_relaunch())
        self.assertTrue(self.launched.wait(5))
        self.assertIn('3221225477', self.logs[0])
        with open(os.path.join(PTH.LOGS, 'client.crash.log')) as f:
            self.assertEqual(f.read(), 'last words')

    def test_no_relaunch(self):
        cases = [
            ('normal exit', lambda: self.mgr.last_client.update(code=0)),
            ('no code', lambda: self.mgr.last_client.update(code=None)),
            ('option off', lambda: self.cfg.update(relaunch_after_crash=False)),
            ('window closed', lambda: PN.STATE.update(window_closed=True)),
            ('servers off', lambda: setattr(self.mgr, 'running', lambda: False)),
            ('launch running', lambda: PN.STATE['play'].update(running=True)),
            ('extra clients', lambda: setattr(PN, 'MULTI', types.SimpleNamespace(live=lambda: True))),
        ]
        for name, change in cases:
            with self.subTest(name):
                self.setUp()
                change()
                self.assertFalse(PN.crash_relaunch())
                self.assertFalse(self.launched.wait(0.2))
                self.tearDown()


class PanelPage(unittest.TestCase):
    KEYS = ('Log in automatically', 'The client presses START by itself when it opens, for every save.',
            'Open the client again after a crash',
            'The 32-bit client can run out of memory after long sessions; it opens again by itself and the servers keep running.')

    def test_switches_and_translations(self):
        js = (PANEL_DIR / 'ui' / 'panel.js').read_text(encoding='utf8')
        self.assertIn('auto_login: e.target.checked', js)
        self.assertIn('relaunch_after_crash: e.target.checked', js)
        for lang in ('fr', 'de', 'es', 'pt', 'pl', 'ru', 'tr'):
            tr = json.loads((PANEL_DIR / 'ui' / ('%s.json' % lang)).read_text(encoding='utf8'))
            for k in self.KEYS:
                self.assertIn(k, js)
                self.assertTrue(tr.get(k), (lang, k))


if __name__ == '__main__':
    unittest.main()
