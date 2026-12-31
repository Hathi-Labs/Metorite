// FORGE-STEER (task 6524): a job of the watcher that a person can open.
// A fake Metorite on 127.0.0.1 and a fake claude. No live call.
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { sleep, until } from './helpers.mjs';
import { asks, ended, once, run, world } from './forge-helpers.mjs';
import { bgIdOf, linkOf, maskEmail, modesOf, sessionName } from '../src/bg.mjs';
import { MODE_ERROR } from '../src/safety.mjs';

const BG = { extraEnv: { FOREMAN_BG_POLL_MS: '100', FOREMAN_BG_SILENT_MS: '8000' } };
const behave = (f, o) => fs.writeFileSync(path.join(f.root, 'bg.json'), JSON.stringify(o));
const starts = (f) => f.records().filter((r) => r.argv);
const stops = (f) => f.records().filter((r) => r.stop).map((r) => r.stop);
const reports = (f) => f.calls().filter((c) => c.tool === 'report_session_reach');
const on = (f) => assert.equal(f.run(['config', 'remoteControl', 'on']).code, 0);
const result = (f) => f.run(['read', asks(f)[0].id, '--json']).json.result;

test('the values that come from Claude Code are read with care', () => {
  assert.equal(bgIdOf('backgrounded · 0a1b2c3d · name'), '0a1b2c3d');
  assert.equal(bgIdOf('Workspace not trusted.'), null);
  assert.equal(linkOf('cse_01Abcdefgh'), 'https://claude.ai/code/session_01Abcdefgh');
  assert.equal(linkOf('cse_../../x'), null);
  assert.deepEqual(modesOf(null), []);
  assert.equal(maskEmail('Vera@Example.COM'), 'v***@example.com');
  for (const bad of ['no-address', '@x.com', 'a@', null]) assert.equal(maskEmail(bad), null);
  assert.equal(sessionName(6524, 'Open it\n--yolo "now"', 'x'), '6524 · Open it --yolo now');
  assert.equal(sessionName(null, '--yolo', 'task abc'), 'yolo');
  assert.equal(sessionName(null, '***', 'task abc'), 'task abc');
});

world('remoteControl is off by default: the job starts headless and reports nothing', BG, async (f) => {
  f.add(run());
  once(f);
  await ended(f);
  once(f);
  assert.equal(starts(f)[0].argv[0], '-p');
  assert.equal(reports(f).length, 0);
});

world('remoteControl on: the job starts in the background, and the watcher reports how to reach it one time', BG, async (f) => {
  on(f);
  const r = f.add(run());
  once(f);
  await ended(f);
  const [{ argv, prompt }] = starts(f);
  assert.equal(argv[0], '--bg');
  assert.ok(argv.includes('--remote-control=6524 · Open the session of a job from the card --yolo'), argv.join(' | '));
  assert.ok(!argv.includes('--yolo') && !argv.includes('-p') && argv.includes('--strict-mcp-config'), argv.join(' '));
  assert.ok(prompt.includes(`on task ${r.task_id}.`));
  assert.equal(result(f).status, 'done');
  assert.equal(result(f).text, 'reply of the session');
  once(f);
  once(f);
  const [call, more] = reports(f);
  assert.equal(more, undefined);
  assert.equal(call.args.run_id, r.id);
  assert.match(call.args.session_id, /^[0-9a-f]{8}$/);
  assert.equal(call.args.url, `https://claude.ai/code/session_01Abcdefgh${call.args.session_id}`);
  assert.equal(call.args.account, 's***@example.invalid');
  assert.equal(call.args.name, '6524 · Open the session of a job from th', 'the edge refuses a longer name');
  assert.ok(call.args.name.length <= 40);
  assert.ok(!JSON.stringify(call.args).includes('secret@'), 'the full address stays on the machine');
  assert.equal(asks(f).length, 1);
  // `foreman stop` closes the session that stays open after its turn.
  assert.deepEqual(stops(f), []);
  assert.equal(f.run(['stop', asks(f)[0].id]).code, 0);
  assert.deepEqual(stops(f), [call.args.session_id]);
});

world('a folder that Claude Code does not trust: the job falls back to the headless start', BG, async (f) => {
  on(f);
  behave(f, { untrusted: true });
  f.add(run());
  once(f);
  await ended(f);
  assert.deepEqual(starts(f).map((s) => s.argv[0]), ['--bg', '-p']);
  assert.equal(result(f).status, 'done');
});

world('a background session in a wider mode is ended', BG, async (f) => {
  on(f);
  behave(f, { mode: 'bypassPermissions', state: 'working' });
  f.add(run());
  once(f);
  await until(() => asks(f).some((j) => j.status === 'failed'), 60000);
  assert.equal(result(f).error, MODE_ERROR);
  assert.equal(stops(f).length, 1);
});

world('a stop of a working background job stops its session', BG, async (f) => {
  on(f);
  behave(f, { state: 'working' });
  f.add(run());
  once(f);
  await until(() => starts(f).length === 1);
  await sleep(500);
  assert.equal(f.run(['stop', asks(f)[0].id]).code, 0);
  await until(() => asks(f)[0].status === 'stopped');
  assert.equal(stops(f).length, 1);
});

