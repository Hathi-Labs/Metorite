// APP-4c-2 (task 7340, metorite_forge.md §22.5, U19 to U25): the swap of an installed Foreman, its guard and the return.
// Each case has a scratch profile: a home of the person, a base folder with two whole programs, and a Foreman home. The
// processes are real. The service manager is a fixture. A case ends only processes that it started, by their start time.
import test, { after } from 'node:test';
import assert from 'node:assert/strict';
import crypto from 'node:crypto';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import http from 'node:http';
import net from 'node:net';
import cp, { spawn } from 'node:child_process';
import { syncBuiltinESMExports } from 'node:module';
import { fileURLToPath } from 'node:url';
import { newToken } from './forge-helpers.mjs';
import { WIN, alive, filesBelow, installFake, sleep, until } from './helpers.mjs';
import { ROUTES, saveConnection, saveRunner } from '../src/connection.mjs';
import { bootMark, decide, guard, held, match, nextSwap, nextWait, PARTS, secondOf, startOf, takeLock, versionIn } from '../src/selfupdate/guard.mjs';
import { guardLives, lockUpdate, takeFolders, updateMoves } from '../src/selfupdate/lock.mjs';
import { places, readState, saveState, waitMs } from '../src/selfupdate/state.mjs';
import { startGuard } from '../src/selfupdate/first.mjs';
import { newSwap, works } from '../src/selfupdate/swap.mjs';
import { getUpdate, readyVersion } from '../src/selfupdate/get.mjs';
import { procStart } from '../src/tree.mjs';
import { cycle, journalFile, newForeman, outside, trialWord } from '../src/forge.mjs';
import { installService } from '../src/service.mjs';
import { install, uninstall } from '../src/setup.mjs';
import { MetoriteError } from '../src/metorite.mjs';

const here = path.dirname(fileURLToPath(import.meta.url));
const SOURCE = path.join(here, '..');
const FIX = (n) => path.join(here, 'fixtures', n);
const key = crypto.generateKeyPairSync('ed25519');
const KEYS = [key.publicKey.export({ format: 'der', type: 'spki' }).subarray(-32).toString('hex')];
const sha = (b) => crypto.createHash('sha256').update(b).digest('hex');
const read = (f) => { try { return fs.readFileSync(f, 'utf8'); } catch { return ''; } };
const DEAD = '999999\nlinux:1\n';
/** A trial of 9 seconds in place of 180. Each other time of the guard is as much smaller. */
const LIMIT = 9000;

// Two whole programs, one time for the file. A case gets its own copy.
const kit = fs.realpathSync.native(fs.mkdtempSync(path.join(os.tmpdir(), 'foreman-kit-')));
for (const [dir, version] of [['app', '0.1.0'], ['app.new', '0.2.0']]) {
  fs.cpSync(path.join(SOURCE, 'src'), path.join(kit, dir, 'src'), { recursive: true });
  fs.copyFileSync(FIX('swap-program.mjs'), path.join(kit, dir, 'foreman.mjs'));
  fs.writeFileSync(path.join(kit, dir, 'package.json'), JSON.stringify({ version, type: 'module' }));
}
const offerOf = (dir, o = {}) => Buffer.from(JSON.stringify({ product: 'foreman', version: '0.2.0', date: '2027-01-05T10:00:00Z', node: 20, files: filesBelow(dir).map((n) => { const b = fs.readFileSync(path.join(dir, n)); return { platform: 'any', path: n, size: b.length, sha256: sha(b) }; }), ...o }));
const OFFER = offerOf(path.join(kit, 'app.new'));
after(() => fs.rmSync(kit, { recursive: true, force: true, maxRetries: 5, retryDelay: 100 }));

// The guard of Windows ends the newest node child of the launcher, and this process gives its parent as the launcher. That
// parent is the test runner, so its children are the test files. An idle process of this file takes its place.
if (WIN) {
  const idle = spawn(process.execPath, ['-e', 'setInterval(() => {}, 1000)'], { stdio: 'ignore', windowsHide: true });
  Object.defineProperty(process, 'ppid', { value: idle.pid });
  after(() => { idle.kill('SIGKILL'); });
}

/** End one process of a case, and only the one that has this start time. @param {string} text */
const endOne = (text) => { if (Number(text.split('\n')[0]) !== process.pid && match(text) === 'same') process.kill(Number(text.split('\n')[0]), 'SIGKILL'); };

/** One case. `cfg` says how each version behaves. */
const world = (name, body, { timeout = 120000, ...options } = {}) => test(name, { timeout, ...options }, async () => {
  const root = fs.realpathSync.native(fs.mkdtempSync(path.join(os.tmpdir(), 'foreman-swap-')));
  const [user, local, home, work] = ['user', 'local', 'home', 'work'].map((n) => path.join(root, n));
  const base = WIN ? path.join(local, 'MetoriteForeman') : path.join(user, '.local', 'share', 'metorite-foreman');
  for (const d of [user, home, work, base, path.join(root, 'bin')]) fs.mkdirSync(d, { recursive: true });
  const was = { ...process.env };
  // Every place of a person is in the scratch folder, for this process and for each child.
  const clean = Object.fromEntries(Object.entries(process.env).filter(([k]) => !/^(FOREMAN_|CLAUDE|XDG_)/i.test(k)));
  const env = { ...clean, HOME: user, USERPROFILE: user, LOCALAPPDATA: local, APPDATA: path.join(root, 'roaming'), FOREMAN_HOME: home, FOREMAN_TEST: '1', FOREMAN_SCREEN_PORT: '1', CLAUDE_CONFIG_DIR: path.join(root, 'claude'), SWAP_CFG: path.join(root, 'cfg.json'), FOREMAN_TEST_CUT: path.join(root, 'cut') };
  const at = places(base);
  const w = {
    root, base, home, work, user, env, at, unit: path.join(root, 'foreman.service'), log: path.join(root, 'log.txt'), pidFile: path.join(root, 'main.pid'), kids: [],
    put(n, t) { const f = path.join(root, n); fs.mkdirSync(path.dirname(f), { recursive: true }); fs.writeFileSync(f, t); return f; },
    cfg(o = {}) { fs.writeFileSync(env.SWAP_CFG, JSON.stringify({ keys: KEYS, base, home, work, unit: w.unit, log: w.log, times: { quiet: 100, limit: LIMIT }, ...o })); },
    state: () => /** @type {any} */ (readState(base)),
    save: (o) => saveState(base, w.state(), o),
    said: () => read(w.log).split('\n').filter(Boolean),
    /** Run the program of this base, or a file. */
    run(args, o = {}) {
      assert.ok(env.HOME.startsWith(root) && env.LOCALAPPDATA.startsWith(root) && env.FOREMAN_HOME.startsWith(root), 'a child never sees the profile of a person');
      const c = spawn(process.execPath, args, { env: { ...env, ...o.env }, cwd: o.cwd ?? user, stdio: ['pipe', 'pipe', 'pipe'], windowsHide: true });
      const p = { child: c, out: '', code: /** @type {any} */ (undefined), ended: new Promise((r) => { c.on('exit', (code) => { p.code = code; r(code); }); }) };
      c.stdout.on('data', (d) => { p.out += d; }); c.stderr.on('data', (d) => { p.out += d; });
      c.stdin.on('error', () => {});
      w.kids.push(p);
      return p;
    },
    program: (...args) => w.run([path.join(at.app, 'foreman.mjs'), ...args]),
    service: () => w.run([FIX('fake-service.mjs'), path.join(at.app, 'foreman.mjs'), w.unit, w.pidFile]),
    /** Put the case in an open trial, as the swap leaves it. `by` is gone. */
    trial(o = {}) { return w.save({ phase: 'trial', trial: { id: 'aa', version: '0.2.0', from: '0.1.0', by: DEAD, at: Date.now(), home, limit: LIMIT, service: w.unit, outcome: null, ...o } }); },
    /** The folders after a swap. */
    swapped() { fs.renameSync(at.app, at.old); fs.renameSync(at.next, at.app); },
    guard: (limit = LIMIT, launcher = '') => w.run([path.join(SOURCE, 'src', 'selfupdate', 'guard.mjs'), base, home, w.unit, String(limit), launcher]),
    folders: () => fs.readdirSync(base).filter((n) => n.startsWith('app')).map((n) => (n.startsWith('app.gone-') ? 'gone' : `${n} ${versionIn(path.join(base, n))}`)).sort(),
    closed: (ms = 90000) => until(() => w.state()?.phase !== 'trial' && w.state()?.trial?.outcome, ms),
  };
  fs.cpSync(kit, base, { recursive: true });
  fs.mkdirSync(at.dir, { recursive: true });
  fs.mkdirSync(path.join(home, 'forge'), { recursive: true });
  fs.writeFileSync(w.unit, 'unit'); fs.writeFileSync(path.join(home, 'connection-runner.json'), '{}');
  fs.writeFileSync(at.manifest, OFFER); fs.writeFileSync(at.signature, crypto.sign(null, OFFER, key.privateKey));
  fs.writeFileSync(at.state, JSON.stringify({ v: 1, floor: '0.2.0', date: '2027-01-05T10:00:00Z', refused: [], phase: 'ready', lastLook: Date.now(), lastHint: null, failures: 0, nextTry: null, waits: Date.now(), later: 'kept' }));
  // The guard of Linux asks this one for the process of the service.
  if (!WIN) fs.writeFileSync(path.join(root, 'bin', 'systemctl'), `#!/bin/sh\necho "MainPID=$(cat '${w.pidFile}' 2>/dev/null || echo 0)"\nif [ -f '${root}/stopped' ]; then echo "ActiveState=$(cat '${root}/stopped')"; else echo ActiveState=active; fi\n`, { mode: 0o755 });
  env.PATH = `${path.join(root, 'bin')}${path.delimiter}${env.PATH ?? env.Path}`; if (WIN) env.Path = env.PATH;
  w.cfg();
  for (const k of Object.keys(process.env)) if (!(k in env)) delete process.env[k];
  Object.assign(process.env, env);
  try { await body(w); } catch (e) { e.message += `\n--- ${JSON.stringify(w.folders())} ${read(at.state)}\n${read(w.log).slice(-3000)}\n${read(path.join(home, 'forge', 'forge.log'))}`; throw e; } finally {
    fs.rmSync(w.unit, { force: true });
    await w.last?.();
    for (const p of w.kids) { p.child.stdin.end(); if (p.code === undefined) { const t = setTimeout(() => p.child.kill('SIGKILL'), 4000); await p.ended; clearTimeout(t); } }
    endOne(read(at.guard));
    const p = JSON.parse(read(at.proof) || '{}'); endOne(`${p.pid}\n${p.start}`);
    for (const k of Object.keys(process.env)) if (!(k in was)) delete process.env[k];
    Object.assign(process.env, was);
    fs.rmSync(root, { recursive: true, force: true, maxRetries: 10, retryDelay: 200 });
  }
});
/** The program that runs now says so in the log after this moment. */
const runs = async (w, version, ms = 30000) => { const n = w.said().length; await until(() => w.said().slice(n).some((l) => l.startsWith(`${version} `) && l.includes('syncs')), ms); };

// ---- The lock ----

world('U19 a lock of a gone process or a used process id holds nothing, and one with no start time holds', async (w) => {
  const file = w.at.lock;
  const mine = startOf(process.pid);
  assert.equal(mine, procStart(process.pid), 'the guard reads the same start time as the rest of the program');
  for (const [text, free] of [[DEAD, true], [`${process.pid}\n${mine.replace(/\d+$/, '1')}\n`, true], ['', false], ['12', false], ['x\ny\n', true], [`${process.pid}\n${mine}\n`, false], [`${process.pid}\n\n`, false]]) {
    fs.writeFileSync(file, text);
    assert.equal(updateMoves(w.base), !free, JSON.stringify(text));
    const r = takeLock(file);
    assert.equal(r !== null, free, JSON.stringify(text));
    r?.();
    assert.equal(fs.existsSync(file), !free);
    if (free) assert.deepEqual(fs.readdirSync(w.at.dir).filter((n) => n.startsWith('lock')), [], 'no second lock stays');
    fs.rmSync(file, { force: true });
  }
  // One other process removes this dead lock now: it holds the second lock, which has its name from the text of the dead one.
  fs.writeFileSync(file, DEAD);
  const second = secondOf(file, DEAD, fs.statSync(file).mtimeMs);
  fs.writeFileSync(second, `${process.pid}\n${mine}\n`);
  assert.equal(takeLock(file), null, 'the lock that comes next could be of another holder');
  assert.equal(read(file), DEAD);
  fs.rmSync(second); fs.rmSync(file);
  // A file from before the last start of the PC holds nothing, and one with no start time for 30 minutes at most.
  const at = (text, ms) => { fs.writeFileSync(file, text); const t = new Date(Date.now() - ms); fs.utimesSync(file, t, t); return held(file); };
  const boot = os.uptime() * 1000;
  assert.equal(at(`${process.pid}\n\nab\n`, Math.min(29 * 60000, boot)), true);
  assert.equal(at(`${process.pid}\n\ncd\n`, 31 * 60000), false, 'the longest true hold is some minutes');
  assert.equal(at(`${process.pid}\n\nef\n`, boot + 120000), false);
  assert.equal(at(`${process.pid}\n${mine}\n`, boot + 120000), !mine.startsWith('linux:'), 'Linux counts from the start of the PC');
  assert.equal(at(`${process.pid}\n${mine}\n`, Math.min(40 * 60000, boot)), true, 'a holder that is known has no limit');
  assert.equal(at('', 11000), false, 'a holder that died before it wrote its text');
  fs.rmSync(file);
  assert.equal(updateMoves(null), false, 'a checkout has no such lock');
  const other = w.program('hold');
  await until(() => other.out.includes('held'), 20000);
  assert.equal(lockUpdate(w.base), null);
  other.child.kill('SIGKILL'); await other.ended;
  const r = lockUpdate(w.base);
  assert.ok(r, 'the holder was killed');
  r();
});

