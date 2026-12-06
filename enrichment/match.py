#!/usr/bin/env python3
"""Build <data>/speaker_enrichment.json for one track from two sources:

1. the co-organizer research doc (<data>/speaker_research/applicants.json, made by parse_docx.py; optional),
   matched to Pretalx speakers by talk title + name;
2. per-speaker web research (<data>/speaker_research/out/<SPEAKER CODE>.json, see speaker_research/BRIEF.md).

Web research is newer and carries evidence, so it wins; the doc's values are kept as a fallback and
shown next to it when the two disagree.

Second pass (speaker_research/BRIEF2.md): per proposal a vendor-pitch check (out_pitch/<PROPOSAL>.json),
per speaker their earlier FOSDEM talks (fosdem.json, built by fosdem_history.py from FOSDEM's own
schedules) and verified recordings elsewhere (out_videos/<SPEAKER>.json) -> a speaking record.
<data> is the data folder (settings.py).

Runs after every sync (ExecStartPost of pretalx-sync.service).
"""
import collections, difflib, glob, json, os, re, sqlite3, sys, unicodedata
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(1, os.path.dirname(HERE))
import settings  # noqa: E402  (settings.py: config.env, and where the data folder is)
TRACK = settings.TRACK
DB = settings.DB
RS = settings.SPEAKER_RESEARCH
APPLICANTS = os.path.join(RS, 'applicants.json')
WEB_DIR, PITCH_DIR, VIDEO_DIR = (os.path.join(RS, d) for d in ('out', 'out_pitch', 'out_videos'))
# person-level flags shown in the UI. 'vendor' moved to the proposals (vendor-pitch check, a property of
# the talk), 'experienced speaker' / 'no prior talks found' were replaced by the speaking record.
FLAGS = ['maintainer', 'founder', 'academic', 'identity uncertain']
CONF = {'supported': 2, 'probable': 1, 'unresolved': 0, None: 0}
# this devroom and its predecessors at earlier FOSDEMs: speakers there are "returning"
OWN_TRACKS = {'AI Plumbers': ['AI Plumbers', 'Low-level AI Engineering and Hacking']}
# a devroom's 5-minute welcome is not a talk
INTRO = re.compile(r'^\s*(welcome\b|introduction to the\b.*\b(devroom|dev room|developer room|room)\b|(opening|closing) (remarks|words|session)\b)', re.I)
TALK_KINDS = {'talk', 'keynote', 'lightning', 'workshop', 'demo', 'webinar', 'tutorial'}
VERDICTS = ('ok', 'risk', 'pitch')

def norm(s):
    s = unicodedata.normalize('NFKD', s or '').encode('ascii', 'ignore').decode().lower()
    return re.sub(r'[^a-z0-9]+', ' ', s).strip()
def sim(a, b): return difflib.SequenceMatcher(None, norm(a), norm(b)).ratio()
def name_sim(cands, spname):
    best = 0
    for c in filter(None, cands):
        a, b = norm(c), norm(spname)
        r = sim(a, b)
        ta, tb = set(a.split()), set(b.split())
        if ta and tb and (ta <= tb or tb <= ta): r = max(r, .9)
        if len(ta & tb) and any(len(t) > 3 for t in ta & tb): r = max(r, .75)
        best = max(best, r)
    return best

db = sqlite3.connect(f'file:{DB}?mode=ro', uri=True); db.row_factory = sqlite3.Row
subs = [dict(r) for r in db.execute("SELECT code, title FROM submissions WHERE track=?", (TRACK,))]
spk = {r['code']: dict(r) for r in db.execute("""SELECT DISTINCT sp.code, sp.name FROM speakers sp
    JOIN submission_speakers ss ON ss.speaker=sp.code JOIN submissions s ON s.code=ss.submission WHERE s.track=?""", (TRACK,))}
