// CLI-2b (task 6663, metorite_forge.md §20.7): the daily check of Claude Code in `foreman watch`.
// A fake Metorite, a fake native Claude Code, and a HOME and a PATH of its own for each case,
// so no case can reach a real `claude`. Each case proves that it left no process.
import assert from 'node:assert/strict';
import crypto from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import test from 'node:test';
import { spawn } from 'node:child_process';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { asks, forge, ME, MACHINE, newToken, PERSON, run } from './forge-helpers.mjs';
import { WIN, alive, noneLeft, sleep, until } from './helpers.mjs';
import { saveConnection, saveRunner } from '../src/connection.mjs';
import { saveResult, whyNoUpdate } from '../src/dailyupdate.mjs';
import { journalDir } from '../src/forge.mjs';
import { attemptsOf } from '../src/watch.mjs';

const here = path.dirname(fileURLToPath(import.meta.url));
const FAKE = `#!${process.execPath}\n${fs.readFileSync(path.join(here, 'fixtures', 'fake-native-claude.cjs'), 'utf8')}`;
const DAY = 24 * 3600 * 1000;
const ORG = '11111111-2222-4333-8444-555555555555';
const PROJECT = '0aaaaaaa-2222-4333-8444-555555555555';
/** Words and a short false token that only the fake vendor says. Foreman takes a value with a whole token out of the environment. */
const SAID = 'zq-vendor-words mbt_zqshort';
const order = (over = {}) => ({ start_id: crypto.randomUUID(), run_id: crypto.randomUUID(), task_id: crypto.randomUUID(), project_id: PROJECT, agent: 'claude', folder: 'Work', kind: 'work', ...over });

/**
 * One case with a fake world. `loop` is `read` or `sync`, `plan` is what the fake Claude Code
 * does, and `kind` is how it was installed.
 */
const daily = (name, { loop = 'read', plan = {}, kind = 'native', on = true, env = {} }, body) => test(name, { timeout: 180000, skip: WIN && 'Foreman updates nothing on Windows.' }, async () => {
  const f = await forge({ extraEnv: { FOREMAN_TEST_MACHINE: '0123456789abcdef0123456789abcdef', FOREMAN_DAILY_LOOK_MS: '200', FOREMAN_POLITE_MS: '1500', ...env } });
  const kept = { ...process.env };
  try {
    const home = path.join(f.root, 'user');
    const bin = path.join(home, 'bin');
    const at = { native: path.join(home, '.local', 'share', 'claude', 'versions', '2.1.0'), npm: path.join(home, 'node_modules', 'claude', 'cli'), unknown: path.join(home, 'opt', 'claude') }[kind];
    fs.mkdirSync(bin, { recursive: true });
    fs.mkdirSync(path.dirname(at), { recursive: true });
    fs.writeFileSync(at, FAKE, { mode: 0o755 });
    fs.symlinkSync(at, path.join(bin, 'claude'));
    const own = { HOME: home, PATH: bin, FAKE_PLAN: JSON.stringify({ said: SAID, ...plan }) };
    Object.assign(f.env, own);
    Object.assign(process.env, own);
    if (loop === 'sync') {
      const runner = newToken();
      f.set({ runnerToken: runner, who: { organization_id: ORG } });
      saveConnection({ token: f.token, email: ME, machine: MACHINE, organizationId: ORG });
      const r = f.run(['allow', f.work, '--project', PROJECT, '--label', 'Work'], { env: PERSON });
      assert.equal(r.code, 0, r.out + r.err);
      saveRunner(runner);
    }
    f.answer = (a = {}) => f.set({ sync: { answer: { start: [], stop: [], wait_s: 5, ...a } } });
    f.answer();
    f.looks = () => f.calls().filter((c) => (loop === 'sync' ? c.path === '/foreman/sync' : c.tool === 'list_agent_runs')).length;
    f.updates = () => f.records().filter((r) => r.args && r.args[0] === 'update');
    f.jobRuns = () => f.records().filter((r) => r.args && r.args[0] === '-p');
    f.stamp = path.join(f.home, 'daily-update.json');
    f.state = () => f.run(['watch', '--status', '--json']).json.dailyUpdate;
    f.done = (word) => until(() => f.state().result === word, 30000).catch((e) => { throw new Error(`${e.message}: ${word}, ${JSON.stringify(f.state())} ${f.log()} ${f.calls().length} ${JSON.stringify(f.records().map((r) => r.args))}`); });
    /** Move the last attempt back or forward in time. */
    f.move = (ms) => fs.writeFileSync(f.stamp, JSON.stringify({ at: Date.now() + ms, id: 'aaaaaaaa' }));
    if (on) assert.equal(f.run(['config', 'dailyCliUpdate', 'on'], { env: PERSON }).code, 0);
    await body(f);
  } finally {
    for (const k of Object.keys(process.env)) if (!(k in kept)) delete process.env[k];
    Object.assign(process.env, kept);
    await f.cleanup();
    await noneLeft(f.root);
  }
});
const LOOPS = ['read', 'sync'];

