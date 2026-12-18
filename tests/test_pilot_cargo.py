"""Auto Mode: a full cargo (fork, user request 2026-12-18; pilot/tasks/economy.sell_goal, pilot/act/economy.py).

- the laboratory first: the ore refined, each chosen part loaded with the best ore it takes, a better ore already loaded kept;
- Palladium goes to the 5-2 trader only from a pirate map (5-1, 5-2, 5-3, where it is collected) and from 15 on;
- the sale where the ship is with an HM-7 (bought only when allowed), else the trip to the station;
- in Hunt the full cargo is emptied with the default settings (it used to wait for the Ore card's sale box).
On test_pilot.Live's real World and a real Shop.
"""
import sys, time, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'server'))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import combat_items as CIT     # noqa: E402
import shop as SH              # noqa: E402
import world as W              # noqa: E402
import test_pilot as TP        # noqa: E402
from pilot.tasks import economy as ECON   # noqa: E402
from pilot.tasks import modes as MODES    # noqa: E402

PROMETIUM, ENDURIUM, TERBIUM, XENOMIT, PROMETID, DURANIUM, PROMERIUM, SEPROM, PALLADIUM = range(9)


class Cargo(unittest.TestCase):
    def setUp(self):
        TP.Live.setUp(self)
        self.pilot.session.shop = SH.Shop(self.p, {}, log=lambda *a: None)
        self.p.d['upgrades'] = {}

    def enable(self, **kw):
        TP.Live.enable(self, **kw)

    def fill(self, ores):
        self.p.d['ores'] = []
        self.p.add_ores(ores)

    def test_laboratory_first(self):
        self.enable()
        self.fill({PROMETIUM: 200, ENDURIUM: 200, TERBIUM: 200, XENOMIT: 10, SEPROM: 50})
        done = self.pilot.act.lab_upgrade(['laser', 'rocket', 'shield', 'speed'])
        up = self.p.d['upgrades']
        self.assertEqual(up['0'][0], SEPROM)                  # lasers: Seprom (x0.6) before the refined Promerium
        self.assertEqual(up['1'][0], SEPROM)
        self.assertEqual(up['3'][0], SEPROM)
        self.assertEqual(up['2'][0], PROMERIUM)                # speed takes no Seprom: the Promerium refined from the raw ore
        self.assertGreater(self.p.ore_count(PROMERIUM) + up['2'][1], 0)
        self.assertEqual(len(done), 4)
        self.fill({PROMETIUM: 100, ENDURIUM: 100})             # only Prometid can be made: the lasers keep their Seprom
        self.pilot.act.lab_upgrade(['laser'])
        self.assertEqual(self.p.d['upgrades']['0'][0], SEPROM)

    def test_palladium_only_from_the_pirate_maps(self):
        self.fill({PALLADIUM: 30})
        act = self.pilot.act
        self.assertFalse(act.palladium_trip(1))
        self.assertTrue(act.palladium_trip(91))
        self.fill({PALLADIUM: 10})
        self.assertFalse(act.palladium_trip(91))              # less than one exchange

    def test_sale_where_the_ship_is_with_an_hm7(self):
        from unittest.mock import patch
        self.enable(cargo=dict(upgrade=False, sell=True, palladium=True, buy_trade_drone=True))
        self.fill({})
        self.fill({PROMETIUM: self.p.cargo_free()})
        s = self.pilot.act.snapshot(time.time(), self.pilot.hunt_cfg(time.time()))
        credits = self.p.d['pilot']['credits']
        self.pilot.set_mode('hunt')
        self.assertTrue(MODES.allows(self.pilot, 'sell'))      # default settings: a full cargo is emptied
        bought = []

        def buy():                                             # the shop's HM-7 (15,000 U): its sales from now on
            bought.append(1)
            self.w.hm7_ready = lambda: True
            return True
        with patch.object(self.pilot.act, 'buy_trade_drone', buy), patch('extras.use', lambda p, loot: 99):
            self.assertIsNone(ECON.sell_goal(self.pilot, s, time.time()))
        self.assertEqual(bought, [1])
        self.assertGreater(self.p.d['pilot']['credits'], credits)
        self.assertEqual(self.p.ore_count(PROMETIUM), 0)

    def test_without_trade_drone_the_station(self):
        self.enable(cargo=dict(upgrade=False, sell=True, palladium=True, buy_trade_drone=False))
        self.fill({})
        self.fill({PROMETIUM: self.p.cargo_free()})
        self.p.d['position'].update(mapId=1, x=10000, y=6000)
        s = self.pilot.act.snapshot(time.time(), self.pilot.hunt_cfg(time.time()))
        self.pilot.set_mode('hunt')
        self.assertFalse(CIT.HM7 in str(self.p.d.get('items', {})) and self.w.hm7_ready())
        from unittest.mock import patch
        with patch.object(self.pilot.act, 'go_to_station', lambda now, maps: 'moving'):
            self.assertEqual(ECON.sell_goal(self.pilot, s, time.time()), 'sell')     # off to the station


if __name__ == '__main__':
    unittest.main()