sub_spk = {}
for r in db.execute("SELECT ss.submission, ss.speaker FROM submission_speakers ss JOIN submissions s ON s.code=ss.submission WHERE s.track=?", (TRACK,)):
    sub_spk.setdefault(r[0], []).append(r[1])

doc = (json.load(open(APPLICANTS, encoding='utf-8')) if os.path.exists(APPLICANTS)
       else {'source': None, 'research_date': None, 'people': []})      # no co-organizer doc: web research only
out, unmatched, by_sub = {}, [], {}
for p in doc['people']:
    names = [p['name'], p['likely_name'], p['sheet_name']]
    # 1) via talk title
    tsubs = [s for s in subs for t in p['talk_titles'] if sim(t, s['title']) > .82]
    cands = {c for s in tsubs for c in sub_spk.get(s['code'], []) if c in spk}
    scored = sorted(((name_sim(names, spk[c]['name']), c) for c in cands), reverse=True)
    how = 'title+name'
    if not scored or scored[0][0] < .6:
        # 2) name only, across the whole track
        scored = sorted(((name_sim(names, s['name']), c) for c, s in spk.items()), reverse=True)
        how = 'name'
        if not scored or scored[0][0] < .88:
            if tsubs:  # talk is in the track, but this person has no visible Pretalx profile
                for sub in tsubs:
                    by_sub.setdefault(sub['code'], []).append({**p, 'match': 'title-only'})
            else:
                unmatched.append({'name': p['name'], 'talk_titles': p['talk_titles'],
                                  'best_guess': spk[scored[0][1]]['name'] if scored else None})
            continue
    code = scored[0][1]
    if code in out:
        print('WARN duplicate match', p['name'], '->', spk[code]['name'], file=sys.stderr)
    out[code] = {**p, 'match': how, 'match_score': round(scored[0][0], 2), 'pretalx_name': spk[code]['name'],
                 'talk_matches': [s['code'] for s in tsubs]}

# ---- 2) web research, keyed by Pretalx speaker code ----
def url_key(u):
    u = re.sub(r'^https?://([a-z]{2,3}\.)?(www\.)?', '', (u or '').strip().lower())
    return u.split('?')[0].rstrip('/')

def clean_url(u):
    return u if isinstance(u, str) and re.match(r'https?://', u.strip()) else None

def vid_key(u):
    """url_key that keeps the video id of YouTube links (watch?v=ID drops the query otherwise)."""
    m = re.search(r'(?:youtube\.com/(?:watch\?(?:.*&)?v=|embed/|live/|shorts/)|youtu\.be/)([\w-]{11})', u or '')
    return 'yt:' + m.group(1) if m else url_key(u)

def load_dir(path):
    res, bad = {}, []
    for f in sorted(glob.glob(os.path.join(path, '*.json'))):
        try:
            w = json.load(open(f, encoding='utf-8'))
            assert isinstance(w, dict)
        except Exception as e:  # a half-written file must not break the post-sync step
            bad.append(f'{os.path.relpath(f, RS)}: {e}')
            continue
        res[os.path.basename(f)[:-5]] = w  # the file name is the code
    return res, bad

def load_web():
    return load_dir(WEB_DIR)

