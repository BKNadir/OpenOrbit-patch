"""Auto Mode: travelling between maps, the death screen's repair, the base station.
Routes: the portals of the company maps and 4-X (bot/catalog's) plus the pirate maps (4-5 -> 5-1 -> 5-2 -> 5-3 -> 4-4, one way; 5-2 <-> 5-4
through the Silver Booty Key portal, World.pay_key) and the Blacklight maps (X-8 <-> BL-n). The key portal is taken only with a key in
storage or 25 Darksilver Coins to build one in the Assembly (recipe_blueprint-booty-key-silver). LoW and the Cubikon Graveyard (???) are not
destinations (a mode of their own / a random wormhole)."""
import functools
import heapq
import time

import map_links as H
import settings as SET
import world as W
from bot import catalog as K

JUMP_RETRY_SEC = 15.0         # a refused jump (level, key, PvP on 4-X) is not asked again at every step (the client shows why each time)
LOW = 200                     # LoW: entered from X-3, left only by finishing it (or a death): a destination, never a way through
ROUTE_MAPS = frozenset(K.MAPS) | {91, 92, 93, 94, 306, 307, 308, LOW}
KEY_FEE, KEY_ITEM, KEY_RECIPE, KEY_COIN, KEY_COINS = ('silver_key', 'resource_booty-key-silver', 'recipe_blueprint-booty-key-silver',
                                                      'resource_collectable_darksilver-coin', 25)
KEY_HOPS = 6                  # a key portal counts as this many jumps (the key is spent): taken when it is the only way
REFUSED_SEC = 120.0           # a portal still refusing the jump after this long (PvP on 4-X ...): 'no_route', the caller says so
NO_KEY_SEC = 600.0            # the Assembly could not build a key: the key portals are left out of the routes this long


@functools.lru_cache(maxsize=4096)
def _route(src, dst, company, level, keys, _free):
    """Cheapest portal route [src, ..., dst] over ROUTE_MAPS (Dijkstra; a key portal costs KEY_HOPS and only with keys) or None."""
    if src == dst:
        return (src,)
    best, prev, todo = {src: 0}, {src: None}, [(0, src)]
    while todo:
        d, m = heapq.heappop(todo)
        if m == dst:
            out = [m]
            while prev[out[-1]] is not None:
                out.append(prev[out[-1]])
            return tuple(out[::-1])
        if d > best.get(m, 1e9):
            continue
        for g in H.gates(m, company):
            n, fee = g['target'], g.get('fee')
            if (n not in ROUTE_MAPS or g.get('hidden') or g.get('gate') or g.get('event_gate') or (g.get('low') and n != dst)
                    or (fee and (fee != KEY_FEE or not keys)) or not K.can_enter(n, company, level)):
                continue
            nd = d + (KEY_HOPS if fee else 1)
            if nd < best.get(n, 1e9):
                best[n], prev[n] = nd, m
                heapq.heappush(todo, (nd, n))
    return None


JUMP_WAIT_SEC = 30            # fork: still shot at this long in the safe zone, the jump CPU is set aside ...
JUMP_SKIP_SEC = 180           # ... for this long (the portals)


