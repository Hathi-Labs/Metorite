// @ts-check
/**
 * The work log of a job of the sync (SRV-5b, metorite_forge.md §23.5): what the agent said, and
 * one line for each step. It has two halves, and files of the job folder are between them.
 *
 * - The COLLECTOR runs in the supervisor. It gets only `said` and `steps` of an adapter, masks
 *   each text in memory, and writes one batch a minute to `<job>/worklog/<seq>-<yes>.json`.
 * - The SENDER runs in `foreman watch`, beside the sync (sync.mjs). It asks Metorite first if the
 *   log is on. Then it sends the same bytes until an answer, and deletes the file.
 *
 * ⚠️ THE YES. The sender saves the last answer with its organization, its runner token and a
 * number for that yes. No file means no. The collector keeps nothing with no yes. Each batch
 * names its yes, and a batch of another yes goes away. So no text from before a yes that this
 * Foreman heard leaves, and no text of organization A goes to organization B.
 *
 * ⚠️ This file reads no other output of a job. Each line is built again from a closed list of
 * keys. Fence: test/worklog.test.mjs.
 *
 * A failure here never stops a job and never changes the sync. This file uses no network.
 */
import fs from 'node:fs';
import path from 'node:path';
import { runnerStamp } from './connection.mjs';
import { jobDir, listJobIds, readJson, settings, testNumber, workLogYesFile, writeFileAtomic, writeJson } from './store.mjs';
import { maskSaid, SAID_MAX } from './worklogmask.mjs';

// ---- The wire (gateway/routes/foreman_log.py). Pinned by test/forge-wire.test.mjs. ----

/** The bounds of `agent_oauth.FOREMAN_LOG_*`. */
export const LOG_WIRE = Object.freeze({ BODY_BYTES: 96 * 1024, BATCHES_MAX: 12, BATCH_BYTES: 8 * 1024, LINES_MAX: 50, SAID_MAX, COUNT_MAX: 9999, WAIT_S: 60, CATCH_UP_S: 20, OFF_WAIT_S: 900 });
/** `foreman_log.STEP_KINDS`. */
export const STEP_KINDS = Object.freeze(['read', 'change', 'search', 'test', 'git', 'command', 'web', 'metorite', 'agent', 'other']);
/** `foreman_log.ROWS_PER_START`: the server keeps the newest ones, so no more wait here. */
export const WAITING_MAX = 60;
const SEQ_MAX = 1000000;
const MAX_WAIT_S = 900;

/** One minute of work in one batch. The first one goes sooner, so a person sees that the log lives. */
const BATCH_MS = 60000;
const FIRST_BATCH_MS = 15000;
/** The tools that wait for their result. More than this is no real session. */
const USES_MAX = 1000;

/**
 * @typedef {{start:string,org:string,seat:string|null}} LogOrder the start order of a job, its organization and the stamp of the runner token
 * @typedef {{at:string,said:string}|{at:string,k:string,n:number,failed:number}} Line
 * @typedef {{org:string,seat:string|null,yes:number}} Yes
 */

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;
const NAME = /^(\d{1,7})-(\d{1,16})\.json$/;
const bytes = (/** @type {string} */ t) => Buffer.byteLength(t);

/** The saved yes, or null. @returns {Yes|null} */
function savedYes() {
  const y = readJson(workLogYesFile(), null);
  return y && typeof y.org === 'string' && (y.seat === null || typeof y.seat === 'string') && Number.isSafeInteger(y.yes) && y.yes > 0 ? y : null;
}
const logDir = (/** @type {string} */ dir) => path.join(dir, 'worklog');
/** Metorite does not know the order of this job, so its log ended. @param {string} dir */
const endFile = (dir) => path.join(logDir(dir), 'end');
const remove = (/** @type {string} */ file) => { try { fs.unlinkSync(file); } catch { /* gone */ } };
/** @param {string} dir @returns {string[]} */
const filesOf = (dir) => { try { return fs.readdirSync(logDir(dir)); } catch { return []; } };

