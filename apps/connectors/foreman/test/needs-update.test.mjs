// CLI-4b (task 6655, metorite_forge.md §20.8, checks N7 to N12): a job fails because
// Claude Code is too old, and the next report says "needs an update". Fake programs and a
// fake Metorite. No live call. N13, the pattern of both sides, is in tests/unit/test_foreman_wire.py.
import test from 'node:test';
import assert from 'node:assert/strict';
import crypto from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import { ADAPTERS } from '../src/adapters.mjs';
import { MetoriteError } from '../src/metorite.mjs';
import { needsUpdate, readTooOld } from '../src/needsupdate.mjs';
import { PERSON, asks, filesWith, forge, once, run, world as watchWorld } from './forge-helpers.mjs';
import { WIN, installFake, until } from './helpers.mjs';

const ONE = 'Claude Code 2.1.300 does not support this model; version 2.1.326 or newer is required';
const TWO = "Claude Code 2.1.300 is older than the minimum version required by your organization's policy";
const THREE = 'Claude Code 2.1.326 or later is required for your organization';
const FOUR = 'It looks like your version of Claude Code (2.1.300) needs an update.\nA newer version (2.1.326 or higher) is required to continue.\n\nTo update, please run:\n    claude update\n';
const KNOWN = { needs: '2.1.326', from: '2.1.300' };
const NOT_KNOWN = { needs: 'unknown', from: '2.1.300' };
/** Each text, its mark, and what the report says with 2.1.300 installed. @type {[string,any,string][]} */
const TEXTS = [[ONE, KNOWN, '2.1.326'], [TWO, NOT_KNOWN, 'unknown'], [THREE, { ...KNOWN, from: null }, '2.1.326'], [FOUR, KNOWN, '2.1.326']];

const claude = /** @type {any} */ (ADAPTERS.find((a) => a.id === 'claude'));
const line = (result) => claude.parse(JSON.stringify({ type: 'result', is_error: true, result, session_id: 's' }));

// ---- The texts (N7, N8, N9) ----

test('each of the four texts gives its value, from the result line and from stderr', () => {
  for (const [text, mark] of TEXTS) {
    const ev = line(`API Error: 400 ${text}`);
    assert.deepEqual(ev.tooOld, mark, text);
    assert.equal(ev.error, `API Error: 400 ${text}`, 'the error stays as it was');
    assert.equal(ev.limit, undefined);
    assert.deepEqual(claude.tooOld(`warning: one\n${text}\nat line 7\nbye\n`), mark, text);
  }
  assert.deepEqual(claude.tooOld('your version of Claude Code (2.1.300) needs an update.'), NOT_KNOWN);
  assert.deepEqual(claude.tooOld(`${TWO}\n${ONE}`), KNOWN, 'a text with a version says more');
});

test('a value that Foreman cannot use gives no mark', () => {
  for (const needs of ['2.1', 'v2.1.326', '2.1.326.4', '2.1.1234567', '2.1.326-beta', 'latest', '2.1.300', '2.1.299', '1.9.999']) {
    assert.equal(claude.tooOld(ONE.replace('2.1.326', needs)), null, needs);
    assert.equal(line(ONE.replace('2.1.326', needs)).tooOld, undefined, needs);
  }
  assert.equal(claude.tooOld(TWO.replace('2.1.300', 'x')), null, 'no one could say when this mark goes');
  for (const other of ['', 'The agent failed.', 'Claude Code is required', 'needs an update']) assert.equal(claude.tooOld(other), null, other);
});

test('the text of the agent gives no mark', () => {
  for (const [text] of TEXTS) {
    const said = claude.parse(JSON.stringify({ type: 'assistant', message: { content: [{ type: 'text', text }] } }));
    assert.equal(said.tooOld, undefined);
    assert.equal(claude.parse(JSON.stringify({ type: 'result', is_error: false, result: text })).tooOld, undefined);
  }
});

