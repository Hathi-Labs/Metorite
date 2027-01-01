// The work log of an order job (SRV-5b, §23.5): the collector, the sender, and both of them in
// real processes with a fake Metorite. SYNTHETIC, and no live call.
// The stream is test/fixtures/claude-stream-p.jsonl, recorded from Claude Code 2.1.358 and cleaned.
import assert from 'node:assert/strict';
import crypto from 'node:crypto';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';
import { ME, MACHINE, newToken, PERSON, world } from './forge-helpers.mjs';
import { installFake, sleep, until } from './helpers.mjs';
import { getAdapter } from '../src/adapters.mjs';
import { forgetRunner, runnerStamp, saveConnection, saveRunner } from '../src/connection.mjs';
import { claimStart, journalFile } from '../src/forge.mjs';
import { createLogger, MetoriteError } from '../src/metorite.mjs';
import { jobDir, setSetting, workLogYesFile } from '../src/store.mjs';
import { LOG_WIRE, newCollector, newSender, WAITING_MAX } from '../src/worklog.mjs';

const A = '11111111-2222-4333-8444-555555555555';
const B = '99999999-2222-4333-8444-555555555555';
const PROJECT = '0aaaaaaa-2222-4333-8444-555555555555';
const STREAM = fs.readFileSync(new URL('./fixtures/claude-stream-p.jsonl', import.meta.url), 'utf8').split(/\r?\n/).filter(Boolean).map((l) => JSON.parse(l));
const MAIN_SAYS = ['Writing `note.txt` with "blue" now.', 'Reading `note.txt` back to confirm its contents.', 'Running `echo ok` through Bash.'];

/** Keys that hold the shape of a line and no text of a session. */
const SHAPE = new Set(['type', 'subtype', 'id', 'tool_use_id', 'parent_tool_use_id', 'name', 'role', 'session_id', 'uuid', 'permissionMode', 'model', 'status', 'timestamp', 'written_at']);
/** Put a marker in each text of a line that may not leave. What the main session says has none. */
function marked(o) {
  let n = 0;
  const walk = (v, key) => {
    if (typeof v === 'string') return SHAPE.has(key) ? v : `${v} LEAK-${o.type}-${n++}`;
    if (Array.isArray(v)) return v.map((x) => walk(x, key));
    if (v && typeof v === 'object') return o.type === 'assistant' && o.parent_tool_use_id === null && v.type === 'text' ? v : Object.fromEntries(Object.entries(v).map(([k, x]) => [k, walk(x, k)]));
    return v;
  };
  return walk(o, '');
}
const says = (text, over = {}) => ({ type: 'assistant', message: { role: 'assistant', content: [{ type: 'text', text }] }, parent_tool_use_id: null, ...over });
const uses = (id, name, input = {}) => ({ type: 'assistant', message: { role: 'assistant', content: [{ type: 'tool_use', id, name, input }] }, parent_tool_use_id: null });
const result = (id, over = {}) => ({ type: 'user', message: { role: 'user', content: [{ type: 'tool_result', tool_use_id: id, content: 'LEAK-result', ...over }] }, parent_tool_use_id: null });
/** The recorded run with markers, and the lines that the recording did not hold. They are ADDED here. */
const HOSTILE = [
  ...STREAM.map(marked),
  says('LEAK-subagent', { parent_tool_use_id: 'tool_05', agent_id: 'agent_01' }),
  (({ parent_tool_use_id: _, ...o }) => o)(says('LEAK-nokey')),
  // Claude Code wraps an error of its API in a line of the main session. Each of its marks alone is enough.
  says('API Error: 403 {"error":{"message":"Your organization LEAK-api has no access"}}', { error: 'authentication_failed' }),
  says('LEAK-api-2', { is_api_error_message: true }), says('LEAK-api-3', { isApiErrorMessage: true }),
  { ...says(''), message: { model: '<synthetic>', role: 'assistant', content: [{ type: 'text', text: 'LEAK-synthetic' }] } },
  says(`LEAK-long ${'word '.repeat(60000)}`),
  { type: 'result', subtype: 'error', is_error: true, result: 'LEAK-error' },
].map((o) => JSON.stringify(o)).concat('LEAK-raw: a line that is no JSON', '"LEAK-string"');
const text = (lines) => lines.map((l) => (typeof l === 'string' ? l : JSON.stringify(l))).join('\n') + '\n';

// ---- 1. The adapter ----

