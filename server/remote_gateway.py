"""Remote gateway: one HTTP(S) port through which the OpenOrbit client (BKNadir/OpenOrbit-client) plays on this server from another
computer (fork, user request 2026-12-18: a server reached by its address or domain name, without a port, always over HTTPS).

The game client is not changed. On the player's computer the OpenOrbit client listens on the ports the game uses (8090 and 80 for the
web login, 8081 game, 7771 chat) and sends everything here over HTTPS: the web login pages through /web8090/ and /web80/ (this gateway
forwards them to this computer's web.py), the game and chat streams through WebSockets (/ws/game, /ws/chat; bridged to 127.0.0.1:8081
and :7771). Connections reach the game server from 127.0.0.1, like the multi-client's extra clients (multiplayer.add_local): a remote
player plays a save of this server (the saves stay on the server), the same way the panel opens an extra client.

  GET  /api/info                      {name, client_version, protocol, password, plugin}
  GET  /api/plugin                    the client plugin this server was built with (panel/plugin/OpenOrbitPatch.dll; plugin: its SHA-256)
  GET  /api/saves                     the server's saves [{id, name, pilot, level, company, ship, main, open}]
  POST /api/join  {save, password, auto_login}  the save is added to the game server (POST /local/add) -> {session, uid, ongoing}
  POST /api/leave {session}           the save is released (POST /local/remove): the final state is written
  GET  /api/profile?session=          the profile of a joined save (the client's web login cookies are made on the server)
  *    /web8090/<path>, /web80/<path>  the web login (web.py), passed through
  GET  /ws/game, /ws/chat             WebSocket bridges
  GET  /menus/<file>                  (fork 2026-12-20) the panel's in-game menus (Shop, Hangar, Skylab, Auction) for the client: the
                                      panel's own page and scripts (panel/ui) in its remote mode (panel.js REMOTE)
  *    /menus/api/game/<route>        those menus' requests for the save of a session joined here (X-Session header): through the game
                                      server's panel channel (panel_channel.py, ?record=<save>), as the panel does for its own player
  GET  /menus/api/languages           the panel's languages
  GET  /menus/api/remote              what the joined save may use besides the four menus: {pilot} (fork 2026-12-20)
  *    /menus/api/pilot...            Auto Mode of the joined save (panel/pilot_panel.py: its pilot.json and status), only when the admin
                                      allowed it for that save (slot.json auto_mode, the panel's Manage page)

Discord sign-in (fork, user request 2026-12-20; remote_accounts.py), on when discord_id, discord_secret and url (the address players
reach, https://...) are set: /api/info says login: "discord"; every request about saves then carries the player's token
(Authorization: Bearer) and a player sees, plays, renames and deletes only the saves linked to their Discord account (slot.json
"discord"; the panel's Manage page links them).
  POST /api/auth/start                -> {state, url}: the client opens url (Discord) in the browser
  GET  /auth/discord/callback         Discord sends the browser back here: the account is fetched, the token made
  POST /api/auth/poll {state}         -> {pending} | {token, user} | {error}
  GET  /api/me                        -> {user} for a valid token
  POST /api/save/rename {save, name}  the save's name (slot.json name)
  POST /api/save/delete {save}        the save goes to the trash (save/trash, recoverable from the panel)
  POST /api/save/create {pilot, company}   a new save of the player's, linked to their account (fork 2026-12-20): at most save_limit
                                      saves per account (0: off), a pilot name not used on the server; game settings from the main save
  POST /api/images                    (fork 2026-12-20) the game images from a player's client (a zip of its plugin dump), taken only while
                                      the server has none (game_images.py); with the Discord sign-in, from a signed-in player
  GET  /api/admin/recent              (X-Key: the management key; the panel) players who signed in since the gateway started

Without Discord, every save of the server is listed. An optional server password (password) is
asked by /api/join. HTTPS: put the gateway behind a reverse proxy (SWAG, Caddy, nginx: plain HTTP inside, WebSocket upgrade allowed) or
give it a certificate (--cert, --keyfile). The server must be open in multi-session mode (the panel does it when Remote access is on).

Settings: the OO_GATEWAY environment variable (JSON: port, address, key, password, name, cert, keyfile, url, discord_id, discord_secret,
secret: the token key) or the same names as --arguments.
"""
import json, os, re, socket, ssl, sys, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlparse
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import paths as PTH          # noqa: E402
import remote_accounts as ACC  # noqa: E402
import game_images as GI       # noqa: E402
import websocket as WS       # noqa: E402

