// APP-4d (task 7340, metorite_forge.md §22.5, U26): the line of the window, "Update now", and the look after a press.
// Each case has a scratch base folder and a scratch Foreman home. The look gets its answers from a server on 127.0.0.1.
import test from 'node:test';
import assert from 'node:assert/strict';
import crypto from 'node:crypto';
import fs from 'node:fs';
import http from 'node:http';
import os from 'node:os';
import path from 'node:path';
import { sandbox } from './helpers.mjs';
import { ROUTES } from '../src/connection.mjs';
import { setSetting } from '../src/store.mjs';
import { getUpdate, newLook } from '../src/selfupdate/get.mjs';
import { due, places, readPress, readState, saveState } from '../src/selfupdate/state.mjs';
import { loopOf, updateNow, updateView } from '../src/selfupdate/window.mjs';
import { appVersion } from '../src/screen/follow.mjs';
import { screenState } from '../src/screen/state.mjs';
import { forgetAccount } from '../src/screen/account.mjs';
import { procStart } from '../src/tree.mjs';

const MIN = 60000; const HOUR = 60 * MIN; const DAY = 24 * HOUR;
const key = crypto.generateKeyPairSync('ed25519');
const KEYS = [key.publicKey.export({ format: 'der', type: 'spki' }).subarray(-32).toString('hex')];
const sha = (b) => crypto.createHash('sha256').update(b).digest('hex');
const AT = Date.parse('2027-02-01T00:00:00Z');

const world = (name, body) => test(name, { timeout: 60000 }, async () => {
  const root = fs.realpathSync.native(fs.mkdtempSync(path.join(os.tmpdir(), 'foreman-window-')));
  const was = { ...process.env }; const base = path.join(root, 'base'); const at = places(base);
  const w = {
    root, base, at, seen: [], answers: {},
    put(n, t) { const f = path.join(base, n); fs.mkdirSync(path.dirname(f), { recursive: true }); fs.writeFileSync(f, t); },
    save: (o) => saveState(base, /** @type {any} */ (readState(base)), o), state: () => /** @type {any} */ (readState(base)),
    press: (t) => w.put('update/press.json', JSON.stringify({ v: 1, at: t })),
    view: (o = {}) => updateView({ base, keys: KEYS, current: '0.1.0', now: AT, ...o }),
    offer(version = '0.2.0') {
      const files = { 'foreman.mjs': '// new', 'package.json': `{"version":"${version}"}` };
      const m = Buffer.from(JSON.stringify({ product: 'foreman', version, date: '2027-01-05T10:00:00Z', node: 20, files: Object.entries(files).map(([n, t]) => ({ platform: 'any', path: n, size: t.length, sha256: sha(t) })) }));
      w.answers = { [ROUTES.updatefile]: m, [ROUTES.updatesig]: crypto.sign(null, m, key.privateKey), [ROUTES.updateengine]: JSON.stringify({ files }) };
    },
    look: (o = {}) => getUpdate({ base, keys: KEYS, current: '0.1.0', now: () => AT, ...o }),
  };
  const server = http.createServer((req, res) => { res.shouldKeepAlive = false; w.seen.push(req.url); const a = w.answers[req.url]; res.writeHead(a ? 200 : 404); res.end(a ?? ''); });
  await new Promise((r) => { server.listen(0, '127.0.0.1', () => r(undefined)); });
  w.put('app/package.json', '{"version":"0.1.0"}');
  fs.mkdirSync(path.join(root, 'home'));
  Object.assign(process.env, { FOREMAN_HOME: path.join(root, 'home'), FOREMAN_TEST: '1', FOREMAN_METORITE_URL: `http://127.0.0.1:${/** @type {any} */ (server.address()).port}/mcp` });
  try { await body(w); } finally {
    server.closeAllConnections(); server.close();
    for (const k of Object.keys(process.env)) if (!(k in was)) delete process.env[k];
    Object.assign(process.env, was);
    fs.rmSync(root, { recursive: true, force: true, maxRetries: 5, retryDelay: 100 });
  }
});
const trial = (o = {}) => ({ id: 'aa', version: '0.2.0', from: '0.1.0', by: '1\nx', at: AT - 2 * HOUR, home: 'h', limit: 1, service: 's', outcome: null, ...o });

