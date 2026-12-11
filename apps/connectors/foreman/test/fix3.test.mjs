import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { spawnSync } from 'node:child_process';
import { sandbox, until, alive, sleep, WIN } from './helpers.mjs';

const ENV = { FOREMAN_STALE_MS: '1500', FOREMAN_LOST_MS: '600000', FOREMAN_STOP_WAIT_MS: '1800' };
const start = (sb, job, env = ENV) => {
  const r = sb.run(['start', '--agent', 'claude', '--folder', sb.work, '--job', job, '--json'], { env });
  assert.equal(r.code, 0, r.out + r.err);
  return r.json.id;
};
const read = (sb, id, env = ENV) => sb.run(['read', id, '--json'], { env }).json;
const state = (sb, id, env = ENV) => read(sb, id, env).job.status;
const dirOf = (sb, id) => path.join(sb.home, 'jobs', id);
const log = (sb, id) => { try { return fs.readFileSync(path.join(dirOf(sb, id), 'out.log'), 'utf8'); } catch { return ''; } };
const jobFile = (sb, id) => JSON.parse(fs.readFileSync(path.join(dirOf(sb, id), 'job.json'), 'utf8'));
const pause = (sb, id, turn, ms) => fs.writeFileSync(path.join(dirOf(sb, id), `pause.${turn}`), String(ms));
const running = (sb, id, env = ENV) => until(() => state(sb, id, env) === 'running' && fs.existsSync(path.join(dirOf(sb, id), 'heartbeat.1')));
const killOwn = (j) => { // the test kills the processes that it started through a job
  if (WIN) spawnSync('taskkill', ['/PID', String(j.supervisorPid), '/T', '/F'], { windowsHide: true });
  else { try { process.kill(-j.childPid, 'SIGKILL'); } catch {} process.kill(j.supervisorPid, 'SIGKILL'); }
};

// ---- A ----
test('A: --force is refused for a job that still answers', async () => {
  const sb = sandbox();
  try {
    const id = start(sb, 'HANG a');
    await running(sb, id);
    const r = sb.run(['stop', id, '--force', '--json'], { env: ENV });
    assert.equal(r.code, 1);
    assert.match(r.json.error, /still answers.*without --force/);
    assert.equal(state(sb, id), 'running');
  } finally { sb.cleanup(); }
}, { timeout: 60000 });

test('A: --force frees the slot of a dead supervisor at once, and a plain stop names --force', async () => {
  const sb = sandbox();
  try {
    sb.run(['config', 'maxRunning', '1']);
    const id = start(sb, 'HANG b');
    await running(sb, id);
    const j = jobFile(sb, id);
    killOwn(j);
    await until(() => !alive(j.supervisorPid), 5000);
    await until(() => state(sb, id) === 'not answering', 8000, 200);
    assert.equal(sb.run(['start', '--agent', 'claude', '--folder', sb.work, '--job', 'x', '--json'], { env: ENV }).code, 1, 'it holds the slot');
    const plain = sb.run(['stop', id, '--json'], { env: ENV });
    assert.match(plain.json.note, /foreman stop .* --force/);
    const f = sb.run(['stop', id, '--force', '--json'], { env: ENV });
    assert.equal(f.code, 0, f.out + f.err);
    assert.equal(f.json.status, 'gone');
    assert.ok(fs.existsSync(path.join(dirOf(sb, id), 'gone.1')));
    const next = sb.run(['start', '--agent', 'claude', '--folder', sb.work, '--job', 'HANG y', '--json'], { env: ENV });
    assert.equal(next.code, 0, 'the slot is free');
  } finally { sb.cleanup(); }
}, { timeout: 90000 });

test('A: a supervisor that wakes after --force ends by its stop request and changes nothing of a newer turn', async () => {
  const sb = sandbox();
  try {
    const id = start(sb, 'HANG c');
    await running(sb, id);
    pause(sb, id, 1, 7000);
    await until(() => state(sb, id) === 'not answering', 8000, 200);
    const f = sb.run(['stop', id, '--force', '--json'], { env: ENV });
    assert.equal(f.json.status, 'gone');
    const child1 = jobFile(sb, id).childPid;
    await until(() => !alive(child1), 15000, 200);
    await until(() => state(sb, id) === 'stopped', 10000, 200);
    // A newer turn after a gone turn is not touched by the old supervisor.
    const t = sb.run(['tell', id, 'HANG two', '--json'], { env: ENV });
    assert.equal(t.code, 0, t.out + t.err);
    await until(() => state(sb, id) === 'running' && jobFile(sb, id).turn === 2);
  } finally { sb.cleanup(); }
}, { timeout: 90000 });