PLUGIN = os.path.join(HERE, 'panel', 'plugin', 'OpenOrbitPatch.dll')
UI_DIR = os.path.join(HERE, 'panel', 'ui')
TYPES = {'.html': 'text/html; charset=utf-8', '.css': 'text/css; charset=utf-8', '.js': 'application/javascript; charset=utf-8',
         '.json': 'application/json; charset=utf-8', '.svg': 'image/svg+xml', '.png': 'image/png', '.webp': 'image/webp', '.woff2': 'font/woff2'}
# the menus' requests -> the panel channel's routes (panel.py h_get / h_post: the same fields)
MENU_GET = {'shop': '/shop', 'hangar': '/hangar', 'skylab': '/skylab', 'auction': '/auction', 'auction/events': '/auction/events'}
MENU_POST = {'buy': ('/shop/buy', ('lootId', 'category', 'amount', 'level')), 'shop/subscribe': ('/shop/subscribe', ('lootId', 'category')),
             'hangar/move': ('/hangar/move', ('ship', 'config', 'item', 'direction', 'target', 'drone', 'set')),
             'hangar/action': ('/hangar/action', ('operation', 'ship', 'config', 'target_ship', 'favorite', 'items', 'drone', 'name', 'slot',
                                                  'item', 'ammunition', 'lootId')),
             'hangar/design': ('/hangar/design', ('ship', 'lootId')), 'hangar/activate': ('/hangar/activate', ('ship',)),
             'skylab/action': ('/skylab/action', ('module', 'operation', 'mod', 'amounts')), 'skylab/robot': ('/skylab/robot', ('module', 'tip'))}
MENU_POST.update({'auction/' + k: ('/auction/' + k, ('type', 'loot', 'price', 'lots', 'maximum', 'when_outbid', 'min'))
                  for k in ('bid', 'all', 'instant', 'auto', 'alarm')})
PROTOCOL = 1                  # version of this API: the OpenOrbit client checks it
GAME, CHAT = ('127.0.0.1', 8081), ('127.0.0.1', 7771)
WEB = {'web8090': 8090, 'web80': 80}


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *a, **k):            # the web login's redirects go back to the game client as they are
        return None


OPENER = build_opener(ProxyHandler({}), _NoRedirect)
BODY_LIMIT = 4 * 1024 * 1024
HOP = {'connection', 'keep-alive', 'proxy-authenticate', 'proxy-authorization', 'te', 'trailers', 'transfer-encoding', 'upgrade',
       'host', 'content-length', 'accept-encoding'}
COMPANIES = {1: 'MMO', 2: 'EIC', 3: 'VRU'}
CFG = {'port': 8443, 'address': '0.0.0.0', 'key': None, 'password': '', 'name': 'OpenOrbit', 'cert': '', 'keyfile': '',
       'saves': PTH.SAVES, 'main': '', 'url': '', 'discord_id': '', 'discord_secret': '', 'secret': '', 'trash': PTH.TRASH, 'save_limit': 1}
SESSIONS = {}                 # session -> save id (joined through this gateway)
LOCK = threading.Lock()


def log(text):
    print(text, flush=True)


def configure(argv=None, env=None):
    d = {}
    try:
        d.update(json.loads((env if env is not None else os.environ).get('OO_GATEWAY') or '{}'))
    except ValueError:
        pass
    for a in argv or []:
        if a.startswith('--') and '=' in a:
            k, v = a[2:].split('=', 1)
            d[k] = v
    for k in CFG:
        if k in d and d[k] is not None:
            CFG[k] = int(d[k]) if k in ('port', 'save_limit') else str(d[k])
    return CFG


def client_version():
    try:
        sys.path.insert(0, os.path.join(HERE, 'panel'))
        import client as IST
        return IST.supported()
    except Exception:                    # noqa: BLE001
        return ''


def plugin_sha():
    import hashlib
    try:
        with open(PLUGIN, 'rb') as fh:
            return hashlib.sha256(fh.read()).hexdigest()
    except OSError:
        return ''