def merge(code, d, w):
    """d: doc entry or None, w: web research or None -> one display record."""
    d, w = d or {}, w or {}
    r = {'sources': [s for s, x in (('web', w), ('doc', d)) if x]}
    for f in ('company', 'linkedin'):
        cand = {}
        for src, x in (('web', w), ('doc', d)):
            v = x.get(f) or None
            if f == 'linkedin':
                v = clean_url(v)
            if v:
                cand[src] = {'value': v.strip(), 'confidence': x.get(f + '_confidence') or 'probable', 'source': src}
        # newer, evidence-backed web research wins unless the doc is more confident
        order = sorted(cand.values(), key=lambda c: (-CONF[c['confidence']], c['source'] != 'web'))
        win = order[0] if order else None
        r[f] = win['value'] if win else None
        r[f + '_confidence'] = win['confidence'] if win else ('unresolved' if r['sources'] else None)
        r[f + '_source'] = win['source'] if win else None
        key = url_key if f == 'linkedin' else company_key
        alt = [c for c in order[1:] if key(c['value']) != key(win['value'])]
        if alt:  # the two sources disagree: keep the other answer visible
            r['alt_' + f] = alt[0]
    src = d if r['company_source'] == 'doc' else w
    r['company_detail'] = src.get('company_detail') or None
    for k in ('role', 'summary', 'open_source', 'researched_at'):
        r[k] = w.get(k) or None
    r['real_name'] = w.get('real_name') or d.get('likely_name') or None
    r['github'], r['website'] = clean_url(w.get('github')), clean_url(w.get('website'))
    r['other_profiles'] = [{'label': p.get('label') or 'Profile', 'url': clean_url(p.get('url'))}
                           for p in (w.get('other_profiles') or []) if isinstance(p, dict) and clean_url(p.get('url'))][:6]
    r['talks'] = [{k: t.get(k) for k in ('title', 'event', 'url')} for t in (w.get('talks') or [])
                  if isinstance(t, dict) and t.get('title')][:6]
    for t in r['talks']:
        t['url'] = clean_url(t['url'])
    r['flags'] = [f for f in FLAGS if f in (w.get('flags') or [])]
    r['note'] = w.get('note') or None
    r['doc_note'] = d.get('note') or None
    seen, ev = set(), []
    for src, x in (('web', w), ('doc', d)):
        for e in x.get('evidence') or []:
            u = clean_url(e.get('url')) if isinstance(e, dict) else None
            if u and url_key(u) not in seen:
                seen.add(url_key(u))
                ev.append({'label': e.get('label') or 'Source', 'url': u, 'from': src})
    r['evidence'] = ev[:10]
    r['sheet_rows'] = d.get('sheet_rows') or []
    for k in ('name', 'likely_name', 'match', 'match_score', 'pretalx_name', 'talk_titles', 'talk_matches'):
        if k in d:
            r[k] = d[k]
    return r

# ---- company names: one spelling per company so grouping works ----
SUFFIX = r'\b(inc|incorporated|ltd|limited|llc|gmbh|ag|sa|sas|sarl|srl|spa|bv|nv|oy|ab|as|plc|corp|corporation|co|pvt|private|company)\b'
def company_key(c):
    if not c:
        return None
    k = unicodedata.normalize('NFKD', c).encode('ascii', 'ignore').decode().lower()
    k = re.sub(r'\(.*?\)', ' ', k)
    k = re.sub(r'[^a-z0-9]+', ' ', k)
    k = re.sub(SUFFIX, ' ', k)
    k = re.sub(r'\s+', '', k) or None
    return ALIASES.get(k, k)

# same organisation, different spelling (keys as produced above)
ALIASES = {'amazonwebservices': 'aws', 'amazonwebservicesaws': 'aws', 'boschdigitalrobertbosch': 'bosch',
           'robertbosch': 'bosch', 'boschdigital': 'bosch', 'nekkoai': 'ainekko', 'nekko': 'ainekko',
           'technicaluniversityofmunich': 'tum', 'tumunich': 'tum', 'technischeuniversitatmunchen': 'tum',
           'independentfreelance': 'independent', 'freelance': 'independent', 'freelancer': 'independent', 'selfemployed': 'independent'}

def canonical_companies(records):
    seen = collections.defaultdict(collections.Counter)
    for r in records:
        for c in (r.get('company'), (r.get('alt_company') or {}).get('value')):
            if c:
                seen[company_key(c)][c.strip()] += 1
    pick = {k: sorted(c.items(), key=lambda x: (-x[1], len(x[0])))[0][0] for k, c in seen.items()}
    for r in records:
        if r.get('company'):
            r['company'] = pick[company_key(r['company'])]
        if r.get('alt_company'):
            r['alt_company']['value'] = pick.get(company_key(r['alt_company']['value']), r['alt_company']['value'])

