// CLI-3c (task 6654, metorite_forge.md §20.6): "Update now" on the machine. The harness is
// in update-helpers.mjs: a fake Metorite and a fake native Claude Code. No case can reach a
// real `claude`, and each case proves that it left no process.
import assert from 'node:assert/strict';
import crypto from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import { PERSON } from './forge-helpers.mjs';
import { alive, sleep, until } from './helpers.mjs';
import { daily, ORG, order as start } from './update-helpers.mjs';
import { claimOrder, newNotes, orderFile, outcomeOf, pruneOrders, readOrders, refreshOrders, updateReport, UPDATE_WORDS, wordFile } from '../src/cliorder.mjs';
import { handleUpdate, journalDir, newForeman } from '../src/forge.mjs';
import { mayUpdate } from '../src/sync.mjs';
import { procStart } from '../src/tree.mjs';

const OTHER = '99999999-2222-4333-8444-555555555555';
const DAY = 24 * 3600 * 1000;
const press = (over = {}) => ({ order_id: crypto.randomUUID(), agent: 'claude', ...over });
/** One case with the sync loop and a person who agreed. */
const now = (name, o, body) => daily(name, { loop: 'sync', on: false, agree: true, ...o }, async (f) => {
  f.bodies = () => f.calls().filter((c) => c.path === '/foreman/sync').map((c) => c.body);
  /** Each state that Metorite got for one order, with no repeat. */
  f.told = (p) => [...new Set(f.bodies().map((b) => b.cli_update).filter((u) => u && u.order_id === p.order_id).map((u) => JSON.stringify([u.state, u.result ?? null])))].map((t) => JSON.parse(t));
  f.gets = async (p, state, word, ms = 40000) => {
    await until(() => f.told(p).some((t) => t[0] === state && t[1] === word), ms).catch((e) => { throw new Error(`${e.message}: ${state} ${word}, ${JSON.stringify(f.told(p))} ${f.forgeLog()}`); });
  };
  f.forgeLog = () => { try { return fs.readFileSync(path.join(f.home, 'forge', 'forge.log'), 'utf8'); } catch { return ''; } };
  f.files = () => readOrders();
  f.command = () => Number(fs.readFileSync(path.join(f.home, 'agents-update.lock'), 'utf8').split('\n')[0]);
  await body(f);
});
const KEYS = ['accounts', 'agents', 'cli_update', 'cli_updates', 'folders', 'foreman_version', 'instance', 'jobs', 'machine'];

// ---- The consent ----

now('the setting is off by default, an agent cannot turn it on, and `off` always works', { agree: false }, async (f) => {
  const saved = () => f.run(['config', '--json']).json.cliUpdates;
  assert.equal(saved(), false);
  for (const k of ['CLAUDECODE', 'CODEX_SANDBOX', 'CODEX_THREAD_ID', 'GEMINI_CLI']) {
    const r = f.run(['config', 'cliUpdates', 'on'], { env: { ...PERSON, [k]: '1' } });
    assert.equal(r.code, 1);
    assert.match(r.err, /A person must let Metorite update a CLI here/);
  }
  for (const v of ['ON', 'true', '1', 'yes', '', ' on']) assert.equal(f.run(['config', 'cliUpdates', v], { env: PERSON }).code, 1, v);
  assert.equal(saved(), false);
  f.run(['config', 'dailyCliUpdate', 'on'], { env: PERSON });
  assert.equal(saved(), false, 'the daily check is not this consent');
  fs.writeFileSync(path.join(f.home, 'settings.json'), JSON.stringify({ cliUpdates: 'on' }));
  assert.equal(saved(), false, 'only the value that `on` writes counts');
  assert.equal(f.run(['config', 'cliUpdates', 'on'], { env: PERSON }).code, 0);
  assert.equal(saved(), true);
  assert.equal(f.run(['config', '--json']).json.dailyCliUpdate, false);
  assert.equal(f.run(['config', 'cliUpdates', 'off'], { env: { ...PERSON, CLAUDECODE: '1' } }).code, 0);
  assert.equal(saved(), false);
});