def _json(path):
    try:
        with open(path, encoding='utf8') as fh:
            d = json.load(fh)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def discord():
    """Is the Discord sign-in on?"""
    return bool(CFG['discord_id'] and CFG['discord_secret'] and CFG['url'] and CFG['secret'])


def redirect_uri():
    return CFG['url'].rstrip('/') + '/auth/discord/callback'


def saves(user=None):
    """The server's saves (folders with a profile.json in the saves folder); with the Discord sign-in, only user's (none without one)."""
    out = []
    root = CFG['saves']
    for s in sorted(os.listdir(root)) if os.path.isdir(root) else []:
        p = os.path.join(root, s, 'profile.json')
        if not re.fullmatch(r'[a-z0-9_]{1,40}', s) or not os.path.isfile(p):
            continue
        d = _json(p)
        pl, g = d.get('pilot') or {}, d.get('ship') or {}
        meta = _json(os.path.join(root, s, 'slot.json'))
        if discord() and not (user and str((meta.get('discord') or {}).get('id') or '') == user['id']):
            continue
        with LOCK:
            open_ = s in SESSIONS.values()
        e = {'id': s, 'name': meta.get('name') or s, 'pilot': pl.get('userName') or '?', 'level': pl.get('level', 1),
             'company': COMPANIES.get(pl.get('factionId'), '?'), 'ship': g.get('typeId'), 'main': s == CFG['main'], 'open': open_,
             'auto': bool(meta.get('auto_mode'))}
        try:                                          # fork 2026-12-20: what the client's save card shows (the panel's summary)
            sm = _summary(d)
            e.update({k: sm.get(k) for k in ('ship_name', 'map', 'credits', 'uridium', 'honor', 'ep', 'clan', 'play_sec')})
        except Exception:                             # noqa: BLE001 - an odd profile still lists
            pass
        out.append(e)
    return out


def _summary(d):
    """The panel's save summary (saves.profile_summary), its ship's name as ship_name."""
    if os.path.join(HERE, 'panel') not in sys.path:
        sys.path.append(os.path.join(HERE, 'panel'))
    import saves as SV
    sm = SV.profile_summary(d)
    sm['ship_name'] = sm.pop('ship', None)
    return sm


def game_request(path, body):
    """POST to the game server's local management API (multiplayer.py) with the management key -> (status, JSON)."""
    data = json.dumps(dict(body, key=CFG['key'])).encode('utf8')
    req = Request('http://%s:%d%s' % (GAME[0], GAME[1], path), data=data, headers={'Content-Type': 'application/json'}, method='POST')
    try:
        with OPENER.open(req, timeout=15) as r:
            return r.status, json.loads(r.read().decode('utf8') or '{}')
    except HTTPError as e:
        try:
            return e.code, json.loads(e.read().decode('utf8') or '{}')
        except ValueError:
            return e.code, {}
    except (URLError, OSError, ValueError) as e:
        return 502, {'error': 'game', 'message': "The game server can't be reached (%s)." % getattr(e, 'reason', e)}


def join(body, user=None):
    if discord() and not user:
        return 401, {'error': 'login', 'message': 'Sign in with Discord first.'}
    if CFG['password'] and str(body.get('password') or '') != CFG['password']:
        return 403, {'error': 'password', 'message': 'Wrong server password.'}
    save = str(body.get('save') or '')
    if not any(s['id'] == save for s in saves(user)):
        return 404, {'error': 'save', 'message': 'Save not found.'}
    if save == CFG['main']:
        return 409, {'error': 'main', 'message': "This save is played on the server's own computer."}
    if 'auto_login' in body:                          # fork 2026-12-20: the client's "Log in automatically" (web.auto_start reads slot.json)
        p = os.path.join(CFG['saves'], save, 'slot.json')
        with LOCK:
            meta = _json(p)
            if bool(meta.get('auto_login')) != bool(body['auto_login']):
                meta['auto_login'] = bool(body['auto_login'])
                with open(p + '.tmp', 'w', encoding='utf8') as fh:
                    json.dump(meta, fh, ensure_ascii=False, indent=1)
                os.replace(p + '.tmp', p)
    code, out = game_request('/local/add', {'record': save, 'route': os.path.join(CFG['saves'], save, 'profile.json')})
    if code == 200:
        with LOCK:
            SESSIONS[out['session']] = save
        log('remote player joined: save %s, id on the server %s' % (save, out.get('uid')))
    return code, out


