// @ts-check
/**
 * `foreman service`: `foreman watch` starts at sign-in, starts again after a crash, and shows no window
 * (FORGE-8a, metorite_forge.md §14.2). One unit for each system, for this person alone:
 *
 *   Linux    a systemd user unit
 *   macOS    a LaunchAgent
 *   Windows  a scheduled task at logon, and a hidden launcher (wscript) in the Foreman home
 *
 * The jobs must outlive the watcher. A supervisor is a detached process, and the unit must not end it:
 *   Linux    KillMode=process, so systemd ends the watcher alone.
 *   macOS    AbandonProcessGroup, so launchd leaves the other processes alone.
 *   Windows  The task ends at once and leaves the launcher behind. So no task runs that a person or a time limit
 *            can end together with its processes. `uninstall` ends the watcher by its own process id.
 *
 * No text here holds a token: the watcher reads the saved ones itself.
 */
import crypto from 'node:crypto';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { connectionInfo, hasRunner, loadRunner, loadToken, NO_RUNNER, NOT_CONNECTED } from './connection.mjs';
import { findProgram } from './resolve.mjs';
import { inAgent, withoutTokens } from './safety.mjs';
import { hasScreen, put, xml } from './screen/desktop.mjs';
import { homeDir, testOn, writeFileAtomic, writeJson } from './store.mjs';
import { adminCheck, procStart, readHolder } from './tree.mjs';

export const UNIT = 'metorite-foreman-watch.service';
export const LABEL = 'com.metorite.foreman.watch';
const MADE = 'Made by "foreman service install". To remove it, run: foreman service uninstall';
/** The wait before a new start after a crash. */
const AGAIN_S = 30;
/** The launcher of Windows sets this, so that the watcher saves its process id. */
const SERVICE_ENV = 'FOREMAN_SERVICE';

/** What `install` keeps: `screen`, the answer of hasScreen() in the terminal of the person. CLD-2 reads it, because a service has no terminal to ask. */
export const serviceFile = () => path.join(homeDir(), 'service.json');
const holderFile = () => path.join(homeDir(), 'service.pid');

/**
 * The world of one call. A test gives each part, and it can never reach the service manager of its machine.
 * @param {{platform?:string,home?:string,env?:NodeJS.ProcessEnv,uid?:number,node?:string,foreman?:string,
 *   run?:(cmd:string,args:string[],o:any)=>any,find?:(name:string,PATH:string)=>string|null,isDir?:(p:string)=>boolean,
 *   kill?:(pid:number)=>void,wait?:(ms:number)=>void}} o
 */
