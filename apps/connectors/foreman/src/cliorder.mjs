// @ts-check
/**
 * "Update now" on the machine (metorite_forge.md §20.6, CLI-3c): the order of Metorite to
 * update one coding CLI. An order holds an id and one word of a fixed list. It never holds
 * a command, a version or a path.
 *
 * - One file for each order id, made with the flag `wx`. So the same order again runs
 *   nothing, also after a restart.
 * - The update is a process of its own, as in the daily check (§20.7). It outlives its
 *   watcher, and it saves one closed word in a second file beside the order.
 * - Only the watcher writes the file of an order, and only the update command writes the
 *   word. So no lock is needed, and a program that died with a lock holds up no sync.
 * - The next sync reads that word. A process that ended with no word reads `lost`.
 *
 * `forge.mjs` checks an order and sends its state. No output of the vendor, no error text
 * and no version is in a file here or in a report.
 */
import fs from 'node:fs';
import path from 'node:path';
import { getAdapter } from './adapters.mjs';
import { cliFacts } from './clis.mjs';
import { runUpdateCommand } from './dailyupdate.mjs';
import { findProgram } from './resolve.mjs';
import { homeDir, readJson, writeFileAtomic } from './store.mjs';
import { matchProcess, politeEnd, procStart } from './tree.mjs';
import { uuid } from './watch.mjs';

// ---- The wire of CLI-3b. Pinned by test/forge-wire.test.mjs. ----

// packages/acb_auth/acb_auth/agent_oauth.py UPDATE_CLI_KEYS and UPDATE_ORDER_KEYS
export const UPDATE_CLI_KEYS = Object.freeze(['claude']);
export const UPDATE_ORDER_KEYS = Object.freeze(['order_id', 'agent']);
// apps/services/gateway/gateway/routes/box_health.py CLI_UPDATE_WORDS
/** @type {Readonly<Record<string, readonly string[]>>} */
export const UPDATE_WORDS = Object.freeze({
  running: Object.freeze([]),
  ended: Object.freeze(['updated', 'unchanged', 'failed', 'returned', 'broken', 'lost']),
  refused: Object.freeze(['not_allowed', 'not_installed', 'not_native', 'no_version', 'busy', 'admin', 'bad_order']),
});

/** The update command gets the id of its order here, so it saves its word for the sync. */
export const ORDER_ENV = 'FOREMAN_UPDATE_ORDER';
/** An order that Metorite had stays on disk this long, by the time of its file. */
const KEEP_MS = 7 * 24 * 3600 * 1000;
/** The most files. Over it, a new order gets no file and runs nothing. */
const ORDERS_MAX = 2000;
/**
 * A live process whose start time does not read counts as the update for this long. The
 * limits of one update sum to about 24 minutes, and Metorite reads `lost` after 45.
 */
const UNKNOWN_MS = 30 * 60 * 1000;

/**
 * @typedef {{state:'ended'|'refused',result:string}} Outcome
 * @typedef {{v:1,id:string,agent:string|null,org?:string,state:'running'|'ended'|'refused',result?:string,
 *   pid?:number,procStart?:string|null,takenAt:string,endedAt?:string,saidAt?:string,sentAt?:string|null}} Order
 */

const dir = () => { const d = path.join(homeDir(), 'forge', 'updates'); fs.mkdirSync(d, { recursive: true, mode: 0o700 }); return d; };
/** The file of one order. The id is a checked UUID, so it is a plain file name. @param {string} id */
export const orderFile = (id) => path.join(dir(), `${id}.json`);
/** The word that the update command saved for one order. @param {string} id */
export const wordFile = (id) => path.join(dir(), `${id}.word.json`);

/** @param {string} id @returns {Order|null} */
function load(id) {
  const e = readJson(orderFile(id), null);
  return e && e.id === id ? e : null;
}

