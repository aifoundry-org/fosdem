#!/usr/bin/env python3
"""Research tasks for the Projects tab (see project_research/BRIEF.md): which open-source projects is each
proposal about?  Writes project_research/tasks/batch-NN.json; a researcher (human or agent) writes
project_research/out/<PROPOSAL CODE>.json for every proposal in the batch.

  project_tasks.py [--batches N]   tasks for proposals without a result yet, and for proposals whose text was
                                   edited after their check (these carry the earlier result as `previous`)
  project_tasks.py --all           ... for every proposal (e.g. to redo the research)
  project_tasks.py CODE [CODE...]  ... for these proposals
  project_tasks.py --status
"""
import json
import os
import re
import sqlite3
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "web"))
from projects import text_hash  # noqa: E402  (fingerprint of a proposal's text)
TRACK = os.environ.get("WEB_TRACK", "AI Plumbers")
DATA = os.environ.get("PRETALX_DATA_DIR", os.path.join(ROOT, "data"))
PR = os.path.join(HERE, "project_research")
OUT, TASKS = os.path.join(PR, "out"), os.path.join(PR, "tasks")
PITCH = os.path.join(HERE, "speaker_research", "out_pitch")
URL_RE = re.compile(r"https?://[^\s,;)>\]\"']+")


def done():
    return {f[:-5] for f in os.listdir(OUT) if f.endswith(".json")} if os.path.isdir(OUT) else set()


def result(code):
    try:
        d = json.load(open(os.path.join(OUT, code + ".json"), encoding="utf-8"))
        return d if isinstance(d, dict) else None
    except (OSError, ValueError):
        return None


def pitch_hint(code):
    """What the vendor-pitch check already found out about the talk's subject (often the main repo)."""
    try:
        p = json.load(open(os.path.join(PITCH, code + ".json"), encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return {"subject": p.get("subject"), "product": p.get("product"), "verdict": p.get("verdict"),
            "evidence": p.get("evidence"), "checked_at": p.get("checked_at")}


def main(argv):
    db = sqlite3.connect(f"file:{os.path.join(DATA, 'pretalx.db')}?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    subs = [dict(r) for r in db.execute("SELECT * FROM submissions WHERE track=? ORDER BY code", (TRACK,))]
    codes = {s["code"] for s in subs}
    answers = {}
    for code, q, a in db.execute("SELECT target_code, question, answer FROM answers"):
        if code in codes and a:
            answers.setdefault(code, {})[q] = a
    have = done()
    picked = [a.upper() for a in argv if re.fullmatch(r"[A-Za-z0-9]{6}", a)]
    unknown = [c for c in picked if c not in codes]
    if unknown:
        print("not in the track:", " ".join(unknown))
        return 2
    # the speaker rewrote the proposal after it was checked: the result may no longer hold
    edited = {s["code"] for s in subs if s["code"] in have
              and isinstance((result(s["code"]) or {}).get("text_hash"), str) and result(s["code"])["text_hash"] != text_hash(s)}
    todo = [s for s in subs if (s["code"] in picked if picked else "--all" in argv or s["code"] not in have or s["code"] in edited)]
    gone = sorted(have - codes)
    print(f"{TRACK}: projects checked for {len(codes & have)}/{len(subs)} proposals"
          + (f" \u00b7 {len(edited)} edited since" if edited else "")
          + (f" \u00b7 {len(gone)} result(s) for proposals no longer in the track" if gone else ""))
    if "--status" in argv:
        for s in subs:
            if s["code"] not in have:
                print(f"  to do: {s['code']}  {s['title']}")
            elif s["code"] in edited:
                print(f"  edited after its check: {s['code']}  {s['title']}")
        return 0
    if not todo:
        print("nothing to do")
        return 0
    n = int(argv[argv.index("--batches") + 1]) if "--batches" in argv else 12
    n = max(1, min(n, len(todo) or 1))
    os.makedirs(TASKS, exist_ok=True)
    os.makedirs(OUT, exist_ok=True)
    for f in os.listdir(TASKS):
        if f.startswith("batch-"):
            os.remove(os.path.join(TASKS, f))
    batches = [[] for _ in range(n)]
    for i, s in enumerate(todo):
        a = answers.get(s["code"], {})
        extra = next((v for q, v in a.items() if q.startswith("Extra review material")), None)
        text = "\n".join(filter(None, (s["abstract"], s["description"], s["notes"], extra)))
        task = {
            "code": s["code"], "title": s["title"], "abstract": s["abstract"], "description": s["description"],
            "notes_to_organizers": s["notes"], "software_licenses_answer": a.get("Software license(s)"),
            "extra_review_material": extra,
            "links_in_text": sorted(set(u.rstrip(".") for u in URL_RE.findall(text))),
            "pitch_check_hint": pitch_hint(s["code"]),
            "text_hash": text_hash(s)}          # goes into the result as is
        if s["code"] in have:                   # a redo: the earlier result is a starting point, not the answer
            task["redo"] = True
            task["previous"] = result(s["code"])
        batches[i % n].append(task)
    for i, b in enumerate(batches):
        if b:
            with open(os.path.join(TASKS, f"batch-{i:02d}.json"), "w", encoding="utf-8") as fh:
                json.dump({"track": TRACK, "proposals": b}, fh, ensure_ascii=False, indent=1)
            print(f"batch-{i:02d}: {len(b)} proposals")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
