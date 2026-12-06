#!/usr/bin/env python3
"""Open-source projects that the track's proposals are about (Projects tab).

Inputs, all local (nothing is fetched here), in the data folder (settings.py):
  project_research/out/<PROPOSAL CODE>.json  per proposal: the projects it covers, see enrichment/project_research/BRIEF.md
  project_research/projects.json             curation: names, aliases, umbrella grouping, "well-known"
                                             (format: enrichment/project_research/projects.example.json)
  projects/stats.json                        repo facts (stars, licence, moved-to), enrichment/project_stats.py

A project's identity is its repository (repo_key); the same repo named differently in two proposals is one
project, and renamed repos are followed through the redirects recorded in stats.json.

Roles of a project in a talk:
  subject    the talk is about it
  used       a substantial building block / comparison target of the talk
             ("named_in": "inferred" marks a link the proposal does not spell out; it is counted and flagged)
  mentioned  only named; never counted.  Also derived here by looking for the project's name in the text of
             proposals whose research did not list it.
For proposals that have not been researched yet, a project named in the title counts as covered ("auto").

  projects.py            summary + consistency warnings
  projects.py --json     the view the web UI gets
"""
import collections
import glob
import hashlib
import json
import os
import re
import sys
from urllib.parse import unquote, urlparse

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if ROOT not in sys.path:
    sys.path.insert(1, ROOT)
import settings  # noqa: E402  (settings.py: config.env, and where the data folder is)

RESEARCH = settings.PROJECT_RESEARCH
OUT_DIR = os.path.join(RESEARCH, "out")
CURATION = os.path.join(RESEARCH, "projects.json")
KNOWN_MIN_STARS = 1000      # "well-known" unless projects.json says otherwise
COUNTED = ("subject", "used")
ROLES = COUNTED + ("mentioned",)
HOSTS = {"github.com": "github", "gitlab.com": "gitlab", "huggingface.co": "huggingface", "codeberg.org": "codeberg",
         "git.kernel.org": "kernel", "sr.ht": "sourcehut", "git.sr.ht": "sourcehut", "bitbucket.org": "bitbucket"}
# path prefixes that are not an owner on these hosts
HF_KINDS = ("datasets", "spaces", "collections")


# ------------------------------------------------------------------ repository identity
def _split(url):
    u = urlparse(url.strip() if "://" in url else "https://" + url.strip())
    host = (u.hostname or "").lower()
    host = host[4:] if host.startswith("www.") else host
    parts = [unquote(p) for p in u.path.split("/") if p]
    return host, parts, u


def repo_key(url):
    """Canonical identity of a repository URL: 'github.com/owner/repo' (lower case), or None.

    Deep links (/tree/main/x, /blob/..., /-/tree/..., .git, ?query) all map to the repository itself.
    """
    if not isinstance(url, str) or not re.match(r"\s*(https?://)?[\w.-]+\.[a-z]{2,}(/|\s*$)", url, re.I):
        return None
    host, parts, u = _split(url)
    if not host:
        return None
    if parts and parts[-1].endswith(".git"):
        parts[-1] = parts[-1][:-4]
    if host == "github.com":
        parts = parts[:2]
    elif host == "huggingface.co":
        parts = parts[:3] if parts[:1] and parts[0] in HF_KINDS else parts[:2]
    elif "-" in parts:                      # GitLab: group/sub/project/-/tree/main
        parts = parts[:parts.index("-")]
    elif host in ("codeberg.org", "bitbucket.org"):
        parts = parts[:2]
    key = "/".join([host] + parts).lower().rstrip("/")
    if u.query and host not in HOSTS:       # gitweb style: ?p=postgresql.git
        key += "?" + u.query.lower()
    return key


def web_url(url):
    """The address as a link target: always http(s), so that nothing else can end up in an href.  None if it is no address."""
    if not repo_key(url):
        return None
    url = url.strip()
    return url if re.match(r"https?://", url, re.I) else "https://" + url


def host_kind(url):
    host = _split(url)[0]
    if host in HOSTS:
        return HOSTS[host]
    return "gitlab" if host.startswith("gitlab.") else "web"


def repo_slug(url):
    """Short text for the repo link: 'owner/repo' on forges, host + path elsewhere."""
    key = repo_key(url) or ""
    host, _, path = key.partition("/")
    if host in ("github.com", "gitlab.com", "codeberg.org", "huggingface.co", "bitbucket.org"):
        _, parts, _u = _split(url)                      # keep the original capitalisation
        n = len(path.split("/")) if path else 0
        parts = [p[:-4] if p.endswith(".git") else p for p in parts[:n]]
        return "/".join(parts) or host
    if host == "git.kernel.org":
        m = re.search(r"/git/(.+)$", path)
        return "kernel.org: " + (m.group(1) if m else path)
    return key.split("?")[0]


