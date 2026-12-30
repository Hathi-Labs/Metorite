// FORGE-7b (task 5960): `foreman watch` with a runner token. The sync takes the
// place of the read of the runs, and a start order starts an agent.
// A fake Metorite, fake CLIs and a sandbox home. No live call.
import assert from 'node:assert/strict';
import crypto from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import { asks, git, ME, MACHINE, newToken, once, PERSON, project, run, world } from './forge-helpers.mjs';
import { WIN, alive, installFake, sleep, until } from './helpers.mjs';
import { connect, connectRunner } from '../src/connect.mjs';
import { forgetRunner, hasRunner, loadToken, saveConnection, saveRunner } from '../src/connection.mjs';
import { ADAPTERS } from '../src/adapters.mjs';
import { AGENTS_EVERY_MS, agentRows, checkStart, cycle, handleStart, handleStop, journalDir, journalFile, mcpFirst, newForeman } from '../src/forge.mjs';
import { createReader } from '../src/metorite.mjs';
import { closeIdle, reportReach } from '../src/reach.mjs';

const ORG = '11111111-2222-4333-8444-555555555555';
const OTHER = '99999999-2222-4333-8444-555555555555';
const PROJECT = '0aaaaaaa-2222-4333-8444-555555555555';
const AGENTS = [{ agent: 'claude', version: '9.9.9', signed_in: 'yes', proof: 'live' }];
const give = (text) => ({ readSecret: async () => text });
const order = (over = {}) => ({ start_id: crypto.randomUUID(), run_id: crypto.randomUUID(), task_id: crypto.randomUUID(), project_id: PROJECT, agent: 'claude', folder: 'Work', kind: 'work', ...over });

/** A world where the person did each step: a sign-in, a bound folder and (unless `runner` is false) a runner token. */
const seat = (name, body, { runner = true, folder = 'work', extraEnv = {} } = {}) => world(name, { extraEnv: { FOREMAN_TEST_MACHINE: '0123456789abcdef0123456789abcdef', FOREMAN_POLITE_MS: '1500', ...extraEnv } }, async (f) => {
  installFake(f.bin, 'claude', 'fake-claude-forge.cjs');
  const pids = path.join(f.root, 'pids');
  fs.mkdirSync(pids);
  f.env.FAKE_PIDS = pids;
  const kept = { ...process.env };
  Object.assign(process.env, extraEnv, { PATH: f.env.PATH, ...(WIN ? { Path: f.env.PATH } : {}), FAKE_RECORD: f.env.FAKE_RECORD, FAKE_PIDS: pids, FOREMAN_TEST_FREE_MB: '999999', FOREMAN_STALE_MS: '4000', FOREMAN_POLITE_MS: '1500', CLAUDE_CONFIG_DIR: f.env.CLAUDE_CONFIG_DIR });
  f.runner = newToken();
  f.set({ runnerToken: f.runner, who: { organization_id: ORG } });
  saveConnection({ token: f.token, email: ME, machine: MACHINE, organizationId: ORG });
  if (folder) bind(f, f.work, 'Work');
  if (runner) saveRunner(f.runner);
  f.syncs = () => f.calls().filter((c) => c.path === '/foreman/sync');
  f.reads = () => f.calls().filter((c) => c.tool === 'list_agent_runs' && !c.agent);
  f.answer = (a = {}) => f.set({ sync: { answer: { start: [], stop: [], wait_s: 5, ...a } } });
  f.forge = () => f.jobs().filter((j) => /^forge-/.test(j.name || ''));
  f.procs = () => fs.readdirSync(pids).map((n) => JSON.parse(fs.readFileSync(path.join(pids, n), 'utf8')));
  f.answer();
  try { await body(f); } finally {
    for (const p of f.procs()) if (alive(p.child)) { try { process.kill(p.child, 'SIGKILL'); } catch { /* gone */ } }
    for (const k of Object.keys(process.env)) if (!(k in kept)) delete process.env[k];
    Object.assign(process.env, kept);
  }
});
function bind(f, folder, label) {
  const r = f.run(['allow', folder, '--project', PROJECT, '--label', label], { env: PERSON });
  assert.equal(r.code, 0, r.out + r.err);
}
const inside = (f, over = {}) => newForeman({ machine: 'a'.repeat(32), folders: [{ label: 'Work', projectId: PROJECT, path: f.work }], agents: AGENTS, accounts: null, org: ORG, ...over });

/** FORGE-7c: short waits, and a fake claude with background sessions. */
const STEER = { extraEnv: { FOREMAN_BG_POLL_MS: '100', FOREMAN_BG_SILENT_MS: '8000' } };
const steer = (f) => { installFake(f.bin, 'claude', 'fake-claude-mcp.cjs'); f.run(['config', 'remoteControl', 'on']); };
const behave = (f, o) => fs.writeFileSync(path.join(f.root, 'bg.json'), JSON.stringify(o));
/** The starts of the fake claude. The fake codex also writes each status call. */
const starts = (f) => f.records().filter((r) => r.argv && ['--bg', '-p'].includes(r.argv[0]));
const stops = (f) => f.records().filter((r) => r.stop).map((r) => r.stop);
const reports = (f) => f.calls().filter((c) => c.tool === 'report_session_reach');
/** The result of an order, as Metorite got it. */
const ended = (f, o) => f.syncs().flatMap((c) => c.body.jobs).filter((j) => j.start_id === o.start_id && j.state === 'ended').at(-1)?.result;
const sessionState = (f, id) => JSON.parse(fs.readFileSync(path.join(f.env.CLAUDE_CONFIG_DIR, 'jobs', id, 'state.json'), 'utf8')).state;