world('U19 a disk with no hard links has the same lock, and the installer needs no start time', async (w) => {
  const file = w.at.lock; const real = fs.linkSync;
  try {
    for (const code of ['EPERM', 'ENOTSUP', 'ENOSYS', 'EISDIR']) {
      fs.linkSync = () => { throw Object.assign(new Error('x'), { code }); };
      const r = takeLock(file); assert.ok(r, code); assert.equal(takeLock(file), null, 'one holder'); r(); assert.ok(!fs.existsSync(file));
      fs.writeFileSync(file, DEAD); const next = takeLock(file); assert.ok(next, 'a dead one goes'); next();
    }
  } finally { fs.linkSync = real; }
  assert.equal(takeLock(file, null), null, 'a swap needs a start time');
  const r = lockUpdate(w.base, ''); assert.ok(r); assert.equal(updateMoves(w.base), true); assert.equal(lockUpdate(w.base), null); r();
  if (WIN) { // no PowerShell answers, so no start time reads
    const p = w.run([path.join(w.at.app, 'foreman.mjs'), 'folders', w.root]);
    assert.equal(await p.ended, 0, p.out);
  }
  fs.rmSync(w.at.dir, { recursive: true }); fs.writeFileSync(w.at.dir, '');
  const from = performance.now();
  await assert.rejects(takeFolders(w.base, 'installed nothing', 60000), /cannot write in .* so it installed nothing/);
  assert.ok(performance.now() - from < 20000, 'it says the cause at once');
  fs.rmSync(w.at.dir); fs.mkdirSync(w.at.dir);
});

world('U19 a held lock costs one question in 10 seconds', async (w) => {
  const other = w.program('hold');
  await until(() => other.out.includes('held'), 20000);
  let asked = 0; const [readFile, spawnIt] = [fs.readFileSync, cp.spawnSync];
  fs.readFileSync = (f, ...a) => { if (f === `/proc/${other.child.pid}/stat`) asked += 1; return readFile(f, ...a); };
  cp.spawnSync = (...a) => { asked += 1; return spawnIt(...a); };
  syncBuiltinESMExports();
  try {
    for (let i = 0; i < 5; i++) assert.equal(updateMoves(w.base), true);
    assert.equal(asked, 1);
  } finally { fs.readFileSync = readFile; cp.spawnSync = spawnIt; syncBuiltinESMExports(); }
});

for (const disk of ['', 'with no hard links']) world(`U19 many takers and dead holders${disk && ` on a disk ${disk}`}: two never hold the lock at one time`, async (w) => {
  const n = WIN ? 25 : 300;
  const all = [1, 2, 3, 4].map(() => w.program('locks', path.join(w.root, 'l'), path.join(w.root, 'inside'), String(n), disk));
  assert.deepEqual(await Promise.all(all.map((p) => p.ended)), [0, 0, 0, 0], all.map((p) => p.out).join('\n'));
  assert.ok(all.reduce((s, p) => s + Number(p.out), 0) > n / 4);
}, { timeout: 280000 });

world('U19 a start races the swap 200 times: no job starts in a swap, and none is lost', async (w) => {
  fs.writeFileSync(path.join(w.home, 'allowed.json'), JSON.stringify([w.work]));
  const env = { PATH: path.join(w.root, 'bin'), Path: path.join(w.root, 'bin') }; // no claude here, so no agent starts
  const main = path.join(w.at.app, 'foreman.mjs');
  const a = w.run([main, 'swaps'], { env });
  await until(() => a.out.includes('ready'), 20000);
  const b = w.run([main, 'starts', '200'], { env });
  assert.equal(await b.ended, 0, b.out);
  a.child.stdin.end(); await a.ended;
  const [swaps, starts] = [a.out, b.out].map((t) => JSON.parse(t.trim().split('\n').at(-1)));
  assert.deepEqual([starts.made, swaps.bad], [200, 0], JSON.stringify([swaps, starts]));
  assert.equal(fs.readdirSync(path.join(w.home, 'jobs')).length, 200);
  assert.ok(swaps.inside > 10 && starts.held > 10 && swaps.seen > 0, `they met: ${JSON.stringify([swaps, starts])}`);
}, { timeout: 580000 });

// ---- The quiet moment ----

world('U19 each kind of work stops the swap, in each home, and a home that does not read counts as work', async (w) => {
  const own = path.join(w.home); const other = path.join(w.root, 'other');
  const child = w.run(['-e', 'setInterval(() => {}, 1000)']);
  const now = new Date().toISOString(); const long = Date.now() - 20 * 60000;
  const job = (home, o, beat) => { const d = path.join(home, 'jobs', '0a1b2c3d'); fs.mkdirSync(d, { recursive: true }); fs.writeFileSync(path.join(d, 'job.json'), JSON.stringify({ id: '0a1b2c3d', agent: 'claude', status: 'running', turn: 1, startedAt: now, turnStartedAt: now, ...o })); if (beat) { fs.writeFileSync(path.join(d, 'heartbeat.1'), ''); fs.utimesSync(path.join(d, 'heartbeat.1'), beat / 1000, beat / 1000); } };
  const file = (home, n, t) => { const f = path.join(home, n); fs.mkdirSync(path.dirname(f), { recursive: true }); fs.writeFileSync(f, t); };
  const sid = crypto.randomUUID();
  const kinds = {
    'a job that runs': (h) => job(h, {}, Date.now()),
    'a job that does not answer': (h) => job(h, {}, Date.now() - 60000),
    'a lost job whose supervisor lives': (h) => job(h, { supervisorPid: child.child.pid }, long),
    'a session that works': (h) => { job(h, { status: 'done', bgId: 'aabbccdd' }); w.put('claude/jobs/aabbccdd/state.json', '{"state":"working"}'); },
    'an order in its checks': (h) => file(h, `forge/journal/${sid}.json`, JSON.stringify({ v: 1, startId: sid, state: 'checking', takenAt: now })),
    'an update of a CLI': (h) => file(h, 'agents-update.lock', `${process.pid}\n${startOf(process.pid)}\n`),
    'an open update order': (h) => file(h, `forge/updates/${sid}.json`, JSON.stringify({ v: 1, id: sid, agent: 'claude', state: 'running', takenAt: now })),
    'a list of jobs that does not read': (h) => { fs.rmSync(path.join(h, 'jobs'), { recursive: true, force: true }); file(h, 'jobs', 'x'); },
  };
  /** One swap that would go on: with no work it asks for the unit under the lock. */
  const goes = async (homes, o = {}) => {
    let asked = 0;
    const s = newSwap({ base: w.base, current: '0.1.0', keys: KEYS, say: () => {}, service: async () => true, homes: () => homes, times: { quiet: 0 }, unit: () => { asked += 1; return null; }, exit: () => assert.fail('no swap'), ...o });
    s.result('good');
    await s.before();
    return asked === 1;
  };
  fs.mkdirSync(other);
  assert.equal(await goes([own, other, path.join(w.root, 'none')]), true, 'no work');
  assert.ok(!fs.existsSync(path.join(w.root, 'none')), 'a look makes no home');
  const claim = w.program('claims');
  await until(() => claim.out.includes('ready'), 20000);
  assert.equal(await goes([own]), false, 'a start that was before the swap has the store lock, so the look waits for its job');
  assert.equal(await claim.ended, 0, claim.out);
  fs.rmSync(path.join(own, 'jobs'), { recursive: true, force: true });
  for (const [name, make] of Object.entries(kinds)) for (const home of [own, other]) {
    make(home);
    assert.equal(await goes([own, other]), false, `${name} in ${path.basename(home)}`);
    for (const n of ['jobs', 'forge', 'agents-update.lock']) fs.rmSync(path.join(home, n), { recursive: true, force: true });
    fs.rmSync(path.join(w.root, 'claude'), { recursive: true, force: true });
  }
  job(own, { supervisorPid: child.child.pid, startedAt: '2020-01-01T00:00:00Z', turnStartedAt: '2020-01-01T00:00:00Z' }, long);
  assert.equal(await goes([own]), true, 'a lost job from before the last start of this PC holds nothing');
  job(own, { supervisorPid: 999999 }, long);
  assert.equal(await goes([own]), true, 'a lost job whose supervisor is gone');
  assert.equal(works(), false);
});

world('U19 no swap with an old or a bad last sync, no runner token, another watcher, updates off, or a wait', async (w) => {
  let asked = 0; let at = 0; const wall = Date.now; const mono = performance.now.bind(performance);
  const make = (o = {}) => newSwap({ base: w.base, current: '0.1.0', keys: KEYS, say: () => {}, service: async () => true, homes: () => [w.home], unit: () => { asked += 1; return null; }, exit: () => assert.fail('no swap'), ...o });
  const go = async (s) => { asked = 0; await s.before(); return asked; };
  Date.now = () => wall() + at; performance.now = () => mono() + at;
  try {
    const s = make();
    assert.equal(await go(s), 0, 'no sync yet');
    s.result('good');
    assert.equal(await go(s), 0, 'the first look');
    at += 59000; assert.equal(await go(s), 0, '59 seconds');
    at += 2000; assert.equal(await go(s), 1, 'the second look, 61 seconds after the first');
    fs.writeFileSync(path.join(w.home, 'agents-update.lock'), `${process.pid}\n${startOf(process.pid)}\n`);
    assert.equal(await go(s), 0);
    fs.rmSync(path.join(w.home, 'agents-update.lock'));
    assert.equal(await go(s), 0, 'work between two looks starts the time again');
    s.result('down'); // the last good one is 61 seconds old, and it still counts
    at += 61000; assert.equal(await go(s), 1);
    at += 4 * 60000; assert.equal(await go(s), 0, 'the last good sync is older than 5 minutes');
    s.result('good');
    assert.equal(await go(s), 0, 'and the two looks begin again');
    const ready = async (o, before = () => {}) => { const x = make({ times: { quiet: 0 }, ...o }); x.result('good'); before(); return go(x); };
    assert.equal(await ready({}), 1);
    for (const v of [false, null]) assert.equal(await ready({ service: async () => v }), 0);
    assert.equal(await ready({ keys: [] }), 0, 'no key');
    w.save({ phase: 'ready' });
    assert.equal(await ready({}), 1);
    w.save({ nextTry: Date.now() + 60000 }); assert.equal(await ready({}), 1, 'the wait of the look is not the wait of the swap');
    w.save({ swaps: { version: '0.2.0', n: 3, next: Date.now() + 60000 }, failures: 0, nextTry: null }); assert.equal(await ready({}), 0, 'the wait of the swap, also after a good look');
    w.save({ swaps: { version: '0.1.9', n: 3, next: Date.now() + 60000 } }); assert.equal(await ready({}), 1, 'another version has its own wait');
    w.save({ swaps: { version: '0.2.0', n: 9, next: Date.now() + 3 * 86400000 } }); assert.equal(await ready({}), 1, 'a time that a wrong clock wrote');
    w.save({ swaps: null });
    fs.rmSync(path.join(w.home, 'connection-runner.json')); assert.equal(await ready({}), 0, 'no runner token');
    const slept = make({ times: { quiet: 0 } }); fs.writeFileSync(path.join(w.home, 'connection-runner.json'), '{}');
    slept.result('good'); Date.now = () => wall() + at + 6 * 60000;
    assert.equal(await go(slept), 0, 'a PC that slept: only the wall clock moved');
    w.save({ waits: Date.now() - 6 * 86400000 }); assert.equal(slept.note(), null);
    w.save({ waits: Date.now() - 8 * 86400000 }); assert.match(slept.note(), /waits for a moment when no agent works/);
  } finally { Date.now = wall; performance.now = mono; }
});

// ---- The swap ----

world('U20 the signature, each file, the floor and the refused versions are checked again, and none refuses the version', async (w) => {
  const look = (o = {}) => readyVersion({ base: w.base, current: '0.1.0', keys: KEYS, ...o });
  assert.equal(look(), '0.2.0');
  fs.writeFileSync(path.join(w.at.app, 'command.txt'), 'foreman\n'); fs.writeFileSync(path.join(w.at.next, 'command.txt'), 'foreman\n');
  assert.equal(look(), '0.2.0', 'a local file may be extra');
  const bad = {
    'a changed file': () => fs.appendFileSync(path.join(w.at.next, 'src/jobs.mjs'), ' '),
    'an extra file': () => fs.writeFileSync(path.join(w.at.next, 'x.mjs'), ''),
    'a file that is gone': () => fs.rmSync(path.join(w.at.next, 'src/jobs.mjs')),
    'a changed update file': () => fs.appendFileSync(w.at.manifest, ' '),
    'a higher floor': () => w.save({ floor: '0.3.0' }),
    'a refused version': () => w.save({ refused: ['0.2.0'] }),
  };
  const copy = path.join(w.root, 'copy'); fs.cpSync(w.base, copy, { recursive: true });
  for (const [name, make] of Object.entries(bad)) {
    fs.rmSync(w.base, { recursive: true }); fs.cpSync(copy, w.base, { recursive: true });
    make();
    assert.equal(look(), null, name);
    const refused = w.state().refused;
    const s = newSwap({ base: w.base, current: '0.1.0', keys: KEYS, say: () => {}, service: async () => true, homes: () => [w.home], times: { quiet: 0 }, unit: () => assert.fail(name), exit: () => assert.fail(name) });
    s.result('good'); await s.before();
    assert.deepEqual([w.state().phase, w.state().refused, w.folders()], ['none', refused, ['app 0.1.0', 'app.new 0.2.0']], name);
  }
});

