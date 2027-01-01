// @ts-check
/**
 * The loop of the Foreman with Metorite (FORGE-7, metorite_forge.md §4 and
 * §14.2). One call, `POST /foreman/sync`: the report goes up, and the start
 * and stop orders come down in the answer.
 *
 * This file uses no network. `metorite.mjs` holds the one network call.
 *
 * - The journal: one file for each start id, made with the flag `wx`. So one
 *   order gives one process, and the same order again gives none (§4.5, lock 4).
 * - Adoption: a job lives when its supervisor pid lives AND has the start time
 *   that the journal saved. Any other job reads `lost` (§4.10).
 * - Stop: the supervisor asks the child to end, and ends the whole tree after
 *   20 seconds (§4.7).
 * - Two `revoked` answers in a row stop each job of the loop. A 500, a 403 or
 *   another 401 stops nothing (§4.10).
 * - A result stays in the journal for 7 days, and then it goes (§4.10).
 *
 * `foreman watch` runs this loop when a runner token is saved (FORGE-7b, task
 * 5960). sync.mjs makes the Foreman from its inputs: the runner token
 * (connection.mjs), the folder label with its project (bindings.mjs) and the
 * machine number (machine.mjs). It also says when nothing may start.
 */
import crypto from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { allAdapters, getAdapter, takesTasks } from './adapters.mjs';
import { loadToken, mcpConfig, redact } from './connection.mjs';
import { FINAL, agentsReport, listJobs, loadJob, holdsSlot, requestStop, runningCount, startJob, stopSessionOf } from './jobs.mjs';
import { createReader, createSyncer, MetoriteError } from './metorite.mjs';
import { needsUpdate } from './needsupdate.mjs';
import { wantClose } from './bg.mjs';
import { fullAccounts, limitOf } from './limits.mjs';
import { closeOrders, closeSessionsOf, rememberRun, sessionWorks } from './reach.mjs';
import { findProgram } from './resolve.mjs';
import { homeDir, jobDir, jobFolder, politeStopMs, readJson, settings, updateRuns, writeFileAtomic } from './store.mjs';
import { adminCheck, matchProcess, procStart } from './tree.mjs';
import { floorMb, freeMb, placeFor, promptFor, titleOf, uuid } from './watch.mjs';
import { reportedAccounts } from './accountreport.mjs';
import { claimOrder, newNotes, orderRuns, ordersChanged, pruneOrders, refreshOrders, reportHad, sayAgain, startOrder, updatable, UPDATE_CLI_KEYS, UPDATE_ORDER_KEYS, updateReport } from './cliorder.mjs';
import { busy, isProject, worksIn } from './worktree.mjs';

// ---- The wire of FORGE-4a (pull request 4436). Pinned by test/forge-wire.test.mjs. ----

// apps/services/gateway/gateway/routes/projects/agent_run_starts.py:557 and :559
export const START_KEYS = Object.freeze(['start_id', 'run_id', 'task_id', 'project_id', 'agent', 'folder', 'kind']);
export const STOP_KEYS = Object.freeze(['start_id']);
// agent_run_starts.py:541, :543 and :546
export const JOB_STATES = Object.freeze(['running', 'stopping', 'ended', 'refused']);
export const JOB_RESULTS = Object.freeze(['done', 'failed', 'stopped', 'limit', 'signed_out', 'lost']);
export const JOB_REFUSALS = Object.freeze(['not_your_machine', 'machine_not_for_project', 'no_folder', 'agent_missing', 'signed_out', 'account', 'room', 'bad_order']);
// apps/services/gateway/gateway/agent_place_ready.py BLOCKED_WORDS (§21.3). Pinned by tests/unit/test_foreman_wire.py.
export const BLOCKED = Object.freeze(['room', 'account', 'sign_in']);
// packages/acb_auth/acb_auth/agent_oauth.py:990 to :999
export const WIRE = Object.freeze({
  INSTANCE_PATTERN: '[0-9a-f]{16}', MACHINE_PATTERN: '[0-9a-f]{32}', VERSION_MAX: 20, AGENTS_MAX: 8,
  FOLDERS_MAX: 32, FOLDER_LABEL_MAX: 80, JOBS_MAX: 64, ORDERS_MAX: 16, WAIT_S: 60,
});
// apps/services/gateway/gateway/routes/projects/forge_checks.py:38 CLI_KEY_PATTERN
export const CLI_KEY = /^[a-z0-9][a-z0-9:_.-]{0,63}$/;

// ---- The rules of the Foreman (§4.2, §4.10) ----

/** The kinds of order that rung 2 starts. `fix` and `verify` wait for the clean room of FORGE-13. */
const KINDS = new Set(['work', 'answer']);
/** The wait after an outage: random, from 5 seconds, and its limit doubles up to 5 minutes. */
export const MIN_WAIT_S = 5;
export const MAX_WAIT_S = 300;
/** At most one sync in 2 seconds, also when a job changes. */
export const MIN_GAP_MS = 2000;
/** Two `revoked` answers in a row stop each job. */
export const REVOKED_IN_A_ROW = 2;
/** A result that Metorite had stays on disk this long, by the time of its file. */
export const KEEP_MS = 7 * 24 * 3600 * 1000;
/**
 * The stub of a stop for an unknown start id stays this long after Metorite
 * had it, by the time of its file. Its wx file blocks a start with that id.
 * A start order with that id after this time is a fault of the server.
 */
export const STUB_KEEP_MS = 3600 * 1000;
/** The most files in the journal. Over it, a new order gets no file and starts nothing. */
export const JOURNAL_MAX = 2000;
/** A loop lock that nobody touched for this long belongs to a Foreman that hangs or ended. */
export const LOCK_STALE_MS = 15 * 60 * 1000;
/** A journal file that never got past its checks after this long is a start that a crash cut. */
const CUT_MS = 120 * 1000;
const MAX_LOG = 256 * 1024;
/** The most extra syncs of `once`. */
const ONCE_MORE = 2;
/** The CLIs of the machine are read again after this long: their versions, and if each one is signed in. */
export const AGENTS_EVERY_MS = 5 * 60 * 1000;

/** The most that a start waits for the title of its task. */
export const TITLE_TIMEOUT_MS = 10000;
/** A server that refuses `needs_update` gets no such key for this long (§20.8). */
export const NO_MARK_MS = 3600 * 1000;

/** A folder label of the wire: 1 to 80 characters, no control character, and never a path. @param {unknown} v */
export const LABEL_OK = (v) => typeof v === 'string' && v.length >= 1 && v.length <= WIRE.FOLDER_LABEL_MAX && !/[/\\]/.test(v) && !/[\p{C}]/u.test(v);
export const FOREMAN_VERSION = (() => {
  try {
    const v = JSON.parse(fs.readFileSync(path.join(path.dirname(fileURLToPath(import.meta.url)), '..', 'package.json'), 'utf8')).version;
    return typeof v === 'string' && /^[0-9A-Za-z.+-]{1,20}$/.test(v) ? v : '0';
  } catch { return '0'; }
})();

