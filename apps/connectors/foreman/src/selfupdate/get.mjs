// @ts-check
/**
 * The look for a new Foreman, and its download to `app.new` (APP-4c-1, metorite_forge.md §21.5, U12 to U18).
 *
 * It swaps nothing. The key list ships empty, so a real run makes no request and writes no file. The rules are in
 * check.mjs, the state is in state.mjs, and the one network call is in metorite.mjs. Nothing here has a default for the
 * base folder. The watcher of the installed service alone calls `getUpdate`, beside its sync.
 */
import fs from 'node:fs';
import path from 'node:path';
import { COMMAND_FILE } from '../connection.mjs';
import { FOREMAN_VERSION } from '../forge.mjs';
import { readUpdate } from '../metorite.mjs';
import { isServiceWatcher } from '../service.mjs';
import { installedBase, settings, testOn, writeFileAtomic } from '../store.mjs';
import { UpdateRefused, checkFiles, checkUpdate, compareVersions, readKeys } from './check.mjs';
import { UPDATE_KEYS } from './keys.mjs';
import { GAP_MS, due, places, readState, saveState, waitMs } from './state.mjs';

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

/** The pinned keys, or null with no good key or with `autoUpdate` off. @param {readonly string[]} [keys] */
function keysOf(keys) {
  try { const pinned = readKeys(testOn() && keys ? keys : UPDATE_KEYS); return pinned && settings().autoUpdate ? pinned : null; } catch { return null; }
}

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

/** True when `app.new` holds this same offer already. @param {ReturnType<typeof places>} at @param {State} state @param {Buffer} manifest @param {boolean} hasApp */
function kept(at, state, manifest, hasApp) {
  try { return state.phase === 'ready' && fs.readFileSync(at.manifest).equals(manifest) && there(path.join(at.next, 'package.json')) && there(path.join(at.next, APP_FILE)) === hasApp; } catch { return false; }
}

/** Write the checked program to `app.new`, with the local files of `app`. A failure leaves no `app.new`. @param {ReturnType<typeof places>} at @param {Map<string, Buffer>} got */
function place(at, got) {
  try {
    drop(at.next);
    for (const [name, bytes] of got) {
      const file = path.join(at.next, ...name.split('/'));
      fs.mkdirSync(path.dirname(file), { recursive: true, mode: 0o700 });
      fs.writeFileSync(file, bytes, { flag: 'wx', mode: 0o600 });
    }
    for (const name of LOCAL) if (there(path.join(at.app, name))) fs.copyFileSync(path.join(at.app, name), path.join(at.next, name), fs.constants.COPYFILE_EXCL);
  } catch (e) { drop(at.next); throw e; }
}

/**
 * One look, and the download when a new program is there. It saves the look before the first request, so a crash or a new
 * start does not reset a wait. It throws only for a missing base folder.
 * @param {Look} o
 * @returns {Promise<{result:'off'|'wait'|'nothing'|'ready'|'failed',why?:string,version?:string}>}
 */
export async function getUpdate(o) {
  const { base, hint = null, current = FOREMAN_VERSION, platform = `${process.platform}-${process.arch}`, node = process.versions.node, now = Date.now, end } = o;
  const at = places(base);
  const may = updatesOn(o);
  if (!may) return { result: 'off' };
  if (!due(may.state, hint, now())) return { result: 'wait' };
  let state = may.state;
  const save = (/** @type {Partial<State>} */ change) => { state = saveState(base, state, change); };
  // The next try is on disk before the work that can fail.
  const again = () => ({ failures: may.state.failures + 1, nextTry: now() + waitMs(may.state.failures + 1) });
  const nothing = (/** @type {string} */ why, /** @type {string} */ version) => { save({ failures: 0, nextTry: null }); return { result: /** @type {const} */ ('nothing'), why, version }; };
  try {
    save({ lastLook: now(), lastHint: hint ?? state.lastHint, ...(state.nextTry === null ? {} : again()) });
    const manifest = await readUpdate('updatefile', end);
    const signature = await readUpdate('updatesig', end);
    const offer = checkUpdate(manifest, signature, { keys: may.keys, current, floor: state.floor, refused: state.refused, platform, node });
    save({ floor: top(state.floor, offer.version, compareVersions), date: top(state.date, offer.date, (a, b) => Date.parse(a) - Date.parse(b)) });
    if (offer.why !== null) return nothing(offer.why, offer.version);
    const hasApp = there(path.join(at.app, APP_FILE));
    const mine = offerFor(offer, platform, hasApp);
    if (!mine) return nothing('other_app', offer.version);
    if (kept(at, state, manifest, hasApp)) return nothing('ready', offer.version);
    save(again());
    const got = engineFiles(mine, await readUpdate('updateengine', end));
    if (hasApp) got.set(APP_FILE, await readUpdate('updateapp', end));
    checkFiles(mine, got);
    // A download can take 20 minutes, and a person can turn updates off in them.
    if (end?.aborted || !updatesOn(o)) return { result: 'off' };
    save({ phase: 'none' }); // from here to the end, `app.new` is not whole
    place(at, got);
    writeFileAtomic(at.manifest, manifest);
    writeFileAtomic(at.signature, signature);
    save({ phase: 'ready', failures: 0, nextTry: null });
    return { result: 'ready', version: offer.version };
  } catch (e) {
    // A failed download waits from its end, and not from its start.
    try { if (state.nextTry !== null && state !== may.state) save({ nextTry: now() + waitMs(state.failures) }); } catch { /* the first save holds a wait already */ }
    const x = /** @type {any} */ (e);
    return { result: 'failed', why: String(x.reason ?? x.kind ?? x.code ?? 'local') };
  }
}

/**
 * The look of one watcher. `heard` takes the `latest` of an answer and never throws, and `look` runs by itself. Two never overlap.
 * `base` is null for a program that the install command did not make: it takes nothing, as a watcher in a terminal does.
 * @param {{base:string|null,say:(t:string)=>void,service?:()=>Promise<boolean>,mono?:()=>number} & Omit<Look,'base'|'hint'|'end'>} o
 */
export function newLook({ base, say, service = isServiceWatcher, mono = () => performance.now(), ...rest }) {
  if (base !== null) places(base);
  const end = new AbortController();
  /** @type {string|null} */ let hint = null;
  /** @type {string|null} */ let told = null;
  let quietTo = -Infinity;
  /** @type {Promise<void>|null} */ let running = null;
  const once = async () => {
    const h = hint;
    if (end.signal.aborted || mono() < quietTo) return;
    if (base === null) { if (keysOf(rest.keys)) tell(h); return; }
    const may = updatesOn({ base, ...rest });
    if (!may || !(due(may.state, h, (rest.now ?? Date.now)()) || (h !== null && h !== told))) return;
    if (!(await service())) { quietTo = mono() + GAP_MS; tell(h); return; }
    told = h;
    const r = await getUpdate({ base, hint: h, end: end.signal, ...rest });
    if (r.result === 'ready') say(`Foreman ${r.version} is here, and its signature and files are good.`);
    else if (r.result === 'failed') say(`The look for a new Foreman failed: ${r.why}. Foreman tries again later.`);
    else if (r.why === 'old_node') say(`Foreman ${r.version} needs a newer Node than ${process.versions.node}, so Foreman did not take it.`);
  };
  const tell = (/** @type {string|null} */ h) => { if (h !== null && h !== told) { told = h; say(`Foreman ${h} is there. This watcher does not take it: run the install command again.`); } };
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
