"""Theme clustering, requested-duration parsing and the local schedule draft.

The schedule is a planning artefact that lives only on this VM (annotations.db);
nothing is ever written back to Pretalx.
"""
import datetime as dt
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if ROOT not in sys.path:
    sys.path.insert(1, ROOT)
import settings  # noqa: E402  (settings.py: config.env, and where the data folder is)

THEMES_FILE = settings.THEMES   # <data>/themes.json; without it every talk is unthemed (see enrichment/themes.example.json)

# lightning_minutes: the length of every talk in a session marked "lightning" (packed, no changeover inside)
DAY_DEFAULT = {"date": "2027-01-31", "start": "09:00", "end": "18:00", "gap": 5,
               "default_minutes": 20, "lightning_minutes": 5, "room": ""}

# ---------------------------------------------------------------- themes
_cache = {"mtime": None, "data": None}


def themes():
    """Theme definitions + curated assignments (reloaded when the file changes)."""
    try:
        m = os.path.getmtime(THEMES_FILE)
    except OSError:
        return {"defs": [], "talks": {}, "kw": {}, "sessions": []}
    if _cache["mtime"] != m:
        raw = json.load(open(THEMES_FILE, encoding="utf-8"))
        defs, talks, kw = [], {}, {}
        for i, t in enumerate(raw.get("themes", [])):
            defs.append({"id": t["id"], "name": t["name"], "color": t.get("color") or "#64748b", "order": i,
                         "default_minutes": t.get("default_minutes")})
            for rank, (code, topic) in enumerate(t.get("talks", [])):
                talks[code] = {"theme": t["id"], "topic": topic, "rank": rank}
            if t.get("keywords"):
                kw[t["id"]] = [re.compile(k, re.I) for k in t["keywords"]]
        _cache.update(mtime=m, data={"defs": defs, "talks": talks, "kw": kw, "sessions": raw.get("sessions") or []})
    return _cache["data"]


def classify(code, title, abstract, description):
    th = themes()
    if code in th["talks"]:
        return dict(th["talks"][code], auto=False)
    scores = {}
    for tid, pats in th["kw"].items():
        s = 0
        for p in pats:
            s += 3 * len(p.findall(title or "")) + len(p.findall(abstract or "")) + 0.5 * len(p.findall(description or ""))
        if s:
            scores[tid] = s
    if not scores:
        return {"theme": None, "topic": None, "rank": 999, "auto": True}
    return {"theme": max(scores, key=scores.get), "topic": None, "rank": 999, "auto": True}


# ---------------------------------------------------- requested duration
_KW = r"(?:duration|length|slot|request\w*|prefer\w*|propos\w*|planned|expect\w*|written for|timeline|happy with|desired)"
_NUM = r"(\d{1,2})\s*(?:(?:-|–|to|or)\s*(\d{1,2})\s*)?(?:-\s*)?min"
_PATTERNS = [
    re.compile(_KW + r"[^.\n]{0,45}?\b" + _NUM, re.I),
    re.compile(r"\b(\d{1,2})[- ]min(?:ute)?s?\s+(?:talk|slot|session|presentation|version)", re.I),
    re.compile(r"\b(\d{1,2})\s*min(?:ute)?s?\s+(?:plus|including|incl\.?|with)\s+(?:q\s*&\s*a|questions)", re.I),
]


def requested_minutes(notes, abstract, description):
    """Best guess of the talk length the speaker asked for (CfP asks for 10/20/40 min).
    Takes the first length mentioned in a duration-ish phrase, so "20 min (preferred)
    or 10 if needed" gives 20."""
    for field, text in (("notes", notes), ("abstract", abstract), ("description", description)):
        if not text:
            continue
        hits = [(m.start(1), int(m.group(1)), m) for p in _PATTERNS for m in p.finditer(text)
                if 5 <= int(m.group(1)) <= 60]
        if hits:
            _, n, m = min(hits, key=lambda h: h[0])
            a, b = max(0, m.start() - 20), min(len(text), m.end() + 50)
            snip = re.sub(r"\s+", " ", text[a:b]).strip()
            return n, f"{field}: …{snip}…"
    return None, None


# ---------------------------------------------------------- the draft doc
def _mins(hhmm):
    h, m = hhmm.split(":")
    return int(h) * 60 + int(m)