// ---- The files ----

const forgeDir = () => { const d = path.join(homeDir(), 'forge'); fs.mkdirSync(d, { recursive: true, mode: 0o700 }); return d; };
export const journalDir = () => { const d = path.join(forgeDir(), 'journal'); fs.mkdirSync(d, { recursive: true, mode: 0o700 }); return d; };
/** The journal file of one start id. The id is a checked UUID, so it is a plain file name. @param {string} sid */
export const journalFile = (sid) => path.join(journalDir(), `${sid}.json`);

/** Add one line to the log of the loop. It holds no token and no text of a run. */
export function log(text) {
  const line = `${new Date().toISOString()} ${redact(text).replace(/[\p{C}\p{Zl}\p{Zp}]/gu, ' ').slice(0, 400)}`;
  try {
    const file = path.join(forgeDir(), 'forge.log');
    try { if (fs.statSync(file).size > MAX_LOG) fs.renameSync(file, `${file}.1`); } catch { /* no log yet */ }
    fs.appendFileSync(file, `${line}\n`, { mode: 0o600 });
  } catch { /* the disk is full: the loop goes on */ }
  return line;
}

/**
 * @typedef {{v:1,startId:string,state:'checking'|'running'|'ended'|'refused',result?:string|null,
 *   runId?:string,taskId?:string,projectId?:string,agent?:string,folder?:string,kind?:string,
 *   jobId?:string,pid?:number,procStart?:string|null,org?:string,takenAt:string,endedAt?:string,stopAskedAt?:string,sentAt?:string|null,stub?:boolean}} Entry
 */

/** Every entry of the journal. A file that does not read is left alone. @returns {Entry[]} */
export function readJournal() {
  const out = [];
  for (const name of fs.readdirSync(journalDir())) {
    const sid = uuid(name.replace(/\.json$/, ''));
    if (!sid || name !== `${sid}.json`) continue;
    const e = readJson(path.join(journalDir(), name), null);
    if (e && e.startId === sid) out.push(e);
  }
  return out.sort((a, b) => String(a.takenAt).localeCompare(String(b.takenAt)));
}

/** Save an entry that exists. The `wx` make is the lock, so a later save may replace the file. @param {Entry} e */
const save = (e) => writeFileAtomic(journalFile(e.startId), JSON.stringify(e));

/**
 * Make the journal file of a start id, only if it does not exist (§4.5, lock 4).
 * Returns false when it exists: another order with this id came first.
 * @param {Entry} e
 */
export function claimStart(e) {
  try {
    fs.writeFileSync(journalFile(e.startId), JSON.stringify(e), { flag: 'wx', mode: 0o600 });
    return true;
  } catch (err) {
    if (/** @type {any} */ (err).code === 'EEXIST') return false;
    throw err;
  }
}

/**
 * Remove each result that Metorite had, when its file is older than 7 days.
 * A live job stays. A result that Metorite has not had stays, whatever the
 * clock says, so a clock that jumps forward loses no result.
 * @param {number} now
 */
export function prune(now) {
  for (const name of fs.readdirSync(journalDir())) {
    const file = path.join(journalDir(), name);
    try {
      const e = readJson(file, null);
      const old = now - fs.statSync(file).mtimeMs > KEEP_MS;
      const sentResult = e && (e.state === 'ended' || e.state === 'refused') && Boolean(e.sentAt);
      const sentStub = sentResult && e.stub === true && !e.jobId && now - fs.statSync(file).mtimeMs > STUB_KEEP_MS;
      if ((old && (sentResult || !e)) || sentStub) fs.unlinkSync(file);
    } catch { /* gone */ }
  }
}

/** The number of files in the journal. */
const journalCount = () => fs.readdirSync(journalDir()).length;

// ---- The Foreman ----

/**
 * @typedef {{label:string,projectId:string,path:string}} Folder
 * @typedef {{agent:string,version:string|null,signed_in:'yes'|'no'|'unknown',proof:string}} AgentRow
 * @typedef {{instance:string,machine:string,folders:Folder[],agents:AgentRow[],
 *   syncer:(token:string)=>{sync:(body:any)=>Promise<any>},token:()=>string,now:()=>number,random:()=>number,
 *   sleep:(ms:number,signal?:AbortSignal,changed?:()=>boolean)=>Promise<void>,say:(t:string)=>void,sys:any,
 *   accounts?:(()=>Promise<any[]|null>|any[]|null)|null,accountsTimeoutMs?:number,
 *   org:string|null,readFolders:(()=>Folder[])|null,readAgents:(()=>AgentRow[])|null,agentsAt:number,
 *   reader:()=>any,mayStart:()=>boolean,signedIn:()=>boolean,mayUpdate:(agent:string)=>boolean,changed:()=>boolean,holds?:()=>boolean,answered:(word:string)=>void,started:{run:string,task:string,job:string}[],untold?:boolean,able?:boolean,
 *   fails:number,revoked:number,saidFull?:boolean,admin?:{admin:boolean,cause:string|null}|null,saidAdmin?:string|null,adminAt?:number,limited?:Set<string>|null,noMarkAt?:number|null,notes:import('./cliorder.mjs').Notes}} Foreman
 */

/**
 * The version of a CLI for the wire. The number comes out of the line first:
 * a cut of the whole line can end inside the number, and a part of a number
 * reads as another version (§20.5). @param {unknown} line
 */
export function wireVersion(line) {
  if (typeof line !== 'string') return '';
  const plain = line.replace(/[\p{C}]/gu, ' ').trim();
  const number = /\d+(?:\.\d+)+(?:-[0-9A-Za-z]+(?:\.[0-9A-Za-z]+)*)?/.exec(plain);
  return (number ? number[0] : plain).slice(0, WIRE.VERSION_MAX).trim();
}

/**
 * A CLI that can sign in to Metorite as this machine goes first: an order that
 * names no CLI gets the first signed-in one (`pick_agent` of the gateway), and
 * only that kind can take the task. @template {{id:string}} T @param {T[]} rows @returns {T[]}
 */
export function mcpFirst(rows) {
  const able = new Set(allAdapters().adapters.filter(takesTasks).map((a) => a.id));
  return [...rows].sort((a, b) => Number(able.has(b.id)) - Number(able.has(a.id)));
}

/** The CLIs of this machine, as the report names them (§7). @returns {AgentRow[]} */
export function agentRows() {
  return mcpFirst(agentsReport().agents.filter((a) => a.found && CLI_KEY.test(a.id))).slice(0, WIRE.AGENTS_MAX).map((a) => {
    const v = wireVersion(a.version);
    return { agent: a.id, version: v || null, signed_in: a.signedIn, proof: a.proof.start };
  });
}

