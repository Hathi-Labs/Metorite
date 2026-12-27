// @ts-check
/**
 * The one command that puts the Foreman on the computer of a person, and the one that removes it (FORGE-8b,
 * metorite_forge.md §14.2). The served installer (`install/boot.mjs`) downloads the program, checks it, and calls
 * `install`. `foreman uninstall` calls `uninstall`.
 *
 * The program lives in one place for each person, and an agent may not work there (`clearOfForeman` of store.mjs):
 *   Linux and macOS  ~/.local/share/metorite-foreman/app
 *   Windows          %LOCALAPPDATA%\MetoriteForeman\app
 *
 * No token comes here. `foreman connect` runs as a child on the same terminal, and it asks for each one itself.
 */
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { readHidden } from './connect.mjs';
import { connectionInfo, forgetConnection, hasRunner } from './connection.mjs';
import { runningCount } from './jobs.mjs';
import { findProgram } from './resolve.mjs';
import { inAgent, withoutTokens } from './safety.mjs';
import { appStatus, stopScreen, uninstallApp } from './screen/desktop.mjs';
import { serviceStatus, uninstallService } from './service.mjs';
import { copies, homeDir, testOn } from './store.mjs';
import { adminCheck } from './tree.mjs';

const MADE = 'Made by the installer of Metorite Foreman. To remove it, run: foreman uninstall';

/**
 * The world of one call. A test gives the parts, and it never reaches a service manager or the home of a person.
 * @param {{platform?:string,home?:string,env?:NodeJS.ProcessEnv,uid?:number,node?:string,program?:string,
 *   run?:(cmd:string,args:string[],o:any)=>any,find?:(name:string)=>string|null,ask?:(prompt:string)=>Promise<string>,
 *   say?:(text:string)=>void,stopScreen?:()=>Promise<boolean>,wait?:(ms:number)=>void}} o
 */
function context(o) {
  if (!o.run && testOn()) throw new Error('A test must give its own command runner.');
  const env = o.env || process.env;
  const platform = o.platform || process.platform;
  const home = o.home || os.homedir();
  const win = platform === 'win32';
  if (!win && platform !== 'linux' && platform !== 'darwin') throw new Error('Foreman installs on Linux, macOS and Windows only.');
  const local = env.LOCALAPPDATA || path.join(home, 'AppData', 'Local');
  const base = win ? path.join(local, 'MetoriteForeman') : path.join(home, '.local', 'share', 'metorite-foreman');
  const name = win ? 'foreman.cmd' : 'foreman';
  return {
    platform, env, home, win, base, uid: o.uid ?? process.getuid?.(),
    app: path.join(base, 'app'),
    /** Where the command `foreman` can go: first the folder that is on the PATH of most people, then our own. */
    commands: [win ? path.join(local, 'Microsoft', 'WindowsApps', name) : path.join(home, '.local', 'bin', name), path.join(base, 'bin', name)],
    /** The real path: a version manager of Node can give a path that ends with the terminal. */
    node: o.node || fs.realpathSync.native(process.execPath),
    program: o.program || fs.realpathSync.native(fileURLToPath(new URL('..', import.meta.url))),
    run: o.run || spawnSync,
    find: o.find || ((n) => findProgram(n, env)),
    ask: o.ask || readHidden,
    say: o.say || ((t) => console.log(t)),
    stopScreen: o.stopScreen || stopScreen,
  };
}
/** @typedef {ReturnType<typeof context>} Ctx */

/** Only a person, and never an administrator. Nothing is changed yet. @param {Ctx} c @param {string} what */
function personOnly(c, what) {
  if (inAgent(c.env)) throw new Error(`A person must ${what} Foreman. Run this command yourself, in your own terminal.`);
  const admin = adminCheck({ platform: /** @type {any} */ (c.platform), run: /** @type {any} */ (c.run), env: c.env, uid: c.uid });
  if (admin.admin) throw new Error(`Do not ${what} Foreman as an administrator (${admin.cause}). Run the command as an ordinary user, in a normal terminal.`);
}

const drop = (p) => fs.rmSync(p, { recursive: true, force: true, maxRetries: 10, retryDelay: 200 });
/** A `foreman` that we wrote. Another program can have that name too. */
const ours = (file) => { try { return fs.readFileSync(file, 'utf8').includes(MADE); } catch { return false; } };

/** Also true for a link that points to nothing: a write would go through it. */
const taken = (file) => { try { fs.lstatSync(file); return true; } catch { return false; } };

/** Put the new program in place of the old one. A failure puts the old one back. @param {Ctx} c @param {string} from */
function place(c, from) {
  const next = `${c.app}.new`;
  const old = `${c.app}.old`;
  fs.mkdirSync(c.base, { recursive: true, mode: 0o700 });
  drop(next);
  fs.cpSync(from, next, { recursive: true });
  if (fs.existsSync(c.app)) { drop(old); fs.renameSync(c.app, old); }
  try { fs.renameSync(next, c.app); } catch (e) { if (fs.existsSync(old)) fs.renameSync(old, c.app); throw e; }
  drop(old);
}