// ---- 1. The sync takes the place of the read ----

seat('with a runner token, watch syncs, starts the order, stops it, and never reads the runs', async (f) => {
  f.add(run()); // a run that the read of before would start
  const w = f.start(['watch']);
  await until(() => f.syncs().length >= 1, 20000);
  const first = f.syncs()[0];
  assert.equal(first.runner, true, 'the sync has the runner token');
  assert.deepEqual(first.body.folders, [{ label: 'Work', project_id: PROJECT }]);
  assert.equal(first.body.agents[0].agent, 'claude');
  assert.match(first.body.machine, /^[0-9a-f]{32}$/);
  for (const secret of [f.token, f.runner, f.work, '0123456789abcdef0123456789abcdef']) assert.ok(!JSON.stringify(first.body).includes(secret));
  const o = order();
  f.answer({ start: [o] });
  await until(() => f.procs().length === 1, 30000);
  assert.deepEqual(f.forge().map((j) => j.task), [o.task_id]);
  // The agent of the job gets the token of the member, and never the runner token.
  const mcp = fs.readFileSync(path.join(f.home, 'jobs', f.forge()[0].id, 'mcp.json'), 'utf8');
  assert.ok(!mcp.includes('connection-runner') && !mcp.includes(f.runner));
  f.answer({ stop: [{ start_id: o.start_id }] });
  await until(() => f.procs().every((p) => !alive(p.child)), 30000);
  await until(() => f.syncs().some((c) => c.body.jobs.some((j) => j.start_id === o.start_id && j.state === 'ended' && j.result === 'stopped')), 20000);
  assert.equal(f.reads().length, 0, 'no read of the runs');
  assert.equal(asks(f).length, 0);
  assert.ok(!(w.out + fs.readFileSync(path.join(f.home, 'forge', 'forge.log'), 'utf8')).includes('mbt_'));
  // A second watcher ends at once, because one loop holds the lock.
  const second = f.start(['watch']);
  assert.equal(await second.ended, 1);
  assert.match(second.out, /Another Foreman runs this loop/);
  // The watcher dies, and the next one takes the lock over at once.
  w.child.kill('SIGKILL');
  await w.ended;
  const n = f.syncs().length;
  f.start(['watch']);
  await until(() => f.syncs().length > n, 20000);
});

seat('without a runner token, watch reads the runs and sends no sync', async (f) => {
  f.start(['watch']);
  await until(() => f.reads().length >= 2, 20000);
  assert.equal(f.syncs().length, 0);
  assert.ok(!fs.existsSync(path.join(f.home, 'forge')));
}, { runner: false });

seat('a running watcher notices a new runner token, and also when it goes away', async (f) => {
  f.start(['watch']);
  await until(() => f.reads().length >= 1, 20000);
  saveRunner(f.runner);
  await until(() => f.syncs().length >= 1, 20000);
  const reads = f.reads().length;
  await sleep(2500);
  assert.equal(f.reads().length, reads, 'the read ended');
  forgetRunner();
  await until(() => f.reads().length > reads, 20000);
}, { runner: false });

seat('a runner token that does not open never brings the read back', async (f) => {
  fs.writeFileSync(path.join(f.home, 'connection-runner.json'), '{}');
  const w = f.start(['watch']);
  await until(() => /runner token .*not safe to use.*foreman connect --runner/.test(w.out), 20000);
  await sleep(1500);
  assert.equal(f.reads().length + f.syncs().length, 0);
}, { runner: false });

seat('--once does one sync, and an error is one sentence that names the right command', async (f) => {
  const o = order();
  f.answer({ start: [o] });
  const r = once(f);
  assert.equal(r.code, 0, r.out + r.err);
  assert.deepEqual(r.json.started.map((s) => [s.run, s.task]), [[o.run_id, o.task_id]]);
  assert.equal(f.syncs().length, 1);
  assert.equal(f.reads().length, 0);
  f.set({ sync: { status: 401, body: { error: 'revoked' } } });
  const bad = once(f);
  assert.equal(bad.code, 1);
  assert.match(bad.json.error, /revoked the token.*foreman connect --runner$/);
  f.set({ sync: { status: 401 } });
  assert.match(once(f).json.error, /did not accept.*foreman connect --runner$/);
  f.set({ sync: { status: 403 } });
  assert.match(once(f).json.error, /refused this machine.*foreman connect --runner$/);
});

seat('--agent and --folder make the report smaller', async (f) => {
  const other = path.join(f.root, 'other');
  fs.mkdirSync(other);
  bind(f, other, 'Other');
  once(f);
  assert.deepEqual(f.syncs().at(-1).body.folders.map((x) => x.label), ['Work', 'Other']);
  assert.deepEqual(f.syncs().at(-1).body.agents.map((x) => x.agent).slice(0, 2), ['claude', 'codex']);
  f.run(['watch', '--once', '--json', '--folder', other, '--agent', 'claude']);
  assert.deepEqual(f.syncs().at(-1).body.folders.map((x) => x.label), ['Other']);
  assert.deepEqual(f.syncs().at(-1).body.agents.map((x) => x.agent), ['claude']);
});

