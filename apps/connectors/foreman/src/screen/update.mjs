// @ts-check
/**
 * `foreman update`: one command that installs a new Foreman over the old one, in the same place.
 * The source is a folder of the Foreman (it is packed first) or a .tgz. The first run names it with --from.
 * Foreman keeps the source in `update-source`, so a later run needs no argument.
 */
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { spawnSync } from 'node:child_process';
import { findProgram, launchable } from '../resolve.mjs';
import { fromInstaller } from '../setup.mjs';
import { homeDir, writeFileAtomic } from '../store.mjs';
import { spawnScreen, staysText, stopScreen } from './desktop.mjs';

const sourceFile = () => path.join(homeDir(), 'update-source');

/** @param {string[]} args @param {string} cwd */
function npm(args, cwd) {
  // Node ships npm as a script beside itself. Run it with this node: no .cmd shim and no shell (Windows needs this).
  const bin = path.dirname(process.execPath);
  const cli = [path.join(bin, 'node_modules', 'npm', 'bin', 'npm-cli.js'), path.join(bin, '..', 'lib', 'node_modules', 'npm', 'bin', 'npm-cli.js')].find((p) => fs.existsSync(p));
  const prog = process.env.FOREMAN_NPM || (cli ? null : findProgram('npm'));
  if (!prog && !cli) throw new Error('npm is not on this machine. Install Node 20 or newer with npm, then run the command again.');
  const { command, prefix } = prog ? launchable(prog) : { command: process.execPath, prefix: [/** @type {string} */ (cli)] };
  const r = spawnSync(command, [...prefix, ...args], { cwd, encoding: 'utf8', timeout: 180000, windowsHide: true, shell: false, env: { ...process.env, npm_config_update_notifier: 'false', npm_config_audit: 'false', npm_config_fund: 'false' } });
  if (r.status !== 0) throw new Error(`npm stopped: ${String(r.stderr || r.error || '').split('\n').find((l) => l.trim()) || 'no reason given'}`.slice(0, 300));
  return r.stdout;
}

/** @param {{from?:string}} values */
export async function updateCommand(values, out) {
  if (fromInstaller()) throw new Error('The install command of Metorite put this Foreman here. To update it, run that install command again.');
  let source = typeof values.from === 'string' ? path.resolve(values.from) : null;
  if (!source) { try { source = fs.readFileSync(sourceFile(), 'utf8').trim() || null; } catch { /* none yet */ } }
  if (!source || !fs.existsSync(source)) throw new Error('Name the new Foreman one time. Run: foreman update --from <folder or .tgz>');
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'foreman-update-'));
  try {
    let tgz = source;
    if (fs.statSync(source).isDirectory()) {
      const packed = JSON.parse(npm(['pack', '--json', '--pack-destination', tmp], source));
      tgz = path.join(tmp, packed[0].filename);
    }
    const wasUp = await stopScreen();
    try {
      npm(['install', '-g', '--no-audit', '--no-fund', tgz], tmp);
      writeFileAtomic(sourceFile(), source + '\n');
    } finally { if (wasUp) spawnScreen(); } // the screen comes back also when the install fails
    out({ updated: true, from: source, screenRestarted: wasUp === true, screenBusy: wasUp === null }, `Foreman is updated from ${source}.${wasUp ? ' The screen starts again.' : wasUp === null ? `\n${staysText()}` : ''}`);
    return 0;
  } finally { fs.rmSync(tmp, { recursive: true, force: true }); }
}
