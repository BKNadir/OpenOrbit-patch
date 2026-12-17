"""Bots: ship modules (normal and unstable) and Quantum Fluid Cores, like a player (fork, user request 2026-12-18: "everything a player
can do, the bots can do too").

Ship modules (ship_module.py, data/ship_modules.json): a bot buys the normal modules sold for its ship (DMG-GP01, HP-VP01 ...) and fits
them in the ship's module slots, one of each type, as the hangar allows. Unstable modules (DMG-X1 ...) come from the event aliens'
extra loot like for a player (loot.extra_loot -> bot.add); each one is rolled with ship_module.roll (attributes and ships), and it counts
only on one of its ships. An unstable module that fits none of the bot's ships is recycled for its Unstable Shard (adaptation: no
reroll).
State: gear['modules'] [{'loot', 'attribute' (unstable), 'ships' (unstable)}].

Quantum Fluid Cores (qfc.py): Deep Space Echoes' boss levels leave an Echo chest (qfc.echo_box); the bot opens it with a key from its
stock or bought in the shop (modes.Echoes -> echo_chest). The core is bound to the ship the bot flies, gets its first attribute like a
player's (qfc roll), and the bot forges it at the Hyperforge with Luminaflux from its stock or bought (qfc.cost; the attributes rise
like qfc.forge, a new one at levels 5 and 10). One attack (AX) and one defense (DF) core count per ship.
State: gear['qfc'] [{'loot', 'ship', 'level', 'attributes'}].

Effects (keys of ship_module.ATTR_KEYS: laser, rocket, npc, pvp, hp, shield, speed, evasion, laser_hit_chance, rocket_hit_chance ...):
catalog.values -> apply, the live laser shot -> damage_factor, the hit rolls -> effects()[...].
"""
import copy
import random

import qfc as QF
import ship_module as SM

from . import catalog as K

LEVEL = 12                       # a bot buys normal modules from this level (adaptation: what a player can afford then)
MAX_KEPT = 12                    # modules kept in stock
SHARD = 'resource_unstable-shard'
KEY_RESERVE = 3                  # it buys an Echo key with at least this many times its price in uridium
FORGE_RESERVE = 4                # and forges with at least this many times the Luminaflux price


def modules(gear):
    return gear.setdefault('modules', [])


def cores(gear):
    return gear.setdefault('qfc', [])


def _module_effect(m, ship):
    """A module's effects on this ship (None if it does not count there)."""
    info = SM.M.get(m['loot'])
    if not info:
        return None
    if 'unstable' in info:
        if ship not in m.get('ships', ()):
            return None
        eff = {}
        for a, v in m.get('attribute', ()):
            for k in SM.ATTR_KEYS.get(a, ()):
                eff[k] = eff.get(k, 0) + v
        return eff
    return dict(info['effects']) if ship in info['ships'] else None


def _weight(eff):
    return sum(v for k, v in eff.items() if k not in ('ep', 'honor'))


def fitted(gear):
    """The modules that count on the current ship: the best of each type, as many as the ship's module slots."""
    ship, room = gear.get('ship'), SM.slots(gear.get('ship'))
    best = {}
    for m in gear.get('modules') or ():
        eff = _module_effect(m, ship)
        if eff is None:
            continue
        t = SM.M[m['loot']]['type']
        if t not in best or _weight(eff) > _weight(best[t][1]):
            best[t] = (m, eff)
    return sorted(best.values(), key=lambda x: -_weight(x[1]))[:room]


def effects(gear):
    """The bonuses of the fitted modules and of the cores bound to the current ship (ratios)."""
    if not gear.get('modules') and not gear.get('qfc'):
        return {}
    out = {}
    for _, eff in fitted(gear):
        for k, v in eff.items():
            out[k] = out.get(k, 0) + v
    seen = set()
    for c in sorted(gear.get('qfc') or (), key=lambda c: -sum(v for _, v in c['attributes'])):
        t = QF.kind(c['loot'])
        if c['ship'] != gear.get('ship') or t in seen:
            continue
        seen.add(t)
        for a, v in c['attributes']:
            for k in QF.KEYS.get(a, ()):
                out[k] = out.get(k, 0) + v / 100.0
    return out


def damage_factor(gear, pvp=False, kind='laser'):
    e = effects(gear)
    return 1 + e.get(kind, 0) + e.get('pvp' if pvp else 'npc', 0)


def apply(gear, d, hit):
    """catalog.values: the modules and cores on the values -> d."""
    e = effects(gear)
    if not e:
        return d
    dps = d['dps'] * (1 + e.get('laser', 0) + e.get('npc', 0)) * min(1.0, hit + e.get('laser_hit_chance', 0)) / max(0.01, hit)
    hp, shield = d['hp'] * (1 + e.get('hp', 0)), d['shield'] * (1 + e.get('shield', 0))
    wh, ws = d['hp'], d['shield'] * 2.5 * min(1.0, d['absorb'] + 0.2)
    ehp = d['ehp'] * (wh * (1 + e.get('hp', 0)) + ws * (1 + e.get('shield', 0))) / max(1.0, wh + ws) / (1 - min(0.5, e.get('evasion', 0)))
    return dict(d, dps=dps, hp=hp, shield=shield, ehp=ehp, speed=d['speed'] * (1 + e.get('speed', 0)), power=K.power_score(dps, ehp))


# ------------------------------------------------------------------------------------------------------------ getting them
def _trim(gear):
    """At most MAX_KEPT modules: the ones that count nowhere in the hangar go first."""
    ms = modules(gear)
    if len(ms) > MAX_KEPT:
        ms.sort(key=lambda m: -_weight(_module_effect(m, gear.get('ship')) or {}))
        del ms[MAX_KEPT:]


