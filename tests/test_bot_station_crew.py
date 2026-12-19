"""Bot clans' battle stations (fork, user request 2026-12-19): the crew lines up side by side beside the asteroid, every clan in its own
row, and crews of different companies at the same asteroid fight (bot/goals/station.py, bot/manager.Manager.crew_fight; the race needs
a member there: server/test/test_bot_clan_management.py)."""
import os, random, sys, tempfile, unittest
from types import SimpleNamespace as NS

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'server'))
if not os.environ.get('OO_SAVE_DIR'):
    _T = tempfile.mkdtemp(prefix='oo_crew_')
    os.environ['OO_SAVE_DIR'], os.environ['OO_LOG_DIR'] = os.path.join(_T, 'save'), os.path.join(_T, 'logs')
import cbs as CB                        # noqa: E402
import bot.manager as MGR               # noqa: E402
from bot.goals import station as ST     # noqa: E402


def crew(company, asteroid=1, clan=None, roll=0.0):
    r = random.Random(0)
    r.random = lambda: roll
    return NS(target=NS(name='station'), en_route=None, plan={'asteroid': asteroid}, company=company, dead_until=0,
              k={'clan': clan} if clan else {}, r=r, choice=None)


class Crew(unittest.TestCase):
    def test_side_by_side_rows(self):
        aid = next(iter(CB.ASTEROIDS))
        ax, ay = CB.position(aid)
        row0 = [ST.crew_spot(aid, s, 0) for s in range(4)]
        self.assertEqual(len(set(row0)), 4)
        self.assertEqual(len({y for _, y in row0}), 1)                       # one row
        self.assertTrue(all(abs(x - ax) <= 2 * ST.SPACING for x, _ in row0))   # beside the asteroid
        row1 = [ST.crew_spot(aid, s, 1) for s in range(4)]
        self.assertTrue((row0[0][1] - ay) * (row1[0][1] - ay) < 0)           # the second clan faces it

    def test_crews_of_other_companies_fight(self):
        fights = []
        old = MGR.S.encounter
        MGR.S.encounter = lambda a, b, y, now: fights.append((a, b))
        self.addCleanup(setattr, MGR.S, 'encounter', old)
        m = MGR.Manager.__new__(MGR.Manager)
        a, enemy, mate, other = crew(1), crew(2), crew(1), crew(3, asteroid=2)
        self.assertTrue(m.crew_fight(a, [a, enemy, mate, other], 0))
        self.assertEqual(fights, [(a, enemy)])
        self.assertFalse(m.crew_fight(a, [a, mate, other], 0))                   # same company, another asteroid: no
        a.target = NS(name='grinding')
        self.assertFalse(m.crew_fight(a, [a, enemy], 0))                        # not a crew


class ClanWars(unittest.TestCase):
    def test_clans_at_war_fight_within_one_company(self):
        from unittest.mock import patch
        from bot import society as TP
        fights = []
        m = MGR.Manager.__new__(MGR.Manager)
        a, b, c = crew(1, clan=10, roll=0.0), crew(1, clan=20, roll=0.9), crew(1, clan=30, roll=0.9)
        for x in (a, b, c):
            x.o = lambda trait: 0.5
            x.target = None
        war = lambda x, y: 3 if {x.k['clan'], y.k['clan']} == {10, 20} else 0
        with patch.object(MGR.S, 'encounter', lambda p, q, y, now: fights.append((p, q))), patch.object(TP, 'clan_relation', war):
            self.assertTrue(m.war_fights([a, b, c], 0))
        self.assertEqual(fights, [(a, b)])                                           # the clan at war, not the third one

    def test_pilot_quests_take_own_company_maps(self):
        from pilot.act import quests as AQ
        q = AQ.Quests.__new__(AQ.Quests)
        q.company = lambda: 2
        ids = {v: k for k, v in AQ.H.NAMES.items()}
        maps = [ids[n] for n in ('1-3', '2-3', '3-3', '4-4')]
        self.assertEqual(q.own_first(maps), [ids['2-3']])
        q.company = lambda: 0
        self.assertEqual(q.own_first(maps), [ids['4-4']])


if __name__ == '__main__':
    unittest.main()
