// The sync loop of the Foreman (FORGE-7, metorite_forge.md §4 and §14.2), against
// a fake Metorite and a fake CLI. The loop runs in this process, and each job
// runs in its own supervisor, as a real one does.
import test from 'node:test';
import assert from 'node:assert/strict';
import crypto from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import { forge, filesWith } from './forge-helpers.mjs';
import { WIN, alive, installFake, sleep, until } from './helpers.mjs';

const T = { timeout: 120000 };
const MACHINE = 'a'.repeat(32);
const PROJECT = crypto.randomUUID();
const AGENTS = [{ agent: 'claude', version: '9.9.9', signed_in: 'yes', proof: 'live' }];

/** A start order of the wire. */
const order = (over = {}) => ({ start_id: crypto.randomUUID(), run_id: crypto.randomUUID(), task_id: crypto.randomUUID(), project_id: PROJECT, agent: 'claude', folder: 'work', kind: 'work', ...over });

/**
 * One fake world for the loop: a fake Metorite, a sandbox with the fake CLI,
 * and the modules of the Foreman, loaded with the environment of the sandbox.
 */
async function world(body, { mode = '', politeMs = '1500' } = {}) {
  const f = await forge();
  installFake(f.bin, 'claude', 'fake-claude-forge.cjs');
  const pids = path.join(f.root, 'pids');
  fs.mkdirSync(pids);
  const saved = { ...process.env };
  Object.assign(process.env, {
    PATH: f.env.PATH, ...(WIN ? { Path: f.env.PATH } : {}), FAKE_RECORD: f.env.FAKE_RECORD, FAKE_PIDS: pids, FAKE_FORGE_MODE: mode,
    FOREMAN_TEST_FREE_MB: '999999', FOREMAN_POLITE_MS: politeMs, FOREMAN_STALE_MS: '4000',
  });
  const m = await import('../src/forge.mjs');
  const jobs = await import('../src/jobs.mjs');
  const make = (o = {}) => m.newForeman({ machine: MACHINE, folders: [{ label: 'work', projectId: PROJECT, path: f.work }], agents: AGENTS, ...o });
  const w = {
    f, m, jobs, make, pids,
    /** Two folders, for two jobs at one time: a plain folder holds one (FORGE-7b). */
    two: () => {
      const second = path.join(f.root, 'second');
      fs.mkdirSync(second);
      f.run(['allow', second]);
      return { folders: [{ label: 'work', projectId: PROJECT, path: f.work }, { label: 'second', projectId: PROJECT, path: second }] };
    },
    answer: (a) => f.set({ sync: { answer: { start: [], stop: [], wait_s: 60, ...a } } }),
    refuse: (status, b) => f.set({ sync: { status, body: b } }),
    syncs: () => f.calls().filter((c) => c.path === '/foreman/sync'),
    forgeJobs: () => jobs.listJobs({ all: true }).filter((j) => /^forge-/.test(j.name || '')),
    entry: (sid) => JSON.parse(fs.readFileSync(m.journalFile(sid), 'utf8')),
    /** The pids of each fake CLI that wrote its file. */
    procs: () => fs.readdirSync(pids).map((n) => JSON.parse(fs.readFileSync(path.join(pids, n), 'utf8'))),
  };
  try {
    await body(w);
  } finally {
    // Only the pids that this test started: the fake CLIs and their grandchildren.
    for (const p of w.procs()) for (const pid of [p.child, p.grandchild]) if (pid && alive(pid)) { try { process.kill(pid, 'SIGKILL'); } catch { /* gone */ } }
    await f.cleanup();
    for (const k of Object.keys(process.env)) if (!(k in saved)) delete process.env[k];
    Object.assign(process.env, saved);
  }
}

/** Wait until the fake CLI of each live job wrote its pid file. */
const started = (w, n) => until(() => w.procs().length >= n && w.procs().slice(0, n), 30000);

test('one order gives one process, and the same order again gives none, also after a restart', T, () => world(async (w) => {
  const o = order();
  w.answer({ start: [o] });
  const a = w.make();
  const r1 = await w.m.cycle(a);
  assert.equal(r1.acted, 1);
  assert.equal(r1.waitMs, w.m.MIN_GAP_MS, 'a sync after a start comes after 2 seconds');
  await started(w, 1);
  assert.equal(w.forgeJobs().length, 1);
  await w.m.cycle(a); // the same order again
  await w.m.cycle(w.make()); // a Foreman that restarted gets it again
  assert.equal(w.forgeJobs().length, 1, 'one order, one process');
  await sleep(300);
  assert.equal(w.procs().length, 1);
  // The report names the job as running, and holds no token, no path and no text of a run.
  const last = w.syncs().at(-1).body;
  assert.deepEqual(last.jobs, [{ start_id: o.start_id, state: 'running' }]);
  // FORGE-W10: a Foreman made with no option reads its own account, so the report holds `accounts` (the fake CLI says it is signed in).
  assert.deepEqual(Object.keys(last).sort(), ['accounts', 'agents', 'folders', 'foreman_version', 'instance', 'jobs', 'machine']);
  assert.ok(Array.isArray(last.accounts) && last.accounts.length <= 1);
  assert.deepEqual(last.folders, [{ label: 'work', project_id: PROJECT }]);
  assert.match(last.instance, /^[0-9a-f]{16}$/);
  assert.equal(last.machine, MACHINE);
  // The prompt names the ids and the start order, and the agent connects with the helper.
  const rec = w.f.records().at(-1);
  assert.ok(rec.prompt.includes(`run ${o.run_id} on task ${o.task_id}.`));
  assert.ok(rec.prompt.includes(`claim_task on the task with start_order ${o.start_id}`));
  assert.ok(rec.argv.includes('--mcp-config'));
  // The token is in the saved connection and nowhere else: no journal, result, log, argument or environment.
  assert.deepEqual(filesWith(w.f.home, w.f.token), ['connection.json']);
  assert.ok(!JSON.stringify(w.f.records()).includes(w.f.token));
  assert.match(fs.readFileSync(path.join(w.f.home, 'forge', 'forge.log'), 'utf8'), /runs as job/);
}));

