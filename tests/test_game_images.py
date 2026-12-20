"""Fork (user request 2026-12-20): the game images kept by the server (game_images.py) for a dedicated server without a game client.

- a zip of the plugin's image folder (flat *.png and *.json with dizin.json) is installed, replacing the old copy; anything else is refused
  (other files, paths, no index, not a zip, too large);
- the remote gateway takes a player's zip only while it has none (POST /api/images), from a signed-in player with the Discord sign-in;
- the panel serves the copy at /game_images/ when there is no client folder, and imports a zip (/api/images/import).
"""
import io
import json
import os
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if not os.environ.get('OO_SAVE_DIR'):
    _tmp = tempfile.mkdtemp(prefix='oo_gi_')
    os.environ['OO_SAVE_DIR'], os.environ['OO_LOG_DIR'] = os.path.join(_tmp, 'save'), os.path.join(_tmp, 'logs')
sys.path.insert(0, str(ROOT / 'server'))
import game_images as GI  # noqa: E402


def dump_zip(extra=None, index=True, folder=''):
    b = io.BytesIO()
    with zipfile.ZipFile(b, 'w') as z:
        z.writestr(folder + 'page-a.png', b'\x89PNG fake')
        z.writestr(folder + 'adlar_fr.json', '{"x": "y"}')
        if index:
            z.writestr(folder + 'dizin.json', json.dumps({'surum': 't', 'pages': {'page-a': [512, 512]}, 'sprite': {}}))
        for k, v in (extra or {}).items():
            z.writestr(k, v)
    return b.getvalue()


class Install(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix='oo_gi_dest_')
        self.dest = os.path.join(self.dir, 'game_images')

    def install(self, data):
        p = os.path.join(self.dir, 'up.zip')
        with open(p, 'wb') as fh:
            fh.write(data)
        return GI.install(p, self.dest)

    def test_a_dump_is_installed_and_replaced(self):
        self.assertEqual(self.install(dump_zip(folder='images/')), 3)
        self.assertTrue(GI.ready(self.dest))
        self.assertEqual(sorted(os.listdir(self.dest)), ['adlar_fr.json', 'dizin.json', 'page-a.png'])
        self.install(dump_zip(extra={'page-b.png': b'x'}))
        self.assertIn('page-b.png', os.listdir(self.dest))
        self.assertEqual([n for n in os.listdir(self.dir) if n.startswith('.game_images_') or n.endswith('.old')], [])

    def test_refused(self):
        for data in (dump_zip(index=False), dump_zip(extra={'evil.exe': b'MZ'}), dump_zip(extra={'../x.png': b'x'}),
                     dump_zip(extra={'a/b/c.png': b'x'}), b'not a zip'):
            with self.assertRaises(GI.ImageError):
                self.install(data)
        self.assertFalse(GI.ready(self.dest))

    def test_stream_limits(self):
        with self.assertRaises(GI.ImageError):
            GI.install_stream(io.BytesIO(b'x'), GI.MAX_UPLOAD + 1, self.dest)
        with self.assertRaises(GI.ImageError):
            GI.install_stream(io.BytesIO(b'short'), 100, self.dest)
        data = dump_zip()
        self.assertEqual(GI.install_stream(io.BytesIO(data), len(data), self.dest), 3)


class Panel(unittest.TestCase):
    def test_served_without_a_client(self):
        sys.path.insert(0, str(ROOT / 'server' / 'panel'))
        import panel as PN
        dest = tempfile.mkdtemp(prefix='oo_gi_panel_')
        with mock.patch.object(GI, 'folder', lambda: dest), mock.patch.object(PN, 'client_folder', lambda: None):
            self.assertIsNone(PN.game_image('dizin.json'))
            data = dump_zip()
            GI.install_stream(io.BytesIO(data), len(data))
            self.assertEqual(PN.game_image('dizin.json'), os.path.join(dest, 'dizin.json'))
            self.assertIsNone(PN.game_image('../panel.py'))


if __name__ == '__main__':
    unittest.main()
