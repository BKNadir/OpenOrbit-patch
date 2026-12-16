"""Each save's own pilot id (player request: the saves all had the seed's 100000001, so the Hall of Fame could not tell them apart). A new
save (panel/profile_tool.py new) and a copy (panel/saves.py duplicate) take the next id: one more than the highest of the save slots, from
FIRST. The profile's own id is written in several places (pilot.userId, account history, auction bids, clan membership, mail): renumber()
changes all of them. Standard library only: the panel imports it too."""
import json, os

FIRST = 100000001                 # the seed's id (data/defaults/login.json): the first save keeps it
BOT_FROM = 1800000000             # bot ids start here (bot/state.BOT_UID_BASE): a pilot id stays below


def ids(root):
    """The pilot ids of the save slots in root (<root>/<slot>/profile.json): {slot: id}. A missing or broken file is skipped."""
    out = {}
    try:
        slots = sorted(os.listdir(root))
    except OSError:
        return out
    for slot in slots:
        try:
            with open(os.path.join(root, slot, 'profile.json'), encoding='utf8') as fh:
                uid = json.load(fh)['pilot']['userId']
        except (OSError, ValueError, KeyError, TypeError):
            continue
        if isinstance(uid, int) and not isinstance(uid, bool) and uid < BOT_FROM:
            out[slot] = uid
    return out


def next_id(root, skip=()):
    """The id for a new save in root: one more than the highest there (FIRST when there is none). skip: slots left out (the new one)."""
    used = [uid for slot, uid in ids(root).items() if slot not in skip]
    return max(used) + 1 if used else FIRST


def renumber(o, old, new):
    """o with every whole number equal to old (the profile's own id) replaced by new; booleans and other values are kept."""
    if isinstance(o, dict):
        return {k: renumber(v, old, new) for k, v in o.items()}
    if isinstance(o, list):
        return [renumber(v, old, new) for v in o]
    return new if type(o) is int and o == old else o