// ---- 2. Watching is off ----

seat('watch --off starts nothing, a stop still arrives, and --on starts the order that waits', async (f) => {
  const live = order();
  f.answer({ start: [live] });
  f.start(['watch']);
  await until(() => f.procs().length === 1, 30000);
  f.run(['watch', '--off']);
  f.answer({});
  await until(() => f.syncs().at(-1).body.folders.length === 0, 20000); // so Metorite hands out no order
  const other = path.join(f.root, 'other');
  fs.mkdirSync(other);
  bind(f, other, 'Other');
  const late = order({ folder: 'Other' });
  const n = f.syncs().length;
  f.answer({ start: [late], stop: [{ start_id: live.start_id }] }); // and an order that came all the same
  await until(() => f.syncs().length >= n + 2, 30000);
  await until(() => !alive(f.procs()[0].child), 30000);
  assert.equal(f.procs().length, 1, 'nothing new started');
  assert.ok(!fs.existsSync(journalFile(late.start_id)), 'no file says that Foreman took it, so it can start later');
  f.run(['watch', '--on']);
  await until(() => f.procs().length === 2, 30000);
  assert.deepEqual(f.forge().map((j) => j.task).sort(), [live.task_id, late.task_id].sort());
});

seat('--once with watching off does a sync for the stops, and starts nothing', async (f) => {
  f.run(['watch', '--off']);
  f.answer({ start: [order()] });
  const r = once(f);
  assert.deepEqual([r.code, r.json], [0, { on: false, started: [], sync: true }]);
  assert.equal(f.syncs().length, 1);
  assert.equal(f.jobs().length, 0);
});

seat('watching that turns on after the report left holds the order of that answer, and refuses nothing', async (f) => {
  let on = false;
  const o = order();
  f.answer({ start: [o] });
  const a = inside(f, { mayStart: () => { const was = on; on = true; return was; }, readFolders: () => [] });
  await cycle(a);
  assert.ok(!fs.existsSync(journalFile(o.start_id)));
  assert.equal(f.jobs().length, 0);
});

seat('a person who turns watching off while the copy is made gets no job, and the order is free again', async (f) => {
  const { repo } = project(f);
  let asked = 0;
  const a = inside(f, { folders: [{ label: 'Work', projectId: PROJECT, path: repo }], mayStart: () => (asked += 1) === 1 });
  const o = order();
  assert.equal(await handleStart(a, o), 'held');
  assert.equal(asked, 2, 'before the copy and after it');
  assert.equal(f.jobs().length, 0);
  assert.ok(!fs.existsSync(journalFile(o.start_id)));
  assert.equal(await handleStart(inside(f, { folders: a.folders }), o), 'started');
});

// ---- 3. One plain folder holds one job ----

seat('two orders never share a plain folder: the second one waits, and starts when the first one ended', async (f) => {
  const a = inside(f);
  const [x, y] = [order(), order()];
  f.answer({ start: [x, y] });
  await cycle(a);
  const word = (o) => JSON.parse(fs.readFileSync(journalFile(o.start_id), 'utf8'));
  assert.equal(word(x).state, 'running');
  assert.ok(!fs.existsSync(journalFile(y.start_id)), 'no file, so Metorite gives it again');
  assert.equal(f.forge().length, 1);
  f.answer({ start: [y] });
  await cycle(a);
  assert.deepEqual(f.syncs().at(-1).body.jobs.map((j) => j.start_id), [x.start_id], 'and no refusal goes up');
  f.run(['stop', '--all']);
  await cycle(a);
  assert.equal(word(y).state, 'running');
  // The limit of the person is the same.
  f.run(['config', 'maxRunning', '1']);
  const z = order();
  assert.equal(await handleStart(a, z), 'held');
  assert.ok(!fs.existsSync(journalFile(z.start_id)));
  // Also a job that a person started, in a folder below it.
  const plain = path.join(f.root, 'plain');
  fs.mkdirSync(path.join(plain, 'inner'), { recursive: true });
  f.run(['allow', plain]);
  f.run(['start', '--agent', 'claude', '--folder', path.join(plain, 'inner'), '--job', 'x']);
  assert.deepEqual(checkStart(inside(f, { folders: [{ label: 'Work', projectId: PROJECT, path: plain }] }), order()), { why: 'room' });
});

seat('two tasks of a git project have two copies, and one copy has one job', async (f) => {
  const { repo } = project(f);
  const a = inside(f, { folders: [{ label: 'Work', projectId: PROJECT, path: repo }] });
  const x = order();
  assert.equal(await handleStart(a, x), 'started');
  assert.equal(await handleStart(a, order()), 'started');
  const again = order({ task_id: x.task_id });
  assert.equal(await handleStart(a, again), 'held');
  assert.ok(!fs.existsSync(journalFile(again.start_id)));
  assert.equal(new Set(f.forge().map((j) => j.folder)).size, 2);
  assert.match(git(repo, 'status', '--porcelain'), /a\.txt/, 'the files of the person stay');
});

// ---- 4 and 5. The CLIs of the report ----

