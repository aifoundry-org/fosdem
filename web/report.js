/* Sync reports: what changed in this track with each pull from Pretalx.
   Opens by itself when a "Sync now" finishes, from the sync status text in the top bar,
   and as the Activity tab (list of syncs + report). Loaded after app.js. */

const RP = { list: null, cache: {}, sel: null, known: null };
const RP_SECTIONS = [
  ['new', 'New proposals', 'accept'],
  ['state', 'Status changes', 'info'],
  ['reviews', 'Reviews', 'brand'],
  ['edited', 'Edited proposals', 'maybe'],
  ['speakers', 'Speaker profiles', 'info'],
  ['slots', 'Schedule slots', 'brand'],
  ['left', 'Left the track', 'reject'],
];
const RP_CHIP = {
  new: (n) => `${n} new`, state: (n) => `${n} status change${n > 1 ? 's' : ''}`, reviews: (n) => `${n} review${n > 1 ? 's' : ''}`,
  edited: (n) => `${n} edited`, speakers: (n) => `${n} speaker profile${n > 1 ? 's' : ''}`,
  slots: (n) => `${n} schedule slot${n > 1 ? 's' : ''}`, left: (n) => `${n} left the track`,
};

/* ---------- small helpers ---------- */
const rpWhen = (r) => r.synced_at || r.finished_at || r.started_at;
function rpDur(a, b) {
  if (!a || !b) return '';
  const s = Math.max(0, Math.round((new Date(b) - new Date(a)) / 1000));
  return s < 60 ? `${s} s` : `${Math.floor(s / 60)} min ${String(s % 60).padStart(2, '0')} s`;
}
function rpUrl(rep, code) { return rep.links?.proposal ? rep.links.proposal.replace('{code}', encodeURIComponent(code)) : null; }
function rpLink(rep, code, title, plain = false) {
  const inTrack = !plain && D?.submissions?.some((s) => s.code === code);
  const t = esc(title || code);
  if (!inTrack) return `<span class="rp-title">${t}</span>`;
  const ext = rpUrl(rep, code);
  return `<a class="rp-title" href="#/proposals/${esc(code)}" data-rp-go>${t}</a>` +
    (ext ? `<a class="rp-ext" href="${esc(ext)}" target="_blank" rel="noopener noreferrer" title="Open in Pretalx">↗</a>` : '');
}
const rpState = (st) => (st ? `<span class="badge ${STATE_CLASS[st] || ''}">${esc(STATE_LABEL[st] || st)}</span>` : '<span class="badge outline">none</span>');
function rpVal(v) {
  if (v === null || v === undefined || v === '') return '<span class="faint">—</span>';
  if (typeof v === 'boolean') return v ? 'yes' : 'no';
  return esc(String(v));
}
function rpScore(v, labels) {
  if (v === null || v === undefined || v === '') return '<span class="faint">no score</span>';
  const n = Number(v);
  const txt = Number.isFinite(n) ? String(+n.toFixed(2)) : esc(v);
  return `<span class="rp-score" style="background:${scoreColor(n)};color:${scoreText(n)}">${txt}</span>` +
    (labels?.length ? ` <span class="muted small">${esc(labels.join(', '))}</span>` : '');
}
function rpDiff(diff) {
  return diff.map(([op, t]) => (op === '=' ? esc(t) : op === '-' ? `<del>${esc(t)}</del>` : op === '+' ? `<ins>${esc(t)}</ins>` : '<span class="rp-gap">…</span>')).join('');
}
function rpSlot([start, end, room]) {
  // keep the event's local time as stored by Pretalx (e.g. +01:00)
  const m = /^(\d{4})-(\d\d)-(\d\d)T(\d\d:\d\d)/.exec(start || '');
  const e = /T(\d\d:\d\d)/.exec(end || '');
  const day = m ? new Date(+m[1], +m[2] - 1, +m[3]).toLocaleDateString(undefined, { weekday: 'short', day: 'numeric', month: 'short' }) : '';
  return `${esc(day)} ${m ? m[4] : esc(start)}${e ? '–' + e[1] : ''}${room ? ` · ${esc(room)}` : ''}`;
}

