"""Auto Mode: helping allies (fork, user request 2026-12-19; the Safety tab's Allies card, pilot.json 'allies').

An ally is a member of the hero's group, of its clan or of a clan allied with it (act/allies.friends, is_friend_person).

  answer_calls     a call for help from an ally in any room the hero hears (clan, company, group, global: bot/speech.intent 'assist',
                   the map named or the caller's own): "on my way" in the same room in the hero's name (chat.say_as), then the ship flies
                   to that map and fights whoever attacks the ally there (the Helper mode's targets and placement: tasks/helper.py);
                   done once the ally is safe for SAFE_SEC, or after CALL_SEC
  help_nearby      an ally in trouble on the hero's map (HP under TROUBLE_PCT and under fire): its attackers are fought
  invite           the ally helped is invited into the hero's group (once per INVITE_SEC each)
  accept_invites   a group invitation from an ally, or from a pilot on the same map, is accepted (a shared interest)
  lead             the hero leads a group: "follow me" in group chat when a member joins and when the hero changes map (the player
                   bots follow the group's orders: bot/group_orders.py; each decides by its character)
  kick_reckless    the hero leads a group: a member killed RECKLESS times within RECKLESS_SEC is told to stay close and helped; killed
                   KICK more times it is kicked from the group
The rooms are read through chat.Chat.watchers (every line, the bots' too); the calls wait in Pilot.calls for the world's step."""
import collections, time, weakref

from .. import brain as B
from . import helper as HELPER

CALL_SEC = 600                 # a call is followed this long at most
SAFE_SEC = 45                  # the ally has had no attacker this long once the ship is there: the help is over
LOST_SEC = 90                  # on the call's map without seeing the ally this long: given up
TROUBLE_PCT = 50               # an ally on the map under fire below this share of HP is in trouble
INVITE_SEC = 1800
LEAD_SEC = 900
RECKLESS, KICK, RECKLESS_SEC = 3, 5, 1200
FOLLOW = 700                   # the distance kept to the ally while helping
REPLY = {'fr': "j'arrive", 'de': 'komme', 'es': 'voy', 'pl': 'lecę', 'pt': 'a caminho', 'ru': 'иду', 'tr': 'geliyorum'}
STAY = {'fr': '{0}, reste près de moi', 'de': '{0}, bleib bei mir', 'es': '{0}, quédate cerca', 'pl': '{0}, trzymaj się blisko',
        'pt': '{0}, fica perto de mim', 'ru': '{0}, держись рядом', 'tr': '{0}, yanımda kal'}
KICKED = {'fr': '{0} exclu: tu ne suis pas les consignes', 'de': '{0} entfernt: du hältst dich nicht an die Ansagen',
          'es': '{0} expulsado: no sigues las órdenes', 'pl': '{0} wyrzucony: nie słuchasz poleceń', 'pt': '{0} expulso: não segues as ordens',
          'ru': '{0} исключён: не слушаешь команды', 'tr': '{0} çıkarıldı: talimatlara uymuyorsun'}


def lang(pilot):
    """The language of the hero's chat connection (the client's), else English."""
    c = chat()
    try:
        with c.lock:
            x = next((x for x in c.conns.values() if x.user and str(x.user.get('id')) == str(pilot.p.user_id)), None)
        return str(getattr(x, 'lang', None) or 'en')[:2].lower()
    except Exception:
        return 'en'


def say(text_by_lang, pilot, *args, default='{0}'):
    t = text_by_lang.get(lang(pilot)) if isinstance(text_by_lang, dict) else text_by_lang
    return (t or default).format(*args)


def chat():
    import community as TP
    g = TP.GAME
    return getattr(g, 'CHAT', None) if g is not None else None


def listen(pilot):
    """The rooms' lines reach the pilot (once per pilot; a weak reference: a pilot gone with its session stops listening)."""
    if getattr(pilot, 'calls', None) is not None:
        return
    pilot.calls = collections.deque(maxlen=20)
    c = chat()
    if c is None or not hasattr(c, 'watchers'):
        return
    ref = weakref.ref(pilot)

    def watch(path, msg, user, _ref=ref, _c=c):
        p = _ref()
        if p is None:
            try:
                _c.watchers.remove(watch)
            except ValueError:
                pass
            return
        if str(user.get('id')) != str(p.p.user_id) and path.startswith('/room/'):
            p.calls.append((time.time(), path, str(msg), dict(user)))
    c.watchers.append(watch)


def me(pilot):
    import community as TP
    return TP.find(uid=pilot.p.user_id)


