/* Projects tab: the open-source projects the proposals are about, one plaque per project.
   Data: D.projects from /api/data (built by web/projects.py from enrichment/project_research).
   Also draws the "Projects" line of the proposal detail. Loaded after app.js. */

const PJ = { open: new Set(), ix: null, subs: new Map(), src: null, seen: null };
S.pj = LS.get('pjview', { f: null, sort: 'known' });
const PJ_SHOW = 4;            // talks listed on a plaque before "+ N more"
const PJ_SORTS = [['known', 'Well-known first'], ['talks', 'Most talks'], ['stars', 'Most stars'], ['name', 'A\u2013Z']];
const PJ_ICON = {
  github: '<svg viewBox="0 0 16 16" width="13" height="13" aria-hidden="true"><path fill="currentColor" d="M8 0C3.58 0 0 3.58 0 8c0 3.54 2.29 6.53 5.47 7.59.4.07.55-.17.55-.38 0-.19-.01-.82-.01-1.49-2.01.37-2.53-.49-2.69-.94-.09-.23-.48-.94-.82-1.13-.28-.15-.68-.52-.01-.53.63-.01 1.08.58 1.23.82.72 1.21 1.87.87 2.33.66.07-.52.28-.87.51-1.07-1.78-.2-3.64-.89-3.64-3.95 0-.87.31-1.59.82-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82.64-.18 1.32-.27 2-.27.68 0 1.36.09 2 .27 1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.51.56.82 1.27.82 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48 0 1.07-.01 1.93-.01 2.2 0 .21.15.46.55.38A8.012 8.012 0 0 0 16 8c0-4.42-3.58-8-8-8z"/></svg>',
  git: '<svg viewBox="0 0 16 16" width="13" height="13" aria-hidden="true"><path fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" d="M4.5 5.5v5M4.5 8.5h4.2a2.8 2.8 0 0 0 2.8-2.8v-.2"/><circle cx="4.5" cy="3.6" r="1.6" fill="none" stroke="currentColor" stroke-width="1.5"/><circle cx="4.5" cy="12.4" r="1.6" fill="none" stroke="currentColor" stroke-width="1.5"/><circle cx="11.5" cy="3.6" r="1.6" fill="none" stroke="currentColor" stroke-width="1.5"/></svg>',
};
const PJ_EDITED = '<span class="pj-role auto" title="The speaker changed the proposal after its projects were checked. The links may no longer hold.">edited since</span>';
const pjEdited = (code) => !!pjView().by_submission[code]?.edited;
const PJ_INFERRED = 'The proposal does not name this project. The link comes from the speaker\u2019s repository or published work.';
const PJ_HOST = { github: 'GitHub', gitlab: 'GitLab', huggingface: 'Hugging Face', codeberg: 'Codeberg', kernel: 'kernel.org', sourcehut: 'SourceHut', bitbucket: 'Bitbucket', web: 'the project site' };

/* ---------- data ---------- */
function pjView() { return D?.projects || { list: [], by_submission: {}, meta: {}, warnings: [] }; }
function pjIndex() {            // id -> project, rebuilt when new data arrives
  if (PJ.src !== D.projects) {
    PJ.src = D.projects;
    PJ.ix = Object.fromEntries(pjView().list.map((p) => [p.id, p]));
    PJ.subs = new Map(D.submissions.map((s) => [s.code, s]));
  }
  return PJ.ix;
}
const pjSub = (code) => { pjIndex(); return PJ.subs.get(code); };
const pjCounted = (p) => p.talks.filter((t) => t.role !== 'mentioned' && pjSub(t.code));
const pjMentions = (p) => p.talks.filter((t) => t.role === 'mentioned' && pjSub(t.code));
function pjNum(n) { return n >= 1e5 ? Math.round(n / 1e3) + 'k' : n >= 1e3 ? (n / 1e3).toFixed(1).replace(/\.0$/, '') + 'k' : String(n); }
function pjInitials(name) { const w = String(name || '?').split(/[^A-Za-z0-9]+/).filter(Boolean); return ((w[0]?.[0] || '?') + (w[1]?.[0] || '')).toUpperCase(); }
function pjLogo(p, cls = '') {
  const src = p.avatar ? String(p.avatar).replace(/([?&]s=)\d+/, '$196') : '';
  const img = src ? `<img src="${esc(src)}" alt="" loading="lazy" referrerpolicy="no-referrer" onerror="this.remove()">` : '';
  return `<span class="pj-logo ${cls}" style="background:hsl(${hue(p.name)} 42% 46%)">${esc(pjInitials(p.name))}${img}</span>`;
}
function pjRepoLink(p) {
  return `<a class="soc pj-repo" href="${esc(p.repo)}" target="_blank" rel="noopener noreferrer" title="${esc('Repository on ' + (PJ_HOST[p.host] || p.host) + ': ' + p.repo)}">${PJ_ICON[p.host] || PJ_ICON.git}<span>${esc(p.slug)}</span></a>`;
}