/** A line with the closed keys, or null. @param {any} l @returns {Line|null} */
function lineOf(l) {
  if (!l || typeof l !== 'object' || typeof l.at !== 'string' || !/^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z$/.test(l.at)) return null;
  if (typeof l.said === 'string') return l.said && [...l.said].length <= LOG_WIRE.SAID_MAX && !/\p{Cs}/u.test(l.said) ? { at: l.at, said: l.said } : null;
  const count = (/** @type {unknown} */ n, /** @type {number} */ low) => Number.isInteger(n) && Number(n) >= low && Number(n) <= LOG_WIRE.COUNT_MAX;
  return STEP_KINDS.includes(l.k) && count(l.n, 1) && count(l.failed, 0) ? { at: l.at, k: l.k, n: l.n, failed: l.failed } : null;
}
/** The bytes of one batch. @param {string} start @param {number} seq @param {Line[]} lines */
const batchOf = (start, seq, lines) => JSON.stringify({ start_id: start, seq, lines });

/** True when this file is a batch that the collector wrote: each key is known, and the bytes are the same again. @param {string} raw @param {string} start @param {number} seq */
function goodBatch(raw, start, seq) {
  try {
    const lines = JSON.parse(raw).lines.map(lineOf);
    return seq <= SEQ_MAX && lines.length >= 1 && lines.length <= LOG_WIRE.LINES_MAX && !lines.includes(null) && bytes(raw) <= LOG_WIRE.BATCH_BYTES && raw === batchOf(start, seq, lines);
  } catch { return false; }
}

// ---- The collector ----

/**
 * The log of turn 1 of one job. Each function can throw on a full disk only inside, so the
 * supervisor goes on. `stamp` is of the runner token that this machine has now. `folder` is where the agent works, and `env` is its environment.
 * @param {{dir:string,log:LogOrder,env:NodeJS.ProcessEnv,folder:string,now?:()=>number,mono?:()=>number,stamp?:()=>string|null}} o
 */
