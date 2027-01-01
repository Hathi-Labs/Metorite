// @ts-check
/**
 * The first import of `foreman.mjs` (APP-4c-2, metorite_forge.md §22.5, U21). The guard alone can put the old program back,
 * and it can die in a trial: a person ended it, or the PC started again. Then this starts a new one before any other
 * module of a new version runs, so a new version that crashes there still goes back. Only a file that does not load at
 * all comes before this one.
 *
 * It uses modules of Node and guard.mjs alone, it waits for nothing with `await`, and an error here stops nothing.
 */
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { spawn } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { block, held, json, ownStart, startOf, takeLock, there, versionIn, write } from './guard.mjs';

const WIN = process.platform === 'win32';
/** What the guard and the service manager need. So no token goes along. */
const ENV = /^(PATH|HOME|USERPROFILE|SYSTEMROOT|WINDIR|LOCALAPPDATA|APPDATA|TEMP|TMP|TMPDIR|USER|LOGNAME|XDG_RUNTIME_DIR|DBUS_SESSION_BUS_ADDRESS|FOREMAN_TEST|FOREMAN_TEST_CUT)$/i;

/** The parent of this watcher on Windows, for the guard. An empty text on another system. */
export const launcherOf = () => { const start = WIN ? startOf(process.ppid) : null; return start ? `${process.ppid}\n${start}` : ''; };

/**
 * Start the guard of the open trial, and wait until it says who it is. The caller holds the lock. Null: none started.
 * @param {string} base @param {{id:string,home:string,limit:number}} trial @param {string} service
 * @param {{launcher:string,fresh?:boolean,waitMs?:number}} o `fresh`: our own guard. In a trial, the copy of the old program is the better one
 */
export function startGuard(base, trial, service, { launcher, fresh = false, waitMs = 30000 }) {
  const copy = path.join(base, 'update', 'guard.mjs');
  if (fresh || !there(copy)) write(copy, fs.readFileSync(new URL('./guard.mjs', import.meta.url), 'utf8'));
  const env = Object.fromEntries(Object.entries(process.env).filter(([k]) => ENV.test(k)));
  const child = spawn(process.execPath, [copy, base, trial.home, service, String(trial.limit), launcher], { cwd: os.homedir(), detached: true, stdio: 'ignore', windowsHide: true, shell: false, env });
  child.on('error', () => {});
  child.unref();
  for (const end = performance.now() + waitMs; child.pid && performance.now() < end; block(50)) {
    let said = ['']; try { said = fs.readFileSync(path.join(base, 'update', 'guard'), 'utf8').split('\n'); } catch { /* not yet */ }
    if (said[0] === String(child.pid) && said[1] && said[2] === trial.id) return child;
    try { process.kill(child.pid, 0); } catch { break; }
  }
  child.kill('SIGKILL');
  return null;
}

/** Only for the exact command of the service: `foreman.mjs watch`, in the folder `app` of an installed Foreman. */
function heal() {
  const app = fileURLToPath(new URL('../..', import.meta.url)).replace(/[\\/]$/, '');
  if (process.argv.length !== 3 || process.argv[2] !== 'watch' || path.basename(app) !== 'app') return;
  const base = path.dirname(app);
  const at = (/** @type {string} */ n) => path.join(base, 'update', n);
  const open = () => { const s = json(at('state.json')); return s?.phase === 'trial' && s.trial?.version === versionIn(app) && !held(at('guard')) ? s.trial : null; };
  if (!open()) return;
  // A new install of the service gives its launcher on Windows a new name. A terminal has none there.
  const service = WIN ? process.env.FOREMAN_SERVICE : open()?.service;
  if (!service || !there(service) || !ownStart()) return;
  const release = takeLock(at('lock'));
  if (!release) return; // somebody works in the folders. The watcher looks again
  try { const trial = open(); if (trial) startGuard(base, trial, service, { launcher: launcherOf() }); } finally { release(); }
}
try { heal(); } catch { /* the watcher looks again before each sync */ }
