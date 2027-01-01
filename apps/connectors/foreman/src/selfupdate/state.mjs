// @ts-check
/**
 * What this machine knows of the updates of Foreman (APP-4c-1, metorite_forge.md §22.5, U12, U13, U15 and U18).
 *
 * It lives in `update/state.json` beside `app`, and never in a Foreman home. No function here has a default for the base
 * folder: the caller names it, so a test cannot reach the Foreman of a person.
 */
import fs from 'node:fs';
import path from 'node:path';
import { writeJson } from '../store.mjs';
import { compareVersions } from './check.mjs';
import { json, nextSwap, nextWait, there } from './guard.mjs';

const MIN = 60 * 1000;
/** Two looks are at least this far apart. It is also the first wait after a failed look. */
export const GAP_MS = 10 * MIN;
export const DAY_MS = 24 * 60 * MIN;

/**
 * `floor` is the highest version that this machine verified, and `date` is the newest date. `refused` holds each version
 * that came back to the old one. `ready` says that `app.new` holds a checked program. `failures` counts the failed
 * looks in a row, at any step. `nextTry` is null when the last look was good. All times are in milliseconds.
 * `waits` is the time since when a ready program waits for a quiet moment. `returns` counts the returns of one version
 * that did not refuse it. `trial` is the last trial, also after its end. `count` and `screen` are the work that the
 * watcher does after it. `by` is the old watcher: a process id and a start time. `at` is the time of the swap, and `home`
 * and `limit` are for a new guard. `swaps` is the wait of the swap alone: a good look does not clear it (U20). `boot` is
 * the start of the PC of the old watcher, and `backAt` the time of a return. `pressed` is the last "Update now" that a
 * look took, and `pressUsed` the last one that the swap took (U26). `last` is the answer of the last look, for the window.
 * @typedef {{id:string,version:string,from:string,by:string,at:number,home:string,limit:number,service:string,outcome:null|'proven'|'back'|'stays'|'closed',why?:string,refuse?:boolean,count?:boolean,screen?:boolean,hung?:string|null,boot?:string,backAt?:number}} Trial
 * @typedef {{v:1,floor:string|null,date:string|null,refused:string[],phase:'none'|'ready'|'trial',lastLook:number|null,lastHint:string|null,failures:number,nextTry:number|null,waits?:number|null,returns?:{version:string,n:number}|null,swaps?:{version:string,n:number,next:number}|null,pressed?:number|null,pressUsed?:number|null,last?:{why:string,version:string|null}|null,trial?:Trial|null}} State
 */

/** @type {State} */
const FIRST = { v: 1, floor: null, date: null, refused: [], phase: 'none', lastLook: null, lastHint: null, failures: 0, nextTry: null };

/** The folders and files of an update. It throws with no base folder. @param {string} base */
export function places(base) {
  if (typeof base !== 'string' || !path.isAbsolute(base)) throw new Error('An update of Foreman needs the folder that holds its program.');
  const dir = path.join(base, 'update');
  return { app: path.join(base, 'app'), next: path.join(base, 'app.new'), old: path.join(base, 'app.old'), dir, lock: path.join(dir, 'lock'), guard: path.join(dir, 'guard'), proof: path.join(dir, 'proof.json'), state: path.join(dir, 'state.json'), manifest: path.join(dir, 'update.json'), signature: path.join(dir, 'update.json.sig'), press: path.join(dir, 'press.json') };
}

/** @param {unknown} v */
const isVersion = (v) => { try { compareVersions(/** @type {string} */ (v), /** @type {string} */ (v)); return true; } catch { return false; } };
/** @param {unknown} v */
const isTime = (v) => v === null || (Number.isFinite(v) && Math.abs(/** @type {number} */ (v)) <= 8.64e15);
/** A key that a later Foreman added is no fault. @param {any} s */
const good = (s) => Boolean(s) && typeof s === 'object' && !Array.isArray(s) && s.v === 1
  && (s.floor === null || isVersion(s.floor)) && (s.date === null || (typeof s.date === 'string' && !Number.isNaN(Date.parse(s.date))))
  && Array.isArray(s.refused) && s.refused.every(isVersion) && ['none', 'ready', 'trial'].includes(s.phase)
  && isTime(s.lastLook) && (s.lastHint === null || isVersion(s.lastHint)) && Number.isInteger(s.failures) && s.failures >= 0 && isTime(s.nextTry);

/** The state. No file is a first start. Null: the file is there and does not read, so updates are off. @param {string} base @returns {State|null} */
export function readState(base) {
  const file = places(base).state;
  let text;
  try { text = fs.readFileSync(file, 'utf8'); } catch (e) { return /** @type {any} */ (e).code === 'ENOENT' ? { ...FIRST } : null; }
  try { const s = JSON.parse(text); return good(s) ? s : null; } catch { return null; }
}

/**
 * The one write of the state. It keeps each key that it does not know. `was` is a read of this same moment, and never one
 * from before a request. An error goes to the caller, and the update stops.
 * @param {string} base @param {State} was @param {Partial<State>} change @returns {State}
 */
export function saveState(base, was, change) {
  const at = places(base);
  const next = { ...was, ...change };
  fs.mkdirSync(at.dir, { recursive: true, mode: 0o700 });
  writeJson(at.state, next);
  return next;
}

/** The time of the last "Update now" of a person, or null. It has its own file, because only the watcher writes the state (U15). @param {string} base @returns {number|null} */
export const readPress = (base) => { const p = json(places(base).press); return p?.v === 1 && Number.isFinite(p.at) ? p.at : null; };

/** The wait before the next try: 10 minutes, then two times as long at each failure, to 24 hours at most. @param {number} failures */
export const waitMs = nextWait;

/** One more version that this machine never takes. @param {State} s @param {string} version */
export const refusedWith = (s, version) => [...new Set([...s.refused, version])];

/**
 * Close a trial that no guard ends any more. A saved outcome decides. With none, the version is not refused. U18 gives
 * the next look, and U20 the next swap. The caller holds `update/lock`. @param {string} base @param {State} s @param {number} [now]
 */
export function closeTrial(base, s, now = Date.now()) {
  const t = s.trial ?? null;
  return saveState(base, s, {
    phase: t?.outcome || !there(places(base).next) ? 'none' : 'ready', failures: s.failures + 1, nextTry: now + waitMs(s.failures + 1), ...(t ? { swaps: nextSwap(s, t.version) } : {}),
    ...(t?.outcome === 'back' && t.refuse ? { refused: refusedWith(s, t.version) } : {}), trial: t && { ...t, outcome: t.outcome ?? 'closed' },
  });
}

/**
 * Is it time to look? `hint` is a version above our own, or null. A time that a wrong clock wrote does not count for more
 * than its wait. A press of a person skips each wait, one time (U26).
 * @param {State} s @param {string|null} hint @param {number} now @param {number|null} [press]
 */
export function due(s, hint, now, press = null) {
  if (s.phase === 'trial') return false;
  if (press !== null && press !== s.pressed) return true;
  const since = s.lastLook === null ? Infinity : Math.abs(now - s.lastLook);
  if (since < GAP_MS) return false;
  if (s.nextTry !== null) return s.nextTry <= now || s.nextTry - now > DAY_MS;
  return since >= DAY_MS || (hint !== null && hint !== s.lastHint);
}