// ---- C1 and C2: the setting ----

for (const loop of LOOPS) {
  daily(`C1 (${loop}): off by default, and then no update starts`, { loop, on: false }, async (f) => {
    assert.deepEqual(f.state(), { on: false, lastAt: null, result: null });
    for (const v of ['ON', 'true', '1', 'yes', '', ' on']) assert.equal(f.run(['config', 'dailyCliUpdate', v], { env: PERSON }).code, 1, v);
    // A file with another value than the one that `on` writes is off too.
    fs.writeFileSync(path.join(f.home, 'settings.json'), JSON.stringify({ dailyCliUpdate: 'on', cliUpdates: true }));
    f.start(['watch']);
    await until(() => f.looks() >= 2, 30000);
    await sleep(1000);
    assert.equal(f.updates().length, 0);
    assert.ok(!fs.existsSync(f.stamp));
  });
}

daily('C2: an agent cannot turn it on, `off` always works, and no answer of Metorite changes it', { loop: 'sync', on: false }, async (f) => {
  const saved = () => f.run(['config', '--json']).json.dailyCliUpdate;
  for (const k of ['CLAUDECODE', 'CODEX_SANDBOX', 'CODEX_THREAD_ID', 'GEMINI_CLI']) {
    const r = f.run(['config', 'dailyCliUpdate', 'on'], { env: { ...PERSON, [k]: '1' } });
    assert.equal(r.code, 1);
    assert.match(r.err, /A person must turn on the daily check/);
    assert.equal(saved(), false);
  }
  f.answer({ dailyCliUpdate: true, cliUpdates: true, update: [{ order_id: crypto.randomUUID(), agent: 'claude' }], start: [{ ...order(), dailyCliUpdate: 'on' }] });
  f.start(['watch']);
  await until(() => f.looks() >= 2, 30000);
  assert.equal(saved(), false);
  assert.equal(f.updates().length, 0);
  assert.equal(f.run(['config', 'dailyCliUpdate', 'on'], { env: PERSON }).code, 0);
  assert.equal(saved(), true);
  assert.equal(f.run(['config', '--json']).json.remoteControl, false, 'the other settings stay');
  assert.equal(f.run(['config', 'dailyCliUpdate', 'off'], { env: { ...PERSON, CLAUDECODE: '1' } }).code, 0);
  assert.equal(saved(), false);
});

// ---- C3 and C4: one attempt in 24 hours ----

for (const loop of LOOPS) {
  daily(`C3 and C4 (${loop}): one attempt in 24 hours, over two watchers and a restart, and none with --once`, { loop, plan: { next: '2.1.1' } }, async (f) => {
    assert.equal(f.run(['watch', '--once', '--json']).code, 0);
    await sleep(500);
    assert.ok(!fs.existsSync(f.stamp));
    const a = f.start(['watch']);
    const b = f.start(['watch']); // with the sync, one of the two ends by the lock of the loop
    await f.done('updated');
    for (const w of [a, b]) w.child.kill('SIGKILL');
    await Promise.all([a.ended, b.ended]);
    const n = f.looks();
    f.start(['watch']);
    await until(() => f.looks() >= n + 2, 30000);
    await sleep(1000);
    assert.equal(f.updates().length, 1);
    f.move(-DAY + 60000);
    await sleep(1000);
    assert.equal(f.updates().length, 1, 'not before the 24 hours end');
    f.move(-DAY);
    await until(() => f.updates().length === 2, 20000);
    await f.done('unchanged');
  });
}

