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
 * Compare two start times. `unknown` when one of them could not be read: a
 * PowerShell that timed out, or a constrained one. macOS gives whole seconds,
 * so its times match inside 1 second.
 * @param {string|null|undefined} a @param {string|null|undefined} b
 * @returns {'same'|'different'|'unknown'}
 */
export function compareStart(a, b) {
  if (typeof a !== 'string' || typeof b !== 'string' || !a || !b) return 'unknown';
  if (a === b) return 'same';
  const mac = (t) => (t.startsWith('darwin:') ? Date.parse(t.slice(7)) : NaN);
  const [x, y] = [mac(a), mac(b)];
  if (Number.isFinite(x) && Number.isFinite(y)) return Math.abs(x - y) <= 1000 ? 'same' : 'different';
  return 'different';
}

/**
 * Is the process with this pid the one that started at `start`?
 * `different`: no process has the pid, or the system gave the pid to another
 * process (a known start time that differs). `unknown`: the pid lives, and a
 * start time could not be read. The caller then asks the heartbeat.
 * @param {number} pid @param {string|null|undefined} start @param {Sys} [o]
 * @returns {'same'|'different'|'unknown'}
 */
export function matchProcess(pid, start, o = {}) {
  if (!alive(pid, o)) return 'different';
  return compareStart(start, procStart(pid, o));
}

/** True only when the pid is known to be the same process. @param {number} pid @param {string|null|undefined} start @param {Sys} [o] */
export const sameProcess = (pid, start, o = {}) => matchProcess(pid, start, o) === 'same';

/**
 * Read a file that holds a process id and the start time of that process, one on each line.
 * `match` says if that process still lives. Null when there is no file.
 * @param {string} file @returns {{text:string,pid:number,match:'same'|'different'|'unknown'}|null}
 */
export function readHolder(file) {
  let text;
  try { text = fs.readFileSync(file, 'utf8'); } catch (e) { if (/** @type {any} */ (e).code === 'ENOENT') return null; throw e; }
  const [pid, start] = text.split('\n');
  return { text, pid: Number(pid), match: /^\d+$/.test(pid) ? matchProcess(Number(pid), start) : 'different' };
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
 * End what is left of a tree after its root child exited. POSIX: SIGKILL to
 * the process group. The kernel does not give the group id to a new process
 * while one member of the group lives, so the signal reaches only that tree.
 * Windows: nothing. The pid of an exited child can go to another process, and
 * taskkill would end that one.
 * @param {number} pid @param {Sys} [o]
 */
export function endAfterExit(pid, o = {}) {
  if (!plainPid(pid)) return;
  const s = sys(o);
  if (s.platform === 'win32') return;
  try { s.kill(-pid, 'SIGKILL'); } catch { /* gone */ }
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
 * It fails closed: on Windows, only a clean answer "False" from PowerShell
 * means an ordinary user. A timeout, an error, another code or another text
 * reads as an administrator, so no job starts.
 * @param {Sys & {uid?: number}} [o]
 */
export function isAdmin(o = {}) {
  return adminCheck(o).admin;
}

/**
 * The check of `isAdmin`, with the cause of a refusal in plain words: `root`,
 * `elevated`, or why the check could not run. `cause` is null for an ordinary user.
 * @param {Sys & {uid?: number}} [o] @returns {{admin:boolean,cause:string|null}}
 */
export function adminCheck(o = {}) {
  const s = sys(o);
  if (s.platform === 'win32') {
    const script = '([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)';
    let r;
    try {
      r = s.run(winExe(s.env, 'WindowsPowerShell', 'v1.0', 'powershell.exe'), ['-NoLogo', '-NoProfile', '-NonInteractive', '-Command', script], {
        encoding: 'utf8', windowsHide: true, shell: false, timeout: 15000, stdio: ['ignore', 'pipe', 'ignore'],
      });
    } catch { return { admin: true, cause: 'Windows PowerShell could not start' }; }
    const out = r && typeof r.stdout === 'string' ? r.stdout.trim() : String(r && r.stdout ? r.stdout : '').trim();
    if (r && !r.error && r.status === 0 && out === 'False') return { admin: false, cause: null };
    if (r && !r.error && r.status === 0 && out === 'True') return { admin: true, cause: 'elevated' };
    const code = r && r.error ? /** @type {any} */ (r.error).code : null;
    if (code === 'ETIMEDOUT') return { admin: true, cause: 'Windows PowerShell did not answer in 15 seconds' };
    if (code === 'ENOENT') return { admin: true, cause: 'Windows PowerShell is not on this machine' };
    return { admin: true, cause: 'Windows PowerShell gave no plain answer, for example in its constrained language mode' };
  }
  const uid = o.uid ?? process.getuid?.();
  return uid === 0 ? { admin: true, cause: 'root' } : { admin: false, cause: null };
}

/**
 * The stop of one job in its supervisor (metorite_forge.md §4.7). A job of the
 * sync loop names `politeMs`: the first step asks the tree to end, and a step
 * after `politeMs` ends the whole tree. Any other job ends at once (`now`).
 * The clock is monotonic, so a wall clock that jumps does not move the end.
 * `child` is null before a spawn, else its pid and if it still runs.
 * @param {Sys & {politeMs?: number|null, mono?: () => number}} [o]
 */
export function makeStopper(o = {}) {
  const mono = o.mono ?? (() => performance.now());
  const polite = Number.isInteger(o.politeMs) && /** @type {number} */ (o.politeMs) > 0;
  let seenAt = null;
  let hardEnded = false;
  return {
    /** @param {{pid:number,alive:boolean}|null} child @returns {'now'|'polite'|'hard'|'wait'} */
    step(child) {
      if (!polite) return 'now';
      if (seenAt === null) {
        seenAt = mono();
        if (child && child.alive) politeEnd(child.pid, o);
        return 'polite';
      }
      if (hardEnded || mono() - seenAt < /** @type {number} */ (o.politeMs)) return 'wait';
      hardEnded = true;
      if (child) (child.alive ? endTree : endAfterExit)(child.pid, o);
      return 'hard';
    },
    /** After the child exited: end what is left of its tree, when a polite stop began. @param {{pid:number}|null} child */
    afterExit(child) { if (seenAt !== null && child) endAfterExit(child.pid, o); },
  };
}
