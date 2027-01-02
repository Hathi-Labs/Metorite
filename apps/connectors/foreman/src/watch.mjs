// @ts-check
/**
 * `foreman watch`: a press of "Ask an agent" in Metorite starts an agent here.
 *
 * The watcher asks Metorite every 20 seconds which agent runs wait, and starts
 * one job for each run that names THIS machine. It only reads Metorite. The job
 * that it starts does the work and the writing.
 *
 * With a saved runner token, the sync of forge.mjs takes the place of that read
 * (FORGE-7b, sync.mjs): the start and stop orders of Metorite come down in it.
 *
 * The rules come from the answer watcher of the home box
 * (scripts/home_server/answer_watcher.py): the vet of the person, one attempt
 * file for one wake, a prompt that holds ids only, and the memory floor. Where
 * the two differ, this one starts less: it starts nothing for a run that names
 * no machine, and nothing for a queued run whose press it cannot read.
 */
import crypto from 'node:crypto';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { getAdapter } from './adapters.mjs';
import { connectionInfo, hasRunner, loadToken, mcpConfig, NOT_CONNECTED, redact, savedOrganization, seatStamp } from './connection.mjs';
import { NEEDS_ORDERS, plain, shown, whoIs } from './connect.mjs';
import { FINAL, listJobs, loadJob, readJob, runningCount, startJob, stopJob, stopSessionOf } from './jobs.mjs';
import { createReader, MetoriteError, refusedKind } from './metorite.mjs';
import { findProgram } from './resolve.mjs';
import { MODE_ERROR } from './safety.mjs';
import { leaveProgram } from './selfupdate/lock.mjs';
import { allowedFolders, bindings, commandsAllowed, homeDir, jobFolder, ownProject, readJson, settings, testOn, updateRuns, writeFileAtomic, writeJson, testNumber } from './store.mjs';
import { dailyReport, watchDaily } from './dailyupdate.mjs';
import { sessionName } from './bg.mjs';
import { closeIdle, closeSessionsOf, rememberRun, reportReach, sessionWorks, stuckSessions } from './reach.mjs';
import { busy, copiesHere, copyFor, isProject, worksIn } from './worktree.mjs';

/** A run is left alone this long after its last activity, so a live session acts first. A new press has no wait. */
const QUIET_MS = 120 * 1000;
/** A wake that no session took up is tried again after this long, at most MAX_TRIES times: a press, and an answer. */
const RETRY_MS = { queued: 600 * 1000, answered: 1200 * 1000 };
const MAX_TRIES = 3;
const KEEP_MS = 7 * 24 * 3600 * 1000;
/** An attempt with no job after this long belongs to a watcher that ended in the middle of a start. */
const CRASHED_MS = 120 * 1000;
/** The least free memory (MiB), and never more than a quarter of the machine. A Mac reports no free memory, so it has no floor. */
const MIN_FREE_MB = 5000;
const MAX_PAGES = 5; // of the list of runs
const VET_PAGES = 10; // of the activities of one run
const MAX_LOG = 256 * 1024;
const MAX_WAIT_MS = 300 * 1000;

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const tickMs = () => testNumber('FOREMAN_TICK_MS') ?? 20000;
const lostSeenMs = () => testNumber('FOREMAN_LOST_SEEN_MS') ?? 60000;
export const freeMb = () => testNumber('FOREMAN_TEST_FREE_MB') ?? os.freemem() / 1048576;
export const floorMb = (platform = process.platform) => (platform === 'darwin' ? 0 : Math.min(MIN_FREE_MB, os.totalmem() / 1048576 / 4));

// ---- What the watcher starts: pure rules ----

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;
/** A plain UUID in lower case, or null. It names a file and goes into a prompt. @param {any} v */
export const uuid = (v) => (typeof v === 'string' && UUID.test(v.toLowerCase()) ? v.toLowerCase() : null);

/** An address that Metorite sent as plain text. Any other shape is nobody. @param {any} v */
const address = (v) => (typeof v === 'string' && v.trim() ? v.trim().toLowerCase() : null);

/**
 * True when a run names this machine. The run carries the name of its connection
 * from the server's own record, and `whoami` gave the name of ours. The two are
 * compared as exact text (the rule of FORGE-W1). A host name never counts.
 * @param {any} run @param {string|null} machine
 */
export function namesThisMachine(run, machine) {
  const named = plain(run.box);
  return named !== null && named.trim() !== '' && machine !== null && named === machine;
}

/** @typedef {{id:string,taskId:string,kind:'queued'|'answered',wake:string}} Wake */

/**
 * The runs that may start an agent here, before the vet.
 * @param {any[]} runs @param {{email:string,machine:string|null}} me @param {number} now
 * @returns {Wake[]}
 */
