// @ts-check
/**
 * The job runner: start, list, read, wait, tell and stop.
 * A job is a folder. State moves only through files in it.
 */
import fs from 'node:fs';
import path from 'node:path';
import crypto from 'node:crypto';
import { spawn } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { getAdapter, allAdapters, expand } from './adapters.mjs';
import { findProgram, launchable, runShort } from './resolve.mjs';
import { requireAllowed, requirePlainValue, validSessionId } from './safety.mjs';
import { allowedFolders, jobDir, listJobIds, newJobId, readJson, resolveId, settings, staleMs, withLock, writeJson, writeFileAtomic } from './store.mjs';

const SUPERVISOR = path.join(path.dirname(fileURLToPath(import.meta.url)), 'supervisor.mjs');
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

/**
 * Does the supervisor of this job live? It does when its heartbeat file is fresh.
 * A pid is never used for this: a dead job's pid may belong to another process now.
 * A job that has just started has a grace period before its first heartbeat.
 */
export function supervisorLives(dir, job) {
  try {
    return Date.now() - fs.statSync(path.join(dir, 'heartbeat')).mtimeMs < staleMs();
  } catch {
    return Date.now() - Date.parse(job.turnStartedAt || job.startedAt) < 15000;
  }
}

/** Read job.json, and mark a job whose supervisor is gone as lost. */
export function loadJob(id) {
  const dir = jobDir(id);
  const job = readJson(path.join(dir, 'job.json'), null);
  if (!job) throw new Error(`The job "${id}" has no state. Remove its folder or start a new job.`);
  if ((job.status === 'running' || job.status === 'starting') && !supervisorLives(dir, job)) {
    const fresh = readJson(path.join(dir, 'job.json'), job);
    if (fresh.status === 'running' || fresh.status === 'starting') {
      const stopped = fs.existsSync(path.join(dir, 'stop.req'));
      const patch = { status: stopped ? 'stopped' : 'lost', endedAt: new Date().toISOString() };
      writeJson(path.join(dir, 'job.json'), { ...fresh, ...patch });
      return { ...fresh, ...patch };
    }
    return fresh;
  }
  return job;
}

/** Jobs that count against the running limit. */
export function runningCount() {
  return listJobIds().filter((id) => { try { const s = loadJob(id).status; return s === 'running' || s === 'starting'; } catch { return false; } }).length;
}

/** Spawn one supervisor for one turn. Returns at once. */
function launchTurn(id, job, adapter, launch, vars) {
  const dir = jobDir(id);
  const program = findProgram(adapter.programs.find((p) => findProgram(p)) || adapter.programs[0]);
  if (!program) throw new Error(`The program for "${adapter.id}" is not installed. Run: foreman agents`);
  const { command, prefix } = launchable(program);
  const args = [...prefix, ...expand(launch.args, vars)];
  const cfg = settings();
  writeFileAtomic(path.join(dir, 'spec.json'), JSON.stringify({
    agent: adapter.id, command, args, cwd: job.folder, stdin: launch.stdin ? vars.job : '', session: vars.session || null,
    limits: { maxLogBytes: cfg.maxLogBytes, maxLineBytes: cfg.maxLineBytes },
  }));
  for (const f of ['stop.req', 'heartbeat']) { try { fs.unlinkSync(path.join(dir, f)); } catch { /* none */ } }
  const child = spawn(process.execPath, [SUPERVISOR, dir], { detached: true, stdio: 'ignore', windowsHide: true, shell: false, cwd: dir });
  child.unref();
}

/** Refuse when the running limit is reached. Call it inside the lock. */
function checkLimit() {
  const cap = settings().maxRunning;
  const n = runningCount();
  // A pause for the race test only. It makes the window of an unlocked check wide.
  if (process.env.FOREMAN_TEST_PAUSE_MS) Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, Number(process.env.FOREMAN_TEST_PAUSE_MS));
  if (n >= cap) throw new Error(`${cap} jobs are already running, which is the limit. Wait for one or run: foreman stop <id>`);
}

/**
 * Start a job. Returns the job at once.
 * @param {{agent:string,folder:string,job:string,name?:string,model?:string,task?:string|number}} o
 */
