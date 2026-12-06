#!/usr/bin/env python3
"""Fetch each track's CfP page (linked from the Pretalx track description) as plain text."""
import html, json, os, re, sys, urllib.request
from concurrent.futures import ThreadPoolExecutor
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(1, os.path.dirname(HERE))
import settings  # noqa: E402  (settings.py: config.env, and where the data folder is)
OUT = settings.data('cfp')
os.makedirs(OUT, exist_ok=True)
tracks = json.load(open(settings.data('raw', 'tracks.json')))
def text_of(raw):
    raw = re.sub(r'(?is)<(script|style|nav|footer|svg)[^>]*>.*?</\1>', ' ', raw)
    raw = re.sub(r'(?i)<a [^>]*href="(mailto:)?([^"]+)"[^>]*>(.*?)</a>', lambda m: f"{m.group(3)} [{m.group(2)}]" if m.group(2) not in m.group(3) else m.group(3), raw)
    raw = re.sub(r'(?i)<(br|/p|/div|/li|/h\d|/tr)[^>]*>', '\n', raw); raw = re.sub(r'(?i)<li[^>]*>', '\n* ', raw)
    t = html.unescape(re.sub(r'<[^>]+>', ' ', raw)); t = re.sub(r'[ \t\xa0]+', ' ', t)
    return re.sub(r'\n\s*\n+', '\n', t).strip()
def fetch(t):
    name = t['name']['en']; desc = (t.get('description') or {}).get('en') or ''
    urls = re.findall(r'https?://[^\s)>\]]+', desc)
    rec = {'track_id': t['id'], 'track': name, 'description': desc, 'url': urls[0].rstrip('.,') if urls else None, 'status': None, 'chars': 0}
    if rec['url']:
        try:
            req = urllib.request.Request(rec['url'], headers={'User-Agent': 'Mozilla/5.0 (pretalx-sync organizer index)'})
            with urllib.request.urlopen(req, timeout=40) as r:
                body = r.read().decode(r.headers.get_content_charset() or 'utf-8', 'replace')
            txt = text_of(body) if '<' in body[:2000] else body
            open(os.path.join(OUT, f"{t['id']}.txt"), 'w').write(f"TRACK: {name}\nURL: {rec['url']}\n\n{txt}")
            rec['status'], rec['chars'] = 'ok', len(txt)
        except Exception as e:
            rec['status'] = f'error: {e}'
    else:
        rec['status'] = 'no link'
    return rec
with ThreadPoolExecutor(8) as ex: recs = list(ex.map(fetch, tracks))
json.dump(recs, open(os.path.join(OUT, 'index.json'), 'w'), indent=1, ensure_ascii=False)
for r in recs:
    if r['status'] != 'ok' or r['chars'] < 1500: print(r['track_id'], r['track'], r['status'], r['chars'], r['url'])
print(sum(r['status'] == 'ok' for r in recs), 'fetched of', len(recs))