test('the recorded stream gives what the main session said, and its steps', () => {
  const claude = getAdapter('claude');
  const got = STREAM.map((o) => claude.parse(JSON.stringify(o))).filter(Boolean);
  const said = got.flatMap((e) => e.said ?? []);
  assert.deepEqual(said.slice(0, 3), MAIN_SAYS);
  assert.equal(said.length, 6);
  assert.deepEqual(got.flatMap((e) => e.steps ?? []).map((s) => ('k' in s ? s.k : s.failed)), ['change', false, 'read', false, 'command', false, 'command', true, 'agent', false]);
  assert.equal(STREAM.filter((o) => ['assistant', 'user'].includes(o.type)).every((o) => 'parent_tool_use_id' in o), true, 'each line of a session has the key');
  for (const l of HOSTILE) { const e = claude.parse(l); assert.ok(!JSON.stringify([e?.said?.filter((s) => s.length < 999), e?.steps?.map((s) => ('k' in s ? s.k : s.failed))]).includes('LEAK'), l.slice(0, 200)); }
});

test('each tool has its kind, and only the start of a command makes a test or git', () => {
  const claude = getAdapter('claude');
  const kind = (name, command) => /** @type {any} */ (claude.parse(JSON.stringify(uses('t', name, { command })))?.steps?.[0]).k;
  for (const [name, k] of Object.entries({ Read: 'read', Edit: 'change', Write: 'change', NotebookEdit: 'change', Grep: 'search', Glob: 'search', WebFetch: 'web', WebSearch: 'web', Agent: 'agent', Task: 'agent', PowerShell: 'command', mcp__metorite__get_task: 'metorite', mcp__other__x: 'other', New: 'other', constructor: 'other' })) assert.equal(kind(name), k, name);
  for (const c of ['pytest', 'pytest -q tests', 'uv run pytest x', 'npx vitest run', 'python -m pytest', 'npm test', 'npm run test', 'node --test', 'go test ./...', 'cargo test', ' pytest;ls']) assert.equal(kind('Bash', c), 'test', c);
  for (const c of ['git status', 'gh pr view', 'git']) assert.equal(kind('Bash', c), 'git', c);
  for (const c of ['ls', 'echo pytest', 'cd x && pytest', 'pytest-watch', 'github', 'git-lfs', 'npm run tests', '', undefined]) assert.equal(kind('Bash', c), 'command', c);
});

// ---- 2. The collector and the sender, with a clock of the test ----

/** A home folder, one job, and both halves. */
async function bench(body) {
  const root = fs.realpathSync.native(fs.mkdtempSync(path.join(os.tmpdir(), 'foreman-log-')));
  const kept = { ...process.env };
  Object.assign(process.env, { FOREMAN_HOME: path.join(root, 'home'), FOREMAN_TEST: '1' });
  delete process.env.FOREMAN_LOG_BATCH_MS;
  let clock = Date.parse('2027-01-01T10:00:00.000Z');
  const jobs = [];
  const b = {
    root, runner: 'seat', calls: [], ok: true, next: [],
    answer: { on: true, wait_s: 60, gone: [] },
    tick: (ms) => { clock += ms; },
    /** One order job. `inJournal` changes its entry. */
    job(org = A, seat = 'seat', inJournal = {}, env = {}) {
      const id = crypto.randomBytes(4).toString('hex');
      const start = crypto.randomUUID();
      const dir = jobDir(id);
      fs.mkdirSync(dir, { recursive: true });
      jobs.push({ startId: start, jobId: id, org, ...inJournal });
      const c = newCollector({ dir, log: { start, org, seat }, env, folder: path.join(root, 'work'), now: () => clock, mono: () => clock, stamp: () => b.runner });
      const claude = getAdapter('claude');
      return { id, start, dir, c, log: path.join(dir, 'worklog'), files: () => { try { return fs.readdirSync(path.join(dir, 'worklog')); } catch { return []; } },
        feed: (...lines) => { for (const l of lines) { const e = claude.parse(JSON.stringify(l)); if (e) c.take(e.said, e.steps); } },
        say: (t) => { c.take([t], undefined); clock += 61000; c.tick(); } };
    },
    /** The sender of one sign-in. Each item of `next` is one answer, or one error. */
    sender: (org = A, seat = 'seat') => { b.runner = seat; return newSender({ org, seat, instance: 'a'.repeat(16), entries: () => jobs, same: () => b.ok, now: () => clock,
      post: async (raw) => { b.calls.push({ raw, ...JSON.parse(raw) }); b.during?.(); const n = b.next.shift() ?? b.answer; if (n instanceof Error) throw n; return n; } }); },
    last: () => b.calls.at(-1).batches,
    sent: () => b.calls.flatMap((c) => c.batches).map((x) => JSON.stringify(x)).join('\n'),
  };
  fs.mkdirSync(path.join(root, 'work'), { recursive: true });
  fs.mkdirSync(path.join(process.env.FOREMAN_HOME ?? '', 'forge'), { recursive: true });
  try { await body(b); } finally {
    for (const k of Object.keys(process.env)) if (!(k in kept)) delete process.env[k];
    Object.assign(process.env, kept);
    fs.rmSync(root, { recursive: true, force: true, maxRetries: 5, retryDelay: 100 });
  }
}
const unit = (name, body) => test(name, () => bench(body));
const lines = (batches) => batches.flatMap((x) => x.lines);

