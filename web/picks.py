"""Organizers' picks: the proposals each organizer wants to see in the final schedule.

One JSON file per organizer in <data>/picks/ (the data folder: the lists are internal to the devroom),
written by enrichment/picks_intake.py from the text the organizer sent. This module only reads the
files and builds the part of /api/data that the Picks tab draws.

A file looks like this (only "organizer" and "items" are required; times are optional):

    {"format": 1, "organizer": "Name as on the organizers list", "received": "2026-12-04",
     "source": "<id>.txt",                      # the text as sent, in the same folder
     "blocks": [{"n": 1, "title": "...", "start": "09:00", "end": "11:00"}],
     "items": [{"code": "ABC123", "as_sent": "...", "block": 1, "start": "09:05", "minutes": 15,
                "own_score": "9.5-10", "matched_by": "title", "lightning": false, "fixed": null,
                "combined": 1}],                # same number = these talks share one slot on the list
     "alternates": [{"code": "DEF456", "for": "ABC123", "as_sent": "..."},
                    {"code": "GHI789", "block": 1, "minutes": 20, "as_sent": "..."},      # a reserve for a session
                    {"code": "JKL012", "block": 2, "aside": true, "note": "...", "as_sent": "..."}],   # named in brackets
     "other_lines": [{"kind": "break", "title": "Lunch", "start": "13:00", "minutes": 35},
                     {"kind": "repeat", "code": "ABC123", "title": "...", "start": "16:05", "minutes": 20}],
     "unmatched": [{"as_sent": "...", "reason": "...", "block": 4, "start": null, "minutes": null}],
     "decisions": [{"date": "2026-12-06", "by": "Name", "text": "Session 6 holds lightning talks, all of them."}]}

The files say what the organizer wrote. Two things are worked out here, and marked "derived":
  - talks that share a slot ("A combined with B") split its minutes evenly;
  - talks without a time in a session that has one (a session of lightning talks) share what the session has left.
Both are cut on the 5-minute grid of the schedule and run back to back; a lightning talk gets 10 minutes at most.
A reserve that is also on the list (as a lightning talk, say) counts as a pick; any other alternate does not.
"aside" is a talk the list names in brackets, "(- Title [only here to hear what you think])": shown where it
stands with the sender's remark ("note"), and not a pick.
"repeat" is a talk the list names a second time: one vote, and the second slot stays open.
"decisions" says where the file departs from the text as sent, and who said so: a question the text left
open and somebody answered afterwards. They are shown on the list's page, apart from the sender's own note.

Only proposals of the track are served: a line that points anywhere else is listed as unmatched.
A broken file is reported in "warnings" and skipped; it never takes the browser down.
"""
import json
import os
import re
import sys

ASKED = 30                      # how many proposals every organizer was asked to name
FIXED_THEMES = {"opening"}      # part of every schedule: on a list it is a line of the plan, not a vote
MATCHED_BY = ("code", "url", "title", "speaker", "content")
GRID = 5                        # minutes: shared slots are split on the grid of the schedule
LIGHTNING_MAX = 10              # minutes: a lightning talk without a length of its own gets no more than this
_TIME = re.compile(r"([01]?\d|2[0-3]):([0-5]\d)")


def slug(name):
    return re.sub(r"[^a-z0-9]+", "-", str(name or "").lower()).strip("-")


def folder(data_dir):
    return os.path.join(data_dir, "picks")


def _hhmm(v):
    m = _TIME.fullmatch(str(v or "").strip())
    return f"{int(m.group(1)):02d}:{m.group(2)}" if m else None


def _mins(hhmm):
    return int(hhmm[:2]) * 60 + int(hhmm[3:])


def _fmt(minutes):
    return "%02d:%02d" % divmod(max(0, min(minutes, 1439)), 60)


