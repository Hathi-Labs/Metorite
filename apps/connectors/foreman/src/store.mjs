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
import { fileURLToPath } from 'node:url';
import { HIDDEN, isInside, overlaps, realFolder, requireAllowed } from './safety.mjs';
import { readHolder } from './tree.mjs';

/** A number that a test sets to shorten a wait. Only with FOREMAN_TEST=1. @param {string} name */
export const testNumber = (name) => { const v = Number(process.env[name]); return testOn() && process.env[name] && Number.isFinite(v) ? v : null; };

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

/** Ask one thing of another Foreman home. It makes no folder. @template T @param {string} dir @param {() => T} fn @param {T} none */
export function inHome(dir, fn, none) {
  if (!fs.existsSync(dir)) return none;
  const was = process.env.FOREMAN_HOME;
  process.env.FOREMAN_HOME = dir;
  try { return fn(); } finally { if (was === undefined) delete process.env.FOREMAN_HOME; else process.env.FOREMAN_HOME = was; }
}

/** Write a file with mode 0600, by temp file and rename. */
export function writeFileAtomic(file, text) {
  const tmp = `${file}.${process.pid}.${crypto.randomBytes(3).toString('hex')}.tmp`;
  fs.writeFileSync(tmp, text, { mode: 0o600 });
  try { renameOver(tmp, file); } catch (e) {
    try { fs.unlinkSync(tmp); } catch { /* ignore */ }
    throw e;
  }
}

