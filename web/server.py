#!/usr/bin/env python3
"""Track-scoped browser for the locally synced Pretalx data.

Hard rule: only data belonging to ONE track (WEB_TRACK) is ever served.
Pretalx itself is never contacted from here; local annotations live in a
separate SQLite file and are never written back.
"""
import datetime as dt
import json
import os
import sqlite3
import shlex
import subprocess
import sys
import threading
import time
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import parse_qs, urlparse

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if ROOT not in sys.path:
    sys.path.insert(1, ROOT)
import settings  # noqa: E402  (settings.py: config.env, and where the data folder is)
import picks as pk  # noqa: E402
import projects as proj  # noqa: E402
import report as reports  # noqa: E402
import schedule as sched  # noqa: E402

DATA = settings.DATA
DB = settings.DB
ANN = settings.ANNOTATIONS
TRACK = settings.TRACK
RESEARCH_KEYS = ("sources", "name", "likely_name", "real_name", "company", "company_detail", "company_confidence",
                 "company_source", "alt_company", "linkedin", "linkedin_confidence", "linkedin_source", "alt_linkedin",
                 "role", "github", "website", "other_profiles", "summary", "open_source", "talks", "flags", "note",
                 "doc_note", "evidence", "sheet_rows", "researched_at", "ties", "speaking")
PORT = int(os.environ.get("WEB_PORT", "8000"))
STATIC = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"),
          "/style.css": ("style.css", "text/css"), "/schedule.js": ("schedule.js", "text/javascript"),
          "/report.js": ("report.js", "text/javascript"), "/projects.js": ("projects.js", "text/javascript"),
          "/picks.js": ("picks.js", "text/javascript")}
SYNC_UNIT = os.environ.get("WEB_SYNC_UNIT", "pretalx-sync.service")
SYNC_CMD = os.environ.get("WEB_SYNC_CMD")  # testing only: run this instead of starting the systemd unit
REPORTS = reports.Reports(DATA, TRACK)
VERDICTS = {None, "", "accept", "maybe", "reject"}
lock = threading.Lock()


def ann_db():
    db = sqlite3.connect(ANN)
    db.execute("""CREATE TABLE IF NOT EXISTS annotations (code TEXT PRIMARY KEY, verdict TEXT,
        starred INTEGER DEFAULT 0, labels TEXT DEFAULT '[]', note TEXT DEFAULT '', seen INTEGER DEFAULT 0,
        updated_at TEXT)""")
    db.execute("CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT)")
    sched.init_db(db)
    return db


def ro_db():
    db = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    return db


def track_codes(db):
    return [r[0] for r in db.execute("SELECT code FROM submissions WHERE track=?", (TRACK,))]


