// FORGE-8a (task 6828): `foreman service` writes one unit for each system. No test calls a service manager:
// each one gives its own runner, and the program refuses a test that gives none.
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { execFileSync, spawnSync } from 'node:child_process';
import { FOREMAN, sleep, until, WIN } from './helpers.mjs';
import { saveConnection, saveRunner } from '../src/connection.mjs';
import { installService, LABEL, noteService, serviceCommand, serviceHome, serviceStatus, uninstallService, UNIT } from '../src/service.mjs';
import { allowFolder, saveCopy, serviceFile } from '../src/store.mjs';
import { connectCommand } from '../src/connect.mjs';
import { alive, procStart } from '../src/tree.mjs';

process.env.FOREMAN_TEST = '1';
const FIRST = `mbt_${'A'.repeat(43)}`;
const RUNNER = `mbt_${'B'.repeat(43)}`;
const STRAY = `mbt_${'C'.repeat(43)}`;
const SYSTEMS = ['linux', 'darwin', 'win32'];
const SERVICE = new URL('../src/service.mjs', import.meta.url).href;
const skip = WIN; // the paths of this file are POSIX paths

/** A pretend service manager for one system. It keeps what is registered and what runs. */
function manager(platform, m) {
  return (cmd, args, o) => {
    m.calls.push({ cmd, args, env: o.env });
    const say = (status, stdout = '') => ({ status, stdout });
    if (/powershell/.test(cmd)) return say(0, m.admin ? 'True' : 'False');
    const has = (w) => args.includes(w);
    if (m.fail && has(m.fail)) return say(1);
    if (platform === 'linux') {
      assert.equal(cmd, 'systemctl'); assert.equal(args[0], '--user');
      if (has('enable')) m.known = true;
      if (has('restart')) { m.runs = true; m.starts += 1; }
      if (has('disable')) { if (m.fileGone) return say(1); m.known = false; m.runs = false; }
      if (has('stop')) { m.known = false; m.runs = false; }
      if (has('is-enabled')) return say(m.known ? 0 : 1);
      if (has('is-active')) return m.runs ? say(0, 'active\n') : say(3, m.waits ? 'activating\n' : 'inactive\n');
    } else if (platform === 'darwin') {
      assert.equal(cmd, '/bin/launchctl');
      if (has('bootstrap')) { if (m.known) return say(5); m.known = true; m.runs = true; m.starts += 1; }
      if (has('bootout')) { m.known = false; m.runs = false; }
      if (has('print')) return m.known ? say(0, `${LABEL} = {\n\tstate = ${m.runs ? 'running' : 'spawn scheduled'}\n}`) : say(113);
    } else {
      assert.equal(cmd, 'C:\\Windows\\System32\\schtasks.exe');
      if (has('/Create')) { m.known = true; m.xml = fs.readFileSync(args[args.indexOf('/XML') + 1]).toString('utf16le'); }
      if (has('/Delete')) { if (!m.known) return say(1); m.known = false; }
      if (has('/Query')) return say(m.known ? 0 : 1);
      if (has('/Run')) { m.starts += 1; if (!m.slow) m.watcher(/&quot;([^&]*\.vbs)&quot;/.exec(m.xml)[1]); }
    }
    return say(0);
  };
}

/** One sandbox: a home, a Foreman home, two made-up tokens, and a pretend system. */
async function world(platform, body, { first = true, runner = true } = {}) {
  const root = fs.realpathSync.native(fs.mkdtempSync(path.join(os.tmpdir(), 'foreman-service-')));
  const home = path.join(root, 'ho me');
  const state = path.join(home, '.metorite', 'foreman');
  const bin = path.join(root, 'b$in 100%');
  for (const d of [state, bin]) fs.mkdirSync(d, { recursive: true });
  for (const n of ['claude', 'git']) fs.writeFileSync(path.join(bin, n), '#!/bin/sh\n', { mode: 0o755 });
  const node = path.join(root, 'n$ ode', 'node');
  fs.mkdirSync(path.dirname(node));
  fs.writeFileSync(node, '#!/bin/sh\n', { mode: 0o755 });
  const before = process.env.FOREMAN_HOME;
  process.env.FOREMAN_HOME = state;
  /** @type {number[]} */ const kids = [];
  const m = { calls: [], known: false, runs: false, starts: 0, waits: false, admin: false, fail: '', xml: '', slow: false, fileGone: false,
    /** A real process that does what `foreman watch` does first. A shell starts it, so its parent never has to reap it. */
    watcher: (launcher, code = `(await import(${JSON.stringify(SERVICE)})).noteService();`) => { const pid = Number(execFileSync('sh', ['-c', '"$0" --input-type=module -e "$1" >/dev/null 2>&1 & echo $!', process.execPath, `${code} setInterval(() => {}, 1000);`], { env: { ...process.env, FOREMAN_SERVICE: launcher || '' }, encoding: 'utf8' })); kids.push(pid); return pid; } };
  const win = platform === 'win32';
  const env = win
    ? { Path: ['C:\\Program Files\\nodejs', 'relative', 'C:\\gone', 'C:\\Tools'].join(';'), SystemRoot: 'C:\\Windows', USERNAME: 'Zoë', USERDOMAIN: 'PC', GH_TOKEN: STRAY }
    : { PATH: [bin, 'relative', path.join(root, 'gone'), bin].join(':'), DISPLAY: ':0', GH_TOKEN: STRAY };
  const o = {
    platform, home, env, uid: 501, node: win ? 'C:\\Program Files\\nodejs\\node.exe' : node, foreman: win ? 'C:\\Tools\\foreman.mjs' : '/opt/fo$re/foreman.mjs',
    run: manager(platform, m), ...(win ? { isDir: (d) => d !== 'C:\\gone', find: (n, PATH) => (PATH === 'C:\\Program Files\\nodejs;C:\\Tools' ? n : null) } : {}),
  };
  try {
    if (first) saveConnection({ token: FIRST, email: 'a@example.com', machine: 'box' });
    if (runner) saveRunner(RUNNER);
    return await body({ root, home, state, bin, node, m, o, kids });
  } finally {
    for (const k of kids) { try { process.kill(k, 'SIGKILL'); } catch { /* it ended */ } }
    if (before === undefined) delete process.env.FOREMAN_HOME; else process.env.FOREMAN_HOME = before;
    fs.rmSync(root, { recursive: true, force: true });
  }
}
/** Each file below a folder, with its text. */
function tree(dir) {
  return Object.fromEntries(fs.readdirSync(dir, { recursive: true, withFileTypes: true }).filter((e) => e.isFile()).map((e) => { const f = path.join(e.parentPath ?? e.path, e.name); return [path.relative(dir, f), fs.readFileSync(f, 'base64')]; }).sort());
}
const unitText = (platform, files) => files.map((f) => fs.readFileSync(f, platform === 'win32' ? 'utf16le' : 'utf8')).join('\n');
const act = (m) => m.calls.filter((c) => !/powershell/.test(c.cmd)).map((c) => c.args.filter((a) => a !== '--user' && !a.includes('/ho me/')).join(' '));
const each = (name, body, opt) => { for (const p of SYSTEMS) test(`${p}: ${name}`, { skip, timeout: 60000 }, () => world(p, (w) => body(p, w), opt)); };

