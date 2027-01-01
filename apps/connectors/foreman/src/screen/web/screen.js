'use strict';
// The Foreman screen. It reads /api/state and writes text only (textContent), so no value is ever run as HTML.
const $ = (id) => document.getElementById(id);
const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text !== undefined) e.textContent = text; return e; };
const put = (e, ...kids) => { e.append(...kids.filter(Boolean)); return e; };
let lastOk = 0;
let current = 'home';
/** The agent and the machine that a person opened. */
let bay = null;
let machine = null;

/** Only an https address is a link. The server builds it, and the page checks it again. */
const safe = (href) => { try { return new URL(href).protocol === 'https:' ? href : null; } catch { return null; } };
/** A link to Metorite. The text is a text node. Without a safe address there is no link. */
const link = (text, href, cls) => { const h = safe(href); if (!h) return null; const a = el('a', cls, text); a.href = h; a.target = '_blank'; a.rel = 'noopener noreferrer'; return a; };
const count = (n, one, many) => `${n} ${n === 1 ? one : many}`;

/** One row: a bold name with a line below it, and a value at the right. */
const row = (name, below, right) => put(el('div'), put(el('div'), typeof name === 'string' ? el('b', null, name) : name, below ? el('p', 'muted small', below) : null), typeof right === 'string' ? el('span', 'muted small num', right) : right || el('span'));
function meter(percent, text) {
  const p = Math.max(0, Math.min(100, Math.round(Number(percent) || 0)));
  const m = el('span', 'meter'); m.setAttribute('role', 'img'); m.setAttribute('aria-label', `${p} percent`);
  const i = el('i', p >= 80 ? 'hot' : ''); i.style.width = `${p}%`; m.append(i);
  return put(el('div', 'use small num'), m, el('span', null, text));
}

/** A command that the person types in a terminal, with one Copy. */
function command(text, label) {
  const d = el('div', 'cmd'); const b = el('button', 'btn', 'Copy'); b.type = 'button'; b.setAttribute('aria-label', label);
  b.onclick = async () => {
    try { await navigator.clipboard.writeText(text); b.textContent = 'Copied'; } catch { b.textContent = 'Select it'; getSelection().selectAllChildren(d.firstChild); }
    setTimeout(() => { b.textContent = 'Copy'; }, 2000);
  };
  return put(d, el('code', null, text), b);
}

/** The app shows this page under its own name. A browser has no dialog for an ask, so there the page shows the command. */
const IN_APP = navigator.userAgent === 'MetoriteForeman';
const ASKS = ['folder', 'folder-remove', 'resume', 'service', 'update', 'connect'];
/** The end of the hold of each button. A redraw makes a new button, and that one keeps the rest of the hold. */
const held = {};
/** A button that asks the app for its dialog. The page itself changes nothing. */
function asker(name, text, look = 'btn') {
  if (!IN_APP || !ASKS.includes(name)) return null;
  const b = el('button', look, text); b.type = 'button'; b.dataset.key = `ask-${name}`;
  const hold = () => { const left = (held[name] || 0) - performance.now(); if (left > 0) { b.disabled = true; setTimeout(() => { b.disabled = false; }, left); } };
  b.onclick = () => { held[name] = performance.now() + 3000; hold(); location.href = `foreman-ask:${name}`; };
  hold();
  return b;
}

