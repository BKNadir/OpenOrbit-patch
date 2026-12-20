"""Auto Mode: the modes' order (primary, secondary, tertiary) and the Helper mode (fork, user request 2026-12-18).

- settings: 'modes' is cleaned (known modes, no repeats, at most 3); older settings build it from 'mode' and the 'then' chain; 'mode'
  changed alone becomes the primary;
- order: a mode that ended gives way to the next one of the list (one that ended a moment ago is skipped); the modes above the running
  one are tried again after RETRY_SEC (climb), Helper only when there is someone to help;
- Helper: the member helped (the named one, else the weakest: level, then HP); the pilots firing at it first (the nearest); its target,
  unless it destroys it alone within quick_sec (then its attackers); the ship stays within follow_dist of the member.
"""
import sys
import unittest
import unittest.mock
from pathlib import Path
from types import SimpleNamespace as NS

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'server'))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from pilot import config as C              # noqa: E402
from pilot.tasks import helper as HELP     # noqa: E402
from pilot.tasks import modes as MODES     # noqa: E402


class Settings(unittest.TestCase):
    def test_modes(self):
        self.assertEqual(C.clean({})['modes'], ['hunt'])
        self.assertEqual(C.clean({'modes': ['helper', 'gate', 'helper', 'nope', 'quest', 'mining']})['modes'], ['helper', 'gate', 'quest'])
        old = C.clean({'mode': 'gate', 'gates': {'then': 'quest'}, 'quests': {'then': 'mining'}})
        self.assertEqual((old['modes'], old['mode']), (['gate', 'quest', 'mining'], 'gate'))
        moved = C.clean({'modes': ['gate', 'quest'], 'mode': 'mining'})      # 'mode' changed by an older writer: the primary
        self.assertEqual(moved['modes'], ['mining', 'gate', 'quest'])
        self.assertEqual(C.clean({'modes': ['helper', 'hunt'], 'mode': 'hunt'})['modes'], ['helper', 'hunt'])     # a stale 'mode' of the list
        self.assertEqual(C.clean({})['helper']['quick_sec'], 30)


def ally(uid, level=10, hp=100, x=1000, y=1000, target=None, firing=False, dps=1000.0, name=None, here=True):
    return dict(id=uid, uid=uid, kind='player', name=name or 'P%d' % uid, level=level, map=1, here=here, x=x, y=y, hp=hp, hp_max=100,
                shield=0, shield_max=0, target=target, firing=firing, dps=dps)


def npc(i, x, y, hp=1000, engaged=False):
    return dict(id=i, tip='71', name='A%d' % i, x=x, y=y, hp=hp, hp_max=hp, shield=0, shield_max=0, ok=True, engaged=engaged,
                fire_range=500, range=500)


class FakeAct:
    def __init__(self, allies, attackers=((), ())):
        self._allies, self._att = allies, attackers

    def allies(self, now):
        return self._allies

    def ally_attackers(self, a, now):
        return self._att


def pilot(allies=(), attackers=((), ()), modes=('hunt',), **helper):
    cfg = C.clean({'modes': list(modes), 'helper': helper})
    p = NS(cfg=cfg, act=FakeAct(list(allies), attackers), ward_id=None, ended={}, climb_at=-1e9, run_mode=None, waiting=False, notes=[])
    p.note = lambda *a: p.notes.append(a)
    return p


def snap(npcs=(), hero=(0, 0), R=650):
    return dict(hero=hero, R=R, npcs=list(npcs), map=1)


class Ward(unittest.TestCase):
    def test_the_weakest_then_kept(self):
        p = pilot([ally(1, level=20), ally(2, level=8, hp=90), ally(3, level=8, hp=40)])
        self.assertEqual(HELP.ward(p, 0)['uid'], 3)                 # lowest level, then lowest HP
        p.act._allies[2]['hp'] = 100                                # healed: the same member is kept
        self.assertEqual(HELP.ward(p, 0)['uid'], 3)
        p2 = pilot([ally(1, level=20, name='Boss'), ally(2, level=8)], member='boss')
        self.assertEqual(HELP.ward(p2, 0)['uid'], 1)
        self.assertIsNone(HELP.ward(pilot([]), 0))


