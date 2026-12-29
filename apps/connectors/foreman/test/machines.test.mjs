// FORGE-W12 (task 6204): the Machines view of the screen, the one read of the map, and the four fixes of task 6153.
import test from 'node:test';
import assert from 'node:assert/strict';
import crypto from 'node:crypto';
import fs from 'node:fs';
import http from 'node:http';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { sandbox } from './helpers.mjs';
import { maskAddress, maskDeep, plain, relTime } from '../src/screen/words.mjs';
import { buildView, createFeed, stateWords } from '../src/screen/machines.mjs';
import { startScreen } from '../src/screen/server.mjs';
import { forgetAccount } from '../src/screen/account.mjs';
import { saveConnection, appTaskUrl } from '../src/connection.mjs';
import { MetoriteError, createMapReader } from '../src/metorite.mjs';
import { appStatus, browser, installApp, uninstallApp } from '../src/screen/desktop.mjs';
import { ENTRY_QUESTION, LOGIN_QUESTION, offerApp } from '../src/screen/offer.mjs';

const here = path.dirname(fileURLToPath(import.meta.url));
const fx = JSON.parse(fs.readFileSync(path.join(here, 'fixtures', 'machines-map.json'), 'utf8'));
const answer = () => structuredClone({ map: fx.map, machines: fx.machines });
const NOW = Date.parse(fx.anchor);
const TOKEN = 'mbt_' + 'A'.repeat(43);
const local = (o = {}) => ({ account: { found: true, signedIn: 'yes', name: 'a...@example.com', plan: 'Max 20x', usage: { weekly: { percent: 56, resetsAt: new Date(NOW + 6 * 86400000).toISOString() } } }, maxRunning: 4, running: 1, noTask: 1, ...o });
const view = (a = answer(), l = local()) => buildView(a, { machine: 'dev-pc', email: 'alice@example.com' }, l, NOW);

// ---- The one helper for short dates, and the clean text ----

test('relTime: the past is short and relative, the future is a date, a bad value is null', () => {
  const at = (s) => NOW - s * 1000;
  assert.equal(relTime(at(5), NOW), 'just now');
  assert.equal(relTime(at(6 * 60), NOW), '6 min');
  assert.equal(relTime(at(120), NOW, { ago: true }), '2 min ago');
  assert.equal(relTime(at(3 * 3600), NOW), '3 h');
  assert.equal(relTime(at(3 * 86400), NOW, { ago: true }), '3 d ago');
  const future = relTime(new Date(2026, 11, 18, 12).toISOString(), Date.UTC(2026, 11, 12), {});
  assert.equal(future, '18 Dec');
  assert.equal(relTime('not a time', NOW), null);
  assert.equal(relTime(undefined, NOW), null);
  assert.equal(relTime(null, NOW), null);
});

test('plain and maskAddress: no full address, no control character, a cap, no HTML meaning', () => {
  assert.equal(maskAddress('alice@example.com'), 'a...@example.com');
  assert.equal(maskAddress('Max for alice@example.com and bob@x.io.'), 'Max for a...@example.com and b...@x.io.');
  assert.equal(plain({ untrusted_text: 'carol@example.com' }), 'c...@example.com');
  assert.equal(plain('a\u0000b‮\nc'), 'a b c');
  assert.equal(plain('x'.repeat(500), 20).length, 20);
  assert.equal(plain(42), '');
  assert.equal(plain(null), '');
  assert.equal(plain('<img src=x onerror=alert(1)>'), '<img src=x onerror=alert(1)>', 'text stays text: the page writes it with textContent');
});

test('stateWords: each state in words, and the limit', () => {
  assert.deepEqual(stateWords('working'), { text: 'Working', tone: 'ok' });
  assert.deepEqual(stateWords('waiting', 'ci'), { text: 'Waits on CI', tone: 'wait' });
  assert.deepEqual(stateWords('awaiting'), { text: 'Asks you', tone: 'ask' });
  assert.equal(stateWords('completed').text, 'Done');
  assert.equal(stateWords('usage_limit').text, 'Stopped at the limit');
  assert.equal(stateWords('stale', '', true).text, 'Stopped at the limit');
  assert.equal(stateWords('stale', '', false).text, 'Quiet');
  assert.equal(stateWords('some_new_state').text, 'Some new state', 'an unknown word still reads as words');
});

// ---- The view ----

test('the top line: where the orchestrator is, and who asks you, with the Answer link', () => {
  const v = view();
  assert.equal(v.top.lead, 'metorite-78 on This PC leads 2 agents');
  assert.equal(v.top.asksText, '1 agent waits for your answer');
  assert.equal(v.top.answerUrl, `https://app.metorite.com/projects?task=${fx.map.runs[1].task_id}`);
});

test('one group for each machine: This PC first, the kind, the account, the memory, the room', () => {
  const v = view();
  assert.deepEqual(v.groups.map((g) => g.name), ['This PC', 'aroh-dev-1', 'metorite-home', 'Unknown machine']);
  const [pc, cloud, home, unknown] = v.groups;
  assert.equal(pc.kind, 'your PC'); assert.equal(cloud.kind, 'cloud server'); assert.equal(home.kind, 'home server');
  assert.equal(pc.here, true);
  assert.equal(pc.memory, '24 of 68 GB free');
  assert.equal(pc.room, 'Room for 3 more jobs');
  assert.equal(home.room, 'Room for 1 more job');
  assert.equal(pc.account.name, 'a...@example.com');
  assert.equal(pc.account.percent, 56);
  assert.equal(cloud.account.name, 'b...@example.com');
  assert.equal(cloud.account.percent, 61);
  assert.equal(cloud.account.resets, '15 Dec');
  assert.equal(unknown.kind, '');
});

