// @ts-check
/**
 * `update/lock`: one process at a time moves the folders of an installed Foreman (APP-4c-2, metorite_forge.md §21.5, U19).
 *
 * The swap, the guard, the download, the installer and `foreman uninstall` take it. The start of a job reads it inside
 * the store lock. A program that the install command did not make has no such lock.
 */
import fs from 'node:fs';
import { installedBase } from '../store.mjs';
import { held, match, takeLock } from './guard.mjs';
import { places, readState, saveState } from './state.mjs';

/** Another process moves the folders of this program now, so no new work may start. It costs one read when there is no lock. */
export function updateMoves(base = installedBase()) { return base !== null && held(places(base).lock); }

/** Throw when no job may start now. The caller holds the store lock. The code tells the sync to hold the order. */
export function noMove() {
  if (updateMoves()) throw Object.assign(new Error('A new Foreman is being put in its place now. Wait a minute, then run the command again.'), { code: 'updating' });
}

/** Take the lock, or null: another process holds it, or our own start time does not read. @param {string} base */
export function lockUpdate(base) {
  const at = places(base);
  fs.mkdirSync(at.dir, { recursive: true, mode: 0o700 });
  return takeLock(at.lock);
}

/** True while a guard runs. One whose start time does not read counts as living. @param {string} base */
export const guardLives = (base) => held(places(base).guard);

const sleep = (/** @type {number} */ ms) => new Promise((r) => { setTimeout(r, ms); });
/**
 * For the installer and `foreman uninstall` (U25): take the lock, end the guard and close the trial. After this, nobody
 * else moves a folder. It throws when it cannot, and then nothing changed. Returns the release.
 * @param {string} base @param {string} nothing what the command says it did not do @param {number} [waitMs]
 */
export async function takeFolders(base, nothing, waitMs = 60000) {
  const until = performance.now() + waitMs;
  let release = lockUpdate(base);
  while (!release && performance.now() < until) { await sleep(250); release = lockUpdate(base); }
  if (!release) throw new Error(`An update of Foreman works in its folder now, so Foreman ${nothing}. Wait 10 minutes, then run the command again.`);
  try {
    const text = (() => { try { return fs.readFileSync(places(base).guard, 'utf8'); } catch { return null; } })();
    // One process, and only when the start time is the saved one.
    if (match(text) === 'same') process.kill(Number(String(text).split('\n')[0]), 'SIGKILL');
    for (const end = performance.now() + 10000; guardLives(base);) {
      if (performance.now() > end) throw new Error(`The check of the last update did not end, so Foreman ${nothing}. Wait 10 minutes, then run the command again.`);
      await sleep(100);
    }
    const s = readState(base);
    if (s?.trial || s?.phase === 'trial') saveState(base, s, { phase: 'none', trial: null });
    return release;
  } catch (e) { release(); throw e; }
}