test('S1 S4 S6 S7 linux: a user unit runs node and foreman watch, ends the watcher alone, and starts again', { skip }, () => world('linux', ({ home, state, bin, node, m, o }) => {
  const r = installService(o);
  const file = path.join(home, '.config', 'systemd', 'user', UNIT);
  assert.deepEqual(r, { platform: 'linux', changed: true, running: true, files: [file], leftOut: [] });
  const t = fs.readFileSync(file, 'utf8');
  assert.ok(t.includes(`\nExecStart="${node}" "/opt/fo$$re/foreman.mjs" watch\n`), t);
  assert.ok(t.includes(`Environment="PATH=${bin.replace('%', '%%')}"\n`), 'one folder: the good one, one time');
  assert.doesNotMatch(t, new RegExp(`${state}`), 'FOREMAN_HOME of this process is not the one of the unit');
  for (const l of ['Type=exec', 'KillMode=process', 'OOMPolicy=continue', 'Restart=always', 'RestartSec=30', 'StartLimitIntervalSec=0', 'WantedBy=default.target']) assert.ok(t.split('\n').includes(l), l);
  assert.deepEqual(act(m).filter((a) => !a.startsWith('is-')), ['daemon-reload', `enable ${UNIT}`, `restart ${UNIT}`]);
}));

test('S1 S4 S6 S7 macOS: a LaunchAgent does the same', { skip }, () => world('darwin', ({ home, bin, node, m, o }) => {
  const [file] = installService(o).files;
  assert.equal(file, path.join(home, 'Library', 'LaunchAgents', `${LABEL}.plist`));
  const t = fs.readFileSync(file, 'utf8');
  assert.ok(t.includes(`<array><string>${node}</string><string>/opt/fo$re/foreman.mjs</string><string>watch</string></array>`));
  assert.ok(t.includes(`<key>PATH</key><string>${bin}</string>`));
  for (const k of ['RunAtLoad', 'KeepAlive', 'AbandonProcessGroup']) assert.ok(t.includes(`<key>${k}</key><true/>`), k);
  assert.match(t, /<key>ThrottleInterval<\/key><integer>30<\/integer>/);
  assert.deepEqual(act(m).filter((a) => !a.startsWith('print')), [`enable gui/501/${LABEL}`, 'bootstrap gui/501']);
}));

test('S1 S4 S5 S6 S7 Windows: a task at logon starts a hidden launcher and ends at once', { skip }, () => world('win32', ({ home, m, o }) => {
  const r = installService(o);
  assert.equal(r.running, true);
  const [vbs, xmlFile] = r.files;
  assert.equal(path.dirname(vbs), path.join(home, 'AppData', 'Local', 'MetoriteForeman', 'service'));
  assert.equal(fs.readFileSync(xmlFile).subarray(0, 2).toString('hex'), 'fffe', 'UTF-16, so a name such as Zoë stays right');
  for (const l of ['<LogonTrigger><Enabled>true</Enabled><UserId>PC\\Zoë</UserId></LogonTrigger>', '<LogonType>InteractiveToken</LogonType>', '<RunLevel>LeastPrivilege</RunLevel>', '<ExecutionTimeLimit>PT0S</ExecutionTimeLimit>', '<DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>', '<StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>', '<Command>C:\\Windows\\System32\\wscript.exe</Command>', `<Arguments>//B //Nologo &quot;${vbs}&quot;</Arguments>`]) assert.ok(m.xml.includes(l), l);
  const t = fs.readFileSync(vbs, 'utf16le').split('\r\n');
  assert.ok(t.includes('sh.Run """C:\\Windows\\System32\\wscript.exe"" //B //Nologo """ & own & """ loop", 0, False'), 'the task does not wait, so no End reaches a job');
  assert.ok(t.includes('sh.Run """C:\\Program Files\\nodejs\\node.exe"" ""C:\\Tools\\foreman.mjs"" watch", 0, True'), 'window style 0: hidden');
  assert.deepEqual(t.filter((l) => l.startsWith('p = p')), ['p = p & "C:\\Program Files\\nodejs;"', 'p = p & "C:\\Tools;"']);
  assert.ok(t.includes('WScript.Sleep 30000'));
  assert.ok(t.includes('env("FOREMAN_SERVICE") = own'), 'the watcher knows its launcher');
  assert.ok(!m.calls.some((c) => c.args.includes('/End')));
}));

