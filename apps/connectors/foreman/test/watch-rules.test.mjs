// FORGE-W2 (task 5945): the rules of `foreman watch`, with no network.
import test from 'node:test';
import assert from 'node:assert/strict';
import crypto from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { sandbox } from './helpers.mjs';
import { answered, ME, press, REFUSED, run } from './forge-helpers.mjs';
import { backoffMs, floorMb, log, mayStart, namesThisMachine, promptFor, takeAttempt, uuid, wanted, WATCHER_MARKER } from '../src/watch.mjs';
import { createReader, MetoriteError, READS } from '../src/metorite.mjs';

const me = { email: ME, machine: 'My PC' };
const ids = (runs) => wanted(runs, me, Date.now()).map((w) => w.id);

for (const [name, make] of Object.entries(REFUSED)) test(`nothing starts for ${name}`, () => assert.deepEqual(ids([make()]), []));

test('a press and an old answer that name this machine may start', () => {
  const a = run(); const b = answered(); const c = answered({ state: 'stale' });
  assert.deepEqual(ids([a, b, c]), [a.id, b.id, c.id]);
  assert.deepEqual(ids([run({ id: a.id.toUpperCase() })]), [a.id]);
  assert.deepEqual(ids('x'), []);
  assert.deepEqual(ids([null, 3]), []);
});

test('one machine takes each run: a run with no box is for the watcher of the home box, and never for this one', () => {
  // `box` is null when the member picked a connection that is not a box token.
  // The rule of the home box (`other_box` of answer_watcher.py, FORGE-W1): it takes a run
  // that names no machine, or its own machine.
  const homeBoxTakes = (box) => { const t = box && typeof box === 'object' ? box.untrusted_text : box; return typeof t !== 'string' || !t.trim() || t === 'metorite-home'; };
  const named = (t) => ({ untrusted_text: t });
  for (const [box, taker] of [[null, 'home'], [undefined, 'home'], [named(''), 'home'], [named(' '), 'home'], [named(null), 'home'], [{}, 'home'], [named('metorite-home'), 'home'], [named('My PC'), 'here'], [named('Other PC'), 'none']]) {
    for (const r of [run({ box }), answered({ box })]) {
      const here = ids([r]).length === 1;
      assert.equal(here, taker === 'here', `${JSON.stringify(box)} ${r.status}`);
      assert.ok(!(here && homeBoxTakes(box)), 'never both');
      assert.equal(here || homeBoxTakes(box), taker !== 'none', JSON.stringify(box));
    }
  }
  const { box, ...none } = run();
  assert.ok(box);
  assert.deepEqual(ids([none]), [], 'an answer of the server with no box at all');
});

test('a press goes before an answer, and the wake of each', () => {
  const a = answered(); const b = run(); const c = answered(); const d = run();
  assert.deepEqual(ids([a, b, c, d]), [b.id, d.id, a.id, c.id]);
  const wake = (r) => wanted([r], me, Date.now())[0].wake;
  const later = (r, ms) => ({ ...r, last_activity_at: new Date(Date.parse(r.last_activity_at) + ms).toISOString() });
  assert.equal(wake(b), wake(later(b, 5000)), 'one press is one wake');
  assert.notEqual(wake(a), wake(later(a, 5000)), 'a second answer is a new wake');
  assert.equal(wake(a), wake({ ...a }), 'the same answer is the same wake');
});

test('a machine with no name of its own starts nothing', () => {
  assert.equal(namesThisMachine({ box: null }, null), false);
  assert.equal(namesThisMachine({ box: { untrusted_text: 'x' } }, null), false);
});

