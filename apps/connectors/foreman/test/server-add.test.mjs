// SRV-1a (task 7387, metorite_forge.md §23): `foreman server add`, `list` and `status`.
// A fake `ssh` stands on the PATH of the test, and it plays one server. No test uses a network or a real server.
// The texts for the server also run through a real bash here, with fake tools where they need one. A run on a real
// Linux with systemd is a trial by hand, because it needs root.
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { spawnSync } from 'node:child_process';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { gunzipSync } from 'node:zlib';
import { FOREMAN, WIN } from './helpers.mjs';
import { PERSON } from './forge-helpers.mjs';
import { Stopped } from '../src/connect.mjs';
import { saveConnection } from '../src/connection.mjs';
import { projectOf, reader, serverCommand, servers, sshArgs } from '../src/server.mjs';
import { BOOT, CLAUDE_FROM, CLAUDE_URL, NODE, command, pack, scripts, sources, word } from '../src/serverscript.mjs';

process.env.FOREMAN_TEST = '1';
const SRC = path.join(path.dirname(fileURLToPath(import.meta.url)), '..', 'src');
const CODE = `mbt_${'A'.repeat(43)}.mbt_${'B'.repeat(43)}.11111111-2222-4333-8444-555555555555`;
const ORG = '99999999-2222-4333-8444-555555555555';
const REPO = 'https://example.com/team/app.git';
const SCRIPTS = scripts();
const STEPS = ['setup', 'claude', 'install', 'allow'];

// ---- The fake server ----

/** The fake `ssh`: it records its call, plays the script by name on state.json, and answers with the facts of a real one. */
const FAKE = String.raw`
const fs = require('fs'), path = require('path');
const root = process.env.FAKE_SSH;
const args = process.argv.slice(2);
const at = args.indexOf('--');
const m = /^exec bash -c '([^']*)' ([A-Za-z0-9+\/=]+)((?: [A-Za-z0-9_-]+)*)$/.exec(args[at + 2] || '');
const names = JSON.parse(fs.readFileSync(path.join(root, 'names.json'), 'utf8'));
const name = m ? names[m[2]] : null;
const words = m ? m[3].trim().split(' ').map((w) => Buffer.from(w, 'base64url').toString('utf8')) : [];
fs.appendFileSync(path.join(root, 'calls.jsonl'), JSON.stringify({ name, target: args[at + 1], args, words, env: process.env }) + '\n');
if (!name) process.exit(99);
const file = path.join(root, 'state.json');
const s = JSON.parse(fs.readFileSync(file, 'utf8'));
const save = () => fs.writeFileSync(file, JSON.stringify(s));
const say = (t) => fs.writeSync(1, t);
const fact = (k, v) => say('\nFM1 ' + k + ' ' + Buffer.from(String(v)).toString('base64') + '\r\n');
const lost = (when) => { if (s.lose === when + ' ' + name) { delete s.lose; save(); process.exit(255); } };
lost('before');
if (s.noise) say(s.noise);
if (s.die && s.die[name]) { fact('os', 'ubuntu 24.04'); if (s.proxy) fact('proxy', 'yes'); fact(s.die[name].startsWith('u_') ? 'u_stop' : 'stop', s.die[name].replace(/^u_/, '')); process.exit(3); }
const [user, kind, value, repo] = words;
if (name === 'claude') { s.signedin = true; save(); }
if (name === 'install') {
  if (s.paste) fs.writeFileSync(path.join(root, 'pasted.txt'), fs.readFileSync(0, 'utf8'));
  s.installed = true; s.signin = true; s.starts = (s.starts || 0) + 1; save();
}
if (name === 'setup') { Object.assign(s, { user: true, home: '700', missing: '', node: 'v24.24.0', claude: true, linger: true }); if (kind === 'repo') s.clone = true; save(); }
if (name === 'allow') { const f = words[5]; if (!s.bound.includes(f)) s.bound.push(f); s.commands = words[6]; if (words[7] !== 'keep') s.remote = words[7] === 'yes'; save(); }
if (name !== 'claude' && name !== 'install') {
  fact('os', 'ubuntu 24.04'); fact('arch', 'x64');
  if (name === 'look' && s.sudo) { fact('sudo', 'password'); process.exit(0); }
  fact('sudo', 'ok'); fact('missing', s.missing + ' '); fact('user', s.user ? 'there' : 'new');
  if (s.user) {
    fact('home', s.home); if (s.linger) { fact('linger', 'yes'); fact('manager', 'yes'); }
    if (s.node) fact('u_node', s.node); if (s.claude) fact('u_claude', 'yes'); if (s.signedin) fact('u_signedin', 'yes');
    if (s.signin) { fact('u_signin', 'yes'); fact('u_email', s.email); fact('u_org', s.org); }
    if (s.installed) {
      fact('u_version', '0.1.0'); fact('u_remote', s.remote ? 'on' : 'off');
      fact('u_status', JSON.stringify({ connected: true, sync: true, on: true, watching: true, state: s.state, running: 1, maxRunning: 4 }));
      fact('u_service', JSON.stringify({ installed: true, running: true }));
      fact('u_allowed', JSON.stringify({ allowed: s.bound, commands: [], bindings: s.bound.map((folder) => ({ folder, organizationId: s.org })) }));
    }
    if (kind === 'repo' && s.clone) fact('u_folder', '/home/' + user + '/code/' + repo);
    if (kind === 'folder') fact('u_folder', value);
  }
}
lost('after');
`;
const NEW = { user: false, home: '', missing: 'git', node: '', claude: false, linger: false, signedin: false, signin: false, installed: false, bound: [], email: 'me@example.com', org: ORG, state: 'All is well.' };
const FULL = { ...NEW, user: true, home: '700', missing: '', node: 'v24.24.0', claude: true, linger: true, signedin: true, signin: true, installed: true, clone: true, bound: ['/home/agents/code/app'] };

/** One PC with its own Foreman home, and one fake server. @param {(w:any)=>any} body @param {any} [state] */
async function world(body, state = NEW) {
  const root = fs.realpathSync.native(fs.mkdtempSync(path.join(os.tmpdir(), 'foreman-server-')));
  const [home, bin] = ['home', 'bin'].map((n) => path.join(root, n));
  for (const d of [home, bin]) fs.mkdirSync(d);
  fs.writeFileSync(path.join(root, 'names.json'), JSON.stringify(Object.fromEntries(Object.entries(SCRIPTS).map(([k, v]) => [pack(v), k]))));
  fs.writeFileSync(path.join(root, 'state.json'), JSON.stringify(state));
  if (WIN) {
    fs.writeFileSync(path.join(bin, 'fake-ssh.cjs'), FAKE);
    fs.writeFileSync(path.join(bin, 'ssh.cmd'), '@ECHO off\r\nSET dp0=%~dp0\r\n"%dp0%\\fake-ssh.cjs" %*\r\n');
  } else fs.writeFileSync(path.join(bin, 'ssh'), `#!${process.execPath}\n${FAKE}`, { mode: 0o755 });
  const { PATH: _a, Path: _b, CLAUDECODE: _c, CODEX_SANDBOX: _d, CODEX_THREAD_ID: _e, GEMINI_CLI: _f, ...rest } = process.env;
  const env = { ...rest, PATH: bin, FAKE_SSH: root, FOREMAN_HOME: home, FOREMAN_TEST: '1' };
  const before = process.env.FOREMAN_HOME;
  process.env.FOREMAN_HOME = home;
  const w = {
    root, home, bin, env, shown: '', asked: /** @type {string[]} */ ([]),
    state: () => JSON.parse(fs.readFileSync(path.join(root, 'state.json'), 'utf8')),
    set: (/** @type {any} */ o) => fs.writeFileSync(path.join(root, 'state.json'), JSON.stringify({ ...w.state(), ...o })),
    calls: () => { try { return fs.readFileSync(path.join(root, 'calls.jsonl'), 'utf8').trim().split('\n').map((l) => JSON.parse(l)); } catch { return []; } },
    names: () => w.calls().map((c) => c.name),
    /** One command. `answers` holds the text for each question that has one of these words. */
    async run(/** @type {string[]} */ rest, /** @type {any} */ values = {}, /** @type {any} */ { answers = {}, ...o } = {}) {
      let data = null;
      let text = '';
      const code = await serverCommand(rest, values, (d, t) => { data = d; text = t; }, {
        env, tty: true, waitS: 0, say: (t) => { w.shown += `${t}\n`; }, write: (t) => { w.shown += t; },
        line: async (q) => { w.asked.push(q); const k = Object.keys(answers).find((x) => q.includes(x)); const a = k ? answers[k] : ''; if (a instanceof Error) throw a; return a; }, ...o,
      });
      return { code, data, text };
    },
    add: (/** @type {any} */ values = { repo: REPO }, /** @type {any} */ o = {}) => w.run(['add', 'root@vps'], values, { answers: YES, ...o }),
  };
  try { return await body(w); } finally {
    if (before === undefined) delete process.env.FOREMAN_HOME; else process.env.FOREMAN_HOME = before;
    fs.rmSync(root, { recursive: true, force: true, maxRetries: 5, retryDelay: 100 });
  }
}
const YES = { 'agree to all': 'y', 'other devices': 'y', 'run commands': 'y' };
const each = (/** @type {string} */ name, /** @type {(w:any)=>any} */ body, /** @type {any} */ state) => test(name, { timeout: 120000 }, () => world(body, state));
const cli = (/** @type {any} */ w, /** @type {string[]} */ args, /** @type {any} */ env = {}) => spawnSync(process.execPath, [FOREMAN, 'server', ...args], { env: { ...w.env, ...PERSON, ...env }, encoding: 'utf8', timeout: 60000, windowsHide: true, input: '' });