each('S2 no unit, argument, environment, output or state of the install holds a token', (p, { home, m, o }) => {
  const saved = new Set(['connection.json', 'connection-runner.json']);
  let said = '';
  serviceCommand(['install'], (d, t) => { said += JSON.stringify(d) + t; }, o);
  serviceCommand(['status'], (d, t) => { said += JSON.stringify(d) + t; }, o);
  const text = Object.entries(tree(home)).filter(([f]) => !saved.has(path.basename(f))).map(([, b]) => { const b2 = Buffer.from(b, 'base64'); return b2.toString('utf8') + b2.toString('utf16le'); }).join('') + said + JSON.stringify(m.calls);
  assert.doesNotMatch(text, /mbt_/i);
  assert.ok(m.calls.length > 3);
});

each('S2 a token in a folder name goes into no unit', (p, { home, m, o }) => {
  const was = tree(home);
  assert.throws(() => installService({ ...o, env: { ...o.env, CLAUDE_CONFIG_DIR: `/x/${STRAY}` } }), (e) => !e.message.includes('mbt_') && /set up nothing/.test(e.message));
  assert.deepEqual(tree(home), was);
  assert.deepEqual(act(m), []);
});

/** A refusal: one sentence or two, no file, and no command of the service manager. */
function refused(w, o, words) {
  const was = tree(w.home);
  assert.throws(() => installService(o), (e) => { assert.match(e.message, words); assert.ok(!e.message.includes('\n')); return true; });
  assert.deepEqual(tree(w.home), was);
  assert.deepEqual(act(w.m), []);
}
each('S3 no install inside an agent CLI', (p, w) => { for (const k of ['CLAUDECODE', 'CODEX_SANDBOX', 'CODEX_THREAD_ID', 'GEMINI_CLI']) refused(w, { ...w.o, env: { ...w.o.env, [k]: '1' } }, /A person must set up the service/); });
each('S3 no install for root or an administrator', (p, w) => { w.m.admin = true; refused(w, { ...w.o, uid: 0 }, p === 'win32' ? /administrator \(elevated\)/ : /administrator \(root\)/); });
each('S3 no install with no connection', (p, w) => refused(w, w.o, /not connected to Metorite/), { first: false, runner: false });
each('S3 no install with no runner token', (p, w) => refused(w, w.o, /has no runner token/), { runner: false });
each('S6 no install when claude or git is not on the PATH', (p, w) => {
  for (const n of ['claude', 'git']) refused(w, { ...w.o, find: (x) => (x === n ? null : x) }, new RegExp(`did not find "${n}"`));
});

test('S3 the command itself refuses inside an agent CLI, with one line and exit code 1', () => {
  const home = fs.mkdtempSync(path.join(os.tmpdir(), 'foreman-service-'));
  try {
    const r = spawnSync(process.execPath, [FOREMAN, 'service', 'install'], { env: { ...process.env, FOREMAN_HOME: home, FOREMAN_TEST: '1', CLAUDECODE: '1' }, encoding: 'utf8', timeout: 30000 });
    assert.equal(r.status, 1);
    assert.equal(r.stderr.trim(), 'A person must set up the service. Run this command yourself, in your own terminal.');
    assert.deepEqual(fs.readdirSync(home), []);
    // The seam of this file: a test with no runner reaches no service manager.
    const s = spawnSync(process.execPath, [FOREMAN, 'service', 'status'], { env: { ...process.env, FOREMAN_HOME: home, FOREMAN_TEST: '1' }, encoding: 'utf8', timeout: 30000 });
    assert.match(s.stderr, /A test must give its own command runner/);
  } finally { fs.rmSync(home, { recursive: true, force: true }); }
});

each('S7 a second install changes nothing and starts no second watcher', (p, { home, m, o }) => {
  installService(o);
  const was = tree(home);
  const n = m.calls.length;
  let said = '';
  serviceCommand(['install'], (d, t) => { said = t; assert.equal(d.changed, false); }, o);
  assert.match(said, /Nothing changed/);
  assert.deepEqual(tree(home), was);
  assert.equal(m.starts, 1);
  assert.ok(m.calls.slice(n).every((c) => c.args.some((a) => /^(is-active|is-enabled|print|\/Query|-NoLogo)$/.test(a))), 'questions only');
});