// ---- B ----
test('B: a heartbeat ahead of the clock reads as stale for a dead job, and a live beat repairs it', async () => {
  const sb = sandbox();
  try {
    const id = 'deadbeef';
    const dir = dirOf(sb, id);
    fs.mkdirSync(dir, { recursive: true });
    const now = new Date().toISOString();
    fs.writeFileSync(path.join(dir, 'job.json'), JSON.stringify({ id, agent: 'claude', folder: sb.work, status: 'running', turn: 1, startedAt: now, turnStartedAt: now }));
    const hb = path.join(dir, 'heartbeat.1');
    fs.writeFileSync(hb, '{}');
    const future = new Date(Date.now() + 3600000);
    fs.utimesSync(hb, future, future);
    assert.notEqual(state(sb, id), 'running', 'a dead job does not read as running for an hour');
    // A live supervisor repairs it with its next beat.
    const live = start(sb, 'HANG live');
    await running(sb, live);
    const h = path.join(dirOf(sb, live), 'heartbeat.1');
    fs.utimesSync(h, future, future);
    await until(() => state(sb, live) === 'running', 5000, 200);
  } finally { sb.cleanup(); }
}, { timeout: 60000 });

// ---- C ----
test('C: an unreadable job.json still holds its slot, and stop works from the folder', async () => {
  const sb = sandbox();
  try {
    sb.run(['config', 'maxRunning', '1']);
    const id = start(sb, 'HANG d');
    await running(sb, id);
    const child = jobFile(sb, id).childPid;
    fs.writeFileSync(path.join(dirOf(sb, id), 'job.json'), '{ not json');
    const r = sb.run(['start', '--agent', 'claude', '--folder', sb.work, '--job', 'x', '--json'], { env: ENV });
    assert.equal(r.code, 1, 'the slot is held');
    assert.match(r.json.error, /limit/);
    const s = sb.run(['stop', id, '--json'], { env: { ...ENV, FOREMAN_STOP_WAIT_MS: '8000' } });
    assert.equal(s.code, 0, s.out + s.err);
    assert.ok(fs.existsSync(path.join(dirOf(sb, id), 'stop.1.req')));
    await until(() => !alive(child), 10000, 200);
    assert.equal(state(sb, id), 'stopped');
  } finally { sb.cleanup(); }
}, { timeout: 90000 });

// ---- D ----
const failHook = (sb, id, name, n) => fs.writeFileSync(path.join(dirOf(sb, id), `fail.1.${name}`), String(n));

test('D: a result.json that cannot be written does not stop job.json', async () => {
  const sb = sandbox();
  try {
    const id = start(sb, 'SLEEP 2500 d1');
    await running(sb, id);
    failHook(sb, id, 'result', 1000);
    sb.run(['wait', id, '--timeout', '30'], { env: ENV });
    assert.equal(state(sb, id), 'done');
    assert.ok(!fs.existsSync(path.join(dirOf(sb, id), 'result.json')), 'the failure was injected');
  } finally { sb.cleanup(); }
}, { timeout: 60000 });

test('D: a job.json write that fails twice is retried and the final status lands', async () => {
  const sb = sandbox();
  try {
    const id = start(sb, 'SLEEP 2500 d2');
    await running(sb, id);
    failHook(sb, id, 'job', 2);
    sb.run(['wait', id, '--timeout', '30'], { env: ENV });
    assert.equal(state(sb, id), 'done');
    assert.equal(jobFile(sb, id).status, 'done');
    assert.equal(fs.readFileSync(path.join(dirOf(sb, id), 'fail.1.job'), 'utf8'), '0', 'two failures were injected and retried');
  } finally { sb.cleanup(); }
}, { timeout: 60000 });

test('D: an out.log write that always fails never crashes the supervisor', async () => {
  const sb = sandbox();
  try {
    const id = start(sb, 'SLEEP 2500 d3');
    await running(sb, id);
    failHook(sb, id, 'log', 100000);
    sb.run(['wait', id, '--timeout', '30'], { env: ENV });
    assert.equal(state(sb, id), 'done');
    assert.match(read(sb, id).result.text, /reply to/);
    assert.ok(!log(sb, id).includes('reply to'), 'the log write failed');
  } finally { sb.cleanup(); }
}, { timeout: 60000 });

// ---- E ----
test('E: output of an old turn does not land after the marker of a newer turn', async () => {
  const sb = sandbox();
  const env = { ...ENV, FOREMAN_LOST_MS: '3000' };
  try {
    const id = start(sb, 'LATE HANG one', env);
    await running(sb, id, env);
    await until(() => log(sb, id).includes('late-output'), 8000, 200);
    const child1 = jobFile(sb, id).childPid;
    pause(sb, id, 1, 8000);
    await until(() => state(sb, id, env) === 'lost', 10000, 200);
    const t = sb.run(['tell', id, 'HANG two', '--json'], { env });
    assert.equal(t.code, 0, t.out + t.err);
    await until(() => jobFile(sb, id).turn === 2 && !alive(child1), 25000, 200);
    await sleep(1000);
    const all = log(sb, id);
    const after = all.slice(all.indexOf('--- turn 2 ---'));
    assert.ok(all.includes('--- turn 2 ---'));
    assert.ok(!after.includes('late-output'), after.slice(0, 300));
  } finally { sb.cleanup(); }
}, { timeout: 90000 });
