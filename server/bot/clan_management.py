"""Clan management (user request 2026-10-31): the bot clan leader (and officers with the right) runs the clan like a real leader.
All of it goes through the game's clan requests (clan.Clan.handle), everything a player can do from the clan window:
  ranks          (fork 2026-12-19) a ladder of five ranks kept up by the leader or a member with the right to edit ranks: co-leader,
                 officer, veteran, member, recruit (names in the bot's language), each with more rights than the one below; a missing rank is
                 made again, drifted rights put back. Member roles: seniority, the leader's relation, level, activity; a newcomer gets the
                 recruit rank at once, whatever their level. In the player's clan a bot with the right only gives newcomers its lowest rank
  description    at founding and when the clan's identity changes (turned PvP, built a station, got full); refreshed now and then
  announcement   war, alliance, non-aggression, peace, payment, weekly target (clan news); mass mail during a war
  tax            0-5% depending on the budget need (it used to write 3-8% directly: the limit is clan.MAX_TAX)
  budget         treasury shares k['budget'] {ksi, payment, combat} (the rest is reserve): CBS if there is no station, war if at war
  payment        once a week, from the treasury to the period's top tax payers (with clan.payout_limit and a 10% cut)
  kicking        a member the leader holds a grudge against, or one with no contribution for a long time
  money          (fork 2026-12-19) a member short of credits for what it is saving for asks the clan in clan chat (ask_money); the leader or a
                 member whose rank has the payout right (the co-leader's has it) pays it from the treasury or says no (answer_money): trust,
                 seniority, contribution, the treasury and the weekly payout limit decide. In a player's clan the player, or a bot the player
                 gave a rank with the payout right
  handover       a leader who has lost interest leaves the clan to the officer they trust most; a clan down to one member is dissolved
The rule-based decision comes from society.clan_actions; in Advanced mode the agent does the same jobs with tools (agent_tools.py: clan_*).
The last times of each job are in the clan's record k['management'] (also written to clans.json)."""
import os, random, time

import clan as KL
from . import speech as SPC
from . import society as T

DAY = 86400
TIER_RIGHTS = (                                   # rank tier -> its rights (fork 2026-12-19: 0 co-leader, 1 officer, 2 veteran, 3 member, 4 recruit)
    ['hiremember', 'firemember', 'editranks', 'news', 'roundmail', 'tax', 'payout', 'diplo_start', 'diplo_end', 'diplo_war', 'battle_station_build',
     'battle_station_replace_module', 'battle_station_deflector'],
    ['hiremember', 'firemember', 'news', 'roundmail', 'diplo_start', 'battle_station_build', 'battle_station_replace_module',
     'battle_station_deflector'],
    ['hiremember', 'news', 'battle_station_replace_module', 'battle_station_deflector'],
    ['battle_station_replace_module'],
    [])
TIERS = len(TIER_RIGHTS)
CO_LEADER, OFFICER, VETERAN, MEMBER, RECRUIT = range(TIERS)
INTERVALS = {'rank': 600, 'rol': 3 * 3600, 'description': 3600, 'announcement': 900, 'tax': 6 * 3600, 'budget': 6 * 3600, 'payment': 7 * DAY,
          'kick': 12 * 3600, 'handover': 12 * 3600, 'target': 5 * DAY}


LOGO_FOLDER = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'panel', 'ui', 'images', 'clan_logo')


def logos():
    """Logo pool (Orders.md OP-017): names (without extension) of panel/ui/images/clan_logo/*.webp."""
    try:
        return sorted(f[:-5] for f in os.listdir(LOGO_FOLDER) if f.endswith('.webp'))
    except OSError:
        return []


def pick_logo(k):
    """A random logo from the pool that no other clan uses, for a bot clan without one (it returns to the pool when the clan dissolves) -> logo or None."""
    if k.get('logo'):
        return k['logo']
    with KL.LOCK:
        used = {c.get('logo') for c in KL.CLANS.values()}
        empty = [x for x in logos() if x not in used]
        if empty:
            k['logo'] = random.choice(empty)
    return k.get('logo')