test('an order with an unknown key, folder, project, kind or CLI starts nothing, and says why', T, () => world(async (w) => {
  const bad = {
    bad_order: [order({ command: 'rm -rf /' }), order({ kind: 'fix' }), order({ run_id: '../x' }), (() => { const o = order(); delete o.kind; return o; })(), order({ folder: '/home/x' })],
    no_folder: [order({ folder: 'other' }), order({ project_id: crypto.randomUUID() })],
    agent_missing: [order({ agent: 'nosuch' }), order({ agent: 'codex' })],
  };
  w.answer({ start: Object.values(bad).flat() });
  const a = w.make();
  await w.m.cycle(a);
  await sleep(500);
  assert.equal(w.forgeJobs().length, 0, 'nothing starts');
  assert.equal(w.procs().length, 0);
  for (const [why, list] of Object.entries(bad)) for (const o of list) assert.equal(w.entry(o.start_id).result, why, JSON.stringify(o));
  // The next report names each refusal once, with its word from the wire.
  w.answer({});
  await w.m.cycle(a);
  const jobs = w.syncs().at(-1).body.jobs;
  assert.equal(jobs.length, 9);
  for (const j of jobs) { assert.equal(j.state, 'refused'); assert.ok(w.m.JOB_REFUSALS.includes(j.result)); }
  await w.m.cycle(a);
  assert.deepEqual(w.syncs().at(-1).body.jobs, [], 'Metorite had them, so they are not sent again');
  // An order with no valid id gets no journal file at all.
  w.answer({ start: [order({ start_id: 'x/../../evil' }), order({ start_id: 7 })] });
  const before = fs.readdirSync(w.m.journalDir()).length;
  await w.m.cycle(a);
  assert.equal(fs.readdirSync(w.m.journalDir()).length, before);
}));

test('an order as root, or with no memory, or with no room, starts nothing', T, () => world(async (w) => {
  const root = w.make({ sys: { uid: 0 } });
  const o1 = order();
  w.answer({ start: [o1] });
  await w.m.cycle(root);
  assert.equal(w.entry(o1.start_id).result, 'not_your_machine');
  process.env.FOREMAN_TEST_FREE_MB = '1';
  const o2 = order();
  w.answer({ start: [o2] });
  await w.m.cycle(w.make());
  assert.ok(!fs.existsSync(w.m.journalFile(o2.start_id)), 'an order with no room waits, and no file refuses it');
  process.env.FOREMAN_TEST_FREE_MB = '999999';
  const o3 = order();
  w.answer({ start: [o3] });
  await w.m.cycle(w.make({ agents: [{ ...AGENTS[0], signed_in: 'no' }] }));
  assert.equal(w.entry(o3.start_id).result, 'signed_out');
  assert.equal(w.forgeJobs().length, 0);
}));

test('a job that hits a limit blocks its CLI until the reset time, and an order in that time burns no try', T, () => world(async (w) => {
  const reset = Math.floor(Date.now() / 1000) + 3600;
  process.env.FAKE_RESET = String(reset);
  const o = order();
  w.answer({ start: [o] });
  const a = w.make();
  await w.m.cycle(a);
  assert.equal(w.syncs().at(-1).body.agents[0].takes_tasks, true);
  assert.ok(!('blocked' in w.syncs().at(-1).body.agents[0]));
  await until(() => w.forgeJobs()[0]?.status === 'failed', 30000);
  // The report names the limit, and the block. The order of this answer waits.
  const next = order();
  w.answer({ start: [next] });
  await w.m.cycle(a);
  const { agents, jobs } = w.syncs().at(-1).body;
  assert.deepEqual(jobs, [{ start_id: o.start_id, state: 'ended', result: 'limit' }]);
  assert.deepEqual(agents, [{ ...AGENTS[0], takes_tasks: true, blocked: 'account' }]);
  await w.m.cycle(w.make()); // a Foreman that restarted reads the same
  assert.equal(w.syncs().at(-1).body.agents[0].blocked, 'account');
  await w.m.cycle(w.make({ now: () => (reset - 60) * 1000 })); // long after the 15 minutes of a limit with no reset time
  assert.equal(w.syncs().at(-1).body.agents[0].blocked, 'account');
  assert.equal(w.forgeJobs().length, 1, 'nothing started');
  assert.ok(!fs.existsSync(w.m.journalFile(next.start_id)), 'and nothing refused it');
  // After the reset, the same order starts.
  process.env.FAKE_FORGE_MODE = 'quick';
  await w.m.cycle(w.make({ now: () => reset * 1000 + 1 }));
  assert.ok(!('blocked' in w.syncs().at(-1).body.agents[0]));
  await until(() => w.forgeJobs().some((j) => j.status === 'done'), 30000);
  assert.equal(w.entry(next.start_id).state, 'running');
}, { mode: 'limit' }));

