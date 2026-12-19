"""Accounts of the remote gateway (fork, user request 2026-12-20): players sign in with Discord, nothing about them is stored.

The OpenOrbit client asks for a sign-in (start: a random state), opens Discord's authorization page in the player's browser; Discord sends
the browser back to the gateway's callback (/auth/discord/callback) with a code; the gateway exchanges it for the Discord user (scope
identify: id and name only) and hands the client a signed token (sign; HMAC-SHA256 with the server's secret, 30 days), which the client
collects with poll. The token is the account: the server keeps no list of players. A save belongs to a Discord account when its slot.json
has "discord": {"id", "name"} (the admin links it on the panel's Manage page). Players who signed in recently are kept in memory only
(recent), so the admin can pick them when linking a save.
"""
import base64, hashlib, hmac, json, secrets, threading, time
from urllib.parse import urlencode
from urllib.request import Request, urlopen

AUTHORIZE = 'https://discord.com/oauth2/authorize'
TOKEN_URL = 'https://discord.com/api/oauth2/token'
ME_URL = 'https://discord.com/api/users/@me'
TOKEN_SEC = 30 * 86400
STATE_SEC = 600                    # a sign-in must be finished within 10 minutes
RECENT_MAX = 50
LOCK = threading.Lock()
STATES = {}                        # state -> {'t': started, 'user': None | {...}, 'token': None | str, 'error': None | str}
RECENT = {}                        # Discord id -> {'id', 'name', 't'}: signed in since the gateway started (memory only)


def _b64(b):
    return base64.urlsafe_b64encode(b).rstrip(b'=').decode()


def _unb64(s):
    return base64.urlsafe_b64decode(s + '=' * (-len(s) % 4))


def sign(secret, user, now=None):
    """{'id', 'name'} -> token."""
    body = _b64(json.dumps({'id': str(user['id']), 'name': str(user.get('name') or ''), 'exp': int((now or time.time()) + TOKEN_SEC)},
                           separators=(',', ':')).encode())
    return body + '.' + _b64(hmac.new(secret.encode(), body.encode(), hashlib.sha256).digest())


def verify(secret, token, now=None):
    """token -> {'id', 'name'} or None (forged, broken or expired)."""
    try:
        body, mac = str(token or '').split('.', 1)
        if not secret or not hmac.compare_digest(_b64(hmac.new(secret.encode(), body.encode(), hashlib.sha256).digest()), mac):
            return None
        d = json.loads(_unb64(body))
    except (ValueError, TypeError):
        return None
    if not isinstance(d, dict) or d.get('exp', 0) < (now or time.time()) or not d.get('id'):
        return None
    return {'id': str(d['id']), 'name': str(d.get('name') or '')}


def start(client_id, redirect):
    """A new sign-in -> {'state', 'url'} (the client opens url in the browser)."""
    now = time.time()
    state = secrets.token_urlsafe(24)
    with LOCK:
        for k in [k for k, v in STATES.items() if now - v['t'] > STATE_SEC]:
            del STATES[k]
        STATES[state] = {'t': now, 'token': None, 'user': None, 'error': None}
    return {'state': state, 'url': AUTHORIZE + '?' + urlencode({'client_id': client_id, 'response_type': 'code', 'redirect_uri': redirect,
                                                                  'scope': 'identify', 'state': state, 'prompt': 'none'})}


def _json(req):
    with urlopen(req, timeout=15) as r:
        return json.loads(r.read().decode('utf8'))


def discord_user(client_id, client_secret, redirect, code):
    """The code Discord gave the browser -> {'id', 'name'} (two requests to Discord; ValueError/OSError when it refuses)."""
    tok = _json(Request(TOKEN_URL, data=urlencode({'client_id': client_id, 'client_secret': client_secret, 'grant_type': 'authorization_code',
                                                   'code': code, 'redirect_uri': redirect}).encode(),
                        headers={'Content-Type': 'application/x-www-form-urlencoded', 'User-Agent': 'OpenOrbit (gateway, 1)'}))
    me = _json(Request(ME_URL, headers={'Authorization': 'Bearer %s' % tok['access_token'], 'User-Agent': 'OpenOrbit (gateway, 1)'}))
    return {'id': str(me['id']), 'name': me.get('global_name') or me.get('username') or str(me['id'])}


def pending(state):
    """Is this sign-in still waiting for Discord's answer?"""
    with LOCK:
        st = STATES.get(state or '')
        return st is not None and time.time() - st['t'] <= STATE_SEC and not st['token'] and not st['error']


def finish(state, user=None, error=None, secret=''):
    """The callback's outcome for this state -> False if the state is unknown or too old."""
    with LOCK:
        st = STATES.get(state or '')
        if st is None or time.time() - st['t'] > STATE_SEC:
            return False
        if user:
            st['user'], st['token'] = user, sign(secret, user)
        else:
            st['error'] = error or 'refused'
    if user:
        seen(user)
    return True


def poll(state):
    """-> {'pending': True} | {'token', 'user'} | {'error'} (the token is given once) | None for an unknown state."""
    with LOCK:
        st = STATES.get(state or '')
        if st is None:
            return None
        if st['token']:
            del STATES[state]
            return {'token': st['token'], 'user': st['user']}
        if st['error']:
            del STATES[state]
            return {'error': st['error']}
        return {'pending': True}


def seen(user):
    """A player signed in or used the gateway: kept in memory for the Manage page."""
    with LOCK:
        RECENT[user['id']] = {'id': user['id'], 'name': user.get('name') or '', 't': int(time.time())}
        for k in sorted(RECENT, key=lambda k: RECENT[k]['t'])[:-RECENT_MAX]:
            del RECENT[k]


def recent():
    with LOCK:
        return sorted(RECENT.values(), key=lambda u: -u['t'])
