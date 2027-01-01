// FORGE-8b (task 6829): the one command that installs the Foreman, and `foreman uninstall`. No test calls a service
// manager or a child: each one gives its own runner, and the program refuses a test that gives none.
// `tests/unit/test_foreman_install_served.py` runs the served Linux script for real, on a terminal.
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { FOREMAN, WIN, plainFiles } from './helpers.mjs';
import { Stopped } from '../src/connect.mjs';
import { connectionInfo, hasRunner, saveConnection, saveRunner } from '../src/connection.mjs';
import { memory } from '../src/screen/offer.mjs';
import { plan } from '../src/screen/desktop.mjs';
import { installService, lastingNode, serviceHome, UNIT, LABEL } from '../src/service.mjs';
import { fromInstaller, install, uninstall, uninstallCommand } from '../src/setup.mjs';
import { LINGER } from '../src/service.mjs';
import { allowFolder, allowedFolders, bindings, commandFolders, saveBindings, saveCopy } from '../src/store.mjs';

import { isOff } from '../src/watch.mjs';

process.env.FOREMAN_TEST = '1';
const FIRST = `mbt_${'A'.repeat(43)}`;
const RUNNER = `mbt_${'B'.repeat(43)}`;
const PROJECT = '11111111-2222-4333-8444-555555555555';
const ORG_ID = '99999999-2222-4333-8444-555555555555';
const STRAY = `mbt_${'C'.repeat(43)}`;
const SOURCE = path.join(path.dirname(fileURLToPath(import.meta.url)), '..');
const SYSTEMS = ['linux', 'darwin', 'win32'];
const skip = WIN; // the paths of this file are POSIX paths

async function world(platform, body) {
  const root = fs.realpathSync.native(fs.mkdtempSync(path.join(os.tmpdir(), 'foreman-setup-')));
  const home = path.join(root, 'ho me');
  const state = path.join(home, '.metorite', 'foreman');
  fs.mkdirSync(state, { recursive: true });
  const bin = path.join(root, 'bin');
  fs.mkdirSync(bin);
  fs.writeFileSync(path.join(root, 'node'), '', { mode: 0o755 }); // the service looks at the real file
  for (const n of ['claude', 'git']) fs.writeFileSync(path.join(bin, n), '#!/bin/sh\n', { mode: 0o755 });
  const win = platform === 'win32';
  const local = path.join(home, 'AppData', 'Local');
  const base = win ? path.join(local, 'MetoriteForeman') : path.join(home, '.local', 'share', 'metorite-foreman');
  const before = process.env.FOREMAN_HOME;
  process.env.FOREMAN_HOME = state;
  const m = { kids: [], sys: [], said: [], asked: [], known: false, admin: false, fail: '', answer: '', missing: '', found: null, project: PROJECT, lines: [], shown: [], linger: 'yes', lingerOk: true, folderFails: 0 };
  const o = {
    platform, home, uid: 501, node: '/opt/n ode/node', env: { PATH: bin, GH_TOKEN: STRAY, SystemRoot: 'C:\\Windows', USERNAME: 'me', FOREMAN_SCREEN: '0' }, // no display, so no question of G1
    find: (n) => (n === m.missing ? null : n === 'foreman' ? m.found : path.join(bin, n)),
    ask: async (q) => { m.asked.push(q); return m.answer; },
    line: async (q) => { m.shown.push(q); const t = m.lines.length ? m.lines.shift() : ''; if (t instanceof Error) throw t; return t; },
    cwd: root,
    say: (t) => m.said.push(t),
    stopScreen: async () => { m.sys.push('screen'); return false; },
    run: (cmd, args, opt) => {
      const say = (status, stdout = '') => ({ status, stdout });
      if (cmd === '/opt/n ode/node') {
        // The questions run from the folder of the download, before the lock. The service runs from its own place.
        assert.equal(args[0], args[1] === 'service' ? path.join(base, 'app', 'foreman.mjs') : path.join(root, 'from', 'foreman.mjs'));
        assert.ok(fs.existsSync(args[0]), 'the program is there first');
        if (args[1] !== 'service') assert.ok(!fs.existsSync(path.join(base, 'update', 'lock')), 'no lock waits for a person');
        assert.deepEqual([opt.shell, opt.stdio], [false, ['inherit', 'pipe', 'inherit']]);
        const line = args.slice(1).join(' ');
        m.kids.push({ line, args, env: opt.env });
        if (line === m.fail) return say(1);
        if (line === 'connect --code') {
          saveConnection({ token: FIRST, email: 'a@example.com', machine: 'box', organizationId: ORG_ID });
          saveRunner(RUNNER);
          return say(0, `Connected as a@example.com on box.${m.project ? `\nProject: ${m.project}` : ''}\n`);
        }
        if (line === 'connect --runner') saveRunner(RUNNER);
        if (args[1] === 'allow') {
          if (m.folderFails > 0) { m.folderFails -= 1; return say(1); }
          const real = allowFolder(args[2], { commands: args.includes('--commands') || (args.includes('--project') && commandFolders().includes(args[2])) });
          if (args.includes('--project')) saveBindings([...bindings().filter((b) => b.folder !== real), { folder: real, projectId: args[4], label: args[6], organizationId: ORG_ID }]);
        }
        return say(0, `${line} first\n${line} second\n`);
      }
      if (/powershell/.test(cmd)) return say(0, m.admin ? 'True' : 'False');
      const a = args.join(' ');
      if (/loginctl$/.test(cmd)) {
        m.sys.push(a);
        if (a.includes('show-user')) return say(0, `Linger=${m.linger}\n`);
        return say(m.lingerOk ? 0 : 1);
      }
      m.sys.push(a);
      if (/enable |bootstrap|Create/.test(a) && !a.includes('is-')) m.known = true;
      if (/disable|bootout|Delete/.test(a)) m.known = false;
      if (/is-active/.test(a)) return m.known ? say(0, 'active\n') : say(3, 'inactive\n');
      if (/is-enabled|print|Query/.test(a)) return m.known ? say(0, 'state = running') : say(1);
      return say(0);
    },
  };
  try { return await body({ root, home, state, base, bin, m, o }); } finally {
    if (before === undefined) delete process.env.FOREMAN_HOME; else process.env.FOREMAN_HOME = before;
    fs.rmSync(root, { recursive: true, force: true });
  }
}
const files = (dir) => plainFiles(dir).sort();
const each = (name, body) => { for (const p of SYSTEMS) test(`${p}: ${name}`, { skip, timeout: 60000 }, () => world(p, (w) => body(p, w))); };
/** A checked program, as the installer gives it. */
function program(root) {
  const from = path.join(root, 'from');
  for (const n of ['foreman.mjs', 'package.json', 'src']) fs.cpSync(path.join(SOURCE, n), path.join(from, n), { recursive: true });
  return from;
}
const lines = (m) => m.kids.map((k) => k.line);