def leave(body):
    sid = str(body.get('session') or '')
    with LOCK:
        save = SESSIONS.pop(sid, None)
    if save is None:
        return 404, {'error': 'session', 'message': 'Unknown session.'}
    code, out = game_request('/local/remove', {'session': sid})
    log('remote player left: save %s (%s)' % (save, code))
    return code, out


def own_save(user, save):
    """A save the player may rename or delete -> (None, save dict) or (an error reply, None)."""
    if not discord():
        return (403, {'error': 'login', 'message': 'Saves can only be managed with the Discord sign-in.'}), None
    if not user:
        return (401, {'error': 'login', 'message': 'Sign in with Discord first.'}), None
    s = next((s for s in saves(user) if s['id'] == str(save or '')), None)
    if s is None:
        return (404, {'error': 'save', 'message': 'Save not found.'}), None
    if s['main'] or s['open']:
        return (409, {'error': 'busy', 'message': 'This save is being played: close the game first.'}), None
    return None, s


def owned(user):
    """The saves linked to this Discord account (saves() lists only those with the Discord sign-in)."""
    return saves(user) if discord() else []


def pilot_taken(name):
    """Is this pilot name used by a save of the server (any account, case ignored)?"""
    root, n = CFG['saves'], name.strip().lower()
    for s in os.listdir(root) if os.path.isdir(root) else ():
        p = _json(os.path.join(root, s, 'profile.json'))
        if str(((p or {}).get('pilot') or {}).get('userName') or '').strip().lower() == n:
            return True
    return False


def create(body, user):
    """A new save for the signed-in player (panel saves.Saves.create: profile_tool), linked to their Discord account."""
    if not discord():
        return 403, {'error': 'login', 'message': 'Saves can only be managed with the Discord sign-in.'}
    if not user:
        return 401, {'error': 'login', 'message': 'Sign in with Discord first.'}
    limit = int(CFG['save_limit'] or 0)
    if limit <= 0:
        return 403, {'error': 'create', 'message': 'This server does not let players create saves: ask its admin.'}
    if len(owned(user)) >= limit:
        return 409, {'error': 'limit', 'message': 'You already have %s save(s) on this server, the most it allows.', 'args': [limit]}
    pilot = str(body.get('pilot') or '').strip()
    import names as NAMES
    if NAMES.problem(pilot):
        return 400, {'error': 'name', 'message': 'The pilot name must be 3-20 characters, without %s.', 'args': [NAMES.SHOWN]}
    try:
        company = int(body.get('company'))
    except (TypeError, ValueError):
        company = 0
    if company not in (1, 2, 3):
        return 400, {'error': 'company', 'message': 'Choose a company (MMO, EIC or VRU).'}
    if os.path.join(HERE, 'panel') not in sys.path:
        sys.path.append(os.path.join(HERE, 'panel'))
    import saves as SV
    store = SV.Saves(None, root=CFG['saves'], trash=CFG['trash'])
    with LOCK:                                        # one at a time: the name check and the creation together
        if pilot_taken(pilot):
            return 409, {'error': 'name', 'message': 'This pilot name is already taken on this server.'}
        try:
            sid = store.create(pilot, pilot, company, settings_source=CFG['main'] or None)
        except SV.SaveError as e:
            log('remote player %s: save not created: %s' % (user['id'], e))
            return 400, {'error': 'create', 'message': 'The save could not be created.'}
        store.set_meta(sid, discord={'id': user['id'], 'name': user.get('name') or ''})
    log('remote player %s created save %s (%s)' % (user['id'], sid, pilot))
    return 200, {'ok': True, 'save': sid}


def rename(body, user):
    err, s = own_save(user, body.get('save'))
    if err:
        return err
    name = str(body.get('name') or '').strip()[:60]
    if not name:
        return 400, {'error': 'name', 'message': 'The name cannot be empty.'}
    p = os.path.join(CFG['saves'], s['id'], 'slot.json')
    with LOCK:
        meta = _json(p)
        meta['name'] = name
        tmp = p + '.tmp'
        with open(tmp, 'w', encoding='utf8') as fh:
            json.dump(meta, fh, ensure_ascii=False, indent=1)
        os.replace(tmp, p)
    log('remote player %s renamed save %s' % (user['id'], s['id']))
    return 200, {'ok': True}