test('one row for each session: name, role, task, state in words, age, leads and led by', () => {
  const [pc, cloud, home] = view().groups;
  const lead = pc.sessions[0];
  assert.equal(lead.name, 'metorite-78'); assert.equal(lead.role, 'Orchestrator'); assert.equal(lead.orchestrator, true);
  assert.equal(lead.number, 5929); assert.equal(lead.title, 'Metorite Forge: one session runs many coding agents');
  assert.equal(lead.leads, 'Leads 2 agents, on aroh-dev-1 and metorite-home');
  assert.equal(lead.ledBy, null);
  assert.match(lead.taskUrl, /^https:\/\/app\.metorite\.com\/projects\?task=[0-9a-f-]{36}$/);
  const [asks, forge, ishaan] = cloud.sessions;
  assert.deepEqual([asks.name, asks.state, asks.tone], ['gcp-askcard', 'Asks you', 'ask'], 'the one that asks you is first');
  assert.deepEqual([forge.name, forge.state, forge.age, forge.ledBy], ['gcp-forge', 'Waits on CI', '6 min', 'Led by metorite-78 on This PC']);
  assert.equal(ishaan.person, 'i...@example.com', 'a person other than the viewer, masked');
  assert.equal(asks.person, null, 'the own sessions show no person');
  const done = home.sessions.find((r) => r.name === 'Ask an agent');
  assert.deepEqual([done.state, done.age], ['Done', '2 min ago']);
  assert.equal(done.role, null);
});

test('no full address anywhere in the view, and no line or graph key', () => {
  const text = JSON.stringify(view());
  assert.doesNotMatch(text, /\w\w@/);
  assert.match(text, /a\.\.\.@example\.com/);
  for (const k of ['lines', 'edges', 'graph', 'handoffs', 'children']) assert.ok(!(k in view()), k);
});

test('sessions of this PC with no task show as one quiet line, from the jobs of the Foreman itself', () => {
  const [pc] = view().groups;
  assert.equal(pc.noTask, '1 session on this PC has no task');
  assert.equal(view(answer(), local({ noTask: 2 })).groups[0].noTask, '2 sessions on this PC have no task');
  assert.equal(view(answer(), local({ noTask: 0 })).groups[0].noTask, null);
  assert.equal(view().groups[1].noTask, null, 'only This PC has the line');
});

test('defensive: an unknown key is ignored, a missing key is blank, a bad value is dropped', () => {
  const a = answer();
  a.map.sessions[1].surprise = { deep: ['x'] };
  delete a.map.sessions[1].host_kind;
  delete a.map.runs[1].title;
  a.map.sessions.push(null, 'text', { id: 'not-a-node' }, { id: '2'.repeat(24) });
  a.map.runs.push(7, { session_id: '2'.repeat(24), task_id: 'javascript:alert(1)', task_number: 'x', title: '<b>bold</b>\u0007', state: 42 });
  a.map.lines.push({ from: 'z', to: 'a'.repeat(24) }, { from: 'a'.repeat(24), to: 'a'.repeat(24) });
  const v = view(a);
  const cloud = v.groups.find((g) => g.name === 'aroh-dev-1');
  assert.equal(cloud.sessions.find((r) => r.name === 'gcp-askcard').title, '');
  const bare = v.groups.find((g) => g.name === 'Unknown machine').sessions.find((r) => r.id === '2'.repeat(24));
  assert.equal(bare.taskUrl, null, 'a task id that is no UUID makes no link');
  assert.equal(bare.title, '<b>bold</b>');
  assert.equal(bare.number, null);
  assert.equal(bare.name, 'Unnamed session');
  assert.doesNotThrow(() => buildView({ map: null, machines: null }, { machine: 'dev-pc', email: 'a@b.co' }, local(), NOW));
  assert.deepEqual(buildView({ map: null, machines: null }, { machine: 'dev-pc', email: 'a@b.co' }, local(), NOW).groups.map((g) => g.name), ['This PC']);
});

test('a link is built from the app address and a checked UUID, never from data of the map', () => {
  assert.equal(appTaskUrl('00000000-0000-4000-8000-000000000001'), 'https://app.metorite.com/projects?task=00000000-0000-4000-8000-000000000001');
  for (const bad of ['https://evil.example/x', '../x', 'javascript:alert(1)', '', null, 7, '00000000-0000-4000-8000-00000000000g']) assert.equal(appTaskUrl(bad), null, String(bad));
  const a = answer();
  a.map.runs[1].link = 'https://evil.example/'; a.map.runs[1].url = 'https://evil.example/';
  assert.doesNotMatch(JSON.stringify(view(a)), /evil/);
});

test('a machine that does not report is marked, and a limit of its account shows', () => {
  const a = answer();
  a.machines.machines[1].offline = true;
  a.machines.machines[2].quota_state = 'limited';
  a.machines.machines[2].limits = [{ kind: 'subscription', since: new Date(NOW - 600000).toISOString(), resets_at: new Date(NOW + 3 * 3600000).toISOString() }];
  const v = view(a);
  assert.match(v.groups[1].offline, /^Not reporting, last seen 1 min ago$/);
  assert.match(v.groups[2].account.state, /^Limit reached, resets \d+ [A-Z][a-z]{2}$/);
});

test('the view caps what it shows: 40 machines, 60 sessions for each', () => {
  const a = answer();
  a.map.sessions = [];
  for (let i = 0; i < 70; i++) a.map.sessions.push({ ...fx.map.sessions[1], id: i.toString(16).padStart(24, '0'), host: `host-${i}`, name: `s${i}` });
  const v = view(a);
  assert.equal(v.groups.length, 40);
  assert.equal(v.hiddenGroups, 31);
  const b = answer(); b.map.sessions = Array.from({ length: 80 }, (_, i) => ({ ...fx.map.sessions[1], id: i.toString(16).padStart(24, '0') }));
  const g = view(b).groups.find((x) => x.name === 'aroh-dev-1');
  assert.equal(g.sessions.length, 60); assert.equal(g.hidden, 20);
});

// ---- The feed: one read, a cache, and an age ----