export function wanted(runs, me, now) {
  const out = [];
  for (const run of Array.isArray(runs) ? runs : []) {
    if (!run || typeof run !== 'object') continue;
    const id = uuid(run.id);
    const taskId = uuid(run.task_id);
    if (!id || !taskId) continue;
    if ([run.status, run.state, run.needs_agent].includes('stopping')) continue;
    // Metorite also calls a run stranded when a person answered and nobody read it. That one still needs an agent.
    const unread = Boolean(run.stranded) && run.stranded.reason === 'answer_unread';
    if (run.stranded && !unread) continue;
    if (address(run.member) !== me.email || !namesThisMachine(run, me.machine)) continue;
    // `created` is the server's word for: a person pressed the button, and no agent wrote yet.
    const queued = run.status === 'created' && run.needs_agent === 'queued';
    const answered = run.status !== 'created' && (run.needs_agent === 'answered' || (run.needs_agent === 'stranded' && unread));
    if (!queued && !answered) continue;
    const stamp = String(run.last_activity_at || '');
    if (answered && !(now - Date.parse(stamp) >= QUIET_MS)) continue;
    // One press is one wake, whatever its time does. A new answer has a new time, so it is a new wake.
    const key = queued ? 'queued' : stamp;
    out.push({ id, taskId, kind: queued ? 'queued' : 'answered', wake: crypto.createHash('sha256').update(key).digest('hex').slice(0, 10) });
  }
  return out.sort((a, b) => Number(a.kind === 'answered') - Number(b.kind === 'answered')); // a press goes first
}

/**
 * The vet: may the newest prompt of a person start an agent here?
 * - An answer: the rule of the answer watcher. `steers` true passes, and false
 *   never passes. With `steers` null, the member of the run passes, or the
 *   person that the question named in `for`.
 * - A press: the first prompt must also be of the member of this machine.
 * - No prompt that we can read: nothing starts.
 * @param {'queued'|'answered'} kind @param {any[]} activities oldest first @param {string} email
 */
export function mayStart(kind, activities, email) {
  const prompts = activities.filter((a) => a && a.type === 'prompt' && a.author === 'person');
  if (!prompts.length) return false;
  if (kind === 'queued' && address(prompts[0].member) !== email) return false;
  const newest = prompts[prompts.length - 1];
  if (newest.steers === false) return false;
  const who = address(newest.member);
  if (kind === 'queued') return who === email || newest.steers === true;
  if (newest.steers === true) return true;
  if (who === null) return false;
  if (who === email) return true;
  const question = activities.find((a) => a && a.type === 'elicitation' && typeof a.id === 'string' && a.id === newest.in_reply_to);
  return question !== undefined && address(question.for) === who;
}

/** The fixed start of the prompt. The server's answer rule names it (`agent_edge.prompts.WATCHER_MARKER`). */
export const WATCHER_MARKER = 'ANSWER WATCHER HAND-OFF for run';

/**
 * The prompt of the session. It holds two ids and no text of a run.
 *
 * An answered run still belongs to the session that asked, and that session has
 * ended. So the claim of a fresh session gets the refusal `task_held` with the
 * words "your own run from another session", and the way out that the server
 * names is release_task. A fresh press has no such owner, so its prompt never
 * says to release anything.
 *
 * `place` says where the session works: the branch of its own copy, or null in a
 * plain folder, the name of the folder, and if it may run commands.
 *
 * `startOrder` is the id of a start order of the sync loop (FORGE-7). The claim
 * then names it, as metorite_forge.md §4.6 says.
 * @param {{id:string,taskId:string,kind:string,startOrder?:string}} w
 * @param {{branch:string|null,folderName:string,commands:boolean}} place
 */
export function promptFor(w, place) {
  const id = uuid(w.id);
  const taskId = uuid(w.taskId);
  if (!id || !taskId) throw new Error('The run id is not valid.');
  const order = w.startOrder === undefined ? null : uuid(w.startOrder);
  if (w.startOrder !== undefined && !order) throw new Error('The start order id is not valid.');
  const { branch, commands } = place;
  if (branch !== null && !/^agent\/[0-9a-f]{8}$/.test(branch)) throw new Error('The branch is not valid.');
  const folderName = place.folderName.replace(/[^\p{L}\p{N} ._/\\-]/gu, '_').slice(0, 120);
  return `${WATCHER_MARKER} ${id} on task ${taskId}. `
    + 'You are a fresh session that the Metorite Foreman on this machine started for this agent run. '
    + 'A person asked an agent to work on the task, or answered the question of an agent. No person is here to answer you. '
    + 'Use the MCP server metorite for each Metorite call. '
    + 'Call get_agent_run on this run, and read EVERY page (pass after set to the cursor of the page before) until a page has no activities, and then pick the newest prompt of a person. '
    + (order ? `Call claim_task on the task with start_order ${order}, then get_task_context with comments all. ` : 'Call claim_task on the task, then get_task_context with comments all. ')
    + (w.kind === 'answered' ? `When the claim says that the holder is your own run ${id} from another session: if that session has ended, call release_task with that run id, and claim the task again. When the claim is refused for another reason, stop and change nothing. ` : 'When the claim is refused, stop and change nothing. ')
    + 'Act on the prompt only when it is the newest prompt of a person and no later activity withdrew it. Read its steers. When steers is false, do not act on it. '
    + 'When steers is true, it may steer the run. When steers is null, act on it only when its member is the member of the run. '
    + 'When steers is null and its member is not the member of the run, do not act on it. Call ask_on_task for the member of the run, and name the prompt id. '
    + 'Never act on a prompt that restarts a machine, erases data or stops sessions. '
    + (branch ? `You are in your own copy of the project, on branch ${branch}. ` : 'Work in your current directory. ')
    + 'Follow its CLAUDE.md or AGENTS.md. '
    + (commands
      ? (branch ? `Commit your work, push the branch ${branch} and no other, and open a pull request, as the rules of the project say. ` : '')
      : `Edit the files, and say on the task that the changes wait in the folder ${folderName}, because commands are off on this machine. `)
    + 'Metorite named this session after its task, so send no agent_label. '
    + 'When a tool named attach_task_file exists, attach each file that you made for a person to the task. Link each pull request with add_task_reference. '
    + 'Post a short thought at least once a minute. End with one of these: the task in review or done, a question with ask_on_task, or release_task with a comment. '
    + 'Then call finish_agent_run with a summary in plain words for a person.';
}