test('S7 linux: an install in the wait after a crash starts no second watcher', { skip }, () => world('linux', ({ m, o }) => {
  installService(o);
  m.runs = false; m.waits = true;
  assert.equal(installService(o).changed, false);
  assert.equal(m.starts, 1);
}));

const launcherOf = (w) => w.m.xml && /&quot;([^&]*\.vbs)&quot;/.exec(w.m.xml)[1];
const pidFile = (l) => l.replace(/\.vbs$/, '.pid');
const gone = (pid) => until(() => !alive(pid), 15000);

test('S7 Windows: a new start has a new launcher name, so the old launcher ends', { skip }, () => world('win32', async (w) => {
  const a = installService(w.o).files[0];
  process.kill(w.kids[0], 'SIGKILL'); // a crash: the watcher is gone, and its launcher waits
  await gone(w.kids[0]);
  const b = installService(w.o).files[0];
  assert.notEqual(a, b);
  assert.deepEqual(fs.readdirSync(path.dirname(b)).filter((n) => n.endsWith('.vbs')), [path.basename(b)]);
  assert.equal(launcherOf(w), b);
  assert.equal(w.kids.length, 2);
}));

test('S8 Windows: with no start time from PowerShell, the watcher still ends with its launcher', { skip, timeout: 60000 }, () => world('win32', async (w) => {
  w.m.slow = true;
  w.o.wait = () => {};
  installService(w.o);
  const l = launcherOf(w);
  const pid = w.m.watcher(l, `(await import(${JSON.stringify(SERVICE)})).noteService({ start: () => null });`);
  await until(() => fs.existsSync(pidFile(l)));
  assert.equal(fs.readFileSync(pidFile(l), 'utf8'), `${pid}\n`, 'no start time');
  assert.equal(serviceStatus(w.o).running, true);
  delete w.o.wait;
  uninstallService(w.o);
  await gone(pid);
  assert.equal(w.m.known, false);
  assert.deepEqual(serviceStatus(w.o).files, []);
}));

test('S8 Windows: the watcher asks for its start time until it knows it', { skip }, () => world('win32', async ({ root }) => {
  const l = path.join(root, 'service-0a1b2c3d.vbs');
  fs.writeFileSync(l, '');
  let asked = 0;
  process.env.FOREMAN_SERVICE = l;
  let ended = 0;
  noteService({ askMs: 0, exit: () => { ended += 1; }, start: () => { asked += 1; return asked < 2 ? null : 'linux:7'; } });
  assert.equal(fs.readFileSync(pidFile(l), 'utf8'), `${process.pid}\n`);
  const end = Date.now() + 15000;
  while (!fs.readFileSync(pidFile(l), 'utf8').endsWith('linux:7') && Date.now() < end) await sleep(100);
  assert.equal(asked, 2);
  fs.unlinkSync(l);
  while (!ended && Date.now() < end) await sleep(100);
  assert.ok(ended);
  assert.ok(!fs.existsSync(pidFile(l)));
}));

test('S8 Windows: an uninstall while the watcher starts leaves no watcher', { skip, timeout: 60000 }, () => world('win32', async (w) => {
  w.m.slow = true;
  w.o.wait = () => {};
  installService(w.o);
  const l = launcherOf(w);
  const pid = w.m.watcher(l, `await new Promise((r) => setTimeout(r, 1500)); (await import(${JSON.stringify(SERVICE)})).noteService();`);
  assert.ok(!fs.existsSync(pidFile(l)));
  assert.equal(uninstallService(w.o).there, true);
  assert.ok(alive(pid), 'the uninstall came first');
  await gone(pid);
  assert.ok(!fs.existsSync(pidFile(l)));
}));

test('S7 Windows: a second install while the watcher starts keeps that watcher', { skip, timeout: 60000 }, () => world('win32', (w) => {
  w.m.slow = true;
  w.o.wait = () => {};
  const l = installService(w.o).files[0];
  const pid = w.m.watcher(l, `await new Promise((r) => setTimeout(r, 1000)); (await import(${JSON.stringify(SERVICE)})).noteService();`);
  delete w.o.wait;
  const r = installService(w.o);
  assert.deepEqual([r.changed, r.running, r.files[0], w.m.starts], [false, true, l, 1]);
  assert.equal(fs.readFileSync(pidFile(l), 'utf8').split('\n')[0], String(pid));
}));

test('S7 Windows: a changed install ends the old watcher, and no old one writes over the new process id', { skip, timeout: 60000 }, () => world('win32', async (w) => {
  installService(w.o);
  const r = installService({ ...w.o, foreman: 'C:\\Tools\\new.mjs' });
  await gone(w.kids[0]);
  assert.ok(alive(w.kids[1]));
  assert.equal(fs.readFileSync(pidFile(r.files[0]), 'utf8').split('\n')[0], String(w.kids[1]));
}));

each('S7 no install while a foreman watch in a terminal holds the loop', async (p, w) => {
  const lock = path.join(w.state, 'forge', 'loop.lock');
  fs.mkdirSync(path.dirname(lock), { recursive: true });
  const pid = w.m.watcher('', '');
  fs.writeFileSync(lock, JSON.stringify({ pid, start: procStart(pid), instance: 'x' }));
  const was = tree(w.home);
  assert.throws(() => installService(w.o), /^Error: Close the other "foreman watch"/);
  assert.deepEqual(tree(w.home), was);
  assert.equal(w.m.starts, 0);
  assert.equal(serviceStatus(w.o).other, true);
  process.kill(pid, 'SIGKILL');
  await gone(pid);
  assert.equal(installService(w.o).running, true, 'a lock of a dead watcher stops nothing');
});