unit('no text leaves before the yes, and no text from before the yes ever leaves', async (b) => {
  const j = b.job(); const s = b.sender();
  j.say('BEFORE-1');
  assert.deepEqual(j.files(), [], 'nothing is on the disk');
  j.c.take(['BEFORE-2'], undefined); // it waits in memory
  await s.pass();
  assert.deepEqual(b.last(), [], 'the first call holds no batch');
  j.say('after the yes');
  await s.pass();
  assert.deepEqual(lines(b.last()).map((l) => l.said), ['after the yes']);
  // Off and on again: what was said between is gone, also what waits on the disk and in memory.
  j.say('OLD-YES-1'); j.c.take(['OLD-YES-2'], undefined);
  b.next = [{ on: false, wait_s: 900, gone: [] }];
  assert.equal(await s.pass(), 900000);
  assert.deepEqual([j.files(), fs.existsSync(workLogYesFile())], [[], false]);
  j.say('NO-YES');
  await s.pass();
  assert.deepEqual(b.last(), []);
  j.say('new yes');
  await s.pass();
  assert.deepEqual(lines(b.last()).map((l) => l.said), ['new yes']);
  // The refused call held OLD-YES-1: that text was said under a yes, and Metorite answered no.
  assert.doesNotMatch(b.sent(), /BEFORE|OLD-YES-2|NO-YES/);
});

unit('a 404 is a no, and a saved yes of an earlier run of Foreman is asked first', async (b) => {
  const j = b.job(); let s = b.sender();
  await s.pass(); j.say('one');
  s = b.sender(); // Foreman starts again, and the job went on
  j.say('two');
  await s.pass();
  assert.deepEqual(b.last(), [], 'it asks first');
  await s.pass();
  assert.deepEqual(b.last().map((x) => [x.seq, x.lines[0].said]), [[0, 'one'], [1, 'two']]);
  j.say('three'); s = b.sender();
  b.next = [new MetoriteError('notyet')];
  assert.equal(await s.pass(), 900000);
  assert.deepEqual(j.files(), []);
  await s.pass(); await s.pass();
  assert.doesNotMatch(b.sent(), /three/);
});

unit('the text of a job of organization A never goes to organization B', async (b) => {
  const j = b.job(A); let s = b.sender(A);
  await s.pass();
  j.say('ONLY-A-1'); j.c.take(['ONLY-A-2'], undefined);
  const before = b.calls.length;
  s = b.sender(B); // the person signs in to B, and the job of A goes on
  await s.pass();
  j.say('ONLY-A-3');
  const k = b.job(B); k.say('hello B');
  await s.pass(); await s.pass();
  const toB = JSON.stringify(b.calls.slice(before));
  assert.match(toB, /hello B/); assert.doesNotMatch(toB, /ONLY-A/);
  s = b.sender(A); // and back: what A heard before its new yes stays here
  await s.pass(); j.say('A again'); await s.pass();
  assert.deepEqual(lines(b.last()).map((l) => l.said), ['A again']);
  assert.doesNotMatch(b.sent(), /ONLY-A/);
});

unit('an entry with no organization, or of another one, sends nothing', async (b) => {
  const s = b.sender(); await s.pass();
  const none = b.job(A, 'seat', { org: undefined }); const other = b.job(A, 'seat', { org: B }); const good = b.job();
  none.say('NO-ORG'); other.say('OTHER-ORG'); good.say('good');
  assert.equal(none.files().length, 1, 'the control: the batch is there');
  await s.pass();
  assert.deepEqual(lines(b.last()).map((l) => l.said), ['good']);
});

unit('a new runner token ends the yes, because it can be of another organization', async (b) => {
  const j = b.job(A, 'one'); await b.sender(A, 'one').pass(); j.say('OLD');
  assert.equal(j.files().length, 1);
  const s = b.sender(A, 'two'); await s.pass();
  j.say('ALSO-OLD'); await s.pass();
  assert.deepEqual([b.last(), j.files().filter((n) => n.startsWith('1-'))], [[], []]);
});

