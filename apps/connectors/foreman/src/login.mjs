// @ts-check
/**
 * Which account a CLI uses in the environment of this process (READY-1b,
 * metorite_forge.md §21.3). The adapter says what identifies it. The answer holds two
 * digests and no name, no address, no token and no path, because a job file keeps it.
 */
import crypto from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import { findProgram, runShort } from './resolve.mjs';

/** A start of a job waits this long at most for the status command. */
const LOGIN_MS = 5000;

/** @typedef {{config:string,account:string|null}} Login `account` is null when the CLI did not say it. */

/** @param {string} folder */
function folderId(folder) {
  let real = path.resolve(folder);
  try { real = fs.realpathSync.native(real); } catch { /* not made yet */ }
  return crypto.createHash('sha256').update(real).digest('hex').slice(0, 12);
}

/** The login of a CLI now, or null when its adapter does not say what identifies an account. @param {import('./adapters.mjs').Adapter} a @returns {Login|null} */
export function loginOf(a) {
  if (!a.account) return null;
  const program = a.status ? a.programs.map((p) => findProgram(p)).find(Boolean) : null;
  const s = program && a.status ? runShort(program, a.status.args, LOGIN_MS) : null;
  return { config: folderId(a.account.folder()), account: s && s.ok ? a.account.id(s.stdout) : null };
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
