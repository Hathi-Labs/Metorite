'use strict';
// The Foreman screen. It reads /api/state and writes text only (textContent), so no value is ever run as HTML.
const $ = (id) => document.getElementById(id);
const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text !== undefined) e.textContent = text; return e; };
const row = (k, v, cls) => { const d = el('div'); d.append(el('span', 'k', k)); const s = el('span', 'v' + (cls ? ' ' + cls : ''), v); d.append(s); return d; };
const when = (iso) => { const t = Date.parse(iso); return Number.isFinite(t) ? new Date(t).toLocaleString([], { dateStyle: 'medium', timeStyle: 'short' }) : '-'; };
let lastOk = 0;
let current = 'home';

function usage(label, u) {
  const m = el('div', 'meter'); m.setAttribute('role', 'img'); m.setAttribute('aria-label', `${label} ${Math.round(u.percent)} percent`);
  const i = el('i'); i.style.width = Math.max(0, Math.min(100, Number(u.percent) || 0)) + '%'; m.append(i);
  return [row(label, `${Math.round(u.percent)}% used` + (u.resetsAt ? `, resets ${when(u.resetsAt)}` : '')), m];
}

function render(s) {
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
    a.append(row('Limit', acc.limit && acc.limit.reached ? `Hit at ${when(acc.limit.since)}` : 'None in 6 hours', acc.limit && acc.limit.reached ? 'bad' : 'ok'));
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
      d.append(st, el('span', null, `${j.agent || 'agent'}${j.name ? ' "' + j.name + '"' : ''}${j.task ? ' task ' + j.task : ''}`), el('span', 'muted', when(j.startedAt)), el('span', 'path', j.folder || ''));
      l.append(d);
    }
    jobs.append(l, el('p', 'muted', `Up to ${s.maxRunning} jobs run at one time.`));
  }
  const f = $('folders'); f.replaceChildren();
  if (!s.folders.length) f.append(el('p', 'empty', 'No folder is allowed. In a terminal, run: foreman allow <folder>'));
  else { const l = el('div', 'list'); for (const x of s.folders) { const d = el('div'); d.append(el('span', 'chip', x.commands ? 'files and commands' : 'files only'), el('span', 'path', x.folder), el('span')); l.append(d); } f.append(l); }
  // Tabs
  const tabs = $('tabs');
  const want = ['home', ...s.tabs.map((t) => t.id)].join('|');
  if (tabs.dataset.want !== want) {
    tabs.dataset.want = want; tabs.replaceChildren();
    const add = (id, title) => { const b = el('button', null, title); b.setAttribute('role', 'tab'); b.dataset.id = id; b.onclick = () => show(id, s); tabs.append(b); };
    add('home', 'This machine'); for (const t of s.tabs) add(t.id, t.title);
    if (s.tabs.length === 0) tabs.hidden = true; else tabs.hidden = false;
  }
  mark();
  $('fresh').textContent = 'Updated ' + new Date().toLocaleTimeString([], { timeStyle: 'short' });
}
function mark() { for (const b of $('tabs').children) b.setAttribute('aria-selected', String(b.dataset.id === current)); }
function show(id, s) {
  current = id; mark();
  const fr = $('addon');
  if (id === 'home') { fr.hidden = true; fr.removeAttribute('src'); $('home').hidden = false; return; }
  const t = (s || window.__state).tabs.find((x) => x.id === id); if (!t) return;
  $('home').hidden = true; fr.hidden = false; if (fr.getAttribute('src') !== t.src) fr.src = t.src;
}
async function tick() {
  try {
    const r = await fetch('/api/state', { cache: 'no-store' });
    if (!r.ok) throw new Error('bad');
    const s = await r.json(); window.__state = s; lastOk = Date.now(); $('stale').hidden = true; render(s);
  } catch { if (Date.now() - lastOk > 12000) $('stale').hidden = false; }
}
tick(); setInterval(tick, 5000);
