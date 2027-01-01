// @ts-check
/**
 * The job runner: start, list, read, wait, tell and stop.
 * A job is a folder. State moves only through files in it.
 */
import { cliFacts } from './clis.mjs';
import fs from 'node:fs';
import path from 'node:path';
import crypto from 'node:crypto';
import { spawn } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { getAdapter, allAdapters, expand } from './adapters.mjs';
import { findProgram, launchable, runShort } from './resolve.mjs';
import { loginOf } from './login.mjs';
import { BG_ID, isClosed, markClosed, noteStop } from './bg.mjs';
import { requirePlainValue, validSessionId, withoutTokens } from './safety.mjs';
import { noMove } from './selfupdate/lock.mjs';
import { commandsAllowed, jobDir, jobFolder, listJobIds, newJobId, readJson, resolveId, settings, staleMs, lostMs, stopWaitMs, testOn, withLock, writeJson, writeFileAtomic } from './store.mjs';

const SUPERVISOR = path.join(path.dirname(fileURLToPath(import.meta.url)), 'supervisor.mjs');
const BG_SUPERVISOR = path.join(path.dirname(SUPERVISOR), 'bgsupervisor.mjs');
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

export const FINAL = new Set(['done', 'failed', 'stopped']);
/** A job in one of these states holds a slot. A lost job does not. */
export const holdsSlot = (status) => status === 'running' || status === 'starting' || status === 'not answering';

/**
 * The state of a job, computed in memory from its heartbeat. Nothing is written.
 * Only the supervisor of a job writes a final status. A fresh heartbeat always
 * brings a job back to "running".
 * @param {string} dir @param {any} job
 * @returns {string}
 */
export function computeState(dir, job) {
  if (FINAL.has(job.status)) return job.status;
  if (fs.existsSync(path.join(dir, `gone.${job.turn || 1}`))) return 'gone';
  let age;
  let grace = 0;
  try {
    age = Date.now() - fs.statSync(path.join(dir, `heartbeat.${job.turn || 1}`)).mtimeMs;
  } catch {
    age = Date.now() - Date.parse(job.turnStartedAt || job.startedAt);
    grace = 15000; // time for the supervisor to write its first heartbeat
  }
  // A heartbeat ahead of the clock (the clock went back) is stale. A live beat rewrites it.
  if (age < -5000) age = Math.abs(age);
  if (age < Math.max(staleMs(), grace)) return job.status === 'starting' ? 'starting' : 'running';
  return age < lostMs() ? 'not answering' : 'lost';
}

/**
 * A job whose job.json cannot be read still has its turn files. Work from those:
 * the newest turn, and a state from its heartbeat. It holds a slot while it answers.
 */
function folderJob(id, dir) {
  let names;
  try { names = fs.readdirSync(dir); } catch { throw new Error(`The job "${id}" has no folder. Run: foreman jobs --all`); }
  const turns = names.map((n) => /^(?:heartbeat|stop|gone|pause)\.(\d+)/.exec(n)).filter(Boolean).map((m) => Number(m[1]));
  const at = fs.statSync(dir).mtime.toISOString();
  return { id, agent: null, folder: null, status: 'running', turn: turns.length ? Math.max(...turns) : 1, startedAt: at, turnStartedAt: at, unreadable: true };
}

/** Read job.json and attach the computed state as `status`. */
export function loadJob(id) {
  const dir = jobDir(id);
  const job = readJson(path.join(dir, 'job.json'), null) || folderJob(id, dir);
  return { ...job, status: computeState(dir, job) };
}

/** Jobs that count against the running limit. */
export function runningCount() {
  return listJobIds().filter((id) => { try { return holdsSlot(loadJob(id).status); } catch { return false; } }).length;
}

