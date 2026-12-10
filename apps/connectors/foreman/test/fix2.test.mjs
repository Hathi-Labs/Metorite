import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { sandbox, until, alive, sleep } from './helpers.mjs';

const ENV = { FOREMAN_STALE_MS: '1500', FOREMAN_LOST_MS: '600000', FOREMAN_STOP_WAIT_MS: '500' };
const start = (sb, job, env = ENV) => {
  const r = sb.run(['start', '--agent', 'claude', '--folder', sb.work, '--job', job, '--json'], { env });
  assert.equal(r.code, 0, r.out + r.err);
  return r.json.id;
};
const read = (sb, id, env = ENV) => sb.run(['read', id, '--json'], { env }).json;
const state = (sb, id, env = ENV) => read(sb, id, env).job.status;
const pause = (sb, id, turn, ms) => fs.writeFileSync(path.join(sb.home, 'jobs', id, `pause.${turn}`), String(ms));
const jobFile = (sb, id) => JSON.parse(fs.readFileSync(path.join(sb.home, 'jobs', id, 'job.json'), 'utf8'));

test('N1: a paused supervisor goes running, not answering, running, and no final status is written for it', async () => {
  const sb = sandbox();
  try {
    const id = start(sb, 'HANG a');
    await until(() => state(sb, id) === 'running' && fs.existsSync(path.join(sb.home, 'jobs', id, 'heartbeat.1')));
    pause(sb, id, 1, 4500);
    await until(() => state(sb, id) === 'not answering', 8000, 200);
    assert.equal(jobFile(sb, id).status, 'running', 'a reader never writes a state');
    await until(() => state(sb, id) === 'running', 12000, 200);
    assert.ok(alive(jobFile(sb, id).childPid));
  } finally { sb.cleanup(); }
}, { timeout: 60000 });

test('N1: a stop written during the pause ends the job when it wakes, and the maximum holds meanwhile', async () => {
  const sb = sandbox();
  try {
    sb.run(['config', 'maxRunning', '1']);
    const id = start(sb, 'HANG b');
    await until(() => state(sb, id) === 'running' && fs.existsSync(path.join(sb.home, 'jobs', id, 'heartbeat.1')));
    pause(sb, id, 1, 7000);
    await until(() => state(sb, id) === 'not answering', 8000, 200);
    const r = sb.run(['start', '--agent', 'claude', '--folder', sb.work, '--job', 'second', '--json'], { env: ENV });
    assert.equal(r.code, 1);
    assert.match(r.json.error, /limit/);
    const s = sb.run(['stop', id, '--json'], { env: ENV });
    assert.equal(s.code, 0, s.out + s.err);
    assert.match(s.json.note, /saved.*stops when it wakes/);
    assert.equal(s.json.status, 'not answering');
    await until(() => state(sb, id) === 'stopped', 15000, 200);
  } finally { sb.cleanup(); }
}, { timeout: 60000 });

test('N1: an old turn that wakes after a new turn began ends, and the new turn lives', async () => {
  const sb = sandbox();
  const env = { ...ENV, FOREMAN_LOST_MS: '3000' };
  try {
    const id = start(sb, 'HANG one', env);
    await until(() => state(sb, id, env) === 'running' && fs.existsSync(path.join(sb.home, 'jobs', id, 'heartbeat.1')));
    const child1 = jobFile(sb, id).childPid;
    pause(sb, id, 1, 9000);
    await until(() => state(sb, id, env) === 'lost', 8000, 200);
    assert.equal(sb.run(['jobs', '--json'], { env }).json.jobs.length, 0, 'lost holds no slot');
    const t = sb.run(['tell', id, 'HANG two', '--json'], { env });
    assert.equal(t.code, 0, t.out + t.err);
    assert.equal(t.json.turn, 2);
    assert.ok(fs.existsSync(path.join(sb.home, 'jobs', id, 'stop.1.req')), 'the old turn gets its own stop');
    assert.ok(!fs.existsSync(path.join(sb.home, 'jobs', id, 'stop.2.req')));
    await until(() => state(sb, id, env) === 'running' && jobFile(sb, id).turn === 2 && jobFile(sb, id).childPid && jobFile(sb, id).childPid !== child1);
    const child2 = jobFile(sb, id).childPid;
    await until(() => !alive(child1), 20000, 200);
    await sleep(1500);
    assert.ok(alive(child2), 'the new turn lives');
    const j = jobFile(sb, id);
    assert.equal(j.turn, 2);
    assert.equal(j.status, 'running', 'the old supervisor wrote no final status');
    const s = sb.run(['stop', id, '--json'], { env: { ...env, FOREMAN_STOP_WAIT_MS: '8000' } });
    assert.equal(s.json.status, 'stopped');
  } finally { sb.cleanup(); }
}, { timeout: 90000 });

