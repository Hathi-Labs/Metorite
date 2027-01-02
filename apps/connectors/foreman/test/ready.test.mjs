// READY-1b (task 7330, metorite_forge.md §21.3, check Y9): `takes_tasks` and
// `blocked` of each CLI in the report, and the check of an order that agrees
// with them. Fake programs and a sandbox home. No live call. The path from the
// output of a CLI to the report is in forge.test.mjs, and the server model reads
// a real body in tests/unit/test_foreman_wire.py.
import test, { mock } from 'node:test';
import assert from 'node:assert/strict';
import crypto from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import { ADAPTERS, takesTasks } from '../src/adapters.mjs';
import { BLOCKED, WIRE, bodyOf, checkStart, handleStart, journalFile, newForeman } from '../src/forge.mjs';
import { listJobs, loadJob, startJob, tellJob } from '../src/jobs.mjs';
import { NO_RESET_MS, RESET_MAX_MS, fullAccounts } from '../src/limits.mjs';
import { compareLogin, loginDigest, loginOf } from '../src/login.mjs';
import { runShort } from '../src/resolve.mjs';
import { WIN, sandbox, until } from './helpers.mjs';

const PROJECT = '0aaaaaaa-2222-4333-8444-555555555555';
const NOW = Date.UTC(2026, 11, 30, 12);
const MIN = 60 * 1000;
const cli = (agent, signed_in = 'yes') => ({ agent, version: '1.2.3', signed_in, proof: 'live' });
const order = (over = {}) => ({ start_id: crypto.randomUUID(), run_id: crypto.randomUUID(), task_id: crypto.randomUUID(), project_id: PROJECT, agent: 'claude', folder: 'Work', kind: 'work', ...over });

/** The login that `loginOf` gives for a settings folder, with no program. @param {string} folder */
function CLAUDE_LOGIN(folder) {
  const a = /** @type {any} */ (ADAPTERS.find((x) => x.id === 'claude'));
  return loginOf({ ...a, status: null, account: { ...a.account, folder: () => folder } });
}

/** The account digest that a job keeps for an answer of `claude auth status`. */
const accountOf = (email, orgId) => loginDigest('account', /** @type {any} */ (ADAPTERS.find((x) => x.id === 'claude')).account.id(JSON.stringify({ loggedIn: true, email, orgId })));

/** One fake machine: a sandbox home, much free memory, and an ordinary user. */
const machine = (name, body) => test(name, { timeout: 60000 }, async () => {
  const sb = sandbox();
  const saved = { ...process.env };
  Object.assign(process.env, sb.env, { FOREMAN_TEST_FREE_MB: '999999' });
  let clock = NOW;
  const w = {
    ...sb, lines: [],
    at: (ms) => { clock = ms; },
    make: (o = {}) => newForeman({ machine: 'a'.repeat(32), folders: [{ label: 'Work', projectId: PROJECT, path: sb.work }], agents: [cli('claude')], accounts: null, now: () => clock, sys: WIN ? { run: () => ({ status: 0, stdout: 'False' }) } : { uid: 1000 }, say: (t) => w.lines.push(t), ...o }),
    /** The record of an ended job, as its supervisor writes it. `endedAt` is `ago` milliseconds before NOW. */
    job(status, { agent = 'claude', ago = 0, limit = null, reset = undefined, ran = 10 * MIN, login = w.login(), waited } = {}) {
      const id = crypto.randomBytes(4).toString('hex');
      const dir = path.join(sb.home, 'jobs', id);
      fs.mkdirSync(dir, { recursive: true });
      const start = new Date(NOW - ago - ran).toISOString();
      fs.writeFileSync(path.join(dir, 'job.json'), JSON.stringify({ id, agent, folder: sb.work, status, turn: 1, startedAt: start, turnStartedAt: start, login, waited, ...(status === 'running' ? {} : { endedAt: new Date(NOW - ago).toISOString() }) }));
      if (status === 'running') fs.writeFileSync(path.join(dir, 'heartbeat.1'), '{}');
      else fs.writeFileSync(path.join(dir, 'result.json'), JSON.stringify({ status, limit, limitReset: reset }));
    },
    /** The login of the fake CLI, with another address or another settings folder on request. */
    login: (email = 'secret@example.invalid', folder = sb.env.CLAUDE_CONFIG_DIR) => ({ ...CLAUDE_LOGIN(folder), account: email && accountOf(email) }),
    forget: () => fs.rmSync(path.join(sb.home, 'jobs'), { recursive: true, force: true }),
    /** The word of a CLI in a report of a new Foreman, so each one is also a restart. */
    word: (row = cli('claude')) => bodyOf(w.make({ agents: [row] }), []).agents[0].blocked,
  };
  try { await body(w); } finally {
    for (const k of Object.keys(process.env)) if (!(k in saved)) delete process.env[k];
    Object.assign(process.env, saved);
    sb.cleanup();
  }
});

