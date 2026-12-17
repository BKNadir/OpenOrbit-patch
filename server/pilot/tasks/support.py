"""Combat support, alongside whatever the bot is doing:
  - item rules (pilot.json support.rules): an ability or technology fired when its condition holds (HP / shield below a share, while
    fighting, against a big alien, or as soon as it is ready);
  - config switch (config_switch): when the shield runs low, the other config if the shield it kept is fuller;
  - P.E.T. (pet): launched with the chosen gear, another gear below a share of HP, repaired when destroyed (within a uridium limit);
  - Smart Bomb (smart_bomb): the SMB-01 dropped on the ship when the aliens attacking it crowd into its blast radius (it works in
    every mode and during the quests' steps, which do not stop for an attacker)."""
from .. import brain as B

CHECK_SEC = 0.5
CONFIG_SEC = 15.0             # at most one config switch every 15 s (the game's own wait is 5 s)
REPAIR_FULL = 95             # fork: the P.E.T.'s repair gear stays on until its HP is back to this %
PET_SEC = 2.0
PET_FAIL_SEC = 10.0


def run(pilot, s, now):
    if now - pilot.support_at < CHECK_SEC:
        return
    pilot.support_at = now
    rules(pilot, s, now)
    config(pilot, s, now)
    pet(pilot, s, now)
    bomb(pilot, s, now)


def bomb(pilot, s, now):
    """Smart Bomb: the aliens attacking the ship crowd into its blast radius -> drop it (10 mines and 100 Xenomit, 60 s cooldown).
    A forbidden alien in the radius holds it: the blast would destroy it, and an active quest fails on that."""
    c, act = pilot.cfg['smart_bomb'], pilot.act
    if not c['enabled'] or not act.smart_bomb_ready(now):
        return
    hx, hy = s['hero']
    r = act.smart_bomb_radius()
    near = [n for n in s['npcs'] if B.dist(hx, hy, n['x'], n['y']) <= r]
    if any(n.get('forbidden') for n in near):
        return
    count = sum(1 for n in near if n['ok'] and n['engaged'])
    if count >= c['count'] and act.smart_bomb(now):
        pilot.note('Smart Bomb: {0} aliens around.', count)


def shield_pct(s):
    return 100.0 * s['shield'] / s['shield_max'] if s['shield_max'] else 100.0


def holds(rule, pilot, s):
    w, v = rule['when'], rule['value']
    fighting = pilot.target is not None
    if w == 'hp':
        return B.hp_pct(s) < v
    if w == 'shield':
        return shield_pct(s) < v
    if w == 'fight':
        return fighting
    if w == 'big':
        t = pilot.view.get('target')
        return fighting and bool(t) and t['hp_max'] >= v
    return w == 'always'


def rules(pilot, s, now):
    for r in pilot.cfg['support']['rules']:
        if holds(r, pilot, s) and pilot.act.use_item(r['item'], now):
            pilot.note('Used {0}.', r['item'])


def config(pilot, s, now):
    c, act = pilot.cfg['config_switch'], pilot.act
    if not c['enabled'] or now - pilot.config_at < CONFIG_SEC or shield_pct(s) >= c['shield_pct']:
        return
    other = 2 if act.active_config() == 1 else 1
    if act.saved_shield(other) <= s['shield'] * 1.2 + 1000:
        return
    pilot.config_at = now
    if act.switch_config(other):
        pilot.note('Shield low: switched to config {0}.', other)


def low_hp_gear(act, c, st, ship_pct):
    """The gear the moment asks for (fork, user request 2026-12-17), or None for the usual one:
    the ship low (low_hp_pct): HP Link when it is ready (the P.E.T. takes the ship's damage; hp_link), else Combo Ship Repair, else the
    panel's low_hp_gear; the ship under ship_repair_pct: Combo Ship Repair until REPAIR_FULL %; the P.E.T. itself low (repair_pct): its G-REP repair gear until it is back to REPAIR_FULL % (G-REP does not
    work in a fight: game rule, forum 127074, so it is chosen once the ship is safe)."""
    gears = act.pet_gears()
    if ship_pct < c['low_hp_pct']:
        if c.get('hp_link', True) and act.HP_LINK in gears and (st['linked'] or st['link_ready']):
            return act.HP_LINK
        if c.get('hp_link', True) and act.COMBO_REPAIR in gears:
            return act.COMBO_REPAIR
        if c['low_hp_gear'] in gears:
            return c['low_hp_gear']
    sr = c.get('ship_repair_pct', 0)
    if sr and act.COMBO_REPAIR in gears and (ship_pct < sr or (st['gear'] == act.COMBO_REPAIR and ship_pct < max(sr, REPAIR_FULL))):
        return act.COMBO_REPAIR                 # the P.E.T. repairs the ship (Combo Ship Repair) until it is back to REPAIR_FULL %
    pct = c.get('repair_pct', 0)
    if pct and act.REPAIR_PET in gears and (st['hp_pct'] < pct or (st['gear'] == act.REPAIR_PET and st['hp_pct'] < REPAIR_FULL)):
        return act.REPAIR_PET
    return None


def pet(pilot, s, now):
    c, act = pilot.cfg['pet'], pilot.act
    if not c['enabled'] or now < pilot.pet_at:
        return
    pilot.pet_at = now + PET_SEC
    st = act.pet_state()
    if st is None:
        return
    if st['destroyed']:
        if c['repair'] and st['repair_cost'] <= c['repair_max']:
            cost = act.pet_repair()
            if cost is None:
                pilot.pet_at = now + PET_FAIL_SEC
            else:
                pilot.stats.add('spent_uridium', cost)
                pilot.note('P.E.T. repaired ({0} U).', cost)
        return
    gear = c['gear']
    if c['collect'] and act.pet_can_collect():
        gear = act.PET_COLLECTOR
        act.pet_collect_opts(c['collect_speed'], c['collect_cargo'], now + PET_SEC * 3)
    if not st['active']:
        if st['relaunch'] or st['fuel'] <= 0:
            return
        if act.pet_launch(gear):
            pilot.note('P.E.T. launched.')
        else:
            pilot.pet_at = now + PET_FAIL_SEC
        return
    want = low_hp_gear(act, c, st, B.hp_pct(s)) or gear
    if st['linked'] and want != act.HP_LINK:
        return                                  # HP Link runs its 20 s (another gear would end it early)
    if st['gear'] != want and not act.pet_gear(want):
        pilot.pet_at = now + PET_FAIL_SEC
