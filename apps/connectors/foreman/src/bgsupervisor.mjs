// @ts-check
/**
 * The supervisor of a background job (FORGE-STEER, metorite_forge.md §11.9). It
 * starts `claude --bg`, which returns at once, and then it follows the state file
 * of the session. The job ends when the turn ends. The session stays open, so a
 * person can still open it and write to it. A stop request runs `claude stop`.
 *
 * Claude Code refuses `--bg` in a folder that a person did not trust. Then this
 * job falls back to the headless start of supervisor.mjs, with the same spec.
 *
 * The first turn of an order job has a work log (§23.5 H). transcript.mjs reads it, and worklog.mjs masks it.
 *
 * Usage: node bgsupervisor.mjs <job folder>      (spec.json is in that folder)
 */
import fs from 'node:fs';
import path from 'node:path';
import { spawn } from 'node:child_process';
import { readJson, writeJson, writeFileAtomic, testNumber } from './store.mjs';
import { MODE_ERROR, scrubEnv } from './safety.mjs';
import { endTree } from './tree.mjs';
import { bgIdOf, bgState, isClosed, modesOf, noteStop } from './bg.mjs';
import { newTranscript } from './transcript.mjs';
import { newCollector } from './worklog.mjs';

/** Loaded at the start: later, an update can have put the files of another version there. It waits for `go`. */
let go = (/** @type {any} */ _) => {};
/** @type {any} */ (globalThis)[Symbol.for('foreman.headless')] = new Promise((r) => { go = r; });
const headless = import('./supervisor.mjs');
headless.catch(() => {});

const dir = process.argv[2];
const spec = readJson(path.join(dir, 'spec.json'), null);
if (!dir || !spec) process.exit(2);

const jobFile = path.join(dir, 'job.json');
const turn = spec.turn;
const current = () => { const j = readJson(jobFile, null); return j === null || j.turn === turn; };
const update = (patch) => { try { if (current()) writeJson(jobFile, { ...(readJson(jobFile, {}) || {}), turn, ...patch }); } catch { /* disk */ } };
const emit = (text) => { try { fs.appendFileSync(path.join(dir, 'out.log'), text, { mode: 0o600 }); } catch { /* disk */ } };

const pollMs = testNumber('FOREMAN_BG_POLL_MS') ?? 2000;
/** The longest time with no state file. */
const silentMs = testNumber('FOREMAN_BG_SILENT_MS') ?? 90000;
/** A session that waits for a person this long gives its slot back. It stays open. */
const blockedMs = testNumber('FOREMAN_BG_BLOCKED_MS') ?? 10 * 60000;
/** A state file that no turn changed for this long belongs to a session that is stuck or gone. */
const stallMs = testNumber('FOREMAN_BG_STALL_MS') ?? 3 * 3600 * 1000;
const STATES = new Set(['working', 'blocked', 'done', 'failed', 'stopped']);

const hbFile = path.join(dir, `heartbeat.${turn}`);
const stopFile = path.join(dir, `stop.${turn}.req`);
let ticks = 0;
const beat = () => { ticks += 1; try { fs.writeFileSync(hbFile, JSON.stringify({ turn, ticks }), { mode: 0o600 }); } catch { /* disk */ } };
beat();

// The work log (§23.5 H): turn 1 of an order job only. A failure of the log never reaches the job.
/** It comes after the start answered. Before that, the headless start can still take this job, and it has a collector of its own. @type {ReturnType<typeof newCollector>|null} */
let log = null;
const transcript = spec.log && turn === 1 ? newTranscript({ since: Date.now(), take: (ev) => log?.take(ev?.said, ev?.steps) }) : null;
/** @param {(t:NonNullable<typeof transcript>)=>void} step */
function logStep(step) {
  try { if (transcript && current()) step(transcript); } catch { /* the log only */ }
}

let bgId = null;
let child = null;
let ended = false;
let ending = false;
let sessionId = null;
/** Resolves when `claude --bg` has ended, so its session id is known if it made one. */
let launched = Promise.resolve();
const options = () => ({ cwd: spec.cwd, env: scrubEnv(process.env), shell: false, windowsHide: true });

/** `claude stop <id>`. It never throws, and it waits at most 20 seconds. A failure is saved, so the watcher tries it again. */
function stopSession() {
  if (!bgId) return Promise.resolve();
  return new Promise((resolve) => {
    let p = null;
    let told = false;
    const done = (ok) => { if (told) return; told = true; clearTimeout(timer); noteStop(dir, String(bgId), ok); if (!isClosed(dir)) emit('\n[note] claude stop did not close the session, so it can still work. Foreman tries again.\n'); resolve(undefined); };
    const timer = setTimeout(() => { p?.kill(); done(false); }, 20000);
    try {
      p = spawn(spec.command, [...spec.prefix, 'stop', bgId], { ...options(), stdio: 'ignore' });
      p.on('error', () => done(false));
      p.on('close', (code) => done(code === 0));
    } catch { done(false); }
  });
}

/** `waited`: the turn did not end, it only waited too long for a person. Such an end proves nothing of the account (limits.mjs). */
function finish(status, error, text = '', waited = false) {
  if (ended) return;
  ended = true;
  if (current()) {
    try { writeJson(path.join(dir, 'result.json'), { status, exitCode: status === 'done' ? 0 : -1, text, sessionId, error, limit: null, question: null }); } catch { /* disk */ }
  }
  if (text) emit(`${text}\n`);
  if (error) emit(`\n[error] ${error}\n`);
  update({ status, endedAt: new Date().toISOString(), ...(sessionId ? { sessionId } : {}), ...(waited ? { waited } : {}) });
  // The end of the job is saved, so the last read of the log does not move it.
  logStep((t) => t.end(status === 'done' && !waited));
  logStep(() => log?.end());
  process.exit(0);
}

