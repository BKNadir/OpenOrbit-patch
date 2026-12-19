"""Auto Mode, the Safety tab's Allies card and long trips by the jump CPU (fork, user request 2026-12-19): pilot/tasks/allies.py,
pilot/act/travel.Travel.cpu_jump; the bots' calls for help and group leading: bot/chat_engine.ask_tick, bot/society.lead_group."""
import collections, os, sys, tempfile, unittest
from types import SimpleNamespace as NS
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'server'))
if not os.environ.get('OO_SAVE_DIR'):
    _T = tempfile.mkdtemp(prefix='oo_allies_')
    os.environ['OO_SAVE_DIR'], os.environ['OO_LOG_DIR'] = os.path.join(_T, 'save'), os.path.join(_T, 'logs')
import group as GR                         # noqa: E402
import community as TP                     # noqa: E402
from pilot import config as C              # noqa: E402
from pilot.tasks import allies as AL       # noqa: E402
from pilot.act import travel as TR         # noqa: E402

ME = 100


def pilot(**allies):
    cfg = C.clean({})
    cfg['allies'].update(allies)
    notes = []
    p = NS(cfg=cfg, p=NS(user_id=ME, d={'pilot': {'userName': 'Me', 'clanId': 7, 'factionId': 1}}), calls=collections.deque(),
           call=None, notes=notes, note=lambda key, *a: notes.append(key.format(*a)), view={})
    p.act = NS(is_friend_person=lambda k: k is not None and k.profile.d['pilot'].get('clanId') == 7, map_name=lambda m: 'M%d' % m,
               map_id=lambda: 3)
    return p


def person(uid, name, clan=7, m=3):
    return NS(uid=uid, name=name, profile=NS(d={'pilot': {'clanId': clan}, 'position': {'mapId': m}}))


class Calls(unittest.TestCase):
    def test_an_ally_call_is_answered(self):
        p = pilot(answer_calls=True)
        said = []
        people = {5: person(5, 'Ally'), 6: person(6, 'Stranger', clan=9)}
        p.calls.extend([(1000.0, '/room/clan/7/', 'help 1-4 pls', {'id': '6', 'userId': 'Stranger'}),
                        (1000.0, '/room/clan/7/', 'aide 1-4 svp', {'id': '5', 'userId': 'Ally'})])
        with patch.object(TP, 'find', lambda uid=None, name=None: people.get(uid)), \
                patch.object(AL, 'say_room', lambda pl, path, msg: said.append((path, msg))), patch.object(AL, 'lang', lambda pl: 'fr'):
            AL.read_calls(p, 1001.0)
        self.assertEqual((p.call['name'], p.call['map']), ('Ally', 4))           # the stranger's call is not followed
        self.assertEqual(said, [('/room/clan/7/', "j'arrive")])

    def test_invitations_from_allies_and_neighbours(self):
        p = pilot(accept_invites=True)
        done = []
        people = {5: person(5, 'Far', clan=9, m=8), 6: person(6, 'Neighbour', clan=9, m=3)}
        with patch.object(GR, 'INVITES', {(5, ME): 0, (6, ME): 0}), patch.object(GR, 'group_of', lambda uid: None), \
                patch.object(TP, 'find', lambda uid=None, name=None: people.get(uid)), patch.object(AL, 'me', lambda pl: 'me'), \
                patch.object(GR, 'handle', lambda k, name, f: done.append((name, f['inviterId']))):
            AL.accept(p, 0)
        self.assertEqual(done, [('InvitationAcceptRequest', 6)])                # the one on the same map

    def test_reckless_member_told_then_kicked(self):
        p = pilot(kick_reckless=True)
        g = NS(id=1, leader=ME, members=[ME, 5])
        done, said, deaths = [], [], {5: 3}
        with patch.object(GR, 'group_of', lambda uid: g), patch.object(GR, 'recent_deaths', lambda uid, sec, now=None: deaths[uid]), \
                patch.object(TP, 'find', lambda uid=None, name=None: person(5, 'Rookie')), patch.object(AL, 'me', lambda pl: 'me'), \
                patch.object(AL, 'say_room', lambda pl, path, msg: said.append(msg)), patch.object(AL, 'lang', lambda pl: 'en'), \
                patch.object(GR, 'handle', lambda k, name, f: done.append(name)):
            AL.lead(p, 10.0)
            self.assertEqual(done, [])
            self.assertIn('stay close', said[-1])
            deaths[5] = 5
            AL.lead(p, 20.0)
        self.assertEqual(done, ['KickMemberRequest'])


