// FORGE-W2 (task 5945): "Ask an agent" starts an agent on this machine, one time.
// A fake Metorite on 127.0.0.1 and a fake claude. No live call.
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { until } from './helpers.mjs';
import { asks, ended, once, run, world } from './forge-helpers.mjs';

const MARKER = 'ANSWER WATCHER HAND-OFF for run';
const attempts = (f) => path.join(f.home, 'watch', 'attempts');
/** Make a file `ms` old. */
const old = (file, ms) => fs.utimesSync(file, new Date(Date.now() - ms), new Date(Date.now() - ms));

// ---- Done when: a press starts an agent here inside 60 seconds ----

world('DONE WHEN 1: a press starts an agent here inside 60 seconds, it signs in as this machine and claims the task', {}, async (f) => {
  const w = f.start(['watch']);
  await until(() => f.calls().some((c) => c.tool === 'list_agent_runs'), 20000);
  const r = f.add(run());
  const at = Date.now();
  await until(() => f.records().length === 1, 60000);
  assert.ok(Date.now() - at < 60000);
  const [rec] = f.records();
  assert.ok(rec.prompt.startsWith(`${MARKER} ${r.id} on task ${r.task_id}.`), rec.prompt.slice(0, 120));
  assert.equal(fs.realpathSync.native(rec.cwd), f.work, 'it works in the allowed folder');
  assert.deepEqual([rec.status, rec.refused], [200, false], 'its call had the token of this machine');
  const claim = f.calls().find((c) => c.tool === 'claim_task');
  assert.deepEqual([claim.agent, claim.goodToken, claim.args.task_id], [true, true, r.task_id]);
  assert.ok(rec.argv.includes('--mcp-config') && rec.argv.includes('--strict-mcp-config'), rec.argv.join(' '));
  assert.equal(rec.argv[rec.argv.indexOf('--allowedTools') + 1], 'mcp__metorite__*');
  const [job] = asks(f);
  assert.equal(job.task, r.task_id);
  assert.ok(w.out.includes(`Started job ${job.id} for run ${r.id}.`), w.out);
  // A follow-up turn of that job signs in the same way.
  await ended(f);
  assert.equal(f.run(['tell', job.id, 'go on']).code, 0);
  await until(() => f.records().length === 2);
  assert.ok(f.records()[1].argv.includes('--strict-mcp-config'));
  assert.equal(f.records()[1].status, 200);
});

test('the watcher looks every 20 seconds', () => {
  // A static check: the tests run with a shorter tick.
  const text = fs.readFileSync(new URL('../src/watch.mjs', import.meta.url), 'utf8');
  assert.match(text, /testNumber\('FOREMAN_TICK_MS'\) \?\? 20000;/);
});

// ---- Done when: one press starts one session. The run stays in the list (noClaim), which is the worst case ----

world('DONE WHEN 2: one press starts one session over many ticks, and after a restart', {}, async (f) => {
  f.set({ noClaim: true });
  f.add(run());
  for (let i = 0; i < 3; i++) assert.equal(once(f).code, 0); // each one is a new process, so each one is a restart
  await ended(f);
  for (let i = 0; i < 2; i++) assert.equal(once(f).code, 0);
  assert.equal(asks(f).length, 1);
});

world('DONE WHEN 2: eight watchers at one moment and one press give one session', {}, async (f) => {
  f.run(['config', 'maxRunning', '30']);
  f.set({ noClaim: true, gate: 8 }); // the server answers the vet of the eight watchers at one moment
  f.add(run());
  const all = Array.from({ length: 8 }, () => f.start(['watch', '--once', '--json']));
  await Promise.all(all.map((p) => p.ended));
  assert.deepEqual(all.map((p) => p.code), Array(8).fill(0), all.map((p) => p.out).join('\n'));
  assert.equal(asks(f).length, 1);
});

