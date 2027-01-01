// @ts-check
/**
 * The look for a new Foreman, and its download to `app.new` (APP-4c-1, metorite_forge.md §22.5, U12 to U18).
 *
 * It swaps nothing: swap.mjs does. The key list ships empty, so a real run makes no request and writes no file. The rules are in
 * check.mjs, the state is in state.mjs, and the one network call is in metorite.mjs. Nothing here has a default for the
 * base folder. The watcher of the installed service alone calls `getUpdate`, beside its sync.
 */
import crypto from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import { COMMAND_FILE } from '../connection.mjs';
import { FOREMAN_VERSION } from '../forge.mjs';
import { readUpdate } from '../metorite.mjs';
import { isServiceWatcher } from '../service.mjs';
import { fromNpm, installedBase, renameOver, settings, testOn, writeFileAtomic } from '../store.mjs';
import { UpdateRefused, checkFiles, checkUpdate, compareVersions, readKeys } from './check.mjs';
import { UPDATE_KEYS } from './keys.mjs';
import { lockUpdate } from './lock.mjs';
import { GAP_MS, due, places, readPress, readState, saveState, waitMs } from './state.mjs';

/** @typedef {import('./check.mjs').Offer} Offer */
/** @typedef {import('./state.mjs').State} State */
/**
 * `base` holds `app`. `hint` is a version above our own, or null. The rest is for a test. Keys of a caller count only with FOREMAN_TEST=1.
 * @typedef {{base:string,hint?:string|null,keys?:readonly string[],current?:string,platform?:string,node?:string,now?:()=>number,end?:AbortSignal}} Look
 */

const APP_FILE = 'foreman-app.exe';
/** The files that only this machine has. An offer that names one is no offer for it. */
const LOCAL = [COMMAND_FILE, 'engine.json'];
const drop = (/** @type {string} */ p) => fs.rmSync(p, { recursive: true, force: true, maxRetries: 10, retryDelay: 200 });
const there = (/** @type {string} */ p) => fs.lstatSync(p, { throwIfNoEntry: false }) !== undefined;
/** The later of two versions or dates. @param {string|null} a @param {string} b @param {(a:string,b:string)=>number} by */
const top = (a, b, by) => (a !== null && by(a, b) > 0 ? a : b);

/** A `latest` of the server as a hint: a version above our own, or null. It never throws. @param {unknown} latest @param {string} [current] */
export function hintOf(latest, current = FOREMAN_VERSION) {
  try { return typeof latest === 'string' && compareVersions(latest, current) > 0 ? latest : null; } catch { return null; }
}

/** The pinned keys, or null with no good key. Then nothing here updates itself, and no window speaks of it. @param {readonly string[]} [keys] */
export function pinnedKeys(keys) { try { return readKeys(testOn() && keys ? keys : UPDATE_KEYS); } catch { return null; } }
/** The same, and null with `autoUpdate` off. @param {readonly string[]} [keys] */
const keysOf = (keys) => { try { return settings().autoUpdate ? pinnedKeys(keys) : null; } catch { return null; } };

/**
 * The keys and the state, or null when updates are off (U13): no key, `autoUpdate` off, a state that does not read, or a
 * trial that runs. An off machine makes no request and writes no file.
 * @param {Look} o @returns {{keys:NonNullable<ReturnType<typeof readKeys>>,state:State}|null}
 */
export function updatesOn({ base, keys }) {
  places(base);
  const pinned = keysOf(keys);
  if (!pinned) return null;
  const state = readState(base);
  return state && state.phase !== 'trial' ? { keys: pinned, state } : null;
}

/**
 * The offer of this machine, or null when its app does not fit (U16). A machine with no app takes the engine alone.
 * @param {Offer} offer @param {string} platform @param {boolean} hasApp @returns {Offer|null}
 */
export function offerFor(offer, platform, hasApp) {
  const own = offer.files.filter((f) => f.platform !== 'any');
  if (own.length > (platform === 'win32-x64' ? 1 : 0) || own.some((f) => f.path !== APP_FILE)) return null;
  if (offer.files.some((f) => f.platform === 'any' && [APP_FILE, ...LOCAL].includes(f.path.toLowerCase().split('/')[0]))) return null;
  if (hasApp) return own.length ? offer : null;
  return { ...offer, files: offer.files.filter((f) => f.platform === 'any') };
}

