/* Picks tab: the proposals each organizer wants in the final schedule, compared.
   Data: D.picks from /api/data (web/picks.py reads <data>/picks/*.json, written by enrichment/picks_intake.py).
   Also: the Picks line of a proposal, the pick badge on lists and schedule cards, "Start from X's plan".
   Loaded after app.js, schedule.js and projects.js. */

const PK = { m: null, open: {}, focus: null, seats: null };
S.pk = LS.get('pkview', { k: null, noOwn: false, noCol: false, f: null });
const PK_FOLD = 8;               // rows of a long band before "show all"
const PK_BANDS = {
  consensus: [() => 'Consensus', (m) => `picked by at least ${m.K} of ${m.N}`],
  discuss: [() => 'To discuss', (m) => (m.N > 1 && m.K > 2 ? (m.K - 1 > 2 ? `picked by 2 to ${m.K - 1}` : 'picked by 2') : 'picked by more than one')],
  one: [(m) => (m.N > 1 ? 'One vote' : `On ${pkPoss(pkFirst(m.L[0].organizer.name))} list`), (m) => (m.N > 1 ? 'on a single list' : 'best reviewed first')],
  none: [(m) => (m.N > 1 ? 'Well reviewed, picked by nobody' : 'Well reviewed, not on the list'), (m) => `in the top ${m.V.asked} by review score, or named on a list without being picked`],
};

/* ---------- data ---------- */
function pkView() { return D?.picks || { lists: [], waiting: [], organizers: 0, asked: 30, warnings: [] }; }
const pkSub = (code) => subMap().get(code);
function pkK(N) { const k = S.pk.k; return Number.isInteger(k) && k >= 2 && k <= N ? k : Math.max(2, Math.floor(N / 2) + 1); }
function pkM() {                 // the lists turned into one table: who picked what
  const key = `${S.pk.k}|${S.pk.noOwn}|${S.pk.noCol}`;
  if (PK.m && PK.m.src === D.picks && PK.m.subs === D.submissions && PK.m.key === key) return PK.m;
  const V = pkView(), L = V.lists, N = L.length, by = new Map();
  const row = (code) => by.get(code) || by.set(code, { code, picks: [], off: [], alt: [], named: {}, cell: {} }).get(code);
  for (const l of L) {
    for (const x of l.items) {
      if (!x.counted || !pkSub(x.code)) continue;
      const r = row(x.code); r.cell[l.id] = x;
      ((x.own && S.pk.noOwn) || (pkCol(x) && S.pk.noCol) ? r.off : r.picks).push(l);        // a vote for one's own talk, or a colleague's, can be left out
    }
    for (const a of l.alternates) if (pkSub(a.code) && !a.picked) { const r = row(a.code); r.alt.push(l); r.named[l.id] = a; }       // a reserve that is on the list anyway is a pick
  }
  const perSpeaker = new Map();   // speaker -> picked talks, to flag a speaker who would be on stage twice
  for (const r of by.values()) { r.n = r.picks.length; if (r.n) for (const c of pkSub(r.code).speakers) perSpeaker.set(c, (perSpeaker.get(c) || 0) + 1); }
  const scored = D.submissions.filter((s) => avgScore(s) != null).sort((a, b) => avgScore(b) - avgScore(a) || a.title.localeCompare(b.title));
  PK.m = { src: D.picks, subs: D.submissions, key, V, L, N, K: pkK(N), by, rank: new Map(scored.map((s, i) => [s.code, i + 1])), scored: scored.length, perSpeaker };
  return PK.m;
}
const pkN = (code) => pkM().by.get(code)?.n || 0;
function pkBand(code) { const m = pkM(), n = pkN(code); return m.N > 1 && n >= m.K ? 'consensus' : n >= 2 ? 'discuss' : n === 1 ? 'one' : 'none'; }
const pkNames = (code) => (pkM().by.get(code)?.picks || []).map((l) => l.organizer.name);
const pkFirst = (name) => String(name).split(/\s+/)[0];
const pkCol = (x) => !!x && x.colleague && !x.own;          // the picker works with a speaker of the talk
const pkTie = (x) => (x?.own ? ' own' : pkCol(x) ? ' col' : '');
const pkTieText = (x) => (x?.own ? 'own talk' : pkCol(x) ? 'a colleague\u2019s talk' : '');
const pkNamed = (r, l) => { const a = r.named?.[l.id]; return a?.aside ? 'in brackets, not picked' : a?.block != null ? 'reserve' : 'alternate'; };      // how a list names a talk it does not pick
const pkShort = (x) => !!x && (x.lightning || (x.derived && x.with.length > 0));      // on the list with less than a slot of its own
const pkFull = (l, x) => !!x && !pkShort(x) && (!!x.minutes || l.items.some((y) => y.lightning));      // a slot of its own: the list gives it a length, or keeps its lightning talks apart
const pkUsed = (l) => l.blocks.filter((b) => l.items.some((x) => x.block === b.n && pkSub(x.code)));     // the sessions of a list that hold a talk
const pkGrouped = (l) => !l.timed && pkUsed(l).length > 1;      // talks put into sessions, without times
// Lines that are no proposal of the track keep their place: at their time in a day plan, else at the end of their session.
const pkLostAt = (l) => (l.timed ? l.unmatched.filter((u) => u.start) : []);
const pkLost = (l, block) => (block == null ? [] : l.unmatched.filter((u) => u.block === block && !(l.timed && u.start)));
function pkHow(x, min = ' min') {     // how a list has a talk: when, how long, in which role
  if (!x) return '';
  const out = [];
  if (x.derived && x.with.length) out.push(`shares the ${x.slot.start} slot (${x.slot.minutes}${min} for ${x.slot.n} talks)`);
  else if (x.derived) out.push(`${x.lightning ? 'lightning talk' : 'no time of its own'}, one of ${x.slot.n} in ${x.slot.start}\u2013${fmtT(hm(x.slot.start) + x.slot.minutes)}`);
  else if (x.start) out.push(`${x.start}${x.minutes ? `, ${x.minutes}${min}` : ''}${x.lightning ? ' (lightning)' : ''}`);
  else if (x.lightning) out.push('lightning talk');
  else if (x.block != null) out.push(`session ${x.block}`);
  if (x.reserve != null) out.push(`reserve for session ${x.reserve}`);
  return out.join(' \u00b7 ');
}
function pkFormats(r) {            // the lists that pick a talk and say in which format: a slot of its own, or a short one
  const full = [], short = [];
  for (const l of r.picks) { const x = r.cell[l.id]; if (pkShort(x)) short.push([l, x]); else if (pkFull(l, x)) full.push([l, x]); }
  return { full, short };
}
function pkFormat(r) { const f = pkFormats(r); return f.full.length && f.short.length ? f : null; }       // the lists disagree about the format
const pkMostlyShort = (r) => { const f = pkFormats(r); return f.short.length > f.full.length; };
const pkLtMost = (code) => { const r = pkM().by.get(code); return !!r && r.n > 0 && pkMostlyShort(r); };       // a lightning talk (or a shared slot) on most of the lists that pick it and say a format
const PK_LT_RULE = 'A talk counts as a lightning talk when the schedule draft has it in a lightning session. A talk that is not in the draft counts as one when most of the lists that pick it name it as a lightning talk or give it a shared slot.';
function pkFormatFlag(r) {
  const f = pkFormats(r); if (!f.short.length) return '';
  const who = (xs) => (f.full.length + f.short.length <= 3 ? xs.map(([l]) => pkFirst(l.organizer.name)).join(' and ') : `${xs.length} list${xs.length > 1 ? 's' : ''}`);
  const kind = f.short.every(([, x]) => x.lightning) ? 'lightning talk' : f.short.some(([, x]) => x.lightning) ? 'short slot' : 'shared slot';
  const tip = [...f.full, ...f.short].map(([l, x]) => `${l.organizer.name}: ${pkHow(x) || 'a full talk'}`).join('\n');
  if (!f.full.length) {            // nobody gives it a slot of its own
    const n = f.short.length, all = n === r.picks.length && n > 1;
    return `<span class="pk-fl" title="${esc(tip)}">${kind} for ${all ? (n === 2 ? 'both' : `all ${n}`) : esc(who(f.short))}</span>`;
  }
  return `<span class="pk-fl w" title="${esc(tip)}">full talk for ${esc(who(f.full))}, ${kind} for ${esc(who(f.short))}</span>`;
}
const pkOther = (l, o) => (o.kind === 'repeat' ? `Open slot (${pkSub(o.code) ? '\u201c' + pkSub(o.code).title.slice(0, 40) + (pkSub(o.code).title.length > 40 ? '\u2026' : '') + '\u201d' : 'a talk'} is on the list twice)` : o.title);
const pkPoss = (name) => name + (/s$/i.test(name) ? '\u2019' : '\u2019s');
function pkRanked(m) {           // most picked first, then the better reviewed
  return [...m.by.values()].sort((a, b) => b.n - a.n || (avgScore(pkSub(b.code)) ?? -1) - (avgScore(pkSub(a.code)) ?? -1) || pkSub(a.code).title.localeCompare(pkSub(b.code).title));
}
function pkSeats(m, ranked) {    // how far down the ranking the day reaches, with the draft's hours, breaks, changeover and lightning length
  if (!SCH.doc) return null;
  const day = SCH.doc.day, gap = day.gap, ltm = ltMin(), placed = scheduledMap();
  const isLt = (code) => (placed.has(code) ? !!placed.get(code).it.lightning : pkLtMost(code));       // as the draft has it; not in the draft: as most lists have it
  let room = hm(day.end) - hm(day.start), breaks = 0, fixed = 0;
  for (const it of SCH.doc.items) if (it.kind === 'break') breaks += it.minutes;
  for (const s of D.submissions) if (themeOf(s.code) === 'opening') fixed += talkMin(s.code) + gap;       // the opening is part of every day
  room -= breaks + fixed;
  // A full talk takes its length and a changeover. Lightning talks stand back to back, with one changeover after the last.
  // Whatever ends the day needs no changeover after it.
  const need = (full, n) => full + (n ? n * ltm + gap : 0) - gap;
  let full = 0, nLt = 0, fit = 0;
  for (const r of ranked) {
    if (!r.n || themeOf(r.code) === 'opening') continue;
    const lt = isLt(r.code), f2 = full + (lt ? 0 : talkFull(r.code) + gap), n2 = nLt + (lt ? 1 : 0);
    if (need(f2, n2) > room) break;
    full = f2; nLt = n2; fit++;
  }
  const typical = day.default_minutes, per = typical + gap;
  let aFull = 0, aLt = 0;        // what the accepted talks need, picked or not
  for (const s of D.submissions) if (themeOf(s.code) !== 'opening' && ann(s.code).verdict === 'accept') { if (isLt(s.code)) aLt++; else aFull += talkFull(s.code) + gap; }
  const aNeed = aFull || aLt ? need(aFull, aLt) : 0, free = (room - aNeed) / per;
  return { room, gap, breaks, fit, nLt, nFull: fit - nLt, ltm, isLt, picked: ranked.filter((r) => r.n).length, left: Math.max(0, Math.floor((room - need(full, nLt)) / per)), typical, day, aLt, aNeed,
    free: free >= 0 ? Math.floor(free) : -Math.ceil(-free) };       // seats left beside the accepted talks; negative: that many too many
}
function pkTies(s) {             // organizers among the speakers, or their colleagues
  const org = new Set(), col = new Set();
  for (const c of s.speakers) {
    const t = D.speakers[c]?.research?.ties; if (!t) continue;
    if (t.organizer) org.add(t.organizer); else (t.colleagues || []).forEach((n) => col.add(n));
  }
  return { org: [...org], col: [...col].filter((n) => !org.has(n)) };
}

