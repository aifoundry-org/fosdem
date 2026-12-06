#!/usr/bin/env python3
"""Second research pass (see speaker_research/BRIEF2.md): per proposal a vendor-pitch check, per
speaker their talk recordings.  Writes speaker_research/tasks/review-NN.json; each batch holds
~1/N of the proposals plus the speakers whose first proposal is in it.

  review_tasks.py [--batches N]   tasks for proposals/speakers without results yet
  review_tasks.py --all           ... for everything
  review_tasks.py --status
"""
import json, os, re, sqlite3, sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(1, ROOT)
import settings  # noqa: E402  (settings.py: config.env, and where the data folder is)
TRACK = settings.TRACK
RS = settings.SPEAKER_RESEARCH
OUT_P, OUT_V, TASKS = (os.path.join(RS, d) for d in ('out_pitch', 'out_videos', 'tasks'))
URL_RE = re.compile(r'https?://[^\s,;)>\]]+')


def done(d):
    return {f[:-5] for f in os.listdir(d) if f.endswith('.json')} if os.path.isdir(d) else set()


def main(argv):
    db = sqlite3.connect(f'file:{settings.DB}?mode=ro', uri=True)
    db.row_factory = sqlite3.Row
    subs = [dict(r) for r in db.execute('SELECT * FROM submissions WHERE track=? ORDER BY code', (TRACK,))]
    links = {}
    for s, sp in db.execute('SELECT ss.submission, ss.speaker FROM submission_speakers ss JOIN submissions s ON s.code=ss.submission WHERE s.track=?', (TRACK,)):
        links.setdefault(s, []).append(sp)
    names = dict(db.execute('SELECT code, name FROM speakers'))
    review = {}
    for code, q, a in db.execute('SELECT target_code, question, answer FROM answers'):
        if q.startswith('Extra review material'):
            review.setdefault(code, []).extend(URL_RE.findall(a or ''))
    enr = json.load(open(settings.data('speaker_enrichment.json'), encoding='utf-8'))['speakers']
    fos = json.load(open(os.path.join(RS, 'fosdem.json'), encoding='utf-8'))['speakers']
    first = {}
    for s in subs:
        for sp in links.get(s['code'], []):
            first.setdefault(sp, s['code'])
    dp, dv = done(OUT_P), done(OUT_V)
    every = '--all' in argv
    todo_p = [s for s in subs if every or s['code'] not in dp]
    todo_v = [c for c in first if every or c not in dv]
    print(f'{TRACK}: pitch checks {len(subs) - len(todo_p)}/{len(subs)} done · recordings {len(first) - len(todo_v)}/{len(first)} done')
    if '--status' in argv:
        return 0
    n = int(argv[argv.index('--batches') + 1]) if '--batches' in argv else 12
    n = max(1, min(n, max(len(todo_p), 1)))
    batch_of = {s['code']: i % n for i, s in enumerate(subs)}
    batches = [{'proposals': [], 'speakers': []} for _ in range(n)]
    prof = lambda c: {k: enr.get(c, {}).get(k) for k in ('company', 'role', 'summary', 'open_source', 'note')}
    for s in todo_p:
        batches[batch_of[s['code']]]['proposals'].append({
            'code': s['code'], 'title': s['title'], 'abstract': s['abstract'], 'description': s['description'],
            'notes_to_organizers': s['notes'], 'review_links': review.get(s['code'], []),
            'speakers': [{'code': c, 'name': names.get(c), **prof(c)} for c in links.get(s['code'], [])]})
    for c in todo_v:
        r = enr.get(c, {})
        batches[batch_of[first[c]]]['speakers'].append({
            'code': c, 'name': names.get(c), 'real_name': r.get('real_name'), 'company': r.get('company'), 'role': r.get('role'),
            'summary': r.get('summary'), 'github': r.get('github'), 'website': r.get('website'),
            'proposal_titles': [x['title'] for x in subs if c in links.get(x['code'], [])],
            'known_talks_from_first_pass': r.get('talks') or [],
            'fosdem_talks_already_found': [{k: t.get(k) for k in ('id', 'year', 'title', 'track', 'url', 'video', 'co_speakers')} for t in fos.get(c, [])]})
    os.makedirs(TASKS, exist_ok=True)
    for d in (OUT_P, OUT_V):
        os.makedirs(d, exist_ok=True)
    for f in os.listdir(TASKS):
        if f.startswith('review-'):
            os.remove(os.path.join(TASKS, f))
    for i, b in enumerate(batches):
        if b['proposals'] or b['speakers']:
            json.dump(b, open(os.path.join(TASKS, f'review-{i:02d}.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
            print(f"review-{i:02d}: {len(b['proposals'])} proposals, {len(b['speakers'])} speakers")
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