seat('the loop reads the CLIs again after 5 minutes, and a failure keeps the last list', async (f) => {
  let t = Date.now();
  let mode = 'no';
  let reads = 0;
  const a = inside(f, { agents: undefined, now: () => t, readAgents: () => { reads += 1; if (mode === 'bad') throw new Error('x'); return [{ ...AGENTS[0], signed_in: mode }]; } });
  const said = async () => { await cycle(a); return f.syncs().at(-1).body.agents[0].signed_in; };
  assert.equal(await said(), 'no');
  mode = 'yes'; // the person signs in
  assert.equal(await said(), 'no');
  assert.equal(reads, 1);
  t += AGENTS_EVERY_MS;
  assert.equal(await said(), 'yes');
  mode = 'bad'; t += AGENTS_EVERY_MS;
  assert.equal(await said(), 'yes');
  assert.equal(reads, 3);
});

seat('a CLI that can sign in to Metorite is first in the report, also behind 8 others', async (f) => {
  const rows = Array.from({ length: 9 }, (_, i) => ({ id: `cli${i}` }));
  assert.deepEqual(mcpFirst([...rows, { id: 'claude' }, { id: 'codex' }]).map((r) => r.id), ['claude', ...rows.map((r) => r.id), 'codex']);
  assert.equal(agentRows()[0].agent, 'claude');
  assert.equal(f.jobs().length, 0);
});

// ---- 6. The status ----

seat('--status shows the loop, and says that nothing starts while FORGE_ORGS is off', async (f) => {
  const idle = f.run(['watch', '--status']).out;
  assert.match(idle, /A runner token is saved/);
  assert.match(idle, /FORGE_ORGS\)\. While that is off, "Ask an agent" starts nothing on this machine/);
  assert.match(idle, /pick the machine with the name of the runner token/);
  assert.match(idle, /No folder has a project, so no order can start/);
  assert.match(idle, /No watcher runs here/);
  bind(f, f.work, 'Work');
  f.start(['watch']);
  await until(() => f.run(['watch', '--status', '--json']).json.watching, 20000);
  const live = f.run(['watch', '--status']).out;
  assert.match(live, /Folders with a project: 1\./);
  assert.match(live, /A watcher looked \d+ seconds ago\. All is well\./);
  f.run(['watch', '--off']);
  await until(() => /A stop still arrives/.test(f.run(['watch', '--status', '--json']).json.state), 20000);
  assert.match(f.run(['watch', '--status']).out, /The sync still runs while watching is off/);
  f.set({ sync: { status: 403 } });
  f.run(['watch', '--on']);
  await until(() => /refused this machine/.test(f.run(['watch', '--status', '--json']).json.state), 20000);
  assert.equal(JSON.parse(fs.readFileSync(path.join(f.home, 'watch', 'status.json'), 'utf8')).refused, 'later', 'the page reads it');
  forgetRunner();
  assert.doesNotMatch(f.run(['watch', '--status']).out, /A runner token is saved/);
}, { folder: false });

// ---- 7. What the sync keeps, and what it starts ----

seat('the sync closes an old session, starts one with Remote Control, and reports its link one time, with no read of the runs', async (f) => {
  steer(f);
  const dir = path.join(f.home, 'jobs', 'aaaaaaaa');
  fs.mkdirSync(dir, { recursive: true });
  const old = new Date(Date.now() - 20 * 3600000).toISOString();
  fs.writeFileSync(path.join(dir, 'job.json'), JSON.stringify({ id: 'aaaaaaaa', agent: 'claude', status: 'done', turn: 1, folder: f.work, bgId: 'bbbbbbbb', startedAt: old, endedAt: old, link: 'https://claude.ai/code/session_x' }));
  const o = order();
  f.answer({ start: [o] });
  const w = f.start(['watch']);
  await until(() => stops(f).includes('bbbbbbbb'), 20000);
  await until(() => reports(f).length === 1, 30000);
  const n = f.syncs().length;
  await until(() => f.syncs().length >= n + 2, 30000);
  assert.equal(reports(f).length, 1);
  const { args, goodToken } = reports(f)[0];
  assert.equal(goodToken, true);
  assert.equal(args.run_id, o.run_id);
  assert.equal(args.session_id, f.forge()[0].bgId);
  assert.match(args.url, /^https:\/\/claude\.ai\/code\/session_/);
  assert.equal(starts(f).length, 1);
  assert.equal(starts(f)[0].argv[0], '--bg');
  assert.doesNotMatch(w.out + f.run(['watch', '--status']).out, /remoteControl/);
  assert.equal(f.reads().length, 0);
}, STEER);

// ---- 8. FORGE-7c: a person can open the session of a start order ----

for (const commands of [false, true]) {
  seat(`C1: a start order gets the arguments of the read path (commands: ${commands})`, async (f) => {
    if (commands) f.run(['allow', f.work, '--commands'], { env: PERSON });
    behave(f, { mode: commands ? 'auto' : 'acceptEdits' });
    steer(f);
    forgetRunner();
    f.add(run());
    assert.equal(once(f).code, 0);
    await until(() => asks(f)[0]?.status === 'done', 30000);
    saveRunner(f.runner);
    f.answer({ start: [order()] });
    assert.equal(once(f).code, 0);
    await until(() => starts(f).length === 2, 30000);
    const plain = (argv) => argv.map((x) => (x.endsWith('mcp.json') ? 'MCP' : x));
    const [read, sync] = starts(f).map((s) => plain(s.argv));
    assert.deepEqual(sync, read);
    assert.ok(sync.includes(commands ? 'auto' : 'acceptEdits'));
    assert.ok(sync.some((x) => x.startsWith('--remote-control=6524 · ')));
  }, STEER);
}

