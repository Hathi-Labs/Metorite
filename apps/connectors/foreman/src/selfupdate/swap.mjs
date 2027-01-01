// @ts-check
/**
 * The swap of an installed Foreman, and what a watcher does in a trial and after it (APP-4c-2, metorite_forge.md §22.5,
 * U19 to U25). `foreman watch` makes one of these, and it asks `before` between two syncs. guard.mjs watches the new
 * program from outside, and it alone goes back. A program that the install command did not make does nothing here.
 */
import crypto from 'node:crypto';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { readOrders } from '../cliorder.mjs';
import { hasRunner } from '../connection.mjs';
import { FOREMAN_VERSION, readJournal, trialWord } from '../forge.mjs';
import { holdsSlot, listJobs } from '../jobs.mjs';
import { sessionWorks } from '../reach.mjs';
import { spawnScreen, staysText, stopScreen } from '../screen/desktop.mjs';
import { isServiceWatcher, serviceHome, serviceUnit } from '../service.mjs';
import { homeDir, inHome, installedBase, readJson, updateRuns, withLock, writeJson } from '../store.mjs';
import { alive } from '../tree.mjs';
import { launcherOf, startGuard } from './first.mjs';
import { readyVersion } from './get.mjs';
import { aside, bootMark, move, ownStart, step, there, versionIn } from './guard.mjs';
import { guardLives, lockUpdate } from './lock.mjs';
import { DAY_MS, GAP_MS, closeTrial, places, readPress, readState, refusedWith, saveState } from './state.mjs';

/** `quiet`: two looks for work. `sync`: the age of the last good sync. `move`: a rename that fails. `limit`: the trial. */
const TIMES = { quiet: 60000, sync: 5 * 60000, move: 5000, guard: 30000, limit: 180000 };
/** The third return that counts refuses the version (U23). */
const RETURNS = 3;
/** A trial that is older than this, and that no guard decides, ends by the outcome rules (U21). */
const TRIAL_MS = 30 * 60000;
const sleep = (/** @type {number} */ ms) => new Promise((r) => { setTimeout(r, ms); });

/** Each Foreman home that this machine can know: our own, the one of the service, and the default one. */
function knownHomes() {
  let service = null;
  try { service = serviceHome(); } catch { /* no service manager here */ }
  return [...new Set([homeDir(), service, path.join(os.homedir(), '.metorite', 'foreman')].filter((d) => d !== null).map((d) => path.resolve(d)))];
}

/** A job that lost its supervisor holds nothing. A supervisor from before the last start of this PC is gone. @param {any} job */
const supervisorLives = (job) => Number.isInteger(job.supervisorPid) && alive(job.supervisorPid) && Date.now() - Date.parse(job.turnStartedAt || job.startedAt) < os.uptime() * 1000;
/** Does an agent or an update of a CLI work with this Foreman home (U19)? What does not read counts as work. */
export function works() {
  try {
    return updateRuns() || readOrders().some((o) => o.state === 'running') || readJournal().some((e) => e.state === 'checking')
      || listJobs({ all: true }).some((j) => holdsSlot(j.status) || (j.status === 'lost' && supervisorLives(j)) || sessionWorks(j));
  } catch { return true; }
}

/**
 * `say` writes a line of the log. The rest is for a test: `keys` counts only with FOREMAN_TEST=1.
 * @param {{say:(t:string)=>void,base?:string|null,current?:string,keys?:readonly string[],homes?:()=>string[],
 *   service?:()=>Promise<boolean|null>,unit?:()=>string|null,times?:Partial<typeof TIMES>,exit?:()=>void,
 *   screen?:()=>Promise<boolean|null>,platform?:string,node?:string}} o
 */
