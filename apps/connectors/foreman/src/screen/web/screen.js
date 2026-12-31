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
    groups.append(el('p', 'calm', m.status === 'notyet' ? `${m.message} You do not need to do anything.` : m.message));
    return;
  }
  const old = m.status === 'old';
  note.hidden = !(old || m.updated);
  if (!note.hidden) { note.textContent = old ? `${m.message} ${m.updated}` : m.updated; note.className = old ? 'notice' : 'muted'; }
  top.hidden = false;
  $('lead').textContent = v.top.lead ? v.top.lead + '.' : ''; $('leadsep').hidden = !v.top.lead;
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
    if (g.hidden) card.append(el('div', 'mfoot', `${g.hidden} more agents are not shown. Metorite shows all of them.`));
    if (g.noTask) card.append(el('div', 'mfoot', g.noTask));
    groups.append(card);
  }
  const extra = [v.hiddenGroups ? `${v.hiddenGroups} more machines are not shown.` : '', v.truncated ? 'The list is cut. Metorite shows all of it.' : ''].filter(Boolean).join(' ');
  if (extra) { foot.textContent = extra; foot.hidden = false; }
}

/** A command that the person types in a terminal, with one Copy. */
function command(text, label) {
  const d = el('div', 'cmd'); const b = el('button', 'copy', 'Copy'); b.type = 'button'; b.setAttribute('aria-label', label);
  b.onclick = async () => {
    try { await navigator.clipboard.writeText(text); b.textContent = 'Copied'; } catch { b.textContent = 'Select it'; getSelection().selectAllChildren(d.firstChild); }
    setTimeout(() => { b.textContent = 'Copy'; }, 2000);
  };
  d.append(el('code', null, text), b);
  return d;
}

/** What is left before an agent can start here. Only the first open step shows how, so there is one thing to do. */
function renderSetup(steps) {
  const left = steps.filter((x) => !x.done);
  $('setupleft').textContent = `Steps done: ${steps.length - left.length} of ${steps.length}. Agents can start here when all are done.`;
  $('steps').replaceChildren(...steps.map((x) => {
    const li = el('li', x.done ? 'done' : x === left[0] ? 'now' : 'later');
    const body = el('div', 'sbody'); const t = el('div', 'steptitle', x.title); if (x.done) t.append(el('span', 'sr', ' (done)')); body.append(t);
    if (x === left[0]) {
      if (x.note) body.append(el('p', 'muted', x.note));
      if (x.command) body.append(command(x.command, 'Copy the command'));
      if (x.link && safe(x.link.url)) { const p = el('p'); p.append(link(x.link.text, x.link.url, 'btn')); body.append(p); }
    }
    li.append(body); return li;
  }));
}

const JOB_WORDS = { running: 'Working', done: 'Done', failed: 'Failed', stopped: 'Stopped', lost: 'Lost', gone: 'Ended', 'not answering': 'No answer' };

function renderHome(s) {
  const box = $('link'); box.replaceChildren();
  if (s.metorite.connected) {
    const w = s.watcher; const all = s.setup.every((x) => x.done);
    box.append(w.refused ? row('State', 'Not accepted now', 'bad') : row('State', 'Connected', 'ok'), row('Account', s.metorite.email || '-'), row('This machine', s.metorite.machine || '-'),
      row('New agents', !w.on ? 'Turned off' : all ? 'Can start here' : 'Cannot start yet', all ? 'ok' : 'warn'));
    if (w.state && !w.refused) box.append(row('Last check', w.state));
  } else box.append(row('State', 'Not connected', 'warn'));
  const a = $('account'); a.replaceChildren();
  const acc = s.account;
  if (!acc.found) a.append(row('Claude Code', 'Not found', 'warn'));
  else {
    a.append(row('Signed in', acc.signedIn === 'yes' ? 'Yes' : acc.signedIn === 'no' ? 'No' : 'Not known', acc.signedIn === 'yes' ? 'ok' : 'warn'));
    if (acc.name) a.append(row('Account', acc.name));
    if (acc.plan) a.append(row('Plan', acc.plan));
    a.append(row('Limit', acc.limit && acc.limit.reached ? `Reached ${acc.limit.sinceText || 'lately'}` : 'Not reached lately', acc.limit && acc.limit.reached ? 'bad' : 'ok'));
    if (acc.usage && acc.usage.fiveHour) a.append(...usage('5 hours', acc.usage.fiveHour));
    if (acc.usage && acc.usage.weekly) a.append(...usage('Week', acc.usage.weekly));
    if (typeof acc.addonProblem === 'string') a.append(el('p', 'muted', acc.addonProblem.slice(0, 300)));
  }
  const p = $('program'); p.replaceChildren(row('Version', s.version || '-'), row('Installed', s.program.since || '-'));
  if (s.program.installed) p.append(el('p', 'muted', 'To update it, run the install command again:'), command(s.program.update, 'Copy the update command'));
  else p.append(el('p', 'muted', 'This copy did not come from the install command of Metorite. Update it in the way that you installed it.'));
  p.append(el('p', 'muted', 'To open this page again:'), command(s.program.open, 'Copy the open command'));
  p.append(el('p', 'muted', 'To remove it from this machine:'), command(s.program.remove, 'Copy the remove command'));
  const after = el('p', 'muted', 'Then disconnect this machine in Metorite, under Connected computers. '); after.append(link('Open AI agents', s.program.agentsUrl, 'inline')); p.append(after);
  const jobs = $('jobs'); jobs.replaceChildren();
  if (!s.jobs.length) jobs.append(el('p', 'empty', s.setup.every((x) => x.done) ? 'None yet. In Metorite, open a task and press "Ask an agent".' : 'None yet. First do the steps at the top of this page.'));
  else {
    const l = el('div', 'list');
    for (const j of s.jobs) {
      const d = el('div'); const st = el('span', 'chip ' + (j.status === 'running' ? 'ok' : j.status === 'failed' || j.status === 'lost' ? 'bad' : ''), JOB_WORDS[j.status] || j.status);
      d.append(st, el('span', null, `${j.name || j.agent || 'agent'}${j.task ? ` \u00b7 task ${j.task}` : ''}`), el('span', 'muted', j.startedText || '-'), el('span', 'path', j.folder || ''));
      l.append(d);
    }
    jobs.append(l, el('p', 'muted', `Up to ${s.maxRunning} agents work at one time.`));
  }
  const f = $('folders'); f.replaceChildren();
  if (!s.folders.length) f.append(el('p', 'empty', 'No folder yet.'));
  else { const l = el('div', 'list'); for (const x of s.folders) { const d = el('div'); const n = el('div'); if (x.label) n.append(el('div', null, x.label)); n.append(el('div', 'path', x.folder)); d.append(el('span', 'chip', x.commands ? 'Can edit files and run commands' : 'Can edit files'), n, el('span')); l.append(d); } f.append(l); }
}

