#!/usr/bin/env python3
"""One-way, read-only sync of a Pretalx event into local JSON + SQLite.

Only HTTP GET requests are ever made against Pretalx.
"""
import datetime as dt
import gzip
import json
import os
import shutil
import sqlite3
import sys
import time
import urllib.error
import urllib.request

CFG = {
    "PRETALX_URL": "https://pretalx.fosdem.org",
    "PRETALX_EVENT": "fosdem-2027",
    "PRETALX_TRACK": "",
    "PRETALX_TOKEN_FILE": os.path.expanduser("~/.config/pretalx-sync/token"),
    "PRETALX_DATA_DIR": os.path.join(os.path.dirname(os.path.abspath(__file__)), "data"),
    "PRETALX_KEEP_SNAPSHOTS": "60",
}

# endpoint -> extra query string
ENDPOINTS = {
    "submissions": "expand=answers",
    "speakers": "expand=answers",
    "reviews": "",
    "tracks": "",
    "submission-types": "",
    "tags": "",
    "questions": "",
    "question-options": "",
    "rooms": "",
    "schedules": "",
    "slots": "",
    "speaker-information": "",
    "mail-templates": "",
}


def load_config():
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.env")
    if os.path.exists(path):
        for line in open(path):
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                CFG[k.strip()] = v.strip()
    for k in CFG:
        if os.environ.get(k):
            CFG[k] = os.environ[k]


def log(*a):
    print(dt.datetime.now().strftime("%H:%M:%S"), *a, flush=True)


def get(url, token):
    for attempt in range(5):
        req = urllib.request.Request(url, method="GET", headers={
            "Authorization": f"Token {token}",
            "Accept": "application/json",
            "User-Agent": "pretalx-readonly-sync/1.0",
        })
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code in (401, 403, 404):
                raise
            if e.code == 429 or e.code >= 500:
                wait = int(e.headers.get("Retry-After") or 0) or 5 * (attempt + 1)
                log(f"  HTTP {e.code}, retrying in {wait}s")
                time.sleep(wait)
                continue
            raise
        except (urllib.error.URLError, TimeoutError) as e:
            log(f"  network error {e}, retrying")
            time.sleep(5 * (attempt + 1))
    raise RuntimeError(f"giving up on {url}")


def _key(row):
    return row.get("code", row.get("id")) if isinstance(row, dict) else None


def fetch_all(endpoint, extra, token, attempts=3):
    """All pages of one endpoint.

    Pretalx paginates with limit/offset, so a proposal added or deleted while we page
    shifts the pages: rows show up twice or get skipped (this broke the 30 Nov sync at
    the CfP deadline). Duplicates are dropped; if rows are missing compared with the
    reported total, the endpoint is fetched again.
    """
    base = f"{CFG['PRETALX_URL']}/api/events/{CFG['PRETALX_EVENT']}/{endpoint}/"
    for attempt in range(attempts):
        url = base + "?limit=250" + ("&" + extra if extra else "")
        rows, total = {}, None
        while url:
            page = get(url, token)
            total = page.get("count", total)
            for i, row in enumerate(page["results"]):
                rows[_key(row) if _key(row) is not None else (url, i)] = row
            url = page.get("next")
        out = list(rows.values())
        if total is None or len(out) >= total or attempt == attempts - 1:
            if total is not None and len(out) != total:
                log(f"{endpoint}: got {len(out)} rows, API reported {total}")
            return out
        log(f"{endpoint}: {len(out)} of {total} rows (data changed while paging), fetching again")
        time.sleep(2)


def i18n(v):
    if isinstance(v, dict):
        return v.get("en") or next(iter(v.values()), None)
    return v


def write_meta(snap_dir, **kw):
    """snapshots/<stamp>/meta.json: run status for the change reports and the web UI."""
    path = os.path.join(snap_dir, "meta.json")
    meta = {}
    if os.path.exists(path):
        try:
            meta = json.load(open(path))
        except ValueError:
            pass
    meta.update(kw)
    with open(path + ".tmp", "w") as f:
        json.dump(meta, f, indent=1)
    os.replace(path + ".tmp", path)