class ChatWatch(unittest.TestCase):
    def test_every_room_line_reaches_the_watchers(self):
        import chat as CH
        c = CH.Chat(log=lambda *a: None)
        heard = []
        c.watchers.append(lambda path, msg, user: heard.append((path, msg, user.get('userId'))))
        c.broadcast('/room/clan/7/', 'help 1-4', 'bot5', {'userId': 'Ally', 'id': '5'})
        self.assertEqual(heard, [('/room/clan/7/', 'help 1-4', 'Ally')])
        self.assertFalse(c.say_as(ME, '/room/clan/7/', 'on my way'))           # no chat connection for that player


class CpuJump(unittest.TestCase):
    def travel(self, ajp=True, here_safe=True, moving=False):
        started = []
        items = NS(jump=None, born=0.0, start_jump=lambda dest, loot, now: started.append((dest, loot)) or True)
        w = NS(items=items, p=NS(d={'pilot': {'uridium': 10 ** 6, 'factionId': 1}}), hero_pos=lambda now: (5000, 5000),
               in_pvp_peace=lambda x, y: here_safe, peace_gates=lambda: [{'x': 1000, 'y': 1000}], home_station=lambda: None,
               last_combat=0.0)
        t = TR.Travel.__new__(TR.Travel)
        moves = []
        t.w, t.map_id, t.flying = w, (lambda: 3), (lambda now: moving)
        t.move_to = lambda x, y, now: moves.append((x, y))
        t.jump_cfg = lambda: {'cpu_jump': True, 'cpu_jump_hops': 3}
        import combat_items as CIT
        patches = [patch.object(CIT, 'has_ajp', lambda p: ajp), patch.object(CIT, 'jump_allowed', lambda loot, m: True),
                   patch.object(CIT, 'ajp_locked', lambda p, m: False), patch.object(CIT, 'ajp_price', lambda p, m, h: 0),
                   patch.object(CIT, 'jump_loot', lambda p: None)]
        return t, started, moves, patches

    def test_long_trip_jumps_from_a_safe_zone(self):
        t, started, moves, patches = self.travel(here_safe=False)
        for x in patches:
            x.start()
        self.addCleanup(lambda: [x.stop() for x in patches])
        self.assertIsNone(t.cpu_jump(20, [3, 10, 11], 100.0))                 # two jumps: the portals
        self.assertEqual(t.cpu_jump(20, [3, 10, 11, 12, 20], 100.0), 'moving')
        self.assertEqual(moves, [(1000, 1000)])                                  # to the portal's safe zone first
        self.assertEqual(started, [])
        t.w.in_pvp_peace = lambda x, y: True
        self.assertEqual(t.cpu_jump(20, [3, 10, 11, 12, 20], 100.0), 'jumping')
        self.assertEqual(started, [(20, 'ajp')])

    def test_no_safe_zone_under_fire_keeps_to_the_portals(self):
        # user report 2026-12-19: on 2-5 (another company's map, no safe zone) it stopped in the open and was shot
        t, started, moves, patches = self.travel(here_safe=False)
        for x in patches:
            x.start()
        self.addCleanup(lambda: [x.stop() for x in patches])
        t.w.peace_gates = lambda: []
        t.w.last_combat = 99.0
        self.assertIsNone(t.cpu_jump(20, [3, 10, 11, 12, 20], 100.0))
        self.assertEqual((moves, started), ([], []))
        t.w.last_combat = 0.0                                                    # quiet: it jumps where it is
        self.assertEqual(t.cpu_jump(20, [3, 10, 11, 12, 20], 100.0), 'jumping')

    def test_shot_at_in_the_zone_gives_up_for_a_while(self):
        t, started, moves, patches = self.travel(here_safe=True)
        for x in patches:
            x.start()
        self.addCleanup(lambda: [x.stop() for x in patches])
        route = [3, 10, 11, 12, 20]
        t.w.last_combat = 1000.0
        self.assertEqual(t.cpu_jump(20, route, 1000.0), 'blocked')
        t.w.last_combat = 1000.0 + TR.JUMP_WAIT_SEC                           # still shot at
        self.assertIsNone(t.cpu_jump(20, route, 1000.0 + TR.JUMP_WAIT_SEC + 1))
        self.assertIsNone(t.cpu_jump(20, route, 1100.0))                        # set aside: the portals
        t.w.last_combat = 0.0
        self.assertEqual(t.cpu_jump(20, route, 1000.0 + TR.JUMP_WAIT_SEC + TR.JUMP_SKIP_SEC + 5), 'jumping')