class Targets(unittest.TestCase):
    def test_pilots_firing_at_the_member_first_the_nearest(self):
        a = ally(1, target=10, firing=True)
        p = pilot([a], attackers=([11], [dict(id=90, x=3000, y=0, kind='player'), dict(id=91, x=500, y=0, kind='bot')]))
        kind, it = HELP.pick(p, a, snap([npc(10, 1200, 1000), npc(11, 900, 900, engaged=True)]), 0)
        self.assertEqual((kind, it['id']), ('pilot', 91))

    def test_quick_kill_leaves_the_target_to_the_member(self):
        a = ally(1, target=10, firing=True, dps=1000.0)
        s = snap([npc(10, 1200, 1000, hp=5000), npc(11, 900, 900), npc(12, 300, 300)])
        p = pilot([a], attackers=([11], []))
        self.assertEqual(HELP.pick(p, a, s, 0)[1]['id'], 11)          # 5 s for the member alone: its attacker instead
        s['npcs'][0]['hp'] = 100000                                  # 100 s: the same target
        self.assertEqual(HELP.pick(p, a, s, 0)[1]['id'], 10)
        self.assertEqual(HELP.pick(pilot([a]), a, snap([npc(10, 1200, 1000, hp=5000)]), 0)[1]['id'], 10)    # nothing else: its target

    def test_attackers_then_own_attackers_then_nothing(self):
        a = ally(1)
        self.assertEqual(HELP.pick(pilot([a], ([11], [])), a, snap([npc(11, 900, 900)]), 0)[1]['id'], 11)
        self.assertEqual(HELP.pick(pilot([a]), a, snap([npc(12, 100, 100, engaged=True)]), 0)[1]['id'], 12)
        self.assertEqual(HELP.pick(pilot([a]), a, snap([npc(12, 100, 100)]), 0), (None, None))


class Placing(unittest.TestCase):
    def test_the_allys_own_alien_though_not_ours(self):
        """User report 2026-12-20: in Helper mode the hero only followed. The alien the member fights is tagged by it, or fights the member
        (a player bot): not ours to hunt (ok) but ours to help with (ally_ok, act/base.ally_attackable)."""
        a = ally(1, target=7, firing=True)
        p = pilot([a])
        theirs = dict(npc(7, 1200, 1000), ok=False, ally_ok=True)
        s = dict(hero=(900, 1000), R=650, npcs=[theirs, dict(npc(8, 1300, 1000), ok=False, ally_ok=False)])
        self.assertEqual(HELP.pick(p, a, s, 0)[1]['id'], 7)
        a['firing'] = False
        self.assertEqual(HELP.pick(p, a, s, 0), (None, None))                     # someone else's alien: still not

    def test_ally_attackable(self):
        """The aliens of a player bot of the group or of an allied clan are the hero's to help with; another's are not."""
        from pilot.act.base import Base
        friend = NS(bot=NS(uid=50, k={'clan': 3}))
        stranger = NS(bot=NS(uid=60, k={'clan': 9}))
        w = NS(npcs={101: friend, 102: stranger}, is_group_member=lambda uid: False, own_tag=lambda t: t is None, shared=None)
        act = NS(w=w, immune=lambda n, now, ammo: False, friendly_clan=lambda c: c == 3)
        act.ally_bot = lambda m: Base.ally_bot(act, m)
        act.ally_tag = lambda who: Base.ally_tag(act, who)
        alien = lambda target, tag=None: NS(bot_target=target, tag=tag)
        with unittest.mock.patch('world.tag_owner', lambda n, now: n.tag):
            self.assertTrue(Base.ally_attackable(act, alien(101), 0, None))
            self.assertFalse(Base.ally_attackable(act, alien(102), 0, None))
            self.assertTrue(Base.ally_attackable(act, alien(None, ('b', 50)), 0, None))
            self.assertFalse(Base.ally_attackable(act, alien(None, ('b', 60)), 0, None))
            w.is_group_member = lambda uid: uid == 60
            self.assertTrue(Base.ally_attackable(act, alien(102), 0, None))

    def test_stays_by_the_member(self):
        a = ally(1, x=1000, y=0)
        s = snap(hero=(0, 0))
        p = HELP.place(s, a, None, 500)                              # far from the member: next to it
        self.assertLess(abs(p[0] - 800), 1)
        self.assertIsNone(HELP.place(snap(hero=(900, 0)), a, None, 500))
        it = npc(5, 4000, 0)                                         # a target far beyond: pulled back within follow of the member
        q = HELP.place(snap(hero=(1000, 0)), a, it, 500)
        self.assertLessEqual(abs(q[0] - 1000), 500 + 1)


