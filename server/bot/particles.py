"""Particle weapons for bots: cannons and slugs, Singularity Drive and GSP, breakers and lenses (fork, user request 2026-12-17: "the bots
must be like real players, they must be able to use everything").

Gear: bot.k['gear']['particle'] = {'cannons': {element: loot}, 'breakers': [loot], 'drives': [loot], 'lenses': [loot]}; the slot counts are
the client's ship data (shop.CLIENT_SHIP_SLOTS: 4 cannons, one of each type; 6 breakers; drives and lenses by ship). Slugs and GSP are in
the weapons stock (weapons.py) and are bought from the shop like any ammo.

Getting the items (adaptation): a player gets particle items from boxes, modes and events, and climbs the qualities in the Assembly (five of
a quality + uridium make one of the next, particle.json synthesis). A bot cannot open those, so it buys each quality step for the uridium
price below (PRICES), from LEVEL on; the shopping goal weighs it like any purchase (its power gain against its price).

In a fight (ship.fire): the cannon fires every 4 s (one cooldown for all cannons, range 600) with the best cannon that has slugs in
stock; Helios jumps to 5 aliens around (40 % of the damage), Indra chains to 7 (-15 % a jump), Nidhogg's corrosion makes the target take +5 % per stack
of this bot's damage (5 stacks, 20 s), Midas holds the target in place (PvE / PvP time, then immunity). The drive fires every 10 s: a
field around the target hits once a second for 8 s (85 %). Against the player and other bots the damage is lowered by the target's
breakers (cannons) or lenses (drives).

Defense (adaptation: no source gives the formula): breakers of the cannon's element add up their defense points (+ their defense
bonus attributes), and the damage is lowered by defense / (defense + DEFENSE_HALF), at most DEFENSE_CAP. Lenses do the same against a
drive's field with LENS_HALF. A breaker's evasion attribute (player only) is a chance to take nothing.
"""
import math, random, time

import particle as PA
from . import catalog as K

CANNONS, BREAKERS, DRIVES, LENSES = PA.CANNONS, PA.SHIELDS, PA.DRIVES, PA.LENSES
SLUGS, GSP, C, DR = PA.SLUGS, PA.GSP, PA.C, PA.DR
ELEMENTS = ('aurum', 'corrosive', 'thermal', 'electro')        # the order a bot fills its cannon slots: the strongest type first
QUALITIES = ('c', 'uc', 'r', 'ep', 'ma', 'leg', 'ul')
CANNON_PRICE = (10000, 30000, 80000, 200000, 500000, 1200000, 3000000)     # uridium per quality step (adaptation)
BREAKER_PRICE = (5000, 15000, 40000, 100000, 250000, 600000)               # MR-x01 .. MR-x06 (adaptation)
DRIVE_ORDER = ('equipment_weapon_drive_igd-l01', 'equipment_weapon_drive_igd-l02', 'equipment_weapon_drive_igd-p')
DRIVE_PRICE = (20000, 100000, 500000)
LENS_ORDER = ('equipment_lens_gl-chron', 'equipment_lens_gl-omega')
LENS_PRICE = (30000, 150000)
LEVEL = {'cannon': 12, 'breaker': 12, 'drive': 15, 'lens': 15}
SLUG_ESTIMATE, GSP_ESTIMATE = 3, 2        # the multiplier a bot's cannon / drive is valued with (it mostly has B03 / GSP-75 in stock)
DEFENSE_HALF, DEFENSE_CAP, LENS_HALF = 5000.0, 0.6, 2000.0
AVERAGE = sum(C['damage_range']) / 2 * C['hit'] * (1 + C['crit'] * C['crit_damage'])


def _cannon(element, quality):
    return 'equipment_weapon_cannon_%s-%s' % (quality, {'aurum': 'midas', 'corrosive': 'nidhogg', 'thermal': 'helios',
                                                        'electro': 'indra'}[element])


def _breaker(element, order):
    return 'equipment_cannon_shield_mr-%s0%d' % (element[0], order + 1)


def gear(g):
    """The particle part of a gear dict (created empty)."""
    p = g.setdefault('particle', {})
    p.setdefault('cannons', {})
    p.setdefault('breakers', [])
    p.setdefault('drives', [])
    p.setdefault('lenses', [])
    return p


def slots(ship):
    import shop
    y = shop.CLIENT_SHIP_SLOTS.get(ship) or {}
    return dict(cannons=int(y.get('cannons', 0)), breakers=int(y.get('cannon_shields', 0)), drives=int(y.get('drives', 0)),
                lenses=int(y.get('lenses', 0)))


