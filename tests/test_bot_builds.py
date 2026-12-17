"""Bots: several ships per pilot, group roles built from them, and the drone and no-step-back shopping rules."""
import os
import random
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'server'))
os.environ.setdefault('OO_SAVE_DIR', tempfile.mkdtemp())
from bot import builds as BD
from bot import catalog as K
from bot.goals import shopping as SHOP

LF3 = 'equipment_weapon_laser_lf-3'
B02 = 'equipment_generator_shield_sg3n-b02'


class FakeBot:
    """The parts of bot.state.Bot the build and shopping code reads."""
    _uid = 1800000000

    def __init__(self, ship, level=20, uridium=0, credits=0, drones=None, design=None, traits=None):
        FakeBot._uid += 1
        self.uid = FakeBot._uid
        self.name = 'pilot%d' % self.uid
        self.level, self.company, self.online, self.dead_until, self.game_map = level, 1, True, 0, 1
        self.permission = {}
        self.r = random.Random(self.uid)
        self.memory = NS(relation=lambda name, now=None: 0.0)
        self.traits = dict({'helpfulness': 0.3, 'risk': 0.6}, **(traits or {}))
        gear = {'ship': ship, 'laser': {LF3: 40}, 'shield': {B02: 20}, 'speed': {}, 'drone': dict(drones or {'drone_iris': 8}),
                'ammunition': 'ammunition_laser_lcb-10'}
        if design:
            gear['drone_design'] = {'design': [design] * sum(gear['drone'].values())}
        self.k = {'gear': gear, 'uridium': uridium, 'credits': credits}
        self.changed = 0

    def o(self, name):
        return self.traits.get(name, 0.5)

    def shield_share(self):
        return 0.6

    def loadout_changed(self):
        self.changed += 1


class BuildTest(unittest.TestCase):
    def test_role_ranking_prefers_the_best_variant_owned(self):
        """User example 2026-12-17: Hammerclaw Plus > Hammerclaw > Aegis variants > Aegis; the best one owned is flown."""
        b = FakeBot('ship_goliath')
        b.k['hangar'] = ['ship_goliath', 'ship_aegis', 'ship_a-elite']
        self.assertEqual(BD.best_for(b, 'engineer'), 'ship_a-elite')
        b.k['hangar'].append('ship_hammerclaw')
        self.assertEqual(BD.best_for(b, 'engineer'), 'ship_hammerclaw')
        self.assertIsNone(BD.best_for(b, 'healer'))

    def test_abilities_count_beyond_the_lasers(self):
        """User 2026-12-17: a ship is not better because it has more lasers; abilities make it dangerous in a group."""
        b = FakeBot('ship_goliath')
        raw = lambda s: K.values(dict(b.k['gear'], ship=s), 0.6)['power']
        self.assertGreater(BD.worth(b, 'ship_spectrum', grouped=True) / raw('ship_spectrum'), BD.worth(b, 'ship_goliath', grouped=True) / raw('ship_goliath'))
        self.assertGreater(BD.worth(b, 'ship_citadel', grouped=True), BD.worth(b, 'ship_citadel'))

    def test_group_gets_tanks_engineer_healer_then_damage(self):
        tanks = [FakeBot('ship_goliath') for _ in range(2)]
        tanks[0].k['hangar'] = ['ship_goliath', 'ship_citadel']
        tanks[1].k['hangar'] = ['ship_goliath', 'ship_c-elite']
        engineer = FakeBot('ship_goliath')
        engineer.k['hangar'] = ['ship_goliath', 'ship_aegis']
        healer = FakeBot('ship_solace')
        dps = FakeBot('ship_aegis')
        dps.k['hangar'] = ['ship_aegis', 'ship_spectrum']
        bots = tanks + [engineer, healer, dps]
        y = NS(bots=bots)
        g = NS(members=[b.uid for b in bots])
        out = BD.assign(y, g)
        self.assertEqual(sorted(r for r, _ in out.values()), ['dps', 'engineer', 'healer', 'tank', 'tank'])
        self.assertEqual(engineer.k['gear']['ship'], 'ship_aegis')
        self.assertEqual(tanks[1].k['gear']['ship'], 'ship_c-elite')
        self.assertEqual(healer.k['gear']['ship'], 'ship_solace')
        self.assertEqual(out[dps.uid][0], 'dps')
        self.assertEqual(BD.missing(y, g), [])

    def test_role_ship_bought_into_the_hangar_when_comfortable(self):
        b = FakeBot('ship_goliath', uridium=1_000_000, traits={'helpfulness': 0.9})
        c = BD.role_purchase(b, {'U': b.k['uridium'], 'C': 0})
        self.assertEqual(c[3], 'ship_solace')
        poor = FakeBot('ship_goliath', uridium=300_000, traits={'helpfulness': 0.9})
        self.assertIsNone(BD.role_purchase(poor, {'U': poor.k['uridium'], 'C': 0}))       # 250,000 U x ROLE_BUY_KEEP not reached

    def test_drone_with_a_full_set_is_not_a_loss(self):
        """State of 2026-12-17: with 5 Hercules drones an Iris counted as a loss (the set bonus counted as lost), Flax were never swapped."""
        e = {'ship': 'ship_goliath', 'laser': {LF3: 40}, 'shield': {B02: 20}, 'speed': {}, 'drone': {'drone_flax': 4, 'drone_apis': 1},
             'drone_design': {'design': ['drone_designs_hercules'] * 5}}
        y = {a: dict(v) if isinstance(v, dict) else v for a, v in e.items()}
        y['drone']['drone_iris'] = 1
        SHOP.keep_set(e, y)
        self.assertGreater(K.values(y)['power'], K.values(e)['power'])

    def test_flax_swapped_for_iris_first(self):
        b = FakeBot('ship_goliath', uridium=500_000, drones={'drone_flax': 8})
        cands = [(5.0, 'U', 250000, 'ship_spectrum'), (1.0, 'U', 15000, 'drone_iris'), (2.0, 'U', 1080000, 'drone_apis')]
        self.assertEqual(SHOP.flax_exchange(b, cands, {'U': 100, 'C': 0})[3], 'drone_iris')     # the reserve does not hold the Iris back
        b.k['gear']['drone'] = {'drone_iris': 8}
        self.assertIsNone(SHOP.flax_exchange(b, cands, {'U': 500_000, 'C': 0}))              # the Apis is not affordable yet


if __name__ == '__main__':
    unittest.main()