seat('C1: with the setting off, with a CLI that has no background start, and in a folder that is not trusted, the job is headless', async (f) => {
  const a = inside(f);
  const runOne = async () => {
    const n = starts(f).length;
    assert.equal(await handleStart(a, order()), 'started');
    await until(() => f.forge().every((j) => j.status === 'done'), 30000);
    return starts(f).slice(n).map((s) => s.argv[0]);
  };
  steer(f);
  f.run(['config', 'remoteControl', 'off']);
  assert.deepEqual(await runOne(), ['-p']);
  f.run(['config', 'remoteControl', 'on']);
  const claude = ADAPTERS.find((x) => x.id === 'claude');
  const { bg } = claude;
  try { claude.bg = undefined; assert.deepEqual(await runOne(), ['-p']); } finally { claude.bg = bg; }
  behave(f, { untrusted: true });
  assert.deepEqual(await runOne(), ['--bg', '-p']);
}, STEER);

seat('C2: a title that fails or hangs gives the plain name, and the checks come after the read of it', async (f) => {
  steer(f);
  const name = (s) => s.argv.find((x) => x.startsWith('--remote-control='));
  for (const [i, over] of [{}, { reader: () => { throw new Error('x'); } }, { reader: () => ({ read: () => new Promise(() => {}) }) }].entries()) {
    f.set({ noTitle: true });
    const o = order();
    assert.equal(await handleStart(inside(f, over), o), 'started');
    await until(() => starts(f).length === i + 1 && f.forge().every((j) => j.status === 'done'), 30000);
    assert.equal(name(starts(f)[i]), `--remote-control=task ${o.task_id.slice(0, 8)}`);
  }
  // Watching goes off, or the last slot goes away, while the title is read.
  let on = true;
  const read = (act) => ({ reader: () => ({ read: async () => { act(); return { task: {} }; } }), mayStart: () => on });
  const [x, y] = [order(), order()];
  assert.equal(await handleStart(inside(f, read(() => { on = false; })), x), 'held');
  on = true;
  assert.equal(await handleStart(inside(f, read(() => { process.env.FOREMAN_TEST_FREE_MB = '0'; })), y), 'held');
  for (const o of [x, y]) assert.ok(!fs.existsSync(journalFile(o.start_id)));
  assert.equal(f.forge().length, 3);
}, STEER);

seat('C3: a refusal before the claim uses no try and never moves the link, and another refusal ends after 6', async (f) => {
  steer(f);
  const o = order();
  f.add(run({ task_id: o.task_id })); // another open run of the same task
  await handleStart(inside(f), o);
  await until(() => f.forge()[0].link, 30000);
  const report = () => reportReach(createReader(loadToken()), ORG);
  f.set({ reach: { says: 'That run belongs to another member or connection. Report only the session of a run of this connection.' } });
  for (let i = 0; i < 8; i++) await report();
  f.set({ reach: { status: 503 } }); // Metorite does not answer: no try
  for (let i = 0; i < 8; i++) await report();
  f.set({ reach: {} });
  await report();
  await report();
  assert.equal(reports(f).length, 17, 'after the claim, one report');
  assert.deepEqual([...new Set(reports(f).map((c) => c.args.run_id))], [o.run_id]);
  const next = order();
  await handleStart(inside(f), next);
  await until(() => f.forge().length === 2 && f.forge()[1].link, 30000);
  f.set({ reach: { says: 'That run has ended, so it holds no live session.' } });
  for (let i = 0; i < 9; i++) await report();
  assert.equal(reports(f).filter((c) => c.args.run_id === next.run_id).length, 6);
  assert.equal(f.reads().length, 0);
}, STEER);

seat('C4: a stop order ends a working session, and a claude stop that fails is tried again', async (f) => {
  steer(f);
  behave(f, { state: 'working', stopFails: true });
  const o = order();
  f.answer({ start: [o] });
  f.start(['watch']);
  await until(() => f.forge()[0]?.link, 30000);
  f.answer({ stop: [{ start_id: o.start_id }] });
  await until(() => stops(f).length === 1, 30000);
  f.answer();
  await until(() => ended(f, o) === 'stopped', 30000);
  await until(() => stops(f).length >= 2, 30000); // a later sync asks again
  behave(f, { state: 'working' });
  await until(() => sessionState(f, f.forge()[0].bgId) === 'stopped', 30000);
  const n = stops(f).length;
  assert.ok(n <= 5);
  const s = f.syncs().length;
  await until(() => f.syncs().length >= s + 2, 30000);
  assert.equal(stops(f).length, n, 'a closed session is left alone');
}, STEER);

seat('C4: a session that claude stop does not close is never read as closed: the watcher says it, and closes it later', async (f) => {
  steer(f);
  behave(f, { state: 'working', stopFails: true });
  const o = order();
  const a = inside(f);
  await handleStart(a, o);
  await until(() => f.forge()[0].link, 30000);
  assert.equal(handleStop(a, { start_id: o.start_id }), 'stopping');
  await until(() => f.forge()[0].status === 'stopped', 30000);
  for (let i = 0; i < 8; i++) closeIdle(Date.now());
  assert.equal(stops(f).length, 5, 'the first tries come soon, and then one each hour');
  const { id, bgId } = f.forge()[0];
  const said = new RegExp(`The session ${bgId} of job ${id} did not close`);
  assert.match(f.run(['watch', '--status']).out, said);
  assert.equal(once(f).code, 0);
  assert.match(fs.readFileSync(path.join(f.home, 'forge', 'forge.log'), 'utf8'), said);
  closeIdle(Date.now() + 3601000);
  assert.equal(stops(f).length, 6);
  behave(f, {});
  closeIdle(Date.now() + 2 * 3601000);
  assert.equal(sessionState(f, bgId), 'stopped');
  assert.doesNotMatch(f.run(['watch', '--status']).out, said);
}, STEER);