/* ---------- small pieces shared with the other tabs ---------- */
function pkChip(code) {          // "3/6" on proposal rows, schedule cards and the pool
  const m = pkM(); if (!m.N) return '';
  const r = m.by.get(code); if (!r?.n) return '';
  const band = pkBand(code), f = pkFormats(r), lt = f.short.length;
  const how = !lt ? '' : ` \u00b7 ${lt < r.n ? `by ${lt} ` : lt > 1 ? 'by all ' : ''}as a lightning talk or in a shared slot${f.full.length ? `, by ${f.full.length} as a full talk` : ''}`;
  return `<span class="pk-chip ${band}" title="${esc(`Picked by ${r.n} of ${m.N} organizer${m.N > 1 ? 's' : ''}: ${r.picks.map((l) => l.organizer.name).join(', ')}${band === 'consensus' ? ' \u00b7 consensus' : ''}${how}`)}">\u25cf ${r.n}/${m.N}${lt ? `<i>\u26a1${lt}</i>` : ''}</span>`;
}
function pkBadge() {
  const V = pkView(), n = V.lists.length;
  $('#tab-count-picks').textContent = !n ? '' : V.organizers > n ? `${n}/${V.organizers}` : n;
  $('#tab-count-picks').title = n ? `${n} list${n > 1 ? 's' : ''} received${V.waiting.length ? `, waiting for ${V.waiting.length}` : ''}` : '';
}
function picksBox(s) {           // proposal detail: who wants this talk
  const m = pkM(); if (!m.N || themeOf(s.code) === 'opening') return '';
  const r = m.by.get(s.code) || { picks: [], off: [], alt: [], cell: {}, n: 0 };
  const who = (l, cls, extra) => { const x = r.cell[l.id]; const bits = [pkHow(x, '\u2032'), x?.own_score ? 'own score ' + x.own_score : '', extra].filter(Boolean).join(' \u00b7 ');
    return `<a class="pk-who ${cls}" href="#/picks/${esc(l.id)}" title="${esc(pkPoss(l.organizer.name) + ' list')}"><i class="pk-d ${cls}"></i>${esc(l.organizer.name)}${bits ? ` <span class="faint">${esc(bits)}</span>` : ''}</a>`; };
  const parts = [...r.picks.map((l) => who(l, 'p' + pkTie(r.cell[l.id]) + (pkShort(r.cell[l.id]) ? ' lt' : ''), pkTieText(r.cell[l.id]))), ...r.off.map((l) => who(l, 'off' + pkTie(r.cell[l.id]), pkTieText(r.cell[l.id]) + ', not counted')), ...r.alt.map((l) => who(l, 'alt', pkNamed(r, l)))];
  const band = pkBand(s.code), label = { consensus: '<span class="badge accept">consensus</span>', discuss: '<span class="badge maybe">to discuss</span>' }[band] || '';
  return `<div class="pj-line pk-line"><span class="px-k">Picks</span><a href="#/picks" class="pk-count" title="Compare the lists"><b>${r.n}</b> of ${m.N}</a>${label}${parts.join('') || '<span class="muted">on no list so far</span>'}</div>`;
}
function pkWarnings(C) {         // for the schedule's list of things to look at
  const m = pkM(), out = []; if (m.N < 2) return out;
  const link = (code) => `<a href="#/proposals/${code}">${esc(pkSub(code).title)}</a>`;
  const some = (codes) => codes.slice(0, 4).map(link).join(', ') + (codes.length > 4 ? ` and ${codes.length - 4} more` : '');
  const miss = pkRanked(m).filter((r) => pkBand(r.code) === 'consensus' && !C.at.has(r.code) && verdictOf(r.code) !== 'reject').map((r) => r.code);
  if (miss.length) out.push(`${miss.length} <a href="#/picks">consensus pick${miss.length > 1 ? 's are' : ' is'}</a> not in the day: ${some(miss)}`);
  const lone = [...C.at.keys()].filter((c) => pkSub(c) && themeOf(c) !== 'opening' && !pkN(c));
  if (lone.length) out.push(`${lone.length} scheduled talk${lone.length > 1 ? 's are' : ' is'} on no organizer\u2019s list: ${some(lone)}`);
  const said = [...C.at].filter(([c]) => pkSub(c) && themeOf(c) !== 'opening' && m.by.get(c)?.n).map(([c, x]) => [c, x, pkFormats(m.by.get(c))]);
  const asFull = said.filter(([, x, f]) => x.lt && f.full.length > f.short.length), asLt = said.filter(([, x, f]) => !x.lt && f.short.length > f.full.length);
  const votes = ([c, , f]) => `${link(c)} (${f.full.length} full, ${f.short.length} lightning)`, few = (xs) => xs.slice(0, 6).map(votes).join(', ') + (xs.length > 6 ? ` and ${xs.length - 6} more` : '');
  if (asFull.length) out.push(`${asFull.length} lightning talk${asFull.length > 1 ? 's are' : ' is'} a full talk on most <a href="#/picks">lists</a> that pick ${asFull.length > 1 ? 'them' : 'it'}: ${few(asFull)}`);
  if (asLt.length) out.push(`${asLt.length} full talk${asLt.length > 1 ? 's are' : ' is'} a lightning talk on most <a href="#/picks">lists</a> that pick ${asLt.length > 1 ? 'them' : 'it'}: ${few(asLt)}`);
  return out;
}

/* ---------- a list's day plan as the schedule draft ---------- */
function pkPlanDoc(l, d) {       // rewrite the draft d from the times of list l; returns what could not be kept
  const gap = d.day.gap, title = Object.fromEntries(l.blocks.map((b) => [b.n, b.title]));
  const talks = l.items.filter((x) => x.start && x.minutes && pkSub(x.code)).sort((a, b) => hm(a.start) - hm(b.start));
  const others = [...l.other.map((o) => ({ title: pkOther(l, o), s: hm(o.start), e: hm(o.start) + o.minutes, used: false })),
    ...pkLostAt(l).filter((u) => u.minutes).map((u) => ({ title: `Open slot (\u201c${u.as_sent.length > 60 ? u.as_sent.slice(0, 58) + '\u2026' : u.as_sent}\u201d is no proposal of the track)`, s: hm(u.start), e: hm(u.start) + u.minutes, used: false }))];
  const items = [], minutes = {}, flush = [], parts = {};
  let cur = null, curN, prevEnd = hm(d.day.start), prevTalk = false, lastX = null;
  for (const x of talks) {
    const st = hm(x.start), pause = st - prevEnd;
    if (prevTalk ? pause > gap : pause > 0) {            // longer than a changeover: a break, named as on the list
      const named = others.filter((o) => !o.used && o.s < st && o.e > prevEnd); named.forEach((o) => (o.used = true));
      items.push({ id: newId(), kind: 'break', title: named.map((o) => o.title).join(' / ') || (prevTalk ? 'Break' : 'Before the first talk'), minutes: Math.min(pause, 240) });
      cur = null;
    } else if (prevTalk && pause < gap) flush.push(x.code);      // back to back on the list: no changeover here either
    if (!cur || curN !== x.block) {
      parts[x.block] = (parts[x.block] || 0) + 1; curN = x.block;
      cur = { id: newId(), kind: 'block', title: (title[x.block] || '') + (parts[x.block] > 1 ? ' (continued)' : ''), themes: [], note: '', capacity: 0, talks: [] };
      items.push(cur);
    }
    cur.talks.push(x.code);
    const th = themeOf(x.code); if (th && !cur.themes.includes(th)) cur.themes.push(th);
    if (x.minutes !== (themeDef(th).default_minutes ?? pkSub(x.code).requested_minutes ?? d.day.default_minutes)) minutes[x.code] = x.minutes;
    prevEnd = st + x.minutes; prevTalk = true; lastX = x;
  }
  for (const o of others.filter((o) => !o.used && o.e > prevEnd).sort((a, b) => a.s - b.s)) {       // what the list has after its last talk: the closing
    if (o.s - prevEnd > gap) {           // talks that shared a session did not fill it: say so, and keep the closing at its time
      items.push({ id: newId(), kind: 'break', title: lastX?.derived && title[lastX.block] ? `Rest of \u201c${title[lastX.block]}\u201d`.slice(0, 120) : 'Break', minutes: Math.min(o.s - prevEnd, 240) }); prevEnd = o.s;
    }
    items.push({ id: newId(), kind: 'break', title: o.title, minutes: Math.min(o.e - prevEnd, 240) }); prevEnd = o.e;
  }
  const ltm = d.day.lightning_minutes || 5, byCode = new Map(talks.map((x) => [x.code, x]));
  for (const it of items) if (it.kind === 'block') {
    it.capacity = it.talks.length;
    // The planner's lightning session where the list has just that: talks of the lightning length, back to back, after a changeover.
    // Said for every session, so that a title with "lightning talks" in it does not change the times of the list.
    it.lightning = it.talks.length > 1 && it.talks.every((c, i) => byCode.get(c).minutes === ltm && flush.includes(c) === (i > 0));
  }
  d.items = items; d.minutes = minutes; d.flush = flush;
  return { talks: talks.filter((x) => x.counted).length, sessions: items.filter((i) => i.kind === 'block').length, gone: l.items.filter((x) => !pkSub(x.code)).length };
}
function pkLoadPlan(id) {
  const l = pkView().lists.find((x) => x.id === id);
  if (!l || !l.timed) return toast('This list has no times, so there is no day plan to load');
  if (!SCH.doc) return toast('The schedule is still loading. Try again in a moment');
  const filled = [...scheduledMap().keys()].filter((c) => themeOf(c) !== 'opening').length;
  if (filled && !confirm(`Replace the schedule draft (${filled} talk${filled > 1 ? 's' : ''} placed) with ${pkPoss(l.organizer.name)} day plan?\n\nSessions, breaks and talk lengths come from the list. Undo brings the current draft back.`)) return;
  let res;
  schEdit((d) => { res = pkPlanDoc(l, d); });
  const C = schCompute(), late = C.last - C.end;
  if (location.hash !== '#/schedule') location.hash = '#/schedule';
  toast(`${pkPoss(l.organizer.name)} plan is the draft now: ${res.sessions} sessions, ${res.talks} talks, done at ${fmtT(C.last)}${late > 0 ? ` (${late} min past closing time)` : ''}${res.gone ? `. ${res.gone} line${res.gone > 1 ? 's' : ''} left out: no longer in this track` : ''}`, { label: 'Undo', fn: () => schUndo() });
}
function pkPlanMenu() {          // entries for the schedule's Arrange menu
  const timed = pkView().lists.filter((l) => l.timed);
  if (!timed.length) return '';
  return `<hr><div class="menu-h" title="Sessions, breaks and talk lengths come from the list. Undo brings the current draft back.">Start from an organizer\u2019s day plan</div>${timed.map((l) => `<button class="row" data-arrplan="${esc(l.id)}" title="${esc(`Replace the draft with ${pkPoss(l.organizer.name)} plan; undo brings it back`)}"><b>${esc(l.organizer.name)}</b><span>${l.n} talks, ${l.day.start}\u2013${l.day.end}</span></button>`).join('')}`;
}