const TONE = { ok: 'ok', ask: 'ask', bad: 'bad' };
/** The machine list of Metorite. An old one still counts: a question in it still waits. The page says how old it is. */
const listOf = (s) => (['ok', 'old'].includes(s.machines.status) && s.machines.view) || null;
/** How many more agents a machine takes. Null when nobody knows. */
const roomOf = (g) => { const m = /^Room for (\d+)/.exec((g && g.room) || ''); return m ? Number(m[1]) : g && g.room ? 0 : null; }; // the words of buildView
const live = (g) => g.sessions.filter((x) => x.state !== 'Done');
/** The agents of this PC. Foreman put its own running jobs in the list already (`here.mjs`), also when Metorite gives no list. */
function agentsHere(s) {
  const v = listOf(s); const g = v && v.groups.find((x) => x.here);
  return (g ? live(g) : s.here).map((x) => ({ id: x.id, title: x.title || x.name, who: x.name, state: x.state, tone: x.tone, age: x.age, url: x.taskUrl, more: x.folder || [x.role, x.leads, x.ledBy].filter(Boolean).join('. ') }));
}
const hiddenHere = (s) => { const v = listOf(s); const g = v && v.groups.find((x) => x.here); return g ? g.hidden : 0; };
/** The set-up counts as open while a step is left. A pause that the person chose is no open step. */
const openSteps = (s) => s.setup.filter((x) => !x.done && !(x.id === 'watch' && !s.watcher.on));
/** This PC worked before, and one thing broke. That is a problem, and not a first set-up. */
const broke = (s) => s.setup.every((x) => x.done || !['metorite', 'folder'].includes(x.id)) || Boolean(s.metorite.connected && s.watcher.refused);
const limitText = (s) => (s.account.limit && s.account.limit.reached ? `The Claude account reached its limit ${s.account.limit.sinceText || 'lately'}.` : '');
/** A new version is on trial, or the old one comes back. No start order begins then. */
const holds = (s) => Boolean(s.watcher.on && s.update && s.update.holds);
const roomHere = (s) => { const v = listOf(s); const n = roomOf(v && v.groups.find((x) => x.here)); return n === null ? Math.max(0, s.maxRunning - s.running) : n; };

function headline(s, agents) {
  const left = openSteps(s);
  const asks = agents.filter((a) => a.tone === 'ask').length;
  const all = agents.length + hiddenHere(s); const works = all - asks;
  if (s.metorite.connected && s.watcher.refused) return ['Metorite does not accept this PC now', 'No new agent can start.'];
  if (left.length && broke(s)) return [left[0].id !== 'claude' ? 'Foreman does not look for new work' : s.account.found ? 'Claude Code is signed out' : 'Claude Code is not on this PC', 'No new agent can start. This is how to go on:'];
  if (left.length) return ['Set up this PC', `${count(left.length, 'step is', 'steps are')} left. Then agents can work here.`];
  const room = roomHere(s);
  const free = holds(s) ? 'New agents wait, because Foreman changes its version.' : !s.watcher.on ? 'New agents are paused. The ones that work now go on.' : limitText(s) || (room > 0 ? `There is room for ${room} more.` : 'There is no room for more.');
  if (asks) return [`${count(asks, 'agent needs', 'agents need')} you`, `${works ? `${count(works, 'more is', 'more are')} on this PC. ` : ''}${free}`];
  if (!agents.length && s.machines.status === 'error') return ['Foreman cannot see your agents now', s.machines.message];
  if (!agents.length) return ['No agent works on this PC now', holds(s) ? free : s.watcher.on && limitText(s) ? limitText(s) : s.watcher.on ? 'Open a task in Metorite and press "Ask an agent".' : 'New agents are paused.'];
  return [`${count(all, 'agent is', 'agents are')} on this PC`, free];
}

/** What is left before an agent can start here. Only the first open step shows how, so there is one thing to do. */
function renderSteps(s) {
  const left = openSteps(s);
  $('steps').hidden = !left.length; $('steps').className = broke(s) ? 'fix' : '';
  $('steps').replaceChildren(...(broke(s) ? left.slice(0, 1) : s.setup).map((x) => {
    const now = x === left[0];
    const li = el('li', x.done ? 'done' : now ? 'now' : ''); const body = el('div'); const t = el('b', null, x.title); if (x.done) t.append(el('span', 'sr', ' (done)'));
    if (!broke(s)) body.append(t); // the title of the page names the fault
    const ask = now && x.ask && asker(x.ask.name, x.ask.text, 'btn go');
    if (ask) put(body, el('p', 'muted', x.ask.note), ask);
    else if (now) put(body, x.note ? el('p', 'muted', x.note) : null, x.command ? command(x.command, 'Copy the command') : null, x.link ? link(x.link.text, x.link.url, 'btn go') : null);
    return put(li, body);
  }));
}