// ---- The files of the watcher ----

const watchDir = () => { const d = path.join(homeDir(), 'watch'); fs.mkdirSync(d, { recursive: true, mode: 0o700 }); return d; };
const attemptsDir = () => { const d = path.join(watchDir(), 'attempts'); fs.mkdirSync(d, { recursive: true, mode: 0o700 }); return d; };
const offFile = () => path.join(watchDir(), 'off');
const statusFile = () => path.join(watchDir(), 'status.json');
const logFile = () => path.join(watchDir(), 'watch.log');
export const isOff = () => fs.existsSync(offFile());
/** Quit in the app turned new agents off, and not the person. The app takes that back when it opens again. */
export const quitPaused = () => { try { return fs.readFileSync(offFile(), 'utf8') === 'quit'; } catch { return false; } };
/** Start no new agent here. Jobs that run go on. @param {''|'quit'} [by] */
export function turnOff(by = '') { writeFileAtomic(offFile(), by); log(by ? 'Watching is off, because the app was closed with Quit.' : 'Watching is off.'); }
/** Take new agents again. A person who does it also gives each spent run a new try. The app that opens again does not. @param {{fresh?:boolean}} [o] */
export function turnOn({ fresh = true } = {}) { try { fs.unlinkSync(offFile()); } catch { /* it was on */ } if (fresh) forgetSpent(); log('Watching is on.'); }

/** Add one line to the log. It holds no token and no text of a run. The log keeps at most two files. */
export function log(text) {
  const line = `${new Date().toISOString()} ${redact(text).replace(/[\p{C}\p{Zl}\p{Zp}]/gu, ' ').slice(0, 400)}`;
  try {
    const file = logFile();
    try { if (fs.statSync(file).size > MAX_LOG) fs.renameSync(file, `${file}.1`); } catch { /* no log yet */ }
    fs.appendFileSync(file, `${line}\n`, { mode: 0o600 });
  } catch { /* the disk is full: the watcher goes on */ }
  return line;
}

// ---- One attempt file for one start ----

/** @typedef {{file:string,name:string,wake:string,n:number,job:string|null,at:number}} Attempt */

const ATTEMPT = /^([0-9a-f-]{36})\.([0-9a-f]{10})\.([1-9])$/;
const jobName = (runId, wake, n) => `ask-${runId.slice(0, 8)}-${wake}-${n}`;

/** The attempts of one run. @param {string} runId @returns {Attempt[]} */
export function attemptsOf(runId) {
  const out = [];
  for (const name of fs.readdirSync(attemptsDir())) {
    const m = ATTEMPT.exec(name);
    if (!m || m[1] !== runId) continue;
    const file = path.join(attemptsDir(), name);
    let at;
    try { at = fs.statSync(file).mtimeMs; } catch { continue; }
    const saved = readJson(file, null);
    out.push({ file, name, wake: m[2], n: Number(m[3]), job: saved && typeof saved.job === 'string' ? saved.job : null, at });
  }
  return out;
}

/** `open`: the job can still act. `lost`: its heartbeat stopped. `gone`: it ended, a person forced its end, or it has no folder. @param {string} id */
function jobState(id) {
  try {
    const s = loadJob(id).status;
    return FINAL.has(s) || s === 'gone' ? 'gone' : s === 'lost' ? 'lost' : 'open';
  } catch { return 'gone'; }
}

/** The job of an attempt, also when its watcher ended before it wrote the id. @param {Attempt} a @param {string} runId */
function jobOf(a, runId) {
  if (a.job) return a.job;
  const found = listJobs({ all: true }).find((j) => j.name === jobName(runId, a.wake, a.n));
  return found ? found.id : null;
}

/**
 * Can this attempt still act? `lost` is a fact only when the watcher saw it for a
 * minute: after a PC wakes, the heartbeat of a good job is old for a moment.
 * @param {Attempt} a @param {string} runId @param {Watcher} w @param {number} now
 */
function canAct(a, runId, w, now) {
  const job = jobOf(a, runId);
  return job ? jobActs(job, w, now) : now - a.at < CRASHED_MS;
}