// ---- takes_tasks ----

machine('each CLI of the report says if it takes a task, and only the ability of its adapter says it', (w) => {
  fs.writeFileSync(path.join(w.home, 'agents.json'), JSON.stringify({ agents: { claude2: { program: 'x', args: [], mcp: true } } }));
  const made = { ...ADAPTERS.find((a) => a.id === 'gemini'), id: 'made-up', mcp: true };
  const claude = /** @type {any} */ (ADAPTERS.find((a) => a.id === 'claude'));
  ADAPTERS.push(made, { ...made, id: 'no-start', start: null });
  const said = () => Object.fromEntries(bodyOf(w.make({ agents: ['claude', 'codex', 'gemini', 'made-up', 'no-start', 'claude2', 'gone'].map((k) => cli(k)) }), []).agents.map((a) => [a.agent, a.takes_tasks]));
  try {
    assert.deepEqual(said(), { claude: true, codex: false, gemini: false, 'made-up': true, 'no-start': false, claude2: false, gone: false });
    claude.mcp = false;
    assert.equal(said().claude, false, 'the name of a CLI says nothing');
  } finally { claude.mcp = true; ADAPTERS.splice(-2); }
  assert.deepEqual(ADAPTERS.filter(takesTasks).map((a) => a.id), ADAPTERS.filter((a) => a.mcp).map((a) => a.id));
});

machine('the row of a ready CLI has its four keys and `takes_tasks`, and no `blocked`', (w) => {
  assert.deepEqual(bodyOf(w.make(), []).agents, [{ agent: 'claude', version: '1.2.3', signed_in: 'yes', proof: 'live', takes_tasks: true }]);
  const many = Array.from({ length: 9 }, (_, i) => cli(`cli${i}`));
  assert.equal(bodyOf(w.make({ agents: many }), []).agents.length, WIRE.AGENTS_MAX);
});

machine('for an administrator, no CLI takes a task, and the log says it once', (w) => {
  const f = w.make({ sys: { platform: 'linux', uid: 0 }, agents: [cli('claude'), cli('codex')] });
  for (let i = 0; i < 3; i++) assert.deepEqual(bodyOf(f, []).agents.map((a) => a.takes_tasks), [false, false]);
  assert.equal(w.lines.filter((l) => /No job starts here/.test(l)).length, 1);
});

// ---- blocked: account ----

machine('a limit blocks its CLI until the reset time, and no other CLI', (w) => {
  w.job('failed', { limit: 'x', reset: NOW + 3 * 3600 * 1000 });
  assert.equal(w.word(), 'account');
  assert.equal(w.word(cli('codex')), undefined);
  w.at(NOW + 3 * 3600 * 1000 - 1);
  assert.equal(w.word(), 'account');
  w.at(NOW + 3 * 3600 * 1000);
  assert.equal(w.word(), undefined);
});

machine('a limit with no reset time, or with a strange one, blocks for 15 minutes', (w) => {
  for (const reset of [undefined, null, 0, -1, 7, 'soon', {}, [NOW + 60 * MIN], true, NOW - 11 * MIN, NOW + RESET_MAX_MS + 1, 1e300]) {
    w.forget();
    w.job('failed', { limit: 'x', reset });
    w.at(NOW + NO_RESET_MS - 1);
    assert.equal(w.word(), 'account', JSON.stringify(reset));
    w.at(NOW + NO_RESET_MS);
    assert.equal(w.word(), undefined, JSON.stringify(reset));
  }
  // A reset between the start and the end of the job has passed, so nothing blocks.
  w.forget(); w.at(NOW);
  w.job('failed', { limit: 'x', reset: NOW - MIN });
  assert.equal(w.word(), undefined);
});

