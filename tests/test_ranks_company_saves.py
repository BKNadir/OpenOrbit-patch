"""The company rank counts the other save slots of this computer, as the Hall of Fame does (user report 2026-12-17: MDLuffy 1st and Youpie
3rd in the ranking, but each save alone on the server got Chief General; Youpie had its rank only while both clients were open).

- a save that is not on the server is a rival in its company; a save of another company or an admin is not;
- a copied save sharing the player's pilot id is still a rival, not the player's own entry;
- the save on the server is not counted twice from its file.
"""
import json
import os
import sys
import tempfile
import time
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if not os.environ.get('OO_SAVE_DIR'):                     # a direct run: never the real save
    _tmp = tempfile.mkdtemp(prefix='oo_rk_')
    os.environ['OO_SAVE_DIR'], os.environ['OO_LOG_DIR'] = os.path.join(_tmp, 'save'), os.path.join(_tmp, 'logs')
sys.path.insert(0, str(ROOT / 'server'))
import ranks as RT  # noqa: E402
import community as TP  # noqa: E402
import paths as PTH  # noqa: E402
from bot import society as TB  # noqa: E402


def pilot(uid, name, ep, company=1):
    return {'pilot': {'userId': uid, 'userName': name, 'factionId': company, 'ep': ep, 'honourPoints': 0, 'level': 1}, 'ship': {'lootId': 'ship_vengeance'}}


class CompanySaves(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix='oo_rk_slots_')
        self.addCleanup(setattr, PTH, 'SAVES', PTH.SAVES)
        PTH.SAVES = self.root
        bot = types.SimpleNamespace(uid=900, company=1, saved=True, pts=None)
        self.bots = [bot]
        for name, value in (('_bots', lambda: self.bots), ):
            self.addCleanup(setattr, RT, name, getattr(RT, name))
            setattr(RT, name, value)
        self.addCleanup(setattr, TB, 'points', TB.points)
        TB.points = lambda b: b.pts
        self.addCleanup(setattr, TP, 'all_', TP.all_)
        self.addCleanup(RT._RANKING.clear)
        self.addCleanup(RT._SORTED.clear)
        self.addCleanup(RT._OFFLINE.clear)

    def slot(self, name, d):
        path = os.path.join(self.root, name, 'profile.json')
        os.makedirs(os.path.dirname(path))
        with open(path, 'w', encoding='utf8') as f:
            json.dump(d, f)
        return path

    def online(self, path):
        with open(path, encoding='utf8') as f:
            prof = RT.OfflineSave(path, json.load(f))
        TP.all_ = lambda: {prof.user_id: types.SimpleNamespace(profile=prof)}
        return prof

    def rank(self, prof):
        RT._RANKING.clear()
        pts = RT.breakdown(prof)['rankPoints']
        return RT.company_rank(prof.user_id, 1, pts, time.time())

    def test_offline_save_is_a_rival(self):
        top = self.slot('main', pilot(10, 'MDLuffy', 900_000_000))
        me = self.online(self.slot('youpie', pilot(11, 'Youpie', 100_000_000)))
        self.bots[0].pts = (RT.breakdown(me)['rankPoints'] + RT.breakdown(RT.OfflineSave(top, json.load(open(top))))['rankPoints']) // 2
        n = 3
        self.assertEqual(self.rank(me), RT.place_rank(2, n))          # 3rd: below the other save and the bot
        self.assertNotEqual(self.rank(me), RT.place_rank(0, n))
        mine = self.online(top)                                       # the other way round: MDLuffy on the server stays 1st
        self.assertEqual(self.rank(mine), RT.place_rank(0, n))

    def test_other_company_and_copies(self):
        self.bots[0].pts = 0
        self.slot('vru', pilot(12, 'Other', 900_000_000, company=3))  # another company: not a rival
        me = self.online(self.slot('youpie', pilot(11, 'Youpie', 100_000_000)))
        self.assertEqual(self.rank(me), RT.place_rank(0, 2))
        self.slot('copy', pilot(11, 'Youpie copy', 900_000_000))      # same pilot id, more points: a rival, not "me"
        self.assertEqual(self.rank(me), RT.place_rank(1, 3))
        lst = RT._build_company(1, time.time())
        self.assertEqual(sum(1 for _, u in lst if u == 11), 1)        # the save on the server once, from memory


if __name__ == '__main__':
    unittest.main()