/** Every order that reads, oldest first. @returns {Order[]} */
export function readOrders() {
  const ids = fs.readdirSync(dir()).filter((n) => n.endsWith('.json')).map((n) => uuid(n.slice(0, -5))).filter((id) => id !== null);
  return /** @type {Order[]} */ (ids.map(load).filter(Boolean)).sort((a, b) => String(a.takenAt).localeCompare(String(b.takenAt)));
}

/** Change the file of an order. Only the holder of the loop lock calls it. @param {string} id @param {(e:Order)=>Order} fn */
function change(id, fn) {
  const e = load(id);
  if (e) writeFileAtomic(orderFile(id), JSON.stringify(fn(e)));
}

/**
 * Make the file of an order, only if it does not exist. `known`: another order with this id
 * came first. `full`: no file, and nothing may run. @param {Order} e @returns {'made'|'known'|'full'}
 */
export function claimOrder(e) {
  if (!fs.existsSync(orderFile(e.id)) && fs.readdirSync(dir()).length >= ORDERS_MAX) return 'full';
  try {
    fs.writeFileSync(orderFile(e.id), JSON.stringify(e), { flag: 'wx', mode: 0o600 });
    return 'made';
  } catch (err) {
    if (/** @type {any} */ (err).code === 'EEXIST') return 'known';
    throw err;
  }
}

/** Metorite offers an order again, so it never had the result: say it again. @param {string} id @param {string|null} org */
export function sayAgain(id, org) {
  const e = load(id);
  if (e && e.state !== 'running' && ours(e, org)) change(id, (x) => ({ ...x, sentAt: null }));
}

/**
 * Start the update command for an order, and do not wait for it.
 * @param {string} id @param {string} agent a key of UPDATE_CLI_KEYS @param {import('./tree.mjs').Sys} [sys]
 */
export function startOrder(id, agent, sys) {
  const child = runUpdateCommand(agent, { [ORDER_ENV]: id }, () => { /* no process: the next look reads `lost` */ });
  const pid = child.pid;
  if (!pid) return;
  try {
    change(id, (e) => ({ ...e, pid, procStart: procStart(pid, sys) }));
  } catch (e) {
    politeEnd(pid, sys); // no file names this process, so it must not run on
    throw e;
  }
}

/** The closed word of a result of the update, or of the error that it threw. @param {any} r @returns {Outcome} */
export function outcomeOf(r) {
  if (!(r instanceof Error)) return { state: 'ended', result: r.result !== 'failed' ? r.result : r.returned === null ? 'failed' : r.returned ? 'returned' : 'broken' };
  const code = /** @type {any} */ (r).code;
  // A stop and an unexpected error say nothing about the CLI, so they are not `failed`.
  return UPDATE_WORDS.refused.includes(code) ? { state: 'refused', result: code } : { state: 'ended', result: 'lost' };
}

/** The update command saves its word here. @param {string} order the id of the environment @param {any} r */
export function saveOutcome(order, r) {
  const id = uuid(order);
  if (id && load(id)?.state === 'running') writeFileAtomic(wordFile(id), JSON.stringify(outcomeOf(r)));
}

/** An end with a state and a word of the closed list, or null. @param {any} o @returns {Outcome|null} */
function closed(o) {
  return o && (o.state === 'ended' || o.state === 'refused') && UPDATE_WORDS[o.state].includes(o.result) ? { state: o.state, result: o.result } : null;
}
/** The word that the update command saved. @param {string} id */
const saved = (id) => closed(readJson(wordFile(id), null));

/** Does the update of this order still run? @param {Order} e @param {import('./tree.mjs').Sys} [sys] */
function runs(e, sys) {
  if (e.state !== 'running' || !e.pid || fs.existsSync(wordFile(e.id))) return false;
  const match = matchProcess(e.pid, e.procStart, sys);
  return match === 'same' || (match === 'unknown' && Math.abs(Date.now() - Date.parse(e.takenAt)) < UNKNOWN_MS);
}

/** True while the update of an order of this machine runs, for any organization. A file that does not read holds nothing. @param {import('./tree.mjs').Sys} [sys] */
export function orderRuns(sys) {
  try { return readOrders().some((e) => runs(e, sys)); } catch { return false; }
}