now('the setting off, an unknown key and a CLI that is not on the list run no program, and each has its word', { agree: false }, async (f) => {
  f.start(['watch']);
  const go = async (o, word) => { f.answer({ update: [o] }); await f.gets(o, 'refused', word); };
  await go(press(), 'not_allowed');
  assert.ok(f.bodies().every((b) => !('cli_updates' in b)), 'no consent, no key');
  f.run(['config', 'cliUpdates', 'on'], { env: PERSON });
  f.answer();
  await until(() => f.bodies().some((b) => JSON.stringify(b.cli_updates) === '["claude"]'), 20000);
  await go(press({ command: 'zq-value' }), 'bad_order');
  await go(press({ agent: 'codex' }), 'bad_order');
  await go(press({ agent: { untrusted_text: 'claude' } }), 'bad_order');
  const n = f.files().length;
  f.answer({ update: [{ order_id: 'zq-value', agent: 'claude' }] });
  await until(() => /An update order with no valid id ran nothing/.test(f.forgeLog()), 20000);
  assert.equal(f.files().length, n, 'an order that cannot be reported leaves no file');
  assert.doesNotMatch(f.forgeLog(), /zq-value/);
  f.run(['config', 'cliUpdates', 'off']);
  const m = f.bodies().length;
  await go(press(), 'not_allowed');
  assert.ok(!('cli_updates' in f.bodies().at(-1)) && f.bodies().length > m);
  assert.equal(f.updates().length, 0);
  for (const b of f.bodies()) assert.deepEqual(Object.keys(b).filter((k) => !KEYS.includes(k)), []);
});

// ---- One order, one update ----

now('the same order again, during and after its update and after a restart, runs no second program', { plan: { next: '2.1.1', hold: true } }, async (f) => {
  const p = press();
  f.answer({ update: [p] });
  const w = f.start(['watch']);
  await f.gets(p, 'running', null);
  const d = f.looks();
  await until(() => f.looks() >= d + 2, 20000); // the same order comes again during the update
  assert.ok(alive(f.updates()[0].pid));
  f.release();
  await f.gets(p, 'ended', 'updated');
  const n = f.looks();
  await until(() => f.looks() >= n + 2, 20000);
  w.child.kill('SIGKILL');
  await w.ended;
  const m = f.looks();
  f.start(['watch']);
  await until(() => f.looks() >= m + 3, 30000);
  assert.equal(f.updates().length, 1);
  assert.deepEqual(f.told(p), [['running', null], ['ended', 'updated']]);
  assert.ok(!fs.existsSync(f.stamp), 'an order never uses the try of the day');
});

// ---- The closed words ----

for (const [what, o, state, word, act] of [
  ['no newer version', {}, 'ended', 'unchanged'],
  ['a failed update', { plan: { updateCode: 4 } }, 'ended', 'failed'],
  ['a failed check with a return', { plan: { next: '2.1.1', badHelp: ['2.1.1'] } }, 'ended', 'returned'],
  ['a failed return', { plan: { next: '2.1.1', badHelp: ['2.1.1'], installFails: true } }, 'ended', 'broken'],
  ['a version that does not read', { plan: { versionText: 'nothing' } }, 'refused', 'no_version'],
  ['an npm copy', { kind: 'npm' }, 'refused', 'not_native'],
  ['an unknown install', { kind: 'unknown' }, 'refused', 'not_native'],
  ['a CLI that is gone', { gone: true }, 'refused', 'not_installed'],
  ['a stopped update', { plan: { hang: true, hangMs: 20000 }, env: { FOREMAN_UPDATE_GRACE_MS: '200' } }, 'ended', 'lost', (f) => process.kill(f.command(), 'SIGTERM')],
  ['an update command that something killed', { plan: { hang: true, hangMs: 3000 } }, 'ended', 'lost', (f) => process.kill(f.command(), 'SIGKILL')],
]) {
  now(`${what} reads ${state} ${word}, and no output reaches the report`, o, async (f) => {
    const w = f.start(['watch']);
    await until(() => f.looks() >= 1, 20000);
    if (o.gone) fs.unlinkSync(path.join(f.root, 'user', 'bin', 'claude'));
    if (o.kind) assert.ok(f.bodies().every((b) => !('cli_updates' in b)), 'only a native install says yes');
    const p = press();
    f.answer({ update: [p] });
    if (act) { await until(() => f.updates().length === 1, 20000); act(f); }
    await f.gets(p, state, word);
    if (state === 'refused') assert.equal(f.updates().length, 0);
    for (const b of f.bodies()) {
      assert.doesNotMatch(JSON.stringify(b), /zq-vendor-words|mbt_/);
      if (b.cli_update) assert.deepEqual(Object.keys(b.cli_update), b.cli_update.state === 'running' ? ['order_id', 'state'] : ['order_id', 'state', 'result']);
    }
    assert.doesNotMatch(JSON.stringify(f.files()) + f.forgeLog(), /zq-vendor-words|mbt_/);
    assert.equal(w.code, null, 'the watcher goes on');
    assert.equal(f.files().length, 1);
    assert.ok(!fs.existsSync(wordFile(p.order_id)), 'the word is in the file of the order now');
  });
}