/* ---------- pieces of a row ---------- */
function pkMean(m, s) {
  const sc = avgScore(s);
  if (sc == null) return '<span class="pk-mean faint" title="No review score yet">\u2013</span>';
  return `<span class="badge pk-mean" style="background:${scoreColor(sc)};color:${scoreText(sc)}" title="${esc(`Review average ${sc.toFixed(2)} (${s.reviews.length} review${s.reviews.length === 1 ? '' : 's'}) \u00b7 #${m.rank.get(s.code)} of ${m.scored} by score`)}">${sc.toFixed(1)}</span>`;
}
function pkFlags(m, s, skip) {       // skip: an organizer already named on the row (the owner of the list, for an own talk)
  const t = pkTies(s), out = [];
  if (skip) t.org = t.org.filter((n) => n !== skip);
  if (t.org.length) out.push(`<span class="pk-fl w" title="A speaker of this talk is an organizer of the devroom">organizer: ${esc(t.org.join(', '))}</span>`);
  else if (t.col.length) out.push(`<span class="pk-fl b" title="${esc('A speaker works with ' + t.col.join(', ') + ' (an organizer)')}">colleague of ${esc(t.col.map(pkFirst).join(', '))}</span>`);
  for (const c of s.speakers) { const k = m.perSpeaker.get(c) || 0; if (k > 1) out.push(`<span class="pk-fl" title="${esc(`${k} of the picked talks have this speaker`)}">${esc(D.speakers[c]?.name || 'speaker')}: ${k} picked talks</span>`); }
  return out.join('') + pitchBadge(s);
}
function pkDots(m, r) {
  return m.L.map((l) => {
    const x = r.cell[l.id], nm = l.organizer.name;
    let cls = '', tip = `${nm}: not on the list`;
    if (r.picks.includes(l)) { cls = 'p' + pkTie(x) + (pkShort(x) ? ' lt' : ''); tip = [`${nm}: picked`, pkHow(x), x.own_score ? `own score ${x.own_score}` : '', pkTieText(x), x.note ? `\u201c${x.note}\u201d` : ''].filter(Boolean).join(' \u00b7 '); }
    else if (r.off.includes(l)) { cls = 'off' + pkTie(x); tip = `${nm}: picked, but it is ${x.own ? `${pkPoss(pkFirst(nm))} own talk` : `a talk by a colleague of ${pkFirst(nm)}`} and those votes are left out`; }
    else if (r.alt.includes(l)) { const a = r.named?.[l.id]; cls = 'alt'; tip = `${nm}: ${a?.aside ? `named in brackets, not picked${a.note ? ` \u00b7 \u201c${a.note}\u201d` : ''}` : `named as ${a?.block != null ? 'a reserve' : 'an alternate'} (not counted)`}`; }
    return `<i class="pk-d ${cls}" title="${esc(tip)}"></i>`;
  }).join('');
}
function pkVerdict(code) {
  const v = ann(code).verdict;
  return `<span class="pk-v">${[['accept', '\u2713'], ['maybe', '~'], ['reject', '\u2715']].map(([k, ch]) =>
    `<button class="${v === k ? 'on ' + k : ''}" data-pkv="${k}" data-code="${esc(code)}" title="${VERDICTS[k]}${v === k ? ' (click again to clear)' : ''}">${ch}</button>`).join('')}</span>`;
}
function pkSlot(code, at) {
  const sl = at?.get(code);
  return `<span class="pk-slot">${sl ? `<a href="#/schedule" title="${esc(`In the schedule draft: ${sl.it.title || 'session'}${sl.lt ? `, a lightning talk of ${sl.dur} min` : `, ${sl.dur} min`}`)}">${sl.lt ? '\u26a1' : ''}${fmtT(sl.start)}</a>` : ''}</span>`;
}
function pkRow(m, r, pos, at, over) {
  const s = pkSub(r.code), th = themeDef(themeOf(r.code)), v = ann(r.code).verdict;
  return `<div class="pk-row${v ? ' v-' + v : ''}${over ? ' over' : ''}" data-pkc="${esc(r.code)}">
    <span class="pk-rank" ${over ? 'title="Below the line: the day is full before this talk"' : ''}>${pos || ''}</span>
    <div class="pk-main"><a class="pk-title" href="#/proposals/${esc(s.code)}">${esc(s.title)}</a>
      <div class="pk-sub"><span class="pk-theme" style="--c:${th.color}">${esc(th.name)}</span><span class="pk-sp">${esc(speakerNames(s)) || 'speaker hidden by Pretalx'}</span>${pkFlags(m, s)}${pkFormatFlag(r)}</div></div>
    ${pkMean(m, s)}<span class="pk-dots">${pkDots(m, r)}</span><span class="pk-n"><b>${r.n}</b>/${m.N}</span>${pkVerdict(r.code)}${pkSlot(r.code, at)}</div>`;
}

