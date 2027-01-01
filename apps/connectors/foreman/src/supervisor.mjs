// @ts-check
/**
 * One supervisor per job turn. `foreman start` spawns it detached, so it
 * outlives the caller. It owns the child CLI and writes three things into the
 * job folder: job.json (state), out.log (readable text) and result.json (the
 * short result). It talks to nothing else. A stop request is a file.
 *
 * Usage: node supervisor.mjs <job folder>      (spec.json is in that folder)
 */
import fs from 'node:fs';
import path from 'node:path';
import { spawn } from 'node:child_process';
import { StringDecoder } from 'node:string_decoder';
import { readJson, writeJson, testOn } from './store.mjs';
import { getAdapter } from './adapters.mjs';
import { MODE_ERROR, scrubEnv, validSessionId } from './safety.mjs';
import { endTree, makeStopper } from './tree.mjs';

// bgsupervisor.mjs loads this file at its start, and it can need it hours later (§22.5 U20).
await /** @type {any} */ (globalThis)[Symbol.for('foreman.headless')];

const dir = process.argv[2];
const spec = readJson(path.join(dir, 'spec.json'), null);
if (!dir || !spec) process.exit(2);

const jobFile = path.join(dir, 'job.json');
const outFile = path.join(dir, 'out.log');
const resultFile = path.join(dir, 'result.json');
const errFile = path.join(dir, 'err.log');
const turn = spec.turn;
/** Write job.json only while this turn is the current turn. An old turn that wakes late writes nothing. */
const current = () => { const j = readJson(jobFile, null); return j === null || j.turn === turn; };
const update = (patch) => { if (current()) writeJson(jobFile, { ...(readJson(jobFile, {}) || {}), turn, ...patch }); };

/** A test can make a write fail, to prove that the retry works. Only with FOREMAN_TEST=1. */
function hook(name) {
  if (!testOn()) return;
  const f = path.join(dir, `fail.${turn}.${name}`);
  let n = 0;
  try { n = Number(fs.readFileSync(f, 'utf8')); } catch { return; }
  if (n > 0) { fs.writeFileSync(f, String(n - 1)); throw Object.assign(new Error('test failure'), { code: 'EIO' }); }
}
const pauseMs = (ms) => Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, ms);
/** Try a write a few times. Returns true when it worked. A failure never throws. */
function retry(fn) {
  for (let i = 0; i < 4; i++) {
    try { fn(); return true; } catch { pauseMs(100); }
  }
  return false;
}

// Output of an old turn must not land after the marker of a newer turn.
let superseded = false;
let checkedAt = 0;
function isCurrentTurn() {
  if (superseded) return false;
  if (Date.now() - checkedAt > 300) {
    checkedAt = Date.now();
    const j = readJson(jobFile, null);
    if (j !== null && j.turn !== turn) superseded = true;
  }
  return !superseded;
}

const adapter = getAdapter(spec.agent);
const { maxLogBytes, maxLineBytes } = spec.limits;

let written = 0;
let truncated = false;
/** Append to out.log until the cap, then keep draining and drop. */
function emit(text) {
  if (truncated || !isCurrentTurn()) return;
  try { emitWrite(text); } catch { /* a failed log write never stops the job */ }
}
function emitWrite(text) {
  hook('log');
  const buf = Buffer.from(text);
  if (written + buf.length > maxLogBytes) {
    const room = Math.max(0, maxLogBytes - written);
    fs.appendFileSync(outFile, buf.subarray(0, room), { mode: 0o600 });
    fs.appendFileSync(outFile, '\n[output cut: the log reached its size limit]\n');
    truncated = true;
    return;
  }
  fs.appendFileSync(outFile, buf, { mode: 0o600 });
  written += buf.length;
}

const res = { sessionId: validSessionId(spec.session) ? spec.session : null, text: '', error: null, limit: null, limitReset: null, question: null, done: false, tooOld: null };
let midChunk = false;
let wrongMode = false;
/** @param {import('./adapters.mjs').Event} ev */
function onEvent(ev) {
  // The agent says in which mode it started. A narrower one can do nothing, and a wider one must not run: end it.
  if (ev.mode && (ev.mode === 'bypassPermissions' || (spec.mode && ev.mode !== spec.mode))) { res.error = MODE_ERROR; wrongMode = true; emit(`\n[error] ${MODE_ERROR}\n`); killChildTree(); return; }
  if (wrongMode) return;
  if (validSessionId(ev.sessionId)) res.sessionId = ev.sessionId;
  if (ev.limit) res.limit = ev.limit;
  if (ev.tooOld) res.tooOld = ev.tooOld;
  if (ev.limitReset) res.limitReset = ev.limitReset; // the last line that names one wins
  if (ev.question) { res.question = ev.question; emit(`\n[question] ${ev.question}\n`); }
  if (ev.error) { res.error = ev.error; emit(`\n[error] ${ev.error}\n`); }
  if (ev.text) {
    // A final text that repeats what we already wrote is not written twice.
    const dup = ev.done && res.text.trim() === ev.text.trim();
    if (!dup) {
      if (ev.chunk) { emit(ev.text); midChunk = true; res.text = (res.text + ev.text).slice(-4000); }
      else { emit((midChunk ? '\n' : '') + ev.text + '\n'); midChunk = false; res.text = ev.text.slice(-4000); }
    } else if (ev.done) res.text = ev.text.slice(-4000);
  }
  if (ev.done) res.done = true;
}