def build_db(path, data, prev_db, now=None):
    db = sqlite3.connect(path)
    db.executescript(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "schema.sql")).read())

    # raw tables: full JSON for every endpoint
    for ep, rows in data.items():
        t = "raw_" + ep.replace("-", "_")
        db.execute(f"CREATE TABLE {t} (key TEXT PRIMARY KEY, json TEXT)")
        db.executemany(f"INSERT OR REPLACE INTO {t} VALUES (?,?)",
                       [(str(r.get("code", r.get("id"))), json.dumps(r, ensure_ascii=False)) for r in rows])

    tracks = {t["id"]: i18n(t["name"]) for t in data.get("tracks", [])}
    types = {t["id"]: i18n(t["name"]) for t in data.get("submission-types", [])}
    tags = {t["id"]: t["tag"] for t in data.get("tags", [])}
    questions = {q["id"]: i18n(q["question"]) for q in data.get("questions", [])}
    speakers = {s["code"]: s for s in data.get("speakers", [])}
    rooms = {r["id"]: i18n(r["name"]) for r in data.get("rooms", [])}

    db.executemany("INSERT INTO tracks VALUES (?,?,?,?)",
                   [(t["id"], i18n(t["name"]), i18n(t.get("description")), t.get("color")) for t in data.get("tracks", [])])
    db.executemany("INSERT INTO questions VALUES (?,?,?,?)",
                   [(q["id"], i18n(q["question"]), q.get("target"), q.get("variant")) for q in data.get("questions", [])])

    want_track = CFG["PRETALX_TRACK"].strip()
    kept_codes = set()
    for s in data.get("submissions", []):
        tid = s["track"]["id"] if isinstance(s.get("track"), dict) else s.get("track")
        tname = tracks.get(tid)
        if want_track and tname != want_track:
            continue
        kept_codes.add(s["code"])
        names = [speakers.get(c, {}).get("name", c) for c in s.get("speakers", [])]
        db.execute("INSERT INTO submissions VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (
            s["code"], s.get("title"), s.get("state"), s.get("pending_state"), tid, tname,
            types.get(s.get("submission_type")), s.get("duration"), ", ".join(names),
            ", ".join(tags.get(t, str(t)) for t in s.get("tags", [])),
            s.get("abstract"), s.get("description"), s.get("notes"), s.get("internal_notes"),
            s.get("mean_score"), s.get("median_score"), len(s.get("reviews") or []),
            s.get("is_featured"), s.get("content_locale"),
            f"{CFG['PRETALX_URL']}/orga/event/{CFG['PRETALX_EVENT']}/submissions/{s['code']}/"))
        for c in s.get("speakers", []):
            db.execute("INSERT OR IGNORE INTO submission_speakers VALUES (?,?)", (s["code"], c))
        for a in s.get("answers", []):
            if isinstance(a, dict):
                q = a.get("question")
                qid = q["id"] if isinstance(q, dict) else q
                db.execute("INSERT INTO answers VALUES (?,?,?,?,?,?)", (
                    a["id"], "submission", s["code"], qid, questions.get(qid) or (i18n(q.get("question")) if isinstance(q, dict) else None),
                    a.get("answer")))

    for sp in data.get("speakers", []):
        subs = [c for c in sp.get("submissions", []) if not want_track or c in kept_codes]
        if want_track and not subs:
            continue
        db.execute("INSERT INTO speakers VALUES (?,?,?,?,?,?,?)", (
            sp["code"], sp.get("name"), sp.get("email"), sp.get("biography"), ", ".join(subs),
            sp.get("timezone"), sp.get("avatar_url")))
        for a in sp.get("answers", []):
            if isinstance(a, dict):
                q = a.get("question")
                qid = q["id"] if isinstance(q, dict) else q
                db.execute("INSERT OR IGNORE INTO answers VALUES (?,?,?,?,?,?)", (
                    a["id"], "speaker", sp["code"], qid, questions.get(qid), a.get("answer")))

    for r in data.get("reviews", []):
        if want_track and r.get("submission") not in kept_codes:
            continue
        db.execute("INSERT INTO reviews VALUES (?,?,?,?,?,?)", (
            r["id"], r.get("submission"), r.get("user"), r.get("score"), r.get("text"),
            json.dumps(r.get("scores"), ensure_ascii=False)))

    for sl in data.get("slots", []):
        sub = sl.get("submission")
        if want_track and sub not in kept_codes:
            continue
        db.execute("INSERT OR IGNORE INTO slots VALUES (?,?,?,?,?,?)", (
            sl.get("id"), sub, rooms.get(sl.get("room"), sl.get("room")), sl.get("start"), sl.get("end"),
            sl.get("schedule")))

    # carry change history forward and diff against the previous sync
    now = now or dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    if prev_db and os.path.exists(prev_db):
        db.execute("ATTACH ? AS prev", (prev_db,))
        has = lambda t: db.execute("SELECT 1 FROM prev.sqlite_master WHERE name=?", (t,)).fetchone()
        if has("changes"):
            db.execute("INSERT INTO changes SELECT * FROM prev.changes")
        if has("sync_runs"):
            db.execute("INSERT INTO sync_runs SELECT * FROM prev.sync_runs")
        if has("submissions"):
            db.execute("INSERT INTO changes SELECT ?, code, 'new submission', NULL, NULL, title FROM submissions WHERE code NOT IN (SELECT code FROM prev.submissions)", (now,))
            db.execute("INSERT INTO changes SELECT ?, code, 'removed', NULL, title, NULL FROM prev.submissions WHERE code NOT IN (SELECT code FROM submissions)", (now,))
            for f in ("title", "state", "pending_state", "track", "type", "duration", "speaker_names", "tags", "abstract", "description", "internal_notes", "review_count", "mean_score"):
                db.execute(f"""INSERT INTO changes SELECT ?, n.code, 'changed', '{f}', o.{f}, n.{f}
                    FROM submissions n JOIN prev.submissions o USING(code) WHERE n.{f} IS NOT o.{f}""", (now,))
        db.commit()
        db.execute("DETACH prev")
    counts = {ep: len(rows) for ep, rows in data.items()}
    db.execute("INSERT INTO sync_runs VALUES (?,?,?)", (now, CFG["PRETALX_TRACK"] or None, json.dumps(counts)))
    db.commit()
    db.close()
    return counts