test('a stop asks politely, then ends the whole tree, inside 30 seconds', T, () => world(async (w) => {
  const o = order();
  w.answer({ start: [o] });
  const a = w.make();
  await w.m.cycle(a);
  const [p] = await started(w, 1);
  assert.ok(alive(p.child) && alive(p.grandchild));
  w.answer({ stop: [{ start_id: o.start_id }] });
  const t0 = Date.now();
  const r = await w.m.cycle(a);
  assert.equal(r.stopped, 1);
  assert.deepEqual(w.m.jobsOf(w.m.readJournal()), [{ start_id: o.start_id, state: 'stopping' }]);
  await sleep(800);
  assert.ok(alive(p.child), 'the child ignores the polite end, so it still runs inside the polite time');
  await until(() => !alive(p.child) && !alive(p.grandchild), 30000, 100);
  assert.ok(Date.now() - t0 < 30000);
  // The report says stopping, then ended with the result stopped.
  w.answer({});
  await until(() => w.forgeJobs()[0].status === 'stopped', 15000);
  await w.m.cycle(a);
  assert.deepEqual(w.syncs().at(-1).body.jobs, [{ start_id: o.start_id, state: 'ended', result: 'stopped' }]);
}, { mode: 'stubborn' }));

test('a polite child ends at once, and its stubborn grandchild still ends', T, () => world(async (w) => {
  const o = order();
  w.answer({ start: [o] });
  const a = w.make();
  await w.m.cycle(a);
  const [p] = await started(w, 1);
  w.answer({ stop: [{ start_id: o.start_id }] });
  await w.m.cycle(a);
  await until(() => !alive(p.child) && !alive(p.grandchild), 20000, 100);
}, { mode: 'polite', politeMs: '20000' }));

test('a stop of a job that this Foreman does not know is answered with ended, and the order never starts', T, () => world(async (w) => {
  const o = order();
  w.answer({ stop: [{ start_id: o.start_id }, { start_id: o.start_id, extra: 1 }] });
  const a = w.make();
  await w.m.cycle(a);
  w.answer({ start: [o] });
  await w.m.cycle(a);
  assert.equal(w.forgeJobs().length, 0);
  assert.deepEqual(w.syncs().at(-1).body.jobs, [{ start_id: o.start_id, state: 'ended', result: 'stopped' }]);
}));

test('a restart adopts a live process and reports a dead one as lost', T, () => world(async (w) => {
  const live = order();
  const dead = order({ folder: 'second' });
  const folders = w.two();
  w.answer({ start: [live, dead] });
  await w.m.cycle(w.make(folders));
  await started(w, 2);
  // The supervisor of one job dies with its child, as at a crash of the machine.
  const e = w.entry(dead.start_id);
  process.kill(e.pid, 'SIGKILL'); // the supervisor that this test started through the loop
  const childOfDead = w.jobs.loadJob(e.jobId).childPid;
  if (childOfDead && alive(childOfDead)) process.kill(childOfDead, 'SIGKILL');
  await until(() => !alive(e.pid), 5000);
  // A new Foreman reads the journal before its first sync.
  w.answer({});
  const b = w.make();
  const n = w.syncs().length;
  await w.m.cycle(b);
  const first = w.syncs()[n].body;
  assert.notEqual(first.instance, w.syncs()[0].body.instance, 'a new instance');
  assert.deepEqual(first.jobs, [
    { start_id: live.start_id, state: 'running' },
    { start_id: dead.start_id, state: 'ended', result: 'lost' },
  ]);
}));

test('a pid that lives with another start time is not the job', T, () => world(async (w) => {
  const tree = await import('../src/tree.mjs');
  const mine = tree.procStart(process.pid);
  if (process.platform === 'linux') assert.match(mine, /^linux:\d+$/);
  assert.equal(tree.sameProcess(process.pid, mine), true);
  assert.equal(tree.sameProcess(process.pid, 'linux:1'), false, 'a reused pid');
  assert.equal(tree.sameProcess(process.pid, null), false);
  const gone = (await import('node:child_process')).spawnSync(process.execPath, ['-e', 'process.stdout.write(String(process.pid))'], { encoding: 'utf8' });
  assert.equal(tree.sameProcess(Number(gone.stdout), mine), false, 'a dead pid');
  // A journal entry whose pid lives, but with another start time, reads lost.
  const o = order();
  w.answer({ start: [o] });
  const a = w.make();
  await w.m.cycle(a);
  await started(w, 1);
  const e = w.entry(o.start_id);
  fs.writeFileSync(w.m.journalFile(o.start_id), JSON.stringify({ ...e, procStart: 'linux:1' }));
  w.answer({});
  await w.m.cycle(a);
  assert.deepEqual(w.syncs().at(-1).body.jobs, [{ start_id: o.start_id, state: 'ended', result: 'lost' }]);
}));

