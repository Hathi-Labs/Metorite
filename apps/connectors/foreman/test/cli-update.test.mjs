// CLI-2 (task 6653, metorite_forge.md §20.4): `foreman agents update claude`, with a fake native Claude Code.
// Each case has its own HOME, and PATH holds only its own bin, so no case can reach a real `claude`.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { spawn, spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { FOREMAN, WIN, alive, noneLeft, sandbox, until } from './helpers.mjs';

const here = path.dirname(fileURLToPath(import.meta.url));
const FAKE = `#!${process.execPath}\n${fs.readFileSync(path.join(here, 'fixtures', 'fake-native-claude.cjs'), 'utf8')}`;
const native = { skip: WIN && 'Native Claude Code on Windows reads unknown, so Foreman updates nothing there.' };

/** A sandbox with its own HOME. `kind` is where the program of `claude` lies. */
function machine(kind = 'native', plan = {}) {
  const sb = sandbox({ allow: false });
  const home = path.join(sb.root, 'user');
  const bin = path.join(home, 'bin');
  fs.mkdirSync(bin, { recursive: true });
  const at = { native: path.join(home, '.local', 'share', 'claude', 'versions', '2.1.0'), npm: path.join(home, 'node_modules', 'claude', 'cli'), unknown: path.join(home, 'opt', 'claude') }[kind];
  fs.mkdirSync(path.dirname(at), { recursive: true });
  fs.writeFileSync(at, FAKE, { mode: 0o755 });
  if (!WIN) fs.symlinkSync(at, path.join(bin, 'claude'));
  Object.assign(sb.env, { HOME: home, USERPROFILE: home, PATH: bin, FAKE_PLAN: JSON.stringify(plan) });
  if (WIN) sb.env.Path = bin;
  return Object.assign(sb, {
    lock: path.join(sb.home, 'agents-update.lock'),
    update: (id = 'claude', o = {}) => sb.run(['agents', 'update', ...(id ? [id] : []), '--json'], o),
    calls: () => sb.records().map((r) => r.args.join(' ')),
    start: () => spawn(process.execPath, [FOREMAN, 'agents', 'update', 'claude', '--json'], { env: sb.env, stdio: 'ignore' }),
    locks: () => fs.readdirSync(sb.home).filter((n) => n.startsWith('agents-update')),
  });
}
/** Run one case and always clean up. */
const on = (kind, plan, fn) => async () => { const m = machine(kind, plan); try { await fn(m); } finally { m.cleanup(); await noneLeft(m.root); } };
const CHECKS = ['--version', '--help'];

for (const [kind, said] of [['npm', /from npm/], ['unknown', /does not know how/]]) {
  test(`an install that reads ${kind} runs no program, and says why`, native, on(kind, { next: '2.1.1' }, (m) => {
    const r = m.update();
    assert.equal(r.code, 1);
    assert.match(r.json.error, said);
    assert.deepEqual(m.calls(), []);
  }));
}

test('another CLI, an unknown name, no name and two names run no program', on('native', { next: '2.1.1' }, (m) => {
  for (const [args, said] of [[['codex'], /only Claude Code/], [['nope'], /There is no agent/], [[], /Give the agent/], [['claude', 'codex'], /Give one agent/]]) {
    const r = m.run(['agents', 'update', ...args, '--json']);
    assert.equal(r.code, 1);
    assert.match(r.json.error, said);
  }
  assert.deepEqual(m.calls(), []);
}));

test('a good update runs `update` one time, then the two checks, and reports both versions', native, on('native', { next: '2.1.1' }, (m) => {
  m.env.LEFT_BY_A_PROGRAM = `mbt_${'a'.repeat(43)}`;
  const r = m.update();
  assert.equal(r.code, 0, r.out + r.err);
  assert.deepEqual([r.json.result, r.json.before, r.json.after, r.json.returned], ['updated', '2.1.0', '2.1.1', null]);
  assert.deepEqual(m.calls(), ['--version', 'update', ...CHECKS]);
  assert.deepEqual(m.records().map((x) => x.me), ['2.1.0', '2.1.0', '2.1.1', '2.1.1'], 'the checks use the launcher');
  assert.ok(m.records().every((x) => !x.token), 'the updater gets no token of Metorite');
  if (process.platform === 'linux') assert.equal(typeof r.json.live, 'object');
  assert.deepEqual(m.locks(), []);
}));

test('the text shows both versions, the live counts and the words of the vendor, with no token', native, on('native', { next: '2.1.1', said: '\u001b[31mred\u001b[0m mbt_secret' }, (m) => {
  const r = m.run(['agents', 'update', 'claude']);
  assert.equal(r.code, 0);
  assert.match(r.out, /from 2\.1\.0 to 2\.1\.1/);
  assert.match(r.out, / {2}red mbt_\[redacted\]/);
  assert.ok(!r.out.includes('secret') && !r.out.includes('\u001b'));
  if (process.platform === 'linux') assert.match(r.out, /running: .*Foreman stopped no session/);
}));

