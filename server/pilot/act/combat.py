"""Auto Mode: combat support. Rockets and the rocket launcher (World.rocket and combat_items' launcher, as the AROL-X / RL-LB1 CPUs fire
them), ship abilities (ship_ability.py, World.abilities), technologies (technology.py, World.tech), the config switch (Shop.switch_config,
as game.py's "S|CFG|n" handler does it) and the P.E.T. (pet.py, World.pet)."""
import time
import combat_items as CIT
import extras as EX
import pet as PETM
import ship_ability as SA
import technology as TECH

RETRY_SEC = 5.0               # an item that refused (useless now, conditions not met) is not tried again at every step
GEARS = {PETM.PASSIVE: 'Passive', PETM.GUARD: 'Guard', PETM.AUTO_LOOT: 'Auto-looter', PETM.AUTO_RESOURCE: 'Auto-resource collector',
         PETM.ENEMY_LOCATOR: 'Enemy locator', PETM.RESOURCE_LOCATOR: 'Resource locator', PETM.REPAIR_PET: 'P.E.T. repairer',
         PETM.KAMIKAZE: 'Kamikaze', PETM.COMBO_REPAIR: 'Combo ship repair', PETM.COMBO_GUARD: 'Combo guard'}


class Combat:
    # ------------------------------------------------------------ rockets
    def rocket(self):
        return self.p.d['selected'].get('rocket')

    def set_rocket(self, loot):
        """Select a rocket type (like a click on its slot) when it is in stock."""
        if loot and self.rocket() != loot and self.p.ammo(loot) > 0:
            self.w.menu_action({'menuItemId': loot, 'actionType': 0})

    def rocket_reach(self, now):
        """The selected rocket's range when it can be fired now (its cooldown over, in stock or another stock to switch to), else 0."""
        w, r = self.w, self.rocket()
        if not r or w.hero_dead or w.jumping:
            return 0
        if self.p.ammo(r) <= 0 and (CIT.special(r) or not w.other_ammo('rocket', r, 1)):
            return 0                                        # empty with nothing to switch to; otherwise World.rocket switches (autoChangeAmmo)
        if not (w.items.ready(CIT.item_cooldown(r)[0], now) if CIT.special(r) else now >= w.rocket_ready):
            return 0
        return CIT.rocket_range(r)

    def rocket_range_now(self):
        """The selected rocket's range even while it reloads (to fly into range of a summoning target), 0 when there is no rocket
        that could fire at all (none selected, none in stock)."""
        r = self.rocket()
        if not r or self.w.hero_dead or self.w.jumping:
            return 0
        if self.p.ammo(r) <= 0 and (CIT.special(r) or not self.w.other_ammo('rocket', r, 1)):
            return 0
        return CIT.rocket_range(r)

    def provoke_rocket(self):
        """An ordinary rocket in hand to make a summoning alien bring its helpers out (the selected one when it is ordinary and in
        stock, else the strongest ordinary rocket in hand), or None."""
        r = self.rocket()
        if r and not CIT.special(r) and self.p.ammo(r) > 0:
            return r
        return self.w.other_ammo('rocket', '', 1)

    def fire_rocket(self, uid, dist, now):
        """The selected rocket at the target once it is ready and in rocket range (World.rocket checks the rest) -> whether it went."""
        reach = self.rocket_reach(now)
        if not reach or dist > reach:
            return False
        self.w.rocket({'targetId': uid})
        return True

    def fire_launcher(self, uid, dist, now):
        """The rocket launcher (RL-LB1 / HST) once it is fully loaded and within its range (CombatItems.launcher_fire's) -> whether it fired."""
        p, w = self.p, self.w
        cap = CIT.capacity(p)
        n = w.npcs.get(uid)
        if not cap or n is None or dist > CIT.S['launcher']['range'] or CIT.loaded(p)[1] < cap or now < getattr(w.items, 'launcher_cd', 0):
            return False
        w.items.launcher_fire(now, n)
        return True

    def smart_bomb_radius(self):
        """The Smart Bomb's blast radius around the ship (CombatItems' blast, widened by the Explosives bonus)."""
        return CIT.S['smart_bomb']['radius'] * max(0.0, 1 + self.p.mods().get('mine_radius', 0))

    def smart_bomb_ready(self, now):
        """The Smart Bomb (SMB-01) could be dropped now: fitted, off its cooldown, with its 10 mines and 100 Xenomit, not on the start
        map or in a galaxy gate (CombatItems.smart_bomb's own rules)."""
        w, c = self.w, CIT.S['smart_bomb']
        return (EX.has(self.p, 'smart_bomb') and not w.hero_dead and not w.jumping and not w.items.start_map()
                and not CIT.gate_map(w.map_id) and w.items.ready(c['cooldown_group'], now) and CIT.mine_uses(self.p, c) >= 1)

    def smart_bomb(self, now):
        """Drop the Smart Bomb on the ship (every alien in its radius takes the blast) -> whether it exploded."""
        if not self.smart_bomb_ready(now):
            return False
        self.w.items.smart_bomb(now)
        return not self.w.items.ready(CIT.S['smart_bomb']['cooldown_group'], now)

    # ------------------------------------------------------------ abilities and technologies
    def owned_abilities(self):
        return [i for i in SA.ship_items(self.p) if i in SA.ABILITIES]

    def owned_techs(self):
        return [i for i in TECH.ITEMS if TECH.count(self.p, i) > 0]

    def item_ready(self, item, now):
        """Owned, not running (a toggle that is on counts as running) and its cooldown over."""
        p = self.p
        if item.startswith('ability_'):
            if item not in SA.ship_items(p) or SA.is_active(p, item, now):
                return False
            return SA.timer_fields(p, item, now)['activatable']
        if item.startswith('tech_'):
            return TECH.count(p, item) > 0 and TECH.timer_fields(p, item, now)['activatable']
        return False

    def use_item(self, item, now):
        """Fire an ability / technology -> whether it started."""
        if now - self.tried.get(item, 0) < RETRY_SEC or not self.item_ready(item, now):
            return False
        w = self.w
        ok = w.abilities.activate(item) if item.startswith('ability_') else w.tech.activate(item, now)
        if not ok:
            self.tried[item] = now
        return bool(ok)

    # ------------------------------------------------------------ configs
    def active_config(self):
        return int(self.p.ship().get('active_config', 1))

    def saved_shield(self, cid):
        """The shield the other config kept when the ship left it (each config keeps its own; never used: 0)."""
        return int((self.p.ship().get('shield_generators') or {}).get(str(cid), 0))

    def switch_config(self, n):
        """Like the client's config button (game.py "S|CFG|n"): the shop switches, the flight under way takes the new speed."""
        shop, w = self.shop(), self.w
        if shop is None:
            return False
        before = self.p.d['ship'].get('speed')
        msgs = shop.switch_config(n)
        if not msgs or self.active_config() != int(n):
            return False
        moves = w.respeed_flight(before)
        if moves and w.shared:
            w.shared.mirror(w, moves)
        self.session.send(msgs + moves, 'auto mode: config switch')
        return True

    # ------------------------------------------------------------ P.E.T.
    def pet(self):
        pet = self.w.pet
        return pet if pet is not None and pet.owned else None

    def pet_gears(self):
        pet = self.pet()
        return [g for g, lv, usable in pet.gear_list() if usable] if pet else []

    PET_COLLECTOR = PETM.AUTO_LOOT

    def pet_can_collect(self):
        """The P.E.T. has the automatic box collector gear (fork)."""
        return self.PET_COLLECTOR in self.pet_gears()

    def pet_collect_opts(self, speed, cargo, until):
        """Auto Mode's collector settings on the P.E.T. (pet.collect_step), valid until `until` (they lapse when the bot stops)."""
        pet = self.pet()
        if pet is not None:
            pet.pilot_collect = (speed, cargo, until)

    def pet_state(self):
        pet = self.pet()
        if pet is None:
            return None
        return dict(active=bool(pet.active), destroyed=bool(pet.d.get('destroyed')), gear=pet.d.get('gear'), fuel=pet.d.get('fuel', 0),
                    relaunch=bool(getattr(pet, 'relaunch', False)), repair_cost=pet.repair_cost(),
                    hp_pct=100.0 * pet.d.get('hp', 0) / max(1, pet.hp_max()), linked=bool(getattr(pet, 'link_end', 0)),
                    link_ready=time.time() >= getattr(pet, 'ready', {}).get(PETM.HP_LINK, 0))

    HP_LINK, COMBO_REPAIR, REPAIR_PET = PETM.HP_LINK, PETM.COMBO_REPAIR, PETM.REPAIR_PET

    def pet_launch(self, gear):
        pet = self.pet()
        if pet is None or gear not in self.pet_gears():
            return False
        pet.launch_into(gear)
        return bool(pet.active)

    def pet_gear(self, gear):
        pet = self.pet()
        if pet is None or not pet.active or gear not in self.pet_gears() or pet.d.get('gear') == gear:
            return False
        pet.select(gear)
        return pet.d.get('gear') == gear

    def pet_repair(self):
        pet = self.pet()
        if pet is None or not pet.d.get('destroyed'):
            return 0
        cost = pet.repair_cost()
        if cost > self.p.d['pilot'].get('uridium', 0):
            return None                                     # pet.repair would only send "not enough uridium" again every PET_FAIL_SEC
        pet.repair()
        return cost if not pet.d.get('destroyed') else None

    def combat_catalog(self):
        pet = self.pet()
        return dict(abilities=self.owned_abilities(), techs=self.owned_techs(),
                    pet_gears=[dict(id=g, name=GEARS.get(g, str(g))) for g in self.pet_gears()] if pet else [],
                    has_pet=pet is not None, configs=sorted(int(c) for c in self.p.ship().get('configs', {})))
