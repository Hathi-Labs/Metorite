// FORGE-W2 (task 5945): calm failures, the token, and the text of a run.
// A fake Metorite on 127.0.0.1 and a fake claude. No live call.
import assert from 'node:assert/strict';
import path from 'node:path';
import { until, sleep } from './helpers.mjs';
import { answered, asks, ended, filesWith, MACHINE, ME, once, press, run, world } from './forge-helpers.mjs';
import { saveConnection } from '../src/connection.mjs';

// ---- Calm failures ----

world('a 401 says "sign in again" one time, and the watcher does not call at each tick', {}, async (f) => {
  f.set({ status: 401 });
  const w = f.start(['watch']);
  await until(() => /Sign in again/.test(w.out));
  await sleep(2500); // eight ticks
  assert.equal(f.log().match(/Sign in again/g).length, 1);
  assert.equal(f.calls().length, 1);
  // A new sign-in ends the wait at once.
  f.set({ status: 200 });
  saveConnection({ token: f.token, email: ME, machine: MACHINE });
  f.add(run());
  await until(() => asks(f).length === 1, 30000);
  await until(() => /Metorite answers again/.test(f.log())); // the job shows a moment before the line does
});

for (const [name, patch] of [['a 500', { status: 500 }], ['an answer that is not JSON', { raw: '<html>' }], ['a tool error', { toolError: { code: 'busy' } }], ['a body with no result', { raw: '{"result":{}}' }]]) {
  world(`${name} is calm: one line, more tries, and then it works again`, {}, async (f) => {
    f.set(patch);
    const w = f.start(['watch']);
    await until(() => f.calls().length >= 4, 30000);
    assert.equal(f.log().match(/Metorite does not answer/g).length, 1, f.log());
    assert.equal(w.code, null);
    f.set({ status: 200, raw: undefined, toolError: undefined });
    f.add(run());
    await until(() => asks(f).length === 1, 30000);
  });
}

world('one run that Metorite cannot show does not stop the others', {}, async (f) => {
  const bad = f.add(run());
  const good = f.add(run());
  f.set({ detail: { [bad.id]: 'error' } });
  const w = f.start(['watch']);
  await until(() => asks(f).length === 1, 30000);
  assert.equal(asks(f)[0].task, good.task_id);
  await sleep(1500);
  assert.equal(w.out.match(/did not show run/g).length, 1, w.out);
  assert.ok(!/does not answer/.test(w.out));
  f.set({ detail: {} });
  await ended(f); // this folder is no git project, so it holds one job at a time
  w.child.kill(); await w.ended;
  assert.deepEqual(once(f).json.started.map((s) => s.run), [bad.id]);
});

world('a 429 waits for the time that the server names', {}, async (f) => {
  f.set({ status: 429, retryAfter: 4 });
  f.start(['watch']);
  await until(() => f.calls().length === 1);
  await until(() => f.calls().length === 2, 20000);
  const [a, b] = f.calls();
  assert.ok(b.at - a.at >= 3900, String(b.at - a.at));
});

world('a tool error that names a wait is a wait', {}, async (f) => {
  f.set({ toolError: { retry_after: 4 } });
  f.start(['watch']);
  const tools = () => f.calls().filter((c) => c.tool);
  await until(() => tools().length === 2, 20000);
  assert.ok(tools()[1].at - tools()[0].at >= 3900);
});

world('the server is down: one line, and the watcher lives', {}, async (f) => {
  f.server.kill();
  const w = f.start(['watch']);
  await until(() => /does not answer/.test(w.out), 30000);
  await sleep(2000);
  assert.equal(w.code, null);
  assert.equal(f.log().match(/does not answer/g).length, 1);
  const r = once(f);
  assert.equal(r.code, 1);
  assert.equal(r.json.error, 'Metorite does not answer. Foreman tries again by itself.');
});

world('a redirect is not followed', {}, async (f) => {
  for (const status of [301, 302, 307, 308]) {
    f.set({ status });
    const r = once(f);
    assert.equal(r.code, 1);
    assert.match(r.json.error, /another address.*did not follow/);
  }
  assert.ok(f.calls().every((c) => c.path === '/mcp'), 'no call went to the other address');
});

world('a session that the server ended is opened again, and an event stream is read', {}, async (f) => {
  f.set({ session: 1, sse: true });
  const w = f.start(['watch']);
  await until(() => f.calls().filter((c) => c.tool === 'list_agent_runs').length >= 2);
  assert.equal(f.calls().filter((c) => c.method === 'initialize').length, 1, 'one session serves many ticks');
  f.set({ session: 2 });
  f.add(run());
  await until(() => asks(f).length === 1, 30000);
  assert.ok(!/does not answer/.test(w.out));
});

