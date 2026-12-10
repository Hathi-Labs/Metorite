import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { spawn, spawnSync } from 'node:child_process';
import { sandbox, until, alive, WIN, sleep } from './helpers.mjs';

const start = (sb, agent, job, extra = []) => {
  const r = sb.run(['start', '--agent', agent, '--folder', sb.work, '--job', job, '--json', ...extra]);
  assert.equal(r.code, 0, r.out + r.err);
  return r.json.id;
};
const status = (sb, id) => sb.run(['read', id, '--json']).json;

test('start returns at once, wait ends, read shows the text and the result', async () => {
  const sb = sandbox();
  try {
    const t0 = Date.now();
    const id = start(sb, 'claude', 'say hello', ['--name', 'greeter', '--task', '42']);
    assert.ok(Date.now() - t0 < 10000);
    assert.match(id, /^[0-9a-f]{8}$/);
    const w = sb.run(['wait', id, '--timeout', '30', '--json']);
    assert.equal(w.code, 0, w.out);
    const r = status(sb, id);
    assert.equal(r.job.status, 'done');
    assert.equal(r.job.name, 'greeter');
    assert.equal(r.job.task, '42');
    assert.equal(r.job.sessionId.length, 36, 'Foreman picks the session id for claude');
    assert.match(r.result.text, /reply to: say hello/);
    assert.ok(r.lines.some((l) => l.includes('reply to: say hello')));
    // The prompt went by stdin, and the adapter flags are the declared ones.
    const rec = sb.records()[0];
    assert.equal(rec.prompt, 'say hello');
    assert.ok(rec.argv.includes('acceptEdits') && rec.argv.includes('stream-json'));
    assert.ok(!rec.argv.includes('say hello'), 'job text is not in argv for claude');
    assert.equal(fs.realpathSync.native(rec.cwd), sb.work);
    // A plain-text job on stdin works too.
    const r2 = sb.run(['start', '--agent', 'claude', '--folder', sb.work, '--json'], { input: 'from stdin' });
    assert.equal(r2.code, 0, r2.out);
    sb.run(['wait', r2.json.id, '--timeout', '30']);
    assert.equal(sb.records().at(-1).prompt, 'from stdin');
  } finally { sb.cleanup(); }
});

test('two different CLIs run at the same time', async () => {
  const sb = sandbox();
  try {
    const a = start(sb, 'claude', 'SLEEP 2500 one');
    const b = start(sb, 'codex', 'SLEEP 2500 two');
    await until(() => sb.run(['jobs', '--json']).json.jobs.filter((j) => j.status === 'running').length === 2);
    const w = sb.run(['wait', a, b, '--timeout', '40', '--json']);
    assert.equal(w.code, 0, w.out);
    assert.equal(status(sb, a).job.status, 'done');
    const rb = status(sb, b);
    assert.equal(rb.job.status, 'done');
    assert.equal(rb.job.sessionId, 'thread-xyz', 'codex session id read from its thread.started line');
    assert.match(rb.result.text, /codex says hi/);
  } finally { sb.cleanup(); }
});

test('a job survives the death of the process that started it', async () => {
  const sb = sandbox();
  try {
    // A launcher runs `foreman start`, then we kill the launcher and its whole tree.
    const launcher = path.join(sb.root, 'launcher.mjs');
    fs.writeFileSync(launcher, `import { spawnSync } from 'node:child_process';
spawnSync(process.execPath, [${JSON.stringify(path.join(path.dirname(new URL(import.meta.url).pathname.replace(/^\/([A-Za-z]:)/, '$1')), '..', 'foreman.mjs'))}, 'start', '--agent', 'claude', '--folder', ${JSON.stringify(sb.work)}, '--job', 'SLEEP 3000 survive', '--json'], { stdio: 'inherit' });
setInterval(() => {}, 1000);
`);
    const l = spawn(process.execPath, [launcher], { env: sb.env, stdio: ['ignore', 'pipe', 'inherit'], windowsHide: true });
    let out = '';
    l.stdout.on('data', (d) => { out += d; });
    const id = await until(() => { try { return JSON.parse(out.trim().split('\n')[0]).id; } catch { return null; } });
    await until(() => status(sb, id).job.status === 'running');
    if (WIN) spawnSync('taskkill', ['/PID', String(l.pid), '/T', '/F'], { windowsHide: true }); else l.kill('SIGKILL');
    await until(() => !alive(l.pid), 5000);
    const w = sb.run(['wait', id, '--timeout', '40', '--json']);
    assert.equal(w.code, 0, w.out);
    assert.equal(status(sb, id).job.status, 'done');
  } finally { sb.cleanup(); }
});