/**
 * The files of the engine from the answer of its route, `{"files": {"<path>": "<text>"}}`. Nobody trusts that answer:
 * one name that is not in the offer, or one value that is no text, drops it all. `checkFiles` then compares the bytes.
 * @param {Offer} offer @param {Buffer} bytes @returns {Map<string, Buffer>}
 */
export function engineFiles(offer, bytes) {
  const bad = () => new UpdateRefused('bad_files');
  let files;
  try { files = JSON.parse(bytes.toString('utf8')).files; } catch { throw bad(); }
  if (!files || typeof files !== 'object' || Array.isArray(files)) throw bad();
  const names = new Set(offer.files.filter((f) => f.platform === 'any').map((f) => f.path));
  return new Map(Object.entries(files).map(([name, text]) => {
    if (!names.has(name) || typeof text !== 'string') throw bad();
    return [name, Buffer.from(text, 'utf8')];
  }));
}

/**
 * The most bytes of an engine answer. In JSON, one byte of a text is six at most (a control character is `\u0001`), so a
 * good answer always fits. A path has 200 characters at most, and the rest is for the marks around it.
 * @param {Offer} mine
 */
const engineLimit = (mine) => mine.files.filter((f) => f.platform === 'any').reduce((n, f) => n + 6 * f.size + 256, 1024);

const bytesOf = (/** @type {string} */ file) => { try { return fs.readFileSync(file); } catch { return null; } };

/**
 * The files below a folder, with "/" in each name, or null when an entry is a link or no plain file. It follows no link.
 * Node 20.0 ignores `recursive` in a read of a folder, so this walks by itself.
 * @param {string} dir @param {string} [before] @returns {string[]|null}
 */
function filesBelow(dir, before = '') {
  if (!fs.lstatSync(dir).isDirectory()) return null;
  const out = [];
  for (const e of fs.readdirSync(dir, { withFileTypes: true })) {
    const more = e.isDirectory() ? filesBelow(path.join(dir, e.name), `${before}${e.name}/`) : e.isFile() ? [before + e.name] : null;
    if (!more) return null;
    out.push(...more);
  }
  return out;
}

/**
 * True when a folder holds each file of the offer with its size and sha256, the local files as `app` has them now, and
 * no other file. @param {string} dir @param {string} app @param {Offer} mine
 */
function whole(dir, app, mine) {
  const left = new Map(mine.files.map((f) => [f.path, f]));
  const names = filesBelow(dir);
  if (!names) return false;
  for (const name of names) {
    if (LOCAL.includes(name)) continue;
    const f = left.get(name);
    if (!f || fs.lstatSync(path.join(dir, name)).size !== f.size || crypto.createHash('sha256').update(fs.readFileSync(path.join(dir, name))).digest('hex') !== f.sha256) return false;
    left.delete(name);
  }
  return left.size === 0 && LOCAL.every((n) => { const [a, b] = [bytesOf(path.join(app, n)), bytesOf(path.join(dir, n))]; return a && b ? a.equals(b) : a === b; });
}

/** True when `app.new` holds this same offer already. @param {ReturnType<typeof places>} at @param {State} state @param {Buffer} manifest @param {Offer} mine */
function kept(at, state, manifest, mine) {
  try { return state.phase === 'ready' && fs.readFileSync(at.manifest).equals(manifest) && whole(at.next, at.app, mine); } catch { return false; }
}

const PRIVATE = /^next-[0-9a-f]{12}$/;
/**
 * Write the checked program to a private folder of its own, with the local files of `app`, and check it again there. It
 * first removes what a dead run left. @param {ReturnType<typeof places>} at @param {Map<string, Buffer>} got @param {Offer} mine
 */
function build(at, got, mine) {
  for (const n of fs.readdirSync(at.dir)) if (PRIVATE.test(n)) drop(path.join(at.dir, n));
  const dir = path.join(at.dir, `next-${crypto.randomBytes(6).toString('hex')}`);
  try {
    for (const [name, bytes] of got) {
      const file = path.join(dir, ...name.split('/'));
      fs.mkdirSync(path.dirname(file), { recursive: true, mode: 0o700 });
      fs.writeFileSync(file, bytes, { flag: 'wx', mode: 0o600 });
    }
    for (const name of LOCAL) if (there(path.join(at.app, name))) fs.copyFileSync(path.join(at.app, name), path.join(dir, name), fs.constants.COPYFILE_EXCL);
    if (!whole(dir, at.app, mine)) throw new UpdateRefused('bad_files');
    return dir;
  } catch (e) { drop(dir); throw e; }
}