daily('C4: a stamp in the far future, or one that does not read, does not block for ever', {}, async (f) => {
  f.move(3600000); // a clock that a person moved back one hour
  f.start(['watch']);
  await sleep(1500);
  assert.equal(f.updates().length, 0);
  f.move(3650 * DAY);
  await until(() => f.updates().length === 1, 20000);
  await f.done('unchanged');
  assert.ok(Math.abs(JSON.parse(fs.readFileSync(f.stamp, 'utf8')).at - Date.now()) < 60000, 'the stamp is good again');
  fs.writeFileSync(f.stamp, '{');
  await until(() => f.updates().length === 2, 20000);
  await f.done('unchanged');
});

daily('C4: of 8 processes that take the attempt at one moment, one gets it', {}, async (f) => {
  const code = `import { claimDay } from ${JSON.stringify(pathToFileURL(path.join(here, '..', 'src', 'dailyupdate.mjs')).href)};
    while (Date.now() < Number(process.env.GO)) { /* all start together */ }
    process.stdout.write(claimDay() ?? '');`;
  const GO = String(Date.now() + 1500);
  const got = await Promise.all(Array.from({ length: 8 }, () => new Promise((done, bad) => {
    const c = spawn(process.execPath, ['--input-type=module', '-e', code], { env: { ...f.env, GO }, stdio: ['ignore', 'pipe', 'inherit'] });
    let out = '';
    c.stdout.on('data', (d) => { out += d; });
    c.on('close', (n) => (n === 0 ? done(out) : bad(new Error(`code ${n}`))));
  })));
  assert.equal(got.filter(Boolean).length, 1);
  assert.equal(JSON.parse(fs.readFileSync(f.stamp, 'utf8')).id, got.find(Boolean));
});

// ---- C5: a failure uses the attempt ----

for (const [what, plan, env, word] of [
  ['a failed update', { updateCode: 4 }, {}, 'failed'],
  ['a failed check with a return', { next: '2.1.1', badHelp: ['2.1.1'] }, {}, 'returned'],
  ['a failed return', { next: '2.1.1', badHelp: ['2.1.1'], installFails: true }, {}, 'broken'],
  ['an update that takes too long', { hang: true, hangMs: 20000 }, { FOREMAN_UPDATE_MS: '1500', FOREMAN_UPDATE_GRACE_MS: '200' }, 'failed'],
  ['a version that does not read', { versionText: 'nothing' }, {}, 'no_version'],
]) {
  daily(`C5: ${what} uses the attempt of the day, and the watcher goes on`, { plan, env }, async (f) => {
    const w = f.start(['watch']);
    await f.done(word);
    const n = f.looks();
    const tries = f.updates().length;
    await until(() => f.looks() >= n + 3, 30000);
    assert.equal(f.updates().length, tries);
    assert.equal(w.code, null);
  });
}

daily('C5: a busy lock uses the attempt of the day, and no updater starts', {}, async (f) => {
  fs.writeFileSync(path.join(f.home, 'agents-update.lock'), `${process.pid}\n`); // this test lives
  f.start(['watch']);
  await f.done('busy');
  fs.unlinkSync(path.join(f.home, 'agents-update.lock'));
  await sleep(1000);
  assert.equal(f.updates().length, 0);
});

// ---- C6: the work of the watcher during an update ----

