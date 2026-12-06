#!/usr/bin/env python3
"""Sync reports: what changed in one track between two Pretalx syncs.

Every sync stores the raw API responses in data/snapshots/<stamp>/<endpoint>.json.gz
plus meta.json (status, timings, skipped endpoints).  A report compares a successful
snapshot with the previous successful one, restricted to a single track, and is cached
as JSON in data/reports/<track-slug>/<stamp>.json.  Nothing here talks to Pretalx.

Other tracks are never named: proposals that move away are reported as "moved to
another track" and only their old (in-track) title is shown.

CLI (track = $WEB_TRACK, default "AI Plumbers"):
  report.py --generate         build missing reports (runs after every sync)
  report.py [--latest | STAMP] print a report as Markdown
  report.py --list             list sync runs
"""
import collections
import datetime as dt
import difflib
import gzip
import json
import os
import re
import sqlite3
import sys
import threading

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
VERSION = 1
STAMP_RE = re.compile(r"^\d{4}-\d\d-\d\dT\d{6}$")

SECTIONS = [  # key, title (UI + Markdown order)
    ("new", "New proposals"),
    ("state", "Status changes"),
    ("reviews", "Reviews"),
    ("edited", "Edited proposals"),
    ("speakers", "Speaker profiles"),
    ("slots", "Schedule slots"),
    ("left", "Left the track"),
]
COUNT_NOUN = {"new": ("new proposal", "new proposals"), "state": ("status change", "status changes"),
              "reviews": ("review", "reviews"), "edited": ("edited proposal", "edited proposals"),
              "speakers": ("speaker profile", "speaker profiles"), "slots": ("schedule slot", "schedule slots"),
              "left": ("left the track", "left the track")}
TEXT_FIELDS = [("title", "Title"), ("abstract", "Abstract"), ("description", "Description"),
               ("notes", "Notes to organizers"), ("internal_notes", "Internal notes")]
SCALAR_FIELDS = [("type", "Session type"), ("duration", "Duration (Pretalx)"), ("locale", "Language"),
                 ("featured", "Featured"), ("image", "Image")]
SPEAKER_FIELDS = [("name", "Name"), ("biography", "Biography"), ("email", "Email"), ("avatar", "Avatar")]
LONG_TEXT = 140  # answers longer than this get a word diff instead of old -> new


def config():
    c = {"PRETALX_URL": "https://pretalx.fosdem.org", "PRETALX_EVENT": "fosdem-2027",
         "PRETALX_DATA_DIR": os.path.join(ROOT, "data")}
    path = os.path.join(ROOT, "config.env")
    if os.path.exists(path):
        for line in open(path, encoding="utf-8"):
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                c[k.strip()] = v.strip()
    for k in c:
        if os.environ.get(k):
            c[k] = os.environ[k]
    return c


def i18n(v):
    if isinstance(v, dict):
        return v.get("en") or next(iter(v.values()), None)
    return v


def _id(v):
    return v.get("id", v.get("code")) if isinstance(v, dict) else v


def slug(s):
    return re.sub(r"[^a-z0-9]+", "-", (s or "all").lower()).strip("-") or "all"


def iso(ts):
    return dt.datetime.fromtimestamp(ts, dt.timezone.utc).isoformat(timespec="seconds")


def stamp_iso(stamp):
    """Snapshot dirs are named after the local start time of the run."""
    return dt.datetime.strptime(stamp, "%Y-%m-%dT%H%M%S").astimezone().astimezone(dt.timezone.utc).isoformat(timespec="seconds")


def _alive(pid):
    try:
        with open(f"/proc/{int(pid)}/cmdline", "rb") as f:
            return b"sync.py" in f.read()
    except (OSError, ValueError, TypeError):
        return False


# ------------------------------------------------------------------ word diff
_TOK = re.compile(r"\s+|\w+(?:['’.-]\w+)*|[^\w\s]", re.U)