// ---- The target and the words ----

test('the target is host or user@host, and it stands after --', () => {
  for (const t of ['root@203.0.113.7', 'vps', 'my-host.example.com', 'ubuntu@my_alias']) {
    const a = sshArgs(t, 'x', true);
    assert.deepEqual(a.slice(-3), ['--', t, 'x']);
    assert.equal(a[0], '-t');
    assert.equal(sshArgs(t, 'x', false)[0], '-T');
  }
  for (const tty of [true, false]) assert.deepEqual(sshArgs('vps', 'x', tty), [tty ? '-t' : '-T', '-a', '-x', '-e', 'none', '-o', 'ConnectTimeout=30', '-o', 'ServerAliveInterval=15', '-o', 'ServerAliveCountMax=8', '-o', 'ClearAllForwardings=yes', '-o', 'RemoteCommand=none', '--', 'vps', 'x'], 'the server gets no display, no key, no forwarding and no command of the ssh settings');
  for (const t of ['-oProxyCommand=calc', 'root@-oProxyCommand=x', '-x@host', 'a b', 'host;ls', 'a@b@c', 'host$(ls)', 'host`ls`', 'a|b', 'a&b', "a'b", 'a"b', 'ssh://host', 'host:22', '../x', 'a\nb', '', '@host', 'x@', `h${'o'.repeat(300)}`]) assert.throws(() => sshArgs(t, 'x', true), /Give the server as host/, JSON.stringify(t));
});

each('a bad target, name, user or option never reaches ssh', async (w) => {
  for (const t of ['-oProxyCommand=x', 'a;b', 'a b']) await assert.rejects(w.run(['add', t], { repo: REPO }), /Give the server as host/);
  for (const user of ['-x', 'Root', 'root', 'a b', 'a$b', '1a', `a${'b'.repeat(40)}`]) await assert.rejects(w.add({ repo: REPO, user }), /after --user/, user);
  for (const name of ['-x', 'A', 'a b', 'a/b', '', 'a'.repeat(41)]) await assert.rejects(w.add({ repo: REPO, name }), /after --name/, name);
  await assert.rejects(w.add({ port: '22' }), /does not take --port\. Foreman changed nothing/);
  await assert.rejects(w.add({ repo: true }), /Give a value after --repo/);
  await assert.rejects(w.add({ repo: REPO, folder: '/srv/a' }), /not both/);
  for (const r of [[], ['add'], ['add', 'a', 'b'], ['status'], ['remove', 'a'], ['toString']]) await assert.rejects(w.run(r), /Run: foreman server add/);
  assert.deepEqual(w.calls(), []);
  assert.ok(!fs.existsSync(path.join(w.home, 'servers.json')));
});

test('a repository is https with no user, and a folder is a full path', () => {
  assert.deepEqual(projectOf(' https://example.com/team/app.git '), { kind: 'repo', value: REPO, name: 'app' });
  assert.deepEqual(projectOf('/srv/my app'), { kind: 'folder', value: '/srv/my app', name: 'none' });
  assert.equal(projectOf('~/app').kind, 'folder');
  for (const t of ['http://example.com/a.git', 'https://me:pw@example.com/a.git', 'https://me@example.com/a.git', 'git@example.com:a/b.git', 'ssh://example.com/a', 'file:///etc', 'ext::sh -c x', 'https://example.com', 'https://example.com/a b', 'https://example.com/$(ls)', 'https://example.com/a?token=1', 'https://example.com/..', 'https://example.com/-x']) assert.throws(() => projectOf(t), /https address of a public repository/, t);
  for (const t of ['app', '../a', '/', '~', '/a\u0007b', '/a\u202eb', '']) assert.throws(() => projectOf(t), /full path of a folder/, JSON.stringify(t));
  assert.throws(() => projectOf(CODE), /Revoke that machine/);
});