# ---- ties to the devroom's own organizers (conflict-of-interest awareness) ----
# Employment at an organizer's company is detected from organizers.json; mentions of the organizers'
# smaller organisations in the research text are listed per track in <data>/organizers/tie_terms.json,
# {"<track>": {"<organisation>": "<regex, matched against the lowercased text>"}} (big employers would be noise).
def load_tie_terms():
    path = settings.data('organizers', 'tie_terms.json')
    if not os.path.exists(path):
        return {}
    return {k: v for k, v in json.load(open(path, encoding='utf-8')).items() if not k.startswith('_')}
TIE_TERMS = load_tie_terms()

def load_organizers():
    path = settings.data('organizers.json')
    if not os.path.exists(path):
        return []
    o = json.load(open(path, encoding='utf-8'))
    ids = [i for r in o.get('devrooms', []) if r.get('track') == TRACK for i in r.get('people', [])]
    return [o['people'][i] for i in ids if i in o.get('people', {})]

def org_parts(aff):
    aff = re.sub(r'\(.*?\)', ' ', aff or '')
    return [x.strip() for x in re.split(r'[;/]', aff) if x.strip()]

def ties(code, r, orgs, pretalx_name):
    names = {norm(n) for n in [pretalx_name, r.get('real_name'), r.get('name'), r.get('likely_name')] if n}
    me = next((o['name'] for o in orgs if names & {norm(x) for x in [o['name']] + (o.get('aliases') or [])}), None)
    ck = company_key(r.get('company'))
    colleagues = [o['name'] for o in orgs if o['name'] != me and ck and ck in {company_key(x) for x in org_parts(o.get('affiliation'))}]
    text = ' '.join(str(r.get(k) or '') for k in ('company', 'company_detail', 'role', 'summary', 'open_source', 'note')).lower()
    covered = {company_key(r.get('company'))}
    mentions = [t for t, rx in TIE_TERMS.get(TRACK, {}).items() if re.search(rx, text) and company_key(t) not in covered]
    if me:
        mentions = []
    return {'organizer': me, 'colleagues': colleagues, 'mentions': mentions} if (me or colleagues or mentions) else None

# ---- speaking record: FOSDEM talks (official schedules) + verified recordings elsewhere ----
def norm_title(t):
    return norm(t)[:60]