test('a 500, a 403 and a plain 401 stop no process, and one revoked answer stops none', T, () => world(async (w) => {
  const o = order();
  w.answer({ start: [o] });
  const a = w.make();
  await w.m.cycle(a);
  const [p] = await started(w, 1);
  const refusals = [[500], [503], [403], [401, { error: 'invalid_token' }], [401, { error: 'revoked', more: 1 }], [401, 'revoked'], [401, { error: 'Revoked' }]];
  for (const [status, b] of refusals) {
    w.refuse(status, b);
    const r1 = await w.m.cycle(a);
    const r2 = await w.m.cycle(a);
    assert.notEqual(r1.error, 'revoked'); assert.notEqual(r2.error, 'revoked');
    assert.equal(r2.stopped, 0);
  }
  // One revoked answer, then a 500, then one revoked answer: never two in a row.
  w.refuse(401, { error: 'revoked' });
  assert.equal((await w.m.cycle(a)).error, 'revoked');
  w.refuse(500);
  await w.m.cycle(a);
  w.refuse(401, { error: 'revoked' });
  assert.equal((await w.m.cycle(a)).stopped, 0);
  await sleep(1000);
  assert.ok(alive(p.child), 'the job still runs');
  assert.ok(!fs.readdirSync(path.join(w.f.home, 'jobs', w.entry(o.start_id).jobId)).some((n) => /^stop\./.test(n)), 'no stop request was written');
}));

test('two revoked answers in a row stop each process of the loop', T, () => world(async (w) => {
  const orders = [order(), order({ folder: 'second' })];
  w.answer({ start: orders });
  const a = w.make(w.two());
  await w.m.cycle(a);
  const ps = await started(w, 2);
  w.refuse(401, { error: 'revoked' });
  const r1 = await w.m.cycle(a);
  assert.equal(r1.stopped, 0);
  assert.ok(r1.waitMs >= 60000, 'the two answers are a minute apart');
  const r2 = await w.m.cycle(a);
  assert.equal(r2.stopped, 2);
  await until(() => ps.every((p) => !alive(p.child)), 30000);
}));

test('the journal file is made with wx: a file that exists stops the start', T, () => world(async (w) => {
  const o = order();
  fs.writeFileSync(w.m.journalFile(o.start_id), 'left by an older Foreman');
  w.answer({ start: [o] });
  const r = await w.m.cycle(w.make());
  assert.equal(r.acted, 0);
  assert.equal(w.forgeJobs().length, 0);
  const e = { v: 1, startId: crypto.randomUUID(), state: 'checking', takenAt: new Date().toISOString() };
  assert.equal(w.m.claimStart(e), true);
  assert.equal(w.m.claimStart(e), false);
  if (!WIN) assert.equal(fs.statSync(w.m.journalFile(e.startId)).mode & 0o777, 0o600);
}));

test('a result that Metorite had stays 7 days by its file time, and an unsent one never goes', T, () => world(async (w) => {
  const now = Date.now();
  const day = 24 * 3600 * 1000;
  const put = (state, fileDaysAgo, sent) => {
    const e = { v: 1, startId: crypto.randomUUID(), state, result: state === 'running' ? null : 'done', takenAt: new Date(now).toISOString(), sentAt: sent ? new Date(now).toISOString() : null, ...(state === 'running' ? {} : { endedAt: new Date(now).toISOString() }) };
    const file = w.m.journalFile(e.startId);
    fs.writeFileSync(file, JSON.stringify(e));
    const t = new Date(now - fileDaysAgo * day);
    fs.utimesSync(file, t, t);
    return e.startId;
  };
  const old = [put('ended', 8, true), put('refused', 7.5, true)];
  const kept = [put('ended', 6, true), put('refused', 1, true), put('ended', 30, false), put('refused', 30, false), put('running', 30, false)];
  w.m.prune(now);
  for (const sid of old) assert.ok(!fs.existsSync(w.m.journalFile(sid)), sid);
  for (const sid of kept) assert.ok(fs.existsSync(w.m.journalFile(sid)), sid);
  // A clock that jumps forward by a year drops no result that Metorite has not had.
  w.m.prune(now + 365 * day);
  assert.equal(fs.readdirSync(w.m.journalDir()).length, 3);
}));

test('a wall clock moved back does not stall the wait of the loop', T, async () => {
  const { pause } = await import('../src/forge.mjs');
  const real = Date.now;
  const t0 = performance.now();
  let calls = 0;
  Date.now = () => { calls += 1; return real() - (calls > 1 ? 10 * 3600 * 1000 : 0); };
  try {
    const done = await Promise.race([pause(2100).then(() => 'woke'), new Promise((r) => setTimeout(() => r('stalled'), 8000))]);
    assert.equal(done, 'woke');
  } finally { Date.now = real; }
  const took = performance.now() - t0;
  assert.ok(took >= 2000 && took < 8000, String(took));
  // The monotonic clock is the one that counts: a fake one ends the wait at once.
  let mono = 0;
  const t1 = performance.now();
  await pause(60000, undefined, undefined, () => (mono += 30000));
  assert.ok(performance.now() - t1 < 5000);
});

