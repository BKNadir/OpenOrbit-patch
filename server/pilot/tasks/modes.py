"""Operating modes (pilot.json mode): what the bot is there for. One at a time; the shared features (safety, abilities and P.E.T., ammo
resupply, enemy pilots, after a death, stop conditions) run in every mode.
  hunt    hunts the chosen aliens on the Hunt maps (travel), collects boxes; ore between fights and selling if the ore block says so
  gate    a galaxy gate end to end (tasks/gates.py); off the gate map it does not hunt, it only fights back
  quest   the active quests lead the bot (tasks/quests.py): their aliens, maps, points, ore, the quest giver; it hunts only for them
  mining  harvests the chosen ores on the Mining maps and sells the cargo at the base; it does not hunt, it only fights back
  helper  (fork) stays with the weakest member of its group, repairs it and fights what it fights or what attacks it (tasks/helper.py)
The modes come in the order of the settings' list (fork, user request 2026-12-18: primary, secondary, tertiary). A mode with nothing left
to do (gate done / not built / out of lives, no quest to play, no group member to help) gives way to the next one of the list (Pilot.mode_end;
none left: the bot stops), and every RETRY_SEC the modes above the running one are tried again: the first one that can be played takes over
(climb). Inside any gate map the waves are fought."""
from . import economy as ECON, gates as GATES, helper as HELPER, quests as QUESTS, stop as STOP, travel as TRAVEL

NAMES = {'hunt': 'Hunt', 'gate': 'Galaxy gate', 'quest': 'Quests', 'mining': 'Mining', 'helper': 'Helper'}
RETRY_SEC = 60                 # a mode that ended is tried again after this long (the modes above the running one)
THEN_BLOCK = {'gate': 'gates', 'quest': 'quests'}         # the modes that can end, and where their 'then' is


def current(pilot):
    return pilot.run_mode or pilot.cfg['mode']


def allows(pilot, what):
    """What the running mode lets the bot do: hunt (new targets), boxes, harvest, sell, roam."""
    if pilot.act.in_gate():
        return what in ('hunt', 'boxes', 'roam')            # a gate / mode map: its waves
    m, c = current(pilot), pilot.cfg
    if m == 'hunt':
        return what in ('hunt', 'boxes', 'roam') or (what == 'harvest' and c['ore']['harvest']) or (what == 'sell' and sells(c))
    if m == 'quest':                                        # only a goal of aliens hunts; an ore goal harvests and, with the Ore card's sale
        g = pilot.quest_goal                                # ticked (ore.sell), sells the full cargo, cargo boxes too (a sale quest: its own)
        return (what in ('boxes', 'roam') or (what == 'hunt' and QUESTS.hunts(pilot))
                or (what == 'harvest' and bool(g) and g['kind'] == 'ore')
                or (what == 'sell' and (sells(c) or bool(g) and (g['kind'] == 'ore' or g['box'] == 'cargo') and c['ore']['sell'])))
    # fork 2026-12-18 (user report: the cargo stayed full in Quests mode): a full cargo is emptied by the Pickup tab's settings; with them
    # off, a quest's ore stays unsold without the Ore card's sale (earlier report: refined ore sold)
    if m == 'mining':
        return what in ('harvest', 'sell', 'roam')
    return False                                            # gate mode off the gate map, helper: their own errands


def order(pilot):
    return list(pilot.cfg.get('modes') or [pilot.cfg['mode']])


def feasible(pilot, mode, now):
    """Whether a mode above the running one may take over now: it did not end within RETRY_SEC, and (Helper) a member to help is there.
    Galaxy gate only when one of its gates can be built or played; Quests are tried again (they end at once by themselves when there is
    still nothing to play)."""
    if now - pilot.ended.get(mode, -1e9) < RETRY_SEC:
        return False
    if mode == 'helper':
        return HELPER.ward(pilot, now) is not None
    if mode == 'gate':                                      # a gate built, ready or buildable (free energy, or uridium within the budget):
        return pilot.act.in_gate() or any(GATES.can_build(pilot, k) for k in GATES.gate_list(pilot))   # else no try every minute
    return True


def next_mode(pilot, mode, now):
    """The mode after this one in the list that did not end within RETRY_SEC -> mode or None."""
    ms = order(pilot)
    rest = ms[ms.index(mode) + 1:] if mode in ms else ms
    return next((m for m in rest if now - pilot.ended.get(m, -1e9) >= RETRY_SEC), None)


def climb(pilot, now):
    """Every RETRY_SEC: a mode above the running one that can be played again takes over -> the mode taken, or None."""
    if now - pilot.climb_at < RETRY_SEC:
        return None
    pilot.climb_at = now
    ms, cur = order(pilot), current(pilot)
    for m in ms if pilot.waiting or cur not in ms else ms[:ms.index(cur)]:      # waiting: any mode of the list
        if feasible(pilot, m, now):
            return m
    return None                                            # gate mode off the gate map: only its trip


def sells(c):
    """A full cargo is emptied (fork: the Pickup tab's cargo block; the Ore card's sale of before counts too)."""
    return c['ore']['sell'] or c['cargo']['sell'] or c['cargo']['upgrade'] or c['cargo']['palladium']


def ore_settings(pilot):
    """The ore settings of the running mode: Mining's own block, else Hunt's (ore); a quest's ore goal harvests only its ore."""
    m, g = current(pilot), pilot.quest_goal
    if m == 'quest' and g and g['kind'] == 'ore':
        return dict(pilot.cfg['ore'], types=g['harvest'] or [g['ore']])
    return pilot.cfg['mining'] if m == 'mining' else pilot.cfg['ore']


def maps(pilot, now):
    """The running mode's maps (in order), without the ones avoided for a while (enemy pilots) unless nothing else is left."""
    m, c = current(pilot), pilot.cfg
    start = [pilot.start_map] if pilot.start_map else []
    if m == 'hunt':
        out = c['travel']['maps'] or start
    elif m == 'quest':
        out = pilot.quest_maps or []
    elif m == 'mining':
        out = c['mining']['maps'] or start
    elif m == 'helper':
        out = []                                            # tasks/helper.py flies to the member itself
    else:
        out = []
    ok = [x for x in out if pilot.unsafe.get(x, 0) <= now and pilot.act.can_enter(x)]
    return ok or [x for x in out if pilot.act.can_enter(x)]


def leave_empty_sec(pilot):
    m, g = current(pilot), pilot.quest_goal
    grind = m == 'quest' and g and g['kind'] == 'grind' and pilot.quest_maps       # a grind goal rotates the Hunt travel maps
    return pilot.cfg['travel']['leave_empty_sec'] if m == 'hunt' or grind else pilot.cfg['mining']['leave_empty_sec'] if m == 'mining' else 0


def goal(pilot, s, now):
    """The running mode's errand (it moves the ship) -> its label, or None."""
    if pilot.homing:
        return STOP.home(pilot, s, now)
    m = current(pilot)
    if m == 'gate':
        return GATES.goal(pilot, s, now)
    if pilot.act.in_gate():
        return None
    if allows(pilot, 'sell'):
        label = ECON.sell_goal(pilot, s, now)
        if label:
            return label
    if m == 'quest':
        label = QUESTS.goal(pilot, s, now)
        if label:
            return label
    return TRAVEL.goal(pilot, s, now)