class Travel:
    def company(self):
        return int(self.p.d['pilot'].get('factionId') or 1)

    def level(self):
        return int(self.p.d['pilot'].get('level', 1))

    def map_id(self):
        return int(self.w.map_id)

    def can_enter(self, map_id):
        return K.can_enter(int(map_id), self.company(), self.level())

    def keys(self):
        """Silver Booty Keys at hand: in storage, plus the ones 25 Darksilver Coins each would build (not while the Assembly refuses)."""
        p = self.p
        return p.resource(KEY_ITEM) + (p.resource(KEY_COIN) // KEY_COINS if time.time() >= self.no_key_until else 0)

    def route(self, dest):
        r = _route(self.map_id(), int(dest), self.company(), self.level(), self.keys() > 0, bool(SET.get('no_level_limit')))
        return list(r) if r is not None else None

    def hops(self, dest):
        r = self.route(dest)
        return len(r) - 1 if r else None

    def portal_to(self, next_map):
        """The portal of this map that leads to next_map (not a gate/mode portal, not a hidden one; the company's own first: on the
        pirate maps every company's portal works)."""
        c = self.company()
        out = [g for g in self.w.gates if g.get('target') == next_map and not g.get('gate') and not g.get('hidden')
               and not g.get('event_gate')]
        return min(out, key=lambda g: g.get('only_company') not in (None, c)) if out else None

    def key_ready(self, now):
        """Before a Silver Booty Key portal: a key in storage, else one built from 25 Darksilver Coins (Assembly) -> 'done' (a key at
        hand) | 'busy' (being built) | 'no' (the Assembly cannot build one)."""
        if self.p.resource(KEY_ITEM) > 0:
            return 'done'
        st = self.craft(KEY_RECIPE, 1, now)
        return 'done' if self.p.resource(KEY_ITEM) > 0 else 'busy' if st == 'busy' else 'no'

    def craft(self, recipe, amount, now):
        """An Assembly recipe (Assembly.build, then collect once its time is up) -> 'done' | 'busy' | 'no' (not buildable)."""
        a = getattr(self.session, 'assembly', None)
        if a is None:
            return 'no'
        b = a.st['production'].get(recipe)
        if b is None:
            msgs = a.build({'recipeLootId': recipe, 'amount': amount})
            if msgs:
                self.session.send(msgs, 'auto mode: assembly')
            return 'busy' if recipe in a.st['production'] else 'no'
        if now < b['end_time']:
            return 'busy'
        msgs = a.collect({'recipeLootId': recipe}, now)
        if msgs:
            self.session.send(msgs, 'auto mode: assembly')
        return 'done'

    def enter_portal(self, g, now):
        """Fly to portal g and jump once there -> 'moving' | 'jumping' | 'blocked' (refused, tried again) | 'refused' (still refused
        after REFUSED_SEC: the caller gives the way up, see travel_to)."""
        w = self.w
        self.portal_goal = (g.get('gateId'), now)             # the panel's map marks the portal the ship is heading for
        if w.near_gate == g['gateId']:
            if now - self.last_jump_try < JUMP_RETRY_SEC:
                return 'blocked'
            self.last_jump_try = now
            w.jump()
            if w.jumping:
                self.refused = None
                return 'jumping'
            if self.refused is None or self.refused[0] != g['gateId']:
                self.refused = (g['gateId'], now)
            elif now - self.refused[1] >= REFUSED_SEC:
                self.refused = None
                return 'refused'
            return 'blocked'
        self.move_to(g['x'], g['y'], now)
        return 'moving'

    def travel_to(self, dest, now):
        """One step toward map dest -> 'here' | 'moving' | 'jumping' | 'blocked' | 'no_route'."""
        dest = int(dest)
        if self.map_id() == dest:
            return 'here'
        r = self.route(dest)
        if not r or len(r) < 2:
            return 'no_route'
        self.route_goal = (r, now)                             # the maps on the way, for the panel
        j = self.cpu_jump(dest, r, now)
        if j:
            return j
        g = self.portal_to(r[1])
        if g is None:
            return 'no_route'
        if g.get('fee') == KEY_FEE and self.w.near_gate == g['gateId']:
            key = self.key_ready(now)
            if key == 'no':                                    # coins but no key from the Assembly: the routes leave the key portal out
                self.no_key_until = now + NO_KEY_SEC
                return 'no_route' if self.route(dest) is None else 'blocked'
            if key == 'busy':
                return 'blocked'                               # the key is being built (seconds)
        st = self.enter_portal(g, now)
        return 'no_route' if st == 'refused' else st

    jump_cfg = staticmethod(lambda: {'cpu_jump': False, 'cpu_jump_hops': 3})     # Pilot.attach binds its pilot.json 'travel'

    def cpu_jump(self, dest, route, now):
        """Fork (user request 2026-12-19): a trip of cpu_jump_hops portal jumps or more by the jump CPU: the AJP-01 to any map it may jump
        to (vouchers or uridium, its cooldown over), else the JP-01/02 when the destination is the company's base map. The ship first
        goes to a safe zone of this map (the company's station or a portal's), waits there still and out of combat, then the jump starts
        (AJP-01: 10 s countdown, moving cancels it: combat_items.Items.jump_tick) -> the travel state, or None (the portals)."""
        c = self.jump_cfg()
        w = self.w
        items = getattr(w, 'items', None)
        if not c.get('cpu_jump') or items is None or len(route) - 1 < c.get('cpu_jump_hops', 3):
            return None
        if items.jump:
            return 'jumping'                                   # the countdown: the ship stays where it is
        if now < self.__dict__.get('jump_skip_until', 0):
            return None                                        # gave up for now: the portals
        import combat_items as CIT
        import extras as EX
        p, here = w.p, int(self.map_id())
        plan = None
        ajp = 'equipment_extra_cpu_ajp-01'
        if (CIT.has_ajp(p) and now >= p.d.get('ajp_ready', 0) and CIT.jump_allowed(ajp, here) and CIT.jump_allowed(ajp, dest)
                and not CIT.ajp_locked(p, dest)):
            price = CIT.ajp_price(p, dest, here)
            if not price or p.d['pilot'].get('uridium', 0) >= price:
                plan = (int(dest), 'ajp')
        if plan is None:
            loot, home = CIT.jump_loot(p), int(CIT.home_map(p))
            if loot and int(dest) == home and here != home and CIT.jump_allowed(loot, here) and EX.uses(p, loot) > 0:
                plan = (home, loot)
        if plan is None:
            return None
        x, y = w.hero_pos(now)
        combat = now - w.last_combat < CIT.S['jump_cpu']['combat_sec']
        if not w.in_pvp_peace(x, y):
            spots = [(g['x'], g['y']) for g in w.peace_gates()]
            s = w.home_station()
            if s:
                spots.append((s['posX'], s['posY']))
            if spots:
                sx, sy = min(spots, key=lambda q: (q[0] - x) ** 2 + (q[1] - y) ** 2)
                self.move_to(sx, sy, now)
                return 'moving'                                # to a safe zone first
            if combat:
                return None    # fork (user report 2026-12-19): no safe zone here (another company's map, 4-x): never wait in the open
                               # under fire, the portals until it is quiet (it stopped in the middle of 2-5 and was shot)
        if self.flying(now):
            self.move_to(x, y, now)                            # stops where it is (inside the zone)
            return 'moving'
        if combat or now - items.born < CIT.S['jump_cpu'].get('cooldown_sec', 10):
            since = self.__dict__.setdefault('jump_wait_since', now)
            if now - since > JUMP_WAIT_SEC:                    # still shot at in the zone: the portals for a while
                self.jump_skip_until = now + JUMP_SKIP_SEC
                self.__dict__.pop('jump_wait_since', None)
                return None
            return 'blocked'
        self.__dict__.pop('jump_wait_since', None)
        if items.start_jump(plan[0], plan[1], now):
            self.route_goal = ([here, plan[0]], now)
            return 'jumping'
        return None

    def heading(self, now, fresh=2.0):
        """Where the ship is going between maps, for the panel: {'portal': gateId, 'route': [map names]} (orders of the last seconds)."""
        out = {}
        if self.portal_goal and now - self.portal_goal[1] <= fresh:
            out['portal'] = self.portal_goal[0]
        if self.route_goal and now - self.route_goal[1] <= fresh:
            out['route'] = [H.name(m) for m in self.route_goal[0]]
        return out

    def home_map(self):
        """The company's base map (X-1)."""
        return K.ev(self.company())

    def nearest_of(self, maps):
        """The map of the list with the shortest route (the current one if it is in the list)."""
        best = None
        for m in maps:
            n = 0 if int(m) == self.map_id() else self.hops(m)
            if n is not None and (best is None or n < best[0]):
                best = (n, int(m))
        return best[1] if best else None

    def go_to_station(self, now, maps=None):
        """Toward the company's own station (this map's if it has one, else the nearest of maps, default X-1) -> 'here' when at the
        station, else the travel state."""
        w = self.w
        s = w.home_station()
        if s:
            if w.at_station():
                return 'here'
            self.move_to(s['posX'], s['posY'], now)
            return 'moving'
        dest = self.nearest_of(maps or [self.home_map()])
        return self.travel_to(dest, now) if dest is not None else 'no_route'

    # ------------------------------------------------------------ death
    def revive(self):
        """The death screen's free repair at the base (World.kill_screen_repair; on a map without the company's station the server
        sends the ship to its home map) -> whether it was offered."""
        w = self.w
        if W.REPAIR_BASE not in w.repair_offers():
            return False
        w.kill_screen_repair({'selection': {'repairTypeValue': W.REPAIR_BASE}})
        return True

    def map_list(self):
        """The maps the player can enter (the panel's list)."""
        c, lv = self.company(), self.level()
        return [dict(id=m, name=H.name(m)) for m in K.MAPS if H.name(m) != str(m) and K.can_enter(m, c, lv)]