def load_data():
    db = ro_db()
    t = db.execute("SELECT * FROM tracks WHERE name=?", (TRACK,)).fetchone()
    codes = set(track_codes(db))
    raw = {}
    for r in db.execute("SELECT r.key, r.json FROM raw_submissions r JOIN submissions s ON s.code=r.key WHERE s.track=?", (TRACK,)):
        raw[r[0]] = json.loads(r[1])
    reviews = {}
    for r in db.execute("SELECT * FROM reviews WHERE submission IN (SELECT code FROM submissions WHERE track=?)", (TRACK,)):
        reviews.setdefault(r["submission"], []).append({
            "id": r["id"], "user": r["user"], "score": r["score"], "text": r["text"],
            "scores": json.loads(r["scores"] or "null")})
    answers = {}
    for r in db.execute("SELECT target_code, question, answer FROM answers"):
        answers.setdefault(r[0], []).append({"question": r[1], "answer": r[2]})

    subs = []
    for s in db.execute("SELECT * FROM submissions WHERE track=? ORDER BY title COLLATE NOCASE", (TRACK,)):
        rs = raw.get(s["code"], {})
        subs.append({
            "code": s["code"], "title": s["title"], "state": s["state"], "pending_state": s["pending_state"],
            "type": s["type"], "duration": s["duration"], "tags": [x for x in (s["tags"] or "").split(", ") if x],
            "speakers": rs.get("speakers", []), "abstract": s["abstract"], "description": s["description"],
            "notes": s["notes"], "internal_notes": s["internal_notes"], "mean_score": s["mean_score"],
            "median_score": s["median_score"], "is_featured": bool(s["is_featured"]), "url": s["url"],
            "locale": s["locale"], "resources": rs.get("resources", []), "slots": rs.get("slots", []),
            "answers": answers.get(s["code"], []), "reviews": reviews.get(s["code"], []),
        })

    speakers = {}
    for sp in db.execute("""SELECT DISTINCT sp.* FROM speakers sp JOIN submission_speakers ss ON ss.speaker=sp.code
                            JOIN submissions s ON s.code=ss.submission WHERE s.track=?""", (TRACK,)):
        speakers[sp["code"]] = {
            "code": sp["code"], "name": sp["name"], "email": sp["email"], "biography": sp["biography"],
            "avatar_url": sp["avatar_url"], "timezone": sp["timezone"], "answers": answers.get(sp["code"], []),
            # only this track's submissions; nothing about other tracks leaks out
            "submissions": [c for c in (sp["submissions"] or "").split(", ") if c in codes],
        }

    # speaker research (co-organizer doc + web research, merged by enrichment/match.py), track-scoped
    research_meta, by_sub, pitch = None, {}, {}
    enr_path = os.path.join(DATA, "speaker_enrichment.json")
    if os.path.exists(enr_path):
        enr = json.load(open(enr_path))
        if enr.get("track") == TRACK:
            for code, e in enr.get("speakers", {}).items():
                if code in speakers:
                    speakers[code]["research"] = {k: e.get(k) for k in RESEARCH_KEYS}
            by_sub = {c: [{k: e.get(k) for k in RESEARCH_KEYS} for e in l]
                      for c, l in enr.get("by_submission", {}).items() if c in codes}
            pitch = enr.get("pitch") or {}  # vendor-pitch check per proposal (speaker_research/BRIEF2.md)
            web = enr.get("web_research") or {}
            research_meta = {"source": enr.get("source"), "research_date": enr.get("research_date"),
                             "matched": sum(1 for c in speakers if "doc" in (speakers[c].get("research") or {}).get("sources", ["doc"])),
                             "web": sum(1 for c in speakers if "web" in (speakers[c].get("research") or {}).get("sources", [])),
                             "web_dates": web.get("dates") or [],
                             "researched": sum(1 for c in speakers if "research" in speakers[c]),
                             "second_pass": enr.get("second_pass")}
    for s in subs:
        s["research"] = by_sub.get(s["code"], [])
        s["pitch"] = pitch.get(s["code"])
        s.update({k if k != "rank" else "theme_rank": v for k, v in sched.classify(
            s["code"], s["title"], s["abstract"], s["description"]).items()})
        s["theme_auto"] = s.pop("auto")
        s["requested_minutes"], s["requested_src"] = sched.requested_minutes(s["notes"], s["abstract"], s["description"])
        s["hidden_speakers"] = sum(1 for x in s["speakers"] if x not in speakers)
        s["speakers"] = [x for x in s["speakers"] if x in speakers]

    # open-source projects the proposals are about (<data>/project_research, web/projects.py), built from this track's rows only
    try:
        projects = proj.view([{k: s[k] for k in ("code", "title", "abstract", "description", "notes")} for s in subs])
    except Exception as e:  # an add-on: a broken research or curation file must not take the browser down
        print(f"projects: {type(e).__name__}: {e}", file=sys.stderr, flush=True)
        projects = {"list": [], "by_submission": {}, "meta": {}, "warnings": [f"could not build the project list: {e}"]}

    # the organizers' picks for the final schedule (<data>/picks, see web/picks.py): this track's proposals only
    try:
        picks = pk.view([{k: s[k] for k in ("code", "title", "speakers", "theme")} for s in subs], speakers, DATA, TRACK)
    except Exception as e:
        print(f"picks: {type(e).__name__}: {e}", file=sys.stderr, flush=True)
        picks = {"lists": [], "waiting": [], "organizers": 0, "asked": pk.ASKED, "warnings": [f"could not read the picks: {e}"]}

    changes = []
    for c in db.execute("SELECT rowid AS id, * FROM changes ORDER BY synced_at DESC, rowid"):
        if c["code"] not in codes:
            continue
        row = dict(c)
        if row["field"] == "track":  # never reveal other track names
            row["old"] = row["old"] if row["old"] == TRACK else "another track"
            row["new"] = row["new"] if row["new"] == TRACK else "another track"
        changes.append(row)
    runs = [dict(r) for r in db.execute("SELECT synced_at FROM sync_runs ORDER BY synced_at DESC LIMIT 30")]
    db.close()

    a = ann_db()
    anns = {r[0]: {"verdict": r[1], "starred": bool(r[2]), "labels": json.loads(r[3] or "[]"), "note": r[4] or "",
                   "seen": bool(r[5]), "updated_at": r[6]}
            for r in a.execute("SELECT code, verdict, starred, labels, note, seen, updated_at FROM annotations") if r[0] in codes}
    page_settings = {k: json.loads(v) for k, v in a.execute("SELECT key, value FROM settings")}
    a.close()
    return {
        "track": {"name": TRACK, "description": t["description"] if t else "", "color": t["color"] if t else None},
        "event": {"name": "FOSDEM 2027", "date_from": "2027-01-30", "date_to": "2027-01-31"},
        "synced_at": runs[0]["synced_at"] if runs else None, "runs": runs,
        "submissions": subs, "speakers": speakers, "changes": changes,
        "annotations": anns, "settings": page_settings, "research": research_meta,
        "themes": sched.themes()["defs"], "projects": projects, "picks": picks,
    }


