"""Hall of Fame lists with the saves not on the server (ranks.offline_saves, player request: every save's score, offline ones too): the
other save slots are read from their profile files, never written, read again when they change, with their own pilot id; the save on the
server is not listed twice (compared by file: older saves may share one pilot id) and a broken file is skipped."""
import json
import os
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

os.environ.setdefault('OO_SAVE_DIR', tempfile.mkdtemp())        # nothing is written to the real save folder
os.environ.setdefault('OO_LOG_DIR', tempfile.mkdtemp())

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'server'))

import paths as PTH                       # noqa: E402
import ranks as RT                        # noqa: E402
from player_profile import Profile        # noqa: E402

EP_TOTAL = 4                              # HallOfFameTopRequest type: EP, all time (ranks.TOP['exp'])


class OfflineSaves(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.slots = Path(tmp.name)
        patch = unittest.mock.patch.object(PTH, 'SAVES', str(self.slots))
        patch.start()
        self.addCleanup(patch.stop)
        RT._OFFLINE.clear()
        with (ROOT / 'server/data/defaults/login.json').open(encoding='utf8') as stream:
            seed = json.load(stream).get('seed')
        (self.slots / 'online').mkdir()
        self.p = Profile(seed, path=str(self.slots / 'online' / 'profile.json'))
        self.p.d['pilot'].update(userName='Online', ep=1000, honourPoints=0)
        self.write('online', self.p.d)                                    # its own file: listed once, from the server
        self.b = self.write('offline', {'pilot': dict(userId=self.p.user_id + 1, userName='Offline', ep=5000000, honourPoints=0, factionId=3)})

    def write(self, slot, d, raw=None):
        f = self.slots / slot / 'profile.json'
        f.parent.mkdir(exist_ok=True)
        f.write_text(raw if raw is not None else json.dumps(d), encoding='utf8')
        return f

    def top(self):
        return RT.hof_top(self.p, {'type': EP_TOTAL})[0][1]

    def test_offline_save_is_listed_with_its_score(self):
        out = self.top()
        self.assertEqual([(r['userName'], r['value']) for r in out['allRankList']], [('Offline', 5000000), ('Online', 1000)])
        self.assertEqual((out['myRankList'][0]['userName'], out['myRankList'][0]['rank']), ('Online', 2))
        self.assertEqual([r['userId'] for r in out['allRankList']], [self.p.user_id + 1, self.p.user_id])    # each save's own id

    def test_offline_save_is_never_written_and_read_again_when_changed(self):
        before = self.b.read_bytes()
        self.top()
        self.assertEqual(self.b.read_bytes(), before)
        st = self.b.stat()
        self.write('offline', {'pilot': dict(userName='Offline', ep=10, honourPoints=0)})
        os.utime(self.b, ns=(st.st_atime_ns, st.st_mtime_ns + 10 ** 9))
        self.assertEqual([r['userName'] for r in self.top()['allRankList']], ['Online', 'Offline'])

    def test_broken_save_is_skipped(self):
        self.write('broken', None, raw='{')
        self.write('nopilot', {'ship': {}})
        self.assertEqual([r['userName'] for r in self.top()['allRankList']], ['Offline', 'Online'])


if __name__ == '__main__':
    unittest.main()