/**
 * Wait, and wake early when a job of the loop ends. Never less than 2 seconds.
 * The clock is monotonic, so a wall clock moved back does not stall the loop.
 * @param {number} ms @param {AbortSignal} [signal] @param {()=>boolean} [changed] @param {()=>number} [mono]
 */
export async function pause(ms, signal, changed, mono = () => performance.now()) {
  const end = mono() + Math.max(MIN_GAP_MS, ms);
  while (!signal?.aborted && mono() < end) {
    await new Promise((r) => { const t = setTimeout(r, Math.max(1, Math.min(MIN_GAP_MS, end - mono()))); signal?.addEventListener('abort', () => { clearTimeout(t); r(undefined); }, { once: true }); });
    if (changed && changed()) return;
  }
}

/** The folders that the wire can name. @param {Folder[]} list */
const goodFolders = (list) => list.filter((x) => LABEL_OK(x.label) && uuid(x.projectId) && typeof x.path === 'string').slice(0, WIRE.FOLDERS_MAX);

/**
 * A Foreman for this machine. `readFolders` is asked before each report, and
 * `readAgents` every 5 minutes. `mayStart` is asked right before each start:
 * false starts nothing. `changed` ends a wait early. `org` marks the journal, so
 * one organization never gets the jobs of another one. `reader` gives a reader for
 * the first token of this machine, because the runner token reads nothing. `mayUpdate`
 * is the consent for an update of one CLI (§20.6), and without it no update runs.
 * `answered` gets the word of each sync before an order of it (§22.5 U23): `good`, or a word of `trialWord`.
 * @param {{machine:string,folders:Folder[],agents?:AgentRow[],instance?:string,syncer?:Foreman['syncer'],token?:()=>string,
 *   now?:()=>number,random?:()=>number,accounts?:Foreman['accounts'],accountsTimeoutMs?:number,sleep?:Foreman['sleep'],say?:(t:string)=>void,sys?:any,
 *   org?:string,readFolders?:()=>Folder[],readAgents?:()=>AgentRow[],reader?:()=>any,mayStart?:()=>boolean,signedIn?:()=>boolean,mayUpdate?:(agent:string)=>boolean,changed?:()=>boolean,answered?:(word:string)=>void}} o
 * @returns {Foreman}
 */
export function newForeman(o) {
  if (typeof o.machine !== 'string' || !new RegExp(`^${WIRE.MACHINE_PATTERN}$`).test(o.machine)) throw new Error('The machine number is not 32 hex characters.');
  const folders = goodFolders(o.folders || []);
  const readAgents = o.readAgents ?? (o.agents ? null : agentRows);
  const instance = o.instance ?? crypto.randomBytes(8).toString('hex');
  if (!new RegExp(`^${WIRE.INSTANCE_PATTERN}$`).test(instance)) throw new Error('The instance is not 16 hex characters.');
  return {
    instance, machine: o.machine, folders, agents: o.agents ?? (readAgents ? readAgents() : []),
    org: o.org ?? null, readFolders: o.readFolders ?? null, readAgents, agentsAt: (o.now ?? Date.now)(),
    reader: o.reader ?? (() => createReader(loadToken())), mayStart: o.mayStart ?? (() => true), signedIn: o.signedIn ?? (() => true), mayUpdate: o.mayUpdate ?? (() => false), changed: o.changed ?? (() => false), answered: o.answered ?? (() => {}), started: [],
    syncer: o.syncer ?? createSyncer, token: o.token ?? (() => loadToken()), now: o.now ?? Date.now, random: o.random ?? Math.random,
    sleep: o.sleep ?? pause, say: o.say ?? ((t) => { log(t); }), sys: o.sys ?? {}, accounts: o.accounts === undefined ? reportedAccounts : o.accounts, accountsTimeoutMs: o.accountsTimeoutMs ?? ACCOUNTS_TIMEOUT_MS, fails: 0, revoked: 0, saidFull: false, notes: newNotes(),
  };
}

/** The result word of a job that ended. @param {string} id */
function resultOf(id) {
  let job;
  try { job = loadJob(id); } catch { return 'lost'; }
  if (!FINAL.has(job.status)) return null;
  if (job.status === 'done') return 'done';
  if (job.status === 'stopped') return 'stopped';
  return limitOf(id) ? 'limit' : 'failed';
}

/**
 * Does the job of a journal entry still live? Its supervisor pid must live.
 * A known start time that differs means the system gave the pid to another
 * process. A start time that could not be read is not known, and never
 * "different": then the heartbeat of the job decides.
 * @param {Foreman} f @param {Entry} e
 */
function lives(f, e) {
  const match = matchProcess(/** @type {number} */ (e.pid), e.procStart, f.sys);
  if (match !== 'unknown') return match === 'same';
  let job;
  try { job = loadJob(/** @type {string} */ (e.jobId)); } catch { return false; }
  return job.status === 'running' || job.status === 'starting' || job.status === 'not answering';
}

/** True only when the supervisor of a job is known to be gone, so nothing else closes its session. @param {Foreman} f @param {Entry} e */
const supervisorGone = (f, e) => matchProcess(/** @type {number} */ (e.pid), e.procStart, f.sys) === 'different' && fs.existsSync(jobDir(/** @type {string} */ (e.jobId)));

/**
 * Read the state of each job of the journal again, and save each change. A session
 * that has no supervisor, or that a stop missed, is marked here. `tidy` closes it.
 * @param {Foreman} f @param {Entry[]} entries @returns {Entry[]}
 */
export function refresh(f, entries) {
  const now = f.now();
  return entries.map((e) => {
    let next = e;
    if (e.state === 'running') {
      let result = e.jobId ? resultOf(e.jobId) : 'lost';
      if (result === null && !lives(f, e)) result = (e.jobId && resultOf(e.jobId)) || 'lost';
      if (e.jobId && (result === 'lost' ? supervisorGone(f, e) : result !== null && e.stopAskedAt)) wantClose(jobDir(e.jobId));
      if (result !== null) next = { ...e, state: 'ended', result, endedAt: new Date(now).toISOString(), sentAt: null };
    } else if (e.state === 'checking' && now - Date.parse(e.takenAt) > CUT_MS) {
      next = { ...e, state: 'ended', result: 'lost', endedAt: new Date(now).toISOString(), sentAt: null };
    }
    if (next !== e) { save(next); f.say(`Job of start ${e.startId} ended: ${next.result}.`); }
    return next;
  });
}

/** The jobs of the report: each live job first, then each result that Metorite has not had. @param {Entry[]} entries */
export function jobsOf(entries) {
  const live = entries.filter((e) => e.state === 'running').map((e) => ({ start_id: e.startId, state: e.stopAskedAt ? 'stopping' : 'running' }));
  const done = entries.filter((e) => (e.state === 'ended' || e.state === 'refused') && !e.sentAt).map((e) => ({ start_id: e.startId, state: e.state, result: e.result }));
  return [...live, ...done].slice(0, WIRE.JOBS_MAX);
}

