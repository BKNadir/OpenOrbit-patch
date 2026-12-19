"""Auto Mode: the hero's group members, for the Helper mode (tasks/helper.py; fork, user request 2026-12-18). Read only.

A member is a player (their World: on the same shared map it is one of w.shared.members, on another map the session's world, found
through group.py / community.py) or a player bot of the group (a World.npcs entry with n.bot). For each: where it is, its HP, level,
what it fires at and roughly how much damage it deals, and who attacks it (aliens whose fight is with it: shared_maps' n.foe; pilots
firing at it)."""
import math

import world as W


def _laser_dps(o, now):
    """A player's laser damage per second (its selected ammo, World.laser_damage without its side events)."""
    try:
        dmg = o.laser_damage(o.p.d['selected'].get('laser'), None, now, ev=False)[0]
    except Exception:
        return 0.0
    return dmg * W.COMBAT.get('laser_hit_chance', 0.8) / (W.COMBAT.get('laser_interval_sec') or 1.0)


class Allies:
    def allies(self, now):
        """The other group members -> [{id, kind, name, level, map, here, x, y, hp, hp_max, shield, shield_max, target, firing, dps}]."""
        w = self.w
        out, seen = [], set()
        sh = getattr(w, 'shared', None)
        for o in list(sh.members) if sh is not None else []:
            if o is w or not o.running or not w.is_group_member(o.hid):
                continue
            seen.add(o.hid)
            out.append(self._player(o, now, here=True))
        try:
            import group as GR
            import community as TP
            for uid in GR.members(w.p.user_id):
                if uid in seen:
                    continue
                k = TP.find(uid=uid)
                o = getattr(k, 'world', None) if k is not None else None
                if o is not None and o is not w and o.running:
                    seen.add(uid)
                    out.append(self._player(o, now, here=False))     # elsewhere (another map, or not the same shared space)
        except Exception:
            pass
        for n in list(w.npcs.values()):
            b = n.bot
            if b is None or not n.alive or not w.is_group_member(b.uid) or b.uid in seen:
                continue
            x, y = n.mover.pos(now)
            out.append(dict(id=n.id, uid=b.uid, kind='bot', name=getattr(b, 'name', ''), level=int(getattr(b, 'level', 1) or 1),
                            map=int(w.map_id), here=True, x=x, y=y, hp=n.hp, hp_max=max(1, n.d.get('hp', n.hp) or 1),
                            shield=getattr(n, 'shield', 0), shield_max=n.d.get('shield', 0), target=getattr(n, 'target', None),
                            firing=bool(getattr(n, 'fire', False)), dps=float(getattr(b, 'value', lambda: {})().get('dps', 0) or 0)))
        return out

    def _player(self, o, now, here):
        x, y = o.hero_pos(now)
        g, pl = o.p.d['ship'], o.p.d['pilot']
        return dict(id=o.hid, uid=o.hid, kind='player', name=pl.get('userName', ''), level=int(pl.get('level', 1) or 1),
                    map=int(o.map_id), here=bool(here), x=x, y=y, hp=0 if o.hero_dead else g.get('hitPoints', 0),
                    hp_max=max(1, g.get('hitMax', 0)), shield=g.get('shield', 0), shield_max=g.get('shieldMax', 0),
                    target=o.target, firing=bool(o.attacking), dps=_laser_dps(o, now), world=o)

    def friendly_clan(self, clan_id):
        """Fork: the hero's clan or a clan allied with it (clan.clan_relation 1)."""
        mine = int(self.w.p.d['pilot'].get('clanId') or 0)
        clan_id = int(clan_id or 0)
        if not mine or not clan_id:
            return False
        if clan_id == mine:
            return True
        try:
            import clan as KL
            return KL.clan_relation(mine, clan_id) == 1
        except Exception:
            return False

    def friends(self, now):
        """Fork (user request 2026-12-19): the hero's allies -> the group members (allies()) and, on the hero's map, the pilots and player
        bots of its clan or of an allied clan; the same dicts as allies(), with 'group'."""
        w = self.w
        out = [dict(a, group=True) for a in self.allies(now)]
        seen = {a['uid'] for a in out} | {a['id'] for a in out}
        sh = getattr(w, 'shared', None)
        for o in list(sh.members) if sh is not None else []:
            if o is w or not o.running or o.hid in seen or not self.friendly_clan(o.p.d['pilot'].get('clanId')):
                continue
            out.append(dict(self._player(o, now, here=True), group=False))
        for n in list(w.npcs.values()):
            b = n.bot
            if b is None or not n.alive or b.uid in seen or n.id in seen or not self.friendly_clan(b.k.get('clan')):
                continue
            x, y = n.mover.pos(now)
            out.append(dict(id=n.id, uid=b.uid, kind='bot', name=getattr(b, 'name', ''), level=int(getattr(b, 'level', 1) or 1),
                            map=int(w.map_id), here=True, x=x, y=y, hp=n.hp, hp_max=max(1, n.d.get('hp', n.hp) or 1),
                            shield=getattr(n, 'shield', 0), shield_max=n.d.get('shield', 0), target=getattr(n, 'target', None),
                            firing=bool(getattr(n, 'fire', False)), dps=float(getattr(b, 'value', lambda: {})().get('dps', 0) or 0),
                            group=False))
        return out

    def is_friend_person(self, k):
        """Fork: a community.Person (player or bot) is an ally: in the hero's group, its clan or an allied clan."""
        if k is None or k.uid == self.w.p.user_id:
            return False
        try:
            import group as GR
            if k.uid in GR.members(self.w.p.user_id):
                return True
        except Exception:
            pass
        return self.friendly_clan(k.profile.d['pilot'].get('clanId'))

    def ally_attackers(self, ally, now):
        """Who attacks this member on the hero's map -> ([alien ids], [pilot dicts: id, x, y, kind]); the pilots only if the hero may
        fire at them (hostile to the hero too)."""
        w = self.w
        aliens, pilots = [], []
        o = ally.get('world')
        for n in list(w.npcs.values()):
            if not n.alive:
                continue
            if n.bot is not None:
                if getattr(n, 'target', None) == ally['id'] and getattr(n, 'fire', False) and self.bot_hostile(n):
                    x, y = n.mover.pos(now)
                    pilots.append(dict(id=n.id, x=x, y=y, kind='bot'))
                continue
            if ally.get('kind') == 'bot' and getattr(n, 'bot_target', None) == ally['id']:     # an alien turned on a player bot (bot/ship.py)
                aliens.append(n.id)
                continue
            if o is not None and n.engaged and getattr(n, 'foe', None) is o and not getattr(n, 'passive', False):
                aliens.append(n.id)
        sh = getattr(w, 'shared', None)
        if o is not None and sh is not None:
            for p in list(sh.members):
                if p is w or p is o or not p.running or p.hero_dead or not (p.attacking and p.target == ally['id']):
                    continue
                if self.player_hostile(p):
                    x, y = p.hero_pos(now)
                    pilots.append(dict(id=p.hid, x=x, y=y, kind='player'))
        return aliens, pilots

    @staticmethod
    def ally_dist(ally, x, y):
        return math.hypot(ally['x'] - x, ally['y'] - y)
