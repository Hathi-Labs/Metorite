// @ts-check
/**
 * `update/lock`: one process at a time moves the folders of an installed Foreman (APP-4c-2, metorite_forge.md §22.5, U19).
 *
 * The swap, the guard, the download, the installer and `foreman uninstall` take it. The start of a job reads it inside
 * the store lock. A program that the install command did not make has no such lock.
 */
import fs from 'node:fs';
import os from 'node:os';
import { isInside } from '../safety.mjs';
import { installedBase } from '../store.mjs';
import { held, match, ownStart, takeLock } from './guard.mjs';
import { places, readState, saveState } from './state.mjs';

/** Another process moves the folders of this program now, so no new work may start. It costs one read when there is no lock, and Windows gets one question in 10 seconds at most (`held`). */
export function updateMoves(base = installedBase()) { return base !== null && held(places(base).lock); }

/**
 * Throw when no job may start now. The code tells the sync to hold the order. A start calls it before the store lock, where
 * a question to Windows holds nobody, and again inside it, where the answer counts.
 */
export function noMove() {
  if (updateMoves()) throw Object.assign(new Error('A new Foreman is being put in its place now. Wait a minute, then run the command again.'), { code: 'updating' });
}

/** Take the lock, or null: another process holds it, or `start` is null. @param {string} base @param {string|null} [start] */
export function lockUpdate(base, start = ownStart()) {
  const at = places(base);
  fs.mkdirSync(at.dir, { recursive: true, mode: 0o700 });
  return takeLock(at.lock, start);
}

/** True while a guard runs. One whose start time does not read counts as living. @param {string} base */
export const guardLives = (base) => held(places(base).guard);

/** Windows renames no folder that is the current folder of a process. So a program that stays leaves the folder of Foreman (U24). */
export function leaveProgram(base = installedBase()) {
  try { if (base !== null && isInside(base, fs.realpathSync.native(process.cwd()))) process.chdir(os.homedir()); } catch { try { process.chdir(os.homedir()); } catch { /* it stays */ } }
}

const sleep = (/** @type {number} */ ms) => new Promise((r) => { setTimeout(r, ms); });
/**
 * For the installer and `foreman uninstall` (U25): take the lock, end the guard and close the trial. After this, nobody
 * else moves a folder. It throws when it cannot, and then nothing changed. Returns the release.
 * @param {string} base @param {string} nothing what the command says it did not do @param {number} [waitMs]
 */
export async function takeFolders(base, nothing, waitMs = 60000) {
  const until = performance.now() + waitMs;
  // With no start time of our own, our process id alone holds the lock. That is safe: nobody ends a process for it.
  const take = () => { try { return lockUpdate(base, ownStart() ?? ''); } catch (e) { throw new Error(`Foreman cannot write in "${base}" (${/** @type {any} */ (e).code ?? 'error'}), so it ${nothing}. Repair that folder, then run the command again.`); } };
  let release = take();
  while (!release && performance.now() < until) { await sleep(250); release = take(); }
  if (!release) throw new Error(`An update of Foreman works in its folder now, so Foreman ${nothing}. Wait 10 minutes, then run the command again.`);
  try {
    const text = (() => { try { return fs.readFileSync(places(base).guard, 'utf8'); } catch { return null; } })();
    // One process, and only when the start time is the saved one.
    if (match(text) === 'same') process.kill(Number(String(text).split('\n')[0]), 'SIGKILL');
    for (const end = performance.now() + 10000; guardLives(base);) {
      if (performance.now() > end) throw new Error(`The check of the last update did not end, so Foreman ${nothing}. Wait 10 minutes, then run the command again.`);
      await sleep(100);
    }
    fs.rmSync(places(base).guard, { force: true });
    const s = readState(base);
    if (s?.trial || s?.phase === 'trial') saveState(base, s, { phase: 'none', trial: null });
    return release;
  } catch (e) { release(); throw e; }
}