function rpChange(c) {
  const lab = `<span class="rp-field">${esc(c.label)}</span>`;
  if (c.kind === 'text') {
    if (c.action === 'added') return `<div class="rp-ch">${lab}<span class="badge accept">added</span><div class="rp-text"><ins>${esc(c.new)}</ins></div></div>`;
    if (c.action === 'removed') return `<div class="rp-ch">${lab}<span class="badge reject">removed</span><div class="rp-text"><del>${esc(c.old)}</del></div></div>`;
    if (c.field === 'title') return `<div class="rp-ch">${lab}<span class="rp-inline">${rpDiff(c.diff)}</span></div>`;
    const long = Math.max(c.old.length, c.new.length) > 160;
    return `<div class="rp-ch">${lab}${c.ratio < 0.45 ? '<span class="badge maybe">largely rewritten</span>' : ''}
      <div class="rp-text">${rpDiff(c.diff)}</div>
      ${long ? `<details class="rp-full"><summary>Full text before / after</summary><div class="rp-ba"><div><b class="diff-old">Before</b>${esc(c.old)}</div><div><b class="diff-new">After</b>${esc(c.new)}</div></div></details>` : ''}</div>`;
  }
  if (c.kind === 'set') {
    return `<div class="rp-ch">${lab}${c.added.map((x) => `<span class="rp-tag add">+ ${esc(x)}</span>`).join('')}${c.removed.map((x) => `<span class="rp-tag rem">− ${esc(x)}</span>`).join('')}</div>`;
  }
  if (c.kind === 'count') {
    const d = c.new - c.old;
    return `<div class="rp-ch">${lab}${c.old} → <b>${c.new}</b> <span class="${d > 0 ? 'diff-new' : 'diff-old'}">(${d > 0 ? '+' : ''}${d})</span></div>`;
  }
  return `<div class="rp-ch">${lab}<span class="rp-old">${rpVal(c.old)}</span><span class="rp-arrow">→</span><span class="rp-new">${rpVal(c.new)}</span></div>`;
}