/** A verified update file that is too old. The server gave a good answer, so the look did not fail. @param {unknown} e */
const tooOld = (e) => e instanceof UpdateRefused && ['downgrade', 'replay'].includes(e.reason);

/** Updates went off in the middle of a look: the end of the watcher, `autoUpdate`, a trial, or a state that does not read. */
const STOPPED = new Error('stopped');

/**
 * One look, and the download when a new program is there. The look and its wait are on disk before the first request, so a
 * crash or a new start resets nothing. Each failed look has the same wait (U18), and each good one clears it.
 * It throws only for a missing base folder.
 * @param {Look} o
 * @returns {Promise<{result:'off'|'wait'|'nothing'|'ready'|'failed',why?:string,version?:string}>}
 */
export async function getUpdate(o) {
  const { base, hint = null, current = FOREMAN_VERSION, platform = `${process.platform}-${process.arch}`, node = process.versions.node, now = Date.now, end } = o;
  const at = places(base);
  const may = updatesOn(o);
  if (!may) return { result: 'off' };
  const press = readPress(base);
  if (!due(may.state, hint, now(), press)) return { result: 'wait' };
  const failures = may.state.failures + 1;
  /** The state as it is on disk now. A request takes minutes, so nobody may use an older copy after one. */
  const fresh = () => { const s = end?.aborted ? null : updatesOn(o)?.state; if (!s) throw STOPPED; return s; };
  const save = (/** @type {Partial<State>} */ change) => saveState(base, fresh(), change);
  const nothing = (/** @type {string} */ why, /** @type {string} */ version = '') => { save({ failures: 0, nextTry: null, last: { why, version: version || null }, ...(why === 'ready' ? {} : { pressUsed: press }) }); return { result: /** @type {const} */ ('nothing'), why, ...(version ? { version } : {}) }; };
  /** @type {string|null} */ let dir = null;
  /** @type {(() => void)|null} */ let release = null;
  try {
    save({ lastLook: now(), lastHint: hint ?? may.state.lastHint, failures, nextTry: now() + waitMs(failures), pressed: press, last: null });
    const manifest = await readUpdate('updatefile', end);
    const signature = await readUpdate('updatesig', end);
    const check = (/** @type {State} */ s) => checkUpdate(manifest, signature, { keys: may.keys, current, floor: s.floor, refused: s.refused, platform, node });
    const state = fresh();
    const offer = check(state);
    save({ floor: top(state.floor, offer.version, compareVersions), date: top(state.date, offer.date, (a, b) => Date.parse(a) - Date.parse(b)) });
    if (offer.why !== null) return nothing(offer.why, offer.version);
    const hasApp = there(path.join(at.app, APP_FILE));
    const mine = offerFor(offer, platform, hasApp);
    if (!mine) return nothing('other_app', offer.version);
    if (kept(at, state, manifest, mine)) return nothing('ready', offer.version);
    const got = engineFiles(mine, await readUpdate('updateengine', end, engineLimit(mine)));
    if (hasApp) got.set(APP_FILE, await readUpdate('updateapp', end, mine.files.find((f) => f.path === APP_FILE)?.size));
    checkFiles(mine, got);
    const { why } = check(fresh()); // the version can be refused by now
    if (why !== null) return nothing(why, offer.version);
    // All the bytes are here, so no request runs while this holds the lock. A held lock holds each start of a job.
    release = lockUpdate(base);
    if (!release) throw Object.assign(new Error('locked'), { code: 'locked' });
    dir = build(at, got, mine);
    save({ phase: 'none' }); // from here to the end, `app.new` and the saved update file can differ
    writeFileAtomic(at.manifest, manifest);
    writeFileAtomic(at.signature, signature);
    drop(at.next);
    renameOver(dir, at.next);
    save({ phase: 'ready', failures: 0, nextTry: null, last: { why: 'ready', version: offer.version }, waits: fresh().waits ?? now() });
    return { result: 'ready', version: offer.version };
  } catch (e) {
    // The wait counts from the end of the look, and not from its start.
    try { if (e === STOPPED) throw e; if (tooOld(e)) return nothing(/** @type {UpdateRefused} */ (e).reason); save({ nextTry: now() + waitMs(failures), last: { why: 'failed', version: null } }); } catch (x) { if (x === STOPPED) return { result: 'off' }; }
    const x = /** @type {any} */ (e);
    return { result: 'failed', why: String(x.reason ?? x.kind ?? x.code ?? 'local') };
  } finally { if (dir) drop(dir); release?.(); }
}