/** The body of one sync (§4.2). It holds no token, no path and no text of a run. @param {Foreman} f @param {Entry[]} entries @param {any[]|null} [accounts] The `accounts` list (FLEET-8), or null for no key. @param {{updates?:string[],update?:any}} [cli] The CLIs that Metorite may update, and the state of an update order (§20.6). */
export function bodyOf(f, entries, accounts = null, cli = {}) {
  return {
    instance: f.instance, machine: f.machine, foreman_version: FOREMAN_VERSION,
    agents: agentsNow(f),
    folders: f.folders.map((x) => ({ label: x.label, project_id: uuid(x.projectId) })),
    jobs: jobsOf(entries),
    // FORGE-W10: the key is there only when this Foreman knows its account. No key means "no change" to Metorite.
    ...(Array.isArray(accounts) ? { accounts } : {}),
    // CLI-3c: a key is there only when it has a value. An absent `cli_updates` means that Metorite may update nothing.
    ...(cli.updates?.length ? { cli_updates: cli.updates } : {}),
    ...(cli.update ? { cli_update: cli.update } : {}),
  };
}

/** The most that one report waits for its account list. */
export const ACCOUNTS_TIMEOUT_MS = 10000;

/**
 * The account list of one report. A failure or a late answer is no list: the sync goes on without the key.
 * @param {Foreman} f
 */
async function accountsOf(f) {
  if (typeof f.accounts !== 'function') return null;
  /** @type {any} */
  let timer;
  try {
    const a = await Promise.race([
      Promise.resolve().then(() => f.accounts?.()),
      new Promise((resolve) => { timer = setTimeout(resolve, f.accountsTimeoutMs ?? ACCOUNTS_TIMEOUT_MS, null); }),
    ]);
    return Array.isArray(a) ? a : null;
  } catch { return null; } finally { clearTimeout(timer); }
}

const sameKeys = (o, keys) => o && typeof o === 'object' && !Array.isArray(o) && Object.keys(o).length === keys.length && keys.every((k) => Object.hasOwn(o, k));

/** An answer that holds as long as this process lives. Each other cause means that the check could not run. */
const SURE = new Set([null, 'root', 'elevated']);

/**
 * Does this Foreman run as an administrator? A sure answer stays, because the rights
 * of a process do not change. A check that could not run is done again after
 * AGENTS_EVERY_MS, so no sync starts PowerShell each time. The log names each new cause once. It fails closed.
 * @param {Foreman} f
 */
function adminOf(f) {
  if (!f.admin) {
    f.admin = adminCheck(f.sys);
    f.adminAt = f.now();
    const told = f.saidAdmin === f.admin.cause;
    f.saidAdmin = f.admin.cause;
    if (f.admin.admin && !told) f.say(`No job starts here: Foreman runs as an administrator, or it cannot check that. Cause: ${f.admin.cause}.`);
  }
  return f.admin.admin;
}

/** No room for one more job: the limit of the person, or too little free memory. */
const fullMachine = () => runningCount() >= settings().maxRunning || freeMb() < floorMb();

/** The facts of `blockedOf` at this moment. With job folders that do not read, no job can start, so the machine is full.
 * The limits are read once for a report and its orders, and `fresh` reads them again. The room is read each time, because each start takes some. @param {Foreman} f @param {boolean} [fresh] */
function factsNow(f, fresh = false) {
  if (fresh || !f.limited) f.limited = guard(() => fullAccounts(f.now()), new Set());
  return { full: guard(fullMachine, true), limited: f.limited };
}

/**
 * Why this machine holds an order of a CLI: `account`, `room` or null. The check of an
 * order asks this function, and `blockedOf` takes the same words for the report.
 *
 * `sign_in` is not here. An unclear sign-in is no proof that a job fails, and a slow
 * status command gives one too. While FORGE_READY_ORGS is off, the server does not read
 * `blocked`, so it sends the order again and again, and a hold here has no end. So the
 * job starts, as before. With the flag on, the server holds the order.
 * @param {AgentRow} row @param {{full:boolean,limited:Set<string>}} facts @returns {'account'|'room'|null}
 */
export function heldBy(row, facts) {
  if (facts.limited.has(row.agent)) return 'account';
  return facts.full ? 'room' : null;
}

/**
 * Why a CLI cannot start one more job now, for the report: a word of BLOCKED, or null (§21.3).
 *
 * More than one can hold, and the wire has one word. The order is that of §21.1: the
 * first step that a person must do comes first. A person must sign in, and nothing else
 * ends `sign_in`. `account` ends at the reset, or on another machine. `room` ends by
 * itself, when a job here ends. A CLI that is signed out needs no word, because
 * `signed_in` says it.
 * @param {AgentRow} row @param {import('./adapters.mjs').Adapter|null|undefined} adapter
 * @param {{full:boolean,limited:Set<string>}} facts @returns {'sign_in'|'account'|'room'|null}
 */
export function blockedOf(row, adapter, facts) {
  if (row.signed_in === 'no') return null;
  if (row.signed_in === 'unknown' && adapter?.status) return 'sign_in';
  return heldBy(row, facts);
}

/**
 * The mark "needs an update" of a CLI (§20.8), or null. Only an adapter that knows the texts of its CLI has one.
 * @param {Foreman} f @param {AgentRow} row @param {import('./adapters.mjs').Adapter|undefined} adapter
 */
function markOf(f, row, adapter) {
  if (!adapter?.tooOld || (f.noMarkAt != null && Math.abs(f.now() - f.noMarkAt) < NO_MARK_MS)) return null;
  return guard(() => needsUpdate(row.agent, row.version, listJobs({ all: true }), f.now()), null);
}

/** The rows of `agents` in this report. `takes_tasks`, `blocked` and `needs_update` are of this sync, and the rest is of the last read. @param {Foreman} f */
function agentsNow(f) {
  const { adapters } = allAdapters();
  const facts = factsNow(f, true);
  const admin = adminOf(f); // then each order gets a refusal, so no CLI takes a task
  return f.agents.slice(0, WIRE.AGENTS_MAX).map((row) => {
    const adapter = adapters.find((a) => a.id === row.agent);
    const blocked = blockedOf(row, adapter, facts);
    const needs = markOf(f, row, adapter);
    return { ...row, takes_tasks: !admin && takesTasks(adapter), ...(blocked ? { blocked } : {}), ...(needs ? { needs_update: needs } : {}) };
  });
}

/**
 * The own checks of the Foreman before a start (§5). Returns `why`, a word of
 * JOB_REFUSALS, or the folder when the start may go on. `account` and `room` can
 * pass later, so each one holds the order and never refuses it.
 * @param {Foreman} f @param {any} order @returns {{why:string}|{folder:string,real:string}}
 */