test('the feed: one read in 15 seconds, the answer is old after 2 minutes, never shown as live', async () => {
  let t = NOW; let calls = 0; let mode = 'ok';
  const feed = createFeed({ now: () => t, read: async () => { calls += 1; if (mode === 'down') throw new MetoriteError('down'); if (mode === 'dark') throw new MetoriteError('notyet'); return answer(); } });
  const h = { machine: 'dev-pc', email: 'alice@example.com' };
  const settle = () => new Promise((r) => setImmediate(r));
  assert.equal(feed.snapshot(h, local()).status, 'loading');
  await settle();
  assert.equal(calls, 1);
  let s = feed.snapshot(h, local());
  assert.equal(s.status, 'ok'); assert.equal(s.updated, 'Updated just now'); assert.ok(s.view);
  for (let i = 0; i < 5; i++) { t += 2000; feed.snapshot(h, local()); await settle(); }
  assert.equal(calls, 1, 'the page asks each 5 seconds, and Metorite sees no second read');
  mode = 'down';
  t += 16000; feed.snapshot(h, local()); await settle();
  assert.equal(calls, 2, 'one read after 15 seconds');
  s = feed.snapshot(h, local());
  assert.equal(s.status, 'ok', 'a recent answer is still live, after a failed read');
  t += 110000; feed.snapshot(h, local()); await settle();
  s = feed.snapshot(h, local());
  assert.equal(s.status, 'old');
  assert.match(s.message, /Metorite does not answer\..* This list is old\.$/);
  assert.match(s.updated, /^Updated 2 min ago$/);
  mode = 'dark';
  t += 16000; feed.snapshot(h, local()); await settle();
  s = feed.snapshot(h, local());
  assert.deepEqual([s.status, s.message, s.view], ['notyet', 'Metorite does not show other machines yet.', null]);
});

test('the feed: not connected makes no read, and a bad list shows one calm sentence', async () => {
  let calls = 0;
  const feed = createFeed({ read: async () => { calls += 1; return answer(); } });
  const s = feed.snapshot(null, local());
  assert.equal(s.status, 'notconnected'); assert.match(s.message, /foreman connect/);
  await new Promise((r) => setImmediate(r));
  assert.equal(calls, 0);
  const odd = createFeed({ read: async () => ({ map: { sessions: [{ id: 'a'.repeat(24), host: 'x' }], runs: { not: 'a list' } }, machines: 5 }) });
  odd.snapshot({ machine: 'dev-pc', email: '' }, local()); await new Promise((r) => setImmediate(r));
  const o = odd.snapshot({ machine: 'dev-pc', email: '' }, local());
  assert.equal(o.status, 'ok'); assert.equal(o.view.groups.length, 2);
  const boom = createFeed({ read: async () => { throw new Error('a secret text: mbt_xxxxxxxx'); } });
  boom.snapshot({ machine: 'dev-pc', email: '' }, local()); await new Promise((r) => setImmediate(r));
  assert.doesNotMatch(JSON.stringify(boom.snapshot({ machine: 'dev-pc', email: '' }, local())), /secret|mbt_/, 'no text of an error reaches the page');
});

// ---- The one read of Metorite: GET /foreman/map, through the one network function ----

/** A fake Metorite on loopback that serves GET /foreman/map. */
async function fakeMetorite(handler) {
  const calls = [];
  const server = http.createServer((req, res) => {
    calls.push({ method: req.method, url: req.url, auth: req.headers.authorization });
    handler(req, res);
  });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  const port = server.address().port;
  const keep = { ...process.env };
  process.env.FOREMAN_TEST = '1'; process.env.FOREMAN_METORITE_URL = `http://127.0.0.1:${port}/mcp`;
  return { calls, close: async () => { Object.assign(process.env, keep); if (keep.FOREMAN_METORITE_URL === undefined) delete process.env.FOREMAN_METORITE_URL; await new Promise((r) => { server.close(r); server.closeAllConnections?.(); }); } };
}

test('createMapReader: one GET with the own token, the answer is {map, machines}', async () => {
  const f = await fakeMetorite((req, res) => { res.writeHead(200, { 'content-type': 'application/json' }); res.end(JSON.stringify({ map: fx.map, machines: fx.machines, extra: 1 })); });
  try {
    const got = await createMapReader(TOKEN).read();
    assert.deepEqual(Object.keys(got), ['map', 'machines']);
    assert.equal(got.map.sessions.length, fx.map.sessions.length);
    assert.deepEqual(f.calls.map((c) => [c.method, c.url, c.auth]), [['GET', '/foreman/map', `Bearer ${TOKEN}`]]);
  } finally { await f.close(); }
});

test('createMapReader: 404 reads notyet, 401 signin, 500 down, a redirect is not followed, bad JSON is down', async () => {
  for (const [status, kind, body, headers] of [[404, 'notyet', '{}', {}], [401, 'signin', '{}', {}], [403, 'refused', '{}', {}], [500, 'down', '{}', {}], [302, 'redirect', '', { location: '/evil' }], [200, 'down', 'not json', {}], [200, 'down', '[1]', {}]]) {
    const f = await fakeMetorite((req, res) => { res.writeHead(status, { 'content-type': 'application/json', ...headers }); res.end(body); });
    try {
      await assert.rejects(createMapReader(TOKEN).read(), (e) => e instanceof MetoriteError && e.kind === kind, `${status}`);
      assert.equal(f.calls.length, 1, 'no redirect is followed');
    } finally { await f.close(); }
  }
  assert.throws(() => createMapReader('nope'), MetoriteError);
  assert.equal(new MetoriteError('notyet').message, 'Metorite does not show other machines yet.');
});

// ---- The server: state, injected reader, the bare page ----

async function withScreen(body, { mapReader, connect = true, addons = [] } = {}) {
  const sb = sandbox();
  const keep = { ...process.env };
  Object.assign(process.env, sb.env);
  forgetAccount();
  if (connect) saveConnection({ token: TOKEN, email: 'alice@example.com', machine: 'dev-pc' });
  const s = await startScreen({ port: 0, addons, mapReader });
  const raw = (p, { method = 'GET', headers = {} } = {}) => new Promise((resolve, reject) => {
    const r = http.request({ host: '127.0.0.1', port: s.port, path: p, method, headers: { host: `127.0.0.1:${s.port}`, ...headers } }, (res) => {
      let t = ''; res.on('data', (d) => { t += d; }); res.on('end', () => resolve({ status: res.statusCode, headers: res.headers, text: t }));
    });
    r.on('error', reject); r.end();
  });
  const cookie = String((await raw(`/?c=${s.newCode()}`)).headers['set-cookie'] || '').split(';')[0];
  const state = async () => JSON.parse((await raw('/api/state', { headers: { cookie } })).text);
  try { await body({ sb, s, raw, state, cookie }); } finally { await s.close(); for (const k of Object.keys(process.env)) if (!(k in keep)) delete process.env[k]; Object.assign(process.env, keep); forgetAccount(); sb.cleanup(); }
}