unit('after a disconnect the collector writes nothing, also while the old yes is on the disk', async (b) => {
  const j = b.job(); await b.sender().pass(); j.say('one');
  b.runner = 'none'; // the runner token went away, and no sender runs
  assert.ok(fs.existsSync(workLogYesFile()));
  j.say('AFTER'); j.c.take(['AFTER'], undefined);
  b.runner = 'seat'; j.c.end();
  assert.deepEqual(j.files().map((n) => n.split('-')[0]), ['0']);
});

unit('a new yes deletes each batch of the yes before, also of a job of another organization', async (b) => {
  const j = b.job(A); await b.sender(A).pass(); j.say('ONLY-A');
  assert.equal(j.files().length, 1);
  await b.sender(B, 'other').pass();
  assert.deepEqual(j.files(), []);
});

unit('a sign-in that changes during a call saves no yes and deletes nothing', async (b) => {
  const j = b.job(); const s = b.sender(); await s.pass(); j.say('one');
  b.during = () => { b.ok = false; };
  b.next = [{ on: false, wait_s: 900, gone: [] }];
  await s.pass();
  assert.equal(j.files().length, 1);
  assert.ok(fs.existsSync(workLogYesFile()));
});

unit('with workLog off there is no call, each batch goes, and a fast off and on lets nothing old out', async (b) => {
  const j = b.job(); const s = b.sender(); await s.pass();
  j.say('OFF-1'); setSetting('workLog', 'off'); j.say('OFF-2');
  const n = b.calls.length;
  await s.pass();
  assert.equal(b.calls.length, n);
  assert.deepEqual(j.files(), []);
  setSetting('workLog', 'on');
  await s.pass(); assert.deepEqual(b.last(), [], 'it asks first');
  j.say('FAST'); j.c.take(['FAST'], undefined);
  setSetting('workLog', 'off'); setSetting('workLog', 'on'); // between two calls
  await s.pass(); await s.pass();
  assert.doesNotMatch(b.sent(), /OFF|FAST/);
  j.say('on again'); await s.pass();
  assert.equal(lines(b.last())[0].said, 'on again');
  fs.writeFileSync(path.join(String(process.env.FOREMAN_HOME), 'settings.json'), '{');
  j.say('BROKEN'); assert.deepEqual(j.files(), [], 'nothing is on the disk, also when no command turned it off');
  await s.pass();
  assert.doesNotMatch(b.sent(), /BROKEN/);
});

unit('a lost answer sends the same bytes again, and a restart goes on with the next number', async (b) => {
  const j = b.job(); let s = b.sender(); await s.pass(); j.say('one');
  b.next = [new MetoriteError('down'), new MetoriteError('busy', 200), new MetoriteError('signin'), new MetoriteError('refused')];
  assert.equal(await s.pass(), 60000);
  const first = b.calls.at(-1).raw;
  assert.equal(await s.pass(), 200000);
  assert.equal(await s.pass(), 60000);
  assert.equal(await s.pass(), 60000);
  j.say('two');
  s = b.sender(); await s.pass(); await s.pass();
  assert.deepEqual(b.last().map((x) => x.seq), [0, 1]);
  assert.equal(JSON.stringify(b.last()[0]), JSON.stringify(JSON.parse(first).batches[0]));
  await s.pass(); assert.deepEqual(b.last(), []);
});

unit('a refused call sends each batch alone, and only the one that is refused again goes away', async (b) => {
  const s = b.sender(); await s.pass();
  const js = [b.job(), b.job(), b.job()]; js.forEach((j, i) => j.say(`text ${i}`));
  const bad = new MetoriteError('bad_body');
  b.next = [bad, b.answer, bad, b.answer];
  for (const want of [3, 1, 1, 1, 0]) { assert.equal(await s.pass(), 60000); assert.equal(b.last().length, want); }
  assert.deepEqual(js.map((j) => j.files().length), [0, 0, 0]);
  assert.equal(new Set(b.calls.slice(2, 5).map((c) => c.batches[0].start_id)).size, 3);
});

unit('a call holds 12 batches and 96 KB at most, and the wait has its bounds', async (b) => {
  const s = b.sender(); await s.pass();
  const js = Array.from({ length: 14 }, () => b.job());
  for (const j of js) { j.c.take(Array.from({ length: 7 }, () => '\u{1F600}'.repeat(1000)), undefined); j.c.end(); }
  assert.ok(js.every((j) => j.files().length >= 3));
  b.answer = { on: true, wait_s: 1, gone: [] };
  for (;;) {
    assert.equal(await s.pass(), 20000);
    if (!b.last().length) break;
    const c = b.calls.at(-1);
    assert.ok(c.batches.length <= LOG_WIRE.BATCHES_MAX && Buffer.byteLength(c.raw) <= LOG_WIRE.BODY_BYTES);
    for (const x of c.batches) assert.ok(Buffer.byteLength(JSON.stringify(x)) <= LOG_WIRE.BATCH_BYTES);
  }
  assert.equal(b.sent().split('\u{1F600}').length - 1, 14 * 7 * 1000, 'no line is lost');
  b.answer = { on: true, wait_s: 99999, gone: [] };
  assert.equal(await s.pass(), 900000);
});