/** A rename. Windows can hold a new file or folder for a moment, so it tries again for half a second. @param {string} from @param {string} to */
export function renameOver(from, to) {
  for (let i = 0; ; i++) {
    try { fs.renameSync(from, to); return; } catch (e) {
      if (i >= 20 || !['EPERM', 'EBUSY', 'EACCES'].includes(/** @type {any} */ (e).code)) throw e;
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

/** The yes of Metorite to the work log (worklog.mjs). */
export const workLogYesFile = () => path.join(homeDir(), 'forge', 'worklog.json');

const settingsFile = () => path.join(homeDir(), 'settings.json');
/** The saved settings. A file that is there and does not read turns the updates of Foreman and the work log off, and the next save keeps that. @returns {any} */
function savedSettings() {
  const s = readJson(settingsFile(), null);
  if (s && typeof s === 'object' && !Array.isArray(s)) return s;
  return fs.lstatSync(settingsFile(), { throwIfNoEntry: false }) ? { autoUpdate: false, workLog: false } : {};
}

/**
 * `agentsFolder` is where the copies of a project go, or null: beside the project.
 * `remoteControl` (FORGE-STEER) is off unless a person turns it on: a job of the watcher then
 * starts as `claude --bg` with Remote Control, so a person can open it.
 * `dailyCliUpdate` (CLI-2b) is off unless a person turns it on: `foreman watch` then updates
 * Claude Code one time in 24 hours. It is not the consent for an update that Metorite asks for.
 * `cliUpdates` (CLI-3c) is that consent, and it is off unless a person turns it on.
 * `autoUpdate` (APP-4c, §22.5 U13) is on unless somebody turns it off. Each other value than true reads as off.
 * `workLog` (SRV-5b, §23.5 F) has the same rule: this machine can say no to the work log, and only a person says yes again.
 * @returns {{maxRunning:number,maxLogBytes:number,maxLineBytes:number,agentsFolder:string|null,remoteControl:boolean,dailyCliUpdate:boolean,cliUpdates:boolean,autoUpdate:boolean,workLog:boolean}}
 */
export function settings() {
  const saved = savedSettings();
  const out = { ...DEFAULTS, agentsFolder: typeof saved.agentsFolder === 'string' ? saved.agentsFolder : null, remoteControl: saved.remoteControl === true, dailyCliUpdate: saved.dailyCliUpdate === true, cliUpdates: saved.cliUpdates === true, autoUpdate: saved.autoUpdate === undefined || saved.autoUpdate === true, workLog: saved.workLog === undefined || saved.workLog === true };
  for (const k of Object.keys(DEFAULTS)) {
    if (Number.isInteger(saved[k]) && saved[k] > 0) out[k] = saved[k];
  }
  return out;
}

/** The closed list of `foreman config`. `foreman server set` takes no other key. */
export const SETTINGS = Object.freeze([...Object.keys(DEFAULTS), 'agentsFolder', 'remoteControl', 'dailyCliUpdate', 'cliUpdates', 'autoUpdate', 'workLog']);
/** @param {string} key @param {string} value */
export function setSetting(key, value) {
  if (key === 'agentsFolder') {
    writeJson(settingsFile(), { ...savedSettings(), agentsFolder: value === 'default' ? null : clearOfForeman(realFolder(value)) });
    return;
  }
  if (key === 'remoteControl' || key === 'dailyCliUpdate' || key === 'cliUpdates' || key === 'autoUpdate' || key === 'workLog') {
    if (value !== 'on' && value !== 'off') throw new Error(`The value for ${key} must be on or off.`);
    writeJson(settingsFile(), { ...savedSettings(), [key]: value === 'on' });
    // No text from before this moment goes, also when a person turns it on again at once (worklog.mjs).
    if (key === 'workLog' && value === 'off') { try { fs.unlinkSync(workLogYesFile()); } catch { /* there is none */ } }
    return;
  }
  if (!(key in DEFAULTS)) throw new Error(`There is no setting "${key}". Use one of: ${SETTINGS.join(', ')}.`);
  const n = Number(value);
  if (!Number.isInteger(n) || n < 1) throw new Error(`The value for ${key} must be a whole number above 0.`);
  writeJson(settingsFile(), { ...savedSettings(), [key]: n });
}

/** What `foreman service install` keeps: `screen`, the answer of hasScreen() in the terminal of the person. CLD-2 reads it, because a service has no terminal to ask. */
export const serviceFile = () => path.join(homeDir(), 'service.json');

/** The lock of `foreman agents update`: the process id of the command, and its start time. */
export const updateLockFile = () => path.join(homeDir(), 'agents-update.lock');
/** True while an update command lives, whoever started it. A new job of Claude Code then waits. */
export function updateRuns() {
  try { const l = readHolder(updateLockFile()); return l !== null && l.match !== 'different'; } catch { return false; }
}

/** @returns {string[]} allowed real folders */
export function allowedFolders() {
  const list = readJson(path.join(homeDir(), 'allowed.json'), []);
  return Array.isArray(list) ? list.filter((x) => typeof x === 'string') : [];
}

const realHome = () => fs.realpathSync.native(homeDir());
/** The folder of this program. */
const PROGRAM = fs.realpathSync.native(path.join(path.dirname(fileURLToPath(import.meta.url)), '..'));

/** The folder of a Foreman that the install command made. It holds `app`, and the parts of an update beside it. @param {{platform?:string,env?:NodeJS.ProcessEnv,home?:string}} [o] */
export const installBase = ({ platform = process.platform, env = process.env, home = os.homedir() } = {}) => (platform === 'win32'
  ? path.join(env.LOCALAPPDATA || path.join(home, 'AppData', 'Local'), 'MetoriteForeman') : path.join(home, '.local', 'share', 'metorite-foreman'));
const realOrNull = (/** @type {string} */ p) => { try { return fs.realpathSync.native(p); } catch { return null; } };
/** The base folder when this program is the installed one, and null for a checkout or an npm install. The base may be behind a link. An `app` that is a link itself leads to a checkout. */
export function installedBase() {
  try { const base = realOrNull(installBase()); return base !== null && path.join(base, 'app') === PROGRAM ? base : null; } catch { return null; }
}
/** True for a program that npm put in its place. */
export const fromNpm = () => path.basename(path.dirname(PROGRAM)) === 'node_modules';
/** The base folder of the program itself, whatever the environment of this command says. */
const OWN_BASE = path.basename(PROGRAM) === 'app' && /^(metorite-foreman|MetoriteForeman)$/.test(path.basename(path.dirname(PROGRAM))) ? path.dirname(PROGRAM) : null;
/** The base folder of an installed Foreman that this folder meets, or null. @param {string} real */
const baseNear = (real) => [OWN_BASE, realOrNull(installBase())].find((b) => b !== null && overlaps(real, b)) ?? null;

/**
 * An agent may not work in a folder that holds the files of Foreman, or that lies
 * inside them. They are the list of allowed folders, the jobs, the sign-in, and
 * the program itself, which an agent could change. A new program waits beside it (§22.5 U17).
 * @param {string} real a real path @returns {string}
 */
export function clearOfForeman(real) {
  const home = realHome();
  if (overlaps(real, home)) throw new Error(`Choose a project folder that does not hold "${home}" and is not inside it, because Foreman keeps its private files there.`);
  if (overlaps(real, PROGRAM)) throw new Error(`Choose a project folder that does not hold "${PROGRAM}" and is not inside it, because the program of Foreman runs from there. Its README says how to install it in its own place.`);
  const base = baseNear(real);
  if (base) throw new Error(`Choose a project folder that does not hold "${base}" and is not inside it, because Foreman and its updates live there.`);
  return real;
}
const ofForeman = (folder) => overlaps(folder, realHome()) || overlaps(folder, PROGRAM) || baseNear(folder) !== null;

/**
 * The copies of a project that Foreman made, by path. Only Foreman writes this file.
 * @returns {Record<string, {repo:string,task:string,branch:string,ready:boolean}>}
 */
export function copies() {
  const c = readJson(path.join(homeDir(), 'copies.json'), {});
  return c && typeof c === 'object' && !Array.isArray(c) ? c : {};
}

/** Save or remove the record of one copy. @param {string} folder @param {any} record */
export function saveCopy(folder, record) {
  withLock(() => {
    const all = copies();
    if (record) all[folder] = record; else delete all[folder];
    writeJson(path.join(homeDir(), 'copies.json'), all);
  });
}

/** The record of a finished copy at this real path, or null. @param {string} real */
export function copyAt(real) {
  const c = copies()[real];
  return c && c.ready === true && typeof c.repo === 'string' ? c : null;
}

/**
 * The folder of a job: inside an allowed folder, and clear of the files of Foreman.
 * An allowed folder that holds those files, from before this rule, counts for nothing.
 * One folder outside the list may hold a job: a copy that Foreman itself made of
 * an allowed project. The path is real, so a link in its place is another folder.
 * @param {string} folder @returns {string} the real path to run in
 */
export function jobFolder(folder) {
  const real = clearOfForeman(realFolder(folder));
  const copy = copyAt(real);
  if (copy && copy.repo !== real) { jobFolder(copy.repo); return real; }
  const allowed = allowedFolders();
  const good = allowed.filter((a) => !ofForeman(a));
  const old = allowed.find((a) => isInside(a, real));
  if (old && !good.some((a) => isInside(a, real))) {
    throw new Error(`Run foreman disallow "${old}" and then foreman allow "${real}", because "${old}" holds the files of Foreman.`);
  }
  return clearOfForeman(requireAllowed(real, good));
}

/** The allowed folders where an agent may also run commands. An older Foreman saved none, so it means no. */
export function commandFolders() {
  const list = readJson(path.join(homeDir(), 'commands.json'), []);
  return Array.isArray(list) ? list.filter((x) => typeof x === 'string') : [];
}

/**
 * May an agent run commands in this folder? The nearest allowed folder decides,
 * and a copy has the answer of its project. Nothing else does: no option of a
 * job, no run and no order.
 * @param {string} real @returns {boolean}
 */
export function commandsAllowed(real) {
  const at = copyAt(real)?.repo ?? real;
  const nearest = allowedFolders().filter((a) => isInside(a, at)).sort((a, b) => b.length - a.length)[0];
  return nearest !== undefined && commandFolders().includes(nearest);
}

/**
 * A folder below a git project is not a project of its own: an agent there would
 * work in the files of the person, and not in a copy. Names the folder to use.
 * @param {string} real @returns {string}
 */
export function ownProject(real) {
  if (fs.existsSync(path.join(real, '.git'))) return real;
  for (let at = path.dirname(real); at !== path.dirname(at); at = path.dirname(at)) {
    if (fs.existsSync(path.join(at, '.git'))) throw new Error(`Run foreman allow "${at}", because "${real}" is a part of that git project.`);
  }
  return real;
}

/**
 * The project of each folder that a person bound (FORGE-7a). Only `bindFolder` writes one.
 * @returns {{folder:string,label:string,projectId:string,organizationId:string}[]}
 */
export function bindings() {
  const list = readJson(path.join(homeDir(), 'bindings.json'), []);
  return Array.isArray(list) ? list.filter((b) => b && ['folder', 'label', 'projectId', 'organizationId'].every((k) => typeof b[k] === 'string')) : [];
}
/** @param {ReturnType<typeof bindings>} list */
export const saveBindings = (list) => writeJson(path.join(homeDir(), 'bindings.json'), list);

/** Allow a folder. The choice on commands is always the one of this call. @param {string} folder @param {{commands?:boolean}} [o] */
export function allowFolder(folder, { commands = false } = {}) {
  const real = ownProject(clearOfForeman(realFolder(folder)));
  const list = allowedFolders();
  if (!list.includes(real)) list.push(real);
  const rest = commandFolders().filter((x) => x !== real);
  writeJson(path.join(homeDir(), 'commands.json'), commands === true ? [...rest, real] : rest);
  writeJson(path.join(homeDir(), 'allowed.json'), list);
  return real;
}

/**
 * What stays open around a folder when it is not in the list. `above` is the nearest allowed folder that holds it, or the
 * project of a copy that Foreman made. `inside` is each allowed folder in it.
 * @param {string} real
 */
export function allowedAround(real) {
  const list = allowedFolders(); const may = commandFolders();
  const say = (/** @type {string} */ f) => ({ folder: f.replace(HIDDEN, '?'), commands: may.includes(f) }); // a person reads it
  const at = copyAt(real)?.repo ?? real;
  const up = list.filter((a) => a !== real && isInside(a, at)).sort((a, b) => b.length - a.length)[0];
  return { above: up === undefined ? null : say(up), inside: list.filter((a) => a !== real && isInside(real, a)).map(say) };
}

/** A question named this exact folder. A link that came in its place since then is another folder. @param {string} asked @param {string} real */
export function sameFolder(asked, real) {
  if (asked !== real) throw new Error('That folder is another one now, so Foreman changed nothing. Choose the folder again.');
}

/** @param {string} folder @param {{exact?:boolean}} [o] */
export function disallowFolder(folder, { exact = false } = {}) {
  let real;
  try { real = realFolder(folder); } catch { real = path.resolve(folder); }
  if (exact) sameFolder(folder, real);
  withLock(() => {
    const all = bindings();
    const keep = all.filter((b) => b.folder !== real && b.folder !== path.resolve(folder));
    if (keep.length !== all.length) saveBindings(keep);
  });
  const list = allowedFolders();
  const next = list.filter((x) => x !== real && x !== path.resolve(folder));
  writeJson(path.join(homeDir(), 'allowed.json'), next);
  writeJson(path.join(homeDir(), 'commands.json'), commandFolders().filter((x) => x !== real && x !== path.resolve(folder)));
  return { removed: next.length !== list.length, folder: real, ...allowedAround(real) };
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
/** How long a job of the sync loop has after a polite stop, before its whole tree ends (metorite_forge.md §4.7). */
export const politeStopMs = () => tunable('FOREMAN_POLITE_MS', 20000, 100, 120000);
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
