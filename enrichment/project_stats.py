#!/usr/bin/env python3
"""Repository facts for the Projects tab: does the repo exist, where does it live now, licence, stars.

  project_stats.py check URL [URL...]    verify repositories, one line each (used while researching, see
                                         project_research/BRIEF.md); nothing is stored
  project_stats.py [--max N] [--days D]  refresh data/projects/stats.json for the repos named in
                                         project_research/out/*.json and projects.json: new ones first, then the
                                         oldest; entries younger than D days (default 7) are left alone
  project_stats.py --all                 re-fetch everything
  project_stats.py --status

GitHub is read from the repository's web page (the API allows 60 requests an hour from this machine; it is only
the fallback, or used first when a token is in $GITHUB_TOKEN or ~/.config/pretalx-sync/github_token).  GitLab
instances, Codeberg/Forgejo and Hugging Face are asked through their public APIs.  Anything else is checked for
existence only.  Read-only: GET requests, nothing is written anywhere but the local cache.
"""
import datetime as dt
import glob
import html
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from urllib.parse import quote

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "web"))
import projects as pj  # noqa: E402  (web/projects.py: repo_key, paths)

UA = "pretalx-sync/1.0 (read-only project check)"   # a browser-like UA gets bot challenges on some forges
TIMEOUT = 25
PAUSE = 0.6            # seconds between requests to the same kind of host
SPDX_NONE = {"NOASSERTION", "OTHER", ""}


class Temporary(Exception):
    """Could not find out right now (network, rate limit): keep what we had."""


def now():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def get(url, headers=None, tries=3):
    """-> (status, final url, text). Follows redirects; 404/410 are answers, 429/5xx are retried."""
    last = None
    for i in range(tries):
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "en", **(headers or {})})
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
                return r.status, r.geturl(), r.read(3_000_000).decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            if e.code in (404, 410, 451):
                return e.code, e.geturl() or url, ""
            if e.code in (401, 403) and "api.github.com" not in url:
                return e.code, e.geturl() or url, ""
            last = f"HTTP {e.code}"
            wait = int(e.headers.get("Retry-After") or 0) if e.code == 429 else 0
            if e.code == 403:           # GitHub API: out of quota, no point in retrying
                raise Temporary(f"{url}: HTTP 403 (rate limit)")
            time.sleep(min(60, max(wait, 3 * (i + 1))))
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            last = str(getattr(e, "reason", e))
            time.sleep(2 * (i + 1))
    raise Temporary(f"{url}: {last}")


def get_json(url, headers=None):
    status, final, body = get(url, headers)
    if status != 200:
        return status, None
    try:
        return status, json.loads(body)
    except ValueError:
        return status, None


def _find(o, key):
    """First dict anywhere in o that has `key`."""
    stack = [o]
    while stack:
        x = stack.pop()
        if isinstance(x, dict):
            if key in x:
                return x
            stack.extend(x.values())
        elif isinstance(x, list):
            stack.extend(x)
    return None


def parse_github_html(page):
    """Facts embedded in a GitHub repository page (the 'About' box), or None if the page has no such data."""
    about = None
    for m in re.finditer(r'<script type="application/json"[^>]*>(.*?)</script>', page, re.S):
        if "stargazerCount" not in m.group(1):
            continue
        try:
            about = _find(json.loads(m.group(1)), "stargazerCount")
        except ValueError:
            about = None
        if about:
            break
    if about:
        repo = about.get("repo") if isinstance(about.get("repo"), dict) else {}
        lic = repo.get("license") if isinstance(repo.get("license"), dict) else {}
        spdx = lic.get("spdxId") or ""
        org = re.search(r'"isOrgOwned":(true|false)', page)     # a personal account's avatar is a person, not a logo
        return {"stars": about.get("stargazerCount"), "description": about.get("description") or None,
                "license": (spdx if spdx not in SPDX_NONE else lic.get("name")) or None,
                "archived": bool(repo.get("isArchived")), "fork": bool(repo.get("isFork")),
                "mirror": bool(repo.get("isMirror")), "avatar": repo.get("ownerAvatarUrl") or None,
                "owner_org": (org.group(1) == "true") if org else None}
    m = re.search(r'"stargazerCount":(\d+)', page)       # the layout changed: take what plain patterns still give
    if not m:
        return None
    spdx = re.search(r'"spdxId":"([^"]+)"', page)
    desc = re.search(r'<meta property="og:description" content="([^"]*)"', page)
    desc = re.sub(r"\s*Contribute to \S+ development by creating an account on GitHub\.?$", "", html.unescape(desc.group(1))) if desc else None
    return {"stars": int(m.group(1)), "description": desc or None,
            "license": spdx.group(1) if spdx and spdx.group(1) not in SPDX_NONE else None,
            "archived": '"isArchived":true' in page, "fork": '"isFork":true' in page, "mirror": False, "avatar": None}


