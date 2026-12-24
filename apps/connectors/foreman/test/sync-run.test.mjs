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
import { AGENTS_EVERY_MS, agentRows, checkStart, cycle, handleStart, journalDir, journalFile, mcpFirst, newForeman } from '../src/forge.mjs';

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
  Object.assign(process.env, { PATH: f.env.PATH, ...(WIN ? { Path: f.env.PATH } : {}), FAKE_RECORD: f.env.FAKE_RECORD, FAKE_PIDS: pids, FOREMAN_TEST_FREE_MB: '999999', FOREMAN_STALE_MS: '4000', FOREMAN_POLITE_MS: '1500', CLAUDE_CONFIG_DIR: f.env.CLAUDE_CONFIG_DIR });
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
  forgetRunner();
  assert.doesNotMatch(f.run(['watch', '--status']).out, /A runner token is saved/);
}, { folder: false });

// ---- 7. What the sync keeps, and what it does not do ----

seat('the sync closes an old session, starts none with Remote Control, says so, and reports no reach', async (f) => {
  installFake(f.bin, 'claude', 'fake-claude-mcp.cjs');
  f.run(['config', 'remoteControl', 'on']);
  const dir = path.join(f.home, 'jobs', 'aaaaaaaa');
  fs.mkdirSync(dir, { recursive: true });
  const old = new Date(Date.now() - 20 * 3600000).toISOString();
  fs.writeFileSync(path.join(dir, 'job.json'), JSON.stringify({ id: 'aaaaaaaa', agent: 'claude', status: 'done', turn: 1, folder: f.work, bgId: 'bbbbbbbb', startedAt: old, endedAt: old, link: 'https://claude.ai/code/session_x' }));
  const o = order();
  f.answer({ start: [o] });
  const w = f.start(['watch']);
  await until(() => f.records().some((r) => r.stop === 'bbbbbbbb'), 20000);
  await until(() => f.records().some((r) => r.prompt), 20000);
  const job = f.records().find((r) => r.prompt);
  assert.ok(job.argv.includes('-p') && !job.argv.includes('--bg') && !job.argv.some((x) => x.startsWith('--remote-control')));
  assert.match(w.out, /remoteControl is on, but a job of the sync starts with no session/);
  assert.match(f.run(['watch', '--status']).out, /remoteControl is on, but/);
  assert.ok(!f.calls().some((c) => c.tool === 'report_session_reach' || c.tool === 'list_agent_runs'));
});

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