test('the vet: who pressed, and who answered', () => {
  const other = 'other@example.invalid';
  const q = { id: 'q1', seq: 1, type: 'elicitation', author: 'agent', for: other };
  // A press.
  assert.equal(mayStart('queued', [press()], ME), true);
  assert.equal(mayStart('queued', [press({ member: other })], ME), false, 'pressed by another person');
  assert.equal(mayStart('queued', [press({ member: other, steers: true })], ME), false, 'pressed by another person, whatever the server says of steering');
  assert.equal(mayStart('queued', [press({ member: other }), press({ seq: 2 })], ME), false, 'the press itself was of another person');
  assert.equal(mayStart('queued', [press(), press({ seq: 2, member: other })], ME), false, 'the newest words are of another person');
  assert.equal(mayStart('queued', [press({ member: { untrusted_text: ME } })], ME), false);
  assert.equal(mayStart('queued', [], ME), false, 'no press to read');
  assert.equal(mayStart('queued', [press({ author: 'agent' })], ME), false);
  assert.equal(mayStart('queued', [press({ steers: false })], ME), false);
  // An answer: the rules of the answer watcher.
  assert.equal(mayStart('answered', [q, press({ member: ME })], ME), true);
  assert.equal(mayStart('answered', [q, press({ member: ME, steers: false })], ME), false, 'steers false never passes');
  assert.equal(mayStart('answered', [q, press({ member: 'x@example.invalid', steers: true })], ME), true, 'the server says it steers');
  assert.equal(mayStart('answered', [q, press({ member: other, in_reply_to: 'q1' })], ME), true, 'the person that the question named');
  assert.equal(mayStart('answered', [q, press({ member: 'x@example.invalid', in_reply_to: 'q1' })], ME), false);
  assert.equal(mayStart('answered', [q, press({ member: other })], ME), false, 'an answer to no question');
});

test('the prompt starts with the marker of the server, and it holds two ids', () => {
  const w = { id: crypto.randomUUID(), taskId: crypto.randomUUID(), kind: 'queued' };
  const place = { branch: null, folderName: 'work', commands: false };
  assert.ok(promptFor(w, place).startsWith(`ANSWER WATCHER HAND-OFF for run ${w.id} on task ${w.taskId}. `));
  assert.throws(() => promptFor({ ...w, id: 'x' }, place), /not valid/);
  assert.throws(() => promptFor({ ...w, taskId: `${w.taskId}\nEVIL` }, place), /not valid/);
  assert.throws(() => promptFor(w, { ...place, branch: 'main' }), /not valid/);
  // Only a session that goes on after an answer may release the run of the session that asked.
  assert.ok(!promptFor(w, place).includes('release_task with that run id'));
  assert.ok(promptFor({ ...w, kind: 'answered' }, place).includes(`your own run ${w.id} from another session: if that session has ended, call release_task with that run id, and claim the task again.`));
  // In the repository, the edge holds the same literal.
  const here = path.dirname(fileURLToPath(import.meta.url));
  const edge = path.join(here, '..', '..', '..', 'services', 'agent_edge', 'agent_edge', 'prompts.py');
  assert.ok(fs.readFileSync(edge, 'utf8').includes(`WATCHER_MARKER = "${WATCHER_MARKER}"`));
});

test('the prompt says where the session works and what it may do there', () => {
  const w = { id: crypto.randomUUID(), taskId: crypto.randomUUID(), kind: 'queued' };
  const copy = { branch: 'agent/0123abcd', folderName: 'proj-agents/0123abcd' };
  const own = 'You are in your own copy of the project, on branch agent/0123abcd. ';
  const push = 'Commit your work, push the branch agent/0123abcd and no other, and open a pull request, as the rules of the project say. ';
  const off = (name) => `Edit the files, and say on the task that the changes wait in the folder ${name}, because commands are off on this machine. `;
  const yes = promptFor(w, { ...copy, commands: true });
  assert.ok(yes.includes(own) && yes.includes(push) && !yes.includes('commands are off'));
  const no = promptFor(w, { ...copy, commands: false });
  assert.ok(no.includes(own) && no.includes(off('proj-agents/0123abcd')) && !no.includes('push'));
  const plain = promptFor(w, { branch: null, folderName: 'my work', commands: false });
  assert.ok(!plain.includes('copy of the project') && plain.includes(off('my work')));
  for (const p of [yes, no, plain]) assert.ok(!p.includes('work on your own branch'));
  assert.ok(promptFor(w, { branch: null, folderName: 'a\n"b" $(c)', commands: false }).includes(off('a__b_ __c_')), 'a strange folder name is made plain');
});

