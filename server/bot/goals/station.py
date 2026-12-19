"""Clan Battle Station crew (fork, user request 2026-12-19): a bot clan's station is no longer fitted from afar. The leader
(clan_stations.crew) sends online members to the asteroid; they fly there, line up side by side beside it (crew_spot) and the race
fits a module only while at least one of them is there, one module per install time per member present (up to CREW_MAX). Members of
another company met there are fought (manager.pvp_tick between abstract crews, ship.pvp_target for the ships on the player's map),
and a contested asteroid gets a bigger crew to cover the builders."""
import math

from ..brain import Goal, target
from .. import abstract_sim as S

SPACING = 150                   # between two members of a crew, side by side
STAND_OFF = 450                 # from the asteroid's centre (its footprint is 600 across)
HOLD = 120                      # closer than this to its spot it holds there


def crew_spot(aid, seat, row=0):
    """Where a crew member waits: a row beside the asteroid, every clan racing for it in its own row (row 0 below, 1 above, 2 farther
    below ...: the clans face each other)."""
    import cbs as CB                     # here: the goals load with the bot package, cbs imports the game's modules
    import map_links as H
    ax, ay = CB.position(int(aid))
    w, h = H.map_size(CB.ASTEROIDS[int(aid)]['map'])
    row = int(row or 0)
    side, far = (1 if row % 2 == 0 else -1), STAND_OFF + (row // 2) * SPACING * 2
    off = ((seat + 1) // 2) * SPACING * (1 if seat % 2 else -1)
    return int(min(max(ax + off, 400), w - 400)), int(min(max(ay + side * far, 400), h - 400))


def on_site(bot, now):
    """The bot is at its clan's station target: on the asteroid's map, not on its way, alive."""
    t = bot.target
    return (t is not None and t.name == 'station' and bool(bot.plan.get('asteroid')) and bot.game_map == int(bot.plan.get('map', -1))
            and not bot.en_route and bot.dead_until <= now)


@target
class StationCrew(Goal):
    name = 'station'
    permission = 'clan_cbs'
    min_sec = 300

    def eligible(self, bot, b):
        n = bot.k.get('intent') or {}
        return n.get('target') == self.name and bool((n.get('plan') or {}).get('asteroid'))

    def points(self, bot, b):
        return 0.4 + 0.4 * bot.o('helpfulness')

    def start(self, bot, b):
        bot.plan.update((bot.k.get('intent') or {}).get('plan') or {})
        if not S.go(bot, bot.plan['map'], b.y, b.now):
            bot.plan['finished'] = True

    def abstract(self, bot, dt, y):
        if S.journey(bot, y):
            return
        if bot.game_map == int(bot.plan.get('map', -1)):
            bot.k['x'], bot.k['y'] = crew_spot(bot.plan['asteroid'], bot.plan.get('seat', 0), bot.plan.get('row', 0))   # a ship appears there

    def concrete(self, bot, g, w, now):
        """On the asteroid's map: to its spot in the row and holds there; an enemy in sight is fought (the body's PvP), attackers too."""
        if int(w.map_id) != int(bot.plan.get('map', -1)) or bot.en_route:
            return False
        if g.target is not None or any(now - t < 6 for t in g.attacker.values()):
            return False
        from .. import ship as G
        t = G.pvp_target(w, g, now)
        if t is not None:
            g.target = t
            return False
        x, y = crew_spot(bot.plan['asteroid'], bot.plan.get('seat', 0), bot.plan.get('row', 0))
        nx, ny = g.mover.pos(now)
        if math.hypot(nx - x, ny - y) > HOLD:
            G._go_to(w, g, x, y, now)
        return True

    def finished(self, bot, b):
        if bot.plan.get('finished'):
            return True
        n = bot.k.get('intent') or {}
        if n.get('target') != self.name and b.now - bot.goal_start > self.min_sec:
            return True                                   # the call ran out (clan_stations calls again while it needs the crew)
        from .. import clan_stations as KS
        h, asteroids = KS._registry()
        a = (asteroids or {}).get(str(bot.plan.get('asteroid'))) or {}
        return a.get('state', 'vacant') != 'vacant'        # built (by us or not) or taken: the crew's job is over
