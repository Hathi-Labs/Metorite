import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { spawn } from 'node:child_process';
import { sandbox, until, alive, FOREMAN } from './helpers.mjs';
import { ADAPTERS, expand } from '../src/adapters.mjs';
import { findUnsafeArg } from '../src/safety.mjs';

const start = (sb, agent, job) => {
  const r = sb.run(['start', '--agent', agent, '--folder', sb.work, '--job', job, '--json']);
  assert.equal(r.code, 0, r.out + r.err);
  return r.json.id;
};
const status = (sb, id) => sb.run(['read', id, '--json']).json;

/** A job record by hand: it names the pid of a process that is not the job's. */
function fakeRecord(sb, pid, { heartbeat }) {
  const id = 'deadbeef';
  const dir = path.join(sb.home, 'jobs', id);
  fs.mkdirSync(dir, { recursive: true });
  const old = new Date(Date.now() - 3600000).toISOString();
  fs.writeFileSync(path.join(dir, 'job.json'), JSON.stringify({ id, agent: 'claude', folder: sb.work, status: 'running', turn: 1, supervisorPid: pid, childPid: pid, startedAt: old, turnStartedAt: old }));
  if (heartbeat) fs.writeFileSync(path.join(dir, 'heartbeat.1'), String(Date.now()));
  return id;
}

// ---- D2 ----

test('D2: a job record that names an unrelated live pid is never touched, and reads as lost', async () => {
  const sb = sandbox();
  const stranger = spawn(process.execPath, ['-e', 'setInterval(()=>{},1000)'], { stdio: 'ignore', windowsHide: true });
  try {
    const id = fakeRecord(sb, stranger.pid, { heartbeat: false });
    assert.equal(sb.run(['jobs', '--json']).json.jobs.length, 0, 'a reused pid does not keep a job running');
    assert.equal(status(sb, id).job.status, 'lost');
    const s = sb.run(['stop', id, '--json'], { env: { FOREMAN_STOP_WAIT_MS: '500' } });
    assert.equal(s.code, 0, s.out + s.err);
    assert.match(s.json.note, /request .*saved/i);
    assert.ok(fs.existsSync(path.join(sb.home, 'jobs', id, 'stop.1.req')));
    assert.ok(!s.json.note.includes('\n'));
    assert.ok(alive(stranger.pid), 'the stranger lives');
  } finally { stranger.kill(); sb.cleanup(); }
});

test('D2: with a fresh heartbeat but no supervisor answer, stop still kills nothing by pid', async () => {
  const sb = sandbox();
  const stranger = spawn(process.execPath, ['-e', 'setInterval(()=>{},1000)'], { stdio: 'ignore', windowsHide: true });
  try {
    const id = fakeRecord(sb, stranger.pid, { heartbeat: true });
    const s = sb.run(['stop', id, '--json'], { env: { FOREMAN_STOP_WAIT_MS: '1500' } });
    assert.equal(s.code, 0, s.out + s.err);
    assert.ok(fs.existsSync(path.join(sb.home, 'jobs', id, 'stop.1.req')), 'the request is a file');
    assert.ok(alive(stranger.pid), 'the stranger lives');
    assert.match(s.json.note, /saved/);
  } finally { stranger.kill(); sb.cleanup(); }
});

test('D2: stop asks the supervisor by file and the supervisor ends its own tree', async () => {
  const sb = sandbox();
  try {
    const pidFile = path.join(sb.root, 'pids.json');
    const id = start(sb, 'claude', `GRANDCHILD ${pidFile}`);
    const pids = await until(() => { try { return JSON.parse(fs.readFileSync(pidFile, 'utf8')); } catch { return null; } });
    assert.ok(fs.existsSync(path.join(sb.home, 'jobs', id, 'heartbeat.1')), 'the supervisor keeps a heartbeat');
    const s = sb.run(['stop', id, '--json']);
    assert.equal(s.json.status, 'stopped');
    await until(() => !alive(pids.child) && !alive(pids.grandchild), 8000);
  } finally { sb.cleanup(); }
});

test('D2: a dead supervisor with a stale heartbeat reads as lost and holds no slot', async () => {
  const sb = sandbox({ extraEnv: { FOREMAN_LOST_MS: '3000' } });
  try {
    const id = start(sb, 'claude', 'HANG x');
    const j = await until(() => { const s = status(sb, id).job; return s.supervisorPid ? s : null; });
    process.kill(j.supervisorPid, 'SIGKILL');
    const kids = await import('node:child_process');
    if (process.platform === 'win32') kids.spawnSync('taskkill', ['/PID', String(j.childPid), '/T', '/F'], { windowsHide: true });
    else { try { process.kill(-j.childPid, 'SIGKILL'); } catch {} }
    await until(() => !alive(j.supervisorPid), 5000);
    await until(() => status(sb, id).job.status === 'lost', 15000, 300);
    assert.equal(sb.run(['jobs', '--json']).json.jobs.length, 0);
    assert.equal(JSON.parse(fs.readFileSync(path.join(sb.home, 'jobs', id, 'job.json'), 'utf8')).status, 'running', 'a reader never writes lost');
  } finally { sb.cleanup(); }
}, { timeout: 60000 });