def word_diff(a, b, ctx=24):
    """[[op, text], ...] with op '=', '-', '+' or '…' (elided unchanged text) + similarity."""
    ta, tb = _TOK.findall(a or ""), _TOK.findall(b or "")
    sm = difflib.SequenceMatcher(None, ta, tb, autojunk=False)
    ops = sm.get_opcodes()
    # Group changes; tiny unchanged bits between two changes (spaces, "a", ",") are folded
    # into the change so "tend to" -> "substantially improved" reads as one replacement.
    groups = []
    for k, (op, i1, i2, j1, j2) in enumerate(ops):
        if op == "equal":
            seg = ta[i1:i2]
            if 0 < k < len(ops) - 1 and len(seg) <= 3 and len("".join(seg).strip()) <= 3:
                t = "".join(seg)
                groups[-1] = ["~", groups[-1][1] + t, groups[-1][2] + t]
            else:
                groups.append(["=", seg])
        else:
            d, i = "".join(ta[i1:i2]), "".join(tb[j1:j2])
            if groups and groups[-1][0] == "~":
                groups[-1] = ["~", groups[-1][1] + d, groups[-1][2] + i]
            else:
                groups.append(["~", d, i])
    out = []
    for k, g in enumerate(groups):
        if g[0] == "~":
            if g[1]:
                out.append(["-", g[1]])
            if g[2]:
                out.append(["+", g[2]])
            continue
        seg = g[1]
        first, last = k == 0, k == len(groups) - 1
        if len(seg) > 2 * ctx + 4 or ((first or last) and len(seg) > ctx + 2):
            if not first:
                out.append(["=", "".join(seg[:ctx])])
            out.append(["…", ""])
            if not last:
                out.append(["=", "".join(seg[-ctx:])])
        else:
            out.append(["=", "".join(seg)])
    return out, round(sm.ratio(), 3)


def text_change(field, label, old, new):
    old, new = old or "", new or ""
    ch = {"field": field, "label": label, "kind": "text", "old": old, "new": new}
    if old and new:
        ch["diff"], ch["ratio"] = word_diff(old, new)
        ch["action"] = "edited"
    else:
        ch["action"] = "added" if new else "removed"
    return ch


# ------------------------------------------------------------------ reports
class ReportError(Exception):
    pass