def say_room(pilot, path, msg):
    c = chat()
    return bool(c is not None and hasattr(c, 'say_as') and c.say_as(pilot.p.user_id, path, msg))


def group_room(pilot):
    import group as GR
    g = GR.group_of(pilot.p.user_id)
    return ('/room/group/group_%d/' % g.id) if g is not None else None


def invite(pilot, name, now):
    """The ally into the hero's group (allies.invite), once per INVITE_SEC each."""
    if not pilot.cfg['allies']['invite'] or not name:
        return
    sent = pilot.__dict__.setdefault('invited', {})
    if now - sent.get(name.lower(), 0) < INVITE_SEC:
        return
    import group as GR
    k = me(pilot)
    g = GR.group_of(pilot.p.user_id)
    if k is None or (g is not None and g.leader != pilot.p.user_id):
        return
    sent[name.lower()] = now
    GR.handle(k, 'InvitationCreationRequest', {'name': name})
    pilot.note('Invited {0} into the group.', name)


def read_calls(pilot, now):
    """The calls for help heard since the last step -> the pilot's call (the latest from an ally)."""
    import community as TP
    import map_links as H
    from bot import speech as SPC
    ids = {v: k for k, v in H.NAMES.items()}
    while pilot.calls:
        t, path, msg, user = pilot.calls.popleft()
        if now - t > 60:
            continue
        kind, game_map = SPC.intent(msg)
        if kind != 'assist':
            continue
        k = TP.find(uid=int(user.get('id') or 0)) or TP.find(name=user.get('userId'))
        if not pilot.act.is_friend_person(k):
            continue
        m = ids.get(game_map) if game_map else int(k.profile.d['position'].get('mapId', 0) or 0)
        if not m or (pilot.call and pilot.call['name'] == k.name and pilot.call['map'] == m):
            continue
        pilot.call = {'name': k.name, 'uid': k.uid, 'map': int(m), 't': now, 'arrived': None, 'safe': None}
        say_room(pilot, path, say(REPLY, pilot, default='on my way'))
        pilot.note('{0} calls for help on {1}: on my way.', k.name, pilot.act.map_name(int(m)))
        invite(pilot, k.name, now)


def fight_for(pilot, a, s, cfg, now):
    """Fire at whoever attacks ally a, or at the alien it fights (the Helper mode's choice and placement) -> whether there was something to
    fire at. User report 2026-12-20: the hero joined a clan bot and only watched it shoot its aliens (the ally's own target was ignored)."""
    act = pilot.act
    kind, it = HELPER.pick(pilot, a, s, now)
    if it is None or kind is None:
        return False
    pilot.mode, pilot.target, pilot.shot = 'fight', it['id'], it['id']
    act.attack(it['id'])
    d = B.dist(*s['hero'], it['x'], it['y'])
    if cfg['rockets']:
        act.fire_rocket(it['id'], d, now)
    p = HELPER.place(s, a, it, FOLLOW)
    if p:
        act.move_to(p[0], p[1], now)
    pilot.view['ward'] = dict(name=a['name'], hp=int(HELPER.hp_pct(a)))
    return True


def repair(pilot, a, s, now):
    """User request 2026-12-20: the ally helped is repaired with the hero's repair abilities (Aegis, Solace: tasks/helper.HEAL) when hurt.
    They heal group members only (ship_ability.heal_mates), so the ally must be in the hero's group: invite() asks it."""
    if a.get('group'):
        HELPER.heal(pilot, a, s, now)


def answer(pilot, s, cfg, now):
    """Following the call: to its map, then fighting for the ally -> whether the step was taken."""
    c = pilot.call
    if now - c['t'] > CALL_SEC:
        pilot.call = None
        return False
    act = pilot.act
    a = next((x for x in act.friends(now) if x['uid'] == c['uid'] or x['name'].lower() == c['name'].lower()), None)
    if s['map'] != c['map'] and not (a and a['here']):
        st = act.travel_to(c['map'], now)
        if st == 'no_route':
            pilot.note('No route to {0}: the call for help is dropped.', act.map_name(c['map']))
            pilot.call = None
            return False
        pilot.drop_target(only_ours=True)
        pilot.mode = pilot.errand = 'travel'
        return True
    c['arrived'] = c['arrived'] or now
    if a is None or not a['here']:
        if now - c['arrived'] > LOST_SEC:
            pilot.call = None
        return False
    pilot.errand = ''
    repair(pilot, a, s, now)
    if fight_for(pilot, a, s, cfg, now):
        c['safe'] = None
        return True
    c['safe'] = c['safe'] or now
    if now - c['safe'] > SAFE_SEC:
        pilot.note('{0} is safe.', a['name'])
        pilot.call = None
        return False
    pilot.mode = 'follow'
    p = HELPER.place(s, a, None, FOLLOW)
    if p:
        act.move_to(p[0], p[1], now)
    return True