/* ---------- proposal detail: which projects this talk covers ---------- */
function projectsBox(s) {
  const V = pjView(), b = V.by_submission[s.code];
  if (!b || !V.meta.checked) return '';
  const ix = pjIndex();
  const chips = b.projects.map((x) => {
    const p = ix[x.id]; if (!p) return '';
    const tip = [x.role === 'used' ? 'The talk builds on this project' : 'The talk is about this project', x.what, x.auto ? 'Found by name in the title; not checked yet' : '', x.inferred ? PJ_INFERRED : '',
      p.n > 1 ? `${p.n} proposals cover it` : 'No other proposal covers it'].filter(Boolean).join(' \u00b7 ');
    return `<span class="pj-chip ${x.role}"><a href="#/projects/${esc(p.id)}" data-pjtile="${esc(p.id)}" title="${esc(tip)}">${pjLogo(p, 'xs')}<b>${esc(p.name)}</b>${x.role === 'used' ? '<span class="faint">uses</span>' : ''}${x.auto ? '<span class="faint">auto</span>' : ''}${x.inferred ? '<span class="faint">inferred</span>' : ''}${p.n > 1 ? `<span class="n">${p.n} talks</span>` : ''}</a><a class="ext" href="${esc(p.repo)}" target="_blank" rel="noopener noreferrer" title="${esc(p.repo)}">\u2197</a></span>`;
  }).join('');
  const closed = (b.not_open || []).map((x) => `<span class="pj-closed" title="Not an open-source project">${x.url ? `<a href="${esc(x.url)}" target="_blank" rel="noopener noreferrer">${esc(x.name)} \u2197</a>` : esc(x.name)}${x.status ? ` <span class="faint">${esc(x.status)}</span>` : ''}</span>`).join('');
  const none = !b.checked ? '<span class="muted">not checked yet</span>' : !chips ? `<span class="muted">${esc(b.no_project || 'No open-source project.')}</span>` : '';
  const named = V.list.filter((p) => p.talks.some((t) => t.code === s.code && t.role === 'mentioned'));    // not counted, but worth a glance
  const also = named.length ? `<span class="pj-also">${chips ? 'also names' : 'names'} ${named.map((p) => `<a href="#/projects/${esc(p.id)}" data-pjtile="${esc(p.id)}" title="${esc(p.n ? `${p.n} proposal${p.n > 1 ? 's cover' : ' covers'} it` : 'No proposal covers it')}">${esc(p.name)}</a>`).join(', ')}</span>` : '';
  const note = b.note ? `<details class="pj-note"><summary>How this was decided</summary><p>${esc(b.note)}${b.checked_at ? ` <span class="faint">(checked ${esc(fmtDay(b.checked_at))})</span>` : ''}</p></details>` : '';
  return `<div class="pj-line"><span class="px-k">Projects</span>${chips}${none}${closed}${also}${b.edited ? PJ_EDITED : ''}</div>${note}`;
}