daily('C6 (read): a new job waits with no attempt file, a running job goes on, and the job starts when the update ends', { plan: { hang: true, hangMs: 7000, jobMs: 60000 }, on: false }, async (f) => {
  // The folder is no git project and holds one job, so the first job works in another one.
  const other = path.join(f.root, 'other');
  fs.mkdirSync(other);
  f.run(['allow', other]);
  f.run(['start', '--agent', 'claude', '--folder', other, '--job', 'x']);
  await until(() => f.jobRuns().length === 1, 20000);
  const running = f.jobRuns()[0].pid;
  f.run(['config', 'dailyCliUpdate', 'on'], { env: PERSON });
  f.start(['watch', '--folder', f.work]);
  await until(() => f.updates().length === 1, 20000);
  const r = f.add(run());
  await until(() => /The next job waits/.test(f.log()), 20000);
  const n = f.looks();
  await until(() => f.looks() >= n + 3, 20000);
  assert.ok(alive(f.updates()[0].pid), 'the update still runs');
  assert.equal(asks(f).length, 0);
  assert.equal(attemptsOf(r.id).length, 0);
  assert.equal(f.run(['watch', '--status', '--json']).json.state, 'Waits for the update of Claude Code.');
  assert.ok(alive(running), 'the job that runs goes on');
  await until(() => asks(f).length === 1, 30000);
  assert.ok(!alive(f.updates()[0].pid), 'and not before the updater ended');
  assert.deepEqual(attemptsOf(r.id).map((a) => a.n), [1]);
});

daily('C6 (sync): syncs and stops go on, a new start waits with no journal file, also after a restart of the watcher', { loop: 'sync', plan: { hang: true, hangMs: 25000, jobMs: 60000 }, on: false }, async (f) => {
  const live = order();
  f.answer({ start: [live] });
  const w = f.start(['watch']);
  await until(() => f.jobRuns().length === 1, 30000);
  f.answer();
  f.run(['config', 'dailyCliUpdate', 'on'], { env: PERSON });
  await until(() => f.updates().length === 1, 20000);
  assert.ok(alive(f.jobRuns()[0].pid), 'an update stops no job');
  const late = order();
  const files = () => fs.readdirSync(journalDir()).filter((x) => x.startsWith(late.start_id));
  const forgeLog = () => fs.readFileSync(path.join(f.home, 'forge', 'forge.log'), 'utf8');
  f.answer({ start: [late], stop: [{ start_id: live.start_id }] });
  await until(() => new RegExp(`${late.start_id} waits: Claude Code is being updated`).test(forgeLog()), 20000);
  await until(() => !alive(f.jobRuns()[0].pid), 20000);
  assert.ok(alive(f.updates()[0].pid), 'the stop arrived during the update');
  assert.deepEqual(files(), []);
  w.child.kill('SIGKILL');
  await w.ended;
  const n = f.looks();
  f.start(['watch']);
  await until(() => f.looks() > n, 20000);
  await sleep(1000);
  assert.ok(alive(f.updates()[0].pid), 'the update outlives its watcher');
  assert.deepEqual(files(), []);
  assert.equal(f.jobRuns().length, 1);
  await until(() => f.jobRuns().length === 2, 60000);
  assert.ok(!alive(f.updates()[0].pid));
  assert.equal(files().length, 1);
  assert.equal(f.updates().length, 1);
});

// ---- C7: Ctrl+C ----

daily('C7: Ctrl+C ends the watcher at once, and the update finishes its return', { plan: { next: '2.1.1', badHelp: ['2.1.1'], hang: true, hangMs: 4000 } }, async (f) => {
  const w = f.start(['watch']);
  await until(() => f.updates().length === 1, 20000);
  const t = Date.now();
  w.child.kill('SIGINT');
  await w.ended;
  assert.ok(Date.now() - t < 2000);
  assert.ok(alive(f.updates()[0].pid));
  assert.equal(f.state().result, 'running');
  await f.done('returned');
  assert.equal(f.records().at(-2).args.join(' '), 'install 2.1.0 --force');
  assert.match(f.log(), /The daily update of Claude Code ended\. The update failed, and Claude Code is back at 2\.1\.0\./, 'the update writes the log itself');
});

