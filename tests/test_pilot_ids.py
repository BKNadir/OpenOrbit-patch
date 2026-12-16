"""Each save's own pilot id (server/pilot_ids.py, player request): a new save takes one more than the highest of the save slots (the seed's
100000001 for the first one), a copied save takes the next one too and its own id is changed everywhere in the profile."""
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'server'))
sys.path.insert(0, str(ROOT / 'server' / 'panel'))
import pilot_ids as PI   # noqa: E402
import saves as SAV      # noqa: E402


class Cfg(dict):
    def update(self, d):
        super().update(d)


class PilotIds(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='oo_ids_')
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.k = SAV.Saves(Cfg(backup_count=5), root=os.path.join(self.tmp, 'slots'), trash=os.path.join(self.tmp, 'trash'),
                           legacy=os.path.join(self.tmp, 'profile.json'))

    def profile(self, slot):
        with open(self.k.profile(slot), encoding='utf8') as fh:
            return json.load(fh)

    def test_renumber_changes_the_own_id_only(self):
        d = {'pilot': {'userId': 5, 'level': 5}, 'history': [{'userId': 5, 'flag': True}, 55], 'name': '5'}
        self.assertEqual(PI.renumber(d, 5, 7), {'pilot': {'userId': 7, 'level': 7}, 'history': [{'userId': 7, 'flag': True}, 55], 'name': '5'})
        self.assertIs(PI.renumber({'a': True}, 1, 2)['a'], True)            # True == 1 but is not an id

    def test_new_saves_count_up_one_by_one(self):
        a = self.k.create('A', 'PilotA', 1)
        b = self.k.create('B', 'PilotB', 2)
        c = self.k.create('C', 'PilotC', 3)
        self.assertEqual([self.profile(s)['pilot']['userId'] for s in (a, b, c)], [PI.FIRST, PI.FIRST + 1, PI.FIRST + 2])

    def test_copied_save_takes_the_next_id_everywhere(self):
        a = self.k.create('A', 'PilotA', 1)
        d = self.profile(a)
        d['account_history'] = [{'userId': PI.FIRST, 'amount': 3}]
        with open(self.k.profile(a), 'w', encoding='utf8') as fh:
            json.dump(d, fh, ensure_ascii=False, indent=1)
        b = self.k.duplicate(a)
        copy = self.profile(b)
        self.assertEqual((copy['pilot']['userId'], copy['account_history'][0]['userId']), (PI.FIRST + 1, PI.FIRST + 1))
        self.assertEqual(self.profile(a)['pilot']['userId'], PI.FIRST)       # the original keeps its id


if __name__ == '__main__':
    unittest.main()
