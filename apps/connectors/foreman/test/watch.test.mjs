// FORGE-W2 (task 5945): "Ask an agent" starts an agent on this machine, one time.
// A fake Metorite on 127.0.0.1 and a fake claude. No live call.
import test from 'node:test';
import assert from 'node:assert/strict';
import crypto from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import { sleep, until } from './helpers.mjs';
import { answered, asks, ended, once, press, project, run, world } from './forge-helpers.mjs';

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

world('a run with a live session here gets no second one: new words, and an answer, wait for its end', { extraEnv: { FAKE_MODE: 'HANG' } }, async (f) => {
  f.set({ noClaim: true });
  const r = f.add(run());
  once(f);
  await until(() => f.records().length === 1);
  f.set({ runs: [{ ...r, last_activity_at: new Date(Date.now() + 1000).toISOString() }] }); // the person writes again
  once(f);
  assert.equal(asks(f).length, 1);
  f.set({ runs: [{ ...answered(), id: r.id, task_id: r.task_id }] }); // the session asked, and the person answered
  once(f);
  assert.equal(asks(f).length, 1, 'the session lives, so it takes its own answer');
  f.run(['stop', '--all']);
  once(f);
  assert.equal(asks(f).length, 2, 'it ended, so a fresh one goes on');
  f.run(['stop', '--all']);
});

world('one task has one session, also when two runs name it', { extraEnv: { FAKE_MODE: 'HANG' } }, async (f) => {
  f.set({ noClaim: true });
  const p = project(f);
  const a = f.add(run());
  f.add(run({ task_id: a.task_id })); // another run of the same task
  f.add(answered({ task_id: a.task_id }));
  assert.deepEqual(once(f).json.started.map((s) => s.task), [a.task_id]);
  // Also when the copies move, so the folder of the live job is not in the way.
  fs.mkdirSync(path.join(f.root, 'moved'));
  f.run(['config', 'agentsFolder', path.join(f.root, 'moved')]);
  assert.deepEqual(once(f).json.started, []);
  assert.ok(!/did not start/.test(f.log()), 'it did not even try');
  f.add(run());
  assert.equal(once(f).json.started.length, 1, 'another task is free');
  await until(() => f.records().length === 2, 30000);
  f.run(['stop', '--all']);
  assert.ok(fs.existsSync(p.copy(a)));
});