def allowed(bot):
    return bot.permission.get('particle', True)


# ------------------------------------------------------------------------------------------------------------ values
def drive_power(loots):
    """Damage per hit of these drives together (Apex/Prime set multiplier) and the field's radius (particle.drive_power without attributes)."""
    big = [l for l in loots if DRIVES[l]['shot'] >= 2]
    mult, area = 1.0, DR['area']
    for n, m, r in DR['set']:
        if len(big) >= n:
            mult, area = m, r
    return sum(DRIVES[l]['damage'] * (mult if DRIVES[l]['shot'] >= 2 else 1.0) for l in loots), area


def dps(g):
    """Damage per second the particle weapons add (catalog.values): the best cannon every 4 s, the drives' field every 10 s."""
    p = g.get('particle') or {}
    out = 0.0
    best = max((CANNONS[l]['base'] for l in (p.get('cannons') or {}).values() if l in CANNONS), default=0)
    if best:
        out += best * SLUG_ESTIMATE * AVERAGE / C['interval_sec']
    drives = [l for l in p.get('drives') or () if l in DRIVES]
    if drives:
        out += drive_power(drives)[0] * GSP_ESTIMATE * DR['hit'] * DR['duration_sec'] / DR['cooldown_sec']
    return out


def defense(bot, element):
    """Breaker defense points against a cannon of this element."""
    return sum(BREAKERS[l]['defense'] for l in gear(bot.k['gear'])['breakers'] if l in BREAKERS and BREAKERS[l]['element'] == element)


def lens_defense(bot):
    return sum(LENSES[l]['defense'] for l in gear(bot.k['gear'])['lenses'] if l in LENSES)


def reduce(dmg, points, half):
    return dmg * (1 - min(DEFENSE_CAP, points / (points + half))) if points > 0 else dmg


def player_defense(p, element):
    """The player's breakers against a bot's cannon -> (defense points, evasion chance): their defense, their defense bonus and
    evasion attributes for that element (particle.attrs)."""
    points, evasion = 0.0, 0.0
    for iid in PA.equipped(p, 'cannonShield'):
        loot = p.d['items'].get(str(iid))
        if loot not in BREAKERS:
            continue
        a = PA.attrs(p, iid)
        if BREAKERS[loot]['element'] == element:
            points += BREAKERS[loot]['defense'] * (1 + a.get('cannon_def_bonus_' + element, 0) / 100.0)
        evasion += a.get('cannon_evasion_' + element, 0) / 100.0
    return points, min(0.5, evasion)


def player_lens_defense(p):
    return sum(LENSES[p.d['items'].get(str(i))]['defense'] for i in PA.equipped(p, 'lens') if p.d['items'].get(str(i)) in LENSES)


# ------------------------------------------------------------------------------------------------------------ shopping
def _gain(bot, change):
    """Power gain of a gear change (a function that edits a copy of the gear)."""
    import copy
    g = copy.deepcopy(bot.k['gear'])
    change(gear(g))
    return max(0.0, K.values(g, bot.shield_share())['power'] - bot.value()['power'])


def _pvp(bot):
    return 0.6 + 0.8 * bot.o('aggression') if bot.permission.get('pvp', True) else 0.3