/* ---------- one report ---------- */
function rpItem(rep, key, it) {
  if (key === 'new') {
    const s = D?.submissions?.find((x) => x.code === it.code);
    const ask = s ? (s.requested_minutes ? ` · asks ${s.requested_minutes} min` : ' · length not stated') : '';
    return `<div class="rp-item">
      <div class="rp-row">${rpLink(rep, it.code, it.title)}</div>
      <div class="rp-meta rp-wrap">${it.kind === 'moved_in' ? '<span class="badge info">moved in from another track</span>' : '<span class="badge accept">new</span>'}${it.state && it.state !== 'submitted' ? rpState(it.state) : ''}
        <span>${esc(it.speakers.join(', ') || 'no speaker listed')}${it.type ? ' · ' + esc(it.type) : ''}${ask}</span></div>
      ${it.abstract ? `<div class="rp-abs">${esc(it.abstract)}</div>` : ''}
      ${it.tags?.length ? `<div class="rp-tags">${it.tags.map((t) => `<span class="badge outline">${esc(t)}</span>`).join('')}</div>` : ''}</div>`;
  }
  if (key === 'state') {
    return `<div class="rp-item rp-line"><div class="rp-row">${rpLink(rep, it.code, it.title)}</div>
      <div class="rp-states">${it.field === 'pending_state' ? '<span class="muted small">pending state</span>' : ''}${rpState(it.old)}<span class="rp-arrow">→</span>${rpState(it.new)}</div></div>`;
  }
  if (key === 'reviews') {
    let what;
    if (it.kind === 'new') what = `<span class="badge brand">new review</span> <span class="small muted">by ${esc(it.user || '?')}</span> ${rpScore(it.score, it.labels)}`;
    else if (it.kind === 'changed') what = `<span class="badge maybe">review updated</span> <span class="small muted">by ${esc(it.user || '?')}</span> ${it.old_score !== it.score ? `${rpScore(it.old_score)}<span class="rp-arrow">→</span>` : ''}${rpScore(it.score, it.labels)}`;
    else if (it.kind === 'removed') what = `<span class="badge reject">review removed</span> <span class="small muted">by ${esc(it.user || '?')}</span>`;
    else what = `<span class="badge outline">reviews ${it.count[0]} → ${it.count[1]}</span> <span class="small muted">mean score ${rpVal(it.mean[0])} → ${rpVal(it.mean[1])} · details not visible to this API token</span>`;
    const text = it.kind === 'new' && it.text ? `<div class="rp-quote">${esc(it.text)}</div>` : it.text_change ? rpChange(it.text_change) : '';
    return `<div class="rp-item"><div class="rp-row">${rpLink(rep, it.code, it.title)}</div><div class="rp-meta rp-wrap">${what}</div>${text}</div>`;
  }
  if (key === 'edited') {
    return `<div class="rp-item"><div class="rp-row">${rpLink(rep, it.code, it.title)}<span class="muted small">${it.changes.length} field${it.changes.length > 1 ? 's' : ''}</span></div>${it.changes.map(rpChange).join('')}</div>`;
  }
  if (key === 'speakers') {
    const sp = D?.speakers?.[it.code];
    const on = (it.subs || []).map((x) => rpLink(rep, x.code, x.title)).join(' · ');
    const badge = it.kind === 'visible' ? '<span class="badge accept">profile now visible</span>' : it.kind === 'hidden' ? '<span class="badge outline">profile no longer visible</span>' : '';
    const body = it.kind === 'changed' ? it.changes.map(rpChange).join('') : it.kind === 'visible' && it.biography ? `<div class="rp-quote">${esc(it.biography)}</div>` : '';
    return `<div class="rp-item"><div class="rp-row rp-sp">${avatar(sp || { name: it.name })}<span>${sp ? `<a href="#/speakers" data-rp-go data-rp-speaker="${esc(it.code)}">${esc(it.name)}</a>` : `<b>${esc(it.name)}</b>`}</span>${badge}</div>
      ${on ? `<div class="rp-meta">on ${on}</div>` : ''}${body}</div>`;
  }
  if (key === 'slots') {
    const txt = it.kind === 'scheduled' ? `<span class="badge accept">scheduled</span> ${it.new.map(rpSlot).join('; ')}`
      : it.kind === 'unscheduled' ? `<span class="badge reject">unscheduled</span> <span class="rp-old">${it.old.map(rpSlot).join('; ')}</span>`
        : `<span class="badge maybe">moved</span> <span class="rp-old">${it.old.map(rpSlot).join('; ')}</span><span class="rp-arrow">→</span><span class="rp-new">${it.new.map(rpSlot).join('; ')}</span>`;
    return `<div class="rp-item"><div class="rp-row">${rpLink(rep, it.code, it.title)}</div><div class="rp-meta rp-wrap">${txt}</div></div>`;
  }
  // left the track: other tracks are never named
  return `<div class="rp-item rp-line"><div class="rp-row">${rpLink(rep, it.code, it.title, true)}<span class="muted small">${esc(it.speakers.join(', '))}</span></div>
    <span class="badge ${it.kind === 'deleted' ? 'reject' : 'outline'}">${it.kind === 'deleted' ? 'deleted in Pretalx' : 'moved to another track'}</span></div>`;
}