class BotLeader(unittest.TestCase):
    def test_members_follow_or_leave_by_character(self):
        from bot import society as SO
        said, left = [], []
        mk = lambda name, uid, trait: NS(name=name, uid=uid, online=True, o=lambda t, v=trait: v, r=NS(random=lambda: 0.5, uniform=lambda a, b: a),
                                       memory=NS(relation=lambda n, now: 0.0), event=lambda *a, **k: None, k={}, game_map=3)
        lead = mk('Lead', 1, 0.5)
        loyal, rebel = mk('Loyal', 2, 1.0), mk('Rebel', 3, 0.0)
        rebel.r = NS(random=lambda: 0.3, uniform=lambda a, b: a)
        y = NS(name_index={'loyal': loyal, 'rebel': rebel}, speak=lambda b, ch, text, now=None: said.append((b.name, ch)))
        g = NS(leader=1, members=[1, 2, 3])
        forced = []
        with patch.object(SO, 'person_of', lambda uid: NS(name={2: 'Loyal', 3: 'Rebel'}.get(uid, 'Lead'))), \
                patch.object(SO, 'person', lambda b: b), patch.object(GR, 'handle', lambda k, name, f: left.append((k.name, name))), \
                patch.object(GR, 'recent_deaths', lambda uid, sec, now=None: 0), \
                patch('bot.brain.force', lambda b, name, **kw: forced.append(b.name)), \
                patch('bot.speech.template', lambda b, key, **kw: key):
            SO.lead_group(y, lead, g, [], 1000.0)
        self.assertEqual(forced, ['Loyal'])
        self.assertEqual(left, [('Rebel', 'LeaveGroupRequest')])
        self.assertEqual(said[0], ('Lead', 'group'))


if __name__ == '__main__':
    unittest.main()


class FightForAlly(unittest.TestCase):
    """User report 2026-12-20: the hero answered a clan bot's call, joined it and only watched it shoot its aliens."""
    def test_the_allys_own_alien_is_fired_at(self):
        p = pilot()
        p.cfg['helper']['quick_sec'] = 0
        shots, moves = [], []
        p.act.ally_attackers = lambda a, now: ([], [])
        p.act.attack, p.act.move_to = shots.append, lambda x, y, now: moves.append((x, y))
        p.act.fire_rocket = lambda *a: None
        a = dict(id=-5, uid=5, kind='bot', name='Ally', x=1000, y=1000, hp=100, hp_max=100, shield=0, shield_max=0, target=42,
                 firing=True, dps=500.0, here=True)
        s = dict(hero=(0, 0), R=650, map=3, npcs=[dict(id=42, x=1300, y=1000, hp=5000, shield=0, ok=True, engaged=False)])
        self.assertTrue(AL.fight_for(p, a, s, p.cfg, 1000.0))
        self.assertEqual((shots, p.target), ([42], 42))
        a['firing'] = False                                                      # nothing fought, nobody attacking: just follow
        self.assertFalse(AL.fight_for(p, a, s, p.cfg, 1001.0))

    def test_aliens_on_a_bot_ally_are_its_attackers(self):
        from pilot.act.allies import Allies
        alien = NS(alive=True, bot=None, bot_target=-5, engaged=False, id=42)
        other = NS(alive=True, bot=None, bot_target=None, engaged=False, id=43)
        me = NS(npcs={42: alien, 43: other}, shared=None)
        act = NS(w=me)
        aliens, pilots = Allies.ally_attackers(act, dict(id=-5, kind='bot'), 0)
        self.assertEqual((aliens, pilots), ([42], []))


class RepairAlly(unittest.TestCase):
    """User request 2026-12-20: the hero repairs the ally it helps with its repair abilities (group members only: ship_ability.heal_mates)."""
    def test_repairs_a_hurt_group_member_only(self):
        p = pilot()
        used = []
        p.act.use_item = lambda item, now: used.append(item) or True
        s = dict(hero=(0, 0), R=650, map=3, npcs=[])
        a = dict(id=-5, uid=5, name='Ally', x=300, y=0, hp=30, hp_max=100, group=False)
        AL.repair(p, a, s, 1000.0)
        self.assertEqual(used, [])                                     # not in the group: the repair would not reach it
        a['group'] = True
        AL.repair(p, a, s, 1000.0)
        self.assertEqual(used, ['ability_aegis_hp-repair'])
        a['hp'] = 95
        AL.repair(p, a, s, 1001.0)
        self.assertEqual(len(used), 1)                                  # healthy: nothing fired


class BotAcceptsItsHelper(unittest.TestCase):
    def test_a_bot_that_called_for_help_joins_the_clan_mate_who_came(self):
        import random
        from bot import society as SO
        b = NS(help_call_t=1000.0, k={'clan': 7}, r=random.Random(1))
        o = NS(profile=NS(d={'pilot': {'clanId': 7}}))
        with patch('bot.interaction.has_promise', lambda *a: False), patch.object(TP, 'find', lambda uid=None, name=None: o):
            self.assertEqual(sum(SO.decide_group(None, b, 'Me', ME, 1100.0) for _ in range(50)) >= 40, True)