now('each error of the update has a word of the list, and an unexpected one is `lost`', {}, async () => {
  const err = (code) => Object.assign(new Error('zq'), { code });
  for (const c of ['bad_order', 'not_installed', 'not_native', 'no_version', 'busy']) assert.deepEqual(outcomeOf(err(c)), { state: 'refused', result: c });
  for (const c of ['stopped', 'ENOENT', 'ENOSPC', undefined]) assert.deepEqual(outcomeOf(err(c)), { state: 'ended', result: 'lost' });
  for (const [r, w] of [[{ result: 'updated' }, 'updated'], [{ result: 'unchanged' }, 'unchanged'], [{ result: 'failed', returned: null }, 'failed'], [{ result: 'failed', returned: true }, 'returned'], [{ result: 'failed', returned: false }, 'broken']]) {
    assert.deepEqual(outcomeOf(r), { state: 'ended', result: w });
    assert.ok(UPDATE_WORDS.ended.includes(w));
  }
});

// ---- Beside the loop ----

now('the loop syncs during an update, a start in the same answer waits with no journal file, and one report has the result and the new version', { plan: { next: '2.1.1', hold: true } }, async (f) => {
  const p = press();
  const s = start();
  f.answer({ update: [p], start: [s] });
  f.start(['watch']);
  await until(() => f.updates().length === 1, 20000);
  await f.gets(p, 'running', null);
  const n = f.looks();
  await until(() => f.looks() >= n + 2, 20000);
  assert.ok(alive(f.updates()[0].pid), 'the update still runs');
  assert.equal(f.jobRuns().length, 0);
  assert.deepEqual(fs.readdirSync(journalDir()), []);
  assert.match(f.forgeLog(), new RegExp(`${s.start_id} waits: Claude Code is being updated`));
  f.release();
  await f.gets(p, 'ended', 'updated');
  const first = f.bodies().find((b) => b.cli_update?.state === 'ended');
  assert.equal(first.agents.find((a) => a.agent === 'claude').version, '2.1.1');
  await until(() => f.jobRuns().length === 1, 30000);
  assert.equal(f.jobRuns()[0].me, '2.1.1');
});

now('the loop syncs early when an update ends', { plan: { next: '2.1.1', hold: true } }, async (f) => {
  const p = press();
  f.answer({ update: [p], wait_s: 300 });
  f.start(['watch']);
  await f.gets(p, 'running', null);
  f.release();
  await f.gets(p, 'ended', 'updated', 30000); // and not after 300 seconds
});

now('a result that got a 500 goes again, and it stops after a 200', { plan: { hold: true } }, async (f) => {
  const p = press();
  f.answer({ update: [p] });
  f.start(['watch']);
  await until(() => f.updates().length === 1, 20000);
  f.set({ sync: { status: 500 } });
  f.release();
  await f.gets(p, 'ended', 'unchanged');
  assert.equal(f.files()[0].sentAt, null);
  f.answer();
  await until(() => f.files()[0].sentAt, 30000);
  const n = f.bodies().length;
  await until(() => f.bodies().length >= n + 2, 30000);
  assert.ok(f.bodies().slice(n).every((b) => !('cli_update' in b)));
});

now('an end that cannot be saved wakes the loop one time, says one line with no path, and goes again later', { plan: { hold: true } }, async (f) => {
  const p = press();
  f.answer({ update: [p], wait_s: 300 });
  const w = f.start(['watch']);
  await f.gets(p, 'running', null);
  const dir = path.dirname(orderFile(p.order_id));
  const lines = () => f.forgeLog().split('\n').filter((l) => /could not save the end/.test(l));
  try {
    fs.chmodSync(dir, 0o500);
    const n = f.looks();
    f.release();
    await until(() => f.looks() > n, 30000);
    await sleep(9000); // four times the shortest wait
    assert.equal(f.looks(), n + 1, 'one early sync, and not one each 2 seconds');
    assert.equal(lines().length, 1);
    assert.ok(!lines()[0].includes(f.root) && !/EACCES/.test(lines()[0]));
  } finally { fs.chmodSync(dir, 0o700); }
  w.child.kill('SIGKILL');
  await w.ended;
  f.start(['watch']);
  await f.gets(p, 'ended', 'lost'); // the word had no place on the disk either
});

