"""Quest mode (pilot.json quests): the active quests lead the bot (act/quests.py says what each condition asks: aliens to destroy on their
maps, a map to visit, a point to reach, a distance to fly, a time to spend, bonus boxes, an ore, any alien, the quest giver). Only a goal of
aliens hunts (kill: the quest's aliens and nothing else; grind: the Hunt list of the map); every other goal only fights back. With accept,
when no active quest can be played and a slot is free, the bot flies to a quest giver and takes the lowest-level quest it can play (then the
next ones up). When no quest can be played nor taken, the mode ends (Pilot.mode_end: its 'then', stop or another mode).
A chosen quest (quests.qid; 0: automatic) is the only one played, no other is taken; when it is done (or no longer accepted, or cannot be
played) the mode ends the same way.
A kill goal whose aliens are only summoned by another (Protegits from a Cubikon) goes where that summoner spawns, fires a rocket at it to
make a swarm come out, and lets the hunt destroy it; with nothing left of the swarm it fires again, on until the conditions are done."""
from bot import catalog as K
from .. import brain as B
from ..act import quests as QA
from . import economy as ECON

REFRESH_SEC = 1.0             # the quests are read again this often (a condition done: its aliens are not hunted a moment longer)
BLOCK_SEC = 300.0             # no quest to take at the giver: not asked again for this long
HANDED_SEC = 10.0             # after handing a quest in, before the next look at the giver
HUNTS = ('kill', 'grind', 'pvp')     # the goals that take new targets (inside a galaxy gate every goal fights its waves)
PALLADIUM = 8
ASSET_OUT = 700               # the quest counts an arrival within 500 of the object
RADIATION_OUT = 300           # this far past a map edge the ship is in the radiation zone (World.radiation: outside the map)
MINE_BUY = 10                 # mines bought at once for "lay mines"
STUCK_SEC = 600.0             # a step of these kinds that made no progress this long is set aside (a point out of reach, a portal that
WATCHED = ('point', 'asset', 'die', 'mine', 'visit', 'stay', 'travel')     # refuses the jump, a cloak used up ...); kills, ore, gates: no


def clear(pilot):
    pilot.quest_goal = pilot.quest_maps = pilot.quest_aliens = None
    pilot.quest_rules = None