/** Write the command `foreman`, and say what a person types for it. @param {Ctx} c @returns {string} */
function command(c) {
  const main = path.join(c.app, 'foreman.mjs');
  const q = (s) => `'${s.replace(/'/g, `'\\''`)}'`;
  // cmd.exe reads the file in an old code page. So the path of the person comes from a variable, and a Node path
  // that is not plain ASCII is found on the PATH. `exit /b` is on the same line, because an uninstall deletes the file.
  const node = /^[\x20-\x7e]+$/.test(c.node) ? c.node.replace(/%/g, '%%') : 'node.exe';
  const text = c.win ? `@rem ${MADE}\r\n@"${node}" "%LOCALAPPDATA%\\MetoriteForeman\\app\\foreman.mjs" %* & exit /b\r\n`
    : `#!/bin/sh\n# ${MADE}\nexec ${q(c.node)} ${q(main)} "$@"\n`;
  const file = /** @type {string} */ (c.commands.find((f, i) => i === 1 || ours(f) || (!taken(f) && (!c.win || fs.existsSync(path.dirname(f))))));
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(file, text, { mode: 0o755 });
  const found = c.find('foreman');
  if (found && path.resolve(found) === path.resolve(file)) return 'foreman';
  return c.win ? `& "${file}"` : /^[\w@%+=:,./-]+$/.test(file) ? file : q(file);
}

/**
 * Install or renew the Foreman. `from` holds the program that the installer checked.
 * @param {{from:string} & Parameters<typeof context>[0]} o
 */
export async function install({ from, ...o }) {
  const c = context(o);
  personOnly(c, 'install');
  for (const name of ['claude', 'git']) if (!c.find(name)) throw new Error(`Foreman needs "${name}", and it is not on the PATH of this terminal, so nothing was installed. Install it, open a new terminal, then run the command again.`);
  const before = fs.existsSync(c.app);
  place(c, from);
  const type = command(c);
  c.say(`Metorite Foreman is in ${c.app}`);

  /** One command of the new program, on this terminal. A prompt and an error go to stderr, so a person sees them. */
  const foreman = (args, lines = Infinity) => {
    const r = c.run(c.node, [path.join(c.app, 'foreman.mjs'), ...args], { env: withoutTokens(c.env), encoding: 'utf8', shell: false, stdio: ['inherit', 'pipe', 'inherit'] });
    if (!r || r.error || r.status !== 0) throw new Error('The installation is not complete. Do what the line above says, then run the install command again.');
    const text = String(r.stdout || '').trim().split('\n').slice(0, lines).join('\n');
    if (text) c.say(text);
  };

  // The question is hidden too, because a person can paste a token here. The text of the answer is never used.
  const keep = connectionInfo() !== null && ['', 'y', 'yes'].includes((await c.ask('This machine is signed in already. Press Enter to keep that sign-in, or type n and press Enter to give new tokens: ')).trim().toLowerCase());
  if (!keep) foreman(['connect'], 1);
  if (!keep || !hasRunner()) foreman(['connect', '--runner'], 1);
  if (before) foreman(['service', 'uninstall'], 0); // a service that runs would keep the old program
  foreman(['service', 'install']);
  c.say(`
Metorite Foreman is installed. One step is left: choose a folder where agents may work. Run:
  ${type} allow "<folder>" --project <project id> --label "<short name>"
The project id is the long id with 4 dashes in the address of the project in Metorite. Add --commands if agents may run commands there.
To remove Foreman later, run: ${type} uninstall`);
  return { app: c.app, command: type };
}

/**
 * Remove the service, the entries of the desktop, both tokens and the program. The copies of projects and the records
 * of jobs stay. The program goes last, so a failure leaves a command that can run again.
 * @param {Parameters<typeof context>[0]} [o]
 */
export async function uninstall(o = {}) {
  const c = context(o);
  personOnly(c, 'remove');
  if (runningCount()) throw new Error('Agents still work on this machine, so Foreman removed nothing. Wait for them, or run foreman stop --all. Then run this command again.');
  if (serviceStatus(o).other) throw new Error('Close the other "foreman watch" of this machine, then run this command again. Foreman removed nothing.');
  uninstallService(o);
  if (runningCount()) throw new Error('An agent started a moment ago, so Foreman removed only the service. Wait for the agent, or run foreman stop --all. Then run this command again.');
  await c.stopScreen();
  const desktop = /** @type {any} */ ({ platform: c.platform, home: c.home, env: c.env });
  uninstallApp(desktop);
  const left = appStatus(desktop).files;
  if (left.length) throw new Error(`Foreman could not remove "${left[0]}". Close the program that uses it, then run this command again.`);
  forgetConnection();
  const kept = Object.keys(copies()).filter((f) => fs.existsSync(f));
  for (const f of c.commands) if (ours(f)) drop(f);
  const elsewhere = path.resolve(c.program) !== path.resolve(fs.existsSync(c.app) ? fs.realpathSync.native(c.app) : c.app);
  for (const d of [`${c.app}.new`, `${c.app}.old`, c.app]) drop(d);
  for (const d of [path.join(c.base, 'bin'), c.base]) { try { fs.rmdirSync(d); } catch { /* it holds something else, or it is gone */ } }
  return { removed: true, copies: kept, state: homeDir(), program: elsewhere ? c.program : null };
}

/** @param {(data:any,text:string)=>void} out @param {Parameters<typeof context>[0]} [o] */
export async function uninstallCommand(out, o = {}) {
  const r = await uninstall(o);
  out(r, [
    'Removed the service, the desktop entries, both tokens and the program of Metorite Foreman. To end the tokens themselves, revoke them in Metorite, under Integrations, AI agents.',
    ...(r.program ? [`This Foreman did not come from the install command, so its own program stays in ${r.program}. If npm installed it, run: npm uninstall -g metorite-foreman`] : []),
    ...(r.copies.length ? [`These copies of projects stay:\n${r.copies.join('\n')}`] : []),
    `Your settings and the records of old jobs stay in ${r.state}. Delete that folder if you do not need them.`,
  ].join('\n'));
  return 0;
}

/** True for a Foreman that the install command put here. `foreman update` cannot renew it. */
export function fromInstaller() {
  const c = context({ run: spawnSync });
  try { return fs.realpathSync.native(c.app) === c.program; } catch { return false; }
}
