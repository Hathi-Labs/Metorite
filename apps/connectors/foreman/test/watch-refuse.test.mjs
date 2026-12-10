// FORGE-W2 (task 5945): what `foreman watch` must not start, and its switch.
// A fake Metorite on 127.0.0.1 and a fake claude. No live call.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { until, sleep } from './helpers.mjs';
import { answered, asks, ended, MACHINE, ME, once, press, REFUSED, run, world } from './forge-helpers.mjs';
import { saveConnection } from '../src/connection.mjs';

// ---- Done when: what must start nothing ----

world('DONE WHEN 3: no refused run starts anything, with the real watcher', {}, async (f) => {
  f.set({ noFilter: true }); // the server lists them all, so the rules of the watcher do the work
  for (const make of Object.values(REFUSED)) f.add(make());
  f.add(run(), [press({ member: 'other@example.invalid' })]);
  f.add(run(), []);
  f.add(answered(), [press({ steers: false })]);
  const r = once(f);
  assert.equal(r.code, 0, r.out + r.err);
  assert.deepEqual(r.json.started, []);
  assert.equal(asks(f).length, 0);
  assert.equal(f.records().length, 0);
  // The same world starts a good press, so the silence above is the rules.
  f.add(run());
  assert.equal(once(f).json.started.length, 1);
});

world('a press on a connection that is not a box token is left alone, and only the run of this machine starts', {}, async (f) => {
  const mine = run();
  f.add(run({ box: null })); f.add(answered({ box: null })); f.add(run({ box: { untrusted_text: 'metorite-home' } })); f.add(mine);
  assert.deepEqual(once(f).json.started.map((s) => s.run), [mine.id]);
  await ended(f);
  assert.deepEqual(once(f).json.started, []);
  assert.equal(asks(f).length, 1);
  // It does not read the other runs either, so it marks no answer of theirs as read.
  assert.ok(f.calls().filter((c) => c.tool === 'get_agent_run').every((c) => c.args.run_id === mine.id));
});

world('a machine with no name from the server starts nothing', {}, async (f) => {
  f.set({ who: { connection_name: null } });
  f.add(run({ box: null })); f.add(run());
  const r = once(f);
  assert.equal(r.code, 1);
  assert.match(r.json.error, /gave no name for this machine, so no agent starts/);
  assert.equal(asks(f).length, 0);
});

world('the name of this machine comes from the server, and never from this machine', {}, async (f) => {
  f.set({ who: { connection_name: { untrusted_text: 'The new name' } } }); // the store says My PC
  f.add(run()); const r = f.add(run({ box: { untrusted_text: 'The new name' } }));
  assert.deepEqual(once(f).json.started.map((s) => s.run), [r.id]);
});

world('a run that a person stopped after the list starts nothing', {}, async (f) => {
  const r = f.add(run());
  f.set({ detail: { [r.id]: { ...r, status: 'stopping', state: 'stopping', needs_agent: 'stopping' } } });
  assert.deepEqual(once(f).json.started, []);
});

world('the maximum of Foreman holds: the run waits, and it starts when there is room', { extraEnv: { FAKE_MODE: 'HANG' } }, async (f) => {
  f.run(['config', 'maxRunning', '1']);
  f.add(run()); f.add(run());
  assert.equal(once(f).json.started.length, 1);
  await until(() => f.records().length === 1);
  assert.equal(once(f).json.started.length, 0);
  assert.equal(asks(f).length, 1);
  assert.match(f.log(), /1 jobs run here, which is the limit/);
  f.run(['stop', '--all']);
  assert.equal(once(f).json.started.length, 1);
  assert.equal(asks(f).length, 2);
  f.run(['stop', '--all']);
});

world('too little memory: the run waits', { extraEnv: { FOREMAN_TEST_FREE_MB: '100' } }, async (f) => {
  f.add(run());
  assert.deepEqual(once(f).json.started, []);
  assert.equal(once(f, { env: { FOREMAN_TEST_FREE_MB: '99999' } }).json.started.length, 1);
});