machine('a later good end ends the block at once, and a job that says nothing of the account does not', (w) => {
  w.job('done', { ago: 20 * MIN });
  w.job('failed', { ago: 5 * MIN, limit: 'x', reset: NOW + 60 * MIN });
  assert.equal(w.word(), 'account', 'an earlier good end changes nothing');
  w.job('stopped', { ago: 3 * MIN, limit: 'x' });
  w.job('failed', { ago: 2 * MIN });
  assert.equal(w.word(), 'account');
  w.job('done', { agent: 'codex', ago: 0, ran: MIN });
  assert.equal(w.word(), 'account', 'a good end of another CLI');
  w.job('done', { ago: MIN, ran: 5 * MIN });
  assert.equal(w.word(), 'account', 'it started before the end of the job with the limit');
  w.job('done', { ago: MIN, ran: MIN, waited: true });
  assert.equal(w.word(), 'account', 'a session that waited too long for a person proves nothing');
  w.job('done', { ago: MIN, ran: MIN, limit: 'a warning of a job that ended well' });
  assert.equal(w.word(), undefined);
});

machine('a job that a person stopped gives no block, also when it names a limit', (w) => {
  w.job('stopped', { limit: 'x', reset: NOW + 60 * MIN });
  assert.equal(w.word(), undefined);
});

machine('a limit is of the account and of the settings folder that this Foreman uses now', (w) => {
  const reset = NOW + 3 * 24 * 3600 * 1000;
  w.job('failed', { limit: 'x', reset });
  w.at(NOW + 60 * MIN);
  assert.equal(w.word(), 'account');
  process.env.FAKE_EMAIL = 'other@example.invalid'; // the person signed in to account 2
  assert.equal(w.word(), undefined);
  w.job('done', { ago: -30 * MIN, ran: MIN, login: w.login('other@example.invalid') });
  delete process.env.FAKE_EMAIL; // and back to account 1, which is at its limit still
  assert.equal(w.word(), 'account', 'a good end of account 2 says nothing of account 1');
  process.env.CLAUDE_CONFIG_DIR = path.join(w.root, 'second');
  assert.equal(w.word(), undefined, 'another settings folder');
  process.env.CLAUDE_CONFIG_DIR = w.env.CLAUDE_CONFIG_DIR;
  // A job of another settings folder, also with the same account there, neither blocks nor clears.
  w.job('done', { ago: -40 * MIN, ran: MIN, login: w.login(undefined, path.join(w.root, 'second')) });
  assert.equal(w.word(), 'account');
  w.forget();
  w.job('failed', { limit: 'x', reset, login: w.login(undefined, path.join(w.root, 'second')) });
  w.at(NOW);
  assert.equal(w.word(), undefined);
});

machine('two accounts with one first letter and one domain are two accounts, and so are two organizations', (w) => {
  assert.notEqual(accountOf('secret@example.invalid'), accountOf('sam@example.invalid'));
  assert.notEqual(accountOf('sam@example.invalid', 'org-1'), accountOf('sam@example.invalid', 'org-2'));
  assert.equal(accountOf('Sam@Example.invalid', 'org-1'), accountOf('sam@example.invalid', 'org-1'));
  w.job('failed', { limit: 'x', reset: NOW + 60 * MIN });
  assert.equal(w.word(), 'account');
  process.env.FAKE_EMAIL = 'sam@example.invalid';
  assert.equal(w.word(), undefined);
  delete process.env.FAKE_EMAIL;
  process.env.FAKE_ORG = 'org-2';
  assert.equal(w.word(), undefined);
});

machine('the digests need the key of this machine, which one person can read and which stays the same', (w) => {
  const file = path.join(w.home, 'login.key');
  const one = accountOf('sam@example.invalid');
  assert.match(fs.readFileSync(file, 'utf8'), /^[0-9a-f]{64}$/);
  if (!WIN) assert.equal(fs.statSync(file).mode & 0o777, 0o600);
  assert.equal(accountOf('sam@example.invalid'), one);
  fs.writeFileSync(file, 'f'.repeat(64));
  assert.notEqual(accountOf('sam@example.invalid'), one, 'another machine makes another digest');
});

