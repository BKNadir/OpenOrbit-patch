"""Bot clans' ranks (fork, user request 2026-12-19): the four-tier ladder of older clans moves under a co-leader, and in a clan the bots
do not run a newcomer gets the rank with the fewest rights (bot/clan_management.py; the whole ladder: server/test/test_bot_clan_management.py)."""
import os, sys, tempfile, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'server'))
if not os.environ.get('OO_SAVE_DIR'):
    _T = tempfile.mkdtemp(prefix='oo_ranks_')
    os.environ['OO_SAVE_DIR'], os.environ['OO_LOG_DIR'] = os.path.join(_T, 'save'), os.path.join(_T, 'logs')
from bot import clan_management as CMG     # noqa: E402


class Ranks(unittest.TestCase):
    def test_old_ladder_moves_under_a_co_leader(self):
        k = {'ranks': [{'id': 5, 'name': 'Officer', 'rights': []}, {'id': 6, 'name': 'Recruit', 'rights': []}],
             'management': {'rank_tier': {'5': 0, '6': 3}}}
        self.assertEqual(CMG._tiers(k), {5: CMG.OFFICER, 6: CMG.RECRUIT})
        self.assertEqual(CMG._tiers(k), {5: CMG.OFFICER, 6: CMG.RECRUIT})          # once
        self.assertEqual(CMG._tier_rank(k, CMG.MEMBER), 6)                          # the closest one below
        self.assertEqual(CMG._tier_rank(k, CMG.CO_LEADER), 5)

    def test_lowest_rank_for_newcomers(self):
        k = {'ranks': [{'id': 1, 'name': 'Chef', 'rights': ['news', 'tax']}, {'id': 2, 'name': 'Sous chef', 'rights': ['news']},
                       {'id': 3, 'name': 'Membre', 'rights': []}, {'id': 4, 'name': 'Recrue', 'rights': []}]}
        self.assertEqual(CMG.lowest_rank(k), 4)
        self.assertEqual(CMG.lowest_rank({'ranks': []}), 0)


if __name__ == '__main__':
    unittest.main()