world('U20 U22 with no save of the trial, and with no guard, nothing is swapped', async (w) => {
  const make = () => { const s = newSwap({ base: w.base, current: '0.1.0', keys: KEYS, say: (t) => said.push(t), service: async () => true, homes: () => [w.home], times: { quiet: 0, guard: 500 }, unit: () => w.unit, exit: () => assert.fail('no swap') }); s.result('good'); return s; };
  const said = [];
  const real = fs.renameSync;
  fs.renameSync = (a, b) => { if (b === w.at.state) throw Object.assign(new Error('x'), { code: 'ENOSPC' }); return real(a, b); };
  try { await make().before(); } finally { fs.renameSync = real; }
  assert.deepEqual([w.folders(), w.state().phase, fs.existsSync(w.at.guard)], [['app 0.1.0', 'app.new 0.2.0'], 'ready', false]);
  fs.mkdirSync(w.at.guard); // the guard cannot say who it is
  await make().before();
  const s = w.state();
  assert.deepEqual([w.folders(), s.phase, s.refused, s.failures, s.trial.outcome, s.later], [['app 0.1.0', 'app.new 0.2.0'], 'ready', [], 1, 'closed', 'kept']);
  assert.ok(s.nextTry > Date.now() + 9 * 60000 && s.nextTry <= Date.now() + 10 * 60000, 'the next look of U18');
  assert.ok(s.swaps.version === '0.2.0' && s.swaps.n === 1 && s.swaps.next > Date.now() + 9 * 60000, 'and the next swap of U20');
  w.save({ failures: 0, nextTry: null, swaps: { ...s.swaps, next: 0 } }); // a good look, and then the time came
  await make().before();
  assert.ok(w.state().swaps.n === 2 && w.state().swaps.next > Date.now() + 19 * 60000, 'two times as long');
  assert.equal(held(w.at.lock), false);
  assert.match(said.join('\n'), /could not put version 0\.2\.0 in its place/);
});

world('U20 a program that holds a folder: the old one comes back, the guard ends, and the next try waits', async (w) => {
  for (const [from, busy] of [[w.at.app, 'app'], [w.at.next, 'app.new']]) {
    w.save({ phase: 'ready', nextTry: null, failures: 0, swaps: null });
    const real = fs.renameSync; let tries = 0;
    fs.renameSync = (a, b) => { if (a === from) { tries += 1; throw Object.assign(new Error('x'), { code: 'EBUSY' }); } return real(a, b); };
    try {
      const s = newSwap({ base: w.base, current: '0.1.0', keys: KEYS, say: () => {}, service: async () => true, homes: () => [w.home], times: { quiet: 0, move: 600, limit: LIMIT }, unit: () => w.unit, exit: () => assert.fail('no swap') });
      s.result('good'); await s.before();
    } finally { fs.renameSync = real; }
    assert.ok(tries > 3, `${busy}: ${tries} tries`);
    assert.deepEqual([w.folders(), w.state().phase, w.state().trial.outcome, w.state().refused, w.state().failures], [['app 0.1.0', 'app.new 0.2.0'], 'ready', 'closed', [], 1], busy);
    assert.ok(!fs.existsSync(w.at.guard), 'the guard ended');
  }
});

world('U20 Windows: a program that runs from the folder stops no rename, and a current folder inside does', async (w) => {
  const inside = w.run(['-e', 'setInterval(() => {}, 1000)'], { cwd: w.at.app });
  await sleep(1000);
  const make = () => { const s = newSwap({ base: w.base, current: '0.1.0', keys: KEYS, say: () => {}, service: async () => true, homes: () => [w.home], times: { quiet: 0, move: 600 }, unit: () => w.unit, exit: () => assert.fail('no swap') }); s.result('good'); return s; };
  await make().before();
  assert.deepEqual([w.folders(), w.state().trial.outcome, guardLives(w.base)], [['app 0.1.0', 'app.new 0.2.0'], 'closed', false]);
  inside.child.kill(); await inside.ended;
}, { skip: !WIN });

world('U20 to U23 a good version: swap, trial, proof, and the end of it', async (w) => {
  fs.cpSync(w.at.app, w.at.old, { recursive: true }); // of an update before
  w.service();
  await w.closed();
  const s = w.state();
  assert.deepEqual([s.phase, s.trial.outcome, s.failures, s.nextTry, s.refused, s.waits, s.swaps, s.later], ['none', 'proven', 0, null, [], null, null, 'kept']);
  await until(() => !fs.existsSync(w.at.guard), 5000); // the guard removes its own file, and the old watcher its lock
  await until(() => !fs.existsSync(w.at.lock), 5000); // the new watcher can hold it for a moment, to delete a folder
  assert.ok(w.folders().includes('app 0.2.0') && w.folders().includes('app.old 0.1.0'), 'the old program stays');
  await until(() => w.said().some((l) => l.endsWith('screen')), 20000);
  await until(() => !w.folders().includes('gone'), 20000);
  assert.deepEqual(w.folders(), ['app 0.2.0', 'app.old 0.1.0']);
  const said = w.said();
  const [pid] = said.filter((l) => l.startsWith('0.2.0') && l.includes('syncs')).map((l) => l.split(' ')[1]);
  assert.equal(new Set(said.filter((l) => l.startsWith('0.2.0')).map((l) => l.split(' ')[1])).size, 1, 'one new watcher the whole time');
  assert.ok(said.some((l) => l === `0.2.0 ${pid} syncs good trial true`), 'in the trial');
  await until(() => w.said().at(-1).endsWith('trial false'), 20000);
  assert.equal(said.filter((l) => l.endsWith('screen')).length, 1, 'the screen starts again one time');
  const old = said.filter((l) => l.startsWith('0.1.0')).at(-1);
  assert.match(old, /takes the place of 0\.1\.0/, 'the renames are the last act of the old program');
  assert.match(read(path.join(w.home, 'forge', 'forge.log')), /0\.2\.0 is proven/);
});

// ---- The outcome table ----

test('U23 the outcome table, row by row', () => {
  const p = (result, good = false) => ({ result, good });
  const on = { lives: true, clock: PARTS.trial, good: 0 }; const off = { ...on, lives: false };
  const back = (why, refuse) => ({ outcome: 'back', why, refuse });
  assert.deepEqual(decide({ ...on, clock: 40, good: 30, proof: p('good', true) }), { outcome: 'proven' });
  assert.equal(decide({ ...on, clock: 200, good: 29, proof: p('good', true) }), null, 'the 30 seconds go on after the end of the trial');
  for (const k of ['down', 'busy', 'redirect', 'signin', 'revoked', 'refused', 'changed', 'token', 'held']) for (const x of [on, off]) {
    assert.deepEqual(decide({ ...x, proof: p(k) }), back(k, false), k);
    assert.equal(decide({ ...x, clock: 179, proof: p(k) }), null, `${k} before the end`);
  }
  assert.equal(decide({ ...on, clock: 599, proof: p(null) }), null);
  assert.deepEqual(decide({ ...on, clock: 600, proof: p(null) }), back('no_result', false));
  assert.deepEqual(decide({ ...off, proof: p('good', true) }), back('ended', false));
  assert.deepEqual(decide({ ...off, proof: p(null, true) }), back('ended', false), 'an earlier process had a good answer, and the later one none');
  assert.deepEqual(decide({ ...on, clock: 0, proof: p('bad_body') }), back('bad_body', true));
  assert.deepEqual(decide({ ...off, clock: 0, proof: p('bad_body') }), back('bad_body', true));
  for (const k of ['local', 'a word of a later version']) assert.deepEqual(decide({ ...on, proof: p(k) }), back('local', true));
  assert.deepEqual(decide({ ...off, proof: null }), back('no_proof', true));
  assert.deepEqual(decide({ ...off, proof: p(null) }), back('ended_early', true));
  assert.equal(decide({ ...off, clock: 179, proof: null }), null);
  for (const n of [0, 1, 2, 5, 9, 40]) assert.equal(nextWait(n), waitMs(n));
  const swaps = { version: '0.2.0', n: 3, next: 0 };
  assert.deepEqual([nextSwap({ swaps }, '0.2.0').n, nextSwap({ swaps }, '0.3.0').n, nextSwap({}, '0.2.0').n], [4, 1, 1], 'another version starts at one');
});

test('U23 each error has its word, and a cause outside the version says so where it is thrown', () => {
  for (const k of /** @type {any[]} */ (['down', 'busy', 'redirect', 'signin', 'revoked', 'refused', 'bad_body'])) assert.equal(trialWord(new MetoriteError(k)), k);
  assert.equal(trialWord(new MetoriteError('notyet')), 'down');
  for (const k of /** @type {any[]} */ (['changed', 'token', 'held'])) assert.equal(trialWord(outside(new Error('x'), k)), k);
  for (const e of [new Error('x'), new TypeError('x'), null, undefined]) assert.equal(trialWord(e), 'local');
});

/** One return with real processes: the new version behaves as `how`, and the old one comes back. */
const back = (name, how, why, refuse, more = {}) => world(`U23 U24 ${name}: the old program comes back${refuse ? ', and the version is refused' : ''}`, async (w) => {
  w.cfg({ '0.2.0': how, ...more.cfg });
  if (more.setup) more.setup(w);
  w.service();
  await w.closed();
  await runs(w, '0.1.0');
  const s = w.state();
  assert.deepEqual([s.trial.outcome, s.trial.why, s.refused, s.phase, s.failures], ['back', why, refuse ? ['0.2.0'] : [], 'none', 1]);
  assert.ok(s.nextTry > Date.now() + 8 * 60000 && s.swaps.version === '0.2.0' && s.swaps.next > Date.now() + 8 * 60000);
  assert.deepEqual(w.folders().filter((n) => n !== 'app.bad 0.2.0'), ['app 0.1.0']);
  const pids = [...new Set(w.said().filter((l) => l.startsWith('0.2.0')).map((l) => Number(l.split(' ')[1])))];
  assert.ok(pids.length > 0 && pids.every((p) => !alive(p)), 'no process of the new version lives');
  await until(() => w.said().some((l) => l.endsWith('screen')), 20000);
  await until(() => w.state().trial.count === false || refuse, 20000);
  assert.deepEqual(w.state().returns ?? null, refuse ? null : { version: '0.2.0', n: 1 }, 'a return counts only when it did not refuse the version');
  assert.match(read(path.join(w.home, 'forge', 'forge.log')), new RegExp(`gave no proof: ${why}`));
}, { timeout: 170000 });
back('no answer of Metorite', { words: ['down'] }, 'down', false);
back('a report that Metorite does not accept', { words: ['good', 'bad_body'], gap: 50 }, 'bad_body', true);
back('an error of this machine', { words: ['local'] }, 'local', true);
back('a program that does not start', { throws: true }, 'no_proof', true);
back('a program that hangs before its first act', { hang: true }, 'no_proof', true);
back('a program that says it lives, and nothing more', { silent: true }, 'no_result', false);
back('a program that ends after each good answer', { words: ['good'], after: 0 }, 'ended', false);

world('U23 the third return that counts refuses the version, and one whose next sync fails does not count', async (w) => {
  const returned = () => w.save({ phase: 'none', trial: { id: 'aa', version: '0.2.0', from: '0.1.0', by: DEAD, service: w.unit, outcome: 'back', why: 'down', refuse: false, count: true } });
  const old = async (word) => { const s = newSwap({ base: w.base, current: '0.1.0', keys: KEYS, say: () => {}, homes: () => [w.home], service: async () => true }); await s.before(); assert.equal(w.state().trial.count, true, 'it waits for a sync'); s.result(word); s.result('good'); await s.before(); await s.before(); return [w.state().returns?.n ?? 0, w.state().refused, w.state().trial.count]; };
  returned(); assert.deepEqual(await old('good'), [1, [], false]);
  returned(); assert.deepEqual(await old('down'), [1, [], false], 'the first sync decides');
  returned(); assert.deepEqual(await old('good'), [2, [], false]);
  returned(); assert.deepEqual(await old('good'), [3, ['0.2.0'], false]);
  w.save({ refused: [], returns: { version: '0.1.9', n: 2 } });
  returned(); assert.deepEqual(await old('good'), [1, [], false], 'each version has its own count');
});

// ---- A crash at each step ----

