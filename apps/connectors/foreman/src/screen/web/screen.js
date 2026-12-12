'use strict';
// The Foreman screen. It reads /api/state and writes text only (textContent), so no value is ever run as HTML.
const $ = (id) => document.getElementById(id);
const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text !== undefined) e.textContent = text; return e; };
const row = (k, v, cls) => { const d = el('div'); d.append(el('span', 'k', k)); const s = el('span', 'v' + (cls ? ' ' + cls : ''), v); d.append(s); return d; };
let lastOk = 0;
let current = 'machines';

function usage(label, u) {
  const m = el('div', 'meter'); m.setAttribute('role', 'img'); m.setAttribute('aria-label', `${label} ${Math.round(u.percent)} percent`);
  const i = el('i'); i.style.width = Math.max(0, Math.min(100, Number(u.percent) || 0)) + '%'; m.append(i);
  return [row(label, `${Math.round(u.percent)}% used` + (u.resets ? `, resets ${u.resets}` : '')), m];
}

/** Only an https address is a link. The server builds it, and the page checks it again. */
const safe = (href) => { try { return new URL(href).protocol === 'https:' ? href : null; } catch { return null; } };
/** A link to Metorite. The text is a text node. */
const link = (text, href, cls) => { const a = el('a', cls, text); const h = safe(href); if (h) { a.href = h; a.target = '_blank'; a.rel = 'noopener noreferrer'; } return a; };

function renderMachines(m) {
  const top = $('topline'); const note = $('mnote'); const groups = $('groups'); const foot = $('mfoot');
  groups.replaceChildren(); foot.hidden = true;
  const v = m.view;
  if (!v) {
    top.hidden = true; note.hidden = true;
    groups.append(el('p', 'calm', m.message));
    return;
  }
  const old = m.status === 'old';
  note.hidden = !(old || m.updated);
  if (!note.hidden) { note.textContent = old ? `${m.message} ${m.updated}` : m.updated; note.className = old ? 'notice' : 'muted'; }
  top.hidden = false;
  $('lead').textContent = v.top.lead ? v.top.lead + '.' : 'No orchestrator is active.';
  $('asks').textContent = v.top.asksText + '.';
  const ans = $('answer'); ans.hidden = !(safe(v.top.answerUrl) && v.top.asks > 0);
  if (!ans.hidden) ans.href = v.top.answerUrl;
  for (const g of v.groups) {
    const card = el('section', 'mgroup' + (old ? ' old' : '')); card.setAttribute('aria-label', g.name);
    const head = el('div', 'mhead');
    const l1 = el('div', 'mline'); const nm = el('span', 'mname', g.name); if (g.kind) nm.append(el('span', 'muted', g.kind));
    l1.append(nm); if (g.room) l1.append(el('span', 'muted', g.room));
    head.append(l1);
    const l2 = el('div', 'macc'); const a = g.account;
    if (a.name || a.plan) l2.append(el('span', null, [a.name, a.plan].filter(Boolean).join(' \u00b7 ')));
    if (a.percent !== null) {
      const mt = el('div', 'meter'); mt.setAttribute('role', 'img'); mt.setAttribute('aria-label', `${a.percent} percent of the week`);
      const i = el('i', a.percent >= 80 ? 'hot' : ''); i.style.width = a.percent + '%'; mt.append(i);
      l2.append(mt, el('span', null, `${a.percent}% of the week` + (a.resets ? `, resets ${a.resets}` : '')));
    }
    if (a.state) l2.append(el('span', 'warn', a.state));
    if (g.memory) l2.append(el('span', null, g.memory));
    if (g.offline) l2.append(el('span', 'warn', g.offline));
    if (l2.children.length) head.append(l2);
    card.append(head);
    for (const r of g.sessions) {
      const row = el('div', 'srow'); row.append(el('span', 'dot ' + r.tone));
      const body = el('div', 'sbody'); const n = el('div', 'sname', r.name);
      if (r.role) n.append(el('span', r.orchestrator ? 'chip' : 'muted', r.role));
      if (r.person) n.append(el('span', 'muted', r.person));
      body.append(n);
      if (r.title || r.number !== null) {
        const t = el('div', 'title'); const text = (r.number !== null ? `#${r.number} ` : '') + r.title;
        t.append(r.taskUrl ? link(text, r.taskUrl) : document.createTextNode(text)); body.append(t);
      }
      if (r.leads) body.append(el('div', 'muted', r.leads));
      if (r.ledBy) body.append(el('div', 'muted', r.ledBy));
      row.append(body, el('span', 'sstate ' + r.tone, r.state + (r.age ? ' \u00b7 ' + r.age : '')));
      card.append(row);
    }
    if (g.hidden) card.append(el('div', 'mfoot', `${g.hidden} more sessions are not shown. Open the map in Metorite.`));
    if (g.noTask) card.append(el('div', 'mfoot', g.noTask));
    groups.append(card);
  }
  const extra = [v.hiddenGroups ? `${v.hiddenGroups} more machines are not shown.` : '', v.truncated ? 'The list is cut. Open the map in Metorite for all of it.' : ''].filter(Boolean).join(' ');
  if (extra) { foot.textContent = extra; foot.hidden = false; }
}