test('a usage limit wins, and a version with 429 is no limit', () => {
  for (const text of [`${ONE}. Usage limit reached`, `429 ${TWO}`]) {
    assert.equal(line(text).tooOld, undefined);
    assert.equal(line(text).limit, text);
    assert.equal(claude.tooOld(text), null);
  }
  const between = FOUR.replace('needs an update.', 'needs an update. Usage limit reached.');
  assert.deepEqual([line(between).limit, line(between).tooOld], [between, undefined], 'a limit between the two parts of a text');
  const twice = `${ONE}. ${ONE}`.replaceAll('2.1.326', '2.1.429');
  assert.deepEqual([line(twice).limit, line(twice).tooOld.needs], [undefined, '2.1.429']);
  const ev = line(ONE.replace('2.1.326', '2.1.429'));
  assert.deepEqual([ev.limit, ev.tooOld.needs], [undefined, '2.1.429']);
  assert.equal(line(ONE.replace('2.1.300', '2.1.429')).limit, undefined, 'also with no mark');
});

test('a long text takes no long time', () => {
  const t0 = performance.now();
  readTooOld('your version of Claude Code (2.1.300) needs an update '.repeat(1300));
  readTooOld('Claude Code '.repeat(6000));
  assert.ok(performance.now() - t0 < 5000);
});

// ---- When the mark goes (N11) ----

const NOW = Date.UTC(2026, 11, 30, 12);
const iso = (min) => new Date(NOW + min * 60000).toISOString();
const failed = (min, tooOld = KNOWN, over = {}) => ({ agent: 'claude', status: 'failed', startedAt: iso(min - 5), turnStartedAt: iso(min - 5), endedAt: iso(min), tooOld: { ...tooOld, at: iso(min) }, ...over });
const good = (min, over = {}) => ({ agent: 'claude', status: 'done', startedAt: iso(min), turnStartedAt: iso(min), ...over });
const says = (jobs, version = /** @type {string|null} */ ('2.1.300')) => needsUpdate('claude', version, jobs, NOW);

test('the mark goes at the version that the CLI needs, or higher, and not before', () => {
  const jobs = [failed(-60)];
  for (const v of ['2.1.300', '2.1.299', '2.1.325', '1.9.999', null, 'no number']) assert.equal(says(jobs, v), '2.1.326', String(v));
  for (const v of ['2.1.326', '2.1.400', '2.2.0', '3.0.0']) assert.equal(says(jobs, v), null, v);
});

test('a mark with no version goes at any other version, and not when the version does not read', () => {
  const jobs = [failed(-60, NOT_KNOWN)];
  assert.deepEqual(['2.1.300', null, 'Update available', '2.1.301', '2.1.299'].map((v) => says(jobs, v)), ['unknown', 'unknown', 'unknown', null, null]);
});

test('a later good job of that CLI ends the mark, and no other job does', () => {
  assert.equal(says([failed(-60), good(-30)]), null);
  for (const j of [good(-61), good(-30, { agent: 'codex' }), good(-30, { status: 'failed' }), good(-30, { status: 'stopped' }), good(-30, { status: 'running' })]) {
    assert.equal(says([failed(-60), j]), '2.1.326', JSON.stringify(j));
  }
  assert.equal(says([failed(-60), good(-30), failed(-10, { needs: '2.1.330', from: '2.1.300' })]), '2.1.330', 'the newest failure decides');
  assert.equal(says([failed(-60, KNOWN, { status: 'done', turnStartedAt: iso(-20) })]), null, 'a good next turn of the same job');
  assert.equal(says([failed(-60, KNOWN, { status: 'running', turnStartedAt: iso(-20) })]), '2.1.326', 'a next turn that still runs');
  // A good turn counts also when a later turn of its job runs, fails or stops.
  for (const status of ['starting', 'running', 'failed', 'stopped']) {
    assert.equal(says([failed(-60), good(-10, { status, goodAt: iso(-30) })]), null, status);
    assert.equal(says([failed(-60, KNOWN, { status, turnStartedAt: iso(-10), goodAt: iso(-30) })]), null, `the same job, ${status}`);
    assert.equal(says([failed(-20), good(-10, { status, goodAt: iso(-30) })]), '2.1.326', `a good turn before the failure, ${status}`);
  }
});