for (const cut of ['trial', 'aside', 'guard', 'first', 'second']) world(`U20 U22 a crash after the step "${cut}" of the swap ends with a program that runs`, async (w) => {
  fs.cpSync(w.at.app, w.at.old, { recursive: true });
  fs.writeFileSync(w.env.FOREMAN_TEST_CUT, cut);
  w.service();
  const s = await w.closed() && w.state();
  assert.ok(!fs.existsSync(w.env.FOREMAN_TEST_CUT), 'the crash came');
  assert.deepEqual([s.trial.outcome, s.refused, s.trial.count ?? false], [cut === 'second' ? 'proven' : cut === 'first' ? 'back' : 'closed', [], false]);
  await runs(w, cut === 'second' ? '0.2.0' : '0.1.0');
  assert.ok(w.folders().includes(cut === 'second' ? 'app 0.2.0' : 'app 0.1.0'));
  if (cut !== 'second') assert.ok(s.nextTry > Date.now() + 8 * 60000, 'the next try waits');
});

for (const cut of ['outcome', 'bad', 'back', 'ended']) world(`U21 U24 a crash of the guard after the step "${cut}" of the return ends with the old program`, async (w) => {
  w.cfg({ '0.2.0': { words: ['bad_body'] } });
  fs.writeFileSync(w.env.FOREMAN_TEST_CUT, cut);
  w.service();
  await w.closed();
  assert.ok(!fs.existsSync(w.env.FOREMAN_TEST_CUT), 'the crash came');
  await runs(w, '0.1.0');
  assert.ok(w.folders().includes('app 0.1.0'));
  assert.deepEqual([w.state().refused, w.state().trial.outcome], [['0.2.0'], 'back']);
});

// The guard alone dies, and the new version never starts. Only `foreman.mjs` itself can bring the old program back then.
for (const [name, when] of [['at once', 0], ['in the trial', 700], ['late in the trial', 3000], ['with the service, as at a restart of the PC', -1]]) world(`U21 the guard is ended ${name}, and the new version crashes at each start: the old program comes back`, async (w) => {
  await real(w);
  fs.copyFileSync(FIX('swap-program.mjs'), path.join(w.at.app, 'foreman.mjs')); // the old one swaps with no Metorite
  fs.appendFileSync(path.join(w.at.next, 'src', 'watch.mjs'), '\nthrow new Error("a release that is broken");\n');
  const offer = offerOf(w.at.next); fs.writeFileSync(w.at.manifest, offer); fs.writeFileSync(w.at.signature, crypto.sign(null, offer, key.privateKey));
  let service = w.service();
  await until(() => versionIn(w.at.app) === '0.2.0' && fs.existsSync(w.at.guard), 60000);
  await sleep(Math.max(0, when));
  if (when < 0) { service.child.stdin.end(); await service.ended; }
  const first = read(w.at.guard); endOne(first); await until(() => match(first) === 'different');
  if (when < 0) { assert.equal(w.state().phase, 'trial'); service = w.service(); }
  await w.closed();
  await runs(w, '0.1.0');
  assert.deepEqual([w.state().trial.outcome, w.state().trial.why, w.state().refused, versionIn(w.at.app)], ['back', 'no_proof', ['0.2.0'], '0.1.0']);
}, { timeout: 170000 });

// ---- The trial and the guard ----

world('U21 the guard dies in a trial: the watcher starts it again, one at a time, and with a new limit', async (w) => {
  w.cfg({ '0.2.0': { words: ['down'] }, times: { quiet: 100, limit: 20000 } });
  w.service();
  await until(() => w.said().some((l) => l.startsWith('0.2.0') && l.includes('syncs')), 60000);
  const first = read(w.at.guard);
  endOne(first);
  const second = await until(() => read(w.at.guard) !== first && read(w.at.guard), 30000);
  assert.equal(match(second), 'same');
  await sleep(1500);
  assert.equal(read(w.at.guard), second, 'one living guard is enough');
  assert.equal(second.split('\n')[2], w.state().trial.id);
  await until(() => w.said().some((l) => l.includes('The check of this new Foreman goes on')), 20000);
  w.cfg({ '0.2.0': { words: ['down'] } });
  await w.closed();
  assert.equal(w.state().trial.why, 'down');
});

world('U21 a guard whose start time does not read counts as living, and a held lock starts no guard', async (w) => {
  w.trial(); w.swapped();
  const s = newSwap({ base: w.base, current: '0.2.0', keys: KEYS, say: () => {}, homes: () => [w.home], service: async () => true, unit: () => w.unit, times: { limit: LIMIT } });
  await s.begin();
  fs.writeFileSync(w.at.guard, `${process.pid}\n\naa\n`);
  assert.equal(await s.before(), false);
  assert.equal(read(w.at.guard), `${process.pid}\n\naa\n`);
  fs.rmSync(w.at.guard);
  const other = w.program('hold');
  await until(() => other.out.includes('held'), 20000);
  await s.before();
  assert.ok(!fs.existsSync(w.at.guard), 'another one moves the folders');
  const p = w.run([path.join(w.at.app, 'foreman.mjs'), 'watch'], { env: { FOREMAN_SERVICE: w.unit } });
  await until(() => w.said().some((l) => l.startsWith('0.2.0') && l.includes('syncs')), 40000);
  assert.ok(!fs.existsSync(w.at.guard), 'also at the start of the program');
  p.child.kill('SIGKILL'); await p.ended;
  other.child.stdin.end(); await other.ended;
  await s.before();
  assert.equal(guardLives(w.base), true);
  const old = new Date(Date.now() - 20 * 60000); fs.utimesSync(w.at.guard, old, old);
  await until(() => fs.existsSync(w.at.guard) && Date.now() - fs.statSync(w.at.guard).mtimeMs < 60000, LIMIT);
});

world('U21 a trial of another version is closed by the saved outcome, or with none and no refusal', async (w) => {
  const old = () => newSwap({ base: w.base, current: '0.1.0', keys: KEYS, say: () => {}, homes: () => [w.home], service: async () => true, unit: () => w.unit });
  w.trial(); assert.equal(old().trial(), true, 'also the old program starts nothing now');
  await old().before();
  assert.deepEqual([w.state().phase, w.state().trial.outcome, w.state().refused, w.state().failures], ['ready', 'closed', [], 1]);
  w.trial({ outcome: 'back', why: 'local', refuse: true }); await old().before();
  assert.deepEqual([w.state().phase, w.state().trial.outcome, w.state().refused, w.state().failures], ['none', 'back', ['0.2.0'], 2]);
  w.trial(); fs.writeFileSync(w.at.guard, `${process.pid}\n${startOf(process.pid)}\naa\n`); await old().before();
  assert.equal(w.state().phase, 'trial', 'a living guard decides');
});

world('U21 a trial with no end: no service holds no order, and 30 minutes with no guard close it', async (w) => {
  const s = newSwap({ base: w.base, current: '0.2.0', keys: KEYS, say: () => {}, homes: () => [w.home], service: async () => true, unit: () => { if (blind) throw new Error('x'); return fs.existsSync(w.unit) ? w.unit : null; }, times: { limit: LIMIT } });
  let blind = false; const late = Date.now() - 31 * 60000;
  w.trial(); w.swapped();
  assert.equal(s.trial(), true); assert.match(s.note(), /checks its new version/);
  const text = read(w.at.state);
  fs.writeFileSync(w.at.state, '{'); assert.equal(s.trial(), true, 'one read that fails starts no job'); fs.writeFileSync(w.at.state, text);
  fs.renameSync(w.unit, `${w.unit}.x`); assert.equal(s.trial(), false, 'nothing decides it now'); blind = true; assert.equal(s.trial(), false); fs.renameSync(`${w.unit}.x`, w.unit);
  assert.equal(s.trial(), true, 'a service manager that does not say it starts no job'); blind = false;
  w.trial({ at: late }); assert.equal(s.trial(), false);
  fs.writeFileSync(w.at.guard, `${process.pid}\n${startOf(process.pid)}\naa\n`); assert.equal(s.trial(), true, 'a guard still works');
  await s.before(); assert.equal(w.state().phase, 'trial');
  fs.rmSync(w.at.guard);
  await s.before();
  assert.deepEqual([w.state().phase, w.state().trial.outcome, w.state().refused, fs.existsSync(w.at.guard)], ['none', 'closed', [], false]);
  w.trial({ at: late, outcome: 'back', why: 'local', refuse: true }); await s.before();
  assert.ok(fs.existsSync(w.at.guard), 'a return that did not end goes on');
  assert.match(s.note(), /goes back to its version before/);
  await w.closed();
  assert.deepEqual([w.state().refused, versionIn(w.at.app)], [['0.2.0'], '0.1.0']);
});

world('U15 a watcher in a terminal writes nothing of an update', async (w) => {
  const make = (current) => newSwap({ base: w.base, current, keys: KEYS, say: () => {}, homes: () => [w.home], service: async () => false, unit: () => w.unit, screen: () => assert.fail('screen') });
  w.trial(); w.swapped(); let was = read(w.at.state);
  const s = make('0.2.0'); await s.begin(); s.result('good'); await s.before();
  assert.deepEqual([read(w.at.state), fs.existsSync(w.at.proof), fs.existsSync(w.at.guard)], [was, false, false]);
  w.trial({ version: '0.3.0' }); was = read(w.at.state); await s.before(); assert.equal(read(w.at.state), was, 'it closes no trial');
  w.trial({ outcome: 'back', count: true, screen: true }); w.save({ phase: 'none' }); was = read(w.at.state);
  fs.mkdirSync(path.join(w.base, 'app.gone-0a1b2c3d'));
  const o = make('0.2.0'); o.result('good'); await o.before(); await o.before();
  assert.deepEqual([read(w.at.state), fs.existsSync(path.join(w.base, 'app.gone-0a1b2c3d'))], [was, true]);
});

world('U23 one read of the state or one write of the proof that fails does not end the proof', async (w) => {
  const make = () => newSwap({ base: w.base, current: '0.2.0', keys: KEYS, say: () => {}, homes: () => [w.home], service: async () => true, unit: () => w.unit });
  const word = () => JSON.parse(read(w.at.proof) || '{}').result;
  w.trial(); w.swapped(); const text = read(w.at.state);
  const s = make(); fs.writeFileSync(w.at.state, '{'); await s.begin(); assert.equal(word(), undefined);
  fs.writeFileSync(w.at.state, text); s.result('down'); assert.equal(word(), 'down', 'the start did not read it');
  fs.writeFileSync(w.at.state, '{'); s.result('busy'); fs.writeFileSync(w.at.state, text); s.result('good');
  assert.equal(word(), 'good', 'and a later read did not');
  fs.rmSync(w.at.proof); fs.mkdirSync(w.at.proof); s.result('bad_body'); fs.rmdirSync(w.at.proof); assert.equal(word(), undefined);
  await until(() => word() === 'bad_body', 10000);
});

world('U21 another version in the folder ends the watcher, and a folder that is gone comes back', async (w) => {
  const s = newSwap({ base: w.base, current: '0.1.0', keys: KEYS, say: () => {}, homes: () => [w.home], service: async () => false });
  assert.equal(await s.before(), false);
  fs.renameSync(w.at.app, w.at.old);
  fs.renameSync(w.at.next, w.at.app); const h = w.program('hold'); await until(() => h.out.includes('held'), 20000); fs.renameSync(w.at.app, w.at.next);
  assert.equal(await s.before(), false, 'the installer works');
  h.child.stdin.end(); await h.ended;
  fs.writeFileSync(w.at.guard, `${process.pid}\n${startOf(process.pid)}\naa\n`);
  assert.equal(await s.before(), false, 'the guard does it');
  fs.rmSync(w.at.guard);
  assert.equal(await s.before(), true);
  assert.deepEqual(w.folders(), ['app 0.1.0', 'app.new 0.2.0']);
  w.swapped();
  assert.equal(await s.before(), true);
});

world('U22 the guard changes no folder when the swap did not begin, when no service is here, or while the old watcher lives', async (w) => {
  w.trial();
  assert.equal(await w.guard().ended, 0);
  assert.deepEqual([w.folders(), w.state().trial.outcome, w.state().refused, w.state().phase], [['app 0.1.0', 'app.new 0.2.0'], 'closed', [], 'ready']);
  const old = w.run(['-e', 'setInterval(() => {}, 1000)']);
  w.trial({ by: `${old.child.pid}\n${startOf(old.child.pid)}` });
  fs.renameSync(w.at.app, w.at.old);
  const g = w.guard(100000); // a busy Windows PC needs many seconds for each start time, and the guard waits 10 of its minutes for the old watcher
  await until(() => fs.existsSync(w.at.guard), 60000); await sleep(1500);
  assert.deepEqual(w.folders(), ['app.new 0.2.0', 'app.old 0.1.0'], 'the old watcher still works');
  old.child.kill('SIGKILL'); await g.ended;
  assert.deepEqual([w.folders(), w.state().trial.why, w.state().refused, w.state().trial.count], [['app 0.1.0', 'app.new 0.2.0'], 'cut', [], false]);
  w.trial(); w.swapped(); fs.rmSync(w.unit);
  assert.equal(await w.guard().ended, 0);
  assert.deepEqual([w.folders(), w.state().phase, w.state().trial.outcome], [['app 0.2.0', 'app.old 0.1.0'], 'trial', null], 'the trial goes on at the next install of the service');
  assert.equal(await w.run([path.join(SOURCE, 'src/selfupdate/guard.mjs'), w.base, w.home, w.unit, '9']).ended, 2, 'no argument has a default');
  assert.equal(await w.run([path.join(SOURCE, 'src/selfupdate/guard.mjs'), 'base', w.home, w.unit, '9', '']).ended, 2);
});