function rpRender(rep, { modal = false, fresh = false } = {}) {
  const s = rep.summary, when = rpWhen(rep), took = rpDur(rep.started_at, rep.finished_at);
  const close = modal ? '<button class="btn ghost sm icon rp-x" data-rp-close aria-label="Close" title="Close (Esc)">✕</button>' : '';
  const head = `<header class="rp-head">
      <div class="rp-icon ${s.total ? 'has' : ''}">${s.total ? s.total : '✓'}</div>
      <div class="rp-head-t"><h2 id="rp-title">${fresh ? 'Sync complete' : 'Sync report'}</h2>
        <div class="muted small">Pulled from Pretalx ${esc(fmtDate(when))} · ${esc(relTime(when))}${took ? ` · took ${took}` : ''}</div></div>${close}</header>`;
  const lead = rep.baseline ? `<p class="rp-lead">This was the first sync, so there is nothing to compare it with yet. Later syncs are compared with the one before.</p>`
    : s.total ? `<p class="rp-lead"><b>${s.total} update${s.total > 1 ? 's' : ''}</b> in ${esc(rep.track)} since the previous sync <span class="muted">(${esc(fmtDate(rep.base_at))})</span></p>` : '';
  const chips = RP_SECTIONS.filter(([k]) => s[k]).map(([k, , cls]) => `<button class="rp-chip ${cls}" data-rp-jump="${k}">${RP_CHIP[k](s[k])}</button>`).join('');
  const totals = Object.entries(rep.totals).map(([k, [a, b]]) => `<span><span class="muted">${k[0].toUpperCase() + k.slice(1)}</span> ${a == null || a === b ? `<b>${b}</b>`
    : `${a} → <b>${b}</b> <span class="${b > a ? 'diff-new' : 'diff-old'}">${b > a ? '+' : ''}${b - a}</span>`}</span>`).join('');
  const summary = `<div class="rp-summary">${lead}${chips ? `<div class="rp-chips">${chips}</div>` : ''}<div class="rp-totals">${totals}</div></div>`;
  const sections = RP_SECTIONS.filter(([k]) => rep.sections[k]?.length).map(([k, title, cls]) => `<section class="rp-sec" data-rp-sec="${k}">
      <h3><span class="rp-dot ${cls}"></span>${esc(title)} <span class="count">${rep.sections[k].length}</span></h3>${rep.sections[k].map((it) => rpItem(rep, k, it)).join('')}</section>`).join('');
  const none = !rep.baseline && !s.total ? `<div class="rp-none"><b>Everything is up to date</b>
      <div class="muted small">No changes in ${esc(rep.track)} since the previous sync (${esc(fmtDate(rep.base_at))}).</div></div>` : '';
  const notes = rep.notes?.length ? `<div class="rp-notes">${rep.notes.map((n) => `<div>ℹ︎ ${esc(n)}</div>`).join('')}</div>` : '';
  const foot = `<footer class="rp-foot">
      <button class="btn sm" data-rp-copy="${esc(rep.id)}" title="Copy the report as Markdown, e.g. to paste into chat or email">Copy as Markdown</button>
      <a class="btn sm ghost" href="/api/reports/${encodeURIComponent(rep.id)}?format=md" download>Download .md</a>
      <span class="grow"></span>
      ${modal ? `<a class="btn sm ghost" href="#/activity/${esc(rep.id)}" data-rp-go>All reports</a><button class="btn sm primary" data-rp-close>Done</button>` : ''}</footer>`;
  return `<div class="rp-report">${head}${summary}<div class="rp-body">${none}${sections}${notes}</div>${foot}</div>`;
}

function rpFailure(run, { modal = false } = {}) {
  const close = modal ? '<button class="btn ghost sm icon rp-x" data-rp-close aria-label="Close">✕</button>' : '';
  const ok = RP.list?.find((r) => r.status === 'ok');
  return `<div class="rp-report"><header class="rp-head"><div class="rp-icon fail">!</div>
      <div class="rp-head-t"><h2 id="rp-title">${run.status === 'running' ? 'Sync in progress' : run.status === 'interrupted' ? 'Sync interrupted' : 'Sync failed'}</h2>
      <div class="muted small">Started ${esc(fmtDate(run.started_at))} · ${esc(relTime(run.started_at))}</div></div>${close}</header>
    <div class="rp-body"><div class="rp-err">${esc(run.error || (run.status === 'running' ? 'Still pulling data from Pretalx…' : 'The sync did not finish.'))}</div>
      <p class="muted small">Nothing was changed locally: you are still looking at the data from the last successful sync${ok ? ` (${esc(fmtDate(rpWhen(ok)))})` : ''}.
      For details run <code>pretalx-sync log</code> on the VM.</p></div>
    <footer class="rp-foot"><span class="grow"></span>${modal ? '<button class="btn sm ghost" data-rp-close>Close</button>' : ''}${run.status !== 'running' ? '<button class="btn sm primary" data-rp-retry>Try again</button>' : ''}</footer></div>`;
}