def schedule_state(fresh=False):
    """Current day plan. fresh=True returns the default skeleton without saving it."""
    with lock:
        a = ann_db()
        version, doc, updated = sched.load(a)
        a.close()
    if fresh:
        doc = None
    if doc is None:
        db = ro_db()
        subs = []
        for r in db.execute("SELECT code, title, abstract, description FROM submissions WHERE track=?", (TRACK,)):
            subs.append({"code": r[0], **sched.classify(r[0], r[1], r[2], r[3])})
        db.close()
        doc = sched.default_doc(subs)
    else:
        # drop talks that left the track since the draft was saved (never expose them)
        db = ro_db()
        codes = set(track_codes(db))
        db.close()
        for it in doc.get("items", []):
            if it.get("kind") == "block":
                it["talks"] = [c for c in it.get("talks", []) if c in codes]
        doc["minutes"] = {c: m for c, m in doc.get("minutes", {}).items() if c in codes}
        doc["themes"] = {c: t for c, t in doc.get("themes", {}).items() if c in codes}
    return {"doc": doc, "version": version, "updated_at": updated, "is_default": version == 0}


RUN_KEYS = ("id", "status", "error", "started_at", "finished_at", "synced_at", "skipped")


def sync_state():
    r = subprocess.run(["systemctl", "is-active", SYNC_UNIT], capture_output=True, text=True)
    runs = REPORTS.runs()
    last_run = {k: runs[-1][k] for k in RUN_KEYS} if runs else None
    # the unit stays active while the post-sync steps (enrichment, report) run
    running = r.stdout.strip() in ("activating", "active", "reloading") or bool(last_run and last_run["status"] == "running")
    last = None
    try:
        db = ro_db()
        row = db.execute("SELECT max(synced_at) FROM sync_runs").fetchone()
        last = row[0] if row else None
        db.close()
    except sqlite3.Error:
        pass
    nxt = subprocess.run(["systemctl", "show", "pretalx-sync.timer", "-p", "NextElapseUSecRealtime", "--value"],
                         capture_output=True, text=True).stdout.strip()
    failed = subprocess.run(["systemctl", "is-failed", SYNC_UNIT], capture_output=True, text=True).stdout.strip() == "failed"
    failed = failed or bool(last_run and last_run["status"] in ("failed", "interrupted"))
    return {"running": running, "synced_at": last, "next": nxt or None, "failed": failed and not running,
            "last_run": last_run, "last_ok": REPORTS.latest_ok(runs)}