test('the screen serves the machines through an injected reader, with one read for many polls', { timeout: 60000 }, () => {
  let calls = 0;
  return withScreen(async ({ state }) => {
    const first = await state();
    assert.equal(first.machines.status, 'loading');
    await new Promise((r) => setTimeout(r, 100));
    for (let i = 0; i < 4; i++) { const st = await state(); assert.equal(st.machines.status, 'ok'); }
    assert.equal(calls, 1);
    const st = await state();
    assert.equal(st.machines.view.top.lead, 'metorite-78 on This PC leads 2 agents');
    assert.equal(st.machines.mapUrl, 'https://app.metorite.com/agents');
    assert.equal(st.metorite.email, 'a...@example.com', 'the screen shows no full address');
    assert.doesNotMatch(JSON.stringify(st), /alice@|mbt_|AAAAAAAAAA/);
  }, { mapReader: async () => { calls += 1; return answer(); } });
});

test('dark read, no sign-in, a failed call: one calm line, and the rest of the screen works', { timeout: 60000 }, async () => {
  await withScreen(async ({ state }) => {
    await state(); await new Promise((r) => setTimeout(r, 100));
    const st = await state();
    assert.deepEqual([st.machines.status, st.machines.message], ['notyet', 'Metorite does not show other machines yet.']);
    assert.equal(st.folders.length, 1, 'the This PC tab still has its data');
  }, { mapReader: async () => { throw new MetoriteError('notyet'); } });
  await withScreen(async ({ state }) => {
    const st = await state();
    assert.equal(st.machines.status, 'notconnected');
    assert.match(st.machines.message, /not connected to Metorite/);
  }, { connect: false, mapReader: async () => assert.fail('no read when not connected') });
  await withScreen(async ({ state }) => {
    await state(); await new Promise((r) => setTimeout(r, 100));
    const st = await state();
    assert.deepEqual([st.machines.status, st.machines.message], ['error', 'Metorite does not answer. Foreman tries again by itself.']);
  }, { mapReader: async () => { throw new MetoriteError('down'); } });
});

test('the bare address: a small page in the one look, status 403, the cookie guard as before', { timeout: 60000 }, () => withScreen(async ({ s, raw }) => {
  const r = await raw('/');
  assert.equal(r.status, 403);
  assert.match(r.headers['content-type'], /^text\/html/);
  assert.match(r.text, /Open Metorite Foreman from the Start menu or the desktop, or run <code>foreman open<\/code> in a terminal\./);
  assert.match(r.text, /--primary/, 'the tokens of the one look');
  // The one change of the CSP: a hash of the one inline stylesheet. Nothing else loads.
  const css = /<style>([\s\S]*)<\/style>/.exec(r.text)[1];
  const hash = crypto.createHash('sha256').update(css).digest('base64');
  assert.equal(r.headers['content-security-policy'], `default-src 'none'; style-src 'sha256-${hash}'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'`);
  assert.doesNotMatch(r.text, /<script|<link|src=|href=/);
  // The guard is as before: Host and Origin first, and no cookie means no file and no data.
  assert.equal((await raw('/', { headers: { host: 'evil.example' } })).text, 'Refused.');
  assert.equal((await raw('/', { headers: { origin: 'http://evil.example' } })).text, 'Refused.');
  assert.equal((await raw('/', { headers: { 'sec-fetch-site': 'cross-site' } })).text, 'Refused.');
  for (const p of ['/screen.css', '/screen.js', '/api/state']) { const x = await raw(p); assert.equal(x.status, 403, p); assert.doesNotMatch(x.text, /<html|--primary/, p); }
  assert.equal((await raw('/?c=wrong')).status, 403);
  void s;
}));

