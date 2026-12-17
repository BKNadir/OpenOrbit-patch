"""Bots use the particle weapons and the extras a player does (fork, user request 2026-12-17: "the bots must be like real players").

- shopping: from level 12 the next cannon quality of each type, breakers, drives and lenses are candidates with their uridium price;
  equipping fills the ship's slots (one cannon of each type, the weakest breaker / drive replaced when full) and raises dps and power;
- resupply: slugs for the cannons it has, GSP for its drives;
- a fight: the cannon fires at an alien (CannonAttackCommand, AttackHitCommand with the cannon type, a slug spent), every 4 s only;
  Nidhogg's corrosion raises this bot's later damage; the drive's field hits the aliens around the target for 8 s;
- defense: the target's breakers of the cannon's element lower a bot's cannon damage (the player's breakers too), lenses a drive's field;
- extras: the advanced jump CPU (any map but X-5 / BL, paid in uridium), MIN-T02 halves the mine cooldown, ALB-X buys lasers ammo on its own.
"""
import os, random, sys, tempfile, time, unittest

if not os.environ.get('OO_SAVE_DIR'):            # direct run: never the real save
    _T = tempfile.mkdtemp(prefix='oo_bp_')
    os.environ['OO_SAVE_DIR'], os.environ['OO_LOG_DIR'] = os.path.join(_T, 'save'), os.path.join(_T, 'logs')
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'server', 'test'))
sys.path.insert(0, os.path.join(ROOT, 'server'))

import test_pve_events as T        # noqa: E402  (profile, world; sets argv and a temporary folder)
import world as WD                   # noqa: E402
import particle as PA                # noqa: E402
from bot import manager as MGR       # noqa: E402
from bot import personality as PS    # noqa: E402
from bot import ship as BG           # noqa: E402
from bot import particles as PT      # noqa: E402
from bot import extras as EX         # noqa: E402
from bot import weapons as WP        # noqa: E402
from bot.goals import shopping as SHOP   # noqa: E402

MIDAS_C, MIDAS_UL = 'equipment_weapon_cannon_c-midas', 'equipment_weapon_cannon_ul-midas'
NIDHOGG = 'equipment_weapon_cannon_leg-nidhogg'
AUS4, COS4 = 'ammunition_slug_aus-a04', 'ammunition_slug_cos-a04'


def setup(test):
    random.seed(5)
    pr = T.new_profile('bp', level=20, map_id=5)
    pr.d['pilot'].update(factionId=1, clanId=0)
    w, sent = T.world(pr, 5)
    w.running = True
    package = dict(name='bp', mode='normal', settings=dict(signup_sec=0, catchup_hours=0), roster=PS.generate_roster(5, 3, (1, 1, 1), 'en'))
    y = MGR.Manager(package, None, log=lambda *x: None)
    old = MGR.ACTIVE
    MGR.ACTIVE = y
    test.addCleanup(lambda: setattr(MGR, 'ACTIVE', old))
    w.hero = WD.Mover(200, 200)
    w.later = lambda delay, fn: fn()                     # drive ticks and rocket flights at once
    out, send = [], w.send

    def capture(msgs, *a, **k):                          # what the world sends (hits are batched before they reach the client)
        out.extend(msgs)
        return send(msgs, *a, **k)
    w.send = capture
    return w, out, y