def speaking(fos, v, r):
    """fos: fosdem.json entries, v: out_videos record or None, r: merged research record or None."""
    v = v if isinstance(v, dict) else {}
    reject = {str(x).strip() for x in v.get('fosdem_reject') or []}
    own = OWN_TRACKS.get(TRACK, [TRACK])
    fd = [{'year': t['year'], 'id': t['id'], 'title': t['title'], 'track': t['track'], 'url': t['url'],
           'video': t.get('video'), 'co_speakers': t.get('co_speakers') or [],
           'intro': bool(INTRO.match(t['title'] or '')), 'own': t['track'] in own}
          for t in fos if t['id'] not in reject]
    fd.sort(key=lambda t: (-t['year'], t['title']))
    talks = [t for t in fd if not t['intro']]
    seen, vids = set(), []
    for x in v.get('videos') or []:
        u = clean_url(x.get('url')) if isinstance(x, dict) else None
        if not u or vid_key(u) in seen or x.get('verified') in (False, None, 'no', 'unverified'):
            continue
        if re.match(r'https?://([a-z0-9-]+\.)*fosdem\.org/', u):  # FOSDEM comes from its own schedules (fd)
            continue
        seen.add(vid_key(u))
        vids.append({'title': x.get('title'), 'event': x.get('event'), 'year': x.get('year'), 'url': u,
                     'kind': str(x.get('kind') or 'talk').lower(), 'solo': x.get('solo'), 'channel': x.get('channel'),
                     'language': x.get('language')})
    vids = vids[:6]
    # talks without a recording: this pass + the first research pass, minus anything already listed
    known_t = {norm_title(t['title']) for t in fd} | {norm_title(x['title']) for x in vids}
    known_u = {vid_key(t['url']) for t in fd} | seen
    without = []
    for t in list(v.get('talks_without_video') or []) + list((r or {}).get('talks') or []):
        if not isinstance(t, dict) or not t.get('title'):
            continue
        u = clean_url(t.get('url'))
        if norm_title(t['title']) in known_t or (u and (vid_key(u) in known_u or 'fosdem.org' in u)):
            continue
        known_t.add(norm_title(t['title']))
        if u:
            known_u.add(vid_key(u))
        without.append({'title': t['title'], 'event': t.get('event'), 'year': t.get('year'), 'url': u})
    without = without[:6]
    # the one recording to watch first: the researcher's pick, else the newest solo talk / FOSDEM video
    pool = [{'url': x['url'], 'title': x['title'], 'event': x['event'], 'year': x['year']} for x in vids] + \
           [{'url': t['video'], 'title': t['title'], 'event': 'FOSDEM', 'year': t['year'], 'page': t['url']} for t in talks if t['video']]
    wf, pick = None, v.get('watch_first') if isinstance(v.get('watch_first'), dict) else {}
    if clean_url(pick.get('url')):
        k = vid_key(pick['url'])
        hit = next((p for p in pool if vid_key(p['url']) == k or vid_key(p.get('page')) == k), None)
        wf = {**(hit or {'url': clean_url(pick['url']), 'title': None, 'event': None, 'year': None}), 'why': pick.get('why')}
    if not wf:
        best = sorted([x for x in vids if x['kind'] in TALK_KINDS], key=lambda x: (x.get('solo') is not True, -(x.get('year') or 0)))
        fv = [p for p in pool if p['event'] == 'FOSDEM']
        cand = (best and {'url': best[0]['url'], 'title': best[0]['title'], 'event': best[0]['event'], 'year': best[0]['year']}) or (fv and fv[0])
        wf = {**cand, 'why': None} if cand else None
    tier = ('fosdem' if talks else 'video' if any(x['kind'] in TALK_KINDS for x in vids)
            else 'talks' if vids or without else 'none')
    return {'tier': tier, 'checked': bool(v), 'fosdem': fd, 'fosdem_years': sorted({t['year'] for t in talks}, reverse=True),
            'own_years': sorted({t['year'] for t in talks if t['own']}, reverse=True),
            'videos': vids, 'watch_first': wf, 'without_video': without,
            'note': v.get('note') or None, 'checked_at': v.get('checked_at') or None}

def pitch_record(p):
    verdict = str(p.get('verdict') or '').strip().lower()
    if verdict not in VERDICTS:
        return None
    prod = p.get('product') if isinstance(p.get('product'), dict) else None
    if prod:
        prod = {k: prod.get(k) for k in ('name', 'vendor', 'status')} | {'url': clean_url(prod.get('url'))}
    ev = [{'label': e.get('label') or 'Source', 'url': clean_url(e.get('url'))} for e in p.get('evidence') or []
          if isinstance(e, dict) and clean_url(e.get('url'))][:8]
    return {'verdict': verdict, 'subject': p.get('subject') or None, 'product': prod,
            'speaker_sells_it': p.get('speaker_sells_it'), 'reason': p.get('reason') or None,
            'question': p.get('question_for_speaker') or None, 'evidence': ev, 'checked_at': p.get('checked_at') or None}

web, bad_files = load_web()
merged = {c: merge(c, out.get(c), web.get(c)) for c in spk if c in out or c in web}
for sub_code, lst in by_sub.items():  # doc people whose Pretalx profile is hidden
    by_sub[sub_code] = [{**merge(None, p, None), 'name': p['name']} for p in lst]
canonical_companies(list(merged.values()) + [p for l in by_sub.values() for p in l])
orgs = load_organizers()
for c, r in merged.items():
    r['ties'] = ties(c, r, orgs, spk[c]['name'])

