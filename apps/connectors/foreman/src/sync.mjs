// @ts-check
/**
 * The sync loop in `foreman watch` (FORGE-7b, task 5960, metorite_forge.md
 * §14.2). With a saved runner token, this takes the place of the read of the
 * runs. It gives forge.mjs its inputs, and it says when nothing may start:
 *
 * - Watching is off: the sync goes on, so a stop still arrives. The report names
 *   no folder, so Metorite hands out no order. An order that comes down all the
 *   same starts nothing.
 * - A sign-in changed: this loop sends nothing more, and it ends. `foreman watch`
 *   then reads both sign-ins again.
 *
 * After each sync it closes the old sessions, and it reports the link of each new
 * one (FORGE-7c). The runner token cannot report, so the first token does it, beside
 * the loop: a slow report delays no sync and no stop, and an error ends nothing.
 *
 * The work log goes beside the loop too (SRV-5b, §23.5 D). Its sender has its own timer, and no
 * answer of the log changes the sync, its error count or its state.
 */
import { boundFolders } from './bindings.mjs';
import { whoIs } from './connect.mjs';
import { connectionInfo, loadRunner, loadToken, NOT_CONNECTED, savedOrganization, runnerStamp, seatStamp } from './connection.mjs';
import { agentRows, log, newForeman, outside, readJournal, runForeman } from './forge.mjs';
import { machineKey } from './machine.mjs';
import { createLogger, createReader, refusedKind } from './metorite.mjs';
import { reportReach } from './reach.mjs';
import { settings, testNumber, testOn } from './store.mjs';
import { isOff, newWatcher, tidy } from './watch.mjs';
import { newSender } from './worklog.mjs';

/** A test gives a made-up number, so it needs no number of its own system. */
const sys = () => (testOn() && process.env.FOREMAN_TEST_MACHINE ? { platform: /** @type {const} */ ('linux'), readFile: () => String(process.env.FOREMAN_TEST_MACHINE) } : {});

/** The most that `--once` waits for its report. */
const LAST_REPORT_MS = 30000;
/** The report that runs now. One for the whole process, so two never overlap, also after a new sign-in. @type {Promise<void>|null} */
let reporting = null;
/** The sender of the work log. One for the whole process: after a new sign-in, the next one waits for this one. @type {Promise<void>} */
let sending = Promise.resolve();
/** The most that one call of the log takes. */
const LOG_CALL_MS = 30000;

/** Wait, and end at once when the loop ends. @param {number} ms @param {AbortSignal} signal */
const rest = (ms, signal) => new Promise((resolve) => {
  if (signal.aborted) { resolve(undefined); return; }
  const done = () => { clearTimeout(timer); signal.removeEventListener('abort', done); resolve(undefined); };
  const timer = setTimeout(done, ms);
  signal.addEventListener('abort', done);
});

/** Send the work log until the loop ends. No error leaves here. @param {ReturnType<typeof newSender>} sender @param {AbortSignal} signal */
async function sendLog(sender, signal) {
  while (!signal.aborted) {
    let ms = 60000;
    try { ms = await sender.pass(); } catch { /* the disk: the next pass tries again */ }
    await rest(testNumber('FOREMAN_LOG_WAIT_MS') ?? ms, signal);
  }
}

/**
 * May Metorite update this CLI here now (§20.6)? The person must agree. `--once` takes no
 * order, because it does not wait for the result. A given `--agent` leaves each other CLI out.
 * @param {string} agent @param {{limit:{agent:string|null},once:boolean}} o
 */
export const mayUpdate = (agent, o) => !o.once && settings().cliUpdates && (!o.limit.agent || o.limit.agent === agent);

/**
 * Read the inputs, and make the loop. It throws one sentence when an input is not there.
 * `limit` is what the person gave to `foreman watch`: it can only make the report smaller.
 * @param {{limit:{agent:string|null,folder:string|null},once:boolean,quiet:boolean,save:(state:string,waitS:number,refused:'revoked'|'later'|null)=>void,heard?:(latest:unknown)=>void,swap?:ReturnType<import('./selfupdate/swap.mjs').newSwap>|null}} o
 *   `heard` gets the `latest` of each good answer (§22.5 U12). It starts a look beside this loop, and it never throws.
 *   `swap` runs between two syncs, and in a trial nothing starts (§22.5 U19 to U21).
 */