/* ---------- modal ---------- */
function rpShow(html) {
  const m = $('#report-modal');
  m.querySelector('.report-card').innerHTML = html;
  m.hidden = false;
  m.querySelector('.rp-body')?.scrollTo(0, 0);
  m.querySelector('.rp-x')?.focus({ preventScroll: true });
}
function rpClose() { $('#report-modal').hidden = true; }
const rpIsOpen = () => !$('#report-modal').hidden;

async function rpFetch(id) {
  if (RP.cache[id]) return RP.cache[id];
  const rep = await api('/api/reports/' + encodeURIComponent(id));
  if (rep.status === 'ok') RP.cache[rep.id] = rep;
  return rep;
}
async function openReport(id, { fresh = false } = {}) {
  try {
    const rep = await rpFetch(id || 'latest');
    if (rep.status !== 'ok') return openFailure(rep);
    rpShow(rpRender(rep, { modal: true, fresh }));
    rpMarkSeen(rep.id);
  } catch (e) { toast('Could not load the sync report: ' + e.message); }
}
function openFailure(run) { rpShow(rpFailure(run, { modal: true })); }

async function rpCopy(id) {
  try {
    const res = await fetch(`/api/reports/${encodeURIComponent(id)}?format=md`);
    if (!res.ok) throw new Error('HTTP ' + res.status);
    const md = await res.text();
    try { await navigator.clipboard.writeText(md); } catch {
      const ta = document.createElement('textarea'); ta.value = md; document.body.appendChild(ta); ta.select(); document.execCommand('copy'); ta.remove();
    }
    toast('Report copied as Markdown');
  } catch (e) { toast('Copy failed: ' + e.message); }
}

/* ---------- list, badge, Activity tab ---------- */
async function refreshReports() {
  try { RP.list = (await api('/api/reports')).runs; } catch (e) { console.warn('reports', e); return; }
  if (LS.get('reportSeen', null) === null) LS.set('reportSeen', RP.list[0]?.id || '');  // first visit: nothing is "new"
  rpBadge();
  if (D && S.tab === 'activity') renderActivity(RP.sel);
}
function rpBadge() {
  const seen = LS.get('reportSeen', '') || '';
  const n = (RP.list || []).filter((r) => r.status === 'ok' && r.summary && r.id > seen).reduce((a, r) => a + r.summary.total, 0);
  $('#tab-count-activity').textContent = n || '';
}
function rpMarkSeen(id) {
  if (id && id > (LS.get('reportSeen', '') || '')) LS.set('reportSeen', id);
  rpBadge();
}

function rpRunCard(r, on) {
  const when = rpWhen(r);
  let body, cls = '';
  if (r.status === 'running') body = '<span class="badge maybe">running…</span>';
  else if (r.status !== 'ok') { cls = 'bad'; body = `<span class="badge reject">${r.status === 'interrupted' ? 'interrupted' : 'failed'}</span><span class="small muted rp-clip">${esc(r.error || '')}</span>`; }
  else if (!r.summary) body = '<span class="small faint">report not built yet</span>';
  else if (r.baseline) body = '<span class="badge outline">baseline</span><span class="small muted">first sync</span>';
  else if (!r.summary.total) { cls = 'quiet'; body = '<span class="small faint">no changes</span>'; }
  else body = RP_SECTIONS.filter(([k]) => r.summary[k]).map(([k, , c]) => `<span class="rp-mini ${c}">${RP_CHIP[k](r.summary[k])}</span>`).join('');
  return `<a class="rp-run ${cls} ${on ? 'on' : ''}" href="#/activity/${esc(r.id)}" data-rp-run="${esc(r.id)}">
    <div class="rp-run-top"><b>${esc(fmtDate(when))}</b><span class="faint small">${esc(relTime(when))}</span>${r.summary?.total ? `<span class="count hot">${r.summary.total}</span>` : ''}</div>
    <div class="rp-run-body">${body}</div></a>`;
}