sys.path.insert(0, HERE)
try:  # refresh the FOSDEM matches (cached schedules, < 1 s); keep the last file if anything goes wrong
    import fosdem_history
    fosdem_history.main([])
except Exception as e:
    print('  fosdem_history failed, using the previous fosdem.json:', e)
fos_path = os.path.join(RS, 'fosdem.json')
fos_doc = json.load(open(fos_path, encoding='utf-8')) if os.path.exists(fos_path) else {}
fos_doc = fos_doc if fos_doc.get('track') == TRACK else {}
fos = fos_doc.get('speakers', {})
videos, bad_v = load_dir(VIDEO_DIR)
for c, r in merged.items():
    r['speaking'] = speaking(fos.get(c, []), videos.get(c), r)
pitches, bad_p = load_dir(PITCH_DIR)
sub_codes = {s['code'] for s in subs}
pitch = {c: pr for c, p in pitches.items() if c in sub_codes and (pr := pitch_record(p))}
bad_files += bad_v + bad_p

res = {'source': doc['source'], 'research_date': doc.get('research_date'), 'track': TRACK,
       'web_research': {'count': sum(1 for c in spk if c in web),
                        'dates': sorted({web[c].get('researched_at') for c in spk if c in web and web[c].get('researched_at')}),
                        'brief': 'enrichment/speaker_research/BRIEF.md'},
       'second_pass': {'brief': 'enrichment/speaker_research/BRIEF2.md',
                       'pitch_checked': len(pitch), 'videos_checked': sum(1 for c in merged if c in videos),
                       'fosdem_years': [min(fos_doc['years']), max(fos_doc['years'])] if fos_doc.get('years') else None,
                       'dates': sorted({x.get('checked_at') for x in list(pitch.values()) + [videos[c] for c in merged if c in videos]
                                        if isinstance(x, dict) and x.get('checked_at')})},
       'pitch': pitch,
       'speakers': merged, 'by_submission': by_sub, 'unmatched_doc_entries': unmatched,
       'hidden_speaker_submissions': sorted(c for c, l in sub_spk.items() if any(x not in spk for x in l)),
       'speakers_not_in_doc': sorted(spk[c]['name'] for c in spk if c not in out),
       'not_researched': sorted(spk[c]['name'] for c in spk if c not in merged),
       'web_research_for_other_speakers': sorted(c for c in web if c not in spk)}
tmp = settings.data('speaker_enrichment.json.tmp')
json.dump(res, open(tmp, 'w'), ensure_ascii=False, indent=1)
os.replace(tmp, tmp[:-4])
print(f"doc: matched {len(out)}/{len(doc['people'])} entries · web research: {res['web_research']['count']}/{len(spk)} speakers "
      f"· not researched at all: {len(res['not_researched'])}")
tiers = collections.Counter(r['speaking']['tier'] for r in merged.values())
verd = collections.Counter(p['verdict'] for p in pitch.values())
print(f"speaking: FOSDEM {tiers['fosdem']} · video elsewhere {tiers['video']} · talks without video {tiers['talks']} · none {tiers['none']}"
      f" (recordings checked for {res['second_pass']['videos_checked']}) · pitch check {len(pitch)}/{len(subs)}: "
      + ', '.join(f'{k} {verd[k]}' for k in VERDICTS))
for b in bad_files: print('  UNREADABLE research file', b)
if res['web_research_for_other_speakers']: print('  web research for speakers no longer in the track:', res['web_research_for_other_speakers'])
for u in unmatched: print('  UNMATCHED', u)
for c, l in by_sub.items(): print('  ATTACHED TO SUBMISSION', c, [x['name'] for x in l])
print('  hidden-speaker submissions:', res['hidden_speaker_submissions'])
for c, e in out.items():
    if e['match'] != 'title+name' or e['match_score'] < .9: print('  CHECK', e['name'], '->', e['pretalx_name'], e['match'], e['match_score'])