def rescue(pilot, s, cfg, now):
    """An ally in trouble on the map (under fire, HP under TROUBLE_PCT): the nearest one's attackers are fought."""
    hx, hy = s['hero']
    trouble = [a for a in pilot.act.friends(now) if a['here'] and 0 < HELPER.hp_pct(a) < TROUBLE_PCT
               and any(pilot.act.ally_attackers(a, now))]
    if not trouble:
        return False
    a = min(trouble, key=lambda a: B.dist(hx, hy, a['x'], a['y']))
    repair(pilot, a, s, now)
    if fight_for(pilot, a, s, cfg, now):
        if pilot.__dict__.get('rescued') != a['uid']:
            pilot.rescued = a['uid']
            pilot.note('Helping {0}.', a['name'])
            invite(pilot, a['name'], now)
        return True
    return False


def accept(pilot, now):
    """Group invitations to the hero: accepted from an ally or from a pilot on the hero's map (allies.accept_invites)."""
    import group as GR
    import community as TP
    if GR.group_of(pilot.p.user_id) is not None:
        return
    with GR.LOCK:
        inviters = [a for (a, b) in GR.INVITES if b == pilot.p.user_id]
    for uid in inviters:
        k = TP.find(uid=uid)
        if k is None:
            continue
        here = int(k.profile.d['position'].get('mapId', 0) or 0) == int(pilot.act.map_id())
        if pilot.act.is_friend_person(k) or here:
            GR.handle(me(pilot), 'InvitationAcceptRequest', {'inviterId': uid})
            pilot.note('Joined the group of {0}.', k.name)
            return


def lead(pilot, now):
    """Leading a group: instructions in group chat; a reckless member is told to stay close, then kicked (allies.lead, kick_reckless)."""
    import group as GR
    import community as TP
    g = GR.group_of(pilot.p.user_id)
    if g is None or g.leader != pilot.p.user_id:
        pilot.led = None
        return
    room = group_room(pilot)
    c = pilot.cfg['allies']
    if c['lead']:
        key = (tuple(sorted(g.members)), int(pilot.act.map_id()))
        if key != pilot.__dict__.get('led') or now - pilot.__dict__.get('led_at', 0) > LEAD_SEC:
            pilot.led, pilot.led_at = key, now
            say_room(pilot, room, 'follow me')            # bot/group_orders: the bots follow the player (each decides by its character)
    if not c['kick_reckless']:
        return
    warned = pilot.__dict__.setdefault('warned', {})
    for uid in list(g.members):
        if uid == pilot.p.user_id:
            continue
        n = GR.recent_deaths(uid, RECKLESS_SEC, now)
        k = TP.find(uid=uid)
        name = k.name if k is not None else str(uid)
        if n >= KICK and uid in warned:
            GR.handle(me(pilot), 'KickMemberRequest', {'memberId': uid})
            say_room(pilot, room, say(KICKED, pilot, name, default='{0} kicked: you do not follow the orders'))
            pilot.note('{0} kicked from the group: killed {1} times.', name, n)
            warned.pop(uid, None)
        elif n >= RECKLESS and uid not in warned:
            warned[uid] = now
            say_room(pilot, room, say(STAY, pilot, name, default='{0}, stay close to me'))
            pilot.note('{0} keeps dying: told to stay close.', name)
            pilot.call = {'name': name, 'uid': uid, 'map': int(pilot.act.map_id()), 't': now, 'arrived': None, 'safe': None}


def run(pilot, s, cfg, now):
    """One step of the Allies card -> whether it took the step (the mode waits meanwhile)."""
    c = pilot.cfg['allies']
    if not any(c.values()):
        return False
    listen(pilot)
    if c['answer_calls']:
        read_calls(pilot, now)
    else:
        pilot.calls.clear()
    if now - pilot.__dict__.get('allies_at', 0) >= 5:
        pilot.allies_at = now
        if c['accept_invites']:
            accept(pilot, now)
        if c['lead'] or c['kick_reckless']:
            lead(pilot, now)
    if pilot.__dict__.get('call') and answer(pilot, s, cfg, now):
        return True
    return bool(c['help_nearby'] and rescue(pilot, s, cfg, now))
