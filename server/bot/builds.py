"""Several ships and builds per pilot, and groups built around them (fork, user request 2026-12-17).

A pilot keeps every ship it buys in its hangar (bot.k['hangar']) and flies one of them:
  alone        the one worth most (worth: its power with the pilot's gear, plus a share per ability);
  in a group   the role the group's team profile gives it (PROFILES: rampart for bosses, sweep for alien packs, assault for PvP,
               expedition for gates), each role with the member that owns the best ship of it (ROLE_SHIPS: the best variant first,
               e.g. Hammerclaw Plus > Hammerclaw > Aegis variants > Aegis); the others take the ship worth most in a group.
A pilot also buys a ship of its own role (role_of: by personality) to have a second build, once it is comfortable (it keeps
ROLE_BUY_KEEP times the price in uridium, and its main loadout has nothing better to buy).
A bot-only group's coordinator (its lowest-uid bot) invites pilots that bring a missing role, up to GROUP_SIZE.
Ships with no shop price (the Plus ships) are only flown when the pilot already owns them (Assembly, rewards).
"""
from . import catalog as K

ROLE_SHIPS = {                                          # each role's ships, the best variant first (ship_abilities.json)
    'tank': ('ship_citadel-plus', 'ship_c-elite', 'ship_c-veteran', 'ship_citadel'),            # Draw Fire, Protection, Fortify
    'engineer': ('ship_hammerclaw-plus', 'ship_hammerclaw', 'ship_a-elite', 'ship_a-veteran', 'ship_aegis'),   # beams and Repair Pod
    'healer': ('ship_solace-plus', 'ship_solace'),                                               # Nano-Cluster Repairer: % of HP at once
    'marker': ('ship_spearhead-plus', 'ship_s-elite', 'ship_s-veteran', 'ship_spearhead'),      # Target Marker: the group's damage on one
    'shieldbreak': ('ship_disruptor', 'ship_diminisher'),                                        # Shield Disarray, Weaken Shields: vs shields
    'control': ('ship_hyperion', 'ship_goliath-x', 'ship_pusat-plus', 'ship_keres'),           # Gravitational Anchor, Frozen Claw, slows
    'aoe': ('ship_solaris-plus', 'ship_solaris', 'ship_paladin', 'ship_tempest', 'ship_zephyr'),  # Incinerate, Ripper, Voltage Link, Barrage
    'boss': ('ship_hecate-plus', 'ship_retiarus-plus', 'ship_venom', 'ship_cyborg', 'ship_retiarus', 'ship_tartarus-plus',
             'ship_tartarus'),                                                                   # Stockpile, Charge Shot, Singularity poison
    'bulwark': ('ship_berserker', 'ship_spectrum-plus', 'ship_sentinel', 'ship_spectrum'),      # damage that stands under fire (Revenge, Fortress)
}
# Team profiles (user request 2026-12-17: roles by ship and ability, some ships only useful in a given combo): the slots in fill order,
# (role, the fewest members the group needs before that slot is filled). A Spearhead's marker only pays with several guns on the target;
# the shield breakers only in the PvP profile (aliens' shields are small next to a player's); a tank's Draw Fire only with a healer behind
# it, so the heal comes right after the first tank.
PROFILES = {
    'rampart': (('tank', 1), ('healer', 2), ('engineer', 3), ('tank', 4), ('marker', 4), ('boss', 1), ('boss', 1), ('boss', 1)),
    'sweep': (('tank', 1), ('engineer', 2), ('aoe', 1), ('aoe', 1), ('marker', 4), ('aoe', 1)),
    'assault': (('tank', 1), ('healer', 2), ('shieldbreak', 2), ('control', 3), ('marker', 4), ('bulwark', 1)),
    'expedition': (('tank', 1), ('engineer', 2), ('healer', 3), ('aoe', 1), ('boss', 1), ('marker', 4)),
}
SUPPORT = ('tank', 'engineer', 'healer', 'marker', 'control')
GROUP_SIZE = 6
ROLE_BUY_KEEP = 3                                       # a role ship is bought with at least this many times its price in uridium
ROLE_LEVEL = 12                                         # from this level a pilot wants a second build


def hangar(bot):
    """The ships the pilot owns (the flown one included)."""
    h = bot.k.setdefault('hangar', [])
    s = bot.k['gear']['ship']
    if s not in h:
        h.append(s)
    return h


ABILITY_W = (0.04, 0.25)                                # worth of each ship ability, alone / in a group (user: abilities make a ship dangerous in a group)


def abilities(ship):
    from . import abilities as AB
    return sum(1 for a in (AB.SHIPS.get(ship) or {}).get('skills') or () if a not in AB.LEFT_OUT)    # only those a bot really uses


def worth(bot, ship, grouped=False):
    """What a ship is worth to this pilot: its power with the pilot's gear (lasers, generators, HP) times a share for each of its
    abilities (more in a group: a Citadel's Draw Fire or a Solace's heal count for the whole group, not only for its few lasers)."""
    e = dict(bot.k['gear'], ship=ship)
    return K.values(e, bot.shield_share())['power'] * (1 + ABILITY_W[bool(grouped)] * abilities(ship))


def best_power(bot, grouped=False):
    """The ship of the hangar worth most (worth)."""
    return max(hangar(bot), key=lambda s: worth(bot, s, grouped))


def rank(ship, role):
    """0 for the best ship of the role, higher for the lesser ones; None if the ship is not of that role."""
    t = ROLE_SHIPS.get(role, ())
    return t.index(ship) if ship in t else None


def best_for(bot, role):
    """The best ship of that role the pilot owns, or None."""
    owned = [s for s in hangar(bot) if rank(s, role) is not None]
    return min(owned, key=lambda s: rank(s, role)) if owned else None