class Order(unittest.TestCase):
    def test_next_and_climb(self):
        p = pilot([], modes=('helper', 'gate', 'hunt'))
        p.run_mode = 'gate'
        self.assertEqual(MODES.next_mode(p, 'gate', 100), 'hunt')
        p.ended['hunt'] = 90
        self.assertIsNone(MODES.next_mode(p, 'gate', 100))
        self.assertIsNone(MODES.climb(p, 100))                      # nobody to help: Helper does not take over
        p.act._allies = [ally(1)]
        p.climb_at = 100 - MODES.RETRY_SEC
        self.assertEqual(MODES.climb(p, 100), 'helper')
        self.assertIsNone(MODES.climb(p, 110))                      # checked once per RETRY_SEC
        p.ended['helper'], p.climb_at = 200, 0
        self.assertIsNone(MODES.climb(p, 230))                       # ended a moment ago
        p.climb_at = 0
        self.assertEqual(MODES.climb(p, 200 + MODES.RETRY_SEC), 'helper')


class GateClimb(unittest.TestCase):
    """User report 2026-12-18: Galaxy gate (primary) was tried every minute although its gate could not be built (parts missing, the
    spin budget spent), interrupting the secondary mode each time: it is tried again only when a gate of its list can be played."""

    def test_only_a_buildable_gate(self):
        p = pilot([], modes=('gate', 'quest'))
        p.run_mode = 'quest'
        p.act.in_gate = lambda key=None: False
        info = {'zeta': dict(ready=False, built=False, producible=True, energy=0, spin_price=100)}
        p.act.gate_info = lambda k: info.get(k)
        p.act.money = lambda cur: 10 ** 6
        p.cfg['gates'].update(keys=['zeta'], build_budget=80)
        p.stats = NS(get=lambda k, d=0: 80, d={'spent_uridium_build': 80})
        from pilot.tasks import gates as GATES
        with unittest.mock.patch.object(GATES, 'build_left', lambda pilot, price: 0):
            self.assertFalse(MODES.feasible(p, 'gate', 1000))           # no energy, budget spent: not tried
            info['zeta']['energy'] = 3                                   # free energy: spins possible
            self.assertTrue(MODES.feasible(p, 'gate', 1000))
            info['zeta'].update(energy=0, built=True)
            self.assertTrue(MODES.feasible(p, 'gate', 1000))


class LiveOrder(unittest.TestCase):
    """On a real World (test_pilot.Live's setting): Helper first with nobody in the group gives way to Hunt; a group bot of the map
    becomes the member helped and the bot comes back to Helper once it is there."""

    def setUp(self):
        import test_pilot as TP
        TP.Live.setUp(self)
        self.TP = TP

    def enable(self, **kw):
        self.TP.Live.enable(self, **kw)

    def test_helper_without_group_then_back(self):
        import time
        self.enable(modes=['helper', 'hunt'])
        t = time.time()
        self.pilot.step(t)
        self.assertEqual(self.pilot.run_mode, 'hunt')
        self.assertTrue(any('Switching to' in line for line in self.logs), self.logs)
        n = self.w.spawn_npc_at('84', 10500, 6000)                 # a group member's ship on the map (a player bot of the group)
        n.bot = NS(uid=777, name='Weak', level=3, value=lambda: {'dps': 500})
        self.w.is_group_member = lambda uid: uid == 777
        self.assertEqual([a['name'] for a in self.pilot.act.allies(t)], ['Weak'])
        self.pilot.step(t + MODES.RETRY_SEC + 1)
        self.assertEqual(self.pilot.run_mode, 'helper')
        self.pilot.step(t + MODES.RETRY_SEC + 2)
        self.assertIn(self.pilot.mode, ('follow', 'fight'))


if __name__ == '__main__':
    unittest.main()
