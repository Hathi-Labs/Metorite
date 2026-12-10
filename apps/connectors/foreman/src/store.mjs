// @ts-check
/**
 * State on disk. Home is ~/.metorite/foreman, or FOREMAN_HOME.
 * Every file is mode 0600 and every folder 0700. job.json changes by
 * temp file and rename, so a reader never sees half a file.
 */
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import crypto from 'node:crypto';
import { isInside, overlaps, realFolder, requireAllowed } from './safety.mjs';

export const DEFAULTS = { maxRunning: 4, maxLogBytes: 2 * 1024 * 1024, maxLineBytes: 256 * 1024 };

/** @returns {string} */
export function homeDir() {
  const dir = process.env.FOREMAN_HOME || path.join(os.homedir(), '.metorite', 'foreman');
  try {
    fs.mkdirSync(dir, { recursive: true, mode: 0o700 });
    if (!fs.statSync(dir).isDirectory()) throw new Error('not a folder');
  } catch {
    throw new Error(`The Foreman home "${dir}" is not a folder that Foreman can use. Set FOREMAN_HOME to a folder, or remove the file.`);
  }
  return dir;
}

/** Write a file with mode 0600, by temp file and rename. */
export function writeFileAtomic(file, text) {
  const tmp = `${file}.${process.pid}.${crypto.randomBytes(3).toString('hex')}.tmp`;
  fs.writeFileSync(tmp, text, { mode: 0o600 });
  for (let i = 0; ; i++) {
    try {
      fs.renameSync(tmp, file);
      return;
    } catch (e) {
      if (i >= 20 || !['EPERM', 'EBUSY', 'EACCES'].includes(e.code)) {
        try { fs.unlinkSync(tmp); } catch { /* ignore */ }
        throw e;
      }
      Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, 25);
    }
  }
}

/** Read a JSON file. Returns `fallback` when the file is missing or bad. */
export function readJson(file, fallback = null) {
  try {
    return JSON.parse(fs.readFileSync(file, 'utf8'));
  } catch {
    return fallback;
  }
}

export const writeJson = (file, value) => writeFileAtomic(file, JSON.stringify(value, null, 2) + '\n');

/** @returns {{maxRunning:number,maxLogBytes:number,maxLineBytes:number}} */
export function settings() {
  const saved = readJson(path.join(homeDir(), 'settings.json'), {}) || {};
  const out = { ...DEFAULTS };
  for (const k of Object.keys(DEFAULTS)) {
    if (Number.isInteger(saved[k]) && saved[k] > 0) out[k] = saved[k];
  }
  return out;
}

/** @param {string} key @param {string} value */
export function setSetting(key, value) {
  if (!(key in DEFAULTS)) throw new Error(`There is no setting "${key}". Use one of: ${Object.keys(DEFAULTS).join(', ')}.`);
  const n = Number(value);
  if (!Number.isInteger(n) || n < 1) throw new Error(`The value for ${key} must be a whole number above 0.`);
  const file = path.join(homeDir(), 'settings.json');
  writeJson(file, { ...(readJson(file, {}) || {}), [key]: n });
}

/** @returns {string[]} allowed real folders */
export function allowedFolders() {
  const list = readJson(path.join(homeDir(), 'allowed.json'), []);
  return Array.isArray(list) ? list.filter((x) => typeof x === 'string') : [];
}

const realHome = () => fs.realpathSync.native(homeDir());

/**
 * An agent may not work in a folder that holds the files of Foreman, or that lies
 * inside them. They are the list of allowed folders, the jobs and the sign-in.
 * @param {string} real a real path @returns {string}
 */
function clearOfHome(real) {
  const home = realHome();
  if (overlaps(real, home)) throw new Error(`Choose a project folder that does not hold "${home}" and is not inside it, because Foreman keeps its private files there.`);
  return real;
}

/**
 * The folder of a job: inside an allowed folder, and clear of the files of Foreman.
 * An allowed folder that holds those files, from before this rule, counts for nothing.
 * @param {string} folder @returns {string} the real path to run in
 */
export function jobFolder(folder) {
  const real = clearOfHome(realFolder(folder));
  const allowed = allowedFolders();
  const good = allowed.filter((a) => !overlaps(a, realHome()));
  const old = allowed.find((a) => isInside(a, real));
  if (old && !good.some((a) => isInside(a, real))) {
    throw new Error(`Run foreman disallow "${old}" and then foreman allow "${real}", because "${old}" holds the private files of Foreman.`);
  }
  return clearOfHome(requireAllowed(real, good));
}

/** @param {string} folder */
export function allowFolder(folder) {
  const real = clearOfHome(realFolder(folder));
  const list = allowedFolders();
  if (!list.includes(real)) list.push(real);
  writeJson(path.join(homeDir(), 'allowed.json'), list);
  return real;
}