/** Spawn one supervisor for one turn. Returns at once, with the pid of the supervisor. `log` is for turn 1 of an order job only. */
function launchTurn(id, job, adapter, launch, vars, log = null) {
  const dir = jobDir(id);
  // A job of `foreman watch` holds an MCP file, with no token. Each turn uses it.
  const mcp = path.join(dir, 'mcp.json');
  if (fs.existsSync(mcp)) {
    if (!adapter.mcp) throw new Error(`The agent "${adapter.id}" cannot sign in to Metorite as this machine yet. Use: claude`);
    vars = { ...vars, mcp };
  }
  // What the agent may do comes from the list of the person only, and again at each turn.
  const commands = commandsAllowed(job.folder);
  vars = { ...vars, commands, edits: !commands };
  const program = findProgram(adapter.programs.find((p) => findProgram(p)) || adapter.programs[0]);
  if (!program) throw new Error(`The program for "${adapter.id}" is not installed. Run: foreman agents`);
  const { command, prefix } = launchable(program);
  const args = [...prefix, ...expand(launch.args, vars)];
  // FORGE-STEER: a background start, with the headless start as its fallback.
  const bg = job.background && launch === adapter.start && adapter.bg;
  const cfg = settings();
  const spec = {
    agent: adapter.id, turn: job.turn, command, args, cwd: job.folder, stdin: launch.stdin ? vars.job : '', session: vars.session || null,
    mode: (commands && adapter.commandsMode) || null,
    politeMs: Number.isInteger(job.politeMs) && job.politeMs > 0 ? job.politeMs : null,
    limits: { maxLogBytes: cfg.maxLogBytes, maxLineBytes: cfg.maxLineBytes },
    ...(log ? { log } : {}),
  };
  const bgArgs = bg ? [...prefix, ...expand(adapter.bg.args, { ...vars, name: job.title || job.id })] : null;
  writeFileAtomic(path.join(dir, 'spec.json'), JSON.stringify(bg ? { ...spec, args: bgArgs, prefix, session: null, fallback: spec } : spec));
  // The account of this turn, as two digests: a limit counts only for the account that hit it (limits.mjs).
  const login = loginOf(adapter);
  if (login) writeJson(path.join(dir, 'job.json'), { ...job, login });
  const child = spawn(process.execPath, [bg ? BG_SUPERVISOR : SUPERVISOR, dir], { detached: true, stdio: 'ignore', windowsHide: true, shell: false, cwd: dir, env: withoutTokens(process.env) });
  child.unref();
  return child.pid;
}

/** Refuse when the running limit is reached. Call it inside the lock. */
function checkLimit() {
  const cap = settings().maxRunning;
  const n = runningCount();
  // A pause for the race test only. It makes the window of an unlocked check wide.
  if (testOn() && process.env.FOREMAN_TEST_PAUSE_MS) Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, Number(process.env.FOREMAN_TEST_PAUSE_MS));
  if (n >= cap) throw new Error(`${cap} jobs are already running, which is the limit. Wait for one or run: foreman stop <id>`);
}

/**
 * Start a job. Returns the job at once, with `supervisorPid`.
 * `politeMs` (the sync loop of FORGE-7 only): a stop asks the child to end,
 * and ends its whole tree after that many milliseconds.
 * `background` (FORGE-STEER): start it so that a person can open it, under the session name `title`.
 * `log` (SRV-5b): the start order of this job with its organization, so that its first turn has a work log (worklog.mjs).
 * @param {{agent:string,folder:string,job:string,name?:string,model?:string,task?:string|number,mcp?:any,politeMs?:number,background?:boolean,title?:string,log?:import('./worklog.mjs').LogOrder}} o
 */
export function startJob(o) {
  const adapter = getAdapter(o.agent);
  if (!adapter.start) throw new Error(`The agent "${o.agent}" cannot start a job. Run: foreman agents`);
  requirePlainValue('model', o.model);
  requirePlainValue('name', o.name);
  requirePlainValue('session name', o.title);
  if (!o.job || !String(o.job).trim()) throw new Error('The job text is empty. Give it with --job "text", or on stdin.');
  const real = jobFolder(o.folder);
  const session = adapter.newSessionId ? crypto.randomUUID() : undefined;
  noMove();
  // The count and the new record are one step. Two starts at once cannot both pass the limit.
  const { id, job } = withLock(() => {
    noMove(); // the swap of an update takes its own lock first, and then it looks for jobs under this one (§22.5 U19)
    checkLimit();
    const id = newJobId();
    fs.mkdirSync(jobDir(id), { mode: 0o700 });
    const job = {
      id, agent: adapter.id, name: o.name || null, model: o.model || null, task: o.task != null ? String(o.task) : null,
      folder: real, status: 'starting', turn: 1,
      // A background session gets its id from Claude Code, so none is made up here.
      sessionId: (o.background && adapter.bg ? null : session) || null, startedAt: new Date().toISOString(), turnStartedAt: new Date().toISOString(),
      ...(Number.isInteger(o.politeMs) && o.politeMs > 0 ? { politeMs: o.politeMs } : {}),
      ...(o.background && adapter.bg ? { background: true, title: o.title || null } : {}),
    };
    if (o.mcp) writeJson(path.join(jobDir(id), 'mcp.json'), o.mcp);
    writeJson(path.join(jobDir(id), 'job.json'), job);
    return { id, job };
  });
  const dir = jobDir(id);
  let supervisorPid;
  try {
    supervisorPid = launchTurn(id, job, adapter, adapter.start, { job: o.job, folder: real, model: o.model, session }, o.log ?? null);
  } catch (e) {
    writeJson(path.join(dir, 'job.json'), { ...job, status: 'failed', endedAt: new Date().toISOString() });
    throw e;
  }
  return { ...job, supervisorPid };
}

