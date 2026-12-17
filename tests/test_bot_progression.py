"""Bots: the pilot skill tree and the equipment upgrades (fork, user request 2026-12-18: everything a player can do, the bots can do).

- skills: two points a level from level 5, spent in the tree's order with its prerequisites, paid in credits (Seprom in uridium);
  Ship Hull adds HP, Shield Engineering shield, Alien Hunter the laser damage against aliens, Bounty Hunter against players;
- upgrades: a level at a time for the fitted lasers or shield generators, the old upgrade system's uridium price per item, at most 16;
- the values (dps, HP, shield, power) and the live laser shot follow them.
"""
import os, random, sys, tempfile, unittest

if not os.environ.get('OO_SAVE_DIR'):
    _T = tempfile.mkdtemp(prefix='oo_bpg_')
    os.environ['OO_SAVE_DIR'], os.environ['OO_LOG_DIR'] = os.path.join(_T, 'save'), os.path.join(_T, 'logs')
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'server', 'test'))
sys.path.insert(0, os.path.join(ROOT, 'server'))

import test_pve_events as T        # noqa: E402,F401  (sets argv and a temporary folder)
from bot import manager as MGR       # noqa: E402
from bot import personality as PS    # noqa: E402
from bot import progression as PG    # noqa: E402
from bot import ship as BG           # noqa: E402


def bots(test, n=2):
    random.seed(7)
    package = dict(name='bpg', mode='normal', settings=dict(signup_sec=0, catchup_hours=0), roster=PS.generate_roster(5, n, (1, 1, 1), 'en'))
    y = MGR.Manager(package, None, log=lambda *x: None)
    for b in y.bots:
        b.k['gear']['ship'] = 'ship_goliath'
        b.k['gear']['laser'] = {'equipment_weapon_laser_lf-3': 15}
        b.k['gear']['shield'] = {'equipment_generator_shield_sg3n-b02': 15}
        b.loadout_changed()
    return y.bots


class Skills(unittest.TestCase):
    def test_points_order_prerequisites_and_effects(self):
        b = bots(self)[0]
        b.k['level'] = 4
        self.assertEqual(PG.points(b), 0)
        self.assertEqual(PG.invest_skills(b), {})
        b.k['level'], b.k['credits'], b.k['uridium'] = 30, 10 ** 10, 10 ** 8
        before = b.value()
        got = PG.invest_skills(b)
        have = b.k['gear']['skills']
        self.assertEqual(sum(have.values()), PG.points(b))
        for sid, lv in have.items():
            self.assertLessEqual(lv, len(PG.SKILLS[sid]['values']))
            self.assertTrue(PG._prereq_ok({k: v for k, v in have.items()}, PG.SKILLS[sid]), sid)
        self.assertTrue(got)
        after = b.value()
        self.assertGreater(after['hp'], before['hp'])                    # Ship Hull
        self.assertGreater(after['shield'], before['shield'])            # Shield Engineering
        self.assertGreater(after['power'], before['power'])
        self.assertGreaterEqual(PG.laser_factor(b.k['gear']), 1.0)

    def test_no_money_no_skill(self):
        b = bots(self)[0]
        b.k['level'], b.k['credits'], b.k['uridium'] = 30, 0, 0
        self.assertEqual(PG.invest_skills(b), {})

    def test_bounty_hunter_only_against_players(self):
        g = {'skills': {'22a': 2, '11': 0}}
        self.assertAlmostEqual(PG.laser_factor(g, pvp=True), 1.04)
        self.assertAlmostEqual(PG.laser_factor(g, pvp=False), 1.0)


class Upgrades(unittest.TestCase):
    def test_levels_price_and_effect(self):
        b = bots(self)[0]
        b.k['level'], b.k['uridium'] = 20, 10 ** 9
        before = b.value()
        for _ in range(40):
            PG.invest_upgrades(b)
        up = b.k['gear']['upgrade']
        self.assertEqual(up, {'laser': PG.UPGRADE_MAX, 'shield': PG.UPGRADE_MAX})
        after = b.value()
        self.assertAlmostEqual(after['dps'] / before['dps'], 1 + PG.LASER_STEP * PG.UPGRADE_MAX, places=3)
        self.assertAlmostEqual(after['shield'] / before['shield'], 1 + PG.SHIELD_STEP * PG.UPGRADE_MAX, places=3)
        c = bots(self)[1]
        c.k['level'], c.k['uridium'] = 20, PG.upgrade_price(0) * 15 * 2          # too little to keep a reserve
        self.assertEqual(PG.invest_upgrades(c), {})

    def test_the_live_shot_follows_the_upgrades(self):
        b = bots(self)[0]
        random.seed(3)
        bare = BG._fire(b)
        b.k['gear']['upgrade'] = {'laser': 10}
        random.seed(3)
        self.assertAlmostEqual(BG._fire(b) / bare, 1.05, places=2)


if __name__ == '__main__':
    unittest.main()