def kl_of(b):
    return KL.Clan(T.profile(b), log=lambda *_: None)


def is_successful(out):
    return bool(out) and bool(out[0][1].get('success'))


def raw(b, state):
    """The template without its style (rank names: the bot's writing style must not break the "|" separator)."""
    k = SPC.TEMPLATES.get(state) or {}
    row = k.get(SPC.lang(b)) or k.get('en')
    return b.r.choice(row) if row else None


def save(k):
    return k.setdefault('management', {})


def is_due(k, job, now, interval=None):
    """If the job's time has come (and now marks it) -> True."""
    y = save(k)
    last = y.get(job, 0)
    if now - last < (interval if interval is not None else INTERVALS[job]):
        return False
    y[job] = now
    return True


def find_member(k, name):
    """A member (name lowercased, record) or (None, None): the name or the display name matches."""
    s = str(name or '').strip().lower()
    for a, u in k['members'].items():
        if s in (a, str(u.get('name', '')).lower()):
            return a, u
    return None, None


def find_rank(k, name):
    s = str(name or '').strip().lower()
    return next((r for r in k['ranks'] if r['name'].lower() == s), None)


def seniority_days(u, now):
    try:
        return (now - time.mktime(time.strptime(u.get('joined', ''), '%Y-%m-%d %H:%M:%S'))) / DAY
    except (ValueError, OverflowError):
        return 0.0


def info_summary(k, who=None):
    """The clan's state (the agent's observation): members and their ranks, treasury, tax, budget, diplomacy, applications."""
    now = time.time()
    ranks = {r['id']: r['name'] for r in k['ranks']}
    sorted_members = sorted(k['members'].items(), key=lambda uid_member: (uid_member[0] != k['leader'], -int(uid_member[1].get('level', 1))))
    row = ['Clan [%s] %s, leader %s, %d members, treasury %s credits, tax %d%%.' % (
        k['tag'], k['name'], (k['members'].get(k['leader']) or {}).get('name', k['leader']), len(k['members']), '{:,}'.format(int(k['treasury'])),
        int(k.get('tax') or 0))]
    b = k.get('budget') or {}
    if b:
        row.append('Budget shares of the treasury: station %d%%, payouts %d%%, war %d%%, the rest is reserve.' % (
            100 * b.get('cbs', 0), 100 * b.get('payment', 0), 100 * b.get('combat', 0)))
    row.append('Ranks: %s.' % (', '.join('%s (%s)' % (r['name'], ', '.join(r['rights']) or 'no rights') for r in k['ranks'])
                                 or 'none yet'))
    row.append('Members: %s.' % '; '.join('%s (lvl %s, %s, %d days%s)' % (
        u.get('name', a), u.get('level', 1), 'leader' if a == k['leader'] else ranks.get(u.get('rank', 0), 'no rank'), seniority_days(u, now),
        ', paid %s tax this week' % '{:,}'.format(int(u['contrib_period'])) if u.get('contrib_period') else '') for a, u in sorted_members[:20]))
    diplo = {1: 'alliance', 2: 'non-aggression pact', 3: 'war'}
    d = [diplo.get(x['type'], '?') + ' with ' + str((KL.CLANS.get(x['clan']) or {}).get('name', x.get('name', '?'))) for x in k['diplomacy']]
    if d:
        row.append('Diplomacy: %s.' % ', '.join(d))
    incoming = [r for r in k.get('diplomacy_requests', []) if r['to'] == k['id']]
    if incoming:
        row.append('Diplomacy offers waiting for your answer: %s.' % ', '.join('%s from %s' % (
            {0: 'peace', 1: 'alliance', 2: 'non-aggression'}.get(r['type'], '?'), (KL.CLANS.get(r['from_clan']) or {}).get('name', '?'))
            for r in incoming))
    if k.get('applications'):
        row.append('Applications: %s.' % ', '.join(str(x.get('name')) for x in k['applications'][:8]))
    row.append('Description: %s' % (' '.join(str(k.get('description') or '').split())[:200] or '(empty)'))
    return '\n'.join(row)


