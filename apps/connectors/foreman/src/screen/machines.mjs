// @ts-check
/**
 * The Machines view of the screen (FORGE-W12). It turns the ONE answer of `GET /foreman/map` into a list
 * of machines, each with its sessions, in words. It draws no line and no graph.
 *
 * Rules that the code keeps:
 *  - Metorite decides who sees which session. This file shows what the answer holds, and nothing more.
 *  - One read, and one cache: the page asks the local server each 5 seconds, and Metorite sees one call in 15.
 *  - A stale answer never reads as live: the view carries its age, and it reads `old` after 2 minutes.
 *  - Every value is plain text (words.mjs). No value is HTML, and no full address leaves this file.
 *  - A link to a task is built from the address of the app (connection.mjs) and a checked id.
 */
import crypto from 'node:crypto';
import os from 'node:os';
import { appMapUrl, appTaskUrl, connectionInfo, loadToken } from '../connection.mjs';
import { MetoriteError, createMapReader } from '../metorite.mjs';
import { mergeJobs } from './here.mjs';
import { plain, relTime } from './words.mjs';

export const REFRESH_MS = 15000;
export const OLD_AFTER_MS = 120000;
const MAX_GROUPS = 40;
const MAX_ROWS = 60;
const MAX_MACHINES = 200;
const NODE = /^[0-9a-f]{24}$/;
const HOST_KINDS = { computer: 'your PC', server: 'home server', cloud: 'cloud server' };
const ROLES = { orchestrator: 'Orchestrator', builder: 'Builder', verifier: 'Verifier', reviewer: 'Reviewer', merger: 'Merger' };
const WAITS = { ci: 'Waits on CI', review: 'Waits on review', deploy: 'Waits on a deploy', member: 'Waits on a person', agent: 'Waits on an agent' };
const UNKNOWN = 'Unknown machine';

const list = (v) => (Array.isArray(v) ? v.filter((x) => x && typeof x === 'object' && !Array.isArray(x)) : []);
const int = (v) => (Number.isFinite(v) && v >= 0 ? Math.round(v) : null);
const pct = (v) => (Number.isFinite(v) ? Math.max(0, Math.min(100, Math.round(v))) : null);
const same = (a, b) => a !== '' && a.toLowerCase() === b.toLowerCase();
const gb = (mb) => Math.round(mb / 1024);
const plural = (n, one, many) => `${n} ${n === 1 ? one : many}`;
/** The real value of an address or a name, for a comparison only. It never reaches the page. @param {unknown} v */
const rawText = (v) => { let x = v; if (v && typeof v === 'object' && !Array.isArray(v)) x = /** @type {any} */ (v).untrusted_text; return typeof x === 'string' ? x.trim().toLowerCase().slice(0, 200) : ''; };
/** The word that the door of Metorite writes for the signed-in member (W12a). */
const YOU = 'you';
const sentence = (t) => t.charAt(0).toUpperCase() + t.slice(1);

/**
 * The state of a run in words, with a tone for its dot: ok, ask, wait, idle or bad.
 * @param {string} key @param {string} on what a wait holds @param {boolean} limited the account of the machine hit its limit
 */
export function stateWords(key, on = '', limited = false) {
  const k = key.toLowerCase();
  if (/limit|credits/.test(k) || (limited && (k === 'stale' || k === 'failed'))) return { text: 'Stopped at the limit', tone: 'bad' };
  if (k === 'awaiting') return { text: 'Asks you', tone: 'ask' };
  if (k === 'waiting') return { text: WAITS[on] || 'Waits', tone: 'wait' };
  if (k === 'working' || k === 'in_progress' || k === 'active') return { text: 'Working', tone: 'ok' };
  if (k === 'answered') return { text: 'Got your answer', tone: 'ok' };
  if (k === 'queued' || k === 'created') return { text: 'Queued', tone: 'wait' };
  if (k === 'stale' || k === 'quiet') return { text: 'Quiet', tone: 'idle' };
  if (k === 'completed' || k === 'done') return { text: 'Done', tone: 'idle' };
  if (k === 'failed') return { text: 'Failed', tone: 'bad' };
  if (k === 'cancelled' || k === 'stopped' || k === 'canceled') return { text: 'Stopped', tone: 'idle' };
  return { text: k ? sentence(k.replace(/_/g, ' ')) : 'Not known', tone: 'idle' };
}