def equip(bot, loot, rng=random):
    """A module bought or found (bot.add) -> was it one. An unstable one is rolled; one that fits none of its ships is recycled."""
    from . import builds as BD
    from . import loot as LT
    if loot not in SM.M:
        return False
    m = {'loot': loot}
    if SM.unstable(loot):
        m.update(SM.roll(loot, rng))
        if not set(m['ships']) & set(BD.hangar(bot) + [bot.k['gear']['ship']]):
            s = LT.stock(bot)
            s[SHARD] = s.get(SHARD, 0) + SM.restab(loot)['refund']       # Recycle: the module's Unstable Shard
            bot.ist('module_recycled')
            return True
    modules(bot.k['gear']).append(m)
    _trim(bot.k['gear'])
    bot.ist('module')
    bot.loadout_changed()
    return True


def _gain(bot, m):
    g = copy.deepcopy(bot.k['gear'])
    modules(g).append(m)
    gain = K.values(g, bot.shield_share())['power'] - bot.value()['power']
    eff = SM.M[m['loot']]['effects']
    if gain <= 0 and (eff.get('pvp') or eff.get('ep') or eff.get('honor')):
        gain = bot.value()['power'] * 0.004 * (1 + bot.o('aggression') if eff.get('pvp') else 1)       # not in the power score
    return max(0.0, gain)


def candidates(bot):
    """Shopping candidates [(power gain, currency, price, loot)]: the normal modules sold for its ship that would count."""
    if bot.level < LEVEL or not bot.permission.get('shop', True):
        return []
    ship, have = bot.k['gear']['ship'], {m['loot'] for m in bot.k['gear'].get('modules') or ()}
    mul = bot.game_settings.multiplier('shop_price')
    out = []
    for loot, info in SM.M.items():
        if 'unstable' in info or ship not in info['ships'] or loot in have:
            continue
        f = K.price(loot)
        if not f:
            continue
        gain = _gain(bot, {'loot': loot})
        if gain > 0:
            out.append((gain, f[0], f[1] * mul, loot))
    return out


def echo_chest(bot, level, rng=random):
    """Deep Space Echoes' boss level cleared (modes.Echoes): the Echo chest is opened with a key from stock or bought -> [(loot, n)]."""
    from . import loot as LT
    box = QF.echo_box(level)
    if not box or not bot.permission.get('booty', True):
        return []
    key = LT.LOOT.BOXES[box]['key']
    s = LT.stock(bot)
    if s.get(key, 0) <= 0:
        f = K.price(key)
        if not f or not bot.permission.get('shop', True):
            return []
        price = f[1] * bot.game_settings.multiplier('shop_price')
        if bot.k['uridium'] < price * KEY_RESERVE or not bot.pay('U', price):
            return []
        s[key] = s.get(key, 0) + 1
    return LT.open_box(bot, box, rng)


def _roll_attr(loot, have, rng):
    """qfc.Hyperforge.roll_attr: the first attribute from the initial pool, the others from the extra pool (no repeats)."""
    pool = QF.D['initial_attributes' if not have else 'extra_attribute'][QF.kind(loot)]
    pool = [a for a in pool if a not in [x[0] for x in have]]
    (lo, hi), _, _ = QF.ranges(loot, not have)
    return [rng.choice(pool), round(rng.uniform(lo, hi), 2)]


def add_core(bot, loot, rng=random):
    """A QFC from a chest: bound to the ship the bot flies (a player's goes to a random ship of theirs: adaptation, the bot binds it
    where it is used)."""
    if loot not in QF.TYPES:
        return False
    cores(bot.k['gear']).append({'loot': loot, 'ship': bot.k['gear']['ship'], 'level': 1, 'attributes': [_roll_attr(loot, [], rng)]})
    bot.ist('qfc')
    bot.loadout_changed()
    return True


def forge(bot, rng=random):
    """Hyperforge: one level on the core of the current ship that is cheapest to forge, Luminaflux from stock or bought -> core or None."""
    from . import loot as LT
    if not bot.permission.get('shop', True):
        return None
    mine = [c for c in bot.k['gear'].get('qfc') or () if c['ship'] == bot.k['gear']['ship'] and QF.cost(c['loot'], c['level'])]
    if not mine:
        return None
    c = min(mine, key=lambda c: QF.cost(c['loot'], c['level']))
    need = QF.cost(c['loot'], c['level'])
    s = LT.stock(bot)
    have = s.get(QF.LUMI, 0)
    if have < need:
        f = K.price(QF.LUMI)
        if not f:
            return None
        price = (need - have) * f[1] * bot.game_settings.multiplier('shop_price')
        if bot.k['uridium'] < price * FORGE_RESERVE or not bot.pay('U', price):
            return None
        have = need
    if have - need:
        s[QF.LUMI] = have - need
    else:
        s.pop(QF.LUMI, None)
    c['level'] += 1
    for i, a in enumerate(c['attributes']):
        _, (ulo, uhi), top = QF.ranges(c['loot'], i == 0)
        a[1] = round(min(top, a[1] + rng.uniform(ulo, uhi)), 2)
    if c['level'] in QF.D['unlocked_levels'] and len(c['attributes']) < QF.D['max_attributes']:
        c['attributes'].append(_roll_attr(c['loot'], c['attributes'], rng))
    bot.ist('forge')
    bot.loadout_changed()
    return c