machine('a key file that cannot be read for a moment keeps its key, and nothing is known until then', (w) => {
  const file = path.join(w.home, 'login.key');
  accountOf('sam@example.invalid');
  const key = fs.readFileSync(file, 'utf8');
  const real = fs.readFileSync;
  const locked = mock.method(fs, 'readFileSync', (/** @type {any[]} */ ...a) => {
    if (a[0] === file) throw Object.assign(new Error('locked'), { code: 'EBUSY' });
    return /** @type {any} */ (real)(...a);
  });
  try { assert.equal(CLAUDE_LOGIN(process.env.CLAUDE_CONFIG_DIR ?? w.root), null); } finally { locked.mock.restore(); }
  assert.equal(fs.readFileSync(file, 'utf8'), key);
  fs.writeFileSync(file, 'not a key');
  accountOf('sam@example.invalid');
  assert.match(fs.readFileSync(file, 'utf8'), /^[0-9a-f]{64}$/, 'a file with no key gets one');
});

machine('a good end of a clock that was wrong clears nothing', (w) => {
  w.job('failed', { limit: 'x', reset: NOW + 60 * MIN });
  w.job('done', { ago: -(NO_RESET_MS + 2 * MIN), ran: MIN });
  assert.equal(w.word(), 'account');
  w.job('done', { ago: -(NO_RESET_MS + MIN), ran: MIN });
  assert.equal(w.word(), undefined, 'a small difference of the clock is no fault');
});

test('a status command that ignores SIGTERM still ends at its time', { skip: WIN, timeout: 20000 }, () => {
  const sb = sandbox();
  try {
    const file = path.join(sb.bin, 'deaf.cjs');
    fs.writeFileSync(file, "process.on('SIGTERM', () => {}); setTimeout(() => {}, 8000);");
    const at = performance.now();
    assert.deepEqual(runShort(file, [], 700), { ok: false, code: -1, stdout: '' });
    assert.ok(performance.now() - at < 5000);
  } finally { sb.cleanup(); }
});

machine('with an account that is not known, a limit blocks for 15 minutes at most', (w) => {
  const reset = NOW + 60 * MIN;
  const at = (ms, word, why) => { w.at(ms); assert.equal(w.word(), word, why); };
  for (const [why, login, email] of [['of the job', w.login(null), undefined], ['of an older job file', null, undefined], ['of now', w.login(), 'none']]) {
    w.forget();
    if (email) process.env.FAKE_EMAIL = email; else delete process.env.FAKE_EMAIL;
    w.job('failed', { limit: 'x', reset, login });
    at(NOW + NO_RESET_MS - 1, 'account', why);
    at(NOW + NO_RESET_MS, undefined, why);
  }
  delete process.env.FAKE_EMAIL;
  // A good end of an account that is not known clears such a block, and not the one of a known account.
  w.forget();
  w.job('failed', { ago: 5 * MIN, limit: 'x', reset, login: w.login(null) });
  w.job('done', { ran: MIN, login: w.login(null) });
  at(NOW, undefined);
  w.job('failed', { ago: 5 * MIN, limit: 'x', reset });
  at(NOW, 'account');
});

machine('each turn of a job keeps two digests of its account, and no address and no folder', async (w) => {
  const job = startJob({ agent: 'claude', folder: w.work, job: 'hello' });
  await until(() => loadJob(job.id).status === 'done', 30000);
  const file = path.join(w.home, 'jobs', job.id, 'job.json');
  assert.deepEqual(loadJob(job.id).login, w.login());
  process.env.FAKE_EMAIL = 'other@example.invalid';
  tellJob(job.id, 'more');
  await until(() => loadJob(job.id).status === 'done', 30000);
  assert.deepEqual(loadJob(job.id).login, w.login('other@example.invalid'), 'a later turn can have another account');
  const text = fs.readFileSync(file, 'utf8');
  assert.doesNotMatch(text, /@|example|secret/);
  assert.ok(!text.includes(w.env.CLAUDE_CONFIG_DIR));
  for (const v of Object.values(loadJob(job.id).login)) {
    assert.match(v, /^[0-9a-f]{16}$/);
    assert.ok(!JSON.stringify(bodyOf(w.make(), [])).includes(v), 'no report holds it');
  }
  assert.equal(loginOf(/** @type {any} */ (ADAPTERS.find((a) => a.id === 'codex'))), null, 'its adapter names no account');
  assert.equal(compareLogin(null, w.login()), 'unknown');
});

