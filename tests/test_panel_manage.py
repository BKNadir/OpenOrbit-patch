"""Fork (user request 2026-12-20): the panel's Manage page links each save to a player's Discord account for the OpenOrbit client.

- api_manage: every save with its link, whether the Discord sign-in is set up (Remote access, public address, application), the
  callback address to register at Discord;
- manage_link: a Discord user ID (a number) and a name go to the save's slot.json "discord", an empty one unlinks; anything else is refused;
- gateway_env passes the address, the Discord application and a token key made once (remote_secret) to the gateway.
"""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if not os.environ.get('OO_SAVE_DIR'):                     # a direct run: never the real save
    _tmp = tempfile.mkdtemp(prefix='oo_mg_')
    os.environ['OO_SAVE_DIR'], os.environ['OO_LOG_DIR'] = os.path.join(_tmp, 'save'), os.path.join(_tmp, 'logs')
sys.path.insert(0, str(ROOT / 'server'))
sys.path.insert(0, str(ROOT / 'server' / 'panel'))
import panel as PN  # noqa: E402
import config as PC  # noqa: E402
import saves as SV  # noqa: E402


class Manage(unittest.TestCase):
    def setUp(self):
        d = tempfile.mkdtemp(prefix='oo_mg_')
        self.cfg = PC.PanelConfig(os.path.join(d, 'panel.json'))
        self.store = SV.Saves(self.cfg, root=os.path.join(d, 'slots'), trash=os.path.join(d, 'trash'))
        for slot in ('luffy', 'alt'):
            os.makedirs(os.path.join(d, 'slots', slot, 'backups'))
            with open(os.path.join(d, 'slots', slot, 'profile.json'), 'w') as fh:
                json.dump({'pilot': {'userName': slot.title(), 'level': 3, 'factionId': 1}}, fh)
            with open(os.path.join(d, 'slots', slot, 'slot.json'), 'w') as fh:
                json.dump({'name': slot.title()}, fh)
        for p in (mock.patch.object(PN, 'SAV', self.store), mock.patch.object(PN, 'CFG', self.cfg),
                  mock.patch.object(PN, 'gateway_recent', lambda: [{'id': '123456', 'name': 'Luffy', 't': 1}])):
            p.start()
            self.addCleanup(p.stop)

    def test_link_and_unlink(self):
        out = PN.api_manage()
        self.assertEqual(sorted(s['id'] for s in out['saves']), ['alt', 'luffy'])
        self.assertFalse(out['discord'] or out['remote'])
        out = PN.manage_link({'id': 'luffy', 'discord': ' 123456 ', 'name': 'Luffy'})
        self.assertEqual(next(s for s in out['saves'] if s['id'] == 'luffy')['discord'], {'id': '123456', 'name': 'Luffy'})
        self.assertEqual(self.store.meta('luffy')['name'], 'Luffy')                       # the rest of slot.json stays
        with self.assertRaises(PN.Error):
            PN.manage_link({'id': 'luffy', 'discord': 'Luffy#0001'})
        with self.assertRaises(PN.Error):
            PN.manage_link({'id': 'nobody', 'discord': '123456'})
        out = PN.manage_link({'id': 'luffy', 'discord': ''})
        self.assertIsNone(next(s for s in out['saves'] if s['id'] == 'luffy')['discord'])

    def test_auto_mode_switch(self):
        self.assertFalse(next(s for s in PN.api_manage()['saves'] if s['id'] == 'alt')['auto'])
        out = PN.h_post('/api/manage/auto', {'id': 'alt', 'on': True})
        self.assertTrue(next(s for s in out['saves'] if s['id'] == 'alt')['auto'])
        self.assertTrue(self.store.meta('alt')['auto_mode'])
        PN.h_post('/api/manage/auto', {'id': 'alt', 'on': False})
        self.assertFalse(self.store.meta('alt')['auto_mode'])

    def test_discord_settings(self):
        self.cfg.update({'remote_access': True, 'remote_url': 'https://oo.example/', 'remote_discord_id': 'APP', 'remote_discord_secret': 'SEC'})
        out = PN.api_manage()
        self.assertTrue(out['discord'])
        self.assertEqual(out['callback'], 'https://oo.example/auth/discord/callback')
        env = json.loads(PN.gateway_env('luffy'))
        self.assertEqual((env['url'], env['discord_id'], env['discord_secret']), ('https://oo.example/', 'APP', 'SEC'))
        self.assertTrue(len(env['secret']) > 30)
        self.assertEqual(json.loads(PN.gateway_env('luffy'))['secret'], env['secret'])   # made once: the players stay signed in


if __name__ == '__main__':
    unittest.main()