test('the page of the screen holds no way to run a value as HTML, and no address of another site', () => {
  const js = fs.readFileSync(path.join(here, '..', 'src', 'screen', 'web', 'screen.js'), 'utf8');
  assert.doesNotMatch(js, /innerHTML|outerHTML|insertAdjacentHTML|document\.write|eval\(|new Function/);
  assert.match(js, /protocol === 'https:'/);
});

// ---- The four fixes of task 6153 ----

test('fix a: --help and -h print the help, also on a PC with a screen, and start nothing', { timeout: 60000 }, () => {
  const sb = sandbox({ extraEnv: { FOREMAN_SCREEN: '1', FOREMAN_NO_BROWSER: '1', FOREMAN_SCREEN_PORT: String(29100 + (process.pid % 500)) } });
  try {
    for (const flag of ['--help', '-h', 'help']) {
      const r = sb.run([flag]);
      assert.equal(r.code, 0, flag);
      assert.match(r.out, /foreman watch \[--once\]/, flag);
      assert.match(r.out, /foreman help \| --help \| -h/, flag);
    }
    assert.equal(fs.existsSync(path.join(sb.home, 'screen.json')), false, 'no screen started');
  } finally { sb.run(['screen', '--stop']); sb.cleanup(); }
});

/** A fake home for the entry files, and the context that installApp takes. */
function fakeDesk(platform = 'linux') {
  const home = fs.mkdtempSync(path.join(os.tmpdir(), 'foreman-offer-'));
  fs.mkdirSync(path.join(home, 'Desktop'));
  const ctx = { platform, home, env: { APPDATA: path.join(home, 'AppData'), USERPROFILE: home }, node: '/opt/node', foreman: '/opt/foreman.mjs', run: (cmd, args, env) => { if (env && env.FM_LNK) fs.writeFileSync(env.FM_LNK, ''); return { status: 0 }; } };
  return { home, ctx, done: () => fs.rmSync(home, { recursive: true, force: true }) };
}

for (const platform of ['linux', 'darwin', 'win32']) {
  test(`fix c: the entry and the start at sign-in are two steps on ${platform}`, () => {
    const d = fakeDesk(platform);
    try {
      installApp({ ...d.ctx, part: 'entry' });
      assert.deepEqual([appStatus(d.ctx).entry, appStatus(d.ctx).login], [true, false]);
      installApp({ ...d.ctx, part: 'login' });
      assert.deepEqual([appStatus(d.ctx).entry, appStatus(d.ctx).login], [true, true]);
      uninstallApp(d.ctx);
      assert.deepEqual([appStatus(d.ctx).entry, appStatus(d.ctx).login], [false, false]);
      const both = installApp(d.ctx); // as `foreman app install`: both
      assert.deepEqual([appStatus(d.ctx).entry, appStatus(d.ctx).login], [true, true]);
      const all = both.files.map((f) => fs.readFileSync(f, f.endsWith('.vbs') ? 'utf16le' : 'utf8')).join('\n');
      assert.match(all, /open --app/, 'the entry asks for the app window');
    } finally { d.done(); }
  });
}

test('fix c: the offer asks once, the sign-in start is a separate yes, and a no is kept', async () => {
  const sb = sandbox(); const keep = process.env.FOREMAN_HOME; process.env.FOREMAN_HOME = sb.home;
  const d = fakeDesk();
  const asked = []; const said = [];
  const ask = (answers) => async (q) => { asked.push(q); return answers.shift() ?? ''; };
  const run = (answers, o = {}) => offerApp({ tty: true, screen: true, ctx: d.ctx, ask: ask(answers), say: (t) => said.push(t), ...o });
  try {
    // Never on a server, with --json, or with no terminal.
    assert.equal(await run(['y'], { screen: false }), 'skipped');
    assert.equal(await run(['y'], { json: true }), 'skipped');
    assert.equal(await run(['y'], { tty: false }), 'skipped');
    assert.deepEqual(asked, []);
    assert.equal(appStatus(d.ctx).installed, false);
    // A no is kept, so the question comes once.
    assert.equal(await run(['n']), 'asked');
    assert.deepEqual(asked, [ENTRY_QUESTION]);
    assert.equal(await run(['y']), 'skipped');
    assert.equal(asked.length, 1);
    assert.equal(JSON.parse(fs.readFileSync(path.join(sb.home, 'app-offer.json'), 'utf8')).entry, 'no');
    // After a reset, a yes to the entry and a no to the start at sign-in.
    fs.rmSync(path.join(sb.home, 'app-offer.json'));
    asked.length = 0;
    assert.equal(await run(['yes', '']), 'asked');
    assert.deepEqual(asked, [ENTRY_QUESTION, LOGIN_QUESTION]);
    assert.deepEqual([appStatus(d.ctx).entry, appStatus(d.ctx).login], [true, false], 'the entry only');
    assert.equal(JSON.parse(fs.readFileSync(path.join(sb.home, 'app-offer.json'), 'utf8')).login, 'no');
    // With the entry in place, nothing is asked.
    asked.length = 0;
    assert.equal(await run(['y', 'y']), 'skipped');
    assert.deepEqual(asked, []);
    // A yes to the second question sets up the start at sign-in.
    uninstallApp(d.ctx); fs.rmSync(path.join(sb.home, 'app-offer.json'));
    assert.equal(await run(['y', 'Y']), 'asked');
    assert.deepEqual([appStatus(d.ctx).entry, appStatus(d.ctx).login], [true, true]);
    assert.ok(said.some((t) => /Start menu and the desktop/.test(t)));
  } finally { if (keep === undefined) delete process.env.FOREMAN_HOME; else process.env.FOREMAN_HOME = keep; d.done(); sb.cleanup(); }
});

test('fix c: foreman open with --json or with no terminal never asks', { timeout: 60000 }, () => {
  const sb = sandbox({ extraEnv: { FOREMAN_SCREEN: '1', FOREMAN_NO_BROWSER: '1', FOREMAN_SCREEN_PORT: String(29700 + (process.pid % 200)) } });
  try {
    const r = sb.run(['open', '--json'], { input: 'y\n' });
    assert.equal(r.code, 0, r.out + r.err);
    assert.doesNotMatch(r.out + r.err, /Start menu/);
    assert.equal(fs.existsSync(path.join(sb.home, 'app-offer.json')), false);
    const plain = sb.run(['open'], { input: 'y\n' }); // stdin is a pipe, not a terminal
    assert.doesNotMatch(plain.out + plain.err, /\(y\/N\)/);
  } finally { sb.run(['screen', '--stop']); sb.cleanup(); }
});

test('fix d: the page opens in the DEFAULT browser, and only the desktop entry asks for an app window', () => {
  const bin = fs.mkdtempSync(path.join(os.tmpdir(), 'foreman-bin-'));
  fs.writeFileSync(path.join(bin, 'google-chrome'), '');
  const t = 'http://127.0.0.1:47821/?c=x';
  try {
    assert.deepEqual(browser({ platform: 'linux', env: { PATH: bin } }, t, false), { cmd: 'xdg-open', args: [t] });
    assert.deepEqual(browser({ platform: 'linux', env: { PATH: bin } }, t, true), { cmd: path.join(bin, 'google-chrome'), args: ['--app=' + t] });
    assert.deepEqual(browser({ platform: 'darwin', env: {} }, t, false), { cmd: 'open', args: [t] });
    assert.deepEqual(browser({ platform: 'win32', env: { ProgramFiles: bin } }, t, false), { cmd: 'cmd.exe', args: ['/c', 'start', '', t] });
    assert.equal(browser({ platform: 'linux', env: { PATH: '' } }, t, true).cmd, 'xdg-open', 'no window program: the default browser');
  } finally { fs.rmSync(bin, { recursive: true, force: true }); }
});

test('fix d: the entry files run "open --app", and the one-time code flow is unchanged', () => {
  const d = fakeDesk('linux');
  try {
    installApp(d.ctx);
    const entry = fs.readFileSync(path.join(d.home, '.local', 'share', 'applications', 'metorite-foreman.desktop'), 'utf8');
    assert.match(entry, /Exec=.* open --app$/m);
    const auto = fs.readFileSync(path.join(d.home, '.config', 'autostart', 'metorite-foreman.desktop'), 'utf8');
    assert.match(auto, /Exec=.* screen$/m);
    const src = fs.readFileSync(path.join(here, '..', 'src', 'screen', 'desktop.mjs'), 'utf8');
    assert.match(src, /const code = await launchCode\(up\);/);
    assert.match(src, /\$\{url\(\)\}\?c=\$\{code\}/);
  } finally { d.done(); }
});

// ---- Review round: identity of a machine, cost, the sign-in of the cache, the mask ----

const sess = (id, name, host, person, extra = {}) => ({ id: id.repeat(24).slice(0, 24), person, name, state: 'working', last_at: new Date(NOW - 60000).toISOString(), role: null, host, host_kind: 'computer', ...extra });
const rec = (label, member, free, extra = {}) => ({ host_label: label, member, offline: false, mem_free_mb: free, mem_total_mb: free * 2, room_for: 9, accounts: [{ id: `acct-${member}`, live: true, plan: 'Max', weekly_pct: 99 }], ...extra });

test('P1-1: a machine of another member with the same name is not This PC, and shows nothing of This PC', () => {
  const a = { map: { sessions: [sess('1', 'mine', 'laptop', 'alice@example.com'), sess('2', 'theirs', 'LAPTOP', 'bob@example.com')], runs: [], lines: [] }, machines: { machines: [rec('laptop', 'bob@example.com', 1024)] } };
  const v = buildView(a, { machine: 'laptop', email: 'Alice@Example.com' }, local({ noTask: 0 }), NOW);
  assert.deepEqual(v.groups.map((g) => [g.name, g.here]), [['This PC', true], ['LAPTOP', false]]);
  const [pc, other] = v.groups;
  assert.equal(pc.sessions.length, 1); assert.equal(pc.sessions[0].name, 'mine');
  assert.notEqual(pc.memory, '1 of 2 GB free', 'the record of the other member does not replace the memory of this PC');
  assert.equal(pc.room, 'Room for 3 more jobs', 'the room comes from the own jobs, not from the other record');
  assert.equal(pc.account.name, 'a...@example.com');
  assert.notEqual(pc.account.percent, 99);
  assert.equal(other.sessions[0].name, 'theirs');
  assert.equal(other.memory, '1 of 2 GB free', 'a record belongs to the group of its member');
  assert.equal(JSON.stringify(v).includes('Alice'), false);
  // With no record at all, the other group shows no memory and no local value.
  const b = { ...a, machines: { machines: [] } };
  const w = buildView(b, { machine: 'laptop', email: 'alice@example.com' }, local(), NOW);
  assert.deepEqual([w.groups[1].memory, w.groups[1].room, w.groups[1].here], [null, null, false]);
  assert.equal(w.top.lead, null);
});

test('P1-1: a record of the own member attaches to This PC, and the own sessions of a person with another case', () => {
  const a = { map: { sessions: [sess('1', 'mine', 'Laptop', 'ALICE@example.com')], runs: [], lines: [] }, machines: { machines: [rec('LAPTOP', 'alice@example.com', 4096, { room_for: 2 })] } };
  const [pc] = buildView(a, { machine: 'laptop', email: 'alice@example.com' }, local(), NOW).groups;
  assert.deepEqual([pc.name, pc.memory, pc.room], ['This PC', '4 of 8 GB free', 'Room for 2 more jobs']);
});

test('P1-1: two members whose machines have the same name never merge into one record', () => {
  const a = { map: { sessions: [sess('1', 'carol-s', 'laptop', 'carol@example.com'), sess('2', 'dan-s', 'LAPTOP', 'dan@example.com')], runs: [], lines: [] },
    machines: { machines: [rec('laptop', 'carol@example.com', 1024), rec('laptop', 'dan@example.com', 4096)] } };
  const v = buildView(a, { machine: 'my-pc', email: 'alice@example.com' }, local(), NOW);
  const others = v.groups.filter((g) => !g.here);
  assert.equal(others.length, 2, 'two groups');
  const byName = Object.fromEntries(others.map((g) => [g.sessions[0].name, g]));
  assert.equal(byName['carol-s'].memory, '1 of 2 GB free');
  assert.equal(byName['dan-s'].memory, '4 of 8 GB free');
  assert.doesNotMatch(JSON.stringify(v), /\w\w@/);
});

test('P1-2: 3000 machine rows and 300 sessions build fast, and a 60000-row body is cut', () => {
  const sessions = Array.from({ length: 300 }, (_, i) => sess(i.toString(16).padStart(2, '0'), `s${i}`, `host-${i}`, 'alice@example.com'));
  const machines = Array.from({ length: 3000 }, (_, i) => rec(`host-${i}`, 'alice@example.com', 1024));
  let t0 = Date.now();
  const v = buildView({ map: { sessions, runs: [], lines: [] }, machines: { machines } }, { machine: 'my-pc', email: 'alice@example.com' }, local(), NOW);
  assert.ok(Date.now() - t0 < 1500, `took ${Date.now() - t0} ms`);
  assert.equal(v.groups.length, 40);
  const huge = Array.from({ length: 60000 }, (_, i) => ({ host_label: `h${i}`, member: 'alice@example.com' }));
  t0 = Date.now();
  buildView({ map: { sessions, runs: [], lines: [] }, machines: { machines: huge } }, { machine: 'my-pc', email: 'alice@example.com' }, local(), NOW);
  assert.ok(Date.now() - t0 < 1500, `took ${Date.now() - t0} ms`);
});

test('P1-2: the view is built one time for a good read, not at each poll', async () => {
  let builds = 0;
  const reads = { map: new Proxy({ sessions: fx.map.sessions, runs: fx.map.runs, lines: fx.map.lines }, { get(o, k) { if (k === 'sessions') builds += 1; return o[k]; } }), machines: fx.machines };
  const feed = createFeed({ now: () => NOW, read: async () => reads });
  const h = { machine: 'dev-pc', email: 'alice@example.com', stamp: '1' };
  feed.snapshot(h, local()); await new Promise((r) => setImmediate(r));
  for (let i = 0; i < 6; i++) feed.snapshot(h, local());
  assert.equal(builds, 1);
});

test('P2-3: the cached answer goes when Metorite refuses the token, and when the sign-in changes', async () => {
  const settle = () => new Promise((r) => setImmediate(r));
  for (const kind of ['revoked', 'signin', 'refused', 'notyet']) {
    let t = NOW; let fail = false;
    const feed = createFeed({ now: () => t, read: async () => { if (fail) throw new MetoriteError(kind); return answer(); } });
    const h = { machine: 'dev-pc', email: 'alice@example.com', stamp: '1' };
    feed.snapshot(h, local()); await settle();
    assert.equal(feed.snapshot(h, local()).status, 'ok');
    fail = true; t += 16000; feed.snapshot(h, local()); await settle();
    const s = feed.snapshot(h, local());
    assert.equal(s.view, null, kind); assert.notEqual(s.status, 'ok', kind);
  }
  let t = NOW; let calls = 0; let release;
  const gate = new Promise((r) => { release = r; });
  const feed = createFeed({ now: () => t, read: async () => { calls += 1; if (calls === 3) await gate; return answer(); } });
  const a = { machine: 'dev-pc', email: 'alice@example.com', stamp: '1' };
  feed.snapshot(a, local()); await settle();
  assert.equal(feed.snapshot(a, local()).status, 'ok');
  const b = { ...a, email: 'bob@example.com', stamp: '2' };
  assert.deepEqual([feed.snapshot(b, local()).status, feed.snapshot(b, local()).view], ['loading', null], 'the old map is gone');
  await settle();
  assert.equal(feed.snapshot(b, local()).status, 'ok');
  assert.equal(feed.snapshot(null, local()).status, 'notconnected');
  assert.equal(feed.snapshot(a, local()).view, null, 'after a disconnect and a connect, no old answer');
  t += 16000; release();
});

test('P2-3: through the screen, the old map is gone after a refusal and after the connection changes', { timeout: 60000 }, async () => {
  let mode = 'ok';
  await withScreen(async ({ state }) => {
    await state(); await new Promise((r) => setTimeout(r, 100));
    assert.equal((await state()).machines.status, 'ok');
    saveConnection({ token: TOKEN, email: 'bob@example.com', machine: 'dev-pc' });
    const st = await state();
    assert.deepEqual([st.machines.status, st.machines.view], ['loading', null]);
  }, { mapReader: async () => { if (mode === 'down') throw new MetoriteError('revoked'); return answer(); } });
  mode = 'down';
  await withScreen(async ({ state }) => {
    await state(); await new Promise((r) => setTimeout(r, 100));
    const st = await state();
    assert.equal(st.machines.view, null);
    assert.doesNotMatch(JSON.stringify(st.machines), /metorite-78/);
  }, { mapReader: async () => { throw new MetoriteError('revoked'); } });
});

test('P3-4: plain masks first and cuts after, so no start of a local part is left', () => {
  const raw = 'T'.repeat(115) + ' alice@corp.example';
  assert.equal(raw.slice(0, 120).endsWith(' alic'), true);
  const out = plain(raw, 120);
  assert.doesNotMatch(out, /alic/);
  assert.match(out, / a\.\.\.$/);
  const a = answer(); a.map.runs[0].title = raw;
  assert.doesNotMatch(JSON.stringify(view(a)), /alic/);
  // A very long text that is cut at the hard limit leaves no half address.
  assert.doesNotMatch(plain('x '.repeat(999) + 'alice@corp.example', 5000), /alic/);
  assert.equal(maskDeep({ a: ['x@y.zz', { b: 'q@r.ss' }], folder: '/x/@types/y' }).a[1].b, 'q...@r.ss');
  assert.equal(maskDeep({ folder: '/x/@types/y' }).folder, '/x/@types/y');
  const command = '/home/a@b.cc/.local/bin/foreman open';
  assert.equal(maskDeep({ setup: [{ command }] }).setup[0].command, command, 'a command that a person copies must run');
  assert.notEqual(maskDeep({ machines: { setup: command } }).machines.setup, command);
});

test('the mask is applied once to the whole state: a limit text and a key of an add-on', { timeout: 60000 }, () => {
  const addon = { id: 'demo', title: 'Demo', routes: {}, account: async () => ({ limit: { reached: true, since: new Date().toISOString(), text: 'hit by carol@corp.example' }, note: 'for dave@corp.example', deep: { list: ['erin@corp.example'] } }) };
  return withScreen(async ({ state }) => {
    const st = await state();
    assert.equal(st.account.limit.text, 'hit by c...@corp.example');
    assert.equal(st.account.note, 'for d...@corp.example');
    assert.equal(st.account.deep.list[0], 'e...@corp.example');
    assert.doesNotMatch(JSON.stringify(st), /\w\w@/);
  }, { addons: [addon], mapReader: async () => answer() });
});

test('P2 (the known limit): two persons on one host label with one machine row read as ONE group, and the record shows', () => {
  // Two machines with the same name read as one group, because the map holds no machine id.
  const a = { map: { sessions: [sess('1', 'my-session', 'build-1', 'alice@example.com'), sess('2', 'their-session', 'build-1', 'bob@example.com')], runs: [], lines: [] },
    machines: { machines: [rec('build-1', 'alice@example.com', 4096, { room_for: 2 })] } };
  const groups = buildView(a, { machine: 'my-pc', email: 'alice@example.com' }, local(), NOW).groups.filter((g) => !g.here);
  assert.equal(groups.length, 1);
  assert.deepEqual(groups[0].sessions.map((r) => r.name).sort(), ['my-session', 'their-session']);
  assert.deepEqual([groups[0].memory, groups[0].room], ['4 of 8 GB free', 'Room for 2 more jobs']);
});

test('P3-a: maskDeep leaves the path of an add-on tab as it is', () => {
  assert.deepEqual(maskDeep({ tabs: [{ id: 'x', src: '/addon/x/t?u=a@b.c' }], other: 'a@b.cc' }), { tabs: [{ id: 'x', src: '/addon/x/t?u=a@b.c' }], other: 'a...@b.cc' });
});

test('P3-b: one pass covers the final object: an address in problems is masked', { timeout: 60000 }, async () => {
  const sbm = sandbox(); const keep = { ...process.env }; Object.assign(process.env, sbm.env);
  const dir = path.join(sbm.root, 'addon'); fs.mkdirSync(dir);
  fs.writeFileSync(path.join(dir, 'index.mjs'), 'export default { id: 3 };\n');
  fs.writeFileSync(path.join(sbm.home, 'addons.json'), JSON.stringify([{ id: 'zz', folder: path.join(sbm.root, 'x@y.example') }]));
  try {
    const { loadAddons } = await import('../src/screen/addons.mjs');
    const loaded = await loadAddons();
    assert.match(loaded.problems.join(' '), /x@y\.example/, 'the raw problem holds the address');
  } finally { for (const k of Object.keys(process.env)) if (!(k in keep)) delete process.env[k]; Object.assign(process.env, keep); sbm.cleanup(); }
  // Through the screen: startScreen is given no add-on list, so it loads the list of the home folder.
  const sb = sandbox(); const keep2 = { ...process.env }; Object.assign(process.env, sb.env);
  fs.writeFileSync(path.join(sb.home, 'addons.json'), JSON.stringify([{ id: 'zz', folder: path.join(sb.root, 'x@y.example') }]));
  forgetAccount();
  const s = await startScreen({ port: 0, mapReader: async () => answer() });
  try {
    const get = (p, h = {}) => new Promise((resolve, reject) => { const r = http.request({ host: '127.0.0.1', port: s.port, path: p, headers: { host: `127.0.0.1:${s.port}`, ...h } }, (res) => { let t = ''; res.on('data', (d) => { t += d; }); res.on('end', () => resolve({ res, t })); }); r.on('error', reject); r.end(); });
    const cookie = String((await get(`/?c=${s.newCode()}`)).res.headers['set-cookie']).split(';')[0];
    const st = JSON.parse((await get('/api/state', { cookie })).t);
    assert.match(st.problems.join(' '), /x\.\.\.@y\.example|\.\.\.@y\.example/);
    assert.doesNotMatch(JSON.stringify(st), /\w\w@/);
  } finally { await s.close(); for (const k of Object.keys(process.env)) if (!(k in keep2)) delete process.env[k]; Object.assign(process.env, keep2); forgetAccount(); sb.cleanup(); }
});

// ---- The word `you` (W12a): the door writes it for the signed-in member ----

test('you: a session or a machine row with the person or member `you` is the own one', () => {
  const a = { map: { sessions: [sess('1', 'mine', 'laptop', 'you'), sess('2', 'theirs', 'laptop', 'a...@example.com')], runs: [], lines: [] }, machines: { machines: [rec('laptop', 'you', 4096, { room_for: 2 })] } };
  const v = buildView(a, { machine: 'laptop', email: 'alice@example.com' }, local(), NOW);
  const pc = v.groups.find((g) => g.here);
  assert.deepEqual([pc.sessions.map((r) => r.name), pc.memory, pc.room], [['mine'], '4 of 8 GB free', 'Room for 2 more jobs']);
  const other = v.groups.find((g) => !g.here);
  assert.deepEqual([other.name, other.sessions[0].name, other.memory], ['laptop', 'theirs', null], 'the colleague is not own, and the own row is not his');
  assert.equal(pc.sessions[0].person, null);
  assert.equal(other.sessions[0].person, 'a...@example.com');
});

test('you: a colleague masked like the own address is never own, and a session NAMED you is not own', () => {
  // The own address is alice@example.com. A colleague adam@example.com masks to a...@example.com: the same first letter and domain.
  const a = { map: { sessions: [sess('1', 'you', 'laptop', 'a...@example.com'), sess('2', 'also', 'laptop', 'A...@Example.com')], runs: [], lines: [] }, machines: { machines: [rec('laptop', 'a...@example.com', 1024)] } };
  const v = buildView(a, { machine: 'laptop', email: 'alice@example.com' }, local(), NOW);
  const pc = v.groups.find((g) => g.here);
  assert.deepEqual(pc.sessions, [], 'no session of a masked person is on This PC');
  assert.notEqual(pc.memory, '1 of 2 GB free');
  assert.equal(v.groups.filter((g) => !g.here).length, 1);
  assert.equal(v.groups.find((g) => !g.here).sessions.length, 2);
  // The old match on the real own address still works.
  const b = { map: { sessions: [sess('3', 'old', 'laptop', 'alice@example.com')], runs: [], lines: [] }, machines: { machines: [] } };
  assert.equal(buildView(b, { machine: 'laptop', email: 'alice@example.com' }, local(), NOW).groups.find((g) => g.here).sessions.length, 1);
});

test('maskDeep reaches a session row at depth 7, and drops a node beyond its limits', () => {
  const state = { machines: { view: { groups: [{ sessions: [{ title: 'owner alice@corp.example', deep: { a: { b: { c: ['x@y.zz'] } } } }] }] } } };
  const out = maskDeep(state);
  assert.equal(out.machines.view.groups[0].sessions[0].title, 'owner a...@corp.example');
  assert.equal(out.machines.view.groups[0].sessions[0].deep.a.b.c[0], 'x...@y.zz');
  assert.doesNotMatch(JSON.stringify(out), /\w\w@/);
  let deep = 'z@q.rr'; for (let i = 0; i < 20; i++) deep = { n: deep };
  assert.doesNotMatch(JSON.stringify(maskDeep(deep)), /@/, 'a value below depth 12 is dropped, never passed on unmasked');
  assert.equal(maskDeep(Array.from({ length: 60000 }, () => 'a@b.cc')).filter((x) => x.includes('@') && !x.includes('...')).length, 0);
});

test('This PC forms with an empty own address when the person is `you`', () => {
  const a = { map: { sessions: [sess('1', 'mine', 'laptop', 'you')], runs: [], lines: [] }, machines: { machines: [] } };
  const pc = buildView(a, { machine: 'laptop', email: '' }, local(), NOW).groups.find((g) => g.here);
  assert.deepEqual(pc.sessions.map((r) => r.name), ['mine']);
  const b = { map: { sessions: [sess('2', 'theirs', 'laptop', 'a...@example.com')], runs: [], lines: [] }, machines: { machines: [] } };
  assert.deepEqual(buildView(b, { machine: 'laptop', email: '' }, local(), NOW).groups.find((g) => g.here).sessions, []);
});