world('U23 a person stops the service in a trial: the old program comes back, and nothing counts', async (w) => {
  fs.writeFileSync(path.join(w.root, 'stopped'), 'inactive');
  for (const proof of [null, { result: null, good: false }, { result: 'good', good: true }]) {
    w.trial(); w.swapped(); fs.rmSync(w.at.proof, { force: true });
    if (proof) fs.writeFileSync(w.at.proof, JSON.stringify({ trial: 'aa', version: '0.2.0', pid: 999999, start: 'linux:1', ...proof }));
    assert.equal(await w.guard(3000, DEAD).ended, 0);
    const s = w.state();
    assert.deepEqual([s.trial.outcome, s.trial.why, s.trial.count, s.refused, s.swaps ?? null, versionIn(w.at.app)], ['back', 'stopped', false, [], null, '0.1.0']);
    fs.rmSync(w.at.next, { recursive: true, force: true }); fs.renameSync(path.join(w.base, 'app.bad'), w.at.next);
  }
  // A fault that the version showed before the stop still refuses it.
  w.trial(); w.swapped(); fs.writeFileSync(w.at.proof, JSON.stringify({ trial: 'aa', version: '0.2.0', pid: 999999, start: 'linux:1', result: 'bad_body', good: false }));
  assert.equal(await w.guard(3000, DEAD).ended, 0);
  assert.deepEqual([w.state().trial.why, w.state().refused], ['bad_body', ['0.2.0']]);
  if (process.platform !== 'linux') return;
  fs.rmSync(w.at.next, { recursive: true, force: true }); fs.renameSync(path.join(w.base, 'app.bad'), w.at.next);
  w.trial(); w.save({ refused: [] }); w.swapped(); fs.rmSync(w.at.proof); fs.writeFileSync(path.join(w.root, 'stopped'), 'failed');
  assert.equal(await w.guard(3000).ended, 0);
  assert.deepEqual([w.state().trial.why, w.state().refused], ['no_proof', ['0.2.0']], 'a unit that crashed was not stopped');
});

world('U23 a new process with a good answer starts the 30 seconds again', async (w) => {
  const kid = () => w.run(['-e', 'setInterval(() => {}, 1000)']);
  const prove = (k) => fs.writeFileSync(w.at.proof, JSON.stringify({ trial: 'aa', version: '0.2.0', pid: k.child.pid, start: startOf(k.child.pid), result: 'good', good: true }));
  w.trial(); w.swapped();
  const [a, b] = [kid(), kid()]; prove(a);
  const g = w.guard(120000); // 30 seconds are 20 here
  await until(() => fs.existsSync(w.at.guard), 60000); await sleep(12000);
  prove(b); a.child.kill('SIGKILL'); const at = performance.now();
  assert.equal(await g.ended, 0);
  assert.equal(w.state().trial.outcome, 'proven');
  assert.ok(performance.now() - at > 18000, 'the time of the first process does not count');
});

world('U23 the guard ignores a proof of another trial or version, and it never ends a process with another start time', async (w) => {
  const other = w.run(['-e', 'setInterval(() => {}, 1000)']);
  const proof = (o) => fs.writeFileSync(w.at.proof, JSON.stringify({ trial: 'aa', version: '0.2.0', pid: other.child.pid, start: startOf(other.child.pid), result: 'good', good: true, ...o }));
  for (const [o, why, refuse] of [[{ trial: 'bb', start: '' }, 'no_proof', true], [{ version: '0.3.0' }, 'no_proof', true], [{ start: `${startOf(process.pid).replace(/\d+$/, '1')}` }, 'ended', false], [{ start: '', result: 'down' }, 'down', false]]) {
    w.trial(); w.swapped(); w.save({ refused: [] }); proof(o);
    assert.equal(await w.guard(3000).ended, 0);
    const s = w.state();
    assert.deepEqual([s.trial.outcome, s.trial.why, s.refused], ['back', why, refuse ? ['0.2.0'] : []], JSON.stringify(o));
    assert.ok(alive(other.child.pid), 'the process of another one lives');
    fs.rmSync(w.at.next, { recursive: true, force: true }); fs.renameSync(path.join(w.base, 'app.bad'), w.at.next);
  }
});

world('U24 the second rename fails: the new version stays in its place, and the window says what to do', async (w) => {
  w.trial(); w.swapped(); fs.rmSync(w.at.old, { recursive: true });
  assert.equal(await w.guard(1500).ended, 0);
  assert.deepEqual([w.folders(), w.state().trial.outcome, w.state().phase, w.state().refused], [['app 0.2.0'], 'stays', 'none', ['0.2.0']]);
  const s = newSwap({ base: w.base, current: '0.2.0', keys: KEYS, say: () => {}, homes: () => [w.home] });
  assert.match(s.note(), /Run the install command again/);
});

world('U24 when the old program cannot come back, the new one goes to its place again before the next try. A state that does not save stops no return', async (w) => {
  w.trial(); w.swapped();
  const real = fs.renameSync; const steps = []; let fails = 1; let saves = 0;
  fs.renameSync = (a, b) => {
    if (b === w.at.state && !steps.length) { saves += 1; throw Object.assign(new Error('x'), { code: 'ENOSPC' }); }
    if (![a, b].includes(w.at.app)) return real(a, b);
    steps.push(`${path.basename(a)} > ${path.basename(b)}`);
    if (a === w.at.old && fails-- > 0) throw Object.assign(new Error('x'), { code: 'EBUSY' });
    return real(a, b);
  };
  try { await guard(w.base, w.home, w.unit, 1500); } finally { fs.renameSync = real; }
  assert.equal(saves, 1, 'the outcome did not save before the return');
  assert.deepEqual(steps, ['app > app.bad', 'app.old > app', 'app.bad > app', 'app > app.bad', 'app.old > app']);
  assert.deepEqual([w.folders(), w.state().trial.outcome], [['app 0.1.0', 'app.bad 0.2.0'], 'back']);
});

world('U24 a program holds the folder: the tries go on, further apart, and no lock waits between them', async (w) => {
  w.trial(); w.swapped();
  const real = fs.renameSync; const tries = []; let free = 0; let refused = null;
  fs.renameSync = (a, b) => {
    if (a !== w.at.app) return real(a, b);
    tries.push(performance.now()); refused = w.state().refused;
    if (tries.length < 7) throw Object.assign(new Error('x'), { code: 'EBUSY' });
    return real(a, b);
  };
  const look = setInterval(() => { if (tries.length && !fs.existsSync(w.at.lock)) free += 1; }, 5);
  try { await guard(w.base, w.home, w.unit, 9000); } finally { fs.renameSync = real; clearInterval(look); }
  assert.deepEqual([refused, w.folders(), w.state().trial.outcome], [['0.2.0'], ['app 0.1.0', 'app.bad 0.2.0'], 'back'], 'refused before the first rename');
  assert.ok(tries[6] - tries[5] > 1.5 * (tries[4] - tries[3]) && free > 20, JSON.stringify([tries, free]));
});

/** The process ids of the screens of this case. Only this case has its folder in a command line. */
function screens(w) {
  const ours = (/** @type {string} */ line) => line.includes(path.basename(w.root)) && /foreman\.mjs"?\s+screen\s*$/.test(line);
  if (process.platform === 'linux') return fs.readdirSync('/proc').filter((n) => /^\d+$/.test(n) && ours(read(`/proc/${n}/cmdline`).replaceAll('\0', ' '))).map(Number);
  const list = WIN ? cp.spawnSync('powershell.exe', ['-NoProfile', '-NonInteractive', '-Command', "Get-CimInstance Win32_Process -Filter \"Name='node.exe'\" | ForEach-Object { \"$($_.ProcessId) $($_.CommandLine)\" }"], { encoding: 'utf8', windowsHide: true, timeout: 60000 })
    : cp.spawnSync('/bin/ps', ['-axww', '-o', 'pid=,args='], { encoding: 'utf8', timeout: 15000 });
  assert.equal(list.status, 0, 'the list of processes');
  return list.stdout.split('\n').map((l) => l.trim()).filter(ours).map((l) => Number(l.split(' ')[0]));
}
/** End `foreman follow` first, because it starts a screen. Then end each screen, also one that did not write its file yet, and wait for its end. */
async function endScreens(w, p) {
  if (p && p.code === undefined) { p.child.kill('SIGKILL'); await p.ended; }
  for (const pid of screens(w)) { const text = `${pid}\n${startOf(pid)}`; if (screens(w).includes(pid)) endOne(text); }
  await until(() => !screens(w).length, 20000, 500);
}
const freePort = () => new Promise((r) => { const s = net.createServer(); s.listen(0, '127.0.0.1', () => { const { port } = /** @type {any} */ (s.address()); s.close(() => r(String(port))); }); });

world('U24 foreman watch and foreman follow leave the folder of the program', async (w) => {
  await real(w);
  w.env.FOREMAN_SCREEN_PORT = await freePort();
  let p; try { for (const cmd of ['watch', 'follow']) {
    p = w.run([path.join(w.at.app, 'foreman.mjs'), cmd], { cwd: w.at.app });
    const out = () => { try { if (!WIN) return !fs.readlinkSync(`/proc/${p.child.pid}/cwd`).startsWith(w.base); fs.renameSync(w.at.app, w.at.old); fs.renameSync(w.at.old, w.at.app); return true; } catch { return false; } };
    await until(() => p.code !== undefined || out(), 30000);
    assert.equal(p.code, undefined, `${cmd}: ${p.out}`);
    p.child.kill('SIGKILL'); await p.ended;
  } } finally { await endScreens(w, p); }
}, { skip: process.platform === 'darwin' });

world('U24 an app.bad of before gets another name, and unused old folders go', async (w) => {
  fs.cpSync(w.at.next, path.join(w.base, 'app.bad'), { recursive: true }); fs.writeFileSync(path.join(w.base, 'app.bad', 'first'), '');
  w.trial(); w.swapped();
  assert.equal(await w.guard(1500).ended, 0);
  assert.deepEqual(w.folders(), ['app 0.1.0', 'app.bad 0.2.0', 'gone']);
  assert.ok(!fs.existsSync(path.join(w.base, 'app.bad', 'first')));
  w.put('x', ''); fs.mkdirSync(path.join(w.base, 'app.gone-mine'));
  // An app that runs from a folder of before: Windows opens its file for no write.
  const gone = fs.readdirSync(w.base).find((n) => /^app\.gone-[0-9a-f]/.test(n));
  const exe = path.join(w.base, gone, 'foreman-app.exe'); fs.copyFileSync(process.execPath, exe); fs.chmodSync(exe, 0o755);
  const app = spawn(exe, ['-e', 'setInterval(() => {}, 1000)'], { stdio: 'ignore', cwd: w.user, windowsHide: true });
  await sleep(500);
  const clean = async () => { const s = newSwap({ base: w.base, current: '0.1.0', keys: KEYS, say: () => {}, homes: () => [w.home], service: async () => true, screen: async () => false }); w.save({ trial: null }); await s.before(); return fs.readdirSync(w.base).filter((n) => /bad|gone/.test(n)).sort(); };
  try {
    assert.deepEqual(await clean(), [gone, 'app.gone-mine'].sort(), 'the one in use stays, and a name that is not ours too');
    assert.ok(fs.existsSync(path.join(w.base, gone, 'foreman.mjs')), 'and whole');
  } finally { app.kill('SIGKILL'); await new Promise((r) => { app.on('exit', r); }); }
  assert.deepEqual(await clean(), ['app.gone-mine']);
});

world('U22 the guard loads only modules of Node, and its write keeps each key that it does not know', async (w) => {
  const text = read(path.join(SOURCE, 'src', 'selfupdate', 'guard.mjs'));
  const from = [...text.matchAll(/^import .* from '([^']+)';/gm)].map((m) => m[1]);
  assert.deepEqual(from.filter((n) => !n.startsWith('node:')), []);
  assert.equal(from.length, (text.match(/\bimport\b(?!\.meta)/g) ?? []).length, 'and nothing later');
  assert.doesNotMatch(text, /\brequire\b|getBuiltinModule/);
  w.trial(); w.swapped();
  await w.guard(1500).ended;
  assert.deepEqual([w.state().later, w.state().floor], ['kept', '0.2.0']);
});

// ---- The installer, `foreman uninstall` and the service ----

/** The world of setup.mjs: no real service manager, no screen, and the profile of the case. */
const setup = (w, o = {}) => {
  const seen = [];
  return { seen, home: w.user, uid: 501, node: process.execPath, program: w.at.app, cwd: w.root, lockMs: 1000, find: (n) => path.join(w.root, 'bin', n), say: () => {}, ask: async () => '', line: async () => '', env: { ...w.env, FOREMAN_SCREEN: '0' }, stopScreen: async () => { seen.push('screen'); return false; }, startScreen: () => {},
    run: (cmd, args) => { const t = args.join(' '); if (/powershell/i.test(cmd)) return { status: 0, stdout: 'False' }; if (t.endsWith('connect --code')) { seen.push(`connect ${fs.existsSync(w.at.lock) ? 'locked' : 'free'}`); return { status: 0, stdout: 'x\nProject: 0aaaaaaa-2222-4333-8444-555555555555\n' }; } if (t.includes('service')) seen.push(`${/service (\w+)$/.exec(t)?.[1] ?? 'manager'} ${held(w.at.lock) ? 'locked' : 'free'}`); return /is-active|is-enabled|Query|show-user/.test(t) ? { status: 1, stdout: 'inactive' } : { status: 0, stdout: 'x\n' }; }, ...o };
};