world('U26 with no key or no installed program, no line, no button and no press', (w) => {
  assert.equal(w.view({ keys: [] }), null);
  assert.equal(updateView({ base: w.base, current: '0.1.0' }), null, 'the key list of this program is empty');
  assert.equal(w.view({ base: null }), null);
  const no = (o, re) => assert.throws(() => updateNow(() => assert.fail('asked'), { base: w.base, keys: KEYS, env: {}, runs: () => 'service', ...o }), re);
  no({ keys: [] }, /does not update itself/); no({ keys: undefined }, /does not update itself/); no({ base: null }, /does not update itself/);
  no({ env: { CLAUDECODE: '1' } }, /A person must ask/);
  no({ runs: () => null }, /service does not run/);
  no({ runs: () => 'terminal' }, /^Error: Only the Foreman service takes an update, .*runs in a terminal\. Close it, then run: foreman service install$/);
  setSetting('autoUpdate', 'off'); no({}, /Updates are off/); assert.deepEqual(w.view(), { text: 'Updates are off.', holds: false, ask: false, run: 'config autoUpdate on' }); setSetting('autoUpdate', 'on');
  w.save({ phase: 'trial', trial: trial() }); no({}, /checks its new version/);
  fs.writeFileSync(w.at.state, '{'); no({}, /cannot read/); assert.deepEqual([w.view().ask, w.view().run], [false, 'install']);
  assert.equal(fs.existsSync(w.at.press), false);
  assert.deepEqual(w.seen, []);
});

world('U26 a press saves its time in its own file, and the window says that Foreman looks', (w) => {
  const said = [];
  assert.equal(updateNow((d, t) => said.push(d, t), { base: w.base, keys: KEYS, env: {}, runs: () => 'service' }), 0);
  assert.equal(fs.existsSync(w.at.state), false, 'only the watcher writes the state');
  const at = readPress(w.base); assert.ok(Math.abs(Date.now() - Number(at)) < 10000);
  assert.deepEqual(said[0], { asked: true });
  const v = w.view({ now: at, working: 1 }); assert.match(v.text, /You asked for an update\..*It stops no agent/); assert.equal(v.ask, false, 'one press is enough');
  assert.equal(w.view({ now: Number(at) + 11 * MIN }).ask, true, 'no watcher took it, so the button comes back');
  w.save({ pressed: at, lastLook: at, last: null }); assert.match(w.view({ now: at }).text, /looks for a new version now/);
  for (const t of ['{', '{"v":2,"at":1}', '{"v":1,"at":"x"}']) { fs.writeFileSync(w.at.press, t); assert.equal(readPress(w.base), null, t); }
});