def github_token():
    tok = os.environ.get("GITHUB_TOKEN")
    if not tok:
        try:
            tok = open(os.path.expanduser("~/.config/pretalx-sync/github_token")).read().strip()
        except OSError:
            tok = None
    return tok or None


def github_api(owner, repo):
    tok = github_token()
    status, d = get_json(f"https://api.github.com/repos/{quote(owner)}/{quote(repo)}",
                         {"Accept": "application/vnd.github+json", **({"Authorization": "Bearer " + tok} if tok else {})})
    if status == 404:
        return {"ok": False, "status": 404}
    if not isinstance(d, dict) or "full_name" not in d:
        raise Temporary(f"GitHub API: HTTP {status}")
    lic = (d.get("license") or {}).get("spdx_id") or ""
    return {"ok": True, "status": 200, "url": d.get("html_url"), "stars": d.get("stargazers_count"),
            "description": d.get("description"), "license": (lic if lic not in SPDX_NONE else (d.get("license") or {}).get("name")) or None,
            "archived": bool(d.get("archived")), "fork": bool(d.get("fork")), "mirror": bool(d.get("mirror_url")),
            "avatar": (d.get("owner") or {}).get("avatar_url"),
            "owner_org": (d.get("owner") or {}).get("type") == "Organization", "via": "github api"}


def github(parts):
    if len(parts) < 2:                   # an organisation: all we can say is that it exists
        status, final, _ = get("https://github.com/" + quote(parts[0]))
        return {"ok": status == 200, "status": status, "url": final.rstrip("/"), "org": True,
                "avatar": f"https://github.com/{parts[0]}.png?size=96" if status == 200 else None, "via": "github page"}
    owner, repo = parts[0], parts[1]
    if github_token():
        try:
            return github_api(owner, repo)
        except Temporary:
            pass
    status, final, page = get(f"https://github.com/{quote(owner)}/{quote(repo)}")
    if status != 200:
        return {"ok": False, "status": status}
    facts = parse_github_html(page)
    if facts is None:
        try:
            return github_api(owner, repo)
        except Temporary:
            return {"ok": True, "status": 200, "url": final, "via": "github page (no details)"}
    return {"ok": True, "status": 200, "url": final, **facts, "via": "github page"}


def gitlab(host, parts):
    path = "/".join(parts)
    status, d = get_json(f"https://{host}/api/v4/projects/{quote(path, safe='')}?license=true")
    if not isinstance(d, dict) or "path_with_namespace" not in d:
        return None
    lic = d.get("license") if isinstance(d.get("license"), dict) else {}
    return {"ok": True, "status": 200, "url": d.get("web_url"), "stars": d.get("star_count"), "description": d.get("description") or None,
            "license": lic.get("nickname") or lic.get("name") or None, "archived": bool(d.get("archived")),
            "fork": bool(d.get("forked_from_project")), "mirror": bool(d.get("mirror")), "avatar": d.get("avatar_url"), "via": "gitlab api"}


def gitea(host, parts):
    if len(parts) < 2:
        return None
    status, d = get_json(f"https://{host}/api/v1/repos/{quote(parts[0])}/{quote(parts[1])}")
    if not isinstance(d, dict) or "full_name" not in d:
        return None
    return {"ok": True, "status": 200, "url": d.get("html_url"), "stars": d.get("stars_count"), "description": d.get("description") or None,
            "license": None, "archived": bool(d.get("archived")), "fork": bool(d.get("fork")), "mirror": bool(d.get("mirror")),
            "avatar": d.get("avatar_url") or (d.get("owner") or {}).get("avatar_url"), "via": "forgejo api"}


