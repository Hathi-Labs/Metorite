// FORGE-7a (task 5960): the inputs of the sync. The commands of this file start nothing. The runner token, the
// project of a folder, the number of the machine, and a report that Metorite cannot read.
// Every home is a sandbox, every token is random text, and every machine number is made up.
import test from 'node:test';
import assert from 'node:assert/strict';
import crypto from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { filesWith, forge, git, MACHINE, ME, newToken, PERSON, world } from './forge-helpers.mjs';
import { WIN } from './helpers.mjs';
import { connect, connectRunner } from '../src/connect.mjs';
import { connectionFile, connectionInfo, forgetConnection, loadRunner, loadToken, mcpConfig, runnerFile, saveRunner } from '../src/connection.mjs';
import { boundFolders } from '../src/bindings.mjs';
import { machineKey } from '../src/machine.mjs';
import { bodyOf, cycle, newForeman } from '../src/forge.mjs';

const ORG = '11111111-2222-4333-8444-555555555555';
const OTHER = '99999999-2222-4333-8444-555555555555';
const PROJECT = '0aaaaaaa-2222-4333-8444-555555555555';
const RAW = '0123456789abcdef0123456789abcdef';
const GUID = '01234567-89ab-cdef-0123-456789abcdef';
const give = (text) => ({ readSecret: async () => text });
const noToken = (e) => !/mbt_[A-Za-z0-9]/.test(e.message);
/** The world of these tests: Metorite names a real organization id. */
const at = (name, options, body) => world(name, options, async (f) => { f.set({ who: { organization_id: ORG } }); await body(f); });
/** Nothing of the loop is on the disk, no job ran, and Metorite got no sync. */
const nothingStarted = (f) => {
  assert.ok(!fs.existsSync(path.join(f.home, 'forge')), 'no lock, no journal and no log of the loop');
  assert.ok(!f.calls().some((c) => c.path === '/foreman/sync'));
  assert.deepEqual(f.jobs(), []);
};

// ---- 1. The runner token ----

at('connect --runner saves the second token in its own file, and starts nothing', {}, async (f) => {
  const runner = newToken();
  f.set({ runnerToken: runner });
  await connectRunner(give(` ${runner}\n`));
  assert.equal(loadRunner(), runner);
  assert.equal(loadToken(), f.token, 'the first token stays');
  assert.deepEqual(f.calls().map((c) => c.tool).filter(Boolean), ['whoami']);
  assert.deepEqual(filesWith(f.root, runner), WIN ? [] : [path.join('home', 'connection-runner.json')]);
  const saved = JSON.parse(fs.readFileSync(runnerFile(), 'utf8'));
  assert.deepEqual(Object.keys(saved).sort(), ['kind', 'protection', 'savedAt', 'secret', 'version'], 'the file names no person');
  if (!WIN) assert.equal(fs.statSync(runnerFile()).mode & 0o777, 0o600);
  // Not the word "runner": a GitHub runner keeps the checkout under /home/runner.
  const config = JSON.stringify(mcpConfig());
  assert.ok(!config.includes('connection-runner') && !config.includes(runner), 'no job gets the file of the runner');
  nothingStarted(f);
});

at('a token that is not a live runner token is not saved, and no error repeats it', {}, async (f) => {
  const runner = newToken();
  const none = () => assert.ok(!fs.existsSync(runnerFile()), 'nothing is saved');
  await assert.rejects(connectRunner(give('abc')), /not a box token/); none();
  await assert.rejects(connectRunner(give(f.token)), (e) => /not a runner token/.test(e.message) && noToken(e)); none();
  await assert.rejects(connectRunner(give(newToken())), (e) => /did not accept/.test(e.message) && noToken(e)); none();
  f.set({ runnerToken: runner, runnerSays: 'Metorite is busy.' });
  await assert.rejects(connectRunner(give(runner)), (e) => /does not answer/.test(e.message) && noToken(e)); none();
  f.set({ runnerSays: undefined, status: 500 });
  await assert.rejects(connectRunner(give(runner)), /does not answer/); none();
  f.set({ status: undefined });
  // The first sign-in does not take a runner token either.
  await assert.rejects(connect(give(runner)), noToken);
  assert.equal(loadToken(), f.token);
});