/** Send a follow-up turn into the same conversation. */
export function tellJob(idText, text) {
  const id = resolveId(idText);
  const first = loadJob(id);
  if (first.unreadable) throw new Error(`The state file of job ${id} cannot be read. Start a new job instead.`);
  const adapter = getAdapter(first.agent);
  if (!adapter.resume) throw new Error(`The agent "${first.agent}" cannot continue a conversation. Start a new job instead.`);
  if (!text || !String(text).trim()) throw new Error('The follow-up text is empty. Give the text after the job id.');
  noMove();
  const next = withLock(() => {
    noMove();
    const job = loadJob(id);
    if (holdsSlot(job.status)) throw new Error(`The job ${id} is still running or not answering. Run: foreman wait ${id}, or foreman stop ${id}, then tell it again.`);
    // A lost job may wake later. Its old turn gets its own stop request first.
    if (job.status === 'lost' || job.status === 'gone') fs.writeFileSync(path.join(jobDir(id), `stop.${job.turn || 1}.req`), String(Date.now()), { mode: 0o600 });
    if (!job.sessionId) throw new Error(`The job ${id} has no session id to resume. Start a new job instead.`);
    if (!validSessionId(job.sessionId)) throw new Error(`The job ${id} has a session id that is not a valid session id. Start a new job instead.`);
    jobFolder(job.folder);
    checkLimit();
    const n = { ...job, status: 'starting', turn: (job.turn || 1) + 1, turnStartedAt: new Date().toISOString(), supervisorPid: undefined, childPid: undefined, endedAt: undefined, waited: undefined, login: undefined };
    writeJson(path.join(jobDir(id), 'job.json'), n);
    return n;
  });
  stopSessionOf(next); // one conversation has one writer
  fs.appendFileSync(path.join(jobDir(id), 'out.log'), `\n--- turn ${next.turn} ---\n`, { mode: 0o600 });
  const open = Boolean(next.bgId) && !sessionClosed(id);
  launchTurn(id, next, adapter, adapter.resume, { job: text, folder: next.folder, model: next.model || undefined, session: next.sessionId });
  return open ? { ...next, note: `The session ${next.bgId} did not close, so two sessions can write in this folder. Run: claude stop ${next.bgId}` } : next;
}

/** True when the session of this job is known to be closed. @param {string} id */
export const sessionClosed = (id) => isClosed(jobDir(id));

/**
 * Close the background session of a job (FORGE-STEER). A job of the watcher stays
 * open after its turn, so that a person can write to it. A failed close is tried
 * again by `closeIdle` of reach.mjs.
 * @param {{id:string,agent:string|null,bgId?:string}} job
 */
export function stopSessionOf(job) {
  if (!job.bgId || !BG_ID.test(job.bgId) || !job.agent || sessionClosed(job.id)) return;
  const program = getAdapter(job.agent).programs.map((p) => findProgram(p)).find(Boolean);
  if (!program) return;
  noteStop(jobDir(job.id), job.bgId, runShort(program, ['stop', job.bgId], 20000).code === 0);
}

/** @param {{all?:boolean}} [o] */
export function listJobs(o = {}) {
  const jobs = [];
  for (const id of listJobIds()) {
    try {
      const j = loadJob(id);
      if (o.all || holdsSlot(j.status)) jobs.push(j);
    } catch { /* skip a broken folder */ }
  }
  return jobs.sort((a, b) => String(a.startedAt).localeCompare(String(b.startedAt)));
}

/** Read the last bytes of a file, by line. */
function tailLines(file, n) {
  let fd;
  try { fd = fs.openSync(file, 'r'); } catch { return []; }
  try {
    const size = fs.fstatSync(fd).size;
    const len = Math.min(size, 256 * 1024);
    const buf = Buffer.alloc(len);
    fs.readSync(fd, buf, 0, len, size - len);
    const lines = buf.toString('utf8').split(/\r?\n/);
    if (lines.length && lines[lines.length - 1] === '') lines.pop();
    if (len < size) lines.shift();
    return n > 0 ? lines.slice(-n) : lines;
  } finally { fs.closeSync(fd); }
}

/** @param {string} idText @param {number} [tail] */
export function readJob(idText, tail = 40) {
  const id = resolveId(idText);
  const job = loadJob(id);
  const result = readJson(path.join(jobDir(id), 'result.json'), null);
  return { job, result: holdsSlot(job.status) || job.status === 'lost' ? null : result, lines: tailLines(path.join(jobDir(id), 'out.log'), tail) };
}

/**
 * Wait until each job ends, or the timeout. Returns the jobs.
 * @param {string[]} ids @param {number} timeoutSec
 */