test('the loop never spins: each wait is at least 2 seconds, and a failure waits 5 seconds up to 5 minutes', T, () => world(async (w) => {
  const fakes = [
    () => { throw new (class extends Error {})('x'); },
    async () => ({ start: [], stop: [], wait_s: 0 }),
    async () => ({ start: [], stop: [], wait_s: 99999 }),
  ];
  for (const fake of fakes) {
    const waits = [];
    const ctl = new AbortController();
    const f = w.make({ syncer: () => ({ sync: fake }), random: () => 0, sleep: async (ms) => { waits.push(ms); if (waits.length >= 10) ctl.abort(); } });
    await w.m.runForeman(f, { signal: ctl.signal });
    assert.equal(waits.length, 10);
    for (const ms of waits) { assert.ok(ms >= w.m.MIN_GAP_MS, String(ms)); assert.ok(ms <= 900000, String(ms)); }
  }
  // The limit doubles from 5 seconds up to 5 minutes.
  const { MetoriteError } = await import('../src/metorite.mjs');
  const f = w.make({ random: () => 1 });
  const seen = [];
  for (let i = 1; i <= 9; i++) { f.fails = i; seen.push(w.m.backoffMs(f, new MetoriteError('down')) / 1000); }
  assert.deepEqual(seen, [5, 10, 20, 40, 80, 160, 300, 300, 300]);
  f.fails = 1;
  assert.equal(w.m.backoffMs({ ...f, random: () => 0 }, new MetoriteError('busy', 120)), 120000, 'a wait that the server names');
  // With real timers and a server that fails, one second holds one sync.
  w.refuse(500);
  const real = w.make();
  const stop = new AbortController();
  const n = w.syncs().length;
  const loop = w.m.runForeman(real, { signal: stop.signal });
  await sleep(1500);
  stop.abort();
  await loop;
  assert.equal(w.syncs().length - n, 1);
}));

test('the CLIs of the report come from the adapters, short and plain', T, () => world(async (w) => {
  const rows = w.m.agentRows();
  const claude = rows.find((r) => r.agent === 'claude');
  assert.deepEqual(claude, { agent: 'claude', version: '9.9.9', signed_in: 'yes', proof: 'live' });
  for (const r of rows) { assert.match(r.agent, w.m.CLI_KEY); assert.ok(r.version === null || r.version.length <= 20); }
}));

// ---- A start time that could not be read (review P1) ----

/** A system on which no start time reads: /proc throws, and PowerShell or ps fails. */
const NO_START = { readFile: () => { throw new Error('no /proc'); }, run: () => ({ status: 1, stdout: '' }) };

test('a start time that could not be read keeps a live job running, and a later stop still stops it', T, () => world(async (w) => {
  const o = order();
  w.answer({ start: [o] });
  const a = w.make({ sys: NO_START });
  await w.m.cycle(a);
  const [p] = await started(w, 1);
  assert.equal(w.entry(o.start_id).procStart, null);
  w.answer({});
  await w.m.cycle(a);
  await w.m.cycle(w.make({ sys: NO_START })); // and after a restart
  assert.deepEqual(w.syncs().at(-1).body.jobs, [{ start_id: o.start_id, state: 'running' }], 'unknown is not different');
  w.answer({ stop: [{ start_id: o.start_id }] });
  assert.equal((await w.m.cycle(a)).stopped, 1);
  await until(() => !alive(p.child), 30000);
}));

test('the stop of two revoked answers reaches a job whose start time could not be read', T, () => world(async (w) => {
  const o = order();
  w.answer({ start: [o] });
  const a = w.make({ sys: NO_START });
  await w.m.cycle(a);
  const [p] = await started(w, 1);
  w.refuse(401, { error: 'revoked' });
  await w.m.cycle(a);
  assert.equal((await w.m.cycle(a)).stopped, 1);
  await until(() => !alive(p.child), 30000);
}));

// ---- Start ids that are no plain UUID (verifier P2) ----

test('a start or stop id that is a path, a device name or no plain UUID writes no file and starts nothing', T, () => world(async (w) => {
  const a = w.make();
  w.m.journalDir();
  const forgeDir = path.join(w.f.home, 'forge');
  const names = (d) => fs.readdirSync(d).filter((n) => !/^forge\.log/.test(n)).sort();
  const before = { home: names(w.f.home), forge: names(forgeDir), journal: names(w.m.journalDir()) };
  const ids = ['..', 'x/../../evil', '../../../evil', 'a/b', 'a\\b', `${crypto.randomUUID()}\u0000`, crypto.randomUUID().toUpperCase(), 'a'.repeat(300), 'CON', 'NUL', 'COM1.json', '', null, 7];
  for (const id of ids) {
    assert.equal(await w.m.handleStart(a, order({ start_id: id })), 'dropped', String(id));
    assert.equal(w.m.handleStop(a, { start_id: id }), 'dropped', String(id));
  }
  assert.deepEqual({ home: names(w.f.home), forge: names(forgeDir), journal: names(w.m.journalDir()) }, before);
  assert.ok(!fs.existsSync(path.join(path.dirname(w.f.home), 'evil.json')));
  assert.equal(w.forgeJobs().length, 0);
}));