export function newCollector({ dir, log, env, folder, now = Date.now, mono = () => performance.now(), stamp = runnerStamp }) {
  const good = Boolean(log) && UUID.test(log.start) && typeof log.org === 'string';
  const first = testNumber('FOREMAN_LOG_BATCH_MS') ?? FIRST_BATCH_MS;
  const later = testNumber('FOREMAN_LOG_BATCH_MS') ?? BATCH_MS;
  /** @type {Line[]} */
  let lines = [];
  let size = 0;
  let seq = 0;
  let yes = 0;
  /** When the first content of this batch came. */
  let since = 0;
  /** @type {{k:string,at:string,files:Set<string>,bad:Set<string>,n:number,failed:number}|null} */
  let step = null;
  /** @type {Map<string,{k:string,file?:string}>} */
  const uses = new Map();

  /** The number of the yes that holds now for this job, or 0. */
  const may = () => {
    const y = good && settings().workLog && !fs.existsSync(endFile(dir)) ? savedYes() : null;
    return y && y.org === log.org && y.seat === log.seat && stamp() === log.seat ? y.yes : 0;
  };
  const drop = () => { lines = []; size = 0; step = null; uses.clear(); };
  /** True while the same yes holds. Else what is in memory goes. */
  const same = () => { const y = may(); if (y !== yes) { drop(); yes = y; } return y !== 0; };

  function write() {
    const mine = lines;
    lines = []; size = 0; since = mono();
    if (!mine.length || !same()) return;
    const at = seq;
    seq += 1; // also after a failure: the card then shows a gap
    if (at > SEQ_MAX) return;
    try {
      try { fs.mkdirSync(logDir(dir), { mode: 0o700 }); } catch (e) { if (/** @type {any} */ (e).code !== 'EEXIST') throw e; } // a job folder that is gone stays gone
      const old = filesOf(dir).map((n) => NAME.exec(n)).filter((m) => m !== null).sort((a, b) => Number(a[1]) - Number(b[1]));
      for (const m of old.slice(0, Math.max(0, old.length - WAITING_MAX + 1))) remove(path.join(logDir(dir), m[0]));
      writeFileAtomic(path.join(logDir(dir), `${at}-${yes}.json`), batchOf(log.start, at, mine));
    } catch {
      for (const n of filesOf(dir)) if (n.endsWith('.tmp')) remove(path.join(logDir(dir), n));
    }
  }
  /** @param {any} raw */
  function push(raw) {
    const line = lineOf(raw);
    if (!line) return;
    const more = bytes(JSON.stringify(line)) + 1;
    if (lines.length >= LOG_WIRE.LINES_MAX || size + more > LOG_WIRE.BATCH_BYTES - 120) { // 120: the keys around the lines
      const was = yes;
      write();
      if (yes !== was) return; // this line is of the yes before
    }
    if (!lines.length && !step) since = mono();
    lines.push(line); size += more;
  }
  function closeStep() {
    const s = step;
    step = null;
    if (s) push({ at: s.at, k: s.k, n: Math.min(LOG_WIRE.COUNT_MAX, s.n + s.files.size), failed: Math.min(LOG_WIRE.COUNT_MAX, s.failed + s.bad.size) });
  }
  /** One tool that ended. @param {{k:string,file?:string}} use @param {boolean} failed */
  function addStep(use, failed) {
    if (step && step.k !== use.k) closeStep();
    if (!step) {
      if (!lines.length) since = mono();
      step = { k: use.k, at: new Date(now()).toISOString(), files: new Set(), bad: new Set(), n: 0, failed: 0 };
    }
    if (use.file === undefined) { step.n += 1; step.failed += failed ? 1 : 0; } else { step.files.add(use.file); if (failed) step.bad.add(use.file); }
  }

  return {
    /** What one line of the agent gave. @param {string[]|undefined} said @param {import('./adapters.mjs').Step[]|undefined} steps */
    take(said, steps) {
      if (!same()) return;
      for (const s of said ?? []) {
        const masked = maskSaid(s, { env, folder });
        if (masked) { closeStep(); push({ at: new Date(now()).toISOString(), said: masked }); }
      }
      for (const s of steps ?? []) {
        if ('k' in s) {
          if (STEP_KINDS.includes(s.k) && uses.size < USES_MAX) uses.set(s.id, { k: s.k, file: s.file });
        } else {
          const use = uses.get(s.id);
          if (uses.delete(s.id) && use) addStep(use, s.failed === true);
        }
      }
    },
    /** Called some times in a second. One minute ends the open step and the batch. */
    tick() {
      if ((lines.length || step) && mono() - since >= (seq === 0 ? first : later)) { closeStep(); write(); }
    },
    /** The turn ended. */
    end() { closeStep(); write(); },
  };
}

// ---- The sender ----

/** Delete each batch that waits on this machine. */
function discard() {
  for (const id of listJobIds()) for (const n of filesOf(jobDir(id))) if (n !== 'end') remove(path.join(logDir(jobDir(id)), n));
}

/**
 * The sender of one sign-in. `pass()` makes one call at most, and it gives the milliseconds
 * until the next one. It never throws for an answer of Metorite.
 * @param {{org:string,seat:string|null,instance:string,entries:()=>{startId:string,org?:string,jobId?:string}[],
 *   post:(body:string)=>Promise<{on:boolean,wait_s:number,gone:string[]}>,same:()=>boolean,now?:()=>number}} o
 *   `entries` is the journal of the starts. `same` is false when the sign-in of this machine changed.
 */
