#!/usr/bin/env python3
"""Find earlier FOSDEM talks of this track's speakers in FOSDEM's published schedules.

Downloads https://archive.fosdem.org/<year>/schedule/xml (cached in <data>/fosdem/), matches speaker
names (Pretalx name, researched real name, organizer aliases) and writes
enrichment/speaker_research/fosdem.json:  {speaker code: [talk, ...]}.

Names are matched exactly after normalisation (accents, case, punctuation, middle initials), never
by first name alone.  Namesakes are removed by hand in fosdem_overrides.json:
  {"reject": {"<SPEAKER CODE>": ["<year>/<event id>", ...]},   # same name, different person
   "names":  {"<SPEAKER CODE>": ["Other Spelling", ...]}}     # extra names to look for

  fosdem_history.py            update (downloads missing years only)
  fosdem_history.py --refresh  re-download every year
"""
import json, os, re, sqlite3, sys, unicodedata, urllib.request
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if ROOT not in sys.path:
    sys.path.insert(1, ROOT)
import settings  # noqa: E402  (settings.py: config.env, and where the data folder is)
TRACK = settings.TRACK
CACHE = settings.data('fosdem')       # FOSDEM's own schedule XML per year (a cache, can be re-downloaded)
OUT = os.path.join(settings.SPEAKER_RESEARCH, 'fosdem.json')
OVR = os.path.join(settings.SPEAKER_RESEARCH, 'fosdem_overrides.json')
YEARS = range(2005, 2027)


def norm(s):
    s = unicodedata.normalize('NFKD', s or '').encode('ascii', 'ignore').decode().lower()
    s = re.sub(r'\(.*?\)', ' ', s)
    return ' '.join(re.sub(r'[^a-z0-9]+', ' ', s).split())


def keys(name):
    """Normalised full name, plus the same without middle initials. Single words are never keys."""
    n = norm(name)
    out = set()
    if len(n.split()) >= 2:
        out.add(n)
        short = ' '.join(t for t in n.split() if len(t) > 1)
        if len(short.split()) >= 2:
            out.add(short)
    return out


def fetch(year, refresh=False):
    path = os.path.join(CACHE, f'{year}.xml')
    if os.path.exists(path) and not refresh:
        return path if os.path.getsize(path) > 0 else None
    os.makedirs(CACHE, exist_ok=True)
    data = b''
    for host in ('archive.fosdem.org', 'fosdem.org'):
        try:
            req = urllib.request.Request(f'https://{host}/{year}/schedule/xml', headers={'User-Agent': 'pretalx-sync (FOSDEM devroom organizers)'})
            data = urllib.request.urlopen(req, timeout=60).read()
            if b'<schedule' in data[:2000] and len(data) > 20000:
                break
        except Exception:
            data = b''
    open(path, 'wb').write(data if b'<schedule' in data[:2000] else b'')
    return path if data else None


def events(path, year):
    for e in ET.parse(path).getroot().iter('event'):
        persons = [p.text.strip() for p in e.iter('person') if p.text and p.text.strip()]
        links = [(l.get('href') or '', (l.text or '').strip()) for l in e.iter('link')]
        vids = [h for h, t in links if 'video.fosdem.org' in h and re.search(r'\.(mp4|webm)$', h)]
        video = next((h for h in vids if h.endswith('.mp4')), None) or next(iter(vids), None)
        g = lambda tag: (e.findtext(tag) or '').strip()
        url = g('url') or f"https://archive.fosdem.org/{year}/schedule/event/{g('slug')}/"
        url = re.sub(r'^https?://fosdem\.org/(\d{4})/', r'https://archive.fosdem.org/\1/', url) if year < 2026 else url
        yield {'year': year, 'id': f"{year}/{e.get('id')}", 'title': g('title'), 'track': (e.find('track').text or '').strip() if e.find('track') is not None else '',
               'type': g('type'), 'date': g('date')[:10] or None, 'duration': g('duration'), 'url': url, 'video': video,
               'subtitles': next((h for h, _ in links if h.endswith('.vtt')), None), 'persons': persons}


def speakers():
    db = sqlite3.connect(f'file:{settings.DB}?mode=ro', uri=True)
    rows = db.execute("""SELECT DISTINCT sp.code, sp.name FROM speakers sp JOIN submission_speakers ss ON ss.speaker = sp.code
                          JOIN submissions s ON s.code = ss.submission WHERE s.track = ?""", (TRACK,)).fetchall()
    enr = {}
    p = settings.data('speaker_enrichment.json')
    if os.path.exists(p):
        enr = json.load(open(p, encoding='utf-8')).get('speakers', {})
    orgs = {}
    p = settings.data('organizers.json')
    if os.path.exists(p):
        o = json.load(open(p, encoding='utf-8'))
        orgs = {norm(x['name']): [x['name']] + (x.get('aliases') or []) for x in o.get('people', {}).values()}
    out = {}
    for code, name in rows:
        r = enr.get(code, {})
        names = {name, r.get('real_name'), r.get('likely_name')} - {None, ''}
        for n in list(names):
            names.update(orgs.get(norm(n), []))
        out[code] = (name, names)
    return out


def main(argv):
    ovr = json.load(open(OVR, encoding='utf-8')) if os.path.exists(OVR) else {}
    reject = {c: set(v) for c, v in ovr.get('reject', {}).items()}
    spk = speakers()
    index = {}
    years = []
    for y in YEARS:
        path = fetch(y, refresh='--refresh' in argv)
        if not path:
            continue
        years.append(y)
        for ev in events(path, y):
            for person in ev['persons']:
                for k in keys(person):
                    index.setdefault(k, []).append((person, ev))
    res = {}
    for code, (name, names) in spk.items():
        names = names | set(ovr.get('names', {}).get(code, []))
        found = {}
        for n in names:
            for k in keys(n):
                for person, ev in index.get(k, []):
                    if ev['id'] not in reject.get(code, set()):
                        found[ev['id']] = {**ev, 'as': person, 'co_speakers': [p for p in ev['persons'] if p != person]}
        if found:
            res[code] = sorted(found.values(), key=lambda e: (-e['year'], e['title']))
            for e in res[code]:
                e.pop('persons', None)
    json.dump({'years': years, 'track': TRACK, 'speakers': res}, open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    n = sum(len(v) for v in res.values())
    print(f'FOSDEM {years[0]}–{years[-1]} ({len(years)} schedules): {len(res)} of {len(spk)} speakers have {n} earlier FOSDEM talks')
    if '-v' in argv:
        for code, evs in sorted(res.items(), key=lambda x: spk[x[0]][0].lower()):
            print(f'\n{spk[code][0]} [{code}]')
            for e in evs:
                print(f"  {e['id']:12} {e['track'][:28]:28} {e['title'][:70]}  {'VIDEO' if e['video'] else '-'}  as '{e['as']}'")
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
