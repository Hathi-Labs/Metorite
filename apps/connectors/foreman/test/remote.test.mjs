// FORGE-STEER (task 6524): a job of the watcher that a person can open.
// A fake Metorite on 127.0.0.1 and a fake claude. No live call.
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { sleep, until } from './helpers.mjs';
import { asks, ended, once, run, world } from './forge-helpers.mjs';
import { bgIdOf, linkOf, maskEmail, modeOf, sessionName } from '../src/bg.mjs';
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
  assert.equal(modeOf(null), null);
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
  assert.ok(argv.includes('--remote-control=6524 · Open the session --yolo'), argv.join(' | '));
  assert.ok(!argv.includes('--yolo') && !argv.includes('-p') && argv.includes('--strict-mcp-config'), argv.join(' '));
  assert.ok(prompt.includes(`on task ${r.task_id}.`));
  assert.equal(result(f).status, 'done');
  assert.equal(result(f).text, 'reply of the session');
  once(f);
  once(f);
  const [call, more] = reports(f);
  assert.equal(more, undefined);
  assert.equal(call.args.run_id, r.id);
  assert.match(call.args.session, /^[0-9a-f]{8}$/);
  assert.equal(call.args.url, `https://claude.ai/code/session_01Abcdefgh${call.args.session}`);
  assert.equal(call.args.account, 's***@example.invalid');
  assert.ok(!JSON.stringify(call.args).includes('secret@'), 'the full address stays on the machine');
  assert.equal(asks(f).length, 1);
  // `foreman stop` closes the session that stays open after its turn.
  assert.deepEqual(stops(f), []);
  assert.equal(f.run(['stop', asks(f)[0].id]).code, 0);
  assert.deepEqual(stops(f), [call.args.session]);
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