export function checkStart(f, order) {
  if (!sameKeys(order, START_KEYS)) return { why: 'bad_order' };
  if (!uuid(order.run_id) || !uuid(order.task_id) || !uuid(order.project_id) || !KINDS.has(order.kind)) return { why: 'bad_order' };
  if (typeof order.agent !== 'string' || !CLI_KEY.test(order.agent) || !LABEL_OK(order.folder)) return { why: 'bad_order' };
  if (adminOf(f)) return { why: 'not_your_machine' };
  const folder = f.folders.find((x) => x.label === order.folder && uuid(x.projectId) === uuid(order.project_id));
  if (!folder) return { why: 'no_folder' };
  let real;
  try { real = jobFolder(folder.path); } catch { return { why: 'no_folder' }; }
  const row = f.agents.find((a) => a.agent === order.agent);
  let adapter = null;
  try { adapter = getAdapter(order.agent); } catch { /* not known */ }
  if (!row || !adapter || !takesTasks(adapter) || !adapter.programs.some((p) => findProgram(p))) return { why: 'agent_missing' };
  if (row.signed_in === 'no') return { why: 'signed_out' };
  const held = heldBy(row, factsNow(f));
  if (held) return { why: held };
  // A folder that is no git project has no copies, so it holds one job at a time, as in `foreman watch`.
  if (!isProject(real) && busy(listJobs(), real)) return { why: 'room' };
  return { folder: folder.label, real };
}

const NO_ROOM = 'this machine has no room for it now, or its folder has a job';
/** Why an order waits, for each word of `heldBy`. @type {Record<string,string>} */
const HOLDS = { room: NO_ROOM, account: 'the account of its agent is at its limit on this machine' };
const UPDATING = 'Claude Code is being updated on this machine';
/** A start of Claude Code waits while its update runs (§20.7 C6). The process of an order takes the lock only after a moment, so its file counts too. @param {Foreman} f @param {any} order */
const updating = (f, order) => order.agent === 'claude' && (updateRuns() || orderRuns(f.sys));
/** An entry with a last state, which a report can say. @param {any} e */
const isFinal = (e) => Boolean(e) && (e.state === 'ended' || e.state === 'refused');

/** May a job start at this moment? No when watching is off, when the sign-in changed, and when another loop holds the lock. No also when it was no at the report: the report then named no folder, and a start would get a final `no_folder`. @param {Foreman} f */
const open = (f) => f.able !== false && f.mayStart() && (f.holds ? f.holds() : true);

/** The name of the session of a task. A slow or a failed read gives the plain name. @param {Foreman} f @param {string} taskId @returns {Promise<string>} */
async function sessionTitle(f, taskId) {
  const plainName = `task ${taskId.slice(0, 8)}`;
  /** @type {any} */
  let timer;
  try {
    return await Promise.race([titleOf(f.reader(), taskId), new Promise((r) => { timer = setTimeout(r, TITLE_TIMEOUT_MS, plainName); })]);
  } catch { return plainName; } finally { clearTimeout(timer); }
}

/**
 * One start order. Returns what happened: `known` (the journal had it), `refused`, `failed`, `started`,
 * or `held`: nothing may start now, and no file says that this Foreman took the order. So Metorite puts
 * it back in the line when its lease ends, and it can start later. A machine with no room holds an order
 * and never refuses it, and so does a CLI at the limit of its account (§5, §21.3: a check that can pass later leaves the order `waiting`). A refusal is final,
 * and the next press joins the open run and writes no order.
 * @param {Foreman} f @param {any} order
 */
export async function handleStart(f, order) {
  const sid = uuid(order && order.start_id);
  if (!sid || typeof order.start_id !== 'string' || order.start_id !== sid) { f.say('A start order with no valid id started nothing.'); return 'dropped'; }
  if (!open(f)) { f.say(`Start ${sid} did not start: nothing may start here now.`); return 'held'; }
  if (full(f)) return 'dropped';
  // No journal file, so Metorite offers the start again. A start that has a file goes on below.
  if (updating(f, order) && !fs.existsSync(journalFile(sid))) { f.say(`Start ${sid} waits: ${UPDATING}.`); return 'held'; }
  const at = new Date(f.now()).toISOString();
  /** @type {Entry} */
  const entry = { v: 1, startId: sid, state: 'checking', ...(f.org ? { org: f.org } : {}), takenAt: at, sentAt: null };
  if (!claimStart(entry)) {
    // Metorite offers it again, so it never got the result: it takes a refusal only from the instance that
    // took the order. This instance took it now, so it says the result again.
    const e = readJson(journalFile(sid), null);
    if (isFinal(e)) save({ ...e, sentAt: null });
    return 'known';
  }
  // From here, this Foreman alone acts on this order.
  const check = checkStart(f, order);
  /** Give the order back: this Foreman alone made the file, and no process started. @param {string} why */
  const hold = (why) => { fs.unlinkSync(journalFile(sid)); f.say(`Start ${sid} waits: ${why}.`); return 'held'; };
  if ('why' in check) {
    if (HOLDS[check.why]) return hold(HOLDS[check.why]);
    save({ ...entry, state: 'refused', result: check.why, endedAt: at });
    f.say(`Start ${sid} refused: ${check.why}.`);
    return 'refused';
  }
  const facts = { runId: uuid(order.run_id), taskId: uuid(order.task_id), projectId: uuid(order.project_id), agent: order.agent, folder: check.folder, kind: order.kind };
  let job;
  try {
    const place = await placeFor({ folder: check.real, say: f.say }, { taskId: /** @type {string} */ (facts.taskId) });
    // FORGE-7c: with `remoteControl` on, the job starts so that a person can open its session, as the read starts one.
    const title = settings().remoteControl && getAdapter(order.agent).bg ? await sessionTitle(f, /** @type {string} */ (facts.taskId)) : null;
    // A copy of a big project can take minutes, and a person can turn watching off in them.
    if (!open(f)) return hold('nothing may start here now');
    const row = f.agents.find((a) => a.agent === order.agent);
    const held = row ? heldBy(row, factsNow(f, true)) : null; // the copy took time, so each fact is read again
    if (held) return hold(HOLDS[held]);
    // A live job is in this copy, or a person works on in the session of an earlier job of this task.
    if (worksIn(listJobs(), place.folder) || listJobs({ all: true }).some((j) => j.task === facts.taskId && sessionWorks(j))) return hold(NO_ROOM);
    // One copy has one writer. A session that did not close can still write, whatever its job says.
    if (!closeSessionsOf(/** @type {string} */ (facts.taskId))) return hold('an earlier session of its task did not close');
    if (updating(f, order)) return hold(UPDATING); // it began while the copy was made
    const prompt = promptFor({ id: /** @type {string} */ (facts.runId), taskId: /** @type {string} */ (facts.taskId), kind: order.kind === 'answer' ? 'answered' : 'queued', startOrder: sid }, place);
    job = startJob({ agent: order.agent, folder: place.folder, job: prompt, name: `forge-${sid.slice(0, 8)}`, task: facts.taskId ?? undefined, mcp: mcpConfig(), politeMs: politeStopMs(), ...(title ? { background: true, title } : {}) });
    if (title) rememberRun(job.id, { run: /** @type {string} */ (facts.runId), task: /** @type {string} */ (facts.taskId), title, org: f.org, order: sid });
  } catch (e) {
    if (/** @type {any} */ (e)?.code === 'updating') return hold('a new Foreman is being put in its place'); // §22.5 U19: no process started
    save({ ...entry, ...facts, state: 'ended', result: 'failed', endedAt: new Date(f.now()).toISOString() });
    f.say(`Start ${sid} did not start. ${String(e && /** @type {any} */ (e).message).split('\n')[0]}`);
    return 'failed';
  }
  save({ ...entry, ...facts, state: 'running', jobId: job.id, pid: job.supervisorPid, procStart: procStart(job.supervisorPid, f.sys) });
  f.started.push({ run: /** @type {string} */ (facts.runId), task: /** @type {string} */ (facts.taskId), job: job.id });
  f.say(`Start ${sid} runs as job ${job.id}.`);
  return 'started';
}