for (const [name, plan] of [
  ['--help fails', { badHelp: ['2.1.1'] }],
  ['--version fails', { badVersion: ['2.1.1'] }],
  ['the updater deleted the version before', { badHelp: ['2.1.1'], dropOld: true }],
  ['`update` failed too', { badHelp: ['2.1.1'], updateCode: 4 }],
]) {
  test(`a failed check goes back to the version before: ${name}`, native, on('native', { next: '2.1.1', ...plan }, (m) => {
    const r = m.update();
    assert.equal(r.code, 1);
    assert.deepEqual([r.json.result, r.json.returned, r.json.now], ['failed', true, '2.1.0']);
    assert.deepEqual(m.calls(), ['--version', 'update', ...CHECKS, 'install 2.1.0 --force', '--version']);
    assert.match(r.json.note, /background updater/);
  }));
}

test('a new program that does not start still goes back, because the kept program file runs `install`', native, on('native', { next: '2.1.1', brokenNext: true }, (m) => {
  const r = m.update();
  assert.deepEqual([r.code, r.json.result, r.json.returned, r.json.after, r.json.now], [1, 'failed', true, null, '2.1.0']);
  assert.deepEqual(m.calls(), ['--version', 'update', 'install 2.1.0 --force', '--version']);
}));

test('a return that does not work says so', native, on('native', { next: '2.1.1', badHelp: ['2.1.1'], installFails: true }, (m) => {
  const r = m.run(['agents', 'update', 'claude']);
  assert.equal(r.code, 1);
  assert.match(r.out, /The return to 2\.1\.0 failed too, and the version is now 2\.1\.1/);
  assert.match(r.out, /background updater/);
  // The launcher can be broken, so the repair names the kept program file and not `claude`.
  const kept = path.join(m.env.HOME, '.local', 'share', 'claude', 'versions', '2.1.0');
  assert.ok(r.out.includes(`Run it yourself: "${kept}" install 2.1.0 --force`), r.out);
  assert.doesNotMatch(r.out, /yourself: claude install/);
}));

test('a return that does not work, with no kept program file, names the installer of the vendor', native, on('native', { next: '2.1.1', badHelp: ['2.1.1'], installFails: true, dropOld: true }, (m) => {
  const r = m.run(['agents', 'update', 'claude']);
  assert.equal(r.code, 1);
  assert.match(r.out, /installer of its vendor: https:\/\/code\.claude\.com\/docs\/en\/setup\.md/);
  assert.doesNotMatch(r.out, /yourself/);
}));

test('a failed `update` with good checks installs nothing', native, on('native', { updateCode: 1, said: 'updates are off here' }, (m) => {
  const r = m.update();
  assert.deepEqual([r.code, r.json.result, r.json.returned, r.json.after], [1, 'failed', null, '2.1.0']);
  assert.ok(r.json.output.includes('updates are off here'));
  assert.deepEqual(m.calls(), ['--version', 'update', ...CHECKS]);
}));

test('a failed `update` that moved to a version with good checks reads failed, and installs nothing', native, on('native', { next: '2.1.1', updateCode: 1 }, (m) => {
  const r = m.run(['agents', 'update', 'claude']);
  assert.equal(r.code, 1);
  assert.match(r.out, /The update failed: .*moved from 2\.1\.0 to 2\.1\.1, and both checks passed/);
  assert.deepEqual(m.calls(), ['--version', 'update', ...CHECKS]);
}));

test('an `update` that takes too long ends, and with good checks nothing is installed', native, on('native', { hang: true }, (m) => {
  const r = m.update('claude', { env: { FOREMAN_UPDATE_MS: '1500', FOREMAN_UPDATE_GRACE_MS: '200' } });
  assert.deepEqual([r.code, r.json.result, r.json.returned], [1, 'failed', null], r.out);
  assert.match(r.json.reason, /too long/);
  assert.deepEqual(m.calls(), ['--version', 'update', ...CHECKS]);
}));

test('an unchanged version after a good update reads "no newer version"', native, on('native', {}, (m) => {
  const r = m.run(['agents', 'update', 'claude']);
  assert.equal(r.code, 0);
  assert.match(r.out, /2\.1\.0: no newer version/);
  assert.match(r.out, /vendor line/);
  assert.deepEqual(m.calls(), ['--version', 'update', ...CHECKS]);
}));