/** @param {string} folder */
export function disallowFolder(folder) {
  let real;
  try { real = realFolder(folder); } catch { real = path.resolve(folder); }
  const list = allowedFolders();
  const next = list.filter((x) => x !== real && x !== path.resolve(folder));
  writeJson(path.join(homeDir(), 'allowed.json'), next);
  return { removed: next.length !== list.length, folder: real };
}

export const jobsDir = () => {
  const d = path.join(homeDir(), 'jobs');
  if (!fs.existsSync(d)) fs.mkdirSync(d, { recursive: true, mode: 0o700 });
  else if (!fs.statSync(d).isDirectory()) throw Object.assign(new Error('not a folder'), { code: 'ENOTDIR', path: d });
  return d;
};
export const jobDir = (id) => path.join(jobsDir(), id);

/** Make a new job folder. */
export function newJobId() {
  for (;;) {
    const id = crypto.randomBytes(4).toString('hex');
    if (!fs.existsSync(jobDir(id))) return id;
  }
}

/** Find a job id from a full id or a unique prefix. Throws one sentence. */
export function resolveId(text) {
  const ids = fs.existsSync(jobsDir()) ? fs.readdirSync(jobsDir()).filter((n) => /^[0-9a-f]{8}$/.test(n)) : [];
  const t = String(text || '');
  if (ids.includes(t)) return t;
  const hits = t ? ids.filter((i) => i.startsWith(t)) : [];
  if (hits.length === 1) return hits[0];
  if (hits.length > 1) throw new Error(`The id "${t}" matches more than one job. Give more characters.`);
  throw new Error(`There is no job "${t}". Run: foreman jobs --all`);
}

/** @returns {string[]} all job ids, oldest first */
export function listJobIds() {
  if (!fs.existsSync(jobsDir())) return [];
  return fs.readdirSync(jobsDir()).filter((n) => /^[0-9a-f]{8}$/.test(n));
}

/** The test variables work only when FOREMAN_TEST=1. A real run ignores them. */
export const testOn = () => process.env.FOREMAN_TEST === '1';
/** @param {string} name @param {number} dflt @param {number} lo @param {number} hi */
function tunable(name, dflt, lo, hi) {
  const v = Number(process.env[name]);
  return testOn() && Number.isFinite(v) && v > 0 ? Math.min(hi, Math.max(lo, v)) : dflt;
}
/** How old a heartbeat may be before the supervisor reads as not answering. */
export const staleMs = () => tunable('FOREMAN_STALE_MS', 10000, 1000, 600000);
/** How long a heartbeat may be stale before the job reads as lost. */
export const lostMs = () => tunable('FOREMAN_LOST_MS', 600000, 2000, 86400000);
/** How long `stop` waits for the supervisor to confirm. */
export const stopWaitMs = () => tunable('FOREMAN_STOP_WAIT_MS', 15000, 100, 120000);
const lockStaleMs = () => tunable('FOREMAN_LOCK_STALE_MS', 20000, 100, 120000);

const wait = (ms) => Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, ms);

/**
 * Take the lock. The lock is a folder made with mkdir, which is atomic, and it
 * holds an owner token. A stale lock is first renamed to a name that only this
 * process knows, so two takers cannot both remove it. Returns the token.
 * @returns {string}
 */
export function acquireLock() {
  const lock = path.join(homeDir(), 'lock');
  const token = crypto.randomBytes(8).toString('hex');
  const end = Date.now() + 30000;
  for (;;) {
    try {
      fs.mkdirSync(lock, { mode: 0o700 });
      fs.writeFileSync(path.join(lock, 'owner'), token, { mode: 0o600 });
      return token;
    } catch (e) {
      if (e.code !== 'EEXIST') throw e;
    }
    try {
      if (Date.now() - fs.statSync(lock).mtimeMs > lockStaleMs()) {
        const mine = `${lock}.stale.${token}`;
        fs.renameSync(lock, mine); // only one taker wins this rename
        fs.rmSync(mine, { recursive: true, force: true });
        continue;
      }
    } catch { continue; }
    if (Date.now() > end) throw new Error('Another Foreman command holds the lock. Wait a moment, then run the command again.');
    wait(25);
  }
}

/** Release the lock only when it still holds our token. @param {string} token */
export function releaseLock(token) {
  const lock = path.join(homeDir(), 'lock');
  try {
    if (fs.readFileSync(path.join(lock, 'owner'), 'utf8') !== token) return;
    fs.rmSync(lock, { recursive: true, force: true });
  } catch { /* gone, or taken over */ }
}

/** Run `fn` while holding the lock. @template T @param {() => T} fn @returns {T} */
export function withLock(fn) {
  const token = acquireLock();
  try { return fn(); } finally { releaseLock(token); }
}