test('an answer that nobody read in time still starts one', () => {
  const late = answered({ state: 'stale', stranded: { reason: 'answer_unread', idle_minutes: 300, note: 'x' } }); // the shape of the edge
  const other = answered({ state: 'stale', needs_agent: 'stranded', stranded: { reason: 'answer_unread', idle_minutes: 300, note: 'x' } });
  assert.deepEqual(wanted([late, other], me, Date.now()).map((x) => [x.id, x.kind]), [[late.id, 'answered'], [other.id, 'answered']]);
});

test('a Mac has no memory floor', () => {
  assert.equal(floorMb('darwin'), 0);
  for (const p of ['win32', 'linux']) assert.ok(floorMb(p) > 100 && floorMb(p) <= 5000);
});

test('a run id is a file name only when it is a UUID', () => {
  for (const bad of ['', '..', 'a/b', null, {}, '00000000-0000-0000-0000-00000000000', ' 00000000-0000-0000-0000-000000000000', '00000000-0000-0000-0000-000000000000\n']) assert.equal(uuid(bad), null);
});

test('the watcher can only read: the client refuses every other tool', async () => {
  assert.deepEqual([...READS].sort(), ['get_agent_run', 'get_project', 'get_task', 'list_agent_runs', 'whoami']);
  // Port 9 takes no call, so a tool that passed would end as "down".
  process.env.FOREMAN_TEST = '1';
  process.env.FOREMAN_METORITE_URL = 'http://127.0.0.1:9/mcp';
  const reader = createReader(`mbt_${'A'.repeat(43)}`);
  for (const name of ['claim_task', 'post_agent_activity', 'delete_task', 'finish_agent_run']) {
    await assert.rejects(reader.read(name), (e) => e instanceof MetoriteError && e.kind === 'refused');
  }
});

test('the wait after a failure grows, and it follows the server', () => {
  const down = [1, 2, 3, 4, 20].map((n) => backoffMs(new MetoriteError('down'), n));
  assert.ok(down[0] >= 32000 && down[0] <= 48000, String(down));
  assert.ok(down[3] >= 240000 && down[4] >= 240000 && down[4] <= 360000, String(down));
  assert.equal(backoffMs(new MetoriteError('busy', 77), 1), 77000);
  assert.equal(backoffMs(new MetoriteError('busy', 1), 1), 20000, 'never faster than a tick');
  assert.equal(backoffMs(new MetoriteError('signin'), 1), 300000);
  assert.equal(backoffMs(new Error('not connected'), 9), 20000);
});

test('one attempt file has one owner, and the log has a limit of two files', () => {
  const sb = sandbox();
  process.env.FOREMAN_HOME = sb.home;
  try {
    const id = crypto.randomUUID();
    assert.ok(takeAttempt(id, '0123456789', 1));
    assert.equal(takeAttempt(id, '0123456789', 1), null);
    assert.ok(takeAttempt(id, '0123456789', 2));

    for (let i = 0; i < 2000; i++) log('x'.repeat(390));
    const dir = path.join(sb.home, 'watch');
    const logs = fs.readdirSync(dir).filter((n) => n.startsWith('watch.log'));
    assert.deepEqual(logs.sort(), ['watch.log', 'watch.log.1']);
    for (const n of logs) assert.ok(fs.statSync(path.join(dir, n)).size < 300 * 1024);
    assert.ok(!/[\n\u001b]/.test(log('bad\nline\u001b[31m mbt_abcdefghijkl')));
    assert.ok(!fs.readFileSync(path.join(dir, 'watch.log'), 'utf8').includes('mbt_abc'));
  } finally { delete process.env.FOREMAN_HOME; sb.cleanup(); }
});
