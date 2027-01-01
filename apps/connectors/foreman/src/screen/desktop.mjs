// @ts-check
/**
 * The desktop part of the screen: one command sets up a Start menu or desktop entry and the start at sign-in,
 * and one command removes it. No console window shows on any system, and no native module or tray library is used.
 *
 *   Windows  a hidden launcher (wscript) + shortcuts in the Start menu, on the desktop and in Startup
 *   macOS    ~/Applications/Metorite Foreman.app + a LaunchAgent
 *   Linux    a .desktop entry in the applications folder, on the desktop and in autostart
 *
 * `open` shows the page. `screen` is the server that stays. A sign-in starts `screen` and opens no window.
 */
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { spawn, spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { PORT, url } from './guard.mjs';
import { ICON } from './icon.mjs';
import { lastingNode } from '../service.mjs';
import { launchCode, ownScreen, ownStop, restScreen, savedScreen, screenAnswers, startScreen, stoppedAt } from './server.mjs';

export const NAME = 'Metorite Foreman';

/** A person at a screen. A server, an SSH session or a CI box stays headless. */
export function hasScreen(env = process.env, platform = process.platform) {
  if (env.FOREMAN_SCREEN === '1') return true;
  if (env.FOREMAN_SCREEN === '0') return false;
  if (env.SSH_CONNECTION || env.SSH_TTY || env.CI) return false;
  if (platform === 'win32' || platform === 'darwin') return true;
  return Boolean(env.DISPLAY || env.WAYLAND_DISPLAY);
}

/** @param {{platform?:string,home?:string,env?:Record<string,string|undefined>,node?:string,foreman?:string,run?:(cmd:string,args:string[],env:any)=>{status:number|null}}} [o] */
function context(o = {}) {
  const env = o.env || process.env;
  const home = o.home || os.homedir();
  const foreman = o.foreman || fs.realpathSync(fileURLToPath(new URL('../../foreman.mjs', import.meta.url)));
  return {
    platform: o.platform || process.platform, home, env, node: o.node || process.execPath, foreman,
    run: o.run || ((cmd, args, e) => spawnSync(cmd, args, { env: e, windowsHide: true, stdio: 'ignore', timeout: 30000 })),
  };
}

export const xml = (s) => s.replace(/[<>&"']/g, (c) => ({ '<': '&lt;', '>': '&gt;', '&': '&amp;', '"': '&quot;', "'": '&apos;' }[c]));
const sh = (s) => `'${s.replace(/'/g, `'\\''`)}'`;
/** One argument of `Exec`. The file is read two times, so each backslash is there twice, and a `%` starts a field code. */
const deskQuote = (s) => `"${s.replace(/[\\"$`]/g, '\\$&').replace(/\\/g, '\\\\').replace(/%/g, '%%')}"`;
export const put = (file, text, mode = 0o644) => { fs.mkdirSync(path.dirname(file), { recursive: true }); fs.writeFileSync(file, text, { mode }); };
const utf16 = (/** @type {string} */ t) => Buffer.from('\ufeff' + t, 'utf16le');
const rm = (file) => { try { fs.rmSync(file, { recursive: true, force: true }); return true; } catch { return false; } };

/**
 * The files that each system gets, in two parts: `entry` (Start menu, desktop: it opens the page in an app window) and
 * `login` (the start at sign-in: the server with no page). `check` names the files that show a part is set up.
 * @typedef {{files:{file:string,text:string|Buffer,mode?:number}[],check:string[],after?:(skip?:string[])=>void}} Part
 * @returns {{files:{file:string,text:string|Buffer,mode?:number}[],remove:string[],entry:Part,login:Part}}
 */
export function plan(c) {
  const { platform: p, home, env, node, foreman } = c;
  if (p === 'win32') {
    const app = env.APPDATA || path.join(home, 'AppData', 'Roaming');
    const vbs = path.join(app, 'MetoriteForeman', 'launch.vbs');
    const q = (s) => s.replace(/"/g, '""');
    // The arguments of the shortcut ("open --app" or "screen") all go on to Foreman.
    // Windows reads a script in the code page of the machine, and a user name can be outside it. UTF-16 has no such limit.
    const text = utf16(`' Starts the Metorite Foreman with no console window. The arguments are "open --app" or "screen".\r\nSet sh = CreateObject("WScript.Shell")\r\nargs = ""\r\nFor Each a In WScript.Arguments\r\nargs = args & " " & a\r\nNext\r\nsh.Run """${q(node)}"" ""${q(foreman)}""" & args, 0, False\r\n`);
    const icon = { file: path.join(app, 'MetoriteForeman', 'foreman.ico'), text: ICON };
    const menu = path.join(app, 'Microsoft', 'Windows', 'Start Menu', 'Programs', `${NAME}.lnk`);
    const startup = path.join(app, 'Microsoft', 'Windows', 'Start Menu', 'Programs', 'Startup', `${NAME}.lnk`);
    // OneDrive can hold the desktop that Windows shows. Only one in the home of this person counts.
    const own = env.USERPROFILE || home;
    const cloud = [env.OneDrive, env.OneDriveCommercial].filter((d) => d && d.toLowerCase().startsWith(own.toLowerCase() + path.sep)).map((d) => path.join(/** @type {string} */ (d), 'Desktop'));
    const desks = [...cloud, path.join(own, 'Desktop')];
    const desk = path.join(desks.find((d) => fs.existsSync(d)) || path.join(own, 'Desktop'), `${NAME}.lnk`);
    const lnk = (file, arg) => { const r = c.run('powershell.exe', ['-NoProfile', '-NonInteractive', '-WindowStyle', 'Hidden', '-Command',
      '$s=(New-Object -ComObject WScript.Shell).CreateShortcut($env:FM_LNK);$s.TargetPath="$env:SystemRoot\\System32\\wscript.exe";$s.Arguments=\'"\'+$env:FM_VBS+\'" \'+$env:FM_ARG;$s.IconLocation=$env:FM_ICON;$s.WindowStyle=7;$s.Description=$env:FM_NAME;$s.Save()'],
    { ...env, FM_LNK: file, FM_VBS: vbs, FM_ARG: arg, FM_ICON: icon.file, FM_NAME: NAME }); if (r && r.status !== 0) throw new Error(`Windows could not make the shortcut "${file}".`); };
    const links = (list) => (/** @type {string[]} */ skip = []) => { for (const [f, a] of list) { if (skip.includes(f)) continue; fs.mkdirSync(path.dirname(f), { recursive: true }); lnk(f, a); } };
    return {
      files: [{ file: vbs, text }, icon], remove: [menu, startup, ...desks.map((d) => path.join(d, `${NAME}.lnk`)), vbs, icon.file],
      entry: { files: [{ file: vbs, text }, icon], check: [menu, desk], after: links([[menu, 'open --app'], [desk, 'open --app']]) },
      login: { files: [{ file: vbs, text }, icon], check: [startup], after: links([[startup, 'screen']]) },
    };
  }
  if (p === 'darwin') {
    const dir = path.join(home, 'Applications', `${NAME}.app`);
    const plist = (id, extra) => `<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">\n<plist version="1.0"><dict>\n${extra}</dict></plist>\n`;
    const agent = path.join(home, 'Library', 'LaunchAgents', 'com.metorite.foreman.plist');
    const entryFiles = [
      { file: path.join(dir, 'Contents', 'Info.plist'), text: plist('app', `<key>CFBundleName</key><string>${xml(NAME)}</string><key>CFBundleIdentifier</key><string>com.metorite.foreman</string><key>CFBundleExecutable</key><string>foreman-open</string><key>CFBundlePackageType</key><string>APPL</string>\n`) },
      { file: path.join(dir, 'Contents', 'MacOS', 'foreman-open'), text: `#!/bin/sh\nexec ${sh(node)} ${sh(foreman)} open --app\n`, mode: 0o755 },
    ];
    const loginFiles = [{ file: agent, text: plist('agent', `<key>Label</key><string>com.metorite.foreman</string><key>ProgramArguments</key><array><string>${xml(node)}</string><string>${xml(foreman)}</string><string>screen</string></array><key>RunAtLoad</key><true/>\n`) }];
    return { files: [...entryFiles, ...loginFiles], remove: [dir, agent], entry: { files: entryFiles, check: [dir] }, login: { files: loginFiles, check: [agent] } };
  }
  const entry = (arg, extra = '') => `[Desktop Entry]\nType=Application\nName=${NAME}\nComment=Agents on this machine\nExec=${deskQuote(node)} ${deskQuote(foreman)} ${arg}\nIcon=${path.join(path.dirname(foreman), 'src', 'screen', 'web', 'icon.svg')}\nTerminal=false\nCategories=Development;\n${extra}`;
  const data = env.XDG_DATA_HOME || path.join(home, '.local', 'share');
  const conf = env.XDG_CONFIG_HOME || path.join(home, '.config');
  const apps = path.join(data, 'applications', 'metorite-foreman.desktop');
  const auto = path.join(conf, 'autostart', 'metorite-foreman.desktop');
  const desk = path.join(home, 'Desktop', 'metorite-foreman.desktop');
  const entryFiles = [{ file: apps, text: entry('open --app'), mode: 0o755 }];
  if (fs.existsSync(path.join(home, 'Desktop'))) entryFiles.push({ file: desk, text: entry('open --app'), mode: 0o755 });
  const loginFiles = [{ file: auto, text: entry('screen', 'X-GNOME-Autostart-enabled=true\n'), mode: 0o755 }];
  return { files: [...entryFiles, ...loginFiles], remove: [apps, auto, desk], entry: { files: entryFiles, check: [apps, desk] }, login: { files: loginFiles, check: [auto] } };
}

/**
 * Set up the entry (Start menu, desktop) and the start at sign-in. `part` picks one: `entry` or `login`.
 * With no `part`, both are set up, as `foreman app install` does.
 * `renew` writes only the links that are there, so a link that a person deleted stays away.
 * @param {Parameters<typeof context>[0] & {part?:'entry'|'login',renew?:boolean}} [o]
 */
export function installApp(o) {
  const c = context(o);
  if (!o || !o.node) c.node = lastingNode(c);
  const p = plan(c);
  const todo = o && o.part ? [p[o.part]] : [p.entry, p.login];
  /** @type {string[]} */ const files = [];
  const skip = o && o.renew ? todo.flatMap((part) => part.check.filter((f) => !fs.existsSync(f))) : [];
  for (const part of todo) for (const f of part.files) if (!files.includes(f.file) && !skip.includes(f.file)) { put(f.file, f.text, f.mode); files.push(f.file); }
  for (const part of todo) if (part.after) part.after(skip);
  return { platform: c.platform, files };
}

/** @param {Parameters<typeof context>[0]} [o] */
export function uninstallApp(o) {
  const c = context(o);
  const p = plan(c);
  const gone = p.remove.filter((f) => fs.existsSync(f) && rm(f));
  return { platform: c.platform, removed: gone };
}

/** @param {Parameters<typeof context>[0]} [o] */
export function appStatus(o) {
  const c = context(o);
  const p = plan(c);
  const has = (list) => list.some((f) => fs.existsSync(f));
  return { platform: c.platform, installed: has(p.remove), entry: has(p.entry.check), login: has(p.login.check), files: p.remove.filter((f) => fs.existsSync(f)) };
}

/**
 * The program that shows the page. By default it is the DEFAULT browser of the person (FORGE-W12, task 6153).
 * Only the desktop entry asks for `app`: then the first window program that is on this machine opens the page
 * with no address bar, so that it looks like a program.
 * @param {ReturnType<typeof context>} c @param {string} target @param {boolean} app
 */
export function browser(c = context(), target = url(), app = false) {
  const { platform: p, env } = c;
  /** @type {{cmd:string,args:string[]}} */
  let b;
  if (p === 'win32') {
    b = { cmd: 'cmd.exe', args: ['/c', 'start', '', target] };
    if (app) {
      const pf = [env['ProgramFiles(x86)'], env.ProgramFiles, env.LOCALAPPDATA].filter(Boolean);
      const rel = ['Microsoft\\Edge\\Application\\msedge.exe', 'Google\\Chrome\\Application\\chrome.exe', 'Programs\\Microsoft\\Edge\\Application\\msedge.exe'];
      for (const d of pf) for (const r of rel) { const f = path.join(/** @type {string} */ (d), r); if (fs.existsSync(f)) return { cmd: f, args: ['--app=' + target] }; }
    }
  } else if (p === 'darwin') {
    b = { cmd: 'open', args: [target] };
    if (app && fs.existsSync('/Applications/Google Chrome.app')) b = { cmd: 'open', args: ['-na', 'Google Chrome', '--args', '--app=' + target] };
  } else {
    b = { cmd: 'xdg-open', args: [target] };
    if (app) {
      for (const n of ['google-chrome', 'chromium', 'chromium-browser', 'microsoft-edge']) {
        const hit = (env.PATH || '').split(path.delimiter).map((d) => path.join(d, n)).find((f) => fs.existsSync(f));
        if (hit) return { cmd: hit, args: ['--app=' + target] };
      }
    }
  }
  return b;
}

/** Carries `before` to a new screen. */
const BEFORE = 'FOREMAN_SCREEN_BEFORE';
/**
 * Start the server that stays, with no window. Returns at once. After a newer stop than `before`, the new screen ends itself. With
 * no `before`, the caller stopped the old screen itself, and only that stop is known.
 * @param {number|null} [before] @param {string} [foreman] @param {NodeJS.ProcessEnv} [env]
 */
export function spawnScreen(before = ownStop(), foreman = fs.realpathSync(fileURLToPath(new URL('../../foreman.mjs', import.meta.url))), env = process.env) {
  const child = spawn(process.execPath, [foreman, 'screen'], { detached: true, stdio: 'ignore', windowsHide: true, env: { ...env, [BEFORE]: String(before ?? '') } });
  child.on('error', () => {});
  child.unref();
  return child;
}

/** A loaded machine can need more than 8 seconds to start a Node program. */
const START_WAIT_MS = 30000;
/** A screen that starts answers a moment before it saves its file. One that never does is of another person. */
const OTHER_MS = 5000;

/** `foreman open`: make sure that the server runs, then show the page. */
/**
 * @param {{show?:boolean,app?:boolean,before?:number|null}} [o] `app` asks for an app window (the desktop entry does). Plain
 * `foreman open` uses the default browser. `before` is the last stop that the asker knew: after a newer one, this starts nothing.
 */
export async function openScreen({ show = true, app = false, before = stoppedAt() } = {}) {
  let up = await ownScreen();
  if (!up) {
    // An install, an update or `foreman uninstall` stopped the screen after the person or the app asked. The files can change now, so this starts
    // nothing. An update starts its own screen, and that one gets time too.
    const stopped = () => { const t = stoppedAt(); return t !== null && t !== before; };
    // The service, the app or a command can start the screen at the same moment, and a busy screen answers late. So an
    // answer with no file, or a file with no answer, gets time. Our own start can also lose the port to that screen.
    let started = false;
    /** The time since when no start of ours can help. Null while one can. @type {number|null} */ let alone = performance.now();
    /** @type {boolean|null} */ let answers = null;
    let until = alone + START_WAIT_MS;
    while (!up && performance.now() < until) {
      let last = false;
      if (alone !== null) {
        answers = await screenAnswers();
        if (!started && !stopped() && (answers === false || (answers === null && !savedScreen()))) {
          started = true; alone = null; until = performance.now() + START_WAIT_MS;
          const child = spawnScreen(before);
          const end = () => { alone ??= performance.now(); };
          child.on('exit', end); child.on('error', end);
        } else last = (answers === false && !stopped()) || (!savedScreen() && performance.now() - alone > OTHER_MS); // waiting longer cannot help
      }
      await new Promise((r) => setTimeout(r, 200));
      up = await ownScreen();
      if (last) break;
    }
    if (!up && stopped()) throw new Error('The Foreman screen was stopped, and an update can be at work. Try again in a minute.');
    if (!up && answers) throw new Error('Another program answers on the address of the screen. Set FOREMAN_SCREEN_PORT to another port.');
  }
  if (!up) throw new Error(`The screen did not start. Run: foreman screen`);
  if (show && process.env.FOREMAN_NO_BROWSER !== '1') {
    const code = await launchCode(up, BUSY_MS);
    if (!code) throw new Error('The screen did not give a code. Run: foreman screen --stop, then foreman open. If that does not help, set FOREMAN_SCREEN_PORT to another port.');
    const b = browser(context(), `${url()}?c=${code}`, app);
    if (b) { const ch = spawn(b.cmd, b.args, { detached: true, stdio: 'ignore', windowsHide: true }); ch.on('error', () => {}); ch.unref(); }
  }
  return { url: url(), pid: up.pid };
}

/** A one-time code of the screen, for the app. It starts the screen when none runs, and it waits for a busy one. @param {number|null} [before] as in `openScreen` @returns {Promise<string|null>} */
export async function openCode(before) {
  await openScreen({ show: false, before });
  const f = savedScreen();
  return (f && await launchCode(f, BUSY_MS)) || null;
}

/**
 * The PATH for a screen that a desktop entry or a sign-in started. macOS and some Linux desktops give a short one, and
 * then the page says that Claude Code is not there. The usual folders go last, so they never win.
 * @param {string|undefined} now @param {string} [home] @param {string} [node]
 */
export function widePath(now, home = os.homedir(), node = process.execPath) {
  const dirs = (now || '').split(path.delimiter).filter(Boolean);
  for (const d of [path.join(home, '.local', 'bin'), path.dirname(node), '/opt/homebrew/bin', '/usr/local/bin']) if (!dirs.includes(d)) dirs.push(d);
  return dirs.join(path.delimiter);
}

/** `foreman screen`: the server. It stays until it is stopped. Exits 0 when a Foreman screen already runs. */
export async function runScreen({ log = () => {} } = {}) {
  if (process.platform !== 'win32') process.env.PATH = widePath(process.env.PATH);
  const text = process.env[BEFORE];
  delete process.env[BEFORE]; // no program that this screen starts may get it
  try {
    const s = await startScreen({ before: text === undefined ? undefined : text === '' ? null : Number(text) });
    log(`The Foreman screen is at ${url(s.port)}`);
    await new Promise((resolve) => { process.once('SIGINT', resolve); process.once('SIGTERM', resolve); });
    await s.close();
  } catch (e) {
    if (e && /** @type {any} */ (e).code === 'EADDRINUSE') {
      if (await ownScreen()) { log('The Foreman screen already runs.'); return 0; }
      throw new Error(`Port ${PORT} is in use by another program. Set FOREMAN_SCREEN_PORT to another port.`);
    }
    if (e && /** @type {any} */ (e).code === 'STOPPED') { log(/** @type {any} */ (e).message); return 0; }
    throw e;
  }
  return 0;
}

/** The screen answers nothing while it asks Claude Code for the account, and that call can take 15 seconds (`runShort`). */
const BUSY_MS = 20000;

/** What a person reads when a new Foreman is there and the old screen did not stop. */
export const staysText = (command = 'foreman') => `The Foreman screen gives no answer, so Foreman could not stop it, and it can still be the old version. Wait a moment, then run: ${command} screen --stop\nAfter that, run: ${command} open`;

/**
 * `foreman screen --stop`. Stops only the screen of this person.
 * @returns {Promise<boolean|null>} true: it is stopped. false: no screen of this person runs. null: it gives no answer in time, or it did not stop.
 */
export async function stopScreen(ms = BUSY_MS) {
  // screen.json can stay after a crash, and then its pid can be another program. Only our own screen knows the secret.
  let f = savedScreen();
  if (!f) { restScreen(); f = savedScreen(); } // the mark first: a screen that starts now sees it, or we see its file
  if (!f) return false;
  const until = performance.now() + ms; // one limit for all the steps
  const left = () => Math.max(500, until - performance.now());
  const answers = await screenAnswers(f.port, left());
  const code = answers && await launchCode(f, left());
  if (answers === null || code === undefined) return null;
  restScreen();
  const now = savedScreen();
  if (now && now.secret !== f.secret) return stopScreen(left()); // a new screen took the place of that one before our mark
  if (!code) return false;
  try { process.kill(f.pid, 'SIGTERM'); } catch (e) { return /** @type {any} */ (e)?.code === 'ESRCH' ? false : null; }
  // The port must be free before a new screen starts. A busy screen reads the signal after its call.
  do {
    if (await screenAnswers(f.port) === false) return true;
    await new Promise((r) => setTimeout(r, 100));
  } while (performance.now() < until);
  return null;
}

/**
 * Put a new program in the place of the old one, and its screen too. A person can press Open while `change` copies the files, and
 * that starts the old program. So the screen stops one more time before the new one starts.
 * @param {()=>void} change @param {{stop?:()=>Promise<boolean|null>,start?:()=>void}} [o]
 * @returns {Promise<boolean|null>} true: a new screen starts. false: none ran. null: the old one did not stop.
 */
export async function renewAround(change, { stop = stopScreen, start = () => { spawnScreen(); } } = {}) {
  const was = await stop();
  /** @type {boolean|null} */ let up = null;
  try { change(); } finally { // the screen comes back also when the change fails
    const again = await stop();
    up = again === null ? null : was !== false || again;
    if (up) start();
  }
  return up;
}