def delete(body, user):
    """To the trash, like the panel's Saves page (saves.SaveStore.delete): recoverable there."""
    err, s = own_save(user, body.get('save'))
    if err:
        return err
    import shutil, time
    os.makedirs(CFG['trash'], exist_ok=True)
    dst = os.path.join(CFG['trash'], '%s_%s' % (s['id'], time.strftime('%Y%m%d_%H%M%S')))
    try:
        with LOCK:
            shutil.move(os.path.join(CFG['saves'], s['id']), dst)
    except OSError:
        return 409, {'error': 'busy', 'message': 'The save folder is in use; try again later.'}
    log('remote player %s deleted save %s (in the trash: %s)' % (user['id'], s['id'], os.path.basename(dst)))
    return 200, {'ok': True}


CALLBACK_PAGE = '''<!doctype html><meta charset="utf-8"><title>OpenOrbit</title>
<body style="background:#0e1320;color:#e6ebf5;font:16px system-ui,sans-serif;display:grid;place-items:center;height:90vh;text-align:center">
<div><h2>%s</h2><p>%s</p></div>'''


def callback(q):
    """Discord sent the browser back: -> (status, html). Texts in French and English: the browser shows them, not the client."""
    state, code = q.get('state', ''), q.get('code', '')
    if not discord():
        return 404, CALLBACK_PAGE % ('OpenOrbit', 'Discord sign-in is off on this server.')
    expired = CALLBACK_PAGE % ('OpenOrbit', 'Cette connexion a expiré : recommencez depuis le client OpenOrbit.<br>'
                                            'This sign-in expired: start again from the OpenOrbit client.')
    if not ACC.pending(state):                           # before asking Discord: a stale or forged state costs nothing
        return 400, expired
    user, error = None, None
    if not code:
        error = q.get('error') or 'refused'
    else:
        try:
            user = ACC.discord_user(CFG['discord_id'], CFG['discord_secret'], redirect_uri(), code)
        except (OSError, ValueError, KeyError) as e:
            error = 'discord'
            log('remote gateway: Discord sign-in failed: %r' % e)
    if not ACC.finish(state, user, error, CFG['secret']):
        return 400, expired
    if user:
        log('remote gateway: %s signed in with Discord (%s)' % (user['name'], user['id']))
        return 200, CALLBACK_PAGE % ('Connecté / Signed in', 'Vous pouvez fermer cette page et revenir au client OpenOrbit.<br>'
                                                           'You can close this page and go back to the OpenOrbit client.')
    return 403, CALLBACK_PAGE % ('OpenOrbit', 'Connexion refusée par Discord. / Discord refused the sign-in.')


def profile(sid):
    with LOCK:
        save = SESSIONS.get(sid)
    if save is None:
        return 404, {'error': 'session', 'message': 'Unknown session.'}
    return 200, {'save': save, 'profile': _json(os.path.join(CFG['saves'], save, 'profile.json'))}


def secrets_equal(a, b):
    import hmac
    return hmac.compare_digest(a.encode(), b.encode())


def channel_key():
    """The game server's panel channel: {'port', 'key'} (panel_channel.py writes it when the game starts) or None."""
    return _json(os.path.join(PTH.LOGS, 'panel_channel.json'))


def channel(route, query, body, save):
    """A request to the game server's panel channel for a joined save -> (status code, response)."""
    k = channel_key()
    if not k:
        return 503, {'error': ('The game is not running.',)}
    from urllib.parse import urlencode
    q = dict(query, record=save)
    req = Request('http://127.0.0.1:%d%s?%s' % (k['port'], route, urlencode(q)), data=None if body is None else json.dumps(body).encode('utf8'),
                  headers={'X-Anahtar': k['key'], 'Content-Type': 'application/json'}, method='GET' if body is None else 'POST')
    try:
        with OPENER.open(req, timeout=15) as r:
            return 200, json.load(r)
    except HTTPError as e:
        if e.code == 409:
            return 409, {'error': ('Opens once you have logged in to the game.',)}
        return e.code, {'error': ('The game server refused the request (%s).', e.code)}
    except (URLError, OSError):
        return 502, {'error': ('Could not connect to the game server.',)}


