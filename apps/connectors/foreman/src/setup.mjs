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
 * No token comes here. `foreman connect --code` runs as a child on the same terminal, and it asks for the code itself.
 */
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { readHidden, readLine, Stopped } from './connect.mjs';
import { COMMAND_FILE, INSTALL, connectionFile, connectionInfo, forgetConnection, hasRunner, savedOrganization, runnerFile } from './connection.mjs';
import { runningCount } from './jobs.mjs';
import { findProgram } from './resolve.mjs';
import { freeLabel } from './bindings.mjs';
import { inAgent, overlaps, withoutTokens } from './safety.mjs';
import { NAME, appStatus, hasScreen, installApp, renewAround, spawnScreen, staysText, stopScreen, uninstallApp } from './screen/desktop.mjs';
import { memory } from './screen/offer.mjs';
import { aside } from './selfupdate/guard.mjs';
import { takeFolders } from './selfupdate/lock.mjs';
import { LINGER, lastingNode, serviceHome, serviceStatus, uninstallService } from './service.mjs';
import { allowedFolders, bindings, commandFolders, copies, homeDir, inHome, installBase, installedBase, readJson, testOn, writeJson } from './store.mjs';
import { adminCheck } from './tree.mjs';
import { isOff } from './watch.mjs';

const MADE = 'Made by the installer of Metorite Foreman. To remove it, run: foreman uninstall';

/**
 * The world of one call. A test gives the parts, and it never reaches a service manager or the home of a person.
 * @param {{platform?:string,home?:string,env?:NodeJS.ProcessEnv,uid?:number,node?:string,program?:string,
 *   run?:(cmd:string,args:string[],o:any)=>any,find?:(name:string)=>string|null,ask?:(prompt:string)=>Promise<string>,
 *   line?:(prompt:string)=>Promise<string|null>,cwd?:string,
 *   say?:(text:string)=>void,stopScreen?:()=>Promise<boolean|null>,startScreen?:(main:string)=>void,wait?:(ms:number)=>void,lockMs?:number}} o
 */