test('a record that a person changed gives no bad value', () => {
  for (const t of [{ needs: 'x' }, { needs: '2.1.326\n' }, { needs: 7 }, { needs: null }, {}, 'text']) assert.equal(says([failed(-60, /** @type {any} */ (t))]), null, JSON.stringify(t));
  assert.equal(says([{ ...failed(-60), tooOld: { ...KNOWN, at: 'x' } }]), null);
  assert.equal(says([failed(60)]), null, 'a clock that went back');
  assert.equal(says([]), null);
});

// ---- From the job to the report (N7, N8, N10, N11, N12) ----

const PROJECT = crypto.randomUUID();
const cli = (version = '2.1.300') => [{ agent: 'claude', version, signed_in: 'yes', proof: 'live' }];
const world = (name, body) => test(name, { timeout: 120000 }, async () => {
  const f = await forge();
  installFake(f.bin, 'claude', 'fake-claude-forge.cjs');
  const saved = { ...process.env };
  Object.assign(process.env, { PATH: f.env.PATH, ...(WIN ? { Path: f.env.PATH } : {}), FAKE_RECORD: f.env.FAKE_RECORD, FAKE_FORGE_MODE: 'old', FOREMAN_TEST_FREE_MB: '999999', FOREMAN_STALE_MS: '4000' });
  const m = await import('../src/forge.mjs');
  const jobs = await import('../src/jobs.mjs');
  const w = {
    f, m, jobs,
    make: (o = {}) => m.newForeman({ machine: 'a'.repeat(32), folders: [{ label: 'work', projectId: PROJECT, path: f.work }], agents: cli(), accounts: null, ...o }),
    /** One order, and the wait for the end of its job. */
    async job(said, a = w.make()) {
      process.env.FAKE_OLD = JSON.stringify(said);
      const before = jobs.listJobs({ all: true }).length;
      f.set({ sync: { answer: { start: [{ start_id: crypto.randomUUID(), run_id: crypto.randomUUID(), task_id: crypto.randomUUID(), project_id: PROJECT, agent: 'claude', folder: 'work', kind: 'work' }], stop: [], wait_s: 60 } } });
      await m.cycle(a);
      await until(() => { const l = jobs.listJobs({ all: true }); return l.length > before && l.every((j) => ['done', 'failed'].includes(j.status)); }, 30000);
      f.set({ sync: { answer: { start: [], stop: [], wait_s: 60 } } });
      return a;
    },
    report: async (a = w.make()) => { await m.cycle(a); return f.calls().filter((c) => c.path === '/foreman/sync').at(-1).body; },
  };
  try { await body(w); } finally {
    await f.cleanup();
    for (const k of Object.keys(process.env)) if (!(k in saved)) delete process.env[k];
    Object.assign(process.env, saved);
  }
});

world('the next report holds the value, the result stays failed, and a later good job ends the mark', async (w) => {
  const a = await w.job({ result: `API Error: 400 ${ONE}` });
  const body = await w.report(a); // the same Foreman: its list of CLIs is not read again
  assert.equal(body.agents[0].needs_update, '2.1.326');
  assert.equal(body.agents[0].version, '2.1.300');
  assert.equal(body.jobs[0].result, 'failed');
  assert.ok(!JSON.stringify(body).includes('does not support'), 'no text of the error');
  assert.ok(!fs.readFileSync(path.join(w.f.home, 'forge', 'forge.log'), 'utf8').includes('does not support'));
  // A Foreman that restarted reads the same, and an update ends the mark.
  assert.equal((await w.report()).agents[0].needs_update, '2.1.326');
  assert.ok(!('needs_update' in (await w.report(w.make({ agents: cli('2.1.326') }))).agents[0]));
  process.env.FAKE_FORGE_MODE = 'quick';
  await w.job({});
  assert.deepEqual((await w.report()).agents, [{ ...cli()[0], takes_tasks: true }], 'no key at all');
});

world('a mark that went does not come back when the good job gets one more turn', async (w) => {
  await w.job({ result: ONE });
  process.env.FAKE_FORGE_MODE = 'quick';
  await w.job({});
  assert.ok(!('needs_update' in (await w.report()).agents[0]));
  process.env.FAKE_FORGE_MODE = 'old';
  process.env.FAKE_OLD = JSON.stringify({ stderr: 'it broke' });
  const job = w.jobs.listJobs({ all: true }).find((j) => j.status === 'done');
  w.jobs.tellJob(job.id, 'go on');
  await until(() => w.jobs.loadJob(job.id).status === 'failed', 30000);
  assert.ok(!('needs_update' in (await w.report()).agents[0]));
});