world('a job that a person forced to end frees its run', { extraEnv: { FAKE_MODE: 'HANG' } }, async (f) => {
  f.set({ noClaim: true });
  const r = f.add(run());
  once(f);
  await until(() => f.records().length === 1);
  f.set({ runs: [{ ...answered(), id: r.id, task_id: r.task_id }] });
  assert.equal(once(f).json.started.length, 0);
  const gone = path.join(f.home, 'jobs', asks(f)[0].id, 'gone.1');
  fs.writeFileSync(gone, ''); // what `foreman stop --force` leaves
  try {
    assert.equal(once(f).json.started.length, 1);
  } finally {
    fs.unlinkSync(gone); // with that file, `stop --all` would leave the fake job alive
    f.run(['stop', '--all']);
  }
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

for (const [kind, make, minutes] of [['a press', run, 11], ['an answer', answered, 21]]) {
  world(`${kind} that no session took up is tried again after ${minutes - 1} minutes, and three times at most`, {}, async (f) => {
    f.set({ noClaim: true });
    f.add(make());
    const age = (m) => { for (const n of fs.readdirSync(attempts(f))) old(path.join(attempts(f), n), m * 60000); };
    for (const want of [1, 2, 3, 3]) {
      once(f); await ended(f);
      age(minutes - 2); // too soon
      once(f); await ended(f);
      assert.equal(asks(f).length, want);
      age(minutes);
    }
  });
}

// ---- A press that no session took up says so ----

world('a press with no try left says so one time, shows in the status, and counts again after --on', {}, async (f) => {
  f.set({ noClaim: true });
  const r = f.add(run());
  const age = (ms) => { for (const n of fs.readdirSync(attempts(f))) old(path.join(attempts(f), n), ms); };
  for (let i = 0; i < 3; i++) { once(f); await ended(f); age(11 * 60000); }
  assert.ok(!/no try left/.test(f.log()));
  const w = f.start(['watch']);
  await until(() => /no try left/.test(w.out), 20000);
  await sleep(1500);
  const last = fs.readdirSync(attempts(f)).find((n) => n.endsWith('.3'));
  const job = JSON.parse(fs.readFileSync(path.join(attempts(f), last), 'utf8')).job;
  assert.equal(f.log().match(/no try left/g).length, 1);
  assert.ok(f.log().includes(`Run ${r.id} has no try left, after 3. The agent ended and did not take the task. Run: foreman read ${job} To try again, run: foreman watch --on`), f.log());
  assert.ok(f.run(['watch', '--status']).out.includes(`No agent could take a task: https://app.metorite.com/projects?task=${r.task_id} The agent ended and did not take the task. Run: foreman read ${job} To try again, run: foreman watch --on`));
  assert.equal(asks(f).length, 3);
  // Old files of a run that Metorite still lists stay: without them the press would be new. Others go.
  const other = path.join(attempts(f), `${crypto.randomUUID()}.0123456789.1`);
  fs.writeFileSync(other, JSON.stringify({ job: job }));
  age(9 * 24 * 3600000);
  await until(() => !fs.existsSync(other), 10000);
  await sleep(1000);
  assert.equal(fs.readdirSync(attempts(f)).length, 3);
  assert.equal(asks(f).length, 3);
  // A person says: try again.
  assert.equal(f.run(['watch', '--on']).code, 0);
  await until(() => asks(f).length === 4, 20000);
  await until(() => !f.run(['watch', '--status', '--json']).json.trouble.length, 10000);
});

world('--on leaves a press that has a try left as it is', {}, async (f) => {
  f.set({ noClaim: true });
  f.add(run());
  once(f); await ended(f);
  f.run(['watch', '--off']); f.run(['watch', '--on']);
  once(f);
  assert.equal(asks(f).length, 1);
});

// ---- An answer ----

world('an answer starts one session after two minutes of quiet, none before, and a second answer starts one again', {}, async (f) => {
  f.set({ noClaim: true });
  const acts = [{ id: 'q', seq: 1, type: 'elicitation', author: 'agent', for: null }, press({ seq: 2, in_reply_to: 'q' })];
  const at = (s) => new Date(Date.now() - s * 1000).toISOString();
  const r = f.add(answered({ last_activity_at: at(60) }), acts);
  assert.deepEqual(once(f).json.started, [], 'too soon: a live session takes its own answer first');
  assert.ok(!f.calls().some((c) => c.tool === 'get_agent_run'), 'and the watcher did not read the answer');
  const first = { ...r, last_activity_at: at(121) };
  f.set({ runs: [first] });
  assert.deepEqual(once(f).json.started.map((x) => x.run), [r.id]);
  await ended(f);
  for (let i = 0; i < 2; i++) assert.deepEqual(once(f).json.started, [], 'one answer, one session');
  f.set({ runs: [{ ...r, state: 'stale', last_activity_at: at(180) }], activities: { [r.id]: [...acts, press({ seq: 3 })] } });
  assert.deepEqual(once(f).json.started.map((x) => x.run), [r.id], 'a second answer');
  await ended(f);
  assert.equal(asks(f).length, 2);
  const [rec] = f.records();
  assert.ok(rec.prompt.startsWith(`${MARKER} ${r.id} on task ${r.task_id}.`));
  assert.match(rec.prompt, /call release_task with that run id, and claim the task again/);
  assert.equal(rec.status, 200, 'it signed in as this machine');
});

world('a press goes before an answer when there is one place', { extraEnv: { FAKE_MODE: 'HANG' } }, async (f) => {
  f.run(['config', 'maxRunning', '1']);
  f.add(answered()); const r = f.add(run()); f.add(answered());
  assert.deepEqual(once(f).json.started.map((x) => x.run), [r.id]);
  f.run(['stop', '--all']);
});