world('U25 the installer ends the guard and closes the trial, and it holds the lock until the old service has ended', async (w) => {
  w.trial(); w.swapped(); w.guard(100000);
  await until(() => guardLives(w.base), 20000);
  const o = setup(w, { ask: () => assert.fail('no sign-in here'), line: async () => { o.seen.push(`question ${fs.existsSync(w.at.lock) ? 'locked' : 'free'}`); return null; } });
  await install({ ...o, from: path.join(kit, 'app.new') });
  assert.ok(!fs.existsSync(w.at.guard));
  assert.deepEqual([w.state().phase, w.state().trial, w.state().floor, w.folders()], ['none', null, '0.2.0', ['app 0.2.0']]);
  assert.deepEqual(o.seen.filter((x) => /^(screen|install|uninstall|connect|question)/.test(x)).slice(0, 6), ['connect free', 'question free', 'screen', 'screen', 'uninstall locked', 'install free']);
  assert.ok(!fs.existsSync(w.at.lock));
});

world('U25 with a held lock or a guard that it cannot end, the installer and uninstall change nothing and say so', async (w) => {
  const same = async (note, re) => {
    const was = [w.folders(), read(w.at.state)];
    const o = setup(w);
    await assert.rejects(install({ ...o, from: path.join(kit, 'app.new') }), re, note);
    await assert.rejects(uninstall(o), re, note);
    assert.deepEqual([w.folders(), read(w.at.state), o.seen.filter((x) => !/^(manager|connect|question|allow)/.test(x))], [...was, []], note);
  };
  w.trial(); w.swapped();
  const other = w.program('hold');
  await until(() => other.out.includes('held'), 20000);
  await same('a download or a swap', /works in its folder now, so Foreman (did not install its program|removed nothing)/);
  other.child.stdin.end(); await other.ended;
  fs.writeFileSync(w.at.guard, `${process.pid}\n\naa\n`);
  await same('a guard whose start time does not read', /did not end, so Foreman (did not install its program|removed nothing)/);
  assert.equal(held(w.at.lock), false, 'the lock is free again');
}, { timeout: 100000 });

world('U20 the installer deletes a program of before only under another name, so a half of it never comes back', async (w) => {
  const real = fs.rmSync; const o = setup(w);
  const half = (p, ...a) => { if (/app\.(old|gone-[0-9a-f]+)$/.test(String(p)) && fs.existsSync(p)) { real(path.join(String(p), 'src'), { recursive: true }); throw Object.assign(new Error('x'), { code: 'EBUSY' }); } return real(p, ...a); };
  fs.rmSync = half;
  try { await install({ ...o, from: path.join(kit, 'app.new') }); } finally { fs.rmSync = real; }
  assert.deepEqual(w.folders(), ['app 0.2.0', 'gone']);
  real(path.join(w.base, fs.readdirSync(w.base).find((n) => n.startsWith('app.gone-'))), { recursive: true });
  fs.cpSync(path.join(kit, 'app'), w.at.old, { recursive: true });
  fs.rmSync = half;
  try { await assert.rejects(uninstall(o)); } finally { fs.rmSync = real; }
  assert.deepEqual(w.folders(), ['app 0.2.0', 'gone'], 'the uninstall does the same');
});

world('U20 a background job loads its headless start before an update can change the files', async (w) => {
  const dir = path.join(w.home, 'jobs', '0a1b2c3d'); fs.mkdirSync(dir, { recursive: true });
  const spec = { agent: 'claude', turn: 1, command: process.execPath, args: ['-e', 'console.log(1)'], cwd: w.work, stdin: '', session: null, mode: null, politeMs: null, limits: { maxLogBytes: 1e6, maxLineBytes: 1e5 } };
  const go = path.join(w.root, 'go');
  fs.writeFileSync(path.join(dir, 'spec.json'), JSON.stringify({ ...spec, args: ['-e', `setInterval(() => { if (require('fs').existsSync(${JSON.stringify(go)})) { console.error('not trusted'); process.exit(1); } }, 50)`], fallback: spec }));
  const p = w.run([path.join(w.at.app, 'src', 'bgsupervisor.mjs'), dir]);
  const job = () => JSON.parse(read(path.join(dir, 'job.json')) || '{}');
  await until(() => job().status === 'running', 20000); await sleep(500);
  for (const n of ['supervisor.mjs', 'adapters.mjs']) fs.writeFileSync(path.join(w.at.app, 'src', n), 'throw new Error("another version");');
  fs.writeFileSync(go, '');
  await p.ended;
  assert.deepEqual([job().status, job().background], ['done', false], p.out);
});

world('U25 uninstall in a trial removes each folder of an update', async (w) => {
  for (const n of ['app.bad', 'app.gone-0a1b2c3d', 'app.new']) fs.mkdirSync(path.join(w.base, n), { recursive: true });
  fs.writeFileSync(path.join(w.base, 'mine.txt'), '');
  w.trial(); w.guard(100000);
  await until(() => guardLives(w.base), 20000);
  await uninstall(setup(w));
  assert.deepEqual(fs.readdirSync(w.base), ['mine.txt']);
});

world('U25 service install refuses in a trial with a service, and goes on with none', async (w) => {
  const o = { platform: 'linux', home: w.user, env: w.env, uid: 501, base: w.base, run: () => ({ status: 1, stdout: '' }) };
  const file = path.join(w.user, '.config', 'systemd', 'user', 'metorite-foreman-watch.service');
  fs.mkdirSync(path.dirname(file), { recursive: true }); fs.writeFileSync(file, '# Made by "foreman service install". To remove it, run: foreman service uninstall\n');
  delete process.env.CLAUDECODE;
  const env = Object.fromEntries(Object.entries(w.env).filter(([k]) => !/^(CLAUDECODE|CODEX|GEMINI)/.test(k)));
  w.trial();
  assert.throws(() => installService({ ...o, env }), /checks its new version now/);
  fs.rmSync(file);
  assert.throws(() => installService({ ...o, env }), /not connected|connect/);
  fs.writeFileSync(file, '# Made by "foreman service install". To remove it, run: foreman service uninstall\n'); w.save({ phase: 'none' });
  assert.throws(() => installService({ ...o, env }), /not connected|connect/);
});

world('U19 the download waits for nobody: with a held lock it drops the bytes, and with a free one it saves how long it waits', async (w) => {
  const bodies = { [ROUTES.updatefile]: OFFER, [ROUTES.updatesig]: fs.readFileSync(w.at.signature), [ROUTES.updateengine]: Buffer.from(JSON.stringify({ files: Object.fromEntries(filesBelow(path.join(kit, 'app.new')).map((n) => [n, read(path.join(kit, 'app.new', n))])) })) };
  const during = [];
  const server = http.createServer((req, res) => { during.push(held(w.at.lock)); res.end(bodies[req.url]); });
  await new Promise((r) => { server.listen(0, '127.0.0.1', () => r(undefined)); });
  process.env.FOREMAN_METORITE_URL = `http://127.0.0.1:${/** @type {any} */ (server.address()).port}/mcp`;
  try {
    fs.rmSync(w.at.next, { recursive: true });
    const look = () => { w.save({ phase: 'none', lastLook: null, nextTry: null, waits: null }); return getUpdate({ base: w.base, hint: '0.2.0', keys: KEYS, current: '0.1.0' }); };
    const other = w.program('hold');
    await until(() => other.out.includes('held'), 20000);
    assert.deepEqual(await look(), { result: 'failed', why: 'locked' });
    assert.deepEqual([w.folders(), w.state().refused, w.state().failures], [['app 0.1.0'], [], 1]);
    other.child.stdin.end(); await other.ended; during.length = 0;
    const swaps = { version: '0.2.0', n: 3, next: 5 }; w.save({ swaps });
    assert.deepEqual(await look(), { result: 'ready', version: '0.2.0' });
    assert.deepEqual([w.state().failures, w.state().nextTry, w.state().swaps], [0, null, swaps], 'a good look keeps the wait of the swap (U20)');
    assert.deepEqual(during, [false, false, false], 'no request runs under the lock');
    assert.equal(fs.existsSync(w.at.lock), false);
    assert.ok(Date.now() - w.state().waits < 60000);
    assert.equal(readyVersion({ base: w.base, current: '0.1.0', keys: KEYS }), '0.2.0');
  } finally { server.closeAllConnections(); server.close(); }
});

// ---- The real `foreman watch`, with a fake Metorite ----

const ORG = '11111111-2222-4333-8444-555555555555'; const PROJECT = '0aaaaaaa-2222-4333-8444-555555555555';
/** The real program in both folders, a signed-in machine with one bound folder, and a server on 127.0.0.1. */
async function real(w) {
  for (const d of [w.at.app, w.at.next]) { fs.copyFileSync(path.join(SOURCE, 'foreman.mjs'), path.join(d, 'foreman.mjs')); fs.copyFileSync(FIX('swap-program.mjs'), path.join(d, 'hold.mjs')); }
  const [token, runner] = [newToken(), newToken()];
  saveConnection({ token, email: 'me@example.invalid', machine: 'My PC', organizationId: ORG }); saveRunner(runner);
  fs.writeFileSync(path.join(w.home, 'allowed.json'), JSON.stringify([w.work]));
  fs.writeFileSync(path.join(w.home, 'bindings.json'), JSON.stringify([{ folder: w.work, label: 'Work', projectId: PROJECT, organizationId: ORG }]));
  installFake(path.join(w.root, 'bin'), 'claude', 'fake-claude-forge.cjs');
  // A case that fails leaves no agent: the program of the case stops its own. A polite stop can take longer than `foreman stop` waits.
  w.last = async () => { let ids = []; try { ids = fs.readdirSync(path.join(w.home, 'jobs')); } catch { /* none */ } const live = (id) => ['starting', 'running'].includes(JSON.parse(read(path.join(w.home, 'jobs', id, 'job.json')) || '{}').status); for (const id of ids) if (live(id)) { await w.program('stop', id).ended; await until(() => !live(id), 40000).catch(() => {}); } };
  const state = { token, runnerToken: runner, who: { organization_id: ORG }, runs: [] };
  const file = path.join(w.root, 'server.json'); const calls = path.join(w.root, 'calls.jsonl');
  const set = (o) => { Object.assign(state, o); fs.writeFileSync(`${file}.tmp`, JSON.stringify(state)); for (let i = 0; ; i++) try { fs.renameSync(`${file}.tmp`, file); return; } catch (e) { if (i > 40) throw e; Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, 25); } };
  const answer = (o = {}) => set({ sync: { answer: { start: [], stop: [], wait_s: 5, ...o } } });
  answer();
  const server = w.run([FIX('fake-metorite.mjs'), file, calls]);
  await until(() => /^\d+/.test(server.out), 20000);
  Object.assign(w.env, { FOREMAN_METORITE_URL: `http://127.0.0.1:${server.out.trim()}/mcp`, FOREMAN_TEST_MACHINE: '0123456789abcdef0123456789abcdef', FOREMAN_TEST_FREE_MB: '999999', FAKE_RECORD: path.join(w.root, 'record.jsonl') });
  return { set, answer, syncs: () => read(calls).trim().split('\n').filter(Boolean).map((l) => JSON.parse(l)).filter((c) => c.path === '/foreman/sync'), proof: () => JSON.parse(read(w.at.proof) || '{}'), log: () => read(path.join(w.home, 'forge', 'forge.log')) };
}
const order = () => ({ start_id: crypto.randomUUID(), run_id: crypto.randomUUID(), task_id: crypto.randomUUID(), project_id: PROJECT, agent: 'claude', folder: 'Work', kind: 'work' });