def huggingface(parts):
    kind = parts[0] if parts and parts[0] in pj.HF_KINDS else "models"
    rest = parts[1:] if kind != "models" else parts
    if kind == "collections" or len(rest) < 2:
        return None
    status, d = get_json(f"https://huggingface.co/api/{kind}/{quote(rest[0])}/{quote(rest[1])}")
    if status in (401, 404):
        return {"ok": False, "status": status}
    if not isinstance(d, dict) or "id" not in d:
        return None
    card = d.get("cardData") if isinstance(d.get("cardData"), dict) else {}
    lic = card.get("license") or next((t[8:] for t in d.get("tags") or [] if isinstance(t, str) and t.startswith("license:")), None)
    lic = ", ".join(lic) if isinstance(lic, list) else lic
    return {"ok": True, "status": 200, "url": "https://huggingface.co/" + ("" if kind == "models" else kind + "/") + d["id"],
            "likes": d.get("likes"), "downloads": d.get("downloads"), "license": lic or None,
            "description": d.get("pipeline_tag") and f"Hugging Face {kind[:-1]} ({d['pipeline_tag']})" or None,
            "gated": bool(d.get("gated")), "via": "huggingface api"}


_host_kind = {}


def plain(url):
    status, final, page = get(url)
    t = re.search(r"<title[^>]*>(.*?)</title>", page, re.S | re.I)
    return {"ok": status == 200, "status": status, "url": final if status == 200 else None,
            "description": re.sub(r"\s+", " ", html.unescape(t.group(1))).strip()[:160] if t else None, "via": "page"}


def info(url):
    """Facts about one repository URL. Raises Temporary when it cannot be determined right now."""
    key = pj.repo_key(url)
    if not key:
        return {"ok": False, "status": None, "error": "not a URL"}
    host, parts, _ = pj._split(url)
    n = len(key.split("?")[0].split("/")) - 1
    parts = [p[:-4] if p.endswith(".git") else p for p in parts[:n]]
    res = None
    if host == "github.com":
        res = github(parts) if parts else None
    elif host == "huggingface.co":
        res = huggingface(parts)
    elif host not in ("git.kernel.org",) and parts:
        kind = _host_kind.get(host)
        if kind in (None, "gitlab"):
            res = gitlab(host, parts)
        if res is None and kind in (None, "gitea"):
            res = gitea(host, parts)
        if kind is None:
            _host_kind[host] = "gitlab" if res and res["via"].startswith("gitlab") else "gitea" if res else "plain"
    if res is None:
        res = plain(url.strip())
    res["asked"] = key
    res["key"] = pj.repo_key(res["url"]) if res.get("ok") and res.get("url") else key
    res["fetched_at"] = now()
    return res


# ------------------------------------------------------------------ check (for researchers)
def line(url, r):
    if not r.get("ok"):
        return f"MISSING  {url}  (HTTP {r.get('status')}): this repository does not exist or is not public. Do not use this URL."
    bits = ["OK      ", r["url"]]
    if r.get("stars") is not None:
        bits.append(f"\u2605 {r['stars']:,}")
    if r.get("likes") is not None:
        bits.append(f"\u2665 {r['likes']:,}")
    if r.get("org"):
        bits.append("ORGANISATION (not a repository)")
    elif r["via"] != "page" and "no details" not in r["via"]:
        bits.append(r.get("license") or "LICENCE NOT DETECTED (look at the LICENSE/COPYING file yourself)")
    for flag in ("fork", "archived", "mirror", "gated"):
        if r.get(flag):
            bits.append(flag.upper())
    if r.get("description"):
        bits.append(json.dumps(r["description"][:110], ensure_ascii=False))
    if r["key"] != r["asked"]:
        bits.append(f"<- MOVED: use the URL shown here, not {url}")
    return "  ".join(bits)


def check(urls):
    bad = 0
    for i, u in enumerate(urls):
        if i:
            time.sleep(PAUSE)
        try:
            r = info(u)
        except Temporary as e:
            print(f"RETRY    {u}  could not be checked right now ({e}); try again in a minute")
            bad += 1
            continue
        bad += not r.get("ok")
        print(line(u, r), flush=True)
    return 1 if bad else 0


