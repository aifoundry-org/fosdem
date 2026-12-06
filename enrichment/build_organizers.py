#!/usr/bin/env python3
"""Merge per-chunk organizer research (<data>/organizers/research/*.json) into <data>/organizers.json."""
import glob, json, os, re, sys, unicodedata, datetime
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
sys.path.insert(1, ROOT)
import settings  # noqa: E402  (settings.py: config.env, and where the data folder is)
LINKS = ['linkedin', 'twitter', 'mastodon', 'bluesky', 'github', 'gitlab', 'website', 'blog', 'youtube', 'wikipedia']
RANK = {'high': 3, 'medium': 2, 'low': 1, None: 0}
def norm(s): return re.sub(r'[^a-z ]', '', unicodedata.normalize('NFKD', s or '').encode('ascii', 'ignore').decode().lower()).strip()
def nkey(n): w = norm(n).split(); return f"{w[0]} {w[-1]}" if len(w) > 1 else (w[0] if w else '')
def clean_url(u):
    if not u or not isinstance(u, str): return None
    u = u.strip()
    if u.lower() in ('null', 'none', 'n/a', ''): return None
    if u.startswith('@') and '@' in u[1:]:  # @user@instance mastodon handle
        user, inst = u[1:].split('@', 1); return f"https://{inst}/@{user}"
    if not re.match(r'https?://', u): u = 'https://' + u.lstrip('/')
    return u
devrooms, people, by_email, by_name = [], {}, {}, {}
files = sorted(glob.glob(settings.data('organizers', 'research', '*.json')))
for f in files:
    try: data = json.load(open(f))
    except Exception as e: print('SKIP', f, e); continue
    for d in data.get('devrooms', []):
        ids = []
        for p in d.get('people', []) or []:
            name = (p.get('name') or '').strip()
            if not name: continue
            em = (p.get('email') or '').strip().lower() or None
            pid = (em and by_email.get(em)) or by_name.get(nkey(name))
            if not pid:
                pid = re.sub(r'[^a-z0-9]+', '-', norm(name)).strip('-') or f"p{len(people)}"
                while pid in people: pid += '-x'
                people[pid] = {'id': pid, 'name': name, 'aliases': [], 'emails': [], 'devrooms': [], 'roles': {}, 'links': {},
                               'link_confidence': {}, 'other_links': [], 'projects': [], 'talks': [], 'tags': [], 'sources': []}
            P = people[pid]
            if em: by_email[em] = pid
            by_name[nkey(name)] = pid
            if len(name) > len(P['name']) and nkey(name) == nkey(P['name']): P['name'] = name
            if em and em not in P['emails']: P['emails'].append(em)
            if d['track'] not in P['devrooms']: P['devrooms'].append(d['track'])
            P['roles'][d['track']] = p.get('role') or 'organizer'
            for k in ('affiliation', 'title', 'location', 'bio', 'fosdem_history', 'networking_notes', 'confidence'):
                v = p.get(k)
                if v and (not P.get(k) or (k in ('bio', 'networking_notes', 'fosdem_history') and len(v) > len(P[k]))): P[k] = v
            lc = p.get('link_confidence') or {}
            for k in LINKS:
                u = clean_url((p.get('links') or {}).get(k))
                if not u: continue
                c = lc.get(k) or 'medium'
                if k not in P['links'] or RANK.get(c, 0) > RANK.get(P['link_confidence'].get(k), 0):
                    P['links'][k] = u; P['link_confidence'][k] = c
            for k in ('aliases', 'projects', 'tags', 'sources'):
                for v in p.get(k) or []:
                    if v and v not in P[k]: P[k].append(v)
            for o in p.get('other_links') or []:
                u = clean_url(o.get('url'))
                if u and u not in [x['url'] for x in P['other_links']]: P['other_links'].append({'label': o.get('label') or 'Link', 'url': u})
            for t in p.get('talks') or []:
                if t.get('title') and t['title'] not in [x['title'] for x in P['talks']]: P['talks'].append(t)
            if pid not in ids: ids.append(pid)
        devrooms.append({k: d.get(k) for k in ('track_id', 'track', 'cfp_url', 'contact_emails', 'website', 'organizer_discovery', 'notes')} | {'people': ids, 'source_file': os.path.basename(f)})
# add devrooms with no research yet (from the CfP index) so they show as gaps
known = {d['track'] for d in devrooms}
for t in json.load(open(settings.data('cfp', 'index.json'))):
    if t['track'] not in known and t['track'] not in ('Main Track', 'BOF', 'Junior'):
        known.add(t['track']); devrooms.append({'track_id': t['track_id'], 'track': t['track'], 'cfp_url': t['url'], 'contact_emails': [], 'people': [], 'pending': True})
out = {'generated_at': datetime.datetime.now(datetime.timezone.utc).isoformat(timespec='seconds'), 'files': [os.path.basename(f) for f in files],
       'devrooms': sorted(devrooms, key=lambda d: d['track'].lower()), 'people': people}
json.dump(out, open(settings.data('organizers.json'), 'w'), indent=1, ensure_ascii=False)
print(f"{len(devrooms)} devrooms, {len(people)} people, {sum(len(p['devrooms']) > 1 for p in people.values())} multi-devroom, from {len(files)} files")