// ---- D1 ----

test('D1: no adapter passes job text that can read as an option', () => {
  for (const a of ADAPTERS) {
    for (const launch of [a.start, a.resume].filter(Boolean)) {
      const argv = expand(launch.args, { job: '--some-flag', folder: '/f', model: 'm', session: 'abc-123' });
      for (const arg of argv) {
        if (arg.includes('some-flag')) assert.ok(arg.startsWith('Task:'), `${a.id}: ${JSON.stringify(arg)}`);
      }
      assert.ok(!argv.includes('--some-flag'), a.id);
    }
  }
});

test('D1: a session id that can read as an option is not accepted', async () => {
  const sb = sandbox();
  try {
    const id = start(sb, 'codex', 'BADSESSION now');
    sb.run(['wait', id, '--timeout', '30']);
    assert.equal(status(sb, id).job.sessionId, null);
    const t = sb.run(['tell', id, 'more', '--json']);
    assert.equal(t.code, 1);
    assert.match(t.json.error, /no session id/);
    // A claude job keeps its own id when the CLI reports a bad one.
    const c = start(sb, 'claude', 'BADSESSION now');
    sb.run(['wait', c, '--timeout', '30']);
    assert.match(status(sb, c).job.sessionId, /^[0-9a-f-]{36}$/);
  } finally { sb.cleanup(); }
});

test('D1: tell refuses a stored session id that is bad', async () => {
  const sb = sandbox();
  try {
    const id = start(sb, 'claude', 'first');
    sb.run(['wait', id, '--timeout', '30']);
    const f = path.join(sb.home, 'jobs', id, 'job.json');
    const j = JSON.parse(fs.readFileSync(f, 'utf8'));
    fs.writeFileSync(f, JSON.stringify({ ...j, sessionId: '--evil' }));
    const t = sb.run(['tell', id, 'more', '--json']);
    assert.equal(t.code, 1);
    assert.match(t.json.error, /not a valid session id/);
  } finally { sb.cleanup(); }
});

// ---- D3 ----

test('D3: the scanner flags approval never, allow-list star, no-confirm, force and allow-all', () => {
  const bad = [
    ['--ask-for-approval', 'never'], ['-a', 'never'], ['--approval-policy=never'], ['--allowedTools', '*'], ['--allow-tool=*'], ['--allow-tool', '*'],
    ['--no-confirm'], ['--no-confirmation'], ['--force'], ['--allow-all'], ['allow-all'], ['--permissions', 'allow-all'], ['--trust-all-tools'],
  ];
  for (const t of bad) assert.ok(findUnsafeArg(t), JSON.stringify(t));
  for (const t of [['--allow-tool', 'write'], ['--ask-for-approval', 'on-request'], ['--name', 'never-ending'], ['{job}']]) assert.equal(findUnsafeArg(t), null, JSON.stringify(t));
});

// ---- D4 ----

test('D4: two starts at the same moment with a maximum of 1 give one job and one refusal', async () => {
  for (let round = 0; round < 2; round++) {
    const sb = sandbox();
    try {
      sb.run(['config', 'maxRunning', '1']);
      assert.ok(true);
      const go = () => new Promise((resolve) => {
        const c = spawn(process.execPath, [FOREMAN, 'start', '--agent', 'claude', '--folder', sb.work, '--job', 'HANG race', '--json'], { env: { ...sb.env, FOREMAN_TEST_PAUSE_MS: '700' }, windowsHide: true });
        let out = '';
        c.stdout.on('data', (d) => { out += d; });
        c.on('close', (code) => resolve({ code, out }));
      });
      const rs = await Promise.all([go(), go()]);
      assert.deepEqual(rs.map((r) => r.code).sort(), [0, 1], JSON.stringify(rs));
      assert.equal(sb.run(['jobs', '--all', '--json']).json.jobs.length, 1);
    } finally { sb.cleanup(); }
  }
}, { timeout: 120000 });

// ---- D5 ----

test('D5: sources are honest', () => {
  const g = ADAPTERS.find((a) => a.id === 'gemini');
  assert.match(g.source.url, /cli-reference/);
  const c = ADAPTERS.find((a) => a.id === 'claude');
  assert.match(c.notes, /--session-id.*claude --help.*not on the cited page/);
});

// ---- D6 ----

test('D6: FOREMAN_HOME that is a file gives one Foreman sentence', () => {
  const sb = sandbox();
  try {
    const f = path.join(sb.root, 'afile');
    fs.writeFileSync(f, 'x');
    const r = sb.run(['jobs', '--json'], { env: { FOREMAN_HOME: f } });
    assert.equal(r.code, 1);
    assert.match(r.json.error, /FOREMAN_HOME/);
    assert.ok(!/EEXIST|ENOTDIR|EPERM/.test(r.json.error));
    assert.ok(!r.json.error.includes('\n'));
  } finally { sb.cleanup(); }
});