def utcnow():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def fail(snap_dir, msg, code):
    log("ERROR: " + msg)
    write_meta(snap_dir, status="failed", error=msg, finished_at=utcnow())
    sys.exit(code)


def main():
    load_config()
    data_dir = CFG["PRETALX_DATA_DIR"]
    stamp = dt.datetime.now().strftime("%Y-%m-%dT%H%M%S")
    raw_dir = os.path.join(data_dir, "raw")
    snap_dir = os.path.join(data_dir, "snapshots", stamp)
    os.makedirs(raw_dir, exist_ok=True)
    os.makedirs(snap_dir, exist_ok=True)
    write_meta(snap_dir, status="running", started_at=utcnow(), pid=os.getpid())
    try:
        run(data_dir, raw_dir, snap_dir)
    except SystemExit:
        raise
    except BaseException as e:  # record crashes / network errors / Ctrl-C for the UI, then re-raise
        write_meta(snap_dir, status="failed", error=f"{type(e).__name__}: {e}", finished_at=utcnow())
        raise


def run(data_dir, raw_dir, snap_dir):
    try:
        token = open(CFG["PRETALX_TOKEN_FILE"]).read().strip()
    except OSError as e:
        fail(snap_dir, f"cannot read the API token file ({e.strerror})", 2)

    data, skipped = {}, {}
    for ep, extra in ENDPOINTS.items():
        try:
            rows = fetch_all(ep, extra, token)
        except urllib.error.HTTPError as e:
            if e.code == 401:
                fail(snap_dir, "Pretalx rejected the API token (HTTP 401). It may have been revoked or expired.", 2)
            log(f"skip {ep}: HTTP {e.code}")
            skipped[ep] = f"HTTP {e.code}"
            continue
        data[ep] = rows
        log(f"{ep}: {len(rows)}")
        blob = json.dumps(rows, ensure_ascii=False, indent=1)
        with open(os.path.join(raw_dir, ep + ".json.tmp"), "w") as f:
            f.write(blob)
        os.replace(os.path.join(raw_dir, ep + ".json.tmp"), os.path.join(raw_dir, ep + ".json"))
        with gzip.open(os.path.join(snap_dir, ep + ".json.gz"), "wt") as f:
            f.write(blob)

    if "submissions" not in data:
        fail(snap_dir, f"could not fetch submissions ({skipped.get('submissions', 'unknown error')}); kept the previous data", 1)

    db_path = os.path.join(data_dir, "pretalx.db")
    tmp = db_path + ".new"
    if os.path.exists(tmp):
        os.remove(tmp)
    now = utcnow()
    counts = build_db(tmp, data, db_path, now)
    os.replace(tmp, db_path)
    write_meta(snap_dir, status="ok", error=None, finished_at=utcnow(), synced_at=now, counts=counts, skipped=skipped)

    keep = int(CFG["PRETALX_KEEP_SNAPSHOTS"])
    snaps = sorted(os.listdir(os.path.join(data_dir, "snapshots")))
    for old in snaps[:-keep] if keep > 0 else []:
        shutil.rmtree(os.path.join(data_dir, "snapshots", old))
    log(f"done -> {db_path}")


if __name__ == "__main__":
    main()