/* ---------- the tab ---------- */
function pjHay(p) {
  return [p.name, ...(p.aliases || []), p.slug, p.repo, p.about, p.license, p.homepage,
    ...p.talks.flatMap((t) => { const s = pjSub(t.code); return s ? [s.title, s.code, speakerNames(s), t.what, t.component?.name] : []; })].join(' ').toLowerCase();
}
const PJ_FILTERS = {
  multi: (p) => p.n > 1,
  accepted: (p) => pjCounted(p).some((t) => ann(t.code).verdict === 'accept'),
  undecided: (p) => pjCounted(p).some((t) => !ann(t.code).verdict),
  check: (p) => p.unreachable || p.archived || pjCounted(p).some((t) => t.auto || t.inferred || pjEdited(t.code)),
};
function pjList() {
  const q = ($('#pjq').value || '').toLowerCase().split(/\s+/).filter(Boolean);
  let list = pjView().list.filter((p) => pjCounted(p).length);
  if (S.pj.f && PJ_FILTERS[S.pj.f]) list = list.filter(PJ_FILTERS[S.pj.f]);
  if (q.length) list = list.filter((p) => { const h = pjHay(p); return q.every((t) => h.includes(t)); });
  const name = (a, b) => a.name.localeCompare(b.name, undefined, { sensitivity: 'base' });
  const by = {
    known: (a, b) => b.known - a.known || b.n - a.n || (b.stars || 0) - (a.stars || 0) || name(a, b),
    talks: (a, b) => b.n - a.n || (b.stars || 0) - (a.stars || 0) || name(a, b),
    stars: (a, b) => (b.stars ?? -1) - (a.stars ?? -1) || b.n - a.n || name(a, b),
    name,
  };
  return list.sort(by[S.pj.sort] || by.known);
}
function pjTalkRow(t, extra) {
  const s = pjSub(t.code), v = ann(t.code).verdict, c = t.component;
  const badge = v ? `<span class="badge ${v}" title="My verdict: ${VERDICTS[v]}">${VERDICTS[v][0]}</span>` : '<span class="badge" title="No verdict yet">\u00b7</span>';
  // the part of the project the talk deals with: always when it links somewhere, else only if the line above does not say it already
  const comp = !c ? '' : c.repo ? `<a href="${esc(c.repo)}" target="_blank" rel="noopener noreferrer" title="${esc(c.repo)}">${esc(c.name || 'repository')} \u2197</a>`
    : c.name && !(t.what || '').toLowerCase().includes(c.name.toLowerCase()) ? esc(c.name) : '';
  const sub = [t.role === 'used' ? '<span class="pj-role" title="Not the topic of the talk, but a real part of it">uses it</span>' : '',
    t.auto ? '<span class="pj-role auto" title="The project is named in the title; this proposal has not been checked yet">auto</span>' : '',
    t.inferred ? `<span class="pj-role auto" title="${PJ_INFERRED}">inferred</span>` : '', pjEdited(t.code) ? PJ_EDITED : '',
    t.what ? esc(t.what) : '', comp ? `<span class="pj-comp">${comp}</span>` : ''].filter(Boolean).join(' <span class="faint">\u00b7</span> ');
  return `<li class="${extra ? 'extra' : ''}">${badge}<div><a href="#/proposals/${esc(s.code)}" title="${esc(speakerNames(s))}">${esc(s.title)}</a>${sub ? `<div class="pj-what">${sub}</div>` : ''}</div></li>`;
}
function pjTile(p) {
  const talks = pjCounted(p), ment = pjMentions(p), more = talks.length - PJ_SHOW, open = PJ.open.has(p.id);
  const when = p.stats_at ? ' (' + fmtDay(p.stats_at.slice(0, 10)) + ')' : '';
  const stars = p.stars != null ? `<span class="pj-stars" title="${esc(p.stars.toLocaleString() + (p.stars_src ? ' stars of ' + p.stars_src + ', where the project is mirrored' : ' stars on ' + (PJ_HOST[p.host] || p.host)) + when)}">\u2605 ${pjNum(p.stars)}</span>`
    : p.likes != null ? `<span class="pj-stars" title="${esc(p.likes.toLocaleString() + ' likes on Hugging Face' + when)}">\u2665 ${pjNum(p.likes)}</span>` : '';
  return `<div class="pj-tile ${p.known ? 'known' : ''} ${open ? 'open' : ''}" id="pj-${esc(p.id)}">
    <div class="pj-head">${pjLogo(p)}
      <div class="pj-id"><div class="pj-name">${esc(p.name)}</div>${p.about ? `<div class="pj-about" title="${esc(p.about)}">${esc(p.about)}</div>` : ''}</div>
      <a class="pj-count" href="#/proposals" data-goproject="${esc(p.id)}" title="Show ${talks.length === 1 ? 'this talk' : 'these ' + talks.length + ' talks'} in the Proposals tab"><b>${talks.length}</b><span>talk${talks.length === 1 ? '' : 's'}</span></a>
    </div>
    <div class="pj-meta">${pjRepoLink(p)}${stars}${p.license ? `<span class="pj-lic" title="Licence">${esc(p.license)}</span>` : ''}
      ${p.homepage ? `<a class="small" href="${esc(p.homepage)}" target="_blank" rel="noopener noreferrer">website \u2197</a>` : ''}
      ${p.unreachable ? '<span class="badge reject" title="The repository did not answer at the last check">repository not reachable</span>' : ''}
      ${p.archived ? '<span class="badge maybe" title="The repository is archived (read-only)">archived</span>' : ''}</div>
    <ul class="pj-talks">${talks.map((t, i) => pjTalkRow(t, i >= PJ_SHOW)).join('')}</ul>
    ${more > 0 ? `<button class="pj-more" data-pjmore="${esc(p.id)}" data-n="${more}">${open ? 'Show fewer' : `+ ${more} more talk${more > 1 ? 's' : ''}`}</button>` : ''}
    ${ment.length ? `<details class="pj-ment"><summary>Also named in ${ment.length} other proposal${ment.length > 1 ? 's' : ''}</summary><ul>${ment.map((t) => { const s = pjSub(t.code); return `<li><a href="#/proposals/${esc(s.code)}">${esc(s.title)}</a></li>`; }).join('')}</ul></details>` : ''}
  </div>`;
}
function pjGroup(title, hint, list) {
  if (!list.length) return '';
  const talks = new Set(list.flatMap((p) => pjCounted(p).map((t) => t.code))).size;
  return `<div class="co-group"><div class="co-head"><h3>${title}</h3><span class="muted small">${list.length} project${list.length > 1 ? 's' : ''} \u00b7 ${talks} proposal${talks > 1 ? 's' : ''}${hint ? ' \u00b7 ' + hint : ''}</span></div>
    <div class="pj-grid">${list.map(pjTile).join('')}</div></div>`;
}
function pjSource() {
  const V = pjView(), m = V.meta;
  if (!m.checked) return 'No proposal has been checked for projects yet. See <code>enrichment/project_research/BRIEF.md</code>.';
  const days = (m.dates || []).map(fmtDay), left = m.proposals - m.checked;
  const span = [m.stats_from, m.stats_at].filter(Boolean).map((d) => fmtDay(d.slice(0, 10)));     // some repositories are looked at again every night
  const asOf = span.length < 2 || span[0] === span[1] ? span[0] : span[0] + ' \u2013 ' + span[1];
  const ed = m.edited || 0;
  return `${left ? `<b>${left} proposal${left > 1 ? 's have' : ' has'} not been checked yet.</b>` : '<b>Every proposal has been checked.</b>'}${ed ? ` <b>${ed} ${ed > 1 ? 'were' : 'was'} edited by the speaker afterwards</b> (tagged ${PJ_EDITED}).` : ''}
    Web research per proposal${days.length ? ` (${esc(days.length > 2 ? days[0] + ' \u2013 ' + days[days.length - 1] : days.join(', '))})` : ''}: a talk counts for a project when the project is its subject, or when the talk has a real part about it (<span class="pj-role">uses it</span>). Projects that a proposal only names are not counted; they sit under <i>Also named in</i>.
    Well-known means at least ${(m.known_min_stars || 0).toLocaleString()} stars, or marked by hand where stars say little (the Linux kernel, Mesa). Every repository link was opened${asOf ? '; stars and licences as of ' + esc(asOf) : ''}. A pointer, not a ruling.`;
}
function pjRest() {              // proposals that have no plaque: nothing open, or nobody looked yet
  const V = pjView();
  if (!V.meta.checked) return '';
  const row = (s, text) => { const v = ann(s.code).verdict; return `<li>${v ? `<span class="badge ${v}">${VERDICTS[v][0]}</span>` : '<span class="badge">\u00b7</span>'}<div><a href="#/proposals/${esc(s.code)}">${esc(s.title)}</a>${text ? `<div class="pj-what">${text}</div>` : ''}</div></li>`; };
  const none = [], todo = [];
  for (const s of D.submissions) {
    const b = V.by_submission[s.code];
    if (!b || !b.checked) { if (!b?.projects.length) todo.push(s); continue; }
    if (!b.projects.length) none.push([s, b]);
  }
  const closed = (b) => (b.not_open || []).map((x) => `${x.url ? `<a href="${esc(x.url)}" target="_blank" rel="noopener noreferrer">${esc(x.name)} \u2197</a>` : `<b>${esc(x.name)}</b>`}${x.status ? ` <span class="pj-role">${esc(x.status)}</span>` : ''}`).join(', ');
  const only = V.list.filter((p) => !pjCounted(p).length && pjMentions(p).length);
  return `${todo.length ? `<details class="pj-rest" open><summary><h3>Not checked yet</h3><span class="muted small">${todo.length} proposal${todo.length > 1 ? 's' : ''} \u00b7 new since the last research run</span></summary><ul class="pj-talks cols">${todo.map((s) => row(s, '')).join('')}</ul></details>` : ''}
    ${none.length ? `<details class="pj-rest"><summary><h3>Proposals without an open-source project</h3><span class="muted small">${none.length} proposal${none.length > 1 ? 's' : ''} \u00b7 experience reports, surveys, proprietary subjects</span></summary>
      <ul class="pj-talks cols">${none.map(([s, b]) => row(s, [b.edited ? PJ_EDITED : '', esc(b.no_project || ''), closed(b)].filter(Boolean).join(' '))).join('')}</ul></details>` : ''}
    ${only.length ? `<details class="pj-rest"><summary><h3>Named in passing only</h3><span class="muted small">${only.length} project${only.length > 1 ? 's' : ''} \u00b7 no proposal covers them</span></summary>
      <ul class="pj-talks cols">${only.map((p) => `<li id="pj-${esc(p.id)}">${pjLogo(p, 'xs')}<div><b>${esc(p.name)}</b> ${pjRepoLink(p)}<div class="pj-what">${pjMentions(p).map((t) => { const s = pjSub(t.code); return `<a href="#/proposals/${esc(s.code)}">${esc(s.title)}</a>`; }).join(' <span class="faint">\u00b7</span> ')}</div></div></li>`).join('')}</ul></details>` : ''}`;
}
function renderProjects(focus) {
  const V = pjView(), all = V.list.filter((p) => pjCounted(p).length);
  if (!PJ_SORTS.some(([k]) => k === S.pj.sort)) S.pj.sort = 'known';
  const jump = !!(focus && pjIndex()[focus]) && PJ.seen !== location.hash;   // once per visit: fresh data after a sync must not scroll the page again
  if (focus) PJ.seen = location.hash;
  if (jump && (S.pj.f || $('#pjq').value)) { S.pj.f = null; $('#pjq').value = ''; }   // a deep link must find its plaque
  const list = pjList();
  const n = (fn) => all.filter(fn).length;
  const chip = (v, label, c) => `<span class="chip ${S.pj.f === v ? 'on' : ''}" data-pjf="${v}">${label} <span class="n">${c}</span></span>`;
  const covered = new Set(all.flatMap((p) => pjCounted(p).map((t) => t.code))).size;
  $('#project-tools').innerHTML = `<div class="filters">
      ${chip('multi', '2+ talks', n(PJ_FILTERS.multi))}
      ${chip('accepted', 'In a talk I accepted', n(PJ_FILTERS.accepted))}
      ${chip('undecided', 'In an undecided talk', n(PJ_FILTERS.undecided))}
      ${n(PJ_FILTERS.check) ? chip('check', 'Needs a look', n(PJ_FILTERS.check)) : ''}
    </div>
    <div class="listmeta-right"><span class="muted small">${list.length === all.length ? '' : list.length + ' of '}${all.length} projects \u00b7 ${n((p) => p.known)} well-known \u00b7 covered by ${covered} of ${D.submissions.length} proposals</span>
      <select id="pj-sort" title="Order">${PJ_SORTS.map(([k, l]) => `<option value="${k}">${l}</option>`).join('')}</select></div>`;
  $('#pj-sort').value = S.pj.sort;
  const warn = V.warnings || [];      // a broken research or curation file: say so instead of quietly showing less
  $('#project-src').innerHTML = pjSource() + (warn.length ? `<span class="pj-warn" title="${esc(warn.join('\n'))}">\u26a0 ${warn.length === 1 ? 'A problem' : warn.length + ' problems'} in the project data: ${esc(warn[0])}${warn.length > 1 ? ' \u2026' : ''} <span class="faint">(<code>python3 web/projects.py</code> lists them)</span></span>` : '');
  let html;
  if (!all.length) html = `<div class="empty"><div class="big">\ud83d\udce6</div>No projects yet.<br><span class="small">Run <code>enrichment/project_tasks.py</code> and research the proposals (see the README).</span></div>`;
  else if (!list.length) html = '<div class="empty">No projects match.</div>';
  else if (S.pj.sort === 'known') html = pjGroup('Well-known projects', '', list.filter((p) => p.known)) + pjGroup('Other projects', '', list.filter((p) => !p.known));
  else html = `<div class="pj-grid">${list.map(pjTile).join('')}</div>`;
  const filtered = S.pj.f || $('#pjq').value;
  $('#project-grid').innerHTML = html + (filtered ? '' : pjRest());
  if (jump) pjFocus(focus);
}
function pjFocus(id) {
  const el = document.getElementById('pj-' + id);
  if (!el) return;
  const fold = el.closest('details'); if (fold) fold.open = true;      // a project that is only named sits in a folded list
  el.scrollIntoView({ block: 'center' });
  el.classList.add('flash'); setTimeout(() => el.classList.remove('flash'), 1600);
}
function pjBadge() { $('#tab-count-projects').textContent = pjView().list.filter((p) => p.n).length || ''; }

