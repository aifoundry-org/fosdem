#!/usr/bin/env python3
"""Build speaker-research task batches for one track (default: $WEB_TRACK / AI Plumbers).

Each task carries what we already know about a speaker (Pretalx bio, talks, email *domain*,
links/handles from the contact answers, co-organizer doc entry) so a researcher can confirm
identity and fill in the professional profile.  Results go to
enrichment/speaker_research/out/<CODE>.json (see BRIEF.md) and are merged by match.py.

  research_tasks.py              write tasks/batch-NN.json for speakers without research
  research_tasks.py --all        ... for every speaker in the track (re-research)
  research_tasks.py --status     coverage summary, no files written
  research_tasks.py --batches N  number of batches (default 12)
"""
import json
import os
import re
import sqlite3
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(1, ROOT)
import settings  # noqa: E402  (settings.py: config.env, and where the data folder is)
TRACK = settings.TRACK
DB = settings.DB
OUT = os.path.join(settings.SPEAKER_RESEARCH, "out")
TASKS = os.path.join(settings.SPEAKER_RESEARCH, "tasks")

FREEMAIL = {"gmail.com", "googlemail.com", "outlook.com", "hotmail.com", "live.com", "yahoo.com", "icloud.com",
            "me.com", "proton.me", "protonmail.com", "pm.me", "gmx.de", "gmx.net", "web.de", "posteo.de",
            "mailbox.org", "fastmail.com", "aol.com", "yandex.ru", "qq.com", "163.com", "126.com", "comcast.net",
            "free.fr", "orange.fr", "laposte.net", "tutanota.com", "hey.com", "zoho.com", "msn.com", "duck.com"}
URL_RE = re.compile(r"https?://[^\s,;)>\]]+", re.I)
EMAIL_RE = re.compile(r"[\w.+-]+@([\w-]+(?:\.[\w-]+)+)")
HANDLE_RE = re.compile(r"(?<![\w.])@[\w.-]+(?::[\w.-]+|@[\w.-]+\.\w+)?")


def clip(t, n):
    t = re.sub(r"\s+", " ", t or "").strip()
    return t if len(t) <= n else t[: n - 1].rstrip() + "…"


def domain_info(email):
    d = (email or "").rsplit("@", 1)[-1].lower() if "@" in (email or "") else None
    if not d:
        return None
    return {"domain": d, "kind": "free-mail provider (no employer signal)" if d in FREEMAIL else "organisation or personal domain"}


def hints(answers):
    """URLs, handles and e-mail domains from free-text contact answers. Phone numbers are dropped."""
    out = []
    for q, a in answers:
        a = a or ""
        if q == "matrix_id" and a.strip():
            out.append(f"Matrix ID: {a.strip()}")
            continue
        for u in URL_RE.findall(a):
            if "discord.gg" not in u and "wa.me" not in u:
                out.append(f"URL: {u.rstrip('.')}")
        rest = URL_RE.sub(" ", a)
        for d in EMAIL_RE.findall(rest):
            if d.lower() not in FREEMAIL:
                out.append(f"e-mail domain: {d.lower()}")
        for h in HANDLE_RE.findall(EMAIL_RE.sub(" ", rest)):
            out.append(f"handle: {h}")
        m = re.search(r"linkedin:?\s*([A-Z][\w .'-]+)", rest, re.I)
        if m and "linkedin.com" not in a.lower():
            out.append(f"LinkedIn (name given): {m.group(1).strip()}")
    return sorted(set(out))