export async function prepareSync(o) {
  const stamp = seatStamp(); // first: each later read is of these two files, or nothing is sent
  if (!connectionInfo()) throw outside(new Error(NOT_CONNECTED), 'changed');
  /** A file that does not open is no fault of this version (§22.5 U23). @template T @param {() => T} fn @returns {T} */
  const opened = (fn) => { try { return fn(); } catch (e) { throw outside(e, 'token'); } };
  opened(loadRunner); // a file that does not open says so before any call
  const org = savedOrganization() ?? (await whoIs(createReader(opened(loadToken)))).organizationId;
  if (!org) throw outside(new Error('Metorite did not say which organization this machine is in, so no sync runs. Run: foreman connect'), 'changed');
  const same = () => seatStamp() === stamp;
  const end = new AbortController();
  let off = isOff();
  let last = '';
  let error = '';
  let syncs = 0;
  /** @type {{run:string,task:string,job:string}[]} */
  const started = [];
  const say = (t) => { last = t; const line = log(t); if (!o.quiet) console.log(line); };
  /** @type {string|null} */
  let token = null;
  /** The first token, and only while it is the one of `org`. The check comes after the read. */
  const first = () => {
    token ??= loadToken(undefined, 10000);
    if (!same()) throw new Error('The sign-in of this machine changed.');
    return createReader(token);
  };
  const report = () => {
    if (reporting) return;
    /** @type {any} */
    let r = null;
    // The reader is made at the first call, so a pass with nothing to say opens no token.
    const write = async (name, args) => { if (!same()) throw new Error('The sign-in of this machine changed.'); r ??= first(); return r.write(name, args); };
    reporting = reportReach({ write }, org, { list: false }).catch(() => {}).finally(() => { reporting = null; });
  };
  const f = newForeman({
    machine: machineKey(org, sys()), folders: [], org, say,
    readAgents: () => agentRows().filter((a) => !o.limit.agent || a.agent === o.limit.agent),
    readFolders: () => {
      off = isOff();
      return off ? [] : boundFolders(org).filter((x) => !o.limit.folder || x.path === o.limit.folder);
    },
    // The check comes after the read, so the token is of the organization of the folders in this report.
    token: () => { const t = opened(loadRunner); if (!same()) throw outside(new Error('The sign-in of this machine changed. Foreman reads it again.'), 'changed'); return t; },
    answered: (word) => o.swap?.result(word),
    reader: first,
    mayStart: () => !isOff() && same() && !o.swap?.trial(),
    // An update order (§20.6) needs the consent of the person, and not that watching is on.
    signedIn: same,
    mayUpdate: (agent) => mayUpdate(agent, o),
    changed: () => { if (!same()) end.abort(); return !same() || isOff() !== off; },
  });
  const w = newWatcher({ agent: '', folder: '', say });
  const logEnd = new AbortController();
  const seat = runnerStamp();
  /** The runner token of the log. It stays good while `same` is true. @type {string|null} */
  let runner = null;
  const sender = newSender({
    org, seat, instance: f.instance, entries: readJournal, same,
    post: async (body) => {
      runner ??= loadRunner();
      if (!same() || logEnd.signal.aborted) throw new Error('The sign-in of this machine changed.'); // right before the call
      const call = new AbortController();
      const stop = () => call.abort();
      const timer = setTimeout(stop, LOG_CALL_MS);
      logEnd.signal.addEventListener('abort', stop);
      try { return await createLogger(runner).post(body, call.signal); } finally { clearTimeout(timer); logEnd.signal.removeEventListener('abort', stop); }
    },
  });
  let logs = false;
  return {
    run: async () => {
      if (!o.once) say('The sync with Metorite runs here. Each order names its agent and its folder. Press Ctrl+C to end it.');
      const how = await runForeman(f, {
        signal: end.signal, once: o.once, before: async () => await o.swap?.before() ?? false,
        onCycle: (r) => {
          // With --once, the first sync is the answer. A later one only tells a refusal.
          if (!o.once || syncs === 0) error = r.error ? last : '';
          syncs += 1;
          if (!o.once && !logs) { logs = true; sending = sending.then(() => sendLog(sender, logEnd.signal)); } // this loop holds the lock now
          if (o.once) started.push(...f.started);
          o.save(error || (off ? 'Watching is off. A stop still arrives.' : o.swap?.note() ?? 'All is well.'), Math.round(r.waitMs / 1000), error ? refusedKind(r.error) : null);
          if (!r.error && !o.once) o.heard?.(r.latest);
          try { tidy(w, Date.now()); } catch { /* the next sync tries again */ }
          report();
        },
      }).finally(() => logEnd.abort());
      if (o.once && reporting) { // no later sync sends it
        /** @type {any} */
        let timer;
        await Promise.race([reporting, new Promise((r) => { timer = setTimeout(r, LAST_REPORT_MS); })]);
        clearTimeout(timer);
      }
      return how;
    },
    started: () => started,
    error: () => error,
  };
}