# ------------------------------------------------------------------ cache
def wanted():
    """Every repository URL named by the research files and the curation file: {key: url}."""
    urls = {}
    for f in sorted(glob.glob(os.path.join(pj.OUT_DIR, "*.json"))):
        try:
            d = json.load(open(f, encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for p in (d.get("projects") or []) if isinstance(d, dict) else []:
            if not isinstance(p, dict):
                continue
            comp = p.get("component") if isinstance(p.get("component"), dict) else {}
            for u in (p.get("repo"), comp.get("repo")):     # a talk's fork or sub-repository is linked too
                if pj.repo_key(u):
                    urls.setdefault(pj.repo_key(u), u.strip())
    for c in pj.load_curation()[0].get("projects") or []:
        if not isinstance(c, dict):
            continue
        for u in [c.get("repo"), c.get("stars_from")] + pj._strings(c.get("repos")):
            if pj.repo_key(u):
                urls.setdefault(pj.repo_key(u), u.strip())
    return urls


def save(stats):
    path = pj.stats_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    stats["updated_at"] = now()
    with open(path + ".tmp", "w", encoding="utf-8") as fh:
        json.dump(stats, fh, ensure_ascii=False, indent=1, sort_keys=True)
    os.replace(path + ".tmp", path)


GONE = (404, 410, 451)      # the only answers that mean "this repository is not there"


def merge(old, new):
    """What to store after a fresh look at a repository we may already know.  -> (record, remark or None)

    This runs unattended after every sync, so a poorer answer never replaces a better one: `fetched_at` stays the
    date of the facts, `checked_at` is the last look.
    """
    old = old or {}
    rich = lambda r: r.get("stars") is not None or r.get("likes") is not None
    seen = {**old, "checked_at": new["fetched_at"]}
    if old.get("ok") and not new.get("ok") and new.get("status") not in GONE:
        return seen, f"HTTP {new.get('status')} is not an answer; kept what we had"      # 403, a bot challenge, ...
    if old.get("ok") and new.get("ok") and rich(old) and not rich(new):
        return seen, f"no details this time ({new.get('via')}); kept what we had"        # page layout changed, API quota
    if not new.get("ok") and old:       # gone: say so, keep its facts (and since when, if we saw it alive)
        rec = {**seen, "ok": False, "status": new.get("status")}
        if old.get("ok"):
            rec["gone_since"] = new["fetched_at"]
        return rec, f"NOT REACHABLE any more (HTTP {new.get('status')})" if old.get("ok") else None
    return new, None


def refresh(argv):
    stats = pj.load_stats()
    repos = stats.setdefault("repos", {})
    urls = wanted()
    days = float(argv[argv.index("--days") + 1]) if "--days" in argv else 7
    limit = int(argv[argv.index("--max") + 1]) if "--max" in argv else None
    cutoff = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=days)).isoformat(timespec="seconds")
    age = lambda k: max((repos.get(k) or {}).get("fetched_at") or "", (repos.get(k) or {}).get("checked_at") or "")
    gone = lambda k: (repos.get(k) or {}).get("ok") is False        # looked at again every time: it may be back
    todo = sorted((k for k in urls if "--all" in argv or gone(k) or age(k) < cutoff), key=lambda k: (not gone(k), age(k)))
    if "--status" in argv:
        have = sum(1 for k in urls if k in repos)
        lost = [k for k in urls if gone(k)]
        print(f"{len(urls)} repositories \u00b7 {have} with facts \u00b7 {len(todo)} due for a refresh \u00b7 {len(lost)} not reachable")
        for k in lost:
            print("  not reachable:", urls[k])
        return 0
    todo = todo[:limit] if limit is not None else todo
    done = failed = 0
    for i, k in enumerate(todo):
        if i:
            time.sleep(PAUSE)
        try:
            r = info(urls[k])
        except Temporary as e:
            failed += 1
            print(f"  skipped {urls[k]}: {e}", flush=True)
            if failed >= 5 and not done:    # no network: stop quietly, keep the cache
                break
            continue
        r, remark = merge(repos.get(k), r)
        if remark:
            print(f"  {urls[k]}: {remark}", flush=True)
        repos[k] = r
        if r.get("ok") and r["key"] != k:   # the repo moved: file the facts under the new place too
            repos[r["key"]] = {**r, "asked": r["key"]}
        done += 1
        if done % 20 == 0:
            save(stats)
            print(f"  {done}/{len(todo)}", flush=True)
    for k in [k for k in repos if k not in urls and not any(repos[u].get("key") == k for u in urls if u in repos)]:
        del repos[k]                    # no proposal names it any more
    save(stats)
    print(f"project stats: {done} refreshed, {failed} skipped, {len(urls) - len(todo)} up to date \u00b7 {len(repos)} in {os.path.relpath(pj.stats_path(), ROOT)}")
    return 0


def main(argv):
    if argv[:1] == ["check"]:
        if len(argv) < 2:
            print(__doc__)
            return 2
        return check(argv[1:])
    if "-h" in argv or "--help" in argv:
        print(__doc__)
        return 0
    return refresh(argv)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