/* ---------- the tab: all lists compared ---------- */
const PK_FILTERS = {
  undecided: (r) => !ann(r.code).verdict,
  unscheduled: (r, at) => !at?.has(r.code),
  ties: (r) => { const t = pkTies(pkSub(r.code)); return t.org.length + t.col.length > 0; },
  format: (r) => !!pkFormat(r),
  lightning: (r) => pkMostlyShort(r),
};
function pkCompare(m) {
  const V = m.V, ranked = pkRanked(m), C = SCH.doc ? schCompute() : null, at = C?.at, seats = pkSeats(m, ranked);
  PK.seats = seats;
  const q = ($('#pkq').value || '').toLowerCase().split(/\s+/).filter(Boolean), f = S.pk.f;
  const hay = (r) => { const s = pkSub(r.code); return [s.title, s.code, speakerNames(s), themeDef(themeOf(s.code)).name, s.topic, ...r.picks.map((l) => l.organizer.name)].join(' ').toLowerCase(); };
  const pos = new Map(); ranked.filter((r) => r.n && themeOf(r.code) !== 'opening').forEach((r, i) => pos.set(r.code, i + 1));
  const bands = { consensus: [], discuss: [], one: [], none: [] };
  for (const r of ranked) bands[pkBand(r.code)].push(r);
  for (const s of D.submissions) {       // well reviewed, yet on nobody's list
    if (!m.by.has(s.code) && (m.rank.get(s.code) || 1e9) <= V.asked && themeOf(s.code) !== 'opening') bands.none.push({ code: s.code, picks: [], off: [], alt: [], cell: {}, n: 0 });
  }
  bands.none.sort((a, b) => (avgScore(pkSub(b.code)) ?? -1) - (avgScore(pkSub(a.code)) ?? -1));
  const cut = seats && seats.fit < seats.picked ? seats.fit : null;       // the last talk that still fits
  const hrs = (n) => `${Math.floor(n / 60)} h ${String(n % 60).padStart(2, '0')}`;
  const ltTip = seats ? `${PK_LT_RULE} Lightning talks take ${seats.ltm} min each and stand back to back, with one changeover after the last; every other talk takes its length in the draft and a changeover of ${seats.gap} min.` : '';
  const filtered = !!(f || q.length);
  const keep = (r) => (!f || (PK_FILTERS[f] ? PK_FILTERS[f](r, at) : pkBand(r.code) === f)) && (!q.length || q.every((t) => hay(r).includes(t)));
  const picked = ranked.filter((r) => r.n), cnt = (fn) => picked.filter(fn).length;
  const todo = bands.consensus.filter((r) => !ann(r.code).verdict);

  let shown = 0;
  const bandHtml = (key) => {
    const all = bands[key], rows = all.filter(keep);
    if (!rows.length) return '';
    shown += rows.length;
    const above = cut == null ? 0 : rows.filter((r) => pos.get(r.code) <= cut).length;
    const limit = Math.max((key === 'one' && m.N > 1) || key === 'none' ? PK_FOLD : 1e9, above ? above + 2 : 0);
    const fold = !filtered && !PK.open[key] && rows.length > limit + 2;
    const out = [];
    (fold ? rows.slice(0, limit) : rows).forEach((r) => {
      const p = pos.get(r.code);
      out.push(pkRow(m, r, p, at, cut != null && p > cut));
      if (!filtered && p === cut) out.push(`<div class="pk-cut"><span>Room for ${cut} talks ends here</span><i><span title="${esc(ltTip)}">${seats.nFull} full talk${seats.nFull === 1 ? '' : 's'}${seats.nLt ? ` and ${seats.nLt} lightning talk${seats.nLt === 1 ? '' : 's'}` : ''}</span> \u00b7 ${seats.day.start}\u2013${seats.day.end}, ${seats.gap} min changeover${seats.breaks ? ', ' + seats.breaks + ' min of breaks' : ', no break planned'} \u00b7 <a href="#/schedule">change in Schedule</a></i></div>`);
    });
    const act = key === 'consensus' && todo.length ? `<button class="btn sm primary" data-pkaccept title="Sets my verdict to Accept for the consensus talks that have no verdict yet. Talks marked Maybe or Reject keep their verdict.">\u2713 Accept the ${todo.length === all.length ? (todo.length > 1 ? `${todo.length} talks` : 'talk') : `${todo.length} without a verdict`}</button>` : '';
    return `<div class="pk-band ${key}"><b>${esc(PK_BANDS[key][0](m))}</b><span class="n">${rows.length === all.length ? all.length : rows.length + ' of ' + all.length}</span><span class="muted small">${esc(PK_BANDS[key][1](m))}</span>${act}</div>
      ${out.join('')}${fold ? `<button class="pk-more" data-pkmore="${key}">Show all ${rows.length}</button>` : PK.open[key] && !filtered && rows.length > limit + 2 ? `<button class="pk-more" data-pkmore="${key}">Show fewer</button>` : ''}`;
  };
  const ladder = ['consensus', 'discuss', 'one', 'none'].map(bandHtml).join('');

  const chip = (v, label, n, tip = '') => `<span class="chip ${f === v ? 'on' : ''}" data-pkf="${v}" ${tip ? `title="${esc(tip)}"` : ''}>${label} <span class="n">${n}</span></span>`;
  const votes = [...m.by.values()].flatMap((r) => [...r.picks, ...r.off].map((l) => r.cell[l.id]));
  const own = votes.filter((x) => x?.own).length, col = votes.filter(pkCol).length;
  const accepted = D.submissions.filter((s) => themeOf(s.code) !== 'opening' && ann(s.code).verdict === 'accept'), acc = accepted.length, inDraft = accepted.filter((s) => at?.has(s.code)).length;
  const stat = (n, label, sub = '', cls = '', tip = '', href = '') => `<${href ? `a href="${href}"` : 'div'} class="pk-stat ${cls}" ${tip ? `title="${esc(tip)}"` : ''}><b>${n}</b><span>${label}</span>${sub ? `<i>${sub}</i>` : ''}</${href ? 'a' : 'div'}>`;
  const head = `<div class="pk-row pk-headrow"><span></span><span class="l">Proposal</span><span title="Average review score">Review</span>
      <span class="pk-dots">${m.L.map((l) => `<a class="pk-ini" href="#/picks/${esc(l.id)}" title="${esc(pkPoss(l.organizer.name) + ' list')}">${esc(initials(l.organizer.name))}</a>`).join('')}</span>
      <span>Picks</span><span>Verdict</span><span title="Start time in the schedule draft">Draft</span></div>`;
  const warn = V.warnings || [];
  return `<div class="pk-orgs">${m.L.map((l) => `<a class="pk-org" href="#/picks/${esc(l.id)}" title="${esc(`${pkPoss(l.organizer.name)} list${l.received ? ', received ' + fmtDay(l.received) : ''}${l.timed ? ' \u00b7 a day plan with times' : pkGrouped(l) ? ' \u00b7 sessions, no times' : ''}`)}"><span class="pk-ini">${esc(initials(l.organizer.name))}</span><b>${esc(l.organizer.name)}</b><span class="n">${l.n}</span>${l.timed ? '<span class="pk-clock" aria-label="day plan">\u25f7</span>' : ''}${l.unmatched.length ? `<span class="pk-miss" title="${esc(`${l.unmatched.length} ${l.unmatched.length > 1 ? 'lines' : 'line'} of the list matched no proposal of the track, so ${l.unmatched.length > 1 ? 'they are' : 'it is'} not in this comparison:\n${l.unmatched.map((u) => u.as_sent).join('\n')}`)}">+${l.unmatched.length} ?</span>` : ''}</a>`).join('')}
      ${V.waiting.length ? `<span class="pk-org wait" title="${esc('No list yet from: ' + V.waiting.map((o) => o.name).join(', '))}">+ ${V.waiting.length} organizer${V.waiting.length > 1 ? 's' : ''}: waiting for a list</span>` : ''}</div>
    <div class="pk-ctl">
      ${m.N > 1 ? `<span class="pk-step">Consensus = picked by at least <button data-pkk="-1" ${m.K <= 2 ? 'disabled' : ''} aria-label="fewer">\u2212</button><b>${m.K}</b><button data-pkk="1" ${m.K >= m.N ? 'disabled' : ''} aria-label="more">+</button> of ${m.N}${S.pk.k ? ' <a href="#" data-pkk="0" class="small">back to the majority</a>' : ''}</span>`
    : '<span class="muted">One list so far. Consensus appears with the second one.</span>'}
      ${own || col ? `<span class="pk-leave">Leave out votes for${own ? ` <label class="pk-own" title="An organizer picked a talk of which they are a speaker"><input type="checkbox" id="pk-noown" ${S.pk.noOwn ? 'checked' : ''}> one\u2019s own talk <span class="n">${own}</span></label>` : ''}${col ? ` <label class="pk-own" title="An organizer picked a talk by someone they work with"><input type="checkbox" id="pk-nocol" ${S.pk.noCol ? 'checked' : ''}> a colleague\u2019s talk <span class="n">${col}</span></label>` : ''}</span>` : ''}
    </div>
    <div class="pk-stats">
      ${m.N > 1 ? stat(picked.length, 'picked by anyone', `of ${D.submissions.length} proposals`) + stat(bands.consensus.length, 'consensus', `${m.K}+ of ${m.N} lists`, 'hot') + stat(bands.discuss.length, 'to discuss', 'more than one vote') + stat(bands.one.length, 'one vote only')
    : stat(picked.length, 'talks on the list', `of ${D.submissions.length} proposals \u00b7 ${V.asked} asked for`, 'hot') + stat(V.waiting.length, V.waiting.length === 1 ? 'list to come' : 'lists to come', `of ${V.waiting.length + m.N} organizers`)}
      ${seats ? stat(seats.fit + seats.left, 'talks fit the day', `${seats.nLt ? `${seats.nFull + seats.left} full, ${seats.nLt} lightning` : `${seats.day.start}\u2013${seats.day.end}`}${seats.breaks ? ', ' + seats.breaks + ' min breaks' : ', no break yet'}`, seats.fit < seats.picked ? 'warn' : '',
        `Counted down this ranking, after the opening, for ${seats.day.start}\u2013${seats.day.end}. ${ltTip} Breaks in the schedule draft take room away${seats.breaks ? '' : '; the draft has none yet'}. Day, changeover and lightning length are set in Schedule.`, '#/schedule') : stat('\u2026', 'talks fit the day')}
      ${stat(acc, 'accepted', !acc ? 'no talk accepted yet' : !seats ? '' : seats.free > 0 ? `room for ${seats.free} more` : seats.free < 0 ? `${-seats.free} more than the day holds` : 'the day is full', seats && seats.free < 0 ? 'warn' : '',
        acc ? `${inDraft} of the ${acc} accepted talks ${inDraft === 1 ? 'is' : 'are'} in the schedule draft.${acc > inDraft ? ' In Schedule, Arrange \u25b8 \u201cAdd all accepted talks\u201d places the rest in the sessions of their themes.' : ''} ${seats ? `With their changeovers the accepted talks take ${hrs(seats.aNeed)}${seats.aLt ? `, ${seats.aLt} of them as lightning talks of ${seats.ltm} min, back to back` : ''}; the day has ${hrs(seats.room)} after the opening${seats.breaks ? ' and the breaks' : ''}. Room for more is counted in ${seats.typical}-minute talks.` : ''}` : 'Accept, Maybe and Reject on each row are your verdicts, the same as in Proposals.', acc > inDraft ? '#/schedule' : '')}
    </div>
    ${warn.length ? `<p class="pj-warn" title="${esc(warn.join('\n'))}">\u26a0 ${warn.length === 1 ? esc(warn[0]) : `${warn.length} things to check in the lists: ${esc(warn[0])} \u2026`}</p>` : ''}
    <div class="filters pk-filters">${m.N > 1 ? chip('consensus', 'Consensus', bands.consensus.length) + chip('discuss', 'To discuss', bands.discuss.length) : ''}${chip('one', m.N > 1 ? 'One vote' : 'On the list', bands.one.length)}${chip('none', 'Not picked', bands.none.length, PK_BANDS.none[1](m))}
      <span class="chip-sep"></span>${chip('undecided', 'No verdict yet', cnt(PK_FILTERS.undecided))}${chip('unscheduled', 'Not in the draft', cnt((r) => PK_FILTERS.unscheduled(r, at)))}${chip('ties', 'Organizer ties', cnt(PK_FILTERS.ties), 'A speaker is an organizer, or works with one')}${cnt(PK_FILTERS.format) || f === 'format' ? chip('format', 'Full talk or short slot?', cnt(PK_FILTERS.format), 'Picked for a slot of its own on one list, as a lightning talk or in a shared slot on another') : ''}${cnt(PK_FILTERS.lightning) || f === 'lightning' ? chip('lightning', '\u26a1 Lightning for most', cnt(PK_FILTERS.lightning), 'A lightning talk, or a shared slot, on most of the lists that pick it and say a format') : ''}</div>
    <div class="pk-lad" style="--dots:${m.N * 19}px">${head}${ladder || '<div class="empty">Nothing matches.</div>'}</div>
    <p class="pk-legend muted small"><span><i class="pk-d p"></i>picked</span><span><i class="pk-d p own"></i>the picker\u2019s own talk</span>${col ? '<span><i class="pk-d p col"></i>a talk by the picker\u2019s colleague</span>' : ''}${[...m.by.values()].some((r) => r.picks.some((l) => pkShort(r.cell[l.id]))) ? '<span><i class="pk-d p lt"></i>picked for a short slot: a lightning talk, or two talks in one slot</span>' : ''}<span><i class="pk-d alt"></i>${m.L.some((l) => l.alternates.some((a) => a.aside)) ? 'named as an alternate or in brackets, not counted' : 'alternate, not counted'}</span>${[...m.by.values()].some((r) => r.off.length) ? `<span><i class="pk-d off"></i>${S.pk.noOwn && S.pk.noCol ? 'own or colleague\u2019s talk' : S.pk.noOwn ? 'own talk' : 'a colleague\u2019s talk'}, vote left out</span>` : ''}
      <span>Sorted by number of picks, then review score.</span><span>An organizer\u2019s own scores are on the single lists and count nowhere.</span></p>
    ${pkPanels(m, ranked, bands, pos, seats, at)}${pkPlans(m, at)}`;
}