def candidates(bot):
    """Shopping candidates [(power gain, 'U', price, loot)]: the next quality of each cannon type, a breaker, a drive, a lens."""
    if not allowed(bot) or not bot.permission.get('shop', True):
        return []
    p, room, lv, power = gear(bot.k['gear']), slots(bot.k['gear']['ship']), bot.level, bot.value()['power']
    m = bot.game_settings.multiplier('shop_price')
    out = []
    if lv >= LEVEL['cannon'] and room['cannons']:
        for e in ELEMENTS[:room['cannons']]:
            have = p['cannons'].get(e)
            q = QUALITIES.index(CANNONS[have]['quality']) + 1 if have in CANNONS else 0
            if q < len(QUALITIES):
                loot = _cannon(e, QUALITIES[q])
                gain = _gain(bot, lambda x, e=e, loot=loot: x['cannons'].__setitem__(e, loot))
                if not have:
                    gain = max(gain, power * 0.01)       # another type: its own effect (jump, chain, corrosion, hold) and slugs
                out.append((gain, 'U', CANNON_PRICE[q] * m, loot))
    if lv >= LEVEL['breaker'] and room['breakers']:
        b = p['breakers']
        if len(b) < room['breakers']:
            out.append((power * 0.01 * _pvp(bot), 'U', BREAKER_PRICE[0] * m, _breaker('aurum', 0)))
        else:
            low = min(b, key=lambda l: BREAKERS[l]['order'])
            o = BREAKERS[low]['order'] + 1
            if o < len(BREAKER_PRICE):
                out.append((power * 0.006 * (o + 1) * _pvp(bot), 'U', BREAKER_PRICE[o] * m, _breaker(BREAKERS[low]['element'], o)))
    if lv >= LEVEL['drive'] and room['drives']:
        d = p['drives']
        if len(d) < room['drives']:
            loot = DRIVE_ORDER[0]
        else:
            low = min(d, key=DRIVE_ORDER.index)
            i = DRIVE_ORDER.index(low) + 1
            loot = DRIVE_ORDER[i] if i < len(DRIVE_ORDER) else None
        if loot:
            gain = _gain(bot, lambda x, loot=loot: equip_drive(x, loot, room['drives']))
            out.append((gain, 'U', DRIVE_PRICE[DRIVE_ORDER.index(loot)] * m, loot))
    if lv >= LEVEL['lens'] and room['lenses']:
        s = p['lenses']
        if len(s) < room['lenses']:
            out.append((power * 0.005 * _pvp(bot), 'U', LENS_PRICE[0] * m, LENS_ORDER[0]))
        elif LENS_ORDER[0] in s:
            out.append((power * 0.005 * _pvp(bot), 'U', LENS_PRICE[1] * m, LENS_ORDER[1]))
    return [c for c in out if c[0] > 0]


def equip_drive(p, loot, room):
    d = p['drives']
    if len(d) >= room and d:
        d.remove(min(d, key=DRIVE_ORDER.index))
    d.append(loot)


def equip(bot, loot):
    """A particle item bought or found goes into its slot (a better one replaces the weakest) -> was it one."""
    p, room = gear(bot.k['gear']), slots(bot.k['gear']['ship'])
    if loot in CANNONS:
        e = CANNONS[loot]['element']
        have = p['cannons'].get(e)
        if have not in CANNONS or CANNONS[loot]['base'] >= CANNONS[have]['base']:
            p['cannons'][e] = loot
    elif loot in BREAKERS:
        b = p['breakers']
        if len(b) >= max(1, room['breakers']):
            b.remove(min(b, key=lambda l: (BREAKERS[l]['order'], BREAKERS[l]['defense'])))
        b.append(loot)
    elif loot in DRIVES:
        equip_drive(p, loot, max(1, room['drives']))
    elif loot in LENSES:
        s = p['lenses']
        if len(s) >= max(1, room['lenses']):
            s.remove(min(s, key=LENS_ORDER.index))
        s.append(loot)
    else:
        return False
    bot.loadout_changed()
    return True