# ------------------------------------------------------------------------------------------------------------ jobs
def _tiers(k):
    """{rank id: tier} of the clan's ladder (ranks still there). Before 2026-12-19 the ladder had four tiers (0 officer ... 3 rookie):
    they move one tier down, under the co-leader."""
    y = save(k)
    if y.get('rank_tier') and y.get('rank_version', 1) < 2:
        y['rank_tier'] = {i: int(v) + 1 for i, v in y['rank_tier'].items()}
    y['rank_version'] = 2
    ids = {r['id'] for r in k['ranks']}
    return {int(i): int(v) for i, v in (y.get('rank_tier') or {}).items() if int(i) in ids}


def _rank_names(b, k):
    """Names for the five tiers in the bot's language, none already used by another rank of the clan."""
    four = [a.strip() for a in (raw(b, 'clan_ranks') or 'Officer|Veteran|Member|Recruit').split('|') if a.strip()][:4]
    four += ['Officer', 'Veteran', 'Member', 'Recruit'][len(four):]
    names = [raw(b, 'clan_rank_coleader') or 'Co-Leader'] + four
    taken = {r['name'].lower() for r in k['ranks']}
    out = []
    for n in names:
        m, i = n, 2
        while m.lower() in taken or m.lower() in (x.lower() for x in out):
            m, i = '%s %d' % (n, i), i + 1
        out.append(m[:30])
    return out


def setup_ranks(b, k, kl):
    """The ladder of five ranks (TIER_RIGHTS): the missing tiers are made (names in the bot's language), every tier's rights put back as
    they should be (a rank the clan made by hand, outside the ladder, is left as it is). -> whether anything changed."""
    tiers = _tiers(k)
    have = set(tiers.values())
    names = _rank_names(b, k)
    made = []
    for t in range(TIERS):
        if t in have or len(k['ranks']) >= 10:
            continue
        before = {r['id'] for r in k['ranks']}
        if is_successful(kl.handle('ClanNewRankRequest', {'newRank': names[t]})):
            rid = next((r['id'] for r in k['ranks'] if r['id'] not in before), None)
            if rid is not None:
                tiers[rid] = t
                made.append(names[t])
    save(k)['rank_tier'] = {str(i): t for i, t in tiers.items()}
    by_id = {r['id']: r for r in k['ranks']}
    order = sorted(tiers, key=lambda i: tiers[i])
    layout = [{'rankId': i, 'rankName': by_id[i]['name'], 'rights': TIER_RIGHTS[tiers[i]]} for i in order
              if sorted(by_id[i]['rights']) != sorted(TIER_RIGHTS[tiers[i]])]
    if layout:
        kl.handle('EditClanRanksRequest', {'ranks': layout})
    if order and [r['id'] for r in k['ranks'] if r['id'] in tiers] != order:
        with KL.LOCK:                                    # the clan window lists them from the top tier down
            k['ranks'] = [by_id[i] for i in order] + [r for r in k['ranks'] if r['id'] not in tiers]
        KL.changed(k)
    if made:
        b.event('clan_rank', name=', '.join(made))
    return bool(made or layout)


def _tier_rank(k, tier):
    """The id of the rank of that tier (or the closest one below it if missing, then above); 0 if there is none."""
    by_tier = {}
    for i, t in _tiers(k).items():
        by_tier.setdefault(t, i)
    for t in list(range(tier, TIERS)) + list(range(tier - 1, -1, -1)):
        if t in by_tier:
            return by_tier[t]
    return 0