each('A3 A5 install places the program, signs in with one code, sets up the service and says the one step that is left', async (p, { root, home, base, m, o }) => {
  const from = program(root);
  const r = await install({ ...o, from });
  assert.deepEqual(files(r.app), ['command.txt', ...files(from)]);
  assert.equal(r.app, path.join(base, 'app'));
  assert.deepEqual(lines(m), ['connect --code', 'service install']);
  assert.deepEqual(m.asked, [], 'a new machine gets no question of the installer');
  const said = m.said.join('\n');
  assert.match(said, /One step is left: choose a folder where agents may work\. Run:\n {2}.*foreman.* allow "<folder>" --project 11111111-2222-4333-8444-555555555555 --label "<short name>"/);
  assert.match(said, /To remove Foreman later, run: .*foreman.* uninstall$/);
  assert.ok(said.includes('Connected as a@example.com on box.') && !said.includes('Project: '), 'one line of the sign-in');
  assert.ok(said.includes('service install second'), 'all lines of the service, such as the one about a logout');
  const all = JSON.stringify([said, m.kids]) + files(home).filter((f) => !/connection.*\.json$/.test(f)).map((f) => fs.readFileSync(path.join(home, f), 'utf8')).join('');
  for (const t of [FIRST, RUNNER, STRAY]) assert.ok(!all.includes(t), 'no token in an argument, an environment, an output or a file of the installer');
  assert.ok(!fs.existsSync(`${r.app}.new`) && !fs.existsSync(`${r.app}.old`));
});

each('A5 the text says foreman only when a terminal finds this one', async (p, { root, home, base, m, o }) => {
  const from = program(root);
  const name = p === 'win32' ? 'foreman.cmd' : 'foreman';
  const common = p === 'win32' ? path.join(home, 'AppData', 'Local', 'Microsoft', 'WindowsApps', name) : path.join(home, '.local', 'bin', name);
  fs.mkdirSync(path.dirname(common), { recursive: true });
  m.found = common;
  assert.equal((await install({ ...o, from })).command, 'foreman');
  m.found = '/usr/bin/foreman'; // the program of another project with the same name
  assert.equal((await install({ ...o, from })).command, p === 'win32' ? `& "${common}"` : `'${common}'`);
  // A `foreman` that somebody else put there stays, also as a link to nothing.
  fs.rmSync(common);
  fs.symlinkSync('/nowhere/foreman', common);
  const r = await install({ ...o, from });
  assert.equal(fs.readlinkSync(common), '/nowhere/foreman');
  assert.ok(r.command.includes(path.join(base, 'bin', name)));
  await uninstall(o);
  assert.equal(fs.readlinkSync(common), '/nowhere/foreman');
  assert.ok(!fs.existsSync(base));
});

test('the command on Linux and macOS runs the program with its arguments', { skip }, () => world('linux', async ({ root, home, state, o }) => {
  await install({ ...o, run: (cmd, args, x) => o.run(cmd === process.execPath ? '/opt/n ode/node' : cmd, args, x), node: process.execPath, from: program(root) });
  const r = spawnSync(path.join(home, '.local', 'bin', 'foreman'), ['allow', '--list', '--json'], { env: { PATH: '/nowhere', HOME: home, FOREMAN_HOME: state }, encoding: 'utf8', timeout: 30000 });
  assert.deepEqual(JSON.parse(r.stdout), { allowed: [], commands: [] }, r.stderr);
}));

test('the command on Linux and macOS works after Node moves, and says what to do with no Node', { skip }, () => world('linux', async ({ root, home, state, base, o }) => {
  const old = path.join(root, '22.1.0', 'node'); // as Homebrew and nvm name it
  fs.mkdirSync(path.dirname(old));
  fs.symlinkSync(process.execPath, old);
  const io = { ...o, run: (cmd, args, x) => o.run(cmd === old ? '/opt/n ode/node' : cmd, args, x), node: old };
  await install({ ...io, from: program(root) });
  const now = path.join(root, 'new');
  fs.mkdirSync(now);
  const go = (PATH) => spawnSync(path.join(home, '.local', 'bin', 'foreman'), ['allow', '--list', '--json'], { env: { PATH, HOME: home, FOREMAN_HOME: state }, encoding: 'utf8', timeout: 30000 });
  assert.equal(go(now).status, 0);
  fs.rmSync(path.dirname(old), { recursive: true }); // the upgrade
  const none = go(now);
  assert.deepEqual([none.status, none.stdout], [1, '']);
  assert.equal(none.stderr, "Foreman did not find Node. Install Node 20 or newer, open a new terminal, then run the install command again: bash <(curl --proto '=https' -fsSL https://app.metorite.com/foreman/install.sh)\n");
  fs.symlinkSync(process.execPath, path.join(now, 'node'));
  assert.deepEqual(JSON.parse(go(now).stdout), { allowed: [], commands: [] });
  assert.ok(fs.existsSync(base));
}));

