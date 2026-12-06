'use strict';
/* AI Plumbers track browser — vanilla JS, no build step. */

const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const LS = {
  get: (k, d) => { try { return JSON.parse(localStorage.getItem('tb:' + k)) ?? d; } catch { return d; } },
  set: (k, v) => localStorage.setItem('tb:' + k, JSON.stringify(v)),
};

let D = null;                 // data from /api/data
let S = {                     // UI state
  tab: 'proposals', sel: null, q: '',
  f: LS.get('filters', { verdict: null, starred: false, reviews: null, type: null, label: null, unread: false, state: null }),
  sort: LS.get('sort', 'title'),
  viewed: LS.get('viewed', {}),
  org: LS.get('orgview', { f: null, sort: 'devroom', avatars: true }),
};
let visible = [];
let syncInfo = {};

const VERDICTS = { accept: 'Accept', maybe: 'Maybe', reject: 'Reject' };
const STATE_LABEL = { submitted: 'Submitted', accepted: 'Accepted', confirmed: 'Confirmed', rejected: 'Rejected', withdrawn: 'Withdrawn', canceled: 'Cancelled', draft: 'Draft' };
const STATE_CLASS = { accepted: 'accept', confirmed: 'accept', rejected: 'reject', withdrawn: 'outline', canceled: 'outline', submitted: 'info' };