/**
 * True when the journal holds JOURNAL_MAX files. The loop says it once in a
 * sync, and the order gets no file. @param {Foreman} f
 */
function full(f) {
  if (journalCount() < JOURNAL_MAX) return false;
  if (!f.saidFull) { f.saidFull = true; f.say(`The journal holds ${JOURNAL_MAX} files, which is the limit. New orders start nothing.`); }
  return true;
}

/** Close the open session of a job that has no turn at work. A failure is tried again by `tidy`. @param {string|undefined} id */
function closeSession(id) {
  try {
    const job = id ? loadJob(id) : null;
    if (job && !holdsSlot(job.status)) stopSessionOf(job);
  } catch { /* the job folder is gone, and its session with it */ }
}

/** Ask one job of the journal to stop. @param {Entry} e @param {Foreman} f */
function askStop(f, e) {
  try { if (e.jobId && !requestStop(e.jobId)) closeSession(e.jobId); } catch { /* the job folder is gone: the next refresh reads it */ }
  save({ ...e, stopAskedAt: e.stopAskedAt ?? new Date(f.now()).toISOString() });
}

/**
 * One stop order. A Foreman answers each stop with `ended`, also for a job that
 * it does not know (FORGE-4a). A job that ended can hold an open session, and the
 * stop closes it. An unknown id gets a journal file, so it never starts.
 * @param {Foreman} f @param {any} order
 */
export function handleStop(f, order) {
  const sid = sameKeys(order, STOP_KEYS) ? uuid(order.start_id) : null;
  if (!sid || order.start_id !== sid) { f.say('A stop order that Foreman cannot read stopped nothing.'); return 'dropped'; }
  const at = new Date(f.now()).toISOString();
  if (!fs.existsSync(journalFile(sid)) && full(f)) return 'dropped';
  if (claimStart({ v: 1, startId: sid, state: 'ended', result: 'stopped', stub: true, ...(f.org ? { org: f.org } : {}), takenAt: at, endedAt: at, sentAt: null })) return 'unknown';
  const e = readJson(journalFile(sid), null);
  if (!e || e.startId !== sid) return 'dropped';
  if (e.org && f.org && e.org !== f.org) { f.say(`A stop for start ${sid} stopped nothing: the job is of another organization.`); return 'dropped'; }
  if (e.state === 'running') { askStop(f, e); return 'stopping'; }
  if (e.state === 'ended' || e.state === 'refused') { save({ ...e, sentAt: null }); closeSession(e.jobId); return 'ended'; }
  return 'dropped';
}

/**
 * One update order (§20.6). It needs the same sign-in and the lock of the loop, and not that
 * watching is on. Each refusal gets a file with its word, so the next report says it.
 * @param {Foreman} f @param {any} order @returns {'dropped'|'known'|'refused'|'started'}
 */
export function handleUpdate(f, order) {
  const id = uuid(order && order.order_id);
  if (!id || order.order_id !== id) { f.say('An update order with no valid id ran nothing.'); return 'dropped'; }
  if (!f.signedIn() || !(f.holds ? f.holds() : true)) { f.say(`Update order ${id} ran nothing: this loop ends.`); return 'dropped'; }
  const agent = sameKeys(order, UPDATE_ORDER_KEYS) ? UPDATE_CLI_KEYS.find((k) => k === order.agent) : undefined;
  const at = new Date(f.now()).toISOString();
  const why = !agent ? 'bad_order' : !f.mayUpdate(agent) ? 'not_allowed' : (f.admin ?? adminCheck(f.sys)).admin ? 'admin' : null;
  const claim = claimOrder({ v: 1, id, agent: agent ?? null, ...(f.org ? { org: f.org } : {}), takenAt: at, sentAt: null, ...(why ? { state: 'refused', result: why, endedAt: at } : { state: 'running' }) });
  if (claim === 'known') { sayAgain(id, f.org); return 'known'; }
  if (claim === 'full') { f.say('The folder of the update orders is full. New update orders run nothing.'); return 'dropped'; }
  if (why) { f.say(`Update order ${id} refused: ${why}.`); return 'refused'; }
  startOrder(id, /** @type {string} */ (agent), f.sys);
  f.say(`Update order ${id} runs.`);
  return 'started';
}

/**
 * An error in one word, for the proof of a new version (§22.5 U23). The code that throws says `trial` when the cause is
 * outside the version: `changed` for the sign-in, `token` for one that did not open, `held` for another loop.
 * @param {any} e
 */
export const trialWord = (e) => (e instanceof MetoriteError ? (e.kind === 'notyet' ? 'down' : e.kind) : e?.trial ?? 'local');
/** An error whose cause is outside this program. @param {any} e @param {'changed'|'token'|'held'} trial */
export const outside = (e, trial) => Object.assign(e, { trial });

/** The wait after a failure, in milliseconds. @param {Foreman} f @param {any} e */
export function backoffMs(f, e) {
  const limit = Math.min(MAX_WAIT_S, MIN_WAIT_S * 2 ** Math.min(Math.max(0, f.fails - 1), 10));
  let s = MIN_WAIT_S + f.random() * (limit - MIN_WAIT_S);
  if (e instanceof MetoriteError && e.retryAfterS) s = Math.max(s, e.retryAfterS);
  if (e instanceof MetoriteError && e.kind === 'revoked') s = Math.max(s, WIRE.WAIT_S); // the two answers are a minute apart
  return Math.round(Math.min(900, s) * 1000);
}

/** A fault in the files of the update orders stops no sync, no stop and no start. @template T @param {() => T} fn @param {T} other @returns {T} */
const guard = (fn, other) => { try { return fn(); } catch { return other; } };

/**
 * Send one report. A server of before CLI-4a refuses the whole report for `needs_update`, and then no start and no
 * stop arrives. So the same report goes again with no such key, and the key stays away for NO_MARK_MS (§20.8).
 * @param {Foreman} f @param {any} body
 */