class Reports:
    def __init__(self, data_dir, track, base_url=None, event=None):
        c = config()
        self.data = data_dir
        self.track = track
        self.snap_root = os.path.join(data_dir, "snapshots")
        self.out = os.path.join(data_dir, "reports", slug(track))
        self.base_url = (base_url or c["PRETALX_URL"]).rstrip("/")
        self.event = event or c["PRETALX_EVENT"]
        self.lock = threading.RLock()
        self._views = collections.OrderedDict()
        self._memo = {}

    # ---------------------------------------------------------- runs
    def _legacy_synced(self):
        try:
            db = sqlite3.connect(f"file:{os.path.join(self.data, 'pretalx.db')}?mode=ro", uri=True)
            rows = [r[0] for r in db.execute("SELECT synced_at FROM sync_runs ORDER BY synced_at")]
            db.close()
            return rows
        except sqlite3.Error:
            return []

    def runs(self):
        """All sync runs that left a snapshot directory, oldest first."""
        try:
            stamps = sorted(d for d in os.listdir(self.snap_root) if STAMP_RE.match(d))
        except OSError:
            return []
        out, legacy = [], None
        for i, st in enumerate(stamps):
            d = os.path.join(self.snap_root, st)
            run = {"id": st, "status": None, "started_at": None, "finished_at": None, "synced_at": None,
                   "error": None, "skipped": {}}
            mp = os.path.join(d, "meta.json")
            meta = None
            if os.path.exists(mp):
                try:
                    meta = json.load(open(mp, encoding="utf-8"))
                except (OSError, ValueError):
                    meta = None
            if meta:
                for k in ("status", "started_at", "finished_at", "synced_at", "error"):
                    run[k] = meta.get(k)
                run["skipped"] = meta.get("skipped") or {}
                if run["status"] == "running" and not (_alive(meta.get("pid")) and i == len(stamps) - 1):
                    run["status"] = "interrupted"
                    run["error"] = run["error"] or "The sync stopped before it finished."
                if run["status"] == "ok" and not all(os.path.exists(os.path.join(d, ep + ".json.gz")) for ep in ("submissions", "tracks")):
                    run["status"], run["error"] = "failed", "The snapshot files of this sync are missing."
            else:  # snapshots from before meta.json existed
                files = [os.path.join(d, f) for f in os.listdir(d)]
                ok = all(os.path.exists(os.path.join(d, ep + ".json.gz")) for ep in ("submissions", "tracks"))
                run["status"] = "ok" if ok else "failed"
                run["error"] = None if ok else "Incomplete snapshot."
                run["started_at"] = stamp_iso(st)
                run["finished_at"] = iso(max(os.path.getmtime(f) for f in files)) if files else run["started_at"]
                if legacy is None:
                    legacy = self._legacy_synced()
                nxt = stamp_iso(stamps[i + 1]) if i + 1 < len(stamps) else "9999"
                run["synced_at"] = next((s for s in legacy if run["started_at"] <= s < nxt), None) if ok else None
            run["started_at"] = run["started_at"] or stamp_iso(st)
            out.append(run)
        return out

    # ---------------------------------------------------------- snapshot views
    def _load(self, stamp, ep):
        p = os.path.join(self.snap_root, stamp, ep + ".json.gz")
        if not os.path.exists(p):
            return None
        with gzip.open(p, "rt", encoding="utf-8", errors="replace") as f:
            return json.load(f)

    def view(self, stamp):
        """Compact, track-only digest of one snapshot (cached, LRU 2)."""
        with self.lock:
            if stamp in self._views:
                self._views.move_to_end(stamp)
                return self._views[stamp]
            v = self._build_view(stamp)
            self._views[stamp] = v
            while len(self._views) > 2:
                self._views.popitem(last=False)
            return v

    def _build_view(self, stamp):
        L = lambda ep: self._load(stamp, ep)  # noqa: E731
        subs = L("submissions")
        tracks_raw = L("tracks")
        if subs is None or tracks_raw is None:
            raise ReportError(f"snapshot {stamp} has no submissions/tracks")
        missing = {ep for ep in ("speakers", "reviews", "slots", "questions", "tags", "submission-types", "rooms",
                                 "schedules") if not os.path.exists(os.path.join(self.snap_root, stamp, ep + ".json.gz"))}
        tracks = {t["id"]: i18n(t.get("name")) for t in tracks_raw}
        track_ids = {k for k, v in tracks.items() if v == self.track}
        types = {t["id"]: i18n(t.get("name")) for t in L("submission-types") or []}
        tags = {t["id"]: t.get("tag") for t in L("tags") or []}
        questions = {q["id"]: i18n(q.get("question")) for q in L("questions") or []}
        rooms = {r["id"]: i18n(r.get("name")) for r in L("rooms") or []}
        schedules = L("schedules") or []

        def answers(lst):
            out = {}
            for a in lst or []:
                if not isinstance(a, dict) or a.get("review"):
                    continue
                q = a.get("question")
                label = questions.get(_id(q)) or (i18n(q.get("question")) if isinstance(q, dict) else None) or f"Question {_id(q)}"
                val = a.get("answer") or ""
                if a.get("answer_file"):
                    val = (val + " " if val else "") + str(a["answer_file"])
                out[label] = val
            return out

        where, S = {}, {}
        for s in subs:
            inside = _id(s.get("track")) in track_ids
            where[s["code"]] = inside
            if not inside:
                continue
            stype = s.get("submission_type")
            S[s["code"]] = {
                "title": s.get("title") or "", "state": s.get("state"), "pending_state": s.get("pending_state"),
                "type": types.get(_id(stype)) or (i18n(stype.get("name")) if isinstance(stype, dict) else stype),
                "duration": s.get("duration"), "locale": s.get("content_locale"), "featured": bool(s.get("is_featured")),
                "image": s.get("image") or None,
                "tags": sorted(str(tags.get(_id(t)) or (t.get("tag") if isinstance(t, dict) else t)) for t in s.get("tags") or []),
                "abstract": s.get("abstract") or "", "description": s.get("description") or "",
                "notes": s.get("notes") or "", "internal_notes": s.get("internal_notes") or "",
                "speakers": [_id(x) for x in s.get("speakers") or []],
                "resources": sorted(str(_id(r)) for r in s.get("resources") or []),
                "answers": answers(s.get("answers")),
                "review_ids": sorted(str(_id(r)) for r in s.get("reviews") or []),
                "mean": s.get("mean_score"), "median": s.get("median_score"),
            }

        refs = {c for s in S.values() for c in s["speakers"]}
        SP = {}
        for sp in L("speakers") or []:
            if sp.get("code") in refs:
                SP[sp["code"]] = {"name": sp.get("name") or "", "biography": sp.get("biography") or "",
                                  "email": sp.get("email") or "", "avatar": sp.get("avatar_url") or "",
                                  "answers": answers(sp.get("answers"))}

        R = {}
        for r in L("reviews") or []:
            code = _id(r.get("submission"))
            if code in S:
                user = r.get("user")
                R[str(r["id"])] = {
                    "code": code, "user": (user.get("name") or user.get("code")) if isinstance(user, dict) else user,
                    "score": r.get("score"), "text": r.get("text") or "",
                    "labels": [x.get("label") for x in r.get("scores") or [] if isinstance(x, dict) and x.get("label")]}

        wip = {s["id"] for s in schedules if s.get("version") in (None, "wip")}
        SL = {}
        for sl in L("slots") or []:
            code = _id(sl.get("submission"))
            if code not in S or not sl.get("start"):
                continue
            if wip and sl.get("schedule") is not None and _id(sl.get("schedule")) not in wip:
                continue
            room = sl.get("room")
            rname = rooms.get(_id(room)) or (i18n(room.get("name")) if isinstance(room, dict) else (str(room) if room else ""))
            SL.setdefault(code, set()).add((sl.get("start"), sl.get("end") or "", rname or ""))
        published = sorted({s.get("version") for s in schedules if s.get("version") not in (None, "wip")})
        return {"stamp": stamp, "found": bool(track_ids), "where": where, "subs": S, "speakers": SP, "refs": refs,
                "reviews": R, "slots": {k: sorted(v) for k, v in SL.items()}, "missing": missing,
                "published": published}

    # ---------------------------------------------------------- diff
    def _names(self, v, codes):
        return [v["speakers"][c]["name"] if c in v["speakers"] else "(hidden profile)" for c in codes]

    def _item(self, code, s, v):
        return {"code": code, "title": s["title"], "speakers": self._names(v, s["speakers"])}

    def compute(self, o, n):
        if not n["found"]:
            raise ReportError(f"track {self.track!r} not found in snapshot {n['stamp']}")
        sec = {k: [] for k, _ in SECTIONS}
        notes = []
        have = lambda ep: ep not in o["missing"] and ep not in n["missing"]  # noqa: E731
        for ep, what in (("speakers", "speaker profiles"), ("reviews", "reviews"), ("slots", "schedule slots")):
            if not have(ep):
                notes.append(f"{ep} were not fetched in one of the two syncs, so changes to {what} are not shown.")

        for code, s in n["subs"].items():
            if code not in o["subs"]:
                it = self._item(code, s, n)
                it.update(kind="moved_in" if code in o["where"] else "new", state=s["state"], type=s["type"],
                          abstract=s["abstract"], tags=s["tags"])
                sec["new"].append(it)
                continue
            p = o["subs"][code]
            for f in ("state", "pending_state"):
                if p[f] != s[f]:
                    sec["state"].append({"code": code, "title": s["title"], "field": f, "old": p[f], "new": s[f]})
            ch = []
            for f, label in TEXT_FIELDS:
                if p[f] != s[f]:
                    ch.append(text_change(f, label, p[f], s[f]))
            for f, label in SCALAR_FIELDS:
                if p[f] != s[f]:
                    ch.append({"field": f, "label": label, "kind": "value", "old": p[f], "new": s[f]})
            if p["tags"] != s["tags"]:
                ch.append({"field": "tags", "label": "Tags", "kind": "set",
                           "added": sorted(set(s["tags"]) - set(p["tags"])), "removed": sorted(set(p["tags"]) - set(s["tags"]))})
            if p["speakers"] != s["speakers"]:
                add = [c for c in s["speakers"] if c not in p["speakers"]]
                rem = [c for c in p["speakers"] if c not in s["speakers"]]
                if add or rem:
                    ch.append({"field": "speakers", "label": "Speakers", "kind": "set",
                               "added": self._names(n, add), "removed": self._names(o, rem)})
            if p["resources"] != s["resources"]:
                ch.append({"field": "resources", "label": "Resources", "kind": "count",
                           "old": len(p["resources"]), "new": len(s["resources"])})
            ch += self._answer_changes(p["answers"], s["answers"])
            if ch:
                sec["edited"].append({"code": code, "title": s["title"], "changes": ch})

            if have("slots"):
                a, b = o["slots"].get(code, []), n["slots"].get(code, [])
                if a != b:
                    sec["slots"].append({"code": code, "title": s["title"],
                                         "kind": "scheduled" if not a else "unscheduled" if not b else "moved",
                                         "old": [list(x) for x in a], "new": [list(x) for x in b]})

        for code, p in o["subs"].items():
            if code not in n["subs"]:
                it = self._item(code, p, o)
                it["kind"] = "moved_out" if code in n["where"] else "deleted"
                sec["left"].append(it)

        if have("reviews"):
            seen = collections.Counter()
            for rid, r in n["reviews"].items():
                q = o["reviews"].get(rid)
                title = n["subs"][r["code"]]["title"]
                if q is None:
                    sec["reviews"].append(dict(r, kind="new", id=rid, title=title))
                    seen[r["code"]] += 1
                elif (q["score"], q["text"], q["labels"]) != (r["score"], r["text"], r["labels"]):
                    it = dict(r, kind="changed", id=rid, title=title, old_score=q["score"], old_labels=q["labels"])
                    if q["text"] != r["text"]:
                        it["text_change"] = text_change("text", "Review text", q["text"], r["text"])
                    sec["reviews"].append(it)
                    seen[r["code"]] += 1
            for rid, q in o["reviews"].items():
                if rid not in n["reviews"] and q["code"] in n["subs"]:
                    sec["reviews"].append(dict(q, kind="removed", id=rid, title=n["subs"][q["code"]]["title"]))
                    seen[q["code"]] += 1
            for code, s in n["subs"].items():  # reviews this token cannot read, visible only as counts/scores
                p = o["subs"].get(code)
                if not p or seen[code]:
                    continue
                if len(p["review_ids"]) != len(s["review_ids"]) or p["mean"] != s["mean"]:
                    sec["reviews"].append({"code": code, "title": s["title"], "kind": "stats",
                                           "count": [len(p["review_ids"]), len(s["review_ids"])],
                                           "mean": [p["mean"], s["mean"]]})

        if have("speakers"):
            subs_of = collections.defaultdict(list)
            for code, s in n["subs"].items():
                for c in s["speakers"]:
                    subs_of[c].append({"code": code, "title": s["title"]})
            for c, sp in n["speakers"].items():
                q = o["speakers"].get(c)
                if q is None:
                    if c in o["refs"]:  # was attached before, profile was hidden from this token
                        sec["speakers"].append({"code": c, "name": sp["name"], "kind": "visible",
                                                "biography": sp["biography"], "subs": subs_of[c]})
                    continue
                ch = []
                for f, label in SPEAKER_FIELDS:
                    if q[f] != sp[f]:
                        ch.append(text_change(f, label, q[f], sp[f]) if f == "biography" else
                                  {"field": f, "label": label, "kind": "value", "old": q[f], "new": sp[f]})
                ch += self._answer_changes(q["answers"], sp["answers"])
                if ch:
                    sec["speakers"].append({"code": c, "name": sp["name"], "kind": "changed", "changes": ch,
                                            "subs": subs_of[c]})
            for c, q in o["speakers"].items():
                if c not in n["speakers"] and c in n["refs"]:
                    sec["speakers"].append({"code": c, "name": q["name"], "kind": "hidden", "subs": subs_of[c]})

        for v in sorted(set(n["published"]) - set(o["published"])):
            notes.append(f"Pretalx published a new schedule version: {v}.")
        summary = {k: len(sec[k]) for k, _ in SECTIONS}
        summary["total"] = sum(summary.values())
        return sec, summary, notes

    @staticmethod
    def _answer_changes(a, b):
        out = []
        for q in sorted(set(a) | set(b)):
            x, y = a.get(q, ""), b.get(q, "")
            if x != y:
                if max(len(x), len(y)) > LONG_TEXT:
                    c = text_change("answer", q, x, y)
                else:
                    c = {"field": "answer", "label": q, "kind": "value", "old": x or None, "new": y or None}
                out.append(c)
        return out

    @staticmethod
    def _totals(v):
        return {"proposals": len(v["subs"]), "speakers": len(v["speakers"]), "reviews": len(v["reviews"])}

    # ---------------------------------------------------------- build / cache
    def _path(self, stamp):
        return os.path.join(self.out, stamp + ".json")

    def _cached(self, stamp, base, header=False):
        """Cached report (or just its header, memoised by mtime) if still valid."""
        p = self._path(stamp)
        try:
            m = os.path.getmtime(p)
        except OSError:
            return None
        memo = self._memo.get(stamp)
        if header and memo and memo[0] == m:
            r = memo[1]
        else:
            try:
                r = json.load(open(p, encoding="utf-8"))
            except (OSError, ValueError):
                return None
            self._memo[stamp] = (m, {k: v for k, v in r.items() if k != "sections"})
        if r.get("version") == VERSION and r.get("base") == base and r.get("track") == self.track:
            return r
        return None

    def get(self, stamp, runs=None, generate=True, header=False):
        """Report for a successful run (cached or built now); None if the run has no report."""
        if not STAMP_RE.match(stamp or ""):
            return None
        runs = runs if runs is not None else self.runs()
        idx = next((i for i, r in enumerate(runs) if r["id"] == stamp), None)
        if idx is None or runs[idx]["status"] != "ok":
            return None
        run = runs[idx]
        prev = next((r for r in reversed(runs[:idx]) if r["status"] == "ok"), None)
        base = prev["id"] if prev else None
        with self.lock:
            r = self._cached(stamp, base, header)
            if r or not generate:
                return r
            n = self.view(stamp)
            rep = {"version": VERSION, "id": stamp, "track": self.track, "status": "ok", "base": base,
                   "base_at": (prev["synced_at"] or prev["finished_at"]) if prev else None,
                   "started_at": run["started_at"], "finished_at": run["finished_at"], "synced_at": run["synced_at"],
                   "skipped": run["skipped"],
                   "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
                   "links": {"proposal": f"{self.base_url}/orga/event/{self.event}/submissions/{{code}}/",
                             "speaker": f"{self.base_url}/orga/event/{self.event}/speakers/{{code}}/"}}
            if prev:
                o = self.view(base)
                sec, summary, notes = self.compute(o, n)
                rep.update(baseline=False, sections=sec, summary=summary, notes=notes,
                           totals={k: [self._totals(o)[k], v] for k, v in self._totals(n).items()})
            else:
                rep.update(baseline=True, sections={k: [] for k, _ in SECTIONS},
                           summary=dict({k: 0 for k, _ in SECTIONS}, total=0), notes=[],
                           totals={k: [None, v] for k, v in self._totals(n).items()})
            os.makedirs(self.out, exist_ok=True)
            tmp = self._path(stamp) + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(rep, f, ensure_ascii=False)
            os.replace(tmp, self._path(stamp))
            return rep

    def generate_missing(self, limit=60):
        runs = self.runs()
        made = []
        for r in [r for r in runs if r["status"] == "ok"][-limit:]:
            prev = [x for x in runs if x["status"] == "ok" and x["id"] < r["id"]]
            if self._cached(r["id"], prev[-1]["id"] if prev else None, header=True):
                continue
            try:
                self.get(r["id"], runs)
                made.append(r["id"])
            except (ReportError, OSError, ValueError) as e:
                print(f"report {r['id']}: {e}", file=sys.stderr)
        return made

    def latest_ok(self, runs=None):
        runs = runs if runs is not None else self.runs()
        return next((r["id"] for r in reversed(runs) if r["status"] == "ok"), None)

    def listing(self, limit=60):
        """Runs newest first with their report summaries (no generation)."""
        runs = self.runs()
        out = []
        for r in list(reversed(runs))[:limit]:
            item = dict(r)
            if r["status"] == "ok":
                rep = self.get(r["id"], runs, generate=False, header=True)
                if rep:
                    item.update(summary=rep["summary"], totals=rep["totals"], baseline=rep["baseline"],
                                base=rep["base"], base_at=rep["base_at"])
            out.append(item)
        return out