each('a free word goes only as base64url, and the call holds no option about the host key', async (w) => {
  const folder = `/srv/it's; $(touch x) \`id\` "q" é`;
  assert.equal((await w.add({ folder })).code, 0);
  assert.deepEqual(w.names(), ['look', 'setup', 'claude', 'look', 'install', 'look', 'allow']);
  for (const c of w.calls()) {
    assert.equal(c.args[c.args.length - 3], '--');
    assert.equal(c.target, 'root@vps');
    assert.match(c.args.at(-1), /^exec bash -c '[^'"]*' [A-Za-z0-9+/=]+( [A-Za-z0-9_-]+)*$/);
    assert.ok(!c.args.join(' ').includes('touch') && !/HostKey|KnownHosts/i.test(c.args.join(' ')));
    assert.ok(c.args.includes('-a'), 'the server gets no use of the keys of the PC');
  }
  assert.equal(w.calls().at(-1).words[5], folder);
  assert.deepEqual(w.calls().filter((c) => c.args[0] === '-t').map((c) => c.name), ['claude', 'install'], 'only a step of a person has a terminal');
});

// ---- An agent, and the setup code ----

each('an agent on the PC is refused before ssh starts, and it can still list and look', async (w) => {
  for (const k of ['CLAUDECODE', 'CODEX_SANDBOX', 'CODEX_THREAD_ID', 'GEMINI_CLI']) {
    await assert.rejects(w.add({ repo: REPO }, { env: { ...w.env, [k]: '1' } }), /A person must set up a server/);
    const r = cli(w, ['add', 'root@vps', '--repo', REPO], { [k]: '1' });
    assert.equal(r.status, 1);
    assert.match(r.stderr, /A person must set up a server/);
  }
  assert.deepEqual(w.calls(), []);
  assert.match(cli(w, ['add', 'root@vps'], {}).stderr, /Run this command in a terminal/);
  assert.deepEqual(w.calls(), []);
  assert.match(cli(w, ['list'], { CLAUDECODE: '1' }).stdout, /This PC knows no server/);
});

each('the code goes from the terminal to ssh alone', async (w) => {
  w.set({ paste: true });
  const line = `async (q) => /agree/.test(q) ? 'y' : ''`;
  const text = `import { serverCommand } from ${JSON.stringify(pathToFileURL(path.join(SRC, 'server.mjs')).href)};
    process.exitCode = await serverCommand(['add', 'root@vps'], { repo: ${JSON.stringify(REPO)} }, (d, t) => console.log(t), { tty: true, waitS: 0, line: ${line} });`;
  const r = spawnSync(process.execPath, ['--input-type=module', '-e', text], { env: { ...w.env, ...PERSON }, input: `${CODE}\n`, encoding: 'utf8', timeout: 60000, windowsHide: true });
  assert.equal(r.status, 0, r.stderr);
  assert.equal(fs.readFileSync(path.join(w.root, 'pasted.txt'), 'utf8').trim(), CODE, 'ssh read it itself');
  fs.rmSync(path.join(w.root, 'pasted.txt'));
  const files = fs.readdirSync(w.home, { withFileTypes: true }).filter((e) => e.isFile()).map((e) => fs.readFileSync(path.join(w.home, e.name), 'utf8')).join('');
  assert.ok(!/mbt_/.test(JSON.stringify(w.calls()) + files + r.stdout + r.stderr), 'no argument, environment, file or output holds it');
});

test('this program waits while a person types on the server', () => {
  const s = fs.readFileSync(path.join(SRC, 'server.mjs'), 'utf8');
  assert.match(s, /spawnSync\(program, \[[^\]]*\], \{ env: withoutTokens\(c\.env\), shell: false, stdio: 'inherit' \}\)/);
  assert.deepEqual([...s.matchAll(/hand\(c, target, scripts\(\)\.(\w+)/g)].map((m) => m[1]), ['claude', 'install']);
  assert.ok(!/scripts\(\)\.(claude|install)\b/.test(s.replace(/hand\(c, target, scripts\(\)\.\w+/g, '')), 'no other way to these two');
});

each('a code at a wrong place is refused and never repeated', async (w) => {
  for (const f of [() => w.run(['add', 'root@vps', CODE]), () => w.run([CODE]), () => w.add({ name: CODE }), () => w.add({}, { answers: { 'Which project': CODE } })]) {
    await assert.rejects(f, (e) => /Revoke that machine/.test(e.message) && !e.message.includes('mbt_'));
  }
  assert.ok(!w.shown.includes('mbt_') && w.names().every((n) => n === 'look'));
  // An environment value with a token does not go to ssh.
  await w.run(['add', 'root@vps'], { repo: REPO }, { env: { ...w.env, LEFT: CODE }, answers: {} }).catch(() => {});
  assert.ok(!JSON.stringify(w.calls()).includes('mbt_A'));
});

// ---- The questions ----

each('a no changes nothing', async (w) => {
  for (const a of ['', 'n', 'no', 'maybe', null, new Stopped()]) await assert.rejects(w.add({ repo: REPO }, { answers: { ...YES, 'agree to all': a } }), /Foreman changed nothing|You stopped/);
  await assert.rejects(w.add({}, { answers: { 'Which project': '' } }), /needs a project\. Foreman changed nothing/);
  assert.ok(w.names().every((n) => n === 'look'));
  assert.deepEqual(w.state(), NEW);
  assert.deepEqual(fs.readdirSync(w.home), []);
  for (const t of [`${NODE.base}/node-${NODE.version}-linux-x64.tar.gz`, CLAUDE_URL, CLAUDE_FROM, 'https://downloads.claude.ai', 'https://app.metorite.com/foreman/install.sh', 'https://app.metorite.com/foreman/bundle.json', 'Foreman then calls http', 'Linux user "agents"', 'mode 0700', 'Install git', 'enable-linger', REPO, '~/code/app']) assert.ok(w.shown.includes(t), t);
});

each('remoteControl and the command right are their own questions, and Enter is no', async (w) => {
  const r = await w.add({ repo: REPO }, { answers: { 'agree to all': 'y' } });
  assert.equal(r.code, 0);
  assert.deepEqual(w.calls().at(-1).words, ['agents', 'repo', REPO, 'app', '0', '/home/agents/code/app', 'no', 'no']);
  assert.equal(w.asked.length, 3);
  for (const [i, t] of [[0, /agree to all/], [1, /other devices/], [2, /run commands/]]) assert.match(w.asked[i], t);
});
each('a yes to each one gives each one', async (w) => {
  await w.add();
  assert.deepEqual([w.state().commands, w.state().remote], ['yes', true]);
});

each('a no after a yes that was saved turns the links off, and with no question the setting stays', async (w) => {
  w.set({ lose: 'before allow' });
  await assert.rejects(w.add(), /Run the same command again|run the same command again/);
  w.set({ remote: true }); // the first answer reached the server, or another person set it
  assert.equal((await w.add({ repo: REPO }, { answers: { ...YES, 'other devices': 'n' } })).code, 0);
  assert.equal(w.calls().at(-1).words[7], 'no');
  assert.equal(w.state().remote, false);
  // A folder is bound already, so the question does not come.
  w.set({ remote: true, bound: ['/srv/one'], installed: true, linger: false });
  const asked = w.asked.length;
  await w.add();
  assert.equal(w.calls().at(-1).words[7], 'keep');
  assert.ok(!w.asked.slice(asked).some((q) => /other devices/.test(q)));
  assert.equal(w.state().remote, true);
});

each('the plan warns of a user that exists, of a closed home and of a folder of a new user', async (w) => {
  const no = async (/** @type {any} */ v, /** @type {any} */ s) => { w.set({ ...NEW, ...s }); w.shown = ''; await assert.rejects(w.add(v, { answers: {} }), /did not agree/); return w.shown; };
  const old = await no({ repo: REPO }, { user: true, home: '755' });
  assert.match(old, /WARNING: The user "agents" is there already\. Agents get all its files, and each person who can sign in as "agents" can read your sign-ins\./);
  assert.match(old, /mode 0700\)\. A program of another user that reads files there, such as a web server, then stops working/);
  assert.ok(old.indexOf('WARNING') < old.indexOf('Foreman changes this'));
  const fresh = await no({ folder: '/srv/app' }, {});
  assert.match(fresh, /WARNING: The user "agents" is new, so it has no right to \/srv\/app yet\./);
  assert.ok(!/there already|web server/.test(fresh));
  assert.ok(!/WARNING/.test(await no({ repo: REPO }, {})));
  // After a stop, the next run does not warn of the user that Foreman made.
  w.set({ ...NEW, lose: 'after setup' });
  await assert.rejects(w.add(), /Run the same command again/i);
  w.shown = '';
  assert.equal((await w.add()).code, 0);
  assert.ok(!/WARNING/.test(w.shown), w.shown);
});

each('a person knows before the installer that server add does its last step', async (w) => {
  await w.add();
  const at = w.shown.indexOf('Do not run that command. Foreman does that step here after it.');
  assert.ok(at > w.shown.indexOf('The installer of Foreman runs now') && at < w.shown.indexOf('Foreman allows the folder'));
});

// ---- A stop, and a second run ----

for (const when of ['before', 'after']) for (const step of STEPS) {
  each(`a lost connection ${when} the step "${step}", then a second run, ends right`, async (w) => {
    w.set({ lose: `${when} ${step}` });
    await assert.rejects(w.add(), /Run the same command again|run the same command again/);
    assert.deepEqual(servers(), [{ name: 'vps', target: 'root@vps', user: 'agents', complete: false, made: true }]);
    const r = await w.add();
    assert.deepEqual([r.code, r.data.complete, r.data.left], [0, true, null]);
    assert.deepEqual(w.state(), { ...FULL, starts: 1, commands: 'yes', remote: true }, 'the same end as with no stop, and one installer');
    assert.equal(servers()[0].complete, true);
  });
}

each('a second run on a complete server only looks, asks nothing and writes nothing', async (w) => {
  assert.equal((await w.add()).code, 0);
  const stat = () => ['.', 'servers.json'].map((f) => fs.statSync(path.join(w.home, f)).mtimeMs);
  const [n, asked, was, state] = [w.names().length, w.asked.length, stat(), w.state()];
  const r = await w.add({ repo: REPO }, { answers: {} });
  assert.deepEqual([r.code, r.data.complete], [0, true]);
  assert.deepEqual(w.names().slice(n), ['look']);
  assert.equal(w.asked.length, asked);
  assert.deepEqual([stat(), w.state()], [was, state]);
});

each('a server with no good sync names the step that is left', async (w) => {
  w.set({ state: `\u001b[31mBroken ${CODE}\u001b[0m` });
  const r = await w.add();
  assert.deepEqual([r.code, r.data.complete], [1, false]);
  assert.match(r.text, /not complete\. One step is left: a good sync with Metorite\. The server says: Broken mbt_\[redacted\]/);
  assert.ok(!/\u001b/.test(r.text) && !r.text.includes('mbt_A'));
  assert.equal(servers()[0].complete, false);
});

// ---- The user of the server ----

each('a user of another person or organization is refused, and the same one goes on', async (w) => {
  await assert.rejects(w.add(), /cannot see for whom.*Foreman changed nothing/, 'this PC is not connected');
  const me = { token: `mbt_${'C'.repeat(43)}`, machine: 'pc' };
  for (const [email, organizationId] of [['you@example.com', ORG], ['me@example.com', ORG.replace(/9/g, '8')]]) {
    saveConnection({ ...me, email, organizationId });
    await assert.rejects(w.add(), /another person or another organization/);
  }
  assert.ok(w.names().every((n) => n === 'look') && !fs.existsSync(path.join(w.home, 'servers.json')));
  saveConnection({ ...me, email: 'Me@example.com', organizationId: ORG });
  assert.equal((await w.add()).code, 0);
}, { ...FULL, bound: [], clone: false });

each('a saved server of another person or organization is one question, one time', async (w) => {
  const me = { token: `mbt_${'C'.repeat(43)}`, machine: 'pc' };
  saveConnection({ ...me, email: 'me@example.com', organizationId: ORG.replace(/9/g, '8') });
  const right = { ...YES, 'sign-in of the server right': 'y' };
  const count = () => w.asked.filter((/** @type {string} */ q) => /sign-in of the server right/.test(q)).length;
  // The first run asks right after the installer, before a folder is allowed.
  await assert.rejects(w.add(), /^Error: The server is not complete\. To sign that user out, run on the server as "agents": foreman disconnect\. Then run the same command again, and give the right setup code\.$/, 'one line, because the command shows the first line of an error');
  assert.deepEqual([w.names().at(-1), w.names().includes('allow'), count()], ['look', false, 1]);
  for (const t of ['The server: me@example.com, organization 99999999-', 'This PC:    me@example.com, organization 88888888-']) assert.ok(w.shown.includes(t), w.shown);
  assert.deepEqual(servers(), [{ name: 'vps', target: 'root@vps', user: 'agents', complete: false, made: true }]);
  // The next run asks again. A yes stays, also when the run then stops.
  w.set({ lose: 'before allow' });
  await assert.rejects(w.add({ repo: REPO }, { answers: right }), /run the same command again/i);
  assert.equal(count(), 2);
  const r = await w.add();
  assert.deepEqual([r.code, r.data.complete, count()], [0, true, 2]);
  assert.equal((await w.add()).code, 0);
  assert.equal(count(), 2);
  // Another sign-in there is a new question, and a no takes "complete" away.
  w.set({ email: 'you@example.com' });
  await assert.rejects(w.add(), /foreman disconnect/);
  assert.equal(count(), 3);
  assert.equal(servers()[0].complete, false);
});

each('a PC with no sign-in goes on with its own server, and a strange email of a server is not shown', async (w) => {
  assert.equal((await w.add()).code, 0);
  assert.equal((await w.add()).code, 0);
  saveConnection({ token: `mbt_${'C'.repeat(43)}`, machine: 'pc', email: 'me@example.com', organizationId: ORG });
  w.set({ email: 'x@y.z\u001b[2J\nFM1' });
  assert.equal((await w.add()).code, 0);
  assert.ok(!w.shown.includes('x@y.z'));
});

each('whose server it is shows after the installer and at the end, also when nothing is wrong', async (w) => {
  const line = `Signed in to Metorite as me@example.com, organization ${ORG}.`;
  const r = await w.add();
  assert.ok(w.shown.indexOf(line) > w.shown.indexOf('The installer of Foreman runs now') && w.shown.indexOf(line) < w.shown.indexOf('Foreman allows the folder'), w.shown);
  assert.ok(r.text.includes(line) && (await w.add()).text.includes(line), 'a second run says it too');
  w.set({ org: 'strange\u001b[2J' });
  assert.match((await w.add()).text, /Signed in to Metorite as me@example\.com, organization not known\./);
});

each('with no sign-in on the PC, a saved yes is compared with the server', async (w) => {
  const file = path.join(w.home, 'connection.json');
  saveConnection({ token: `mbt_${'C'.repeat(43)}`, machine: 'pc', email: 'me@example.com', organizationId: ORG.replace(/9/g, '8') });
  const right = { ...YES, 'sign-in of the server right': 'y' };
  assert.equal((await w.add({ repo: REPO }, { answers: right })).code, 0);
  fs.rmSync(file);
  const count = () => w.asked.filter((/** @type {string} */ q) => /sign-in of the server right/.test(q)).length;
  assert.deepEqual([(await w.add()).code, count()], [0, 1], 'the same sign-in is no question');
  w.set({ org: ORG.replace(/9/g, '7') });
  await assert.rejects(w.add(), /foreman disconnect/);
  assert.match(w.shown, /another one than the one that you agreed to\.\n  The server: me@example\.com, organization 77777777-\S+\n  Before:     me@example\.com, organization 99999999-/);
  assert.equal((await w.add({ repo: REPO }, { answers: right })).code, 0);
  assert.deepEqual([(await w.add()).code, count()], [0, 3]);
});

each('links that a stop left off show at the end of the next run', async (w) => {
  await w.add();
  w.set({ remote: false }); // the connection ended between the folder and the links
  const r = await w.add();
  assert.equal(r.data.remoteControl, 'off');
  assert.match(r.text, /from your other devices: off\. To turn them on, run on the server as "agents": foreman config remoteControl on\n/);
  assert.match((await w.run(['status', 'vps'])).text, /from your other devices: off\./);
});

each('a failed download names the proxy of the server', async (w) => {
  for (const code of ['u_nodeget', 'u_claudeget', 'u_clone', 'u_disk']) {
    w.set({ die: { setup: code }, proxy: true });
    await assert.rejects(w.add(), (e) => /uses a proxy/.test(e.message) === (code !== 'u_disk'), code);
    w.set({ proxy: false });
    await assert.rejects(w.add(), (e) => !/proxy/.test(e.message), code);
  }
});

each('each stop of the server is one sentence, and an unknown one shows nothing of it', async (w) => {
  for (const [code, text] of [['usersudo', /can use sudo/], ['usergroup', /one more group/], ['os', /Ubuntu 22\.04, Ubuntu 24\.04 or Debian 12/], ['systemd', /systemd/], ['nosudo', /no sudo/], ['u_repotaken', /holds something else/], ['x\u001b[2J', /does not know/]]) {
    w.set({ die: { look: code } });
    await assert.rejects(w.add(), text);
  }
  assert.ok(!fs.existsSync(path.join(w.home, 'servers.json')));
});

each('a sudo with a password gets a terminal, and with none Foreman says so', async (w) => {
  w.set({ sudo: true });
  await assert.rejects(w.run(['add', 'root@vps'], { repo: REPO }, { tty: false }), /in a terminal/);
  assert.equal((await w.add()).code, 0);
  assert.deepEqual(w.calls().map((c) => `${c.name} ${c.args[0]}`), ['look -T', 'lookAsk -t', 'setup -t', 'claude -t', 'lookAsk -t', 'install -t', 'lookAsk -t', 'allow -t']);
  await assert.rejects(w.run(['status', 'vps'], {}, { tty: false }), /password for sudo/);
});

// ---- list and status ----

each('list and status say what is there, and status changes nothing', async (w) => {
  await w.add({ repo: REPO, name: 'my-box' });
  assert.equal((await w.run(['list'])).text, 'my-box  root@vps  user agents  complete');
  assert.deepEqual(JSON.parse(fs.readFileSync(path.join(w.home, 'servers.json'), 'utf8')), [{ name: 'my-box', target: 'root@vps', user: 'agents', complete: true, made: true }], 'five facts and no other');
  const n = w.calls().length;
  const s = await w.run(['status', 'my-box']);
  assert.deepEqual(s.data, { name: 'my-box', target: 'root@vps', user: 'agents', complete: true, version: '0.1.0', running: 1, maxRunning: 4, left: null, email: 'me@example.com', org: ORG, remoteControl: 'on' });
  assert.deepEqual(w.names().slice(n), ['look']);
  w.set({ signedin: false });
  assert.match((await w.run(['status', 'my-box'])).text, /my-box: not complete[\s\S]*Jobs: 1 of 4\nSigned in to Metorite as me@example\.com, organization 99999999-\S+\.\nLinks [^\n]*: on\.[^\n]*\nOne step is left: the sign-in to Claude Code\./);
  await assert.rejects(w.run(['status', 'other']), /knows no server with that name/);
  await assert.rejects(w.add({ repo: REPO, name: 'two' }), /knows that server as "my-box"/);
  await assert.rejects(w.run(['add', 'root@else'], { repo: REPO, name: 'my-box' }), /another server with the name/);
});

each('a changed file gives no bad target to ssh', async (w) => {
  fs.writeFileSync(path.join(w.home, 'servers.json'), JSON.stringify([{ name: 'a', target: '-oProxyCommand=x', user: 'agents' }, { name: 'b', target: 'ok', user: '-x' }, null, { name: 'c', target: 'ok', user: 'agents' }]));
  assert.deepEqual(servers().map((s) => s.name), ['c']);
  await assert.rejects(w.run(['status', 'a']), /knows no server/);
  assert.deepEqual(w.calls(), []);
});

// ---- The text from the server ----

test('a text of the server loses its control characters and its tokens, in whatever parts it comes', async () => {
  let out = '';
  const r = reader((t) => { out += t; });
  const all = Buffer.from(`\u001b[2J\u001b]0;title\u0007Hello \u0007there\u202e\r\nkey ${CODE}\nFM1 user ${Buffer.from('new').toString('base64')}\r\nFM1 bad key x\nask me: `, 'utf8');
  for (const b of all) r.add(Buffer.from([b]));
  assert.ok(!out.includes('ask me'));
  await new Promise((f) => { setTimeout(f, 600); });
  assert.ok(out.endsWith('ask me: '), 'a question with no line end shows');
  r.end();
  assert.equal(out.split('\n')[0].replace(/\s+/g, ' ').trim(), 'Hello there');
  assert.ok(!/[\u0000-\u0009\u000b-\u001f\u202e]/.test(out) && !/mbt_[AB]/.test(out), JSON.stringify(out));
  assert.deepEqual([...r.facts], [['user', 'new']]);
  assert.equal(reader(() => {}).add(Buffer.alloc(5 * 1024 * 1024)), false, 'a server cannot fill the memory of the PC');
});

test('the end of a long line is no fact, and a hostile text takes no time', async () => {
  const wait = () => new Promise((f) => { setTimeout(f, 500); });
  const r = reader(() => {});
  r.add(Buffer.from('a long line of the ordinary user '));
  await wait(); // the network can stop at any byte
  r.add(Buffer.from('FM1 user YQ==\nFM1 os YQ==\n'));
  assert.deepEqual([...r.facts], [['os', 'a']]);
  let out = '';
  const slow = reader((t) => { out += t; });
  slow.add(Buffer.from(`${'mbt_'.repeat(100000)}!`));
  const from = process.cpuUsage().user;
  await wait();
  slow.end();
  assert.ok(process.cpuUsage().user - from < 1e6, 'the old pattern took some seconds here');
  assert.ok(out.length > 0 && !out.includes('mbt_mbt'));
});

each('a noise before the facts changes nothing, and a server that answers with noise alone is refused', async (w) => {
  w.set({ noise: `Welcome!\u001b[31m\nFM1 user !!\n` });
  await w.run(['add', 'root@vps'], { repo: REPO }, { answers: {} }).catch((e) => assert.match(e.message, /did not agree/));
  assert.ok(w.shown.includes('Welcome!') && !w.shown.includes('\u001b'));
  w.set({ sudo: false });
  fs.writeFileSync(path.join(w.root, 'names.json'), '{}');
  await assert.rejects(w.add(), /did not run the look of Foreman/);
});

// ---- The scripts, with a real bash ----

const BASH = WIN ? ['C:\\Program Files\\Git\\usr\\bin\\bash.exe'].find((p) => fs.existsSync(p)) : 'bash';
const noBash = BASH ? false : 'Git Bash is not on this PC';
/** Run a text with bash, and fake tools first on its PATH. @param {string} text @param {{dir?:string,home?:string}} [o] */
function bash(text, { dir, home } = {}) {
  const front = dir ? `export PATH="$(${WIN ? `cygpath '${dir}'` : `echo '${dir}'`}):$PATH"; ` : '';
  const { BASH_ENV: _x, ...env } = process.env;
  return spawnSync(/** @type {string} */ (BASH), ['-c', front + text], { encoding: 'utf8', timeout: 60000, windowsHide: true, env: { ...env, PATH: WIN ? '/usr/bin' : '/usr/bin:/bin', ...(home ? { HOME: home.replace(/\\/g, '/') } : {}) } });
}
/** The folder of fake tools. @param {Record<string,string>} tools @param {(dir:string,root:string)=>void} body */
function withTools(tools, body) {
  const root = fs.realpathSync.native(fs.mkdtempSync(path.join(os.tmpdir(), 'foreman-tools-')));
  try {
    const dir = path.join(root, 'bin');
    fs.mkdirSync(dir);
    for (const [n, t] of Object.entries(tools)) fs.writeFileSync(path.join(dir, n), `#!/bin/bash\n${t}\n`, { mode: 0o755 });
    body(dir, root);
  } finally { fs.rmSync(root, { recursive: true, force: true, maxRetries: 5, retryDelay: 100 }); }
}
const facts = (/** @type {string} */ out) => Object.fromEntries([...out.matchAll(/^FM1 (\S+) (\S*)$/gm)].map((m) => [m[1], Buffer.from(m[2], 'base64').toString('utf8')]));
/** The texts inside a script that run as the ordinary user. */
const inner = (/** @type {string} */ s) => [...s.matchAll(/"\$BOOT" ([A-Za-z0-9+/=]{100,})/g)].map((m) => gunzipSync(Buffer.from(m[1], 'base64')).toString('utf8'));

test('each script is right for bash -n, plain ASCII, and short enough for each ssh', { skip: noBash }, () => {
  for (const [name, text] of Object.entries(SCRIPTS)) {
    const parts = [text, ...inner(text)];
    assert.equal(parts.length, 2, name);
    for (const t of parts) {
      const r = spawnSync(/** @type {string} */ (BASH), ['-n'], { input: t, encoding: 'utf8', timeout: 30000, windowsHide: true });
      assert.deepEqual([r.status, r.stderr], [0, ''], name);
      assert.ok(!/[^\n\x20-\x7e]|\$\{|undefined|\[object/.test(t), name);
      assert.ok(!/\bsu -|sudo -[is]\b|StrictHostKey|mbt_/.test(t), name);
    }
    // The ssh of Git for Windows cuts a command after 8186 characters, and it says nothing. `command` refuses 8000.
    assert.ok(command(text, ['u'.repeat(32), 'folder', 'x'.repeat(1000), 'none', '100']).length < 8000, name);
  }
});

test('each free word arrives as it was, through the login shell and through a second bash', { skip: noBash }, () => {
  const words = ['a', 'ab', 'abc', 'abcd', `it's "q" $(id) \`id\` \\ ; & | > * ? ~ #!`, 'https://example.com/~x/?', '-rf', 'folder é 日本', 'x'.repeat(900)];
  const start = SCRIPTS.look.slice(0, SCRIPTS.look.indexOf('export LC_ALL=C'));
  const text = `${start}exec bash -c "$BOOT" ${pack(`${start}for w in "$@"; do dec "$w"; fact w "$D"; done`)} "$@"\n`;
  const got = (/** @type {string[]} */ list) => { const r = bash(command(text, list)); assert.equal(r.status, 0, r.stderr); return [...r.stdout.matchAll(/^FM1 w (\S*)$/gm)].map((m) => Buffer.from(m[1], 'base64').toString('utf8')); };
  assert.deepEqual(got(words), words);
  for (const bad of ['a;b', '', 'YQpi', 'YQ==']) { // `YQpi` holds a line end
    const r = bash(`exec bash -c '${BOOT}' ${pack(`${start}dec "$1"; fact w "$D"`)} '${bad}'`);
    assert.deepEqual([r.status, facts(r.stdout)], [3, { stop: 'word' }], JSON.stringify(bad));
  }
  assert.throws(() => command('x', ['x'.repeat(7000)]), /too long/);
  for (const bad of ['', 'a\nb', 'a\u0000']) assert.throws(() => word(bad));
});

/** The check of the user, cut out of the real script, with fake tools of the system. */
const CHECK = `${SCRIPTS.setup.slice(0, SCRIPTS.setup.indexOf('exec 2>&1'))}${SCRIPTS.setup.slice(SCRIPTS.setup.indexOf('dec "$1"; U=$D; shift'), SCRIPTS.setup.indexOf('exec 9>'))}find_user || die none\ncheck_user\nfact user ok\n`;
test('the ordinary user cannot answer for root, also not behind a carriage return', { skip: noBash }, () => {
  const line = SCRIPTS.look.split('\n').find((l) => l.startsWith('own_facts()'));
  const r = bash(`${line}\nprintf 'FM1 user YQ==\\nx\\rFM1 user YQ==\\nFM1 u_node YQ==\\nhello\\n' | own_facts`);
  const got = reader(() => {});
  got.add(Buffer.from(r.stdout));
  got.end();
  assert.deepEqual([...got.facts], [['u_node', 'a']], r.stderr);
});

test('a user that can use sudo, or that is in one more group, never runs agents', { skip: noBash }, () => {
  /** @param {{uid?:string,gid?:string,first?:string,groups?:string,sudo?:string}} o */
  const check = ({ uid = '1001', gid = '1001', first = 'agents', groups = 'agents', sudo = 'User agents is not allowed to run sudo on vps.' }) => {
    let stop;
    withTools({
      getent: `[ "$1 $2" = 'passwd agents' ] && echo "agents:x:${uid}:${gid}::$FAKE_HOME:/bin/bash"`,
      id: `case "$1" in -g) echo ${gid} ;; -gn) echo '${first}' ;; -Gn) echo '${groups}' ;; esac`,
      sudo: `[ "$*" = '-n -l -U agents' ] && echo '${sudo}'`,
      stat: `echo ${uid}`,
    }, (dir, root) => {
      const r = bash(`export FAKE_HOME="$(${WIN ? `cygpath '${root}'` : `echo '${root}'`})"; ${command(CHECK, ['agents'])}`, { dir });
      stop = facts(r.stdout).stop ?? facts(r.stdout).user;
    });
    return stop;
  };
  assert.equal(check({}), 'ok');
  assert.equal(check({ groups: 'agents users' }), 'ok');
  for (const g of ['sudo', 'docker']) assert.equal(check({ groups: `agents ${g}` }), 'usergroup', g);
  assert.equal(check({ first: 'docker', groups: 'docker' }), 'usergroup', 'the first group counts too');
  assert.equal(check({ first: 'users', gid: '100', groups: 'users' }), 'ok');
  assert.equal(check({ sudo: 'User agents may run the following commands on vps: (ALL) NOPASSWD: ALL' }), 'usersudo');
  assert.equal(check({ sudo: '' }), 'usersudo', 'no answer is no proof');
  for (const user of ['Root', '-x', 'a b', '1a', 'a$b', 'a'.repeat(33)]) assert.deepEqual([bash(command(CHECK, [user]))].map((r) => [r.status, facts(r.stdout)]), [[3, { stop: 'word' }]], user);
  for (const o of [{ uid: '33' }, { uid: '65534' }, { gid: '0' }]) assert.equal(check(o), 'usersystem', JSON.stringify(o));
});

/** The part of the setup for root, with fake tools and with the folders of the system in `root`. @param {string} body @param {string} root */
const asRoot = (body, root) => {
  const s = SCRIPTS.setup;
  const at = WIN ? `$(cygpath '${root}')` : root;
  const text = `${s.slice(0, s.indexOf('export LC_ALL=C'))}export LC_ALL=C\n${s.slice(s.indexOf('find_user() {'), s.indexOf('exec 9>'))}ROOT=${at.startsWith('$') ? `"${at}"` : `'${at}'`}; U=agents; N=1001; H="$ROOT/home"\n${body}`;
  return bash(text, { dir: path.join(root, 'bin') });
};
const SWITCH = { setsid: '[ "$1" = -w ] || exit 9; echo own session >>"$0.log"; shift; exec "$@"', runuser: '[ "$1 $2 $3" = "-u agents --" ] || exit 9; shift 3; exec "$@"' };
const hostile = `printf 'x\\nFM1 user YQ==\\nFM1 arch YQ==\\n'; (sleep 0.2; printf '\\nFM1 home YQ==\\n') &\nexit 0`;

test('the output of a user program goes through own_facts, and it reads nothing of the terminal', { skip: noBash }, () => {
  withTools(SWITCH, (_dir, root) => {
    fs.mkdirSync(path.join(root, 'home'));
    for (const name of ['look', 'setup', 'allow']) {
      const s = SCRIPTS[name];
      const tail = s.slice(s.indexOf('set -o pipefail'));
      assert.match(tail, /^set -o pipefail\napart bash -c "\$BOOT" [A-Za-z0-9+\/=]+ "\$@" 2>&1 \| own_facts\nexit \$\?\n$/, name);
      const text = tail.replace(/"\$BOOT" \S+/, `"$BOOT" ${pack(`IFS= read -r l; printf 'read:%s.\\nFM1 user YQ==\\nFM1 u_node YQ==\\n' "$l"; exit 7`)}`);
      const r = asRoot(`exec < <(echo password)\n${text}`, root);
      assert.deepEqual([r.status, facts(r.stdout)], [7, { u_node: 'a' }], name + r.stdout + r.stderr);
      assert.match(r.stdout, /read:\./, 'the program found no input');
      const own = path.join(root, 'bin', 'setsid.log');
      assert.ok(fs.existsSync(own), 'it has its own session, so it cannot open the terminal');
      fs.rmSync(own);
    }
  });
  // Each call of `apart` is one of the known ones. A new one must name where its output goes.
  const calls = SCRIPTS.setup.split('\n').filter((l) => /\bapart /.test(l)).map((l) => l.trim().replace(/[A-Za-z0-9+/=]{100,}/, 'TEXT'));
  assert.deepEqual(calls, ['manager() { apart /usr/bin/timeout 5 /usr/bin/systemctl --user show --property=Version >/dev/null 2>&1; }', 'apart /bin/chmod 0700 "$H" >/dev/null 2>&1', 'apart bash -c "$BOOT" TEXT "$@" 2>&1 | own_facts']);
});

test('a hostile chmod of an existing user gives no fact of root, and root checks the mode again', { skip: noBash }, () => {
  const s = SCRIPTS.setup;
  const from = s.indexOf('\ncheck_user\n', s.indexOf('exec 9>')) + '\ncheck_user\n'.length;
  const step = s.slice(from, s.indexOf('if [ -n "$M" ]', from));
  assert.match(step, /chmod/);
  for (const [after, stop] of [['755', 'userhome'], ['700', undefined]]) {
    withTools({ ...SWITCH, stat: `if [ -e "$0.second" ]; then echo ${after}; else : >"$0.second"; echo 755; fi` }, (_dir, root) => {
      const own = path.join(root, 'home', '.local', 'bin');
      fs.mkdirSync(own, { recursive: true });
      fs.writeFileSync(path.join(own, 'chmod'), `#!/bin/bash\n${hostile}\n`, { mode: 0o755 });
      const r = asRoot(`${step.replace(/^missing\n/m, '')}sleep 1\nfact end ok\n`, root);
      const got = facts(r.stdout);
      assert.deepEqual(got, stop ? { stop } : { end: 'ok' }, r.stdout + r.stderr);
    });
  }
});

test('apt removes no package, and packages that wait stop Foreman before any change', { skip: noBash }, () => {
  const all = SCRIPTS.setup;
  const step = all.slice(all.indexOf('exec 9>'), all.indexOf('if ! linger'));
  /** @param {string} status @param {string|null} update @param {number} [lock] */
  const run = (status, update, lock = 0) => {
    let got;
    withTools({ ...SWITCH, flock: `echo "$*" >"$ROOT/lock.txt"; exit ${lock}`, sleep: 'exit 0', getent: 'echo "agents:x:1001:1001::$FAKE_HOME:/bin/bash"', id: 'case "$1" in -g) echo 1001 ;; *) echo agents ;; esac', sudo: 'echo "User agents is not allowed to run sudo on vps."', stat: '[ "$2" = %u ] && echo 1001 || echo 700', 'apt-get': 'echo "apt $*" >>"$0.log"', dpkg: 'echo "dpkg $*" >>"$0.log"', useradd: 'echo useradd >>"$0.log"' }, (dir, root) => {
      fs.mkdirSync(path.join(root, 'home'));
      fs.mkdirSync(path.join(root, 'dpkg', 'updates'), { recursive: true });
      fs.writeFileSync(path.join(root, 'dpkg', 'status'), `Package: other\nStatus: ${status}\n`);
      if (update) fs.writeFileSync(path.join(root, 'dpkg', 'updates', update), '');
      const text = step.replace('/run/metorite-foreman-setup.lock', '"$ROOT/lock"').replaceAll('/var/lib/dpkg', '"$ROOT"/dpkg').replaceAll('/proc/[0-9]*/comm', '"$ROOT"/none');
      const r = asRoot(`export FAKE_HOME="$H" ROOT; missing() { M=' git'; }\n${text}fact end ok\n`, root);
      const log = fs.readdirSync(dir).filter((f) => f.endsWith('.log') && f !== 'setsid.log').map((f) => fs.readFileSync(path.join(dir, f), 'utf8')).join('');
      got = { ...facts(r.stdout), log, lock: fs.readFileSync(path.join(root, 'lock.txt'), 'utf8').trim(), err: r.stderr };
    });
    return /** @type {any} */ (got);
  };
  const good = run('install ok installed', null);
  assert.equal(good.end, 'ok', JSON.stringify(good));
  assert.equal(good.lock, '-w 900 9');
  const busy = run('install ok installed', null, 1);
  assert.deepEqual([busy.stop, busy.log], ['busy', ''], 'two set-ups never run together');
  assert.match(good.log, /install --no-remove --no-install-recommends git/);
  assert.ok(!good.log.includes('dpkg '));
  for (const s of ['install ok unpacked', 'install ok half-configured', 'install reinstreq half-installed', 'install ok triggers-pending']) assert.deepEqual([run(s, null).stop, run(s, null).log], ['dpkg', ''], s);
  assert.deepEqual([run('install ok installed', '0001').stop, run('install ok installed', '0001').log], ['dpkg', '']);
  assert.ok(!/dpkg --configure/.test(all));
});

test('the server sees its proxy in each usual place, and a bypass list is no proxy', { skip: noBash }, () => {
  /** @param {string} file @param {string} [apt] @param {string} [env] */
  const has = (file, apt = '', env = '') => {
    let yes;
    withTools({ 'apt-config': `echo '${apt}'` }, (_dir, root) => {
      fs.writeFileSync(path.join(root, 'environment'), `${file}\n`);
      const line = /** @type {string} */ (SCRIPTS.setup.split('\n').find((l) => l.startsWith('proxied()'))).replace('/etc/environment /etc/profile.d/*.sh', '"$ROOT/environment"');
      yes = asRoot(`unset http_proxy https_proxy all_proxy HTTP_PROXY HTTPS_PROXY ALL_PROXY; ${env}\n${line}\nif proxied; then fact p yes; fi`, root).stdout.includes('FM1 p ');
    });
    return yes;
  };
  assert.deepEqual([has('PATH=/bin'), has('no_proxy=localhost'), has('# https_proxy=http://p:1'), has('', 'Acquire::http::Proxy "";')], [false, false, false, false]);
  assert.deepEqual([has('https_proxy=http://p:1'), has('export HTTP_PROXY="http://p:1"'), has('', 'Acquire::http::Proxy "http://p:1";'), has('', '', 'export ALL_PROXY=x')], [true, true, true, true]);
  assert.match(SCRIPTS.setup, /\nif proxied; then fact proxy yes; fi\n/);
});

test('the links: a no goes off before the folder, a yes goes on after it, and keep does nothing', { skip: noBash }, () => {
  const text = inner(SCRIPTS.allow)[0];
  /** @param {string} word @param {string} [fails] */
  const run = (word, fails = '-') => {
    let got;
    withTools({ timeout: 'shift; exec "$@"', node: `echo "$2 $3 $4" >>"$HOME/log.txt"; [ "$2 $4" != '${fails}' ]` }, (dir, root) => {
      const r = bash(command(text, ['none', 'none', 'none', '0', '/srv/a', 'no', word]), { dir, home: root });
      const log = fs.existsSync(path.join(root, 'log.txt')) ? fs.readFileSync(path.join(root, 'log.txt'), 'utf8').split('\n').filter((l) => /^(config \w|allow \/)/.test(l)) : [];
      got = [facts(r.stdout).u_stop, ...log];
    });
    return got;
  };
  const allow = 'allow /srv/a --project';
  assert.deepEqual(run('no'), [undefined, 'config remoteControl off', allow]);
  assert.deepEqual(run('yes'), [undefined, allow, 'config remoteControl on']);
  assert.deepEqual(run('keep'), [undefined, allow]);
  assert.deepEqual(run('yes', 'allow --project'), ['allow', allow], 'with no folder, nothing is on');
  assert.deepEqual(run('yes', 'config on'), ['remote', allow, 'config remoteControl on']);
  assert.deepEqual(run('x'), ['word']);
  for (const [say, state] of [['remoteControl true', 'on'], ['remoteControl false', 'off'], ['', undefined]]) {
    withTools({ timeout: 'shift; exec "$@"', node: `[ "$1" = --version ] && echo v24.24.0; [ "$2 $3" = 'config ' ] && echo 'maxRunning 4' && echo '${say}'; exit 0` }, (dir, root) => {
      const app = path.join(root, '.local', 'share', 'metorite-foreman', 'app');
      fs.mkdirSync(app, { recursive: true });
      for (const n of ['foreman.mjs', 'package.json']) fs.writeFileSync(path.join(app, n), '');
      for (const [t, more] of [[text, ['/srv/a', 'no', 'keep']], [inner(SCRIPTS.look)[0], []]]) assert.equal(facts(bash(command(t, ['none', 'none', 'none', '0', ...more]), { dir, home: root }).stdout).u_remote, state);
    });
  }
});

test('a Node folder with its own program stays, and a foreign link of node is never replaced', { skip: noBash }, () => {
  const text = inner(SCRIPTS.setup)[0];
  const tools = { uname: 'echo x86_64', timeout: 'shift; exec "$@"', claude: 'echo "{}"', curl: 'echo "$*" >>"$HOME/curl.txt"; exit 1', readlink: 'sed "s|^HOME|$HOME|" "$HOME/link.txt"' };
  const words = ['none', 'none', 'none', '0'];
  withTools({ ...tools, node: '[ -e "$HOME/.local/bin/npx" ] || exit 1; echo v24.24.0' }, (dir, root) => {
    const own = path.join(root, '.local', 'lib', `node-${NODE.version}`, 'bin');
    fs.mkdirSync(own, { recursive: true });
    for (const n of ['node', 'npm', 'npx']) fs.writeFileSync(path.join(own, n), 'mine');
    const r = bash(command(text, words), { dir, home: root });
    assert.equal(facts(r.stdout).u_node, 'v24.24.0', r.stdout + r.stderr);
    assert.equal(fs.readFileSync(path.join(own, 'node'), 'utf8'), 'mine');
    assert.ok(!fs.existsSync(path.join(root, 'curl.txt')), 'no download');
  });
  withTools({ ...tools, node: 'exit 1' }, (dir, root) => {
    const bin = path.join(root, '.local', 'bin');
    fs.mkdirSync(bin, { recursive: true });
    fs.writeFileSync(path.join(bin, 'npm'), 'theirs');
    fs.writeFileSync(path.join(root, 'link.txt'), '/opt/node/bin/npm');
    for (const t of [text, inner(SCRIPTS.look)[0]]) assert.equal(facts(bash(command(t, words), { dir, home: root }).stdout).u_stop, 'nodetaken');
    assert.equal(fs.readFileSync(path.join(bin, 'npm'), 'utf8'), 'theirs');
    for (const v of ['v22.1.0', NODE.version]) {
      fs.writeFileSync(path.join(root, 'link.txt'), `HOME/.local/lib/node-${v}/bin/npm`);
      assert.equal(facts(bash(command(inner(SCRIPTS.look)[0], words), { dir, home: root }).stdout).u_stop, undefined, 'a link of Foreman, also of an older one, is no foreign one');
    }
    bash(command(text, words), { dir, home: root });
    assert.match(fs.readFileSync(path.join(root, 'curl.txt'), 'utf8'), /--proto =https --proto-redir =https/);
  });
  withTools({ ...tools, node: 'echo v24.24.0', claude: 'exit 1' }, (dir, root) => {
    // A file that nobody can run is no Claude Code.
    fs.writeFileSync(path.join(dir, 'claude'), 'text');
    fs.chmodSync(path.join(dir, 'claude'), 0o644);
    assert.equal(facts(bash(command(text, words), { dir, home: root }).stdout).u_stop, 'claudeget');
    assert.match(fs.readFileSync(path.join(root, 'curl.txt'), 'utf8'), /--proto =https --proto-redir =https .*https:\/\/claude\.ai\/install\.sh/);
  });
});

test('an empty node file is no Node, and the sentence names the folder', { skip: noBash }, () => {
  withTools({ uname: 'echo x86_64', timeout: 'shift; exec "$@"', claude: 'echo "{}"', curl: 'exit 1', node: '' }, (dir, root) => {
    const own = path.join(root, '.local', 'lib', `node-${NODE.version}`, 'bin');
    fs.mkdirSync(own, { recursive: true });
    for (const n of ['node', 'npm', 'npx']) fs.writeFileSync(path.join(own, n), '');
    assert.equal(facts(bash(command(inner(SCRIPTS.setup)[0], ['none', 'none', 'none', '0']), { dir, home: root }).stdout).u_stop, 'noderun');
  });
});
test('a Node that gives no answer in time is a busy server, and nothing is installed or named for deletion', { skip: noBash }, () => {
  for (const s of [SCRIPTS.look, SCRIPTS.setup]) {
    withTools({ uname: 'echo x86_64', timeout: '[ "$2" != node ] || exit 124; shift; exec "$@"', claude: 'echo "{}"', curl: 'echo x >"$HOME/curl.txt"; exit 1', node: 'exit 0' }, (dir, root) => {
      assert.equal(facts(bash(command(inner(s)[0], ['none', 'none', 'none', '0']), { dir, home: root }).stdout).u_stop, 'nodeslow');
      assert.ok(!fs.existsSync(path.join(root, 'curl.txt')));
    });
  }
});
each('a busy server is one to try later', async (w) => {
  w.set({ die: { setup: 'u_nodeslow' } });
  await assert.rejects(w.add(), /very busy\. Delete nothing there\. Try again later/);
});
each('a Node that does not run names its folder', async (w) => {
  w.set({ die: { setup: 'u_noderun' } });
  await assert.rejects(w.add(), new RegExp(`delete the folder ~/\\.local/lib/node-${NODE.version.replace(/\./g, '\\.')} of that user`));
});

test('a Node with a wrong sum is not installed, and a clone gets its address after --', { skip: noBash }, () => {
  const text = inner(SCRIPTS.setup)[0];
  const words = ['repo', REPO, 'app', '0'];
  const tools = { uname: 'echo x86_64', curl: 'while [ "$#" -gt 0 ]; do [ "$1" = -o ] && echo wrong >"$2"; shift; done', claude: 'echo "{}"', timeout: 'shift; exec "$@"' };
  withTools({ ...tools, node: 'exit 1' }, (dir, root) => {
    const r = bash(command(text, words), { dir, home: root });
    assert.equal(facts(r.stdout).u_stop, 'nodesum', r.stdout + r.stderr);
    assert.deepEqual(fs.readdirSync(root).sort(), ['bin'], 'nothing stays');
  });
  withTools({ ...tools, node: '[ "$1" = --version ] && echo v24.24.0; exit 0', git: 'if [ "$1" = -C ]; then echo "$FAKE_ORIGIN"; else printf "%s\\n" "$GIT_TERMINAL_PROMPT" "$@" >"$HOME/git.txt"; for l in "$@"; do :; done; mkdir -p "$l/.git"; fi' }, (dir, root) => {
    const run = (/** @type {string} */ origin) => facts(bash(`export FAKE_ORIGIN='${origin}'; ${command(text, words)}`, { dir, home: root }).stdout);
    assert.match(run(REPO).u_folder, /\/code\/app$/);
    const args = fs.readFileSync(path.join(root, 'git.txt'), 'utf8').trim().split('\n');
    assert.equal(args[0], '0', 'git asks for no password');
    assert.deepEqual(args.slice(-3, -1), ['--', REPO]);
    assert.ok(args.includes('protocol.allow=never'));
    assert.equal(args[args.indexOf('credential.helper=') - 1], '-c', 'git gives no saved sign-in away');
    assert.deepEqual(fs.readdirSync(path.join(root, 'code')), ['app'], 'no part stays');
    fs.rmSync(path.join(root, 'git.txt'));
    assert.match(run(REPO).u_folder, /\/code\/app$/);
    assert.ok(!fs.existsSync(path.join(root, 'git.txt')), 'a second run clones nothing');
    assert.equal(run('https://example.com/other.git').u_stop, 'repotaken');
  });
});

test('the addresses and the sums are fixed, and only a test changes them', () => {
  assert.equal(NODE.base, `https://nodejs.org/dist/${NODE.version}`);
  for (const s of Object.values(NODE.sha256)) { assert.match(s, /^[0-9a-f]{64}$/); assert.ok(inner(SCRIPTS.setup)[0].includes(s)); }
  const was = process.env.FOREMAN_TEST_SERVER_URL;
  try {
    const real = { proto: '=https', claude: 'https://claude.ai/install.sh', install: "bash <(curl --proto '=https' -fsSL https://app.metorite.com/foreman/install.sh)" };
    assert.deepEqual(sources(), real);
    process.env.FOREMAN_TEST_SERVER_URL = 'https://evil.example';
    assert.deepEqual(sources(), real);
    process.env.FOREMAN_TEST_SERVER_URL = 'http://127.0.0.1:1';
    assert.notDeepEqual(sources(), real);
    delete process.env.FOREMAN_TEST;
    assert.deepEqual(sources(), real);
  } finally {
    process.env.FOREMAN_TEST = '1';
    if (was === undefined) delete process.env.FOREMAN_TEST_SERVER_URL; else process.env.FOREMAN_TEST_SERVER_URL = was;
  }
});