def resupply(bot):
    """Slugs for the cannons it has and GSP for its drives, from the shop (at decision time, like the other ammo) -> what was bought."""
    if not allowed(bot) or not bot.permission.get('shop', True):
        return {}
    from . import weapons as WP
    s, p, out = WP.stock(bot), gear(bot.k['gear']), {}
    t = bot.o('frugality')

    def buy(loot, n):
        f = K.price(loot)
        if not f:
            return False
        currency = 'credits' if f[0] == 'C' else 'uridium'
        n = int(min(n, bot.k[currency] * 0.15 // max(f[1], 1e-9)))
        if n > 0 and bot.pay(f[0], n * f[1]):
            WP.add(bot, loot, n)
            out[loot] = n
            return True
        return False

    for e in p['cannons']:
        have = [l for l, v in SLUGS.items() if v['element'] == e]
        if sum(s.get(l, 0) for l in have) >= 50:
            continue
        for l in sorted(have, key=lambda l: -SLUGS[l]['multiplier']):        # the strongest it can afford with some to spare
            f = K.price(l)
            if f and bot.k['credits' if f[0] == 'C' else 'uridium'] > f[1] * 200 * (1 + t) and buy(l, 150):
                break
    if p['drives'] and sum(s.get(l, 0) for l in GSP) < 20 * len(p['drives']):
        for l in sorted(GSP, key=lambda l: -GSP[l]):
            f = K.price(l)
            if f and bot.k['credits' if f[0] == 'C' else 'uridium'] > f[1] * 400 * (1 + t) and buy(l, 40 * len(p['drives'])):
                break
    return out


# ------------------------------------------------------------------------------------------------------------ fight
def _pick_slug(bot):
    """(cannon loot, slug) with the most damage among the cannons that have slugs in stock, or None."""
    from . import weapons as WP
    s, best = WP.stock(bot), None
    for e, loot in gear(bot.k['gear'])['cannons'].items():
        if loot not in CANNONS:
            continue
        for slug, v in SLUGS.items():
            if v['element'] == e and s.get(slug, 0) > 0:
                score = CANNONS[loot]['base'] * v['multiplier']
                if best is None or score > best[0]:
                    best = (score, loot, slug)
    return best[1:] if best else None


def fire(w, n, target, m, o, now):
    """The bot's particle cannon and drive on its target (called with each laser shot, like a player with RG-SL / AGS-X)."""
    if not allowed(n.bot):
        return
    cannon(w, n, target, m, o, now)
    drive(w, n, target, m, o, now)


def _near(w, x, y, radius, skip, now):
    out = []
    for k in w.npcs.values():
        if k.alive and k.bot is None and k.id not in skip:
            kx, ky = k.mover.pos(now)
            d = math.hypot(kx - x, ky - y)
            if d <= radius:
                out.append((d, k))
    return [k for _, k in sorted(out, key=lambda t: t[0])]


def cannon(w, n, target, m, o, now):
    from . import ship as BS, weapons as WP
    b = n.bot
    if now < getattr(n, 'cannon_ready', 0) or n.effect.frozen(now):
        return
    pick = _pick_slug(b)
    pos = BS._position(w, target, now)
    nx, ny = n.mover.pos(now)
    if pick is None or pos is None or math.hypot(pos[0] - nx, pos[1] - ny) > C['range'] or not WP.spend(b, pick[1], 1):
        return
    loot, slug = pick
    row, e = CANNONS[loot], CANNONS[loot]['element']
    n.cannon_ready = now + C['interval_sec']
    hit = random.random() < C['hit']
    attack = ('CannonAttackCommand', dict(cannonType=row['cannonType'], hit=hit, attackerId=n.id, attackedId=target))
    b.ist('cannon')
    if not hit:
        BS._broadcast(w, [attack, ('AttackMissedCommand', dict(attackType=BS.WD.attack_type(PA.CANNON_ATTACK), targetUserId=target,
                                                                skillColorId=0))], n.id, target)
        return
    dmg = row['base'] * SLUGS[slug]['multiplier'] * random.uniform(*C['damage_range'])
    if random.random() < C['crit']:
        dmg *= 1 + C['crit_damage']
    if o is not None:                                          # the player: their breakers of that element
        if not BS.can_attack_player(w, n, o, now):
            return
        points, evasion = player_defense(o.p, e)
        if random.random() < evasion:
            o.send([attack, ('AttackMissedCommand', dict(attackType=BS.WD.attack_type(PA.CANNON_ATTACK), targetUserId=target,
                                                          skillColorId=0))])
            return
        dmg = int(reduce(dmg, points, DEFENSE_HALF))
        o.send([attack] + o.hurt_hero(dmg, killer=n, atype=PA.CANNON_ATTACK, source_asset=True, now=now))
        im = row.get('immobilize') or {}
        held = n.__dict__.setdefault('aurum_immune', {})
        if im.get('chance') and held.get(target, 0) <= now and random.random() < im['chance']:
            held[target] = now + im['pvp_sec'] + im['immunity_sec']
            o.hero_effect('frozen', im['pvp_sec'], 1.0, source='cannon_%d' % n.id)
        return
    if m is None or not m.alive:
        return
    BS._broadcast(w, [attack], n.id, target)
    if m.bot is not None:                                      # another bot: its breakers
        dmg = int(reduce(dmg, defense(m.bot, e), DEFENSE_HALF))
        BS.bot_damage(w, m, dmg, n.id, now, killer_bot=b)
        _hold(w, m, row, now, pvp=True)
        return
    BS.hit_npc(w, n, m, int(dmg), now, PA.CANNON_ATTACK, ammo=slug, cannon=row['cannonType'])
    _hold(w, m, row, now)
    mx, my = m.mover.pos(now)
    if e == 'thermal':                                         # Helios: jumps to the aliens around at 40 % of the damage
        S = C['splash']
        near = _near(w, mx, my, S['radius'], {m.id}, now)[:S['target']]
        if near:
            BS._broadcast(w, [('PlayVisualEffectCommand', dict(activatorId=m.id, targetIds=[k.id for k in near],
                                                                visualEffect=PA.VE_THERMAL))], n.id)
            for k in near:
                BS.hit_npc(w, n, k, int(dmg * S['ratio']), now, PA.CANNON_ATTACK, cannon=row['cannonType'])
    elif e == 'electro':                                       # Indra: a chain, -15 % a jump
        Z = C['chain']
        chain, d, x, y, seen = [], dmg, mx, my, {m.id}
        while len(chain) < Z['target'] - 1:
            nxt = _near(w, x, y, Z['radius'], seen, now)
            if not nxt:
                break
            k = nxt[0]
            seen.add(k.id)
            chain.append(k)
            x, y = k.mover.pos(now)
        if chain:
            BS._broadcast(w, [('PlayVisualEffectCommand', dict(activatorId=m.id, targetIds=[k.id for k in chain],
                                                                visualEffect=PA.VE_ELECTRO))], n.id)
            for k in chain:
                d *= 1 - Z['reduction']
                BS.hit_npc(w, n, k, int(d), now, PA.CANNON_ATTACK, cannon=row['cannonType'])
    elif e == 'corrosive':                                     # Nidhogg: the alien takes more of this bot's damage
        A = C['abrasion']
        stacks, until = m.__dict__.get('corrosion', (0, 0))
        m.corrosion = (min(A['multiplier'], (stacks if until > now else 0) + 1), now + A['sec'])


def corrosion(m, now):
    """The damage bonus Nidhogg's corrosion gives on this alien (bots' hits, ship.hit_npc)."""
    k = m.__dict__.get('corrosion')
    return k[0] * C['abrasion']['ratio'] if k and k[1] > now else 0.0


def _hold(w, m, row, now, pvp=False):
    """Midas: a chance to hold the target in place, then it is immune for a while."""
    im = row.get('immobilize') or {}
    if not im.get('chance') or m.__dict__.get('aurum_until', 0) > now or random.random() >= im['chance']:
        return
    sec = im['pvp_sec' if pvp else 'pve_sec']
    m.aurum_until = now + sec + im['immunity_sec']
    w.npc_effect(m, 'frozen', sec, 1.0, source='aurum')


def drive(w, n, target, m, o, now):
    from . import ship as BS, weapons as WP
    b = n.bot
    loots = [l for l in gear(b.k['gear'])['drives'] if l in DRIVES]
    if not loots or now < getattr(n, 'drive_ready', 0) or n.effect.frozen(now):
        return
    s = WP.stock(b)
    gsp = next((g for g in sorted(GSP, key=lambda g: -GSP[g]) if s.get(g, 0) >= len(loots)), None)
    pos = BS._position(w, target, now)
    nx, ny = n.mover.pos(now)
    if gsp is None or pos is None or math.hypot(pos[0] - nx, pos[1] - ny) > DR['range'] or WP.spend(b, gsp, len(loots)) < len(loots):
        return
    n.drive_ready = now + DR['cooldown_sec']
    power, area = drive_power(loots)
    per = power * GSP[gsp]
    best = max(DRIVES[l]['shot'] for l in loots)
    shot, vm = DR['effect'][str(best)]
    pvp = o is not None or (m is not None and m.bot is not None)
    x, y = pos
    BS._broadcast(w, [('PlayVisualEffectCommand', dict(activatorId=n.id, targetIds=[target], visualEffect=shot)),
                      ('VisualModifierCommand', dict(userId=target, modifier=vm, attribute=0, additionalAttribute='', count=0,
                                                     activated=True))], n.id, target)
    b.ist('drive')

    def tick(i):
        t = time.time()
        if not n.alive:
            return
        if pvp:
            if o is not None:
                if not w.hero_dead and BS.can_attack_player(w, n, o, t):
                    hx, hy = w.hero_pos(t)
                    if math.hypot(hx - x, hy - y) <= area and random.random() < DR['hit']:
                        dmg = int(reduce(per, player_lens_defense(o.p), LENS_HALF))
                        o.send(o.hurt_hero(dmg, killer=n, atype=PA.DRIVE_ATTACK, source_asset=True, now=t))
            else:
                k = w.npcs.get(target)
                if k is not None and k.alive and k.bot is not None and random.random() < DR['hit']:
                    kx, ky = k.mover.pos(t)
                    if math.hypot(kx - x, ky - y) <= area:
                        BS.bot_damage(w, k, int(reduce(per, lens_defense(k.bot), LENS_HALF)), n.id, t, killer_bot=b)
        else:
            for k in _near(w, x, y, area, set(), t):
                if random.random() < DR['hit']:
                    BS.hit_npc(w, n, k, int(per), t, PA.DRIVE_ATTACK)
        if i == DR['duration_sec'] - 1:
            BS._broadcast(w, [('VisualModifierCommand', dict(userId=target, modifier=vm, attribute=0, additionalAttribute='', count=0,
                                                             activated=False))], n.id, target)
    for i in range(int(DR['duration_sec'])):
        w.later(i, lambda i=i: tick(i))