def _lang():
    if os.path.join(HERE, 'panel') not in sys.path:
        sys.path.append(os.path.join(HERE, 'panel'))
    import lang as D
    return D


def menus(method, sub, query, raw, session, lang=None):
    """/menus/api/<sub> -> (status code, response): the in-game menus of the save joined with this session; errors in the panel's
    language `lang` (the client's)."""
    if sub == 'languages':
        return 200, {'languages': _lang().entries()}
    code, out = _menus(method, sub, query, raw, session)
    if code != 200 and isinstance(out.get('error'), tuple):
        text, *args = out['error']
        text = _lang().mapping(lang if lang in _lang().LANGUAGES else 'en').get(text) or text
        out['error'] = text % tuple(args) if args else text
    return code, out


def auto_allowed(save):
    """May this save's player use Auto Mode from the client (the admin's choice on the Manage page: slot.json auto_mode)?"""
    return bool(_json(os.path.join(CFG['saves'], save, 'slot.json')).get('auto_mode'))


def pilot(method, sub, query, raw, save):
    """Auto Mode for the joined save: the panel's pilot_panel on that save only (its list of saves is that one)."""
    if not auto_allowed(save):
        return 403, {'error': ("Auto Mode is not allowed for this save: ask the server's admin.",)}
    if os.path.join(HERE, 'panel') not in sys.path:
        sys.path.append(os.path.join(HERE, 'panel'))
    import pilot_panel as PP
    path = '/api/' + sub
    try:
        if method == 'GET' and path == '/api/pilot/saves':
            return 200, {'saves': [k for k in PP.saves() if k['id'] == save]}
        if method == 'GET' and path == '/api/pilot':
            return 200, PP.get(path, {'slot': save})
        if method == 'POST' and path in ('/api/pilot', '/api/pilot/start', '/api/pilot/stop', '/api/pilot/profile'):
            b = json.loads(raw.decode('utf8') or '{}')
            return 200, PP.post(path, dict(b if isinstance(b, dict) else {}, slot=save))
    except ValueError as e:
        return 400, {'error': (str(e),)}
    return 404, {'error': ('Unknown request: %s', sub)}


def _menus(method, sub, query, raw, session):
    with LOCK:
        save = SESSIONS.get(session or '')
    if not save:
        return 401, {'error': ('Play the save from the OpenOrbit client first.',)}   # 401: the panel page reloads on a 403
    if sub == 'remote':
        return 200, {'pilot': auto_allowed(save)}
    if sub == 'pilot' or sub.startswith('pilot/'):
        return pilot(method, sub, query, raw, save)
    if not sub.startswith('game/'):
        return 404, {'error': ('Unknown request: %s', sub)}
    sub = sub[len('game/'):]
    if method == 'GET' and sub in MENU_GET:
        q = {k: v for k, v in query.items() if k in ('ship', 'last')}
        return channel(MENU_GET[sub], q, None, save)
    if method == 'POST' and sub in MENU_POST:
        route, fields = MENU_POST[sub]
        b = json.loads(raw.decode('utf8') or '{}')
        return channel(route, {}, {k: b.get(k) for k in fields} if isinstance(b, dict) else {}, save)
    return 404, {'error': ('Unknown request: %s', sub)}