/**
 * The version of `app.new` when it may take the place of `app` now, or null (U20). It checks the saved signature, the
 * present floor and refused versions, and each file again. An older one is no fault of its version, so nothing refuses it.
 * @param {Look} o @returns {string|null}
 */
export function readyVersion(o) {
  const { base, current = FOREMAN_VERSION, platform = `${process.platform}-${process.arch}`, node = process.versions.node } = o;
  const at = places(base);
  const may = updatesOn(o);
  if (may?.state.phase !== 'ready') return null;
  try {
    const offer = checkUpdate(fs.readFileSync(at.manifest), fs.readFileSync(at.signature), { keys: may.keys, current, floor: may.state.floor, refused: may.state.refused, platform, node });
    const mine = offer.why === null ? offerFor(offer, platform, there(path.join(at.app, APP_FILE))) : null;
    return mine && whole(at.next, at.app, mine) ? offer.version : null;
  } catch { return null; }
}

/**
 * The look of one watcher. `heard` takes the `latest` of an answer and never throws, and `look` runs by itself. Two never overlap.
 * `base` is null for a program that the install command did not make: it takes nothing, as a watcher in a terminal does.
 * @param {{base:string|null,say:(t:string)=>void,service?:()=>Promise<boolean|null>,npm?:boolean,mono?:()=>number} & Omit<Look,'base'|'hint'|'end'>} o
 */
export function newLook({ base, say, service = isServiceWatcher, npm = fromNpm(), mono = () => performance.now(), ...rest }) {
  if (base !== null) places(base);
  const end = new AbortController();
  /** @type {string|null} */ let hint = null;
  /** @type {string|null} */ let told = null;
  /** The last answer of the service manager, and the time of the next question. */
  /** @type {boolean|null} */ let ours = null;
  let askAt = -Infinity;
  /** @type {Promise<void>|null} */ let running = null;
  const once = async () => {
    const h = hint;
    if (end.signal.aborted) return;
    if (base === null) { if (keysOf(rest.keys)) tell(h, npm ? 'It came from npm, so run: foreman update --from <folder or .tgz>' : 'It runs from a checkout, so update that folder.'); return; }
    const may = updatesOn({ base, ...rest });
    if (!may || !(due(may.state, h, (rest.now ?? Date.now)(), readPress(base)) || (h !== null && h !== told))) return;
    if (mono() >= askAt) {
      askAt = mono() + GAP_MS;
      ours = null; // an error is no answer, and no answer gives no advice
      ours = await service();
      if (ours === false) tell(h, 'Run the install command again.');
    }
    if (!ours) return;
    told = h;
    const r = await getUpdate({ base, hint: h, end: end.signal, ...rest });
    if (r.result === 'ready') say(`Foreman ${r.version} is here, and its signature and files are good.`);
    else if (r.result === 'failed') say(`The look for a new Foreman failed: ${r.why}. Foreman tries again later.`);
    else if (r.why === 'old_node') say(`Foreman ${r.version} needs a newer Node than ${process.versions.node}, so Foreman did not take it.`);
  };
  const tell = (/** @type {string|null} */ h, /** @type {string} */ how) => { if (h !== null && h !== told) { told = h; say(`Foreman ${h} is there. This watcher does not take it. ${how}`); } };
  const look = () => { running ??= once().catch(() => {}).finally(() => { running = null; }); return running; };
  return {
    look, end: () => end.abort(),
    /** @param {unknown} latest */
    heard: (latest) => { hint = hintOf(latest, rest.current); void look(); },
  };
}

/** How often a watcher asks if it is time. Most answers read two files and nothing more. */
const ASK_MS = 60 * 1000;

/**
 * The look of `foreman watch`. The first one comes with the first answer of a sync, or after a minute. The timer holds no
 * process open. A test gets one that does nothing.
 * @param {(t:string)=>void} say
 */
export function watchUpdate(say) {
  if (testOn()) return { heard: () => {}, end: () => {} };
  const l = newLook({ base: installedBase(), say });
  setInterval(l.look, ASK_MS).unref();
  return l;
}