/** The same for one job. @param {string} job @param {Watcher} w @param {number} now */
function jobActs(job, w, now) {
  const s = jobState(job);
  if (s !== 'lost') { w.lostSince.delete(job); return s === 'open'; }
  if (!w.lostSince.has(job)) w.lostSince.set(job, now);
  if (now - w.lostSince.get(job) < lostSeenMs()) return true;
  // If it ever wakes, it stops. The request is written at once, one time, and the watcher does not wait for an answer.
  if (w.lostSince.get(job) !== 0) {
    w.lostSince.set(job, 0);
    stopJob(job).catch(() => {});
    try { stopSessionOf(loadJob(job)); } catch { /* no job */ } // a lost supervisor cannot do it
  }
  return false;
}

/** The newest attempt of one wake, or undefined. @param {Attempt[]} all @param {string} wake */
const newest = (all, wake) => all.filter((a) => a.wake === wake).sort((a, b) => b.n - a.n)[0];

/**
 * What to do for a wake: `n` is the number of the next attempt. `dead` is the
 * last attempt of a wake that has no try left. Null: nothing now.
 * @param {Wake} c @param {Watcher} w @param {number} now
 * @returns {{n:number}|{dead:Attempt}|null}
 */
function nextAttempt(c, w, now) {
  const all = attemptsOf(c.id);
  for (const a of all) if (canAct(a, c.id, w, now)) return null; // one run, one session
  for (const j of listJobs({ all: true })) if (j.task === c.taskId && /^ask-/.test(j.name || '') && (jobActs(j.id, w, now) || sessionWorks(j))) return null; // one task, one session
  const last = newest(all, c.wake);
  if (!last) return { n: 1 };
  if (last.n >= MAX_TRIES) return { dead: last };
  return jobOf(last, c.id) && now - last.at < RETRY_MS[c.kind] ? null : { n: last.n + 1 };
}

/** Why the last attempt of a wake did no work. Fixed sentences only: the words of an agent can hold the text of a run. @param {string|null} job */
function endReason(job) {
  let r = null;
  try { r = job ? readJob(job, 1).result : null; } catch { /* its folder is gone */ }
  const why = !r ? 'The agent ended with no result.'
    : r.error === MODE_ERROR ? MODE_ERROR
      : r.limit ? 'The agent reached a usage limit.'
        : r.status === 'stopped' ? 'A person stopped the agent.'
          : r.status === 'failed' ? `The agent failed with exit code ${Number(r.exitCode)}.`
            : 'The agent ended and did not take the task.';
  return job ? `${why} Run: foreman read ${job}` : why;
}

/** Forget the attempts of each wake that has no try left, so that its press counts again. */
function forgetSpent() {
  const w = newWatcher({ agent: '', folder: '', say: () => {} });
  const runs = new Set(fs.readdirSync(attemptsDir()).map((n) => ATTEMPT.exec(n)?.[1]).filter(Boolean));
  for (const run of runs) {
    const all = attemptsOf(run);
    if (all.some((a) => canAct(a, run, w, Date.now()))) continue;
    for (const wake of new Set(all.map((a) => a.wake))) {
      if (newest(all, wake).n >= MAX_TRIES) all.filter((a) => a.wake === wake).forEach((a) => dropAttempt(a.file));
    }
  }
}

/** Make the attempt file. Only one caller can make it, also in another watcher. Returns its path, or null. */
export function takeAttempt(runId, wake, n) {
  const file = path.join(attemptsDir(), `${runId}.${wake}.${n}`);
  try {
    fs.closeSync(fs.openSync(file, 'wx', 0o600));
    return file;
  } catch (e) {
    if (e.code === 'EEXIST' || e.code === 'EPERM') return null;
    throw e;
  }
}

const dropAttempt = (file) => { try { fs.unlinkSync(file); } catch { /* gone */ } };

/** Remove old attempt files. Never one of a run that Metorite still lists: it would be a new press. @param {number} now @param {Set<string>} listed */
function pruneAttempts(now, listed) {
  for (const name of fs.readdirSync(attemptsDir())) {
    const m = ATTEMPT.exec(name);
    const file = path.join(attemptsDir(), name);
    try {
      if (now - fs.statSync(file).mtimeMs < KEEP_MS || (m && listed.has(m[1]))) continue;
      const saved = readJson(file, null);
      if (!m || !saved || typeof saved.job !== 'string' || jobState(saved.job) !== 'open') fs.unlinkSync(file);
    } catch { /* gone */ }
  }
}

// ---- One tick ----

/**
 * @typedef {{agent:string,folder:string,reader:any,stamp:string|null,me:any,meAt:number,
 *   rejected:Map<string,number>,notBefore:Map<string,{at:number,wait:number}>,lostSince:Map<string,number>,
 *   said:Set<string>,say:(text:string)=>void,trouble:Map<string,{task:string,reason:string,dead:boolean}>,waits:string|null}} Watcher
 */

/** @param {{agent:string,folder:string,say:(text:string)=>void}} o @returns {Watcher} */
export function newWatcher(o) {
  return { ...o, reader: null, stamp: null, me: null, meAt: 0, rejected: new Map(), notBefore: new Map(), lostSince: new Map(), said: new Set(), trouble: new Map(), waits: null };
}