def update(pilot, now):
    """Every second: the quest's goal, its maps and aliens, the active quests' restrictions."""
    from . import modes as MODES
    if MODES.current(pilot) != 'quest':
        clear(pilot)
        return
    if pilot.homing or now - pilot.quest_at < REFRESH_SEC:
        return
    pilot.quest_at = now
    qid = pilot.cfg['quests']['qid']
    if qid and not pilot.act.quest_active(qid):          # the chosen quest is done (or was cancelled, or failed)
        done = pilot.act.quest_done(qid) or qid in pilot.quests_finished      # a challenge done goes to its score, not the done list
        clear(pilot)
        pilot.mode_end('quest_done' if done else 'quest_gone')
        return
    pilot.quest_skip = {k: t for k, t in pilot.quest_skip.items() if t > now}
    g = pilot.act.quest_goal(qid or None, now, pilot.quest_skip)
    old = pilot.quest_goal
    if (g and (g['qid'], g['cid'])) != (old and (old['qid'], old['cid'])):
        if g:
            pilot.note('Quest: {0} ({1}).', g['name'], 'q_' + g['kind'])
        else:
            pilot.note('No quest to play.')
        pilot.drop_target(only_ours=True)               # the last goal's target is not this one's
    if (g and (g['qid'], g['cid'])) != (old and (old['qid'], old['cid'])):
        pilot.asset_out = False
    pilot.quest_goal = g
    pilot.quest_rules = pilot.act.rules()
    if g is None:
        pilot.quest_maps = pilot.quest_aliens = None
        return
    key, t = (g['qid'], g['cid'], g['need'], pilot.act.map_id()), pilot.quest_track
    if g['kind'] not in WATCHED or t is None or t[0] != key or pilot.mode in ('flee', 'repair', 'hide'):
        pilot.quest_track = (key, now)              # progress, another map on the way (or a repair, a hide): the clock starts again
    elif now - t[1] >= STUCK_SEC:
        pilot.quest_track = None
        pilot.note('Quest step made no progress for {0} minutes: set aside.', int(STUCK_SEC // 60))
        skip(pilot, g, now)
        return
    pilot.quest_maps = g['maps'] or (pilot.cfg['travel']['maps'] if g['kind'] == 'grind' else None)
    pilot.quest_aliens = g.get('by_map') if g['kind'] == 'kill' else None


def hunts(pilot):
    g = pilot.quest_goal
    return bool(g) and g['kind'] in HUNTS and not (pilot.quest_rules or {}).get('no_laser')


def aliens(pilot, map_id):
    """The aliens the quest hunts on this map: its kill conditions' (on one of their maps; elsewhere the goal's), [] for any alien
    (grind: the Hunt list of the map, empty: all)."""
    g = pilot.quest_goal
    if g['kind'] == 'kill':
        return (pilot.quest_aliens or {}).get(map_id) or g['aliens']
    return pilot.cfg['aliens'].get(str(map_id), [])


def goal(pilot, s, now):
    """Going to a quest giver (to hand a quest in, or to take a new one) or to the quest's point -> a label while on the way."""
    c = pilot.cfg['quests']
    if now < pilot.quest_block or not pilot.quest_at:
        return None
    g, act = pilot.quest_goal, pilot.act
    if (g is not None and g.get('room') and not g['sell'] and not pilot.cfg['ore']['sell'] and not pilot.cfg['cargo']['sell']
            and act.cargo_free() < 1 and not act.in_gate()):
        pilot.note('Cargo full and selling is off: quest step set aside.')     # nothing to make room with (the Quests card's sale)
        skip(pilot, g, now)
        return None
    if g is not None and g['kind'] in STEPS:
        return STEPS[g['kind']](pilot, s, g, now)
    if g is not None and g['sell']:
        label = sell(pilot, s, g, now)
        if label:
            return label
    if g is not None and g.get('summon'):
        label = summon(pilot, s, g, now)
        if label:
            return label
    hand_in = bool(g) and g['kind'] == 'giver'
    if g is None and (not c['accept'] or c['qid'] or act.quest_slots() <= 0):      # a chosen quest: no other is taken
        pilot.mode_end('no_quest')                  # nothing to play and nothing to take
        return 'quest'
    if not hand_in and g is not None:
        return None
    st = act.go_to_giver(now)
    if st == 'no_route':
        pilot.quest_block = now + BLOCK_SEC
        if not hand_in:
            pilot.mode_end('no_quest')
        else:
            pilot.note('No route to {0}: staying here.', act.map_name(act.home_map()))     # tried again after BLOCK_SEC
        return None
    if st != 'here':
        return 'quest'
    if hand_in:
        act.hand_in()
        pilot.note('Quest handed in: {0}.', g['name'])
        pilot.quest_block = now + HANDED_SEC
    else:
        taken = []
        for _ in range(c['accept_count']):          # several at once (fork): the lowest levels first, within the free quest slots
            qid = act.accept_quest()
            if not qid:
                break
            taken.append(qid)
            pilot.note('Quest taken: {0}.', act.quest_name(qid))
        if not taken:
            pilot.note('No quest to take here.')
            pilot.quest_block = now + BLOCK_SEC
            pilot.mode_end('no_quest')
    pilot.quest_at = 0.0                            # read the quests again at once
    return None


def skip(pilot, g, now, sec=BLOCK_SEC):
    """The goal's step cannot be played for now (a gate that cannot be built, a portal refused ...): the other steps and quests go first."""
    pilot.quest_skip[(g['qid'], g['cid'])] = now + sec
    pilot.quest_at = 0.0


def set_aside(pilot, g, now, reason):
    """skip() with the reason in the journal (a stop reason key: the panel translates it)."""
    pilot.note('Quest step set aside: {0}', reason)
    skip(pilot, g, now)


SUMMON_IN = 0.95              # how close to the rocket's range the ship goes to provoke a summoner
SUMMON_WAIT = 8.0             # one rocket per summoner: the swarm comes out after the hit (first_cooldown_sec 5.4 + the rocket's
                              # flight 0.8); no second rocket meanwhile, it could destroy the summoner before it summons at all
SUMMON_HOLD = 1200            # provoked and waiting: stay this close (the swarm leashes to the summoner, guard.leash 1600)
NO_ROCKET_SEC = 60.0          # no rocket in stock: the step is looked at again this soon (a resupply may bring some)


def summon_spots(map_id, tips):
    """Where the summoning aliens of map map_id respawn (npc.json fixed_spots) -> [(x, y)]."""
    d = (K.NPC['maps'].get(str(map_id)) or {}).get('fixed_spots') or {}
    return [tuple(p) for t in tips for p in (d.get(t) or ())]


def summon(pilot, s, g, now):
    """A kill goal whose aliens are only brought out by another alien when it is hit (Protegits from a Cubikon): with none of them on
    the map, go to the summoner, fire ONE rocket at it and leave it alone until its swarm is out (the hunt destroys the swarm, then the
    next rocket brings another) -- the loop runs until the quests' conditions are done. The summoner itself is forbidden to the hunt
    (Pilot.hunt_cfg): lasering it, above all with the slow RSB-75 / RCB-140 ammo, destroys it before the swarm comes out.
    -> 'quest_summon' while provoking (or waiting where the summoner respawns), None when the ship is off the map or the summons are out
    (the hunt's turn)."""
    if s['map'] not in (g['maps'] or ()):
        return None                                 # the mode's travel takes the ship there
    act, hero = pilot.act, s['hero']
    ignore = {i for i, t in pilot.ignored.items() if t > now}
    if any(n['tip'] in g['aliens'] and n['id'] not in ignore for n in s['npcs']):
        return None                                 # the summons are out: the hunt kills them first
    src = set(g['summon'] or ())
    cub = B.nearest([n for n in s['npcs'] if n['tip'] in src], *hero)
    if cub is None:                                 # it is down and respawns: wait at its spawn point, not across the map
        spot = B.nearest([dict(x=x, y=y) for x, y in summon_spots(s['map'], src)], *hero)
        if spot is None:
            return None
        act.move_to(spot['x'], spot['y'], now)
        return 'quest_summon'
    hx, hy = hero
    d = B.dist(hx, hy, cub['x'], cub['y'])
    fired = pilot.summon_at
    alive = {n['id'] for n in s['npcs']}
    for nid in [nid for nid in fired if nid not in alive]:
        del fired[nid]                              # destroyed (or gone): forget it
    if now - fired.get(cub['id'], -1e9) < SUMMON_WAIT:
        # One rocket went; the swarm comes out a few seconds later. Leave the summoner alone meanwhile (no second rocket, no laser):
        # with a strong ship the extra damage kills it before its summon, and the goal never moves on. The wait stays just outside the
        # Smart Bomb's blast (it must not hit the summoner) and inside its swarm's leash, so the helpers can be bombed as they come.
        hold = SUMMON_HOLD
        if (pilot.cfg.get('smart_bomb') or {}).get('enabled'):
            hold = min(1500, max(SUMMON_HOLD, act.smart_bomb_radius() + 300))
        if d > hold:
            act.move_to(cub['x'] + (hx - cub['x']) * hold / d, cub['y'] + (hy - cub['y']) * hold / d, now)
        return 'quest_summon'
    if (pilot.quest_rules or {}).get('no_rocket'):
        set_aside(pilot, g, now, 'rocket_forbidden')       # another active quest fails on rocket ammo
        return None
    r = act.provoke_rocket()                           # an ordinary rocket: a special one needs not hit the alien at all
    if not r:
        pilot.note('Quest step set aside: {0}', 'no_rocket')
        skip(pilot, g, now, NO_ROCKET_SEC)
        return None
    if r != act.rocket():
        act.set_rocket(r)
    reach = act.rocket_range_now()
    if not reach:
        pilot.note('Quest step set aside: {0}', 'no_rocket')
        skip(pilot, g, now, NO_ROCKET_SEC)
        return None
    if d > reach * SUMMON_IN:                       # in, only as far as the rocket reaches
        f = reach * SUMMON_IN / d
        act.move_to(cub['x'] + (hx - cub['x']) * f, cub['y'] + (hy - cub['y']) * f, now)
    if act.fire_rocket(cub['id'], d, now):
        fired[cub['id']] = now                     # one rocket: the next one only if the swarm did not come out
    return 'quest_summon'


def gate(pilot, s, g, now):
    """A galaxy gate to finish, or the aliens only a gate has: the gate's run (tasks/gates.run; built with the Galaxy gate settings' spin
    budget) -> its label, or None inside."""
    from . import gates as GATES
    if pilot.gate_done and not pilot.act.in_gate():
        pilot.gate_done = False
    return GATES.run(pilot, s, now, g['gate'], lambda reason: set_aside(pilot, g, now, reason))


def ore(pilot, s, g, now):
    """An ore goal: its ores refined as they come (Shop.refine), loaded into a part at once for an upgrade quest; Palladium filling the
    cargo goes to the 5-2 trader -> 'quest_trade' on the way there, else None (the harvest and the cargo sale of the mode)."""
    act = pilot.act
    if g['refine'] is not None:
        act.refine(g['refine'])
    if g['upgrade'] is not None and act.p.ore_count(g['ore']) > 0:
        if not act.ore_upgrade(g['upgrade'], g['ore'], g['need']):
            pilot.note('Laboratory upgrade not possible (the part is full): quest step set aside.')
            skip(pilot, g, now)
        pilot.quest_at = 0.0
        return None
    if g['sell']:
        return sell(pilot, s, g, now)
    if g['ore'] != PALLADIUM or act.cargo_free() >= 1:
        return None
    st = act.trade_palladium(now)
    if st == 'no_route':
        skip(pilot, g, now)
        return None
    return None if st == 'here' else 'quest_trade'


def sell(pilot, s, g, now):
    """A sale quest: once the cargo holds what is left to sell (or is full), to the station (Palladium: the 5-2 trader) -> a label on the
    way, else None."""
    act = pilot.act
    ore = g['ore']
    have = act.p.ore_count(ore) if ore is not None else sum(act.ore_counts().values())
    if have <= 0 or (have < g['need'] and act.cargo_free() >= 1):
        return None
    if ore == PALLADIUM:
        st = act.trade_palladium(now)
    else:
        st = act.go_to_station(now, act.sell_maps())
        if st == 'here':
            act.sell_all(None if ore is None else (ore,))     # a quest naming an ore counts only that one: the rest of the cargo stays
    if st == 'no_route':
        skip(pilot, g, now)
        return None
    if st == 'here':
        pilot.quest_at = 0.0
        return None
    return 'sell'


def action(pilot, s, g, now):
    """A one-off action of the quest (laboratory upgrade, slot bar, Skylab, Assembly): done in place, not more than once a second."""
    if now - pilot.act_at < 1.0:
        return None
    pilot.act_at = now
    a, act = g['action'], pilot.act
    if a[0] == 'upgrade':
        if not act.ore_upgrade(a[1], a[2], g['need']):
            pilot.note('Laboratory upgrade not possible (the part is full): quest step set aside.')
            skip(pilot, g, now)
    elif a[0] == 'slot':
        act.slot_put(a[1], a[2])
    elif a[0] == 'skylab':
        skylab(pilot, g, a[1], a[2], now)
    elif a[0] == 'craft' and act.craft(a[1], 1, now) == 'no':
        skip(pilot, g, now)
    pilot.quest_at = 0.0
    return None


def skylab(pilot, g, module, level, now):
    """A Skylab module up to the quest's level: its upgrade's credits count against the resupply budget (supply.max_credits) and in the
    spending; over the budget, short of credits or of the Skylab's own resources, the step is set aside."""
    act = pilot.act
    cost = act.skylab_cost(module, level)
    if cost is not None:
        before = act.money('credits')
        if cost < 0 or cost > pilot.cfg['supply']['max_credits'] - pilot.stats['spent_credits'] or cost > before or not act.skylab_up(module):
            pilot.note('Skylab upgrade not possible (budget, credits or resources): quest step set aside.')
            skip(pilot, g, now)
            return
        pilot.stats.add('spent_credits', before - act.money('credits'))
    act.state_events()


def asset(pilot, s, g, now):
    """Fly to a station object (hangar, repair station ...): the quest counts the arrival within 500, so from outside that radius."""
    if s['map'] not in g['maps']:
        return None
    spot = pilot.act.asset_spot(g['action'])
    if spot is None:
        skip(pilot, g, now)
        return None
    hx, hy = s['hero']
    d = ((hx - spot[0]) ** 2 + (hy - spot[1]) ** 2) ** 0.5
    if d > ASSET_OUT:
        pilot.asset_out = True
    if not pilot.asset_out:                         # already next to it: out first, then in
        pilot.act.move_to(spot[0] + ASSET_OUT + 300, spot[1], now)
    else:
        pilot.act.move_to(spot[0], spot[1], now)
    return 'quest_point'


def egate(pilot, s, g, now):
    """The starter gate (an event gate whose portal is on X-1 while its quest runs): in through its portal, the waves inside."""
    act = pilot.act
    if act.in_gate():
        return None
    if s['map'] not in g['maps']:
        return None
    portal = act.event_gate_portal(g['gate'])
    if portal is None:
        skip(pilot, g, now)
        return None
    if act.enter_portal(portal, now) == 'refused':    # the portal kept refusing the jump (act/travel.REFUSED_SEC)
        set_aside(pilot, g, now, 'gate_no_route')
        return None
    return 'gate_trip'


def die(pilot, s, g, now):
    """A quest that wants the ship destroyed on a map: into the radiation zone in a corner of the map (no flight, no fight back)."""
    if g['maps'] and s['map'] not in g['maps']:
        return None
    pilot.act.move_to(-RADIATION_OUT, -RADIATION_OUT, now, outside=True)
    return 'quest_point'


def mine(pilot, s, g, now):
    """Lay mines: one where the ship is, then a little further for the next (mines do not stack)."""
    if g['maps'] and s['map'] not in g['maps']:
        return None
    act = pilot.act
    laid = act.lay_mine(now)
    if laid is None:                                # none in stock: bought like a resupply, within its budget and counted
        cost = ECON.affordable(pilot, QA.MINE, MINE_BUY)
        if cost is None or not act.buy(QA.MINE, MINE_BUY):
            pilot.note('Could not buy {0} (budget or money).', QA.MINE)
            skip(pilot, g, now)
            return None
        pilot.stats.add('spent_' + cost[0], cost[1])
        laid = act.lay_mine(now)
    if laid:
        pilot.quest_at = 0.0
    elif not act.flying(now):
        hx, hy = s['hero']
        act.move_to(hx + 400 if hx < s['bounds'][0] / 2 else hx - 400, hy, now)
    return 'quest_point'


def radiation(pilot, s, g, now):
    """A distance to fly in the radiation zone: along the map's edge, from one corner to the other (the flee threshold still applies)."""
    if g['maps'] and s['map'] not in g['maps']:
        return None
    act = pilot.act
    if not act.flying(now):
        hy, h = s['hero'][1], s['bounds'][1]
        act.move_to(-RADIATION_OUT, h - RADIATION_OUT if hy < h / 2 else RADIATION_OUT, now, outside=True)
    return 'quest_point'


def travel(pilot, s, g, now):
    """A distance to fly: in the radiation zone along the edge, cloaked (the cloak CPU; no shot, it would reveal the ship), else the
    patrol of the mode."""
    if g['radiation']:
        return radiation(pilot, s, g, now)
    if g['hidden'] and (not g['maps'] or s['map'] in g['maps']) and not pilot.act.p.d.get('cpu_hidden'):
        pilot.act.w.items.cloak(now)
    return None


def point(pilot, s, g, now):
    """A coordinate to reach: on its map, onto the point (the quest counts it within its radius, once a second) -> 'quest_point', or None
    off the map (the mode's travel takes the ship there)."""
    if s['map'] not in g['maps']:
        return None
    x, y, r = g['point']
    hx, hy = s['hero']
    if (hx - x) ** 2 + (hy - y) ** 2 > (r * 0.5) ** 2:
        pilot.act.move_to(x, y, now)
    return 'quest_point'


STEPS = {'point': point, 'ore': ore, 'gate': gate, 'act': action, 'asset': asset, 'egate': egate, 'die': die, 'mine': mine,
         'travel': travel}