for (const text of ['no version here', '2.1.0-beta.1', '2.1', 'v2.1.0', '2.1.0;x', '--force']) {
  test(`a version text "${text}" starts no update and reaches no \`install\``, native, on('native', { next: '2.1.1', badHelp: ['2.1.1'], versionText: text }, (m) => {
    const r = m.update();
    assert.equal(r.code, 1);
    assert.match(r.json.error, /could not read the version/);
    assert.deepEqual(m.calls(), ['--version']);
    assert.deepEqual(m.locks(), []);
  }));
}

test('a second update at the same time is refused, and a stop of Foreman ends the updater and frees the lock', native, on('native', { hang: true }, async (m) => {
  m.env.FOREMAN_UPDATE_GRACE_MS = '200';
  const first = m.start();
  const ended = new Promise((r) => { first.on('exit', r); });
  try {
    await until(() => m.calls().includes('update'));
    const r = m.update();
    assert.equal(r.code, 1);
    assert.match(r.json.error, /Another update runs now/);
    assert.deepEqual(m.calls(), ['--version', 'update'], 'the second one ran no program');
    first.kill('SIGTERM');
    assert.equal(await ended, 1);
    assert.deepEqual(m.locks(), []);
    assert.deepEqual(m.calls(), ['--version', 'update'], 'no check and no return after a stop');
  } finally { if (alive(first.pid)) first.kill('SIGTERM'); }
}));

// §20.7 C8. The fake updater ignores SIGTERM, so only the hard end stops it.
test('after a SIGKILL of the update command, the next update ends the updater that it left, and never runs beside it', native, on('native', { hang: true }, async (m) => {
  const first = m.start();
  await until(() => m.calls().includes('update'));
  const left = m.records().find((r) => r.args[0] === 'update').pid;
  const ended = new Promise((r) => { first.on('exit', r); });
  first.kill('SIGKILL');
  await ended;
  assert.ok(alive(left), 'the updater lives on');
  assert.deepEqual(m.locks(), ['agents-update.child', 'agents-update.lock']);
  const r = m.update('claude', { env: { FAKE_PLAN: JSON.stringify({ next: '2.1.1' }), FOREMAN_UPDATE_GRACE_MS: '300' } });
  assert.equal(r.json.result, 'updated', r.out);
  assert.ok(!alive(left));
  assert.ok(m.records().every((x) => !x.beside), 'no program ran while the first updater lived');
  assert.equal(m.calls().filter((c) => c === 'update').length, 2);
  assert.deepEqual(m.locks(), []);
}));

test('a process that only has the id of the lost updater is never ended', native, on('native', {}, async (m) => {
  const child = path.join(m.home, 'agents-update.child');
  // A process of this test, with its own end.
  const other = spawn(process.execPath, ['-e', 'setTimeout(() => {}, 30000)'], { stdio: 'ignore', detached: true });
  try {
    fs.writeFileSync(child, `${other.pid}\nlinux:1\n`);
    assert.equal(m.update().json.result, 'unchanged', 'another start time: it is another process');
    assert.ok(alive(other.pid));
    const n = m.calls().length;
    fs.writeFileSync(child, `${other.pid}\n\n`);
    assert.match(m.update().json.error, /Another update runs now/, 'no known start time: nothing ends, and nothing runs');
    assert.ok(alive(other.pid));
    assert.equal(m.calls().length, n);
  } finally { other.kill('SIGKILL'); }
}));

test('a live process holds the lock, also one of another user, and a dead process does not', native, on('native', {}, (m) => {
  // Process 1 answers EPERM to a user that is not root, and it lives.
  for (const pid of [process.pid, 1]) {
    fs.writeFileSync(m.lock, `${pid}\n`);
    assert.match(m.update().json.error, /Another update runs now/);
    assert.equal(fs.readFileSync(m.lock, 'utf8'), `${pid}\n`, 'the lock stays');
  }
  assert.deepEqual(m.calls(), []);
  const gone = spawnSync(process.execPath, ['-e', 'process.stdout.write(String(process.pid))'], { encoding: 'utf8' }).stdout;
  fs.writeFileSync(m.lock, `${gone}\n`);
  assert.equal(m.update().json.result, 'unchanged');
  assert.deepEqual(m.locks(), []);
}));

test('only the command line imports the update module', () => {
  const src = path.join(here, '..', 'src');
  const files = fs.readdirSync(src, { recursive: true }).map(String).filter((f) => /\.(mjs|js|cjs|html)$/.test(f) && f !== 'cliupdate.mjs');
  assert.ok(files.length > 20);
  for (const f of files) assert.doesNotMatch(fs.readFileSync(path.join(src, f), 'utf8'), /cliupdate|updateCli\b/, f);
  assert.match(fs.readFileSync(FOREMAN, 'utf8'), /\.\/src\/cliupdate\.mjs/);
});