world('each text on stderr counts, also with many later lines, and the words of the agent do not', async (w) => {
  for (const [text, , value] of TEXTS) {
    await w.job({ stderr: `start\n${text}\n${'a later line\n'.repeat(400)}` });
    assert.equal((await w.report()).agents[0].needs_update, value, text);
    fs.rmSync(path.join(w.f.home, 'jobs'), { recursive: true });
  }
  await w.job({ agent: ONE, stderr: 'it broke\n' });
  assert.ok(!('needs_update' in (await w.report()).agents[0]));
  await w.job({ stderr: `HTTP 429 Too Many Requests\n${'a later line\n'.repeat(400)}${ONE}\n` });
  assert.ok(!('needs_update' in (await w.report()).agents[0]), 'also a limit that stands far before the text');
  await w.job({ stderr: `${'a long line of no use\n'.repeat(4000)}${ONE}\n` });
  assert.equal((await w.report()).agents[0].needs_update, '2.1.326', 'the end of a stderr over 64 KB');
  fs.rmSync(path.join(w.f.home, 'jobs'), { recursive: true });
  await w.job({ limit: true, stderr: ONE });
  const body = await w.report();
  assert.ok(!('needs_update' in body.agents[0]), 'a usage limit wins');
  assert.equal(body.agents[0].blocked, 'account');
});

world('a server that refuses the key gets the same report with no key, so a stop still arrives', async (w) => {
  await w.job({ result: ONE });
  /** @type {any[]} */
  const sent = [];
  let now = Date.now();
  let old = true;
  const again = w.make({ now: () => now, syncer: () => ({ sync: async (b) => {
    sent.push(structuredClone(b));
    if (old && 'needs_update' in b.agents[0]) throw new MetoriteError('bad_body', 900);
    return { start: [], stop: [], wait_s: 60 };
  } }) });
  const r = await w.m.cycle(again);
  assert.equal(r.error, undefined);
  const { needs_update, ...plain } = sent[0].agents[0];
  assert.equal(needs_update, '2.1.326');
  assert.deepEqual(sent[1], { ...sent[0], agents: [plain] });
  await w.m.cycle(again);
  assert.equal(sent.length, 3, 'the next report has one call');
  old = false;
  now += w.m.NO_MARK_MS;
  await w.m.cycle(again);
  assert.equal(sent.at(-1).agents[0].needs_update, '2.1.326', 'the server can take it later');
  // A report that is bad for another cause keeps its long wait, and a report with no mark goes one time.
  let calls = 0;
  const bad = (agents) => w.make({ agents, syncer: () => ({ sync: async () => { calls += 1; throw new MetoriteError('bad_body', 900); } }) });
  const b = bad(cli());
  assert.equal((await w.m.cycle(b)).error, 'bad_body');
  assert.equal(calls, 2);
  assert.equal(b.noMarkAt, null);
  assert.equal((await w.m.cycle(bad(cli('2.1.326')))).error, 'bad_body');
  assert.equal(calls, 3);
});

const BG = { extraEnv: { FOREMAN_BG_POLL_MS: '100', FOREMAN_BG_SILENT_MS: '8000' } };
for (const [how, set] of Object.entries({ 'session that failed': { state: 'failed', result: ONE }, 'start that failed': { startError: `${ONE}\nbye` } })) {
  watchWorld(`a background ${how} for this cause gives the mark`, BG, async (f) => {
    assert.equal(f.run(['config', 'remoteControl', 'on'], { env: PERSON }).code, 0);
    fs.writeFileSync(path.join(f.root, 'bg.json'), JSON.stringify(set));
    f.add(run());
    once(f);
    await until(() => asks(f).some((j) => j.status === 'failed'), 60000);
    const record = JSON.parse(fs.readFileSync(path.join(f.home, 'jobs', asks(f)[0].id, 'job.json'), 'utf8'));
    assert.deepEqual({ ...record.tooOld, at: undefined }, { ...KNOWN, at: undefined });
    assert.ok(!filesWith(path.join(f.home, 'watch'), 'does not support').length);
  });
}