machine('the result of a job too old to block is not read, and no status command runs with no limit', (w) => {
  w.job('failed', { ago: RESET_MAX_MS, limit: 'x' });
  w.job('failed', { ago: MIN });
  w.job('done', {});
  const read = fs.readFileSync;
  const results = [];
  fs.readFileSync = /** @type {any} */ ((f, ...a) => { if (String(f).endsWith('result.json')) results.push(f); return read(f, ...a); });
  let asked = 0;
  try { assert.equal(fullAccounts(NOW, () => { asked += 1; return null; }).size, 0); } finally { fs.readFileSync = read; }
  assert.equal(results.length, 1, 'only the failed job of the last days');
  assert.equal(asked, 0);
});

machine('the limits are read once for a report and its orders, and again after the copy of the project', async (w) => {
  let opens = 0;
  // The second look of `open` comes right after the copy is made: the CLI hits its limit in that time.
  const f = w.make({ mayStart: () => { opens += 1; if (opens === 2) w.job('failed', { limit: 'x' }); return true; } });
  const o = order();
  assert.equal(bodyOf(f, []).agents[0].blocked, undefined);
  assert.equal(await handleStart(f, o), 'held');
  assert.equal(opens, 2);
  assert.ok(!fs.existsSync(journalFile(o.start_id)));
  assert.equal(fs.readdirSync(path.join(w.home, 'jobs')).length, 1, 'only the job with the limit');
  const full = f.limited;
  checkStart(f, order());
  checkStart(f, order());
  assert.equal(f.limited, full, 'the check of an order reads no job file for the limits');
});

machine('a clock that went back blocks nothing for longer than the limit', (w) => {
  w.job('failed', { limit: 'x' });
  w.at(NOW - 30 * 24 * 3600 * 1000);
  assert.equal(fullAccounts(NOW - 30 * 24 * 3600 * 1000).size, 0);
  assert.equal(w.word(), undefined);
});

machine('a clock that goes back while a job runs: its limit blocks nothing', (w) => {
  // The job started before the new time of the clock, and it ended after it.
  w.job('failed', { limit: 'x', ran: 60 * MIN });
  const back = NOW - 30 * MIN;
  w.at(back);
  assert.equal(fullAccounts(back).size, 0);
  assert.equal(w.word(), undefined);
  // A small correction of the clock is no fault.
  assert.deepEqual([...fullAccounts(NOW - MIN)], ['claude']);
});

// ---- blocked: sign_in and room ----

machine('only a CLI with a status command that gave no clear answer reads `sign_in`', (w) => {
  assert.equal(w.word(cli('claude', 'unknown')), 'sign_in');
  assert.equal(w.word(cli('codex', 'unknown')), 'sign_in');
  assert.equal(w.word(cli('gemini', 'unknown')), undefined, 'it has no status command');
  assert.equal(w.word(cli('gone', 'unknown')), undefined);
  assert.equal(w.word(cli('claude', 'no')), undefined, 'signed_in says it');
});

machine('a machine with no memory, or with its maximum of jobs, reads `room` on each CLI', (w) => {
  const both = () => bodyOf(w.make({ agents: [cli('claude'), cli('gemini', 'unknown')] }), []).agents.map((a) => a.blocked);
  process.env.FOREMAN_TEST_FREE_MB = '1';
  assert.deepEqual(both(), ['room', 'room']);
  process.env.FOREMAN_TEST_FREE_MB = '999999';
  assert.deepEqual(both(), [undefined, undefined]);
  fs.writeFileSync(path.join(w.home, 'settings.json'), JSON.stringify({ maxRunning: 1 }));
  w.job('running');
  assert.deepEqual(both(), ['room', 'room']);
});

machine('the one word is the first step of a person: sign_in, then account, then room', (w) => {
  process.env.FOREMAN_TEST_FREE_MB = '1';
  w.job('failed', { limit: 'x' });
  assert.equal(w.word(cli('claude', 'unknown')), 'sign_in');
  assert.equal(w.word(), 'account');
  w.forget();
  assert.equal(w.word(), 'room');
  assert.deepEqual([...BLOCKED].sort(), ['account', 'room', 'sign_in']);
});