/** End the session first, and then the job. */
async function end(status, error) {
  if (ending || ended) return;
  ending = true;
  logStep((t) => t.close()); // what comes after this moment is not of the turn
  // A start that is still on its way can make a session after a kill. So wait
  // for its id, and end the start only when it does not answer.
  let late;
  await Promise.race([launched, new Promise((r) => { late = setTimeout(r, Math.min(silentMs, 30000)); })]);
  clearTimeout(late);
  if (child && child.exitCode === null) endTree(child.pid);
  if (!bgId) { bgId = bgIdOf(out); if (bgId) update({ bgId }); }
  if (bgId && !sessionId) sessionId = bgState(bgId)?.sessionId ?? null;
  await stopSession();
  finish(status, error);
}

let started = Date.now();
let link = null;
let doneSeen = 0;
let blockedAt = 0;
let knownAt = Date.now();
function poll() {
  if (ending || ended) return; // the stop says how the job ends
  if (fs.existsSync(stopFile)) { end('stopped', null); return; }
  const st = bgState(bgId);
  if (!st) {
    if (Date.now() - started > silentMs) end('failed', 'The background session did not show its state, so the job ended.');
    return;
  }
  started = Date.now();
  if (st.sessionId) sessionId = st.sessionId;
  if (st.link && st.link !== link) {
    link = st.link;
    update({ link, sessionId });
    emit(`[link] ${link}\n`);
  }
  // A wider mode than the person gave must not run. `default` asks for each act, and `plan` acts on nothing.
  const given = spec.mode || 'acceptEdits';
  if (modesOf(st.transcript).some((m) => m !== given && m !== 'default' && m !== 'plan')) { end('failed', MODE_ERROR); return; }
  logStep((t) => t.look(st));
  if (st.state === 'failed') { finish('failed', 'The background session failed.', st.result); return; }
  if (st.state === 'stopped') { finish('stopped', null, st.result); return; }
  if (STATES.has(st.state)) knownAt = Date.now();
  else if (Date.now() - knownAt > silentMs) { end('failed', 'The background session shows a state that Foreman does not know, so the job ended.'); return; }
  blockedAt = st.state === 'blocked' ? blockedAt || Date.now() : 0;
  if (blockedAt && Date.now() - blockedAt > blockedMs) { finish('done', null, st.result || 'The session waits for a person. Open it to answer.', true); return; }
  if (st.state === 'working' && st.changedAt && Date.now() - st.changedAt > stallMs) { end('failed', 'The background session did not move for a long time, so the job ended.'); return; }
  // Two looks: a session that only starts can read as done for a moment.
  doneSeen = st.state === 'done' ? doneSeen + 1 : 0;
  if (doneSeen >= 2) finish('done', null, st.result);
}

const beating = setInterval(() => {
  beat();
  if (log) logStep(() => log?.tick());
  if (fs.existsSync(stopFile)) end('stopped', null);
}, 250);
let polling = null;

/** The headless start of this same job. */
async function fallBack(reason) {
  clearInterval(beating);
  emit(`[note] ${reason}\n`);
  writeFileAtomic(path.join(dir, 'spec.json'), JSON.stringify(spec.fallback));
  update({ background: false });
  go(undefined);
  await headless;
}

let out = '';
let err = '';
try {
  child = spawn(spec.command, spec.args, { ...options(), stdio: ['pipe', 'pipe', 'pipe'], detached: process.platform !== 'win32' });
} catch (e) {
  finish('failed', `The agent program could not start: ${e.code || 'error'}. Run: foreman agents`);
}
if (child) {
  update({ status: 'running', supervisorPid: process.pid, turnStartedAt: new Date().toISOString() });
  child.stdout.on('data', (d) => { out = (out + d).slice(-8000); });
  child.stderr.on('data', (d) => { err = (err + d).slice(-8000); });
  child.stdin.on('error', () => {});
  child.stdin.end(spec.stdin || undefined);
  const limit = setTimeout(() => end('failed', 'The background start did not answer, so the job ended.'), silentMs);
  child.on('error', (e) => finish('failed', `The agent program could not start: ${e.code || 'error'}. Run: foreman agents`));
  let answered = () => {};
  launched = new Promise((r) => { answered = r; });
  child.on('exit', (code) => setTimeout(() => {
    answered(undefined);
    clearTimeout(limit);
    if (ending || ended) return;
    bgId = bgIdOf(out);
    if (bgId) {
      update({ bgId });
      logStep(() => { log = newCollector({ dir, log: spec.log, env: scrubEnv(process.env), folder: spec.cwd }); });
      started = Date.now();
      polling = setInterval(poll, pollMs);
      return;
    }
    if (spec.fallback && /not trusted/i.test(`${out}\n${err}`)) {
      fallBack('Claude Code does not trust this folder, so the session has no Remote Control. Run claude there one time and accept the question.');
      return;
    }
    finish('failed', (err.trim().split(/\r?\n/).pop() || '').slice(0, 300) || `The background start ended with exit code ${code}.`);
  }, 200));
}