def default_doc(subs):
    """Skeleton day: opening + one session per theme pair, empty slots shared out evenly."""
    th = themes()
    day = dict(DAY_DEFAULT)
    codes = {s["code"] for s in subs}
    known = {d["id"] for d in th["defs"]}
    sessions = th["sessions"] or [{"title": d["name"], "themes": [d["id"]]} for d in th["defs"]]
    items = []
    for i, sess in enumerate(sessions):
        ids = [x for x in sess.get("themes", []) if x in known]
        items.append({"id": f"b{i}", "kind": "block", "title": sess.get("title") or "", "themes": ids,
                      "capacity": 0, "talks": []})
    # the opening talk(s) go straight into the opening session
    for it in items:
        if "opening" in it["themes"]:
            it["talks"] = [c for c, t in th["talks"].items() if t["theme"] == "opening" and c in codes]
            it["capacity"] = len(it["talks"])
    used = sum((5 + day["gap"]) * it["capacity"] for it in items)
    per = day["default_minutes"] + day["gap"]
    slots = max(0, (_mins(day["end"]) - _mins(day["start"]) - used + day["gap"]) // per)
    rest = [it for it in items if "opening" not in it["themes"]]
    for k, it in enumerate(rest):
        it["capacity"] = slots // len(rest) + (1 if k < slots % len(rest) else 0)
    return {"day": day, "items": items, "minutes": {}, "themes": {}, "flush": []}


class Invalid(ValueError):
    pass


def _s(v, n):
    return str(v if v is not None else "")[:n]


def validate(doc, codes, theme_ids):
    """Return a cleaned copy of a schedule doc or raise Invalid."""
    if not isinstance(doc, dict):
        raise Invalid("doc must be an object")
    d = doc.get("day") or {}
    day = dict(DAY_DEFAULT)
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(d.get("date", ""))):
        day["date"] = d["date"]
    for k in ("start", "end"):
        if re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", str(d.get(k, ""))):
            day[k] = d[k]
    for k, lo, hi in (("gap", 0, 60), ("default_minutes", 5, 120), ("lightning_minutes", 1, 30)):
        if isinstance(d.get(k), int) and lo <= d[k] <= hi:
            day[k] = d[k]
    day["room"] = _s(d.get("room"), 80)
    items, seen = [], set()
    raw_items = doc.get("items") or []
    if not isinstance(raw_items, list) or len(raw_items) > 120:
        raise Invalid("bad items")
    for it in raw_items:
        if not isinstance(it, dict):
            raise Invalid("bad item")
        iid = _s(it.get("id"), 40) or f"i{len(items)}"
        if it.get("kind") == "break":
            m = it.get("minutes")
            if not isinstance(m, int) or not 0 < m <= 240:
                raise Invalid("bad break length")
            items.append({"id": iid, "kind": "break", "title": _s(it.get("title"), 120) or "Break", "minutes": m})
            continue
        if it.get("kind") != "block":
            raise Invalid("unknown item kind")
        talks = it.get("talks") or []
        if not isinstance(talks, list):
            raise Invalid("bad talks")
        # Talks that left the track (or duplicates) are dropped rather than rejected, so a
        # sync that removes a proposal never blocks saving the plan.
        talks = [c for c in talks if isinstance(c, str) and c in codes and not (c in seen or seen.add(c))]
        cap = it.get("capacity", len(talks))
        if not isinstance(cap, int) or cap < 0 or cap > 100:
            raise Invalid("bad capacity")
        ths = it.get("themes") or []
        if not isinstance(ths, list):
            raise Invalid("bad themes")
        ths = [t for t in dict.fromkeys(ths) if t in theme_ids][:12]
        block = {"id": iid, "kind": "block", "title": _s(it.get("title"), 120), "themes": ths,
                 "note": _s(it.get("note"), 500), "capacity": max(cap, len(talks)), "talks": list(talks)}
        # A lightning session: its talks all have day.lightning_minutes and follow each other without
        # a changeover. False is kept too: it says that the title is not to decide (see schedule.js).
        if isinstance(it.get("lightning"), bool):
            block["lightning"] = it["lightning"]
        items.append(block)
    minutes = {}
    for c, m in (doc.get("minutes") or {}).items():
        if c in codes and isinstance(m, int) and 1 <= m <= 240:
            minutes[c] = m
    tho = {}
    for c, t in (doc.get("themes") or {}).items():
        if c in codes and t in theme_ids:
            tho[c] = t
    # talks that start right after the previous one, without the changeover (lightning talks, the opening)
    flush = doc.get("flush") or []
    if not isinstance(flush, list):
        raise Invalid("bad flush")
    flush = [c for c in dict.fromkeys(x for x in flush if isinstance(x, str)) if c in codes]
    out = {"day": day, "items": items, "minutes": minutes, "themes": tho, "flush": flush}
    if len(json.dumps(out)) > 300_000:
        raise Invalid("schedule too large")
    return out


def init_db(db):
    db.execute("""CREATE TABLE IF NOT EXISTS schedule (id INTEGER PRIMARY KEY CHECK (id = 1),
        version INTEGER NOT NULL, doc TEXT NOT NULL, updated_at TEXT NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS schedule_history (version INTEGER PRIMARY KEY,
        doc TEXT NOT NULL, saved_at TEXT NOT NULL)""")


def load(db):
    r = db.execute("SELECT version, doc, updated_at FROM schedule WHERE id=1").fetchone()
    return (r[0], json.loads(r[1]), r[2]) if r else (0, None, None)


def save(db, doc, base_version):
    version, _, _ = load(db)
    if base_version != version:
        return None
    now = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    text = json.dumps(doc, ensure_ascii=False)
    db.execute("INSERT OR REPLACE INTO schedule VALUES (1, ?, ?, ?)", (version + 1, text, now))
    db.execute("INSERT OR REPLACE INTO schedule_history VALUES (?, ?, ?)", (version + 1, text, now))
    db.execute("DELETE FROM schedule_history WHERE version <= ?", (version + 1 - 500,))
    db.commit()
    return version + 1, now