TEXT_FIELDS = ("title", "abstract", "description", "notes")


def text_hash(sub):
    """Fingerprint of what a proposal says.  A research result carries the one it was based on, so a proposal that is
    edited afterwards can be told apart (spacing does not count)."""
    text = "\n".join(re.sub(r"\s+", " ", sub.get(k) or "").strip() for k in TEXT_FIELDS)
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:12]


def slugify(s):
    return re.sub(r"[^a-z0-9]+", "-", (s or "").lower()).strip("-") or "project"


def norm_name(s):
    return re.sub(r"[^a-z0-9]+", "", (s or "").lower())


# ------------------------------------------------------------------ inputs
def _read_json(path, default):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return default


def load_curation(path=CURATION):
    """(curation dict, problem or None).  A missing file is fine; a broken one is reported and ignored."""
    try:
        with open(path, encoding="utf-8") as fh:
            d = json.load(fh)
        if not isinstance(d, dict) or not isinstance(d.get("projects") or [], list):
            raise ValueError("expected an object with a \"projects\" list")
        return d, None
    except FileNotFoundError:
        return {}, None
    except (OSError, ValueError) as e:
        return {}, f"projects.json is not readable, so names and grouping come from the research files alone: {e}"


def _strings(v):
    """A list of strings from a curation field that may also be given as a single string."""
    return [x.strip() for x in ([v] if isinstance(v, str) else v if isinstance(v, list) else []) if isinstance(x, str) and x.strip()]


def load_research(codes, out_dir=OUT_DIR):
    """{proposal code: research dict} for the given codes only; unreadable files are reported, not fatal."""
    res, bad = {}, []
    for f in sorted(glob.glob(os.path.join(out_dir, "*.json"))):
        code = os.path.basename(f)[:-5]
        if code not in codes:
            continue
        try:
            with open(f, encoding="utf-8") as fh:
                d = json.load(fh)
            if not isinstance(d, dict):
                raise ValueError("not an object")
        except (OSError, ValueError) as e:  # a half-written file must not break the page
            bad.append(f"{os.path.basename(f)}: {e}")
            continue
        res[code] = d
    return res, bad


def _clean(s, n=200):
    s = re.sub(r"\s+", " ", s).strip() if isinstance(s, str) else ""
    return (s[: n - 1].rstrip() + "\u2026") if len(s) > n else s


def _entries(d):
    """Valid project entries of one research file."""
    out = []
    for p in d.get("projects") or []:
        if not isinstance(p, dict):
            continue
        name, key = _clean(p.get("name"), 80), repo_key(p.get("repo"))
        role = str(p.get("role") or "").strip().lower()
        if not name or not key or role not in ROLES:
            continue
        inferred = str(p.get("named_in") or "").strip().lower() == "inferred"   # the proposal does not name it
        if inferred and role == "mentioned":        # ... so it cannot be "named in passing" either
            continue
        comp = p.get("component") if isinstance(p.get("component"), dict) else None
        if comp:
            comp = {"name": _clean(comp.get("name"), 80) or None, "repo": web_url(comp.get("repo"))}
            comp = comp if comp["name"] or comp["repo"] else None
        out.append({"name": name, "repo": web_url(p["repo"]), "key": key, "role": role, "what": _clean(p.get("what"), 140) or None,
                    "component": comp, "license": _clean(p.get("license"), 60) or None, "inferred": inferred})
    return out


# ------------------------------------------------------------------ name matching
def _distinctive(name):
    """llama.cpp, vLLM, llm-d, KServe: safe to look for in any capitalisation. Podman, Feast: exact case only."""
    return bool(re.search(r"[\d._/+-]", name) or re.search(r"[a-z][A-Z]|[A-Z]{2}", name))


def _pattern(name):
    body = r"[\s\u00a0-]+".join(re.escape(w) for w in re.split(r"[\s-]+", name.strip()) if w)
    return rf"(?<![\w.+/-]){body}(?![\w+/-]|\.\w)"