now('a file with a state or a word that is not on the list reads `lost`, so it never blocks a report', {}, async () => {
  const base = { v: 1, agent: 'claude', org: ORG, takenAt: new Date().toISOString(), sentAt: null };
  for (const bad of [{ state: 'ended', result: 'zq' }, { state: 'ended' }, { state: 'refused', result: 'updated' }, { state: 'zq', result: 'updated' }, { state: 'constructor', result: 'x' }, { state: 'ended', result: ['updated'] }, { result: 'updated' }]) {
    const id = crypto.randomUUID();
    claimOrder({ ...base, id, ...bad });
    assert.deepEqual(updateReport(ORG), { order_id: id, state: 'ended', result: 'lost' }, JSON.stringify(bad));
    fs.unlinkSync(orderFile(id));
  }
});

// ---- A process of its own, and a restart ----

now('Ctrl+C during an order ends the watcher at once, the update finishes its return, and the next watcher says its word', { plan: { next: '2.1.1', badHelp: ['2.1.1'], hold: true } }, async (f) => {
  const p = press();
  f.answer({ update: [p] });
  const w = f.start(['watch'], { group: true });
  await until(() => f.updates().length === 1, 20000);
  const t = Date.now();
  process.kill(-w.child.pid, 'SIGINT'); // a terminal sends it to the whole group
  await w.ended;
  assert.ok(Date.now() - t < 2000);
  assert.ok(alive(f.updates()[0].pid));
  f.release();
  await until(() => fs.existsSync(wordFile(p.order_id)), 30000);
  assert.equal(f.records().filter((r) => r.args[0] === 'install').length, 1);
  f.start(['watch']);
  await f.gets(p, 'ended', 'returned');
  assert.equal(f.updates().length, 1);
});

now('after a restart, a live update still reads `running` and holds a start, and then it gives its own word', { plan: { hold: true } }, async (f) => {
  const p = press();
  f.answer({ update: [p] });
  const w = f.start(['watch']);
  await until(() => f.updates().length === 1, 20000);
  w.child.kill('SIGKILL');
  await w.ended;
  const s = start();
  f.answer({ start: [s] });
  const n = f.looks();
  f.start(['watch']);
  await until(() => f.looks() >= n + 2, 20000);
  assert.ok(alive(f.updates()[0].pid));
  assert.equal(f.files()[0].state, 'running');
  assert.equal(f.jobRuns().length, 0);
  f.release();
  await f.gets(p, 'ended', 'unchanged');
  assert.deepEqual(f.told(p).filter((x) => x[0] !== 'running'), [['ended', 'unchanged']]);
});

now('after a restart, an order with no live process and no word reads `lost`, and it never runs again', {}, async (f) => {
  const at = new Date().toISOString();
  const [none, reused, words] = [press(), press(), press()];
  const base = { v: 1, agent: 'claude', org: ORG, state: 'running', takenAt: at, sentAt: null };
  claimOrder({ ...base, id: none.order_id }); // the watcher ended before the process began
  claimOrder({ ...base, id: reused.order_id, pid: process.pid, procStart: `${procStart(process.pid)}1` }); // the system gave the id to another process
  claimOrder({ ...base, id: words.order_id });
  fs.writeFileSync(wordFile(words.order_id), JSON.stringify({ state: 'ended', result: 'zq-vendor-words' })); // a file that a person changed
  f.start(['watch']);
  for (const p of [none, reused, words]) { await f.gets(p, 'ended', 'lost'); assert.deepEqual(f.told(p), [['ended', 'lost']]); }
  for (const p of [none, reused]) { f.answer({ update: [p] }); const n = f.looks(); await until(() => f.looks() >= n + 2, 20000); }
  assert.equal(f.updates().length, 0);
});

// ---- With the daily check (§20.7) ----

now('an order during the daily update reads `busy`, with one `update` call', { on: true, plan: { hold: true } }, async (f) => {
  f.start(['watch']);
  await until(() => f.updates().length === 1, 20000);
  const p = press();
  f.answer({ update: [p] });
  await f.gets(p, 'refused', 'busy');
  f.release();
  await f.done('unchanged');
  assert.equal(f.updates().length, 1);
});