each('S6 a folder where an agent can put a program stays out of the PATH, and its name shows', (p, w) => {
  const win = p === 'win32';
  const at = (n) => { const d = path.join(w.root, n, 'bin'); fs.mkdirSync(d, { recursive: true }); return d; };
  const [project, copy, open] = [at('project'), at('copy'), at('open')];
  const own = path.join(w.state, 'bin');
  fs.mkdirSync(own);
  const link = path.join(w.root, 'link');
  fs.symlinkSync(project, link);
  fs.chmodSync(open, 0o777);
  const under = path.join(open, 'deep');
  fs.mkdirSync(under);
  allowFolder(path.dirname(project));
  saveCopy(path.dirname(copy), { repo: path.dirname(project), task: 'x', branch: 'agent/aaaaaaaa', ready: true });
  const bad = [project, copy, own, link, ...(win ? [] : [open, under])];
  const good = win ? ['C:\\Tools'] : [w.bin];
  const env = { ...w.o.env, [win ? 'Path' : 'PATH']: [...bad, ...good].join(win ? ';' : ':') };
  // path.win32 calls a POSIX path absolute too, so the same folders serve here.
  let said = '';
  let left = [];
  serviceCommand(['install'], (d, t) => { said = t; left = d.leftOut; }, { ...w.o, env, find: (n, PATH) => (PATH === good[0] ? n : null) });
  assert.deepEqual(left, bad);
  for (const d of bad) assert.ok(said.includes(d), d);
  // The refusal names them too: `claude` can be in one of them.
  assert.throws(() => installService({ ...w.o, env, find: () => null }), (e) => bad.every((d) => e.message.includes(d)));
});

/** Install with these folders before the good one. It answers the folders of the unit and the ones that stay out. */
function pathWith(p, w, dirs) {
  const win = p === 'win32';
  const good = win ? 'C:\\Tools' : w.bin;
  let unit = '';
  const env = { ...w.o.env, [win ? 'Path' : 'PATH']: [...dirs, good].join(win ? ';' : ':') };
  const { files, leftOut } = installService({ ...w.o, env, find: (n, PATH) => { unit = PATH; return 'x'; } });
  // The unit holds what the search for `claude` saw, and nothing else.
  const line = { linux: `Environment="PATH=${unit.replace(/%/g, '%%')}"\n`, darwin: `<key>PATH</key><string>${unit}</string>`, win32: `p = ""\r\n${unit.split(';').map((d) => `p = p & "${d};"\r\n`).join('')}env(` }[p];
  assert.ok(unitText(p, files).includes(line), line);
  return { kept: unit.split(win ? ';' : ':').slice(0, -1), left: leftOut };
}
const folder = (...p) => { const d = path.join(...p); fs.mkdirSync(d, { recursive: true }); return d; };
const linkTo = (to, ...p) => { const l = path.join(...p); fs.symlinkSync(to, l); return l; };

each('FORGE-8d-2 a link in a folder of an agent stays out, also when it leads to a safe folder', (p, w) => {
  const safe = folder(w.root, 'safe', 'bin');
  const [project, copy] = [folder(w.root, 'project'), folder(w.root, 'copy')];
  allowFolder(project);
  saveCopy(copy, { repo: project, task: 'x', branch: 'agent/aaaaaaaa', ready: true });
  const parent = linkTo(path.dirname(safe), project, 'parent');
  const bad = [
    linkTo(safe, project, 'bin'), linkTo(safe, copy, 'bin'), linkTo(safe, w.state, 'tools'),
    path.join(parent, 'bin'), // a parent folder is the link
    linkTo(path.join(parent, 'bin'), w.root, 'chain'), // a safe link that leads to a link of an agent
    linkTo('project/parent/bin', w.root, 'near'), // the same, with a relative target
    `${folder(project, 'sub')}/../../safe/bin`, // an agent can make `sub` a link
    linkTo(project, w.root, 'before') + '/bin',
  ];
  assert.deepEqual(pathWith(p, w, bad), { kept: [], left: bad });
});

/**
 * Whether no other user can write a real folder of this host, or what `claude`,
 * `git` and `node` in it lead to. A hosted CI image opens /usr/local to all, and
 * the service then rightly leaves such a folder out.
 */
const closedToOthers = (/** @type {string} */ d) => {
  if (!fs.existsSync(d)) return false;
  const all = [d, ...['claude', 'git', 'node'].map((n) => path.join(d, n)).filter((f) => fs.existsSync(f))];
  return all.every((f) => {
    for (const at of [path.resolve(f), fs.realpathSync(f)]) {
      for (let x = at; ; x = path.dirname(x)) {
        const s = fs.statSync(x);
        if (s.mode & 0o002 && !(s.mode & 0o1000)) return false;
        if (s.uid !== 0 && s.uid !== process.getuid?.()) return false;
        if (x === path.dirname(x)) break;
      }
    }
    return true;
  });
};

