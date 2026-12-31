// @ts-check
/**
 * Which account a CLI uses in the environment of this process (READY-1b,
 * metorite_forge.md §21.3). The adapter says what identifies it. The answer holds two
 * digests and no name, no address, no token and no path, because a job file keeps it.
 *
 * A plain digest of an address can be guessed. So each digest needs the random key of
 * this machine, `login.key` in the home of Foreman. The key and the digests stay on this
 * machine, and no report holds them.
 */
import crypto from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import { findProgram, runShort } from './resolve.mjs';
import { homeDir, withLock, writeFileAtomic } from './store.mjs';

/** A start of a job waits this long at most for the status command. */
const LOGIN_MS = 5000;

/** @typedef {{config:string,account:string|null}} Login `account` is null when the CLI did not say it. */

const KEY = /^[0-9a-f]{64}$/;

/**
 * The key of this machine. The first call makes it, inside the lock, so two calls at once
 * get one key. A file that is there but cannot be read now, such as a locked one on
 * Windows, throws. A new key would make each account look like another one.
 * @returns {string}
 */
function loginKey() {
  const file = path.join(homeDir(), 'login.key');
  const read = () => {
    let k = '';
    try { k = fs.readFileSync(file, 'utf8').trim(); } catch (e) { if (/** @type {any} */ (e).code !== 'ENOENT') throw e; }
    return KEY.test(k) ? k : null;
  };
  return read() ?? withLock(() => {
    const now = read();
    if (now) return now;
    const made = crypto.randomBytes(32).toString('hex');
    writeFileAtomic(file, made);
    return made;
  });
}

/** 16 hex characters that only this machine can make. @param {'folder'|'account'} kind @param {string} text */
export const loginDigest = (kind, text) => crypto.createHmac('sha256', loginKey()).update(`${kind}:${text}`).digest('hex').slice(0, 16);

/** @param {string} folder */
function folderId(folder) {
  let real = path.resolve(folder);
  try { real = fs.realpathSync.native(real); } catch { /* not made yet */ }
  return loginDigest('folder', real);
}

/** The login of a CLI now, or null when its adapter does not say what identifies an account, or with no key. @param {import('./adapters.mjs').Adapter} a @returns {Login|null} */
export function loginOf(a) {
  if (!a.account) return null;
  const program = a.status ? a.programs.map((p) => findProgram(p)).find(Boolean) : null;
  const s = program && a.status ? runShort(program, a.status.args, LOGIN_MS) : null;
  const id = s && s.ok ? a.account.id(s.stdout) : null;
  // With a home that takes no key, nothing is known: the job still starts, and its limit blocks for 15 minutes.
  try { return { config: folderId(a.account.folder()), account: id ? loginDigest('account', id) : null }; } catch { return null; }
}

/**
 * Is the login of a job the login of now? `other` needs proof: two folders or two
 * accounts that are known and differ. `same` needs proof too: one known account.
 * @param {Login|null|undefined} a @param {Login|null|undefined} b @returns {'same'|'other'|'unknown'}
 */
export function compareLogin(a, b) {
  if (a?.config && b?.config && a.config !== b.config) return 'other';
  if (!a?.account || !b?.account) return 'unknown';
  return a.account === b.account ? 'same' : 'other';
}