world('U26 the line of the window in each state', (w) => {
  const is = (o, re, ask, holds = false) => { const v = w.view(o); assert.match(v.text, re); assert.deepEqual([v.ask, v.holds], [ask, holds], v.text); };
  is({}, /^Foreman looks for new versions by itself\.$/, true);
  w.save({ phase: 'trial', trial: trial() }); is({}, /checks its new version 0\.2\.0 now\. New agents wait/, false, true);
  w.save({ trial: trial({ outcome: 'back', why: 'down' }) }); is({ current: '0.2.0' }, /goes back to version 0\.1\.0\. New agents wait until then/, false, true);
  setSetting('autoUpdate', 'off'); is({}, /New agents wait/, false, true); setSetting('autoUpdate', 'on'); // a trial that runs goes on
  w.save({ phase: 'none' }); is({}, /could not prove version 0\.2\.0 here, so version 0\.1\.0 came back\. It tries again later/, true);
  w.save({ refused: ['0.2.0'] }); is({}, /came back\. It does not take that version again\.$/, false);
  w.save({ date: new Date(AT - 61 * DAY).toISOString() }); is({}, /^This Foreman is old.*It does not take that version again/, false); w.save({ date: null });
  is({ current: '0.2.0' }, /^Foreman looks for new versions by itself\.$/, true); // a person installed it by hand
  w.save({ trial: trial({ outcome: 'stays' }) }); is({ current: '0.2.0' }, /did not finish/, false); assert.equal(w.view({ current: '0.2.0' }).run, 'install');
  w.save({ refused: [], trial: trial({ outcome: 'proven' }), last: { why: 'ready', version: '0.2.0' } }); is({ current: '0.2.0' }, /by itself\. It went in 2 h ago\.$/, true);
  w.save({ lastLook: AT - HOUR, last: { why: 'same', version: '0.2.0' } }); is({ current: '0.2.0' }, /^This is the newest version\. Foreman looked 1 h ago\./, true);
  w.save({ trial: null, last: { why: 'refused_version', version: '0.3.0' } }); is({}, /Version 0\.3\.0 could not prove itself.*does not take it again/, false);
  // After an install by hand, the last look says nothing about this program.
  for (const why of ['refused_version', 'old_node', 'other_app', 'same']) {
    w.save({ last: { why, version: '0.3.0' } });
    if (why !== 'same') { is({ current: '0.3.0' }, /^Foreman looks for new versions by itself\.$/, true); is({ current: '0.2.9' }, /Version 0\.3\.0/, why !== 'refused_version'); }
    is({ current: '0.4.0' }, /^Foreman looks for new versions by itself\.$/, true);
  }
  for (const why of ['replay', 'downgrade']) { w.save({ last: { why, version: null } }); is({}, /offers an older version.*does not take it/, true); }
  w.save({ last: { why: 'old_node', version: '0.3.0' } }); is({}, /needs a newer Node/, true);
  w.save({ last: { why: 'other_app', version: '0.3.0' } }); is({}, /has no app for this PC/, true);
  w.save({ last: { why: 'failed', version: null }, nextTry: AT + 20 * MIN }); is({}, /did not work\. Foreman looks again in 20 min/, true);
  w.save({ last: { why: 'same', version: '0.1.0' }, nextTry: null, date: new Date(AT - 61 * DAY).toISOString() }); is({}, /^This Foreman is old/, true);
  w.save({ date: new Date(AT - 59 * DAY).toISOString() }); is({}, /newest version/, true);
  w.put('app.new/package.json', '{"version":"0.2.0"}'); w.save({ phase: 'ready' });
  is({}, /^Version 0\.2\.0 is here\. It goes in when no agent works\.$/, true);
  is({ working: 1 }, /1 agent works now/, true); is({ working: 3 }, /3 agents work now/, true);
  w.save({ swaps: { version: '0.2.0', n: 1, next: AT + 10 * MIN } }); is({}, /tries again in 10 min/, true);
  w.press(5); w.save({ pressed: 5 }); is({}, /when no agent works\.$/, false); // the press skips that wait
  w.save({ pressUsed: 5 }); is({}, /tries again in 10 min/, true);
});

world('U26 one press skips the wait of the look one time, and each check stays', async (w) => {
  w.offer(); w.save({ lastLook: AT - MIN, nextTry: AT + HOUR, failures: 3 });
  assert.deepEqual([await w.look(), w.seen.length], [{ result: 'wait' }, 0]);
  w.press(7);
  assert.equal((await w.look()).result, 'ready');
  assert.deepEqual([w.state().pressed, w.state().last, w.state().pressUsed], [7, { why: 'ready', version: '0.2.0' }, undefined], 'the swap can still use it');
  w.seen.length = 0; assert.deepEqual([await w.look(), w.seen.length], [{ result: 'wait' }, 0], 'one press, one look');
  // A refused version and one below the replay limit never come in, whatever a person presses.
  w.save({ phase: 'none', refused: ['0.2.0'] }); fs.rmSync(w.at.next, { recursive: true });
  w.press(8); assert.deepEqual(await w.look(), { result: 'nothing', why: 'refused_version', version: '0.2.0' });
  assert.deepEqual([w.state().last.why, w.state().pressUsed, fs.existsSync(w.at.next)], ['refused_version', 8, false]);
  assert.match(w.view().text, /does not take it again/);
  w.save({ refused: [], floor: '0.3.0' }); w.press(9); assert.equal((await w.look()).why, 'replay');
  assert.match(w.view().text, /older version/); assert.equal(fs.existsSync(w.at.next), false);
  // A look that failed says so, and the press is over.
  w.answers = {}; w.press(10); assert.equal((await w.look()).result, 'failed'); assert.equal(w.state().last.why, 'failed'); assert.equal((await w.look()).result, 'wait');
  w.press(11); w.save({ phase: 'trial' }); w.seen.length = 0; assert.equal((await w.look()).result, 'off'); assert.equal(w.seen.length, 0);
  assert.equal(due(/** @type {any} */ ({ ...w.state(), phase: 'none' }), null, AT, null), false);
  // No key: a press makes no request.
  w.save({ phase: 'none' }); assert.equal((await w.look({ keys: [] })).result, 'off'); assert.equal(w.seen.length, 0);
});