export function newSwap({ say, base = installedBase(), current = FOREMAN_VERSION, keys, homes = knownHomes, service = isServiceWatcher, unit = serviceUnit, times = {}, exit = () => process.exit(0), screen = renewScreen, platform, node }) {
  const t = { ...TIMES, ...times };
  const at = base === null ? null : places(base);
  /** Our own proof, while the trial of this version is open. @type {any} */ let proof = null;
  /** The first result of this process, for the count of a return. @type {string|null} */ let first = null;
  /** The last good answer, on two clocks: a PC that slept has an old one. */ let good = { mono: -Infinity, wall: -Infinity };
  /** The first of two looks that found no work. @type {number|null} */ let quiet = null;
  let askAt = -Infinity; let swapAt = -Infinity; let nobodyAt = -Infinity; let cleanAt = -Infinity; let told = '';
  /** Is this the watcher of the service? Only that one writes (U15). @type {boolean|null} */ let ours = null;
  /** The last word of a sync, for a proof that begins late. @type {string|null} */ let word = null;
  /** The last "Update now" that this process used, also when no state can be saved (U26). @type {number|null} */ let used = null;
  /** The state did not read yet, so `begin` still has to look. */ let begun = false;
  /** The last state that did read. One read that fails must not start a job in a trial. @type {import('./state.mjs').State|null} */ let seen = null;
  const state = () => { const s = base === null ? null : readState(base); seen = s ?? seen; return s; };
  const ask = async () => { try { return await service(); } catch { return null; } };
  /** A question at most each 10 minutes, until the answer is yes. */
  async function mine() {
    if (ours !== true && performance.now() >= askAt) { ours = await ask(); askAt = performance.now() + GAP_MS; }
    return ours === true;
  }
  /** The service file, or null with no service. When the service manager does not say it, the one of the trial counts. */
  const file = (/** @type {import('./state.mjs').Trial|null|undefined} */ trial) => { try { return unit(); } catch { return trial && there(trial.service) ? trial.service : null; } };
  /** @type {NodeJS.Timeout|undefined} */ let later;
  /** A disk or a scanner can stop this write, and the next sync can be 15 minutes away. So it tries again each second. */
  const prove = () => { clearTimeout(later); if (proof) try { writeJson(/** @type {any} */ (at).proof, proof); } catch { later = setTimeout(prove, 1000).unref(); } };

  const old = (/** @type {import('./state.mjs').Trial|null|undefined} */ trial) => Math.abs(Date.now() - Number(trial?.at)) > TRIAL_MS;
  /** No job starts in a trial. It ends for this question when no service is here to decide it, or when nobody decides it any more. */
  function held() {
    const s = state() ?? seen;
    return s?.phase === 'trial' && file(s.trial) !== null && (!old(s.trial) || guardLives(/** @type {string} */ (base)));
  }

  /** A trial that is open. The guard decides it, and this starts a new guard when none lives (U21). */
  async function inTrial() {
    if (guardLives(/** @type {string} */ (base)) || !await mine()) return;
    const release = lockUpdate(/** @type {string} */ (base));
    if (!release) return;
    try {
      const s = state();
      if (s?.phase !== 'trial' || guardLives(/** @type {string} */ (base))) return;
      const trial = s.trial;
      // A return that did not end yet goes on, and its age says nothing.
      if (!trial || trial.version !== current || (trial.outcome !== 'back' && old(trial))) { closeTrial(/** @type {string} */ (base), s); say(`The trial of Foreman ${trial?.version ?? ''} is over, and version ${current} runs.`); return; }
      const unitFile = file(trial) ?? trial.service;
      if (there(unitFile) && startGuard(/** @type {string} */ (base), trial, unitFile, { launcher: launcherOf(), waitMs: t.guard })) say('The check of this new Foreman goes on.');
    } finally { release(); }
  }

  /** The folder `app` is gone, and no guard lives. Put the old one back, and end (U21). */
  function noProgram() {
    const a = /** @type {NonNullable<typeof at>} */ (at);
    if (guardLives(/** @type {string} */ (base))) return false;
    const release = lockUpdate(/** @type {string} */ (base));
    if (!release) return false; // the installer or a guard works here
    try {
      if (!there(a.app) && there(a.old) && !guardLives(/** @type {string} */ (base))) { move(a.old, a.app, t.move); say('The program of Foreman was not in its place. The version before is back.'); return true; }
    } catch { /* the next look tries again */ } finally { release(); }
    return false;
  }

  /** What is left to do after a trial: count the return, renew the screen, and delete the old folders. @param {import('./state.mjs').State} s */
  function after(s) {
    const b = /** @type {string} */ (base);
    const trial = s.trial;
    if (trial?.count && first !== null) {
      // With no good answer now, the cause of the return is outside the version (U23).
      const n = first === 'good' ? (s.returns?.version === trial.version ? s.returns.n : 0) + 1 : 0;
      s = saveState(b, s, { trial: { ...trial, count: false }, ...(n ? { returns: { version: trial.version, n } } : {}), ...(n >= RETURNS ? { refused: refusedWith(s, trial.version) } : {}) });
    }
    if (s.trial?.screen) {
      saveState(b, s, { trial: { ...s.trial, screen: false } });
      cleanAt = performance.now() + t.quiet; // the old screen still runs for a moment
      void screen().then((r) => { if (r === null) say(staysText()); }).catch(() => {});
      return;
    }
    if (performance.now() >= cleanAt) { cleanAt = performance.now() + GAP_MS; clean(b); }
  }

  /** The last act of the old program (U20). It returns only when it swapped nothing. @returns {Promise<void>} */
  async function swap(/** @type {number|null} */ press) {
    const b = /** @type {string} */ (base);
    const a = /** @type {NonNullable<typeof at>} */ (at);
    const release = lockUpdate(b);
    if (!release) return;
    /** @type {ReturnType<typeof startGuard>} */ let guard = null;
    let version = '';
    try {
      // A start reads our lock inside the store lock. So each job that this does not see is held.
      if (homes().some((h) => inHome(h, () => withLock(works), false))) { quiet = null; return; }
      used = press; // one press skips one wait
      const s = state();
      if (s?.phase !== 'ready') return;
      version = readyVersion({ base: b, keys, current, ...(platform ? { platform } : {}), ...(node ? { node } : {}) }) ?? '';
      if (!version) { saveState(b, s, { phase: 'none', nextTry: Date.now(), pressUsed: press }); say('The new Foreman that waited here does not count any more. Foreman looks again.'); return; }
      const unitFile = unit();
      if (!unitFile) return;
      const trial = { id: crypto.randomBytes(8).toString('hex'), version, from: current, by: `${process.pid}\n${ownStart()}`, boot: bootMark(), at: Date.now(), home: homeDir(), limit: t.limit, service: unitFile, outcome: null };
      saveState(b, s, { phase: 'trial', waits: null, pressUsed: press, trial });
      step('trial');
      aside(a.old, b, t.move);
      step('aside');
      guard = startGuard(b, trial, unitFile, { launcher: launcherOf(), fresh: true, waitMs: t.guard });
      if (!guard) throw new Error('guard');
      step('guard');
      say(`Foreman ${version} takes the place of ${current} now. This watcher ends, and the service starts the new one.`);
      await sleep(20); // Node hears here that the guard ended
      if (guard.exitCode !== null || guard.signalCode !== null) throw new Error('guard');
      move(a.app, a.old, t.move);
      step('first');
      try { move(a.next, a.app, t.move); } catch (e) { move(a.old, a.app, t.move); throw e; }
      step('second');
      release();
      exit(); // nothing of the new folder is loaded into this program
    } catch {
      quiet = null;
      swapAt = performance.now() + GAP_MS; // also when no state can be saved
      if (!there(a.app)) { release(); exit(); return; } // the guard puts the old folder back when this process is gone
      if (guard) { guard.kill('SIGKILL'); while (guard.exitCode === null && guard.signalCode === null) await sleep(20); fs.rmSync(a.guard, { force: true }); }
      const s = state();
      if (s?.phase === 'trial') closeTrial(b, s);
      say(`Foreman could not put version ${version} in its place. It goes on, and it tries again later.`);
    } finally { release(); }
  }

  /** Say in the trial of our own version that we live (U23). A state that does not read now can read at the next sync. */
  function show() {
    const s = begun || ours === false ? null : state();
    if (!s) return;
    begun = true;
    if (s.phase !== 'trial' || !s.trial || s.trial.version !== current) return;
    const was = readJson(/** @type {any} */ (at).proof, null);
    proof = { trial: s.trial.id, version: current, pid: process.pid, start: ownStart() ?? '', result: null, good: was?.trial === s.trial.id && was.version === current && was.good === true };
    prove();
  }
  /** @param {string} said */
  const result = (said) => {
    word = said;
    first ??= word;
    if (word === 'good') good = { mono: performance.now(), wall: Date.now() };
    show();
    if (!proof) return;
    const s = state();
    if (s && s.phase !== 'trial') { proof = null; return; }
    proof = { ...proof, result: word, good: proof.good || word === 'good' };
    prove();
  };
  return {
    /** The first act of a watcher: in the trial of its own version, it says that it lives (U23). Never one of a terminal. */
    async begin() {
      if (base === null) return;
      if ((state()?.phase ?? 'trial') === 'trial') ours = await ask();
      show();
    },
    /** The result of a sync, before any order of that answer. @param {string} word `good`, or a word of `trialWord` */
    result,
    /** An error that ended a sync, or this watcher. @param {any} e */
    failed: (e) => result(trialWord(e)),
    /** In a trial, no job starts here. */
    trial: held,
    /** What the window says of an update, or null. */
    note() {
      const s = state();
      if (s?.phase === 'trial' && s.trial?.outcome === 'back' && s.trial.version === current) return 'Foreman goes back to its version before. New agents wait until then. If this line stays, run the install command again.';
      if (held()) return 'Foreman checks its new version. New agents wait a few minutes.';
      if (s?.trial?.outcome === 'stays' && s.trial.version === current) return 'The last update of Foreman did not finish. Run the install command again.';
      return s?.phase === 'ready' && typeof s.waits === 'number' && Date.now() - s.waits > 7 * DAY_MS ? 'A new Foreman is ready. It waits for a moment when no agent works here.' : null;
    },
    /** Between two syncs. True: this watcher must end, because another program is in its place. @returns {Promise<boolean>} */
    async before() {
      try {
        if (base === null || !at) return false;
        if (!there(at.app)) return noProgram();
        const now = versionIn(at.app);
        if (now !== null && now !== current) { say(`Version ${now} of Foreman is here now, so this watcher of version ${current} ends.`); return true; }
        const s = state();
        if (!s) return false;
        if (s.phase === 'trial') {
          // One wrong "no" at the start would leave no proof for ever. So this asks again before each sync.
          if (ours === false && s.trial?.version === current) { ours = await ask(); show(); if (proof && word) result(word); }
          await inTrial();
          return false;
        }
        if (await mine()) after(s);
        const fresh = Math.max(performance.now() - good.mono, Math.abs(Date.now() - good.wall)) <= t.sync;
        const next = s.swaps && s.swaps.version === versionIn(at.next) ? s.swaps.next - Date.now() : 0; // the wait of this version alone (U20)
        const press = readPress(base);
        const pressed = press !== null && press !== used && press !== s.pressUsed; // a person asked, so the wait does not count (U26)
        const waits = !pressed && next > 0 && next <= DAY_MS;
        if (s.phase !== 'ready' || waits || !fresh || !hasRunner() || homes().some((h) => inHome(h, works, false))) { quiet = null; return false; }
        quiet ??= performance.now();
        if (performance.now() - quiet < t.quiet || (!pressed && performance.now() < swapAt) || performance.now() < nobodyAt) return false;
        if (await ask() !== true) { nobodyAt = performance.now() + GAP_MS; return false; }
        await swap(press);
      } catch (e) { // a file did not read or a disk is full: the watcher goes on, and it says so one time
        const why = String(/** @type {any} */ (e)?.code ?? /** @type {any} */ (e)?.name);
        if (why !== told) say(`The update of Foreman could not use a file: ${why}. Foreman goes on.`);
        told = why;
      }
      return false;
    },
  };
}

/** Stop the screen of the program before, and start it again when it ran (U25). Null: it did not stop. */
async function renewScreen() {
  const stopped = await stopScreen();
  if (stopped) spawnScreen();
  return stopped;
}

/** Delete `app.bad` and each `app.gone-*` that no program uses. Windows opens no program file that runs. @param {string} base */
function clean(base) {
  const left = fs.readdirSync(base).filter((n) => n === 'app.bad' || /^app\.gone-[0-9a-f]+$/.test(n)).map((n) => path.join(base, n));
  const release = left.length ? lockUpdate(base) : null;
  if (!release) return;
  try {
    for (const dir of left) {
      try {
        const exe = path.join(dir, 'foreman-app.exe');
        if (there(exe)) fs.closeSync(fs.openSync(exe, 'r+'));
        fs.rmSync(dir, { recursive: true, force: true });
      } catch { /* in use: a later look tries again */ }
    }
  } finally { release(); }
}
