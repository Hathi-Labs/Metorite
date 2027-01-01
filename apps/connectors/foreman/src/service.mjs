// @ts-check
/**
 * `foreman service`: `foreman watch` starts at sign-in, starts again after a crash, and shows no window
 * (FORGE-8a, metorite_forge.md §14.2). One unit for each system, for this person alone:
 *
 *   Linux    a systemd user unit
 *   macOS    a LaunchAgent
 *   Windows  a scheduled task at logon, and a hidden launcher (wscript) in %LOCALAPPDATA%\MetoriteForeman\service
 *
 * The jobs must outlive the watcher. A supervisor is a detached process, and the unit must not end it:
 *   Linux    KillMode=process, so systemd ends the watcher alone.
 *   macOS    AbandonProcessGroup, so launchd leaves the other processes alone.
 *   Windows  The task ends at once and leaves the launcher behind. So no task runs that a person or a time limit
 *            can end together with its processes. The watcher ends itself when its launcher file is gone, so a stop
 *            needs no process id and no answer of PowerShell.
 *
 * No text here holds a token: the watcher reads the saved ones itself.
 */
import crypto from 'node:crypto';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { execFile, spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { connectionInfo, hasRunner, loadRunner, loadToken, NO_RUNNER, NOT_CONNECTED } from './connection.mjs';
import { findProgram, programNames } from './resolve.mjs';
import { inAgent, isInside, withoutTokens } from './safety.mjs';
import { hasScreen, put, xml } from './screen/desktop.mjs';
import { loopRuns } from './forge.mjs';
import { readState } from './selfupdate/state.mjs';
import { allowedFolders, copies, homeDir, installedBase, readJson, serviceFile, testOn, writeFileAtomic, writeJson } from './store.mjs';
import { adminCheck, alive, compareStart, procStart, readHolder } from './tree.mjs';

export const UNIT = 'metorite-foreman-watch.service';
export const LABEL = 'com.metorite.foreman.watch';
const MADE = 'Made by "foreman service install". To remove it, run: foreman service uninstall';
/** The wait before a new start after a crash. */
const AGAIN_S = 30;
/** How long an install waits for the watcher of Windows to say that it lives. */
const START_WAIT_MS = 20000;
/** The launcher of Windows puts its own path here. The watcher then saves its process id beside it, and it ends with it. */
const SERVICE_ENV = 'FOREMAN_SERVICE';

const LAUNCHER = /^service-[0-9a-f]{8}\.vbs$/;
const pidOf = (launcher) => launcher.replace(/\.vbs$/, '.pid');

/**
 * The world of one call. A test gives each part, and it can never reach the service manager of its machine.
 * @param {{platform?:string,home?:string,env?:NodeJS.ProcessEnv,uid?:number,node?:string,foreman?:string,
 *   run?:(cmd:string,args:string[],o:any)=>any,find?:(name:string,PATH:string)=>string|null,isDir?:(p:string)=>boolean,
 *   wait?:(ms:number)=>void,base?:string|null}} o `base` is the folder of the installed program
 */
function context(o) {
  if (!o.run && testOn()) throw new Error('A test must give its own command runner.');
  const env = o.env || process.env;
  const platform = o.platform || process.platform;
  const spawn = o.run || spawnSync;
  return {
    /** What `pathOf` found. Only an install fills it. */
    path: { dirs: /** @type {string[]} */ ([]), left: /** @type {string[]} */ ([]) },
    platform, env, spawn, uid: o.uid ?? process.getuid?.(),
    home: o.home || os.homedir(),
    node: o.node || process.execPath,
    foreman: o.foreman || fs.realpathSync(fileURLToPath(new URL('../foreman.mjs', import.meta.url))),
    find: o.find || ((name, PATH) => findProgram(name, { ...env, PATH, Path: PATH })),
    isDir: o.isDir || ((p) => { try { return fs.statSync(p).isDirectory(); } catch { return false; } }),
    wait: o.wait || ((ms) => { Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, ms); }),
    /** One command of the system, with no shell and no token in its environment. */
    call(cmd, args) {
      const r = spawn(cmd, args, { env: withoutTokens(env), encoding: 'utf8', shell: false, windowsHide: true, timeout: 60000, stdio: ['ignore', 'pipe', 'ignore'] });
      return { ok: Boolean(r) && !r.error && r.status === 0, out: String((r && r.stdout) || '').trim() };
    },
  };
}
/** @typedef {ReturnType<typeof context>} Ctx */

