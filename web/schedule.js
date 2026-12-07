/* Schedule tab: plan the devroom day in thematic sessions.
   The draft is stored on this VM only (POST /api/schedule); nothing is sent to Pretalx. */
'use strict';

const SCH = {
  doc: null, version: 0, updated_at: null, is_default: true,
  undo: [], redo: [], saveT: null, saving: false, unsaved: false, error: null,
  mode: LS.get('schmode', 'plan'),
  pool: LS.get('schpool', { f: 'active', collapsed: {} }), pq: '',
  showEmpty: LS.get('schempty', true), drag: null, settings: false,
};
const VORD = { accept: 0, maybe: 1, none: 2, reject: 3 };
const hm = (s) => { const [h, m] = String(s || '0:0').split(':').map(Number); return h * 60 + m; };
const fmtT = (m) => `${String(Math.floor(m / 60) % 24).padStart(2, '0')}:${String(((m % 60) + 60) % 60).padStart(2, '0')}`;
const UNSORTED = { id: null, name: 'Unsorted', color: '#94a3b8', order: 999 };
function subMap() { if (subMap._d !== D) { subMap._m = new Map(D.submissions.map((s) => [s.code, s])); subMap._d = D; } return subMap._m; }
function themeMap() { if (themeMap._d !== D) { themeMap._m = Object.fromEntries((D.themes || []).map((t) => [t.id, t])); themeMap._d = D; } return themeMap._m; }
const themeDef = (id) => themeMap()[id] || UNSORTED;
const themeOf = (code) => (SCH.doc?.themes || {})[code] || subMap().get(code)?.theme || null;
const rankOf = (code) => subMap().get(code)?.theme_rank ?? 999;
const verdictOf = (code) => ann(code).verdict || 'none';
const isOut = (s) => ann(s.code).verdict === 'reject' || ['withdrawn', 'rejected', 'canceled'].includes(s.state);
const blocks = () => SCH.doc.items.filter((i) => i.kind === 'block');
const blockColor = (b) => themeDef(b.themes?.[0]).color;
/* A lightning session: every talk has the day's lightning length and the talks follow each other without a changeover.
   The usual changeover comes before its first talk and after its last. */
const LT_TITLE = /^\W*light(?:e)?ning\s+(?:talks?|round|block|session|demos?)\b/i;       // a session named so is one, until its menu says otherwise
const ltMin = () => SCH.doc?.day.lightning_minutes || 5;
const ltBlock = (code) => SCH.doc?.items.find((it) => it.kind === 'block' && it.lightning && it.talks.includes(code)) || null;
const ltAny = () => !!SCH.doc?.items.some((it) => it.kind === 'block' && it.lightning);
function talkFull(code) {        // the length of a talk in a session of full talks
  const d = SCH.doc, s = subMap().get(code);
  return d.minutes[code] ?? themeDef(themeOf(code)).default_minutes ?? s?.requested_minutes ?? d.day.default_minutes;
}
const talkMin = (code, lt = !!ltBlock(code)) => (lt ? ltMin() : talkFull(code));
function scheduledMap() {
  const m = new Map();
  for (const it of SCH.doc?.items || []) if (it.kind === 'block') it.talks.forEach((c, i) => m.set(c, { it, i }));
  return m;
}
function speakersOf(s) {
  const ps = s.speakers.map((c) => D.speakers[c]).filter(Boolean).map((p) => ({ name: p.name, company: company(p) }));
  return [...ps, ...(s.research || []).map((r) => ({ name: r.name, company: r.company }))];
}
const spText = (s, withCo = true) => speakersOf(s).map((p) => p.name + (withCo && p.company ? ` (${p.company})` : '')).join(', ') || (s.hidden_speakers ? 'speaker hidden by Pretalx' : '');
function candSort(a, b) {
  return VORD[verdictOf(a.code)] - VORD[verdictOf(b.code)] || (ann(b.code).starred - ann(a.code).starred)
    || (typeof pkN === 'function' ? pkN(b.code) - pkN(a.code) : 0)      // then the talks more organizers picked
    || (avgScore(b) ?? -1) - (avgScore(a) ?? -1) || themeDef(a.theme).order - themeDef(b.theme).order || rankOf(a.code) - rankOf(b.code);
}