function context(o) {
  if (!o.run && testOn()) throw new Error('A test must give its own command runner.');
  const env = o.env || process.env;
  const platform = o.platform || process.platform;
  const home = o.home || os.homedir();
  const win = platform === 'win32';
  if (!win && platform !== 'linux' && platform !== 'darwin') throw new Error('Foreman installs on Linux, macOS and Windows only.');
  const local = env.LOCALAPPDATA || path.join(home, 'AppData', 'Local');
  const base = installBase({ platform, env, home });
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
    line: o.line || readLine,
    cwd: o.cwd || process.cwd(),
    say: o.say || ((t) => console.log(t)),
    lockMs: o.lockMs ?? 60000,
    stopScreen: o.stopScreen || stopScreen,
    startScreen: o.startScreen || ((/** @type {string} */ main) => { spawnScreen(undefined, main, withoutTokens(env)); }),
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

/** The folders of before (§22.5 U20). */
const GONE = /^app\.gone-[0-9a-f]+$/;

/** Put the new program in place of the old one. A failure puts the old one back. @param {Ctx} c @param {string} from */
function place(c, from) {
  const next = `${c.app}.new`;
  const old = `${c.app}.old`;
  // First another name: a delete that stops half way must not leave an `app.old` that a return can put back (§22.5 U20).
  const away = () => { try { aside(old, c.base, 5000); } catch { /* another program uses it, and it is whole */ } };
  fs.mkdirSync(c.base, { recursive: true, mode: 0o700 });
  drop(next);
  fs.cpSync(from, next, { recursive: true });
  if (fs.existsSync(c.app)) { aside(old, c.base, 5000); fs.renameSync(c.app, old); }
  try { fs.renameSync(next, c.app); } catch (e) { if (fs.existsSync(old)) fs.renameSync(old, c.app); throw e; }
  away();
  for (const n of fs.readdirSync(c.base)) if (GONE.test(n)) try { drop(path.join(c.base, n)); } catch { /* a program still uses it: the watcher deletes it later */ }
}

/** The Node that installed Foreman can go away: Homebrew and nvm put the version in its path. */
const NO_NODE = 'Foreman did not find Node. Install Node 20 or newer, open a new terminal, then run the install command again:';

/**
 * foreman.cmd. cmd.exe reads it in an old code page, so it holds plain ASCII: a folder of the person comes from a
 * variable. `%%~$PATH:i` looks in the folders of the PATH alone. A bare `node.exe` would run one of the current folder,
 * where an agent can write. The last line ends with `exit /b`, because an uninstall deletes this file while it runs.
 * @param {Ctx} c
 */
function windowsCommand(c) {
  const ascii = (s) => /^[\x20-\x7e]*$/.test(s);
  let node = c.node.replace(/%/g, '%%');
  for (const k of ['USERPROFILE', 'LOCALAPPDATA']) {
    const dir = c.env[k];
    if (!ascii(node) && dir && c.node.toLowerCase().startsWith(`${dir.toLowerCase()}\\`)) node = `%${k}%${c.node.slice(dir.length).replace(/%/g, '%%')}`;
  }
  return [
    `@rem ${MADE}`,
    '@setlocal',
    `@set "FOREMAN_NODE=${ascii(node) ? node : ''}"`,
    '@if not exist "%FOREMAN_NODE%" for %%i in (node.exe) do @set "FOREMAN_NODE=%%~$PATH:i"',
    `@if not defined FOREMAN_NODE (>&2 echo ${NO_NODE} ${INSTALL.win.replace('|', '^|')}& exit /b 1)`,
    '@"%FOREMAN_NODE%" "%LOCALAPPDATA%\\MetoriteForeman\\app\\foreman.mjs" %* & exit /b',
    '',
  ].join('\r\n');
}

/** Write the command `foreman`, and say what a person types for it. @param {Ctx} c @returns {string} */
function command(c) {
  const main = path.join(c.app, 'foreman.mjs');
  const q = (s) => `'${s.replace(/'/g, `'\\''`)}'`;
  const text = c.win ? windowsCommand(c) : `#!/bin/sh
# ${MADE}
node=${q(c.node)}
[ -x "$node" ] || node=$(command -v node) || { echo ${q(`${NO_NODE} ${INSTALL.posix}`)} >&2; exit 1; }
exec "$node" ${q(main)} "$@"
`;
  const file = /** @type {string} */ (c.commands.find((f, i) => i === 1 || ours(f) || (!taken(f) && (!c.win || fs.existsSync(path.dirname(f))))));
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(file, text, { mode: 0o755 });
  const found = c.find('foreman');
  if (found && path.resolve(found) === path.resolve(file)) return 'foreman';
  return c.win ? `& "${file}"` : /^[\w@%+=:,./-]+$/.test(file) ? file : q(file);
}

/** The folder that a person typed: with no quotes of a drag, and with `~` as their home. @param {Ctx} c @param {string} text */
function typedFolder(c, text) {
  const typed = text.trim();
  const t = typed.replace(/^(["'])(.*)\1$/, '$2').trim();
  const full = (/** @type {string} */ x) => path.resolve(c.cwd, /^~(?=$|[\\/])/.test(x) ? path.join(c.home, x.slice(1)) : x);
  // A drag into the Terminal of a Mac gives "my\ app". A real folder with that name wins.
  return c.win || t !== typed || fs.existsSync(full(t)) ? full(t) : full(t.replace(/\\(.)/g, '$1'));
}

const yes = (/** @type {string|null} */ t) => /^y(es)?$/i.test((t || '').trim());
const TRIES = 3;
/** The real path that a folder will have: the real path of its nearest folder that is there, and the rest. @param {string} p @returns {string} */
function futureReal(p) {
  try { return fs.realpathSync.native(p); } catch { const up = path.dirname(p); return up === p ? p : path.join(futureReal(up), path.basename(p)); }
}

/**
 * Ask the folder and the command right, here on the machine (FORGE-8f). Metorite never chooses them.
 * `allow` runs `foreman allow`, which checks the folder and says what is wrong.
 * @param {Ctx} c @param {string} projectId @param {(args:string[])=>boolean} allow
 */
async function chooseFolder(c, projectId, allow) {
  for (let n = 0; n < TRIES; n += 1) {
    const text = await c.line('Which folder may agents work in? Give the folder of your project, such as ~/code/app. Press Enter to do this later: ');
    if (text === null || !text.trim()) return;
    // This prompt shows what a person types, and the folder goes into an argument. So a code goes no further.
    if (/mbt_/i.test(text)) { c.say('That is a setup code and not a folder, and this terminal shows it now. Revoke this machine in Metorite, under Integrations, AI agents, and set it up again.'); return; }
    const folder = typedFolder(c, text);
    // The program is not there yet at a first install, so `allow` cannot see it. The next start would then stop with each agent.
    const base = futureReal(c.base);
    if (!fs.existsSync(c.base) && overlaps(futureReal(folder), base)) { c.say(`Choose a project folder that does not hold "${base}" and is not inside it, because Foreman and its updates will live there.`); continue; }
    const answer = await c.line('May agents run commands there too, such as tests? If not, they can only edit files. Type y for yes, or press Enter for no: ');
    if (answer === null) return;
    // A binding keeps an old right to run commands, so a "no" takes it away first.
    if (!yes(answer) && commandFolders().includes(realOr(folder)) && !allow([folder])) continue;
    if (allow([folder, '--project', projectId, '--label', freeLabel(folder), ...(yes(answer) ? ['--commands'] : [])])) return;
  }
}

/** On Linux, a logout ends the agents. Offer to change that, for this person alone. @param {Ctx} c */
async function offerLinger(c) {
  if (c.platform !== 'linux') return;
  const loginctl = c.find('loginctl');
  const me = c.env.USER || c.env.LOGNAME || '';
  const run = (/** @type {string[]} */ args) => c.run(/** @type {string} */ (loginctl), args, { env: withoutTokens(c.env), encoding: 'utf8', shell: false, timeout: 20000, stdio: ['ignore', 'pipe', 'ignore'] });
  if (!loginctl) return void c.say(LINGER);
  const now = run(['show-user', String(c.uid), '--property=Linger']);
  if (now && now.status === 0 && /^Linger=yes$/m.test(String(now.stdout))) return;
  // The service is there now, so Ctrl+C at this last question is a no.
  const answer = await c.line('When you log out, Linux ends the agents. Keep them running after you log out? Press Enter for yes, or type n for no: ')
    .catch((e) => { if (e instanceof Stopped) return null; throw e; });
  if (answer === null || !(yes(answer) || !answer.trim())) return void c.say(LINGER);
  const r = run(['--no-ask-password', 'enable-linger', String(c.uid)]);
  if (r && !r.error && r.status === 0) return void c.say('Agents now keep running after you log out.');
  c.say(`This machine did not allow that. Ask an administrator to run: loginctl enable-linger ${/^[a-z_][\w.-]*$/i.test(me) ? me : '<your user name>'}`);
}

/**
 * On a PC with a display, offer the Start menu and desktop entry (FORGE-8g). Returns the place of the entry, or null with no entry.
 * The start at sign-in is not a part of it: the service starts the agents, and the entry opens the page.
 * @param {Ctx} c
 */
async function offerEntry(c) {
  const desktop = /** @type {any} */ ({
    platform: c.platform, home: c.home, env: withoutTokens(c.env), node: lastingNode(c), foreman: path.join(c.app, 'foreman.mjs'),
    run: (/** @type {string} */ cmd, /** @type {string[]} */ args, /** @type {any} */ env) => c.run(cmd, args, { env, shell: false, windowsHide: true, stdio: 'ignore', timeout: 30000 }),
  });
  // An entry that is there is written again, because it can name the program or the Node of before.
  const there = appStatus(desktop).entry;
  if (!there) {
    const kept = readJson(memory(), {}) || {};
    if (kept.entry === 'no') return null;
    const where = c.win ? 'the Start menu and the desktop' : c.platform === 'darwin' ? 'your Applications folder' : 'your applications menu';
    const answer = await c.line(`Add ${NAME} to ${where}? Press Enter for yes, or type n for no: `)
      .catch((e) => { if (e instanceof Stopped) return null; throw e; });
    if (answer === null) return null;
    if (!(yes(answer) || !answer.trim())) { writeJson(memory(), { ...kept, entry: 'no' }); return null; } // `foreman open` asks no second time
  }
  const at = c.win ? 'the Start menu' : c.platform === 'darwin' ? 'the Applications folder of your home folder' : 'your applications menu';
  try { installApp({ ...desktop, part: 'entry', renew: there }); return at; } catch { c.say(`Foreman could not add ${NAME} to ${c.win ? 'the Start menu' : 'your applications'}. It works without that.`); return null; }
}

/**
 * Install or renew the Foreman. `from` holds the program that the installer checked.
 * @param {{from:string} & Parameters<typeof context>[0]} o
 */
export async function install({ from, ...o }) {
  const c = context(o);
  personOnly(c, 'install');
  for (const name of ['claude', 'git']) if (!c.find(name)) throw new Error(`Foreman needs "${name}", and it is not on the PATH of this terminal, so nothing was installed. Install it, open a new terminal, then run the command again.`);
  const before = fs.existsSync(c.app) || fs.existsSync(`${c.app}.old`);
  /** One command of the new program, on this terminal. A prompt and an error go to stderr, so a person sees them. */
  const child = (/** @type {string} */ program, /** @type {string[]} */ args) => {
    const r = c.run(c.node, [path.join(program, 'foreman.mjs'), ...args], { env: withoutTokens(c.env), encoding: 'utf8', shell: false, stdio: ['inherit', 'pipe', 'inherit'] });
    return { ok: Boolean(r) && !r.error && r.status === 0, text: String((r && r.stdout) || '').trim() };
  };
  const foreman = (/** @type {string} */ program, /** @type {string[]} */ args, show = (/** @type {string} */ t) => t) => {
    const r = child(program, args);
    if (!r.ok) throw new Error('The installation is not complete. Do what the line above says, then run the install command again.');
    const text = show(r.text);
    if (text) c.say(text);
    return r.text;
  };
  const first = (/** @type {string} */ t) => t.split('\n')[0];

  // Each question comes before the lock, because a lock that waits for a person holds each start order (§22.5 U25). So
  // the program that the installer checked answers here, from its own folder.
  // The question is hidden too, because a person can paste a code here. The text of the answer is never used.
  const keep = connectionInfo() !== null && ['', 'y', 'yes'].includes((await c.ask('This machine is signed in already. Press Enter to keep that sign-in, or type n and press Enter to give a new setup code: ')).trim().toLowerCase());
  let projectId = null;
  if (!keep) {
    // The answer names the project of the code, and it holds no token.
    const text = foreman(from, ['connect', '--code'], first);
    projectId = /^Project: ([0-9a-f-]{36})$/m.exec(text)?.[1] ?? null;
  } else if (!hasRunner()) foreman(from, ['connect', '--runner'], first);
  // Before the service: a step of the service that fails must not lose the project of the code, and
  // the service leaves the allowed folders out of its PATH (FORGE-8d-2), so it must know this one.
  if (projectId !== null) await chooseFolder(c, projectId, (args) => {
    const r = child(from, ['allow', ...args]);
    if (r.ok && r.text && args.includes('--project')) c.say(r.text);
    return r.ok;
  });

  let type = '';
  // From here to the end of the old service, no update moves a folder, and no job starts (§22.5 U25).
  const release = await takeFolders(c.base, 'did not install its program', c.lockMs);
  // A screen that runs holds the old program in memory and would show the new page with old data.
  /** @type {boolean|null} */ let shown = null;
  try {
    shown = await renewAround(() => {
      place(c, from);
      type = command(c);
      fs.writeFileSync(path.join(c.app, COMMAND_FILE), `${type}\n`); // the page shows this one, because the PATH can miss the folder
    }, { stop: c.stopScreen, start: () => { if (fs.existsSync(c.app)) c.startScreen(path.join(c.app, 'foreman.mjs')); } });
    c.say(`Metorite Foreman is in ${c.app}`);
    if (before) foreman(c.app, ['service', 'uninstall'], () => ''); // a service that runs would keep the old program
  } finally { release(); }
  foreman(c.app, ['service', 'install'], (t) => t.split('\n').filter((l) => l !== LINGER).join('\n'));
  await offerLinger(c);
  const screen = hasScreen(c.env, c.platform);
  const entry = screen && await offerEntry(c);
  const org = savedOrganization();
  const allowed = allowedFolders();
  // An older sign-in names no organization. Then each folder counts, as in `foreman watch --status`.
  const bound = bindings().some((b) => allowed.includes(b.folder) && (org === null || b.organizationId === org) && (projectId === null || b.projectId === projectId));
  const show = screen ? `To see your agents and machines, ${entry ? `open "${NAME}" from ${entry}, or ` : ''}run: ${type} open\n` : '';
  c.say(bound ? `
Metorite Foreman is installed${isOff() ? `, and it starts no agent, because watching is off. To turn it on, run: ${type} watch --on` : ', and agents can start on this machine. In Metorite, open a task and press "Ask an agent".'}
${show}To allow one more folder, run: ${type} allow "<folder>" --project <project id> --label "<short name>"
To remove Foreman later, run: ${type} uninstall` : `
Metorite Foreman is installed. One step is left: choose a folder where agents may work. Run:
  ${type} allow "<folder>" --project ${projectId ?? '<project id>'} --label "<short name>"
${projectId ? '' : 'The project id is the long id with 4 dashes in the address of the project in Metorite. '}Add --commands if agents may run commands there.
${show}To remove Foreman later, run: ${type} uninstall`);
  if (shown === null) c.say(staysText(type)); // last, so that no question scrolls it away
  return { app: c.app, command: type };
}

const realOr = (p) => { try { return fs.realpathSync.native(p); } catch { return path.resolve(p); } };
const tokens = () => [connectionFile(), runnerFile()].filter(taken).length;

/**
 * Remove the service, the entries of the desktop, both tokens and the program. The copies of projects and the records
 * of jobs stay. The program goes last, so a failure leaves a command that can run again.
 *
 * One machine can have more than one Foreman home (FOREMAN_HOME), and all use this one program. So the jobs of each home
 * that we know count. The answer says what was really there.
 * @param {Parameters<typeof context>[0]} [o]
 */
export async function uninstall(o = {}) {
  const c = context(o);
  personOnly(c, 'remove');
  const state = homeDir();
  const unit = serviceHome(o);
  const others = [...new Set([unit, path.join(c.home, '.metorite', 'foreman')].filter((d) => d !== null).map(realOr))].filter((d) => d !== realOr(state));
  const working = () => [state, ...others].find((d) => inHome(d, runningCount, 0) > 0);
  const where = (d) => (d === state ? '' : ` They are of the Foreman home "${d}", so set FOREMAN_HOME to it first.`);
  const busy = working();
  if (busy) throw new Error(`Agents still work on this machine, so Foreman removed nothing. Wait for them, or run foreman stop --all. Then run this command again.${where(busy)}`);
  if (unit && realOr(unit) !== realOr(state)) throw new Error(`The service uses the Foreman home "${unit}", and this terminal uses "${state}". Foreman removed nothing. Set FOREMAN_HOME to "${unit}", then run this command again.`);
  if (serviceStatus(o).other) throw new Error('Close the other "foreman watch" of this machine, then run this command again. Foreman removed nothing.');
  const release = fs.existsSync(c.base) ? await takeFolders(c.base, 'removed nothing', c.lockMs) : () => {};
  try { return await uninstallHere(c, o, { state, others, working, where }); } finally { release(); }
}

/** The part of the uninstall that holds `update/lock`, so no job starts in it. @param {Ctx} c @param {any} o @param {{state:string,others:string[],working:()=>string|undefined,where:(d:string)=>string}} h */
async function uninstallHere(c, o, { state, others, working, where }) {
  const service = uninstallService(o).there;
  const busy = working();
  if (busy) throw new Error(`An agent started a moment ago, so Foreman removed only the service. Wait for the agent, or run foreman stop --all. Then run this command again.${where(busy)}`);
  const screenStays = await c.stopScreen() === null;
  const desktop = /** @type {any} */ ({ platform: c.platform, home: c.home, env: c.env });
  const entries = uninstallApp(desktop).removed.length;
  const left = appStatus(desktop).files;
  if (left.length) throw new Error(`Foreman could not remove "${left[0]}". Close the program that uses it, then run this command again.`);
  const had = tokens();
  forgetConnection();
  const kept = Object.keys(copies()).filter((f) => fs.existsSync(f));
  for (const f of c.commands) if (ours(f)) drop(f);
  const program = fs.existsSync(c.app);
  const elsewhere = path.resolve(c.program) !== realOr(c.app);
  try { aside(`${c.app}.old`, c.base, 0); } catch { /* the delete below says why */ } // a half of it must never come back
  const gone = fs.existsSync(c.base) ? fs.readdirSync(c.base).filter((n) => GONE.test(n)).map((n) => path.join(c.base, n)) : [];
  for (const d of [...gone, `${c.app}.bad`, `${c.app}.new`, `${c.app}.old`, c.app, path.join(c.base, 'update')]) drop(d);
  for (const d of [path.join(c.base, 'bin'), c.base]) { try { fs.rmdirSync(d); } catch { /* it holds something else, or it is gone */ } }
  return { removed: { service, entries, tokens: had, program }, copies: kept, state, screenStays, tokensLeftIn: others.filter((d) => inHome(d, tokens, 0) > 0), program: elsewhere ? c.program : null };
}

/** @param {(data:any,text:string)=>void} out @param {Parameters<typeof context>[0]} [o] */
export async function uninstallCommand(out, o = {}) {
  const r = await uninstall(o);
  const gone = [r.removed.service && 'the service', r.removed.entries && 'the desktop entries', r.removed.tokens && (r.removed.tokens > 1 ? 'both tokens' : 'one token'), r.removed.program && 'the program'].filter(Boolean);
  out(r, [
    gone.length ? `Removed from this machine: ${gone.join(', ')}.` : 'Nothing of Metorite Foreman was set up here.',
    ...(r.removed.tokens ? ['To end a token itself, revoke it in Metorite, under Integrations, AI agents.'] : [`No token was in ${r.state}. If you installed with another FOREMAN_HOME, delete connection.json and connection-runner.json in that folder.`]),
    ...(r.screenStays ? ['The Foreman screen gives no answer, so Foreman could not stop it. If it still runs, it ends when you restart this computer.'] : []),
    ...r.tokensLeftIn.map((d) => `A token stays in another Foreman home: ${d}. Delete connection.json and connection-runner.json there if you do not need it.`),
    ...(r.program ? [`This Foreman did not come from the install command, so its own program stays in ${r.program}. If npm installed it, run: npm uninstall -g metorite-foreman`] : []),
    ...(r.copies.length ? [`These copies of projects stay:\n${r.copies.join('\n')}`] : []),
    `Your settings and the records of old jobs stay in ${r.state}. Delete that folder if you do not need them.${fs.existsSync(path.join(r.state, 'keys')) ? ' It also holds the deploy keys of your private repositories.' : ''}`,
  ].join('\n'));
  return 0;
}

/** True for a Foreman that the install command put here. `foreman update` cannot renew it. */
export function fromInstaller() {
  // The Node of this process can be gone after an upgrade, and the page asks this at each read. So it takes no real path of it.
  return installedBase() !== null;
}