test('stop ends the child and its grandchild, and a hanging CLI can be stopped', async () => {
  const sb = sandbox();
  try {
    const pidFile = path.join(sb.root, 'pids.json');
    const id = start(sb, 'claude', `GRANDCHILD ${pidFile}`);
    const pids = await until(() => { try { return JSON.parse(fs.readFileSync(pidFile, 'utf8')); } catch { return null; } });
    assert.ok(alive(pids.child) && alive(pids.grandchild));
    const s = sb.run(['stop', id, '--json']);
    assert.equal(s.code, 0, s.out + s.err);
    assert.equal(s.json.status, 'stopped');
    await until(() => !alive(pids.child) && !alive(pids.grandchild), 8000);
    assert.equal(status(sb, id).job.status, 'stopped');
    // The sleeper that only hangs, stopped by `stop --all`.
    const h = start(sb, 'claude', 'HANG forever');
    await until(() => status(sb, h).job.status === 'running');
    const all = sb.run(['stop', '--all', '--json']);
    assert.equal(all.json.stopped[0].status, 'stopped');
    assert.equal(sb.run(['jobs', '--json']).json.jobs.length, 0);
  } finally { sb.cleanup(); }
});

test('tell resumes the same session id, and the log shows both turns', async () => {
  const sb = sandbox();
  try {
    const id = start(sb, 'claude', 'first question');
    sb.run(['wait', id, '--timeout', '30']);
    const sid = status(sb, id).job.sessionId;
    const t = sb.run(['tell', id, 'second', 'question', '--json']);
    assert.equal(t.code, 0, t.out + t.err);
    assert.equal(t.json.turn, 2);
    sb.run(['wait', id, '--timeout', '30']);
    const recs = sb.records();
    assert.equal(recs.length, 2);
    const i = recs[1].argv.indexOf('--resume');
    assert.ok(i >= 0);
    assert.equal(recs[1].argv[i + 1], sid);
    assert.equal(recs[1].prompt, 'second question');
    const r = status(sb, id);
    assert.equal(r.job.status, 'done');
    assert.equal(r.job.sessionId, sid);
    assert.ok(r.lines.some((l) => l.includes('--- turn 2 ---')));
    assert.match(r.result.text, /second question/);
  } finally { sb.cleanup(); }
});

test('tell refuses with one clear sentence: running job, and a CLI that cannot resume', async () => {
  const sb = sandbox();
  try {
    const id = start(sb, 'claude', 'SLEEP 4000 busy');
    await until(() => status(sb, id).job.status === 'running');
    const busy = sb.run(['tell', id, 'hi', '--json']);
    assert.equal(busy.code, 1);
    assert.match(busy.json.error, /still running.*foreman wait/);
    sb.run(['stop', id]);
    // A custom CLI with no resume entry.
    const node = process.execPath;
    const script = path.join(sb.root, 'plain.cjs');
    fs.writeFileSync(script, "console.log('plain says ' + process.argv[2]);");
    fs.writeFileSync(path.join(sb.home, 'agents.json'), JSON.stringify({ plain: { program: node, args: [script, '{job}'] } }));
    const p = start(sb, 'plain', 'abc');
    sb.run(['wait', p, '--timeout', '30']);
    const r = status(sb, p);
    assert.equal(r.job.status, 'done');
    assert.match(r.result.text, /plain says abc/);
    const refuse = sb.run(['tell', p, 'more', '--json']);
    assert.equal(refuse.code, 1);
    assert.match(refuse.json.error, /cannot continue a conversation.*Start a new job/);
    assert.ok(!refuse.json.error.includes('\n'));
  } finally { sb.cleanup(); }
});

test('rule 4: the fifth job is refused when the limit is four, and a setting changes it', async () => {
  const sb = sandbox();
  try {
    for (let i = 0; i < 4; i++) start(sb, 'claude', `HANG ${i}`);
    await until(() => sb.run(['jobs', '--json']).json.jobs.length === 4);
    const r = sb.run(['start', '--agent', 'claude', '--folder', sb.work, '--job', 'fifth', '--json']);
    assert.equal(r.code, 1);
    assert.match(r.json.error, /4 jobs are already running.*limit/);
    sb.run(['config', 'maxRunning', '5']);
    start(sb, 'claude', 'HANG five');
    assert.equal(sb.run(['jobs', '--json']).json.jobs.length, 5);
  } finally { sb.cleanup(); }
});

test('a crashed supervisor does not hold a slot: the job reads as lost', async () => {
  const sb = sandbox();
  try {
    const id = start(sb, 'claude', 'HANG x');
    const j = await until(() => { const s = status(sb, id).job; return s.supervisorPid ? s : null; });
    // Kill the supervisor and the child by hand, with no stop request.
    if (WIN) { spawnSync('taskkill', ['/PID', String(j.supervisorPid), '/T', '/F'], { windowsHide: true }); } else { try { process.kill(-j.childPid, 'SIGKILL'); } catch {} process.kill(j.supervisorPid, 'SIGKILL'); }
    await until(() => !alive(j.supervisorPid), 5000);
    assert.equal(status(sb, id).job.status, 'lost');
    assert.equal(sb.run(['jobs', '--json']).json.jobs.length, 0);
  } finally { sb.cleanup(); }
});