function renderActivity(sel) {
  const el = $('#activity');
  if (!D) return;
  if (!RP.list) { el.innerHTML = '<div class="page-head"><h1>Sync reports</h1></div><p class="muted">Loading…</p>'; refreshReports(); return; }
  const runs = RP.list, only = LS.get('rpOnlyChanges', false);
  const has = (id) => id && runs.some((r) => r.id === id);
  RP.sel = has(sel) ? sel : has(RP.sel) ? RP.sel : (runs.find((r) => r.status === 'ok') || runs[0])?.id || null;
  const shown = runs.filter((r) => !only || r.status !== 'ok' || !r.summary || r.summary.total || r.baseline || r.id === RP.sel);
  const changed = runs.filter((r) => r.summary?.total).length;
  el.innerHTML = `<div class="page-head"><h1>Sync reports</h1>
      <span class="muted small">What changed in ${esc(D.track.name)} with each pull from Pretalx · ${runs.length} sync${runs.length === 1 ? '' : 's'}, ${changed} with changes</span>
      <button class="chip ${only ? 'on' : ''}" data-rp-only>Only syncs with changes</button></div>
    ${runs.length ? `<div class="rp-layout"><nav class="rp-runs" aria-label="Syncs">${shown.map((r) => rpRunCard(r, r.id === RP.sel)).join('')}</nav>
      <div class="panel rp-detail" id="rp-detail"></div></div>`
      : '<div class="panel empty"><div class="big">🌱</div><b>No syncs yet.</b><br><span class="muted">Press “Sync now” to pull the track from Pretalx.</span></div>'}`;
  if (RP.sel) rpShowDetail(RP.sel);
  if (runs[0]) rpMarkSeen(runs.find((r) => r.status === 'ok')?.id);
}
async function rpShowDetail(id) {
  const box = $('#rp-detail');
  if (!box) return;
  const run = RP.list.find((r) => r.id === id);
  if (run && run.status !== 'ok') { box.innerHTML = rpFailure(run); return; }
  box.innerHTML = '<p class="muted" style="padding:20px">Loading report…</p>';
  try {
    const rep = await rpFetch(id);
    if (RP.sel === id) box.innerHTML = rep.status === 'ok' ? rpRender(rep) : rpFailure(rep);
  } catch (e) { box.innerHTML = `<p class="muted" style="padding:20px">Could not load this report: ${esc(e.message)}</p>`; }
}
function rpSelect(id) {
  RP.sel = id;
  history.replaceState(null, '', '#/activity/' + id);
  $$('.rp-run').forEach((a) => a.classList.toggle('on', a.dataset.rpRun === id));
  rpShowDetail(id).then(() => { if (matchMedia('(max-width: 860px)').matches) $('#rp-detail')?.scrollIntoView({ behavior: 'smooth' }); });
}

/* ---------- sync button + status polling ---------- */
function renderSyncBar(st, busy) {
  const lr = st.last_run;
  $('#sync-dot').className = 'sync-dot' + (busy ? ' running' : st.failed ? ' failed' : '');
  let txt;
  if (busy) {
    const t0 = lr?.status === 'running' ? new Date(lr.started_at) : null;
    const s = t0 ? Math.max(0, Math.round((Date.now() - t0) / 1000)) : 0;
    txt = 'Syncing from Pretalx…' + (t0 ? ` ${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}` : '');
  } else txt = st.failed ? 'Last sync failed' : 'Synced ' + relTime(st.synced_at);
  const el = $('#sync-text');
  el.textContent = txt;
  el.title = busy ? 'Pulling the latest data from Pretalx (read-only). The report opens when it is done.'
    : (st.failed ? 'Show what went wrong' : 'Show what changed in the last sync') + (st.synced_at ? `\nLast successful sync: ${fmtDate(st.synced_at)}` : '') + (st.next ? `\nNext scheduled: ${st.next}` : '');
  $('#sync-btn').disabled = busy;
  $('#sync-btn').classList.toggle('spin', busy);
}

async function startSync() {
  try {
    const r = await api('/api/sync', {});
    LS.set('syncReq', { at: Date.now(), base: r.base, baseStatus: r.base_status });
    toast('Sync started — usually about 2 minutes. The report opens when it is done.');
    renderSyncBar({ ...syncInfo, running: true }, true);
    clearTimeout(pollStatus._t);
    pollStatus._t = setTimeout(pollStatus, 1500);
  } catch (e) { toast('Could not start the sync: ' + e.message); }
}