function renderHome(s) {
  const agents = agentsHere(s);
  const [head, sub] = headline(s, agents);
  $('head').textContent = head; $('sub').textContent = sub;
  renderSteps(s);
  const setup = openSteps(s).length > 0;

  const list = listOf(s); const top = list && list.top;
  const age = $('hnote'); age.hidden = !(s.machines.status === 'old' || (s.machines.status === 'error' && agents.length)); age.textContent = [s.machines.message, s.machines.updated].filter(Boolean).join(' ');
  const mine = agents.find((a) => a.tone === 'ask');
  const box = $('ask'); box.replaceChildren(); box.hidden = !(top && top.asks > 0 && safe(top.answerUrl));
  if (!box.hidden) put(box, put(el('div'), el('p', 'muted small', mine ? 'On this PC' : 'On another machine'), el('strong', null, mine ? mine.title : top.asksText)), link('Answer', mine && mine.url ? mine.url : top.answerUrl, 'btn go'));

  const bays = $('bays'); bays.hidden = setup && !agents.length;
  if (bay && !agents.some((a) => a.id === bay)) bay = null;
  bays.replaceChildren(...agents.map((a) => {
    const b = el('button', `bay ${TONE[a.tone] || ''}`); b.type = 'button'; b.dataset.key = `bay-${a.id}`; b.setAttribute('aria-expanded', String(bay === a.id)); b.setAttribute('aria-controls', 'detail');
    b.onclick = () => { bay = bay === a.id ? null : a.id; keep(() => renderHome(window.__state)); };
    return put(b, el('span', 'state small', a.state), el('strong', null, a.title), put(el('span', 'foot muted small'), el('span', null, a.who), el('span', 'num', a.age || '')));
  }));
  const room = roomHere(s);
  if (!setup && !s.watcher.refused && (!s.watcher.on || (room > 0 && !limitText(s)))) bays.append(put(el('div', 'bay free'), el('span', null, holds(s) ? 'Waits' : s.watcher.on ? 'Free' : 'Paused'), el('span', 'small', holds(s) ? s.update.text : s.watcher.on ? `Room for ${room} more. Start one from a task in Metorite` : 'No new agent starts here'), s.watcher.on ? null : asker('resume', 'Take new agents')));

  const a = agents.find((x) => x.id === bay); const d = $('detail'); d.hidden = !a; d.replaceChildren();
  if (a) put(d, put(el('div'), el('strong', null, a.title), el('p', 'muted', [a.who, a.state, a.age].filter(Boolean).join(', '))), a.more ? el('p', null, a.more) : null, a.url ? put(el('div', 'acts'), link('Open the task', a.url, 'btn')) : null);

  const around = $('around'); around.replaceChildren();
  const acc = s.account;
  if (acc.found) {
    const week = acc.usage && acc.usage.weekly;
    const limit = acc.limit && acc.limit.reached;
    around.append(row('Claude account', [acc.signedIn === 'no' ? 'Signed out' : acc.name, acc.plan].filter(Boolean).join(', ') || 'Signed in',
      limit ? el('span', 'bad small', `Limit reached ${acc.limit.sinceText || 'lately'}`) : week && Number.isFinite(week.percent) ? meter(week.percent, `${Math.round(week.percent)}% of the week used`) : null));
  }
  if (list) for (const g of list.groups.filter((x) => !x.here)) around.append(row(g.name, g.offline || [count(g.sessions.length + g.hidden, 'agent', 'agents'), g.room].filter(Boolean).join('. '), mini(g)));
}

/** One mark for each agent and each free place, at most 12, and the count beside them. */
function mini(g) {
  const all = live(g); const room = roomOf(g); const n = all.length + g.hidden;
  const m = el('span', 'mini');
  for (const x of all.slice(0, 12)) m.append(el('i', TONE[x.tone] || ''));
  for (let i = 0; i < Math.min(room || 0, 12 - Math.min(12, all.length)); i += 1) m.append(el('i', 'free'));
  m.setAttribute('aria-hidden', 'true');
  return put(el('div', 'marks small num'), m.children.length ? m : null, el('span', null, room === null ? count(n, 'agent', 'agents') : `${n} of ${n + room}`));
}