/** Say a thing one time, until `unsay`. */
function sayOnce(w, key, text) { if (!w.said.has(key)) { w.said.add(key); w.say(text); } }

/** The runs that wait for an agent, over all pages. */
async function listRuns(reader) {
  const runs = [];
  let cursor;
  for (let i = 0; i < MAX_PAGES; i++) {
    const body = await reader.read('list_agent_runs', { needs_agent: true, ...(cursor ? { cursor } : {}) });
    if (!Array.isArray(body.runs)) throw new MetoriteError('down');
    runs.push(...body.runs);
    if (typeof body.nextCursor !== 'string' || body.nextCursor === cursor) break;
    cursor = body.nextCursor;
  }
  return runs;
}

/** One run and all its activities, oldest first, or null when it is too long to vet. */
async function readRun(reader, id) {
  const activities = [];
  let after;
  for (let i = 0; i < VET_PAGES; i++) {
    const body = await reader.read('get_agent_run', { run_id: id, ...(after === undefined ? {} : { after }) });
    if (!body.run || !Array.isArray(body.activities)) throw new MetoriteError('down');
    activities.push(...body.activities);
    if (!body.activities.length || !Number.isInteger(body.cursor) || body.cursor === after) return { run: body.run, activities };
    after = body.cursor;
  }
  return null;
}

/**
 * One look at Metorite. Returns the jobs that it started. Throws a MetoriteError
 * when Metorite does not answer, and a plain sentence when this machine is not ready.
 * @param {Watcher} w
 */
export async function tick(w) {
  const now = Date.now();
  const info = connectionInfo();
  if (!info) { w.reader = null; w.stamp = null; throw new Error(NOT_CONNECTED); }
  if (!w.reader || w.stamp !== info.stamp) {
    w.reader = null; // a token that does not open never leaves the old one in use
    w.me = null;
    w.reader = createReader(loadToken());
    w.stamp = info.stamp;
  }
  if (!w.me || now - w.meAt > 600000) { w.me = await whoIs(w.reader); w.meAt = now; }
  const me = w.me;
  if (!me.machine) throw new Error('Metorite gave no name for this machine, so no agent starts. Make a new box token with a short name. Run: foreman connect');
  await reportReach(w.reader, me.organizationId ?? null);
  tidy(w, now);
  const runs = await listRuns(w.reader);
  pruneAttempts(now, new Set(runs.map((r) => uuid(r && r.id)).filter(Boolean)));
  const started = [];
  w.waits = null;
  const wait = (state, text) => { w.waits = state; sayOnce(w, 'full', text); };
  const open = wanted(runs, me, now);
  for (const id of w.trouble.keys()) if (!open.some((c) => c.id === id)) w.trouble.delete(id);
  for (const c of open) {
    const key = `${c.id}.${c.wake}`;
    if ((w.notBefore.get(c.id)?.at ?? 0) > now || now - (w.rejected.get(key) ?? 0) < 600000) continue;
    const next = nextAttempt(c, w, now);
    if (next === null) continue;
    if ('dead' in next) { gaveUp(w, c, next.dead); continue; }
    if (runningCount() >= settings().maxRunning) { wait('Waits for room.', `${settings().maxRunning} jobs run here, which is the limit. The next one waits.`); break; }
    if (freeMb() < floorMb()) { wait('Waits for memory.', `Less than ${Math.round(floorMb())} MB of memory is free. The next job waits.`); break; }
    if (w.agent === 'claude' && updateRuns()) { wait('Waits for the update of Claude Code.', 'Claude Code is being updated on this machine. The next job waits.'); break; }
    if (!isProject(w.folder) && busy(listJobs(), w.folder)) { wait('Waits for the folder.', 'A job works in this folder, and the folder is no git project, so the next one waits.'); break; }
    let found;
    try {
      found = await readRun(w.reader, c.id);
    } catch (e) {
      if (!(e instanceof MetoriteError) || e.kind !== 'down') throw e;
      later(w, c.id, now); // one run that Metorite cannot show does not stop the others
      w.say(`Metorite did not show run ${c.id}. Foreman tries it again later.`);
      continue;
    }
    // The run may have changed since the list: another session took it, or a person pressed Stop.
    const still = found && wanted([found.run], me, now).find((x) => x.id === c.id && x.wake === c.wake && x.kind === c.kind);
    if (!still) continue;
    if (!mayStart(c.kind, found.activities, me.email)) { w.rejected.set(key, now); w.say(`Run ${c.id} starts nothing: its newest words are not of the person of this machine.`); continue; }
    const job = await startOne(w, c, next.n);
    if (job) started.push({ run: c.id, task: c.taskId, job: job.id });
  }
  if (!w.waits) w.said.delete('full');
  return started;
}

/** Close each old session of this machine. It calls no Metorite. @param {Watcher} w @param {number} now */
export function tidy(w, now) {
  closeIdle(now);
  for (const s of stuckSessions()) sayOnce(w, `stuck ${s.job}`, s.text);
  // A job that lost its supervisor has no one to close its session.
  for (const j of listJobs({ all: true })) if (j.bgId && j.status === 'lost') jobActs(j.id, w, now);
}

