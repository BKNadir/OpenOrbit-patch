"""Helper mode (fork, user request 2026-12-18): the bot helps a member of its group. The server runs every session's Auto Mode, so it
knows the members' state (act/allies.py).

  - The member helped: the one named in helper.member, else the weakest of the group (lowest level, then lowest HP); it stays the same
    while it is in the group. On another map the bot flies there; on the map it stays within follow_dist of it.
  - Repairs: at heal_pct % HP or less, within reach (ship_ability.GROUP_RANGE), the repair abilities that also heal group members are fired
    (Aegis HP / shield repair, repair pod, Solace's Nano-Cluster).
  - Targets, in this order:
      pilots firing at the member: the nearest one each time (several: the bot stays by the member and fires at the nearest), a defence
        that keeps the ship between the attackers and the member;
      the member's own target: if the member destroys it alone within quick_sec (its HP + shield / the member's damage per second) the
        bot takes the aliens attacking the member instead (and the target itself when there are none); a longer fight: the bot fires at
        the same target, then at whatever attacks the member;
      aliens attacking the member, the nearest first; then aliens attacking the ship.
  - Movement: within laser range of the target without leaving follow_dist of the member; with nothing to fire at it follows the member.
The mode ends (Pilot.mode_end: the next mode of the list) when the group has nobody to help."""
import math

from .. import brain as B

HEAL = ('ability_aegis_hp-repair', 'ability_aegis_shield-repair', 'ability_aegis_repair-pod', 'ability_solace',
        'ability_solace-plus_nano-cluster-repairer-plus')
HEAL_REACH = 1000              # ship_ability.GROUP_RANGE: the group repairs reach this far
LOG_SEC = 30


def hp_pct(a):
    return 100.0 * a['hp'] / max(1, a['hp_max'])


def ward(pilot, now):
    """The member to help -> ally dict (act/allies.py) or None."""
    allies = [a for a in pilot.act.allies(now) if a['hp'] > 0 or not a['here']]
    if not allies:
        pilot.ward_id = None
        return None
    name = (pilot.cfg['helper']['member'] or '').strip().lower()
    if name:
        a = next((a for a in allies if a['name'].lower() == name), None)
        if a is not None:
            pilot.ward_id = a['uid']
            return a
    keep = next((a for a in allies if a['uid'] == pilot.ward_id), None)
    if keep is not None:
        return keep
    a = min(allies, key=lambda a: (a['level'], hp_pct(a)))
    pilot.ward_id = a['uid']
    pilot.note('Helping {0}.', a['name'])
    return a


def heal(pilot, a, s, now):
    """The member is hurt and within reach: a repair ability that heals group members -> the one fired, or None."""
    if hp_pct(a) > pilot.cfg['helper']['heal_pct'] or B.dist(*s['hero'], a['x'], a['y']) > HEAL_REACH:
        return None
    for item in HEAL:
        if pilot.act.use_item(item, now):
            pilot.note('Repairing {0} ({1} % HP).', a['name'], int(hp_pct(a)))
            return item
    return None


def pick(pilot, a, s, now):
    """What to fire at -> (kind, it) with kind 'pilot' (a dict: id, x, y) or 'alien' (a snapshot npc), or (None, None)."""
    hx, hy = s['hero']
    aliens, pilots = pilot.act.ally_attackers(a, now)
    if pilots:                                          # several: the nearest one each time
        return 'pilot', min(pilots, key=lambda p: B.dist(hx, hy, p['x'], p['y']))
    # the ally's own aliens too (its tag, a bot of the group / clan it fights: act/base.ally_attackable): helping is firing at them
    npcs = {n['id']: n for n in s['npcs'] if (n['ok'] or n.get('ally_ok')) and not n.get('forbidden')}
    attackers = [npcs[i] for i in aliens if i in npcs]
    t = npcs.get(a['target']) if a['firing'] else None
    near = lambda lst: min(lst, key=lambda n: B.dist(hx, hy, n['x'], n['y'])) if lst else None
    if t is not None:
        ttk = (t['hp'] + t.get('shield', 0)) / max(1.0, a['dps'])
        others = [n for n in attackers if n['id'] != t['id']]
        if ttk <= pilot.cfg['helper']['quick_sec'] and others:
            return 'alien', near(others)                # the member deals with it alone: its attackers instead
        return 'alien', t                               # a long fight: the same target (its attackers come after it)
    if attackers:
        return 'alien', near(attackers)
    mine = [n for n in npcs.values() if n['engaged']]
    if mine:
        return 'alien', near(mine)
    return None, None