export function newSender({ org, seat, instance, entries, post, same, now = Date.now }) {
  /** True after a yes that this sender heard. Until then a call holds no batch. */
  let asked = false;
  /** False until the first answer. A saved yes of an earlier run of Foreman holds only then. */
  let heard = false;
  /** The batches of a call that Metorite refused. Each one goes alone. @type {Set<string>} */
  const alone = new Set();
  const ms = (/** @type {number} */ s) => Math.min(MAX_WAIT_S, s) * 1000;

  function off() {
    heard = true;
    asked = false; // so the next yes has a new number, also when this file does not go
    alone.clear();
    remove(workLogYesFile());
    discard();
  }
  /** Save the yes of this answer. With a full disk there is no yes, so nothing waits and nothing goes. */
  function on() {
    const y = savedYes();
    if (y && y.org === org && y.seat === seat && (asked || !heard)) return;
    discard(); // what waits is of another yes, or of another organization
    try { writeJson(workLogYesFile(), { org, seat, yes: Math.max(now(), (y?.yes ?? 0) + 1) }); } catch { /* disk */ }
  }
  /** The batches that may go now, the oldest of each job first. */
  function waiting() {
    const y = savedYes();
    const out = [];
    if (!y || y.org !== org || y.seat !== seat) return out;
    for (const e of entries()) {
      if (e.org !== org || !e.jobId || !/^[0-9a-f]{8}$/.test(e.jobId)) continue;
      const dir = logDir(jobDir(e.jobId));
      const names = filesOf(jobDir(e.jobId)).map((n) => NAME.exec(n)).filter((m) => m !== null).sort((a, b) => Number(a[1]) - Number(b[1]));
      for (const m of names) {
        const file = path.join(dir, m[0]);
        let raw = null;
        try { if (Number(m[2]) === y.yes && fs.lstatSync(file).isFile() && fs.statSync(file).size <= LOG_WIRE.BATCH_BYTES) raw = fs.readFileSync(file, 'utf8'); } catch { continue; } // it went away
        if (raw !== null && goodBatch(raw, e.startId, Number(m[1]))) out.push({ file, raw, start: e.startId, dir });
        else remove(file);
      }
    }
    return out;
  }
  /** At most 12 batches and 96 KB. @param {ReturnType<typeof waiting>} all */
  function pick(all) {
    const one = all.find((b) => alone.has(b.file));
    if (one) return [one];
    alone.clear();
    const out = [];
    let size = bytes(bodyOf([]));
    for (const b of all) {
      size += bytes(b.raw) + 1;
      if (out.length >= LOG_WIRE.BATCHES_MAX || size > LOG_WIRE.BODY_BYTES) break;
      out.push(b);
    }
    return out;
  }
  /** The batches go as their files hold them. @param {{raw:string}[]} list */
  const bodyOf = (list) => `{"instance":${JSON.stringify(instance)},"batches":[${list.map((b) => b.raw).join(',')}]}`;

  return {
    async pass() {
      if (!settings().workLog) { off(); return ms(LOG_WIRE.WAIT_S); } // no call at all
      const list = asked ? pick(waiting()) : [];
      let answer;
      try {
        answer = await post(bodyOf(list));
      } catch (e) {
        const { kind, retryAfterS } = /** @type {any} */ (e) ?? {};
        if (!same()) return ms(LOG_WIRE.WAIT_S);
        if (kind === 'notyet') { off(); return ms(LOG_WIRE.OFF_WAIT_S); }
        if (kind === 'bad_body') {
          if (list.length === 1) { remove(list[0].file); alone.delete(list[0].file); } else for (const b of list) alone.add(b.file);
        }
        return ms(Math.max(LOG_WIRE.WAIT_S, retryAfterS ?? 0));
      }
      if (!same()) return ms(LOG_WIRE.WAIT_S); // the answer is for a sign-in that is gone
      if (!answer.on) { off(); return ms(Math.max(LOG_WIRE.OFF_WAIT_S, answer.wait_s)); }
      on();
      asked = true; heard = true;
      for (const b of list) { remove(b.file); alone.delete(b.file); }
      for (const id of answer.gone) {
        const b = list.find((x) => x.start === id.toLowerCase());
        if (!b) continue;
        try { fs.writeFileSync(path.join(b.dir, 'end'), '', { mode: 0o600 }); } catch { /* the folder is gone */ }
        for (const n of filesOf(path.dirname(b.dir))) if (n !== 'end') remove(path.join(b.dir, n));
      }
      return ms(Math.max(LOG_WIRE.CATCH_UP_S, answer.wait_s));
    },
  };
}