function renderMachines(s) {
  const m = s.machines; const v = m.view; const note = $('mnote'); const groups = $('groups'); const foot = $('mfoot');
  const ml = $('maplink'); const url = s.metorite.connected && safe(m.mapUrl); ml.hidden = !url; if (url) ml.href = url;
  foot.hidden = true; note.hidden = true; groups.replaceChildren();
  if (!v) { $('msub').textContent = m.status === 'notyet' ? `${m.message} You do not need to do anything.` : m.message; return; }
  $('msub').textContent = [v.top.lead, v.top.asksText].filter(Boolean).join('. ') + '.';
  const old = m.status === 'old';
  if (old || m.updated) { note.hidden = false; note.textContent = old ? `${m.message} ${m.updated}` : m.updated; note.className = old ? 'warn' : 'muted small'; }
  if (machine === null && v.groups[0]) machine = v.groups[0].key;
  for (const g of v.groups) {
    const on = machine === g.key; const a = g.account;
    const name = el('button', 'open', g.name); name.type = 'button'; name.setAttribute('aria-expanded', String(on)); name.dataset.key = `machine-${g.key}`;
    name.onclick = () => { machine = on ? '' : g.key; keep(() => renderMachines(window.__state)); };
    const d = row(name, [g.kind && g.kind[0].toUpperCase() + g.kind.slice(1), g.offline, g.room, g.memory].filter(Boolean).join('. '), mini(g)); if (old) d.classList.add('old');
    if (on) {
      const list = el('div', 'sess');
      const who = [a.name, a.plan, a.state].filter(Boolean).join(', ');
      if (who || a.percent !== null) list.append(put(el('div', 'small'), el('span', 'muted', who || 'Claude account'), a.percent !== null ? meter(a.percent, `${a.percent}% of the week${a.resets ? `, resets ${a.resets}` : ''}`) : null));
      for (const r of g.sessions) {
        const text = (r.number !== null ? `#${r.number} ` : '') + (r.title || r.name);
        const below = [r.title ? r.name : '', r.role, r.person, r.leads, r.ledBy].filter(Boolean).join(', ');
        list.append(put(el('div'), put(el('div'), (r.taskUrl && link(text, r.taskUrl)) || el('span', null, text), below ? el('p', 'muted small', below) : null), el('span', `state small num ${TONE[r.tone] || ''}`, [r.state, r.age].filter(Boolean).join(', '))));
      }
      if (g.hidden) list.append(el('p', 'muted small', `${count(g.hidden, 'more agent is', 'more agents are')} not shown. Metorite shows all of them.`));
      if (list.children.length) d.append(list);
    }
    groups.append(d);
  }
  const extra = [v.hiddenGroups ? `${count(v.hiddenGroups, 'more machine is', 'more machines are')} not shown.` : '', v.truncated ? 'The list is cut. Metorite shows all of it.' : ''].filter(Boolean).join(' ');
  if (extra) { foot.textContent = extra; foot.hidden = false; }
}

const JOB_WORDS = { running: 'Working', done: 'Done', failed: 'Failed', stopped: 'Stopped', lost: 'Lost', gone: 'Ended', 'not answering': 'No answer' };
/** A row with one command below its words. */
const act = (name, below, cmd, label) => put(el('div', 'full'), put(el('div'), el('b', null, name), el('p', 'muted small', below)), cmd ? command(cmd, label) : null);

