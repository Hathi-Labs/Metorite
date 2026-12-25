// FORGE-8a (task 6828): `foreman service` writes one unit for each system. No test calls a service manager:
// each one gives its own runner, and the program refuses a test that gives none.
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { spawn, spawnSync } from 'node:child_process';
import { FOREMAN, WIN } from './helpers.mjs';
import { saveConnection, saveRunner } from '../src/connection.mjs';
import { installService, LABEL, noteService, serviceCommand, serviceFile, serviceStatus, uninstallService, UNIT } from '../src/service.mjs';
import { alive, procStart } from '../src/tree.mjs';

process.env.FOREMAN_TEST = '1';
const FIRST = `mbt_${'A'.repeat(43)}`;
const RUNNER = `mbt_${'B'.repeat(43)}`;
const STRAY = `mbt_${'C'.repeat(43)}`;
const SYSTEMS = ['linux', 'darwin', 'win32'];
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
      if (has('disable')) { m.known = false; m.runs = false; }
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
      if (has('/Run')) { m.starts += 1; const p = m.watcher(); fs.writeFileSync(path.join(process.env.FOREMAN_HOME, 'service.pid'), `${p.pid}\n${procStart(p.pid)}`); }
    }
    return say(0);
  };
}

/** One sandbox: a home, a Foreman home, two made-up tokens, and a pretend system. */
function world(platform, body, { first = true, runner = true } = {}) {
  const root = fs.realpathSync.native(fs.mkdtempSync(path.join(os.tmpdir(), 'foreman-service-')));
  const home = path.join(root, 'ho me');
  const state = path.join(home, '.metorite', 'foreman');
  const bin = path.join(root, 'b$in 100%');
  for (const d of [state, bin]) fs.mkdirSync(d, { recursive: true });
  for (const n of ['claude', 'git']) fs.writeFileSync(path.join(bin, n), '#!/bin/sh\n', { mode: 0o755 });
  const before = process.env.FOREMAN_HOME;
  process.env.FOREMAN_HOME = state;
  /** @type {import('node:child_process').ChildProcess[]} */ const kids = [];
  const m = { calls: [], known: false, runs: false, starts: 0, waits: false, admin: false, fail: '', xml: '', watcher: () => { const p = spawn(process.execPath, ['-e', 'setInterval(()=>{},1000)'], { stdio: 'ignore' }); kids.push(p); return p; } };
  const win = platform === 'win32';
  const env = win
    ? { Path: ['C:\\Program Files\\nodejs', 'relative', 'C:\\gone', 'C:\\Tools'].join(';'), SystemRoot: 'C:\\Windows', USERNAME: 'Zoë', USERDOMAIN: 'PC', GH_TOKEN: STRAY }
    : { PATH: [bin, 'relative', path.join(root, 'gone'), bin].join(':'), DISPLAY: ':0', GH_TOKEN: STRAY };
  const o = {
    platform, home, env, uid: 501, node: win ? 'C:\\Program Files\\nodejs\\node.exe' : '/opt/n ode/node', foreman: win ? 'C:\\Tools\\foreman.mjs' : '/opt/fo$re/foreman.mjs',
    run: manager(platform, m), wait: () => {}, ...(win ? { isDir: (d) => d !== 'C:\\gone', find: (n, PATH) => (PATH === 'C:\\Program Files\\nodejs;C:\\Tools' ? n : null) } : {}),
  };
  try {
    if (first) saveConnection({ token: FIRST, email: 'a@example.com', machine: 'box' });
    if (runner) saveRunner(RUNNER);
    return body({ root, home, state, bin, m, o, kids });
  } finally {
    for (const k of kids) k.kill('SIGKILL');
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

test('S1 S4 S6 S7 linux: a user unit runs node and foreman watch, ends the watcher alone, and starts again', { skip }, () => world('linux', ({ home, state, bin, m, o }) => {
  const r = installService(o);
  const file = path.join(home, '.config', 'systemd', 'user', UNIT);
  assert.deepEqual(r, { platform: 'linux', changed: true, running: true, files: [file] });
  const t = fs.readFileSync(file, 'utf8');
  assert.match(t, /^ExecStart="\/opt\/n ode\/node" "\/opt\/fo\$\$re\/foreman\.mjs" watch$/m);
  assert.ok(t.includes(`Environment="PATH=${bin.replace('%', '%%')}"\n`), 'one folder: the good one, one time');
  assert.doesNotMatch(t, new RegExp(`${state}`), 'FOREMAN_HOME of this process is not the one of the unit');
  for (const l of ['Type=exec', 'KillMode=process', 'OOMPolicy=continue', 'Restart=always', 'RestartSec=30', 'StartLimitIntervalSec=0', 'WantedBy=default.target']) assert.ok(t.split('\n').includes(l), l);
  assert.deepEqual(act(m).slice(0, 3), ['daemon-reload', `enable ${UNIT}`, `restart ${UNIT}`]);
}));

test('S1 S4 S6 S7 macOS: a LaunchAgent does the same', { skip }, () => world('darwin', ({ home, bin, m, o }) => {
  const [file] = installService(o).files;
  assert.equal(file, path.join(home, 'Library', 'LaunchAgents', `${LABEL}.plist`));
  const t = fs.readFileSync(file, 'utf8');
  assert.ok(t.includes('<array><string>/opt/n ode/node</string><string>/opt/fo$re/foreman.mjs</string><string>watch</string></array>'));
  assert.ok(t.includes(`<key>PATH</key><string>${bin}</string>`));
  for (const k of ['RunAtLoad', 'KeepAlive', 'AbandonProcessGroup']) assert.ok(t.includes(`<key>${k}</key><true/>`), k);
  assert.match(t, /<key>ThrottleInterval<\/key><integer>30<\/integer>/);
  assert.deepEqual(act(m).filter((a) => !a.startsWith('print')), [`enable gui/501/${LABEL}`, 'bootstrap gui/501']);
}));

test('S1 S4 S5 S6 S7 Windows: a task at logon starts a hidden launcher and ends at once', { skip }, () => world('win32', ({ state, m, o }) => {
  const r = installService(o);
  assert.equal(r.running, true);
  const [vbs, xmlFile] = r.files;
  assert.equal(path.dirname(vbs), state);
  assert.equal(fs.readFileSync(xmlFile).subarray(0, 2).toString('hex'), 'fffe', 'UTF-16, so a name such as Zoë stays right');
  for (const l of ['<LogonTrigger><Enabled>true</Enabled><UserId>PC\\Zoë</UserId></LogonTrigger>', '<LogonType>InteractiveToken</LogonType>', '<RunLevel>LeastPrivilege</RunLevel>', '<ExecutionTimeLimit>PT0S</ExecutionTimeLimit>', '<DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>', '<StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>', '<Command>C:\\Windows\\System32\\wscript.exe</Command>', `<Arguments>//B //Nologo &quot;${vbs}&quot;</Arguments>`]) assert.ok(m.xml.includes(l), l);
  const t = fs.readFileSync(vbs, 'utf16le').split('\r\n');
  assert.ok(t.includes('sh.Run """C:\\Windows\\System32\\wscript.exe"" //B //Nologo """ & own & """ loop", 0, False'), 'the task does not wait, so no End reaches a job');
  assert.ok(t.includes('sh.Run """C:\\Program Files\\nodejs\\node.exe"" ""C:\\Tools\\foreman.mjs"" watch", 0, True'), 'window style 0: hidden');
  assert.deepEqual(t.filter((l) => l.startsWith('p = p')), ['p = p & "C:\\Program Files\\nodejs;"', 'p = p & "C:\\Tools;"']);
  assert.ok(t.includes('WScript.Sleep 30000'));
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

test('S7 Windows: a new start has a new launcher name, so the old launcher ends', { skip }, () => world('win32', ({ state, m, o, kids }) => {
  const a = installService(o).files[0];
  fs.writeFileSync(path.join(state, 'service.pid'), '1\nwin32:0'); // a crash: the watcher is gone, and its launcher waits
  const b = installService(o).files[0];
  assert.notEqual(a, b);
  assert.deepEqual(fs.readdirSync(state).filter((n) => n.endsWith('.vbs')), [path.basename(b)]);
  assert.ok(m.xml.includes(path.basename(b)));
  assert.equal(kids.length, 2);
}));

each('S4 S8 uninstall ends the watcher, keeps a job, and removes only what install made', async (p, { home, state, m, o, kids }) => {
  const other = [path.join(home, '.config', 'autostart', 'metorite-foreman.desktop'), path.join(home, 'Library', 'LaunchAgents', 'com.metorite.foreman.plist'), path.join(state, 'jobs', 'aaaaaaaa', 'job.json'), path.join(state, 'copies.json'), path.join(state, 'allowed.json')];
  for (const f of other) { fs.mkdirSync(path.dirname(f), { recursive: true }); fs.writeFileSync(f, 'x'); }
  const was = tree(home);
  const ended = [];
  installService(o);
  const job = m.watcher(); // it stands for the supervisor of a job
  const r = uninstallService({ ...o, kill: (pid) => ended.push(pid) });
  assert.ok(r.removed.length >= 1);
  assert.deepEqual(tree(home), was, 'tokens, jobs, copies and the app entries stay, and nothing of ours does');
  assert.equal(m.known, false);
  assert.ok(alive(job.pid));
  assert.deepEqual(ended, p === 'win32' ? [kids[0].pid] : [], 'Windows: the watcher alone, by its own id');
  const n = m.calls.length;
  assert.deepEqual(uninstallService(o).removed, []);
  assert.ok(m.calls.slice(n).every((c) => c.args.some((a) => /^(is-active|is-enabled|print|\/Query)$/.test(a))), 'a second uninstall only asks');
});

test('S8 Windows: a process that only might be the watcher is not ended, and nothing is removed', { skip }, () => world('win32', ({ home, state, o, kids }) => {
  installService(o);
  fs.writeFileSync(path.join(state, 'service.pid'), `${kids[0].pid}\n`); // no start time: not known
  const was = tree(home);
  const ended = [];
  assert.throws(() => uninstallService({ ...o, kill: (pid) => ended.push(pid) }), /which process is the watcher/);
  assert.deepEqual([tree(home), ended], [was, []]);
}));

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

each('S9 status says installed or not, and running or not', (p, { state, m, o }) => {
  const say = () => { let t = ''; serviceCommand(['status'], (d, x) => { t = `${d.installed} ${d.running} ${x}`; }, o); return t.replace(/\n/g, ' '); };
  assert.equal(say(), 'false false The service is not installed. Run: foreman service install It does not run.');
  installService(o);
  assert.equal(say(), 'true true The service is installed. It runs.');
  m.runs = false;
  if (p === 'win32') fs.writeFileSync(path.join(state, 'service.pid'), '1\nwin32:0');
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
  uninstallService(o);
  installService({ ...o, env: { ...o.env, SSH_CONNECTION: 'x' } });
  assert.equal(JSON.parse(fs.readFileSync(serviceFile(), 'utf8')).screen, false);
});

test('the watcher of the Windows service saves its process id, and a job never gets the mark', { skip }, () => world('linux', ({ state }) => {
  noteService();
  assert.ok(!fs.existsSync(path.join(state, 'service.pid')), 'a watcher that a person started saves nothing');
  process.env.FOREMAN_SERVICE = '1';
  noteService();
  assert.equal(process.env.FOREMAN_SERVICE, undefined);
  assert.equal(fs.readFileSync(path.join(state, 'service.pid'), 'utf8'), `${process.pid}\n${procStart(process.pid)}`);
}));