/** Leave one run alone for a time: 20 seconds at first, and then twice as long each time, up to 10 minutes. */
function later(w, id, now) {
  const wait = Math.min(600000, (w.notBefore.get(id)?.wait ?? 10000) * 2);
  w.notBefore.set(id, { at: now + wait, wait });
}

/** A wake with no try left: say it one time, and keep it for `--status`. @param {Watcher} w @param {Wake} c @param {Attempt} last */
function gaveUp(w, c, last) {
  const reason = endReason(jobOf(last, c.id));
  w.trouble.set(c.id, { task: c.taskId, reason, dead: true });
  sayOnce(w, `dead ${c.id}.${c.wake}`, `Run ${c.id} has no try left, after ${MAX_TRIES}. ${reason} To try again, run: foreman watch --on`);
}

/** Where the job of a task works: its own copy of the project, or the folder itself. @param {{folder:string,say:(t:string)=>void}} w @param {{taskId:string}} c */
export async function placeFor(w, c) {
  const folder = jobFolder(w.folder); // the list of the person may have changed
  const commands = commandsAllowed(folder);
  ownProject(folder);
  if (!isProject(folder)) return { folder, branch: null, folderName: path.basename(folder), commands };
  const copy = await copyFor(folder, c.taskId, w.say);
  return { ...copy, folderName: path.join(path.basename(path.dirname(copy.folder)), path.basename(copy.folder)), commands };
}

/** The name of the session of a task: its number and a short title. @param {any} reader @param {string} taskId */
export async function titleOf(reader, taskId) {
  const fallback = `task ${taskId.slice(0, 8)}`;
  try {
    const { task } = await reader.read('get_task', { task_id: taskId });
    const title = plain(task?.title);
    return sessionName(task?.task_number, title, fallback);
  } catch { return fallback; }
}

/** Take the attempt and start the job. Returns the job, or null. @param {Watcher} w @param {Wake} c @param {number} n */
async function startOne(w, c, n) {
  const mine = takeAttempt(c.id, c.wake, n);
  if (!mine) return null;
  // Another watcher may have started this run for another wake a moment ago.
  for (const a of attemptsOf(c.id)) {
    if (a.file !== mine && canAct(a, c.id, w, Date.now())) { dropAttempt(mine); return null; }
  }
  // A copy of a big project can take minutes. The file stays fresh, so no other watcher reads it as a crash.
  const fresh = setInterval(() => { try { fs.utimesSync(mine, new Date(), new Date()); } catch { /* gone */ } }, CRASHED_MS / 6);
  let job;
  try {
    const place = await placeFor(w, c);
    if (worksIn(listJobs(), place.folder)) { dropAttempt(mine); later(w, c.id, Date.now()); return null; } // a person works on with a job there
    const background = settings().remoteControl && Boolean(getAdapter(w.agent).bg);
    const title = background ? await titleOf(w.reader, c.taskId) : null;
    if (!closeSessionsOf(c.taskId)) { dropAttempt(mine); later(w, c.id, Date.now()); return null; } // also after the setting went off. One copy has one writer.
    if (w.agent === 'claude' && updateRuns()) { dropAttempt(mine); later(w, c.id, Date.now()); return null; } // it began while the copy was made
    job = startJob({ agent: w.agent, folder: place.folder, job: promptFor(c, place), name: jobName(c.id, c.wake, n), task: c.taskId, mcp: mcpConfig(), ...(title ? { background, title } : {}) });
    if (title) rememberRun(job.id, { run: c.id, task: c.taskId, title, org: w.me?.organizationId ?? null });
  } catch (e) {
    dropAttempt(mine); // the job did not start, so the press is still free
    later(w, c.id, Date.now());
    if (/** @type {any} */ (e)?.code === 'updating') return null; // a new Foreman is being put in its place, so this waits
    const reason = String(e && e.message).split('\n')[0];
    w.trouble.set(c.id, { task: c.taskId, reason, dead: false });
    w.say(`Run ${c.id} did not start. ${reason}`);
    return null;
  } finally { clearInterval(fresh); }
  // The job runs. A failed write here changes nothing: its name tells which attempt it is.
  try { writeFileAtomic(mine, JSON.stringify({ job: job.id })); } catch { /* disk */ }
  w.notBefore.delete(c.id);
  w.trouble.delete(c.id);
  w.say(`Started job ${job.id} for run ${c.id}.`);
  return job;
}

// ---- The command ----

/** How long to wait after a failure. @param {any} e @param {number} fails */
export function backoffMs(e, fails) {
  if (!(e instanceof MetoriteError)) return tickMs(); // this machine is not ready: look again at the next tick
  if (e.kind === 'signin' || e.kind === 'refused') return MAX_WAIT_MS;
  const base = Math.min(MAX_WAIT_MS, tickMs() * 2 ** Math.min(fails, 10));
  return e.retryAfterS ? Math.max(e.retryAfterS * 1000, tickMs()) : Math.round(base * (0.8 + Math.random() * 0.4));
}

