// @ts-check
/**
 * The process facts of the Foreman, on each system: the start time of a
 * process, a polite end, the end of a whole process tree, and "am I an
 * administrator". Each function takes the system and the runner as options,
 * so a test on Linux can check the Windows and macOS branches by injection.
 *
 * The caller owns each pid that it passes: a supervisor passes its own child,
 * and the loop of FORGE-7 passes a supervisor that it started and whose start
 * time it saved. This file uses no shell and no network.
 */
import fs from 'node:fs';
import path from 'node:path';
import { spawnSync } from 'node:child_process';

/**
 * @typedef {{platform?: NodeJS.Platform, run?: typeof spawnSync, kill?: typeof process.kill,
 *   readFile?: (file: string) => string, env?: NodeJS.ProcessEnv}} Sys
 */

const sys = (/** @type {Sys} */ o = {}) => ({
  platform: o.platform ?? process.platform,
  run: o.run ?? spawnSync,
  kill: o.kill ?? process.kill.bind(process),
  readFile: o.readFile ?? ((f) => fs.readFileSync(f, 'utf8')),
  env: o.env ?? process.env,
});

const winExe = (env, ...parts) => path.win32.join(env.SystemRoot || 'C:\\Windows', 'System32', ...parts);
const plainPid = (pid) => Number.isInteger(pid) && pid > 0;

/**
 * The start time of a process, as a text that only that process has, or null.
 * Linux: field 22 of /proc/<pid>/stat (clock ticks after boot).
 * macOS: `ps -o lstart=`. Windows: the start time from PowerShell, as file time.
 * @param {number} pid @param {Sys} [o] @returns {string|null}
 */
export function procStart(pid, o = {}) {
  if (!plainPid(pid)) return null;
  const s = sys(o);
  try {
    if (s.platform === 'linux') {
      const stat = s.readFile(`/proc/${pid}/stat`);
      const rest = stat.slice(stat.lastIndexOf(')') + 2).split(' ');
      const t = rest[19];
      return /^\d+$/.test(t) ? `linux:${t}` : null;
    }
    if (s.platform === 'win32') {
      // The pid goes in on stdin, so the script text is fixed.
      const script = "$ErrorActionPreference='Stop';$p=[int][Console]::In.ReadLine();[Console]::Out.Write((Get-Process -Id $p).StartTime.ToFileTimeUtc())";
      const r = s.run(winExe(s.env, 'WindowsPowerShell', 'v1.0', 'powershell.exe'), ['-NoLogo', '-NoProfile', '-NonInteractive', '-Command', script], {
        input: `${pid}\n`, encoding: 'utf8', shell: false, windowsHide: true, timeout: 15000, stdio: ['pipe', 'pipe', 'ignore'],
      });
      const t = r.status === 0 ? String(r.stdout).trim() : '';
      return /^\d+$/.test(t) ? `win32:${t}` : null;
    }
    const r = s.run('/bin/ps', ['-o', 'lstart=', '-p', String(pid)], { encoding: 'utf8', shell: false, timeout: 15000, stdio: ['ignore', 'pipe', 'ignore'] });
    const t = r.status === 0 ? String(r.stdout).trim().replace(/\s+/g, ' ') : '';
    return t ? `${s.platform}:${t}` : null;
  } catch {
    return null;
  }
}

/** True when a process with this pid lives. @param {number} pid @param {Sys} [o] */
export function alive(pid, o = {}) {
  if (!plainPid(pid)) return false;
  try { sys(o).kill(pid, 0); return true; } catch (e) { return /** @type {any} */ (e).code === 'EPERM'; }
}

/**
 * True when the process with this pid is the one that started at `start`.
 * A pid that the system gave again to another process does not match.
 * @param {number} pid @param {string|null|undefined} start @param {Sys} [o]
 */
export function sameProcess(pid, start, o = {}) {
  return typeof start === 'string' && start !== '' && alive(pid, o) && procStart(pid, o) === start;
}

/**
 * Ask a process tree to end. POSIX: SIGTERM to the process group of the child,
 * which the supervisor started as a group leader. Windows: taskkill /T with no
 * /F, which asks each window of the tree to close. A console program can
 * ignore it, so the hard end follows.
 * @param {number} pid @param {Sys} [o]
 */
export function politeEnd(pid, o = {}) {
  if (!plainPid(pid)) return;
  const s = sys(o);
  try {
    if (s.platform === 'win32') s.run(winExe(s.env, 'taskkill.exe'), ['/PID', String(pid), '/T'], { windowsHide: true, shell: false, timeout: 15000, stdio: 'ignore' });
    else s.kill(-pid, 'SIGTERM');
  } catch { /* gone */ }
}

/**
 * End a whole process tree. POSIX: SIGKILL to the process group. Windows:
 * taskkill /T /F. On Windows, a child whose parent already ended is outside
 * the tree of taskkill.
 * @param {number} pid @param {Sys} [o]
 */
export function endTree(pid, o = {}) {
  if (!plainPid(pid)) return;
  const s = sys(o);
  try {
    if (s.platform === 'win32') s.run(winExe(s.env, 'taskkill.exe'), ['/PID', String(pid), '/T', '/F'], { windowsHide: true, shell: false, timeout: 15000, stdio: 'ignore' });
    else s.kill(-pid, 'SIGKILL');
  } catch { /* gone */ }
}

/**
 * True when this process runs as root, or as an elevated Windows administrator.
 * Windows: `fltmc.exe` ends with code 0 only in an elevated process.
 * @param {Sys & {uid?: number}} [o]
 */
export function isAdmin(o = {}) {
  const s = sys(o);
  if (s.platform === 'win32') {
    try { return s.run(winExe(s.env, 'fltmc.exe'), [], { windowsHide: true, shell: false, timeout: 15000, stdio: 'ignore' }).status === 0; } catch { return false; }
  }
  const uid = o.uid ?? process.getuid?.();
  return uid === 0;
}