world('a stop during the start waits for the session, and stops it', BG, async (f) => {
  on(f);
  behave(f, { state: 'working', delayMs: 1500 });
  f.add(run());
  once(f);
  await until(() => starts(f).length === 1);
  assert.equal(f.run(['stop', asks(f)[0].id]).code, 0);
  await until(() => asks(f)[0].status === 'stopped', 30000);
  assert.equal(stops(f).length, 1, 'the session that the start made is stopped');
});

world('a session that waits for a person gives its slot back and stays open', { extraEnv: { ...BG.extraEnv, FOREMAN_BG_BLOCKED_MS: '500' } }, async (f) => {
  on(f);
  behave(f, { state: 'blocked' });
  f.add(run());
  once(f);
  await ended(f);
  assert.equal(asks(f)[0].status, 'done');
  assert.equal(asks(f)[0].waited, true, 'this end proves nothing of the account');
  assert.deepEqual(stops(f), []);
});

world('a mode wider than the folder allows ends the session', BG, async (f) => {
  on(f);
  behave(f, { mode: 'auto', state: 'working' });
  f.add(run());
  once(f);
  await until(() => asks(f).some((j) => j.status === 'failed'), 60000);
  assert.equal(result(f).error, MODE_ERROR);
});

world('a state that Foreman does not know ends the job and keeps the session id', { extraEnv: { ...BG.extraEnv, FOREMAN_BG_SILENT_MS: '1500' } }, async (f) => {
  on(f);
  behave(f, { state: 'dreaming' });
  f.add(run());
  once(f);
  await until(() => asks(f).some((j) => j.status === 'failed'), 60000);
  assert.equal(stops(f).length, 1);
  assert.match(result(f).sessionId, /^[0-9a-f]{8}-/);
});

world('a lost supervisor: a forced stop still closes the session', BG, async (f) => {
  on(f);
  behave(f, { state: 'working' });
  f.add(run());
  once(f);
  await until(() => asks(f)[0]?.bgId, 30000);
  process.kill(asks(f)[0].supervisorPid, 'SIGKILL');
  await sleep(5000); // the heartbeat goes stale (FOREMAN_STALE_MS)
  f.run(['stop', asks(f)[0].id, '--force'], { env: { FOREMAN_STOP_WAIT_MS: '500' } });
  assert.equal(stops(f).length, 1);
});

world('a dead supervisor and a claude stop that fails: --force releases the session, and foreman tell warns before that', BG, async (f) => {
  on(f);
  behave(f, { state: 'working', stopFails: true });
  f.add(run());
  once(f);
  await until(() => asks(f)[0]?.bgId, 30000);
  const { id, bgId, supervisorPid } = asks(f)[0];
  process.kill(supervisorPid, 'SIGKILL');
  await sleep(5000);
  const r = f.run(['stop', id, '--force'], { env: { FOREMAN_STOP_WAIT_MS: '500' } });
  assert.match(r.out, new RegExp(`The session ${bgId} did not answer claude stop, and Foreman counts it as closed now`));
  assert.equal(stops(f).length, 1);
  assert.equal(asks(f)[0].status, 'gone');
  assert.ok(fs.existsSync(path.join(f.home, 'jobs', id, 'closed')));
  // Another job, that is done: a tell goes on, and it says that the old session is open.
  behave(f, { stopFails: true });
  f.set({ runs: [] });
  f.add(run());
  once(f);
  await until(() => asks(f).some((j) => j.status === 'done'), 60000);
  const done = asks(f).find((j) => j.status === 'done');
  assert.match(f.run(['tell', done.id, 'go on']).out, new RegExp(`The session ${done.bgId} did not close, so two sessions can write`));
});

world('a claude stop that fails is tried again at each foreman stop, and --force counts the session as closed', BG, async (f) => {
  on(f);
  f.add(run());
  once(f);
  await ended(f);
  behave(f, { stopFails: true });
  const id = asks(f)[0].id;
  for (let i = 0; i < 7; i++) assert.match(f.run(['stop', id]).out, /did not close/);
  assert.equal(stops(f).length, 7);
  assert.match(f.run(['stop', id, '--force']).out, /as closed now/);
  f.run(['stop', id]);
  assert.equal(stops(f).length, 8);
});

world('a session that closed is not stopped again', BG, async (f) => {
  on(f);
  f.add(run());
  once(f);
  await ended(f);
  f.run(['stop', '--all']);
  f.run(['stop', '--all']);
  assert.equal(stops(f).length, 1);
});

world('a lost job with no waiting run: the watcher closes its session', { extraEnv: { ...BG.extraEnv, FOREMAN_LOST_SEEN_MS: '100' } }, async (f) => {
  on(f);
  behave(f, { state: 'working' });
  f.add(run());
  once(f);
  await until(() => asks(f)[0]?.bgId, 30000);
  process.kill(asks(f)[0].supervisorPid, 'SIGKILL');
  f.set({ runs: [] });
  const env = { FOREMAN_LOST_MS: '4500' };
  await sleep(6000);
  const w = f.start(['watch'], { env });
  await until(() => stops(f).length === 1, 30000);
  w.child.kill();
});
