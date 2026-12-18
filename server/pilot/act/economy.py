"""Auto Mode: ore (World.harvest / sell_ore, the cargo), ammo purchases (Shop.buy, silent like the auto-buy CPUs)."""
import combat_items as CIT
import map_links as H
import world as W
from bot import catalog as K

SELL_ORES = tuple(sorted(K.CARGO_ORE - {8}))     # ores that fill the cargo (not Xenomit); Palladium goes to the 5-2 trader as gate energy
RECIPES = {int(t): {int(k): v for k, v in r.items()} for t, r in W.ITEMS['lab']['recipes'].items()}     # laboratory: refined ore -> ores
LAB_PARTS = {'laser': 0, 'rocket': 1, 'speed': 2, 'shield': 3}            # Shop.upgrade's itemValue
LAB_ORDER = ('laser', 'rocket', 'shield', 'speed')
REFINE_ORDER = (6, 4, 5)       # Promerium first (it takes Prometid and Duranium, refined on the way), then from what is left
PALLADIUM_MAPS = set(H.PIRATE_MAPS)     # 5-1 and 5-3 have the Palladium fields (items.json ores.maps), 5-2 its trader


class Economy:
    def cargo_free(self):
        return self.p.cargo_free()

    def ore_counts(self):
        out = {}
        for t in SELL_ORES:
            n = self.p.ore_count(t)
            if n > 0:
                out[t] = n
        return out

    def harvest(self, h, now):
        """Fly onto ore h and harvest it once there (Base.arrived; World.harvest takes it within ores.harvest_distance) -> whether the
        harvest started."""
        w = self.w
        o = w.ores.get(h)
        if not o or o.get('busy'):
            return False
        if self.arrived(o['x'], o['y'], now, W.ITEMS['ores']['harvest_distance'] - 50):
            w.harvest({'itemHash': h})
            return bool(o.get('busy'))
        self.move_to(o['x'], o['y'], now)
        return False

    def refine(self, t):
        """The laboratory's refining (Shop.refine) of as much ore t as the cargo allows, its refined ingredients first -> the amount made."""
        shop, recipe = self.shop(), RECIPES.get(t)
        if shop is None or not recipe:
            return 0
        for k in recipe:
            if k in RECIPES:
                self.refine(k)
        n = min(self.p.ore_count(k) // v for k, v in recipe.items())
        if n <= 0:
            return 0
        msgs = shop.refine({'toProduce': {'oreType': {'typeValue': t}, 'count': n}})
        if msgs:
            self.session.send(msgs, 'auto mode: refining')
        return n

    def trade_palladium(self, now):
        """Palladium to the pirate trader of 5-2 (World.sell_ore -> trade_palladium: gate energy) -> 'here' once traded, else a travel
        state ('no_route' when 5-2 or its trader is out of reach)."""
        w = self.w
        if str(w.map_id) != W.PIRATE_MARKET:
            st = self.travel_to(int(W.PIRATE_MARKET), now)
            return 'no_route' if st == 'here' else st
        if not w.at_trade():
            spot = next(((x, y) for a, x, y, tip in w.assets if tip == 'ttip_ore_trade'), None)
            if spot is None:
                return 'no_route'
            self.move_to(spot[0], spot[1], now)
            return 'moving'
        w.sell_ore({'toSell': {'oreType': {'typeValue': W.PALLADIUM}, 'count': self.p.ore_count(W.PALLADIUM)}})
        return 'here'

    def palladium(self):
        return self.p.ore_count(W.PALLADIUM)

    def palladium_trip(self, map_id):
        """Palladium worth a trip to the 5-2 trader (at least one exchange of ores.palladium_energy) and the ship on a pirate map, where
        it is collected (fork, user request 2026-12-18: elsewhere it is not taken there)."""
        return int(map_id) in PALLADIUM_MAPS and self.palladium() >= W.ITEMS['ores']['palladium_energy']

    def lab_upgrade(self, parts):
        """Fork (user request 2026-12-18): the cargo goes into the equipment before it is sold. The laboratory refines what it can
        (REFINE_ORDER), then each chosen part (lasers, rockets, shield, speed) is loaded with the best ore it takes that the cargo holds;
        a part loaded with a better ore is not erased (only topped up with it). One ore shared by several parts is split between them.
        -> [(part, ore type, count)]"""
        if self.shop() is None:
            return []
        for t in REFINE_ORDER:
            self.refine(t)
        bonuses = {name: {int(k): v for k, v in W.ITEMS['lab']['bonuses'][str(i)].items()} for name, i in LAB_PARTS.items()}
        wanted = [p for p in LAB_ORDER if p in parts]
        out = []
        for k, name in enumerate(wanted):
            b = bonuses[name]
            have = [t for t in b if self.p.ore_count(t) > 0]
            if not have:
                continue
            best = max(have, key=lambda t: b[t])
            cur = (self.p.d.get('upgrades') or {}).get(str(LAB_PARTS[name]))
            if cur and cur[1] > 0 and cur[0] in b and b[cur[0]] > b[best]:
                if cur[0] not in have:
                    continue                        # a better ore is loaded and none of it in the cargo: kept as it is
                best = cur[0]
            later = [q for q in wanted[k + 1:] if best in bonuses[q]]
            n = self.p.ore_count(best) // (1 + len(later))
            if n > 0 and self.ore_upgrade(LAB_PARTS[name], best, n):
                out.append((name, best, n))
        return out

    def remote_sale(self):
        """A sale where the ship is: the P.E.T.'s trader gear ready or an HM-7 trade drone with sales left -> 'pet', 'hm7' or None."""
        w = self.w
        if w.pet_trade():
            return 'pet'
        return 'hm7' if w.hm7_ready() else None

    def buy_trade_drone(self):
        """Buy an HM-7 trade drone (shop, silent) -> whether it has sales now."""
        s = self.shop()
        pr = self.buy_price(CIT.HM7)
        if s is None or not pr or self.money(pr[0]) < pr[1] * 2:     # it keeps as much again (the shop refuses without the money anyway)
            return False
        msgs = s.buy(CIT.HM7, 1, quick=True)
        if msgs:
            self.w.send(msgs)
        return self.w.hm7_ready()

    def sell_maps(self):
        return list(K.sell_maps(self.company()))

    def sell_all(self, types=None):
        """At the station (or anywhere with the P.E.T.'s trader / an HM-7: remote_sale): every cargo ore (types: only those) -> the credits
        earned."""
        w = self.w
        if not w.at_trade() and not self.remote_sale():
            return 0
        before = self.p.d['pilot'].get('credits', 0)
        for t, n in self.ore_counts().items():
            if types is None or t in types:
                w.sell_ore({'toSell': {'oreType': {'typeValue': t}, 'count': n}})
        return self.p.d['pilot'].get('credits', 0) - before

    # ------------------------------------------------------------ shop
    def shop(self):
        return getattr(self.session, 'shop', None)

    def buy_price(self, loot):
        """-> ('credits' | 'uridium', unit price) or None."""
        s = self.shop()
        return s.buy_price(loot) if s is not None else None

    def money(self, currency):
        return self.p.d['pilot'].get(currency, 0)

    def buy(self, loot, n):
        """A silent purchase (no window) -> whether it went through."""
        s = self.shop()
        if s is None:
            return False
        before = self.ammo_count(loot)
        msgs = s.buy(loot, n, quick=True)
        if msgs:
            self.w.send(msgs)
        return self.ammo_count(loot) > before

    def economy_catalog(self):
        s = self.shop()
        ammo = [a for a in list(W.ITEMS['laser_ammo']) + list(W.ITEMS.get('rockets', {})) if s is not None and s.price(a)]
        return dict(ores=[dict(id=int(t), loot=l) for t, l in W.ITEMS['ores']['kinds'].items()], buy_ammo=ammo,
                    cargo_free=self.cargo_free())