function renderSettings(s) {
  const f = $('folders'); f.replaceChildren();
  if (!s.folders.length) f.append(row('No folder yet', 'An agent can work in no folder of this PC.'));
  for (const x of s.folders) {
    const p = el('p', 'path muted', x.folder);
    f.append(put(el('div'), put(el('div'), x.label ? el('b', null, x.label) : null, p), el('span', 'muted small', x.commands ? 'Edits files and runs commands' : 'Edits files only')));
  }
  const add = s.metorite.connected && asker('folder', 'Choose a folder');
  if (add) f.append(put(el('div'), put(el('div'), el('p', 'muted small', 'Foreman asks you before it changes anything. To change what agents may do in a folder, choose it again.')), put(el('div', 'acts'), add, s.folders.length ? asker('folder-remove', 'Take one away') : null)));
  const l = $('link'); const w = s.watcher; const acc = s.account;
  l.replaceChildren(row('Metorite', s.metorite.connected ? [s.metorite.email, s.metorite.machine].filter(Boolean).join(', ') : 'This PC is not connected', s.metorite.connected && !w.refused ? el('span', 'ok small', 'Connected') : el('span', 'warn small', w.refused ? 'Not accepted now' : 'Not connected')));
  if (w.state && !w.refused) l.append(row('Last check for new work', w.state));
  l.append(row('Claude Code', !acc.found ? 'Foreman did not find it on this PC' : [acc.name, acc.plan].filter(Boolean).join(', '), !acc.found ? el('span', 'warn small', 'Not found') : el('span', `${acc.signedIn === 'no' ? 'warn' : 'ok'} small`, acc.signedIn === 'yes' ? 'Signed in' : acc.signedIn === 'no' ? 'Signed out' : 'Not known')));
  if (acc.usage && acc.usage.fiveHour && Number.isFinite(acc.usage.fiveHour.percent)) l.append(row('Last 5 hours', acc.usage.fiveHour.resets ? `Resets ${acc.usage.fiveHour.resets}` : '', meter(acc.usage.fiveHour.percent, `${Math.round(acc.usage.fiveHour.percent)}% used`)));
  if (acc.usage && acc.usage.weekly && Number.isFinite(acc.usage.weekly.percent)) l.append(row('This week', acc.usage.weekly.resets ? `Resets ${acc.usage.weekly.resets}` : '', meter(acc.usage.weekly.percent, `${Math.round(acc.usage.weekly.percent)}% used`)));
  if (typeof acc.addonProblem === 'string') l.append(row('Account add-on', acc.addonProblem.slice(0, 300)));
  const p = $('program'); const g = s.program; const u = s.update;
  // The app asks. A browser has no dialog, so it shows the command.
  const now = u && u.ask && asker('update', 'Update now');
  const own = `Version ${s.version || '-'}`; const since = `Installed ${g.since || '-'}.`;
  const version = !u ? null : now ? put(el('div'), put(el('div'), el('b', null, own), el('p', 'muted small', `${since} ${u.text}`)), put(el('div', 'acts'), now)) : act(own, `${since} ${u.text}`, u.command, 'Copy the update command');
  p.replaceChildren(row('Agents at one time', 'More agents need more memory.', String(s.maxRunning)),
    ...(typeof s.workLog !== 'boolean' ? [] : [act(`Work log: ${s.workLog ? 'on' : 'off'}`, `When it is on, and your company turned it on too, Metorite gets what an agent says and its steps. To turn it ${s.workLog ? 'off' : 'on'}, run:`, s.workLog ? g.logOff : g.logOn, 'Copy the work log command')]),
    version || (g.installed ? act(`Version ${s.version || '-'}`, `Installed ${g.since || '-'}. To update it, run the install command again.`, g.update, 'Copy the update command') : row(`Version ${s.version || '-'}`, `Installed ${g.since || '-'}. Update it in the way that you installed it.`)),
    act('Open this window again', 'In a terminal, run:', g.open, 'Copy the open command'), act('Remove Foreman from this PC', 'Your folders stay. Then disconnect this PC in Metorite, under Connected computers.', g.remove, 'Copy the remove command'));
  const revoke = link('Open AI agents in Metorite', g.agentsUrl, 'small'); if (revoke) p.lastChild.append(revoke);
  const j = $('jobs'); j.replaceChildren();
  if (!s.jobs.length) j.append(row('None yet', 'In Metorite, open a task and press "Ask an agent".'));
  for (const x of s.jobs) {
    const bad = x.status === 'failed' || x.status === 'lost';
    j.append(put(el('div'), put(el('div'), el('b', null, `${x.name || x.agent || 'Agent'}${x.task ? `, task ${x.task}` : ''}`), el('p', 'path muted', x.folder || '')), el('span', `small num ${bad ? 'bad' : x.status === 'running' ? 'ok' : 'muted'}`, [JOB_WORDS[x.status] || x.status, x.startedText].filter(Boolean).join(', '))));
  }
}