class Matcher:
    """Finds project names in proposal text. One pass per text."""

    def __init__(self, names):          # names: iterable of (project id, name, exact_case or None)
        self.ids_i, self.ids_c, pi, pc = {}, {}, [], []
        for pid, name, exact in names:
            name = (name or "").strip()
            if len(name) < 2:
                continue
            if exact if exact is not None else not _distinctive(name):
                self.ids_c.setdefault(name, pid)
                pc.append(name)
            else:
                self.ids_i.setdefault(norm_name(name), pid)
                pi.append(name)
        alt = lambda l: "|".join(_pattern(n) for n in sorted(set(l), key=len, reverse=True))
        self.rx_i = re.compile(alt(pi), re.I) if pi else None
        self.rx_c = re.compile(alt(pc)) if pc else None

    def find(self, text):
        found = set()
        if not text:
            return found
        if self.rx_i:
            for m in self.rx_i.finditer(text):
                pid = self.ids_i.get(norm_name(m.group(0)))
                if pid:
                    found.add(pid)
        if self.rx_c:
            for m in self.rx_c.finditer(text):
                pid = self.ids_c.get(re.sub(r"[\s\u00a0]+", " ", m.group(0)))
                if pid:
                    found.add(pid)
        return found


# ------------------------------------------------------------------ the view
def build(subs, research=None, curation=None, stats=None):
    """subs: [{code, title, abstract, description, notes}] of ONE track. Returns the Projects-tab view."""
    codes = {s["code"] for s in subs}
    bad = []
    if research is None:
        research, bad = load_research(codes)
    research = {c: d for c, d in research.items() if c in codes}
    warnings = [f"unreadable research file {b}" for b in bad]
    if curation is None:
        curation, problem = load_curation()
        if problem:
            warnings.append(problem)
    stats = stats if stats is not None else load_stats()
    repos = stats.get("repos") if isinstance(stats.get("repos"), dict) else {}

    def canon(key):                     # follow recorded renames (ggerganov/llama.cpp -> ggml-org/llama.cpp)
        seen = set()
        while key in repos and repos[key].get("key") and repos[key]["key"] != key and key not in seen:
            seen.add(key)
            key = repos[key]["key"]
        return key

    # curated projects: several repos / names can be folded into one plaque
    cur, owner = {}, {}
    for c in curation.get("projects") or []:
        if not isinstance(c, dict):
            warnings.append(f"projects.json: not an entry: {str(c)[:60]}")
            continue
        key = repo_key(c.get("repo"))
        if not key or not c.get("name"):
            warnings.append(f"projects.json: entry without name/repo: {c.get('name') or c.get('repo')}")
            continue
        key = canon(key)
        cur[key] = c
        for alt in _strings(c.get("repos")):
            if repo_key(alt):
                owner[canon(repo_key(alt))] = key
    resolve = lambda key: owner.get(canon(key), canon(key))

    now = {s["code"]: text_hash(s) for s in subs}
    projects, by_sub = {}, {}
    for code in sorted(research):
        d = research[code]
        links = {}
        for e in _entries(d):
            key = resolve(e["key"])
            p = projects.setdefault(key, {"key": key, "names": collections.Counter(), "repo_seen": {}, "licenses": collections.Counter(), "talks": {}})
            p["names"][e["name"]] += 1
            p["repo_seen"].setdefault(e["key"], e["repo"])
            if e["license"]:
                p["licenses"][e["license"]] += 1
            comp = e["component"]
            if not comp and e["key"] != key and canon(e["key"]) != key:   # folded in by curation: keep what it was
                comp = {"name": e["name"], "repo": e["repo"]}
            link = {"code": code, "role": e["role"], "what": e["what"], "component": comp, "inferred": e["inferred"]}
            old = links.get(key)
            if not old or ROLES.index(link["role"]) < ROLES.index(old["role"]):   # listed twice: the stronger role wins
                links[key] = link
        for key, link in links.items():
            projects[key]["talks"][code] = link
        not_open = [{"name": _clean(x.get("name"), 80), "status": _clean(x.get("status"), 80) or None,
                     "url": x.get("url") if isinstance(x.get("url"), str) and re.match(r"https?://", x["url"]) else None}
                    for x in d.get("not_open") or [] if isinstance(x, dict) and _clean(x.get("name"))]
        by_sub[code] = {"checked": True, "projects": [], "not_open": not_open,
                        "no_project": _clean(d.get("no_project"), 240) or None,
                        "note": _clean(d.get("note"), 1400) or None,      # the researcher's caveats, shown with the proposal
                        # the speaker changed the text after the check: the links may no longer hold
                        "edited": isinstance(d.get("text_hash"), str) and d["text_hash"] != now[code],
                        "checked_at": d.get("checked_at") or None}

    out = []
    ids = {}
    for key, p in projects.items():
        c = cur.get(key, {})
        st = repos.get(key) or next((repos[k] for k in p["repo_seen"] if canon(k) == key and k in repos), {})
        name = c.get("name") or sorted(p["names"].items(), key=lambda kv: (-kv[1], len(kv[0]), kv[0]))[0][0]
        repo = web_url(c.get("repo")) or web_url(st.get("url")) or p["repo_seen"].get(key) or next(iter(p["repo_seen"].values()))
        pid = slugify(c.get("id") or name)
        if pid in ids:                  # two different repos with the same name: keep both, tell them apart
            warnings.append(f"two projects are called '{name}': {ids[pid]} and {key} (merge them in projects.json with \"repos\", or rename one)")
            pid = slugify(name + "-" + key.split("/")[1] if "/" in key else key)
            while pid in ids:
                pid += "-2"
        ids[pid] = key
        stars, stars_src = st.get("stars"), None
        if repo_key(c.get("stars_from")):   # the project lives off the forges (kernel.org ...): stars of its mirror
            mirror = repos.get(canon(repo_key(c["stars_from"]))) or {}
            if mirror.get("stars") is not None:
                stars, stars_src = mirror["stars"], re.sub(r"^https?://", "", mirror.get("url") or c["stars_from"]).rstrip("/")
        known = c["known"] if isinstance(c.get("known"), bool) else bool(stars is not None and stars >= KNOWN_MIN_STARS)
        # licence: curated, else what the researchers read in the repository (they see dual licences and custom
        # texts that the forge reports as one licence or as "Other"), else what the forge says
        lic = c.get("license") or (p["licenses"].most_common(1)[0][0] if p["licenses"] else None) \
            or (st.get("license") if st.get("license") not in (None, "", "Other", "NOASSERTION") else None)
        aliases = _strings(c.get("aliases"))
        seen_names = [n for n in p["names"] if n != name]
        out.append({
            "id": pid, "name": name, "repo": repo, "host": host_kind(repo), "slug": repo_slug(repo),
            "about": _clean(c.get("about") or st.get("description"), 220) or None,
            "stars": stars, "stars_src": stars_src, "likes": st.get("likes"), "license": lic,
            "known": known, "known_why": ("curated" if isinstance(c.get("known"), bool) else "stars") if known else None,
            "archived": bool(st.get("archived")), "unreachable": st.get("ok") is False,
            # logo: the owning organisation's picture; a personal account's picture shows a person, so initials instead
            "avatar": web_url(c.get("avatar")) or (web_url(st.get("avatar")) if st.get("owner_org") is not False else None),
            "homepage": web_url(c.get("homepage")),
            "stats_at": st.get("fetched_at"), "aliases": sorted(set(aliases + seen_names)),
            "_match": c.get("match", True), "_exact": c.get("exact_case"), "_names": [name] + aliases + seen_names,
            "talks": sorted(p["talks"].values(), key=lambda t: (COUNTED.index(t["role"]) if t["role"] in COUNTED else 9, t["code"])),
        })
    if not repos and out:
        warnings.append("no repository facts yet (stars, licence): run enrichment/project_stats.py")

    # names in the text: mentions for researched proposals, title hits for the ones nobody looked at yet
    matcher = Matcher((p["id"], n, p["_exact"]) for p in out if p["_match"] is not False for n in p["_names"])
    by_id = {p["id"]: p for p in out}
    for s in subs:
        code = s["code"]
        in_title = matcher.find(s.get("title"))
        in_text = in_title | matcher.find("\n".join(filter(None, (s.get("abstract"), s.get("description"), s.get("notes")))))
        if code not in by_sub:
            by_sub[code] = {"checked": False, "projects": [], "not_open": [], "no_project": None, "note": None, "edited": False,
                            "checked_at": None}
        for pid in sorted(in_text):
            p = by_id[pid]
            if any(t["code"] == code for t in p["talks"]):
                continue
            auto = not by_sub[code]["checked"] and pid in in_title
            p["talks"].append({"code": code, "role": "subject" if auto else "mentioned", "what": None, "component": None, "auto": True})
    for p in out:
        for t in p["talks"]:
            t.setdefault("auto", False)
            t.setdefault("inferred", False)
        p["talks"].sort(key=lambda t: (ROLES.index(t["role"]), t["auto"], t["code"]))
        p["n"] = sum(1 for t in p["talks"] if t["role"] in COUNTED)
        p["n_subject"] = sum(1 for t in p["talks"] if t["role"] == "subject")
        for t in p["talks"]:
            if t["role"] in COUNTED:
                by_sub[t["code"]]["projects"].append({"id": p["id"], "role": t["role"], "what": t["what"], "auto": t["auto"],
                                                     "inferred": t["inferred"], "component": t["component"]})
        for k in ("_match", "_exact", "_names"):
            del p[k]
    out = [p for p in out if p["n"] or any(t["role"] == "mentioned" and not t["auto"] for t in p["talks"])]
    order = {p["id"]: i for i, p in enumerate(sorted(out, key=lambda p: (not p["known"], -p["n"], -(p["stars"] or 0), p["name"].lower())))}
    out.sort(key=lambda p: order[p["id"]])
    for b in by_sub.values():
        b["projects"].sort(key=lambda x: (COUNTED.index(x["role"]), order.get(x["id"], 1e9)))
    for code, d in research.items():
        if not by_sub[code]["projects"] and not by_sub[code]["no_project"]:
            warnings.append(f"{code}: no project and no 'no_project' reason")
    checked = sum(1 for c in codes if by_sub[c]["checked"])
    looked = sorted(p["stats_at"] for p in out if p.get("stats_at"))    # repository facts are refreshed a few per night
    return {
        "list": out, "by_submission": {c: by_sub[c] for c in sorted(codes)},
        "meta": {"proposals": len(codes), "checked": checked, "edited": sum(1 for c in codes if by_sub[c]["edited"]),
                 "with_project": sum(1 for c in codes if by_sub[c]["projects"]),
                 "dates": sorted({d.get("checked_at") for d in research.values() if isinstance(d.get("checked_at"), str)}),
                 "known_min_stars": KNOWN_MIN_STARS,
                 "stats_from": looked[0] if looked else None, "stats_at": looked[-1] if looked else None,
                 "brief": "enrichment/project_research/BRIEF.md"},
        "warnings": warnings,
    }