function render(s) {
  renderMachines(s.machines);
  const ml = $('maplink'); if (safe(s.machines.mapUrl)) { ml.href = s.machines.mapUrl; ml.hidden = false; } else ml.hidden = true;
  const link = $('link'); link.replaceChildren();
  if (s.metorite.connected) {
    link.append(row('State', 'Connected', 'ok'), row('Account', s.metorite.email || '-'), row('This machine', s.metorite.machine || '-'));
    const w = s.watcher;
    link.append(row('New agents', !w.on ? 'Off' : w.watching ? 'On, watching' : 'On, no watcher runs', !w.on || !w.watching ? 'warn' : 'ok'));
    if (w.state) link.append(row('Last look', w.state));
  } else {
    link.append(row('State', 'Not connected', 'warn'), el('p', 'muted', 'In a terminal, run: foreman connect'));
  }
  const a = $('account'); a.replaceChildren();
  const acc = s.account;
  if (!acc.found) a.append(row('Claude Code', 'Not found on this machine', 'warn'));
  else {
    a.append(row('Signed in', acc.signedIn === 'yes' ? 'Yes' : acc.signedIn === 'no' ? 'No' : 'Not known', acc.signedIn === 'yes' ? 'ok' : 'warn'));
    if (acc.name) a.append(row('Account', acc.name));
    if (acc.plan) a.append(row('Plan', acc.plan));
    a.append(row('Limit', acc.limit && acc.limit.reached ? `Hit ${acc.limit.sinceText || 'lately'}` : 'None in 6 hours', acc.limit && acc.limit.reached ? 'bad' : 'ok'));
    if (acc.usage && acc.usage.fiveHour) a.append(...usage('5 hours', acc.usage.fiveHour));
    if (acc.usage && acc.usage.weekly) a.append(...usage('Week', acc.usage.weekly));
    if (typeof acc.addonProblem === 'string') a.append(el('p', 'muted', acc.addonProblem.slice(0, 300)));
    else if (!acc.usage) a.append(el('p', 'muted', 'This screen shows the account and the limit. The use in percent needs an add-on.'));
  }
  const jobs = $('jobs'); jobs.replaceChildren();
  if (!s.jobs.length) jobs.append(el('p', 'empty', 'No jobs yet.'));
  else {
    const l = el('div', 'list');
    for (const j of s.jobs) {
      const d = el('div'); const st = el('span', 'chip ' + (j.status === 'running' ? 'ok' : j.status === 'failed' || j.status === 'lost' ? 'bad' : ''), j.status);
      d.append(st, el('span', null, `${j.agent || 'agent'}${j.name ? ' "' + j.name + '"' : ''}${j.task ? ' task ' + j.task : ''}`), el('span', 'muted', j.startedText || '-'), el('span', 'path', j.folder || ''));
      l.append(d);
    }
    jobs.append(l, el('p', 'muted', `Up to ${s.maxRunning} jobs run at one time.`));
  }
  const f = $('folders'); f.replaceChildren();
  if (!s.folders.length) f.append(el('p', 'empty', 'No folder is allowed. In a terminal, run: foreman allow <folder>'));
  else { const l = el('div', 'list'); for (const x of s.folders) { const d = el('div'); d.append(el('span', 'chip', x.commands ? 'files and commands' : 'files only'), el('span', 'path', x.folder), el('span')); l.append(d); } f.append(l); }
  // Tabs
  const tabs = $('tabs');
  const want = ['machines', ...s.tabs.map((t) => t.id), 'home'].join('|');
  if (tabs.dataset.want !== want) {
    tabs.dataset.want = want; tabs.replaceChildren();
    const add = (id, title) => { const b = el('button', null, title); b.setAttribute('role', 'tab'); b.dataset.id = id; b.onclick = () => show(id, s); tabs.append(b); };
    add('machines', 'Machines'); for (const t of s.tabs) add(t.id, t.title); add('home', 'This PC');
  }
  mark(); show(current, s);
}
function mark() { for (const b of $('tabs').children) b.setAttribute('aria-selected', String(b.dataset.id === current)); }
function show(id, s) {
  current = id; mark();
  const fr = $('addon');
  const t = id === 'home' || id === 'machines' ? null : (s || window.__state).tabs.find((x) => x.id === id);
  if (!t && id !== 'home' && id !== 'machines') { current = 'machines'; mark(); return show('machines', s); }
  $('machines').hidden = id !== 'machines'; $('home').hidden = id !== 'home';
  if (!t) { fr.hidden = true; fr.removeAttribute('src'); return; }
  fr.hidden = false; if (fr.getAttribute('src') !== t.src) fr.src = t.src;
}
async function tick() {
  try {
    const r = await fetch('/api/state', { cache: 'no-store' });
    if (!r.ok) throw new Error('bad');
    const s = await r.json(); window.__state = s; lastOk = Date.now(); $('stale').hidden = true; render(s);
  } catch { if (Date.now() - lastOk > 12000) $('stale').hidden = false; }
}
tick(); setInterval(tick, 5000);
