"""Bots: ship modules and Quantum Fluid Cores (fork, user request 2026-12-18: everything a player can do, the bots can do).

- a normal module sold for the bot's ship is a shopping candidate, bought into gear['modules'], and it raises the values;
- a module for another ship, or a second one of the same type, does not count;
- an unstable module from a drop is rolled (ship_module.roll); one that fits none of its ships is recycled for Unstable Shards;
- a boss level of Deep Space Echoes leaves an Echo chest: opened with a bought key it gives a QFC bound to the ship, forged with Luminaflux;
- the live laser shot follows the modules (damage against aliens / players).
"""
import os, random, sys, tempfile, unittest

if not os.environ.get('OO_SAVE_DIR'):
    _T = tempfile.mkdtemp(prefix='oo_bmo_')
    os.environ['OO_SAVE_DIR'], os.environ['OO_LOG_DIR'] = os.path.join(_T, 'save'), os.path.join(_T, 'logs')
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'server', 'test'))
sys.path.insert(0, os.path.join(ROOT, 'server'))

import test_pve_events as T        # noqa: E402,F401  (sets argv and a temporary folder)
import qfc as QF                     # noqa: E402
import ship_module as SM             # noqa: E402
from bot import loot as LT           # noqa: E402
from bot import manager as MGR       # noqa: E402
from bot import modules as MO        # noqa: E402
from bot import personality as PS    # noqa: E402
from bot import ship as BG           # noqa: E402


def bot():
    random.seed(11)
    package = dict(name='bmo', mode='normal', settings=dict(signup_sec=0, catchup_hours=0), roster=PS.generate_roster(5, 1, (1, 1, 1), 'en'))
    b = MGR.Manager(package, None, log=lambda *x: None).bots[0]
    b.k['gear']['ship'] = 'ship_goliath'
    b.k['gear']['laser'] = {'equipment_weapon_laser_lf-3': 15}
    b.k['gear']['shield'] = {'equipment_generator_shield_sg3n-b02': 15}
    b.k['level'], b.k['credits'], b.k['uridium'] = 20, 10 ** 9, 10 ** 8
    b.loadout_changed()
    return b


class Modules(unittest.TestCase):
    def test_shop_buy_and_effect(self):
        b = bot()
        c = {x[3]: x for x in MO.candidates(b)}
        self.assertIn('equipment_shipupgrade_dmg-gp01', c)                   # sold for the Goliath (ship_modules.json ships)
        self.assertNotIn('equipment_shipupgrade_dmg-cht01', c)               # Cyborg, Hecate ... only
        self.assertFalse(any(SM.unstable(l) for l in c))
        hp_module = 'equipment_shipupgrade_hp-c01'                          # +10 % HP on the Citadel (ship_modules.json)
        b.k['gear']['ship'] = 'ship_citadel'
        b.loadout_changed()
        hp = b.value()['hp']
        self.assertTrue(b.add(hp_module))
        self.assertAlmostEqual(b.value()['hp'] / hp, 1 + SM.M[hp_module]['effects']['hp'], places=3)
        self.assertNotIn(hp_module, {x[3] for x in MO.candidates(b)})
        b.k['gear']['ship'] = 'ship_goliath'
        b.loadout_changed()
        self.assertEqual(MO.effects(b.k['gear']), {})                      # not on another ship

    def test_one_of_a_type(self):
        g = {'ship': 'ship_goliath', 'modules': [{'loot': 'equipment_shipupgrade_dmg-gp01'}, {'loot': 'equipment_shipupgrade_dmg-gp01'}]}
        self.assertAlmostEqual(MO.effects(g)['pvp'], SM.M['equipment_shipupgrade_dmg-gp01']['effects']['pvp'])

    def test_unstable_rolled_or_recycled(self):
        b = bot()
        loot = 'equipment_shipupgrade_dmg-x1'
        rng = random.Random(5)
        for _ in range(30):
            MO.equip(b, loot, rng)
        kept = [m for m in b.k['gear'].get('modules') or () if m['loot'] == loot]
        shards = LT.stock(b).get(MO.SHARD, 0)
        self.assertTrue(kept or shards)
        for m in kept:
            self.assertTrue(m['attribute'] and m['ships'])
        self.assertEqual(shards % SM.restab(loot)['refund'], 0)
        self.assertLessEqual(len(b.k['gear']['modules']), MO.MAX_KEPT)

    def test_live_shot(self):
        b = bot()
        random.seed(3)
        bare = BG._fire(b, pvp=True)
        b.k['gear']['modules'] = [{'loot': 'equipment_shipupgrade_dmg-gp01'}]
        random.seed(3)
        self.assertAlmostEqual(BG._fire(b, pvp=True) / bare, 1 + SM.M['equipment_shipupgrade_dmg-gp01']['effects']['pvp'], places=2)


class Cores(unittest.TestCase):
    def test_echo_chest_core_and_forge(self):
        b = bot()
        u = b.k['uridium']
        got = MO.echo_chest(b, 5, random.Random(2))                    # level 5 is a boss level: Common Echo Chest (new_systems.json echo_level)
        self.assertEqual(len(got), 1)
        self.assertLess(b.k['uridium'], u)                               # the key was bought
        core = b.k['gear']['qfc'][0]
        self.assertTrue(core['loot'].startswith(QF.PREFIX))
        self.assertEqual((core['ship'], core['level'], len(core['attributes'])), ('ship_goliath', 1, 1))
        self.assertEqual(MO.echo_chest(b, 6, random.Random(2)), [])         # not a boss level
        before = b.value()['power']
        for _ in range(QF.MAX_LV + 3):
            MO.forge(b, random.Random(4))
        self.assertEqual(core['level'], QF.MAX_LV)
        self.assertEqual(len(core['attributes']), QF.D['max_attributes'])     # new attributes at 5 and 10
        self.assertGreater(b.value()['power'], before * 0.999)
        b.k['gear']['ship'] = 'ship_phoenix'
        self.assertEqual(MO.effects(b.k['gear']), {})                      # bound to its ship

    def test_no_money_no_key(self):
        b = bot()
        b.k['uridium'] = 0
        self.assertEqual(MO.echo_chest(b, 5), [])


if __name__ == '__main__':
    unittest.main()