/** The account line of a machine of Metorite (W10): the live account, or the states of its report. @param {any} m @param {number} now */
function reportedAccount(m, now) {
  const accounts = list(m.accounts);
  const a = accounts.find((x) => x.live === true) || accounts[0];
  const limit = list(m.limits)[0];
  const out = { name: '', plan: '', percent: /** @type {number|null} */ (null), resets: /** @type {string|null} */ (null), state: '' };
  if (a) {
    out.name = plain(a.id, 60); out.plan = plain(a.plan, 30); out.percent = pct(a.weekly_pct);
    const r = relTime(a.weekly_resets_at, now); out.resets = r && Date.parse(a.weekly_resets_at) > now ? r : null;
  }
  if (limit) { const r = relTime(limit.resets_at, now); out.state = r && Date.parse(limit.resets_at) > now ? `Limit reached, resets ${r}` : 'Limit reached'; }
  else if (m.quota_state === 'limited') out.state = 'Limit reached';
  else if (m.quota_state === 'near_limit') out.state = 'Near the limit';
  else if (m.account_state === 'rate_limited') out.state = 'Slowed down by the provider';
  else if (m.sign_in_state === 'signed_out') out.state = 'Signed out';
  return out;
}

/** The account line of THIS PC, from the screen state: the add-on or the status command. @param {any} acc @param {number} now */
function localAccount(acc, now) {
  const out = { name: '', plan: '', percent: /** @type {number|null} */ (null), resets: /** @type {string|null} */ (null), state: '' };
  if (!acc || typeof acc !== 'object') return out;
  out.name = plain(acc.name, 60); out.plan = plain(acc.plan, 30);
  const w = acc.usage && acc.usage.weekly;
  if (w) { out.percent = pct(w.percent); const r = relTime(w.resetsAt, now); out.resets = r && Date.parse(w.resetsAt) > now ? r : null; }
  if (acc.found === false) out.state = 'Claude Code not found';
  else if (acc.signedIn === 'no') out.state = 'Signed out';
  else if (acc.limit && acc.limit.reached) out.state = 'Limit reached';
  return out;
}

/**
 * @typedef {{machine:string,email:string,stamp?:string}|null} Here
 * @typedef {{account:any,maxRunning:number,running:number,jobs?:any[]}} Local
 */

/**
 * Build the groups and the top line from one answer.
 * @param {{map:any,machines:any}} answer @param {Here} here @param {Local} local @param {number} now
 */