/** Draw a part only when its data changed, so a poll never takes the focus or a selected text. */
const drawn = {};
const keyOf = (e) => `${e.tagName} ${e.dataset.key || e.getAttribute('aria-label') || `${e.getAttribute('href') || ''} ${e.textContent}`}`;
/** A new drawing makes new elements. The one that had the focus gets it again: the same key, and the same place among equals. */
function keep(draw) {
  const was = document.activeElement; const find = () => [...document.querySelectorAll('a, button')];
  if (!was || !['A', 'BUTTON'].includes(was.tagName)) return draw();
  const key = keyOf(was); const at = find().filter((e) => keyOf(e) === key).indexOf(was);
  draw();
  if (was.isConnected) return undefined;
  const same = find().filter((e) => keyOf(e) === key); const to = same[at] || same[0]; if (to) to.focus({ preventScroll: true });
  return undefined;
}
function part(name, data, draw) { const sig = JSON.stringify(data); if (drawn[name] !== sig) { keep(draw); drawn[name] = sig; } }
const OWN = ['home', 'machines', 'settings'];

function render(s) {
  const watcher = { ...s.watcher, lastLookSeconds: 0 };
  part('home', [s.setup, s.machines, s.metorite, watcher, s.account, s.here, s.maxRunning, s.running, s.update], () => renderHome(s));
  part('machines', [s.machines, s.metorite.connected], () => renderMachines(s));
  part('settings', [s.metorite, watcher, s.account, s.jobs, s.maxRunning, s.workLog, s.folders, s.program, s.update, s.version], () => renderSettings(s));
  const asks = agentsHere(s).filter((a) => a.tone === 'ask').length;
  part('tabs', [s.tabs, asks], () => {
    const add = (id, title, n) => { const b = el('button', null, title); b.type = 'button'; b.setAttribute('role', 'tab'); b.dataset.id = id; b.dataset.key = `tab-${id}`; b.setAttribute('aria-controls', OWN.includes(id) ? id : 'addon'); if (n) { const c = el('span', 'count', String(n)); c.append(el('span', 'sr', ' need you')); b.append(c); } b.onclick = () => show(id); $('tabs').append(b); };
    $('tabs').replaceChildren(); add('home', 'This PC', asks); add('machines', 'Machines'); for (const t of s.tabs) add(t.id, t.title); add('settings', 'Settings');
    mark();
  });
  const can = s.watcher.on && !s.watcher.refused && s.setup.every((x) => x.done);
  const take = $('take'); const limit = can && limitText(s); take.textContent = limit ? 'Claude limit reached' : can && holds(s) ? 'New agents wait' : can ? 'Takes new agents' : !s.watcher.on ? 'New agents are paused' : 'No new agent can start'; take.className = `take ${limit || (can && holds(s)) ? 'warn' : can ? 'ok' : !s.watcher.on ? 'muted' : 'warn'}`; take.title = take.textContent;
  show(current, s);
}
function mark() { for (const b of $('tabs').children) { const on = b.dataset.id === current; b.setAttribute('aria-selected', String(on)); b.tabIndex = on ? 0 : -1; } }
$('tabs').onkeydown = (e) => {
  const all = [...$('tabs').children]; const at = all.indexOf(document.activeElement);
  const to = ['ArrowDown', 'ArrowRight'].includes(e.key) ? at + 1 : ['ArrowUp', 'ArrowLeft'].includes(e.key) ? at - 1 : e.key === 'Home' ? 0 : e.key === 'End' ? all.length - 1 : null;
  if (at < 0 || to === null) return;
  e.preventDefault(); const b = all[(to + all.length) % all.length]; b.click(); b.focus();
};
function show(id, s) {
  current = id; mark();
  const own = OWN.includes(id); const fr = $('addon');
  const t = own ? null : (s || window.__state).tabs.find((x) => x.id === id);
  if (!t && !own) return show('home', s);
  for (const o of OWN) $(o).hidden = o !== id;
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
    if (!s.setup || !s.program || !s.here) { $('stale').textContent = 'Foreman was updated, and the old one still runs. Run: foreman screen --stop. Then run: foreman open'; $('stale').hidden = false; setTimeout(tick, next); return; }
    window.__state = s; render(s); lastOk = Date.now(); $('stale').hidden = true;
    $('stale').textContent = `Foreman does not answer. What you see is old. To start it again, run: ${s.program.open}`;
    if (s.machines.status === 'loading') next = 700; // the first list shows as soon as Metorite gives it
  } catch { if (Date.now() - lastOk > 12000) $('stale').hidden = false; }
  setTimeout(tick, next);
}
tick();