// ---- One loop on one machine: the lock (verifier P2) ----

test('a second loop on the same machine ends at once, and a stale lock is taken over', T, () => world(async (w) => {
  const lock = path.join(w.f.home, 'forge', 'loop.lock');
  const first = w.m.takeLoopLock(w.make());
  const ctl = new AbortController();
  await assert.rejects(w.m.runForeman(w.make({ sleep: async () => ctl.abort() }), { signal: ctl.signal }), /Another Foreman runs this loop/);
  first.release();
  assert.ok(!fs.existsSync(lock));
  const { procStart } = await import('../src/tree.mjs');
  const take = (held, ageMs = 0) => {
    fs.writeFileSync(lock, typeof held === 'string' ? held : JSON.stringify(held));
    const t = new Date(Date.now() - ageMs);
    fs.utimesSync(lock, t, t);
    try { w.m.takeLoopLock(w.make()).release(); return 'taken'; } catch { return 'refused'; } finally { try { fs.unlinkSync(lock); } catch { /* gone */ } }
  };
  const gone = Number((await import('node:child_process')).spawnSync(process.execPath, ['-e', 'process.stdout.write(String(process.pid))'], { encoding: 'utf8' }).stdout);
  assert.equal(take({ pid: process.pid, start: procStart(process.pid) }), 'refused', 'a live holder');
  assert.equal(take({ pid: gone, start: 'linux:1' }), 'taken', 'a holder that is gone');
  assert.equal(take({ pid: process.pid, start: 'linux:1' }), 'taken', 'a pid that another process has now');
  assert.equal(take({ pid: process.pid, start: null }), 'refused', 'an unknown start time and a fresh lock');
  assert.equal(take({ pid: process.pid, start: null }, 20 * 60 * 1000), 'taken', 'an unknown start time and a lock that nobody touched');
  assert.equal(take('not json'), 'refused', 'a lock that does not read is not known');
  assert.equal(take('not json', 20 * 60 * 1000), 'taken');
}));

// ---- The cap of the journal, and the wait after a refusal (review P3) ----

test('a full journal takes no new order, and says so once in a sync', T, () => world(async (w) => {
  for (let i = 0; i < w.m.JOURNAL_MAX; i++) fs.writeFileSync(path.join(w.m.journalDir(), `old-${i}`), '');
  const said = [];
  const a = w.make({ say: (t) => said.push(t) });
  w.answer({ start: [order(), order()], stop: [{ start_id: crypto.randomUUID() }] });
  const r = await w.m.cycle(a);
  assert.equal(r.acted, 0);
  assert.equal(fs.readdirSync(w.m.journalDir()).length, w.m.JOURNAL_MAX);
  assert.equal(said.filter((t) => /which is the limit/.test(t)).length, 1);
  assert.equal(w.forgeJobs().length, 0);
}));

test('a refused or a dropped order does not shorten the wait', T, () => world(async (w) => {
  const a = w.make();
  w.answer({ start: [order({ folder: 'other' }), order({ start_id: 'x' })] });
  const r = await w.m.cycle(a);
  assert.equal(r.acted, 0);
  assert.equal(r.waitMs, 60000);
}));

// ---- Round 2 of the review ----

test('two takers of one stale lock: when one takes it in the gap of the other, one Foreman holds it', T, () => world(async (w) => {
  const lock = path.join(w.f.home, 'forge', 'loop.lock');
  fs.mkdirSync(path.dirname(lock), { recursive: true });
  const gone = Number((await import('node:child_process')).spawnSync(process.execPath, ['-e', 'process.stdout.write(String(process.pid))'], { encoding: 'utf8' }).stdout);
  fs.writeFileSync(lock, JSON.stringify({ pid: gone, start: 'linux:1', instance: '0'.repeat(16) }));
  const a = w.make();
  let aLock = null;
  // B checks the old holder. Its check runs the whole take of A, and then says "gone".
  const b = w.make({ sys: { kill: () => { if (!aLock) aLock = w.m.takeLoopLock(a); throw Object.assign(new Error('x'), { code: 'ESRCH' }); } } });
  assert.throws(() => w.m.takeLoopLock(b), /Another Foreman runs this loop/);
  assert.ok(aLock, 'A took the stale lock');
  assert.equal(JSON.parse(fs.readFileSync(lock, 'utf8')).instance, a.instance, 'A holds it, and B did not move it');
  assert.ok(!fs.existsSync(`${lock}.take`));
  aLock.release();
}));