export function buildView(answer, here, local, now = Date.now()) {
  const map = answer.map || {};
  const rawMachines = (answer.machines || {}).machines;
  const machines = list(Array.isArray(rawMachines) ? rawMachines.slice(0, MAX_MACHINES) : []);
  const sessions = list(map.sessions).filter((s) => typeof s.id === 'string' && NODE.test(s.id)).slice(0, 300);
  const runs = list(map.runs).slice(0, 300);
  /** @type {Map<string,any[]>} */ const runsOf = new Map();
  for (const r of runs) { if (typeof r.session_id !== 'string') continue; if (!runsOf.has(r.session_id)) runsOf.set(r.session_id, []); /** @type {any[]} */ (runsOf.get(r.session_id)).push(r); }
  const byId = new Map(sessions.map((s) => [s.id, s]));
  const hereName = plain(here && here.machine, 80);
  // The identity is compared on the real values, before any mask. A name alone never makes a machine "This PC".
  const own = rawText(here && here.email);
  // The own member is the word `you` (the door of Metorite writes it), or the real own address (older data). A masked colleague is never own.
  const who = (v) => { const t = rawText(v); return t === YOU || (own !== '' && t === own) ? YOU : t; };
  const isHere = (name) => hereName !== '' && same(name, hereName);
  const isHereSession = (s) => isHere(plain(s.host, 80)) && who(s.person) === YOU;

  // Who leads whom: the lines of the map, between two sessions that this answer holds.
  /** @type {Map<string,Set<string>>} */ const leads = new Map();
  /** @type {Map<string,string>} */ const ledBy = new Map();
  for (const l of list(map.lines)) {
    if (!byId.has(l.from) || !byId.has(l.to) || l.from === l.to) continue;
    if (!leads.has(l.from)) leads.set(l.from, new Set());
    /** @type {Set<string>} */ (leads.get(l.from)).add(l.to);
    if (!ledBy.has(l.to)) ledBy.set(l.to, l.from);
  }
  const hostOf = (s) => { const h = plain(s.host, 80); return h === '' ? UNKNOWN : isHereSession(s) ? 'This PC' : h; };
  const nameOf = (s) => plain(s.name, 60) || 'Unnamed session';

  // The run to show for a session: one that asks you, else the newest that is not quiet.
  const rank = (r) => (r.state === 'awaiting' ? 2 : r.quiet === true ? 0 : 1);
  /** @param {string} id */
  const runOf = (id) => (runsOf.get(id) || []).slice().sort((a, b) => rank(b) - rank(a) || (Date.parse(b.last_at) || 0) - (Date.parse(a.last_at) || 0))[0] || null;

  // Machine records, indexed ONE time by the label that the box reports. A record belongs to one member.
  /** @type {Map<string,any[]>} */ const byLabel = new Map();
  for (const m of machines) {
    const k = plain(m.host_label, 80).toLowerCase();
    if (k === '') continue;
    if (!byLabel.has(k)) byLabel.set(k, []);
    /** @type {any[]} */ (byLabel.get(k)).push(m);
  }
  const labelRecords = (name) => byLabel.get(name.toLowerCase()) || [];
  // Sessions group by the host label, so one shared server is one group, whoever the people are. A label splits into one
  // group for each member only when the machine rows of that label name two or more different members.
  // Known limit: two machines with the same name read as one group, because the map holds no machine id.
  const splitLabel = (name) => new Set(labelRecords(name).map((m) => who(m.member)).filter(Boolean)).size > 1;

  /** @type {Map<string, {name:string,kind:string,here:boolean,label:string,person:string,persons:Set<string>,sessions:any[]}>} */
  const groups = new Map();
  /** @param {any} s */
  const group = (s) => {
    const host = hostOf(s);
    const person = who(s.person);
    if (host === 'This PC') {
      if (!groups.has('\0here')) groups.set('\0here', { name: 'This PC', kind: 'your PC', here: true, label: hereName, person: YOU, persons: new Set([YOU]), sessions: [] });
      return /** @type {any} */ (groups.get('\0here'));
    }
    const key = host === UNKNOWN ? '\0unknown' : splitLabel(host) ? `${host.toLowerCase()}\0${person}` : host.toLowerCase();
    if (!groups.has(key)) groups.set(key, { name: host, kind: HOST_KINDS[s.host_kind] || '', here: false, label: host === UNKNOWN ? '' : host, person: splitLabel(host) ? person : '', persons: new Set(), sessions: [] });
    const g = /** @type {any} */ (groups.get(key));
    if (person) g.persons.add(person);
    if (!g.kind && HOST_KINDS[s.host_kind]) g.kind = HOST_KINDS[s.host_kind];
    return g;
  };
  /** The one record of a group, or null. It must be of the member of the group. */
  const recordOf = (g) => {
    if (g.label === '') return null;
    const recs = labelRecords(g.label);
    if (g.here) return recs.find((m) => { const mm = who(m.member); return mm === '' || mm === YOU; }) || null;
    if (g.person) return recs.find((m) => who(m.member) === g.person) || null;
    return recs.find((m) => { const mm = who(m.member); return mm === '' || g.persons.has(mm); }) || null;
  };
  if (here) groups.set('\0here', { name: 'This PC', kind: 'your PC', here: true, label: hereName, person: YOU, persons: new Set([YOU]), sessions: [] });

  let asks = 0;
  /** @type {string|null} */ let answerUrl = null;
  for (const r of runs) {
    if (r.state === 'awaiting' && r.quiet !== true) { asks += 1; if (!answerUrl) answerUrl = appTaskUrl(r.task_id); }
  }

  const rows = new Map();
  for (const s of sessions) {
    const g = group(s);
    const rec = recordOf(g);
    const run = runOf(s.id);
    const limited = Boolean(rec && rec.quota_state === 'limited');
    const st = stateWords(plain(run ? run.state : s.state, 30), plain(run && run.waiting_on, 20), limited);
    const led = ledBy.get(s.id);
    const lead = leads.get(s.id);
    const person = plain(s.person, 120);
    const number = run ? int(run.task_number) : null;
    const row = {
      id: s.id,
      name: nameOf(s),
      role: ROLES[plain(s.role, 20)] || null,
      orchestrator: s.role === 'orchestrator',
      person: person && who(s.person) !== YOU ? person : null,
      number,
      title: run ? plain(run.title, 140) : '',
      taskUrl: run ? appTaskUrl(run.task_id) : null,
      state: st.text, tone: st.tone,
      age: run ? relTime(run.last_at, now, { ago: st.text === 'Done' }) : relTime(s.last_at, now),
      leads: lead && lead.size ? `Leads ${plural(lead.size, 'agent', 'agents')}, on ${[...new Set([...lead].map((id) => hostOf(/** @type {any} */ (byId.get(id)))))].join(' and ')}` : null,
      ledBy: led ? `Led by ${nameOf(/** @type {any} */ (byId.get(led)))} on ${hostOf(/** @type {any} */ (byId.get(led)))}` : null,
      _last: Date.parse(run ? run.last_at : s.last_at) || 0,
      _asks: st.tone === 'ask',
    };
    rows.set(s.id, row);
    g.sessions.push(row);
  }

  const out = [];
  for (const [key, g] of groups) {
    const here_ = g.here;
    const rec = recordOf(g);
    if (here_) g.sessions = mergeJobs(g.sessions, local.jobs || []);
    // An own job goes before the rest, so the limit of the rows never hides it.
    g.sessions.sort((a, b) => Number(b._asks) - Number(a._asks) || Number(b._job === true) - Number(a._job === true) || b._last - a._last);
    const acc = rec && !here_ ? reportedAccount(rec, now) : localAccount(here_ ? local.account : null, now);
    if (here_ && rec) { const r = reportedAccount(rec, now); if (!acc.name && r.name) acc.name = r.name; if (!acc.state) acc.state = r.state; if (acc.percent === null) { acc.percent = r.percent; acc.resets = r.resets; } }
    const free = rec ? int(rec.mem_free_mb) : here_ ? Math.round(os.freemem() / 1048576) : null;
    const total = rec ? int(rec.mem_total_mb) : here_ ? Math.round(os.totalmem() / 1048576) : null;
    const room = rec && int(rec.room_for) !== null ? int(rec.room_for) : here_ ? Math.max(0, local.maxRunning - local.running) : null;
    const offline = Boolean(rec && rec.offline === true);
    out.push({
      key: crypto.createHash('sha1').update(key).digest('hex').slice(0, 12), name: g.name, kind: g.kind, here: here_, account: acc,
      memory: free === null ? null : total ? `${gb(free)} of ${gb(total)} GB free` : `${gb(free)} GB free`,
      room: room === null ? null : room === 0 ? 'No room for more jobs' : `Room for ${room} more ${room === 1 ? 'job' : 'jobs'}`,
      offline: offline ? `Not reporting${relTime(rec.reported_at, now) ? `, last seen ${relTime(rec.reported_at, now, { ago: true })}` : ''}` : null,
      hidden: Math.max(0, g.sessions.length - MAX_ROWS),
      sessions: g.sessions.slice(0, MAX_ROWS).map(({ _last, _asks, _job, ...r }) => r),
    });
  }
  out.sort((a, b) => Number(b.here) - Number(a.here) || Number(a.name === UNKNOWN) - Number(b.name === UNKNOWN) || a.name.localeCompare(b.name));

  // The top line: where the orchestrator is, and who asks you.
  const leaders = sessions.filter((s) => s.role === 'orchestrator').map((s) => ({ s, n: (leads.get(s.id) || new Set()).size, row: rows.get(s.id) }));
  leaders.sort((a, b) => Number(b.row.state !== 'Done') - Number(a.row.state !== 'Done') || Number(isHereSession(b.s)) - Number(isHereSession(a.s)) || b.n - a.n);
  const top = leaders[0];
  const lead = top ? `${nameOf(top.s)} on ${hostOf(top.s)} ${top.n ? `leads ${plural(top.n, 'agent', 'agents')}` : 'leads no agent'}` : null;
  return {
    top: { lead, asks, asksText: !sessions.length && !(local.jobs || []).length ? 'No agent works on your machines now' : asks === 0 ? 'No agent waits for your answer' : `${plural(asks, 'agent waits', 'agents wait')} for your answer`, answerUrl },
    groups: out.slice(0, MAX_GROUPS),
    hiddenGroups: Math.max(0, out.length - MAX_GROUPS),
    truncated: map.truncated === true,
  };
}