# ------------------------------------------------------------------ markdown
def _md_diff(diff):
    out = []
    for op, t in diff:
        if op == "…":
            out.append(" … ")
        elif op == "=":
            out.append(t)
        else:
            core = t.strip()
            if not core:
                out.append(t if op == "+" else "")
                continue
            lead, trail = t[: len(t) - len(t.lstrip())], t[len(t.rstrip()):]
            out.append(f"{lead}{'~~' if op == '-' else '**'}{core}{'~~' if op == '-' else '**'}{trail}")
    return re.sub(r"\s+", " ", "".join(out)).strip()


def _short(t, n=280):
    t = re.sub(r"\s+", " ", t or "").strip()
    return t if len(t) <= n else t[: n - 1].rstrip() + "…"


def _fmt_time(s):
    if not s:
        return "?"
    try:
        return dt.datetime.fromisoformat(s).astimezone(dt.timezone.utc).strftime("%a %d %b %Y, %H:%M UTC")
    except ValueError:
        return s


def _v(x):
    return "—" if x in (None, "") else x


def fmt_slot(start, end, room):
    """Slot in the event's own local time, e.g. 'Sun 31 Jan 09:05–09:25 · UB2.252A'."""
    try:
        a = dt.datetime.fromisoformat(start)
        t = a.strftime("%a %d %b %H:%M")
        if end:
            t += "–" + dt.datetime.fromisoformat(end).astimezone(a.tzinfo).strftime("%H:%M")
    except (TypeError, ValueError):
        t = f"{start}–{end}"
    return t + (f" · {room}" if room else "")