unit('an order that Metorite does not know ends the log of its job, and of no other one', async (b) => {
  const s = b.sender(); await s.pass();
  const j = b.job(); const k = b.job(); j.say('one'); k.say('one');
  b.next = [{ on: true, wait_s: 60, gone: [j.start, crypto.randomUUID()] }];
  await s.pass(); j.say('GONE'); k.say('two'); await s.pass();
  assert.deepEqual([j.files(), lines(b.last()).map((l) => l.said)], [['end'], ['two']]);
});

unit('a full disk drops the batch, and the next one shows a gap', async (b) => {
  const s = b.sender(); await s.pass(); const j = b.job();
  fs.writeFileSync(j.log, ''); // no folder can be there, so each write fails
  j.say('LOST');
  fs.unlinkSync(j.log); j.say('later'); await s.pass();
  assert.deepEqual(b.last().map((x) => [x.seq, x.lines[0].said]), [[1, 'later']]);
  // A yes that cannot be saved is no yes.
  fs.unlinkSync(workLogYesFile()); fs.mkdirSync(workLogYesFile());
  j.say('NO-YES'); await s.pass(); await s.pass();
  assert.doesNotMatch(b.sent(), /LOST|NO-YES/);
});

unit('a job folder that is gone stays gone, and the other jobs go on', async (b) => {
  const s = b.sender(); await s.pass(); const j = b.job(); const k = b.job();
  j.say('one'); fs.rmSync(j.dir, { recursive: true });
  j.say('two'); k.say('other'); await s.pass();
  b.next = [{ on: true, wait_s: 60, gone: [j.start] }];
  await s.pass();
  assert.equal(fs.existsSync(j.dir), false);
  assert.match(b.sent(), /other/);
});

unit('a file that the collector did not write never leaves', async (b) => {
  const s = b.sender(); await s.pass(); const j = b.job(); j.say('good');
  const [name] = j.files(); const raw = fs.readFileSync(path.join(j.log, name), 'utf8'); const yes = name.split('-')[1];
  const at = '2027-01-01T10:00:00.000Z';
  const own = (o) => JSON.stringify({ start_id: j.start, seq: 5, lines: [o] });
  const bad = { key: raw.replace('"seq":0', '"seq":5').replace('}]}', '}],"more":"EVIL"}'), line: own({ at, said: 'x', file: 'EVIL' }), step: own({ at, k: 'EVIL', n: 1, failed: 0 }), time: own({ at: 'EVIL', said: 'x' }), many: own({ at, k: 'read', n: 10000, failed: 0 }),
    long: own({ at, said: 'EVIL'.repeat(300) }), start: raw.replace(j.start, crypto.randomUUID()).replace('"seq":0', '"seq":5'), seq: raw, text: 'EVIL', empty: JSON.stringify({ start_id: j.start, seq: 5, lines: [] }), space: raw.replace('"seq":0', '"seq": 5') };
  for (const [what, t] of Object.entries(bad)) {
    fs.writeFileSync(path.join(j.log, `5-${yes}`), t);
    b.next = [new MetoriteError('down')]; await s.pass();
    assert.deepEqual([b.last().length, j.files()], [1, [name]], what);
  }
  fs.writeFileSync(path.join(j.log, `5-${yes}`), own({ at, k: 'read', n: 1, failed: 0 })); // the control: this shape is good
  await s.pass(); assert.equal(b.last().length, 2);
});

unit('steps of one kind are one line, files count one time, and text, kind or 60 seconds ends it', async (b) => {
  const s = b.sender(); await s.pass(); const j = b.job();
  const step = (id, name, input, over) => j.feed(uses(id, name, input), result(id, over));
  step('1', 'Read', { file_path: '/a' }); step('2', 'Read', { file_path: '/a' }); step('3', 'Read', { file_path: '/b' }, { is_error: true });
  step('4', 'Bash', { command: 'git status' }); step('5', 'Bash', { command: 'git x' }, { is_error: 'true' });
  j.feed(says('Now I write.')); step('6', 'Write', { file_path: '/c' }); j.feed(uses('7', 'Read')); // 7 has no result
  b.tick(61000); j.c.tick(); step('8', 'Write', { file_path: '/d' }); j.c.end();
  await s.pass();
  const at = (l) => { const { at: t, ...rest } = l; assert.match(t, /^2027-01-01T10:0\d:\d\d\.000Z$/); return rest; };
  assert.deepEqual(lines(b.last()).map(at), [{ k: 'read', n: 2, failed: 1 }, { k: 'git', n: 2, failed: 0 }, { said: 'Now I write.' }, { k: 'change', n: 1, failed: 0 }, { k: 'change', n: 1, failed: 0 }]);
  assert.doesNotMatch(b.sent(), /\/a|git status|LEAK/);
});