at('the runner token comes from the hidden prompt only, and an argument is not repeated', {}, async (f) => {
  const runner = newToken();
  for (const args of [['connect', '--runner', runner], ['connect', `--runner=${runner}`], ['disconnect', '--runner']]) {
    const r = f.run(args);
    assert.equal(r.code, 1);
    assert.match(r.err, /^Give nothing after "foreman /);
    assert.ok(!(r.out + r.err).includes('mbt_'));
  }
  const pipe = f.run(['connect', '--runner'], { input: `${runner}\n`, env: { FOREMAN_TOKEN: runner } });
  assert.equal(pipe.code, 1);
  assert.match(pipe.err, /hidden prompt only/);
  assert.ok(!fs.existsSync(runnerFile()));
  assert.equal(loadToken(), f.token, 'a refused word signs nothing out');
});

at('the runner file has the rules of the first one: no loose mode, no link, no swap', {}, async (f) => {
  const runner = newToken();
  assert.throws(() => loadRunner(), /no runner token.*foreman connect --runner/);
  assert.throws(() => saveRunner('x'), /not safe to use/);
  saveRunner(runner);
  const refused = () => assert.throws(() => loadRunner(), (e) => /runner token .*not safe to use/.test(e.message) && noToken(e));
  const good = fs.readFileSync(runnerFile(), 'utf8');
  if (!WIN) {
    fs.chmodSync(runnerFile(), 0o640); refused();
    fs.chmodSync(runnerFile(), 0o600);
    const twin = path.join(f.root, 'twin');
    fs.linkSync(runnerFile(), twin); refused();
    fs.unlinkSync(twin);
    fs.renameSync(runnerFile(), twin); fs.symlinkSync(twin, runnerFile()); refused();
    fs.unlinkSync(runnerFile()); fs.renameSync(twin, runnerFile());
  }
  assert.equal(loadRunner(), runner);
  // A file of one kind does not open as the other. So a CLI never gets the token of the sync.
  fs.writeFileSync(runnerFile(), fs.readFileSync(connectionFile())); refused();
  fs.writeFileSync(runnerFile(), good);
  assert.throws(() => loadToken(runnerFile()), /not safe to use/);
});

at('disconnect deletes both tokens, also when only one is there', {}, async (f) => {
  saveRunner(newToken());
  assert.equal(f.run(['disconnect', '--json']).json.had, true);
  assert.ok(!fs.existsSync(connectionFile()) && !fs.existsSync(runnerFile()));
  saveRunner(newToken());
  assert.equal(connectionInfo(), null);
  assert.equal(forgetConnection(), true);
  assert.equal(forgetConnection(), false);
});

// ---- 2. The project of a folder ----

const bind = (f, folder, label = 'Metorite', more = [], env = PERSON) => f.run(['allow', folder, '--project', PROJECT, '--label', label, ...more, '--json'], { env });

at('allow --project --label saves the project, and disallow removes it', {}, async (f) => {
  f.run(['disallow', f.work]);
  const r = f.run(['allow', f.work, '--project', PROJECT.toUpperCase(), '--label', ' Metorite ', '--json'], { env: PERSON });
  assert.equal(r.code, 0, r.out + r.err);
  assert.deepEqual(r.json, { allowed: f.work, commands: false, label: 'Metorite', project: PROJECT });
  assert.deepEqual(boundFolders(ORG), [{ label: 'Metorite', projectId: PROJECT, path: f.work }]);
  assert.deepEqual(boundFolders(OTHER), [], 'the folder of one organization is not in the report of another');
  const list = f.run(['allow', '--list', '--json']).json;
  assert.deepEqual(list.bindings, [{ folder: f.work, label: 'Metorite', projectId: PROJECT, organizationId: ORG }]);
  assert.match(f.run(['allow', '--list']).out, /\(files only\) {2}"Metorite", project 0aaaaaaa-/);
  // A plain allow is no choice about the project. A second binding replaces the first.
  f.run(['allow', f.work]);
  assert.equal(boundFolders(ORG).length, 1);
  assert.equal(bind(f, f.work, 'Other').code, 0);
  assert.deepEqual(boundFolders(ORG).map((b) => b.label), ['Other']);
  // Remove, and allow again: the old project does not come back.
  f.run(['disallow', f.work]);
  f.run(['allow', f.work]);
  assert.deepEqual(boundFolders(ORG), []);
  assert.deepEqual(filesWith(f.root, f.token), WIN ? [] : [path.join('home', 'connection.json')]);
  nothingStarted(f);
});

at('the organization comes from whoami of the first token, and with no answer nothing changes', {}, async (f) => {
  f.run(['disallow', f.work]);
  const refused = (why) => {
    const r = bind(f, f.work);
    assert.equal(r.code, 1);
    assert.match(r.json.error, why);
    assert.deepEqual(f.run(['allow', '--list', '--json']).json, { allowed: [], commands: [] });
  };
  f.set({ who: { organization_id: 'org' } }); refused(/did not say which organization/);
  f.set({ status: 500 }); refused(/does not answer/);
  forgetConnection();
  saveRunner(newToken()); refused(/not connected to Metorite/); // the runner token never answers for it
});

at('an agent may not bind a folder', {}, async (f) => {
  for (const k of ['CLAUDECODE', 'CODEX_SANDBOX', 'CODEX_THREAD_ID', 'GEMINI_CLI']) {
    for (const args of [['--project', PROJECT, '--label', 'x'], ['--project', PROJECT], ['--label', 'x']]) {
      const r = f.run(['allow', f.work, ...args, '--json'], { env: { ...PERSON, [k]: '1' } });
      assert.equal(r.code, 1, k);
      assert.match(r.json.error, /A person must bind a folder/);
    }
  }
  assert.ok(!fs.existsSync(path.join(f.home, 'bindings.json')));
  assert.equal(f.calls().length, 0);
});

at('a binding keeps the right to run commands, and it never gives one', {}, async (f) => {
  assert.equal(bind(f, f.work).json.commands, false);
  f.run(['allow', f.work, '--commands'], { env: PERSON });
  assert.equal(bind(f, f.work, 'Again').json.commands, true);
  assert.deepEqual(f.run(['allow', '--list', '--json']).json.commands, [f.work]);
  // A folder below it has the right through it. A binding does not copy that
  // right, so a later revoke of the folder above cannot leave it behind.
  const inner = path.join(f.work, 'inner');
  fs.mkdirSync(inner);
  assert.equal(bind(f, inner, 'Inner').json.commands, false);
  assert.deepEqual(f.run(['allow', '--list', '--json']).json.commands, [f.work]);
  f.run(['disallow', f.work]);
  assert.deepEqual(f.run(['allow', '--list', '--json']).json.commands, []);
  f.run(['allow', f.work, '--commands'], { env: PERSON });
  // A plain allow still takes the right away, and --commands gives it with the binding.
  f.run(['allow', f.work]);
  assert.equal(bind(f, f.work, 'Third').json.commands, false);
  assert.equal(bind(f, f.work, 'Third', ['--commands']).json.commands, true);
});

at('a bad project, label or folder is refused before any call and any write', {}, async (f) => {
  const other = path.join(f.root, 'other');
  fs.mkdirSync(other);
  const bad = (args, why) => { const r = f.run(['allow', ...args, '--json'], { env: PERSON }); assert.equal(r.code, 1, args.join(' ')); assert.match(r.json.error, why); assert.ok(noToken({ message: r.out })); };
  for (const p of ['', 'x', '../x', `${PROJECT}x`]) bad([other, '--project', p, '--label', 'a'], /id of one project/);
  bad([other, '--label', 'a'], /id of one project/);
  for (const l of ['', '  ', 'a/b', 'a\\b', 'a\u0007b', 'a\u202eb', 'a'.repeat(81), newToken()]) bad([other, '--project', PROJECT, '--label', l], /short name after --label/);
  bad([other, '--project', PROJECT], /short name after --label/);
  bad(['--project', PROJECT, '--label', 'a'], /Give the folder/);
  bad([path.join(f.root, 'nosuch'), '--project', PROJECT, '--label', 'a'], /does not exist/);
  bad([f.home, '--project', PROJECT, '--label', 'a'], /private files/);
  git(other, 'init', '-q'); fs.mkdirSync(path.join(other, 'sub'));
  bad([path.join(other, 'sub'), '--project', PROJECT, '--label', 'a'], /part of that git project/);
  assert.equal(f.calls().length, 0);
  // One label names one folder.
  assert.equal(bind(f, f.work, 'Same').code, 0);
  assert.match(bind(f, other, 'Same').json.error, /is the name of/);
  assert.deepEqual(f.run(['allow', '--list', '--json']).json.allowed, [f.work]);
});

at('Foreman binds 32 folders at most, the limit of the report', {}, async (f) => {
  const full = Array.from({ length: 32 }, (_, i) => ({ folder: path.join(f.root, `p${i}`), label: `p${i}`, projectId: PROJECT, organizationId: ORG }));
  fs.writeFileSync(path.join(f.home, 'bindings.json'), JSON.stringify(full));
  fs.writeFileSync(path.join(f.home, 'allowed.json'), JSON.stringify(full.map((b) => b.folder)));
  assert.match(bind(f, f.work).json.error, /32 folders at most/);
  assert.equal(boundFolders(ORG).length, 32);
});

// ---- 3. The number of the machine ----

const linux = { platform: 'linux', readFile: () => `${RAW}\n` };
const answers = (stdout, status = 0) => { const calls = []; return { calls, run: (...a) => { calls.push(a); return { status, stdout }; } }; };

test('the number is the HMAC of section 6.1, and one machine has one value for each organization', () => {
  // Made with Python: hmac.new(raw, b"foreman-machine-v1:" + org, sha256).hexdigest()[:32].
  assert.equal(machineKey(ORG, linux), '37788c68a6c62811dbb815aafb076a74');
  assert.equal(machineKey(ORG.toUpperCase(), linux), '37788c68a6c62811dbb815aafb076a74');
  assert.notEqual(machineKey(OTHER, linux), machineKey(ORG, linux));
  assert.throws(() => machineKey('org', linux), /does not know the organization/);
});

test('each system gives its own number, with a fixed program and no shell', () => {
  const win = answers(`\r\nHKEY_LOCAL_MACHINE\\SOFTWARE\\Microsoft\\Cryptography\r\n    MachineGuid    REG_SZ    ${GUID.toUpperCase()}\r\n\r\n`);
  assert.equal(machineKey(ORG, { platform: 'win32', run: win.run, env: { SystemRoot: 'D:\\Win' } }), '7d147607da305f162236e97602422e29');
  assert.equal(win.calls[0][0], 'D:\\Win\\System32\\reg.exe');
  const mac = answers(`  "IOPlatformUUID" = "${GUID.toUpperCase()}"\n`);
  assert.equal(machineKey(ORG, { platform: 'darwin', run: mac.run }), '7d147607da305f162236e97602422e29');
  assert.equal(mac.calls[0][0], '/usr/sbin/ioreg');
  for (const c of [win, mac]) assert.equal(c.calls[0][2].shell, false);
  // Linux: the second place counts when the first is not there.
  const files = [];
  assert.equal(machineKey(ORG, { platform: 'linux', readFile: (p) => { files.push(p); if (files.length === 1) throw new Error('ENOENT'); return RAW; } }), '37788c68a6c62811dbb815aafb076a74');
  assert.deepEqual(files, ['/etc/machine-id', '/var/lib/dbus/machine-id']);
});

test('with no good number there is no value, and the error holds nothing of the system', () => {
  const bad = [
    { platform: 'linux', readFile: () => 'uninitialized\n' }, { platform: 'linux', readFile: () => '0'.repeat(32) }, { platform: 'linux', readFile: () => `${RAW}00` },
    { platform: 'linux', readFile: () => { throw new Error(`cannot read ${RAW}`); } },
    { platform: 'win32', env: {}, run: answers(`MachineGuid REG_SZ ${GUID}`, 1).run }, { platform: 'win32', env: {}, run: () => { throw new Error(GUID); } },
    { platform: 'darwin', run: answers('').run },
  ];
  for (const o of bad) assert.throws(() => machineKey(ORG, o), (e) => /could not read the number/.test(e.message) && !e.message.includes(RAW) && !e.message.includes(GUID) && !e.cause);
});

// ---- 4. A report that Metorite cannot read, and the whole report ----

at('a 400, 413 or 422 is bad_body: it waits 900 seconds and stops no job. No report, log or file holds a secret or the raw number', {}, async (f) => {
  bind(f, f.work);
  const runner = newToken();
  f.set({ runnerToken: runner });
  await connectRunner(give(runner));
  const key = machineKey(ORG, linux);
  const a = newForeman({ machine: key, folders: boundFolders(ORG), agents: [], accounts: null, token: loadRunner, random: () => 0 });
  // A job of the journal that lives: its supervisor is this process, so a stop would show in its folder.
  const { claimStart, journalFile } = await import('../src/forge.mjs');
  const { jobDir } = await import('../src/store.mjs');
  const { procStart } = await import('../src/tree.mjs');
  const sid = crypto.randomUUID();
  const jobId = 'abcdef01';
  fs.mkdirSync(jobDir(jobId), { recursive: true });
  fs.writeFileSync(path.join(jobDir(jobId), 'job.json'), JSON.stringify({ id: jobId, status: 'running', turn: 1, agent: 'claude', folder: f.work }));
  claimStart({ v: 1, startId: sid, state: 'running', jobId, pid: process.pid, procStart: procStart(process.pid), takenAt: new Date().toISOString(), sentAt: null });
  // One `revoked` before each: a bad body also breaks the row of two.
  for (const status of [400, 413, 422]) {
    f.set({ sync: { status: 401, body: { error: 'revoked' } } });
    assert.equal((await cycle(a)).error, 'revoked');
    f.set({ sync: { status, body: { error: 'invalid_request', echo: runner } } });
    assert.deepEqual(await cycle(a), { waitMs: 900000, error: 'bad_body', acted: 0, stopped: 0 }, String(status));
  }
  const e = JSON.parse(fs.readFileSync(journalFile(sid), 'utf8'));
  assert.equal(e.state, 'running');
  assert.equal(e.stopAskedAt, undefined);
  assert.ok(!fs.readdirSync(jobDir(jobId)).some((n) => /^stop\./.test(n)), 'no stop request');

  const sent = f.calls().filter((c) => c.path === '/foreman/sync').at(-1).body;
  assert.equal(sent.machine, key);
  assert.deepEqual(sent.folders, [{ label: 'Metorite', project_id: PROJECT }]);
  assert.deepEqual(bodyOf(a, []).folders, sent.folders);
  for (const secret of [RAW, runner, f.token, f.work]) assert.ok(!JSON.stringify(sent).includes(secret));
  assert.match(fs.readFileSync(path.join(f.home, 'forge', 'forge.log'), 'utf8'), /did not accept the report/);
  assert.deepEqual(filesWith(f.root, RAW), []);
  assert.deepEqual(filesWith(f.root, runner), WIN ? [] : [path.join('home', 'connection-runner.json')]);
  assert.deepEqual(filesWith(f.root, f.token), WIN ? [] : [path.join('home', 'connection.json')]);
  assert.deepEqual(connectionInfo() && [connectionInfo().email, connectionInfo().machine], [ME, MACHINE]);
  fs.rmSync(jobDir(jobId), { recursive: true });
});

test('one file starts the loop, and only the loop starts a job from an order', () => {
  const root = path.join(path.dirname(fileURLToPath(import.meta.url)), '..');
  const names = ['foreman.mjs', ...fs.readdirSync(path.join(root, 'src'), { recursive: true }).map((n) => path.join('src', String(n))).filter((n) => n.endsWith('.mjs'))];
  const uses = (re, but) => names.filter((n) => !but.includes(path.basename(n)) && re.test(fs.readFileSync(path.join(root, n), 'utf8')));
  assert.deepEqual(uses(/\brunForeman\b/, ['forge.mjs']), [path.join('src', 'sync.mjs')]);
  assert.deepEqual(uses(/\bprepareSync\b/, ['sync.mjs']), [path.join('src', 'watch.mjs')]);
  assert.deepEqual(uses(/\bhandleStart\b/, ['forge.mjs']), []);
  assert.deepEqual(uses(/\bcreateSyncer\b/, ['forge.mjs', 'metorite.mjs']), []);
});