def _md_change(c):
    if c["kind"] == "text":
        if c["action"] == "added":
            return f"{c['label']} added: {_short(c['new'])}"
        if c["action"] == "removed":
            return f"{c['label']} removed (was: {_short(c['old'])})"
        return f"{c['label']}: {_md_diff(c['diff'])}"
    if c["kind"] == "set":
        parts = [f"+{x}" for x in c["added"]] + [f"−{x}" for x in c["removed"]]
        return f"{c['label']}: {', '.join(parts)}"
    return f"{c['label']}: {_v(c['old'])} → {_v(c['new'])}"


def to_markdown(rep):
    link = lambda code, title: f"[{title or code}]({rep['links']['proposal'].format(code=code)})"  # noqa: E731
    s = rep["summary"]
    out = [f"# Pretalx sync report — {rep['track']}", "",
           f"Synced {_fmt_time(rep['synced_at'] or rep['finished_at'])}"
           + (f" · compared with the sync of {_fmt_time(rep['base_at'])}" if rep.get("base_at") else ""), ""]
    t = rep["totals"]
    tot = " · ".join(f"{k.capitalize()} {v[1]}" if v[0] is None or v[0] == v[1] else f"{k.capitalize()} {v[0]} → {v[1]}"
                     for k, v in t.items())
    if rep["baseline"]:
        out += ["First sync — nothing to compare with yet.", "", tot, ""]
        return "\n".join(out)
    if not s["total"]:
        out += ["**No changes** in this track since the previous sync.", "", tot, ""]
    else:
        out += [f"**{s['total']} update{'s' if s['total'] != 1 else ''}**: " + " · ".join(
            f"{s[k]} {COUNT_NOUN[k][s[k] != 1]}" for k, _ in SECTIONS if s[k]), "", tot, ""]
    sec = rep["sections"]
    for key, title in SECTIONS:
        items = sec.get(key) or []
        if not items:
            continue
        out += [f"## {title} ({len(items)})", ""]
        for it in items:
            if key == "new":
                out.append(f"- **{link(it['code'], it['title'])}**{' (moved in from another track)' if it['kind'] == 'moved_in' else ''}"
                           f" — {', '.join(it['speakers']) or 'no speaker listed'} · {it['type'] or '?'} · {it['state']}")
                if it.get("abstract"):
                    out.append(f"  > {_short(it['abstract'])}")
            elif key == "state":
                f = "pending state" if it["field"] == "pending_state" else "state"
                out.append(f"- {link(it['code'], it['title'])}: {f} {it['old'] or '—'} → **{it['new'] or '—'}**")
            elif key == "reviews":
                lab = lambda ls: f" ({', '.join(ls)})" if ls else ""  # noqa: E731
                if it["kind"] == "new":
                    out.append(f"- {link(it['code'], it['title'])}: new review by {it['user']} — score {it['score']}{lab(it['labels'])}")
                    if it.get("text"):
                        out.append(f"  > {_short(it['text'])}")
                elif it["kind"] == "changed":
                    out.append(f"- {link(it['code'], it['title'])}: review by {it['user']} updated — score {it['old_score']} → {it['score']}{lab(it['labels'])}")
                    if it.get("text_change"):
                        out.append(f"  - {_md_change(it['text_change'])}")
                elif it["kind"] == "removed":
                    out.append(f"- {link(it['code'], it['title'])}: review by {it['user']} was removed")
                else:
                    out.append(f"- {link(it['code'], it['title'])}: reviews {it['count'][0]} → {it['count'][1]}, mean score {_v(it['mean'][0])} → {_v(it['mean'][1])} (review details not visible to this token)")
            elif key == "edited":
                out.append(f"- {link(it['code'], it['title'])}")
                out += [f"  - {_md_change(c)}" for c in it["changes"]]
            elif key == "speakers":
                on = "; ".join(x["title"] for x in it.get("subs") or [])
                if it["kind"] == "visible":
                    out.append(f"- **{it['name']}** — profile is now visible ({on})")
                elif it["kind"] == "hidden":
                    out.append(f"- **{it['name']}** — profile is no longer visible ({on})")
                else:
                    out.append(f"- **{it['name']}** ({on})")
                    out += [f"  - {_md_change(c)}" for c in it["changes"]]
            elif key == "slots":
                fmt = lambda xs: "; ".join(fmt_slot(*x) for x in xs)  # noqa: E731
                if it["kind"] == "scheduled":
                    out.append(f"- {link(it['code'], it['title'])}: scheduled for {fmt(it['new'])}")
                elif it["kind"] == "unscheduled":
                    out.append(f"- {link(it['code'], it['title'])}: removed from the schedule (was {fmt(it['old'])})")
                else:
                    out.append(f"- {link(it['code'], it['title'])}: moved from {fmt(it['old'])} to {fmt(it['new'])}")
            elif key == "left":
                why = "moved to another track" if it["kind"] == "moved_out" else "deleted in Pretalx"
                out.append(f"- {it['title']} — {why} ({', '.join(it['speakers']) or 'no speaker listed'})")
        out.append("")
    for n in rep.get("notes") or []:
        out.append(f"_Note: {n}_")
    return "\n".join(out).rstrip() + "\n"