unit('the batch on the disk is masked already, with the variables and the folder of the job', async (b) => {
  const s = b.sender(); await s.pass();
  const j = b.job(A, 'seat', {}, { DEMO_TOKEN: 'correct-horse-battery' });
  j.say(`I saw correct-horse-battery in ${path.join(b.root, 'work', 'src', 'a.ts')} and ${path.join(b.root, 'other', 'b.ts')} ok.`);
  const raw = fs.readFileSync(path.join(j.log, j.files()[0]), 'utf8');
  assert.equal(JSON.parse(raw).lines[0].said, `I saw <secret removed> in ${path.join('src', 'a.ts')} and <path removed> ok.`);
});

unit('the first batch goes soon, and not more than 60 batches wait', async (b) => {
  const s = b.sender(); await s.pass(); const j = b.job();
  j.c.take(['x'], undefined); b.tick(16000); j.c.tick(); assert.equal(j.files().length, 1);
  j.c.take(['x'], undefined); b.tick(16000); j.c.tick(); assert.equal(j.files().length, 1);
  for (let i = 0; i < WAITING_MAX + 10; i++) j.say(`n ${i}`);
  assert.equal(j.files().length, WAITING_MAX);
  assert.ok(!j.files().some((n) => n.startsWith('0-')), 'the newest ones stay');
});

