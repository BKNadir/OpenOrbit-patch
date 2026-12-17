"""Auto Mode: the P.E.T. gear when the ship or the P.E.T. is low on HP (pilot/tasks/support.low_hp_gear)."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'server'))
import pet as PETM
from pilot import config as C
from pilot.tasks import support as SUP


class FakeAct:
    HP_LINK, COMBO_REPAIR, REPAIR_PET = PETM.HP_LINK, PETM.COMBO_REPAIR, PETM.REPAIR_PET

    def __init__(self, gears):
        self.gears = gears

    def pet_gears(self):
        return self.gears


def state(gear=PETM.GUARD, hp_pct=100.0, linked=False, link_ready=True):
    return dict(gear=gear, hp_pct=hp_pct, linked=linked, link_ready=link_ready)


class LowHpGear(unittest.TestCase):
    def setUp(self):
        self.c = C.clean({'pet': {'enabled': True, 'low_hp_pct': 40, 'low_hp_gear': PETM.REPAIR_PET, 'hp_link_pct': 40}})['pet']
        self.all = [PETM.GUARD, PETM.HP_LINK, PETM.COMBO_REPAIR, PETM.REPAIR_PET]

    def test_ship_low_takes_hp_link_first(self):
        self.assertEqual(SUP.low_hp_gear(FakeAct(self.all), self.c, state(), 30), PETM.HP_LINK)

    def test_hp_link_on_cooldown_falls_back_to_the_next_rule(self):
        c = dict(self.c, ship_repair=True, ship_repair_pct=60)
        self.assertEqual(SUP.low_hp_gear(FakeAct(self.all), c, state(link_ready=False), 30), PETM.COMBO_REPAIR)
        self.assertEqual(SUP.low_hp_gear(FakeAct(self.all), self.c, state(link_ready=False), 30), PETM.REPAIR_PET)   # the panel's choice

    def test_hp_link_switch_off_keeps_the_panel_gear(self):
        c = dict(self.c, hp_link=False)
        self.assertEqual(SUP.low_hp_gear(FakeAct(self.all), c, state(), 30), PETM.REPAIR_PET)

    def test_pet_low_takes_its_repair_gear_until_nearly_full(self):
        act = FakeAct(self.all)
        self.assertEqual(SUP.low_hp_gear(act, self.c, state(hp_pct=20), 90), PETM.REPAIR_PET)
        self.assertEqual(SUP.low_hp_gear(act, self.c, state(gear=PETM.REPAIR_PET, hp_pct=80), 90), PETM.REPAIR_PET)
        self.assertIsNone(SUP.low_hp_gear(act, self.c, state(gear=PETM.REPAIR_PET, hp_pct=97), 90))
        self.assertIsNone(SUP.low_hp_gear(act, dict(self.c, pet_repair=False), state(hp_pct=20), 90))

    def test_pet_repairs_the_ship_under_its_own_threshold(self):
        c = dict(self.c, ship_repair=True, ship_repair_pct=70)
        act = FakeAct(self.all)
        self.assertEqual(SUP.low_hp_gear(act, c, state(), 60), PETM.COMBO_REPAIR)
        self.assertEqual(SUP.low_hp_gear(act, c, state(gear=PETM.COMBO_REPAIR), 85), PETM.COMBO_REPAIR)     # until 95 %
        self.assertIsNone(SUP.low_hp_gear(act, c, state(gear=PETM.COMBO_REPAIR), 96))
        self.assertIsNone(SUP.low_hp_gear(act, self.c, state(), 60))                                         # its box unticked

    def test_the_ship_comes_before_the_pet(self):
        self.assertEqual(SUP.low_hp_gear(FakeAct(self.all), self.c, state(hp_pct=10), 30), PETM.HP_LINK)


if __name__ == '__main__':
    unittest.main()