/* ---------- panels under the ladder ---------- */
function pkPanels(m, ranked, bands, pos, seats, at) {
  // 1. who agrees with whom: the counts are symmetric, so a lower triangle shows each pair once.
  //    Row i holds the pairs with the lists before it, then a grey cell with the size of list i;
  //    the initials sit under the bottom row, the one row that reaches every column.
  let mx = '<p class="muted small">Needs at least two lists.</p>';
  if (m.N > 1) {
    const sets = m.L.map((l) => new Set(ranked.filter((r) => r.picks.includes(l)).map((r) => r.code)));
    const pairs = [];
    const cell = (i, j) => {
      if (i === j) return `<td class="self" title="${esc(m.L[i].organizer.name + ': ' + sets[i].size + ' picks')}">${sets[i].size}</td>`;
      const sh = [...sets[i]].filter((c) => sets[j].has(c)).length, base = Math.min(sets[i].size, sets[j].size) || 1, pc = sh / base;
      pairs.push([pc, sh, j, i]);
      return `<td style="background:color-mix(in srgb, var(--brand) ${Math.round(pc * 62)}%, transparent)" title="${esc(`${m.L[i].organizer.name} and ${m.L[j].organizer.name} share ${sh} picks: ${Math.round(pc * 100)}% of the shorter list`)}">${sh}</td>`;
    };
    const firsts = m.L.map((l) => pkFirst(l.organizer.name)), plain = m.N <= 8 && new Set(firsts).size === m.N;
    const rows = m.L.map((l, i) => `<tr><th scope="row"><a href="#/picks/${esc(l.id)}" title="${esc(pkPoss(l.organizer.name) + ' list')}">${esc(plain ? firsts[i] : initials(l.organizer.name))}</a></th>${m.L.slice(0, i + 1).map((_, j) => cell(i, j)).join('')}</tr>`).join('');
    pairs.sort((a, b) => b[0] - a[0] || b[1] - a[1]);
    const pair = (p) => `${esc(firsts[p[2]])} and ${esc(firsts[p[3]])} (${p[1]} shared, ${Math.round(p[0] * 100)}% of the shorter list)`;
    mx = `<div class="pk-mxwrap"><table class="pk-mx${m.N > 8 ? ' tight' : ''}"><tbody>${rows}</tbody><tfoot><tr><th></th>${m.L.map((l) => `<th scope="col" title="${esc(l.organizer.name)}">${esc(initials(l.organizer.name))}</th>`).join('')}</tr></tfoot></table></div>
      <p class="muted small">Picks two organizers have in common, each pair once: find one name on the left and the other at the bottom. Darker means more of the shorter list; grey is the size of each list.${pairs.length > 1 ? ` Closest: ${pair(pairs[0])}. Furthest apart: ${pair(pairs[pairs.length - 1])}.` : ''}</p>`;
  }
  // 2. themes
  const base = m.N > 1 ? bands.consensus : ranked.filter((r) => r.n);
  const cntT = new Map(), allT = new Map();
  base.forEach((r) => { const t = themeOf(r.code); cntT.set(t, (cntT.get(t) || 0) + 1); });
  D.submissions.forEach((s) => { const t = themeOf(s.code); allT.set(t, (allT.get(t) || 0) + 1); });
  const max = Math.max(1, ...cntT.values());
  const themes = [...allT.keys()].filter((t) => t !== 'opening').sort((a, b) => themeDef(a).order - themeDef(b).order).map((t) => { const th = themeDef(t), n = cntT.get(t) || 0;
    return `<div class="pk-bar stack${n ? '' : ' zero'}" title="${esc(`${th.name}: ${n} of the ${allT.get(t)} proposals on this theme`)}"><span class="pk-bl">${esc(th.name)}</span><span class="pk-bn"><b>${n}</b> of ${allT.get(t)}</span><span class="pk-bt"><i style="width:${(n / max) * 100}%;background:${th.color}"></i></span></div>`; }).join('');
  // 3. whose picks would make it
  const fit = seats ? Math.min(seats.fit, seats.picked) : null;
  const anyAcc = ranked.some((r) => ann(r.code).verdict === 'accept' || at?.has(r.code));
  const cov = m.L.map((l) => {
    const mine = ranked.filter((r) => r.picks.includes(l)), inTop = fit == null ? null : mine.filter((r) => pos.get(r.code) <= fit).length;
    const acc = mine.filter((r) => ann(r.code).verdict === 'accept').length, dr = mine.filter((r) => at?.has(r.code)).length;
    return `<div class="pk-bar" title="${esc(`${l.organizer.name}: ${inTop ?? '?'} of ${mine.length} picks are among the first ${fit ?? '?'} of the ranking \u00b7 ${acc} accepted \u00b7 ${dr} in the draft`)}"><a class="pk-bl" href="#/picks/${esc(l.id)}">${esc(l.organizer.name)}</a>
      <span class="pk-bt"><i style="width:${mine.length && inTop != null ? (inTop / mine.length) * 100 : 0}%"></i></span><span class="pk-bn"><b>${inTop ?? '\u2026'}</b> of ${mine.length}${acc || dr ? ` <span class="faint">\u00b7 \u2713${acc} \u00b7 \u25f7${dr}</span>` : ''}</span></div>`; }).join('');
  if (m.N < 2) return `<div class="pk-panels">
    <div class="panel"><h3>Themes on the list</h3>${themes}<p class="muted small">Picked talks per theme, next to all proposals on that theme.</p></div>
    <div class="panel pk-next"><h3>With the next lists</h3><ul><li><b>Consensus</b>: the talks most organizers name move to the top, with a line where the day is full.</li><li><b>To discuss</b>: the talks only some of you want.</li>
      <li><b>Who agrees with whom</b>, and how many of each organizer\u2019s picks would make it.</li><li><b>Day plans side by side</b>, for the lists that come with times.</li></ul>
      <p class="muted small">Until then: <a href="#/picks/${esc(m.L[0].id)}">${esc(pkPoss(m.L[0].organizer.name))} list, checked</a>${m.L[0].timed ? ', which can be opened as the schedule draft' : ''}.</p></div></div>`;
  return `<div class="pk-panels">
    <div class="panel"><h3>Who agrees with whom</h3>${mx}</div>
    <div class="panel"><h3>${m.N > 1 ? 'Themes in the consensus' : 'Themes on the list'}</h3>${themes}<p class="muted small">${m.N > 1 ? 'Consensus talks' : 'Picked talks'} per theme, next to all proposals on that theme.</p></div>
    <div class="panel"><h3>If the first ${fit ?? '\u2026'} were the schedule</h3>${cov}<p class="muted small">How many of each organizer\u2019s picks would be in, if the ranking above were cut where the day is full.${anyAcc ? ' \u2713 accepted so far, \u25f7 in the draft.' : ''}</p></div></div>`;
}
function pkPlans(m, at) {        // the day plans next to each other
  const plans = m.L.filter((l) => l.timed || pkGrouped(l)), timed = plans.filter((l) => l.timed).length;
  if (plans.length < 2) return '';
  const col = (l) => {
    const rows = !l.timed ? l.items.filter((x) => pkSub(x.code)).map((x) => ({ x }))          // no times: the order of the list
      : [...l.items.filter((x) => pkSub(x.code)).map((x) => ({ t: hm(x.start), x })), ...l.other.map((o) => ({ t: hm(o.start), o })), ...pkLostAt(l).map((u) => ({ t: hm(u.start), u }))].sort((a, b) => a.t - b.t);
    let block = null;
    const lastOf = new Map(); rows.forEach((r, i) => { if (r.x || r.u) lastOf.set((r.x || r.u).block, i); });
    const lostRow = (u) => `<div class="pk-pl pause" title="${esc(`On the list, and no proposal of the track: ${u.as_sent}\n${u.reason}`)}"><span>${u.start || ''}</span><em>${esc(u.as_sent)}</em><b>?</b></div>`;
    const aside = (a) => `<div class="pk-pl aside" data-pkc="${esc(a.code)}"><span></span><a href="#/proposals/${esc(a.code)}" title="${esc(`${pkSub(a.code).title} \u00b7 in brackets on the list: named, not picked${a.note ? ` \u00b7 \u201c${a.note}\u201d` : ''}`)}">(${esc(pkSub(a.code).title)})</a>${pkN(a.code) ? `<b>${pkN(a.code)}</b>` : ''}</div>`;
    const lost = (i, x) => (lastOf.get(x.block) !== i ? '' : pkLost(l, x.block).map(lostRow).join('') + l.alternates.filter((a) => a.aside && a.block === x.block && pkSub(a.code)).map(aside).join(''));
    const body = rows.map(({ x, o, u }, i) => {
      if (o) return `<div class="pk-pl pause"><span>${o.start}</span><em>${esc(pkOther(l, o))}</em></div>`;
      if (u) return lostRow(u) + lost(i, u);
      const b = x.block !== block ? l.blocks.find((bb) => bb.n === x.block) : null; block = x.block;
      const n = pkN(x.code), band = x.counted ? pkBand(x.code) : 'fixed';
      return `${b ? `<div class="pk-plb" title="${esc(b.title || '')}">${esc(b.title || 'Session ' + b.n)}</div>` : ''}<div class="pk-pl ${band}${pkShort(x) ? ' lt' : ''}" data-pkc="${esc(x.code)}"><span${x.derived ? ' class="der" title="No time of its own on the list: worked out from the slot it shares"' : ''}>${x.start || ''}</span><a href="#/proposals/${esc(x.code)}" title="${esc(`${pkSub(x.code).title} \u00b7 ${x.derived || !x.minutes ? pkHow(x) : x.minutes + ' min' + (x.lightning ? ' (lightning)' : '')}${x.counted ? ` \u00b7 on ${n} of ${m.N} lists` : ''}`)}">${esc(pkSub(x.code).title)}</a>${x.counted ? `<b>${n}</b>` : ''}</div>${lost(i, x)}`;
    }).join('');
    return `<div class="pk-plan${l.timed ? '' : ' nt'}"><div class="pk-plh"><a href="#/picks/${esc(l.id)}" title="${esc(pkPoss(l.organizer.name) + ' list, checked')}"><b>${esc(l.organizer.name)}</b></a>
      <div>${l.timed ? `<span class="muted small">${l.day.start}\u2013${l.day.end} \u00b7 ${l.n} talks</span><button class="btn sm ghost" data-pkplan="${esc(l.id)}" title="Replace the schedule draft with this plan (undo brings the draft back)">Open as draft</button>`
      : `<span class="muted small" title="The list puts its talks into sessions and gives no times: shown in the order of the list">${pkUsed(l).length} sessions, no times \u00b7 ${l.n} talks</span>`}</div></div>${body}</div>`;
  };
  return `<div class="co-head pk-plans-h"><h3>Day plans side by side</h3><span class="muted small">${timed === plans.length ? `${timed} lists came with times` : `${plans.length} lists came as sessions, ${timed || 'none'} of them with times`} \u00b7 the number is how many lists name the talk \u00b7 point at a talk to find it in the other plans</span></div>
    <div class="pk-plans">${plans.map(col).join('')}</div>`;
}