seat('C4: no second session starts for a task while an earlier one did not close, on the sync and on the read', async (f) => {
  steer(f);
  behave(f, { state: 'working', stopFails: true });
  const { repo } = project(f);
  const a = inside(f, { folders: [{ label: 'Work', projectId: PROJECT, path: repo }] });
  const o = order();
  await handleStart(a, o);
  await until(() => f.forge()[0].link, 30000);
  handleStop(a, { start_id: o.start_id });
  await until(() => f.forge()[0].status === 'stopped', 30000);
  const again = order({ task_id: o.task_id });
  assert.equal(await handleStart(a, again), 'held');
  assert.ok(!fs.existsSync(journalFile(again.start_id)));
  forgetRunner();
  f.add(run({ task_id: o.task_id }));
  assert.equal(once(f).code, 0);
  assert.equal(asks(f).length, 0);
  assert.equal(starts(f).length, 1);
  behave(f, {});
  assert.equal(await handleStart(a, again), 'started');
  assert.equal(sessionState(f, f.forge().find((j) => j.name.includes(o.start_id.slice(0, 8))).bgId), 'stopped');
}, STEER);

seat('C8: a stop from another organization closes no session', async (f) => {
  steer(f);
  const o = order();
  await handleStart(inside(f), o);
  await until(() => f.forge()[0].status === 'done', 30000);
  await cycle(inside(f));
  assert.equal(handleStop(inside(f, { org: OTHER }), { start_id: o.start_id }), 'dropped');
  assert.deepEqual(stops(f), []);
  assert.equal(handleStop(inside(f), { start_id: o.start_id }), 'ended');
  assert.equal(stops(f).length, 1);
}, STEER);

seat('C4: a stop order closes the open session of a job that is done, and two revoked answers close each one', async (f) => {
  steer(f);
  const a = inside(f);
  const [x, y] = [order(), order()];
  for (const o of [x, y]) {
    await handleStart(a, o);
    await until(() => f.forge().every((j) => j.status === 'done'), 30000);
  }
  const of = (o) => f.forge().find((j) => j.task === o.task_id).bgId;
  await cycle(a);
  assert.deepEqual(stops(f), [], 'the sessions stay open for the person');
  f.answer({ stop: [{ start_id: x.start_id }] });
  await cycle(a);
  assert.deepEqual(stops(f), [of(x)]);
  f.set({ sync: { status: 401, body: { error: 'revoked' } } });
  await cycle(a);
  assert.deepEqual(stops(f), [of(x)], 'one answer closes nothing');
  await cycle(a);
  assert.deepEqual(stops(f), [of(x), of(y)]);
}, STEER);

seat('C5: a slow report delays no sync and no stop, and two reports never overlap', async (f) => {
  steer(f);
  behave(f, { state: 'working' });
  const o = order();
  f.set({ reach: { delayMs: 15000, status: 500 } });
  f.answer({ start: [o] });
  f.start(['watch']);
  await until(() => reports(f).length === 1, 30000);
  const { at } = reports(f)[0];
  f.answer({ stop: [{ start_id: o.start_id }] });
  await until(() => ended(f, o) === 'stopped', 30000);
  const last = f.syncs().find((c) => c.body.jobs.some((j) => j.start_id === o.start_id && j.state === 'ended'));
  assert.ok(last.at - at < 15000, 'the stop arrived and ended the job while the report waited');
  assert.ok(f.syncs().filter((c) => c.at > at && c.at < at + 15000).length >= 2);
  assert.equal(Math.max(...f.calls().map((c) => c.reaching || 0)), 1);
}, STEER);

seat('C5: a first token that Metorite refuses, or that does not open, never ends the loop', async (f) => {
  steer(f);
  const o = order();
  f.set({ reach: { status: 401 } });
  f.answer({ start: [o] });
  const w = f.start(['watch']);
  await until(() => reports(f).length >= 2, 40000); // each later sync tries again
  assert.equal(w.code, null);
  await until(() => ended(f, o) === 'done', 20000);
  w.child.kill();
  await w.ended;
  // A file that does not open. The loop knows its organization from it, and the token is bad.
  const file = path.join(f.home, 'connection.json');
  const saved = JSON.parse(fs.readFileSync(file, 'utf8'));
  fs.writeFileSync(file, JSON.stringify({ ...saved, secret: 'x' }));
  const n = reports(f).length;
  const s = f.syncs().length;
  const v = f.start(['watch']);
  await until(() => f.syncs().length >= s + 3, 40000);
  assert.equal(v.code, null);
  assert.equal(reports(f).length, n);
}, STEER);