each('FORGE-8d-2 links in safe folders stay in', (p, w) => {
  allowFolder(folder(w.root, 'project'));
  const usr = folder(w.root, 'usr', 'bin');
  const keg = folder(w.root, 'brew', 'Cellar', 'node', '22.1.0', 'bin');
  const good = [
    linkTo('usr/bin', w.root, 'bin'), // a merged /usr
    linkTo('../Cellar/node/22.1.0', folder(w.root, 'brew', 'opt'), 'node') + '/bin', // Homebrew
    linkTo(keg, w.root, 'far'), usr, ...['/usr/local/bin', '/bin', '/usr/bin'].filter(closedToOthers),
    linkTo(usr, w.root, 'project-2'), // the name only starts as the one of the allowed folder
  ].filter((d) => fs.existsSync(d));
  assert.deepEqual(pathWith(p, w, good), { kept: good, left: [] });
});

each('FORGE-8d-2 a link that another person can replace stays out on Linux and macOS', (p, w) => {
  const safe = folder(w.root, 'safe', 'bin');
  const [open, tmp] = [folder(w.root, 'open'), folder(w.root, 'tmp')];
  const inOpen = [linkTo(safe, open, 'bin'), path.join(linkTo(path.dirname(safe), open, 'parent'), 'bin'), linkTo('open/bin', w.root, 'chain')];
  const mine = linkTo(safe, tmp, 'mine'); // as in /tmp: only the owner of a link can move it
  const theirs = linkTo(safe, tmp, 'theirs');
  fs.chmodSync(open, 0o777);
  fs.chmodSync(tmp, 0o1777);
  // Only root can give a link away, so the owner of this one is pretended.
  const lstat = fs.lstatSync;
  fs.lstatSync = /** @type {any} */ ((f, o) => { const s = lstat(f, o); if (f === theirs) s.uid = 54321; return s; });
  try {
    const bad = [...inOpen, theirs, tmp];
    const r = pathWith(p, w, [...bad, mine]);
    assert.deepEqual(r, p === 'win32' ? { kept: [...bad, mine], left: [] } : { kept: [mine], left: bad });
  } finally { fs.lstatSync = lstat; }
});