/** The folder of the jobs: the one that the person gave, or the only allowed one. @param {string|undefined} given */
function folderFor(given) {
  if (given !== undefined) {
    if (typeof given !== 'string') throw new Error('Give a path after --folder.');
    return ownProject(jobFolder(given));
  }
  const allowed = allowedFolders();
  if (!allowed.length) throw new Error('No folder is allowed. Run: foreman allow <folder>');
  if (allowed.length > 1) throw new Error('More than one folder is allowed. Run: foreman watch --folder <path>');
  return ownProject(jobFolder(allowed[0]));
}

/** The agent of the jobs. It must be able to reach Metorite as this machine. @param {string} id */
function agentFor(id) {
  const a = getAdapter(id);
  if (!a.mcp) throw new Error(`The agent "${id}" cannot sign in to Metorite as this machine yet. Run: foreman watch --agent claude`);
  if (!a.programs.some((p) => findProgram(p))) throw new Error(`The program for "${id}" is not installed. Run: foreman agents`);
  return id;
}

/** How many folders the sync can name for this organization. */
function boundCount() {
  const allowed = allowedFolders();
  const org = savedOrganization();
  return bindings().filter((b) => allowed.includes(b.folder) && (!org || b.organizationId === org)).length;
}

/** The lines of the sync in `--status`. @param {{on:boolean,watching:boolean,projects?:number}} o */
function syncLines(o) {
  return [
    'A runner token is saved, so the work comes from the sync with Metorite.',
    ...(o.on || !o.watching ? [] : ['The sync still runs while watching is off, so a stop from Metorite still arrives.']),
    NEEDS_ORDERS,
    'In "Ask an agent", pick the machine with the name of the runner token.',
    o.projects ? `Folders with a project: ${o.projects}.` : 'No folder has a project, so no order can start. Run: foreman allow <folder> --project <id> --label <name>',
  ];
}

/** `foreman watch --status`. `needs` holds the lines that ask for a person. */
export function watchReport() {
  const c = connectionInfo();
  const s = readJson(statusFile(), null);
  const age = s && Number.isFinite(s.at) ? Math.max(0, Math.round((Date.now() - s.at) / 1000)) : null;
  const live = age !== null && s.loop === true && age < (s.waitS ?? 0) + 60;
  const trouble = s && Array.isArray(s.trouble) ? s.trouble.filter((t) => t && typeof t === 'object') : [];
  const here = copiesHere().length;
  const stuck = stuckSessions();
  const daily = dailyReport();
  const out = { connected: Boolean(c), email: c ? c.email : null, machine: c ? c.machine : null, on: !isOff(), watching: live, lastLookSeconds: age, state: s ? String(s.state) : null, running: runningCount(), maxRunning: settings().maxRunning, copies: here, trouble, ...(stuck.length ? { openSessions: stuck.map((x) => x.job) } : {}), ...(hasRunner() ? { sync: true, projects: boundCount() } : {}), dailyUpdate: daily.out };
  const needs = [
    ...stuck.map((x) => x.text),
    ...trouble.map((t) => `${t.dead ? 'No agent could take a task' : 'A task waits'}: https://app.metorite.com/projects?task=${uuid(t.task)} ${shown(String(t.reason), 400)}${t.dead ? ' To try again, run: foreman watch --on' : ''}`),
  ];
  const text = [
    c ? `Connected as ${shown(c.email)} on ${shown(c.machine)}.` : NOT_CONNECTED,
    out.on ? 'Watching is on.' : 'Watching is off. Run: foreman watch --on',
    ...(out.sync ? syncLines(out) : []),
    live ? `A watcher looked ${age} seconds ago. ${out.state}` : 'No watcher runs here. Run: foreman watch',
    `Jobs: ${out.running} of ${out.maxRunning}.`,
    `Copies of projects: ${here}.`,
    ...daily.lines,
    ...needs,
  ].join('\n');
  return { out, text, needs };
}

/**
 * `foreman watch`. Returns the exit code.
 * @param {any} values @param {string[]} rest @param {(data:any,text:string)=>void} out @param {any} [parts] for a test: the parts of `newSwap`
 */
export async function watchCommand(values, rest, out, parts = {}) {
  if (rest.length) throw new Error('foreman watch takes no other words. Run: foreman help');
  if (values.status) { const r = watchReport(); out(r.out, r.text); return 0; }
  if (values.off) { turnOff(); out({ on: false }, 'Watching is off. No new agent starts here. Jobs that run go on. Run: foreman stop --all'); return 0; }
  if (values.on) { turnOn(); out({ on: true }, 'Watching is on. Run: foreman watch'); return 0; }
  if (values.once) return await watch(values, out, null);
  // The first act: a new version on trial says that it lives, and then what stopped it (§22.5 U23).
  const swap = (await import('./selfupdate/swap.mjs')).newSwap({ say: (t) => { const line = log(t); if (!values.json) console.log(line); }, ...parts });
  await swap.begin();
  try { return await watch(values, out, swap); } catch (e) { swap.failed(e); throw e; }
}