const hasToken = (s) => /mbt_[A-Za-z0-9_-]/i.test(s);
/** A path that goes into a unit. Windows expands %name% in a command. @param {Ctx} c @param {string} p */
function plainPath(c, p) {
  const full = c.platform === 'win32' ? path.win32.isAbsolute(p) || path.isAbsolute(p) : path.isAbsolute(p);
  if (!full || /[\p{C}"]/u.test(p) || (c.platform === 'win32' && p.includes('%')) || hasToken(p)) {
    throw new Error('A folder name on this machine has a character that a service cannot use, so Foreman set up nothing. Move Foreman, or set FOREMAN_HOME to a folder with a plain name.');
  }
  return p;
}

/** The folders where an agent can change a file or a link. An agent may work in the first two. */
const agentFolders = () => [...allowedFolders(), ...Object.keys(copies()), fs.realpathSync.native(homeDir())];

/**
 * Can an agent or another person of this machine put a program at this path? The service follows the path again at each
 * start, so a link counts too, and not only the place that it leads to today. This takes the path one name at a time,
 * as the system does. No name on it may lie in a folder of `theirs`. On Linux and macOS, another person may not be able
 * to change a name either. Windows has no such check here. A name that is not there counts when one of them can make it.
 * @param {Ctx} c @param {string[]} theirs real paths @param {string} p a folder or a file
 */
function othersReach(c, theirs, p) {
  const posix = c.platform !== 'win32';
  const me = process.getuid?.();
  // Windows takes ".." out of the text before it follows a link. The others follow the link first.
  const flat = path.sep === '\\' ? path.resolve : (/** @type {string} */ _, /** @type {string} */ x) => x;
  const names = (/** @type {string} */ x) => x.slice(path.parse(x).root.length).split(path.sep).filter((n) => n && n !== '.');
  const touch = (/** @type {string} */ at) => theirs.some((t) => isInside(t, at));
  /** The owner can change it. Each user can, with write access for all, but in a folder such as /tmp only the owner of a file can move it. The mode of a link says nothing. @param {fs.Stats} s */
  const open = (s) => posix && ((s.uid !== 0 && s.uid !== me) || (!s.isSymbolicLink() && Boolean(s.mode & 0o002) && !(s.mode & 0o1000)));
  try {
    const full = flat('', p);
    let at = path.parse(full).root; // never a link
    const rest = names(full);
    if (open(fs.lstatSync(at))) return true;
    for (let links = 0; rest.length;) {
      const name = /** @type {string} */ (rest.shift());
      if (name === '..') { at = path.dirname(at); continue; }
      const here = path.join(fs.realpathSync.native(at), name); // the names as the disk has them, for `isInside`
      if (touch(here)) return true;
      const s = fs.lstatSync(here, { throwIfNoEntry: false });
      if (!s) return posix && Boolean(fs.statSync(at).mode & 0o002);
      if (open(s)) return true;
      if (!s.isSymbolicLink()) { at = here; continue; }
      if (++links > 40) return true;
      const to = flat(at, fs.readlinkSync(here));
      if (path.isAbsolute(to)) at = path.parse(to).root;
      rest.unshift(...names(to));
    }
    return touch(fs.realpathSync.native(at)) || (posix && Boolean(fs.statSync(at).mode & 0o002)); // also a folder such as /tmp itself
  } catch { return posix || touch(p); }
}

/**
 * The PATH of the unit: the folders of this terminal that are there and stay there. A service starts with a short
 * PATH, and then it finds no `claude`. A folder that lives only as long as this terminal (fnm) becomes its real folder.
 * A folder where an agent or another person can put a program stays out, and `left` names it. So does a link that one
 * of them can replace, and a folder whose `claude`, `git` or `node` is such a link.
 * @param {Ctx} c @returns {{dirs:string[],left:string[]}}
 */
function pathOf(c) {
  const win = c.platform === 'win32';
  const sep = win ? ';' : ':';
  const theirs = agentFolders();
  const programs = ['claude', 'git', 'node'].flatMap((n) => programNames(n, c.env, win));
  /** @type {string[]} */ const dirs = [];
  /** @type {string[]} */ const left = [];
  for (let d of String(c.env.PATH || c.env.Path || '').split(sep)) {
    if (/[\\/]fnm_multishells[\\/]/.test(d)) { try { d = fs.realpathSync(d); } catch { continue; } }
    if (!(win ? path.win32 : path).isAbsolute(d) || /[\p{C}"]/u.test(d) || hasToken(d) || dirs.includes(d) || left.includes(d) || !c.isDir(d)) continue;
    ([d, ...programs.map((n) => path.join(d, n))].some((p) => othersReach(c, theirs, p)) ? left : dirs).push(d);
  }
  for (const name of ['claude', 'git']) {
    if (!c.find(name, dirs.join(sep))) throw new Error(`Foreman did not find "${name}" on the PATH of this terminal, so it set up nothing. ${left.length ? `${leftText(left)} ` : ''}Install it, open a new terminal, then run: foreman service install`);
  }
  return { dirs, left };
}
const leftText = (left) => `Foreman left out these folders of the PATH, because an agent or another person can put or change a program there: ${left.join(', ')}.`;

/**
 * The Node of the unit. The real path of a Homebrew Node has the version in it, and an upgrade deletes it. So the unit
 * gets the name on the PATH that leads to this same Node, when there is one. The check of the PATH counts for the
 * file too, because `node` can be a link itself. @param {Ctx} c
 */
function nodeOf(c) {
  const real = (p) => { try { return fs.realpathSync.native(p); } catch { return null; } };
  const mine = real(c.node);
  const name = c.platform === 'win32' ? 'node.exe' : 'node';
  const theirs = agentFolders();
  const found = [...(mine ? c.path.dirs.map((d) => path.join(d, name)).filter((p) => real(p) === mine) : []), c.node].find((p) => !othersReach(c, theirs, p));
  if (!found) throw new Error(`An agent or another person can change the Node at "${plainPath(c, c.node)}", so Foreman set up nothing. Use a Node in another folder: open a new terminal, then run: foreman service install`);
  return found;
}

/**
 * The Node of a desktop entry: the name on the PATH that leads to this same Node, as in `nodeOf`, because an upgrade of
 * Homebrew deletes the real one. With no such name that is safe, it is the Node that was given.
 * @param {{platform:string,env:NodeJS.ProcessEnv,node:string}} o
 */
export function lastingNode({ platform, env, node }) {
  const c = /** @type {Ctx} */ (/** @type {any} */ ({ platform, env, node }));
  const name = platform === 'win32' ? 'node.exe' : 'node';
  try {
    const mine = fs.realpathSync.native(node);
    const theirs = agentFolders();
    return String(env.PATH || env.Path || '').split(path.delimiter)
      .filter((d) => path.isAbsolute(d) && !/[\\/]fnm_multishells[\\/]/.test(d)).map((d) => path.join(d, name))
      .find((p) => { try { return fs.realpathSync.native(p) === mine && !othersReach(c, theirs, p); } catch { return false; } }) || node;
  } catch { return node; }
}

/** The environment of the unit: folders only. @param {Ctx} c */
function envOf(c) {
  /** @type {[string,string][]} */ const out = [];
  for (const k of ['FOREMAN_HOME', 'CLAUDE_CONFIG_DIR']) {
    const v = c.env[k];
    if (v) out.push([k, plainPath(c, path.resolve(v))]);
  }
  return out;
}

/**
 * One system. `texts` gives the files of the unit. `look` says what is there now. `known`: the service manager has the
 * unit, also with no file of it. `on`: nothing is left to do. `start` makes the files count, and it (re)starts the
 * watcher. `stop` ends the watcher and removes its unit. `mine` is false for a unit that a person wrote.
 * @typedef {{texts:()=>{file:string,text:string|Buffer}[],files:()=>string[],mine:()=>boolean,look:()=>{installed:boolean,known:boolean,running:boolean,on:boolean},start:()=>void,stop:()=>void,pid:(ask:Ask)=>Promise<string|null>}} System
 * `pid` is the process id of the watcher that the service manager names now, an empty text for none, or null for no answer.
 * @typedef {(cmd:string,args:string[])=>Promise<string|null>} Ask
 */

const read = (file) => { try { return fs.readFileSync(file); } catch { return null; } };
/** `rmSync` of Node 24.11 leaves a link whose target is gone, and it gives no error. `unlinkSync` removes each link. */
const drop = (file) => { try { fs.unlinkSync(file); } catch (e) { if (/** @type {any} */ (e).code !== 'ENOENT') throw e; } };
/** A file with the name of ours that a person wrote stays. */
const ours = (file) => { const t = read(file); return t !== null && t.includes(MADE); };
const mustBeOurs = (file) => { if (read(file) !== null && !ours(file)) throw new Error(`Foreman did not make the file "${file}", so it changed nothing. Move that file, then run the command again.`); };

/** @param {Ctx} c @returns {System} */
function linux(c) {
  const file = path.join(c.env.XDG_CONFIG_HOME || path.join(c.home, '.config'), 'systemd', 'user', UNIT);
  const q = (s) => `"${s.replace(/[\\"]/g, '\\$&').replace(/%/g, '%%')}"`;
  // A $ in an argument names a variable, so it is written two times. systemd reads the program path as it is.
  const word = (s) => q(plainPath(c, s)).replace(/\$/g, '$$$$');
  const wants = path.join(path.dirname(file), 'default.target.wants', UNIT); // `enable` makes this link
  const linked = () => { try { return fs.lstatSync(wants).isSymbolicLink(); } catch { return false; } };
  const ctl = (...a) => c.call('systemctl', ['--user', ...a]);
  const must = (...a) => { if (!ctl(...a).ok) throw new Error('Linux did not accept the service, so Foreman changed nothing. It needs systemd and a normal sign-in of this person. Without them, run: foreman watch'); };
  return {
    texts: () => [{ file, text: `# ${MADE}
[Unit]
Description=Metorite Foreman: foreman watch
StartLimitIntervalSec=0

[Service]
Type=exec
ExecStart=${q(plainPath(c, nodeOf(c)))} ${word(c.foreman)} watch
${[['PATH', c.path.dirs.join(':')], ...envOf(c)].map(([k, v]) => `Environment=${q(`${k}=${v}`)}`).join('\n')}
Restart=always
RestartSec=${AGAIN_S}
KillMode=process
OOMPolicy=continue

[Install]
WantedBy=default.target
` }],
    files: () => (ours(file) ? [file] : []),
    mine: () => ours(file) || read(file) === null,
    look: () => {
      const enabled = ctl('is-enabled', UNIT).ok || linked();
      const state = ctl('is-active', UNIT).out; // `activating` is the wait after a crash
      const live = state === 'active' || state === 'activating';
      const installed = ours(file) && enabled;
      return { installed, known: enabled || live, running: state === 'active', on: installed && live };
    },
    start: () => { must('daemon-reload'); must('enable', UNIT); must('restart', UNIT); },
    stop: () => {
      // `disable` fails when a person deleted the file, and `stop` fails when the unit is not loaded any more. So the
      // state decides, and not the exit code. No answer at all is no proof that the watcher ended.
      if (!ctl('disable', '--now', UNIT).ok) ctl('stop', UNIT);
      if (['active', 'activating', ''].includes(ctl('is-active', UNIT).out)) throw new Error('Linux did not stop the service, so Foreman removed nothing. Run the command again in a normal sign-in of this person.');
      if (linked()) drop(wants);
      drop(file);
      ctl('daemon-reload');
    },
    pid: async (ask) => { const n = /^MainPID=(\d+)$/m.exec(await ask('systemctl', ['--user', 'show', UNIT, '--property=MainPID']) ?? '')?.[1]; return n === '0' ? '' : n ?? null; },
  };
}

/** @param {Ctx} c @returns {System} */
function mac(c) {
  const file = path.join(c.home, 'Library', 'LaunchAgents', `${LABEL}.plist`);
  const domain = `gui/${c.uid}`;
  const s = (t) => `<string>${xml(t)}</string>`;
  const ctl = (...a) => c.call('/bin/launchctl', a);
  const loaded = () => ctl('print', `${domain}/${LABEL}`);
  const unload = () => {
    if (!loaded().ok) return true;
    ctl('bootout', `${domain}/${LABEL}`);
    for (let i = 0; i < 20 && loaded().ok; i++) c.wait(500); // launchd answers before the end
    return !loaded().ok;
  };
  return {
    texts: () => [{ file, text: `<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<!-- ${MADE} -->
<plist version="1.0"><dict>
<key>Label</key>${s(LABEL)}
<key>ProgramArguments</key><array>${s(plainPath(c, nodeOf(c)))}${s(plainPath(c, c.foreman))}${s('watch')}</array>
<key>EnvironmentVariables</key><dict>${[['PATH', c.path.dirs.join(':')], ...envOf(c)].map(([k, v]) => `<key>${k}</key>${s(v)}`).join('')}</dict>
<key>RunAtLoad</key><true/>
<key>KeepAlive</key><true/>
<key>ThrottleInterval</key><integer>${AGAIN_S}</integer>
<key>AbandonProcessGroup</key><true/>
</dict></plist>
` }],
    files: () => (ours(file) ? [file] : []),
    mine: () => ours(file) || read(file) === null,
    look: () => {
      const l = loaded();
      return { installed: ours(file), known: l.ok, running: l.ok && /^\s*state = running$/m.test(l.out), on: ours(file) && l.ok };
    },
    start: () => {
      const free = unload();
      ctl('enable', `${domain}/${LABEL}`); // a person can have turned it off before
      if (!free || !ctl('bootstrap', domain, file).ok) throw new Error('macOS did not accept the service, so Foreman changed nothing. Run the command in the Terminal app, in a normal sign-in of this person.');
    },
    stop: () => {
      if (!unload()) throw new Error('macOS did not stop the service, so Foreman removed nothing. Run the command again in the Terminal app.');
      drop(file);
    },
    pid: async (ask) => { const t = await ask('/bin/launchctl', ['print', `${domain}/${LABEL}`]); return t ? /^\s*pid = ([1-9]\d*)$/m.exec(t)?.[1] ?? '' : null; },
  };
}

/** @param {Ctx} c @returns {System} */
function windows(c) {
  const sys32 = (...p) => path.win32.join(c.env.SystemRoot || 'C:\\Windows', 'System32', ...p);
  const user = c.env.USERNAME || os.userInfo().username;
  const task = `Metorite Foreman watch (${user.replace(/[\p{C}\\/:*?"<>|%]/gu, '_')})`;
  // One place for each person. So a terminal with another FOREMAN_HOME finds the same service.
  const dir = path.join(c.env.LOCALAPPDATA || path.join(c.home, 'AppData', 'Local'), 'MetoriteForeman', 'service');
  const taskFile = path.join(dir, 'service-task.xml');
  const utf16 = (t) => Buffer.from(`\ufeff${t.replace(/\r?\n/g, '\r\n')}`, 'utf16le');
  const vbs = (s) => `"${s.replace(/"/g, '""')}"`;
  const list = (what) => { try { return fs.readdirSync(dir).filter((n) => what.test(n)).map((n) => path.join(dir, n)); } catch { return []; } };
  const launchers = () => list(LAUNCHER);
  // A new name for each start. The launcher and the watcher of an old one end when their own file is gone, so two never stay.
  const ctl = (...a) => c.call(sys32('schtasks.exe'), a);
  const known = () => ctl('/Query', '/TN', task).ok;
  /** The watcher of a launcher, when its process lives. */
  const holder = (l = launchers()[0]) => { const h = l ? readHolder(pidOf(l)) : null; return h && h.match !== 'different' ? h : null; };
  const until = (done, ms) => { for (let i = 0; i < ms / 250 && !done(); i++) c.wait(250); };
  /** Remove launchers, and wait for the end of the watchers that Foreman knows. Another one ends by itself. @param {string[]} files */
  const end = (files) => {
    const pids = files.map((f) => holder(f)?.pid).filter((p) => p !== undefined);
    files.forEach(drop);
    until(() => !pids.some((p) => alive(p)), 10000);
    files.forEach((f) => drop(pidOf(f)));
  };
  const script = () => utf16(`' ${MADE}
' It starts "foreman watch" with no window, and again ${AGAIN_S} seconds after a crash. It ends when this file is gone.
Set sh = CreateObject("WScript.Shell")
Set files = CreateObject("Scripting.FileSystemObject")
own = WScript.ScriptFullName
If WScript.Arguments.Count = 0 Then
sh.Run ${vbs(`"${sys32('wscript.exe')}" //B //Nologo "`)} & own & ${vbs('" loop')}, 0, False
WScript.Quit
End If
Set env = sh.Environment("Process")
p = ""
${c.path.dirs.map((d) => `p = p & ${vbs(`${d};`)}`).join('\n')}
env("PATH") = p
${envOf(c).map(([k, v]) => `env("${k}") = ${vbs(v)}\n`).join('')}env("${SERVICE_ENV}") = own
Do While files.FileExists(own)
sh.Run ${vbs(`"${plainPath(c, nodeOf(c))}" "${plainPath(c, c.foreman)}" watch`)}, 0, True
If Not files.FileExists(own) Then Exit Do
WScript.Sleep ${AGAIN_S * 1000}
Loop
`);
  const definition = (launcher) => {
    const who = xml(c.env.USERDOMAIN ? `${c.env.USERDOMAIN}\\${user}` : user);
    return utf16(`<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
<RegistrationInfo><Description>${xml(MADE)}</Description></RegistrationInfo>
<Triggers><LogonTrigger><Enabled>true</Enabled><UserId>${who}</UserId></LogonTrigger></Triggers>
<Principals><Principal id="Author"><UserId>${who}</UserId><LogonType>InteractiveToken</LogonType><RunLevel>LeastPrivilege</RunLevel></Principal></Principals>
<Settings>
<MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
<DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
<StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
<AllowStartOnDemand>true</AllowStartOnDemand>
<Enabled>true</Enabled>
<Hidden>false</Hidden>
<ExecutionTimeLimit>PT0S</ExecutionTimeLimit>
<Priority>5</Priority>
</Settings>
<Actions Context="Author"><Exec><Command>${xml(sys32('wscript.exe'))}</Command><Arguments>//B //Nologo &quot;${xml(plainPath(c, launcher))}&quot;</Arguments></Exec></Actions>
</Task>
`);
  };
  return {
    texts: () => {
      const text = script();
      const old = launchers().find((f) => read(f)?.equals(text));
      if (old && !fs.existsSync(pidOf(old)) && known()) until(() => fs.existsSync(pidOf(old)), START_WAIT_MS); // it starts now
      const launcher = old && holder(old) ? old : path.join(dir, `service-${crypto.randomBytes(4).toString('hex')}.vbs`);
      return [{ file: launcher, text }, { file: taskFile, text: definition(launcher) }];
    },
    files: () => [...launchers(), ...(fs.existsSync(taskFile) ? [taskFile] : [])],
    mine: () => true,
    look: () => {
      const task = known();
      const installed = launchers().length > 0 && task;
      const running = holder() !== null;
      return { installed, known: task, running, on: installed && running };
    },
    start: () => {
      if (!ctl('/Create', '/TN', task, '/XML', taskFile, '/F').ok) throw new Error('Windows did not accept the scheduled task, so Foreman changed nothing. Ask the administrator of this PC if a person may make one. Without it, run: foreman watch');
      const now = String(read(taskFile)?.toString('utf16le')); // it names the launcher that counts
      end(launchers().filter((f) => !now.includes(path.basename(f))));
      if (!ctl('/Run', '/TN', task).ok) throw new Error('Windows did not start the scheduled task, so Foreman changed nothing. Run the command again.');
      until(() => holder() !== null, START_WAIT_MS); // the watcher saves its process id
    },
    stop: () => {
      if (known() && !ctl('/Delete', '/TN', task, '/F').ok) throw new Error('Windows did not remove the scheduled task, so Foreman removed nothing. Run the command again.');
      end(launchers());
      drop(taskFile);
      list(/^service-[0-9a-f]{8}\.pid$/).forEach(drop);
      try { fs.rmdirSync(dir); } catch { /* it holds something else, or it is gone */ }
    },
    // The launcher is in the folder of this person, and never the one that a variable names.
    // Windows gives the process id of a dead watcher to another process, so only the same start time is a proof.
    pid: async () => {
      /** @type {string|null} */ let out = '';
      for (const l of launchers()) {
        const text = read(pidOf(l));
        const [pid, start] = String(text ?? '').split('\n');
        const match = pid !== String(process.pid) ? 'different' : compareStart(start, born || procStart(process.pid, { platform: 'win32', run: c.spawn, env: c.env }));
        if (match === 'same') return pid;
        // Our own save beside this launcher did not work yet (`noteService`), so an old number there says nothing of us.
        if (text === null || match === 'unknown' || path.basename(pidOf(l)) === unsaved) out = null;
      }
      return out;
    },
  };
}

/** @param {Ctx} c @returns {System} */
function systemOf(c) {
  const make = { linux, darwin: mac, win32: windows }[c.platform];
  if (!make) throw new Error('Foreman can set up a service on Linux, macOS and Windows only. Here, run: foreman watch');
  return make(c);
}

/** Why this person may not install now. It throws one sentence, and nothing is written yet. @param {Ctx} c */
function refuse(c) {
  const admin = adminCheck({ platform: /** @type {any} */ (c.platform), run: /** @type {any} */ (c.spawn), env: c.env, uid: c.uid });
  if (admin.admin) throw new Error(`Foreman sets up no service for an administrator (${admin.cause}). Run the command as an ordinary user, in a normal terminal.`);
  if (!connectionInfo()) throw new Error(NOT_CONNECTED);
  if (!hasRunner()) throw new Error(NO_RUNNER);
  loadToken(); // a file that does not open says so here, and not in a service that nobody sees
  loadRunner();
}

/** Set up the service and start it. A second call changes nothing. A failure puts back what was there. @param {Parameters<typeof context>[0]} [o] */
export function installService(o = {}) {
  if (inAgent(o.env)) throw new Error('A person must set up the service. Run this command yourself, in your own terminal.');
  const c = context(o);
  const s = systemOf(c);
  const base = o.base === undefined ? installedBase() : o.base;
  // §22.5 U25. With no service, the trial waits for one, so an install must go on then.
  if (base && s.files().length && readState(base)?.phase === 'trial') throw new Error('Foreman checks its new version now, so it changed nothing. Wait 15 minutes, then run the command again.');
  refuse(c);
  c.path = pathOf(c);
  const want = s.texts();
  if (c.platform !== 'win32') want.forEach((w) => mustBeOurs(w.file));
  if (want.some((w) => hasToken(w.text.toString('utf8')) || hasToken(w.text.toString('utf16le')))) throw new Error('A value of this terminal looks like a token, so Foreman set up nothing.');
  const files = want.map((w) => w.file);
  const same = want.every((w) => read(w.file)?.equals(Buffer.from(/** @type {any} */ (w.text))));
  const now = s.look();
  if (!now.running && loopRuns()) throw new Error(`Close the other "foreman watch" of this machine, then run: foreman service install. Two watchers cannot run, so Foreman changed nothing.`);
  const answer = (changed) => {
    const kept = readJson(serviceFile(), null);
    const screen = hasScreen(c.env, /** @type {any} */ (c.platform));
    if (!kept || kept.screen !== screen) writeJson(serviceFile(), { version: 1, installedAt: new Date().toISOString(), screen });
    return { platform: c.platform, changed, running: s.look().running, files, leftOut: c.path.left };
  };
  if (same && now.on) return answer(false);
  const had = s.files().map((file) => ({ file, text: /** @type {Buffer} */ (read(file)) }));
  try {
    for (const w of want) put(w.file, w.text);
    s.start();
  } catch (e) {
    if (!had.length) { try { s.stop(); } catch { /* it was never there */ } }
    for (const f of files) if (!had.some((h) => h.file === f)) drop(f);
    for (const h of had) put(h.file, h.text);
    if (had.length && !s.look().on) { try { s.start(); } catch { /* the old one starts at the next sign-in */ } }
    throw e;
  }
  return answer(true);
}

/** Remove what `installService` made, and nothing else. @param {Parameters<typeof context>[0]} [o] */
export function uninstallService(o = {}) {
  const c = context(o);
  const s = systemOf(c);
  const removed = s.files();
  // The service manager can have a unit whose files a person deleted.
  const there = s.mine() && (removed.length > 0 || s.look().known || s.look().running);
  if (there) s.stop();
  drop(serviceFile());
  return { platform: c.platform, there, removed };
}

/** The first file of our service here: its unit, or the launcher of Windows. Null with none. @param {Parameters<typeof context>[0]} [o] @returns {string|null} */
export const serviceUnit = (o = {}) => systemOf(context(o)).files()[0] ?? null;

/**
 * The Foreman home of the service, from its own files: the watcher works there, whatever this terminal says. Null with
 * no file of ours. The three patterns undo the quoting of the three `texts`.
 * @param {Parameters<typeof context>[0]} [o] @returns {string|null}
 */
export function serviceHome(o = {}) {
  const c = context(o);
  const file = systemOf(c).files()[0];
  const t = file && (c.platform !== 'win32' || file.endsWith('.vbs')) && read(file)?.toString(c.platform === 'win32' ? 'utf16le' : 'utf8');
  if (!t) return null;
  const at = c.platform === 'linux' ? /^Environment="FOREMAN_HOME=(.*)"$/m.exec(t)?.[1].replace(/\\(.)/g, '$1').replace(/%%/g, '%')
    : c.platform === 'darwin' ? /<key>FOREMAN_HOME<\/key><string>(.*?)<\/string>/.exec(t)?.[1].replace(/&(lt|gt|quot|apos|amp);/g, (_, n) => ({ lt: '<', gt: '>', quot: '"', apos: "'", amp: '&' }[n]))
      : /^env\("FOREMAN_HOME"\) = "(.*)"\r?$/m.exec(t)?.[1].replace(/""/g, '"');
  return at || path.join(c.home, '.metorite', 'foreman');
}

/** @param {Parameters<typeof context>[0]} [o] */
export function serviceStatus(o = {}) {
  const c = context(o);
  const s = systemOf(c);
  const { installed, known, running } = s.look();
  const files = s.files();
  return { platform: c.platform, installed, running, files, part: !installed && s.mine() && (known || running || files.length > 0), other: !running && loopRuns() };
}

/** One question to the service manager that blocks nothing: the sync goes on. @type {(cmd:string,args:string[],o:any)=>Promise<any>} */
const askBeside = (cmd, args, o) => new Promise((done) => { execFile(cmd, args, o, (e, stdout) => done({ status: e ? 1 : 0, stdout })); });

/**
 * Is this process the watcher of the service (§22.5 U12)? Only the service manager can say it, and a variable alone is
 * nothing. Null: it gave no answer, and a service is set up here. The caller then takes nothing and advises nothing.
 * @param {Parameters<typeof context>[0]} [o] @returns {Promise<boolean|null>}
 */
export async function isServiceWatcher(o = {}) {
  const c = context(o);
  const run = o.run || askBeside;
  try {
    const s = systemOf(c);
    const pid = await s.pid(async (cmd, args) => {
      try {
        const r = await run(cmd, args, { env: withoutTokens(c.env), encoding: 'utf8', shell: false, windowsHide: true, timeout: 20000 });
        return r && !r.error && r.status === 0 ? String(r.stdout || '') : null;
      } catch { return null; }
    });
    return pid === null ? (s.files().length || !s.mine() ? null : false) : pid === String(process.pid);
  } catch { return null; }
}

/** How often the watcher of Windows looks for its launcher, and how long it waits before it asks for its start time again. */
const LOOK_MS = 2000;
const ASK_MS = 30000;
/** The start time of this process, when `noteService` read it. A new question to PowerShell would stop the sync for a second. */
let born = '';
/** The name of the file beside the launcher that started us, until our process id is in it. */
let unsaved = '';

/**
 * `foreman watch` calls this first. It does something only for the watcher of the Windows service: it saves its process
 * id beside its launcher, and it ends this process when the launcher is gone. A job never gets the mark.
 * @param {{exit?:()=>void,start?:(pid:number)=>string|null,askMs?:number}} [o] a test gives these
 */
export function noteService({ exit = () => process.exit(0), start = procStart, askMs = ASK_MS } = {}) {
  const launcher = process.env[SERVICE_ENV];
  delete process.env[SERVICE_ENV];
  if (!launcher || !LAUNCHER.test(path.basename(launcher))) return;
  const file = pidOf(launcher);
  born = '';
  unsaved = path.basename(file);
  let next = 0;
  let saveAt = 0;
  let saved = '';
  const save = () => {
    const text = `${process.pid}\n${born}`;
    if (text === saved || performance.now() < saveAt) return;
    // A save that fails tries for half a second and stops the sync, so the next one waits as long as the question below.
    try { writeFileAtomic(file, text); saved = text; unsaved = ''; } catch { saveAt = performance.now() + askMs; }
  };
  const look = () => {
    if (!fs.existsSync(launcher)) { drop(file); exit(); return; }
    save();
    if (born || performance.now() < next) return;
    born = start(process.pid) || ''; // a busy PC can give no answer, so ask again later
    next = performance.now() + askMs;
    save();
  };
  look();
  setInterval(look, LOOK_MS).unref();
}

export const LINGER = 'When you log out, Linux ends the watcher and its agents. To keep them running after logout, run: loginctl enable-linger';

/** `foreman service install | uninstall | status`. @param {string[]} rest @param {(data:any,text:string)=>void} out @param {Parameters<typeof context>[0]} [o] */
export function serviceCommand(rest, out, o = {}) {
  const sub = rest.length === 1 ? rest[0] : '';
  if (sub === 'install') {
    const r = installService(o);
    const linux = r.platform === 'linux';
    out({ ...r, ...(linux ? { afterLogout: 'loginctl enable-linger' } : {}) }, [
      ...(r.changed ? ['Set up:', ...r.files, 'foreman watch now starts when you sign in.'] : ['The service was set up already. Nothing changed.']),
      r.running ? 'It runs now.' : 'It does not run yet. Run: foreman service status',
      ...(r.leftOut.length ? [leftText(r.leftOut)] : []),
      ...(linux ? [LINGER] : []),
    ].join('\n'));
    return 0;
  }
  if (sub === 'uninstall') {
    const r = uninstallService(o);
    out(r, r.there ? `${r.removed.length ? `Removed:\n${r.removed.join('\n')}` : 'Removed the service. Its files were gone already.'}\nAgents that work go on. Your sign-in and your folders stay.` : 'Nothing was set up.');
    return 0;
  }
  if (sub === 'status') {
    const r = serviceStatus(o);
    out(r, `${r.installed ? 'The service is installed.' : r.part ? 'Only a part of the service is there. To repair it, run: foreman service install. To remove it, run: foreman service uninstall' : 'The service is not installed. Run: foreman service install'}\n${r.running ? 'It runs.' : 'It does not run.'}${r.other ? ' Another "foreman watch" runs on this machine. Close it, and the service goes on.' : ''}`);
    return 0;
  }
  throw new Error('Run: foreman service install, uninstall or status');
}