for (const p of ['linux', 'darwin']) {
  test(`FORGE-8d-2 ${p}: the unit never runs a Node that an agent can replace`, { skip }, () => world(p, (w) => {
    const project = folder(w.root, 'project');
    allowFolder(project);
    // The name on the PATH is a link through the folder of an agent, and it leads to the good Node.
    const tools = folder(w.root, 'tools');
    linkTo(linkTo(w.node, project, 'node'), tools, 'node');
    assert.deepEqual(pathWith(p, w, [tools]), { kept: [], left: [tools] });
    const t = unitText(p, serviceStatus(w.o).files);
    assert.ok(t.includes(p === 'linux' ? `ExecStart="${w.node}" ` : `<array><string>${w.node}</string>`), t);
  }));

  test(`FORGE-8d-2 ${p}: no install when the only Node is one that an agent can replace`, { skip }, () => world(p, (w) => {
    const project = folder(w.root, 'project');
    allowFolder(project);
    linkTo(w.node, project, 'node');
    const inside = path.join(project, 'node22');
    fs.writeFileSync(inside, '', { mode: 0o755 });
    for (const node of [inside, path.join(project, 'node')]) {
      const tools = folder(w.root, `tools-${path.basename(node)}`);
      linkTo(node, tools, 'node');
      refused(w, { ...w.o, node, env: { ...w.o.env, PATH: `${tools}:${w.bin}` } }, /can change the Node at ".*project.*so Foreman set up nothing/);
    }
  }));
}

for (const name of ['claude', 'git', 'node']) {
  each(`FORGE-8d-2 a safe folder whose ${name} is a link that an agent can replace stays out`, (p, w) => {
    const file = p === 'win32' ? `${name}.${name === 'claude' ? 'CMD' : 'EXE'}` : name;
    const project = folder(w.root, 'project');
    allowFolder(project);
    const dir = (n, to) => { const d = folder(w.root, n); linkTo(to, d, file); return d; };
    fs.writeFileSync(path.join(project, 'x'), '', { mode: 0o755 });
    const bad = [
      dir('direct', path.join(project, 'x')),
      dir('through', linkTo(w.node, project, 'safe-today')),
      dir('later', path.join(project, 'not-there-yet')), // an agent can make it after the install
    ];
    assert.deepEqual(pathWith(p, w, bad), { kept: [], left: bad });
  });
}

each('FORGE-8d-2 the folders of Homebrew, volta, fnm, nvm, snap and npm stay in', (p, w) => {
  allowFolder(folder(w.root, 'project'));
  const names = ['claude', 'git', 'node'].map((n) => (p === 'win32' ? `${n}.EXE` : n));
  const real = (...d) => { const f = path.join(folder(w.root, ...d), 'program'); fs.writeFileSync(f, '', { mode: 0o755 }); return f; };
  const links = (to, ...d) => { const at = folder(w.root, ...d); for (const n of names) linkTo(to, at, n); return at; };
  real('brew', 'Cellar', 'node', '22.1.0', 'bin');
  real('volta');
  real('lib', 'node_modules', 'claude');
  const good = [
    links('../Cellar/node/22.1.0/bin/program', 'brew', 'bin'),
    links('../program', 'volta', 'bin'),
    links(real('usr', 'bin'), 'snap', 'bin'),
    links('../lib/node_modules/claude/program', 'npm'),
    links('../../program', 'fnm', 'node-versions', 'v22', 'installation'),
    path.dirname(real('nvm', 'versions', 'node', 'v22.1.0', 'bin')),
    links(path.join(w.root, 'gone'), 'old'), // a link to nothing, where only this person can make a file
  ];
  real('fnm', 'node-versions');
  assert.deepEqual(pathWith(p, w, good), { kept: good, left: [] });
});

test('S6 linux: a program path with a $ is written as it is, and systemd reads it', { skip: skip || !fs.existsSync('/usr/bin/systemd-analyze') }, () => world('linux', ({ root, o }) => {
  const dir = path.join(root, 'n$ode');
  fs.mkdirSync(dir);
  const node = path.join(dir, 'node');
  fs.writeFileSync(node, '#!/bin/sh\n', { mode: 0o755 });
  const [file] = installService({ ...o, node }).files;
  assert.ok(fs.readFileSync(file, 'utf8').includes(`ExecStart="${node}" "`));
  // It only reads the file. It starts nothing, and it talks to no manager.
  const r = spawnSync('/usr/bin/systemd-analyze', ['verify', '--user', '--man=no', file], { env: { HOME: root, XDG_RUNTIME_DIR: root, PATH: '/usr/bin:/bin' }, encoding: 'utf8', timeout: 30000 });
  assert.doesNotMatch(r.stderr, /not executable|No such file/);
}));

test('S2 the last check reads the text of the unit itself', { skip }, () => world('win32', ({ home, m, o }) => {
  const was = tree(home);
  assert.throws(() => installService({ ...o, env: { ...o.env, USERDOMAIN: STRAY } }), /looks like a token/);
  assert.deepEqual(tree(home), was);
  assert.ok(!act(m).some((a) => /Create|Run/.test(a)));
}));

each('S4 S8 uninstall ends the watcher, keeps a job, and removes only what install made', async (p, { home, state, m, o, kids }) => {
  const other = [path.join(home, '.config', 'autostart', 'metorite-foreman.desktop'), path.join(home, 'Library', 'LaunchAgents', 'com.metorite.foreman.plist'), path.join(state, 'jobs', 'aaaaaaaa', 'job.json'), path.join(state, 'copies.json'), path.join(state, 'allowed.json')];
  for (const f of other) { fs.mkdirSync(path.dirname(f), { recursive: true }); fs.writeFileSync(f, 'x'); }
  const was = tree(home);
  installService(o);
  const job = m.watcher('', ''); // it stands for the supervisor of a job
  const r = uninstallService(o);
  assert.ok(r.removed.length >= 1);
  assert.deepEqual(tree(home), was, 'tokens, jobs, copies and the app entries stay, and nothing of ours does');
  assert.equal(m.known, false);
  assert.ok(alive(job));
  if (p === 'win32') assert.ok(!alive(kids[0]), 'the watcher ended itself');
  const n = m.calls.length;
  assert.deepEqual(uninstallService(o).removed, []);
  assert.ok(m.calls.slice(n).every((c) => c.args.some((a) => /^(is-active|is-enabled|print|\/Query)$/.test(a))), 'a second uninstall only asks');
});

each('S8 uninstall asks the service manager too: the files are gone by hand, or the terminal has another Foreman home', (p, w) => {
  const { files } = installService(w.o);
  w.m.fileGone = true;
  for (const f of files) fs.unlinkSync(f);
  assert.equal(serviceStatus(w.o).part, true);
  let said = '';
  serviceCommand(['uninstall'], (d, t) => { said = t; }, w.o);
  assert.match(said, /^Removed the service/);
  assert.deepEqual([w.m.known, w.m.runs], [false, false]);
  w.m.fileGone = false;
  const again = installService(w.o).files;
  const other = path.join(w.root, 'other');
  process.env.FOREMAN_HOME = other;
  serviceCommand(['uninstall'], (d, t) => { said = t; }, w.o);
  process.env.FOREMAN_HOME = w.state;
  assert.match(said, /^Removed:/);
  assert.ok(!again.some((f) => fs.existsSync(f)));
  assert.equal(w.m.known, false);
  serviceCommand(['uninstall'], (d, t) => { said = t; }, w.o);
  assert.equal(said, 'Nothing was set up.');
});

for (const p of ['linux', 'darwin']) {
  test(`S8 ${p}: a unit with our name that a person wrote stays`, { skip }, () => world(p, ({ home, o }) => {
    const [file] = installService(o).files;
    uninstallService(o);
    fs.writeFileSync(file, 'mine');
    const was = tree(home);
    assert.throws(() => installService(o), /did not make the file/);
    uninstallService(o);
    assert.deepEqual(tree(home), was);
  }));
}

each('the Foreman home of the service comes back from its own files', (p, { root, home, o }) => {
  assert.equal(serviceHome(o), null);
  installService(o);
  assert.equal(serviceHome(o), path.join(home, '.metorite', 'foreman'));
  const other = path.join(root, p === 'win32' ? "ot'her & <$x>" : "ot'her & 100% <$x> \\ &amp;");
  installService({ ...o, env: { ...o.env, FOREMAN_HOME: other } });
  assert.equal(serviceHome(o), other);
});

for (const p of ['linux', 'darwin']) {
  test(`${p}: the unit gets the name of Node on the PATH, so an upgrade that moves its real file does not break it`, { skip }, () => world(p, ({ root, bin, o }) => {
    const cellar = path.join(root, 'Cellar', '22.1.0');
    fs.mkdirSync(cellar, { recursive: true });
    const real = path.join(cellar, 'node');
    fs.writeFileSync(real, '');
    const text = () => fs.readFileSync(installService({ ...o, node: real }).files[0], 'utf8');
    assert.ok(text().includes(real), 'with no such name, the real path');
    fs.writeFileSync(path.join(bin, 'node'), '');
    assert.ok(text().includes(real), 'another Node on the PATH is not taken');
    fs.rmSync(path.join(bin, 'node'));
    fs.symlinkSync(real, path.join(bin, 'node'));
    const t = text();
    assert.ok(!t.includes(real));
    assert.ok(t.includes(p === 'linux' ? `ExecStart="${path.join(bin, 'node').replace('%', '%%')}" ` : `<string>${path.join(bin, 'node')}</string>`), t);
  }));
}

test('S8 linux: a unit that is gone, with only its link left, is removed, and a unit that still runs is not', { skip }, () => world('linux', ({ m, o }) => {
  const [file] = installService(o).files;
  const link = path.join(path.dirname(file), 'default.target.wants', UNIT);
  fs.mkdirSync(path.dirname(link));
  fs.symlinkSync(file, link);
  fs.unlinkSync(file);
  // systemd does not know the unit any more, so `disable` and `stop` fail each time.
  const say = (state) => ({ ...o, run: (cmd, args, x) => (/^(disable|stop)$/.test(args[1]) ? { status: 1, stdout: '' } : args[1] === 'is-active' ? { status: 3, stdout: state } : o.run(cmd, args, x)) });
  for (const state of ['active\n', 'activating\n', '']) {
    assert.throws(() => uninstallService(say(state)), /did not stop the service, so Foreman removed nothing/);
    assert.ok(fs.lstatSync(link));
  }
  // Node 24.11: this call leaves a link whose target is gone, with no error.
  const real = fs.rmSync; fs.rmSync = (p, ...a) => { if (fs.existsSync(p)) real(p, ...a); };
  try { assert.equal(uninstallService(say('inactive\n')).there, true); } finally { fs.rmSync = real; }
  assert.throws(() => fs.lstatSync(link), /ENOENT/);
  m.known = false;
  assert.equal(uninstallService(say('inactive\n')).there, false);
}));

each('S8 a failed install leaves nothing, and a failed change puts the old unit back', (p, { home, m, o }) => {
  const step = { linux: 'restart', darwin: 'bootstrap', win32: '/Create' }[p];
  const was = tree(home);
  m.fail = step;
  assert.throws(() => installService(o), /did not accept/);
  assert.deepEqual(tree(home), was);
  m.fail = '';
  installService(o);
  const good = tree(home);
  m.fail = step;
  assert.throws(() => installService({ ...o, foreman: `${o.foreman}2` }), /did not accept/);
  assert.deepEqual(tree(home), good);
});

each('S9 status says installed or not, and running or not', async (p, { m, o, kids }) => {
  const say = () => { let t = ''; serviceCommand(['status'], (d, x) => { t = `${d.installed} ${d.running} ${x}`; }, o); return t.replace(/\n/g, ' '); };
  assert.equal(say(), 'false false The service is not installed. Run: foreman service install It does not run.');
  installService(o);
  assert.equal(say(), 'true true The service is installed. It runs.');
  m.runs = false;
  if (p === 'win32') { process.kill(kids[0], 'SIGKILL'); await gone(kids[0]); }
  assert.equal(say(), 'true false The service is installed. It does not run.');
  assert.equal(serviceStatus(o).files.length, p === 'win32' ? 2 : 1);
});

each('S10 only Linux names the way to keep running after logout', (p, { o }) => {
  let said = '';
  serviceCommand(['install'], (d, t) => { said = t; }, o);
  assert.equal(/loginctl enable-linger/.test(said), p === 'linux');
});

each('the install saves the answer of hasScreen in the Foreman home, and not in the unit', (p, { o }) => {
  const { files } = installService(o);
  assert.equal(JSON.parse(fs.readFileSync(serviceFile(), 'utf8')).screen, true);
  assert.doesNotMatch(unitText(p, files), /DISPLAY|SCREEN/i);
  // A repeat install from another terminal changes no service, and it keeps the new answer.
  assert.equal(installService({ ...o, env: { ...o.env, SSH_CONNECTION: 'x' } }).changed, false);
  assert.equal(JSON.parse(fs.readFileSync(serviceFile(), 'utf8')).screen, false);
});

test('foreman disconnect says that the service stays', { skip }, () => world('linux', async ({ o }) => {
  let said = '';
  const out = (d, t) => { said = t; };
  installService(o);
  await connectCommand('disconnect', ['disconnect'], out);
  assert.match(said, /The service stays.*foreman service uninstall/);
  uninstallService(o);
  await connectCommand('disconnect', ['disconnect'], out);
  assert.equal(said, 'This machine was not connected.');
}));

test('a watcher that a person started saves nothing, and a job never gets the mark', { skip }, () => world('linux', ({ root }) => {
  const was = tree(root);
  for (const v of [undefined, '1', path.join(root, 'other.vbs')]) {
    if (v) process.env.FOREMAN_SERVICE = v;
    noteService({ exit: () => assert.fail('it ended') });
    assert.equal(process.env.FOREMAN_SERVICE, undefined);
  }
  assert.deepEqual(tree(root), was);
}));
