"""Several ships and builds per pilot, and groups built around them (fork, user request 2026-12-17).

A pilot keeps every ship it buys in its hangar (bot.k['hangar']) and flies one of them:
  alone        the one worth most (worth: its power with the pilot's gear, plus a share per ability);
  in a group   the role the group gives it: the group fills its roles in COMPOSITION order (two tanks, an engineer, a healer), each
               role with the member that owns the best ship of it (ROLE_SHIPS: the best variant first, e.g. Hammerclaw Plus >
               Hammerclaw > Aegis variants > Aegis); the others take the ship worth most in a group (abilities count more there).
A pilot also buys a ship of its own role (role_of: by personality) to have a second build, once it is comfortable (it keeps
ROLE_BUY_KEEP times the price in uridium, and its main loadout has nothing better to buy).
A bot-only group's coordinator (its lowest-uid bot) invites pilots that bring a missing role, up to GROUP_SIZE.
Ships with no shop price (the Plus ships) are only flown when the pilot already owns them (Assembly, rewards).
"""
from . import catalog as K

ROLE_SHIPS = {
    'tank': ('ship_citadel-plus', 'ship_c-elite', 'ship_c-veteran', 'ship_citadel'),
    'engineer': ('ship_hammerclaw-plus', 'ship_hammerclaw', 'ship_a-elite', 'ship_a-veteran', 'ship_aegis'),
    'healer': ('ship_solace-plus', 'ship_solace'),
}
COMPOSITION = ('tank', 'tank', 'engineer', 'healer')     # filled in this order; the rest of the group deals damage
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
    return len((AB.SHIPS.get(ship) or {}).get('skills') or ())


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
    """The second build a pilot goes for, by personality: the cautious tank, the helpful heal, the rest engineer."""
    if bot.o('helpfulness') >= 0.6:
        return 'healer'
    if bot.o('risk') <= 0.4:
        return 'tank'
    return 'engineer'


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


def assign(y, g):
    """Roles for the bots of group g -> {uid: (role, ship)}; each bot is switched to its ship."""
    bots = [b for b in members(y, g) if b.online]
    free = list(bots)
    out = {}
    for role in COMPOSITION:
        cand = [(rank(best_for(b, role), role), -b.level, b) for b in free if best_for(b, role) is not None]
        if not cand:
            continue
        _, _, b = min(cand, key=lambda c: c[:2])
        free.remove(b)
        out[b.uid] = (role, best_for(b, role))
    for b in free:
        out[b.uid] = ('dps', best_power(b, grouped=True))
    for b in bots:
        fly(b, out[b.uid][1])
    return out


def missing(y, g):
    """The roles the group still lacks (COMPOSITION order)."""
    have = [r for r, _ in assign_preview(y, g).values()]
    need = list(COMPOSITION)
    for r in have:
        if r in need:
            need.remove(r)
    return need


def assign_preview(y, g):
    bots = [b for b in members(y, g) if b.online]
    free, out = list(bots), {}
    for role in COMPOSITION:
        cand = [b for b in free if best_for(b, role) is not None]
        if cand:
            b = min(cand, key=lambda b: rank(best_for(b, role), role))
            free.remove(b)
            out[b.uid] = (role, None)
    return out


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