def body(w, y, i, company=2, dx=0, dy=0):
    b = y.bots[i]
    b.k['company'], b.k['clan'] = company, None
    b.k['gear']['ship'] = 'ship_goliath'
    b.k['gear'].pop('design', None)
    b.loadout_changed()
    n = BG.BotShip(b, w.map_w // 2 + dx, w.map_h // 2 + dy, time.time())
    w.npcs[n.id] = n
    b.body = n
    return n


def sent_of(sent, name):
    return [f for m, f in sent if m == name]


class Shopping(unittest.TestCase):
    def test_candidates_equip_and_value(self):
        w, sent, y = setup(self)
        b = y.bots[0]
        b.k['gear']['ship'] = 'ship_goliath'
        b.k['level'] = 20
        b.loadout_changed()
        c = {loot: (gain, cur, price) for gain, cur, price, loot in PT.candidates(b)}
        self.assertIn(MIDAS_C, c)                                        # the strongest type first, from the lowest quality
        self.assertEqual(c[MIDAS_C][1:], ('U', PT.CANNON_PRICE[0] * b.game_settings.multiplier('shop_price')))
        self.assertIn('equipment_cannon_shield_mr-a01', c)
        self.assertIn(PT.DRIVE_ORDER[0], c)                              # Goliath: 9 drive slots in the client's ship data
        self.assertTrue(any(c[3] == MIDAS_C for c in SHOP._candidates(b)))   # in the shopping goal's list
        before = b.value()
        self.assertTrue(b.add(MIDAS_C))
        self.assertTrue(b.add(MIDAS_UL))                                 # a better one of the same type replaces it
        self.assertEqual(PT.gear(b.k['gear'])['cannons'], {'aurum': MIDAS_UL})
        after = b.value()
        self.assertGreater(after['dps'], before['dps'])
        self.assertGreater(after['power'], before['power'])
        for _ in range(8):
            b.add('equipment_cannon_shield_mr-a01')
        self.assertEqual(len(PT.gear(b.k['gear'])['breakers']), 6)       # 6 breaker slots
        b.add('equipment_cannon_shield_mr-a06')
        self.assertIn('equipment_cannon_shield_mr-a06', PT.gear(b.k['gear'])['breakers'])
        self.assertEqual(len(PT.gear(b.k['gear'])['breakers']), 6)
        nxt = {loot for _, _, _, loot in PT.candidates(b)}
        self.assertNotIn('equipment_weapon_cannon_ul-midas', nxt)        # the last quality: nothing above
        self.assertIn('equipment_weapon_cannon_c-nidhogg', nxt)

    def test_level_and_permission(self):
        w, sent, y = setup(self)
        b = y.bots[0]
        b.k['level'] = 5
        self.assertEqual(PT.candidates(b), [])
        b.k['level'] = 20
        b.permission['particle'] = False
        self.assertEqual(PT.candidates(b), [])

    def test_resupply_buys_slugs_and_gsp(self):
        w, sent, y = setup(self)
        b = y.bots[0]
        b.k['uridium'], b.k['credits'] = 10 ** 7, 10 ** 8
        b.add(MIDAS_C)
        b.add(PT.DRIVE_ORDER[0])
        got = PT.resupply(b)
        self.assertGreater(got.get(AUS4, 0), 0)
        self.assertTrue(any(k.startswith('ammunition_spool_') for k in got), got)


class Fight(unittest.TestCase):
    def test_cannon_hits_an_alien_every_four_seconds(self):
        w, sent, y = setup(self)
        n = body(w, y, 0)
        n.bot.add(MIDAS_UL)
        WP.add(n.bot, AUS4, 10)
        nx, ny = n.mover.pos(time.time())
        m = w.spawn_npc_at('84', nx + 100, ny)
        m.hp = m.d['hp'] = 10 ** 7
        m.shield = 0
        w.visible.update({n.id, m.id})
        random.seed(1)
        now = time.time()
        hits = 0
        for _ in range(20):
            hp = m.hp
            PT.cannon(w, n, m.id, m, None, now)
            hits += m.hp < hp
            if hits:
                break
            n.cannon_ready = 0
        self.assertTrue(hits)
        attack = sent_of(sent, 'CannonAttackCommand')
        self.assertTrue(attack and attack[-1]['attackerId'] == n.id and attack[-1]['cannonType'] == PA.CANNONS[MIDAS_UL]['cannonType'])
        hit = [f for f in sent_of(sent, 'AttackHitCommand') if f['attackerId'] == n.id]
        self.assertEqual(hit[-1]['cannonType'], PA.CANNONS[MIDAS_UL]['cannonType'])
        left = WP.stock(n.bot).get(AUS4, 0)
        hp = m.hp
        PT.cannon(w, n, m.id, m, None, now + 1)                          # cooldown: no second shot
        self.assertEqual((m.hp, WP.stock(n.bot).get(AUS4, 0)), (hp, left))

    def test_corrosion_and_drive_field(self):
        w, sent, y = setup(self)
        n = body(w, y, 0)
        n.bot.add(NIDHOGG)
        WP.add(n.bot, COS4, 10)
        nx, ny = n.mover.pos(time.time())
        m = w.spawn_npc_at('84', nx + 100, ny)
        m2 = w.spawn_npc_at('84', nx + 150, ny + 50)
        for k in (m, m2):
            k.hp = k.d['hp'] = 10 ** 8
            k.shield = 0
        random.seed(2)
        now = time.time()
        for _ in range(30):
            PT.cannon(w, n, m.id, m, None, now)
            if m.__dict__.get('corrosion'):
                break
            n.cannon_ready = 0
        self.assertGreater(PT.corrosion(m, now), 0)
        n.bot.add(PT.DRIVE_ORDER[2])
        WP.add(n.bot, 'ammunition_spool_gsp-300', 5)
        hp = (m.hp, m2.hp)
        random.seed(4)
        PT.drive(w, n, m.id, m, None, now)
        self.assertLess(m.hp, hp[0])
        self.assertLess(m2.hp, hp[1])                                    # the field hits the aliens around the target too
        self.assertEqual(WP.stock(n.bot).get('ammunition_spool_gsp-300', 0), 4)


class Defense(unittest.TestCase):
    def test_breakers_and_lenses_lower_the_damage(self):
        self.assertEqual(PT.reduce(1000, 0, PT.DEFENSE_HALF), 1000)
        self.assertAlmostEqual(PT.reduce(1000, 5000, PT.DEFENSE_HALF), 500)
        self.assertAlmostEqual(PT.reduce(1000, 10 ** 6, PT.DEFENSE_HALF), 1000 * (1 - PT.DEFENSE_CAP))
        w, sent, y = setup(self)
        b = y.bots[1]
        for _ in range(6):
            b.add('equipment_cannon_shield_mr-a06')
        self.assertEqual(PT.defense(b, 'aurum'), 6 * PA.SHIELDS['equipment_cannon_shield_mr-a06']['defense'])
        self.assertEqual(PT.defense(b, 'thermal'), 0)
        b.add(PT.LENS_ORDER[1])
        self.assertEqual(PT.lens_defense(b), PA.LENSES[PT.LENS_ORDER[1]]['defense'])

    def test_the_players_breakers_count_against_a_bots_cannon(self):
        w, sent, y = setup(self)
        p = w.p
        self.assertEqual(PT.player_defense(p, 'aurum')[0], 0)
        cfg = p.config()
        ids = []
        for i in range(3):
            iid = 990000 + i
            p.d['items'][str(iid)] = 'equipment_cannon_shield_mr-a06'
            ids.append(iid)
        cfg['cannonShield'] = ids
        points, evasion = PT.player_defense(p, 'aurum')
        self.assertGreaterEqual(points, 3 * PA.SHIELDS['equipment_cannon_shield_mr-a06']['defense'])
        self.assertEqual(PT.player_defense(p, 'electro')[0], 0)


class AgainstThePlayer(unittest.TestCase):
    def test_a_bots_cannon_hits_the_player_less_with_breakers(self):
        def shot(breakers):
            w, sent, y = setup(self)
            p = w.p
            ids = []
            for i in range(breakers):
                p.d['items'][str(990000 + i)] = 'equipment_cannon_shield_mr-a06'
                ids.append(990000 + i)
            p.config()['cannonShield'] = ids
            n = body(w, y, 0, company=3)
            hx, hy = w.hero_pos(time.time())
            n.mover = WD.Mover(hx + 100, hy)
            n.bot.add(MIDAS_UL)
            WP.add(n.bot, AUS4, 10)
            o = BG._player(w, w.hid)
            self.assertIsNotNone(o)
            BG.can_attack_player = lambda *a: True               # the attack rules are tested elsewhere
            g = p.d['ship']
            g['hitPoints'] = g['hitMax'] = 10 ** 8
            g['shield'] = 0
            for k in range(40):
                random.seed(100 + k)
                if random.random() < PA.C['hit']:
                    break
            random.seed(100 + k)
            before = g['hitPoints']
            PT.cannon(w, n, w.hid, None, o, time.time())
            return before - g['hitPoints'], sent
        old = BG.can_attack_player
        self.addCleanup(lambda: setattr(BG, 'can_attack_player', old))
        bare, sent = shot(0)
        self.assertGreater(bare, 0)
        self.assertTrue(any(f['attackerId'] for f in sent_of(sent, 'CannonAttackCommand')))
        guarded, _ = shot(6)
        self.assertLess(guarded, bare)


class Extras(unittest.TestCase):
    def test_advanced_jump_mine_and_ammo_cpus(self):
        w, sent, y = setup(self)
        b = y.bots[0]
        b.k['uridium'], b.k['credits'] = 100000, 10 ** 8
        EX.equipped(b)[EX.AJP] = 1
        import map_links as H
        far = next(m for m in range(1, 40) if H.name(m).startswith('3-'))
        self.assertEqual(EX.jump(b, far), EX.AJP)
        bl = next((m for m in range(1, 400) if H.name(m).startswith('BL-')), None)
        if bl:
            self.assertIsNone(EX.jump(b, bl))
        u = b.k['uridium']
        self.assertTrue(EX.use(b, EX.AJP))
        self.assertEqual(b.k['uridium'], u - EX.ADVANCED_JUMP.get('price', 850))
        self.assertEqual(EX.equipped(b)[EX.AJP], 1)                     # no uses: it stays
        self.assertEqual(EX.mine_cooldown(b), 1.0)
        EX.equipped(b)[EX.MIN2] = 1
        self.assertEqual(EX.mine_cooldown(b), 0.5)
        EX.equipped(b)[EX.ALB] = 1
        WP.stock(b)[WP.LCB] = 10
        got = EX.auto_pickup(b)
        self.assertEqual(got.get(WP.LCB), EX.EXTRAS[EX.ALB]['auto_pickup']['count'])
        self.assertGreater(EX.utility(b, EX.AJP) + 0, -1)               # a known extra (no exception)


if __name__ == '__main__':
    unittest.main()