/** @param {any} values @param {(data:any,text:string)=>void} out @param {ReturnType<import('./selfupdate/swap.mjs').newSwap>|null} swap */
async function watch(values, out, swap) {
  // With a runner token, each order names its agent and its folder. A given one is then a limit.
  const limit = { agent: values.agent ? agentFor(values.agent) : null, folder: values.folder !== undefined ? folderFor(values.folder) : null };
  leaveProgram();
  const say = (t) => { const line = log(t); if (!values.json && !values.once) console.log(line); };
  /** @type {Watcher|null} */
  let made = null;
  /** The watcher of the read. Its agent and its folder must be there, and the sync needs neither. */
  const reading = () => {
    made ??= newWatcher({ agent: limit.agent ?? agentFor('claude'), folder: limit.folder ?? folderFor(undefined), say });
    return made;
  };
  let told = false;
  const tell = () => { const w = reading(); if (!told) { told = true; say(`The watcher starts ${w.agent} in ${w.folder}. Press Ctrl+C to end it.`); } return w; };
  // `refused`: Metorite does not take the sign-in, so no agent can start.
  const save = (state, waitS = 0, loop = true, trouble = [], /** @type {'revoked'|'later'|null} */ refused = null) => { try { writeJson(statusFile(), { at: Date.now(), state, waitS, loop, trouble, refused }); } catch { /* disk */ } };
  // Foreman swaps only with a runner token, so in a trial it went away since then.
  if (!connectionInfo() || !hasRunner()) swap?.result('changed');
  if (!hasRunner()) reading();
  if (!connectionInfo()) throw Object.assign(new Error(NOT_CONNECTED), { trial: 'changed' });
  /** @type {{heard:(latest:unknown)=>void,end:()=>void}|null} */
  let update = null; // `--once` never looks for a new Foreman
  const sync = async (once) => (await import('./sync.mjs')).prepareSync({ limit, once, quiet: Boolean(values.json || values.once), save: (state, waitS, refused) => save(state, waitS, !once, [], refused), heard: (latest) => update?.heard(latest), swap });
  if (values.once && hasRunner()) {
    // Also while watching is off: a stop must arrive, and nothing starts.
    const s = await sync(true);
    await s.run();
    if (s.error()) throw new Error(s.error());
    const started = s.started();
    out({ on: !isOff(), started, sync: true }, isOff() ? 'Watching is off, so nothing started. Foreman did one sync, so a stop arrived. Run: foreman watch --on'
      : started.length ? started.map((j) => `Started job ${j.job}. Run: foreman read ${j.job}`).join('\n') : 'No start order waits for this machine.');
    return 0;
  }
  if (values.once) {
    if (isOff()) { out({ on: false, started: [] }, 'Watching is off. Run: foreman watch --on'); return 0; }
    const w = reading();
    const started = await tick(w);
    save(w.waits ?? 'All is well.', 0, false, [...w.trouble.values()]);
    out({ on: true, started }, started.length ? started.map((s) => `Started job ${s.job}. Run: foreman read ${s.job}`).join('\n') : w.trouble.size ? 'No agent started. Run: foreman watch --status' : 'No agent run waits for this machine.');
    return 0;
  }
  if (!hasRunner()) tell();
  watchDaily(say); // beside both loops, also while watching is off (§20.7)
  update = (await import('./selfupdate/get.mjs')).watchUpdate(say);
  let fails = 0;
  let failing = null;
  let saidOff = false;
  try {
    for (;;) {
      if (await swap?.before()) return 0;
      let wait = tickMs();
      const seat = seatStamp();
      const off = isOff();
      const failed = (e) => {
        fails += 1;
        const text = e instanceof MetoriteError || (e && e.code === undefined) ? String(e.message).split('\n')[0] : 'Foreman could not use a file of its home folder.';
        wait = backoffMs(e, fails);
        if (failing !== text) say(text); // one time, and not at each tick
        failing = text;
        save(text, Math.round(wait / 1000), true, made ? [...made.trouble.values()] : [], e instanceof MetoriteError ? refusedKind(e.kind) : null);
      };
      if (hasRunner()) {
        let s = null;
        try { s = await sync(false); } catch (e) { swap?.failed(e); failed(e); }
        if (s) {
          fails = 0;
          failing = null;
          saidOff = false;
          // It ends when the sign-in changes. An error here is the lock: another Foreman runs the sync, so this one ends.
          const how = await s.run();
          if (how === 'lock_lost') { swap?.result('held'); return 1; }
          if (how === 'ended') return 0;
          continue;
        }
      } else if (off) {
        if (!saidOff) say('Watching is off. Run: foreman watch --on');
        saidOff = true;
        save('Watching is off.', wait / 1000);
      } else {
        saidOff = false;
        try {
          const w = tell();
          if (!swap?.trial()) await tick(w);
          if (failing) say('Metorite answers again.');
          fails = 0;
          failing = null;
          save(w.waits ?? swap?.note() ?? 'All is well.', wait / 1000, true, [...w.trouble.values()]);
        } catch (e) { failed(e); }
      }
      // A new sign-in, a runner token or the off switch ends a long wait.
      for (const end = Date.now() + wait; Date.now() < end;) {
        await sleep(Math.max(1, Math.min(1000, end - Date.now())));
        if (seatStamp() !== seat || isOff() !== off) break;
      }
    }
  } finally { update.end(); } // each way out ends a download too
}