world('U19 U21 U23 foreman watch: in a trial it names its folders, proves itself and holds an order. The order runs after it, and never under the lock', async (w) => {
  const f = await real(w);
  w.trial({ limit: 180000 }); w.swapped(); // no proof before the end of the first part
  const o = order(); const journal = path.join(w.home, 'forge', 'journal', `${o.start_id}.json`);
  f.answer({ start: [o] });
  const p = w.run([path.join(w.at.app, 'foreman.mjs'), 'watch'], { env: WIN ? { FOREMAN_SERVICE: w.unit } : {} });
  await until(() => f.proof().result === 'good' && f.log().includes(`${o.start_id} did not start: nothing may start here now`), 40000);
  assert.deepEqual([f.proof().trial, f.proof().version, f.proof().pid, match(`${f.proof().pid}\n${f.proof().start}`)], ['aa', '0.2.0', p.child.pid, 'same']);
  assert.deepEqual(f.syncs()[0].body.folders.map((x) => x.label), ['Work']);
  assert.equal(f.syncs()[0].body.foreman_version, '0.2.0');
  assert.ok(!fs.existsSync(journal));
  // The watcher writes its status after the sync, so it can come some seconds after the line of the log.
  const status = () => JSON.parse(read(path.join(w.home, 'watch', 'status.json')) || '{}').state;
  await until(() => status() === 'Foreman checks its new version. New agents wait a few minutes.', 20000).catch((e) => { e.message += ` ${status()}`; throw e; });
  const state = JSON.stringify({ ...w.state() });
  assert.equal(guardLives(w.base), true, 'it started the guard');
  await until(() => f.syncs().length > 2, 40000);
  assert.equal(JSON.stringify(w.state()), state, 'the watcher writes no state in a trial');
  endOne(read(w.at.guard)); await until(() => !guardLives(w.base));
  // The trial is over, and another process holds the lock.
  const other = w.run([path.join(w.at.app, 'hold.mjs'), 'hold']);
  await until(() => other.out.includes('held'), 20000);
  w.save({ phase: 'none' });
  await until(() => f.log().includes(`${o.start_id} waits: a new Foreman is being put in its place`), 60000);
  assert.ok(!fs.existsSync(journal), 'held, and neither failed nor refused');
  other.child.stdin.end();
  await until(() => JSON.parse(read(journal) || '{}').jobId, 60000);
  f.answer({ stop: [{ start_id: o.start_id }] });
  await until(() => JSON.parse(read(journal) || '{}').state === 'ended', 60000);
  // The version before reads each of these files: this slice adds none to the home.
  assert.deepEqual(filesBelow(w.home).filter((n) => /update|guard|proof|trial/.test(n)), []);
  // Another version comes in its place: the watcher ends before its next sync.
  const v = path.join(w.at.app, 'package.json'); fs.writeFileSync(v, '{"version":"0.3.0"}');
  assert.equal(await p.ended, 0);
}, { timeout: 280000 });

/**
 * A trial of the real watcher with the real guard, and an account at its limit, so READY-1b (§21.3) holds the order too.
 * The server gives the same order in each answer, as it does after a lease. @param {any} w @param {number} limit
 */
async function heldTrial(w, limit) {
  const f = await real(w);
  const dir = path.join(w.home, 'jobs', '0a1b2c3d'); fs.mkdirSync(dir, { recursive: true });
  const at = new Date().toISOString();
  fs.writeFileSync(path.join(dir, 'job.json'), JSON.stringify({ id: '0a1b2c3d', agent: 'claude', folder: w.work, status: 'failed', turn: 1, startedAt: at, turnStartedAt: at, endedAt: at }));
  fs.writeFileSync(path.join(dir, 'result.json'), JSON.stringify({ status: 'failed', limit: 'x' }));
  const o = order(); const journal = path.join(w.home, 'forge', 'journal', `${o.start_id}.json`);
  const entry = () => JSON.parse(read(journal) || '{}');
  const jobs = () => fs.readdirSync(path.join(w.home, 'jobs')).filter((id) => id !== '0a1b2c3d').length;
  const agent = () => read(path.join(w.root, 'record.jsonl')).split('\n').filter(Boolean).length;
  const more = async (n) => { const was = f.syncs().length; await until(() => f.syncs().length >= was + n, 60000); };
  const count = (text) => f.log().split(`${o.start_id} ${text}`).length - 1;
  w.trial({ limit }); w.swapped(); w.guard(limit); await until(() => guardLives(w.base), 60000);
  f.answer({ start: [o] });
  const watcher = () => w.run([path.join(w.at.app, 'foreman.mjs'), 'watch'], { env: WIN ? { FOREMAN_SERVICE: w.unit } : {} });
  const p = watcher(); const last = w.last;
  // A case that fails ends its watchers first. Else one of them starts the next agent after the stop of this one.
  w.last = async () => { for (const k of w.kids) if (k.child.spawnargs.at(-1) === 'watch' && k.code === undefined) { k.child.kill('SIGKILL'); await k.ended; } await last(); };
  await until(() => f.proof().result === 'good' && count('did not start: nothing may start here now') > 0, 60000);
  return {
    f, o, p, watcher, more, count, entry, row: () => f.syncs().at(-1).body.agents.find((a) => a.agent === 'claude'),
    free: () => fs.rmSync(dir, { recursive: true }),
    /** No trace that this order was taken, and no agent. */
    waits: () => assert.deepEqual([fs.existsSync(journal), jobs(), agent(), f.syncs().at(-1).body.jobs], [false, 0, 0, []]),
    /** It starts, and it never starts again: not while it runs, and not after its end. */
    async once() {
      await until(() => entry().jobId, 60000);
      await more(2);
      f.answer({ stop: [{ start_id: o.start_id }] }); await until(() => entry().state === 'ended', 60000);
      f.answer({ start: [o] }); await more(2);
      assert.deepEqual([count('runs as job'), jobs(), agent(), entry().state], [1, 1, 1, 'ended']);
    },
  };
}

world('U21 U23 READY-1b in a trial that ends well: a held order leaves the proof alone, and after the hold it starts one time', async (w) => {
  const t = await heldTrial(w, 60000); // the good answer must stay for 10 seconds
  await w.closed();
  assert.deepEqual([w.state().trial.outcome, w.state().refused, t.f.proof().result, t.f.proof().pid], ['proven', [], 'good', t.p.child.pid]);
  t.waits();
  // The trial is over, and the account still holds the order.
  await until(() => t.count('waits: the account of its agent is at its limit') > 0, 60000);
  t.waits(); assert.equal(t.row().blocked, 'account');
  t.free();
  await t.once();
}, { timeout: 280000 });

world('U23 U24 READY-1b in a trial that ends with a return: the report names no hold of the trial, and the version before starts the order one time', async (w) => {
  const t = await heldTrial(w, 540000); // the good answer must stay for 90 seconds, so this trial does not end first
  assert.equal(t.row().blocked, 'account', 'the account, and not the trial');
  t.free();
  const n = t.count('did not start: nothing may start here now');
  await until(() => t.row().blocked === undefined, 40000);
  await until(() => t.count('did not start: nothing may start here now') > n + 1, 40000);
  assert.deepEqual([w.state().phase, w.state().trial.outcome, t.row().takes_tasks, 'blocked' in t.row()], ['trial', null, true, false]);
  t.waits();
  t.f.set({ sync: { status: 400 } }); // a hold is no proof: the next bad answer still ends the trial
  await w.closed();
  assert.deepEqual([w.state().trial.outcome, w.state().trial.why, w.state().refused, versionIn(w.at.app)], ['back', 'bad_body', ['0.2.0'], '0.1.0']);
  await t.p.ended;
  t.waits();
  t.f.answer({ start: [t.o] }); t.watcher(); // as the service does
  await t.once();
  assert.equal(t.f.syncs().at(-1).body.foreman_version, '0.1.0');
}, { timeout: 280000 });

world('U23 foreman watch writes the right word for each cause', async (w) => {
  const f = await real(w);
  w.trial(); w.swapped();
  fs.writeFileSync(w.at.guard, `${process.pid}\n${startOf(process.pid)}\naa\n`); // a guard lives, so no other one comes
  const say = async (word) => { fs.rmSync(w.at.proof, { force: true }); const p = w.program('watch'); try { await until(() => f.proof().result === word, 40000); } catch (e) { e.message += ` ${word} ${read(w.at.proof)} ${p.out}`; throw e; } p.child.kill('SIGKILL'); await p.ended; };
  for (const [status, word, body] of [[400, 'bad_body'], [401, 'signin'], [401, 'revoked', { error: 'revoked' }], [403, 'refused'], [429, 'busy'], [500, 'down']]) { f.set({ sync: { status, body } }); await say(word); }
  f.answer();
  await say('good');
  const loop = path.join(w.home, 'forge', 'loop.lock'); const other = JSON.stringify({ pid: process.pid, start: startOf(process.pid), instance: 'x' });
  const p = w.program('watch');
  await until(() => f.proof().result === 'good' && f.proof().pid === p.child.pid, 40000);
  fs.writeFileSync(loop, other); // another loop took it from this one in the middle
  assert.equal(await p.ended, 1);
  assert.equal(f.proof().result, 'held');
  fs.writeFileSync(loop, other);
  await say('held');
  fs.rmSync(path.join(w.home, 'forge', 'loop.lock'));
  const file = path.join(w.home, 'connection-runner.json'); const was = read(file);
  fs.writeFileSync(file, '{}'); await say('token');
  fs.rmSync(file); await say('changed'); // only the runner token went away
  fs.writeFileSync(file, was); fs.rmSync(path.join(w.home, 'connection.json')); await say('changed');
}, { timeout: 280000 });

world('U23 the result of a sync comes before any order of that answer', async (w) => {
  const o = order(); const seen = [];
  const f = newForeman({ machine: 'a'.repeat(32), folders: [], agents: [], accounts: null, say: () => {}, token: () => 'x', answered: (word) => seen.push([word, fs.existsSync(journalFile(o.start_id))]), syncer: () => ({ sync: async () => ({ start: [o], stop: [], wait_s: 5 }) }) });
  await cycle(f);
  assert.deepEqual([seen, fs.existsSync(journalFile(o.start_id))], [[['good', false]], true]);
});

world('U25 foreman follow ends when another version is in its folder, and stays when it is the same', async (w) => {
  await real(w);
  w.env.FOREMAN_SCREEN_PORT = await freePort();
  // With no key, this program takes no update, so no line names its version.
  const none = w.program('follow');
  try { await until(() => none.out.includes('"tray"'), 40000); assert.doesNotMatch(none.out, /"app"/); } finally { await endScreens(w, none); }
  const file = path.join(w.at.app, 'src', 'selfupdate', 'keys.mjs'); const text = read(file).replace('Object.freeze([])', `Object.freeze(['${KEYS[0]}'])`);
  assert.ok(text.includes(KEYS[0])); fs.writeFileSync(file, text);
  const p = w.program('follow');
  try {
    await until(() => p.out.includes('"tray"'), 40000);
    assert.match(p.out, /"app":"0\.1\.0"/, 'the app starts itself again for another version than its own');
    w.trial();
    await until(() => p.out.trim().split('\n').at(-1).includes('"tray"') && !p.out.trim().split('\n').at(-1).includes('"app"'), 40000); // no proof yet
    w.save({ phase: 'none' });
    await until(() => p.out.trim().split('\n').at(-1).includes('"app"'), 40000);
    assert.equal(p.code, undefined, 'it stays');
    fs.writeFileSync(path.join(w.at.app, 'package.json'), '{"version":"0.2.0"}');
    await until(() => p.code !== undefined, 40000);
    assert.equal(p.code, 0);
  } finally { await endScreens(w, p); }
}, { timeout: 150000 });

world('U19 the update of Claude Code reads the lock after it took its own, and starts nothing', async (w) => {
  await real(w);
  const claude = path.join(w.user, '.local', 'share', 'claude', 'versions', '2.1.1'); fs.mkdirSync(path.dirname(claude), { recursive: true });
  fs.writeFileSync(claude, `#!/bin/sh\necho ran >> '${w.root}/ran'\necho 2.1.1\n`, { mode: 0o755 });
  fs.mkdirSync(path.join(w.user, '.local', 'bin')); fs.symlinkSync(claude, path.join(w.user, '.local', 'bin', 'claude'));
  const env = { PATH: `${path.join(w.user, '.local', 'bin')}:/usr/bin:/bin` };
  const go = async () => { const p = w.run([path.join(w.at.app, 'foreman.mjs'), 'agents', 'update', 'claude', '--json'], { env }); await p.ended; return p.out; };
  const other = w.run([path.join(w.at.app, 'hold.mjs'), 'hold']);
  await until(() => other.out.includes('held'), 20000);
  assert.match(await go(), /Another update runs now/);
  assert.ok(!fs.existsSync(path.join(w.root, 'ran')) && !fs.existsSync(path.join(w.home, 'agents-update.lock')));
  other.child.stdin.end(); await other.ended;
  await go();
  assert.ok(fs.existsSync(path.join(w.root, 'ran')), 'with a free lock it runs');
}, { skip: WIN });

world('U19 a follow-up and a start by a person meet the lock too, and nothing begins', async (w) => {
  await real(w);
  const dir = path.join(w.home, 'jobs', '0a1b2c3d'); fs.mkdirSync(dir, { recursive: true });
  const at = new Date().toISOString();
  const job = JSON.stringify({ id: '0a1b2c3d', agent: 'claude', folder: w.work, status: 'done', turn: 1, sessionId: crypto.randomUUID(), startedAt: at, turnStartedAt: at, endedAt: at });
  fs.writeFileSync(path.join(dir, 'job.json'), job);
  const other = w.run([path.join(w.at.app, 'hold.mjs'), 'hold']);
  await until(() => other.out.includes('held'), 20000);
  fs.mkdirSync(path.join(w.home, 'lock')); // another command has the store lock: a start sees the update before it waits there
  for (const args of [['tell', '0a1b2c3d', 'go on'], ['start', '--agent', 'claude', '--folder', w.work, '--job', 'x']]) {
    const p = w.program(...args);
    assert.equal(await p.ended, 1, args[0]);
    assert.match(p.out, /is being put in its place now/, args[0]);
  }
  assert.equal(read(path.join(dir, 'job.json')), job);
  assert.ok(fs.existsSync(path.join(w.home, 'lock')));
  assert.deepEqual(fs.readdirSync(path.join(w.home, 'jobs')), ['0a1b2c3d']);
});

