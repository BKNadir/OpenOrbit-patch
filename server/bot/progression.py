"""Bots: the pilot skill tree and the equipment upgrades, like a player (fork, user request 2026-12-18: "everything a player can do, the
bots can do too").

Skill tree (skill_tree.py, data/skills.json): the bot spends its pilot points on the skills its personality wants, in the client's tree
order (prerequisites "total" / "each" as in skill_tree.py), paying each level's credits; Seprom it has no cargo for is paid in uridium,
one for one (adaptation). Points (adaptation: a player converts log disks from the gates): two per level from level 5.
State: gear['skills'] {skill id: level} (in the gear so catalog.values counts it).

Equipment upgrades (upgrades.py; the Assembly's Upgrade tab): a player upgrades each item; a bot upgrades its lasers and its shield
generators as a whole, level by level up to 16 (+0.5 % laser damage, +1 % generator shield a level: the client's "upgradable" values),
paying the old upgrade system's uridium price (upgrades.OLD_FIRST / OLD_INCREASE) for every fitted item.
State: gear['upgrade'] {'laser': level, 'shield': level}.

Effects (catalog.values -> apply; the live laser shot -> laser_factor, the hit roll -> hit_bonus): laser damage (upgrades, Alien Hunter
against aliens, Bounty Hunter against players), HP (Ship Hull), shield (Shield Engineering, upgrades), absorption (Shield Mechanics),
evasion (Evasive Maneuvers), laser and rocket hit chance (Electro-Optics, Heat-Seeking Missiles), rocket damage (Rocket Fusion).
"""
from . import catalog as K

import skill_tree as STREE

SKILLS = STREE.SKILLS
UPGRADE_MAX = 16
LASER_STEP, SHIELD_STEP = 0.005, 0.01
COMBAT_ORDER = ('18a', '17', '13', '20', '2', '4', '1', '5a', '6', '18b', '11', '16a', '22a', '8', '9', '14', '19', '16b', '22b',
                '21a', '23a', '5b', '15', '21b', '23b')


def _skills(gear):
    return gear.setdefault('skills', {})


def skill_value(gear, effect):
    """The total of one skill effect (percent as a ratio, hp_flat as points)."""
    out = 0.0
    for sid, lv in (gear.get('skills') or {}).items():
        s = SKILLS.get(sid)
        if s and lv and s['effect'] == effect:
            v = s['values'][min(lv, len(s['values'])) - 1]
            out += v if s['unit'] == 'absolute' else v / 100.0
    return out


def points(bot):
    total = sum(len(s['values']) for s in SKILLS.values())
    return max(0, min(total, (bot.level - 4) * 2))


def spent(gear):
    return sum((gear.get('skills') or {}).values())


def _prereq_ok(have, s):
    for r in s['prerequisite']:
        if r['type'] == 'total' and sum(have.get(x, 0) for x in r['skills']) < r['points']:
            return False
        if r['type'] == 'each' and any(have.get(x, 0) < r['points'] for x in r['skills']):
            return False
    return True


def order(bot):
    """The skills in the order this pilot wants them: an aggressive pilot puts Bounty Hunter early, a greedy one Greed and Luck."""
    o = list(COMBAT_ORDER)
    if bot.o('aggression') > 0.6:
        for s in ('22b', '22a'):
            o.remove(s)
            o.insert(4, s)
    if bot.o('frugality') > 0.6:
        for s in ('23a', '9'):
            o.remove(s)
            o.insert(4, s)
    return o


def invest_skills(bot):
    """Spends free pilot points, one level at a time while the money lasts -> {skill: new level}."""
    if not bot.permission.get('skills', True):
        return {}
    g = bot.k['gear']
    have, out = _skills(g), {}
    t = bot.o('frugality')
    while spent(g) < points(bot):
        for sid in order(bot):
            s = SKILLS.get(sid)
            lv = have.get(sid, 0)
            if not s or lv >= len(s['values']) or not _prereq_ok(have, s):
                continue
            c = s['cost'][lv]
            if bot.k['credits'] < c['credits'] * (2 + 2 * t) or bot.k['uridium'] < c['seprom'] * (2 + 2 * t):
                continue
            if not bot.pay('C', c['credits']) or (c['seprom'] and not bot.pay('U', c['seprom'])):
                continue
            have[sid] = lv + 1
            out[sid] = lv + 1
            break
        else:
            break
    if out:
        bot.ist('skill')
        bot.loadout_changed()
    return out


def upgrade_price(level):
    """The uridium price of one item from this upgrade level to the next (upgrades.py: the old system's price)."""
    import upgrades as UP
    return UP.OLD_FIRST + UP.OLD_INCREASE * level


def invest_upgrades(bot):
    """One upgrade level for the fitted lasers or the shield generators, the cheaper first, if the uridium allows -> {kind: level}."""
    if not bot.permission.get('upgrade', True) or bot.level < 6:
        return {}
    g = bot.k['gear']
    up = g.setdefault('upgrade', {})
    y = K.outfit(g, bot.shield_share())
    m = bot.game_settings.multiplier('shop_price')
    t = bot.o('frugality')
    choices = []
    for kind, n in (('laser', len(y['laser'])), ('shield', len(y['shield']))):
        lv = up.get(kind, 0)
        if n and lv < UPGRADE_MAX:
            choices.append((upgrade_price(lv) * n * m, kind, lv))
    for price, kind, lv in sorted(choices):
        if bot.k['uridium'] > price * (3 + 3 * t) and bot.pay('U', price):
            up[kind] = lv + 1
            bot.ist('upgrade')
            bot.loadout_changed()
            return {kind: lv + 1}
    return {}


def laser_factor(gear, pvp=False):
    """Laser damage multiplier of the upgrades and the hunting skills (the live shot)."""
    lv = (gear.get('upgrade') or {}).get('laser', 0)
    return (1 + LASER_STEP * lv) * (1 + skill_value(gear, 'pvp_laser' if pvp else 'npc_laser'))


def hit_bonus(gear, kind='laser'):
    return skill_value(gear, '%s_hit_chance' % kind)


def apply(gear, d, hit):
    """catalog.values: the skills and upgrades on the values (dps against aliens, HP, shield, absorption, evasion) -> d."""
    if not (gear.get('skills') or gear.get('upgrade')):
        return d
    shield = d['shield'] * (1 + SHIELD_STEP * (gear.get('upgrade') or {}).get('shield', 0) + skill_value(gear, 'shield'))
    absorb = min(1.0, d['absorb'] + skill_value(gear, 'absorb')) if shield else 0.0
    hp = d['hp'] + skill_value(gear, 'hp_flat')
    dps = d['dps'] * laser_factor(gear) * min(1.0, hit + hit_bonus(gear)) / max(0.01, hit)
    ev = min(0.5, skill_value(gear, 'evasion'))
    ehp = (hp + shield * 2.5 * min(1.0, absorb + 0.2)) / (1 - ev)
    return dict(d, dps=dps, hp=hp, shield=shield, absorb=absorb, ehp=ehp, power=K.power_score(dps, ehp))