/* ---- time model: sessions are packed back-to-back from the day start ---- */
function schCompute() {
  const d = SCH.doc, day = d.day; let t = hm(day.start), prevTalk = false;
  const items = [], at = new Map();
  for (const it of d.items) {
    if (it.kind === 'break') { items.push({ it, start: t, end: t + it.minutes }); t += it.minutes; prevTalk = false; continue; }
    const slots = [], n = Math.max(it.capacity, it.talks.length), lt = !!it.lightning;
    for (let i = 0; i < n; i++) {
      const code = it.talks[i] || null, dur = lt ? ltMin() : code ? talkFull(code) : day.default_minutes;
      const flush = prevTalk && (lt ? i > 0 : !!code && (d.flush || []).includes(code));      // starts right after the previous talk: inside a lightning session, or switched on for this talk
      if (prevTalk && !flush) t += day.gap;
      const sl = { code, start: t, end: t + dur, dur, idx: i, prev: prevTalk, flush, lt }; slots.push(sl);
      if (code) at.set(code, { ...sl, it });
      t += dur; prevTalk = true;
    }
    items.push({ it, start: slots[0]?.start ?? t, end: slots.length ? slots[slots.length - 1].end : t, slots });
  }
  return { items, at, start: hm(day.start), end: hm(day.end), last: t };
}
function nowMinutes() {
  if (!SCH.doc) return null;
  const p = Object.fromEntries(new Intl.DateTimeFormat('en-CA', { timeZone: 'Europe/Brussels', year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' })
    .formatToParts(new Date()).map((x) => [x.type, x.value]));
  return `${p.year}-${p.month}-${p.day}` === SCH.doc.day.date ? +p.hour * 60 + +p.minute : null;
}
function schInfo(code) { return SCH.doc ? schCompute().at.get(code) || null : null; }

/* ---- editing, undo, saving ---- */
function newId() { return 'b' + Math.random().toString(36).slice(2, 8); }
function normalize(d) {
  const sm = subMap(), seen = new Set(), packed = new Set();
  d.minutes = d.minutes || {};
  for (const it of d.items) if (it.kind === 'block') {
    it.talks = it.talks.filter((c) => sm.has(c) && !seen.has(c) && seen.add(c));
    it.themes = it.themes || [];
    it.capacity = Math.max(it.capacity || 0, it.talks.length);
    if (typeof it.lightning !== 'boolean' && LT_TITLE.test(it.title || '')) it.lightning = true;      // named "Lightning talks", and its menu has not said otherwise
    if (it.lightning) for (const c of it.talks) { packed.add(c); delete d.minutes[c]; }               // one length for all of them: a length of its own goes
  }
  d.flush = (d.flush || []).filter((c) => seen.has(c) && !packed.has(c));     // "no changeover before this talk" goes when the talk leaves the day, or joins a lightning session
}
function schEdit(fn, { quiet = false } = {}) {
  const before = JSON.stringify(SCH.doc);
  fn(SCH.doc); normalize(SCH.doc);
  if (JSON.stringify(SCH.doc) === before) return;
  SCH.undo.push(before); if (SCH.undo.length > 150) SCH.undo.shift(); SCH.redo = [];
  schQueueSave(); if (!quiet) renderSchedule();
}
function schUndo(redo = false) {
  const from = redo ? SCH.redo : SCH.undo, to = redo ? SCH.undo : SCH.redo;
  if (!from.length) return toast(redo ? 'Nothing to redo' : 'Nothing to undo');
  to.push(JSON.stringify(SCH.doc)); SCH.doc = JSON.parse(from.pop()); normalize(SCH.doc);
  schQueueSave(); renderSchedule(); toast(redo ? 'Redone' : 'Undone');
}
function schQueueSave() { SCH.unsaved = true; clearTimeout(SCH.saveT); SCH.saveT = setTimeout(schSave, 350); schSaveState(); }
async function schSave() {
  if (SCH.saving) { schQueueSave(); return; }
  SCH.saving = true; schSaveState();
  try {
    const r = await fetch('/api/schedule', { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Requested-With': 'track-browser' },
      body: JSON.stringify({ doc: SCH.doc, base_version: SCH.version }) });
    const j = await r.json().catch(() => ({}));
    if (r.status === 409) { Object.assign(SCH, { doc: j.doc, version: j.version, updated_at: j.updated_at, unsaved: false, error: null }); normalize(SCH.doc); toast('Someone else changed the schedule at the same time. Showing their version'); renderSchedule(); }
    else if (r.status === 400) { SCH.error = j.error || 'rejected'; SCH.unsaved = true; }  // retrying would fail again
    else if (!r.ok) throw new Error(j.error || r.statusText);
    else Object.assign(SCH, { version: j.version, updated_at: j.updated_at, unsaved: false, error: null, is_default: false });
  } catch (e) { SCH.error = String(e.message || e); clearTimeout(SCH.saveT); SCH.saveT = setTimeout(schSave, 4000); }
  SCH.saving = false; schSaveState();
}
function schSaveState() {
  const el = $('#sch-save'); if (!el) return;
  el.className = 'save-state' + (SCH.error ? ' bad' : '');
  el.textContent = SCH.error ? `Not saved (${SCH.error}), retrying…` : SCH.saving || SCH.unsaved ? 'Saving…' : SCH.updated_at ? 'Saved' : 'Draft not saved yet';
  el.title = SCH.updated_at ? `Saved ${fmtDate(SCH.updated_at)} · version ${SCH.version} · stored on this VM only` : '';
  $('#sch-undo') && ($('#sch-undo').disabled = !SCH.undo.length);
  $('#sch-redo') && ($('#sch-redo').disabled = !SCH.redo.length);
}
async function loadSchedule() {
  if (SCH.doc && (SCH.unsaved || SCH.saving)) { if (S.tab === 'schedule') renderSchedule(); return; }  // don't clobber pending edits
  const j = await api('/api/schedule');
  Object.assign(SCH, { doc: j.doc, version: j.version, updated_at: j.updated_at, is_default: j.is_default });
  normalize(SCH.doc);
  updateSchCount();
  if (S.tab === 'schedule') renderSchedule();
  if (S.tab === 'picks' && typeof pkRefresh === 'function') pkRefresh();
  if (S.tab === 'proposals' && S.sel) { const sc = $('#detail').scrollTop; renderDetail(); $('#detail').scrollTop = sc; }
}
function updateSchCount() {
  const n = SCH.doc ? blocks().reduce((a, b) => a + b.talks.filter((c) => themeOf(c) !== 'opening').length, 0) : 0;
  $('#tab-count-schedule').textContent = n || '';
}

/* ---- placing talks ---- */
function insertPos(b, code) {
  const t = themeOf(code), r = rankOf(code);
  const same = b.talks.map((c, i) => [c, i]).filter(([c]) => themeOf(c) === t);
  if (same.length) { const before = same.filter(([c]) => rankOf(c) <= r); return before.length ? before[before.length - 1][1] + 1 : same[0][1]; }
  const tp = b.themes.indexOf(t);
  if (tp >= 0) { const i = b.talks.findIndex((c) => b.themes.indexOf(themeOf(c)) > tp || b.themes.indexOf(themeOf(c)) < 0); if (i >= 0) return i; }
  return b.talks.length;
}
function homeBlock(d, code, create = true) {
  const t = themeOf(code), bs = d.items.filter((i) => i.kind === 'block');
  const homes = bs.filter((b) => t && !b.lightning && b.themes.includes(t));
  let b = homes.find((x) => x.talks.length < x.capacity) || homes[0];
  if (!b && create) {
    b = { id: newId(), kind: 'block', title: t ? themeDef(t).name : 'New session', themes: t ? [t] : [], capacity: 0, talks: [] };
    d.items.push(b);
  }
  return b;
}
function detach(d, code) {
  for (const it of d.items) if (it.kind === 'block') { const i = it.talks.indexOf(code); if (i >= 0) { it.talks.splice(i, 1); return { it, i }; } }
  return null;
}
function addTalk(code, bid = null, pos = null) {
  const s = subMap().get(code); if (!s) return;
  let where = '';
  schEdit((d) => {
    const from = detach(d, code);
    const b = bid ? d.items.find((x) => x.id === bid) : homeBlock(d, code);
    let p = pos ?? insertPos(b, code);
    if (from && from.it === b && from.i < p) p--;
    b.talks.splice(Math.max(0, Math.min(p, b.talks.length)), 0, code);
    where = b.title || 'session';
  });
  const inf = schInfo(code);
  if (inf) toast(`Scheduled ${fmtT(inf.start)}–${fmtT(inf.end)} in “${where}”`);
}
function removeTalk(code) { schEdit((d) => { detach(d, code); }); }
function moveTalk(code, dir) {
  schEdit((d) => {
    const bs = d.items.filter((i) => i.kind === 'block'), bi = bs.findIndex((b) => b.talks.includes(code)); if (bi < 0) return;
    const b = bs[bi], i = b.talks.indexOf(code), j = i + dir;
    if (j >= 0 && j < b.talks.length) { [b.talks[i], b.talks[j]] = [b.talks[j], b.talks[i]]; return; }
    const nb = bs[bi + dir]; if (!nb) return;
    b.talks.splice(i, 1);
    if (dir < 0) nb.talks.push(code); else nb.talks.unshift(code);
  });
}
function tidy(d) {
  const bs = d.items.filter((i) => i.kind === 'block');
  for (const b of bs) for (const c of [...b.talks]) {
    const t = themeOf(c); if (!t || b.lightning || b.themes.includes(t)) continue;       // a lightning session keeps its talks, whatever their themes
    const homes = bs.filter((x) => !x.lightning && x.themes.includes(t)); if (!homes.length) continue;
    const h = homes.find((x) => x.talks.length < x.capacity) || homes[0];
    b.talks.splice(b.talks.indexOf(c), 1); h.talks.push(c);
  }
  const tpos = (b, c) => { const p = b.themes.indexOf(themeOf(c)); return p < 0 ? 99 : p; };
  for (const b of bs) if (!b.lightning) b.talks.sort((x, y) => tpos(b, x) - tpos(b, y) || rankOf(x) - rankOf(y));
}
async function arrange(kind) {
  closePop();
  const sm = scheduledMap();
  if (kind === 'tidy') { schEdit(tidy); toast('Talks grouped by theme and ordered so related topics are back-to-back'); }
  if (kind === 'accepted') {
    const todo = D.submissions.filter((s) => verdictOf(s.code) === 'accept' && !sm.has(s.code)).sort(candSort);
    if (!todo.length) return toast('No unscheduled accepted proposals. Mark talks “Accept” in Proposals first');
    schEdit((d) => { for (const s of todo) { const b = homeBlock(d, s.code); b.talks.splice(insertPos(b, s.code), 0, s.code); } });
    toast(`Added ${todo.length} accepted talk${todo.length > 1 ? 's' : ''} to their theme sessions`);
  }
  if (kind === 'maybes') {
    let n = 0;
    schEdit((d) => {
      const used = new Set(scheduledMap().keys());
      for (const b of d.items.filter((i) => i.kind === 'block')) {
        while (b.talks.length < b.capacity) {
          const c = D.submissions.filter((s) => verdictOf(s.code) === 'maybe' && !used.has(s.code) && b.themes.includes(themeOf(s.code))).sort(candSort)[0];
          if (!c) break; b.talks.splice(insertPos(b, c.code), 0, c.code); used.add(c.code); n++;
        }
      }
    });
    toast(n ? `Filled ${n} empty slot${n > 1 ? 's' : ''} with “maybe” talks` : 'No matching “maybe” talks for the empty slots');
  }
  if (kind === 'clear') { if (!confirm('Remove all talks from the day? Sessions and breaks stay. You can undo this.')) return; schEdit((d) => { for (const b of d.items) if (b.kind === 'block') b.talks = b.talks.filter((c) => themeOf(c) === 'opening'); }); }
  if (kind === 'reset') {
    if (!confirm('Replace the whole plan with the default skeleton (theme sessions, empty slots)? You can undo this.')) return;
    const j = await api('/api/schedule?default=1');
    schEdit((d) => { Object.keys(d).forEach((k) => delete d[k]); Object.assign(d, j.doc); });
  }
}

/* ---- rendering ---- */
function renderSchedule() {
  if (!SCH.doc) { $('#sch-body').innerHTML = '<div class="empty">Loading…</div>'; return; }
  const C = schCompute(), d = SCH.doc, day = d.day, now = nowMinutes();
  const dt = new Date(day.date + 'T12:00:00');
  $('#sch-dayline').innerHTML = `<span class="cal"><b>${dt.toLocaleDateString('en-GB', { month: 'short' }).toUpperCase()}</b>${dt.getDate()}</span>
    <span class="day-txt"><b>${dt.toLocaleDateString('en-GB', { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' })}</b>
    <span class="muted">${day.start}–${day.end} · ${esc(day.room || 'room TBA')} · ${day.gap} min changeover${ltAny() ? ` · lightning talks ${ltMin()} min, back to back` : ''}</span></span><span class="edit">${SCH.settings ? 'Done' : 'Edit'}</span>`;
  $('#sch-settings').hidden = !SCH.settings;
  if (SCH.settings) renderSchSettings();
  $$('#sch-mode button').forEach((b) => b.classList.toggle('on', b.dataset.smode === SCH.mode));
  renderSchStats(C, now); renderMinimap(C, now);
  $('#sch-body').innerHTML = SCH.mode === 'program' ? programHtml(C) : planHtml(C, now);
  renderPool(); schSaveState(); updateSchCount();
}
function renderSchSettings() {
  const d = SCH.doc.day, opt = (vals, cur, fmt = (v) => v + ' min') => vals.map((v) => `<option value="${v}" ${v === cur ? 'selected' : ''}>${fmt(v)}</option>`).join('');
  $('#sch-settings').innerHTML = `<label>Date<input type="date" data-day="date" value="${esc(d.date)}"></label>
    <label>Room opens<input type="time" step="300" data-day="start" value="${esc(d.start)}"></label>
    <label>Room closes<input type="time" step="300" data-day="end" value="${esc(d.end)}"></label>
    <label>Changeover<select data-day="gap">${opt([0, 5, 10, 15], d.gap)}</select></label>
    <label>Empty slot length<select data-day="default_minutes">${opt([10, 15, 20, 25, 30, 40, 45, 50], d.default_minutes)}</select></label>
    <label title="Every talk of a lightning session has this length. The talks follow each other without a changeover.">Lightning talk<select data-day="lightning_minutes">${opt([...new Set([5, 10, 15, ltMin()])].sort((a, b) => a - b), ltMin())}</select></label>
    <label class="grow">Room<input type="text" data-day="room" maxlength="80" placeholder="e.g. UB2.252A (Lameere)" value="${esc(d.room)}"></label>
    <p class="muted small">FOSDEM publishes rooms and hours with the overall schedule (7 Dec). Talk lengths default to what the speaker asked for in their notes (CfP: 10 / 20 / 40 min), otherwise the empty slot length.
      A session becomes a lightning session in its ⋯ menu, or by the name “Lightning talks”: its talks all have the lightning length and run back to back, with the changeover only before the first and after the last.</p>`;
}
function renderSchStats(C, now) {
  const sc = [...C.at.keys()], talks = sc.filter((c) => themeOf(c) !== 'opening');
  const empty = C.items.reduce((a, x) => a + (x.slots || []).filter((s) => !s.code).length, 0);
  const over = C.last - C.end, v = { accept: 0, maybe: 0, none: 0, reject: 0 };
  talks.forEach((c) => v[verdictOf(c)]++);
  const warn = schWarnings(C);
  $('#sch-stats').innerHTML = `
    <div class="sst"><b>${talks.length}</b><span>talks</span></div>
    <div class="sst"><b>${empty}</b><span>empty slots</span></div>
    <div class="sst ${over > 0 ? 'bad' : ''}"><b>${over > 0 ? '+' + mins(over) : mins(-over)}</b><span>${over > 0 ? 'past closing' : 'unplanned'}</span></div>
    <div class="sst"><b>${fmtT(C.last)}</b><span>last talk ends</span></div>
    <div class="sst verdicts" title="Your verdicts for scheduled talks"><span class="badge accept">✓ ${v.accept}</span><span class="badge maybe">~ ${v.maybe}</span><span class="badge">? ${v.none}</span>${v.reject ? `<span class="badge reject">✕ ${v.reject}</span>` : ''}</div>
    ${warn.length ? `<details class="warns" ${SCH.warnOpen ? 'open' : ''} ontoggle="SCH.warnOpen=this.open"><summary>⚠ ${warn.length} thing${warn.length > 1 ? 's' : ''} to check</summary><ul>${warn.map((w) => `<li>${w}</li>`).join('')}</ul></details>` : '<div class="sst ok">✓ no conflicts</div>'}
    ${now != null ? '<div class="sst live"><span class="live-dot"></span>live today</div>' : ''}`;
}
function schWarnings(C) {
  const out = [], bySpeaker = new Map(), cut = [];
  for (const [code, x] of C.at) {
    const s = subMap().get(code); if (!s) continue;
    if (verdictOf(code) === 'reject') out.push(`<a href="#/proposals/${code}">${esc(s.title)}</a> is scheduled but your verdict is <b>reject</b>`);
    if (['withdrawn', 'canceled', 'rejected'].includes(s.state)) out.push(`<a href="#/proposals/${code}">${esc(s.title)}</a> is <b>${esc(s.state)}</b> in Pretalx`);
    if (s.requested_minutes && x.dur < s.requested_minutes) { if (x.lt) cut.push(s); else out.push(`<a href="#/proposals/${code}">${esc(s.title)}</a> gets ${x.dur} min but asked for ${s.requested_minutes}`); }
    if (themeOf(code) !== 'opening') for (const p of speakersOf(s)) { if (!bySpeaker.has(p.name)) bySpeaker.set(p.name, []); bySpeaker.get(p.name).push(x); }      // whoever opens the room may speak later too
  }
  if (cut.length) out.push(`${cut.length} lightning talk${cut.length > 1 ? 's get' : ' gets'} ${ltMin()} min where the speaker asked for more: ${cut.map((s) => `<a href="#/proposals/${s.code}">${esc(s.title)}</a> (${s.requested_minutes})`).join(', ')}`);
  for (const [name, xs] of bySpeaker) if (xs.length > 1) out.push(`${esc(name)} speaks ${xs.length}× (${xs.map((x) => fmtT(x.start) + (x.lt ? ' lightning' : '')).join(', ')})`);
  if (typeof pkWarnings === 'function') out.push(...pkWarnings(C));
  if (C.last > C.end) out.push(`The day runs ${mins(C.last - C.end)} past closing time (${SCH.doc.day.end}). Remove empty slots or shorten talks`);
  return out;
}
function renderMinimap(C, now) {
  const a = C.start, b = Math.max(C.end, C.last), span = Math.max(60, b - a), pct = (m) => ((m - a) / span) * 100;
  let segs = '';
  for (const x of C.items) {
    if (x.it.kind === 'break') { segs += `<div class="mm-seg brk" style="left:${pct(x.start)}%;width:${pct(x.end) - pct(x.start)}%" title="${esc(x.it.title)} · ${fmtT(x.start)}–${fmtT(x.end)}"></div>`; continue; }
    for (const s of x.slots) {
      const c = s.code ? themeDef(themeOf(s.code)).color : blockColor(x.it), t = s.code ? subMap().get(s.code)?.title : 'Empty slot';
      segs += `<a class="mm-seg ${s.code ? '' : 'open'}" data-jump="${esc(x.it.id)}" style="left:${pct(s.start)}%;width:${pct(s.end) - pct(s.start)}%;--c:${c}" title="${fmtT(s.start)}–${fmtT(s.end)} · ${esc(t)}\n${esc(x.it.title)}"></a>`;
    }
  }
  let ticks = '';
  const w = $('#sch-minimap').clientWidth || 800, per = w / (span / 60), step = per < 22 ? 180 : per < 44 ? 120 : 60;
  for (let h = Math.ceil(a / step) * step; h <= b; h += step) ticks += `<span style="left:${pct(h)}%">${fmtT(h)}</span>`;
  $('#sch-minimap').innerHTML = `<div class="mm-track">${segs}
      ${C.last > C.end ? `<div class="mm-over" style="left:${pct(C.end)}%;width:${pct(C.last) - pct(C.end)}%" title="Past closing time"></div>` : ''}
      <div class="mm-close" style="left:${pct(C.end)}%" title="Room closes ${SCH.doc.day.end}"></div>
      ${now != null && now >= a && now <= b ? `<div class="mm-now" style="left:${pct(now)}%"></div>` : ''}</div>
    <div class="mm-ticks">${ticks}</div>`;
}
function durSelect(code, cur) {
  const vals = [...new Set([5, 10, 15, 20, 25, 30, 40, 45, 50, 60, cur])].sort((x, y) => x - y);
  return `<select class="dur-sel" data-dur="${esc(code)}" title="Talk length">${vals.map((v) => `<option value="${v}" ${v === cur ? 'selected' : ''}>${v}′</option>`).join('')}</select>`;
}
function talkChips(s, { dur = null } = {}) {
  const v = verdictOf(s.code), sc = avgScore(s), th = themeDef(themeOf(s.code));
  return `${v !== 'none' ? `<span class="badge ${v}">${{ accept: '✓ Accept', maybe: '~ Maybe', reject: '✕ Reject' }[v]}</span>` : ''}
    ${ann(s.code).starred ? '<span class="star-on" title="Starred">★</span>' : ''}
    ${typeof pkChip === 'function' ? pkChip(s.code) : ''}
    ${sc != null ? `<span class="badge" style="background:${scoreColor(sc)};color:${scoreText(sc)}" title="Average review score">${sc.toFixed(1)}</span>` : ''}
    ${dur == null && s.requested_minutes ? `<span class="dur" title="${esc(s.requested_src || '')}">${s.requested_minutes}′</span>` : ''}
    <button class="topic" data-tthemes="${esc(s.code)}" style="--c:${th.color}" title="Theme: ${esc(th.name)}${s.theme_auto ? ' (guessed from keywords)' : ''}. Click to change">${esc(s.topic || th.name)}${s.theme_auto || SCH.doc.themes[s.code] ? '*' : ''}</button>`;
}
function planHtml(C, now) {
  const out = [];
  C.items.forEach((x, k) => {
    const it = x.it, first = k === 0, last = k === C.items.length - 1;
    const move = `<button class="ic" data-imove="${esc(it.id)}:-1" title="Move up" ${first ? 'disabled' : ''}>↑</button><button class="ic" data-imove="${esc(it.id)}:1" title="Move down" ${last ? 'disabled' : ''}>↓</button>`;
    if (it.kind === 'break') {
      out.push(`<section class="brk" data-bid="${esc(it.id)}"><span class="brk-time">${fmtT(x.start)}<i>–</i>${fmtT(x.end)}</span>
        <span class="brk-ico">☕</span><input class="brk-title" data-ititle="${esc(it.id)}" value="${esc(it.title)}" maxlength="120">
        <select data-bmin="${esc(it.id)}">${[...new Set([5, 10, 15, 20, 30, 45, 60, 75, 90, it.minutes])].sort((a, b) => a - b).map((m) => `<option value="${m}" ${m === it.minutes ? 'selected' : ''}>${m} min</option>`).join('')}</select>
        <span class="tools">${move}<button class="ic" data-idel="${esc(it.id)}" title="Delete break">✕</button></span></section>`);
      return;
    }
    const filled = it.talks.length, cap = Math.max(it.capacity, filled), empty = cap - filled;
    const dots = (it.themes.length ? it.themes : [null]).map((t) => `<span class="tdot" style="--c:${themeDef(t).color}" title="${esc(themeDef(t).name)}"></span>`).join('');
    const slots = x.slots.filter((s) => s.code || SCH.showEmpty).map((s) => {
      const live = now != null && now >= s.start && now < s.end ? ' live' : '';
      const gap = SCH.doc.day.gap;
      const co = s.lt ? '' : s.code && s.prev && gap ? `<button class="co${s.flush ? ' on' : ''}" data-tflush="${esc(s.code)}" title="${s.flush ? 'No changeover before this talk: it starts right after the previous one. Click to put the changeover back' : `${gap} min changeover before this talk. Click to start it right after the previous one`}">+${s.flush ? 0 : gap}′</button>` : '';
      const time = `<div class="slot-time">${co}<b>${fmtT(s.start)}</b><span>${fmtT(s.end)}</span></div>`;
      if (!s.code) return `<li class="slot open${s.lt ? ' lt' : ''}${live}" data-bid="${esc(it.id)}" data-idx="${s.idx}">${time}
          <button class="slot-empty" data-pick="${esc(it.id)}"><span>Empty ${s.dur} min slot</span><span class="muted">drop a talk here, or <u>pick one</u></span></button></li>`;
      const sb = subMap().get(s.code); if (!sb) return '';
      const th = themeDef(themeOf(s.code));
      return `<li class="slot filled${s.lt ? ' lt' : ''}${live}${verdictOf(s.code) === 'reject' ? ' rej' : ''}" draggable="true" data-code="${esc(s.code)}" data-bid="${esc(it.id)}" data-idx="${s.idx}" style="--tc:${th.color};--h:${Math.max(0, s.dur - 20)}">
        ${time}<div class="slot-card"><div class="slot-title"><a href="#/proposals/${esc(s.code)}" draggable="false">${esc(sb.title)}</a>${live ? '<span class="now-badge">NOW</span>' : ''}</div>
          <div class="slot-sp">${esc(spText(sb)) || '<span class="faint">—</span>'}</div>
          <div class="slot-chips">${talkChips(sb, { dur: s.dur })}</div></div>
        <div class="slot-side">${s.lt ? `<span class="dur-fix" title="A lightning session: every talk has ${s.dur} min. The length is set for the day: “Edit” at the top">${s.dur}′</span>` : durSelect(s.code, s.dur)}<span class="tools"><button class="ic" data-tmove="${esc(s.code)}:-1" title="Earlier">↑</button><button class="ic" data-tmove="${esc(s.code)}:1" title="Later">↓</button><button class="ic" data-tremove="${esc(s.code)}" title="Unschedule">✕</button></span></div></li>`;
    }).join('');
    out.push(`<section class="blk${it.lightning ? ' ltb' : ''}" data-bid="${esc(it.id)}" id="blk-${esc(it.id)}" style="--c:${blockColor(it)}">
      <header class="blk-head" data-drop-block="${esc(it.id)}">
        <div class="blk-dots">${dots}</div>
        <input class="blk-title" data-ititle="${esc(it.id)}" value="${esc(it.title)}" placeholder="Session title" maxlength="120">
        ${it.lightning ? `<span class="blk-lt" title="A lightning session: every talk has ${ltMin()} min and the talks follow each other without a changeover. The ${SCH.doc.day.gap} min changeover comes before the first and after the last. Switch it off in the ⋯ menu">⚡ ${ltMin()}′<span class="x"> each · back to back</span></span>` : ''}
        <span class="blk-time">${fmtT(x.start)} – ${fmtT(x.end)}</span>
        <span class="blk-fill" title="${filled} talk${filled === 1 ? '' : 's'}, ${empty} empty slot${empty === 1 ? '' : 's'}">${filled}/${cap}</span>
        <span class="tools"><button class="ic" data-bcap="${esc(it.id)}:-1" title="Remove an empty slot" ${empty ? '' : 'disabled'}>−</button><button class="ic" data-bcap="${esc(it.id)}:1" title="Add an empty slot">+</button>
          ${move}<button class="ic" data-bmenu="${esc(it.id)}" title="Themes, clear, delete">⋯</button></span>
      </header>
      <ol class="slots" data-bid="${esc(it.id)}">${slots || `<li class="slot open none" data-bid="${esc(it.id)}" data-idx="0"><div class="slot-time"></div><button class="slot-empty" data-pick="${esc(it.id)}"><span>No slots</span><span class="muted">drop a talk here, or <u>pick one</u></span></button></li>`}</ol>
    </section>`);
  });
  const C2 = C.last > C.end ? `<div class="closing over">Room closes at ${SCH.doc.day.end}. The plan runs ${mins(C.last - C.end)} over</div>` : `<div class="closing">Room closes at ${SCH.doc.day.end}${C.end - C.last > 0 ? ` · ${mins(C.end - C.last)} still unplanned` : ''}</div>`;
  const nTalks = [...C.at.keys()].filter((c) => themeOf(c) !== 'opening').length, nSess = blocks().filter((b) => !b.themes.includes('opening')).length;
  const intro = nTalks ? '' : `<div class="sch-intro"><b>How this works.</b> The day is pre-split into ${nSess} sessions, each pairing two related themes so similar talks run back-to-back.
    Mark proposals <span class="badge accept">✓ Accept</span> or <span class="badge maybe">~ Maybe</span> in Proposals (keys <kbd>a</kbd> / <kbd>m</kbd>), then use <b>Arrange → Add all accepted talks</b>.
    You can also drag talks from the right into any slot, or click an empty slot to pick one. Times recalculate as you go. Talk lengths come from what speakers asked for (change them per talk).
    Everything is stored on this VM only. Nothing goes to Pretalx.</div>`;
  return `<div class="plan">${intro}${out.join('')}${C2}
    <div class="plan-add"><button class="btn sm" data-sch-add="block">+ Session</button><button class="btn sm" data-sch-add="break">+ Break</button>
    <label class="small muted"><input type="checkbox" id="sch-showempty" ${SCH.showEmpty ? 'checked' : ''}> show empty slots</label></div></div>`;
}
function programHtml(C) {
  const d = SCH.doc.day, dt = new Date(d.date + 'T12:00:00');
  const rows = C.items.map((x) => {
    if (x.it.kind === 'break') return `<tr class="p-break"><td colspan="2">☕ ${esc(x.it.title)}</td><td class="t">${fmtT(x.start)}</td><td class="t">${fmtT(x.end)}</td></tr>`;
    const talks = x.slots.filter((s) => s.code || SCH.showEmpty).map((s) => {
      if (!s.code) return `<tr class="p-tbd"><td colspan="2">Open slot</td><td class="t">${fmtT(s.start)}</td><td class="t">${fmtT(s.end)}</td></tr>`;
      const sb = subMap().get(s.code); if (!sb) return '';
      return `<tr style="--tc:${themeDef(themeOf(s.code)).color}"><td class="p-ev"><a href="#/proposals/${esc(s.code)}">${esc(sb.title)}</a></td>
        <td class="p-sp">${speakersOf(sb).map((p) => `<span>${esc(p.name)}${p.company ? `<i>${esc(p.company)}</i>` : ''}</span>`).join('') || '<span class="faint">—</span>'}</td>
        <td class="t">${fmtT(s.start)}</td><td class="t">${fmtT(s.end)}</td></tr>`;
    }).join('');
    return `<tr class="p-sess" style="--c:${blockColor(x.it)}"><td colspan="4"><span class="blk-dots">${(x.it.themes.length ? x.it.themes : [null]).map((t) => `<span class="tdot" style="--c:${themeDef(t).color}"></span>`).join('')}</span>${esc(x.it.title || 'Session')}${x.it.lightning ? `<span class="p-lt">⚡ ${ltMin()} min each, back to back</span>` : ''}<span class="p-sess-time">${fmtT(x.start)} – ${fmtT(x.end)}</span></td></tr>${talks}`;
  }).join('');
  return `<div class="program"><div class="prog-head"><div class="kicker">FOSDEM 2027 · ${esc(d.room || 'Room TBA')}</div><h2>${esc(D.track.name)}</h2>
      <div class="muted">${dt.toLocaleDateString('en-GB', { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' })} · ${fmtT(C.start)}–${fmtT(Math.max(C.end, C.last))} (UTC+1)</div></div>
    <table class="prog-table"><thead><tr><th>Event</th><th>Speakers</th><th>Start</th><th>End</th></tr></thead><tbody>${rows}</tbody></table>
    <p class="muted small no-print">Draft. Stored on this VM only, not in Pretalx. <label><input type="checkbox" id="sch-showempty" ${SCH.showEmpty ? 'checked' : ''}> show open slots</label></p></div>`;
}
function renderPool() {
  const sm = scheduledMap(), q = SCH.pq.trim().toLowerCase(), f = SCH.pool.f;
  const base = D.submissions.filter((s) => !sm.has(s.code));
  const test = {
    active: (s) => !isOut(s), accept: (s) => verdictOf(s.code) === 'accept', maybe: (s) => verdictOf(s.code) === 'maybe',
    none: (s) => verdictOf(s.code) === 'none' && !isOut(s), reject: (s) => isOut(s),
  };
  const lists = typeof pkN === 'function' ? pkM().N : 0;      // organizers' picks (picks.js)
  if (lists) test.picked = (s) => pkN(s.code) > 0 && !isOut(s);
  if (lists > 1) test.consensus = (s) => pkBand(s.code) === 'consensus' && !isOut(s);
  if (lists && typeof pkLtMost === 'function') test.lightning = (s) => pkLtMost(s.code) && !isOut(s);
  const chip = (k, label, tip = '') => `<span class="chip ${f === k ? 'on' : ''}" data-pf="${k}"${tip ? ` title="${esc(tip)}"` : ''}>${label} <span class="n">${base.filter(test[k]).length}</span></span>`;
  $('#pool-filters').innerHTML = chip('active', 'All open') + chip('accept', '✓ Accepted') + chip('maybe', '~ Maybe') + chip('none', 'Undecided') + chip('reject', '✕ Rejected')
    + (test.consensus ? chip('consensus', '● Consensus') : '') + (test.picked ? chip('picked', '● Picked') : '')
    + (test.lightning && (base.some(test.lightning) || f === 'lightning') ? chip('lightning', '⚡ Lightning picks', 'A lightning talk, or a shared slot, on most of the lists that pick it and say a format') : '');
  const list = base.filter(test[f] || test.active).filter((s) => !q || [s.title, s.abstract, spText(s), s.topic, themeDef(themeOf(s.code)).name].join(' ').toLowerCase().includes(q));
  $('#pool-count').textContent = list.length;
  const groups = new Map();
  for (const s of list) { const t = themeOf(s.code); if (!groups.has(t)) groups.set(t, []); groups.get(t).push(s); }
  const order = [...groups.keys()].sort((a, b) => themeDef(a).order - themeDef(b).order);
  const html = order.map((t) => {
    const th = themeDef(t), ss = groups.get(t).sort(candSort), col = SCH.pool.collapsed[t ?? '_'];
    const home = SCH.doc ? homeBlock(SCH.doc, ss[0].code, false) : null;
    return `<div class="pg ${col ? 'collapsed' : ''}" style="--c:${th.color}">
      <button class="pg-head" data-pgc="${esc(t ?? '_')}" title="${home ? `+ adds to “${esc(home.title || 'session')}”` : '+ creates a new session for this theme'}"><span class="tdot"></span>
        <span class="pg-txt"><span class="pg-name">${esc(th.name)} <span class="n">${ss.length}</span></span>
        <span class="pg-home">${home ? '→ ' + esc(home.title || 'session') : '→ new session'}</span></span><span class="caret">▾</span></button>
      <div class="pg-list">${ss.map(poolCard).join('')}</div></div>`;
  }).join('');
  $('#pool-list').innerHTML = html || `<div class="empty small">${base.length ? 'Nothing matches.' : 'Every proposal is scheduled.'}</div>`;
  if (q) highlightIn($('#pool-list'), q);
}
function poolCard(s) {
  const home = SCH.doc ? homeBlock(SCH.doc, s.code, false) : null;
  return `<div class="pc ${isOut(s) ? 'out' : ''}" draggable="true" data-code="${esc(s.code)}" style="--tc:${themeDef(themeOf(s.code)).color}">
    <div class="pc-main"><a class="pc-title" href="#/proposals/${esc(s.code)}" draggable="false">${esc(s.title)}</a>
      <div class="pc-sp">${esc(spText(s)) || '<span class="faint">—</span>'}</div>
      <div class="pc-chips">${talkChips(s)}</div></div>
    <button class="pc-add" data-qadd="${esc(s.code)}" title="Add to ${home ? '“' + esc(home.title) + '”' : 'a new session'}">+</button></div>`;
}

function scrollToBlock(id) {
  const main = $('#view-schedule .sch-main'), b = $('#blk-' + CSS.escape(id)); if (!b) return;
  const head = $('.sch-head'), sticky = getComputedStyle(head).position === 'sticky' ? head.offsetHeight : 0;
  main.scrollTo({ top: b.getBoundingClientRect().top - main.getBoundingClientRect().top + main.scrollTop - sticky - 12, behavior: 'smooth' });
  b.animate([{ boxShadow: '0 0 0 3px var(--brand)' }, { boxShadow: '0 0 0 0 transparent' }], { duration: 1200 });
}

/* ---- popovers ---- */
function openPop(anchor, html, cls = '') {
  closePop();
  const p = document.createElement('div'); p.id = 'pop'; p.className = 'popover ' + cls; p.innerHTML = html; document.body.appendChild(p);
  const r = anchor.getBoundingClientRect(), w = p.offsetWidth, h = p.offsetHeight;
  let x = Math.min(r.left, innerWidth - w - 12), y = r.bottom + 6;
  if (y + h > innerHeight - 8) y = Math.max(8, r.top - h - 6);
  p.style.left = Math.max(8, x) + 'px'; p.style.top = y + 'px';
  p.querySelector('input')?.focus();
  return p;
}
function closePop() { $('#pop')?.remove(); }
function pickerHtml(bid, q = '') {
  const b = SCH.doc.items.find((x) => x.id === bid); if (!b) return '';
  const sm = scheduledMap(), ql = q.trim().toLowerCase();
  const c = D.submissions.filter((s) => !sm.has(s.code) && !isOut(s) && (!ql || [s.title, spText(s), s.topic].join(' ').toLowerCase().includes(ql)));
  const fits = b.lightning ? (s) => typeof pkLtMost === 'function' && pkLtMost(s.code) : (s) => b.themes.includes(themeOf(s.code));
  const mine = c.filter(fits).sort(candSort), other = c.filter((s) => !fits(s)).sort(candSort);
  const row = (s) => { const v = verdictOf(s.code), sc = avgScore(s);
    return `<button class="pick-row" data-padd="${esc(s.code)}" data-bid="${esc(bid)}" style="--c:${themeDef(themeOf(s.code)).color}"><span class="tdot"></span>
      <span class="pick-main"><span class="pick-title">${esc(s.title)}</span><span class="pick-meta">${esc(spText(s, false))}</span></span>
      <span class="pick-side">${v !== 'none' ? `<span class="badge ${v}">${{ accept: '✓', maybe: '~', reject: '✕' }[v]}</span>` : ''}${sc != null ? `<span class="badge">${sc.toFixed(1)}</span>` : ''}<span class="dur">${b.lightning ? ltMin() : talkMin(s.code)}′</span></span></button>`; };
  return `<div class="pick"><input class="pick-q" data-pickq="${esc(bid)}" placeholder="Search proposals…" value="${esc(q)}">
    <div class="pick-list">${mine.length ? `<div class="pick-h">${b.lightning ? 'Lightning talks on most lists that pick them' : `Fits “${esc(b.title || 'this session')}”`} · ${mine.length}</div>${mine.map(row).join('')}` : ''}
    ${other.length ? `<div class="pick-h">${b.lightning ? 'Other proposals' : 'Other themes'} · ${other.length}</div>${other.slice(0, ql ? 60 : 25).map(row).join('')}` : ''}
    ${!mine.length && !other.length ? '<div class="empty small">No open proposals match.</div>' : ''}</div></div>`;
}
function blockMenuHtml(bid) {
  const b = SCH.doc.items.find((x) => x.id === bid);
  return `<div class="menu-pop"><label class="th-opt lt-opt" title="Every talk of the session gets ${ltMin()} min and the talks follow each other without a changeover. The changeover stays before the first talk and after the last. The length is a setting of the day."><input type="checkbox" data-blt="${esc(bid)}" ${b.lightning ? 'checked' : ''}><span>⚡ Lightning session<i>${ltMin()}-minute talks, back to back</i></span></label>
    <hr><div class="pick-h">Themes in this session</div>
    ${(D.themes || []).map((t) => `<label class="th-opt" style="--c:${t.color}"><input type="checkbox" data-btheme="${esc(bid)}:${esc(t.id)}" ${b.themes.includes(t.id) ? 'checked' : ''}><span class="tdot"></span>${esc(t.name)}</label>`).join('')}
    <hr><button data-bclear="${esc(bid)}">Unschedule its talks</button><button class="danger" data-idel="${esc(bid)}">Delete session</button></div>`;
}
function themeMenuHtml(code) {
  const cur = themeOf(code), s = subMap().get(code), base = s?.theme;
  return `<div class="menu-pop"><div class="pick-h">Theme for this talk</div>
    ${(D.themes || []).map((t) => `<button class="th-opt ${t.id === cur ? 'on' : ''}" data-tset="${esc(code)}:${esc(t.id)}" style="--c:${t.color}"><span class="tdot"></span>${esc(t.name)}${t.id === base ? ' <span class="muted small">(suggested)</span>' : ''}</button>`).join('')}</div>`;
}

/* ---- export ---- */
function schRows() {
  const C = schCompute(), rows = [];
  for (const x of C.items) {
    if (x.it.kind === 'break') { rows.push({ start: fmtT(x.start), end: fmtT(x.end), session: x.it.title, title: x.it.title, kind: 'break' }); continue; }
    for (const s of x.slots) {
      const sb = s.code && subMap().get(s.code);
      rows.push({ start: fmtT(s.start), end: fmtT(s.end), minutes: s.dur, session: x.it.title, lt: !!s.lt, kind: sb ? (s.lt ? 'lightning talk' : 'talk') : 'open slot', code: s.code || '', title: sb ? sb.title : '',
        speakers: sb ? spText(sb, false) : '', companies: sb ? [...new Set(speakersOf(sb).map((p) => p.company).filter(Boolean))].join('; ') : '',
        theme: sb ? themeDef(themeOf(s.code)).name : '', verdict: sb ? verdictOf(s.code) : '', pretalx: sb ? sb.url : '' });
    }
  }
  return rows;
}
function schExport(kind) {
  closePop();
  const d = SCH.doc.day, rows = schRows();
  if (kind === 'csv') {
    const cols = ['start', 'end', 'minutes', 'session', 'kind', 'code', 'title', 'speakers', 'companies', 'theme', 'verdict', 'pretalx'];
    const csv = [cols.join(','), ...rows.map((r) => cols.map((c) => `"${String(r[c] ?? '').replace(/"/g, '""')}"`).join(','))].join('\n');
    const a = document.createElement('a'); a.href = URL.createObjectURL(new Blob([csv], { type: 'text/csv' })); a.download = `ai-plumbers-schedule-${d.date}.csv`; a.click();
  }
  if (kind === 'md') {
    let md = `## ${D.track.name} · ${d.date} · ${d.room || 'room TBA'}\n`, sess = null;
    for (const r of rows) {
      if (r.kind === 'break') { md += `\n**${r.start}–${r.end} · ${r.title}**\n`; sess = null; continue; }
      if (r.session !== sess) { sess = r.session; md += `\n### ${sess}${r.lt ? ` (lightning talks, ${r.minutes} min each)` : ''}\n\n| Start | End | Talk | Speakers |\n|---|---|---|---|\n`; }
      md += `| ${r.start} | ${r.end} | ${r.title ? r.title.replace(/\|/g, '\\|') : '_open slot_'} | ${(r.speakers || '').replace(/\|/g, '\\|')} |\n`;
    }
    navigator.clipboard?.writeText(md).then(() => toast('Program copied as Markdown'));
  }
  if (kind === 'print') { SCH.mode = 'program'; renderSchedule(); setTimeout(() => window.print(), 50); }
}

/* ---- drag & drop ---- */
function dropTarget(e) {
  const slot = e.target.closest('#view-schedule .slot'), head = e.target.closest('[data-drop-block]'), pool = e.target.closest('#sch-pool');
  if (slot) {
    const b = SCH.doc.items.find((x) => x.id === slot.dataset.bid); if (!b) return null;
    if (slot.classList.contains('open')) return { el: slot, bid: b.id, pos: b.talks.length, cls: 'drop-in' };
    const r = slot.getBoundingClientRect(), after = e.clientY > r.top + r.height / 2, i = +slot.dataset.idx;
    return { el: slot, bid: b.id, pos: after ? i + 1 : i, cls: after ? 'drop-after' : 'drop-before' };
  }
  if (head) { const b = SCH.doc.items.find((x) => x.id === head.dataset.dropBlock); return b ? { el: head, bid: b.id, pos: b.talks.length, cls: 'drop-in' } : null; }
  if (pool && SCH.drag?.from) return { el: pool, unschedule: true, cls: 'drop-pool' };
  return null;
}
function clearDrop() { $$('.drop-in,.drop-before,.drop-after,.drop-pool').forEach((x) => x.classList.remove('drop-in', 'drop-before', 'drop-after', 'drop-pool')); }
document.addEventListener('dragstart', (e) => {
  const el = e.target.closest?.('#view-schedule [draggable="true"][data-code]'); if (!el) return;
  SCH.drag = { code: el.dataset.code, from: el.dataset.bid || null };
  e.dataTransfer.effectAllowed = 'move'; e.dataTransfer.setData('text/plain', el.dataset.code);
  requestAnimationFrame(() => { el.classList.add('dragging'); document.body.classList.add('sch-dragging'); });
});
document.addEventListener('dragover', (e) => {
  if (!SCH.drag) return; const t = dropTarget(e); clearDrop();
  if (!t) return; e.preventDefault(); e.dataTransfer.dropEffect = 'move'; t.el.classList.add(t.cls);
});
document.addEventListener('drop', (e) => {
  if (!SCH.drag) return; const t = dropTarget(e); clearDrop(); if (!t) return; e.preventDefault();
  const code = SCH.drag.code; SCH.drag = null;
  if (t.unschedule) { removeTalk(code); toast('Unscheduled'); return; }
  addTalk(code, t.bid, t.pos);
});
document.addEventListener('dragend', () => { SCH.drag = null; clearDrop(); $$('.dragging').forEach((x) => x.classList.remove('dragging')); document.body.classList.remove('sch-dragging'); });

/* ---- events ---- */
document.addEventListener('mousedown', (e) => { if ($('#pop') && !e.target.closest('#pop') && !e.target.closest('[data-pick],[data-bmenu],[data-tthemes],#sch-arrange,#sch-export')) closePop(); });
document.addEventListener('keydown', (e) => {
  if (e.key === 'Escape' && $('#pop')) { closePop(); return; }
  if (S.tab !== 'schedule' || !(e.ctrlKey || e.metaKey) || e.key.toLowerCase() !== 'z') return;
  if (e.target instanceof Element && e.target.matches('input, textarea')) return;
  e.preventDefault(); schUndo(e.shiftKey);
});
document.addEventListener('click', async (e) => {
  const t = e.target;
  if (!t.closest('#view-schedule, #pop, [data-sch-detail], [data-tthemes]')) return;
  const on = (sel) => t.closest(sel);
  let el;
  if ((el = on('[data-sch-detail]'))) { e.preventDefault(); addTalk(el.dataset.schDetail); renderDetail(); return; }
  if (on('#sch-dayline')) { SCH.settings = !SCH.settings; renderSchedule(); return; }
  if ((el = on('[data-smode]'))) { SCH.mode = el.dataset.smode; LS.set('schmode', SCH.mode); renderSchedule(); return; }
  if (on('#sch-undo')) return schUndo(false);
  if (on('#sch-redo')) return schUndo(true);
  if ((el = on('#sch-arrange'))) { openPop(el, `<div class="menu-pop roomy">
      <button data-arr="tidy"><b>Tidy by theme</b><span>Move each talk to the session for its theme and put related topics back-to-back</span></button>
      <button data-arr="accepted"><b>Add all accepted talks</b><span>Every ✓ accepted proposal that isn't scheduled yet goes into its theme's session</span></button>
      <button data-arr="maybes"><b>Fill empty slots with “maybe” talks</b><span>Highest-rated ~ maybe proposals that fit each session's themes</span></button>
      ${typeof pkPlanMenu === 'function' ? pkPlanMenu() : ''}
      <hr><button data-arr="clear"><b>Clear all talks</b><span>Keep sessions and breaks</span></button>
      <button data-arr="reset"><b>Reset to the default skeleton</b><span>Theme sessions with evenly shared empty slots</span></button></div>`); return; }
  if ((el = on('[data-arr]'))) return arrange(el.dataset.arr);
  if ((el = on('[data-arrplan]'))) { closePop(); return pkLoadPlan(el.dataset.arrplan); }
  if ((el = on('[data-tflush]'))) { const c = el.dataset.tflush; schEdit((d) => { const i = d.flush.indexOf(c); if (i >= 0) d.flush.splice(i, 1); else d.flush.push(c); }); return; }
  if ((el = on('#sch-export'))) { openPop(el, `<div class="menu-pop"><button data-exp="csv">Download CSV</button><button data-exp="md">Copy as Markdown</button><button data-exp="print">Print / PDF</button></div>`); return; }
  if ((el = on('[data-exp]'))) return schExport(el.dataset.exp);
  if ((el = on('[data-jump]'))) { e.preventDefault(); if (SCH.mode !== 'plan') { SCH.mode = 'plan'; LS.set('schmode', 'plan'); renderSchedule(); } scrollToBlock(el.dataset.jump); return; }
  if ((el = on('[data-pick]'))) { openPop(el, pickerHtml(el.dataset.pick), 'picker'); return; }
  if ((el = on('[data-padd]'))) { closePop(); addTalk(el.dataset.padd, el.dataset.bid); return; }
  if ((el = on('[data-qadd]'))) { addTalk(el.dataset.qadd); return; }
  if ((el = on('[data-tremove]'))) { removeTalk(el.dataset.tremove); return; }
  if ((el = on('[data-tmove]'))) { const [c, d] = el.dataset.tmove.split(':'); moveTalk(c, +d); return; }
  if ((el = on('[data-tthemes]'))) { openPop(el, themeMenuHtml(el.dataset.tthemes)); return; }
  if ((el = on('[data-tset]'))) {
    const [c, th] = el.dataset.tset.split(':'); closePop();
    schEdit((d) => { if (th === subMap().get(c)?.theme) delete d.themes[c]; else d.themes[c] = th; });
    if (S.tab === 'proposals') renderDetail(); return;
  }
  if ((el = on('[data-bcap]'))) { const [id, d] = el.dataset.bcap.split(':'); schEdit((doc) => { const b = doc.items.find((x) => x.id === id); b.capacity = Math.max(b.talks.length, b.capacity + +d); }); return; }
  if ((el = on('[data-imove]'))) {
    const [id, d] = el.dataset.imove.split(':');
    schEdit((doc) => { const i = doc.items.findIndex((x) => x.id === id), j = i + +d; if (j < 0 || j >= doc.items.length) return; [doc.items[i], doc.items[j]] = [doc.items[j], doc.items[i]]; });
    return;
  }
  if ((el = on('[data-bmenu]'))) { openPop(el, blockMenuHtml(el.dataset.bmenu)); return; }
  if ((el = on('[data-bclear]'))) { closePop(); schEdit((d) => { const b = d.items.find((x) => x.id === el.dataset.bclear); b.talks = []; }); return; }
  if ((el = on('[data-idel]'))) {
    const it = SCH.doc.items.find((x) => x.id === el.dataset.idel); closePop();
    if (it?.kind === 'block' && it.talks.length && !confirm(`Delete “${it.title || 'session'}”? Its ${it.talks.length} talk(s) go back to the proposal list. You can undo this.`)) return;
    schEdit((d) => { d.items = d.items.filter((x) => x.id !== el.dataset.idel); }); return;
  }
  if ((el = on('[data-sch-add]'))) {
    schEdit((d) => d.items.push(el.dataset.schAdd === 'break' ? { id: newId(), kind: 'break', title: 'Break', minutes: 15 } : { id: newId(), kind: 'block', title: 'New session', themes: [], capacity: 2, talks: [] }));
    $('#view-schedule .sch-main').scrollTo({ top: 1e6, behavior: 'smooth' }); return;
  }
  if ((el = on('[data-pf]'))) { SCH.pool.f = el.dataset.pf; LS.set('schpool', SCH.pool); renderPool(); return; }
  if ((el = on('[data-pgc]'))) { const k = el.dataset.pgc; SCH.pool.collapsed[k] = !SCH.pool.collapsed[k]; LS.set('schpool', SCH.pool); renderPool(); return; }
});
document.addEventListener('change', (e) => {
  const t = e.target;
  if (t.id === 'sch-showempty') { SCH.showEmpty = t.checked; LS.set('schempty', SCH.showEmpty); renderSchedule(); return; }
  if (t.dataset.day) {
    const k = t.dataset.day; let v = t.value;
    if (['gap', 'default_minutes', 'lightning_minutes'].includes(k)) v = +v;
    if ((k === 'start' || k === 'end') && !/^\d{2}:\d{2}$/.test(v)) return;
    if (k === 'date' && !/^\d{4}-\d{2}-\d{2}$/.test(v)) return;
    schEdit((d) => { d.day[k] = v; }); return;
  }
  if (t.dataset.dur) { const c = t.dataset.dur, v = +t.value; schEdit((d) => { const s = subMap().get(c); if (v === (themeDef(themeOf(c)).default_minutes ?? s?.requested_minutes ?? d.day.default_minutes)) delete d.minutes[c]; else d.minutes[c] = v; }); return; }
  if (t.dataset.bmin) { schEdit((d) => { d.items.find((x) => x.id === t.dataset.bmin).minutes = +t.value; }); return; }
  if (t.dataset.ititle) {
    const find = () => SCH.doc.items.find((x) => x.id === t.dataset.ititle), was = !!find()?.lightning;
    schEdit((d) => { d.items.find((x) => x.id === t.dataset.ititle).title = t.value.trim(); }, { quiet: true });
    const it = find();
    if (!!it?.lightning !== was) { renderSchedule(); toast(`“${it.title}” is a lightning session now: ${ltMin()}-minute talks, back to back. Its ⋯ menu switches that off`); } else renderPool();
    return;
  }
  if (t.dataset.blt) { schEdit((d) => { d.items.find((x) => x.id === t.dataset.blt).lightning = t.checked; }); return; }
  if (t.dataset.btheme) {
    const [id, th] = t.dataset.btheme.split(':');
    schEdit((d) => { const b = d.items.find((x) => x.id === id); b.themes = t.checked ? [...b.themes, th] : b.themes.filter((x) => x !== th); });
  }
});
document.addEventListener('input', (e) => {
  if (e.target.id === 'pool-q') { SCH.pq = e.target.value; clearTimeout(SCH._pq); SCH._pq = setTimeout(renderPool, 120); }
  if (e.target.dataset?.pickq) { const bid = e.target.dataset.pickq, v = e.target.value, pos = e.target.selectionStart; const p = $('#pop'); if (p) { p.innerHTML = pickerHtml(bid, v); const i = p.querySelector('input'); i.focus(); i.setSelectionRange(pos, pos); } }
});
document.addEventListener('keydown', (e) => { if (e.key === 'Enter' && e.target.matches?.('.blk-title, .brk-title')) e.target.blur(); });
setInterval(() => { if (S.tab === 'schedule' && SCH.doc && nowMinutes() != null) renderSchedule(); }, 60000);
// pick up edits made by co-organizers in other browsers
setInterval(async () => {
  if (document.hidden || !SCH.doc || SCH.unsaved || SCH.saving || SCH.drag || $('#pop') || document.activeElement?.matches?.('#view-schedule input, #view-schedule select')) return;
  try {
    const j = await api('/api/schedule');
    if (j.version === SCH.version || SCH.unsaved || SCH.saving) return;
    SCH.undo.push(JSON.stringify(SCH.doc)); SCH.redo = [];
    Object.assign(SCH, { doc: j.doc, version: j.version, updated_at: j.updated_at, is_default: j.is_default });
    normalize(SCH.doc); updateSchCount();
    if (S.tab === 'schedule') { renderSchedule(); toast('Schedule updated with changes from another window'); }
  } catch { /* offline; try again later */ }
}, 15000);

/* ---- proposal detail integration ---- */
function schDetailRow(s) {
  if (!SCH.doc) return '';
  const th = themeDef(themeOf(s.code)), inf = schInfo(s.code);
  return `<div class="triage-row sch-row"><span class="triage-label">Schedule</span>
    <button class="topic" data-tthemes="${esc(s.code)}" style="--c:${th.color}" title="Theme used for scheduling. Click to change">${esc(th.name)}${s.topic ? ` · ${esc(s.topic)}` : ''}</button>
    ${s.requested_minutes ? `<span class="muted small" title="${esc(s.requested_src || '')}">asked for ${s.requested_minutes} min</span>` : '<span class="faint small">no length requested</span>'}
    ${inf ? `<a class="badge info" href="#/schedule" title="Open the day plan">📅 ${fmtT(inf.start)}–${fmtT(inf.end)} · ${esc(inf.it.title || 'session')}</a>`
      : `<button class="btn sm" data-sch-detail="${esc(s.code)}" title="Put it in the session for its theme">+ Add to day plan</button>`}</div>`;
}