async function send(f, body) {
  try {
    return await f.syncer(f.token()).sync(body);
  } catch (e) {
    const marked = body.agents.filter((a) => 'needs_update' in a);
    if (!marked.length || !(e instanceof MetoriteError) || e.kind !== 'bad_body') throw e;
    for (const a of marked) delete a.needs_update;
    f.noMarkAt = f.now();
    try {
      const answer = await f.syncer(f.token()).sync(body);
      f.say('Metorite does not take "needs an update" yet. Foreman sent the report with no such mark.');
      return answer;
    } catch (again) {
      // The mark was not the cause, so the next report may hold it.
      if (again instanceof MetoriteError && again.kind === 'bad_body') f.noMarkAt = null;
      throw again;
    }
  }
}

/**
 * One sync: read the journal, send the report, act on the orders. Returns the
 * wait until the next one, in milliseconds.
 * @param {Foreman} f
 * `acted` counts the start orders that started a job or failed to start one.
 * A refused or a dropped order does not count, so the wait stays normal.
 * `latest` is the word of the server on a new Foreman (§22.5 U9). Nothing here reads it, so a bad one costs no order.
 * @returns {Promise<{waitMs:number,error?:string,acted:number,stopped:number,latest?:unknown}>}
 */
export async function cycle(f) {
  f.saidFull = false;
  if (f.admin && !SURE.has(f.admin.cause) && Math.abs(f.now() - (f.adminAt ?? 0)) >= AGENTS_EVERY_MS) f.admin = null;
  f.started = [];
  f.untold = false;
  prune(f.now());
  f.able = f.mayStart(); // before the folders are read
  if (f.readFolders) f.folders = goodFolders(f.readFolders());
  // After an update, the CLIs are read again now, so its result and the new version go in one report.
  const updated = guard(() => refreshOrders(f), false);
  guard(() => pruneOrders(f.now()), undefined); // after the read, so an old word is not lost
  if (f.readAgents && (updated || Math.abs(f.now() - f.agentsAt) >= AGENTS_EVERY_MS)) {
    f.agentsAt = f.now();
    try { f.agents = f.readAgents(); } catch { /* the last list stays */ }
  }
  // The jobs load before the first sync. A job of another organization is not in this report.
  const entries = refresh(f, readJournal()).filter((e) => !e.org || !f.org || e.org === f.org);
  const body = bodyOf(f, entries, await accountsOf(f), { updates: updatable(f.mayUpdate), update: guard(() => updateReport(f.org), null) });
  let answer;
  try {
    answer = await send(f, body);
  } catch (e) {
    f.answered(trialWord(e));
    f.fails += 1;
    if (e instanceof MetoriteError && e.kind === 'revoked') {
      f.revoked += 1;
      if (f.revoked >= REVOKED_IN_A_ROW) {
        const live = entries.filter((x) => x.state === 'running');
        for (const x of live) askStop(f, x);
        closeOrders(f.org); // the sessions that stay open after their turn
        f.say(`Metorite said two times that the token is revoked. Foreman stopped ${live.length} jobs.`);
        return { waitMs: backoffMs(f, e), error: 'revoked', acted: 0, stopped: live.length };
      }
    } else f.revoked = 0;
    f.say(e instanceof MetoriteError ? e.message : `Foreman could not sync. ${String(e && /** @type {any} */ (e).message).split('\n')[0]}`);
    return { waitMs: backoffMs(f, e), error: e instanceof MetoriteError ? e.kind : 'local', acted: 0, stopped: 0 };
  }
  f.answered('good'); // before an order of this answer
  f.fails = 0;
  f.revoked = 0;
  // Metorite has each result of this report now.
  const sentAt = new Date(f.now()).toISOString();
  for (const j of body.jobs) {
    if (j.state !== 'ended' && j.state !== 'refused') continue;
    const e = readJson(journalFile(j.start_id), null);
    if (e && e.state === j.state && !e.sentAt) save({ ...e, sentAt });
  }
  if (body.cli_update) guard(() => reportHad(body.cli_update, sentAt), undefined);
  const list = (v) => (Array.isArray(v) ? v.slice(0, WIRE.ORDERS_MAX) : []);
  let stopped = 0;
  let acted = 0;
  // A job that works gets its stop first, because the close of an idle session can take 20 seconds.
  const works = (o) => { const sid = uuid(o && o.start_id); return Boolean(sid) && readJson(journalFile(/** @type {string} */ (sid)), null)?.state === 'running'; };
  for (const o of list(answer.stop).sort((a, b) => Number(works(b)) - Number(works(a)))) if (handleStop(f, o) === 'stopping') stopped += 1;
  // An answer holds one update at most. It goes before the starts, so a start of that CLI waits.
  let updates = 0;
  for (const o of list(answer.update).slice(0, 1)) {
    try { if (['started', 'refused'].includes(handleUpdate(f, o))) updates += 1; } catch { f.say('Foreman could not use the file of an update order.'); } // the starts still go on
  }
  for (const o of list(answer.start)) if (['started', 'failed'].includes(await handleStart(f, o))) acted += 1;
  f.untold = list(answer.start).some((o) => {
    const sid = uuid(o && o.start_id);
    const e = sid ? readJson(journalFile(sid), null) : null;
    return isFinal(e) && !e.sentAt;
  });
  const waitS = Number.isInteger(answer.wait_s) ? Math.min(MAX_WAIT_S, Math.max(MIN_WAIT_S, answer.wait_s)) : WIRE.WAIT_S;
  return { waitMs: acted || stopped || updates ? MIN_GAP_MS : waitS * 1000, acted, stopped, ...(answer.latest === undefined ? {} : { latest: answer.latest }) };
}

/** True when a live job of the journal has ended, so the next sync may come early. */
function jobsChanged() {
  try {
    return readJournal().some((e) => e.state === 'running' && e.jobId && resultOf(e.jobId) !== null);
  } catch { return false; }
}

// ---- One loop on one machine (metorite_forge.md §14.2 FORGE-7: the lock file) ----

const lockFile = () => path.join(forgeDir(), 'loop.lock');

/**
 * Make `file` with the whole text at once, only if it does not exist. The text
 * goes to a temp file first, and a hard link puts it in place. So no reader
 * ever sees an empty lock. Returns false when the file exists.
 * @param {string} file @param {string} text
 */
function makeWhole(file, text, link = fs.linkSync) {
  const tmp = `${file}.${process.pid}.${crypto.randomBytes(4).toString('hex')}.tmp`;
  try {
    fs.writeFileSync(tmp, text, { flag: 'wx', mode: 0o600 });
    link(tmp, file);
    return true;
  } catch (e) {
    if (/** @type {any} */ (e).code === 'EEXIST') return false;
    throw new Error(NO_LINK);
  } finally { try { fs.unlinkSync(tmp); } catch { /* gone */ } }
}