world('U26 the timer of the watcher sees a press, and a terminal takes none', async (w) => {
  w.offer(); w.save({ lastLook: Date.now(), nextTry: Date.now() + HOUR }); w.press(3);
  const look = (yes) => newLook({ base: w.base, say: () => {}, service: async () => yes, keys: KEYS, current: '0.1.0', npm: false });
  await look(false).look(); assert.deepEqual([w.seen.length, w.state().pressed], [0, undefined]);
  await look(true).look(); assert.equal(w.state().phase, 'ready');
});

world('U26 the loop of this home: the service, a terminal, or nobody', (w) => {
  const lock = path.join(process.env.FOREMAN_HOME, 'forge', 'loop.lock');
  const of = (state) => loopOf({ platform: 'linux', home: w.root, env: {}, run: (_cmd, args) => ({ status: 0, stdout: args.includes('is-active') ? `${state}\n` : '' }) });
  assert.equal(of('active'), null, 'no loop holds this home');
  fs.mkdirSync(path.dirname(lock), { recursive: true }); fs.writeFileSync(lock, JSON.stringify({ pid: process.pid, start: procStart(process.pid), instance: 'x' }));
  assert.deepEqual([of('active'), of('inactive')], ['service', 'terminal']);
});

world('U26 the app hears its version only with a key, and with no open trial', (w) => {
  assert.equal(appVersion({ base: w.base, keys: KEYS }), '0.1.0');
  assert.equal(appVersion({ base: w.base }), null, 'the key list of this program is empty');
  assert.equal(appVersion({ base: null, keys: KEYS }), null);
  w.save({ phase: 'trial', trial: trial() }); assert.equal(appVersion({ base: w.base, keys: KEYS }), null);
});

world('U26 the state of the page holds the line, the hold and the command of the button', async (w) => {
  const sb = sandbox(); const home = process.env.FOREMAN_HOME;
  Object.assign(process.env, sb.env, { FOREMAN_HOME: home }); forgetAccount();
  try {
    const of = async (o = {}) => (await screenState([], { base: w.base, keys: KEYS, ...o })).update;
    assert.equal(await of({ keys: undefined }), null, 'the key list of this program is empty');
    assert.deepEqual(await of(), { text: 'Foreman looks for new versions by itself.', holds: false, ask: true, command: 'foreman update --now' });
    w.save({ last: { why: 'refused_version', version: '0.3.0' } });
    const no = await of(); assert.deepEqual([no.ask, no.holds, no.command], [false, false, null]); assert.match(no.text, /does not take it again/);
    w.save({ phase: 'trial', trial: trial() });
    const now = await of(); assert.deepEqual([now.ask, now.holds, now.command], [false, true, null]); assert.match(now.text, /New agents wait/);
    assert.equal(await of({ quiet: true }), null, 'the tray needs no line');
  } finally { forgetAccount(); sb.cleanup(); }
});

test('U26 foreman update --now: this program holds no key, so it refuses and says what to do', { timeout: 60000 }, () => {
  const sb = sandbox();
  try {
    const r = sb.run(['update', '--now', '--json'], { env: { CLAUDECODE: '', CLAUDE_CODE_ENTRYPOINT: '' } });
    assert.equal(r.code, 1); assert.match(r.out + r.err, /does not update itself|A person must ask/);
  } finally { sb.cleanup(); }
});
