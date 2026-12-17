"""After the ship is destroyed: the free repair at the base (pilot.json recover), up to max_revives times in a session; the mode's errand
(its maps, or the galaxy gate's portal) brings the ship back. Otherwise the bot stops."""

REVIVE_DELAY = 5.0            # the death screen stays a moment (the player sees what happened)
DEATH_FLEE_STEP, DEATH_FLEE_MAX = 15, 70     # each death on a map raises its flee threshold this much, up to this
RETRY_SEC = 10.0


def dead(pilot, now):
    cfg = pilot.cfg['recover']
    if pilot.dead_at is None:
        pilot.dead_at, pilot.revive_at = now, 0.0
        pilot.stats.add('deaths')
        x, y = pilot.act.hero_pos(now)
        pilot.mark('death', x, y)
        pilot.note('Ship destroyed.')
        cautious(pilot, str(pilot.act.map_id()))           # before the repair moves the ship home
    if not cfg['revive'] or pilot.stats['revives'] >= cfg['max_revives']:
        return pilot.stop('dead')
    if now - pilot.dead_at < REVIVE_DELAY or now - pilot.revive_at < RETRY_SEC:
        return
    pilot.revive_at = now
    if pilot.act.revive():
        pilot.stats.add('revives')
        pilot.note('Repaired at the base ({0}/{1}).', pilot.stats['revives'], cfg['max_revives'])


def cautious(pilot, m):
    """Fork (user report 2026-12-17: on 1-8 the ship fled at 22-24 % HP, was destroyed seconds later, came back from 3-8 through BL-3 and
    BL-1 and died again, four map loads every death until the client ran out of memory): each death on a map raises that map's flee
    threshold by DEATH_FLEE_STEP (from the setting's own value, up to DEATH_FLEE_MAX) for the rest of the run."""
    base = pilot.cfg['flee_hp']
    if base <= 0:
        return                                  # fleeing switched off: left as the player set it
    new = min(DEATH_FLEE_MAX, max(base, pilot.death_flee.get(m, base)) + DEATH_FLEE_STEP)
    if new > pilot.death_flee.get(m, 0):
        pilot.death_flee[m] = new
        pilot.note('Destroyed on {0}: the ship now leaves the fight there at {1} % HP.', pilot.act.map_name(), new)
