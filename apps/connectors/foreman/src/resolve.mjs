// @ts-check
/**
 * Find a program on PATH and turn it into something Node can spawn with no
 * shell. Node refuses to spawn a `.cmd` shim without a shell (rule 1), so we
 * read the shim and use the real `.exe` or `.js` behind it.
 */
import fs from 'node:fs';
import path from 'node:path';
import { spawn, spawnSync } from 'node:child_process';
import { scrubEnv } from './safety.mjs';

const WIN = process.platform === 'win32';

/** @param {string} p */
const isFile = (p) => { try { return fs.statSync(p).isFile(); } catch { return false; } };

/** The file names that a program can have in a folder. Windows adds the ends of PATHEXT. @param {string} base @param {NodeJS.ProcessEnv} env @param {boolean} [win] */
export function programNames(base, env, win = WIN) {
  if (!win) return [base];
  const exts = (env.PATHEXT || '.COM;.EXE;.BAT;.CMD').split(';').filter(Boolean);
  return [...(exts.some((e) => base.toLowerCase().endsWith(e.toLowerCase())) ? [base] : []), ...exts.map((e) => base + e)];
}

/**
 * Find a program. Returns the full path or null.
 * @param {string} name a bare name, or a path
 * @param {NodeJS.ProcessEnv} [env]
 */
export function findProgram(name, env = process.env) {
  const hasPath = name.includes('/') || name.includes('\\');
  const dirs = hasPath ? [path.dirname(path.resolve(name))] : (env.PATH || env.Path || '').split(path.delimiter).filter(Boolean);
  const base = hasPath ? path.basename(name) : name;
  const names = programNames(base, env);
  for (const dir of dirs) {
    for (const n of names) {
      const full = path.join(dir, n);
      if (!isFile(full)) continue;
      if (!WIN) { try { fs.accessSync(full, fs.constants.X_OK); } catch { continue; } }
      return full;
    }
  }
  return null;
}

/**
 * Turn a program path into { command, prefix } for `spawn`.
 * @param {string} program
 * @returns {{command:string,prefix:string[]}}
 */
export function launchable(program) {
  const ext = path.extname(program).toLowerCase();
  if (WIN && (ext === '.cmd' || ext === '.bat')) {
    const text = fs.readFileSync(program, 'utf8');
    const dir = path.dirname(program);
    const hits = [...text.matchAll(/"%~?dp0%?\\([^"\r\n]+?\.(?:exe|js|mjs|cjs))"/gi)];
    if (!hits.length) throw new Error(`Cannot run "${program}" with no shell. Set the real program in agents.json.`);
    const target = path.join(dir, ...hits[hits.length - 1][1].split(/[\\/]/));
    if (!isFile(target)) throw new Error(`The shim "${program}" points to a missing file. Reinstall the CLI.`);
    return /\.exe$/i.test(target) ? { command: target, prefix: [] } : { command: process.execPath, prefix: [target] };
  }
  if (WIN && ext === '.ps1') throw new Error(`Cannot run "${program}" with no shell. Use the .cmd or .exe next to it.`);
  if (/\.(js|mjs|cjs)$/.test(ext)) return { command: process.execPath, prefix: [program] };
  return { command: program, prefix: [] };
}

/**
 * Run a short, read-only command (a version or a status check).
 * Returns stdout and the exit code, and never throws. The time is a hard limit: a
 * program that ignores SIGTERM would hold the caller, and the whole sync, for longer.
 * @param {string} program
 * @param {string[]} args
 * @param {number} [timeoutMs]
 */
export function runShort(program, args, timeoutMs = 15000) {
  try {
    const { command, prefix } = launchable(program);
    const r = spawnSync(command, [...prefix, ...args], { encoding: 'utf8', timeout: timeoutMs, killSignal: 'SIGKILL', windowsHide: true, shell: false, env: scrubEnv(process.env), stdio: ['ignore', 'pipe', 'pipe'], maxBuffer: 1024 * 1024 });
    return { ok: r.status !== null && !r.error, code: r.status ?? -1, stdout: r.stdout || '' };
  } catch {
    return { ok: false, code: -1, stdout: '' };
  }
}

/**
 * The same as `runShort`, and the caller goes on while it runs. Returns the
 * stdout, or '' after a failure. It never throws.
 * @param {string} program @param {string[]} args @param {number} [timeoutMs] @returns {Promise<string>}
 */
export function runShortLater(program, args, timeoutMs = 15000) {
  return new Promise((resolve) => {
    try {
      const { command, prefix } = launchable(program);
      const p = spawn(command, [...prefix, ...args], { timeout: timeoutMs, windowsHide: true, shell: false, env: scrubEnv(process.env), stdio: ['ignore', 'pipe', 'ignore'] });
      let out = '';
      p.stdout.on('data', (d) => { if (out.length < 1024 * 1024) out += d; });
      p.on('error', () => resolve(''));
      // A child of the program can hold the pipe open after the program ended.
      p.on('exit', () => setTimeout(() => { p.stdout.destroy(); resolve(out); }, 200));
    } catch { resolve(''); }
  });
}