/* ---------- one list, checked ---------- */
const pkNorm = (t) => String(t).toLowerCase().replace(/\s*\([^()]*\)\s*$/g, '').replace(/\s*\([^()]*\)\s*$/g, '').replace(/[^a-z0-9]+/g, ' ').trim();
function pkChecks(m, l) {
  const out = [], add = (k, t) => out.push(`<li class="${k}">${t}</li>`), V = m.V, day = SCH.doc?.day;
  const items = l.items.filter((x) => x.counted && pkSub(x.code));
  const short = (code) => { const t = pkSub(code).title; return `<a href="#/proposals/${esc(code)}" title="${esc(t)}">${esc(t.length > 46 ? t.slice(0, 44) + '\u2026' : t)}</a>`; };
  const pl = (n, one, many) => (n === 1 ? one : many);
  const swaps = l.alternates.filter((a) => !a.picked && !a.aside && pkSub(a.code)), resv = l.alternates.filter((a) => a.picked && pkSub(a.code));
  const asides = l.alternates.filter((a) => a.aside && pkSub(a.code));
  const flood = items.filter((x) => x.lightning);
  const extra = items.length - V.asked;
  add(items.length === V.asked ? 'ok' : 'info', `<b>${items.length} talks</b> on the list; ${V.asked} were asked for.${extra > 0 ? ` That is ${extra} more, and each one counts as a vote.` : ''}${flood.length ? ` ${flood.length} of them as ${pl(flood.length, 'a lightning talk', 'lightning talks')}.` : ''}${swaps.length ? ` ${swaps.length} ${pl(swaps.length, 'alternate', 'alternates')}, not counted.` : ''}`);
  if (resv.length) add('info', `<b>${resv.length} ${pl(resv.length, 'talk is', 'talks are')} also the reserve of a session:</b> ${resv.map((a) => `${short(a.code)} (session ${a.block})`).join(', ')}. A reserve takes a full slot when a talk of that session falls out; here ${pl(resv.length, 'it is', 'they are')} on the list anyway, so ${pl(resv.length, 'it counts', 'they count')} as ${pl(resv.length, 'a pick', 'picks')}.`);
  if (asides.length) add('info', `<b>${pl(asides.length, 'One talk is', asides.length + ' talks are')} on the list in brackets:</b> ${asides.map((a) => `${short(a.code)}${a.own ? ` (${esc(pkPoss(pkFirst(l.organizer.name)))} own talk)` : ''}${a.note ? ` \u2014 \u201c${esc(a.note)}\u201d` : ''}`).join('; ')}. Read as named, not picked: no vote.`);
  const twice = l.other.filter((o) => o.kind === 'repeat' && pkSub(o.code));
  if (twice.length) add('warn', `<b>${twice.length} ${pl(twice.length, 'talk is', 'talks are')} on the plan twice:</b> ${twice.map((o) => `${short(o.code)} (${[l.items.find((x) => x.code === o.code)?.start, o.start].filter(Boolean).join(' and ')})`).join(', ')}. One vote each; the later slot is open. Worth asking which talk was meant there.`);
  if (l.timed) {
    if (day) {
      const late = hm(l.day.end) - hm(day.end), early = hm(day.start) - hm(l.day.start);
      add(late > 0 || early > 0 ? 'warn' : 'ok', `<b>The plan runs ${l.day.start}\u2013${l.day.end}.</b> ${late > 0 ? `That is ${late} min after the room closes (${day.end}).` : early > 0 ? `That is ${early} min before the room opens (${day.start}).` : `The room is set to ${day.start}\u2013${day.end}.`}`);
    }
    const t = l.items.filter((x) => pkSub(x.code)).sort((a, b) => hm(a.start) - hm(b.start)), clash = [], tight = [];
    for (let i = 1; i < t.length; i++) { const pause = hm(t[i].start) - hm(t[i - 1].start) - t[i - 1].minutes; if (pause < 0) clash.push(t[i]); else if (day && pause < day.gap && !t[i].derived) tight.push(t[i]); }
    const req0 = (x) => pkSub(x.code).requested_minutes, asked = (xs) => { const r = [...new Set(xs.map(req0).filter(Boolean))].sort((a, b) => a - b); return r.length ? ` The speakers asked for ${r.length > 1 ? r[0] + ' to ' + r[r.length - 1] : r[0]} min.` : ''; };
    const pairs = new Map(); t.filter((x) => x.derived && x.with.length).forEach((x) => pairs.set(x.slot.start, [...(pairs.get(x.slot.start) || []), x]));
    if (pairs.size) add('info', `<b>${pairs.size} ${pl(pairs.size, 'slot holds', 'slots hold')} more than one talk:</b> ${[...pairs].map(([st, xs]) => `${st} ${xs.map((x) => short(x.code)).join(' + ')}`).join('; ')}. Each talk counts as a pick. The list gives the slot one time (${[...new Set([...pairs.values()].map((xs) => xs[0].slot.minutes))].join(' or ')} min); opened as a draft, the talks split it evenly and run back to back.${asked([...pairs.values()].flat())}`);
    const shared = new Map(); t.filter((x) => x.derived && !x.with.length).forEach((x) => shared.set(x.slot.start, [...(shared.get(x.slot.start) || []), x]));
    for (const [st, xs] of shared) { const sl = xs[0].slot, used = xs.reduce((a, x) => a + x.minutes, 0), all = xs.every((x) => x.lightning);
      add(used > sl.minutes ? 'warn' : 'info', `<b>${xs.length} ${all ? 'lightning ' : ''}${pl(xs.length, 'talk has', 'talks share')} ${st}\u2013${fmtT(hm(st) + sl.minutes)}</b> without ${pl(xs.length, 'a time', 'times')} of ${pl(xs.length, 'its', 'their')} own: ${(sl.minutes / xs.length).toFixed(1).replace('.0', '')} min each, changeovers included. Opened as a draft, ${pl(xs.length, 'it gets', 'each gets')} ${xs[0].minutes} min, back to back${used > sl.minutes ? `, which is ${used - sl.minutes} min more than the session has` : used < sl.minutes ? `, and ${sl.minutes - used} min stay free` : ''}.${asked(xs)}`); }
    if (clash.length) add('warn', `<b>${clash.length} ${pl(clash.length, 'talk starts', 'talks start')} before the one before ends:</b> ${clash.map((x) => `${x.start} ${short(x.code)}`).join(', ')}.`);
    if (tight.length) add('info', `<b>No changeover before ${tight.length} ${pl(tight.length, 'talk', 'talks')}</b> (${tight.map((x) => x.start).join(', ')}); elsewhere the plan leaves ${day.gap} min, as the planner does. Opened as a draft, these start right after the talk before.`);
  } else if (pkGrouped(l)) {
    const cnt = (b) => items.filter((x) => x.block === b.n).length, used = pkUsed(l).filter(cnt);
    const flash = used.filter((b) => items.filter((x) => x.block === b.n).every((x) => x.lightning)), reg = used.filter((b) => !flash.includes(b)).map(cnt), nLt = flash.reduce((a, b) => a + cnt(b), 0);
    const some = used.filter((b) => !flash.includes(b) && items.some((x) => x.block === b.n && x.lightning)), nSome = items.filter((x) => x.lightning && some.some((b) => b.n === x.block)).length;     // lightning talks inside a session of full talks
    const what = [reg.length ? `${reg.length} ${pl(reg.length, 'session', 'sessions')} of ${new Set(reg).size === 1 ? reg[0] : reg.join(', ')} talks` : '', nLt ? `${nLt} lightning ${pl(nLt, 'talk', 'talks')}` : ''].filter(Boolean).join(', plus ')
      + (nSome ? `; ${nSome} ${nLt ? 'more ' : ''}lightning ${pl(nSome, 'talk', 'talks')} in session${some.length > 1 ? 's' : ''} ${some.map((b) => b.n).join(', ')}` : '');
    add('info', `<b>Sessions without times:</b> ${what}. The list counts in the comparison and stands beside the day plans; with no times there is no day plan to open as a draft.`);
    used.filter((b) => /\b(?:light(?:e?n)ing|lighting(?=\s+talks?\b))\b/i.test(b.title || '') && !items.some((x) => x.block === b.n && x.lightning)).forEach((b) => add('warn',
      `<b>Session ${b.n} is headed \u201c${esc(b.title)}\u201d.</b> The list does not say which of its ${cnt(b)} ${pl(cnt(b), 'talk is a lightning talk', 'talks are lightning talks')}, so none is marked as one${flood.length ? ' there' : ': the list states no format for any talk'}.`));
    const st = pkSeats(m, pkRanked(m)), nF = flood.length, fulls = nF ? items.filter((x) => pkFull(l, x)) : items;       // no lightning talk on the list: every talk at full length
    if (st && fulls.length) {                // would it fit the day? the full talks at the planner's lengths, and what is left for the lightning talks
      const need = fulls.reduce((a, x) => a + talkFull(x.code) + st.gap, 0), pack = nF * st.ltm, left = st.room - need - pack, dur = (n) => `${Math.floor(n / 60)} h ${String(n % 60).padStart(2, '0')}`;
      const room = `The day (${st.day.start}\u2013${st.day.end}) has ${dur(st.room)} after the opening${st.breaks ? `, ${st.breaks} min of breaks taken off` : ', with no break planned yet'}`;
      if (nF) add(left < 0 ? 'warn' : 'info', `<b>The ${fulls.length} full talks take ${dur(need)}</b> at the lengths of the schedule draft, changeovers included, and the ${nF} lightning ${pl(nF, 'talk', 'talks')} ${pack} min, back to back at ${st.ltm} min each. ${room}. ${left < 0 ? `That is ${dur(-left)} more than the day holds.` : `That fits, with ${left} min to spare.`}`);
      else if (left < 0) {                   // more than a day: say how many of them one day takes
        let fit = 0, t = 0; for (const x of fulls) { if (t + talkFull(x.code) > st.room) break; t += talkFull(x.code) + st.gap; fit++; }
        add('info', `<b>At full length the ${fulls.length} talks take ${dur(need)}</b>, changeovers included, at the lengths of the schedule draft. ${room}: room for about ${fit} of them.`);
      }
    }
  } else add('info', '<b>A list without times.</b> It counts in the comparison; there is no day plan to open as a draft.');
  const bySp = new Map();
  items.forEach((x) => pkSub(x.code).speakers.forEach((c) => bySp.set(c, [...(bySp.get(c) || []), x])));
  const multi = [...bySp].filter(([, xs]) => xs.length > 1);
  if (multi.length) add('warn', multi.map(([c, xs]) => `<b>${esc(D.speakers[c]?.name || c)} speaks ${xs.length}\u00d7:</b> ${xs.map((x) => short(x.code)).join(', ')}`).join('; ') + '.');
  else add('ok', 'No speaker is on the list twice.');
  const ties = (x) => pkTies(pkSub(x.code));
  const own = items.filter((x) => x.own), mates = items.filter(pkCol), orgs = items.filter((x) => !x.own && ties(x).org.length), cols = items.filter((x) => !x.own && !pkCol(x) && !ties(x).org.length && ties(x).col.length);
  if (own.length) add('warn', `<b>${pl(own.length, 'Own talk', own.length + ' own talks')} on the list:</b> ${own.map((x) => short(x.code)).join(', ')}. ${S.pk.noOwn ? 'Such votes are left out of the count at the moment.' : 'The vote counts; a switch on the comparison leaves such votes out.'}`);
  if (mates.length) add('warn', `<b>${mates.length} ${pl(mates.length, 'talk', 'talks')} by ${esc(pkPoss(pkFirst(l.organizer.name)))} colleagues on the list:</b> ${mates.map((x) => `${short(x.code)} (${esc(speakerNames(pkSub(x.code)))})`).join(', ')}. ${S.pk.noCol ? 'Such votes are left out of the count at the moment.' : pl(mates.length, 'The vote counts', 'The votes count') + '; a switch on the comparison leaves such votes out.'}`);
  if (orgs.length) add('info', `<b>${orgs.length} ${pl(orgs.length, 'talk', 'talks')} by other organizers:</b> ${orgs.map((x) => `${short(x.code)} (${esc(ties(x).org.join(', '))})`).join(', ')}.`);
  if (cols.length) add('info', `<b>${cols.length} ${pl(cols.length, 'talk', 'talks')} by colleagues of ${mates.length ? 'other ' : ''}organizers:</b> ${cols.map((x) => `${short(x.code)} (${esc(ties(x).col.join(', '))})`).join(', ')}.`);
  if (!own.length && !mates.length && !orgs.length && !cols.length) add('ok', 'No talk by an organizer or an organizer\u2019s colleague.');
  const req = (x) => pkSub(x.code).requested_minutes;
  const less = items.filter((x) => !x.derived && x.minutes && req(x) && x.minutes < req(x)), more = items.filter((x) => !x.derived && x.minutes && req(x) && x.minutes > req(x));
  if (less.length) add('warn', `<b>${less.length} ${pl(less.length, 'talk gets', 'talks get')} less time than the speaker asked for:</b> ${less.map((x) => `${short(x.code)} (${x.minutes} instead of ${req(x)} min)`).join(', ')}.`);
  if (more.length) add('info', `<b>${more.length} ${pl(more.length, 'talk gets', 'talks get')} more time than the speaker asked for:</b> ${more.map((x) => `${short(x.code)} (${x.minutes} instead of ${req(x)} min)`).join(', ')}.`);
  const size = items.length, rk = (x) => m.rank.get(x.code);
  const far = items.filter((x) => rk(x) > 2 * size).sort((a, b) => rk(a) - rk(b)), unrated = items.filter((x) => !rk(x));
  add('info', `<b>${items.filter((x) => rk(x) <= size).length} of the ${size} are among the ${size} best reviewed.</b>${far.length ? ` Furthest from them: ${far.map((x) => `${short(x.code)} (#${rk(x)})`).join(', ')}.` : ''}${unrated.length ? ` No review score: ${unrated.map((x) => short(x.code)).join(', ')}.` : ''}`);
  if (m.N > 1) {
    const others = (x) => (m.by.get(x.code)?.picks || []).filter((p) => p !== l).length, alone = items.filter((x) => !others(x));
    add('info', `<b>${size - alone.length} of the ${size} are on another list too</b>, ${items.filter((x) => pkBand(x.code) === 'consensus').length} in the consensus.${alone.length ? ` On this list only: ${alone.slice(0, 8).map((x) => short(x.code)).join(', ')}${alone.length > 8 ? ` and ${alone.length - 8} more` : ''}.` : ''}`);
  }
  const loose = l.items.filter((x) => x.matched_by === 'content' && pkSub(x.code));
  if (loose.length) add('warn', `<b>${loose.length} ${pl(loose.length, 'title was', 'titles were')} paraphrased</b> and matched by what the talk is about (marked \u201csent as\u201d below). Worth a second look.`);
  if (l.unmatched.length) add('warn', `<b>${l.unmatched.length} ${pl(l.unmatched.length, 'line is', 'lines are')} no proposal of the track:</b> ${l.unmatched.map((u) => `\u201c${esc(u.as_sent.length > 70 ? u.as_sent.slice(0, 68) + '\u2026' : u.as_sent)}\u201d (${esc(u.reason)})`).join('; ')}. Not in the comparison.`);
  if (!loose.length && !l.unmatched.length) add('ok', 'Every line matched a proposal by its title.');
  const rej = items.filter((x) => ann(x.code).verdict === 'reject');
  if (rej.length) add('warn', `<b>${rej.length} ${pl(rej.length, 'talk carries', 'talks carry')} the verdict Reject:</b> ${rej.map((x) => short(x.code)).join(', ')}.`);
  return out.join('');
}
function pkOne(m, l) {
  const at = SCH.doc ? schCompute().at : null, day = SCH.doc?.day, i = m.L.indexOf(l), prev = m.L[i - 1], next = m.L[i + 1];
  const blank = { picks: [], off: [], alt: [], cell: {}, n: 0 };
  const sess = (n) => { const b = l.blocks.find((bb) => bb.n === n); return b?.title ? `session ${n} (${b.title})` : `session ${n}`; };
  const row = (x, extra = '', cls = '') => {
    const s = pkSub(x.code), r = m.by.get(x.code) || blank, th = themeDef(themeOf(x.code)), req = s.requested_minutes, fixed = x.counted === false;
    const late = day && x.start && x.minutes && hm(x.start) + x.minutes > hm(day.end);
    const a = pkNorm(x.as_sent), b = pkNorm(s.title), para = x.matched_by === 'content';
    const sent = x.as_sent && !['code', 'url'].includes(x.matched_by) && (para || !(a && (b.startsWith(a) || a.startsWith(b)))) ? `<div class="pk-sent">sent as: ${esc(x.as_sent)}${para ? ' <span class="pk-fl w" title="The title on the list is not the title of the proposal; it was matched by what the talk is about">matched by content</span>' : ''}</div>` : '';
    const len = x.minutes ? `<b>${x.minutes}\u2032</b>${x.lightning ? '<i>lightning</i>' : ''}${x.with?.length ? '<i>shared slot</i>' : ''}${req && req !== x.minutes ? `<i class="${x.minutes < req ? 'warn' : ''}" title="The speaker asked for ${req} min">asked ${req}\u2032</i>` : ''}` : '';
    const der = !x.derived ? '' : x.with.length ? `The list gives one time for ${x.slot.n} talks: ${x.slot.start}, ${x.slot.minutes} min. Start and length are the slot split evenly.`
      : `The list gives this talk no time: ${x.slot.n} talks share ${x.slot.start}\u2013${fmtT(hm(x.slot.start) + x.slot.minutes)}. Start and length are that time split evenly on the 5-minute grid, back to back.`;
    const more = `${x.with?.length ? `<span class="pk-fl" title="${esc('One slot on the list for: ' + [x.code, ...x.with].map((c) => pkSub(c)?.title || c).join(' + '))}">one slot with: ${esc(x.with.map((c) => { const t = pkSub(c)?.title || c; return t.length > 34 ? t.slice(0, 32) + '\u2026' : t; }).join(', '))}</span>` : ''}${x.reserve != null ? `<span class="pk-fl" title="${esc(`Named as the reserve of ${sess(x.reserve)}: it takes a full slot there when a talk falls out`)}">reserve for session ${esc(String(x.reserve))}</span>` : ''}${x.lightning && !x.minutes ? '<span class="pk-fl" title="Named as a lightning talk; the list gives no length">lightning talk</span>' : ''}`;
    return `<div class="pk-row pk-prow${cls}${fixed ? ' fix' : ''}${late ? ' late' : ''}${ann(x.code).verdict ? ' v-' + ann(x.code).verdict : ''}" data-pkc="${esc(x.code)}" ${late ? `title="Ends after the room closes (${day.end})"` : ''}>
      <span class="pk-time${x.derived ? ' der' : ''}" ${der ? `title="${esc(der)}"` : ''}>${x.start || ''}</span><span class="pk-len${x.derived ? ' der' : ''}" ${der ? `title="${esc(der)}"` : ''}>${len}</span>
      <div class="pk-main"><a class="pk-title" href="#/proposals/${esc(s.code)}" title="${esc(x.as_sent ? 'On the list as: ' + x.as_sent : '')}">${esc(s.title)}</a>
        <div class="pk-sub"><span class="pk-theme" style="--c:${th.color}">${esc(th.name)}</span><span class="pk-sp">${esc(speakerNames(s)) || 'speaker hidden by Pretalx'}</span>${x.own ? '<span class="pk-fl w">own talk</span>' : pkCol(x) ? `<span class="pk-fl w" title="${esc(`${l.organizer.name} works with a speaker of this talk`)}">a colleague\u2019s talk</span>` : ''}${fixed ? '<span class="pk-fl">part of every schedule, not a pick</span>' : pkFlags(m, s, x.own ? l.organizer.name : null)}${more}${extra}</div>${sent}${x.note ? `<div class="pk-sent">${esc(pkPoss(pkFirst(l.organizer.name)))} note: ${esc(x.note)}</div>` : ''}</div>
      <span class="pk-own" title="${x.own_score ? esc(`${pkPoss(l.organizer.name)} own score, as written on the list`) : ''}">${x.own_score ? esc(x.own_score) : ''}</span>
      ${pkMean(m, s)}${fixed ? '<span></span><span></span><span></span>' : `<span class="pk-dots">${pkDots(m, r)}</span><span class="pk-n"><b>${r.n}</b>/${m.N}</span>${pkVerdict(x.code)}`}${pkSlot(x.code, at)}</div>`;
  };
  const items = l.items.filter((x) => pkSub(x.code)), gone = l.items.length - items.length;
  const link = (code) => `<a href="#/proposals/${esc(code)}">${esc(pkSub(code).title)}</a>`;
  const plain = { start: null, counted: true, matched_by: 'title', lightning: false, derived: false, with: [], reserve: null, slot: null, own_score: null, note: '' };
  const named = l.alternates.filter((a) => pkSub(a.code)), asides = named.filter((a) => a.aside);        // in brackets on the list: named, not picked
  const reserves = named.filter((a) => !a.aside && a.block != null), swaps = named.filter((a) => !a.aside && a.block == null);
  const asideRow = (a) => row({ ...plain, ...a, minutes: null }, '<span class="pk-fl" title="The list has this line in brackets: the talk is named, and not picked">in brackets on the list: not counted as a pick</span>', ' aside');
  const resRow = (a) => {              // the reserve of a session: a pointer when the talk is on the list anyway, a row of its own when it is not
    const it = a.picked && items.find((x) => x.code === a.code);
    if (!it) return row({ ...plain, ...a }, '<span class="pk-fl">reserve for this session, not counted as a pick</span>');
    return `<div class="pk-row pk-prow res" data-pkc="${esc(a.code)}"><span class="pk-time"></span><span class="pk-len">${a.minutes ? `<b>${a.minutes}\u2032</b>` : ''}</span><em><b>Reserve</b> for this session: ${link(a.code)}<span class="faint"> \u00b7 otherwise ${it.lightning ? 'a lightning talk' : 'on the list'}${it.start ? ` (${it.start})` : ''}</span></em></div>`;
  };
  const lostRow = (u) => `<div class="pk-row pk-prow pause lost"><span class="pk-time">${u.start || ''}</span><span class="pk-len">${u.minutes ? `<b>${u.minutes}\u2032</b>` : ''}</span><em><span class="pk-fl w">no proposal</span> ${esc(u.as_sent)}<span class="faint"> \u00b7 ${esc(u.reason)}</span></em></div>`;
  let body = '', loose, apart;        // loose: lines without a proposal and without a place, listed after the plan; apart: talks in brackets outside the sessions
  {
    const lines = !l.timed ? items.map((x) => ({ x }))            // no times: the order of the list, under its sessions
      : [...items.map((x) => ({ t: hm(x.start), x })), ...l.other.map((o) => ({ t: hm(o.start), o })), ...pkLostAt(l).map((u) => ({ t: hm(u.start), u }))].sort((a, b) => a.t - b.t);
    const last = new Map(); lines.forEach((ln, i) => { if (ln.x || ln.u) last.set((ln.x || ln.u).block, i); });
    loose = l.unmatched.filter((u) => !pkLostAt(l).includes(u) && !(u.block != null && last.has(u.block)));
    let block;
    const sess = (n) => {            // the band that opens a session
      if (n === block) return '';
      block = n; const b = l.blocks.find((bb) => bb.n === n);
      return b ? `<div class="pk-band sess"><b>${esc(b.title || 'Session ' + b.n)}</b>${b.start ? `<span class="muted small">${b.start}${b.end ? '\u2013' + b.end : ''}</span>` : ''}<span class="n">${((k) => `${k} talk${k === 1 ? '' : 's'}`)(items.filter((y) => y.block === n && y.counted).length)}</span></div>` : '';
    };
    lines.forEach(({ x, o, u }, i) => {
      if (o) {
        const first = o.kind === 'repeat' && pkSub(o.code) ? items.find((y) => y.code === o.code) : null;
        body += `<div class="pk-row pk-prow pause${first ? ' rep' : ''}"><span class="pk-time">${o.start}</span><span class="pk-len"><b>${o.minutes}\u2032</b></span><em>${first ? `<span class="pk-fl w">on the list twice</span> ${link(o.code)} stands here a second time${first.start ? ` (first: ${first.start})` : ''}. One vote; this slot is open.` : esc(pkOther(l, o))}</em></div>`;
        return;
      }
      const n = (x || u).block;
      body += sess(n) + (x ? row(x) : lostRow(u));
      if (last.get(n) === i) body += pkLost(l, n).map(lostRow).join('') + reserves.filter((a) => a.block === n).map(resRow).join('') + (n == null ? '' : asides.filter((a) => a.block === n).map(asideRow).join(''));
    });
    body += reserves.filter((a) => !last.has(a.block)).map(resRow).join('');
    apart = asides.filter((a) => a.block == null || !last.has(a.block)).map(asideRow).join('');        // in brackets, and in no session that has a line
  }
  const alts = swaps.map((a) => row({ ...plain, ...a }, a.for && pkSub(a.for) ? `<span class="pk-fl">instead of: ${esc(pkSub(a.for).title.slice(0, 50))}</span>` : '')).join('');
  const head = `<div class="pk-row pk-prow pk-headrow"><span class="l">${l.timed ? 'Start' : ''}</span><span class="l">${l.timed ? 'Length' : ''}</span><span class="l">Proposal</span><span title="The organizer\u2019s own score, as written on the list">Own</span><span title="Average review score">Review</span>
    <span class="pk-dots">${m.L.map((x) => `<a class="pk-ini${x === l ? ' me' : ''}" href="#/picks/${esc(x.id)}" title="${esc(pkPoss(x.organizer.name) + ' list')}">${esc(initials(x.organizer.name))}</a>`).join('')}</span><span>Picks</span><span>Verdict</span><span title="Start time in the schedule draft">Draft</span></div>`;
  const nav = (x, arrow) => (x ? `<a class="btn sm ghost" href="#/picks/${esc(x.id)}" title="${esc(pkPoss(x.organizer.name) + ' list')}">${arrow === '<' ? '\u2039 ' : ''}${esc(pkFirst(x.organizer.name))}${arrow === '>' ? ' \u203a' : ''}</a>` : '');
  return `<div class="pk-onehead"><a class="btn sm ghost" href="#/picks">\u2190 All lists</a>
      <span class="muted">${[l.received ? 'received ' + fmtDay(l.received) : '', `${l.n} talk${l.n === 1 ? '' : 's'}`, swaps.length ? `${swaps.length} alternate${swaps.length > 1 ? 's' : ''}` : '', reserves.length ? `${reserves.length} reserve${reserves.length > 1 ? 's' : ''}` : '', asides.length ? `${asides.length} in brackets` : '', l.timed ? `day plan ${l.day.start}\u2013${l.day.end}` : pkGrouped(l) ? `${pkUsed(l).length} sessions, no times` : 'no times', l.organizer.known ? '' : 'not on the organizers list'].filter(Boolean).join(' \u00b7 ')}</span>
      <span class="pk-nav">${nav(prev, '<')}${nav(next, '>')}${l.timed ? `<button class="btn sm primary" data-pkplan="${esc(l.id)}" title="Replace the schedule draft with this plan: sessions, breaks, talk lengths. Undo brings the current draft back.">Open as schedule draft</button>` : ''}</span></div>
    ${l.note ? `<p class="pk-note"><b>${esc(pkPoss(pkFirst(l.organizer.name)))} note:</b> ${esc(l.note)}</p>` : ''}
    ${(l.decisions || []).length ? `<div class="pk-note dec" title="Where this page departs from the text as sent: a question the text left open, answered afterwards"><b>Decided after the list came in</b><ul>${l.decisions.map((x) => `<li>${esc(x.text)}${x.by || x.date ? ` <span>${esc([x.by, x.date ? fmtDay(x.date) : ''].filter(Boolean).join(', '))}</span>` : ''}</li>`).join('')}</ul></div>` : ''}
    <ul class="pk-checks">${pkChecks(m, l)}</ul>
    <div class="pk-lad one${l.timed ? '' : ' notime'}" style="--dots:${m.N * 19}px">${head}${body}
      ${alts ? `<div class="pk-band sess"><b>Alternates</b><span class="muted small">named as a swap; not counted as picks</span></div>${alts}` : ''}
      ${apart ? `<div class="pk-band sess"><b>In brackets</b><span class="muted small">named on the list, not picked</span></div>${apart}` : ''}</div>
    ${gone ? `<p class="pj-warn">${gone} line${gone > 1 ? 's point' : ' points'} at a proposal that is no longer in this track.</p>` : ''}
    ${loose.length ? `<div class="panel pk-un"><h3>Lines without a proposal</h3><ul>${loose.map((u) => `<li><b>${esc(u.as_sent)}</b> <span class="muted">${esc(u.reason)}</span></li>`).join('')}</ul></div>` : ''}
    ${l.text ? `<details class="pk-text"><summary>The list as ${esc(pkFirst(l.organizer.name))} sent it</summary><pre>${esc(l.text)}</pre></details>` : ''}`;
}