function context(o) {
  if (!o.run && testOn()) throw new Error('A test must give its own command runner.');
  const env = o.env || process.env;
  const platform = o.platform || process.platform;
  const spawn = o.run || spawnSync;
  return {
    platform, env, spawn, uid: o.uid ?? process.getuid?.(),
    home: o.home || os.homedir(),
    state: homeDir(),
    node: o.node || process.execPath,
    foreman: o.foreman || fs.realpathSync(fileURLToPath(new URL('../foreman.mjs', import.meta.url))),
    find: o.find || ((name, PATH) => findProgram(name, { ...env, PATH, Path: PATH })),
    isDir: o.isDir || ((p) => { try { return fs.statSync(p).isDirectory(); } catch { return false; } }),
    kill: o.kill || ((pid) => { process.kill(pid); }),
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

/**
 * The PATH of the unit: the folders of this terminal that are there and stay there. A service starts with a short
 * PATH, and then it finds no `claude`. A folder that lives only as long as this terminal (fnm) becomes its real folder.
 * @param {Ctx} c
 */
function pathOf(c) {
  const win = c.platform === 'win32';
  const sep = win ? ';' : ':';
  /** @type {string[]} */ const dirs = [];
  for (let d of String(c.env.PATH || c.env.Path || '').split(sep)) {
    if (/[\\/]fnm_multishells[\\/]/.test(d)) { try { d = fs.realpathSync(d); } catch { continue; } }
    if ((win ? path.win32 : path).isAbsolute(d) && !/[\p{C}"]/u.test(d) && !hasToken(d) && !dirs.includes(d) && c.isDir(d)) dirs.push(d);
  }
  for (const name of ['claude', 'git']) {
    if (!c.find(name, dirs.join(sep))) throw new Error(`Foreman did not find "${name}" on the PATH of this terminal, so it set up nothing. Install it, open a new terminal, then run: foreman service install`);
  }
  return dirs;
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
 * One system. `texts` gives the files of the unit. `look` says what is there now: `on` means that nothing is left to
 * do. `start` makes the files count, and it (re)starts the watcher. `stop` ends the watcher and removes its unit.
 * @typedef {{texts:()=>{file:string,text:string|Buffer}[],files:()=>string[],look:()=>{installed:boolean,running:boolean,on:boolean},start:()=>void,stop:()=>void}} System
 */

const read = (file) => { try { return fs.readFileSync(file); } catch { return null; } };
const drop = (file) => { fs.rmSync(file, { force: true }); };
/** A file with the name of ours that a person wrote stays. */
const ours = (file) => { const t = read(file); return t !== null && t.includes(MADE); };
const mustBeOurs = (file) => { if (read(file) !== null && !ours(file)) throw new Error(`Foreman did not make the file "${file}", so it changed nothing. Move that file, then run the command again.`); };

/** @param {Ctx} c @returns {System} */
function linux(c) {
  const file = path.join(c.env.XDG_CONFIG_HOME || path.join(c.home, '.config'), 'systemd', 'user', UNIT);
  const q = (s) => `"${s.replace(/[\\"]/g, '\\$&').replace(/%/g, '%%')}"`;
  const word = (s) => q(plainPath(c, s)).replace(/\$/g, '$$$$'); // a $ in a command names a variable
  const ctl = (...a) => c.call('systemctl', ['--user', ...a]);
  const must = (...a) => { if (!ctl(...a).ok) throw new Error('Linux did not accept the service, so Foreman changed nothing. It needs systemd and a normal sign-in of this person. Without them, run: foreman watch'); };
  return {
    texts: () => [{ file, text: `# ${MADE}
[Unit]
Description=Metorite Foreman: foreman watch
StartLimitIntervalSec=0

[Service]
Type=exec
ExecStart=${word(c.node)} ${word(c.foreman)} watch
${[['PATH', pathOf(c).join(':')], ...envOf(c)].map(([k, v]) => `Environment=${q(`${k}=${v}`)}`).join('\n')}
Restart=always
RestartSec=${AGAIN_S}
KillMode=process
OOMPolicy=continue

[Install]
WantedBy=default.target
` }],
    files: () => (ours(file) ? [file] : []),
    look: () => {
      const installed = ours(file) && ctl('is-enabled', UNIT).ok;
      const state = ctl('is-active', UNIT).out; // `activating` is the wait after a crash
      return { installed, running: state === 'active', on: installed && (state === 'active' || state === 'activating') };
    },
    start: () => { must('daemon-reload'); must('enable', UNIT); must('restart', UNIT); },
    stop: () => {
      if (!ctl('disable', '--now', UNIT).ok) throw new Error('Linux did not stop the service, so Foreman removed nothing. Run the command again in a normal sign-in of this person.');
      drop(file);
      ctl('daemon-reload');
    },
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
<key>ProgramArguments</key><array>${s(plainPath(c, c.node))}${s(plainPath(c, c.foreman))}${s('watch')}</array>
<key>EnvironmentVariables</key><dict>${[['PATH', pathOf(c).join(':')], ...envOf(c)].map(([k, v]) => `<key>${k}</key>${s(v)}`).join('')}</dict>
<key>RunAtLoad</key><true/>
<key>KeepAlive</key><true/>
<key>ThrottleInterval</key><integer>${AGAIN_S}</integer>
<key>AbandonProcessGroup</key><true/>
</dict></plist>
` }],
    files: () => (ours(file) ? [file] : []),
    look: () => {
      const l = loaded();
      return { installed: ours(file), running: l.ok && /^\s*state = running$/m.test(l.out), on: ours(file) && l.ok };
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
  };
}

/** @param {Ctx} c @returns {System} */
function windows(c) {
  const sys32 = (...p) => path.win32.join(c.env.SystemRoot || 'C:\\Windows', 'System32', ...p);
  const user = c.env.USERNAME || os.userInfo().username;
  const task = `Metorite Foreman watch (${user.replace(/[\p{C}\\/:*?"<>|%]/gu, '_')})`;
  const taskFile = path.join(c.state, 'service-task.xml');
  const utf16 = (t) => Buffer.from(`\ufeff${t.replace(/\r?\n/g, '\r\n')}`, 'utf16le');
  const vbs = (s) => `"${s.replace(/"/g, '""')}"`;
  const launchers = () => fs.readdirSync(c.state).filter((n) => /^service-[0-9a-f]{8}\.vbs$/.test(n)).map((n) => path.join(c.state, n));
  // A new name for each start: an old launcher ends when its own file is gone, so two never run.
  const old = launchers()[0];
  const ctl = (...a) => c.call(sys32('schtasks.exe'), a);
  const known = () => ctl('/Query', '/TN', task).ok;
  const holder = () => { const h = readHolder(holderFile()); return h && h.match !== 'different' ? h : null; };
  /** End the watcher of the service alone: never its tree. */
  const end = () => { const h = holder(); if (h) { try { c.kill(h.pid); } catch { /* gone */ } } };
  /** Foreman ends no process that only might be the watcher. */
  const sure = () => { const h = holder(); if (h && h.match !== 'same') throw new Error('Windows did not say in time which process is the watcher, so Foreman changed nothing. Run the command again.'); };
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
${pathOf(c).map((d) => `p = p & ${vbs(`${d};`)}`).join('\n')}
env("PATH") = p
${[...envOf(c), [SERVICE_ENV, '1']].map(([k, v]) => `env("${k}") = ${vbs(v)}`).join('\n')}
Do While files.FileExists(own)
sh.Run ${vbs(`"${plainPath(c, c.node)}" "${plainPath(c, c.foreman)}" watch`)}, 0, True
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
      const same = old && read(old)?.equals(text) && holder();
      const launcher = same ? old : path.join(c.state, `service-${crypto.randomBytes(4).toString('hex')}.vbs`);
      return [{ file: launcher, text }, { file: taskFile, text: definition(launcher) }];
    },
    files: () => [...launchers(), ...(fs.existsSync(taskFile) ? [taskFile] : [])],
    look: () => {
      const installed = launchers().length > 0 && known();
      const running = holder() !== null;
      return { installed, running, on: installed && running };
    },
    start: () => {
      sure();
      if (!ctl('/Create', '/TN', task, '/XML', taskFile, '/F').ok) throw new Error('Windows did not accept the scheduled task, so Foreman changed nothing. Ask the administrator of this PC if a person may make one. Without it, run: foreman watch');
      const now = String(read(taskFile)?.toString('utf16le')); // it names the launcher that counts
      for (const f of launchers()) if (!now.includes(path.basename(f))) drop(f);
      end();
      drop(holderFile());
      if (!ctl('/Run', '/TN', task).ok) throw new Error('Windows did not start the scheduled task, so Foreman changed nothing. Run the command again.');
      for (let i = 0; i < 80 && !holder(); i++) c.wait(250); // the watcher saves its process id
    },
    stop: () => {
      sure();
      if (known() && !ctl('/Delete', '/TN', task, '/F').ok) throw new Error('Windows did not remove the scheduled task, so Foreman removed nothing. Run the command again.');
      for (const f of launchers()) drop(f);
      drop(taskFile);
      end();
      drop(holderFile());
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
  refuse(c);
  const s = systemOf(c);
  const want = s.texts();
  if (c.platform !== 'win32') want.forEach((w) => mustBeOurs(w.file));
  if (want.some((w) => hasToken(w.text.toString('utf8')) || hasToken(w.text.toString('utf16le')))) throw new Error('A value of this terminal looks like a token, so Foreman set up nothing.');
  const files = want.map((w) => w.file);
  const same = want.every((w) => read(w.file)?.equals(Buffer.from(/** @type {any} */ (w.text))));
  if (same && s.look().on) return { platform: c.platform, changed: false, running: s.look().running, files };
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
  if (!fs.existsSync(serviceFile())) writeJson(serviceFile(), { version: 1, installedAt: new Date().toISOString(), screen: hasScreen(c.env, /** @type {any} */ (c.platform)) });
  return { platform: c.platform, changed: true, running: s.look().running, files };
}

/** Remove what `installService` made, and nothing else. @param {Parameters<typeof context>[0]} [o] */
export function uninstallService(o = {}) {
  const c = context(o);
  const s = systemOf(c);
  const removed = s.files();
  if (removed.length || s.look().installed) s.stop();
  drop(serviceFile());
  return { platform: c.platform, removed };
}

/** @param {Parameters<typeof context>[0]} [o] */
export function serviceStatus(o = {}) {
  const c = context(o);
  const s = systemOf(c);
  const { installed, running } = s.look();
  return { platform: c.platform, installed, running, files: s.files() };
}

/** `foreman watch` calls this first. On Windows, the watcher of the service saves its process id. A job never gets the mark. */
export function noteService() {
  if (process.env[SERVICE_ENV] !== '1') return;
  delete process.env[SERVICE_ENV];
  try { writeFileAtomic(holderFile(), `${process.pid}\n${procStart(process.pid) || ''}`); } catch { /* disk: the watcher goes on */ }
}

const LINGER = 'When you log out, Linux ends the watcher and its agents. To keep them running after logout, run: loginctl enable-linger';

/** `foreman service install | uninstall | status`. @param {string[]} rest @param {(data:any,text:string)=>void} out @param {Parameters<typeof context>[0]} [o] */
export function serviceCommand(rest, out, o = {}) {
  const sub = rest.length === 1 ? rest[0] : '';
  if (sub === 'install') {
    const r = installService(o);
    const linux = r.platform === 'linux';
    out({ ...r, ...(linux ? { afterLogout: 'loginctl enable-linger' } : {}) }, [
      ...(r.changed ? ['Set up:', ...r.files, 'foreman watch now starts when you sign in.'] : ['The service was set up already. Nothing changed.']),
      r.running ? 'It runs now.' : 'It does not run yet. Run: foreman service status',
      ...(linux ? [LINGER] : []),
    ].join('\n'));
    return 0;
  }
  if (sub === 'uninstall') {
    const r = uninstallService(o);
    out(r, r.removed.length ? `Removed:\n${r.removed.join('\n')}\nAgents that work go on. Your sign-in and your folders stay.` : 'Nothing was set up.');
    return 0;
  }
  if (sub === 'status') {
    const r = serviceStatus(o);
    out(r, `${r.installed ? 'The service is installed.' : 'The service is not installed. Run: foreman service install'}\n${r.running ? 'It runs.' : 'It does not run.'}`);
    return 0;
  }
  throw new Error('Run: foreman service install, uninstall or status');
}