def data_dir():
    return settings.DATA


def stats_path():
    return os.path.join(data_dir(), "projects", "stats.json")


def load_stats():
    d = _read_json(stats_path(), {})
    return d if isinstance(d, dict) else {}


_cache = {"sig": None, "view": None}


def view(subs):
    """build() with a cache: research files, curation and stats are only re-read when one of them changed."""
    def mt(p):
        try:
            return os.stat(p).st_mtime_ns
        except OSError:
            return 0
    files = sorted(glob.glob(os.path.join(OUT_DIR, "*.json")))
    sig = (tuple((s["code"], s.get("title"), s.get("abstract"), s.get("description"), s.get("notes")) for s in subs),
           tuple((f, mt(f)) for f in files), mt(CURATION), mt(stats_path()))
    sig = hash(sig)
    if _cache["sig"] != sig:
        _cache.update(sig=sig, view=build(subs))
    return _cache["view"]


def track_subs(track):
    import sqlite3
    db = sqlite3.connect(f"file:{os.path.join(data_dir(), 'pretalx.db')}?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    subs = [dict(r) for r in db.execute("SELECT code, title, abstract, description, notes FROM submissions WHERE track=? ORDER BY code", (track,))]
    db.close()
    return subs


def main(argv):
    track = settings.TRACK
    v = build(track_subs(track))
    if "--json" in argv:
        json.dump(v, sys.stdout, ensure_ascii=False, indent=1)
        return 0
    m, lst = v["meta"], v["list"]
    talked = [p for p in lst if p["n"]]             # the plaques; the rest are only named in passing
    print(f"{track}: {len(talked)} projects with talks ({sum(1 for p in talked if p['known'])} well-known), "
          f"{len(lst) - len(talked)} only named \u00b7 {m['checked']}/{m['proposals']} proposals checked, "
          f"{m['with_project']} cover at least one project")
    for p in lst[:15]:
        stars = f"{p['stars']:,}" if p["stars"] is not None else "-"
        print(f"  {p['n']:2d} talk{'s' if p['n'] != 1 else ' '}  {p['name']:<28} \u2605 {stars:>8}  {p['repo']}")
    todo = [c for c, b in v["by_submission"].items() if not b["checked"]]
    if todo:
        print(f"  not checked yet ({len(todo)}): {' '.join(todo)}  ->  enrichment/project_tasks.py")
    edited = [c for c, b in v["by_submission"].items() if b["edited"]]
    if edited:
        print(f"  edited after their check ({len(edited)}): {' '.join(edited)}  ->  enrichment/project_tasks.py")
    for w in v["warnings"]:
        print("  WARN", w)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