/** Draw a part only when its data changed, so a poll never takes the focus or a selected text. */
const drawn = {};
function part(name, data, draw) { const sig = JSON.stringify(data); if (drawn[name] !== sig) { draw(); drawn[name] = sig; } }

function render(s) {
  part('setup', s.setup, () => renderSetup(s.setup));
  part('machines', s.machines, () => {
    renderMachines(s.machines);
    const ml = $('maplink'); const url = s.metorite.connected && safe(s.machines.mapUrl); ml.hidden = !url; if (url) ml.href = url;
  });
  part('home', [s.metorite, { ...s.watcher, lastLookSeconds: 0 }, s.account, s.jobs, s.maxRunning, s.folders, s.program, s.version, s.setup], () => renderHome(s));
  part('tabs', s.tabs, () => {
    const add = (id, title) => { const b = el('button', null, title); b.setAttribute('role', 'tab'); b.dataset.id = id; b.setAttribute('aria-controls', id === 'machines' || id === 'home' ? id : 'addon'); b.onclick = () => show(id); $('tabs').append(b); };
    $('tabs').replaceChildren(); add('machines', 'Machines'); for (const t of s.tabs) add(t.id, t.title); add('home', 'This PC');
  });
  show(current, s);
}
function mark() { for (const b of $('tabs').children) { const on = b.dataset.id === current; b.setAttribute('aria-selected', String(on)); b.tabIndex = on ? 0 : -1; } }
$('tabs').onkeydown = (e) => {
  const all = [...$('tabs').children]; const at = all.indexOf(document.activeElement);
  const to = e.key === 'ArrowRight' ? at + 1 : e.key === 'ArrowLeft' ? at - 1 : e.key === 'Home' ? 0 : e.key === 'End' ? all.length - 1 : null;
  if (at < 0 || to === null) return;
  e.preventDefault(); const b = all[(to + all.length) % all.length]; b.click(); b.focus();
};
function show(id, s) {
  current = id; mark();
  const fr = $('addon'); const own = id === 'home' || id === 'machines';
  const t = own ? null : (s || window.__state).tabs.find((x) => x.id === id);
  if (!t && !own) return show('machines', s);
  const state = s || window.__state;
  // A person who turned new agents off knows it, so that step shows on This PC alone.
  $('setup').hidden = !own || state.setup.every((x) => x.done || (id === 'machines' && x.id === 'watch' && !state.watcher.on));
  // With no sign-in the list of steps says it all, so the empty Machines view says nothing more.
  $('groups').hidden = !$('setup').hidden && state.machines.status === 'notconnected';
  $('machines').hidden = id !== 'machines'; $('home').hidden = id !== 'home';
  if (!t) { fr.hidden = true; fr.removeAttribute('src'); return; }
  fr.hidden = false; fr.title = t.title; if (fr.getAttribute('src') !== t.src) fr.src = t.src;
}
async function tick() {
  let next = 5000;
  try {
    const r = await fetch('/api/state', { cache: 'no-store', signal: AbortSignal.timeout(30000) });
    if (!r.ok) throw new Error('bad');
    const s = await r.json();
    // An older program can still run after an update. It gives this page no list, and only a restart helps.
    if (!s.setup || !s.program) { $('stale').textContent = 'Foreman was updated, and the old one still runs. Run: foreman screen --stop. Then run: foreman open'; $('stale').hidden = false; setTimeout(tick, next); return; }
    window.__state = s; render(s); lastOk = Date.now(); $('stale').hidden = true;
    $('stale').textContent = `Foreman does not answer. What you see is old. To start it again, run: ${s.program.open}`;
    if (s.machines.status === 'loading') next = 700; // the first list shows as soon as Metorite gives it
  } catch { if (Date.now() - lastOk > 12000) $('stale').hidden = false; }
  setTimeout(tick, next);
}
tick();