/** The reader of the screen: the saved token of this PC, and ONE `GET /foreman/map`. The reader is kept for one saved sign-in. */
export function defaultMapReader() {
  /** @type {{stamp:string,reader:{read:()=>Promise<any>}}|null} */
  let kept = null;
  return async () => {
    const c = connectionInfo();
    if (!c) throw new MetoriteError('signin');
    if (!kept || kept.stamp !== c.stamp) kept = { stamp: c.stamp, reader: createMapReader(loadToken()) };
    return kept.reader.read();
  };
}

/**
 * The cache of the map. `snapshot` never waits for Metorite: it starts one read when one is due, and answers from
 * the last good read. A read starts at most once in `gapMs`, and never while another runs.
 * @param {{read:()=>Promise<{map:any,machines:any}>,now?:()=>number,gapMs?:number,oldAfterMs?:number}} o
 */
export function createFeed({ read, now = Date.now, gapMs = REFRESH_MS, oldAfterMs = OLD_AFTER_MS }) {
  /** @type {{answer:{map:any,machines:any},at:number}|null} */ let good = null;
  /** @type {{kind:string,message:string}|null} */ let fail = null;
  /** @type {{sig:string,view:any}|null} */ let built = null;
  /** @type {string|null} */ let bound = null;
  let gen = 0;
  let nextAt = 0;
  let busy = false;
  // The answer of one sign-in never shows under another one, and never after Metorite refused the token.
  const CLEARS = new Set(['notyet', 'signin', 'revoked', 'refused']);
  const poke = () => {
    if (busy || now() < nextAt) return;
    const mine = gen;
    busy = true; nextAt = now() + gapMs;
    Promise.resolve().then(read).then((a) => { if (mine !== gen) return; good = { answer: a, at: now() }; fail = null; built = null; }, (e) => {
      if (mine !== gen) return;
      if (e instanceof MetoriteError) {
        fail = { kind: e.kind, message: e.message };
        if (CLEARS.has(e.kind)) { good = null; built = null; }
        if (e.retryAfterS) nextAt = Math.max(nextAt, now() + e.retryAfterS * 1000);
      } else fail = { kind: 'down', message: 'Foreman could not read the saved sign-in. Run: foreman connect' };
    }).finally(() => { if (mine === gen) busy = false; });
  };
  const api = {
    /** @param {Here} here @param {Local} local */
    snapshot(here, local) { return { ...answerOf(here, local), mapUrl: appMapUrl() }; },
  };
  /** @param {Here} here @param {Local} local */
  function answerOf(here, local) {
    const t = now();
    const key = here ? `${here.stamp || ''}|${String(here.email || '').toLowerCase()}|${here.machine}` : null;
    if (key !== bound) { bound = key; gen += 1; good = null; fail = null; built = null; nextAt = 0; busy = false; }
    if (!here) return { status: 'notconnected', message: 'This PC is not connected to Metorite. In a terminal, run: foreman connect', updated: null, view: null };
    poke();
    if (fail && fail.kind === 'notyet') return { status: 'notyet', message: fail.message, updated: null, view: null };
    if (good) {
      const old = t - good.at > oldAfterMs;
      // The view is built ONE time for a good read. It is built again only when the read, the own state or the half minute changes.
      const sig = JSON.stringify([good.at, here.machine, here.email, local, Math.floor(t / 30000)]);
      if (!built || built.sig !== sig) {
        try { built = { sig, view: buildView(good.answer, here, local, t) }; } catch { return { status: 'error', message: 'Metorite sent a list that Foreman cannot read.', updated: null, view: null }; }
      }
      return {
        status: old ? 'old' : 'ok',
        message: old ? `${fail ? fail.message : 'Metorite did not answer in time.'} This list is old.` : '',
        updated: `Updated ${relTime(good.at, t, { ago: true })}`,
        view: built.view,
      };
    }
    if (fail) return { status: 'error', message: fail.message, updated: null, view: null };
    return { status: 'loading', message: 'Reading your machines from Metorite...', updated: null, view: null };
  }
  return api;
}