/* ---------- entry points ---------- */
function renderPicks(focus) {
  const m = pkM(), one = focus ? m.L.find((l) => l.id === focus || l.organizer.id === focus) : null;
  const moved = (focus || null) !== PK.focus;
  PK.focus = focus || null;
  $('#pk-search').hidden = !!one || !m.N;
  $('#pk-title').textContent = one ? `${pkPoss(one.organizer.name)} list` : 'Picks';
  if (!m.N) {
    const V = m.V;
    $('#picks').innerHTML = `<div class="empty"><div class="big">\ud83d\uddf3\ufe0f</div>No lists yet.<br><span class="small">Every organizer names the ${V.asked} proposals they want in the final schedule. A list arrives as plain text and is read in with <code>enrichment/picks_intake.py</code> (see the README).</span>
      ${V.waiting.length ? `<p class="small">Waiting for: ${esc(V.waiting.map((o) => o.name).join(', '))}</p>` : ''}${(V.warnings || []).map((w) => `<p class="pj-warn">\u26a0 ${esc(w)}</p>`).join('')}</div>`;
    return;
  }
  $('#picks').innerHTML = one ? pkOne(m, one) : pkCompare(m);
  if (moved) $('#view-picks').scrollTop = 0;
}
function pkRefresh() { if (S.tab !== 'picks') return; const el = $('#view-picks'), y = el.scrollTop; renderPicks(PK.focus); el.scrollTop = y; }
function pkEverywhere() { refreshAfterAnn(); pkRefresh(); }       // a verdict or the consensus rule changed: lists, filters and badges elsewhere follow
async function pkAcceptConsensus() {
  const m = pkM(), codes = pkRanked(m).filter((r) => pkBand(r.code) === 'consensus' && !ann(r.code).verdict).map((r) => r.code);
  if (!codes.length) return;
  let ok = 0;
  for (const c of codes) if (await saveAnn(c, { verdict: 'accept' })) ok++;
  pkEverywhere();
  toast(`Accepted ${ok} consensus talk${ok === 1 ? '' : 's'}`, { label: 'Undo', fn: async () => { for (const c of codes) await saveAnn(c, { verdict: null }); pkEverywhere(); toast('Those verdicts are cleared again'); } });
}