test('source: the log reads no other output of a job, and the supervisor gives it two keys only', () => {
  const code = (f) => fs.readFileSync(new URL(`../src/${f}`, import.meta.url), 'utf8');
  assert.deepEqual(code('worklog.mjs').match(/\.text\b|\.error\b|out\.log|result\.json|err\.log|\.question\b/g), null);
  assert.deepEqual(code('worklogmask.mjs').match(/node:fs|readFile/g), null, 'the mask reads no file');
  for (const f of ['supervisor.mjs', 'bgsupervisor.mjs']) {
    const sup = code(f);
    assert.deepEqual(sup.match(/log\??\.take\([^)]*\)/g)?.map((t) => t.replace('log?.', 'log.')), ['log.take(ev?.said, ev?.steps)'], f);
    assert.equal(sup.match(/newCollector\(/g)?.length, 1, f);
    assert.match(sup, /spec\.log && turn === 1 \?/, f);
  }
  assert.match(code('sync.mjs'), /if \(!o\.once && !logs\) \{ logs = true; sending = sending\.then\(/, '`--once` starts no sender');
});

// ---- 3. Real processes ----

world('each refusal of the log has its own word, and none says that the sign-in is revoked', {}, async (f) => {
  const log = createLogger(f.token); const body = '{"instance":"aaaaaaaaaaaaaaaa","batches":[]}';
  const kind = async (st) => { f.set({ runnerToken: f.token, log: st }); return log.post(body).then((a) => a, (e) => [e.kind, e.retryAfterS ?? null]); };
  assert.deepEqual(await kind({}), { on: true, wait_s: 60, gone: [] });
  assert.deepEqual(await kind(null), ['notyet', null]);
  assert.deepEqual(await kind({ status: 401, body: { error: 'revoked' } }), ['signin', null]);
  assert.deepEqual(await kind({ status: 403 }), ['refused', null]);
  for (const status of [400, 413, 422]) assert.deepEqual(await kind({ status }), ['bad_body', null]);
  assert.deepEqual(await kind({ status: 429, retryAfter: 200 }), ['busy', 200]);
  assert.deepEqual(await kind({ status: 503, retryAfter: 3 }), ['down', 3]);
  assert.deepEqual(await kind({ answer: { on: 'yes' } }), ['down', null], 'an answer of another shape is no yes');
});

const order = () => ({ start_id: crypto.randomUUID(), run_id: crypto.randomUUID(), task_id: crypto.randomUUID(), project_id: PROJECT, agent: 'claude', folder: 'Work', kind: 'work' });
/** A machine with a bound folder and a runner token. The fake claude writes what the test gives it. */
const live = (name, body, log = {}) => world(name, { extraEnv: { FOREMAN_TEST_MACHINE: '0123456789abcdef0123456789abcdef', FOREMAN_POLITE_MS: '1500', FOREMAN_LOG_BATCH_MS: '200', FOREMAN_LOG_WAIT_MS: '200', FAKE_FORGE_MODE: 'stream', DEMO_TOKEN: 'LEAK-correct-horse' } }, async (f) => {
  installFake(f.bin, 'claude', 'fake-claude-forge.cjs');
  const stream = path.join(f.root, 'stream'); fs.mkdirSync(stream); f.env.FAKE_STREAM = stream;
  const runnerToken = newToken();
  f.set({ runnerToken, who: { organization_id: A }, log });
  saveConnection({ token: f.token, email: ME, machine: MACHINE, organizationId: A });
  assert.equal(f.run(['allow', f.work, '--project', PROJECT, '--label', 'Work'], { env: PERSON }).code, 0);
  saveRunner(runnerToken);
  let n = 0;
  Object.assign(f, {
    runnerToken,
    answer: (a = {}) => f.set({ sync: { answer: { start: [], stop: [], wait_s: 5, ...a } } }),
    syncs: () => f.calls().filter((c) => c.path === '/foreman/sync'),
    logs: () => f.calls().filter((c) => c.path === '/foreman/log'),
    rows: () => f.calls().filter((c) => c.row).map((c) => c.row),
    says: () => lines(f.rows()).map((l) => l.said).filter(Boolean),
    write: (...l) => { const t = path.join(f.root, 'part'); fs.writeFileSync(t, text(l)); n += 1; fs.renameSync(t, path.join(stream, `${n}.jsonl`)); },
    put: (name_, t) => fs.writeFileSync(path.join(stream, name_), t),
    /** Start one order job. @returns {Promise<any>} */
    begin: async () => { const o = order(); f.answer({ start: [o] }); const j = await until(() => f.jobs().find((x) => /^forge-/.test(x.name || '') && x.task === o.task_id), 40000); f.answer(); return { ...j, order: o }; },
    done: (id) => until(() => f.jobs().find((x) => x.id === id && ['done', 'failed', 'lost'].includes(x.status)), 30000),
    yes: () => until(() => fs.existsSync(path.join(f.home, 'forge', 'worklog.json')), 30000),
    out: (id) => { try { return fs.readFileSync(path.join(f.home, 'jobs', id, 'out.log'), 'utf8'); } catch { return ''; } },
    status: () => f.run(['watch', '--status', '--json']).json,
  });
  f.answer();
  await body(f);
});

live('only what the main session said and its steps reach Metorite, also over a restart, and a tell turn adds nothing', async (f) => {
  f.write(says('Hello from the main session.'), says('The value is LEAK-correct-horse here.'), ...HOSTILE);
  f.put('tell.jsonl', text([says('LEAK-tell, and the job folder has it')]));
  let w = f.start(['watch']);
  await f.yes();
  assert.deepEqual(f.logs()[0].body.batches, []);
  assert.equal(f.logs().every((c) => c.runner), true, 'the runner token sends the log');
  const j = await f.begin();
  await until(() => f.says().includes('Hello from the main session.') && f.says().some((s) => s.startsWith('**Done.**')), 30000);
  for (const s of [...MAIN_SAYS, 'The value is <secret removed> here.']) assert.ok(f.says().includes(s), s);
  // Foreman ends, and the agent goes on. The next Foreman asks first, and then sends what waited.
  w.child.kill('SIGKILL'); await w.ended;
  f.write(says('While no Foreman ran.'));
  await until(() => fs.readdirSync(path.join(f.home, 'jobs', j.id, 'worklog')).some((n) => n.endsWith('.json')), 15000);
  const at = f.logs().length;
  w = f.start(['watch']);
  await until(() => f.says().includes('While no Foreman ran.'), 40000);
  assert.deepEqual(f.logs()[at].body.batches, [], 'the new Foreman asks first');
  f.write(says('The last words.')); f.put('end', '');
  assert.equal((await f.done(j.id)).status, 'failed'); // the stream holds an error
  await until(() => f.says().includes('The last words.'), 20000);
  const t = f.run(['tell', j.id, 'LEAK-prompt']);
  assert.equal(t.code, 0, t.out + t.err);
  await f.done(j.id);
  await until(() => f.out(j.id).includes('LEAK-tell'), 15000); // the control: the turn ran
  const n = f.logs().length; await until(() => f.logs().length >= n + 3, 20000);
  const all = JSON.stringify(f.logs());
  assert.doesNotMatch(all, /LEAK/);
  assert.ok(!all.includes(f.work) && !all.includes(j.id));
  const rows = f.rows(); const seqs = rows.map((r) => r.seq);
  assert.deepEqual(seqs, seqs.map((_, i) => i), 'each number one time, with no gap');
  assert.ok(rows.every((r) => r.start_id === j.order.start_id));
  const steps = lines(rows).filter((l) => l.k);
  assert.deepEqual(['change', 'read', 'command', 'agent'].map((k) => steps.filter((l) => l.k === k).reduce((a, l) => a + l.n, 0)), [1, 1, 2, 1]);
  assert.equal(steps.reduce((a, l) => a + l.failed, 0), 1);
  assert.equal(f.status().running, 0);
});

live('no answer of the log changes the sync, and a lost answer gives one row', async (f) => {
  f.start(['watch']);
  await until(() => f.logs().length >= 1, 30000);
  f.write(says('BEFORE the yes.'));
  const j = await f.begin();
  await until(() => f.out(j.id).includes('BEFORE'), 20000);
  await sleep(600);
  const good = async (what) => {
    const n = f.logs().length; const m = f.syncs().length;
    await until(() => f.logs().length >= n + 2 && f.syncs().length > m, 40000);
    const s = JSON.parse(fs.readFileSync(path.join(f.home, 'watch', 'status.json'), 'utf8'));
    assert.deepEqual([s.state, s.refused, s.waitS <= 6], ['All is well.', null, true], what);
    assert.ok(fs.existsSync(path.join(f.home, 'connection-runner.json')), what);
  };
  await good('404');
  f.set({ log: {} }); await f.yes();
  f.write(says('After the yes.')); await until(() => f.says().includes('After the yes.'), 20000);
  f.set({ log: { lost: true } }); f.write(says('Once only.'));
  await until(() => f.says().includes('Once only.'), 20000); await good('no answer');
  f.set({ log: {} });
  for (const [what, log] of Object.entries({ revoked: { status: 401, body: { error: 'revoked' } }, 403: { status: 403 }, 422: { status: 422 }, 503: { status: 503, retryAfter: 3 }, off: { answer: { on: false, wait_s: 900 } } })) { f.set({ log }); await good(what); }
  f.set({ log: {} }); f.put('end', '');
  assert.equal((await f.done(j.id)).status, 'done');
  const once = f.calls().filter((c) => c.path === '/foreman/log').flatMap((c) => c.body.batches).filter((x) => JSON.stringify(x).includes('Once only.'));
  assert.ok(once.length >= 2 && new Set(once.map((x) => JSON.stringify(x))).size === 1, 'the same bytes again');
  assert.equal(f.says().filter((s) => s === 'Once only.').length, 1);
  assert.doesNotMatch(JSON.stringify(f.logs()), /BEFORE/);
}, null);

live('a job whose log cannot be written still ends well, `--once` sends no log, and a new sign-in ends the sender and starts the next one', async (f) => {
  f.run(['watch', '--once']); assert.equal(f.syncs().length, 1); assert.equal(f.logs().length, 0);
  const w = f.start(['watch']); await f.yes();
  f.write(says('One.')); const j = await f.begin();
  await until(() => f.says().includes('One.'), 20000);
  const dir = path.join(f.home, 'jobs', j.id, 'worklog');
  await until(() => fs.readdirSync(dir).length === 0, 10000);
  fs.rmdirSync(dir); fs.writeFileSync(dir, '');
  f.write(says('Two.')); f.put('end', '');
  assert.equal((await f.done(j.id)).status, 'done');
  assert.match(fs.readFileSync(path.join(f.home, 'jobs', j.id, 'out.log'), 'utf8'), /Two\./);
  const before = runnerStamp(); forgetRunner(); assert.notEqual(runnerStamp(), before);
  await until(() => f.calls().some((c) => c.tool === 'list_agent_runs'), 30000); // the read of the runs took over
  const n = f.logs().length; await sleep(1000);
  assert.ok(f.logs().length <= n, 'no call after the runner token is gone');
  saveRunner(f.runnerToken); // a new sender starts only when the one before has ended
  await until(() => f.logs().length >= n + 2, 30000);
  assert.equal(w.code, null); assert.ok(!f.says().includes('Two.'));
});

test('the journal names the organization of a start, and the sender reads it from there', () => bench(async () => {
  const e = { v: 1, startId: crypto.randomUUID(), state: 'checking', org: A, takenAt: new Date().toISOString() };
  assert.ok(claimStart(/** @type {any} */ (e)));
  assert.equal(JSON.parse(fs.readFileSync(journalFile(e.startId), 'utf8')).org, A);
}));