async function pollStatus() {
  clearTimeout(pollStatus._t);
  let st;
  try { st = await api('/api/status'); } catch { pollStatus._t = setTimeout(pollStatus, 15000); return; }
  const prev = RP.known, lr = st.last_run, req = LS.get('syncReq', null);
  syncInfo = st;
  // right after pressing the button the unit may not be active yet
  const starting = !!req && !st.running && lr?.id === req.base && req.baseStatus !== 'running' && Date.now() - req.at < 30000;
  const busy = st.running || starting;
  renderSyncBar(st, busy);
  if (!busy) {
    if (D && st.synced_at && st.synced_at !== D.synced_at) await load();
    const finished = lr && lr.status !== 'running';
    if (req) {
      LS.set('syncReq', null);
      if (finished && (lr.id !== req.base || req.baseStatus === 'running')) {
        await refreshReports();
        if (lr.status === 'ok') openReport(lr.id, { fresh: true }); else openFailure(lr);
      } else toast('The sync did not start. Try again, or run pretalx-sync on the VM.');
    } else if (prev && finished && (lr.id !== prev.id || lr.status !== prev.status)) {
      await refreshReports();  // a scheduled sync (or another organizer) just finished
      if (lr.status === 'ok') {
        const n = RP.list?.find((x) => x.id === lr.id)?.summary?.total;
        toast(n ? `Pretalx synced — ${n} update${n > 1 ? 's' : ''} in ${D?.track?.name || 'your track'}` : 'Pretalx synced — no changes in your track',
          { label: 'View report', fn: () => openReport(lr.id) });
      } else toast('A Pretalx sync failed', { label: 'Details', fn: () => openFailure(lr) });
    }
  }
  RP.known = lr ? { id: lr.id, status: lr.status } : null;
  pollStatus._t = setTimeout(pollStatus, busy ? 2000 : 30000);
}

/* ---------- events ---------- */
document.addEventListener('click', (e) => {
  const t = e.target;
  if (t.closest('[data-rp-close]') || t.id === 'report-modal') { rpClose(); return; }
  const j = t.closest('[data-rp-jump]');
  if (j) { j.closest('.rp-report')?.querySelector(`[data-rp-sec="${j.dataset.rpJump}"]`)?.scrollIntoView({ behavior: 'smooth', block: 'start' }); return; }
  const sp = t.closest('[data-rp-speaker]');
  if (sp) { e.preventDefault(); rpClose(); location.hash = '#/speakers'; setTimeout(() => { const q = $('#sq'); if (q && D.speakers[sp.dataset.rpSpeaker]) { q.value = D.speakers[sp.dataset.rpSpeaker].name; q.dispatchEvent(new Event('input', { bubbles: true })); } }, 50); return; }
  if (t.closest('[data-rp-go]')) { rpClose(); return; }  // the link itself navigates
  const cp = t.closest('[data-rp-copy]'); if (cp) { rpCopy(cp.dataset.rpCopy); return; }
  if (t.closest('[data-rp-retry]')) { rpClose(); startSync(); return; }
  if (t.closest('#sync-text')) {
    const st = syncInfo;
    if (st.running) toast('A sync is running — the report opens when it is done');
    else if (st.failed && st.last_run) openFailure(st.last_run);
    else openReport(st.last_ok || 'latest');
    return;
  }
  const run = t.closest('[data-rp-run]'); if (run) { e.preventDefault(); rpSelect(run.dataset.rpRun); return; }
  if (t.closest('[data-rp-only]')) { LS.set('rpOnlyChanges', !LS.get('rpOnlyChanges', false)); renderActivity(RP.sel); }
});
// While the report is open: Esc closes it and the list shortcuts (a/m/r/j/k…) stay inactive.
document.addEventListener('keydown', (e) => {
  if (!rpIsOpen()) return;
  if (e.key === 'Escape') { e.preventDefault(); rpClose(); }
  e.stopImmediatePropagation();  // browser defaults (scrolling, Tab, copy) still work
}, true);

refreshReports();