def role_of(bot):
    """The second build a pilot goes for, by personality: the helpful heal (Solace) or repair (Aegis), the cautious tank, the fighter that
    loves PvP breaks shields, the ambitious one hunts bosses, the rest mark targets (the cheapest role ship, a Spearhead)."""
    if bot.o('helpfulness') >= 0.6:
        return 'healer' if bot.o('helpfulness') >= 0.75 else 'engineer'
    if bot.o('risk') <= 0.4:
        return 'tank'
    if bot.o('aggression') >= 0.65 and bot.o('rivalry') >= 0.5:
        return 'shieldbreak'
    if bot.o('ambition') >= 0.6:
        return 'boss'
    return 'marker'


def fly(bot, ship):
    """Switch to a ship of the hangar (free, as in the game's hangar)."""
    if ship and ship != bot.k['gear']['ship'] and ship in hangar(bot):
        bot.k['gear']['ship'] = ship
        bot.loadout_changed()
        return True
    return False


def role_purchase(bot, currency):
    """A ship of the pilot's own role it does not have yet, when it is comfortable -> candidate (gain, currency, price, loot) or None."""
    if bot.level < ROLE_LEVEL or not bot.permission.get('shop', True):
        return None
    role = role_of(bot)
    if best_for(bot, role) is not None:
        return None
    for ship in reversed(ROLE_SHIPS[role]):              # the cheapest variant that is sold first; better variants come later
        f = K.price(ship)
        if f and currency[f[0]] >= f[1] * ROLE_BUY_KEEP:
            return (1e-3, f[0], f[1], ship)
    return None


def upgrade_role_ship(bot, currency):
    """A better variant of a role ship it owns, when it is comfortable -> candidate or None."""
    if bot.level < ROLE_LEVEL:
        return None
    for role in ROLE_SHIPS:
        have = best_for(bot, role)
        if have is None:
            continue
        for ship in ROLE_SHIPS[role][:rank(have, role)]:
            f = K.price(ship)
            if f and ship not in hangar(bot) and currency[f[0]] >= f[1] * ROLE_BUY_KEEP:
                return (1e-3, f[0], f[1], ship)
    return None


def members(y, g):
    by = {b.uid: b for b in y.bots}
    return [by[u] for u in g.members if u in by]


def profile_for(y, g):
    """The team profile for what the group does: PvP (a member hunting players), a galaxy gate or mode, a boss map (Black Light), else
    alien packs."""
    import map_links as H
    bots = [b for b in members(y, g) if b.online]
    goals = {b.target.name for b in bots if b.target is not None}
    if goals & {'pvp', 'duel', 'pvp_match'}:
        return 'assault'
    if goals & {'gate_run', 'mode_run'}:
        return 'expedition'
    if any(str(H.name(b.game_map) or '').startswith('BL') for b in bots):
        return 'rampart'
    return 'sweep'


def plan(y, g, profile=None):
    """Roles for the bots of group g by the profile -> {uid: (role, ship)} (ship None: not switched). Each slot goes to the member owning
    the best ship of its role (higher level on a tie); the members left deal damage on the ship worth most in a group."""
    bots = [b for b in members(y, g) if b.online]
    free, out = list(bots), {}
    for role, least in PROFILES[profile or profile_for(y, g)]:
        if len(bots) < least:
            continue
        cand = [b for b in free if best_for(b, role) is not None]
        if not cand:
            continue
        b = min(cand, key=lambda b: (rank(best_for(b, role), role), -b.level))
        free.remove(b)
        out[b.uid] = (role, best_for(b, role))
    for b in free:
        out[b.uid] = ('dps', None)
    return out


def assign(y, g, profile=None):
    """plan() carried out: each bot switched to the ship of its role -> {uid: (role, ship)}."""
    out = plan(y, g, profile)
    for b in members(y, g):
        if b.uid in out:
            role, ship = out[b.uid]
            ship = ship or best_power(b, grouped=True)
            out[b.uid] = (role, ship)
            fly(b, ship)
    return out


def missing(y, g, profile=None):
    """The roles the group's profile still lacks (fill order), counting the slots it would have with one more member."""
    have = [r for r, _ in plan(y, g, profile).values()]
    n = len([b for b in members(y, g) if b.online]) + 1
    need = [r for r, least in PROFILES[profile or profile_for(y, g)] if n >= least]
    for r in have:
        if r in need:
            need.remove(r)
    return need


def coordinator(y, g):
    bots = [b for b in members(y, g) if b.online]
    return min(bots, key=lambda b: b.uid) if bots else None


def recruit(y, b, g, now, invite):
    """The coordinator of a bot-only group invites one pilot that brings a missing role (same company or clan, similar level, not in a
    group) -> True if it invited. invite(o): sends the invitation."""
    import group as GR
    from .society import same_clan
    if len(g.members) >= GROUP_SIZE:
        return False
    need = missing(y, g)
    if not need:
        return False
    cands = []
    for o in y.bots:
        if (o is b or not o.online or o.dead_until > now or abs(o.level - b.level) > 6 or GR.group_of(o.uid) is not None
                or (o.company != b.company and not same_clan(b, o))):
            continue
        roles = [r for r in need if best_for(o, r) is not None]
        if roles:
            score = min(rank(best_for(o, r), r) for r in roles) - 0.5 * b.memory.relation(o.name, now) - 0.3 * (o.game_map == b.game_map)
            cands.append((score, o))
    if not cands:
        return False
    o = min(cands, key=lambda c: c[0] + b.r.uniform(0, 0.3))[1]
    return invite(o)