export async function waitJobs(ids, timeoutSec = 600) {
  const real = ids.map(resolveId);
  const end = Date.now() + timeoutSec * 1000;
  for (;;) {
    const jobs = real.map(loadJob);
    const open = jobs.filter((j) => holdsSlot(j.status));
    if (!open.length) return { jobs, timedOut: false };
    if (Date.now() >= end) return { jobs, timedOut: true };
    await sleep(150);
  }
}

/**
 * Ask the supervisor of a job to stop, by a file in the job folder.
 * The request is written in every state that has no final status. The supervisor
 * of that turn ends its own child tree when it sees it, also when it wakes late.
 * Foreman never signals a pid from a job record.
 * @param {string} idText
 */
export async function stopJob(idText, opts = {}) {
  const id = resolveId(idText);
  const dir = jobDir(id);
  const job = loadJob(id);
  if (FINAL.has(job.status)) { // a background session stays open after its turn
    stopSessionOf(job);
    if (!job.bgId || sessionClosed(id)) return job;
    if (opts.force) { markClosed(dir); return { ...job, note: `Foreman counts the session ${job.bgId} as closed now, because you said so.` }; }
    return { ...job, note: `The session ${job.bgId} did not close, and it can still work. Run: claude stop ${job.bgId}. When it is gone, run: foreman stop ${id} --force` };
  }
  const turn = job.turn || 1;
  if (opts.force && (job.status === 'running' || job.status === 'starting')) {
    throw new Error(`The job ${id} still answers, so --force is refused. Run: foreman stop ${id} without --force.`);
  }
  requestStop(id);
  const end = Date.now() + stopWaitMs();
  while (Date.now() < end) {
    const j = loadJob(id);
    if (FINAL.has(j.status)) return j;
    await sleep(100);
  }
  const j = loadJob(id);
  if (FINAL.has(j.status)) return j;
  if (opts.force) {
    // The heartbeat stayed stale for the whole wait. The person ends the job: the slot is free.
    if (j.status === 'running' || j.status === 'starting') return { ...j, note: `The job ${id} woke while Foreman waited, and it ends by its stop request.` };
    fs.writeFileSync(path.join(dir, `gone.${turn}`), String(Date.now()), { mode: 0o600 });
    stopSessionOf(j); // its supervisor cannot do it
    const open = Boolean(j.bgId) && !sessionClosed(id);
    if (open) markClosed(dir); // else its task waits for ever, for example after a restart of the PC
    return { ...loadJob(id), note: `The job ${id} is marked gone and its slot is free. If its supervisor wakes, it ends by its stop request.${open ? ` The session ${j.bgId} did not answer claude stop, and Foreman counts it as closed now. If it still works, run: claude stop ${j.bgId}` : ''}` };
  }
  return { ...j, note: `The stop request for job ${id} is saved, and the job stops when it wakes. Run: foreman stop ${id} --force to free its slot now.` };
}

/**
 * Write the stop request of the current turn of a job, and do not wait. The
 * supervisor of that turn reads it. Returns false for a job that has ended.
 * @param {string} id a full job id
 */
export function requestStop(id) {
  const job = loadJob(id);
  if (FINAL.has(job.status)) return false;
  fs.writeFileSync(path.join(jobDir(id), `stop.${job.turn || 1}.req`), String(Date.now()), { mode: 0o600 });
  return true;
}

export async function stopAll() {
  const out = [];
  for (const j of listJobs()) out.push(await stopJob(j.id));
  for (const j of listJobs({ all: true })) if (FINAL.has(j.status)) stopSessionOf(j);
  return out;
}

/** The report of `foreman agents`. Runs only version and status commands. */
export function agentsReport() {
  const { adapters, problems } = allAdapters();
  const rows = adapters.map((a) => {
    const name = a.programs.find((p) => findProgram(p)) || a.programs[0];
    const path_ = findProgram(name);
    let version = null;
    let signedIn = 'unknown';
    if (path_) {
      const v = runShort(path_, a.versionArgs);
      version = v.ok ? (v.stdout.split(/\r?\n/).find((l) => l.trim()) || '').trim().slice(0, 80) : null;
      if (a.status) {
        const s = runShort(path_, a.status.args);
        const r = s.ok ? a.status.loggedIn(s.stdout, s.code) : null;
        signedIn = r === true ? 'yes' : r === false ? 'no' : 'unknown';
      }
    }
    return {
      id: a.id, label: a.label, found: Boolean(path_), path: path_, version, signedIn,
      can: { start: Boolean(a.start), message: Boolean(a.resume), stop: true },
      proof: a.proof, source: a.source, notes: a.notes, custom: Boolean(a.custom),
      ...(path_ ? cliFacts(a.id, path_) : {}),
    };
  });
  return { agents: rows, problems };
}