class Handler(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'
    server_version = 'OpenOrbitGateway'

    def log_message(self, fmt, *args):
        pass

    def reply(self, code, obj):
        data = json.dumps(obj).encode('utf8')
        self.send_response(code)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def file(self, path, kind):
        try:
            with open(path, 'rb') as fh:
                data = fh.read()
        except OSError:
            return self.reply(404, {'error': 'plugin', 'message': 'This server has no client plugin.'})
        self.send_response(200)
        self.send_header('Content-Type', kind)
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def body(self):
        n = int(self.headers.get('Content-Length') or 0)
        if n > BODY_LIMIT:
            raise ValueError('body too large')
        return self.rfile.read(n) if n else b''

    def user(self):
        """The signed-in player (Authorization: Bearer <token>) or None."""
        a = self.headers.get('Authorization') or ''
        u = ACC.verify(CFG['secret'], a[7:]) if discord() and a.startswith('Bearer ') else None
        if u:
            ACC.seen(u)
        return u

    def images(self):
        """POST /api/images: a player's client sends the game images while the server has none."""
        n = int(self.headers.get('Content-Length') or 0)
        if GI.ready() or (discord() and not self.user()):
            self.rfile.read(min(n, 1 << 16))
            return (409, {'error': 'images', 'message': 'The server already has the game images.'}) if GI.ready() \
                else (401, {'error': 'login', 'message': 'Sign in with Discord first.'})
        try:
            count = GI.install_stream(self.rfile, n)
        except GI.ImageError as e:
            return 400, {'error': 'images', 'message': str(e)}
        except OSError as e:
            log('remote gateway: game images not saved: %r' % e)
            return 500, {'error': 'images', 'message': 'The game images could not be saved.'}
        log('remote gateway: game images received from a player (%d files)' % count)
        return 200, {'ok': True, 'files': count}

    def html(self, code, text):
        data = text.encode('utf8')
        self.send_response(code)
        self.send_header('Content-Type', 'text/html; charset=utf-8')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def route(self):
        u = urlparse(self.path)
        parts = u.path.lstrip('/').split('/', 1)
        if parts[0] in WEB:
            return self.forward(WEB[parts[0]], '/' + (parts[1] if len(parts) > 1 else '') + ('?' + u.query if u.query else ''))
        if u.path in ('/ws/game', '/ws/chat'):
            return self.websocket(GAME if u.path == '/ws/game' else CHAT)
        if u.path == '/menus' or u.path.startswith('/menus/'):
            return self.menus(u)
        try:
            if self.command == 'GET' and u.path == '/api/info':
                return self.reply(200, {'name': CFG['name'], 'client_version': client_version(), 'protocol': PROTOCOL,
                                        'password': bool(CFG['password']), 'plugin': plugin_sha(), 'login': 'discord' if discord() else None,
                                        'create': int(CFG['save_limit'] or 0) if discord() else 0, 'images': GI.ready()})
            if self.command == 'GET' and u.path == '/auth/discord/callback':
                return self.html(*callback({k: v[0] for k, v in parse_qs(u.query).items()}))
            if self.command == 'POST' and u.path == '/api/auth/start':
                if not discord():
                    return self.reply(404, {'error': 'login', 'message': 'Discord sign-in is off on this server.'})
                return self.reply(200, ACC.start(CFG['discord_id'], redirect_uri()))
            if self.command == 'POST' and u.path == '/api/auth/poll':
                out = ACC.poll(str(json.loads(self.body().decode('utf8') or '{}').get('state') or ''))
                return self.reply(404, {'error': 'state', 'message': 'This sign-in expired: start again.'}) if out is None else self.reply(200, out)
            if self.command == 'GET' and u.path == '/api/me':
                me = self.user()
                return self.reply(200, {'user': me}) if me else self.reply(401, {'error': 'login', 'message': 'Sign in with Discord first.'})
            if self.command == 'POST' and u.path in ('/api/save/rename', '/api/save/delete', '/api/save/create'):
                b = json.loads(self.body().decode('utf8') or '{}')
                fn = {'/api/save/rename': rename, '/api/save/delete': delete, '/api/save/create': create}[u.path]
                return self.reply(*fn(b if isinstance(b, dict) else {}, self.user()))
            if self.command == 'POST' and u.path == '/api/images':
                return self.reply(*self.images())
            if self.command == 'GET' and u.path == '/api/admin/recent':
                if not CFG['key'] or not secrets_equal(self.headers.get('X-Key') or '', CFG['key']):
                    return self.reply(403, {'error': 'key', 'message': 'Forbidden.'})
                return self.reply(200, {'recent': ACC.recent(), 'discord': discord()})
            if self.command == 'GET' and u.path == '/api/plugin':
                return self.file(PLUGIN, 'application/octet-stream')
            if self.command == 'GET' and u.path == '/api/saves':
                me = self.user()
                if discord() and not me:
                    return self.reply(401, {'error': 'login', 'message': 'Sign in with Discord first.'})
                return self.reply(200, {'saves': saves(me), 'user': me})
            if self.command == 'GET' and u.path == '/api/profile':
                return self.reply(*profile((parse_qs(u.query).get('session') or [''])[0]))
            if self.command == 'POST' and u.path in ('/api/join', '/api/leave'):
                b = json.loads(self.body().decode('utf8') or '{}')
                return self.reply(*(join(b, self.user()) if u.path == '/api/join' else leave(b)))
        except ValueError as e:
            return self.reply(400, {'error': 'request', 'message': str(e)})
        self.reply(404, {'error': 'path', 'message': 'Not found.'})

    do_GET = do_POST = do_PUT = do_HEAD = route

    def menus(self, u):
        """The panel's in-game menus for the OpenOrbit client (the module docstring)."""
        sub = u.path[len('/menus'):].lstrip('/')
        if sub.startswith('api/'):
            try:
                raw = self.body() if self.command == 'POST' else b''
                code, out = menus(self.command, sub[4:], {k: v[0] for k, v in parse_qs(u.query).items()}, raw, self.headers.get('X-Session'),
                                  self.headers.get('X-Lang'))
            except ValueError as e:
                code, out = 400, {'error': str(e)}
            return self.reply(code, out)
        name = sub or 'index.html'
        p = os.path.normpath(os.path.join(UI_DIR, name))
        if not p.startswith(UI_DIR + os.sep) or not os.path.isfile(p) or self.command not in ('GET', 'HEAD'):
            return self.reply(404, {'error': 'path', 'message': 'Not found.'})
        with open(p, 'rb') as fh:
            data = fh.read()
        if name == 'index.html':                      # the panel's page in its remote mode: no panel token, the menus only
            data = data.replace(b'{{BELIRTEC}}', b'').replace(b'<meta charset="utf-8">', b'<meta charset="utf-8">\n<meta name="remote-menus" content="1">')
        self.send_response(200)
        self.send_header('Content-Type', TYPES.get(os.path.splitext(p)[1], 'application/octet-stream'))
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', 'no-cache')
        self.end_headers()
        if self.command != 'HEAD':
            self.wfile.write(data)

    def forward(self, port, path):
        """The web login (web.py) on this computer, passed through: method, headers (cookies included) and body as they came."""
        try:
            data = self.body() if self.command in ('POST', 'PUT') else None
        except ValueError as e:
            return self.reply(400, {'error': 'request', 'message': str(e)})
        headers = {k: v for k, v in self.headers.items() if k.lower() not in HOP}
        req = Request('http://127.0.0.1:%d%s' % (port, path), data=data, headers=headers, method=self.command)
        try:
            r = OPENER.open(req, timeout=30)
        except HTTPError as e:
            r = e
        except (URLError, OSError) as e:
            return self.reply(502, {'error': 'web', 'message': "The web login can't be reached (%s)." % getattr(e, 'reason', e)})
        with r:
            content = r.read()
            self.send_response(r.status if hasattr(r, 'status') else r.code)
            for k, v in r.headers.items():
                if k.lower() not in HOP:
                    self.send_header(k, v)
            self.send_header('Content-Length', str(len(content)))
            self.end_headers()
            if self.command != 'HEAD':
                self.wfile.write(content)

    def websocket(self, target):
        key = self.headers.get('Sec-WebSocket-Key')
        if (self.headers.get('Upgrade') or '').lower() != 'websocket' or not key:
            return self.reply(400, {'error': 'websocket', 'message': 'WebSocket expected.'})
        try:
            tcp = socket.create_connection(target, timeout=10)
        except OSError:
            return self.reply(502, {'error': 'game', 'message': 'The game server is not open.'})
        tcp.settimeout(None)
        self.wfile.write(WS.handshake_response(key))
        self.wfile.flush()
        self.connection.settimeout(None)
        WS.bridge(WS.WebSocket(self.connection, client=False), tcp)
        self.close_connection = True


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def serve(ready=None):
    httpd = Server((CFG['address'], CFG['port']), Handler)
    if CFG['cert']:
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(CFG['cert'], CFG['keyfile'] or None)
        httpd.socket = ctx.wrap_socket(httpd.socket, server_side=True)
    log('remote gateway: %s://%s:%d (%d saves)' % ('https' if CFG['cert'] else 'http', CFG['address'], httpd.server_address[1],
                                                 len(saves())))
    if ready:
        ready(httpd)
    httpd.serve_forever()


if __name__ == '__main__':
    configure(sys.argv[1:])
    if not CFG['key']:
        sys.exit('remote gateway: the game server management key is missing (OO_GATEWAY key)')
    serve()
