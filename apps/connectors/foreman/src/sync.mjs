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
 * What the read did and the sync does not: it reports no link to a session, and
 * it starts no job with Remote Control. It still closes the old sessions.
 */
import { boundFolders } from './bindings.mjs';
import { whoIs } from './connect.mjs';
import { connectionInfo, loadRunner, loadToken, NOT_CONNECTED, savedOrganization, seatStamp } from './connection.mjs';
import { agentRows, log, newForeman, runForeman } from './forge.mjs';
import { machineKey } from './machine.mjs';
import { createReader } from './metorite.mjs';
import { settings, testOn } from './store.mjs';
import { NO_REMOTE, isOff, newWatcher, tidy } from './watch.mjs';

/** A test gives a made-up number, so it needs no number of its own system. */
const sys = () => (testOn() && process.env.FOREMAN_TEST_MACHINE ? { platform: /** @type {const} */ ('linux'), readFile: () => String(process.env.FOREMAN_TEST_MACHINE) } : {});

/**
 * Read the inputs, and make the loop. It throws one sentence when an input is not there.
 * `limit` is what the person gave to `foreman watch`: it can only make the report smaller.
 * @param {{limit:{agent:string|null,folder:string|null},once:boolean,quiet:boolean,save:(state:string,waitS:number)=>void}} o
 */
export async function prepareSync(o) {
  const stamp = seatStamp(); // first: each later read is of these two files, or nothing is sent
  if (!connectionInfo()) throw new Error(NOT_CONNECTED);
  loadRunner(); // a file that does not open says so before any call
  const org = savedOrganization() ?? (await whoIs(createReader(loadToken()))).organizationId;
  if (!org) throw new Error('Metorite did not say which organization this machine is in, so no sync runs. Run: foreman connect');
  const same = () => seatStamp() === stamp;
  const end = new AbortController();
  let off = isOff();
  let last = '';
  let error = '';
  let syncs = 0;
  /** @type {{run:string,task:string,job:string}[]} */
  const started = [];
  const say = (t) => { last = t; const line = log(t); if (!o.quiet) console.log(line); };
  const f = newForeman({
    machine: machineKey(org, sys()), folders: [], org, say,
    readAgents: () => agentRows().filter((a) => !o.limit.agent || a.agent === o.limit.agent),
    readFolders: () => {
      off = isOff();
      return off ? [] : boundFolders(org).filter((x) => !o.limit.folder || x.path === o.limit.folder);
    },
    // The check comes after the read, so the token is of the organization of the folders in this report.
    token: () => { const t = loadRunner(); if (!same()) throw new Error('The sign-in of this machine changed. Foreman reads it again.'); return t; },
    mayStart: () => !isOff() && same(),
    changed: () => { if (!same()) end.abort(); return !same() || isOff() !== off; },
  });
  const w = newWatcher({ agent: '', folder: '', say });
  return {
    run: () => {
      if (!o.once) say(`The sync with Metorite runs here. Each order names its agent and its folder. Press Ctrl+C to end it.${settings().remoteControl ? ` ${NO_REMOTE}` : ''}`);
      return runForeman(f, {
        signal: end.signal, once: o.once,
        onCycle: (r) => {
          // With --once, the first sync is the answer. A later one only tells a refusal.
          if (!o.once || syncs === 0) error = r.error ? last : '';
          syncs += 1;
          if (o.once) started.push(...f.started);
          o.save(error || (off ? 'Watching is off. A stop still arrives.' : 'All is well.'), Math.round(r.waitMs / 1000));
          try { tidy(w, Date.now()); } catch { /* the next sync tries again */ }
        },
      });
    },
    started: () => started,
    error: () => error,
  };
}