seat('C6: a new Foreman adopts the background job, starts no second one, and reports its link', async (f) => {
  steer(f);
  behave(f, { state: 'working' });
  const o = order();
  f.set({ reach: { status: 503 } });
  f.answer({ start: [o] });
  const w = f.start(['watch']);
  await until(() => reports(f).length >= 1, 30000);
  w.child.kill('SIGKILL');
  await w.ended;
  f.set({ reach: {} });
  const n = reports(f).length;
  const s = f.syncs().length;
  f.start(['watch']); // the order still comes down
  await until(() => reports(f).length === n + 1, 30000);
  await until(() => f.syncs().length >= s + 2, 30000);
  assert.deepEqual(f.syncs().at(-1).body.jobs, [{ start_id: o.start_id, state: 'running' }]);
  assert.equal(starts(f).length, 1);
  assert.equal(reports(f).at(-1).args.run_id, o.run_id);
  // Its supervisor dies.
  f.answer();
  process.kill(f.forge()[0].supervisorPid, 'SIGKILL');
  await until(() => ended(f, o) === 'lost', 30000);
  await until(() => stops(f).length === 1, 30000);
  assert.equal(stops(f)[0], f.forge()[0].bgId);
}, STEER);

seat('C7: a working session takes a slot, an idle one does not, and 12 hours close it, also after the journal is pruned', async (f) => {
  steer(f);
  f.run(['config', 'maxRunning', '1']);
  const { repo } = project(f);
  const a = inside(f, { folders: [{ label: 'Work', projectId: PROJECT, path: repo }] });
  behave(f, { state: 'working' });
  const o = order();
  assert.equal(await handleStart(a, o), 'started');
  await until(() => f.forge()[0].link, 30000);
  assert.equal(await handleStart(a, order()), 'held');
  const { id, bgId } = f.forge()[0];
  const state = path.join(f.env.CLAUDE_CONFIG_DIR, 'jobs', bgId, 'state.json');
  fs.writeFileSync(state, JSON.stringify({ ...JSON.parse(fs.readFileSync(state, 'utf8')), state: 'done' }));
  await until(() => f.forge()[0].status === 'done', 30000);
  behave(f, {});
  assert.equal(await handleStart(a, order()), 'started');
  await until(() => f.forge().every((j) => j.status === 'done'), 30000);
  await cycle(a); // Metorite gets each result
  closeIdle(Date.now() + 11 * 3600000);
  assert.deepEqual(stops(f), []);
  // 8 days with no Foreman: one watcher prunes the journal and closes the session.
  const old = new Date(Date.now() - 8 * 24 * 3600000);
  const file = path.join(f.home, 'jobs', id, 'job.json');
  fs.writeFileSync(file, JSON.stringify({ ...JSON.parse(fs.readFileSync(file, 'utf8')), endedAt: old.toISOString() }));
  for (const p of [state, journalFile(o.start_id)]) fs.utimesSync(p, old, old);
  assert.equal(once(f).code, 0);
  assert.ok(!fs.existsSync(journalFile(o.start_id)));
  assert.deepEqual(stops(f), [bgId], 'the other one is new, so it stays');
}, STEER);

seat('C8: no report goes out with the token of another organization, on the sync and on the read', async (f) => {
  steer(f);
  const o = order();
  await handleStart(inside(f), o);
  await until(() => f.forge()[0].status === 'done', 30000);
  assert.equal(JSON.parse(fs.readFileSync(path.join(f.home, 'jobs', f.forge()[0].id, 'run.json'), 'utf8')).org, ORG);
  const as = (org) => { f.set({ who: { organization_id: org } }); saveConnection({ token: f.token, email: ME, machine: MACHINE, organizationId: org }); };
  as(OTHER);
  assert.equal(once(f).code, 0);
  forgetRunner();
  assert.equal(once(f).code, 0);
  assert.equal(reports(f).length, 0);
  as(ORG);
  saveRunner(f.runner);
  assert.equal(once(f).code, 0);
  assert.equal(reports(f).length, 1, 'and --once sends it before it ends');
}, STEER);

// ---- From the review of 7a: two tokens of two organizations ----

seat('connect keeps the runner token for the same person and organization only', async (f) => {
  assert.deepEqual(await connect(give(f.token)), { email: ME, machine: MACHINE });
  assert.ok(hasRunner());
  const gone = async (who) => {
    f.set({ who });
    const c = await connect(give(f.token));
    assert.equal(c.runnerForgotten, true, JSON.stringify(who));
    assert.ok(!hasRunner());
  };
  await gone({ organization_id: OTHER });
  saveRunner(f.runner); await gone({ organization_id: ORG });
  saveRunner(f.runner); await gone({ organization_id: ORG, email: 'other@example.invalid' });
  // What is not known is not the same: an answer with no organization, and a sign-in of an older Foreman.
  saveRunner(f.runner); await gone({ organization_id: 'org' });
  saveConnection({ token: f.token, email: ME, machine: MACHINE });
  saveRunner(f.runner); await gone({ organization_id: ORG });
  // A token that is refused changes nothing.
  saveRunner(f.runner);
  await assert.rejects(connect(give(newToken())));
  assert.ok(hasRunner());
  assert.equal(loadToken(), f.token);
});

seat('a running sync never sends a folder of one organization after the sign-in changed', async (f) => {
  f.start(['watch']);
  await until(() => f.syncs().length >= 1, 20000);
  assert.equal(f.syncs()[0].body.folders.length, 1);
  const n = f.syncs().length;
  // The person signs in to the other organization, and saves its runner token.
  saveConnection({ token: f.token, email: ME, machine: MACHINE, organizationId: OTHER });
  await until(() => f.syncs().length > n, 20000);
  for (const c of f.syncs().slice(n)) assert.deepEqual(c.body.folders, [], 'the folder is bound to the first organization');
  assert.notEqual(f.syncs().at(-1).body.machine, f.syncs()[0].body.machine);
});