test('huge output does not fill the disk: out.log stops at the limit and the job still ends', async () => {
  const sb = sandbox();
  try {
    sb.run(['config', 'maxLogBytes', '200000']);
    const id = start(sb, 'claude', 'BIG');
    sb.run(['wait', id, '--timeout', '90']);
    const r = status(sb, id);
    assert.equal(r.job.status, 'done');
    const size = fs.statSync(path.join(sb.home, 'jobs', id, 'out.log')).size;
    assert.ok(size <= 200000 + 200, `out.log is ${size} bytes`);
    assert.ok(r.lines.at(-1).includes('output cut') || r.lines.some((l) => l.includes('output cut')));
    // One line of 30 MB with no newline. The line buffer is cut, and memory stays low.
    const big = start(sb, 'claude', 'BIGLINE');
    sb.run(['wait', big, '--timeout', '90']);
    assert.equal(status(sb, big).job.status, 'done');
    const dir = path.join(sb.home, 'jobs', big);
    for (const f of fs.readdirSync(dir)) assert.ok(fs.statSync(path.join(dir, f)).size < 1.5e6, f);
  } finally { sb.cleanup(); }
});

test('rule 5: CLAUDECODE markers are removed from the child environment', async () => {
  const sb = sandbox();
  try {
    const r = sb.run(['start', '--agent', 'claude', '--folder', sb.work, '--job', 'env check', '--json'], { env: { CLAUDECODE: '1', CLAUDE_CODE_ENTRYPOINT: 'cli' } });
    sb.run(['wait', r.json.id, '--timeout', '30']);
    assert.equal(sb.records()[0].hasMarker, false);
  } finally { sb.cleanup(); }
});

test('a limit, a question and a failing exit are read from the output', async () => {
  const sb = sandbox();
  try {
    const l = start(sb, 'claude', 'LIMIT now');
    const a = start(sb, 'claude', 'ASK me');
    const f = start(sb, 'claude', 'FAIL please');
    sb.run(['wait', l, a, f, '--timeout', '40']);
    const rl = status(sb, l);
    assert.equal(rl.job.status, 'failed');
    assert.match(rl.result.limit, /Usage limit/);
    assert.equal(status(sb, a).result.question, 'Which folder?');
    const rf = status(sb, f);
    assert.equal(rf.job.status, 'failed');
    assert.equal(rf.result.exitCode, 3);
  } finally { sb.cleanup(); }
});

test('state files are private on POSIX (mode 0600)', { skip: WIN }, async () => {
  const sb = sandbox();
  try {
    const id = start(sb, 'claude', 'private');
    sb.run(['wait', id, '--timeout', '30']);
    const dir = path.join(sb.home, 'jobs', id);
    for (const f of ['job.json', 'spec.json', 'out.log', 'result.json']) assert.equal(fs.statSync(path.join(dir, f)).mode & 0o777, 0o600, f);
    assert.equal(fs.statSync(path.join(sb.home, 'allowed.json')).mode & 0o777, 0o600);
  } finally { sb.cleanup(); }
});

test('rule 7: errors are one plain sentence that says what to do', () => {
  const sb = sandbox();
  try {
    const cases = [
      ['start', '--agent', 'nope', '--folder', sb.work, '--job', 'x'],
      ['start', '--agent', 'claude', '--folder', sb.work, '--job', ' '],
      ['start', '--agent', 'claude', '--folder', sb.work, '--job', 'x', '--model', '--yolo'],
      ['read', 'ffffffff'], ['tell', 'ffffffff', 'x'], ['frobnicate'], ['wait'], ['stop'],
    ];
    for (const c of cases) {
      const r = sb.run([...c, '--json']);
      assert.equal(r.code, 1, c.join(' '));
      assert.ok(r.json && typeof r.json.error === 'string', c.join(' '));
      assert.ok(!r.json.error.includes('\n') && /\b(Run:|Give|Use|Set|Remove|Wait|Start)/.test(r.json.error) && r.json.error.split(' ').length < 30, r.json.error);
    }
  } finally { sb.cleanup(); }
});

test('allow, allow --list and disallow work', () => {
  const sb = sandbox({ allow: false });
  try {
    assert.deepEqual(sb.run(['allow', '--list', '--json']).json.allowed, []);
    sb.run(['allow', sb.work]);
    assert.deepEqual(sb.run(['allow', '--list', '--json']).json.allowed, [sb.work]);
    assert.equal(sb.run(['disallow', sb.work, '--json']).json.removed, true);
    assert.deepEqual(sb.run(['allow', '--list', '--json']).json.allowed, []);
  } finally { sb.cleanup(); }
});