def report_worker():
    """Keep the per-sync reports up to date (also covers timer runs and CLI syncs)."""
    while True:
        try:
            REPORTS.generate_missing()
        except Exception as e:  # never let the worker die
            print("report worker:", repr(e), file=sys.stderr, flush=True)
        time.sleep(60)


class H(BaseHTTPRequestHandler):
    server_version = "pretalx-track-browser"

    def log_message(self, fmt, *args):
        pass

    def send(self, code, body, ctype="application/json"):
        if not isinstance(body, (bytes, bytearray)):
            body = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = urlparse(self.path).path
        if path in STATIC:
            f, ct = STATIC[path]
            with open(os.path.join(HERE, f), "rb") as fh:
                return self.send(200, fh.read(), ct)
        if path == "/api/data":
            try:
                return self.send(200, load_data())
            except sqlite3.Error as e:
                return self.send(503, {"error": f"database not ready: {e}"})
        if path == "/api/status":
            return self.send(200, sync_state())
        if path == "/api/reports":
            REPORTS.generate_missing()
            return self.send(200, {"track": TRACK, "runs": REPORTS.listing()})
        if path.startswith("/api/reports/"):
            rid = path.rsplit("/", 1)[1]
            runs = REPORTS.runs()
            if rid == "latest":
                rid = REPORTS.latest_ok(runs) or ""
            run = next((r for r in runs if r["id"] == rid), None)
            if not run:
                return self.send(404, {"error": "no such sync run"})
            if run["status"] != "ok":
                return self.send(200, {k: run[k] for k in RUN_KEYS})
            try:
                rep = REPORTS.get(rid, runs)
            except (reports.ReportError, OSError, ValueError) as e:
                return self.send(500, {"error": f"could not build the report: {e}"})
            if parse_qs(urlparse(self.path).query).get("format") == ["md"]:
                body = reports.to_markdown(rep).encode()
                self.send_response(200)
                self.send_header("Content-Type", "text/markdown; charset=utf-8")
                self.send_header("Content-Disposition", f'attachment; filename="pretalx-sync-{reports.slug(TRACK)}-{rid}.md"')
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)
                return
            return self.send(200, rep)
        if path == "/api/schedule":
            try:
                return self.send(200, schedule_state(fresh=parse_qs(urlparse(self.path).query).get("default") == ["1"]))
            except sqlite3.Error as e:
                return self.send(503, {"error": f"database not ready: {e}"})
        if path == "/api/organizers":
            # The directory is strictly limited to this track, even if the research
            # file contains other devrooms.
            f = os.path.join(DATA, "organizers.json")
            if not os.path.exists(f):
                return self.send(200, {"devrooms": [], "people": {}, "files": []})
            with open(f, encoding="utf-8") as fh:
                data = json.load(fh)
            rooms = [room for room in data.get("devrooms", []) if room.get("track") == TRACK]
            ids = {pid for room in rooms for pid in room.get("people", [])}
            people = {}
            for pid in ids:
                if pid in data.get("people", {}):
                    person = dict(data["people"][pid])
                    person["devrooms"] = [TRACK]
                    person["roles"] = {TRACK: person.get("roles", {}).get(TRACK, "organizer")}
                    people[pid] = person
            data.update(devrooms=rooms, people=people)
            return self.send(200, data)
        self.send(404, {"error": "not found"})

    def body(self):
        n = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(n) or b"{}") if n else {}

    def do_POST(self):
        path = urlparse(self.path).path
        # basic CSRF guard: require same-origin fetch header
        if self.headers.get("X-Requested-With") != "track-browser":
            return self.send(403, {"error": "forbidden"})
        if path == "/api/sync":
            runs = REPORTS.runs()
            base = runs[-1] if runs else None
            if SYNC_CMD:
                subprocess.Popen(shlex.split(SYNC_CMD), start_new_session=True,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            else:
                try:
                    r = subprocess.run(["sudo", "-n", "systemctl", "start", "--no-block", SYNC_UNIT],
                                       capture_output=True, text=True, timeout=20)
                except subprocess.TimeoutExpired:
                    return self.send(500, {"error": "systemctl did not respond"})
                if r.returncode != 0:
                    return self.send(500, {"error": (r.stderr or r.stdout).strip() or "could not start the sync"})
            return self.send(202, {"ok": True, "base": base and base["id"], "base_status": base and base["status"]})
        if path.startswith("/api/annotations/"):
            code = path.rsplit("/", 1)[1]
            db = ro_db()
            ok = code in track_codes(db)
            db.close()
            if not ok:
                return self.send(404, {"error": "unknown submission"})
            b = self.body()
            with lock:
                a = ann_db()
                cur = a.execute("SELECT verdict, starred, labels, note, seen FROM annotations WHERE code=?", (code,)).fetchone()
                v, st, lb, nt, sn = cur if cur else (None, 0, "[]", "", 0)
                if "verdict" in b and b["verdict"] in VERDICTS:
                    v = b["verdict"] or None
                if "starred" in b:
                    st = 1 if b["starred"] else 0
                if "labels" in b and isinstance(b["labels"], list):
                    lb = json.dumps(sorted({str(x).strip()[:40] for x in b["labels"] if str(x).strip()}))
                if "note" in b:
                    nt = str(b["note"])[:20000]
                if "seen" in b:
                    sn = 1 if b["seen"] else 0
                now = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
                a.execute("INSERT OR REPLACE INTO annotations VALUES (?,?,?,?,?,?,?)", (code, v, st, lb, nt, sn, now))
                a.commit()
                a.close()
            return self.send(200, {"verdict": v, "starred": bool(st), "labels": json.loads(lb), "note": nt,
                                   "seen": bool(sn), "updated_at": now})
        if path == "/api/schedule":
            b = self.body()
            db = ro_db()
            codes = set(track_codes(db))
            db.close()
            try:
                doc = sched.validate(b.get("doc"), codes, {t["id"] for t in sched.themes()["defs"]})
            except sched.Invalid as e:
                return self.send(400, {"error": str(e)})
            with lock:
                a = ann_db()
                res = sched.save(a, doc, b.get("base_version"))
                a.close()
            if res is None:
                return self.send(409, {"error": "schedule changed elsewhere", **schedule_state()})
            return self.send(200, {"version": res[0], "updated_at": res[1]})
        if path == "/api/settings":
            b = self.body()
            with lock:
                a = ann_db()
                for k, v in b.items():
                    if k in ("budget_minutes",):
                        a.execute("INSERT OR REPLACE INTO settings VALUES (?,?)", (k, json.dumps(v)))
                a.commit()
                a.close()
            return self.send(200, {"ok": True})
        self.send(404, {"error": "not found"})


if __name__ == "__main__":
    os.makedirs(DATA, exist_ok=True)
    ann_db().close()
    threading.Thread(target=report_worker, daemon=True).start()
    print(f"Serving track '{TRACK}' on :{PORT}", flush=True)
    ThreadingHTTPServer(("", PORT), H).serve_forever()