// ---- The machine agrees with its report ----

machine('an order of a CLI at its limit or on a full machine waits: no job, no journal file and no refusal', async (w) => {
  const cases = {
    account: { make: () => w.job('failed', { limit: 'x', reset: NOW + 60 * MIN }), row: cli('claude') },
    room: { make: () => { process.env.FOREMAN_TEST_FREE_MB = '1'; }, row: cli('claude') },
  };
  assert.deepEqual(Object.keys(cases).sort(), BLOCKED.filter((x) => x !== 'sign_in').sort());
  for (const [word, c] of Object.entries(cases)) {
    w.forget();
    c.make();
    const f = w.make({ agents: [c.row] });
    const before = fs.existsSync(path.join(w.home, 'jobs')) ? fs.readdirSync(path.join(w.home, 'jobs')).length : 0;
    assert.equal(bodyOf(f, []).agents[0].blocked, word);
    const o = order();
    assert.deepEqual(checkStart(f, o), { why: word });
    assert.equal(await handleStart(f, o), 'held');
    assert.ok(!fs.existsSync(journalFile(o.start_id)), word);
    assert.equal(fs.existsSync(path.join(w.home, 'jobs')) ? fs.readdirSync(path.join(w.home, 'jobs')).length : 0, before, word);
    process.env.FOREMAN_TEST_FREE_MB = '999999';
  }
  w.forget();
  assert.ok('folder' in checkStart(w.make(), order()), 'with no block, the order may start');
});

machine('an unclear sign-in is in the report only: an order that arrives starts, and a limit behind it still holds', async (w) => {
  const f = w.make({ agents: [cli('claude', 'unknown')], sys: {} });
  w.at(Date.now());
  assert.equal(bodyOf(f, []).agents[0].blocked, 'sign_in');
  const o = order();
  assert.equal(await handleStart(f, o), 'started');
  assert.equal(JSON.parse(fs.readFileSync(journalFile(o.start_id), 'utf8')).state, 'running');
  await until(() => listJobs().length === 0, 30000);
  // The report names the sign-in first, and the machine still holds the order for the limit.
  w.forget(); w.at(NOW);
  w.job('failed', { limit: 'x' });
  assert.equal(bodyOf(f, []).agents[0].blocked, 'sign_in');
  assert.deepEqual(checkStart(f, order()), { why: 'account' });
  assert.equal(await handleStart(f, order()), 'held');
  assert.equal(fs.readdirSync(path.join(w.home, 'jobs')).length, 1);
});

test('the check for an administrator runs once when its answer is sure, and after 5 minutes when it could not run', async () => {
  const { cycle } = await import('../src/forge.mjs');
  const sb = sandbox();
  const saved = { ...process.env };
  Object.assign(process.env, sb.env, { FOREMAN_TEST_FREE_MB: '999999' });
  try {
    for (const [answer, runs, takes] of [[{ status: 0, stdout: 'False' }, 1, true], [{ status: 0, stdout: 'True' }, 1, false], [{ status: 1, stdout: '' }, 2, false]]) {
      let n = 0;
      let t = NOW;
      const bodies = [];
      const lines = [];
      const f = newForeman({ machine: 'a'.repeat(32), folders: [], agents: [cli('claude')], accounts: null, token: () => 't', say: (t) => lines.push(t),
        now: () => t, sys: { platform: 'win32', env: {}, run: () => { n += 1; return answer; } }, syncer: () => ({ sync: async (b) => { bodies.push(b); return { start: [], stop: [], wait_s: 60 }; } }) });
      for (const ms of [0, 60000, 300000]) { t = NOW + ms; await cycle(f); }
      assert.equal(n, runs, JSON.stringify(answer));
      assert.deepEqual(bodies.map((b) => b.agents[0].takes_tasks), [takes, takes, takes]);
      assert.equal(lines.filter((l) => /No job starts here/.test(l)).length, takes ? 0 : 1);
    }
  } finally {
    for (const k of Object.keys(process.env)) if (!(k in saved)) delete process.env[k];
    Object.assign(process.env, saved);
    sb.cleanup();
  }
});
