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

const MIN = 60 * 1000;
/** Two looks are at least this far apart. It is also the first wait after a failed look. */
export const GAP_MS = 10 * MIN;
export const DAY_MS = 24 * 60 * MIN;

/**
 * `floor` is the highest version that this machine verified, and `date` is the newest date. `refused` holds each version
 * that came back to the old one. `ready` says that `app.new` holds a checked program. `failures` counts the failed
 * looks in a row, at any step. `nextTry` is null when the last look was good. All times are in milliseconds.
 * @typedef {{v:1,floor:string|null,date:string|null,refused:string[],phase:'none'|'ready'|'trial',lastLook:number|null,lastHint:string|null,failures:number,nextTry:number|null}} State
 */

/** @type {State} */
const FIRST = { v: 1, floor: null, date: null, refused: [], phase: 'none', lastLook: null, lastHint: null, failures: 0, nextTry: null };

/** The folders and files of an update. It throws with no base folder. @param {string} base */
export function places(base) {
  if (typeof base !== 'string' || !path.isAbsolute(base)) throw new Error('An update of Foreman needs the folder that holds its program.');
  const dir = path.join(base, 'update');
  return { app: path.join(base, 'app'), next: path.join(base, 'app.new'), dir, state: path.join(dir, 'state.json'), manifest: path.join(dir, 'update.json'), signature: path.join(dir, 'update.json.sig') };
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

/** The wait before the next try: 10 minutes, then two times as long at each failure, to 24 hours at most. @param {number} failures */
export const waitMs = (failures) => Math.min(DAY_MS, GAP_MS * 2 ** Math.min(Math.max(0, failures - 1), 10));

/**
 * Is it time to look? `hint` is a version above our own, or null. A time that a wrong clock wrote does not count for more
 * than its wait.
 * @param {State} s @param {string|null} hint @param {number} now
 */
export function due(s, hint, now) {
  if (s.phase === 'trial') return false;
  const since = s.lastLook === null ? Infinity : Math.abs(now - s.lastLook);
  if (since < GAP_MS) return false;
  if (s.nextTry !== null) return s.nextTry <= now || s.nextTry - now > DAY_MS;
  return since >= DAY_MS || (hint !== null && hint !== s.lastHint);
}