def place(s, a, it, follow):
    """Where to fly: within laser range of the target (0.8 R from it, on the ship's side) but at most follow from the member; nothing to
    fire at: next to the member -> (x, y) or None (already well placed)."""
    hx, hy = s['hero']
    ax, ay = a['x'], a['y']
    if it is None:
        d = B.dist(hx, hy, ax, ay)
        if d <= follow * 0.6:
            return None
        k = (follow * 0.4) / max(1.0, d)
        return ax + (hx - ax) * k, ay + (hy - ay) * k
    tx, ty = it['x'], it['y']
    d = B.dist(hx, hy, tx, ty)
    r = s['R'] * 0.8
    if d > r:
        k = r / max(1.0, d)
        px, py = tx + (hx - tx) * k, ty + (hy - ty) * k
    else:
        px, py = hx, hy
    da = B.dist(px, py, ax, ay)
    if da > follow:                                     # pulled back toward the member
        k = follow / da
        px, py = ax + (px - ax) * k, ay + (py - ay) * k
    if B.dist(px, py, hx, hy) < 60:
        return None
    return px, py


def run(pilot, s, cfg, now):
    """One step of the Helper mode -> False when there is nobody to help (the mode ends)."""
    act = pilot.act
    a = ward(pilot, now)
    if a is None:
        return False
    if not a['here']:                                   # on another map: fly there
        pilot.drop_target(only_ours=True)
        if a['map'] != s['map']:
            st = act.travel_to(a['map'], now)
            if st == 'no_route':
                pilot.ended['helper'] = now
                return False
            if now - pilot.travel_logged >= LOG_SEC:
                pilot.travel_logged = now
                pilot.note('Flying to {0} to help {1}.', act.map_name(a['map']), a['name'])
            pilot.mode = pilot.errand = 'travel'
            return True
        pilot.mode = 'idle'                             # the same map but not the same space (no shared map): nothing to do with it
        return True
    pilot.errand = ''
    heal(pilot, a, s, now)
    kind, it = pick(pilot, a, s, now)
    follow = cfg['helper']['follow_dist']
    if it is None:
        pilot.drop_target(only_ours=True)
        pilot.mode = 'follow'
        p = place(s, a, None, follow)
        if p:
            act.move_to(p[0], p[1], now)
        pilot.view['ward'] = dict(name=a['name'], hp=int(hp_pct(a)))
        return True
    pilot.mode, pilot.target, pilot.shot = 'fight', it['id'], it['id']
    act.attack(it['id'])
    d = B.dist(*s['hero'], it['x'], it['y'])
    if cfg['rockets']:
        act.fire_rocket(it['id'], d, now)
    if cfg['launcher']:
        act.fire_launcher(it['id'], d, now)
    p = place(s, a, it, follow)
    if p:
        act.move_to(p[0], p[1], now)
    pilot.view['ward'] = dict(name=a['name'], hp=int(hp_pct(a)))
    if kind == 'alien':
        pilot.view['target'] = dict(id=it['id'], tip=it['tip'], name=it['name'], hp=it['hp'], hp_max=it['hp_max'], shield=it.get('shield', 0),
                                    shield_max=it.get('shield_max', 0), dist=int(d), range=int(s['R']), reach=int(B.rng(it)),
                                    keep=[0, int(s['R'] * 0.8)], attackers=sum(1 for n in s['npcs'] if n['engaged']))
    return True


def dist(ax, ay, bx, by):
    return math.hypot(ax - bx, ay - by)