# ------------------------------------------------------------------ CLI
def main(argv):
    c = config()
    R = Reports(c["PRETALX_DATA_DIR"], os.environ.get("WEB_TRACK", "AI Plumbers"))
    if "--generate" in argv:
        made = R.generate_missing()
        latest = R.latest_ok()
        rep = R.get(latest) if latest else None
        if rep:
            s = rep["summary"]
            print(f"report {latest} ({R.track}): " + ("baseline" if rep["baseline"] else
                  f"{s['total']} updates " + ", ".join(f"{k}={s[k]}" for k, _ in SECTIONS if s[k])) +
                  (f" [generated {len(made)}]" if made else ""))
        return 0
    if "--list" in argv:
        for r in R.listing():
            s = r.get("summary")
            print(r["id"], r["status"], ("baseline" if r.get("baseline") else f"{s['total']} updates") if s else "", r["error"] or "")
        return 0
    ids = [a for a in argv if STAMP_RE.match(a)]
    stamp = ids[0] if ids else R.latest_ok()
    rep = R.get(stamp) if stamp else None
    if not rep:
        print("no report for", stamp or "(no successful sync yet)", file=sys.stderr)
        return 1
    print(json.dumps(rep, indent=1, ensure_ascii=False) if "--json" in argv else to_markdown(rep), end="")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