/** The sentence of a home folder that cannot hold a hard link, such as FAT or a network share (EPERM, ENOTSUP, EXDEV). */
const NO_LINK = 'The home folder of Foreman cannot hold its lock file, for example on FAT or a network share. Set FOREMAN_HOME to a folder on a local disk.';
/** The sentence of a second loop. */
export const LOCK_HELD = 'Another Foreman runs this loop on this machine. This one ends.';
/** The sentence of a loop whose lock another Foreman took. */
export const LOCK_LOST = 'Another Foreman took the lock of this loop. This loop stops.';

/**
 * Take the lock of the loop, or throw one sentence when another Foreman holds
 * it. The lock holds the pid and the start time of its process.
 *
 * A lock is stale when its process is gone, or when its known start time
 * differs. A lock with no start time, or one that does not read (also an
 * empty one), is not known: it is stale only after LOCK_STALE_MS with no touch.
 *
 * A takeover first makes `loop.lock.take` with wx, so only one taker at a time
 * goes on. That taker reads the lock again. It removes the lock only when the
 * text is still the text that it judged stale, and then it makes its own.
 * Any other taker refuses. So one Foreman holds the lock at most.
 * A holder with no start time that hangs over LOCK_STALE_MS can wake after
 * a takeover. Its next touch reads another text, and its loop stops.
 * @param {Foreman} f @returns {{touch:()=>boolean,release:()=>void}}
 */
export function takeLoopLock(f) {
  try {
    return takeLock(f);
  } catch (e) {
    const text = String(/** @type {any} */ (e).message);
    if (text === NO_LINK) f.say(NO_LINK);
    throw e;
  }
}

/** Is this text of a lock stale? The rules are those of `takeLoopLock`. @param {string} text @param {number} age @param {import('./tree.mjs').Sys} [o] */
function staleLock(text, age, o) {
  let holder = null;
  try { holder = JSON.parse(text); } catch { /* not known */ }
  const match = holder && Number.isInteger(holder.pid) ? matchProcess(holder.pid, holder.start, o) : 'unknown';
  return match === 'different' || (match === 'unknown' && Math.abs(age) >= LOCK_STALE_MS);
}

/** True while a Foreman runs the loop on this machine. It takes nothing. */
export function loopRuns() {
  try { return !staleLock(fs.readFileSync(lockFile(), 'utf8'), Date.now() - fs.statSync(lockFile()).mtimeMs); } catch { return false; }
}

/** @param {Foreman} f @returns {{touch:()=>boolean,release:()=>void}} */
function takeLock(f) {
  const link = f.sys && f.sys.link ? f.sys.link : fs.linkSync;
  const mine = JSON.stringify({ pid: process.pid, start: procStart(process.pid, f.sys), instance: f.instance });
  const take = `${lockFile()}.take`;
  const held = () => ({
    // True while the lock is still this loop's lock. The text is read first.
    touch: () => {
      try {
        if (fs.readFileSync(lockFile(), 'utf8') !== mine) return false;
        const t = new Date();
        fs.utimesSync(lockFile(), t, t);
        return true;
      } catch { return false; }
    },
    release: () => { try { if (fs.readFileSync(lockFile(), 'utf8') === mine) fs.unlinkSync(lockFile()); } catch { /* gone */ } },
  });
  if (makeWhole(lockFile(), mine, link)) return held();
  let text;
  let age;
  try { text = fs.readFileSync(lockFile(), 'utf8'); age = Date.now() - fs.statSync(lockFile()).mtimeMs; } catch { text = null; }
  if (text !== null) {
    const stale = staleLock(text, /** @type {number} */ (age), f.sys);
    if (stale && makeWhole(take, mine, link)) {
      try {
        let now = null;
        try { now = fs.readFileSync(lockFile(), 'utf8'); } catch { /* gone */ }
        if (now === text) {
          fs.unlinkSync(lockFile());
          if (makeWhole(lockFile(), mine, link)) return held();
        }
      } finally { try { fs.unlinkSync(take); } catch { /* gone */ } }
    } else if (stale) {
      // A taker that died left its take file. Remove an old one, and refuse this time.
      try { if (Date.now() - fs.statSync(take).mtimeMs > 60000) fs.unlinkSync(take); } catch { /* gone */ }
    }
  }
  throw outside(new Error(LOCK_HELD), 'held');
}

/**
 * The loop. It ends only when `signal` aborts. Each wait is at least 2 seconds.
 * A second loop on the same machine ends at once (the lock).
 * `once` does one sync and ends, with one or two more when an order got a refusal. `onCycle` gets the result of each sync.
 * `before` runs between two syncs, and true ends the loop (§22.5 U19 and U21).
 * @param {Foreman} f @param {{signal?:AbortSignal,once?:boolean,before?:()=>Promise<boolean>,onCycle?:(r:{waitMs:number,error?:string,latest?:unknown})=>void}} [o]
 */
export async function runForeman(f, o = {}) {
  const lock = takeLoopLock(f);
  try {
    return await loop(f, o, lock);
  } finally { lock.release(); }
}

/**
 * Returns `aborted`, `once`, `ended` when `before` says so, or `lock_lost` when another Foreman took the lock.
 * @param {Foreman} f @param {{signal?:AbortSignal,once?:boolean,before?:()=>Promise<boolean>,onCycle?:(r:{waitMs:number,error?:string,latest?:unknown})=>void}} o @param {{touch:()=>boolean}} lock
 * @returns {Promise<'aborted'|'once'|'ended'|'lock_lost'>}
 */
async function loop(f, o, lock) {
  let ours = true;
  let rounds = 0;
  f.holds = () => { ours = ours && lock.touch(); return ours; };
  while (!o.signal?.aborted) {
    if (!ours || !lock.touch()) { f.say(LOCK_LOST); return 'lock_lost'; }
    if (await o.before?.()) return 'ended';
    /** @type {{waitMs:number,error?:string,latest?:unknown}} */
    let r;
    try {
      r = await cycle(f);
    } catch (e) {
      f.answered(trialWord(e));
      f.fails += 1;
      f.say(`Foreman could not use a file of its home folder. ${String(e && /** @type {any} */ (e).code || '')}`);
      r = { waitMs: backoffMs(f, e), error: 'local' };
    }
    o.onCycle?.(r);
    // One more sync tells the result of an order that did not start. Only this instance can: Metorite takes it from no other.
    if (o.once && !(f.untold && rounds++ < ONCE_MORE)) return 'once';
    if (o.once) { await f.sleep(MIN_GAP_MS, o.signal); continue; }
    // The wait touches the lock at each step, so a long wait never makes it stale.
    await f.sleep(Math.max(MIN_GAP_MS, r.waitMs), o.signal, () => { ours = lock.touch(); return !ours || f.changed() || jobsChanged() || ordersChanged(f); });
  }
  return 'aborted';
}