world('U22 a PC that sleeps does not use up the time of the trial', async (w) => {
  w.trial(); w.swapped();
  const me = w.run(['-e', 'setInterval(() => {}, 1000)']);
  fs.writeFileSync(w.at.proof, JSON.stringify({ trial: 'aa', version: '0.2.0', pid: me.child.pid, start: startOf(me.child.pid), result: 'down', good: false }));
  const g = w.guard();
  await until(() => guardLives(w.base), 20000); await sleep(500);
  g.child.kill('SIGSTOP'); await sleep(LIMIT); g.child.kill('SIGCONT');
  await sleep(2000);
  assert.equal(w.state().phase, 'trial', 'the sleep counts for 2 seconds at most');
  await w.closed();
  assert.equal(w.state().trial.why, 'down');
}, { skip: WIN });

// ---- APP-4d (task 7340): the repairs of a review, and "Update now" ----

world('U19 with no hard links, a dead empty lock and the empty lock of the next holder are two locks', async (w) => {
  const file = w.at.lock; const [link, writeFile] = [fs.linkSync, fs.writeFileSync]; const EPERM = () => { throw Object.assign(new Error('x'), { code: 'EPERM' }); };
  const empty = (ms) => { writeFile(file, ''); const t = new Date(Date.now() - ms); fs.utimesSync(file, t, t); };
  try {
    // Another process removes the dead lock and makes the next one. Its text is not there yet.
    let swapped = false;
    fs.linkSync = (from, to) => { if (to !== file && !swapped) { swapped = true; fs.rmSync(file); writeFile(file, ''); } return EPERM(); };
    empty(60000);
    assert.equal(takeLock(file), null);
    assert.ok(swapped && fs.existsSync(file), 'the lock of the next holder stays');
    empty(60000);
    fs.linkSync = EPERM;
    const old = takeLock(file); assert.ok(old, 'a dead empty lock goes'); old();
    // Another process writes its text over ours, because both found no file.
    fs.writeFileSync = (f, ...a) => { writeFile(f, ...a); if (f === file) writeFile(file, 'other\n'); };
    assert.equal(takeLock(file), null, 'the second read finds the text of another one');
    assert.equal(read(file), 'other\n');
  } finally { fs.linkSync = link; fs.writeFileSync = writeFile; }
  assert.notEqual(secondOf(file, '', 1), secondOf(file, '', 2));
});

world('U19 Linux: a clock that jumps forward leaves a living lock alone, and a lock of the start before is dead', async (w) => {
  const file = w.at.lock; const release = takeLock(file); const mine = read(file);
  assert.equal(mine.split('\n')[3], bootMark());
  const late = new Date(Date.now() - os.uptime() * 1000 - 3 * 3600000); fs.utimesSync(file, late, late);
  assert.equal(held(file), true, 'the same start of the PC is a proof');
  release();
  fs.writeFileSync(file, mine.replace(bootMark(), 'another-start'));
  assert.equal(held(file), false, 'the number is in use again, and the file is new');
}, { skip: process.platform !== 'linux' });

world('U21 Linux: an old watcher from before the last start of the PC is gone, also when its number is in use again', async (w) => {
  const by = `${process.pid}\n${startOf(process.pid)}`;
  w.trial({ by, boot: 'another-start' }); w.swapped();
  assert.equal(await w.guard(3000).ended, 0);
  assert.deepEqual([w.state().trial.outcome, w.state().trial.why, versionIn(w.at.app)], ['back', 'no_proof', '0.1.0']);
}, { skip: process.platform !== 'linux' });

world('U22 a release starts the guard of the release before, so its arguments never change', async (w) => {
  w.trial({ home: w.home, limit: 1234 });
  fs.writeFileSync(path.join(w.at.dir, 'guard.mjs'), `import fs from 'node:fs';
fs.writeFileSync(${JSON.stringify(path.join(w.root, 'argv.json'))}, JSON.stringify(process.argv.slice(2)));
fs.writeFileSync(${JSON.stringify(w.at.guard)}, process.pid + '\\nstart\\naa\\n');
setTimeout(() => {}, 20000);`);
  const child = startGuard(w.base, w.state().trial, w.unit, { launcher: '7\nwin32:1' });
  assert.ok(child, 'its file has the process id, the start time and the trial in the first three lines');
  child.kill('SIGKILL');
  assert.deepEqual(JSON.parse(read(path.join(w.root, 'argv.json'))), [w.base, w.home, w.unit, '1234', '7\nwin32:1']);
});

world('U22 the guard ends when a person deletes the folder of Foreman in a trial', async (w) => {
  w.trial(); w.swapped();
  const g = w.guard(600000);
  await until(() => guardLives(w.base), 60000); await sleep(500);
  await until(() => { try { fs.rmSync(w.base, { recursive: true, force: true }); } catch { /* the guard reads a file now */ } return !fs.existsSync(w.base); }, 20000);
  await until(() => g.code !== undefined, 20000);
  assert.ok(!fs.existsSync(w.base));
  fs.mkdirSync(w.base);
});

world('U23 one wrong "not the service" at the start of a trial does not end the proof: each sync asks again', async (w) => {
  w.trial(); w.swapped();
  fs.writeFileSync(w.at.guard, `${process.pid}\n${startOf(process.pid)}\naa\n`); // a guard lives, so nothing else asks
  let asked = 0;
  const s = newSwap({ base: w.base, current: '0.2.0', keys: KEYS, say: () => {}, homes: () => [w.home], unit: () => w.unit, service: async () => { asked += 1; return asked > 2; } });
  await s.begin(); await s.before(); s.result('good');
  assert.deepEqual([asked, fs.existsSync(w.at.proof)], [2, false], 'a "no" writes nothing');
  await s.before();
  const p = JSON.parse(read(w.at.proof));
  assert.deepEqual([asked, p.trial, p.version, p.pid, p.result], [3, 'aa', '0.2.0', process.pid, 'good'], 'with the answer of the last sync, because the next one can be far');
  await s.before(); assert.equal(asked, 3);
});

world('U21 an old watcher whose start time does not read is gone when the PC started after the trial', async (w) => {
  const by = `${process.pid}\n\n`; // it lives, and nobody knows since when
  w.swapped();
  // Before the start of the PC. Then 31 minutes, because Fast Startup of Windows does not reset the uptime. Last, a clock that went back.
  for (const at of [Date.now() - os.uptime() * 1000 - 3600000, Date.now() - 31 * 60000, Date.now() + 31 * 60000]) {
    w.trial({ by, at });
    assert.equal(await w.guard(3000).ended, 0);
    assert.deepEqual([w.state().trial.outcome, w.state().trial.why, versionIn(w.at.app)], ['back', 'no_proof', '0.1.0'], String(at));
    fs.rmSync(w.at.old, { recursive: true, force: true }); fs.renameSync(w.at.app, w.at.old); fs.renameSync(path.join(w.base, 'app.bad'), w.at.app);
    w.save({ refused: [], swaps: null });
  }
  w.trial({ by });
  assert.equal(await w.guard(3000).ended, 0);
  assert.deepEqual([w.state().phase, w.state().trial.outcome, versionIn(w.at.app)], ['trial', null, '0.2.0'], 'a trial of this start waits for its watcher');
});

world('U24 a return that cannot end stops after 30 minutes, when the new version has a good answer', async (w) => {
  const real = fs.renameSync; let tries = 0;
  let kid = w.run(['-e', 'setInterval(() => {}, 1000)']);
  const prove = (result) => fs.writeFileSync(w.at.proof, JSON.stringify({ trial: 'aa', version: '0.2.0', pid: kid.child.pid, start: startOf(kid.child.pid), result, good: true }));
  const go = async (o) => { tries = 0; fs.renameSync = (a, b) => { if (a !== w.at.app) return real(a, b); tries += 1; if (tries < 3) throw Object.assign(new Error('x'), { code: 'EBUSY' }); return real(a, b); };
    w.save({ refused: [], returns: { version: '0.2.0', n: 1 } }); w.trial({ outcome: 'back', why: 'down', refuse: false, count: true, ...o });
    try { await guard(w.base, w.home, w.unit, LIMIT); } finally { fs.renameSync = real; }
    const s = w.state(); return [s.phase, s.trial.outcome, s.trial.why, s.trial.count, s.refused, s.returns, versionIn(w.at.app)]; };
  const again = () => { fs.renameSync(w.at.app, w.at.old); fs.renameSync(path.join(w.base, 'app.bad'), w.at.app); };
  const age = PARTS.back / PARTS.trial * LIMIT;
  w.swapped(); prove('good');
  // The clock went back after the return began, so its time is in the future.
  assert.deepEqual((await go({ backAt: Date.now() + 2 * 3600000 })).slice(0, 2), ['none', 'proven']);
  prove('good');
  assert.deepEqual(await go({ backAt: Date.now() - age - 1000 }), ['none', 'proven', null, false, [], null, '0.2.0']);
  assert.equal(tries, 0, 'no rename under a program that works');
  assert.ok(alive(kid.child.pid));
  // A young return, a refused version and a last answer that is not good go back.
  prove('down');
  assert.deepEqual((await go({ backAt: Date.now() - age - 1000 })).slice(1, 3), ['back', 'down']);
  again();
  // One good look is not enough: the answer is good in the first look alone.
  kid = w.run(['-e', 'setInterval(() => {}, 1000)']); prove('good');
  const readFile = fs.readFileSync; let looks = 0;
  fs.readFileSync = (f, ...a) => { const t = readFile(f, ...a); if (f === w.at.proof && ++looks === 1) prove('down'); return t; };
  try { assert.deepEqual((await go({ backAt: Date.now() - age - 1000 })).slice(1, 3), ['back', 'down']); } finally { fs.readFileSync = readFile; }
  assert.ok(looks > 1);
  again();
});

world('U24 a young return and one that refused the version go on, whatever the new version says', async (w) => {
  for (const o of [{}, { backAt: Date.now() - 3600000, refuse: true, why: 'local' }]) {
    const kid = w.run(['-e', 'setInterval(() => {}, 1000)']);
    if (versionIn(w.at.app) === '0.1.0') w.swapped();
    fs.writeFileSync(w.at.proof, JSON.stringify({ trial: 'aa', version: '0.2.0', pid: kid.child.pid, start: startOf(kid.child.pid), result: 'good', good: true }));
    w.trial({ outcome: 'back', why: 'down', refuse: false, count: true, ...o });
    const from = Date.now();
    assert.equal(await w.guard(LIMIT).ended, 0);
    const s = w.state();
    assert.deepEqual([s.trial.outcome, versionIn(w.at.app), s.refused], ['back', '0.1.0', o.refuse ? ['0.2.0'] : []]);
    if (!o.backAt) assert.ok(s.trial.backAt >= from, 'the first save holds the time of the return');
    fs.rmSync(w.at.next, { recursive: true, force: true }); fs.renameSync(path.join(w.base, 'app.bad'), w.at.next);
  }
});

world('U26 one press skips the waits of the swap one time, and it skips no other rule', async (w) => {
  let asked = 0; let ours = true; let questions = 0;
  const make = (synced = true) => { const s = newSwap({ base: w.base, current: '0.1.0', keys: KEYS, say: () => {}, service: async () => { questions += 1; return ours; }, homes: () => [w.home], times: { quiet: 0 }, unit: () => { asked += 1; return null; }, exit: () => assert.fail('no swap') }); if (synced) s.result('good'); return s; };
  const go = async (s) => { asked = 0; await s.before(); return asked; };
  const press = (at) => fs.writeFileSync(w.at.press, JSON.stringify({ v: 1, at }));
  const lock = path.join(w.home, 'agents-update.lock');
  const wait = { swaps: { version: '0.2.0', n: 3, next: Date.now() + 3600000 } };
  w.save(wait);
  let s = make(); assert.equal(await go(s), 0, 'the wait of the version');
  press(5);
  fs.writeFileSync(lock, `${process.pid}\n${startOf(process.pid)}\n`);
  questions = 0;
  assert.equal(await go(s), 0, 'an agent works, and the press stops none');
  assert.equal(questions, 0, 'and it ends before the lock: a lock would hold each start of a job');
  fs.rmSync(lock);
  assert.equal(await go(make(false)), 0, 'no good sync yet, and the press does not replace it');
  assert.equal(await go(s), 1, 'the press waited for it');
  assert.equal(await go(s), 0, 'one press, one time');
  press(4); assert.equal(await go(s), 1, 'another press, also with a clock that went back');
  ours = false; s = make(); assert.equal(await go(s), 0, 'never in a terminal'); ours = true;
  w.save({ pressUsed: 4 }); assert.equal(await go(make()), 0, 'it counts one time also after a new start');
  press(6); w.save({ refused: ['0.2.0'] }); assert.equal(await go(make()), 0); assert.deepEqual([w.state().phase, w.state().pressUsed], ['none', 6], 'a refused version never goes in');
  w.save({ phase: 'ready', refused: [], floor: '0.3.0', pressUsed: null }); assert.equal(await go(make()), 0); assert.equal(w.state().phase, 'none', 'nor one below the replay limit');
});

world('U26 the swap saves the press that it used', async (w) => {
  fs.writeFileSync(w.at.press, '{"v":1,"at":9}'); w.save({ swaps: { version: '0.2.0', n: 1, next: Date.now() + 3600000 } });
  w.service();
  await w.closed();
  assert.deepEqual([w.state().trial.outcome, w.state().pressUsed], ['proven', 9]);
});