daily('C8: an update command that something killed reads as no result, and the next attempt never runs beside its updater', { plan: { hang: true }, env: { FOREMAN_UPDATE_MS: '3000', FOREMAN_UPDATE_GRACE_MS: '200' } }, async (f) => {
  f.start(['watch']);
  await until(() => f.updates().length === 1, 20000);
  const command = Number(fs.readFileSync(path.join(f.home, 'agents-update.lock'), 'utf8').split('\n')[0]);
  process.kill(command, 'SIGKILL');
  await until(() => /ended with no result/.test(f.log()), 20000);
  assert.ok(alive(f.updates()[0].pid));
  f.move(-DAY);
  await until(() => f.updates().length === 2, 20000);
  assert.ok(f.records().every((r) => !r.beside));
  await f.done('failed');
});

// ---- C9: where no updater starts ----

for (const [kind, said] of [['npm', /starts nothing: this Claude Code is from npm/], ['unknown', /starts nothing: Foreman does not know how/]]) {
  daily(`C9: an install that reads ${kind} starts no updater, uses no attempt, and says one line`, { kind }, async (f) => {
    f.start(['watch']);
    await until(() => f.looks() >= 4, 30000);
    await sleep(1000);
    assert.equal(f.updates().length, 0);
    assert.ok(!fs.existsSync(f.stamp));
    assert.equal(f.log().split('\n').filter((l) => said.test(l)).length, 1);
    assert.match(f.state().blocked, said);
  });
}

daily('C9: Windows and an administrator start no updater', {}, async () => {
  assert.match(whyNoUpdate({ platform: 'win32' }), /starts nothing: Foreman cannot update Claude Code on Windows\.$/);
  assert.match(whyNoUpdate({ uid: 0 }), /starts nothing: Foreman runs as an administrator\.$/);
  assert.equal(whyNoUpdate({ uid: 1000 }), null);
});

// ---- C10: what a person sees ----

daily('C10: the status and the log show the setting, the last time and the result, with no words of the vendor and no token', { plan: { next: '2.1.1' } }, async (f) => {
  assert.match(f.run(['watch', '--status']).out, /The daily check of Claude Code is on\.\nNo daily update ran yet\./);
  const w = f.start(['watch']);
  await f.done('updated');
  const text = f.run(['watch', '--status']).out;
  assert.match(text, /Last daily update: \d{4}-\d\d-\d\dT[\d:.]+Z\. Claude Code moved from 2\.1\.0 to 2\.1\.1\./);
  assert.match(f.log(), /The daily check of Claude Code is on\.[^]*The daily update of Claude Code started\.[^]*ended\. Claude Code moved from 2\.1\.0 to 2\.1\.1\./);
  const files = ['daily-update.json', 'daily-update-result.json'].map((n) => fs.readFileSync(path.join(f.home, n), 'utf8'));
  for (const t of [text, f.log(), w.out, ...files]) assert.doesNotMatch(t, /zq-vendor-words|mbt_/);
  // The switch of the agents is not the switch of the daily check.
  f.run(['watch', '--off']);
  f.move(-DAY);
  await until(() => f.updates().length === 2, 20000);
  await f.done('unchanged');
  f.run(['config', 'dailyCliUpdate', 'off']);
  await until(() => /The daily check of Claude Code is off\./.test(f.log()), 20000);
  f.move(-DAY);
  await sleep(1000);
  assert.equal(f.updates().length, 2);
  assert.match(f.run(['watch', '--status']).out, /The daily check of Claude Code is off\.\nLast daily update/);
  // A file that a person or an agent changed gives only known words.
  fs.writeFileSync(path.join(f.home, 'daily-update-result.json'), JSON.stringify({ id: 'aaaaaaaa', result: 'updated', before: '2.1.0; zq-vendor-words', after: '2.1.1' }));
  assert.match(f.run(['watch', '--status']).out, /moved from an unknown version to 2\.1\.1/);
  assert.match(saveResult('aaaaaaaa', new Error('zq-vendor-words')), /^The daily update of Claude Code ended\. Foreman refused the update\./);
});