def _share(window, n):
    """Minutes for each of n talks that share a window, on the grid."""
    return max(GRID, window // n // GRID * GRID)


def _text(v, n=400):
    return re.sub(r"\s+", " ", v).strip()[:n] if isinstance(v, str) else ""


def track_organizers(data_dir, track):
    """The organizers of the track, in the order of the organizers file: [{id, name, aliases}]."""
    try:
        with open(os.path.join(data_dir, "organizers.json"), encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return []
    out, seen = [], set()
    for room in data.get("devrooms") or []:
        if room.get("track") != track:
            continue
        for pid in room.get("people") or []:
            p = (data.get("people") or {}).get(pid)
            if p and pid not in seen:
                seen.add(pid)
                out.append({"id": pid, "name": p.get("name") or pid, "aliases": list(p.get("aliases") or [])})
    return out


def _names(o):
    return {str(x).casefold().strip() for x in [o["id"], o["name"], *o.get("aliases", [])] if x}


def find_organizer(who, organizers):
    key = str(who or "").casefold().strip()
    if not key:
        return None
    for o in organizers:
        if key in _names(o) or slug(key) == o["id"]:
            return o
    return None


def read(path):
    """One list file as a dict, or raise ValueError with a message a person can act on."""
    try:
        with open(path, encoding="utf-8") as fh:
            d = json.load(fh)
    except OSError as e:
        raise ValueError(f"cannot be read ({e.strerror})")
    except ValueError as e:
        raise ValueError(f"is not valid JSON ({e})")
    if not isinstance(d, dict) or not isinstance(d.get("items"), list):
        raise ValueError("has no list of items")
    if not _text(d.get("organizer")):
        raise ValueError("does not say whose list it is")
    return d


def build_list(d, fid, subs, speakers, organizers, text=None):
    """Clean one list. subs: {code: {title, speakers, theme}}; speakers: {code: {name, research}}."""
    warn = []
    org = find_organizer(d.get("organizer"), organizers)
    name = org["name"] if org else _text(d.get("organizer"), 80)
    if not org:
        warn.append(f"{name} is not on the organizers list of this track")
    mine = _names(org) if org else {name.casefold()}

    def ties(code):          # is the picker a speaker of this talk, or a colleague of one?
        own = colleague = False
        for sp in subs[code].get("speakers") or []:
            p = speakers.get(sp) or {}
            t = ((p.get("research") or {}).get("ties")) or {}
            if str(p.get("name") or "").casefold().strip() in mine or str(t.get("organizer") or "").casefold().strip() in mine:
                own = True
            elif any(str(c).casefold().strip() in mine for c in t.get("colleagues") or []):
                colleague = True
        return own, colleague

    blocks = []
    for b in d.get("blocks") or []:
        if isinstance(b, dict) and b.get("n") is not None:
            blocks.append({"n": b["n"], "title": _text(b.get("title"), 160), "start": _hhmm(b.get("start")), "end": _hhmm(b.get("end"))})
    block_ns = {b["n"] for b in blocks}

    def place(x):            # where a line stands in the plan: its session, and its slot if it has one
        m = x.get("minutes")
        return {"block": x.get("block") if x.get("block") in block_ns else None, "start": _hhmm(x.get("start")),
                "minutes": m if isinstance(m, int) and not isinstance(m, bool) and 1 <= m <= 240 else None}

    items, unmatched, seen = [], [], set()
    for u in d.get("unmatched") or []:
        if isinstance(u, dict) and _text(u.get("as_sent")):
            unmatched.append({"as_sent": _text(u["as_sent"]), "reason": _text(u.get("reason"), 200) or "no proposal found for this line", **place(u)})
    for it in d["items"]:
        if not isinstance(it, dict):
            continue
        code, sent = it.get("code"), _text(it.get("as_sent")) or _text(it.get("title"))
        if code not in subs:
            unmatched.append({"as_sent": sent or str(code or "?")[:40], **place(it),
                              "reason": "not a proposal of this track (withdrawn, moved, or matched wrongly)" if code else "no proposal found for this line"})
            continue
        if code in seen:
            warn.append(f"{code} is on the list twice; the second line is ignored")
            continue
        seen.add(code)
        m = it.get("minutes")
        fixed = _text(it.get("fixed"), 40) or ("opening" if subs[code].get("theme") in FIXED_THEMES else "")
        own, colleague = ties(code)
        items.append({
            "code": code, "as_sent": sent, "block": it.get("block") if it.get("block") in block_ns else None,
            "start": _hhmm(it.get("start")), "minutes": m if isinstance(m, int) and not isinstance(m, bool) and 1 <= m <= 240 else None,
            "own_score": _text(str(it["own_score"]), 20) if it.get("own_score") not in (None, "") else None,
            "matched_by": it.get("matched_by") if it.get("matched_by") in MATCHED_BY else "title",
            "lightning": bool(it.get("lightning")), "note": _text(it.get("note"), 300),
            "fixed": fixed or None, "counted": not fixed, "own": own, "colleague": colleague,
            "derived": False, "slot": None, "with": [], "reserve": None,
            "_g": it.get("combined") if isinstance(it.get("combined"), (int, str)) and not isinstance(it.get("combined"), bool) else None,
        })

    other = []
    for o in d.get("other_lines") or []:
        if isinstance(o, dict) and _hhmm(o.get("start")) and isinstance(o.get("minutes"), int) and 0 < o["minutes"] <= 240:
            kind = o.get("kind") if o.get("kind") in ("break", "closing", "repeat") else "break"
            if kind == "repeat" and o.get("code") not in seen:
                continue                 # a second mention of a talk that is not on the list (any more)
            other.append({"kind": kind, "title": _text(o.get("title"), 120) or "Break", "start": _hhmm(o["start"]), "minutes": o["minutes"],
                          "code": o["code"] if kind == "repeat" else None})

    # several talks in one slot ("A combined with B"): the list has one time for all of them
    groups = {}
    for x in items:
        if x["_g"] is not None:
            groups.setdefault(x["_g"], []).append(x)
    for g in groups.values():
        if len(g) < 2 or not (g[0]["start"] and g[0]["minutes"]):
            continue
        slot = {"start": g[0]["start"], "minutes": g[0]["minutes"], "n": len(g)}
        each, t0 = _share(slot["minutes"], len(g)), _mins(slot["start"])
        for i, x in enumerate(g):
            x.update({"start": _fmt(t0 + i * each), "minutes": each, "derived": True, "slot": slot, "with": [y["code"] for y in g if y is not x]})
    # talks without a time in a session that has one (lightning talks): they share what the session has left
    for b in blocks:
        loose = [x for x in items if x["block"] == b["n"] and not x["start"]]
        if not loose or not (b["start"] and b["end"]):
            continue
        t0, t1 = _mins(b["start"]), _mins(b["end"])
        t0 = max([t0] + [_mins(x["start"]) + x["minutes"] for x in items if x["block"] == b["n"] and x["start"] and x["minutes"]])
        t1 = min([t1] + [_mins(o["start"]) for o in other if o["kind"] != "repeat" and t0 < _mins(o["start"]) < t1])      # up to the closing
        free = [x for x in loose if not x["minutes"]]
        left = t1 - t0 - sum(x["minutes"] or 0 for x in loose)
        if t1 <= t0 or (free and left <= 0):
            continue
        each = _share(left, len(free)) if free else 0
        slot = {"start": _fmt(t0), "minutes": t1 - t0, "n": len(loose)}
        for x in loose:
            x.update({"start": _fmt(t0), "minutes": x["minutes"] or (min(each, LIGHTNING_MAX) if x["lightning"] else each), "derived": True, "slot": slot})
            t0 += x["minutes"]
    for x in items:
        del x["_g"]

    alternates = []
    for a in d.get("alternates") or []:
        if not isinstance(a, dict):
            continue
        blk = a.get("block") if a.get("block") in block_ns else None        # a reserve for a session, not a swap for one talk
        aside = bool(a.get("aside"))        # named in brackets ("(- Title [why])"): where it stands on the list, and not a pick
        if a.get("code") not in subs:
            unmatched.append({"as_sent": _text(a.get("as_sent")) or str(a.get("code") or "?")[:40],
                              "reason": ("in brackets" if aside else "alternate") + ": not a proposal of this track",
                              "block": blk if aside else None, "start": None, "minutes": None})
        elif a["code"] in seen and (blk is None or aside):
            warn.append(f"{a['code']} is both a pick and {'named in brackets' if aside else 'an alternate'}; it counts as a pick")
        elif not any(x["code"] == a["code"] for x in alternates):
            own, colleague = ties(a["code"])
            m = a.get("minutes")
            alternates.append({"code": a["code"], "for": a.get("for") if a.get("for") in seen else None, "block": blk,
                               "minutes": m if isinstance(m, int) and not isinstance(m, bool) and 1 <= m <= 240 else None,
                               "as_sent": _text(a.get("as_sent")), "own": own, "colleague": colleague, "picked": a["code"] in seen,
                               "aside": aside, "note": _text(a.get("note"), 300)})
            if a["code"] in seen:        # on the list anyway: the item says which session it stands by for
                next(x for x in items if x["code"] == a["code"])["reserve"] = blk

    timed = [x for x in items if x["start"] and x["minutes"]]
    day = None
    if timed:
        ends = [_mins(x["start"]) + x["minutes"] for x in timed] + [_mins(o["start"]) + o["minutes"] for o in other]
        starts = [_mins(x["start"]) for x in timed] + [_mins(o["start"]) for o in other]
        day = {"start": _fmt(min(starts)), "end": _fmt(max(ends))}
    decisions = []
    for x in d.get("decisions") or []:
        x = x if isinstance(x, dict) else {"text": x}
        if _text(x.get("text"), 400):
            when = str(x.get("date") or "")
            decisions.append({"date": when if re.fullmatch(r"\d{4}-\d{2}-\d{2}", when) else None,
                              "by": _text(x.get("by"), 80), "text": _text(x.get("text"), 400)})
    return {
        "id": fid, "organizer": {"id": org["id"] if org else slug(name) or fid, "name": name, "known": bool(org)},
        "received": _text(d.get("received"), 10) if re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(d.get("received") or "")) else None,
        "note": _text(d.get("note"), 600), "decisions": decisions, "text": text,
        # a day plan needs a time and a length for every talk; anything less is a plain list
        "timed": bool(timed) and len(timed) == len(items), "day": day,
        "blocks": blocks, "items": items, "alternates": alternates, "other": other, "unmatched": unmatched,
        "n": sum(1 for x in items if x["counted"]), "warnings": warn,
    }


def view(subs, speakers, data_dir, track):
    """Everything the Picks tab needs. subs: the track's submissions as [{code, title, speakers, theme}]."""
    by_code = {s["code"]: s for s in subs}
    organizers = track_organizers(data_dir, track)
    out = {"lists": [], "waiting": [], "organizers": len(organizers), "asked": ASKED, "warnings": []}
    d = folder(data_dir)
    for fn in sorted(os.listdir(d)) if os.path.isdir(d) else []:
        if not fn.endswith(".json"):
            continue
        fid = fn[:-5]
        try:
            raw = read(os.path.join(d, fn))
            text = None
            src = os.path.basename(str(raw.get("source") or ""))      # a file name, never a path
            if src and not src.endswith(".json") and os.path.isfile(os.path.join(d, src)):
                with open(os.path.join(d, src), encoding="utf-8", errors="replace") as fh:
                    text = fh.read(60_000)
            lst = build_list(raw, fid, by_code, speakers, organizers, text)
        except Exception as e:      # one broken file must not hide the other lists
            out["warnings"].append(f"picks/{fn} {e}" if isinstance(e, ValueError) else f"picks/{fn}: {type(e).__name__}: {e}")
            continue
        if any(x["organizer"]["id"] == lst["organizer"]["id"] for x in out["lists"]):
            out["warnings"].append(f"picks/{fn}: a second list for {lst['organizer']['name']}; only the first one is used")
            continue
        out["warnings"] += [f"{lst['organizer']['name']}: {w}" for w in lst.pop("warnings")]
        out["lists"].append(lst)
    out["lists"].sort(key=lambda x: (x["received"] or "9999", x["organizer"]["name"].casefold()))
    have = {x["organizer"]["id"] for x in out["lists"]}
    out["waiting"] = [{"id": o["id"], "name": o["name"]} for o in organizers if o["id"] not in have]
    return out


if __name__ == "__main__":      # a quick look from the shell: python3 web/picks.py [--json]
    import sqlite3
    sys.path.insert(1, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    import settings             # settings.py: config.env, and where the data folder is
    data, trk = settings.DATA, settings.TRACK
    db = sqlite3.connect(f"file:{os.path.join(data, 'pretalx.db')}?mode=ro", uri=True)
    try:                        # the opening is part of every plan and no pick: the themes say which talk it is
        import schedule
        theme = {c: t.get("theme") for c, t in schedule.themes()["talks"].items()}
    except Exception:
        theme = {}
    rows = [{"code": c, "title": t, "speakers": [r[0] for r in db.execute("SELECT speaker FROM submission_speakers WHERE submission=?", (c,))], "theme": theme.get(c)}
            for c, t in db.execute("SELECT code, title FROM submissions WHERE track=?", (trk,))]
    names = {c: {"name": n} for c, n in db.execute("SELECT code, name FROM speakers")}
    v = view(rows, names, data, trk)
    if "--json" in sys.argv:
        json.dump(v, sys.stdout, indent=1, ensure_ascii=False)
    else:
        for x in v["lists"]:
            asides = sum(1 for a in x["alternates"] if a["aside"])
            res = sum(1 for a in x["alternates"] if a["block"] is not None and not a["aside"])
            short = sum(1 for i in x["items"] if i["counted"] and (i["lightning"] or i["with"]))
            used = len({i["block"] for i in x["items"] if i["block"] is not None})
            print(f"{x['organizer']['name']}: {x['n']} picks{f' ({short} in short slots)' if short else ''}, {len(x['alternates']) - res - asides} alternate(s), "
                  f"{f'{res} reserve(s), ' if res else ''}{f'{asides} in brackets (not counted), ' if asides else ''}{len(x['unmatched'])} unmatched"
                  f"{', day plan ' + x['day']['start'] + '-' + x['day']['end'] if x['timed'] else f', {used} sessions without times' if used > 1 else ''}")
        print(f"{len(v['lists'])} of {v['organizers']} lists; waiting for: {', '.join(o['name'] for o in v['waiting']) or 'nobody'}")
        for w in v["warnings"]:
            print("warning:", w)