let lineBuf = '';
let dropping = false;
const decoder = new StringDecoder('utf8');
function onLine(line) {
  let ev = null;
  try { ev = adapter.parse(line.replace(/\r$/, '')); } catch { ev = null; }
  if (ev) onEvent(ev);
}
function onData(chunk) {
  lineBuf += decoder.write(chunk);
  let i;
  while ((i = lineBuf.indexOf('\n')) >= 0) {
    const line = lineBuf.slice(0, i);
    lineBuf = lineBuf.slice(i + 1);
    if (dropping) dropping = false; else onLine(line);
  }
  // A line with no end is cut at the cap, and its rest is dropped.
  if (lineBuf.length > maxLineBytes) { if (!dropping) onLine(lineBuf.slice(0, maxLineBytes)); dropping = true; lineBuf = ''; }
}

let errTail = '';
let errKept = ''; // what err.log holds
let errWritten = 0;
function onErr(chunk) {
  const s = chunk.toString('utf8');
  errTail = (errTail + s).slice(-2000);
  if (errWritten < 64 * 1024) { errKept += s.slice(0, 64 * 1024 - errWritten); try { fs.appendFileSync(errFile, s.slice(0, 64 * 1024 - errWritten), { mode: 0o600 }); } catch { /* disk */ } errWritten += s.length; }
}

/** @param {string} text */
const tooOldIn = (text) => { try { return adapter.tooOld?.(text) ?? null; } catch { return null; } };

let ended = false;
function finish(code, spawnError) {
  if (ended) return;
  ended = true;
  if (lineBuf && !dropping) onLine(lineBuf);
  const stopped = fs.existsSync(stopFile);
  // A polite stop: what is left of the tree of the child ends now (FORGE-7).
  // The child has exited, so Windows ends nothing here (endAfterExit).
  stopper.afterExit(child || null);
  let status = 'done';
  let error = res.error;
  if (spawnError) { status = 'failed'; error = spawnError; }
  else if (stopped) status = 'stopped';
  else if (code !== 0 || res.error) {
    status = 'failed';
    error = error || (errTail.trim().split(/\r?\n/).pop() || '').slice(0, 300) || `The agent ended with exit code ${code}.`;
  }
  // The CLI is too old (§20.8): its own error says so, and never the text of the agent. A usage limit wins.
  // The note stays over the next turn of this job, so only a good end or another version ends the mark.
  const old = status === 'failed' && !spawnError && !wrongMode && !res.limit ? res.tooOld || tooOldIn(errKept) || tooOldIn(errTail) : null;
  // Each part has its own retry. A failed result.json does not stop job.json.
  if (current()) {
    retry(() => { hook('result'); writeJson(resultFile, { status, exitCode: code, text: res.text, sessionId: res.sessionId, error, limit: res.limit, limitReset: res.limitReset, question: res.question }); });
  }
  retry(() => { hook('job'); update({ status, endedAt: new Date().toISOString(), exitCode: code, sessionId: res.sessionId, ...(old ? { tooOld: { ...old, at: new Date().toISOString() } } : {}) }); });
  process.exit(0);
}

/** End the child and everything below it. The child is ours, so its pid is safe to use. */
function killChildTree() {
  if (!child || child.exitCode !== null) return;
  endTree(child.pid);
}

/**
 * A stop request. A job of the sync loop (FORGE-7) names `politeMs`: the
 * child gets a polite end first, and the whole tree ends after that time
 * (metorite_forge.md §4.7). Any other job ends at once, as before.
 */
const stopper = makeStopper({ politeMs: spec.politeMs });
function onStop() {
  const step = stopper.step(child ? { pid: child.pid, alive: child.exitCode === null && child.signalCode === null } : null);
  if (step === 'now') { killChildTree(); setTimeout(() => finish(-1), 2000).unref(); }
  else if (step === 'hard') setTimeout(() => finish(-1), 2000).unref();
}

// The heartbeat tells `foreman` that this supervisor lives. The stop request is a file.
// Both files carry the turn number, so a turn obeys only its own stop request.
const hbFile = path.join(dir, `heartbeat.${turn}`);
const stopFile = path.join(dir, `stop.${turn}.req`);
const pauseFile = path.join(dir, `pause.${turn}`);
let ticks = 0;
const beat = () => { ticks += 1; try { fs.writeFileSync(hbFile, JSON.stringify({ turn, ticks }), { mode: 0o600 }); } catch { /* disk */ } };
beat();
setInterval(() => {
  // A test can pause the supervisor, as a sleeping PC would. It works only with FOREMAN_TEST=1.
  if (testOn() && fs.existsSync(pauseFile)) {
    const ms = Number(fs.readFileSync(pauseFile, 'utf8')) || 0;
    try { fs.unlinkSync(pauseFile); } catch { /* gone */ }
    Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, ms);
  }
  beat(); // first thing on waking: show that we live
  if (fs.existsSync(stopFile)) onStop();
}, 250);

let child;
try {
  child = spawn(spec.command, spec.args, {
    cwd: spec.cwd, env: scrubEnv(process.env), stdio: ['pipe', 'pipe', 'pipe'], shell: false,
    windowsHide: true, detached: process.platform !== 'win32',
  });
} catch (e) {
  finish(-1, `The agent program could not start: ${e.code || 'error'}. Run: foreman agents`);
}
if (child) {
  update({ status: 'running', turn, supervisorPid: process.pid, childPid: child.pid, turnStartedAt: new Date().toISOString() });
  child.on('error', (e) => finish(-1, `The agent program could not start: ${e.code || 'error'}. Run: foreman agents`));
  child.stdout.on('data', onData);
  child.stderr.on('data', onErr);
  child.stdin.on('error', () => {});
  child.stdin.end(spec.stdin ? spec.stdin : undefined);
  child.on('close', (code) => finish(code ?? -1));
  // A grandchild can hold the pipes open. Wait a moment after exit, then end.
  child.on('exit', (code) => setTimeout(() => finish(code ?? -1), 500).unref());
}