world('all pages of the list count', {}, async (f) => {
  f.set({ paged: true });
  f.add(run({ box: null })); f.add(run());
  assert.equal(once(f).json.started.length, 1);
});

world('a start that fails leaves the press free, and the watcher does not try at each tick', {}, async (f) => {
  f.add(run());
  const w = f.start(['watch']);
  await until(() => asks(f).length === 1, 30000);
  f.run(['disallow', f.work]);
  f.add(run());
  await until(() => /did not start/.test(w.out), 30000);
  await sleep(2000);
  assert.equal(w.out.match(/did not start/g).length, 1, w.out);
  assert.equal(asks(f).length, 1);
  f.run(['allow', f.work]);
  assert.equal(once(f).json.started.length, 1, 'the press was free');
});

// ---- The token and the text of a run ----

world('DONE WHEN 4: a full run leaves the token in its store only, and the watcher only reads', {}, async (f) => {
  const leak = { METORITE_BOX_TOKEN: f.token, SOME_OTHER_NAME: `Bearer ${f.token}` }; // another program left it in the environment
  const said = [];
  const w = f.start(['watch'], { env: leak });
  f.add(run());
  f.add(answered());
  await until(() => f.records().length === 2, 60000);
  await ended(f);
  f.set({ status: 401 });
  await until(() => /Sign in again/.test(w.out), 20000);
  for (const args of [['watch', '--status'], ['watch', '--once'], ['jobs', '--all', '--json'], ['read', asks(f)[0].id], ['agents', '--json'], ['connect'], ['connect', f.token], [f.token], ['read', f.token], ['start', '--agent', f.token, '--folder', f.work, '--job', 'x']]) {
    const r = f.run(args);
    said.push(r.out, r.err);
  }
  const rec = f.records().filter((x) => x.env); // `foreman agents` asked the fake codex too
  assert.deepEqual(rec.map((x) => [x.status, x.refused]), [[200, false], [200, false]], 'each session had the token, so the search below can find it');
  for (const x of rec) {
    assert.ok(!JSON.stringify(x.argv).includes('mbt_'), 'no argument');
    assert.ok(!JSON.stringify(x.env).includes(f.token), 'no environment value');
    assert.ok(!x.prompt.includes('mbt_'), 'no prompt');
  }
  assert.ok(!`${said.join('\n')}${w.out}`.includes(f.token), 'no output');
  const where = filesWith(f.root, f.token);
  assert.deepEqual(where, process.platform === 'win32' ? [] : [path.join('home', 'connection.json')], 'no file but its store');
  // The watcher wrote nothing to Metorite.
  const watcher = f.calls().filter((c) => !c.agent);
  assert.ok(watcher.length > 5);
  assert.deepEqual([...new Set(watcher.map((c) => c.tool).filter(Boolean))].sort(), ['get_agent_run', 'list_agent_runs', 'whoami']);
  assert.deepEqual([...new Set(watcher.map((c) => c.method))].sort(), ['initialize', 'notifications/initialized', 'tools/call']);
});

world('start and tell give no token of another program to a job', {}, async (f) => {
  const leak = { METORITE_BOX_TOKEN: f.token, OTHER: `x ${f.token} y` };
  const r = f.run(['start', '--agent', 'claude', '--folder', f.work, '--job', 'hi', '--json'], { env: leak });
  await until(() => f.run(['read', r.json.id, '--json']).json.job.status === 'done');
  assert.equal(f.run(['tell', r.json.id, 'more'], { env: leak }).code, 0);
  await until(() => f.records().length === 2);
  for (const x of f.records()) {
    assert.ok(!JSON.stringify(x.env).includes(f.token));
    assert.ok(x.env.FOREMAN_HOME, 'the rest is there');
  }
});

world('the text of a run never reaches an argument, the prompt, a log or a file', {}, async (f) => {
  const evil = 'EVILTEXT --yolo $(calc) `calc` & calc';
  const u = { untrusted_text: evil };
  f.add(run({ agent_label: u, agent_host: u, agent_model: u, external_link: `https://x.invalid/${evil}`, latest_line: { body: u }, open_question: { body: u } }), [press({ body: u, labels: [u], id: evil })]);
  f.set({ noFilter: true });
  f.add(run({ box: u })); f.add(run({ id: evil })); f.add(run(), [press({ member: evil, body: u })]);
  const w = f.start(['watch']);
  await until(() => f.records().length === 1, 30000);
  await ended(f);
  const [rec] = f.records();
  assert.ok(!JSON.stringify([rec.argv, rec.prompt]).includes('EVILTEXT'));
  assert.ok(!w.out.includes('EVILTEXT'));
  assert.deepEqual(filesWith(f.root, 'EVILTEXT'), []);
  assert.equal(rec.prompt.match(/[0-9a-f]{8}-[0-9a-f-]{27}/g).length, 2, 'two ids and no other');
});