seat('a job of one organization is not in the report of another one', async (f) => {
  const o = order();
  f.answer({ start: [o] });
  await cycle(inside(f));
  f.answer();
  await cycle(inside(f, { org: OTHER }));
  assert.deepEqual(f.syncs().at(-1).body.jobs, []);
  await cycle(inside(f));
  assert.deepEqual(f.syncs().at(-1).body.jobs, [{ start_id: o.start_id, state: 'running' }]);
  assert.equal(fs.readdirSync(journalDir()).length, 1);
});

seat('connect --runner with a dead token names its own command', async (f) => {
  await assert.rejects(connectRunner(give(newToken())), /did not accept.*foreman connect --runner$/);
  await assert.rejects(connect(give(newToken())), /did not accept.*foreman connect$/);
  assert.equal(f.jobs().length, 0);
});

seat('an old sign-in with no saved organization asks whoami one time, and the sync goes on', async (f) => {
  saveConnection({ token: f.token, email: ME, machine: MACHINE });
  const asked = () => f.calls().map((c) => c.tool).filter(Boolean);
  const n = asked().length;
  assert.equal(once(f).code, 0);
  assert.deepEqual(asked().slice(n), ['whoami']);
  assert.equal(f.syncs()[0].body.folders.length, 1);
  f.set({ who: { organization_id: 'org' } });
  assert.match(once(f).json.error, /did not say which organization/);
});


seat('a sign-in that changes after the inputs were read sends nothing and starts nothing', async (f) => {
  const { prepareSync } = await import('../src/sync.mjs');
  process.env.FOREMAN_TEST_MACHINE = f.env.FOREMAN_TEST_MACHINE;
  const o = { limit: { agent: null, folder: null }, once: true, quiet: true, save: () => {} };
  const s = await prepareSync(o);
  saveConnection({ token: f.token, email: ME, machine: MACHINE, organizationId: OTHER });
  await s.run();
  assert.match(s.error(), /sign-in of this machine changed/);
  assert.equal(f.syncs().length, 0);
  const next = await prepareSync(o);
  await next.run();
  assert.equal(next.error(), '');
  assert.deepEqual(f.syncs().map((c) => c.body.folders), [[]]);
});

seat('a runner token ends a long wait of the read', async (f) => {
  f.set({ status: 403 }); // the next look is 5 minutes away
  const w = f.start(['watch']);
  await until(() => /refused this machine/.test(w.out), 20000);
  f.set({ status: undefined });
  saveRunner(f.runner);
  await until(() => f.syncs().length >= 1, 20000);
}, { runner: false });

seat('an order never takes the session where a person works on', async (f) => {
  const { repo } = project(f);
  const o = order();
  const job = path.join(f.home, 'jobs', 'aaaaaaaa');
  const session = path.join(f.env.CLAUDE_CONFIG_DIR, 'jobs', 'bbbbbbbb');
  for (const d of [job, session]) fs.mkdirSync(d, { recursive: true });
  const at = new Date().toISOString();
  fs.writeFileSync(path.join(job, 'job.json'), JSON.stringify({ id: 'aaaaaaaa', agent: 'claude', status: 'done', turn: 1, task: o.task_id, folder: f.work, bgId: 'bbbbbbbb', startedAt: at, endedAt: at }));
  fs.writeFileSync(path.join(session, 'state.json'), JSON.stringify({ state: 'working' }));
  assert.equal(await handleStart(inside(f, { folders: [{ label: 'Work', projectId: PROJECT, path: repo }] }), o), 'held');
  assert.ok(!fs.existsSync(journalFile(o.start_id)));
  assert.equal(f.forge().length, 0);
});

seat('a refusal reaches Metorite after the instance changed, and --once says its own', async (f) => {
  const bad = order({ folder: 'Nowhere' });
  const says = (i) => f.syncs()[i].body.jobs.map((j) => [j.start_id, j.state, j.result]);
  f.answer({ start: [bad] });
  await cycle(inside(f)); // the first instance takes it and refuses it, and it ends before it says so
  // The second one says it, and Metorite does not take it. So the order comes again, and this instance took it.
  const second = inside(f);
  await cycle(second);
  await cycle(second);
  assert.deepEqual(says(2), [[bad.start_id, 'refused', 'no_folder']]);
  assert.equal(f.syncs()[2].body.instance, f.syncs()[1].body.instance);
  // --once refuses, and the same instance tells it before it ends.
  const n = f.syncs().length;
  const late = order({ folder: 'Nowhere' });
  f.answer({ start: [late] });
  assert.equal(once(f).code, 0);
  const mine = f.syncs().slice(n);
  assert.ok(mine.length >= 2 && mine.length <= 3);
  assert.equal(new Set(mine.map((c) => c.body.instance)).size, 1);
  assert.deepEqual(says(n + 1), [[late.start_id, 'refused', 'no_folder']]);
});

seat('with no sign-in, watch says only that', async (f) => {
  f.run(['disconnect']);
  const r = f.run(['watch']);
  assert.equal(r.code, 1);
  assert.deepEqual([r.out, r.err.trim()], ['', 'This machine is not connected to Metorite. Run: foreman connect']);
}, { runner: false });