test('the command on Windows is plain ASCII, finds a moved Node on the PATH alone, and an uninstall can delete it while it runs', { skip }, () => world('win32', async ({ root, base, o }) => {
  const env = { ...o.env, USERPROFILE: 'C:\\Users\\Zoë' };
  const text = async (node) => { await install({ ...o, env, run: (cmd, args, x) => o.run(cmd === node ? '/opt/n ode/node' : cmd, args, x), node, from: program(root) }); return fs.readFileSync(path.join(base, 'bin', 'foreman.cmd'), 'utf8'); };
  const saved = (t) => /^@set "FOREMAN_NODE=(.*)"\r$/m.exec(t)[1];
  const plain = await text('C:\\Program Files\\nodejs\\100%\\node.exe');
  assert.equal(saved(plain), 'C:\\Program Files\\nodejs\\100%%\\node.exe');
  const mine = await text('c:\\users\\zoë\\100%\\node.exe');
  assert.equal(saved(mine), '%USERPROFILE%\\100%%\\node.exe');
  const other = await text('D:\\Zoë\\node.exe');
  assert.equal(saved(other), '', 'no path that cmd.exe would read wrong');
  for (const t of [plain, mine, other]) {
    assert.match(t, /^[\x20-\x7e\r\n]+$/);
    const lines = t.split('\r\n');
    // cmd.exe looks in the current folder first for a bare name, and an agent can write there.
    for (const l of lines) assert.ok(!/node\.exe/.test(l) || /^@set "FOREMAN_NODE=|^@if not exist "%FOREMAN_NODE%" for %%i in \(node\.exe\) do @set "FOREMAN_NODE=%%~\$PATH:i"$/.test(l), l);
    assert.match(lines[4], /^@if not defined FOREMAN_NODE \(>&2 echo Foreman did not find Node\. .*: irm https:\/\/app\.metorite\.com\/foreman\/install\.ps1 \^\| iex& exit \/b 1\)$/);
    assert.deepEqual(lines.slice(5), ['@"%FOREMAN_NODE%" "%LOCALAPPDATA%\\MetoriteForeman\\app\\foreman.mjs" %* & exit /b', '']);
  }
}));

each('A8 install and uninstall refuse an administrator, a root user and an agent, and change nothing', async (p, { root, home, m, o }) => {
  const from = program(root);
  await install({ ...o, from });
  const was = files(home);
  m.kids.length = 0; m.sys.length = 0;
  m.admin = true;
  const admin = { ...o, uid: p === 'win32' ? 501 : 0 };
  const agent = { ...o, env: { ...o.env, CLAUDECODE: '1' } };
  await assert.rejects(install({ ...admin, from }), /^Error: Do not install Foreman as an administrator \((root|elevated)\)/);
  await assert.rejects(uninstall(admin), /^Error: Do not remove Foreman as an administrator/);
  m.admin = false;
  await assert.rejects(install({ ...agent, from }), /A person must install Foreman/);
  await assert.rejects(uninstall(agent), /A person must remove Foreman/);
  assert.deepEqual(files(home), was);
  assert.deepEqual([m.kids, m.sys], [[], []]);
});

test('install needs claude and git before it asks for a token', { skip }, () => world('linux', async ({ root, base, m, o }) => {
  for (const n of ['claude', 'git']) {
    m.missing = n;
    await assert.rejects(install({ ...o, from: program(root) }), new RegExp(`Foreman needs "${n}".*nothing was installed`));
  }
  assert.ok(!fs.existsSync(base));
}));

test('a second install renews the program, keeps the sign-in when the person says so, and starts the new program', { skip }, () => world('linux', async ({ root, state, base, m, o }) => {
  const from = program(root);
  await install({ ...o, from });
  allowFolder(fs.mkdtempSync(path.join(root, 'work-')));
  const kept = ['allowed.json', 'connection.json', 'connection-runner.json'].map((f) => fs.readFileSync(path.join(state, f), 'utf8'));
  fs.writeFileSync(path.join(from, 'src', 'new.mjs'), '');
  fs.rmSync(path.join(from, 'src', 'reach.mjs'));
  const go = async (answer) => { m.kids.length = 0; m.answer = answer; await install({ ...o, from }); return lines(m); };
  assert.deepEqual(await go(''), ['service uninstall', 'service install']);
  assert.deepEqual(files(path.join(base, 'app')), ['command.txt', ...files(from)], 'no file of the old program stays');
  assert.deepEqual(['allowed.json', 'connection.json', 'connection-runner.json'].map((f) => fs.readFileSync(path.join(state, f), 'utf8')), kept);
  assert.deepEqual(await go('Y'), ['service uninstall', 'service install']);
  assert.deepEqual(await go('n'), ['connect --code', 'service uninstall', 'service install']);
  // A person can paste the new token at that question. It is not used and not printed, and the real prompts come.
  assert.deepEqual(await go(STRAY), ['connect --code', 'service uninstall', 'service install']);
  assert.ok(!JSON.stringify([m.said, m.kids]).includes(STRAY));
  fs.rmSync(path.join(state, 'connection-runner.json'));
  assert.deepEqual(await go(''), ['connect --runner', 'service uninstall', 'service install']);
}));

test('a step that fails stops the install with one sentence, and the next run goes on', { skip }, () => world('linux', async ({ root, m, o }) => {
  const from = program(root);
  for (const step of ['connect --code', 'service install']) {
    m.fail = step; m.kids.length = 0; m.said.length = 0;
    await assert.rejects(install({ ...o, from }), /The installation is not complete\..*run the install command again/);
    assert.equal(lines(m).at(-1), step, 'nothing after it');
    assert.ok(!m.said.join().includes('is installed'));
  }
  m.fail = '';
  await install({ ...o, from });
}));

const allows = (m) => m.kids.filter((k) => k.args[1] === 'allow').map((k) => k.args.slice(2));

each('F2 the installer asks the folder and the command right, and binds the folder to the project of the code', async (p, { root, home, m, o }) => {
  const from = program(root);
  const work = path.join(home, 'my app');
  fs.mkdirSync(work);
  m.lines = p === 'linux' ? ['~/my app', ''] : [`"${work}"`, 'n'];
  await install({ ...o, from });
  assert.deepEqual(allows(m), [[work, '--project', PROJECT, '--label', 'my app']], 'files only, unless the person says yes');
  assert.match(m.shown.at(-2), /^Which folder may agents work in\?/);
  assert.match(m.shown.at(-1), /If not, they can only edit files\..*Enter for no/);
  assert.match(m.said.at(-1), /agents can start on this machine/);
  assert.doesNotMatch(m.said.at(-1), /One step is left/);

  // "yes" gives commands, and a later "no" takes them away.
  m.kids.length = 0; m.answer = 'n'; m.lines = ['ho me/my app', 'YES'];
  await install({ ...o, from });
  assert.deepEqual(allows(m), [[work, '--project', PROJECT, '--label', 'my app', '--commands']]);
  assert.deepEqual(commandFolders(), [work]);
  m.kids.length = 0; m.lines = [work, 'nope'];
  await install({ ...o, from });
  assert.deepEqual(allows(m), [[work], [work, '--project', PROJECT, '--label', 'my app']]);
  assert.deepEqual([allowedFolders(), commandFolders()], [[work], []]);

  // A second folder with the same name gets a free name.
  const twin = path.join(root, 'other', 'my app');
  fs.mkdirSync(twin, { recursive: true });
  m.kids.length = 0; m.lines = [twin, ''];
  await install({ ...o, from });
  assert.equal(allows(m)[0].at(-1), 'my app 2');

  // A renewal that keeps the sign-in asks no folder, and it does not say that a step is left.
  m.kids.length = 0; m.shown.length = 0; m.answer = '';
  await install({ ...o, from });
  assert.deepEqual([allows(m), m.shown], [[], []]);
  assert.doesNotMatch(m.said.at(-1), /One step is left/);
});

test('F2 at a first install, a folder that will hold the program of Foreman is refused, and the question comes again', { skip }, () => world('linux', async ({ root, home, m, o }) => {
  const from = program(root);
  const work = path.join(root, 'work'); fs.mkdirSync(work); fs.mkdirSync(path.join(home, '.local', 'share'), { recursive: true });
  const link = path.join(root, 'link'); fs.symlinkSync(path.join(home, '.local'), link);
  m.lines = [home, link, work, ''];
  await install({ ...o, from });
  assert.equal(m.said.filter((t) => t.includes(path.join(fs.realpathSync(home), '.local', 'share', 'metorite-foreman')) && /its updates will live there/.test(t)).length, 2, m.said.join('\n'));
  assert.deepEqual(allows(m).map((a) => a[0]), [work]);
}));

test('F2 a service that fails keeps the folder and the project, and the next run ends ready', { skip }, () => world('linux', async ({ root, m, o }) => {
  const from = program(root);
  const work = path.join(root, 'work');
  fs.mkdirSync(work);
  m.fail = 'service install'; m.lines = [work, ''];
  await assert.rejects(install({ ...o, from }), /The installation is not complete/);
  assert.deepEqual(lines(m).map((l) => l.split(' ')[0]), ['connect', 'allow', 'service'], 'the folder comes before the service, so its PATH leaves the folder out');
  m.fail = ''; m.shown.length = 0;
  await install({ ...o, from });
  assert.deepEqual(m.shown, []);
  assert.match(m.said.at(-1), /agents can start on this machine/);
  // A new code for another project has no folder yet. The binding of the first one does not count.
  m.answer = 'n'; m.project = PROJECT.replace('1111', '2222'); m.lines = [''];
  await install({ ...o, from });
  assert.match(m.said.at(-1), /One step is left/);
}));

test('F2 a folder keeps its short name, and a drag into a Mac terminal works', { skip }, () => world('darwin', async ({ root, m, o }) => {
  const from = program(root);
  const work = path.join(root, 'my app');
  fs.mkdirSync(work);
  m.lines = [work.replace(' ', '\\ '), ''];
  await install({ ...o, from });
  assert.equal(allows(m)[0][0], work);
  saveBindings(bindings().map((b) => ({ ...b, label: 'site' })));
  m.kids.length = 0; m.answer = 'n'; m.lines = [work, ''];
  await install({ ...o, from });
  assert.equal(allows(m)[0].at(-1), 'site');
}));

test('F2 a folder that is refused comes back as a question, three times at most', { skip }, () => world('linux', async ({ root, home, m, o }) => {
  const from = program(root);
  m.folderFails = 1; m.lines = ['nowhere', '', home, ''];
  fs.mkdirSync(path.join(home, 'x'));
  m.lines[2] = path.join(home, 'x');
  await install({ ...o, from });
  assert.equal(allows(m).length, 2);
  assert.match(m.said.at(-1), /agents can start on this machine/);
  m.kids.length = 0; m.shown.length = 0; m.answer = 'n'; m.folderFails = 9;
  saveBindings([{ folder: path.join(home, 'x'), label: 'x', projectId: PROJECT, organizationId: '11111111-2222-4333-8444-555555555555' }]); // a folder of before
  m.lines = ['a', '', 'b', '', 'c', '', 'd', ''];
  await install({ ...o, from });
  assert.equal(allows(m).length, 3);
  assert.match(m.said.at(-1), /One step is left/);
  // The terminal closes at the question: the install stays complete.
  m.kids.length = 0; m.lines = [null];
  await install({ ...o, from });
  assert.deepEqual(allows(m), []);
}));

test('F2 Ctrl+C at a question stops the install before the service', { skip }, () => world('linux', async ({ root, m, o }) => {
  const from = program(root);
  for (const at of [[new Stopped()], [root, new Stopped()]]) {
    m.kids.length = 0; m.answer = 'n'; m.lines = at;
    await assert.rejects(install({ ...o, from }), /^Error: You stopped the installation before its end\. To finish it, run the install command again, type n, and paste the same code again\.$/);
    assert.ok(!lines(m).some((l) => l.startsWith('allow') || l === 'service install'));
  }
}));

test('F2 the last text is true for another organization, an older sign-in and a watch that is off', { skip }, () => world('linux', async ({ root, state, m, o }) => {
  const from = program(root);
  const [work, twin] = ['work', 'twin'].map((n) => { const d = path.join(root, n); fs.mkdirSync(d); return allowFolder(d); });
  const other = ORG_ID.replace('9999', '8888');
  // The label of another organization can be a label of this one too, so it is not kept.
  saveBindings([{ folder: work, projectId: PROJECT, label: 'app', organizationId: other }, { folder: twin, projectId: PROJECT, label: 'app', organizationId: ORG_ID }]);
  m.lines = [work, ''];
  await install({ ...o, from });
  assert.equal(allows(m)[0].at(-1), 'work');
  // A binding of another organization alone is not ready.
  saveBindings([{ folder: work, projectId: PROJECT, label: 'app', organizationId: other }]);
  m.answer = '';
  await install({ ...o, from });
  assert.match(m.said.at(-1), /One step is left/);
  // An older sign-in names no organization.
  saveConnection({ token: FIRST, email: 'a@example.com', machine: 'box' });
  await install({ ...o, from });
  assert.match(m.said.at(-1), /agents can start on this machine/);
  fs.mkdirSync(path.join(state, 'watch'), { recursive: true });
  fs.writeFileSync(path.join(state, 'watch', 'off'), '');
  assert.ok(isOff());
  await install({ ...o, from });
  assert.match(m.said.at(-1), /starts no agent, because watching is off\. To turn it on, run: .*foreman.* watch --on\n/);
  assert.doesNotMatch(m.said.at(-1), /agents can start/);
}));

test('F2 a code at the folder question goes into no argument and no output', { skip }, () => world('linux', async ({ root, m, o }) => {
  m.lines = [`${STRAY}.${RUNNER}.${PROJECT}`, 'y'];
  await install({ ...o, from: program(root) });
  assert.deepEqual(allows(m), []);
  const all = JSON.stringify([m.said, m.kids, m.sys]);
  for (const t of [STRAY, RUNNER]) assert.ok(!all.includes(t));
  assert.match(m.said.join('\n'), /Revoke this machine in Metorite/);
}));

test('F2 two tokens of an older dialog give no project, so the text says where the id is', { skip }, () => world('linux', async ({ root, m, o }) => {
  m.project = null;
  await install({ ...o, from: program(root) });
  assert.deepEqual(m.shown, []);
  assert.match(m.said.at(-1), /One step is left.*\n.*--project <project id>.*\nThe project id is the long id/);
}));

test('F3 on Linux the installer offers to keep agents after a logout, for this person alone', { skip }, () => world('linux', async ({ root, m, o }) => {
  const from = program(root);
  const uid = String(o.uid);
  m.project = null; // no folder question here
  const go = async (answer, x = {}) => { m.sys.length = 0; m.shown.length = 0; m.said.length = 0; m.answer = ''; m.linger = 'no'; m.lingerOk = true; Object.assign(m, x); m.lines = [answer]; await install({ ...o, env: { ...o.env, USER: 'ana' }, from }); return { on: m.sys.includes(`--no-ask-password enable-linger ${uid}`), said: m.said.join('\n') }; };
  assert.ok(m.sys.length === 0);
  assert.equal((await go('')).on, true);
  assert.match(m.shown[0], /^When you log out, Linux ends the agents\./);
  assert.match((await go('y')).said, /Agents now keep running after you log out\./);
  for (const no of ['n', 'x', null, new Stopped()]) { const r = await go(no); assert.equal(r.on, false); assert.ok(r.said.includes(LINGER)); }
  assert.match((await go('', { lingerOk: false })).said, /Ask an administrator to run: loginctl enable-linger ana$/m);
  await go('', { linger: 'yes' });
  assert.deepEqual(m.shown, [], 'it is on already');
}));

for (const p of SYSTEMS) test(`G1 ${p}: on a PC with a display the installer offers the entry, says how to open the screen, and uninstall removes it`, { skip, timeout: 60000 }, () => world(p, async ({ root, home, base, m, o }) => {
  const env = { ...o.env, DISPLAY: ':0', FOREMAN_SCREEN: undefined };
  const from = program(root);
  const desktop = { platform: p, home, env, node: o.node, foreman: 'f', run: () => ({ status: 0 }) };
  const files = plan(desktop);
  // Windows makes each link with PowerShell, so a pretend one stands for it.
  const links = [];
  const run = (cmd, args, opt) => { if (opt && opt.env && opt.env.FM_LNK) { links.push(opt.env); fs.writeFileSync(opt.env.FM_LNK, 'x'); return { status: 0 }; } return o.run(cmd, args, opt); };
  const go = (/** @type {any} */ answer, x = {}) => { m.project = null; m.said.length = 0; m.shown.length = 0; m.lines = [answer]; return install({ ...o, env: { ...env, ...x }, run, from }); };

  for (const no of [null, new Stopped(), 'n']) {
    await go(no);
    assert.equal(m.shown.length, 1);
    assert.match(m.shown[0], /^Add Metorite Foreman to .*\? Press Enter for yes, or type n for no: $/);
    assert.ok(files.remove.every((f) => !fs.existsSync(f)), 'a no writes nothing');
    assert.match(m.said.at(-1), /\nTo see your agents and machines, run: .*foreman.* open\n/);
  }
  await go('');
  assert.deepEqual(m.shown, [], 'a no is kept, also for `foreman open`');
  fs.rmSync(memory());
  await go('', { SSH_CONNECTION: 'x' });
  assert.deepEqual(m.shown, [], 'a server gets no question');
  assert.doesNotMatch(m.said.at(-1), /To see your agents/);

  await go('');
  assert.ok(files.entry.check.some((f) => fs.existsSync(f)));
  assert.ok(files.login.check.every((f) => !fs.existsSync(f)), 'the entry alone: no second start at sign-in');
  assert.match(m.said.at(-1), /open "Metorite Foreman" from (the Start menu|the Applications folder of your home folder|your applications menu), or run: /);
  const text = files.entry.files.map((f) => fs.readFileSync(f.file, f.file.endsWith('.vbs') ? 'utf16le' : 'utf8')).join('\n') + JSON.stringify(links);
  assert.ok(text.includes(path.join(base, 'app', 'foreman.mjs')), 'the entry opens the installed program');
  assert.ok(!text.includes(STRAY));
  if (p === 'win32') { assert.equal(links.length, 2); for (const l of links) assert.ok(fs.readFileSync(l.FM_ICON).subarray(0, 4).equals(Buffer.from([0, 0, 1, 0])), 'a real icon file'); }

  const [kept, gone] = files.entry.check;
  if (gone) fs.rmSync(gone, { force: true });
  await go('n');
  assert.ok(fs.existsSync(kept) && !(gone && fs.existsSync(gone)), 'a link that a person deleted stays away');
  assert.deepEqual(m.shown, [], 'the second run renews the entry with no question');
  await uninstall({ ...o, env, run });
  assert.ok(files.remove.every((f) => !fs.existsSync(f)));
}));

for (const p of SYSTEMS) test(`G1 ${p}: the entry names the Node of the PATH, so an upgrade of Homebrew does not break it`, { skip, timeout: 60000 }, () => world(p, async ({ root, home, m, o }) => {
  const real = path.join(root, 'Cellar', '22.1.0', 'node'); // the upgrade deletes this one
  fs.mkdirSync(path.dirname(real), { recursive: true });
  fs.writeFileSync(real, '', { mode: 0o755 });
  const name = path.join(o.env.PATH, p === 'win32' ? 'node.exe' : 'node');
  fs.symlinkSync(real, name);
  const run = (cmd, args, opt) => (opt && opt.env && opt.env.FM_LNK ? { status: 0 } : o.run(cmd === real ? '/opt/n ode/node' : cmd, args, opt));
  const go = () => { m.lines = ['']; return install({ ...o, env: { ...o.env, DISPLAY: ':0', FOREMAN_SCREEN: undefined }, node: real, run, from: program(root) }); };
  const text = () => plan({ platform: p, home, env: o.env, node: 'n', foreman: 'f', run }).entry.files.map((f) => fs.readFileSync(f.file, f.file.endsWith('.vbs') ? 'utf16le' : 'utf8')).join('\n');
  await go();
  assert.ok(text().includes(name) && !text().includes(real), text());
  // A name in a folder where an agent works can change. Then the entry takes the real path.
  allowFolder(o.env.PATH);
  fs.rmSync(memory(), { force: true });
  assert.equal(lastingNode({ platform: p, env: o.env, node: real }), real);
}));

test('the screen still answers after an upgrade deleted the Node that started it', () => {
  const was = process.execPath;
  try { process.execPath = '/nowhere/22.1.0/node'; assert.equal(fromInstaller(), false); } finally { process.execPath = was; }
});

each('G1 an install stops a screen that runs, and starts the new one after the program and its command are there', async (p, { root, base, m, o }) => {
  const order = [];
  const at = path.join(base, 'app');
  const stopScreen = async () => { order.push(['stop', fs.existsSync(at)]); return true; };
  const startScreen = (/** @type {string} */ main) => { order.push(['start', main === path.join(at, 'foreman.mjs') && fs.existsSync(main), fs.readFileSync(path.join(at, 'command.txt'), 'utf8').trim()]); };
  const r = await install({ ...o, stopScreen, startScreen, from: program(root) });
  assert.deepEqual(order, [['stop', false], ['stop', true], ['start', true, r.command]], 'a press during the copy starts the old program, so the screen stops again');
  assert.match(r.command, /foreman/);
  order.length = 0;
  await assert.rejects(install({ ...o, stopScreen, startScreen, from: path.join(root, 'nothing') }));
  assert.deepEqual(order.map((x) => x[0]), ['stop', 'stop', 'start'], 'a failure brings the old screen back');
  order.length = 0;
  await install({ ...o, stopScreen: async () => false, startScreen, from: program(root) });
  assert.deepEqual(order, [], 'with no screen before, none starts');
  assert.doesNotMatch(m.said.join('\n'), /could not stop/);
  for (const first of [false, null]) {
    const answers = [first, true]; order.length = 0;
    await install({ ...o, stopScreen: async () => /** @type {any} */ (answers.shift()), startScreen, from: program(root) });
    assert.deepEqual(order.map((x) => x[0]), ['start'], 'the second stop ended an old screen');
    assert.doesNotMatch(m.said.join('\n'), /could not stop/);
  }
  order.length = 0;
  await install({ ...o, stopScreen: async () => null, startScreen, from: program(root) });
  assert.deepEqual(order, [], 'the old screen still has the port');
  assert.match(m.said.at(-1), /The Foreman screen gives no answer/, 'the last words, so the person sees it');
  assert.ok(m.said.at(-1).includes(`${r.command} screen --stop`), 'and knows what to run');
});

each('A6 uninstall removes the service, the entries, the tokens and the program, and keeps the copies of projects', async (p, { root, home, state, base, m, o }) => {
  await install({ ...o, from: program(root) });
  const desk = plan({ platform: p, home, env: o.env, node: 'n', foreman: 'f', run: () => ({ status: 0 }) }).remove;
  for (const f of desk) { fs.mkdirSync(path.dirname(f), { recursive: true }); fs.writeFileSync(f, 'x'); }
  let service;
  if (p === 'win32') { // a launcher whose watcher ended already
    service = [path.join(base, 'service', 'service-aaaaaaaa.vbs'), path.join(base, 'service', 'service-task.xml')];
    fs.mkdirSync(path.dirname(service[0]));
    for (const f of service) fs.writeFileSync(f, 'x');
    m.known = true;
  } else {
    service = installService({ ...o, node: path.join(root, 'node'), find: () => 'x' }).files;
    assert.ok(service[0].endsWith(p === 'linux' ? UNIT : `${LABEL}.plist`));
  }
  const copy = path.join(root, 'work-agents', 'abc');
  fs.mkdirSync(copy, { recursive: true });
  fs.writeFileSync(path.join(copy, 'mine.txt'), 'work');
  saveCopy(copy, { repo: root, task: 't', branch: 'b', ready: true });
  for (const n of ['app.new/foreman.mjs', 'update/state.json', 'update/update.json']) { fs.mkdirSync(path.dirname(path.join(base, n)), { recursive: true }); fs.writeFileSync(path.join(base, n), 'x'); } // §22.5 U17
  assert.ok(connectionInfo() && hasRunner() && m.known);

  let said = '';
  assert.equal(await uninstallCommand((d, t) => { said = t; }, { ...o, program: path.join(base, 'app') }), 0);
  assert.equal(m.known, false);
  for (const f of [...service, ...desk, base]) assert.ok(!fs.existsSync(f), f);
  assert.deepEqual([connectionInfo(), hasRunner()], [null, false]);
  assert.deepEqual(files(home).filter((f) => !f.startsWith(path.join('.metorite', 'foreman'))), [], 'nothing of ours stays outside the records');
  assert.equal(fs.readFileSync(path.join(copy, 'mine.txt'), 'utf8'), 'work');
  assert.ok(said.includes(copy) && said.includes(state), 'it names what stays');
  assert.doesNotMatch(said, /npm uninstall/);
  assert.doesNotMatch(said, /deploy keys/);
  assert.ok(m.sys.includes('screen'), 'the screen stops');
  assert.doesNotMatch(said, /could not stop/);
  fs.mkdirSync(path.join(state, 'keys'));
  await uninstallCommand((d, t) => { said = t; }, { ...o, stopScreen: async () => null, program: path.join(base, 'app') });
  assert.match(said, /Delete that folder if you do not need them\. It also holds the deploy keys of your private repositories\.$/);
  assert.ok(fs.existsSync(path.join(state, 'keys')));
  assert.match(said, /The Foreman screen gives no answer/);
});

test('uninstall from a checkout or an npm install never deletes that program, and says so', { skip }, () => world('linux', async ({ o }) => {
  let said = '';
  await uninstallCommand((d, t) => { said = t; }, o);
  assert.ok(fs.existsSync(FOREMAN));
  assert.match(said, /did not come from the install command.*npm uninstall -g metorite-foreman/);
}));

const job = (state, folder) => {
  const dir = path.join(state, 'jobs', 'aaaaaaaa');
  fs.mkdirSync(dir, { recursive: true });
  fs.writeFileSync(path.join(dir, 'job.json'), JSON.stringify({ id: 'aaaaaaaa', agent: 'claude', folder, status: 'running', turn: 1, startedAt: new Date().toISOString() }));
  fs.writeFileSync(path.join(dir, 'heartbeat.1'), '');
};

for (const p of ['linux', 'darwin', 'win32']) {
  test(`${p}: uninstall refuses when the service uses another Foreman home, and names it`, { skip }, () => world(p, async ({ root, home, base, m, o }) => {
    await install({ ...o, from: program(root) });
    // A path with a quote cannot go into a unit, so this home has the other signs.
    const dir = path.join(root, "ot'her & 100% <ho$me>");
    fs.mkdirSync(dir);
    if (p === 'win32') {
      fs.mkdirSync(path.join(base, 'service'));
      fs.writeFileSync(path.join(base, 'service', 'service-aaaaaaaa.vbs'), `\ufeff' x\r\nenv("FOREMAN_HOME") = "${dir}"\r\nenv("X") = own\r\n`, 'utf16le');
      m.known = true;
    } else installService({ ...o, node: path.join(root, 'node'), find: () => 'x', env: { ...o.env, FOREMAN_HOME: dir } });
    assert.equal(serviceHome(o), dir);
    const was = files(home);
    m.sys.length = 0;
    await assert.rejects(uninstall(o), (e) => e.message.includes(`The service uses the Foreman home "${dir}"`) && /Foreman removed nothing\. Set FOREMAN_HOME to/.test(e.message));
    assert.deepEqual(files(home), was);
    assert.equal(m.known, true);
    job(dir, root); // an agent of that home uses this program too
    await assert.rejects(uninstall(o), (e) => e.message.startsWith('Agents still work') && e.message.includes(`"${dir}"`));
    fs.rmSync(path.join(dir, 'jobs'), { recursive: true });
    const mine = process.env.FOREMAN_HOME;
    process.env.FOREMAN_HOME = dir; // what the sentence says
    try {
      saveConnection({ token: FIRST, email: 'a@example.com', machine: 'box' });
      let said = '';
      await uninstallCommand((d, t) => { said = t; }, o);
      assert.match(said, /^Removed from this machine: the service, one token, the program\./);
      assert.ok(said.includes(`A token stays in another Foreman home: ${mine}.`), said);
    } finally { process.env.FOREMAN_HOME = mine; }
    assert.ok(hasRunner(), 'and it does');
  }));
}

test('uninstall says only what it removed', { skip }, () => world('linux', async ({ root, state, o }) => {
  const said = async () => { let t = ''; await uninstallCommand((d, x) => { t = x; }, o); return t; };
  await install({ ...o, from: program(root) });
  for (const f of ['connection.json', 'connection-runner.json']) fs.rmSync(path.join(state, f)); // they went to another home, or a disconnect came first
  const none = await said();
  assert.match(none, /^Removed from this machine: the program\.\nNo token was in /);
  assert.ok(none.includes(state) && none.includes('another FOREMAN_HOME'));
  assert.doesNotMatch(none, /both tokens|one token|the service/);
  await install({ ...o, from: program(root) });
  installService({ ...o, node: path.join(root, 'node'), find: () => 'x' });
  assert.match(await said(), /^Removed from this machine: the service, both tokens, the program\.\nTo end a token itself, revoke it/);
  assert.match(await said(), /^Nothing of Metorite Foreman was set up here\./);
}));

test('uninstall waits for agents that work, and removes nothing', { skip }, () => world('linux', async ({ root, home, state, m, o }) => {
  await install({ ...o, from: program(root) });
  job(state, root);
  const was = files(home);
  m.sys.length = 0;
  await assert.rejects(uninstall(o), /Agents still work on this machine, so Foreman removed nothing/);
  assert.deepEqual(files(home), was);
  assert.deepEqual(m.sys, []);
}));

test('a service that does not stop keeps the tokens and the program, so the command can run again', { skip }, () => world('linux', async ({ root, base, m, o }) => {
  await install({ ...o, from: program(root) });
  installService({ ...o, node: path.join(root, 'node'), find: () => 'x' });
  const stuck = { ...o, run: (cmd, args, x) => (args.includes('disable') || args.includes('stop') ? { status: 1, stdout: '' } : o.run(cmd, args, x)) };
  await assert.rejects(uninstall(stuck), /did not stop the service/);
  assert.ok(connectionInfo() && hasRunner() && fs.existsSync(path.join(base, 'app', 'foreman.mjs')));
  await uninstall(o);
  assert.ok(!fs.existsSync(base));
}));

test('a test that gives no runner is refused, and foreman uninstall takes only --json', () => {
  const home = fs.mkdtempSync(path.join(os.tmpdir(), 'foreman-setup-'));
  try {
    const run = (...args) => spawnSync(process.execPath, [FOREMAN, ...args], { env: { ...process.env, HOME: home, USERPROFILE: home, FOREMAN_HOME: path.join(home, 's'), FOREMAN_TEST: '1' }, encoding: 'utf8', timeout: 30000 });
    assert.match(run('uninstall').stderr, /A test must give its own command runner/);
    assert.match(run('uninstall', '--json').stdout, /A test must give its own command runner/, 'it goes on to the uninstall');
    for (const more of [['x'], ['--dry-run'], ['--force'], ['--status'], ['-n'], ['--from', 'x'], ['--json', '--dry-run'], ['--json=1'], ['--']]) {
      const r = run('uninstall', ...more);
      assert.match(r.stdout + r.stderr, /Give nothing but --json with \\?"foreman uninstall\\?"\. Foreman removed nothing\./, more.join(' '));
      assert.equal(r.status, 1);
    }
  } finally { fs.rmSync(home, { recursive: true, force: true }); }
});

test('foreman update sends a Foreman of the install command back to that command', { skip }, () => world('linux', async ({ root, home, base, o }) => {
  await install({ ...o, from: program(root) });
  const r = spawnSync(process.execPath, [path.join(base, 'app', 'foreman.mjs'), 'update', '--from', root], { env: { ...process.env, HOME: home }, encoding: 'utf8', timeout: 30000 });
  assert.match(r.stderr, /To update it, run that install command again/);
}));
