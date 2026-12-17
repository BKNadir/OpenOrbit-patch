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
        self.level, self.company, self.online, self.dead_until, self.game_map, self.target = level, 1, True, 0, 1, None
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

    def team(self, *hangars):
        bots = []
        for h in hangars:
            b = FakeBot(h[0])
            b.k['hangar'] = list(h)
            bots.append(b)
        return bots, NS(bots=bots), NS(members=[b.uid for b in bots])

    def test_rampart_profile_for_bosses(self):
        """Boss team: tank, heal right behind it, engineer, second tank, marker, then the boss killers."""
        bots, y, g = self.team(('ship_goliath', 'ship_citadel'), ('ship_goliath', 'ship_c-elite'), ('ship_goliath', 'ship_aegis'),
                               ('ship_solace',), ('ship_goliath', 'ship_spearhead'), ('ship_goliath', 'ship_venom'))
        out = BD.assign(y, g, 'rampart')
        roles = {b.k['gear']['ship']: out[b.uid][0] for b in bots}
        self.assertEqual(roles, {'ship_c-elite': 'tank', 'ship_citadel': 'tank', 'ship_aegis': 'engineer', 'ship_solace': 'healer',
                                 'ship_spearhead': 'marker', 'ship_venom': 'boss'})
        self.assertEqual(BD.missing(y, g, 'rampart'), ['boss', 'boss'])

    def test_combo_slots_wait_for_enough_members(self):
        """A marker only pays with several guns on the target: in a pair the Spearhead owner deals damage instead."""
        bots, y, g = self.team(('ship_goliath', 'ship_citadel'), ('ship_goliath', 'ship_spearhead'))
        out = BD.plan(y, g, 'rampart')
        self.assertEqual(sorted(r for r, _ in out.values()), ['dps', 'tank'])

    def test_shield_breakers_only_in_pvp(self):
        bots, y, g = self.team(('ship_goliath', 'ship_citadel'), ('ship_solace',), ('ship_goliath', 'ship_diminisher'))
        self.assertEqual(BD.plan(y, g, 'assault')[bots[2].uid][0], 'shieldbreak')
        self.assertEqual(BD.plan(y, g, 'sweep')[bots[2].uid][0], 'dps')

    def test_profile_follows_the_activity(self):
        bots, y, g = self.team(('ship_goliath',), ('ship_goliath',))
        self.assertEqual(BD.profile_for(y, g), 'sweep')
        bots[0].target = NS(name='pvp')
        self.assertEqual(BD.profile_for(y, g), 'assault')

    def test_role_ship_bought_into_the_hangar_when_comfortable(self):
        b = FakeBot('ship_goliath', uridium=1_000_000, traits={'helpfulness': 0.9})
        c = BD.role_purchase(b, {'U': b.k['uridium'], 'C': 0})
        self.assertEqual(c[3], 'ship_solace')
        m = FakeBot('ship_goliath', uridium=1_000_000, traits={'helpfulness': 0.3, 'risk': 0.6, 'aggression': 0.3, 'ambition': 0.3})
        self.assertEqual(BD.role_purchase(m, {'U': m.k['uridium'], 'C': 0})[3], 'ship_spearhead')       # the cheapest marker sold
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
