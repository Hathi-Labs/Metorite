// @ts-check
/**
 * The background start of Claude Code with Remote Control (FORGE-STEER, task 6524,
 * metorite_forge.md §11.9). `claude -p` has no Remote Control, so a session that a
 * person can open and steer starts with `claude --bg`.
 *
 * This file uses no network. It reads the job state that Claude Code writes in its
 * own folder, `jobs/<id>/state.json`. No page of the vendor documents that file,
 * so each key can be missing, and then Foreman reads it as "not known".
 */
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { readJson, writeJson } from './store.mjs';

/** The id of a background session, as `claude --bg` prints it. */
export const BG_ID = /^[0-9a-f]{8}$/;
const BRIDGE = /^(?:cse|session)_([A-Za-z0-9]{8,64})$/;
/** How long an idle session of an ended job stays open for a person. */
export const IDLE_KEEP_MS = 12 * 3600 * 1000;
/** After this many failures of `claude stop`, the next tries are RETRY_STOP_MS apart. Foreman never reads a failure as closed. */
export const MAX_STOPS = 5;
export const RETRY_STOP_MS = 3600 * 1000;

// Two files in the folder of a job say how far the close of its session is:
// `stops` holds the count of the failed tries, and it means that somebody asked
// for the close. `closed` means that `claude stop` worked, or that a person said so.

const stopsFile = (dir) => path.join(dir, 'stops');
/** True when the session of this job folder is known to be closed. @param {string} dir */
export const isClosed = (dir) => fs.existsSync(path.join(dir, 'closed'));
/** True when somebody asked for the close, and it did not work yet. @param {string} dir */
export const closeWanted = (dir) => fs.existsSync(stopsFile(dir)) && !isClosed(dir);
/** How many times `claude stop` failed on a session that is not closed. @param {string} dir */
export const failedStops = (dir) => (closeWanted(dir) ? Number(readJson(stopsFile(dir), 0)) || 0 : 0);
/** May the watcher try a wanted close now? @param {string} dir @param {number} now */
export function stopDue(dir, now) {
  if (failedStops(dir) < MAX_STOPS) return true;
  try { return Math.abs(now - fs.statSync(stopsFile(dir)).mtimeMs) >= RETRY_STOP_MS; } catch { return true; }
}
/** Ask for the close of a session. The next tidy does it. @param {string} dir */
export function wantClose(dir) {
  try { if (!isClosed(dir) && !closeWanted(dir)) writeJson(stopsFile(dir), 0); } catch { /* disk */ }
}
/** Save that a session is closed. @param {string} dir */
export function markClosed(dir) {
  try { fs.writeFileSync(path.join(dir, 'closed'), '', { mode: 0o600 }); } catch { /* disk */ }
}
/** Save the end of one `claude stop`. A session that Claude Code itself calls stopped is closed. @param {string} dir @param {string} bgId @param {boolean} ok */
export function noteStop(dir, bgId, ok) {
  if (ok || bgState(bgId)?.state === 'stopped') { markClosed(dir); return; }
  try { writeJson(stopsFile(dir), failedStops(dir) + 1); } catch { /* disk */ }
}

/** The folder where Claude Code keeps its settings and its sign-in. */
export const claudeHome = (env = process.env) => env.CLAUDE_CONFIG_DIR || path.join(env.HOME || env.USERPROFILE || os.homedir(), '.claude');

/** The id in the line `backgrounded · <id> · <name>`, or null. @param {string} text */
export function bgIdOf(text) {
  const m = /backgrounded[^0-9a-f\n]+([0-9a-f]{8})(?![0-9a-f])/.exec(text);
  return m ? m[1] : null;
}

/** The link that opens the session in the Claude app, from a bridge id, or null. @param {unknown} v */
export function linkOf(v) {
  const m = typeof v === 'string' ? BRIDGE.exec(v) : null;
  return m ? `https://claude.ai/code/session_${m[1]}` : null;
}

/**
 * The state of one background session, or null when there is no readable file.
 * @param {string} id
 * `result` is the end of the answer, for the person of this machine. `answer` is the whole one, for the work log:
 * a cut can take the head off a key, and then no mask knows it (§23.5 H).
 * @returns {{state:string,link:string|null,result:string,answer:string,sessionId:string|null,transcript:string|null,changedAt:number|null}|null}
 */
export function bgState(id, env = process.env) {
  if (!BG_ID.test(id)) return null;
  let o;
  let changedAt = null;
  const file = path.join(claudeHome(env), 'jobs', id, 'state.json');
  try {
    o = JSON.parse(fs.readFileSync(file, 'utf8'));
    changedAt = fs.statSync(file).mtimeMs;
  } catch { return null; }
  if (!o || typeof o !== 'object') return null;
  const result = o.output && typeof o.output.result === 'string' ? o.output.result : '';
  return {
    state: typeof o.state === 'string' ? o.state : '',
    link: linkOf(o.bridgeSessionId),
    result: result.slice(-4000),
    answer: result,
    sessionId: typeof o.sessionId === 'string' ? o.sessionId : null,
    transcript: typeof o.linkScanPath === 'string' ? o.linkScanPath : null,
    changedAt,
  };
}

/** Each permission mode that the head of the transcript names. @param {string|null} file @returns {string[]} */
export function modesOf(file) {
  if (!file) return [];
  let head = '';
  try {
    const fd = fs.openSync(file, 'r');
    try {
      const buf = Buffer.alloc(256 * 1024);
      head = buf.subarray(0, fs.readSync(fd, buf, 0, buf.length, 0)).toString('utf8');
    } finally { fs.closeSync(fd); }
  } catch { return []; }
  return [...head.matchAll(/"permissionMode":"([A-Za-z]+)"/g)].map((m) => m[1]);
}

/**
 * The name of a session: the task number and a short title. It is one argument of
 * `claude`, so it holds no line break and it never starts with "-".
 * @param {unknown} number @param {unknown} title @param {string} fallback
 */
export function sessionName(number, title, fallback) {
  const clean = (typeof title === 'string' ? title : '').replace(/[^\p{L}\p{N} ._,()#/:-]/gu, ' ').replace(/\s+/g, ' ').trim().slice(0, 60);
  const n = Number.isInteger(number) && Number(number) > 0 ? `${number} · ` : '';
  const name = `${n}${clean}`.trim().replace(/^-+/, '');
  return name || fallback;
}

/** `v***@example.com` for an address, or null. The full address never leaves this machine. @param {unknown} email */
export function maskEmail(email) {
  if (typeof email !== 'string') return null;
  const at = email.lastIndexOf('@');
  const first = [...email.slice(0, at)][0];
  const domain = email.slice(at + 1).trim().toLowerCase();
  if (at < 1 || !first || !/^[A-Za-z0-9._%+-]$/.test(first) || !/^[a-z0-9](?:[a-z0-9.-]{0,251}[a-z0-9])?$/.test(domain)) return null;
  return `${first.toLowerCase()}***@${domain}`;
}