/**
 * What one loop did for each order that ended: it woke early, or it said that a save failed.
 * @typedef {{woke:Set<string>,unsaved:Set<string>}} Notes
 */
export const newNotes = () => /** @type {Notes} */ ({ woke: new Set(), unsaved: new Set() });

/**
 * True one time for each order whose update ended and that no sync read yet. An end that
 * cannot be saved stays open on the disk, so without this the loop would sync each 2 seconds.
 * @param {{notes:Notes,sys?:any}} f
 */
export function ordersChanged(f) {
  try {
    const over = readOrders().filter((e) => e.state === 'running' && !f.notes.woke.has(e.id) && !runs(e, f.sys));
    for (const e of over) f.notes.woke.add(e.id);
    return over.length > 0;
  } catch { return false; }
}

/**
 * Read the state of each open order again, and save each end. Returns true when one
 * ended. No case runs an order again. An end that cannot be saved waits for the next sync,
 * and the log says so one time. @param {{now:()=>number,say:(t:string)=>void,notes:Notes,sys?:any}} f
 */
export function refreshOrders(f) {
  let ended = false;
  for (const { id } of readOrders().filter((e) => e.state === 'running' && !runs(e, f.sys))) {
    // The word is read after the look at the process, so a word that it saved last counts.
    const o = saved(id) ?? { state: /** @type {const} */ ('ended'), result: 'lost' };
    try {
      change(id, (e) => ({ ...e, ...o, endedAt: new Date(f.now()).toISOString(), sentAt: null }));
    } catch {
      if (!f.notes.unsaved.has(id)) f.say('Foreman could not save the end of an update order. It tries again at each sync.');
      f.notes.unsaved.add(id);
      continue;
    }
    try { fs.rmSync(wordFile(id), { force: true }); } catch { /* the order is over, so nothing reads the word */ }
    f.say(`Update order ${id} is over: ${o.result}.`);
    ended = true;
  }
  return ended;
}

/** @param {Order} e @param {string|null} org */
const ours = (e, org) => !e.org || !org || e.org === org;

/**
 * The `cli_update` of the report, or null. A result that Metorite has not had goes first,
 * and then a `running` state that it has not had. @param {string|null} org
 */
export function updateReport(org) {
  const mine = readOrders().filter((e) => ours(e, org));
  const over = mine.find((e) => e.state !== 'running' && !e.sentAt);
  // A file that a person changed can hold any value, and Metorite refuses the whole report for one unknown word.
  if (over) return { order_id: over.id, ...(closed(over) ?? { state: 'ended', result: 'lost' }) };
  const live = mine.find((e) => e.state === 'running' && !e.saidAt);
  return live ? { order_id: live.id, state: 'running' } : null;
}

/** Metorite had this `cli_update`. @param {{order_id:string,state:string}} sent @param {string} at */
export function reportHad(sent, at) {
  change(sent.order_id, (e) => (sent.state === 'running' ? { ...e, saidAt: at } : { ...e, sentAt: at }));
}

/** Remove each order that Metorite had, and each word that no sync read, when the file is older than 7 days. @param {number} now */
export function pruneOrders(now) {
  for (const name of fs.readdirSync(dir())) {
    const file = path.join(dir(), name);
    try {
      const e = readJson(file, null);
      if ((!e || name.endsWith('.word.json') || (e.state !== 'running' && e.sentAt)) && now - fs.statSync(file).mtimeMs > KEEP_MS) fs.unlinkSync(file);
    } catch { /* gone */ }
  }
}

/** The CLIs that Metorite may update here now: the person agreed, and the install is native. @param {(agent:string)=>boolean} may */
export function updatable(may) {
  return UPDATE_CLI_KEYS.filter((id) => {
    try {
      const program = may(id) && getAdapter(id).programs.map((p) => findProgram(p)).find(Boolean);
      return Boolean(program) && cliFacts(id, /** @type {string} */ (program)).install === 'native';
    } catch { return false; } // a bad agents.json
  });
}