/* ---------- events ---------- */
document.addEventListener('click', (e) => {
  const t = e.target;
  const f = t.closest('[data-pjf]'); if (f) { S.pj.f = S.pj.f === f.dataset.pjf ? null : f.dataset.pjf; LS.set('pjview', S.pj); renderProjects(); return; }
  const m = t.closest('[data-pjmore]');
  if (m) {
    const id = m.dataset.pjmore, open = !PJ.open.has(id), n = +m.dataset.n;
    PJ.open[open ? 'add' : 'delete'](id);
    m.closest('.pj-tile').classList.toggle('open', open);
    m.textContent = open ? 'Show fewer' : `+ ${n} more talk${n > 1 ? 's' : ''}`;
    return;
  }
  const go = t.closest('[data-goproject]');      // "N talks": the Proposals tab, filtered to this project
  if (go) {
    e.preventDefault();
    Object.keys(S.f).forEach((k) => (S.f[k] = typeof S.f[k] === 'boolean' ? false : null));
    S.f.project = go.dataset.goproject; S.q = ''; $('#q').value = ''; saveFilters(); S.sel = null;
    location.hash = '#/proposals'; renderFilters(); renderList(); renderDetail();
    return;
  }
  const tile = t.closest('[data-pjtile]');        // from a proposal: jump to the plaque
  if (tile) {
    e.preventDefault();
    const target = '#/projects/' + tile.dataset.pjtile;
    if (location.hash === target) { PJ.seen = null; renderProjects(tile.dataset.pjtile); } else location.hash = target;
  }
});
window.addEventListener('hashchange', () => { if (location.hash !== PJ.seen) PJ.seen = null; });
$('#pjq').addEventListener('input', () => { clearTimeout(PJ._qt); PJ._qt = setTimeout(() => renderProjects(), 120); });
document.addEventListener('change', (e) => { if (e.target.id === 'pj-sort') { S.pj.sort = e.target.value; LS.set('pjview', S.pj); renderProjects(); } });
