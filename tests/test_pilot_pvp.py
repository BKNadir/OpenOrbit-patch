"""Auto Mode, PvP quests (fork, user report 2026-12-19: the ship stayed in 5-3 for a PvP quest with two enemy pilots it could not attack):
a map with no enemy pilot the hero may attack for PVP_IDLE_SEC is set aside for PVP_SKIP_SEC, and the quest step waits while no map has one."""
import os, sys, tempfile, unittest
from types import SimpleNamespace as NS

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'server'))
if not os.environ.get('OO_SAVE_DIR'):
    _T = tempfile.mkdtemp(prefix='oo_pvp_')
    os.environ['OO_SAVE_DIR'], os.environ['OO_LOG_DIR'] = os.path.join(_T, 'save'), os.path.join(_T, 'logs')
from pilot.act import players as PL     # noqa: E402


class Act(PL.Players):
    def __init__(self):
        self.lines = []
        self.p = NS(d={'pilot': {'factionId': 1}})
        self.w = NS(map_id=93, npcs={}, log=self.lines.append)


class Idle(unittest.TestCase):
    def test_map_set_aside_after_idle(self):
        a = Act()
        a.pvp_idle(1000.0, [dict(ok=False)])
        self.assertEqual(getattr(a, 'pvp_skip', {}), {})
        a.pvp_idle(1000.0 + PL.PVP_IDLE_SEC - 1, [dict(ok=False)])
        self.assertEqual(getattr(a, 'pvp_skip', {}), {})
        a.pvp_idle(1000.0 + PL.PVP_IDLE_SEC, [])
        self.assertEqual(a.pvp_skip, {93: 1000.0 + PL.PVP_IDLE_SEC + PL.PVP_SKIP_SEC})
        self.assertTrue(a.lines and 'map left' in a.lines[0])

    def test_a_target_resets_the_clock(self):
        a = Act()
        a.pvp_idle(1000.0, [])
        a.pvp_idle(1100.0, [dict(ok=True)])
        a.pvp_idle(1200.0, [])
        a.pvp_idle(1200.0 + PL.PVP_IDLE_SEC - 1, [])
        self.assertEqual(getattr(a, 'pvp_skip', {}), {})


if __name__ == '__main__':
    unittest.main()