/* ---------- helpers ---------- */
function relTime(iso) {
  if (!iso) return 'never';
  const s = (Date.now() - new Date(iso).getTime()) / 1000;
  if (s < 45) return 'just now';
  if (s < 3600) return Math.round(s / 60) + ' min ago';
  if (s < 86400) return Math.round(s / 3600) + ' h ago';
  if (s < 86400 * 7) return Math.round(s / 86400) + ' d ago';
  return new Date(iso).toLocaleDateString();
}
const fmtDate = (iso) => new Date(iso).toLocaleString(undefined, { weekday: 'short', month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' });
function hue(str) { let h = 0; for (const c of String(str)) h = (h * 31 + c.charCodeAt(0)) % 360; return h; }
function initials(name) { return String(name || '?').split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0].toUpperCase()).join(''); }
function avatar(sp, cls = '') {
  const bg = `hsl(${hue(sp?.name)} 45% 48%)`;
  const ini = esc(initials(sp?.name));
  const img = sp?.avatar_url ? `<img src="${esc(sp.avatar_url)}" alt="" loading="lazy" referrerpolicy="no-referrer" onerror="this.remove()">` : '';
  return `<span class="avatar ${cls}" style="background:${bg}">${ini}${img ? '' : ''}${img}</span>`;
}
function mins(n) { if (!n) return '0 min'; const h = Math.floor(n / 60), m = n % 60; return h ? `${h} h${m ? ' ' + m + ' min' : ''}` : `${m} min`; }
function toast(msg, action) {
  // action = { label, fn } adds a button (e.g. "View report") and keeps the toast up longer
  const t = $('#toast');
  t.innerHTML = esc(msg) + (action ? ` <button class="toast-act">${esc(action.label)}</button>` : '');
  t.classList.toggle('act', !!action);
  if (action) t.querySelector('.toast-act').onclick = () => { t.classList.remove('show'); action.fn(); };
  t.classList.add('show'); clearTimeout(toast._t);
  toast._t = setTimeout(() => t.classList.remove('show'), action ? 10000 : Math.max(2200, msg.length * 45));
}
function scoreColor(v) { if (v == null) return 'var(--line)'; const x = Math.max(0, Math.min(1, v / 10)); return `hsl(${Math.round(x * 125)} 60% ${document.documentElement.matches(':root') && matchMedia('(prefers-color-scheme: dark)').matches ? 32 : 88}%)`; }
function scoreText(v) { if (v == null) return 'inherit'; const x = Math.max(0, Math.min(1, v / 10)); return `hsl(${Math.round(x * 125)} 70% ${matchMedia('(prefers-color-scheme: dark)').matches ? 75 : 28}%)`; }
const num = (v) => (v == null || v === '' ? null : Number(v));
const ann = (code) => D.annotations[code] || { verdict: null, starred: false, labels: [], note: '' };
function avgScore(s) { const r = s.reviews.map((x) => num(x.score)).filter((x) => x != null); if (num(s.mean_score) != null) return num(s.mean_score); return r.length ? r.reduce((a, b) => a + b, 0) / r.length : null; }
function lastChange(code) { const c = D.changes.find((x) => x.code === code); return c ? c.synced_at : null; }
function isUnread(s) { const v = S.viewed[s.code]; if (!v) return true; const lc = lastChange(s.code); return !!(lc && lc > v); }
const company = (p) => p?.research?.company || null;
// Speaker research = web research (<data>/speaker_research) merged with the co-organizer doc by match.py.
const SRC_NAME = { web: 'web research', doc: 'co-organizer doc' };
function confBadge(c, what, src) { return c && c !== 'supported' ? `<span class="badge conf-${c}" title="${esc(what)}: ${c}${src ? ` (${SRC_NAME[src] || src})` : ''}">${c}</span>` : ''; }
const LI_ICON = '<svg viewBox="0 0 24 24" width="13" height="13"><path fill="currentColor" d="M4.98 3.5a2.5 2.5 0 1 1 0 5 2.5 2.5 0 0 1 0-5zM3 9h4v12H3zM9 9h3.8v1.7h.05c.53-1 1.84-2.05 3.78-2.05 4.04 0 4.79 2.66 4.79 6.12V21h-4v-5.5c0-1.31-.02-3-1.83-3-1.83 0-2.11 1.43-2.11 2.9V21H9z"/></svg>';
function liBtn(r) { const sure = r?.linkedin_confidence === 'supported'; return r?.linkedin ? `<a class="li-btn ${sure ? '' : 'unsure'}" href="${esc(r.linkedin)}" target="_blank" rel="noopener noreferrer" title="LinkedIn${sure ? '' : ' (' + r.linkedin_confidence + ' match)'}${r.linkedin_source ? ' \u00b7 ' + SRC_NAME[r.linkedin_source] : ''}">${LI_ICON} LinkedIn${sure ? '' : '?'}</a>` : ''; }
function pfBtn(kind, url) { const [label, icon] = SOC[kind]; return `<a class="pf-btn" href="${esc(url)}" target="_blank" rel="noopener noreferrer" title="${label}: ${esc(url)}">${icon}<span>${label}</span></a>`; }
// Person-level flags. 'vendor' is not one of them any more: whether a talk pitches a product is a property
// of the proposal (s.pitch, below). The last four come from the speaking record (r.speaking) and are only
// used for filtering; the speaking line shows them.
const FLAG = {
  maintainer: ['maintainer', 'accept', 'Maintains or created the open-source project the proposal is about'],
  founder: ['founder', 'brand', 'Founder or C-level of that company'],
  academic: ['academic', 'info', 'Student, researcher or faculty'],
  'identity uncertain': ['identity uncertain', 'reject', 'The researcher could not confirm which person this is'],
  'organizer tie': ['organizer tie', 'tie', 'A devroom organizer, works at an organizer\'s company, or is linked to an organizer\'s organisation'],
  fosdem: ['FOSDEM speaker', '', 'Gave a talk at FOSDEM 2012\u20132026 (FOSDEM\'s own schedules; devroom welcomes don\'t count)'],
  returning: ['spoke in this devroom', '', 'Spoke in this devroom before (AI Plumbers 2026, or its predecessor Low-level AI Engineering and Hacking 2025)'],
  video: ['talk video elsewhere', '', 'A verified recording of a talk at another event (conference, meetup, webinar)'],
  'no recording': ['nothing to watch', '', 'No recording found: no FOSDEM video and no verified video elsewhere'],
};
const WHO = { 'organizer tie': 'Organizer tie', maintainer: 'Maintainer', founder: 'Founder / CxO', academic: 'Academic', fosdem: 'Spoke at FOSDEM', returning: 'Spoke in this devroom', video: 'Talk video elsewhere', 'no recording': 'Nothing to watch' };
const FLAG_FILTERS = [['organizer tie', 'Organizer ties'], ['maintainer', 'Maintainers'], ['founder', 'Founders'], ['academic', 'Academics']];
const SPEAK_FILTERS = [['fosdem', '\ud83c\udfa4 Spoke at FOSDEM'], ['returning', 'Spoke in this devroom'], ['video', '\u25b6 Video elsewhere'], ['no recording', 'Nothing to watch']];
const TALK_KINDS = new Set(['talk', 'keynote', 'lightning', 'workshop', 'demo', 'webinar', 'tutorial']);
function speakFlags(r) {
  const k = r?.speaking;
  if (!k) return [];
  return [k.tier === 'fosdem' && 'fosdem', k.own_years?.length && 'returning', (k.videos || []).some((v) => TALK_KINDS.has(v.kind)) && 'video',
    k.checked && !k.watch_first && 'no recording'].filter(Boolean);
}
const flagsOf = (r) => [...(r?.flags || []), ...(r?.ties ? ['organizer tie'] : []), ...speakFlags(r)];
if (S.f.flag && !FLAG[S.f.flag]) S.f.flag = null;  // filters saved before a flag was retired
const firstNames = (l) => l[0].split(' ')[0] + (l.length > 1 ? ` +${l.length - 1}` : '');
function tieBadge(t) {
  if (!t) return '';
  if (t.organizer) return `<span class="badge flag tie" title="${esc(t.organizer)} is one of the devroom organizers">devroom organizer</span>`;
  const out = [];
  if (t.colleagues?.length) out.push(`<span class="badge flag tie" title="Same employer as organizer${t.colleagues.length > 1 ? 's' : ''} ${esc(t.colleagues.join(', '))}">colleague of ${esc(firstNames(t.colleagues))}</span>`);
  if (t.mentions?.length) out.push(`<span class="badge flag tie soft" title="The research mentions ${esc(t.mentions.join(', '))} (an organizer's organisation); see the research notes">linked to ${esc(t.mentions.join(' / '))}</span>`);
  return out.join('');
}
function flagBadges(r) { return tieBadge(r?.ties) + (r?.flags || []).filter((f) => FLAG[f]).map((f) => `<span class="badge flag ${FLAG[f][1]}" title="${esc(FLAG[f][2])}">${esc(FLAG[f][0])}</span>`).join(''); }
const disagrees = (r) => !!(r && (r.alt_company || r.alt_linkedin));
const uncertain = (r) => !!(r && (r.company_confidence !== 'supported' || r.linkedin_confidence !== 'supported' || disagrees(r) || (r.flags || []).includes('identity uncertain')));
function companyLine(r, { full = true } = {}) {
  if (!r) return '';
  const co = r.company ? `<span class="company">\ud83c\udfe2 <a href="#" data-gocompany="${esc(r.company)}">${esc(r.company)}</a></span>${confBadge(r.company_confidence, 'Company', r.company_source)}`
    : `<span class="company faint">\ud83c\udfe2 company unknown</span>`;
  const alt = r.alt_company ? `<span class="badge alt" title="Sources disagree. ${esc(SRC_NAME[r.company_source] || '')}: ${esc(r.company)}; ${esc(SRC_NAME[r.alt_company.source])}: ${esc(r.alt_company.value)} (${esc(r.alt_company.confidence)})">\u2260 ${esc(r.alt_company.value)}?</span>` : '';
  return `<div class="co-line rs-co">${co}${alt}${r.role ? `<span class="role" title="${esc(r.role)}">${esc(r.role)}</span>` : ''}</div>
    ${full && r.company_detail ? `<div class="co-detail faint small" title="${esc(r.company_detail)}">${esc(r.company_detail)}</div>` : ''}
    ${r.linkedin || r.github || r.website ? `<div class="pf-line">${liBtn(r)}${r.github ? pfBtn('github', r.github) : ''}${r.website ? pfBtn('website', r.website) : ''}</div>` : ''}`;
}
function researchSummary(r, { clamp = false } = {}) { return r?.summary ? `<div class="rs-sum"><div class="${clamp ? 'clamp3' : ''}" ${clamp ? `title="${esc(r.summary)}"` : ''}>${esc(r.summary)}</div></div>` : ''; }
function researchBlock(r) {
  if (!r) return '';
  const k = r.speaking, ev = (r.evidence || []), other = (r.other_profiles || []);
  const fos = k?.fosdem || [], vids = k?.videos || [], talks = k ? k.without_video || [] : (r.talks || []);
  const doc = (r.sources || []).includes('doc'), web = (r.sources || []).includes('web');
  const rows = [];
  const A = (url, text, cls = '') => `<a href="${esc(url)}" target="_blank" rel="noopener noreferrer" class="${cls}">${text}</a>`;
  if (r.real_name) rows.push(['Real name', `<b>${esc(r.real_name)}</b>`]);
  if (r.open_source) rows.push(['Open source', esc(r.open_source)]);
  if (fos.length) rows.push(['FOSDEM', `<ul class="rs-talks">${fos.map((t) => `<li class="${t.intro ? 'faint' : ''}"><b>${t.year}</b> ${A(t.url, esc(t.title))}${t.video ? ' ' + A(t.video, '\u25b6 video', 'vid') : ''}
      <span class="faint">\u00b7 ${esc(t.track)}${t.own ? ' \u00b7 <b>this devroom</b>' : ''}${t.intro ? ' \u00b7 devroom welcome, not counted' : ''}${t.co_speakers?.length ? ' \u00b7 with ' + esc(t.co_speakers.join(', ')) : ''}</span></li>`).join('')}</ul>`]);
  if (vids.length) rows.push(['Recordings', `<ul class="rs-talks">${vids.map((v) => `<li>${A(v.url, '\u25b6 ' + esc(v.title || v.url))}
      <span class="faint">\u00b7 ${esc(evYear(v.event, v.year))}${v.kind && v.kind !== 'talk' ? ' \u00b7 ' + esc(v.kind) : ''}${v.solo === false ? ' \u00b7 shared stage' : ''}${v.language && !/^en/i.test(v.language) ? ' \u00b7 ' + esc(v.language) : ''}</span></li>`).join('')}</ul>`]);
  if (k?.watch_first?.why) rows.push(['Watch first', `${A(k.watch_first.url, '\u25b6 ' + esc(k.watch_first.title || 'recording'))} <span class="faint">\u2014 ${esc(k.watch_first.why)}</span>`]);
  if (talks.length) rows.push([k ? 'Talks, no video' : 'Earlier talks', `<ul class="rs-talks">${talks.map((t) => `<li>${t.url ? A(t.url, esc(t.title)) : esc(t.title)}${t.event || t.year ? ` <span class="faint">\u00b7 ${esc(evYear(t.event, t.year))}</span>` : ''}</li>`).join('')}</ul>`]);
  if (k?.note) rows.push(['Talk search', esc(k.note)]);
  if (other.length) rows.push(['Profiles', other.map((p) => `<a href="${esc(p.url)}" target="_blank" rel="noopener noreferrer">${esc(p.label)} \u2197</a>`).join(' \u00b7 ')]);
  if (r.note) rows.push([web ? 'How confirmed' : 'Note', esc(r.note)]);
  const dis = [];
  if (r.alt_company) dis.push(`company: <b>${esc(r.company)}</b> (${esc(SRC_NAME[r.company_source])}, ${esc(r.company_confidence)}) vs <b>${esc(r.alt_company.value)}</b> (${esc(SRC_NAME[r.alt_company.source])}, ${esc(r.alt_company.confidence)})`);
  if (r.alt_linkedin) dis.push(`LinkedIn: <a href="${esc(r.linkedin)}" target="_blank" rel="noopener noreferrer">${esc(SRC_NAME[r.linkedin_source])}</a> vs <a href="${esc(r.alt_linkedin.value)}" target="_blank" rel="noopener noreferrer">${esc(SRC_NAME[r.alt_linkedin.source])}</a> (${esc(r.alt_linkedin.confidence)})`);
  if (dis.length) rows.push(['Sources disagree', dis.join('<br>'), 'warn']);
  if (r.doc_note && web) rows.push(['Co-organizer doc', esc(r.doc_note)]);
  const links = ev.map((e) => `<a href="${esc(e.url)}" target="_blank" rel="noopener noreferrer" title="${esc(SRC_NAME[e.from] || '')}">${esc(e.label || 'Source')} \u2197</a>`)
    .concat((r.sheet_rows || []).map((e) => `<a href="${esc(e.url)}" target="_blank" rel="noopener noreferrer" class="faint">sheet row ${esc(e.row)} \u2197</a>`));
  if (!rows.length && !links.length) return '';
  const nf = fos.filter((t) => !t.intro).length, nv = vids.length + fos.filter((t) => !t.intro && t.video).length;
  const bits = [nf && `${nf} FOSDEM talk${nf > 1 ? 's' : ''}`, nv && `${nv} recording${nv > 1 ? 's' : ''}`,
    !k && talks.length && `${talks.length} talk${talks.length > 1 ? 's' : ''}`, links.length && `${links.length} source${links.length > 1 ? 's' : ''}`].filter(Boolean);
  const from = [web && `web research${r.researched_at ? ' ' + fmtDay(r.researched_at) : ''}`, doc && `co-organizer doc${D.research?.research_date ? ' ' + D.research.research_date : ''}`].filter(Boolean).join(' + ');
  return `<details class="research"><summary>Research${bits.length ? ' \u00b7 ' + bits.join(' \u00b7 ') : ''}</summary><div>
    ${rows.map(([k, v, cls]) => `<div class="rs-row ${cls || ''}"><span class="rs-k">${k}</span><div>${v}</div></div>`).join('')}
    ${links.length ? `<div class="rs-row"><span class="rs-k">Sources</span><div class="ev">${links.join('')}</div></div>` : ''}
    <div class="rs-from faint">From ${esc(from)}</div></div></details>`;
}
// Speaking record: FOSDEM years (each links to that year's talk) and the one recording to watch first.
const yy = (y) => '\u2019' + String(y).slice(2);
// "KubeCon EU 2025" + 2025 -> "KubeCon EU 2025" (no doubled year)
const evYear = (ev, y) => [ev, y && !String(ev || '').includes(String(y)) ? y : null].filter(Boolean).join(' ');
function speakingLine(r) {
  const k = r?.speaking;
  if (!k) return '';
  const out = [], talks = (k.fosdem || []).filter((t) => !t.intro);
  if (talks.length) {
    const tip = (y) => { const ts = talks.filter((t) => t.year === y); return `FOSDEM ${y}${ts.some((t) => t.own) ? ' \u00b7 this devroom' : ''}\n` + ts.map((t) => `\u2022 ${t.title} (${t.track}${t.video ? ', video' : ''})`).join('\n'); };
    const MAXY = 4, ys = k.fosdem_years, years = ys.slice(0, MAXY).map((y) => {
      const ts = talks.filter((t) => t.year === y);
      return `<a class="fy ${ts.some((t) => t.own) ? 'own' : ''}" href="${esc(ts[0].url)}" target="_blank" rel="noopener noreferrer" title="${esc(tip(y))}">${yy(y)}</a>`;
    });
    if (ys.length > MAXY) years.push(`<span class="fy more" title="${esc(ys.slice(MAXY).map(tip).join('\n\n'))}">+${ys.length - MAXY}</span>`);
    out.push(`<span class="fos-b"><span class="fl" title="${esc(`${talks.length} FOSDEM talk${talks.length > 1 ? 's' : ''}${k.own_years?.length ? `, in this devroom ${k.own_years.join(', ')}` : ''} (FOSDEM's own schedules)`)}">FOSDEM</span>${years.join('')}</span>`);
  }
  const w = k.watch_first;
  if (w) {
    const what = evYear(w.event, w.year);
    out.push(`<a class="watch-b" href="${esc(w.url)}" target="_blank" rel="noopener noreferrer" title="${esc(['Watch first: ' + (w.title || w.url), w.why].filter(Boolean).join('\n'))}">\u25b6 Watch${what ? ` <span>${esc(what)}</span>` : ''}</a>`);
  }
  return out.length ? `<div class="speak-line">${out.join('')}</div>` : '';
}

// Vendor-pitch check per proposal (enrichment/speaker_research/BRIEF2.md): is the TALK a product pitch?
// The speaker's employer alone never makes it one; that stays visible as the company line.
const PITCH = {
  pitch: ['\u26d4', 'vendor pitch', 'Vendor pitch', 'The talk promotes a commercial product or service (FOSDEM does not allow product pitches)'],
  risk: ['\u26a0\ufe0e', 'pitch risk', 'Pitch risk', 'Could turn into a product pitch: worth a question to the speaker before accepting'],
  ok: ['\u2713', 'no pitch', 'Not a product pitch', 'About an open-source project, research or experience'],
};
const pitchOf = (s) => s.pitch?.verdict || null;
function pitchBadge(s) {
  const v = pitchOf(s);
  if (!v || v === 'ok') return '';
  return `<span class="badge pitch-b ${v}" title="${esc(PITCH[v][3] + (s.pitch.reason ? '\n\n' + s.pitch.reason : ''))}">${PITCH[v][0]} ${PITCH[v][1]}</span>`;
}
function pitchBox(s) {
  const p = s.pitch;
  if (!p) return '';
  const P = PITCH[p.verdict], prod = p.product;
  const subj = prod ? [prod.name && (prod.url ? `<a href="${esc(prod.url)}" target="_blank" rel="noopener noreferrer">${esc(prod.name)} \u2197</a>` : `<b>${esc(prod.name)}</b>`),
    prod.vendor && `by ${esc(prod.vendor)}`, prod.status && `<span class="px-status">${esc(prod.status)}</span>`].filter(Boolean).join(' \u00b7 ') : '';
  const body = `<div class="px-body">
      ${p.reason ? `<div>${esc(p.reason)}</div>` : ''}
      ${p.question ? `<div class="px-q"><b>Ask the speaker:</b> ${esc(p.question)}</div>` : ''}
      ${subj || p.speaker_sells_it ? `<div class="px-prod"><span class="px-k">Talk is about</span> ${subj}${p.speaker_sells_it ? ' <span class="badge outline" title="The speaker\'s company sells this product, a hosted version or a paid edition">sold by the speaker\'s company</span>' : ''}</div>` : ''}
      ${p.evidence?.length ? `<div class="px-ev">${p.evidence.map((e) => `<a href="${esc(e.url)}" target="_blank" rel="noopener noreferrer">${esc(e.label)} \u2197</a>`).join('')}</div>` : ''}
      <div class="px-from faint">Vendor-pitch check, web research${p.checked_at ? ' ' + esc(fmtDay(p.checked_at)) : ''}: a pointer, not a ruling.</div></div>`;
  if (p.verdict === 'ok') return `<details class="pitch-box ok"><summary><span class="px-ic">${P[0]}</span> ${P[2]}${p.subject ? ` <span class="px-subj">\u00b7 ${esc(p.subject)}</span>` : ''}</summary>${body}</details>`;
  return `<div class="pitch-box ${p.verdict}"><div class="px-head"><span class="px-ic">${P[0]}</span> ${P[2]}${p.subject ? ` <span class="px-subj">\u00b7 ${esc(p.subject)}</span>` : ''}</div>${body}</div>`;
}
function speakText(k) {
  return k.tier === 'fosdem' ? `FOSDEM ${k.fosdem_years.join(', ')}${k.own_years?.length ? ' (this devroom ' + k.own_years.join(', ') + ')' : ''}`
    : k.tier === 'video' ? 'talk video elsewhere' : k.tier === 'talks' ? 'earlier talks, no video found' : 'no earlier talks found';
}
// compact speaker marker for the proposal list: FOSDEM year, else a recording to watch
function speakBadge(s) {
  const ps = s.speakers.map((c) => D.speakers[c]).filter((p) => p?.research?.speaking);
  const fos = ps.filter((p) => p.research.speaking.tier === 'fosdem');
  if (fos.length) return `<span class="badge fos-mini" title="${esc(fos.map((p) => `${p.name}: FOSDEM ${p.research.speaking.fosdem_years.join(', ')}`).join('\n'))}">FOSDEM ${yy(Math.max(...fos.flatMap((p) => p.research.speaking.fosdem_years)))}</span>`;
  const vid = ps.filter((p) => p.research.speaking.watch_first);
  return vid.length ? `<span class="badge outline" title="${esc('Talk recording: ' + vid.map((p) => p.name).join(', '))}">\u25b6 video</span>` : '';
}
function fmtDay(iso) { const d = new Date(iso + 'T12:00:00'); return isNaN(d) ? iso : d.toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' }); }
// Talk length the speaker asked for in their notes (CfP: 10 / 20 / 40 min). Pretalx's own
// duration is the submission-type default (30 for everyone), so it says nothing.
const REQ_DEFAULT = 20;
const talkLen = (s) => s.requested_minutes || REQ_DEFAULT;
function subCompanies(s) { return [...new Set([...s.speakers.map((c) => company(D.speakers[c])), ...(s.research || []).map((r) => r.company)].filter(Boolean))]; }
// open-source projects this proposal covers (subject or building block), see projects.js
function subProjects(s) { return D.projects?.by_submission?.[s.code]?.projects || []; }
function projectName(id) { if (projectName.src !== D.projects) { projectName.src = D.projects; projectName.ix = Object.fromEntries((D.projects?.list || []).map((p) => [p.id, p.name])); } return projectName.ix[id]; }
function subProjectNames(s) { return subProjects(s).map((x) => projectName(x.id)).filter(Boolean); }
function subFlags(s) { return [...new Set(s.speakers.flatMap((c) => flagsOf(D.speakers[c]?.research)))]; }
function speakerNames(s) { return [...s.speakers.map((c) => D.speakers[c]?.name || c), ...(s.research || []).map((r) => r.name)].join(', '); }

/* Safe, small markdown renderer: everything is escaped first. */
function md(src) {
  if (!src) return '';
  const lines = String(src).replace(/\r\n?/g, '\n').split('\n');
  const out = []; let para = [], list = null, code = null;
  const inline = (t) => {
    t = esc(t);
    const stash = [];
    t = t.replace(/`([^`]+)`/g, (_, c) => { stash.push(`<code>${c}</code>`); return `\u0000${stash.length - 1}\u0000`; });
    t = t.replace(/\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g, (_, txt, url) => { stash.push(`<a href="${url}" target="_blank" rel="noopener noreferrer">${txt}</a>`); return `\u0000${stash.length - 1}\u0000`; });
    t = t.replace(/(^|[\s(])(https?:\/\/[^\s<)]+[^\s<).,;:!?])/g, (_, pre, url) => { stash.push(`<a href="${url}" target="_blank" rel="noopener noreferrer">${url}</a>`); return `${pre}\u0000${stash.length - 1}\u0000`; });
    t = t.replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>').replace(/__([^_]+)__/g, '<strong>$1</strong>');
    t = t.replace(/(^|[^*\w])\*([^*\s][^*]*?)\*(?!\w)/g, '$1<em>$2</em>');
    return t.replace(/\u0000(\d+)\u0000/g, (_, i) => stash[+i]);
  };
  const flushP = () => { if (para.length) { out.push(`<p>${para.map(inline).join('<br>')}</p>`); para = []; } };
  const flushL = () => { if (list) { out.push(`<${list.t}>${list.items.map((i) => `<li>${inline(i)}</li>`).join('')}</${list.t}>`); list = null; } };
  for (const line of lines) {
    if (code !== null) { if (/^\s*```/.test(line)) { out.push(`<pre><code>${esc(code.join('\n'))}</code></pre>`); code = null; } else code.push(line); continue; }
    if (/^\s*```/.test(line)) { flushP(); flushL(); code = []; continue; }
    let m;
    if (!line.trim()) { flushP(); flushL(); continue; }
    if ((m = line.match(/^\s{0,3}#{1,6}\s+(.*)$/))) { flushP(); flushL(); out.push(`<h4>${inline(m[1])}</h4>`); continue; }
    if ((m = line.match(/^\s*[-*•]\s+(.*)$/))) { flushP(); if (!list || list.t !== 'ul') { flushL(); list = { t: 'ul', items: [] }; } list.items.push(m[1]); continue; }
    if ((m = line.match(/^\s*\d+[.)]\s+(.*)$/))) { flushP(); if (!list || list.t !== 'ol') { flushL(); list = { t: 'ol', items: [] }; } list.items.push(m[1]); continue; }
    if ((m = line.match(/^\s*>\s?(.*)$/))) { flushP(); flushL(); out.push(`<blockquote>${inline(m[1])}</blockquote>`); continue; }
    if (list && /^\s{2,}\S/.test(line)) { list.items[list.items.length - 1] += ' ' + line.trim(); continue; }
    flushL(); para.push(line);
  }
  if (code !== null) out.push(`<pre><code>${esc(code.join('\n'))}</code></pre>`);
  flushP(); flushL();
  return out.join('');
}

function terms() { return S.q.trim().toLowerCase().split(/\s+/).filter((t) => t.length > 1); }
function highlight(root) {
  const ts = terms(); if (!ts.length || !root) return;
  const re = new RegExp('(' + ts.map((t) => t.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('|') + ')', 'gi');
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  const nodes = []; while (walker.nextNode()) nodes.push(walker.currentNode);
  for (const n of nodes) {
    if (!re.test(n.nodeValue) || n.parentElement.closest('textarea,input,mark,script')) continue;
    re.lastIndex = 0;
    const span = document.createElement('span');
    span.innerHTML = esc(n.nodeValue).replace(re, '<mark>$1</mark>');
    n.replaceWith(...span.childNodes);
  }
}

/* ---------- API ---------- */
async function api(path, body) {
  const opt = body === undefined ? {} : { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Requested-With': 'track-browser' }, body: JSON.stringify(body) };
  const r = await fetch(path, opt);
  if (!r.ok) throw new Error((await r.json().catch(() => ({}))).error || r.statusText);
  return r.json();
}
async function saveAnn(code, patch) {
  D.annotations[code] = { ...ann(code), ...patch };
  try { D.annotations[code] = await api('/api/annotations/' + encodeURIComponent(code), patch); return true; }
  catch (e) { toast('Could not save: ' + e.message); return false; }
}

/* ---------- filtering ---------- */
function matches(s) {
  const f = S.f, a = ann(s.code);
  if (f.verdict === 'none' && a.verdict) return false;
  if (f.verdict && f.verdict !== 'none' && a.verdict !== f.verdict) return false;
  if (f.starred && !a.starred) return false;
  if (f.reviews === 'none' && s.reviews.length) return false;
  if (f.reviews === 'some' && !s.reviews.length) return false;
  if (f.type && s.type !== f.type) return false;
  if (f.state && s.state !== f.state) return false;
  if (f.label && !(a.labels || []).includes(f.label)) return false;
  if (f.company && !subCompanies(s).includes(f.company)) return false;
  if (f.flag && !subFlags(s).includes(f.flag)) return false;
  if (f.project && !subProjects(s).some((x) => x.id === f.project)) return false;
  if (f.picks && typeof pkN === 'function' && !(f.picks === 'consensus' ? pkBand(s.code) === 'consensus' : f.picks === 'none' ? !pkN(s.code) : pkN(s.code) > 0)) return false;
  if (f.pitch && (pitchOf(s) || 'unchecked') !== f.pitch) return false;
  if (f.unread && !isUnread(s)) return false;
  const ts = terms();
  if (ts.length) {
    const hay = [s.title, s.abstract, s.description, s.code, speakerNames(s), subCompanies(s).join(' '), subFlags(s).join(' '), a.note, (a.labels || []).join(' '), s.notes,
      s.pitch && PITCH[s.pitch.verdict][1], s.pitch?.subject, s.pitch?.product?.name, ...subProjectNames(s),
      ...s.speakers.map((c) => D.speakers[c]?.email)].join(' ').toLowerCase();
    if (!ts.every((t) => hay.includes(t))) return false;
  }
  return true;
}
const VORDER = { accept: 0, maybe: 1, undefined: 2, null: 2, reject: 3 };
function sortList(list) {
  const by = {
    title: (a, b) => a.title.localeCompare(b.title),
    score: (a, b) => (avgScore(b) ?? -1) - (avgScore(a) ?? -1) || a.title.localeCompare(b.title),
    picks: (a, b) => (typeof pkN === 'function' ? pkN(b.code) - pkN(a.code) : 0) || (avgScore(b) ?? -1) - (avgScore(a) ?? -1) || a.title.localeCompare(b.title),
    reviews: (a, b) => a.reviews.length - b.reviews.length || a.title.localeCompare(b.title),
    verdict: (a, b) => VORDER[ann(a.code).verdict] - VORDER[ann(b.code).verdict] || (ann(b.code).starred - ann(a.code).starred) || a.title.localeCompare(b.title),
    updated: (a, b) => (lastChange(b.code) || '').localeCompare(lastChange(a.code) || '') || a.title.localeCompare(b.title),
    duration: (a, b) => talkLen(a) - talkLen(b) || !!b.requested_minutes - !!a.requested_minutes || a.title.localeCompare(b.title),
    speaker: (a, b) => speakerNames(a).localeCompare(speakerNames(b)),
  };
  return list.sort(by[S.sort] || by.title);
}

/* ---------- proposals view ---------- */
function renderFilters() {
  const subs = D.submissions;
  const cnt = (fn) => subs.filter(fn).length;
  const chip = (key, val, label, n, extraCls = '') =>
    `<span class="chip ${S.f[key] === val ? 'on' : ''} ${extraCls}" data-fk="${key}" data-fv="${esc(JSON.stringify(val))}">${label}${n != null ? ` <span class="n">${n}</span>` : ''}</span>`;
  const parts = [
    chip('unread', true, '● Unread', cnt(isUnread)),
    chip('starred', true, '★ Starred', cnt((s) => ann(s.code).starred)),
    '<span class="chip-sep"></span>',
    chip('verdict', 'none', 'Undecided', cnt((s) => !ann(s.code).verdict)),
    chip('verdict', 'accept', 'Accept', cnt((s) => ann(s.code).verdict === 'accept')),
    chip('verdict', 'maybe', 'Maybe', cnt((s) => ann(s.code).verdict === 'maybe')),
    chip('verdict', 'reject', 'Reject', cnt((s) => ann(s.code).verdict === 'reject')),
    '<span class="chip-sep"></span>',
    chip('reviews', 'none', 'No reviews', cnt((s) => !s.reviews.length)),
    chip('reviews', 'some', 'Reviewed', cnt((s) => s.reviews.length)),
  ];
  const states = [...new Set(subs.map((s) => s.state))];
  if (states.length > 1) parts.push('<span class="chip-sep"></span>', ...states.map((st) => chip('state', st, STATE_LABEL[st] || st, cnt((s) => s.state === st))));
  const types = [...new Set(subs.map((s) => s.type).filter(Boolean))];
  if (types.length > 1) parts.push('<span class="chip-sep"></span>', ...types.map((t) => chip('type', t, esc(t), cnt((s) => s.type === t))));
  const labels = allLabels();
  if (labels.length) parts.push('<span class="chip-sep"></span>', ...labels.map((l) => chip('label', l, '# ' + esc(l), cnt((s) => (ann(s.code).labels || []).includes(l)))));
  if (subs.some((s) => s.pitch)) {
    const unchecked = cnt((s) => !s.pitch);
    parts.push('<span class="chip-sep"></span>', chip('pitch', 'pitch', `${PITCH.pitch[0]} Vendor pitch`, cnt((s) => pitchOf(s) === 'pitch'), 'pitch-chip pitch'),
      chip('pitch', 'risk', `${PITCH.risk[0]} Pitch risk`, cnt((s) => pitchOf(s) === 'risk'), 'pitch-chip risk'),
      unchecked ? chip('pitch', 'unchecked', 'Pitch not checked', unchecked) : '');
  }
  const pk = typeof pkM === 'function' ? pkM() : null;        // organizers' picks (picks.js)
  if (pk?.N) parts.push('<span class="chip-sep"></span>', pk.N > 1 ? chip('picks', 'consensus', '\u25cf Consensus', cnt((s) => pkBand(s.code) === 'consensus')) : '',
    chip('picks', 'any', '\u25cf Picked', cnt((s) => pkN(s.code) > 0)), chip('picks', 'none', 'Not picked', cnt((s) => !pkN(s.code))));
  if (S.f.company) parts.push('<span class="chip-sep"></span>', chip('company', S.f.company, '\ud83c\udfe2 ' + esc(S.f.company) + ' \u2715', cnt((s) => subCompanies(s).includes(S.f.company))));
  if (S.f.project) parts.push('<span class="chip-sep"></span>', chip('project', S.f.project, '\ud83d\udce6 ' + esc(projectName(S.f.project) || S.f.project) + ' \u2715', cnt((s) => subProjects(s).some((x) => x.id === S.f.project))));
  if (S.f.flag) parts.push('<span class="chip-sep"></span>', chip('flag', S.f.flag, 'Speaker: ' + esc(FLAG[S.f.flag]?.[0] || S.f.flag) + ' \u2715', cnt((s) => subFlags(s).includes(S.f.flag))));
  const active = Object.values(S.f).some((v) => v) || S.q;
  if (active) parts.push(`<span class="chip" data-clear>✕ Clear</span>`);
  $('#filters').innerHTML = parts.join('');
}
function allLabels() { return [...new Set(Object.values(D.annotations).flatMap((a) => a.labels || []))].sort(); }

function renderList() {
  visible = sortList(D.submissions.filter(matches));
  $('#list-count').textContent = visible.length === D.submissions.length ? `${visible.length} proposals` : `${visible.length} of ${D.submissions.length} proposals`;
  if (!visible.length) {
    $('#list').innerHTML = `<div class="empty"><div class="big">🔍</div>No proposals match.<br><a href="#" data-clear>Clear filters</a></div>`;
    return;
  }
  $('#list').innerHTML = visible.map((s) => {
    const a = ann(s.code), sc = avgScore(s);
    const unread = isUnread(s), changed = unread && S.viewed[s.code];
    return `<li class="item ${s.code === S.sel ? 'sel' : ''} ${a.verdict ? 'v-' + a.verdict : ''}" data-code="${s.code}">
      ${a.starred ? '<span class="star">★</span>' : ''}
      <div class="item-title">${unread && !changed ? '<span class="unseen-dot" title="Not opened yet"></span> ' : ''}${esc(s.title)}</div>
      <div class="item-sub">${esc(speakerNames(s)) || '<span class="faint">speaker hidden by Pretalx</span>'}${subCompanies(s).length ? ` <span class="faint">\u00b7 ${esc(subCompanies(s).join(', '))}</span>` : ''}</div>
      <div class="item-meta">
        ${changed ? `<span class="badge brand" title="Changed since you last looked">updated</span>` : ''}
        ${s.state !== 'submitted' ? `<span class="badge ${STATE_CLASS[s.state] || ''}">${esc(STATE_LABEL[s.state] || s.state)}</span>` : ''}
        ${a.verdict ? `<span class="badge ${a.verdict}">${VERDICTS[a.verdict]}</span>` : ''}
        ${typeof pkChip === 'function' ? pkChip(s.code) : ''}
        ${pitchBadge(s)}
        <span class="badge outline" title="${s.requested_minutes ? 'Length the speaker asked for' : 'No length stated; CfP default'}">${s.requested_minutes ? talkLen(s) + '′' : `<span class="faint">${REQ_DEFAULT}′?</span>`}</span>
        ${s.reviews.length ? `<span class="badge" style="background:${scoreColor(sc)};color:${scoreText(sc)}" title="${s.reviews.length} review(s)">★ ${sc != null ? sc.toFixed(1) : '–'} · ${s.reviews.length}</span>` : ''}
        ${(a.labels || []).map((l) => `<span class="badge label-badge">#${esc(l)}</span>`).join('')}
        ${a.note ? '<span class="badge outline" title="Has a private note">✎</span>' : ''}
        ${speakBadge(s)}
      </div></li>`;
  }).join('');
  highlight($('#list'));
}

function renderDetail() {
  const el = $('#detail');
  const s = D.submissions.find((x) => x.code === S.sel);
  $('#view-proposals').classList.toggle('has-detail', !!s);
  if (!s) {
    const a = D.submissions.filter((x) => ann(x.code).verdict).length;
    el.innerHTML = `<div class="empty" style="padding-top:18vh"><div class="big">🛠️</div>
      <h2 style="margin:0 0 6px">${esc(D.track.name)}</h2>
      <p class="muted">${D.submissions.length} proposals · you've triaged ${a}.<br>Pick one on the left, or press <kbd>j</kbd> to start.</p>
      <p class="muted small" style="overflow-wrap:anywhere">Track CfP: <span class="prose">${md(D.track.description)}</span></p></div>`;
    return;
  }
  const a = ann(s.code);
  const sp = s.speakers.map((c) => D.speakers[c]).filter(Boolean);
  const hist = D.changes.filter((c) => c.code === s.code);
  const sc = avgScore(s);
  const idx = visible.findIndex((x) => x.code === s.code);
  el.innerHTML = `<div class="detail-inner">
    <div class="crumbs">
      <button class="btn ghost sm back" data-back>← List</button>
      <code>${esc(s.code)}</code>
      <span class="badge ${STATE_CLASS[s.state] || ''}">${esc(STATE_LABEL[s.state] || s.state)}</span>
      ${s.pending_state ? `<span class="badge maybe">pending: ${esc(s.pending_state)}</span>` : ''}
      <span>${esc(s.type || '')}</span><span>·</span><span title="${esc(s.requested_src || 'The speaker did not state a length in the notes; the CfP default is 20 min. Pretalx lists ' + (s.duration || '?') + ' min for every proposal.')}">${s.requested_minutes ? `asks ${s.requested_minutes} min` : 'length not stated'}</span>
      ${s.is_featured ? '<span class="badge brand">featured</span>' : ''}
      ${s.tags.map((t) => `<span class="badge">${esc(t)}</span>`).join('')}
      <div class="detail-actions">
        ${idx >= 0 ? `<span class="faint small" style="align-self:center">${idx + 1} / ${visible.length}</span>` : ''}
        <button class="btn ghost sm" data-nav="-1" title="Previous (k)">↑</button>
        <button class="btn ghost sm" data-nav="1" title="Next (j)">↓</button>
        <button class="btn ghost sm" data-copylink title="Copy link to this proposal">Copy link</button>
        <a class="btn sm" href="${esc(s.url)}" target="_blank" rel="noopener" title="Open in Pretalx (o)">Pretalx ↗</a>
      </div>
    </div>
    <h1>${esc(s.title)}</h1>
    <div class="speaker-line">${sp.map((p) => `<span class="speaker-pill" data-scroll="spk-${p.code}">${avatar(p)}${esc(p.name)}${company(p) ? `<span class="faint small">\u00b7 ${esc(company(p))}</span>` : ''}</span>`).join('')}
      ${(s.research || []).map((r) => `<span class="speaker-pill" title="Name from co-organizer research; Pretalx hides this profile">${avatar({ name: r.name })}${esc(r.name)}${r.company ? `<span class="faint small">\u00b7 ${esc(r.company)}</span>` : ''}</span>`).join('')}
      ${!sp.length && !(s.research || []).length ? '<span class="muted">Speaker hidden by Pretalx</span>' : ''}</div>
    ${pitchBox(s)}
    ${typeof projectsBox === 'function' ? projectsBox(s) : ''}
    ${typeof picksBox === 'function' ? picksBox(s) : ''}

    <div class="triage">
      <div class="triage-row">
        <span class="triage-label">My verdict</span>
        <div class="seg">${Object.entries(VERDICTS).map(([k, v]) => `<button class="${k} ${a.verdict === k ? 'on' : ''}" data-verdict="${k}" title="${v} (${k[0]})">${v}</button>`).join('')}</div>
        <button class="starbtn ${a.starred ? 'on' : ''}" data-star title="Star (s)">${a.starred ? '★ Starred' : '☆ Star'}</button>
        <div class="labels" id="labels">
          ${(a.labels || []).map((l) => `<span class="badge label-badge">#${esc(l)}<button data-unlabel="${esc(l)}" title="Remove">×</button></span>`).join('')}
          <input id="label-in" list="label-list" placeholder="+ label" maxlength="40">
          <datalist id="label-list">${allLabels().map((l) => `<option value="${esc(l)}">`).join('')}</datalist>
        </div>
      </div>
      ${typeof schDetailRow === 'function' ? schDetailRow(s) : ''}
      <textarea class="note" id="note" placeholder="Private notes — only stored on this VM (n)">${esc(a.note)}</textarea>
      <div class="triage-row"><span class="saved" id="saved">${a.updated_at ? 'Saved ' + relTime(a.updated_at) : 'Stored locally, never sent to Pretalx'}</span></div>
    </div>

    <div id="hl">
    <div class="section"><h3>Abstract</h3><div class="card prose">${md(s.abstract) || '<span class="faint">—</span>'}</div></div>
    ${s.description ? `<div class="section"><h3>Description</h3><div class="card prose">${md(s.description)}</div></div>` : ''}
    ${s.notes ? `<div class="section"><h3>Notes for the organisers</h3><div class="card prose callout">${md(s.notes)}</div></div>` : ''}
    ${s.internal_notes ? `<div class="section"><h3>Internal notes</h3><div class="card prose callout internal">${md(s.internal_notes)}</div></div>` : ''}

    <div class="section"><h3>Speaker${sp.length > 1 ? 's' : ''}</h3><div class="card">
      ${sp.map((p) => speakerCard(p, s.code)).join('')}
      ${(s.research || []).map((r) => `<div class="spk-card">${avatar({ name: r.name }, 'lg')}<div style="min-width:0;flex:1"><div class="spk-name">${esc(r.name)} <span class="badge outline" title="Pretalx does not expose this speaker's profile through the API; details come from the co-organizer's research doc">from research doc</span></div>${companyLine(r)}${researchBlock(r)}</div></div>`).join('')}
      ${s.hidden_speakers > (s.research || []).length ? `<div class="hidden-note">\u26a0\ufe0f ${s.hidden_speakers - (s.research || []).length} speaker profile${s.hidden_speakers - (s.research || []).length > 1 ? 's are' : ' is'} not exposed by the Pretalx API (often an unconfirmed co-speaker or incomplete profile). Open in Pretalx to see ${s.hidden_speakers > 1 ? 'them' : 'it'}.</div>` : ''}
    </div></div>

    <div class="section"><h3>Reviews ${s.reviews.length ? `<span class="badge" style="background:${scoreColor(sc)};color:${scoreText(sc)}">avg ${sc != null ? sc.toFixed(1) : '–'}</span>` : ''}</h3><div class="card">
      ${s.reviews.map(reviewCard).join('') || '<span class="faint">No reviews visible to you yet.</span>'}
    </div></div>

    ${s.answers.length ? `<div class="section"><h3>CfP answers</h3><div class="card qa">${s.answers.map((x) => `<div class="q">${esc(x.question)}</div><div class="prose">${answerHtml(x.answer)}</div>`).join('')}</div></div>` : ''}
    ${s.resources.length ? `<div class="section"><h3>Resources</h3><div class="card">${s.resources.map((r) => `<div><a href="${esc(r.resource || r.link || '#')}" target="_blank" rel="noopener">${esc(r.description || r.resource || r.link)}</a></div>`).join('')}</div></div>` : ''}
    </div>

    <div class="section"><h3>History</h3><div class="card">
      ${hist.length ? `<ul class="history">${hist.map((c) => `<li><span class="faint" style="min-width:120px">${esc(relTime(c.synced_at))}</span><span>${describeChange(c, true)}</span></li>`).join('')}</ul>`
        : `<span class="faint">No changes since the first sync (${esc(D.runs.length ? fmtDate(D.runs[D.runs.length - 1].synced_at) : '—')}).</span>`}
    </div></div>
  </div>`;
  highlight($('#hl'));
  el.scrollTop = 0;
}

function speakerCard(p, current) {
  const other = p.submissions.filter((c) => c !== current).map((c) => D.submissions.find((s) => s.code === c)).filter(Boolean);
  const long = (p.biography || '').length > 360;
  return `<div class="spk-card" id="spk-${p.code}">${avatar(p, 'lg')}<div style="min-width:0;flex:1">
    <div class="spk-name">${esc(p.name)}${p.research?.real_name && p.research.real_name !== p.name ? ` <span class="muted small">(${esc(p.research.real_name)})</span>` : ''} <a href="#/speakers" class="small faint" data-gospeaker="${esc(p.code)}" title="Show in Speakers">↗</a></div>
    ${flagBadges(p.research) ? `<div class="flags">${flagBadges(p.research)}</div>` : ''}
    ${companyLine(p.research)}
    ${speakingLine(p.research)}
    ${researchSummary(p.research)}
    <div class="spk-meta">${p.email ? `<a href="mailto:${esc(p.email)}">${esc(p.email)}</a>` : ''}${p.timezone && p.timezone !== 'UTC' ? `<span>🕒 ${esc(p.timezone)}</span>` : ''}
      ${p.answers.map((x) => `<span title="${esc(x.question)}">${esc(x.question.length > 24 ? x.question.slice(0, 22) + '…' : x.question)}: <b>${esc(x.answer)}</b></span>`).join('')}</div>
    ${p.biography ? `<div class="bio prose ${long ? 'clamp' : ''}">${md(p.biography)}</div>${long ? '<button class="more" data-more>Show more</button>' : ''}` : '<div class="faint small">No biography.</div>'}
    ${researchBlock(p.research)}
    ${other.length ? `<div class="small" style="margin-top:8px"><span class="muted">Also in this track:</span> ${other.map((o) => `<a href="#/proposals/${o.code}">${esc(o.title)}</a>`).join(', ')}</div>` : ''}
  </div></div>`;
}
function answerHtml(a) {
  if (a === 'True' || a === true) return '<span style="color:var(--accept);font-weight:600">✓ Yes</span>';
  if (a === 'False' || a === false) return '<span style="color:var(--reject);font-weight:600">✗ No</span>';
  return md(a) || '<span class="faint">—</span>';
}
function reviewCard(r) {
  const v = num(r.score);
  return `<div class="review"><div class="score" style="background:${scoreColor(v)};color:${scoreText(v)}">${v != null ? (Number.isInteger(v) ? v : v.toFixed(1)) : '–'}</div>
    <div style="flex:1;min-width:0"><div class="small muted">Reviewer <code>${esc(r.user)}</code></div>
      ${(() => { const cs = (Array.isArray(r.scores) ? r.scores : []).filter((c) => c.label && c.label !== String(num(c.value))); return cs.length ? `<div class="cats">${cs.map((c) => `<span class="badge outline" title="score ${esc(num(c.value))}">${esc(c.label)}</span>`).join('')}</div>` : ''; })()}
      <div class="prose">${md(r.text) || '<span class="faint">No comment.</span>'}</div></div></div>`;
}

function select(code, { push = true, scroll = true } = {}) {
  S.sel = code;
  if (code) { S.viewed[code] = new Date().toISOString(); LS.set('viewed', S.viewed); }
  if (push) history.replaceState(null, '', code ? `#/proposals/${code}` : '#/proposals');
  renderDetail();
  $$('#list .item').forEach((li) => li.classList.toggle('sel', li.dataset.code === code));
  if (scroll) $(`#list .item[data-code="${code}"]`)?.scrollIntoView({ block: 'nearest' });
  // refresh unread badge of the opened item lazily
  clearTimeout(select._t); select._t = setTimeout(() => { if (S.f.unread) return; renderFilters(); $$(`#list .item[data-code="${code}"] .badge.brand, #list .item[data-code="${code}"] .unseen-dot`).forEach((x) => x.remove()); }, 400);
}
function move(d) {
  if (!visible.length) return;
  let i = visible.findIndex((s) => s.code === S.sel);
  i = i < 0 ? (d > 0 ? 0 : visible.length - 1) : Math.max(0, Math.min(visible.length - 1, i + d));
  select(visible[i].code);
}

async function setVerdict(v) {
  if (!S.sel) return;
  const cur = ann(S.sel).verdict;
  const next = cur === v ? null : v;
  await saveAnn(S.sel, { verdict: next });
  toast(next ? `Marked “${VERDICTS[next]}”` : 'Verdict cleared');
  refreshAfterAnn();
}
async function toggleStar() { if (!S.sel) return; const st = !ann(S.sel).starred; await saveAnn(S.sel, { starred: st }); toast(st ? 'Starred' : 'Unstarred'); refreshAfterAnn(); }
function refreshAfterAnn() {
  const scroll = $('#detail').scrollTop, ls = $('#list').scrollTop;
  renderFilters(); renderList(); renderDetail();
  $('#detail').scrollTop = scroll; $('#list').scrollTop = ls;
}

/* ---------- speakers view ---------- */
S.sp = LS.get('spview', { f: null, sort: 'company' });
if (S.sp.f?.startsWith('flag:') && !FLAG[S.sp.f.slice(5)]) S.sp.f = null;  // saved before a flag was retired
function speakerList() {
  const q = $('#sq').value.trim().toLowerCase();
  const f = S.sp.f;
  const by = {
    company: (a, b) => (company(a) ? 0 : 1) - (company(b) ? 0 : 1) || (company(a) || '').localeCompare(company(b) || '') || a.name.localeCompare(b.name),
    name: (a, b) => a.name.localeCompare(b.name),
    proposals: (a, b) => b.submissions.length - a.submissions.length || a.name.localeCompare(b.name),
    speaking: (a, b) => speakRank(a) - speakRank(b) || a.name.localeCompare(b.name),
  };
  return Object.values(D.speakers).filter((p) => {
    const r = p.research;
    if (f === 'company' && !company(p)) return false;
    if (f === 'linkedin' && !r?.linkedin) return false;
    if (f === 'github' && !r?.github) return false;
    if (f === 'unsure' && !uncertain(r)) return false;
    if (f === 'missing' && r) return false;
    if (f?.startsWith('flag:') && !flagsOf(r).includes(f.slice(5))) return false;
    return !q || speakerHay(p).includes(q);
  }).sort(by[S.sp.sort] || by.company);
}
// best speaking record first: FOSDEM (returning to this devroom, then by number of talks), video elsewhere, the rest
function speakRank(p) {
  const k = p.research?.speaking;
  if (!k) return 5e3;
  const nf = (k.fosdem || []).filter((t) => !t.intro).length;
  return { fosdem: 0, video: 1e3, talks: 2e3, none: 3e3 }[k.tier] - (k.own_years?.length ? 500 : 0) - nf * 10 - (k.videos || []).length - (k.watch_first ? 1 : 0);
}
function speakerHay(p) {
  const r = p.research || {}, k = r.speaking || {};
  return [p.name, p.email, p.biography, r.company, r.company_detail, r.role, r.real_name, r.summary, r.open_source, r.note, r.doc_note,
    r.github, r.website, ...flagsOf(r).map((f) => FLAG[f]?.[0] || f), ...(r.talks || []).flatMap((t) => [t.title, t.event]),
    ...(k.fosdem || []).flatMap((t) => ['fosdem ' + t.year, t.title, t.track]), ...(k.videos || []).flatMap((v) => [v.title, v.event]),
    ...p.submissions.map((c) => D.submissions.find((s) => s.code === c)?.title)].join(' ').toLowerCase();
}
function speakerTile(p) {
  return `<div class="sp-tile" id="sp-${esc(p.code)}">${avatar(p, 'lg')}<div style="min-width:0;flex:1">
      <div class="spk-name">${esc(p.name)}${p.research?.real_name && p.research.real_name !== p.name ? ` <span class="muted small" title="Real name (research)">(${esc(p.research.real_name)})</span>` : ''}${!p.research && D.research ? ' <span class="badge outline" title="No research for this speaker yet">not researched</span>' : ''}</div>
      ${flagBadges(p.research) ? `<div class="flags">${flagBadges(p.research)}</div>` : ''}
      ${companyLine(p.research)}
      ${speakingLine(p.research)}
      ${researchSummary(p.research, { clamp: true }) || (p.biography ? `<div class="bio small muted clamp" style="-webkit-line-clamp:2">${esc(p.biography.slice(0, 400))}</div>` : '')}
      <div class="spk-meta">${p.email ? `<a href="mailto:${esc(p.email)}">${esc(p.email)}</a>` : ''}</div>
      <ul class="talks">${p.submissions.map((c) => D.submissions.find((s) => s.code === c)).filter(Boolean).map((s) => {
        const v = ann(s.code).verdict;
        return `<li>${v ? `<span class="badge ${v}">${VERDICTS[v][0]}</span>` : '<span class="badge">\u00b7</span>'}<a href="#/proposals/${s.code}">${esc(s.title)}</a></li>`;
      }).join('')}</ul>${researchBlock(p.research)}</div></div>`;
}
function researchSource(total) {
  const R = D.research;
  if (!R) return '';
  const days = (R.web_dates || []).map(fmtDay);
  const done = R.researched >= total ? '<b>Every speaker has been researched.</b>' : `<b>${total - R.researched} speaker${total - R.researched > 1 ? 's' : ''} not researched yet.</b>`;
  return `${done} Profiles combine web research of ${R.web} speakers${days.length ? ` (${esc(days.join(', '))})` : ''} ${R.source ? ` with the co-organizer doc <b>${esc(R.source)}</b> (${esc(R.research_date || '?')}, ${R.matched} speakers)` : ''}. Each fact needs a source that ties it to the same person; <span class="badge conf-probable">probable</span> / <span class="badge conf-unresolved">unresolved</span> mark weaker evidence, and <span class="badge alt">\u2260</span> means the two sources disagree. Open <i>Research</i> on a card for the evidence.`;
}
function renderSpeakers() {
  const all = Object.values(D.speakers), list = speakerList();
  const n = (fn) => all.filter(fn).length;
  const chip = (v, label, c) => `<span class="chip ${S.sp.f === v ? 'on' : ''}" data-spf="${v}">${label} <span class="n">${c}</span></span>`;
  const companies = new Set(all.map(company).filter(Boolean));
  $('#speaker-tools').innerHTML = `<div class="filters">
      ${chip('company', '\ud83c\udfe2 Company known', n((p) => company(p)))}
      ${chip('linkedin', 'LinkedIn', n((p) => p.research?.linkedin))}
      ${chip('github', 'GitHub', n((p) => p.research?.github))}
      ${chip('unsure', 'Needs a second look', n((p) => uncertain(p.research)))}
      ${D.research && n((p) => !p.research) ? chip('missing', 'Not researched', n((p) => !p.research)) : ''}
      <span class="chip-sep"></span>
      ${FLAG_FILTERS.map(([k, label]) => chip('flag:' + k, label, n((p) => flagsOf(p.research).includes(k)))).join('')}
      <span class="chip-sep"></span>
      ${SPEAK_FILTERS.map(([k, label]) => chip('flag:' + k, label, n((p) => flagsOf(p.research).includes(k)))).join('')}
    </div>
    <div class="listmeta-right"><span class="muted small">${list.length} speakers \u00b7 ${companies.size} companies</span>
      <select id="sp-sort"><option value="company">Group by company</option><option value="name">Name</option><option value="proposals">Most proposals</option><option value="speaking">Speaking record</option></select></div>`;
  $('#sp-sort').value = S.sp.sort;
  $('#research-src').innerHTML = researchSource(all.length);
  let html = '';
  if (S.sp.sort === 'company') {
    const groups = new Map();
    list.forEach((p) => { const k = company(p) || ''; if (!groups.has(k)) groups.set(k, []); groups.get(k).push(p); });
    const singles = [];
    for (const [k, ps] of groups) if (k && ps.length === 1) { singles.push(...ps); groups.delete(k); }
    const unknown = groups.get(''); groups.delete('');
    const ordered = [...groups.entries()].sort((a, b) => b[1].length - a[1].length || a[0].localeCompare(b[0]));
    if (singles.length) ordered.push(['\u0001', singles]);
    if (unknown) ordered.push(['', unknown]);
    for (const [k, ps] of ordered) {
      if (k === '\u0001') { html += `<div class="co-group"><div class="co-head"><h3>Other companies</h3><span class="muted small">one speaker each \u00b7 ${ps.length} speakers</span></div><div class="speaker-grid">${ps.map(speakerTile).join('')}</div></div>`; continue; }
      const props = new Set(ps.flatMap((p) => p.submissions)).size;
      html += `<div class="co-group"><div class="co-head"><h3>${k ? esc(k) : '<span class="muted">Company unknown</span>'}</h3><span class="muted small">${ps.length} speaker${ps.length > 1 ? 's' : ''} \u00b7 ${props} proposal${props > 1 ? 's' : ''}</span>${k ? `<a href="#" class="small" data-gocompany="${esc(k)}">show proposals \u2192</a>` : ''}</div>
        <div class="speaker-grid">${ps.map(speakerTile).join('')}</div></div>`;
    }
  } else html = `<div class="speaker-grid">${list.map(speakerTile).join('')}</div>`;
  $('#speaker-grid').innerHTML = html || '<div class="empty">No speakers match.</div>';
}

/* ---------- organizers ---------- */
let O = null;                 // data from /api/organizers
const OWN = () => D?.track?.name || 'AI Plumbers';
const SOC = {
  linkedin: ['LinkedIn', LI_ICON],
  twitter: ['X', '<svg viewBox="0 0 24 24" width="12" height="12"><path fill="currentColor" d="M17.75 3h3.07l-6.7 7.66L22 21h-6.17l-4.83-6.32L5.47 21H2.4l7.17-8.2L2 3h6.33l4.37 5.77zm-1.08 16.17h1.7L7.4 4.73H5.58z"/></svg>'],
  mastodon: ['Mastodon', '<svg viewBox="0 0 24 24" width="13" height="13"><path fill="currentColor" d="M21.3 13.9c-.3 1.5-2.6 3.2-5.3 3.5-1.4.2-2.8.3-4.2.3-2.3-.1-4.1-.6-4.1-.6v.7c.3 2.4 2.4 2.6 4.4 2.6 2 .1 3.8-.5 3.8-.5l.1 1.8s-1.4.8-4 .9c-1.4.1-3.1 0-5.2-.6C2.4 20.9 1.6 16.1 1.5 11.2V7.3C1.5 2.4 4.7.9 4.7.9 6.3.2 9.1-.1 12 0h.1c2.9 0 5.7.3 7.3 1 0 0 3.2 1.4 3.2 6.3 0 0 0 3.7-.5 6.2zM18 8.1c0-1.2-.3-2.2-.9-2.9-.7-.7-1.5-1.1-2.6-1.1-1.2 0-2.1.5-2.7 1.4l-.6 1-.6-1C10 4.6 9.1 4.1 7.9 4.1c-1 0-1.9.4-2.5 1.1-.6.7-.9 1.7-.9 2.9v5.8h2.3V8.3c0-1.2.5-1.8 1.5-1.8 1.1 0 1.7.7 1.7 2.1v3.1h2.3V8.6c0-1.4.6-2.1 1.7-2.1 1 0 1.5.6 1.5 1.8v5.6H18z"/></svg>'],
  bluesky: ['Bluesky', '<svg viewBox="0 0 24 24" width="13" height="13"><path fill="currentColor" d="M5.2 3.3C7.7 5.2 10.4 9 11.4 11c1-2 3.7-5.8 6.2-7.7 1.8-1.4 4.8-2.4 4.8.9 0 .7-.4 5.5-.6 6.3-.8 2.8-3.6 3.5-6.2 3.1 4.5.8 5.6 3.3 3.2 5.8-4.6 4.7-6.6-1.2-7.1-2.7l-.3-.8-.3.8c-.5 1.5-2.5 7.4-7.1 2.7-2.4-2.5-1.3-5 3.2-5.8-2.6.4-5.4-.3-6.2-3.1C.6 9.7.2 4.9.2 4.2c0-3.3 3-2.3 4.8-.9z"/></svg>'],
  github: ['GitHub', '<svg viewBox="0 0 24 24" width="13" height="13"><path fill="currentColor" d="M12 .5a12 12 0 0 0-3.8 23.4c.6.1.8-.3.8-.6v-2.2c-3.3.7-4-1.4-4-1.4-.6-1.4-1.4-1.8-1.4-1.8-1-.7.1-.7.1-.7 1.2.1 1.8 1.2 1.8 1.2 1 1.8 2.8 1.3 3.5 1 .1-.8.4-1.3.7-1.6-2.7-.3-5.5-1.3-5.5-5.9 0-1.3.5-2.4 1.2-3.2-.1-.3-.5-1.5.1-3.2 0 0 1-.3 3.3 1.2a11.5 11.5 0 0 1 6 0C17.3 4.6 18.3 5 18.3 5c.7 1.7.2 2.9.1 3.2.8.8 1.2 1.9 1.2 3.2 0 4.6-2.8 5.6-5.5 5.9.4.4.8 1.1.8 2.2v3.3c0 .3.2.7.8.6A12 12 0 0 0 12 .5z"/></svg>'],
  gitlab: ['GitLab', '<svg viewBox="0 0 24 24" width="13" height="13"><path fill="currentColor" d="m23.6 9.6-.03-.09L20.3.98a.85.85 0 0 0-1.62.06l-2.2 6.75H7.53L5.33 1.04A.85.85 0 0 0 3.7.98L.44 9.5l-.03.09a6.06 6.06 0 0 0 2 7l.01.01 4.98 3.73 2.47 1.87 1.5 1.13a1 1 0 0 0 1.22 0l1.5-1.13 2.47-1.87 5-3.75a6.06 6.06 0 0 0 2.04-6.99z"/></svg>'],
  website: ['Website', '<svg viewBox="0 0 24 24" width="13" height="13"><path fill="currentColor" d="M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20zm6.9 6h-3a15.7 15.7 0 0 0-1.3-3.6A8 8 0 0 1 18.9 8zM12 4c.8 1.2 1.5 2.5 1.9 4h-3.8c.4-1.5 1.1-2.8 1.9-4zM4.3 14a8.2 8.2 0 0 1 0-4h3.4a16.5 16.5 0 0 0 0 4zm.8 2h3a15.7 15.7 0 0 0 1.3 3.6A8 8 0 0 1 5.1 16zm3-8h-3a8 8 0 0 1 4.3-3.6C8.8 5.5 8.4 6.7 8.1 8zM12 20c-.8-1.2-1.5-2.5-1.9-4h3.8c-.4 1.5-1.1 2.8-1.9 4zm2.3-6H9.7a14.7 14.7 0 0 1 0-4h4.6a14.7 14.7 0 0 1 0 4zm.3 5.6c.6-1.1 1-2.3 1.3-3.6h3a8 8 0 0 1-4.3 3.6zm1.7-5.6a16.5 16.5 0 0 0 0-4h3.4a8.2 8.2 0 0 1 0 4z"/></svg>'],
  blog: ['Blog', '\u270e'],
  youtube: ['YouTube', '\u25b6'],
  wikipedia: ['Wikipedia', 'W'],
};
const orgPerson = (id) => O.people[id];
function orgSpeaker(p) {
  // organizer who is also a speaker in the own track
  if (!D) return null;
  const nk = (s) => (s || '').normalize('NFKD').replace(/[^\w ]/g, '').toLowerCase().split(/\s+/).filter(Boolean);
  const pn = nk(p.name);
  return Object.values(D.speakers).find((s) => (s.email && p.emails.includes(s.email.toLowerCase())) ||
    (pn.length > 1 && (() => { const sn = nk(s.name); return sn.length > 1 && sn[0] === pn[0] && sn[sn.length - 1] === pn[pn.length - 1]; })())) || null;
}
function socialRow(p) {
  const out = Object.keys(SOC).filter((k) => p.links[k]).map((k) => {
    const c = p.link_confidence[k], low = c === 'low' || c === 'medium';
    return `<a class="soc soc-${k} ${low ? 'unsure' : ''}" href="${esc(p.links[k])}" target="_blank" rel="noopener noreferrer" title="${SOC[k][0]}${c ? ' \u00b7 ' + c + ' confidence' : ''}\n${esc(p.links[k])}">${SOC[k][1]}<span>${SOC[k][0]}${low ? '?' : ''}</span></a>`;
  });
  p.other_links.slice(0, 6).forEach((o) => out.push(`<a class="soc" href="${esc(o.url)}" target="_blank" rel="noopener noreferrer" title="${esc(o.url)}"><span>${esc(o.label)}</span></a>`));
  return out.length ? `<div class="soc-row">${out.join('')}</div>` : '';
}
function ghAvatar(p, cls = 'lg') {
  const m = (p.links.github || '').match(/github\.com\/([A-Za-z0-9-]+)\/?$/);
  const fallback = `<span class="avatar ${cls}" style="background:hsl(${hue(p.name)} 45% 48%)">${esc(initials(p.name))}</span>`;
  return m && S.org.avatars ? `<span class="avatar ${cls} img" style="background:hsl(${hue(p.name)} 45% 48%)"><img src="https://github.com/${m[1]}.png?size=96" alt="" loading="lazy" referrerpolicy="no-referrer" onerror="this.remove()">${esc(initials(p.name))}</span>` : fallback;
}
function orgTile(p, here) {
  const sp = orgSpeaker(p), own = p.devrooms.includes(OWN());
  const other = p.devrooms.filter((d) => d !== here);
  const role = here && p.roles[here] && p.roles[here] !== 'organizer' ? `<span class="badge outline">${esc(p.roles[here])}</span>` : '';
  const conf = p.confidence && p.confidence !== 'high' ? `<span class="badge conf-${p.confidence === 'low' ? 'unresolved' : 'probable'}" title="Overall identity confidence of the web research">${esc(p.confidence)} confidence</span>` : '';
  const sub = [p.title, p.affiliation].filter(Boolean);
  const details = [
    p.networking_notes && `<div class="org-why"><b>Why talk to them:</b> ${esc(p.networking_notes)}</div>`,
    p.projects.length && `<div><b>Projects</b><ul>${p.projects.map((x) => `<li>${esc(x)}</li>`).join('')}</ul></div>`,
    p.fosdem_history && `<div><b>FOSDEM history</b> ${esc(p.fosdem_history)}</div>`,
    p.talks.length && `<div><b>Talks</b><ul>${p.talks.map((t) => `<li>${t.url ? `<a href="${esc(t.url)}" target="_blank" rel="noopener noreferrer">${esc(t.title)}</a>` : esc(t.title)}${t.event ? ` <span class="muted">\u00b7 ${esc(t.event)}</span>` : ''}</li>`).join('')}</ul></div>`,
    p.aliases.length && `<div><b>Also known as</b> ${p.aliases.map(esc).join(', ')}</div>`,
    p.sources.length && `<div class="srcs"><b>Sources</b> ${p.sources.map((u, i) => `<a href="${esc(u)}" target="_blank" rel="noopener noreferrer" title="${esc(u)}">[${i + 1}]</a>`).join(' ')}</div>`,
  ].filter(Boolean).join('');
  return `<div class="sp-tile org-tile ${own ? 'own' : ''}" id="org-${esc(p.id)}">${ghAvatar(p)}<div style="min-width:0;flex:1">
    <div class="spk-name">${esc(p.name)} ${role} ${conf}</div>
    ${sub.length ? `<div class="co-line">${p.title ? esc(p.title) + (p.affiliation ? ' \u00b7 ' : '') : ''}${p.affiliation ? `<b>${esc(p.affiliation)}</b>` : ''}</div>` : '<div class="co-line muted">affiliation unknown</div>'}
    <div class="spk-meta">${p.location ? `<span>\ud83d\udccd ${esc(p.location)}</span>` : ''}${p.emails.map((e) => `<a href="mailto:${esc(e)}">${esc(e)}</a>`).join(' ')}</div>
    ${socialRow(p)}
    ${p.bio ? (p.bio.length > 260 ? `<div class="bio small clamp" style="-webkit-line-clamp:4">${esc(p.bio)}</div><a href="#" class="small" data-more onclick="event.preventDefault()">Show more</a>` : `<div class="bio small">${esc(p.bio)}</div>`) : ''}
    ${p.tags.length ? `<div class="tag-row">${p.tags.slice(0, 8).map((t) => `<span class="tag" data-otag="${esc(t)}">${esc(t)}</span>`).join('')}</div>` : ''}
    <div class="org-badges">${sp ? `<a class="badge accept" href="#/speakers" title="Also a speaker in ${esc(OWN())}">\ud83c\udfa4 speaking in ${esc(OWN())}</a>` : ''}
      ${other.length ? `${here ? 'Also runs' : 'Devrooms'}: ${other.map((d) => `<a href="#" class="badge ${d === OWN() ? 'info' : 'outline'}" data-odev="${esc(d)}">${esc(d)}</a>`).join(' ')}` : ''}</div>
    ${details ? `<details class="research"><summary>Profile, projects &amp; sources</summary><div class="org-more">${details}</div></details>` : ''}
  </div></div>`;
}
function orgMatch(p, q) {
  if (!q) return true;
  return [p.name, ...p.aliases, p.affiliation, p.title, p.location, p.bio, p.networking_notes, p.fosdem_history, ...p.emails, ...p.devrooms, ...p.projects, ...p.tags,
    ...p.talks.map((t) => t.title), ...Object.values(p.links)].join(' ').toLowerCase().includes(q);
}
function orgFilter(p) {
  const f = S.org.f;
  if (f === 'own') return p.devrooms.includes(OWN());
  if (f === 'multi') return p.devrooms.length > 1;
  if (f === 'linkedin') return !!p.links.linkedin;
  if (f === 'social') return !!(p.links.twitter || p.links.mastodon || p.links.bluesky);
  if (f === 'speaker') return !!orgSpeaker(p);
  if (f === 'unsure') return p.confidence && p.confidence !== 'high';
  if (f && f.startsWith('tag:')) return p.tags.includes(f.slice(4));
  return true;
}
function orgList() {
  const q = $('#oq').value.trim().toLowerCase();
  return Object.values(O.people).filter((p) => orgFilter(p) && orgMatch(p, q));
}
function renderOrganizers() {
  if (!O) { $('#org-grid').innerHTML = '<div class="empty">Loading\u2026</div>'; loadOrganizers(); return; }
  const all = Object.values(O.people), list = orgList(), ids = new Set(list.map((p) => p.id));
  const n = (fn) => all.filter(fn).length;
  const chip = (v, label, c) => `<span class="chip ${S.org.f === v ? 'on' : ''}" data-of="${esc(v)}">${label} <span class="n">${c}</span></span>`;
  const tagCount = {}; all.forEach((p) => p.tags.forEach((t) => (tagCount[t] = (tagCount[t] || 0) + 1)));
  const topTags = Object.entries(tagCount).sort((a, b) => b[1] - a[1]).slice(0, 14);
  $('#org-tools').innerHTML = `<div class="filters">
      ${chip('speaker', '\ud83c\udfa4 Speaking in ' + esc(OWN()), n((p) => orgSpeaker(p)))}
      ${chip('linkedin', 'LinkedIn', n((p) => p.links.linkedin))}
      ${chip('social', 'X / Mastodon / Bluesky', n((p) => p.links.twitter || p.links.mastodon || p.links.bluesky))}
      ${chip('unsure', 'Uncertain identity', n((p) => p.confidence && p.confidence !== 'high'))}
      ${S.org.f && S.org.f.startsWith('tag:') ? chip(S.org.f, '#' + esc(S.org.f.slice(4)), tagCount[S.org.f.slice(4)] || 0) : ''}
    </div>
    <div class="listmeta-right"><span class="muted small">${list.length} organizers</span>
      <select id="org-sort"><option value="devroom">Group by devroom</option><option value="company">Group by company</option><option value="name">Name A\u2013Z</option></select>
      <label class="small muted" title="Load profile photos from GitHub"><input type="checkbox" id="org-avatars" ${S.org.avatars ? 'checked' : ''}> photos</label></div>
    ${topTags.length ? `<div class="tag-row tag-cloud">${topTags.map(([t, c]) => `<span class="tag ${S.org.f === 'tag:' + t ? 'on' : ''}" data-otag="${esc(t)}">${esc(t)} <span class="n">${c}</span></span>`).join('')}</div>` : ''}`;
  $('#org-sort').value = S.org.sort;
  const pending = O.devrooms.filter((d) => d.pending).length, empty = O.devrooms.filter((d) => !d.pending && !d.people.length).length;
  $('#org-src').innerHTML = O.files.length ? `The ${esc(OWN())} team list comes from the list you provided, cross-checked against the public call for participation; profiles come from web research. Dashed links / <span class="badge conf-probable">medium</span> marks are less certain matches, so double-check before reaching out.  Updated ${relTime(O.generated_at)}.` : 'Organizer research is in progress\u2026';
  const q = $('#oq').value.trim(), filtered = q || S.org.f;
  let html = '';
  if (S.org.sort === 'devroom') {
    const rooms = [...O.devrooms].sort((a, b) => (b.track === OWN()) - (a.track === OWN()) || a.track.localeCompare(b.track));
    const shown = rooms.filter((d) => d.people.some((id) => ids.has(id)) || (!filtered && true) || d.track.toLowerCase().includes(q.toLowerCase()));
    $('#org-jump').innerHTML = shown.length > 4 ? `<details ${S.org.jump ? 'open' : ''} ontoggle="S.org.jump=this.open;LS.set('orgview',S.org)"><summary>Jump to devroom <span class="muted">(${shown.length})</span></summary><div class="jump-list">${shown.map((d) => `<a href="#" data-odev="${esc(d.track)}" class="${d.people.length ? '' : 'muted'}">${esc(d.track)}${d.people.length ? ` <span class="n">${d.people.length}</span>` : ''}</a>`).join('')}</div></details>` : '';
    for (const d of shown) {
      const ps = d.people.filter((id) => ids.has(id) || (q && d.track.toLowerCase().includes(q.toLowerCase()) && !S.org.f)).map(orgPerson);
      const em = (d.contact_emails || []).map((e) => `<a href="mailto:${esc(e)}">${esc(e)}</a>`).join(' ');
      html += `<div class="co-group org-room ${d.track === OWN() ? 'own' : ''}" id="room-${esc(d.track_id)}"><div class="co-head"><h3>${esc(d.track)}</h3>
        <span class="muted small">${d.pending ? 'research pending' : d.people.length ? `${d.people.length} organizer${d.people.length > 1 ? 's' : ''}` : 'no organizers named publicly'}</span>
        ${d.cfp_url ? `<a class="small" href="${esc(d.cfp_url)}" target="_blank" rel="noopener noreferrer">CfP \u2197</a>` : ''}
        ${d.website && d.website !== d.cfp_url ? `<a class="small" href="${esc(d.website)}" target="_blank" rel="noopener noreferrer">site \u2197</a>` : ''}
        ${em ? `<span class="small">${em}</span>` : ''}</div>
        ${d.notes || d.organizer_discovery ? `<p class="small muted room-note">${esc([d.notes, d.organizer_discovery].filter(Boolean).join(' \u00b7 '))}</p>` : ''}
        ${ps.length ? `<div class="speaker-grid">${ps.map((p) => orgTile(p, d.track)).join('')}</div>` : ''}</div>`;
    }
  } else if (S.org.sort === 'company') {
    $('#org-jump').innerHTML = '';
    const g = new Map(); list.forEach((p) => { const k = p.affiliation || ''; if (!g.has(k)) g.set(k, []); g.get(k).push(p); });
    const singles = []; for (const [k, ps] of g) if (k && ps.length === 1) { singles.push(...ps); g.delete(k); }
    const unk = g.get(''); g.delete('');
    const ord = [...g.entries()].sort((a, b) => b[1].length - a[1].length || a[0].localeCompare(b[0]));
    if (singles.length) ord.push(['Other organizations', singles.sort((a, b) => (a.affiliation || '').localeCompare(b.affiliation || ''))]);
    if (unk) ord.push(['Affiliation unknown', unk]);
    for (const [k, ps] of ord) html += `<div class="co-group"><div class="co-head"><h3>${esc(k)}</h3><span class="muted small">${ps.length} organizer${ps.length > 1 ? 's' : ''} \u00b7 ${new Set(ps.flatMap((p) => p.devrooms)).size} devroom(s)</span></div><div class="speaker-grid">${ps.map((p) => orgTile(p, null)).join('')}</div></div>`;
  } else {
    $('#org-jump').innerHTML = '';
    html = `<div class="speaker-grid">${list.sort((a, b) => a.name.localeCompare(b.name)).map((p) => orgTile(p, null)).join('')}</div>`;
  }
  $('#org-grid').innerHTML = html || '<div class="empty">No organizers match.</div>';
  if (q) highlightIn($('#org-grid'), q);
}
function highlightIn(root, q) {
  const ts = q.toLowerCase().split(/\s+/).filter((t) => t.length > 1); if (!ts.length) return;
  const re = new RegExp('(' + ts.map((t) => t.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('|') + ')', 'gi');
  const w = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, { acceptNode: (n) => n.parentElement.closest('a.soc,select,mark') ? NodeFilter.FILTER_REJECT : NodeFilter.FILTER_ACCEPT });
  const nodes = []; while (w.nextNode()) if (re.test(w.currentNode.nodeValue)) nodes.push(w.currentNode);
  for (const n of nodes) { const s = document.createElement('span'); s.innerHTML = esc(n.nodeValue).replace(re, '<mark>$1</mark>'); n.replaceWith(...s.childNodes); }
}
async function loadOrganizers() {
  if (loadOrganizers._p) return loadOrganizers._p;
  loadOrganizers._p = api('/api/organizers').then((o) => {
    O = o; loadOrganizers._p = null;
    $('#tab-count-organizers').textContent = Object.keys(O.people).length || '';
    if (S.tab === 'organizers') renderOrganizers();
  });
  return loadOrganizers._p;
}

/* ---------- overview ---------- */
function renderOverview() {
  const subs = D.submissions, n = subs.length;
  const v = { accept: 0, maybe: 0, reject: 0, none: 0 }, vm = { accept: 0, maybe: 0 };
  for (const s of subs) { const a = ann(s.code).verdict || 'none'; v[a]++; if (vm[a] != null) vm[a] += talkLen(s); }
  const reviewed = subs.filter((s) => s.reviews.length).length;
  const totalMin = subs.reduce((a, s) => a + talkLen(s), 0);
  const budget = num(D.settings.budget_minutes);
  const pct = (x, t) => (t ? (100 * x) / t : 0);
  const triaged = n - v.none;
  const scores = subs.map(avgScore).filter((x) => x != null);
  const hist = Array.from({ length: 11 }, (_, i) => scores.filter((x) => Math.round(x) === i).length);
  const hmax = Math.max(1, ...hist);
  const labels = allLabels().map((l) => [l, subs.filter((s) => (ann(s.code).labels || []).includes(l)).length]).sort((a, b) => b[1] - a[1]);
  const lmax = Math.max(1, ...labels.map((x) => x[1]));
  const durs = {}; subs.forEach((s) => { const k = s.requested_minutes || 0; durs[k] = (durs[k] || 0) + 1; });
  const multi = Object.values(D.speakers).filter((p) => p.submissions.length > 1).sort((a, b) => b.submissions.length - a.submissions.length);
  const coCount = {}; subs.forEach((s) => subCompanies(s).forEach((c) => { coCount[c] = (coCount[c] || 0) + 1; }));
  const cos = Object.entries(coCount).sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]));
  const cmax = Math.max(1, ...cos.map((x) => x[1]));
  const noCo = subs.filter((s) => !subCompanies(s).length).length;
  const gaugeColor = budget && vm.accept > budget ? 'var(--reject)' : 'var(--accept)';

  $('#overview').innerHTML = `
    <div class="page-head"><h1>Overview</h1><span class="muted small">${esc(D.event.name)} · ${esc(D.track.name)} · last sync ${esc(relTime(D.synced_at))}</span></div>
    <div class="stats">
      <div class="stat"><div class="v">${n}</div><div class="l">proposals</div></div>
      <div class="stat"><div class="v">${Object.keys(D.speakers).length}</div><div class="l">speakers</div></div>
      <div class="stat"><div class="v">${mins(totalMin)}</div><div class="l" title="Length asked for in the notes; ${REQ_DEFAULT} min when not stated">of talk time requested</div></div>
      <div class="stat"><div class="v">${triaged}<span class="muted" style="font-size:16px"> / ${n}</span></div><div class="l">triaged by you</div>
        <div class="bar" style="margin-top:10px;height:6px"><span style="width:${pct(triaged, n)}%;background:var(--brand)"></span></div></div>
      <div class="stat"><div class="v">${reviewed}<span class="muted" style="font-size:16px"> / ${n}</span></div><div class="l">have reviews visible to you</div></div>
    </div>
    <div class="grid2">
      <div class="panel"><h3>My triage</h3>
        <div class="bar">${['accept', 'maybe', 'reject'].map((k) => `<span style="width:${pct(v[k], n)}%;background:var(--${k})"></span>`).join('')}</div>
        <div class="legend">${['accept', 'maybe', 'reject'].map((k) => `<span><i style="background:var(--${k})"></i>${VERDICTS[k]} ${v[k]}</span>`).join('')}<span><i style="background:var(--line)"></i>Undecided ${v.none}</span></div>
        <div class="budget"><span>Slot budget for the track</span><input id="budget" type="number" min="0" step="5" value="${budget ?? ''}" placeholder="min"><span class="muted">minutes</span></div>
        <div class="gauge">${budget ? `<span style="width:${Math.min(100, pct(vm.accept, budget))}%;background:${gaugeColor};opacity:.35"></span><span style="left:${Math.min(100, pct(vm.accept, budget))}%;width:${Math.max(0, Math.min(100 - pct(vm.accept, budget), pct(vm.maybe, budget)))}%;background:var(--maybe);opacity:.25"></span>` : ''}
          <div class="txt">${budget ? `Accepted ${mins(vm.accept)} of ${mins(budget)}${vm.accept > budget ? ' — over by ' + mins(vm.accept - budget) : ` · ${mins(budget - vm.accept)} left`} · maybes ${mins(vm.maybe)}` : `Accepted ${mins(vm.accept)} · maybes ${mins(vm.maybe)} — set a budget to compare`}</div></div>
      </div>
      <div class="panel"><h3>Average review score</h3>
        ${scores.length ? `<div style="display:flex;align-items:flex-end;gap:6px;height:110px">${hist.map((h, i) => `<div title="score ≈ ${i}: ${h}" style="flex:1;display:flex;flex-direction:column;align-items:center;gap:4px;height:100%;justify-content:flex-end"><span class="small muted">${h || ''}</span><div style="width:100%;height:${(h / hmax) * 80}%;min-height:${h ? 3 : 0}px;background:${scoreText(i)};border-radius:5px 5px 2px 2px;opacity:.8"></div><span class="small faint">${i}</span></div>`).join('')}</div>`
          : '<p class="muted">No scored reviews visible yet.</p>'}
        <p class="small muted" style="margin:10px 0 0">${D.submissions.reduce((a, s) => a + s.reviews.length, 0)} reviews visible to you across ${reviewed} proposals.</p>
      </div>
      <div class="panel"><h3>My labels</h3>
        ${labels.length ? labels.map(([l, c]) => `<div class="hrow" data-golabel="${esc(l)}"><span>#${esc(l)}</span><div class="track"><span style="width:${(c / lmax) * 100}%;background:#7c3aed"></span></div><span class="n">${c}</span></div>`).join('')
          : '<p class="muted small">Add labels (e.g. <i>inference</i>, <i>hardware</i>, <i>duplicate</i>) on proposals with <kbd>l</kbd> to group them here.</p>'}
      </div>
      <div class="panel"><h3>Requested durations <span class="muted small" style="font-weight:400">\u2014 from the speakers' notes</span></h3>
        ${Object.entries(durs).sort((a, b) => (+a[0] || 999) - (+b[0] || 999)).map(([d, c]) => `<div class="hrow"><span>${+d ? d + ' min' : 'not stated'}</span><div class="track"><span style="width:${pct(c, n)}%"></span></div><span class="n">${c}</span></div>`).join('')}
      </div>
      ${pitchPanel(subs)}
      <div class="panel" style="grid-column:1/-1"><h3>Companies <span class="muted small" style="font-weight:400">\u2014 proposals per affiliation (speaker research)</span></h3>
        ${cos.length ? `<div class="co-cols">${cos.map(([c, k]) => `<div class="hrow" data-gocompany="${esc(c)}"><span title="${esc(c)}" style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${esc(c)}</span><div class="track"><span style="width:${(k / cmax) * 100}%;background:#0e7490"></span></div><span class="n">${k}</span></div>`).join('')}</div>
          <p class="small muted" style="margin:10px 0 0">${noCo} proposal${noCo === 1 ? '' : 's'} without a known company.</p>` : '<p class="muted small">No research data loaded.</p>'}
      </div>
      <div class="panel"><h3>Who is speaking <span class="muted small" style="font-weight:400">\u2014 proposals with at least one such speaker</span></h3>
        ${D.research?.web ? [...FLAG_FILTERS, null, ...SPEAK_FILTERS].map((f) => f ? [f[0], subs.filter((s) => subFlags(s).includes(f[0])).length] : null).map((x) => !x ? '<div class="hsep"></div>' : `<div class="hrow" data-goflag="${esc(x[0])}" title="${esc(FLAG[x[0]][2])}"><span>${esc(WHO[x[0]])}</span><div class="track"><span style="width:${pct(x[1], n)}%;background:${SPEAK_FILTERS.some((f) => f[0] === x[0]) ? '#c2410c' : '#7c5cbf'}"></span></div><span class="n">${x[1]}</span></div>`).join('')
          + `<p class="small muted" style="margin:10px 0 0">From web research of ${D.research.web} of ${Object.keys(D.speakers).length} speakers${D.research.second_pass?.fosdem_years ? `, FOSDEM's schedules ${D.research.second_pass.fosdem_years.join('\u2013')} and recordings checked for ${D.research.second_pass.videos_checked} speakers` : ''}. Click a row to see those proposals.</p>` : '<p class="muted small">No web research loaded.</p>'}
      </div>
      <div class="panel"><h3>Speakers with several proposals</h3>
        ${multi.length ? multi.map((p) => `<div style="display:flex;gap:10px;align-items:flex-start;padding:6px 0;border-bottom:1px solid var(--line)">${avatar(p)}<div><b>${esc(p.name)}</b> <span class="muted small">${p.submissions.length} proposals</span><div class="small">${p.submissions.map((c) => D.submissions.find((s) => s.code === c)).filter(Boolean).map((s) => `<a href="#/proposals/${s.code}">${esc(s.title)}</a>`).join(' · ')}</div></div></div>`).join('') : '<p class="muted small">Every speaker has a single proposal.</p>'}
      </div>
    </div>`;
}

function pitchPanel(subs) {
  if (!subs.some((s) => s.pitch)) return '';
  const n = subs.length, c = (v) => subs.filter((s) => (pitchOf(s) || 'unchecked') === v).length;
  const pct = (a, b) => (b ? (a / b) * 100 : 0);
  const COL = { pitch: 'var(--reject)', risk: 'var(--maybe)', ok: 'var(--accept)', unchecked: 'var(--line-2)' };
  const rows = ['pitch', 'risk', 'ok', 'unchecked'].map((v) => [v, c(v)]).filter(([v, k]) => k || v !== 'unchecked')
    .map(([v, k]) => `<div class="hrow" data-gopitch="${v}" title="${esc(PITCH[v]?.[3] || 'Not checked yet')}"><span>${PITCH[v] ? PITCH[v][0] + ' ' + PITCH[v][2] : 'Not checked yet'}</span><div class="track"><span style="width:${pct(k, n)}%;background:${COL[v]}"></span></div><span class="n">${k}</span></div>`).join('');
  const flagged = subs.filter((s) => ['pitch', 'risk'].includes(pitchOf(s))).sort((a, b) => (pitchOf(a) === 'pitch' ? 0 : 1) - (pitchOf(b) === 'pitch' ? 0 : 1) || a.title.localeCompare(b.title));
  return `<div class="panel" style="grid-column:1/-1"><h3>Vendor-pitch check <span class="muted small" style="font-weight:400">\u2014 does the talk pitch a product? (the speaker's employer alone doesn't count)</span></h3>
    <div class="px-cols"><div>${rows}<p class="small muted" style="margin:10px 0 0">Each proposal was checked on the web: what the talk is about, whether that is open source (repo, licence) and whether the speaker's company sells it. Click a row to list those proposals.</p></div>
    <div class="px-list">${flagged.length ? flagged.map((s) => `<a href="#/proposals/${s.code}" class="px-item"><span class="badge pitch-b ${pitchOf(s)}">${PITCH[pitchOf(s)][0]} ${PITCH[pitchOf(s)][1]}</span><span class="px-t"><b>${esc(s.title)}</b><span class="faint small">${esc([speakerNames(s), subCompanies(s).join(', ')].filter(Boolean).join(' \u00b7 '))}</span><span class="small muted">${esc(s.pitch.reason || '')}</span></span></a>`).join('')
      : '<p class="muted small">No proposal was flagged.</p>'}</div></div></div>`;
}

/* ---------- activity ---------- */
const FIELD = { title: 'title', state: 'state', pending_state: 'pending state', track: 'track', type: 'session type', duration: 'duration', speaker_names: 'speakers', tags: 'tags', abstract: 'abstract', description: 'description', internal_notes: 'internal notes', review_count: 'review count', mean_score: 'mean score' };
const LONG = new Set(['abstract', 'description', 'internal_notes']);
function describeChange(c, short) {
  const s = D.submissions.find((x) => x.code === c.code);
  const t = short ? '' : ` <a href="#/proposals/${c.code}">${esc(s?.title || c.new || c.old || c.code)}</a>`;
  if (c.kind === 'new submission') return `<span class="badge accept">new</span> Proposal submitted${t}`;
  if (c.kind === 'removed') return `<span class="badge reject">removed</span> Proposal deleted${t}`;
  const f = FIELD[c.field] || c.field;
  if (LONG.has(c.field)) return `<span class="badge">edited</span> ${esc(f)} changed${t}
    <details><summary>Show difference</summary><div class="diffbox"><div><b class="diff-old">before</b>\n${esc(c.old || '—')}</div><div><b class="diff-new">after</b>\n${esc(c.new || '—')}</div></div></details>`;
  return `<span class="badge info">${esc(f)}</span>${t} <span class="diff-old">${esc(c.old ?? '—')}</span> → <span class="diff-new">${esc(c.new ?? '—')}</span>`;
}
// renderActivity(): the Activity tab lists the sync reports, see report.js

/* ---------- tabs & routing ---------- */
const TABS = ['proposals', 'speakers', 'projects', 'picks', 'schedule', 'organizers', 'overview', 'activity'];
function route() {
  const [, tab = 'proposals', code] = location.hash.split('/');
  S.tab = TABS.includes(tab) ? tab : 'proposals';
  $$('.view').forEach((v) => v.classList.toggle('active', v.id === 'view-' + S.tab));
  $$('#tabs a').forEach((a) => a.classList.toggle('active', a.dataset.tab === S.tab));
  if (S.tab === 'proposals') { if (code && code !== S.sel) select(code, { push: false }); else if (!code && S.sel) { S.sel = null; renderDetail(); renderList(); } }
  if (S.tab === 'speakers') renderSpeakers();
  if (S.tab === 'projects' && typeof renderProjects === 'function') renderProjects(code);
  if (S.tab === 'picks' && typeof renderPicks === 'function') renderPicks(code);
  if (S.tab === 'schedule' && typeof renderSchedule === 'function') renderSchedule();
  if (S.tab === 'organizers') renderOrganizers();
  if (S.tab === 'overview') renderOverview();
  if (S.tab === 'activity') renderActivity(code);
}
function renderAll() {
  $('#track-name').textContent = D.track.name;
  document.title = `${D.track.name} · ${D.event.name}`;
  $('#tab-count-proposals').textContent = D.submissions.length;
  $('#tab-count-speakers').textContent = Object.keys(D.speakers).length;
  if (typeof rpBadge === 'function') rpBadge();
  if (typeof pjBadge === 'function') pjBadge();
  if (typeof pkBadge === 'function') pkBadge();
  if (S.f.project && !projectName(S.f.project)) { S.f.project = null; saveFilters(); }   // the project is gone (renamed, research redone)
  $('#q').value = S.q; $('#sort').value = S.sort;
  renderFilters(); renderList(); renderDetail(); route();
  if (!O) loadOrganizers();
  if (typeof loadSchedule === 'function') loadSchedule().catch((e) => console.warn('schedule', e));
}

/* ---------- sync status: pollStatus(), startSync() and the sync reports live in report.js ---------- */
async function load() {
  D = await api('/api/data');
  if (S.sel && !D.submissions.some((s) => s.code === S.sel)) S.sel = null;
  renderAll();
}

/* ---------- events ---------- */
function saveFilters() { LS.set('filters', S.f); }
document.addEventListener('click', async (e) => {
  const t = e.target;
  const chip = t.closest('.chip[data-fk]');
  if (chip) { const k = chip.dataset.fk, v = JSON.parse(chip.dataset.fv); S.f[k] = S.f[k] === v ? (typeof v === 'boolean' ? false : null) : v; saveFilters(); renderFilters(); renderList(); return; }
  if (t.closest('[data-clear]')) { e.preventDefault(); Object.keys(S.f).forEach((k) => (S.f[k] = typeof S.f[k] === 'boolean' ? false : null)); S.q = ''; $('#q').value = ''; saveFilters(); renderFilters(); renderList(); return; }
  const item = t.closest('#list .item'); if (item) { select(item.dataset.code, { scroll: false }); return; }
  const vb = t.closest('[data-verdict]'); if (vb) return setVerdict(vb.dataset.verdict);
  if (t.closest('[data-star]')) return toggleStar();
  const nav = t.closest('[data-nav]'); if (nav) return move(+nav.dataset.nav);
  if (t.closest('[data-back]')) { select(null); return; }
  if (t.closest('[data-copylink]')) { navigator.clipboard?.writeText(location.href).then(() => toast('Link copied')); return; }
  const ul = t.closest('[data-unlabel]'); if (ul) { const a = ann(S.sel); await saveAnn(S.sel, { labels: (a.labels || []).filter((l) => l !== ul.dataset.unlabel) }); refreshAfterAnn(); return; }
  const more = t.closest('[data-more]'); if (more) { const b = more.previousElementSibling; b.classList.toggle('clamp'); more.textContent = b.classList.contains('clamp') ? 'Show more' : 'Show less'; return; }
  const sc = t.closest('[data-scroll]'); if (sc) { document.getElementById(sc.dataset.scroll)?.scrollIntoView({ behavior: 'smooth', block: 'center' }); return; }
  const gc = t.closest('[data-gocompany]'); if (gc) { e.preventDefault(); Object.keys(S.f).forEach((k) => (S.f[k] = typeof S.f[k] === 'boolean' ? false : null)); S.f.company = gc.dataset.gocompany; S.q = ''; $('#q').value = ''; saveFilters(); S.sel = null; location.hash = '#/proposals'; renderFilters(); renderList(); renderDetail(); return; }
  const gp = t.closest('[data-gopitch]'); if (gp) { e.preventDefault(); Object.keys(S.f).forEach((k) => (S.f[k] = typeof S.f[k] === 'boolean' ? false : null)); S.f.pitch = gp.dataset.gopitch; S.q = ''; $('#q').value = ''; saveFilters(); S.sel = null; location.hash = '#/proposals'; renderFilters(); renderList(); renderDetail(); return; }
  const gf = t.closest('[data-goflag]'); if (gf) { e.preventDefault(); Object.keys(S.f).forEach((k) => (S.f[k] = typeof S.f[k] === 'boolean' ? false : null)); S.f.flag = gf.dataset.goflag; S.q = ''; $('#q').value = ''; saveFilters(); S.sel = null; location.hash = '#/proposals'; renderFilters(); renderList(); renderDetail(); return; }
  const gs = t.closest('[data-gospeaker]'); if (gs) { e.preventDefault(); S.sp.f = null; $('#sq').value = ''; LS.set('spview', S.sp); location.hash = '#/speakers'; setTimeout(() => { const el = document.getElementById('sp-' + gs.dataset.gospeaker); if (el) { el.scrollIntoView({ block: 'center' }); el.classList.add('flash'); setTimeout(() => el.classList.remove('flash'), 1600); } }, 60); return; }
  const spf = t.closest('[data-spf]'); if (spf) { S.sp.f = S.sp.f === spf.dataset.spf ? null : spf.dataset.spf; LS.set('spview', S.sp); renderSpeakers(); return; }
  const gl = t.closest('[data-golabel]'); if (gl) { Object.keys(S.f).forEach((k) => (S.f[k] = typeof S.f[k] === 'boolean' ? false : null)); S.f.label = gl.dataset.golabel; saveFilters(); location.hash = '#/proposals'; renderFilters(); renderList(); return; }
  const of = t.closest('[data-of]'); if (of) { S.org.f = S.org.f === of.dataset.of ? null : of.dataset.of; LS.set('orgview', S.org); renderOrganizers(); return; }
  const ot = t.closest('[data-otag]'); if (ot) { const v = 'tag:' + ot.dataset.otag; S.org.f = S.org.f === v ? null : v; LS.set('orgview', S.org); location.hash = '#/organizers'; renderOrganizers(); $('#view-organizers').scrollTop = 0; return; }
  const od = t.closest('[data-odev]'); if (od) { e.preventDefault(); const d = O.devrooms.find((x) => x.track === od.dataset.odev); if (S.org.sort !== 'devroom' || S.org.f || $('#oq').value) { S.org.sort = 'devroom'; S.org.f = null; $('#oq').value = ''; LS.set('orgview', S.org); renderOrganizers(); } document.getElementById('room-' + d?.track_id)?.scrollIntoView({ behavior: 'smooth', block: 'start' }); return; }
  if (t.closest('[data-close]') || t.id === 'help') { $('#help').hidden = true; return; }
});
$('#q').addEventListener('input', (e) => { S.q = e.target.value; clearTimeout(S._qt); S._qt = setTimeout(() => { renderList(); if (S.sel) { const sc = $('#detail').scrollTop; renderDetail(); $('#detail').scrollTop = sc; } }, 120); });
$('#sort').addEventListener('change', (e) => { S.sort = e.target.value; LS.set('sort', S.sort); renderList(); });
$('#sq').addEventListener('input', renderSpeakers);
$('#oq').addEventListener('input', () => { clearTimeout(S._oqt); S._oqt = setTimeout(renderOrganizers, 120); });
document.addEventListener('change', (e) => {
  if (e.target.id === 'org-sort') { S.org.sort = e.target.value; LS.set('orgview', S.org); renderOrganizers(); }
  if (e.target.id === 'org-avatars') { S.org.avatars = e.target.checked; LS.set('orgview', S.org); renderOrganizers(); }
});
$('#org-copy-emails').addEventListener('click', () => { const em = [...new Set(orgList().flatMap((p) => p.emails))]; navigator.clipboard?.writeText(em.join(', ')).then(() => toast(`${em.length} e-mail addresses copied`)); });
document.addEventListener('change', (e) => { if (e.target.id === 'sp-sort') { S.sp.sort = e.target.value; LS.set('spview', S.sp); renderSpeakers(); } });
$('#copy-emails').addEventListener('click', () => { const em = speakerList().map((p) => p.email).filter(Boolean); navigator.clipboard?.writeText(em.join(', ')).then(() => toast(`${em.length} e-mail addresses copied`)); });
$('#help-btn').addEventListener('click', () => ($('#help').hidden = false));
$('#sync-btn').addEventListener('click', () => startSync());  // report.js
$('#export-btn').addEventListener('click', () => {
  const cols = ['code', 'title', 'speakers', 'companies', 'roles', 'linkedin', 'github', 'speaker_flags', 'projects', 'pitch_check', 'pitch_reason', 'pitch_question', 'speaking_record', 'watch_first', 'emails', 'type', 'requested_minutes', 'state', 'reviews', 'avg_score', 'picks', 'picked_by', 'my_verdict', 'starred', 'labels', 'my_note', 'pretalx_url'];
  const q = (v) => `"${String(v ?? '').replace(/"/g, '""')}"`;
  const rows = visible.map((s) => { const a = ann(s.code), sc = avgScore(s); const rs = s.speakers.map((c) => D.speakers[c]?.research).filter(Boolean); return [s.code, s.title, speakerNames(s), subCompanies(s).join(', '), rs.map((r) => r.role).filter(Boolean).join('; '), rs.map((r) => r.linkedin).filter(Boolean).join(' '), rs.map((r) => r.github).filter(Boolean).join(' '), subFlags(s).join(', '), subProjectNames(s).join(', '), s.pitch ? PITCH[s.pitch.verdict][1] : '', s.pitch?.reason || '', s.pitch?.question || '',
    s.speakers.map((c) => D.speakers[c]).filter((p) => p?.research?.speaking).map((p) => `${p.name}: ${speakText(p.research.speaking)}`).join('; '),
    s.speakers.map((c) => D.speakers[c]?.research?.speaking?.watch_first?.url).filter(Boolean).join(' '), s.speakers.map((c) => D.speakers[c]?.email).filter(Boolean).join(', '), s.type, s.requested_minutes || '', s.state, s.reviews.length, sc != null ? sc.toFixed(2) : '', typeof pkN === 'function' && pkM().N ? pkN(s.code) : '', typeof pkNames === 'function' ? pkNames(s.code).join('; ') : '', a.verdict || '', a.starred ? 'yes' : '', (a.labels || []).join(', '), a.note, s.url].map(q).join(','); });
  const blob = new Blob([cols.join(',') + '\n' + rows.join('\n')], { type: 'text/csv' });
  const link = Object.assign(document.createElement('a'), { href: URL.createObjectURL(blob), download: `ai-plumbers-${new Date().toISOString().slice(0, 10)}.csv` });
  link.click(); toast(`Exported ${rows.length} rows`);
});
// note autosave + labels
document.addEventListener('input', (e) => {
  if (e.target.id !== 'note') return;
  const code = S.sel, val = e.target.value;
  $('#saved').textContent = 'Saving…';
  clearTimeout(S._nt);
  S._nt = setTimeout(async () => { if (await saveAnn(code, { note: val })) { if ($('#saved') && S.sel === code) $('#saved').textContent = 'Saved'; const li = $(`#list .item[data-code="${code}"]`); if (li && !!val !== !!li.querySelector('[title="Has a private note"]')) renderList(); } }, 600);
});
document.addEventListener('keydown', async (e) => {
  const inField = e.target instanceof Element && e.target.matches('input, textarea, select');
  if (e.target.id === 'label-in') {
    if (e.key === 'Enter' || e.key === ',') {
      e.preventDefault(); const v = e.target.value.trim().replace(/^#/, ''); if (!v) return;
      const a = ann(S.sel); await saveAnn(S.sel, { labels: [...new Set([...(a.labels || []), v])] }); refreshAfterAnn(); $('#label-in')?.focus(); return;
    }
    if (e.key === 'Backspace' && !e.target.value) { const a = ann(S.sel); if ((a.labels || []).length) { await saveAnn(S.sel, { labels: a.labels.slice(0, -1) }); refreshAfterAnn(); $('#label-in')?.focus(); } return; }
  }
  if (e.key === 'Escape') { if (inField) e.target.blur(); else if (!$('#help').hidden) $('#help').hidden = true; else if (S.q) { S.q = ''; $('#q').value = ''; renderList(); } return; }
  if (inField || e.metaKey || e.ctrlKey || e.altKey) return;
  const k = e.key;
  if (k === '?') { $('#help').hidden = !$('#help').hidden; return; }
  if ('12345678'.includes(k) && k.length === 1) { location.hash = '#/' + TABS[+k - 1] + (k === '1' && S.sel ? '/' + S.sel : ''); return; }
  if (k === '/') { const qi = { organizers: '#oq', speakers: '#sq', projects: '#pjq', picks: '#pkq', schedule: '#pool-q', proposals: '#q' }[S.tab]; if (qi) { e.preventDefault(); $(qi).focus(); $(qi).select(); } return; }
  if (S.tab !== 'proposals') return;
  if (k === 'j' || k === 'ArrowDown') { e.preventDefault(); move(1); return; }
  if (k === 'k' || k === 'ArrowUp') { e.preventDefault(); move(-1); return; }
  if (!S.sel) return;
  if (k === 'a') return setVerdict('accept');
  if (k === 'm') return setVerdict('maybe');
  if (k === 'r') return setVerdict('reject');
  if (k === 'x') { await saveAnn(S.sel, { verdict: null }); toast('Verdict cleared'); return refreshAfterAnn(); }
  if (k === 's') return toggleStar();
  if (k === 'n') { e.preventDefault(); const n = $('#note'); n.focus(); n.setSelectionRange(n.value.length, n.value.length); return; }
  if (k === 'l') { e.preventDefault(); $('#label-in')?.focus(); return; }
  if (k === 'o') { const s = D.submissions.find((x) => x.code === S.sel); if (s) window.open(s.url, '_blank', 'noopener'); }
});
window.addEventListener('hashchange', route);
$('#budget') || document.addEventListener('change', async (e) => {
  if (e.target.id !== 'budget') return;
  const v = e.target.value === '' ? null : Math.max(0, +e.target.value);
  D.settings.budget_minutes = v; await api('/api/settings', { budget_minutes: v }); renderOverview(); toast('Budget saved');
});

load().then(() => pollStatus()).catch((e) => { $('#detail').innerHTML = `<div class="empty"><div class="big">⚠️</div>${esc(e.message)}</div>`; });