export function startJob(o) {
  const adapter = getAdapter(o.agent);
  if (!adapter.start) throw new Error(`The agent "${o.agent}" cannot start a job. Run: foreman agents`);
  requirePlainValue('model', o.model);
  requirePlainValue('name', o.name);
  if (!o.job || !String(o.job).trim()) throw new Error('The job text is empty. Give it with --job "text", or on stdin.');
  const real = requireAllowed(o.folder, allowedFolders());
  const session = adapter.newSessionId ? crypto.randomUUID() : undefined;
  // The count and the new record are one step. Two starts at once cannot both pass the limit.
  const { id, job } = withLock(() => {
    checkLimit();
    const id = newJobId();
    fs.mkdirSync(jobDir(id), { mode: 0o700 });
    const job = {
      id, agent: adapter.id, name: o.name || null, model: o.model || null, task: o.task != null ? String(o.task) : null,
      folder: real, status: 'starting', turn: 1, sessionId: session || null, startedAt: new Date().toISOString(), turnStartedAt: new Date().toISOString(),
    };
    writeJson(path.join(jobDir(id), 'job.json'), job);
    return { id, job };
  });
  const dir = jobDir(id);
  try {
    launchTurn(id, job, adapter, adapter.start, { job: o.job, folder: real, model: o.model, session });
  } catch (e) {
    writeJson(path.join(dir, 'job.json'), { ...job, status: 'failed', endedAt: new Date().toISOString() });
    throw e;
  }
  return job;
}

/** Send a follow-up turn into the same conversation. */
export function tellJob(idText, text) {
  const id = resolveId(idText);
  const first = loadJob(id);
  const adapter = getAdapter(first.agent);
  if (!adapter.resume) throw new Error(`The agent "${first.agent}" cannot continue a conversation. Start a new job instead.`);
  if (!text || !String(text).trim()) throw new Error('The follow-up text is empty. Give the text after the job id.');
  const next = withLock(() => {
    const job = loadJob(id);
    if (job.status === 'running' || job.status === 'starting') throw new Error(`The job ${id} is still running. Run: foreman wait ${id}, then tell it again.`);
    if (!job.sessionId) throw new Error(`The job ${id} has no session id to resume. Start a new job instead.`);
    if (!validSessionId(job.sessionId)) throw new Error(`The job ${id} has a session id that is not a valid session id. Start a new job instead.`);
    requireAllowed(job.folder, allowedFolders());
    checkLimit();
    const n = { ...job, status: 'starting', turn: (job.turn || 1) + 1, turnStartedAt: new Date().toISOString(), supervisorPid: undefined, childPid: undefined, endedAt: undefined };
    writeJson(path.join(jobDir(id), 'job.json'), n);
    return n;
  });
  fs.appendFileSync(path.join(jobDir(id), 'out.log'), `\n--- turn ${next.turn} ---\n`, { mode: 0o600 });
  launchTurn(id, next, adapter, adapter.resume, { job: text, folder: next.folder, model: next.model || undefined, session: next.sessionId });
  return next;
}

/** @param {{all?:boolean}} [o] */
export function listJobs(o = {}) {
  const jobs = [];
  for (const id of listJobIds()) {
    try {
      const j = loadJob(id);
      if (o.all || j.status === 'running' || j.status === 'starting') jobs.push(j);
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
  return { job, result: job.status === 'running' || job.status === 'starting' ? null : result, lines: tailLines(path.join(jobDir(id), 'out.log'), tail) };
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
    const open = jobs.filter((j) => j.status === 'running' || j.status === 'starting');
    if (!open.length) return { jobs, timedOut: false };
    if (Date.now() >= end) return { jobs, timedOut: true };
    await sleep(150);
  }
}

/**
 * Ask the supervisor of a job to stop, by a file in the job folder.
 * The supervisor ends its own child tree. Foreman never signals a pid from a job record.
 * @param {string} idText
 */
export async function stopJob(idText) {
  const id = resolveId(idText);
  const dir = jobDir(id);
  const job = loadJob(id);
  if (job.status !== 'running' && job.status !== 'starting') {
    return job.status === 'lost' ? { ...job, note: `The job ${id} is not running, so it has no supervisor. Nothing was stopped.` } : job;
  }
  fs.writeFileSync(path.join(dir, 'stop.req'), String(Date.now()), { mode: 0o600 });
  const end = Date.now() + (Number(process.env.FOREMAN_STOP_WAIT_MS) || 15000);
  while (Date.now() < end) {
    const j = loadJob(id);
    if (j.status !== 'running' && j.status !== 'starting') return j;
    await sleep(100);
  }
  return { ...loadJob(id), note: `The job ${id} did not confirm the stop yet. Run: foreman stop ${id} again.` };
}

export async function stopAll() {
  const out = [];
  for (const j of listJobs()) out.push(await stopJob(j.id));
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
    };
  });
  return { agents: rows, problems };
}
