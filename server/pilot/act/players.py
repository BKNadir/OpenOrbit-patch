"""Auto Mode: other pilots on the hero's map that could attack it: players on a shared map (friend server, shared_maps.py) and the player
bots (server/bot, World.npcs entries with n.bot). Read only: nothing is sent (player_combat.attack_error has a side effect, the friendly
fire warning, so the same rules are read here without it)."""
import re
import time
import clan as KL
import world as W
import bot.manager as MGR
import bot.ship as BG
from bot import society as SOC

DAILY_KILLS = 11              # the same pilot destroyed more than this today gives nothing and counts for no quest (player_combat.on_kill)
PVP_IDLE_SEC = 120.0          # fork: on a PvP map with no enemy pilot the hero may attack for this long, the map is left ...
PVP_SKIP_SEC = 900.0          # ... and not chosen again for this long (user report 2026-12-19: stuck in 5-3 by two pilots it could not attack)


class Players:
    def hostiles(self, now):
        """-> [{id, name, x, y, attacking (firing at the hero), kind}]."""
        w = self.w
        out = []
        sh = getattr(w, 'shared', None)
        if sh is not None:
            for o in list(sh.members):
                if o is w or not o.running or o.hero_dead or o.jumping or getattr(o, 'reload_pending', False) or o.hidden(now):
                    continue
                if not self.player_hostile(o):
                    continue
                x, y = o.hero_pos(now)
                out.append(dict(id=o.hid, name=o.p.d['pilot'].get('userName', ''), x=x, y=y, kind='player',
                                attacking=bool(o.attacking and o.target == w.hid)))
        for n in list(w.npcs.values()):
            b = n.bot
            if b is None or not n.alive or getattr(n, 'hidden', False) or not self.bot_hostile(n):
                continue
            x, y = n.mover.pos(now)
            out.append(dict(id=n.id, name=getattr(b, 'name', ''), x=x, y=y, kind='bot',
                            attacking=getattr(n, 'target', None) == w.hid and bool(getattr(n, 'fire', False))))
        return out

    # ------------------------------------------------------------ PvP quests (player bots of another company)
    @staticmethod
    def pvp_on():
        """The player bots are running (OO_BOT): without them single player has no pilot to fight."""
        return MGR.ACTIVE is not None

    def pvp_maps(self, companies=()):
        """The maps where enemy-company bots are online now (most first) -> [map]; companies: only those (str ids)."""
        y, me = MGR.ACTIVE, int(self.p.d['pilot'].get('factionId') or 1)
        if y is None:
            return []
        now = time.time()
        skip = getattr(self, 'pvp_skip', {})
        count = {m: sum(1 for b in s if b.company != me and b.dead_until <= y.now and (not companies or str(b.company) in companies)
                        and self.pvp_candidate(b))
                 for m, s in list(y.on_map.items()) if skip.get(m, 0) <= now}
        return [m for m, n in sorted(count.items(), key=lambda x: -x[1]) if n]

    def pvp_candidate(self, b):
        """Fork: a bot the hero could ever attack today, wherever it is: not a clan mate, not an ally or a non-aggression clan, not over
        the daily kill limit (bot/ship.attack_error, pvp_targets; the safe zones depend on where it is, PVP_IDLE_SEC takes care of them)."""
        try:
            prof = SOC.profile(b)
            clan = int(self.p.d['pilot'].get('clanId') or 0)
            if clan and clan == int(prof.d['pilot'].get('clanId') or 0):
                return False
            if BG.relation(self.w, b) in (1, 2):
                return False
            daily = (self.p.d.get('pvp_daily') or {}).get('victim', {})
            return daily.get(str(prof.user_id), 0) < DAILY_KILLS
        except Exception:
            return True

    def pvp_idle(self, now, out):
        """Fork: no enemy pilot the hero may attack on this map for PVP_IDLE_SEC (in a safe zone, over the daily limit, an ally ...):
        the map is set aside for PVP_SKIP_SEC (pvp_maps), with the reason in the log."""
        m = self.w.map_id
        idle = self.__dict__.setdefault('pvp_idle_at', {})
        if any(t['ok'] for t in out):
            idle.pop(m, None)
            return
        start = idle.setdefault(m, now)
        if now - start < PVP_IDLE_SEC:
            return
        idle.pop(m, None)
        self.__dict__.setdefault('pvp_skip', {})[m] = now + PVP_SKIP_SEC
        why = {}
        for n in list(self.w.npcs.values()):
            if n.bot is not None and n.alive and n.bot.company != int(self.p.d['pilot'].get('factionId') or 1):
                err = BG.attack_error(self.w, n, now)
                k = re.search(r'STM\|([\w-]+)', str(err[0])) if err else None
                key = 'not_allowed' if not self.pvp_candidate(n.bot) else (k.group(1) if k else 'attack_impossible' if err else 'out_of_reach')
                why[key] = why.get(key, 0) + 1
        self.w.log('   auto mode: no enemy pilot to attack here for %d s (%s): map left for %d min'
                   % (PVP_IDLE_SEC, ', '.join('%s %d' % kv for kv in sorted(why.items())) or 'none', PVP_SKIP_SEC // 60))

    def pvp_targets(self, now, companies=()):
        """The player bots of another company on this map the hero may attack now (bot/ship.attack_error) -> [snapshot npc dicts]."""
        w, me = self.w, int(self.p.d['pilot'].get('factionId') or 1)
        daily = (self.p.d.get('pvp_daily') or {}).get('victim', {})
        out = []
        for n in list(w.npcs.values()):
            b = n.bot
            if b is None or not n.alive or b.company == me or (companies and str(b.company) not in companies):
                continue
            try:
                if daily.get(str(SOC.profile(b).user_id), 0) >= DAILY_KILLS:
                    continue
            except Exception:
                pass
            x, y = n.mover.pos(now)
            px, py = n.mover.pos(now + 0.6)
            firing = getattr(n, 'target', None) == w.hid and bool(getattr(n, 'fire', False))
            out.append(dict(id=n.id, tip='pvp', name=getattr(b, 'name', ''), x=x, y=y, px=px, py=py, engaged=firing, aggressive=False,
                            notice=W.COMBAT['npc_notice_distance'], fire_range=W.COMBAT['laser_range'], range=W.COMBAT['laser_range'],
                            speed=n.speed(), dps=0.0, hp=n.hp,     # bot/ship.py fires within it
                            hp_max=max(1, n.d.get('hp', n.hp) or 1), shield=getattr(n, 'shield', 0), shield_max=n.d.get('shield', 0),
                            ok=not BG.attack_error(w, n, now), forbidden=False, allowed=True, priority=False))
        self.pvp_idle(now, out)
        return out

    def clear_targets(self, now):
        """Clear the path (pilot.json clear_path): the hostile pilots on this map the ship may attack now -> [snapshot npc dicts], as
        pvp_targets. Player bots and players of another company, or of a clan at war; clan mates, group members, alliances and
        non-aggression pacts are left alone (bot_hostile, player_hostile, bot/ship.attack_error and player_combat.attack_error)."""
        w = self.w
        out = []
        for n in list(w.npcs.values()):
            b = n.bot
            if b is None or not n.alive or getattr(n, 'hidden', False) or not self.bot_hostile(n) or BG.attack_error(w, n, now):
                continue
            x, y = n.mover.pos(now)
            px, py = n.mover.pos(now + 0.6)
            out.append(dict(id=n.id, tip='pvp', name=getattr(b, 'name', ''), x=x, y=y, px=px, py=py,
                            engaged=getattr(n, 'target', None) == w.hid and bool(getattr(n, 'fire', False)), aggressive=False,
                            notice=W.COMBAT['sight_range'], fire_range=W.COMBAT['laser_range'], hp=n.hp,
                            hp_max=max(1, n.d.get('hp', n.hp) or 1), shield=getattr(n, 'shield', 0), shield_max=n.d.get('shield', 0),
                            ok=True, forbidden=False, allowed=False, priority=False))    # clear-path only: not a hunt target
        sh = getattr(w, 'shared', None)
        if sh is not None:
            import player_combat as PVP
            for o in list(sh.members):
                if o is w or not o.running or o.hero_dead or o.jumping or getattr(o, 'reload_pending', False) or o.hidden(now):
                    continue
                if not self.player_hostile(o) or PVP.attack_error(w, o, now):
                    continue
                x, y = o.hero_pos(now)
                px, py = o.hero_pos(now + 0.6)
                g = o.p.d['ship']
                out.append(dict(id=o.hid, tip='pvp', name=o.p.d['pilot'].get('userName', ''), x=x, y=y, px=px, py=py,
                                engaged=bool(o.attacking and o.target == w.hid), aggressive=False,
                                notice=W.COMBAT['sight_range'], fire_range=o.laser_range(), hp=g.get('hitPoints', 0),
                                hp_max=max(1, g.get('hitMax', 0)), shield=g.get('shield', 0), shield_max=g.get('shieldMax', 0),
                                ok=True, forbidden=False, allowed=False, priority=False))    # clear-path only: not a hunt target
        return out

    def player_hostile(self, o):
        """Could player o attack the hero (player_combat.attack_error's rules, without the peace zones of the moment)."""
        w = self.w
        if w.is_group_member(o.hid) or o.is_group_member(w.hid):
            return False
        a, b = w.p.d['pilot'], o.p.d['pilot']
        clan = int(a.get('clanId') or 0)
        if clan and clan == int(b.get('clanId') or 0):
            return False
        rel = (KL.relation(w.p, o.p), KL.relation(o.p, w.p))
        if any(r in (1, 2) for r in rel):
            return False
        return int(a.get('factionId') or 0) != int(b.get('factionId') or 0) or 3 in rel

    def bot_hostile(self, n):
        """Could the player bot attack the hero (the same rules as player_hostile): not one of its clan, group, nor an ally / non-aggression
        pact; another company or a clan at war; or it fires at the ship."""
        if self.w.is_group_member(n.bot.uid):
            return False
        if getattr(n, 'target', None) == self.w.hid and getattr(n, 'fire', False):
            return True
        clan = int(self.p.d['pilot'].get('clanId') or 0)
        if clan and clan == int(n.bot.k.get('clan') or 0):
            return False
        rel = BG.relation(self.w, n.bot)
        if rel in (1, 2):
            return False
        return int(self.p.d['pilot'].get('factionId') or 1) != getattr(n.bot, 'company', None) or rel == 3