world('only an allowed folder, and only an agent that can sign in as this machine', {}, async (f) => {
  f.add(run());
  const says = (args, re) => { const r = f.run([...args, '--json']); assert.equal(r.code, 1); assert.match(r.json.error, re); assert.ok(!r.json.error.includes('\n')); };
  says(['watch', '--once', '--folder', f.bin], /not allowed\. Run: foreman allow/);
  for (const a of ['codex', 'gemini', 'copilot', 'opencode', 'antigravity']) says(['watch', '--once', '--agent', a], new RegExp(`^The agent "${a}" cannot sign in to Metorite as this machine yet\\. Run: foreman watch --agent claude$`));
  fs.writeFileSync(path.join(f.home, 'agents.json'), JSON.stringify({ agents: { own: { program: process.execPath, args: ['{mcp}'], mcp: true } } }));
  says(['watch', '--once', '--agent', 'own'], /cannot sign in to Metorite/);
  says(['watch', 'now'], /takes no other words/);
  const two = path.join(f.root, 'two');
  fs.mkdirSync(two);
  f.run(['allow', two]);
  says(['watch', '--once'], /More than one folder/);
  f.run(['disallow', two]); f.run(['disallow', f.work]);
  says(['watch', '--once'], /No folder is allowed/);
  assert.equal(asks(f).length, 0);
});

// ---- An answer ----

world('an answer starts one fresh session, and a second answer starts another', {}, async (f) => {
  const acts = [{ id: 'q', seq: 1, type: 'elicitation', author: 'agent', for: null }, press({ seq: 2, in_reply_to: 'q' })];
  const r = f.add(answered(), acts);
  assert.equal(once(f).json.started.length, 1);
  await ended(f);
  assert.equal(once(f).json.started.length, 0);
  f.set({ runs: [{ ...r, last_activity_at: new Date(Date.now() - 4 * 60000).toISOString() }] });
  assert.equal(once(f).json.started.length, 1);
  await ended(f);
  assert.equal(asks(f).length, 2);
});

// ---- The switch ----

world('off starts nothing and makes no call, on starts again, and status says it', {}, async (f) => {
  f.add(run());
  assert.equal(f.run(['watch', '--off']).code, 0);
  assert.deepEqual(once(f).json, { on: false, started: [] });
  assert.equal(f.calls().length, 0);
  assert.match(f.run(['watch', '--status']).out, /Connected as me@example\.invalid on My PC\.\nWatching is off/);
  assert.equal(f.run(['watch', '--on']).code, 0);
  assert.match(f.run(['watch', '--status']).out, /Watching is on\.\nNo watcher runs here\. Run: foreman watch/);
  const w = f.start(['watch']);
  await until(() => asks(f).length === 1, 30000);
  await until(() => f.run(['watch', '--status', '--json']).json.watching === true);
  f.run(['watch', '--off']);
  await until(() => /Watching is off/.test(w.out));
  f.add(run());
  await sleep(1500);
  assert.equal(asks(f).length, 1);
  f.run(['watch', '--on']);
  await until(() => asks(f).length === 2, 30000);
});

world('a machine that is not connected says so, and a watcher that lives starts when it is', { connected: false }, async (f) => {
  f.add(run());
  const r = once(f);
  assert.equal(r.json.error, 'This machine is not connected to Metorite. Run: foreman connect');
  assert.match(f.run(['watch', '--status']).out, /^This machine is not connected/);
  saveConnection({ token: f.token, email: ME, machine: MACHINE });
  const w = f.start(['watch']);
  await until(() => asks(f).length === 1, 30000);
  assert.equal(f.run(['disconnect']).code, 0);
  await until(() => /not connected/.test(w.out));
  f.add(run());
  await sleep(1500);
  assert.equal(asks(f).length, 1, 'no token, no start');
  assert.equal(w.out.match(/not connected/g).length, 1);
});