now('a daily check during an order uses the try of that day and reads `busy`, with one `update` call', { plan: { hold: true } }, async (f) => {
  const p = press();
  f.answer({ update: [p] });
  f.start(['watch']);
  await until(() => f.updates().length === 1, 20000);
  assert.ok(!fs.existsSync(f.stamp), 'the order took no try');
  f.run(['config', 'dailyCliUpdate', 'on'], { env: PERSON });
  await f.done('busy');
  f.release();
  await f.gets(p, 'ended', 'unchanged');
  await sleep(1000);
  assert.equal(f.updates().length, 1);
});

// ---- When an order may run ----

now('`--once` and `--agent` with another CLI send no `claude`, and an order still runs while watching is off', {}, async (f) => {
  const said = () => f.bodies().map((b) => b.cli_updates ?? null);
  assert.equal(f.run(['watch', '--once', '--json']).code, 0);
  assert.deepEqual(said(), [null]);
  const limit = (agent) => ({ limit: { agent }, once: false });
  assert.equal(mayUpdate('claude', limit(null)), true);
  assert.equal(mayUpdate('claude', limit('claude')), true);
  assert.equal(mayUpdate('claude', limit('codex')), false); // no other CLI can be the limit today, so this is not a process test
  f.run(['watch', '--off']);
  const p = press();
  f.answer({ update: [p] });
  f.start(['watch']);
  await f.gets(p, 'ended', 'unchanged');
  assert.deepEqual(said().at(-1), ['claude']);
  assert.equal(f.updates().length, 1);
});

now('an administrator, another sign-in and a lost lock run nothing', {}, async (f) => {
  const make = (o) => { const lines = []; return Object.assign(newForeman({ machine: '0'.repeat(32), folders: [], agents: [], org: ORG, say: (t) => lines.push(t), mayUpdate: () => true, sys: { uid: 1000 }, ...o }), { lines }); };
  const admin = make({ sys: { uid: 0 } });
  const p = press();
  assert.equal(handleUpdate(admin, p), 'refused');
  assert.deepEqual(updateReport(ORG), { order_id: p.order_id, state: 'refused', result: 'admin' });
  assert.doesNotMatch(admin.lines.join('\n'), /No job starts here/);
  const n = readOrders().length;
  assert.equal(handleUpdate(make({ signedIn: () => false }), press()), 'dropped');
  const lost = make({});
  lost.holds = () => false;
  assert.equal(handleUpdate(lost, press()), 'dropped');
  assert.equal(handleUpdate(make({ mayUpdate: undefined }), press()), 'refused', 'with no consent, the answer is no');
  assert.equal(readOrders().length, n + 1);
  assert.equal(f.updates().length, 0);
});

now('no other organization gets a result, a result goes before a `running` state, and a file goes 7 days after Metorite had it', {}, async () => {
  const at = (n) => new Date(Date.UTC(2026, 0, n)).toISOString();
  const [far, live, over] = [press(), press(), press()].map((p) => p.order_id);
  claimOrder({ v: 1, id: far, agent: 'claude', org: OTHER, state: 'ended', result: 'updated', takenAt: at(1), sentAt: null });
  assert.equal(updateReport(ORG), null);
  assert.equal(updateReport(OTHER).order_id, far);
  claimOrder({ v: 1, id: live, agent: 'claude', org: ORG, state: 'running', pid: process.pid, procStart: procStart(process.pid), takenAt: at(2), sentAt: null });
  assert.deepEqual(updateReport(ORG), { order_id: live, state: 'running' });
  claimOrder({ v: 1, id: over, agent: 'claude', org: ORG, state: 'ended', result: 'failed', takenAt: at(3), sentAt: null });
  assert.equal(updateReport(ORG).order_id, over);
  assert.equal(refreshOrders({ now: Date.now, say: () => {}, notes: newNotes() }), false, 'a live process is not over');
  const e = JSON.parse(fs.readFileSync(orderFile(over), 'utf8'));
  fs.writeFileSync(orderFile(over), JSON.stringify({ ...e, sentAt: at(4) }));
  pruneOrders(Date.now() + 6 * DAY);
  assert.equal(readOrders().length, 3);
  pruneOrders(Date.now() + 8 * DAY);
  assert.deepEqual(readOrders().map((x) => x.id), [far, live], 'a result that Metorite has not had stays');
});
