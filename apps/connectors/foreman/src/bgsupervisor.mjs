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
 * Usage: node bgsupervisor.mjs <job folder>      (spec.json is in that folder)
 */
import fs from 'node:fs';
import path from 'node:path';
import { spawn } from 'node:child_process';
import { readJson, writeJson, writeFileAtomic, testNumber } from './store.mjs';
import { MODE_ERROR, scrubEnv } from './safety.mjs';
import { endTree } from './tree.mjs';
import { bgIdOf, bgState, modeOf } from './bg.mjs';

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

const hbFile = path.join(dir, `heartbeat.${turn}`);
const stopFile = path.join(dir, `stop.${turn}.req`);
let ticks = 0;
const beat = () => { ticks += 1; try { fs.writeFileSync(hbFile, JSON.stringify({ turn, ticks }), { mode: 0o600 }); } catch { /* disk */ } };
beat();

let bgId = null;
let child = null;
let ended = false;
let ending = false;
const options = () => ({ cwd: spec.cwd, env: scrubEnv(process.env), shell: false, windowsHide: true });

/** `claude stop <id>`. It never throws, and it waits at most 20 seconds. */
function stopSession() {
  if (!bgId) return Promise.resolve();
  return new Promise((resolve) => {
    const timer = setTimeout(resolve, 20000);
    const done = () => { clearTimeout(timer); resolve(undefined); };
    try {
      const p = spawn(spec.command, [...spec.prefix, 'stop', bgId], { ...options(), stdio: 'ignore' });
      p.on('error', done);
      p.on('close', done);
    } catch { done(); }
  });
}

function finish(status, error, text = '', sessionId = null) {
  if (ended) return;
  ended = true;
  if (current()) {
    try { writeJson(path.join(dir, 'result.json'), { status, exitCode: status === 'done' ? 0 : -1, text, sessionId, error, limit: null, question: null }); } catch { /* disk */ }
  }
  if (text) emit(`${text}\n`);
  if (error) emit(`\n[error] ${error}\n`);
  update({ status, endedAt: new Date().toISOString(), sessionId });
  process.exit(0);
}

/** End the session first, and then the job. */
async function end(status, error) {
  if (ending || ended) return;
  ending = true;
  if (child && child.exitCode === null) endTree(child.pid);
  await stopSession();
  finish(status, error);
}

let started = Date.now();
let link = null;
let doneSeen = 0;
let sessionId = null;
function poll() {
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
  // A wider mode than the person gave must not run.
  const mode = modeOf(st.transcript);
  if (mode && (mode === 'bypassPermissions' || (spec.mode && mode !== spec.mode))) { end('failed', MODE_ERROR); return; }
  if (st.state === 'failed') { finish('failed', 'The background session failed.', st.result, sessionId); return; }
  if (st.state === 'stopped') { finish('stopped', null, st.result, sessionId); return; }
  // Two looks: a session that only starts can read as done for a moment.
  doneSeen = st.state === 'done' ? doneSeen + 1 : 0;
  if (doneSeen >= 2) finish('done', null, st.result, sessionId);
}

const beating = setInterval(() => {
  beat();
  if (fs.existsSync(stopFile)) end('stopped', null);
}, 250);
let polling = null;

/** The headless start of this same job. */
async function fallBack(reason) {
  clearInterval(beating);
  emit(`[note] ${reason}\n`);
  writeFileAtomic(path.join(dir, 'spec.json'), JSON.stringify(spec.fallback));
  update({ background: false });
  await import('./supervisor.mjs');
}

let out = '';
let err = '';
try {
  child = spawn(spec.command, spec.args, { ...options(), stdio: ['pipe', 'pipe', 'pipe'] });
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
  child.on('exit', (code) => setTimeout(() => {
    clearTimeout(limit);
    if (ending || ended) return;
    bgId = bgIdOf(out);
    if (bgId) {
      update({ bgId });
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