/* ---------- events ---------- */
document.addEventListener('click', async (e) => {
  const t = e.target;
  if (!(t instanceof Element) || !t.closest('#view-picks')) return;
  let el;
  if ((el = t.closest('[data-pkv]'))) { const code = el.dataset.code, v = el.dataset.pkv; await saveAnn(code, { verdict: ann(code).verdict === v ? null : v }); pkEverywhere(); return; }
  if ((el = t.closest('[data-pkf]'))) { S.pk.f = S.pk.f === el.dataset.pkf ? null : el.dataset.pkf; LS.set('pkview', S.pk); pkRefresh(); return; }
  if ((el = t.closest('[data-pkk]'))) {
    e.preventDefault();
    const m = pkM(), d = +el.dataset.pkk, k = d ? Math.max(2, Math.min(m.N, m.K + d)) : null;
    S.pk.k = k === Math.max(2, Math.floor(m.N / 2) + 1) ? null : k;      // the majority is the default, not a choice to remember
    LS.set('pkview', S.pk); pkEverywhere(); return;
  }
  if ((el = t.closest('[data-pkmore]'))) { PK.open[el.dataset.pkmore] = !PK.open[el.dataset.pkmore]; pkRefresh(); return; }
  if (t.closest('[data-pkaccept]')) return pkAcceptConsensus();
  if ((el = t.closest('[data-pkplan]'))) return pkLoadPlan(el.dataset.pkplan);
});
document.addEventListener('change', (e) => {
  if (e.target.id !== 'pk-noown' && e.target.id !== 'pk-nocol') return;
  S.pk[e.target.id === 'pk-noown' ? 'noOwn' : 'noCol'] = e.target.checked; LS.set('pkview', S.pk); pkEverywhere();
});
document.addEventListener('mouseover', (e) => {       // the same talk in the other day plans
  const el = e.target instanceof Element ? e.target.closest('.pk-plans [data-pkc]') : null, code = el?.dataset.pkc || null;
  if (code === PK.hl) return;
  PK.hl = code;
  $$('.pk-plans .hl').forEach((x) => x.classList.remove('hl'));
  if (code) $$(`.pk-plans [data-pkc="${CSS.escape(code)}"]`).forEach((x) => x.classList.add('hl'));
});
$('#pkq').addEventListener('input', () => { clearTimeout(PK._qt); PK._qt = setTimeout(pkRefresh, 120); });