test('an empty or a fresh lock of a live Foreman is never taken', T, () => world(async (w) => {
  const lock = path.join(w.f.home, 'forge', 'loop.lock');
  const first = w.m.takeLoopLock(w.make());
  assert.throws(() => w.m.takeLoopLock(w.make()), /Another Foreman/, 'a fresh lock');
  first.release();
  fs.writeFileSync(lock, ''); // as a Foreman between its open and its write
  assert.throws(() => w.m.takeLoopLock(w.make()), /Another Foreman/, 'an empty lock is not known, and it is fresh');
  const t = new Date(Date.now() - 20 * 60 * 1000);
  fs.utimesSync(lock, t, t);
  w.m.takeLoopLock(w.make()).release();
}));

test('the wait of the loop touches the lock, so a long wait never makes it stale', T, () => world(async (w) => {
  const lock = path.join(w.f.home, 'forge', 'loop.lock');
  const ctl = new AbortController();
  let mono = 0;
  let age = null;
  const old = () => { const t = new Date(Date.now() - 20 * 60 * 1000); fs.utimesSync(lock, t, t); };
  const f = w.make({
    syncer: () => ({ sync: async () => { old(); throw new Error('down'); } }),
    sleep: async (ms, signal, changed) => {
      await w.m.pause(ms, signal, changed, () => (mono += 3000));
      age = Date.now() - fs.statSync(lock).mtimeMs;
      ctl.abort();
    },
  });
  await w.m.runForeman(f, { signal: ctl.signal });
  assert.ok(age !== null && age < 60000, String(age));
}));

test('the check for an administrator that could not run is done again after 5 minutes, and the log names its cause once', T, () => world(async (w) => {
  let runs = 0;
  const said = [];
  const sys = { platform: 'win32', env: {}, run: () => { runs += 1; return { status: null, stdout: '', error: Object.assign(new Error('x'), { code: 'ETIMEDOUT' }) }; } };
  let t = Date.now();
  const a = w.make({ sys, now: () => t, say: (x) => said.push(x) });
  const orders = [order(), order(), order()];
  w.answer({ start: orders });
  await w.m.cycle(a);
  for (const o of orders) assert.equal(w.entry(o.start_id).result, 'not_your_machine');
  assert.equal(runs, 1);
  assert.equal(said.filter((t) => /did not answer in 15 seconds/.test(t)).length, 1);
  w.answer({ start: [order()] });
  await w.m.cycle(a);
  assert.equal(runs, 1, 'the unsure answer stays, so the next sync starts no PowerShell');
  t += w.m.AGENTS_EVERY_MS;
  await w.m.cycle(a);
  assert.equal(runs, 2, 'after 5 minutes it checks again');
}));

test('the stub of a stop for an unknown id goes 1 hour after Metorite had it, and a real result stays', T, () => world(async (w) => {
  const now = Date.now();
  const put = (e, hoursAgo) => {
    const full = { v: 1, startId: crypto.randomUUID(), state: 'ended', result: 'stopped', takenAt: new Date(now).toISOString(), endedAt: new Date(now).toISOString(), ...e };
    const file = w.m.journalFile(full.startId);
    fs.writeFileSync(file, JSON.stringify(full));
    const t = new Date(now - hoursAgo * 3600 * 1000);
    fs.utimesSync(file, t, t);
    return full.startId;
  };
  const sent = new Date(now).toISOString();
  const goes = put({ stub: true, sentAt: sent }, 2);
  const stays = [put({ stub: true, sentAt: sent }, 0.5), put({ stub: true, sentAt: null }, 30), put({ jobId: 'abcd1234', sentAt: sent }, 2)];
  w.m.prune(now);
  assert.ok(!fs.existsSync(w.m.journalFile(goes)));
  for (const sid of stays) assert.ok(fs.existsSync(w.m.journalFile(sid)), sid);
  // A stop for an unknown id makes a stub.
  const o = order();
  w.m.handleStop(w.make(), { start_id: o.start_id });
  assert.equal(w.entry(o.start_id).stub, true);
}));

// ---- Round 3 of the review: the lock ----

test('an old take file of a crashed taker goes, that start refuses, and the next start takes the lock; a fresh take file stays', T, () => world(async (w) => {
  const lock = path.join(w.f.home, 'forge', 'loop.lock');
  const take = `${lock}.take`;
  fs.mkdirSync(path.dirname(lock), { recursive: true });
  const gone = Number((await import('node:child_process')).spawnSync(process.execPath, ['-e', 'process.stdout.write(String(process.pid))'], { encoding: 'utf8' }).stdout);
  const stale = JSON.stringify({ pid: gone, start: 'linux:1', instance: '0'.repeat(16) });
  const age = (file, ms) => { const t = new Date(Date.now() - ms); fs.utimesSync(file, t, t); };
  fs.writeFileSync(lock, stale);
  fs.writeFileSync(take, 'a taker that crashed');
  assert.throws(() => w.m.takeLoopLock(w.make()), /Another Foreman/, 'a fresh take file: refuse');
  assert.ok(fs.existsSync(take), 'a fresh take file stays');
  age(take, 61000);
  assert.throws(() => w.m.takeLoopLock(w.make()), /Another Foreman/, 'the start that removes it refuses');
  assert.ok(!fs.existsSync(take), 'an old take file goes');
  w.m.takeLoopLock(w.make()).release();
}));