def newcomers(k, kl, rid):
    """Members without a rank (or with one that no longer exists) get the rank rid at once, whatever their level -> how many."""
    ids = {r['id'] for r in k['ranks']}
    n = 0
    for a, u in list(k['members'].items()):
        if a == k['leader'] or int(u.get('rank', 0) or 0) in ids or not rid:
            continue
        if is_successful(kl.handle('EditClanMemberRequest', {'rankId': rid, 'memberId': int(u.get('uid', 0))})):
            n += 1
    return n


def assign_roles(y, b, k, kl, now):
    """Roles for members (fork 2026-12-19, five tiers): a co-leader (one, from 6 members) the leader trusts most and who has been there a
    week, officers (about 1/8) trusted and a few days old, veterans experienced (a few days and contributing, or well above the clan's
    level), members active for a day, recruits the newest. Newcomers without a rank get the recruit rank at once; at most three other
    changes per turn (so that not everyone is promoted at once)."""
    tiers = _tiers(k)
    if not tiers:
        return 0
    changed = newcomers(k, kl, _tier_rank(k, RECRUIT))
    avg = sum(int(u.get('level', 1)) for u in k['members'].values()) / max(1, len(k['members']))
    points = []
    for a, u in k['members'].items():
        if a == k['leader']:
            continue
        day = seniority_days(u, now)
        rel = b.memory.relation(u.get('name', a), now)
        lv = int(u.get('level', 1))
        p = 0.45 * min(1.0, day / 14.0) + 0.35 * rel + 0.2 * max(-1.0, min(1.0, (lv - avg) / 6.0))
        points.append((p + (0.1 if u.get('contrib_period') else 0), day, rel, lv, a, u))
    points.sort(key=lambda x: -x[0])
    officers = max(1, len(points) // 8)
    co_leader = len(points) >= 5
    moves = 0
    for i, (p, day, rel, lv, a, u) in enumerate(points):
        if co_leader and i == 0 and day >= 7 and rel >= 0.3:
            tier = CO_LEADER
        elif i < officers + co_leader and day >= 2 and rel >= 0.1:
            tier = OFFICER
        elif day >= 5 and p >= 0.35 or day >= 2 and lv >= avg + 3:
            tier = VETERAN
        elif day >= 1:
            tier = MEMBER
        else:
            tier = RECRUIT
        rid = _tier_rank(k, tier)
        if rid and int(u.get('rank', 0)) != rid:
            if is_successful(kl.handle('EditClanMemberRequest', {'rankId': rid, 'memberId': int(u.get('uid', 0))})):
                changed += 1
                moves += 1
                if moves >= 3:
                    break
    return changed


def lowest_rank(k):
    """The rank with the fewest rights (the last listed among equals): what a newcomer gets in a clan the bots do not run."""
    if not k['ranks']:
        return 0
    return min(reversed(k['ranks']), key=lambda r: len(r.get('rights') or ()))['id']


def write_description(b, k, kl, now, force=False):
    """The clan's description: its focus (PvP, PvE, station), rule, intake (minimum level or full). Redone when the clan's identity changes."""
    from . import clan_stations as CBA
    pvp = b.o('aggression') > 0.6 or any(d['type'] == 3 for d in k['diplomacy'])
    cbs = CBA.stations(k)
    full = KL.is_full(k, margin=2)
    signature = [pvp, bool(cbs), full]
    y = save(k)
    if not force and y.get('description_signature') == signature and now - y.get('description_time', 0) < b.r.uniform(4, 9) * DAY:
        return False
    avg = sum(int(u.get('level', 1)) for u in k['members'].values()) / max(1, len(k['members']))
    parts = [SPC.template(b, 'clan_description_focus_pvp' if pvp else 'clan_description_focus_pve', clan=k['name'], tag=k['tag'])]
    if cbs:
        parts.append(SPC.template(b, 'clan_description_focus_cbs', station=cbs[0]))
    if b.r.random() < 0.8:
        parts.append(SPC.template(b, 'clan_description_rules'))
    parts.append(SPC.template(b, 'clan_description_full') if full else SPC.template(b, 'clan_description_recruiting', level=max(1, int(avg * 0.6))))
    text = '\n'.join(p for p in parts if p)
    if not text or not is_successful(kl.handle('ChangeClanDescriptionRequest', {'desc': text[:2000]})):
        return False
    y.update(description_signature=signature, description_time=now)
    b.event('clan_description', now)
    return True


def announce(b, kl, state, **f):
    """Clan news (from the template) -> was it written."""
    text = SPC.template(b, state, **f)
    return bool(text) and is_successful(kl.handle('ClanAddNewsRequest', {'newsMessage': text}))


def bulk_mail(b, kl, state, **f):
    subject, text = SPC.template(b, state + '_subject', **f), SPC.template(b, state, **f)
    return bool(subject and text) and is_successful(kl.handle('ClanSendAllMessageRequest', {'subject': subject[:50], 'msgText': text}))


def announce_events(y, b, k, kl, now):
    """New developments in diplomacy (war, alliance, non-aggression, ended war) become news; when a war starts, mass mail to the members."""
    mgmt = save(k)
    seen = mgmt.setdefault('diplo_seen', {})
    current_time = {str(d['id']): d for d in k['diplomacy']}
    first = not seen and 'diplo_first' not in mgmt
    mgmt['diplo_first'] = True
    for i, d in current_time.items():
        if i in seen or first:
            continue
        name = (KL.CLANS.get(d['clan']) or {}).get('name', d.get('name', '?'))
        state = {1: 'clan_announce_alliance', 2: 'clan_announce_non_aggression', 3: 'clan_announce_war'}.get(d['type'])
        if state and announce(b, kl, state, clan=name) and d['type'] == 3 and KL.right(b.profile, 'roundmail'):
            bulk_mail(b, kl, 'clan_mail_war', clan=name)
    for i, d in seen.items():
        if i not in current_time and d.get('type') == 3:
            announce(b, kl, 'clan_announce_peace', clan=d.get('name', '?'))
    mgmt['diplo_seen'] = {i: {'type': d['type'], 'name': (KL.CLANS.get(d['clan']) or {}).get('name', d.get('name', '?'))}
                         for i, d in current_time.items()}


def set_budget(b, k, now, cbs=None, payment=None, combat=None):
    """Treasury shares (0-1; at most 0.9 in total, the rest is reserve). The ones not given are decided by state and personality: CBS
    share is high if there is no station, war if at war; a generous, low-ambition leader distributes more to members."""
    from . import clan_stations as CBA
    in_combat = any(d['type'] == 3 for d in k['diplomacy'])
    if cbs is None:
        cbs = (0.55 if not CBA.stations(k) else 0.3) * (0.7 + 0.6 * b.o('ambition')) if CBA.is_open() else 0.0
    if combat is None:
        combat = 0.25 if in_combat else 0.12 if b.o('aggression') > 0.6 else 0.04
    if payment is None:
        payment = 0.06 + 0.2 * b.o('sociability') * (1 - 0.6 * b.o('ambition'))
    pay = {'cbs': max(0.0, float(cbs)), 'payment': max(0.0, float(payment)), 'combat': max(0.0, float(combat))}
    top = sum(pay.values())
    if top > 0.9:
        pay = {a: v * 0.9 / top for a, v in pay.items()}
    with KL.LOCK:
        k['budget'] = {a: round(v, 3) for a, v in pay.items()}
    return k['budget']


def spendable(k, area):
    """The credits the budget sets aside for that area (the treasury's share)."""
    return int(k['treasury'] * float((k.get('budget') or {}).get(area, 0)))


def set_tax(b, k, kl, now, ratio=None):
    """Tax 0-5% (by request; not possible without the right): an ambitious leader keeps it high; raises it if money is short of the
    budget's goal (station), lowers it when the treasury is very full."""
    from . import clan_stations as CBA
    if ratio is None:
        ratio = 1 + round(3 * b.o('ambition'))
        if CBA.is_open() and CBA.need(k) > k['treasury']:
            ratio += 1
        if k['treasury'] > 50000000:
            ratio -= 2
    ratio = max(0, min(KL.MAX_TAX, int(ratio)))
    if int(k.get('tax') or 0) == ratio:
        return True
    return is_successful(kl.handle('ChangeClanTaxRequest', {'tax': ratio}))


def make_payout(b, k, kl, now):
    """Weekly payment: the budget's payment share goes to the period's top tax payers (at most 3), in proportion to their contribution;
    the period resets. The no-contribution counter of a member with no contribution grows (for kicking)."""
    pool = spendable(k, 'payment')
    contribution = sorted(((int(u.get('contrib_period', 0)), a, u) for a, u in k['members'].items() if u.get('contrib_period')), key=lambda x: -x[0])[:3]
    paid = []
    if pool >= 100000 and contribution:
        top = sum(x[0] for x in contribution)
        for multiplier, a, u in contribution:
            amount = min(int(pool * multiplier / top), KL.payout_limit(u, now))
            if amount >= 10000 and is_successful(kl.handle('PayoutClanRequest', {'amount': amount, 'payoutUserId': int(u.get('uid', 0)),
                                                                           'reason': 'top contributor'})):
                paid.append(u.get('name', a))
    with KL.LOCK:
        for a, u in k['members'].items():
            u['no_contribution'] = 0 if u.get('contrib_period') else int(u.get('no_contribution', 0)) + 1
            u['contrib_period'] = 0
    if paid:
        announce(b, kl, 'clan_announce_payout', names=', '.join(paid))
        b.event('clan_payout', now, names=paid)
    return paid


ASK_SEC = DAY                     # a member asks the clan for money at most this often
ASK_MIN, ASK_SHARE = 10000, 0.25    # the smallest sum asked; the most of the treasury one request may take
ANSWER_SEC = (60, 900)            # the leader answers after this long (reading the chat, thinking it over)


def ask_money(y, b, k, now):
    """A member (not the leader) short of credits for what it is saving for asks the clan for the missing sum in clan chat, now and then:
    it has been in the clan a day, it did not ask in the last ASK_SEC, the sum is at least ASK_MIN and at most ASK_SHARE of the treasury
    -> the request or None. The request waits in k['management']['money'] for answer_money."""
    a = b.name.lower()
    if a == k['leader'] or a not in k['members'] or now - b.k.get('clan_ask_t', 0) < ASK_SEC:
        return None
    if seniority_days(k['members'][a], now) < 1 or b.r.random() > 0.08 * (0.5 + b.o('sociability')) * (1.3 - b.o('frugality')):
        return None
    from .goals import shopping as SHOP
    goal = SHOP.candidate(b)[1]
    if not goal or goal[1] != 'C':
        return None
    need = int(goal[2] - b.k['credits'])
    if need < ASK_MIN or need > k['treasury'] * ASK_SHARE:
        return None
    b.k['clan_ask_t'] = now
    item = str(goal[3]).rsplit('_', 1)[-1].upper()
    r = {'name': b.name, 'amount': need, 'item': item, 't': now, 'answer_at': now + b.r.uniform(*ANSWER_SEC)}
    with KL.LOCK:
        save(k).setdefault('money', [])[:] = [x for x in save(k).get('money', []) if x['name'].lower() != a][-9:] + [r]
    y.speak(b, 'clan', SPC.template(b, 'clan_money_ask', amount='{:,}'.format(need), item=item), now=now)
    b.event('clan_money_ask', now, amount=need, item=item)
    return r


def answer_money(y, b, k, kl, now):
    """The leader (or a member with the payout right) answers the members' money requests once their time has come: yes if the member is
    trusted (no grudge), contributes or has been here a few days, and the treasury and the member's weekly payout limit allow it (the 10%
    payout fee on top, so the member gets the sum); otherwise no, said in clan chat. Requests older than two days are dropped. -> answered."""
    if not kl.right('payout', k):
        return 0
    asks = save(k).get('money') or []
    n = 0
    for r in list(asks):
        if now < r.get('answer_at', 0):
            continue
        asks.remove(r)
        if now - r['t'] > 2 * DAY:
            continue
        a, u = find_member(k, r['name'])
        if u is None:
            continue
        rel = b.memory.relation(u.get('name', a), now)
        gross = int(r['amount'] / (1 - KL.PAYOUT_FEE / 100.0)) + 1
        trusted = rel > -0.1 and (u.get('contrib_period') or seniority_days(u, now) >= 3 or rel >= 0.3)
        p = 0.35 + 0.4 * b.o('helpfulness') + 0.3 * rel - 0.3 * b.o('frugality') + (0.15 if u.get('contrib_period') else 0)
        ok = (trusted and gross <= k['treasury'] * ASK_SHARE * 1.2 and gross <= KL.payout_limit(u, now) and b.r.random() < p
              and is_successful(kl.handle('PayoutClanRequest', {'amount': gross, 'payoutUserId': int(u.get('uid', 0)),
                                                                'reason': 'request: %s' % r.get('item', '')})))
        y.speak(b, 'clan', SPC.template(b, 'clan_money_yes' if ok else 'clan_money_no', name=u.get('name', a),
                                        amount='{:,}'.format(r['amount'])), now=now)
        b.event('clan_money_paid' if ok else 'clan_money_refused', now, name=u.get('name', a), amount=r['amount'])
        if ok:
            b.memory.event(u.get('name', a), 'i_helped', now)
        n += 1
    return n


def kick(y, b, k, kl, now, name=None):
    """Kicking: the given member, or a (bot) member the leader holds a grudge against / with no contribution for three weeks; at most one per turn."""
    if name is None:
        candidate = None
        for a, u in k['members'].items():
            if a == k['leader']:
                continue
            rel = b.memory.relation(u.get('name', a), now)
            if rel <= -0.45 or (int(u.get('no_contribution', 0)) >= 3 and a in y.name_index and seniority_days(u, now) > 21):
                candidate = a
                break
        if candidate is None or b.r.random() > 0.5:
            return None
        name = candidate
    a, u = find_member(k, name)
    if u is None or not is_successful(kl.handle('DeleteClanMemberRequest', {'removeUserID': int(u.get('uid', 0))})):
        return None
    o = y.name_index.get(a)
    if o is not None:
        o.k['clan'] = None
        T.update(o)
    b.event('kicked_from_clan', now, name=u.get('name', a))
    return u.get('name', a)


def hand_over(y, b, k, kl, now, name=None):
    """Giving up leadership: to the given member or to the most trusted officer (else the most senior member). Very rare on its own: a
    low-ambition leader who has lost interest."""
    if name is None:
        if len(k['members']) < 3 or b.r.random() > 0.02 * (1.2 - b.o('ambition')) * (0.5 + b.mood['fatigue']):
            return None
        officer = {str(r) for r, v in _tiers(k).items() if v <= OFFICER}
        candidates = [(str(u.get('rank', 0)) in officer, b.memory.relation(u.get('name', a), now), seniority_days(u, now), a)
                   for a, u in k['members'].items() if a != k['leader']]
        if not candidates:
            return None
        name = max(candidates)[3]
    a, u = find_member(k, name)
    if u is None or a == k['leader'] or not is_successful(kl.handle('ChangeClanLeaderRequest', {'newLeaderId': int(u.get('uid', 0))})):
        return None
    b.event('resigned_leadership', now, name=u.get('name', a))
    return u.get('name', a)


def distribute(y, b, k, kl, now):
    """The leader dissolves a clan that has been down to one member for a week (rare)."""
    if len(k['members']) > 1 or seniority_days(k['members'].get(k['leader']) or {}, now) < 7 or b.r.random() > 0.1:
        return False
    if not is_successful(kl.handle('DeleteClanRequest', {})):
        return False
    b.k['clan'] = None
    T.update(b)
    b.event('disbanded_clan', now, clan=k['name'])
    from . import clan_stations as CBA
    CBA.sweep(y, now, force=True)                         # a bot's Clan has no cbs session (clan.delete's clan_disbanded): its station falls here
    return True


def weekly_goal(b, k, kl, now):
    """According to the budget's focus, the week's target becomes news (money for the station, grinding, PvP)."""
    from . import clan_stations as CBA
    budget = k.get('budget') or {}
    if CBA.is_open() and budget.get('cbs', 0) >= max(budget.get('combat', 0), 0.3) and not CBA.stations(k):
        return announce(b, kl, 'clan_announce_target_cbs')
    if budget.get('combat', 0) >= 0.2:
        return announce(b, kl, 'clan_announce_target_pvp')
    return announce(b, kl, 'clan_announce_target_farm')


def manage(y, b, k, kl, now):
    """Rule-based management (from society.clan_actions, in the social turn): each job at its own interval; the leader does everything, an officer as far as their rights go."""
    leader = k['leader'] == b.name.lower()
    ranks = leader or kl.right('editranks', k)            # fork: the leader, or a member with the right to edit ranks (a co-leader)
    if not leader and k['leader'] not in y.name_index:
        if ranks and is_due(k, 'newcomers', now, 600):     # the player's clan: its ranks stay the player's, newcomers get the lowest
            newcomers(k, kl, lowest_rank(k))
        if kl.right('payout', k):
            answer_money(y, b, k, kl, now)                # a bot the player gave the payout right answers the money requests too
        return                                            # an officer bot does not manage the player's clan (you are the leader)
    if ranks:
        if is_due(k, 'rank', now):
            setup_ranks(b, k, kl)
            newcomers(k, kl, _tier_rank(k, RECRUIT))      # a newcomer has a rank at once, whatever their level
        if is_due(k, 'rol', now):
            assign_roles(y, b, k, kl, now)
    if not leader and kl.right('payout', k):
        answer_money(y, b, k, kl, now)                    # fork: whoever holds the payout right answers the money requests, not only the leader
    if not leader and not kl.right('news', k):
        return
    if leader:
        if not k.get('logo') and pick_logo(k):
            KL.changed(k)                                 # logo to clans.json (the panel's Clans tab)
        if is_due(k, 'description', now):
            write_description(b, k, kl, now)
        if is_due(k, 'budget', now) or not k.get('budget'):
            set_budget(b, k, now)
        if is_due(k, 'tax', now):
            set_tax(b, k, kl, now)
        if is_due(k, 'payment', now) and seniority_days(k['members'].get(k['leader']) or {}, now) >= 6:
            make_payout(b, k, kl, now)
        if is_due(k, 'kick', now):
            kick(y, b, k, kl, now)
    if leader:
        answer_money(y, b, k, kl, now)                    # fork: members' money requests (the leader pays from the treasury)
        if is_due(k, 'handover', now) and (hand_over(y, b, k, kl, now) or distribute(y, b, k, kl, now)):
            return
    from . import clan_stations as CBA
    CBA.manage(y, b, k, kl, now)                            # Clan Battle Station: race, development, defense (with the right to build)
    if is_due(k, 'announcement', now):
        announce_events(y, b, k, kl, now)
    if is_due(k, 'target', now, INTERVALS['target'] * b.r.uniform(0.8, 1.4)):
        weekly_goal(b, k, kl, now)