def load():
    db = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    subs = {r["code"]: dict(r) for r in db.execute("SELECT * FROM submissions WHERE track=?", (TRACK,))}
    links = [(r[0], r[1]) for r in db.execute(
        "SELECT ss.submission, ss.speaker FROM submission_speakers ss JOIN submissions s ON s.code=ss.submission WHERE s.track=?", (TRACK,))]
    codes = {sp for _, sp in links}
    speakers = {r["code"]: dict(r) for r in db.execute("SELECT * FROM speakers") if r["code"] in codes}
    ans = {}
    for r in db.execute("SELECT target_code, question, answer FROM answers"):
        ans.setdefault(r[0], []).append((r[1], r[2]))
    db.close()
    enr_path = settings.data("speaker_enrichment.json")
    doc = {}
    if os.path.exists(enr_path):
        e = json.load(open(enr_path, encoding="utf-8"))
        doc = {c: v.get("doc", v) for c, v in e.get("speakers", {}).items()} if e.get("track") == TRACK else {}
    return subs, links, speakers, ans, doc


def task(code, subs, links, speakers, ans, doc):
    sp = speakers[code]
    mine = [s for s, c in links if c == code]
    t = {"code": code, "name": sp["name"], "email_domain": domain_info(sp["email"]),
         "contact_hints": hints(ans.get(code, [])), "pretalx_bio": clip(sp["biography"], 1800), "proposals": []}
    for sc in mine:
        s = subs[sc]
        review_links = [u for q, a in ans.get(sc, []) if q.startswith("Extra review material") for u in URL_RE.findall(a or "")]
        t["proposals"].append({
            "code": sc, "title": s["title"],
            "co_speakers": [speakers[c]["name"] for x, c in links if x == sc and c != code and c in speakers],
            "abstract": clip(s["abstract"], 900), "description_excerpt": clip(s["description"], 600),
            "notes_to_organizers_excerpt": clip(s["notes"], 400), "links_in_review_material": review_links[:6]})
    d = doc.get(code)
    if d:
        t["coorganizer_doc"] = {k: d.get(k) for k in ("company", "company_detail", "company_confidence", "linkedin",
                                                     "linkedin_confidence", "likely_name", "note", "evidence")}
        weak = d.get("company_confidence") != "supported" or d.get("linkedin_confidence") != "supported"
        t["tier"] = "resolve" if weak else "enrich"
    else:
        t["tier"] = "full"
    return t


def main(argv):
    subs, links, speakers, ans, doc = load()
    done = {f[:-5] for f in os.listdir(OUT) if f.endswith(".json")} if os.path.isdir(OUT) else set()
    codes = sorted(speakers)
    todo = codes if "--all" in argv else [c for c in codes if c not in done]
    tiers = {}
    for c in codes:
        tiers.setdefault("done" if c in done else ("resolve" if c in doc and (doc[c].get("company_confidence") != "supported" or doc[c].get("linkedin_confidence") != "supported") else "enrich" if c in doc else "full"), []).append(c)
    print(f"{TRACK}: {len(codes)} speakers · researched {len(tiers.get('done', []))} · "
          f"to do: {len(tiers.get('full', []))} without any research, {len(tiers.get('resolve', []))} weak doc entries, "
          f"{len(tiers.get('enrich', []))} doc-only entries")
    if "--status" in argv:
        return 0
    n = int(argv[argv.index("--batches") + 1]) if "--batches" in argv else 12
    order = {"full": 0, "resolve": 1, "enrich": 2}
    tasks = sorted((task(c, subs, links, speakers, ans, doc) for c in todo), key=lambda t: (order[t["tier"]], t["name"].lower()))
    n = max(1, min(n, len(tasks)))
    batches = [[] for _ in range(n)]
    for i, t in enumerate(tasks):  # round-robin keeps the mix of tiers even; priority order is kept per batch
        batches[i % n].append(t)
    os.makedirs(TASKS, exist_ok=True)
    os.makedirs(OUT, exist_ok=True)
    for f in os.listdir(TASKS):
        if f.startswith("batch-"):
            os.remove(os.path.join(TASKS, f))
    for i, b in enumerate(batches):
        with open(os.path.join(TASKS, f"batch-{i:02d}.json"), "w", encoding="utf-8") as fh:
            json.dump(b, fh, ensure_ascii=False, indent=1)
        mix = ", ".join(f"{k} {sum(1 for t in b if t['tier'] == k)}" for k in order)
        print(f"batch-{i:02d}: {len(b)} speakers ({mix})")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