test('a loop whose lock another Foreman took stops at its next touch, and says so once', T, () => world(async (w) => {
  const lock = path.join(w.f.home, 'forge', 'loop.lock');
  const said = [];
  let calls = 0;
  const ctl = new AbortController();
  const f = w.make({
    say: (t) => said.push(t),
    syncer: () => ({ sync: async () => ({ start: [], stop: [], wait_s: 60 }) }),
    sleep: async (ms, signal, changed) => {
      calls += 1;
      if (calls === 1) fs.writeFileSync(lock, JSON.stringify({ pid: process.pid, start: null, instance: 'f'.repeat(16) }));
      if (calls >= 3) ctl.abort();
      const woke = changed();
      if (calls === 1) assert.equal(woke, true, 'the wait wakes when the lock is not ours');
    },
  });
  assert.equal(await w.m.runForeman(f, { signal: ctl.signal }), 'lock_lost');
  assert.equal(calls, 1);
  assert.deepEqual(said.filter((t) => t === w.m.LOCK_LOST), [w.m.LOCK_LOST]);
  assert.ok(fs.existsSync(lock), 'the lock of the other Foreman stays');
}));

test('a home folder that cannot hold a hard link refuses the lock with one plain sentence, and leaves no temp file', T, () => world(async (w) => {
  const link = () => { throw Object.assign(new Error('raw text of the system'), { code: 'ENOTSUP' }); };
  assert.throws(() => w.m.takeLoopLock(w.make({ sys: { link } })), /^Error: The home folder of Foreman cannot hold its lock file, for example on FAT or a network share\./);
  const forgeDir = path.join(w.f.home, 'forge');
  assert.deepEqual(fs.readdirSync(forgeDir).filter((n) => /\.tmp$|loop\.lock/.test(n)), []);
  assert.match(fs.readFileSync(path.join(forgeDir, 'forge.log'), 'utf8'), /cannot hold its lock file/);
  assert.ok(!/raw text of the system/.test(fs.readFileSync(path.join(forgeDir, 'forge.log'), 'utf8')));
}));

// FORGE-W10: the account list of the report.
const ACCOUNTS = [{ id: 'abcdef012345', provider: 'claude', plan: 'max', live: true, session_pct: null, session_resets_at: null, weekly_pct: 47, weekly_resets_at: null, usage_error: null }];

test('a Foreman with an account provider adds `accounts` to the report, and one with none adds no key', T, () => world(async (w) => {
  w.answer({});
  await w.m.cycle(w.make({ accounts: null }));
  assert.equal(Object.hasOwn(w.syncs().at(-1).body, 'accounts'), false, 'no provider, no key');
  await w.m.cycle(w.make({ accounts: async () => ACCOUNTS }));
  assert.deepEqual(w.syncs().at(-1).body.accounts, ACCOUNTS);
  await w.m.cycle(w.make({ accounts: () => [] }));
  assert.deepEqual(w.syncs().at(-1).body.accounts, [], 'an empty list says: no account');
}));

test('a provider that fails or answers null never stops the sync, and adds no key', T, () => world(async (w) => {
  w.answer({});
  const n = w.syncs().length;
  const r1 = await w.m.cycle(w.make({ accounts: async () => { throw new Error('the status command hung'); } }));
  const r2 = await w.m.cycle(w.make({ accounts: () => null }));
  assert.equal(r1.error, undefined);
  assert.equal(r2.error, undefined);
  const s = w.syncs();
  assert.equal(s.length, n + 2, 'both reports went up');
  assert.equal(Object.hasOwn(s.at(-1).body, 'accounts'), false);
  assert.equal(Object.hasOwn(s.at(-2).body, 'accounts'), false);
}));

test('a provider that never answers is dropped after the timeout, and the sync goes on', T, () => world(async (w) => {
  w.answer({});
  const n = w.syncs().length;
  const t0 = Date.now();
  const r = await w.m.cycle(w.make({ accounts: () => new Promise(() => {}), accountsTimeoutMs: 80 }));
  assert.equal(r.error, undefined);
  assert.ok(Date.now() - t0 < 5000);
  assert.equal(w.syncs().length, n + 1);
  assert.equal(Object.hasOwn(w.syncs().at(-1).body, 'accounts'), false);
}));

test('a Foreman made with no option reads its own account', T, () => world(async (w) => {
  const { reportedAccounts } = await import('../src/accountreport.mjs');
  assert.equal(w.make().accounts, reportedAccounts);
  assert.equal(w.make({ accounts: null }).accounts, null);
}));

test('the number leaves the version line before the cut, so a cut never changes it', async () => {
  const { wireVersion } = await import('../src/forge.mjs');
  assert.equal(wireVersion('GitHub Copilot CLI 1.0.100.'), '1.0.100');
  assert.equal(wireVersion('2.1.357 (Claude Code)'), '2.1.357');
  assert.equal(wireVersion('codex-cli 0.128.0-alpha.3'), '0.128.0-alpha.3');
  assert.equal(wireVersion('nightly build'), 'nightly build');
  assert.equal(wireVersion(null), '');
});
