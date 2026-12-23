// @ts-check
/**
 * Facts about an installed coding CLI (metorite_forge.md §20, CLI-1): how it was
 * installed, the date of its program file, and which versions still run.
 * It reads files and `/proc` only. It writes nothing and makes no network call.
 * It never reads the arguments or the folder of a process.
 */
import fs from 'node:fs';
import path from 'node:path';
import { launchable } from './resolve.mjs';
import os from 'node:os';

/**
 * @typedef {{platform?:NodeJS.Platform,home?:string,uid?:number|null,
 *   realpath?:(p:string)=>string,mtime?:(p:string)=>Date,
 *   readdir?:(p:string)=>string[],readlink?:(p:string)=>string,owner?:(p:string)=>number}} Sys
 */

const sys = (/** @type {Sys} */ o = {}) => ({
  platform: o.platform ?? process.platform,
  home: o.home ?? os.homedir(),
  uid: o.uid !== undefined ? o.uid : process.getuid ? process.getuid() : null,
  realpath: o.realpath ?? ((p) => fs.realpathSync(p)),
  mtime: o.mtime ?? ((p) => fs.statSync(p).mtime),
  readdir: o.readdir ?? ((p) => fs.readdirSync(p)),
  readlink: o.readlink ?? ((p) => fs.readlinkSync(p)),
  owner: o.owner ?? ((p) => fs.statSync(p).uid),
});

/** The folder of the native versions of Claude Code, with a trailing separator. */
const versionsDir = (home) => path.join(home, '.local', 'share', 'claude', 'versions') + path.sep;

/** The file that really runs, behind a link or a Windows shim. */
function realProgram(program, s) {
  let target = program;
  try {
    const l = launchable(program);
    target = l.prefix[0] || l.command;
  } catch { /* A shim that Foreman cannot read: judge the path itself. */ }
  try { return s.realpath(target); } catch { return target; }
}

/**
 * Count the live processes of this user for each native version.
 * Null when the system has no `/proc`.
 * @returns {Record<string,number>|null}
 */
function liveVersions(s) {
  if (s.platform !== 'linux') return null;
  let pids;
  try { pids = s.readdir('/proc').filter((n) => /^\d+$/.test(n)); } catch { return null; }
  let dir = versionsDir(s.home);
  try { dir = s.realpath(dir) + path.sep; } catch { /* no versions folder */ }
  /** @type {Record<string,number>} */
  const out = {};
  for (const pid of pids) {
    try {
      if (s.uid !== null && s.owner(`/proc/${pid}`) !== s.uid) continue;
      // The installer removes an old version while a process still runs it.
      const exe = s.readlink(`/proc/${pid}/exe`).replace(/ \(deleted\)$/, '');
      if (!exe.startsWith(dir)) continue;
      const version = exe.slice(dir.length).split(path.sep)[0];
      out[version] = (out[version] || 0) + 1;
    } catch { /* The process went away, or it is not ours to read. */ }
  }
  return out;
}

/**
 * @param {string} id the adapter id
 * @param {string} program the path that Foreman found
 * @param {Sys} [o]
 * @returns {{install:'native'|'npm'|'unknown',date:string|null,live?:Record<string,number>}}
 */
export function cliFacts(id, program, o = {}) {
  const s = sys(o);
  const real = realProgram(program, s);
  let dir = versionsDir(s.home);
  try { dir = s.realpath(dir) + path.sep; } catch { /* no versions folder */ }
  const native = id === 'claude' && s.platform !== 'win32' && real.startsWith(dir);
  const install = real.split(/[\\/]/).includes('node_modules') ? 'npm' : native ? 'native' : 'unknown';
  let date = null;
  try { date = s.mtime(real).toISOString().slice(0, 10); } catch { /* the file went away */ }
  const live = install === 'native' ? liveVersions(s) : null;
  return live ? { install, date, live } : { install, date };
}

/** The live counts in one line. @param {Record<string,number>} live */
export const liveText = (live) => Object.entries(live).map(([v, n]) => `${v} x${n}`).join(', ') || 'none';