test('N1: tell is refused while the job is running or not answering', async () => {
  const sb = sandbox();
  try {
    const id = start(sb, 'HANG c');
    await until(() => state(sb, id) === 'running' && fs.existsSync(path.join(sb.home, 'jobs', id, 'heartbeat.1')));
    pause(sb, id, 1, 5000);
    await until(() => state(sb, id) === 'not answering', 8000, 200);
    const t = sb.run(['tell', id, 'more', '--json'], { env: ENV });
    assert.equal(t.code, 1);
    assert.match(t.json.error, /running or not answering/);
  } finally { sb.cleanup(); }
}, { timeout: 60000 });

test('N3: the test variables do nothing without FOREMAN_TEST=1, and the stale limit has a floor and a ceiling', async () => {
  const { staleMs } = await import('../src/store.mjs');
  const keep = { ...process.env };
  try {
    delete process.env.FOREMAN_TEST;
    process.env.FOREMAN_STALE_MS = '1';
    assert.equal(staleMs(), 10000);
    process.env.FOREMAN_TEST = '1';
    process.env.FOREMAN_STALE_MS = '1';
    assert.equal(staleMs(), 1000);
    process.env.FOREMAN_STALE_MS = '99999999';
    assert.equal(staleMs(), 600000);
  } finally { for (const k of ['FOREMAN_TEST', 'FOREMAN_STALE_MS']) { if (k in keep) process.env[k] = keep[k]; else delete process.env[k]; } }
  // A real run ignores the pause hook: the file stays and the job keeps its heartbeat.
  const sb = sandbox({ extraEnv: { FOREMAN_TEST: '' } });
  try {
    const id = start(sb, 'HANG d', {});
    await until(() => fs.existsSync(path.join(sb.home, 'jobs', id, 'heartbeat.1')));
    pause(sb, id, 1, 5000);
    await sleep(1500);
    assert.ok(fs.existsSync(path.join(sb.home, 'jobs', id, 'pause.1')), 'the hook file is not read');
  } finally { sb.cleanup(); }
}, { timeout: 60000 });

test('N4: a slow holder does not remove the lock of the process that took over', async () => {
  const { acquireLock, releaseLock, homeDir } = await import('../src/store.mjs');
  const sb = sandbox();
  const keep = { ...process.env };
  try {
    Object.assign(process.env, { FOREMAN_HOME: sb.home, FOREMAN_TEST: '1', FOREMAN_LOCK_STALE_MS: '300' });
    const a = acquireLock();
    await sleep(500);
    const b = acquireLock(); // takes the stale lock over
    assert.notEqual(a, b);
    releaseLock(a);
    assert.ok(fs.existsSync(path.join(homeDir(), 'lock')), 'the lock of B is still there');
    assert.equal(fs.readFileSync(path.join(homeDir(), 'lock', 'owner'), 'utf8'), b);
    releaseLock(b);
    assert.ok(!fs.existsSync(path.join(homeDir(), 'lock')));
  } finally { for (const k of ['FOREMAN_HOME', 'FOREMAN_TEST', 'FOREMAN_LOCK_STALE_MS']) { if (k in keep) process.env[k] = keep[k]; else delete process.env[k]; } sb.cleanup(); }
});

test('D6 rest: a file error at the top level is one Foreman sentence that names the file', () => {
  const sb = sandbox();
  try {
    fs.writeFileSync(path.join(sb.home, 'jobs'), 'x'); // jobs is a file, not a folder
    const r = sb.run(['jobs', '--json']);
    assert.equal(r.code, 1);
    assert.ok(r.json.error.includes('jobs'), r.json.error);
    assert.ok(!/EEXIST|EPERM|ENOTDIR|mkdir|errno/i.test(r.json.error), r.json.error);
    assert.ok(!r.json.error.includes('\n'));
  } finally { sb.cleanup(); }
});