world('a crash in the middle of a start: nothing at once, one session after two minutes, and none when the job exists', {}, async (f) => {
  f.set({ noClaim: true });
  const r = f.add(run());
  once(f);
  await ended(f);
  const file = path.join(attempts(f), fs.readdirSync(attempts(f))[0]);
  // The watcher ended before it wrote the id of the job: the job is found by its name.
  fs.writeFileSync(file, ''); old(file, 5 * 60000);
  once(f);
  assert.equal(asks(f).length, 1, 'the job of that attempt exists');
  // The watcher ended before it made a job.
  fs.rmSync(path.join(f.home, 'jobs'), { recursive: true });
  fs.writeFileSync(file, ''); old(file, 60000);
  once(f);
  assert.equal(asks(f).length, 0, 'too soon: another watcher may be in the middle');
  old(file, 5 * 60000);
  once(f);
  assert.deepEqual(asks(f).map((j) => j.task), [r.task_id]);
});

world('a run with a live session here gets no second one, also when a person writes again', { extraEnv: { FAKE_MODE: 'HANG' } }, async (f) => {
  f.set({ noClaim: true });
  const r = f.add(run());
  once(f);
  await until(() => f.records().length === 1);
  f.set({ runs: [{ ...r, last_activity_at: new Date(Date.now() + 1000).toISOString() }] }); // a new wake
  once(f);
  assert.equal(asks(f).length, 1);
  f.run(['stop', '--all']);
  once(f);
  assert.equal(asks(f).length, 2, 'the new words start one when the old session ended');
  f.run(['stop', '--all']);
});

world('a job that a person forced to end frees its run for new words', { extraEnv: { FAKE_MODE: 'HANG' } }, async (f) => {
  f.set({ noClaim: true });
  const r = f.add(run());
  once(f);
  await until(() => f.records().length === 1);
  const id = asks(f)[0].id;
  fs.writeFileSync(path.join(f.home, 'jobs', id, 'gone.1'), ''); // what `foreman stop --force` leaves
  f.set({ runs: [{ ...r, last_activity_at: new Date(Date.now() + 1000).toISOString() }] });
  assert.equal(once(f).json.started.length, 1);
  fs.unlinkSync(path.join(f.home, 'jobs', id, 'gone.1'));
  f.run(['stop', '--all']);
});

world('a lost job blocks its run until the watcher saw it as lost for a time', { extraEnv: { FOREMAN_LOST_SEEN_MS: '1500' } }, async (f) => {
  f.set({ noClaim: true });
  const r = f.add(run());
  // The power failed one hour ago: the job has no heartbeat and no end.
  const dir = path.join(f.home, 'jobs', 'aaaaaaaa');
  fs.mkdirSync(dir, { recursive: true });
  const at = new Date(Date.now() - 3600000).toISOString();
  fs.writeFileSync(path.join(dir, 'job.json'), JSON.stringify({ id: 'aaaaaaaa', agent: 'claude', name: 'x', folder: f.work, status: 'running', turn: 1, startedAt: at, turnStartedAt: at }));
  fs.mkdirSync(attempts(f), { recursive: true });
  fs.writeFileSync(path.join(attempts(f), `${r.id}.0123456789.1`), JSON.stringify({ job: 'aaaaaaaa' }));
  once(f); once(f);
  assert.equal(asks(f).length, 0, 'one look is not enough: a PC that just woke looks the same');
  const w = f.start(['watch']);
  await until(() => /Started job/.test(w.out), 12000); // it does not wait the 15 seconds of a stop
  assert.equal(asks(f).length, 1);
  assert.ok(fs.existsSync(path.join(dir, 'stop.1.req')), 'the lost job stops if it ever wakes');
});

world('a wake that no session took up is tried again after two hours, and three times at most', {}, async (f) => {
  f.set({ noClaim: true });
  f.add(run());
  for (const want of [1, 2, 3, 3]) {
    once(f); once(f);
    await ended(f);
    assert.equal(asks(f).length, want);
    for (const n of fs.readdirSync(attempts(f))) old(path.join(attempts(f), n), 3 * 3600000);
  }
});
