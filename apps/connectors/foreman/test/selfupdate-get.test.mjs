// APP-4c-1 (task 7340, metorite_forge.md §21.5, U12 to U18): the look for a new Foreman and its download to `app.new`.
// Each case has a server of its own on 127.0.0.1, a throw-away key in memory, a temporary base folder and a Foreman home.
import test from 'node:test';
import assert from 'node:assert/strict';
import crypto from 'node:crypto';
import fs from 'node:fs';
import http from 'node:http';
import os from 'node:os';
import path from 'node:path';
import zlib from 'node:zlib';
import { fileURLToPath } from 'node:url';
import { FOREMAN, WIN, sandbox } from './helpers.mjs';
import { ROUTES } from '../src/connection.mjs';
import { readUpdate, UPDATE_LIMITS } from '../src/metorite.mjs';
import { isServiceWatcher, LABEL, UNIT } from '../src/service.mjs';
import { setSetting, settings } from '../src/store.mjs';
import { UPDATE_KEYS } from '../src/selfupdate/keys.mjs';
import { due, places, readState, saveState, waitMs } from '../src/selfupdate/state.mjs';
import { getUpdate, hintOf, newLook, updatesOn, watchUpdate } from '../src/selfupdate/get.mjs';
import { uninstall } from '../src/setup.mjs';
import { cycle, journalFile, newForeman } from '../src/forge.mjs';
import { forge, MACHINE, ME, newToken } from './forge-helpers.mjs';

const MIN = 60000; const DAY = 24 * 60 * MIN;
const pair = () => { const k = crypto.generateKeyPairSync('ed25519'); return { secret: k.privateKey, hex: k.publicKey.export({ format: 'der', type: 'spki' }).subarray(-32).toString('hex') }; };
const [main, stranger] = [pair(), pair()];
const sha = (b) => crypto.createHash('sha256').update(b).digest('hex');
const PROGRAM = { 'foreman.mjs': '// new é', 'package.json': '{"version":"0.2.0"}', 'src/a.mjs': '' };
const APP = Buffer.from([0x4d, 0x5a, 0xff, 0x00]);
const entry = (name, bytes, platform = 'any') => ({ platform, path: name, size: Buffer.byteLength(bytes), sha256: sha(bytes) });
const FILES = Object.entries(PROGRAM).map(([n, t]) => entry(n, t));
const EXE = entry('foreman-app.exe', APP, 'win32-x64');
const PATHS = { file: ROUTES.updatefile, sig: ROUTES.updatesig, engine: ROUTES.updateengine, app: ROUTES.updateapp };

/** One case: a server, a base folder with a program, and a home. Every other gate is open, so each case closes one. */
const world = (name, body) => test(name, { timeout: 60000 }, async () => {
  const root = fs.realpathSync.native(fs.mkdtempSync(path.join(os.tmpdir(), 'foreman-get-')));
  const was = { ...process.env };
  const w = {
    root, base: path.join(root, 'base'), home: path.join(root, 'home'), seen: [], at: Date.parse('2027-02-01T00:00:00Z'), answers: {},
    /** Serve an offer. `engine` and `app` replace what the server gives. */
    offer({ engine, app = APP, by = main, files = [...FILES, EXE], ...o } = {}) {
      const bytes = Buffer.from(JSON.stringify({ product: 'foreman', version: '0.2.0', date: '2027-01-05T10:00:00Z', node: 20, files, ...o }));
      w.answers = { [PATHS.file]: bytes, [PATHS.sig]: crypto.sign(null, bytes, by.secret), [PATHS.engine]: Buffer.from(typeof engine === 'string' ? engine : JSON.stringify({ files: engine ?? PROGRAM })), [PATHS.app]: app };
    },
    look: (o = {}) => getUpdate({ base: w.base, hint: '0.2.0', keys: [main.hex], current: '0.1.0', platform: 'win32-x64', node: '22.4.1', now: () => w.at, ...o }),
    paths: () => w.seen.splice(0).map((r) => r.url),
    state: () => JSON.parse(fs.readFileSync(places(w.base).state, 'utf8')),
    put(name, text) { const f = path.join(w.base, name); fs.mkdirSync(path.dirname(f), { recursive: true }); fs.writeFileSync(f, text); },
    next: () => { try { return fs.readdirSync(places(w.base).next, { recursive: true, withFileTypes: true }).filter((e) => e.isFile()).map((e) => path.relative(places(w.base).next, path.join(e.parentPath ?? e.path, e.name)).replaceAll('\\', '/')).sort(); } catch { return null; } },
  };
  const server = http.createServer((req, res) => {
    w.seen.push({ url: req.url, method: req.method, headers: req.headers });
    const a = w.answers[req.url];
    if (typeof a === 'function') return a(res);
    res.writeHead(a ? 200 : 404); return res.end(a ?? '');
  });
  await new Promise((r) => { server.listen(0, '127.0.0.1', () => r(undefined)); });
  fs.mkdirSync(w.home, { recursive: true });
  for (const [n, t] of [['app/foreman.mjs', '// old'], ['app/command.txt', 'foreman\n'], ['app/engine.json', '{"node":"n"}']]) w.put(n, t);
  Object.assign(process.env, { FOREMAN_HOME: w.home, FOREMAN_TEST: '1', FOREMAN_METORITE_URL: `http://127.0.0.1:${server.address().port}/mcp` });
  w.offer();
  try { await body(w); } finally {
    server.closeAllConnections(); server.close();
    for (const k of Object.keys(process.env)) if (!(k in was)) delete process.env[k];
    Object.assign(process.env, was);
    fs.rmSync(root, { recursive: true, force: true, maxRetries: 5, retryDelay: 100 });
  }
});
const ENGINE = [...FILES.map((f) => f.path), 'command.txt', 'engine.json'].sort();

world('U16 U17 a machine with no app takes the engine only, and its local files come along', async (w) => {
  assert.deepEqual(await w.look(), { result: 'ready', version: '0.2.0' });
  assert.deepEqual(w.paths(), [PATHS.file, PATHS.sig, PATHS.engine]);
  assert.deepEqual(w.next(), ENGINE);
  const at = places(w.base);
  assert.equal(fs.readFileSync(path.join(at.next, 'foreman.mjs'), 'utf8'), PROGRAM['foreman.mjs']);
  assert.equal(fs.readFileSync(path.join(at.next, 'command.txt'), 'utf8'), 'foreman\n');
  assert.equal(fs.readFileSync(path.join(at.next, 'engine.json'), 'utf8'), '{"node":"n"}');
  assert.deepEqual([fs.readFileSync(at.manifest), fs.readFileSync(at.signature)], [w.answers[PATHS.file], w.answers[PATHS.sig]]);
  assert.equal(fs.readFileSync(path.join(at.app, 'foreman.mjs'), 'utf8'), '// old', 'nothing is swapped');
  const s = w.state();
  assert.deepEqual([s.phase, s.floor, s.date, s.failures, s.nextTry], ['ready', '0.2.0', '2027-01-05T10:00:00Z', 0, null]);
  assert.deepEqual(fs.readdirSync(w.home), [], 'and the home of Foreman holds nothing of it');
});

world('U16 a machine with the app takes both, and an offer that does not fit gives nothing', async (w) => {
  w.put('app/foreman-app.exe', 'old');
  assert.equal((await w.look()).result, 'ready');
  assert.deepEqual(w.paths(), [PATHS.file, PATHS.sig, PATHS.engine, PATHS.app]);
  assert.deepEqual(w.next(), [...ENGINE, 'foreman-app.exe'].sort());
  assert.ok(fs.readFileSync(path.join(places(w.base).next, 'foreman-app.exe')).equals(APP));
  const other = async (files, o = {}) => { w.at += DAY; w.offer({ version: '0.3.0', files }); const r = await w.look(o); assert.deepEqual([r.result, r.why], ['nothing', 'other_app']); assert.deepEqual(w.paths(), [PATHS.file, PATHS.sig]); };
  await other(FILES);
  fs.rmSync(path.join(places(w.base).app, 'foreman-app.exe'));
  await other([...FILES, EXE, entry('b.exe', APP, 'win32-x64')]);
  await other([...FILES, entry('b.exe', APP, 'win32-x64')]);
  await other([...FILES, entry('foreman-app.exe', APP, 'linux-x64')], { platform: 'linux-x64' });
  for (const n of ['Foreman-App.exe', 'command.txt', 'ENGINE.json', 'command.txt/x']) await other([...FILES, entry(n, 'x')]);
  assert.equal(w.state().floor, '0.3.0', 'the version was verified');
  assert.deepEqual(w.next(), [...ENGINE, 'foreman-app.exe'].sort(), 'the older download stays');
});

world('U17 one bad thing in the download drops all of it', async (w) => {
  const engines = {
    'an extra name': { ...PROGRAM, 'src/more.mjs': 'x' }, 'a path outside': { ...PROGRAM, '../evil.mjs': 'x' }, 'the app inside the engine': { ...PROGRAM, 'foreman-app.exe': 'x' },
    'a value that is no text': { ...PROGRAM, 'src/a.mjs': null }, 'a list': { ...PROGRAM, 'src/a.mjs': ['x'] }, 'a wrong hash': { ...PROGRAM, 'foreman.mjs': '// bad é' }, 'a file is not there': { 'foreman.mjs': PROGRAM['foreman.mjs'], 'package.json': PROGRAM['package.json'] },
    'no JSON': 'x', 'a list of files': '{"files":[]}', 'no files': '{}', null: 'null', 'the name __proto__': `{"files":{"__proto__":"x",${JSON.stringify(PROGRAM).slice(1)}}`,
  };
  for (const [note, engine] of Object.entries(engines)) {
    w.at += 2 * DAY;
    w.offer({ engine });
    assert.deepEqual(await w.look(), { result: 'failed', why: 'bad_files' }, note);
    assert.equal(w.next(), null, note);
    assert.ok(!fs.existsSync(places(w.base).manifest), note);
  }
  assert.ok(!fs.existsSync(path.join(w.base, 'evil.mjs')) && !fs.existsSync(path.join(w.root, 'evil.mjs')));
  assert.deepEqual(w.state().refused, [], 'a failed download never refuses the version');
  w.put('app/foreman-app.exe', 'old');
  w.offer({ engine: { ...PROGRAM, 'foreman-app.exe': 'x' } });
  w.at += 2 * DAY;
  w.paths();
  assert.equal((await w.look()).why, 'bad_files', 'the engine names the app, and the real app could hide it');
  assert.deepEqual(w.paths(), [PATHS.file, PATHS.sig, PATHS.engine]);
  w.offer({ app: Buffer.from([0x4d, 0x5a, 0xff, 0x01]) });
  w.at += 2 * DAY;
  assert.equal((await w.look()).why, 'bad_files');
  assert.equal(w.next(), null);
});

world('U17 a write that fails leaves no app.new, and a newer offer replaces an older one', async (w) => {
  assert.equal((await w.look()).result, 'ready');
  w.put('app.new/left.txt', 'x');
  const newer = { ...PROGRAM, 'package.json': '{"version":"0.3.0"}' };
  w.offer({ version: '0.3.0', engine: newer, files: Object.entries(newer).map(([n, t]) => entry(n, t)) });
  w.at += 11 * MIN;
  assert.equal((await w.look({ hint: '0.3.0' })).version, '0.3.0');
  assert.deepEqual(w.next(), ENGINE, 'no old file is left');
  const last = { ...PROGRAM, 'package.json': '{"version":"0.4.0"}' };
  w.offer({ version: '0.4.0', engine: last, files: Object.entries(last).map(([n, t]) => entry(n, t)) });
  fs.rmSync(path.join(w.base, 'app', 'command.txt')); fs.mkdirSync(path.join(w.base, 'app', 'command.txt')); // it cannot be copied
  w.at += 11 * MIN;
  assert.equal((await w.look({ hint: '0.4.0' })).result, 'failed');
  assert.equal(w.next(), null);
  assert.deepEqual([w.state().phase, w.state().failures], ['none', 1]);
});

world('U13 an empty key list, autoUpdate off, a bad settings file, a bad state and a trial make no request, also with latest', async (w) => {
  assert.deepEqual([...UPDATE_KEYS], []);
  const none = async (o, note) => {
    assert.deepEqual(await w.look(o), { result: 'off' }, note);
    const l = newLook({ base: w.base, say: () => {}, service: async () => true, keys: [main.hex], current: '0.1.0', platform: 'win32-x64', now: () => w.at, ...o });
    l.heard('0.2.0'); await l.look();
    assert.deepEqual(w.paths(), [], note);
  };
  await none({ keys: undefined }, 'the real list');
  await none({ keys: [] }, 'no key');
  await none({ keys: [main.hex, 'x'] }, 'a bad key');
  assert.ok(!fs.existsSync(places(w.base).dir), 'and it writes nothing');
  setSetting('autoUpdate', 'off');
  await none({}, 'off');
  const file = path.join(w.home, 'settings.json');
  for (const text of ['{', '', 'null', '[]', '1', '{"autoUpdate":"on"}', '{"autoUpdate":null}']) { fs.writeFileSync(file, text); await none({}, `settings ${text}`); }
  fs.rmSync(file);
  const state = places(w.base).state;
  saveState(w.base, readState(w.base), {});
  const good = fs.readFileSync(state, 'utf8');
  for (const text of ['', '{', 'null', '[]', '{}', ...[{ v: 2 }, { floor: 'x' }, { floor: undefined }, { refused: null }, { refused: ['x'] }, { phase: 'other' }, { phase: 'trial' }, { lastLook: 'x' }, { failures: -1 }, { nextTry: '1' }, { date: 5 }, { lastHint: '1' }].map((o) => JSON.stringify({ ...JSON.parse(good), ...o }))]) {
    fs.writeFileSync(state, text);
    await none({}, `state ${text}`);
    assert.equal(fs.readFileSync(state, 'utf8'), text, 'and it does not write over it');
  }
  fs.rmSync(state); fs.mkdirSync(state);
  await none({}, 'a state that is a folder');
  fs.rmSync(state, { recursive: true });
  assert.equal((await w.look()).result, 'ready', 'a missing state is a first start');
});

world('U13 autoUpdate is on by default, a bad file stays off after a save, and only a person turns it on', async (w) => {
  assert.equal(settings().autoUpdate, true);
  fs.writeFileSync(path.join(w.home, 'settings.json'), '{"autoUp');
  setSetting('maxRunning', '3');
  assert.deepEqual([settings().maxRunning, settings().autoUpdate], [3, false]);
  assert.throws(() => setSetting('autoUpdate', 'yes'), /must be on or off/);
  const sb = sandbox({ allow: false });
  const agent = { CLAUDECODE: '1' }; const person = { CLAUDECODE: '', CODEX_SANDBOX: '', CODEX_THREAD_ID: '', GEMINI_CLI: '' };
  const config = (v, env) => sb.run(['config', ...(v ? ['autoUpdate', v] : []), '--json'], { env });
  try {
    assert.equal(config('off', agent).json.autoUpdate, false);
    assert.match(config('on', agent).json.error, /A person must turn on the updates of Foreman/);
    assert.equal(config('', agent).json.autoUpdate, false);
    assert.equal(config('on', person).json.autoUpdate, true);
  } finally { sb.cleanup(); }
});

world('U14 no request holds a token, each is a GET of a fixed address, and no redirect is followed', async (w) => {
  w.put('app/foreman-app.exe', 'old');
  await w.look();
  assert.equal(w.seen.length, 4);
  for (const r of w.seen) { assert.equal(r.method, 'GET'); assert.ok(!('authorization' in r.headers) && !('cookie' in r.headers)); assert.doesNotMatch(JSON.stringify(r.headers), /bearer|mbt_/i); }
  w.paths();
  for (const [route, url] of Object.entries(ROUTES).filter(([k]) => k.startsWith('update'))) {
    w.answers = { [url]: (res) => { res.writeHead(302, { Location: '/evil' }); res.end(); }, '/evil': Buffer.from('x') };
    await assert.rejects(readUpdate(/** @type {any} */ (route)), (e) => e.kind === 'redirect');
    assert.deepEqual(w.paths(), [url]);
  }
});

world('U14 the limit of bytes counts what comes after the encoding, and the end of the watcher ends a stalled body', async (w) => {
  const M = 1024 * 1024;
  assert.deepEqual(UPDATE_LIMITS, { updatefile: { ms: 20000, bytes: 256 * 1024 }, updatesig: { ms: 20000, bytes: 64 }, updateengine: { ms: 600000, bytes: 128 * M }, updateapp: { ms: 600000, bytes: 128 * M } });
  const packed = (n) => (res) => { res.writeHead(200, { 'Content-Encoding': 'gzip' }); res.end(zlib.gzipSync(Buffer.alloc(n, 32))); };
  w.answers = { [PATHS.file]: packed(256 * 1024) };
  assert.equal((await readUpdate('updatefile')).length, 256 * 1024);
  w.answers = { [PATHS.file]: packed(256 * 1024 + 1), [PATHS.sig]: Buffer.alloc(65) };
  await assert.rejects(readUpdate('updatefile'), (e) => e.kind === 'down');
  await assert.rejects(readUpdate('updatesig'), (e) => e.kind === 'down');
  w.answers = { [PATHS.engine]: (res) => { res.writeHead(200); res.write('{'); } };
  const end = new AbortController();
  setTimeout(() => end.abort(), 300);
  const from = Date.now();
  await assert.rejects(readUpdate('updateengine', end.signal), (e) => e.kind === 'down');
  await assert.rejects(readUpdate('updateengine', end.signal), 'an end that came before');
  assert.ok(Date.now() - from < 10000);
});

test('U14 the time limit ends a stalled body', { timeout: 20000 }, async (t) => {
  const server = http.createServer((q, res) => { res.writeHead(200); res.write('{'); });
  await new Promise((r) => { server.listen(0, '127.0.0.1', () => r(undefined)); });
  const was = { ...process.env };
  Object.assign(process.env, { FOREMAN_TEST: '1', FOREMAN_METORITE_URL: `http://127.0.0.1:${server.address().port}/mcp` });
  const real = globalThis.setTimeout;
  /** @type {number[]} */ const asked = [];
  t.mock.method(globalThis, 'setTimeout', (f, ms, ...a) => { if ([20000, 600000].includes(ms)) { asked.push(ms); return real(f, 200); } return real(f, ms, ...a); });
  try {
    await assert.rejects(readUpdate('updatefile'), (e) => e.kind === 'down');
    await assert.rejects(readUpdate('updateapp'), (e) => e.kind === 'down');
    assert.ok(asked.includes(20000) && asked.includes(600000));
  } finally {
    server.closeAllConnections(); server.close();
    for (const k of ['FOREMAN_TEST', 'FOREMAN_METORITE_URL']) if (was[k] === undefined) delete process.env[k]; else process.env[k] = was[k];
  }
});

world('U12 a hint that led to nothing is looked at one time in 24 hours, unless it changes', async (w) => {
  const LOOK = [PATHS.file, PATHS.sig];
  const step = async (ms, hint) => { w.at += ms; await w.look({ hint }); return w.paths(); };
  w.offer({ version: '0.1.0' }); // the server names a version that its update file does not have
  assert.deepEqual(await step(0, '0.2.0'), LOOK);
  for (const ms of [MIN, 10 * MIN, 12 * 60 * MIN]) assert.deepEqual(await step(ms, '0.2.0'), []);
  assert.deepEqual(await step(0, '0.2.1'), LOOK, 'another hint');
  assert.deepEqual(await step(9 * MIN, '0.2.2'), [], 'two looks are 10 minutes apart');
  assert.deepEqual(await step(MIN, '0.2.2'), LOOK);
  assert.deepEqual(await step(DAY - 1, null), []);
  assert.deepEqual(await step(1, null), LOOK, 'with no hint, one time in 24 hours');
  w.answers = {}; // the server has no update file
  assert.deepEqual(await step(DAY, '0.2.2'), [PATHS.file]);
  assert.deepEqual(await step(DAY - MIN, '0.2.2'), []);
});

world('U12 the same latest after a good download makes no request, and the next day only the update file comes', async (w) => {
  assert.equal((await w.look()).result, 'ready');
  w.paths();
  for (let n = 0; n < 5; n += 1) { w.at += 60 * MIN; assert.equal((await w.look()).result, 'wait'); }
  assert.deepEqual(w.paths(), []);
  w.at += DAY;
  assert.deepEqual(await w.look(), { result: 'nothing', why: 'ready', version: '0.2.0' });
  assert.deepEqual(w.paths(), [PATHS.file, PATHS.sig]);
  assert.equal(w.state().phase, 'ready');
  fs.rmSync(places(w.base).next, { recursive: true }); // the installer removes it
  w.at += DAY;
  assert.equal((await w.look()).result, 'ready');
});

world('U18 the wait after a failed download grows to 24 hours, and a new start keeps it', async (w) => {
  assert.deepEqual([1, 2, 3, 7, 8, 9, 5000].map((n) => waitMs(n) / MIN), [10, 20, 40, 640, 1280, 1440, 1440]);
  delete w.answers[PATHS.engine];
  let wait = 10 * MIN;
  for (let n = 1; n <= 3; n += 1) {
    assert.deepEqual(await w.look(), { result: 'failed', why: 'down' });
    w.paths();
    assert.deepEqual([w.state().failures, w.state().nextTry - w.at], [n, wait]);
    w.at += wait - 1;
    // Each call reads the state again, as a new start does. A changed hint does not end the wait.
    for (const hint of ['0.2.0', '0.2.5', null]) assert.equal((await w.look({ hint })).result, 'wait');
    assert.deepEqual(w.paths(), []);
    w.at += 1; wait *= 2;
  }
  w.answers = {}; // also a try that does not get the update file
  assert.equal((await w.look()).result, 'failed');
  assert.deepEqual([w.state().failures, w.state().nextTry - w.at], [4, 80 * MIN]);
  w.at += 80 * MIN;
  w.offer();
  assert.equal((await w.look({ hint: null })).result, 'ready');
  assert.deepEqual([w.state().failures, w.state().nextTry], [0, null]);
});

world('U18 the wait counts from the end of a long download, and it is on disk before the download starts', async (w) => {
  w.answers[PATHS.engine] = (res) => { w.during = w.state(); w.at += 15 * MIN; res.writeHead(500); res.end(); };
  assert.equal((await w.look()).result, 'failed');
  assert.deepEqual([w.during.failures, w.during.nextTry], [1, w.at - 5 * MIN], 'a crash here keeps a wait');
  assert.equal(w.state().nextTry, w.at + 10 * MIN);
});

world('U15 a verified version and its date are saved first, also when this machine cannot take it, and an older one never comes', async (w) => {
  w.answers[PATHS.engine] = (res) => { w.during = w.state(); res.writeHead(500); res.end(); };
  await w.look();
  assert.deepEqual([w.during.floor, w.during.date, w.during.lastLook, w.during.lastHint], ['0.2.0', '2027-01-05T10:00:00Z', w.at, '0.2.0']);
  w.offer({ version: '0.9.0', node: 99, date: '2026-12-01T00:00:00Z' });
  w.at += DAY;
  assert.equal((await w.look()).why, 'old_node');
  assert.deepEqual([w.state().floor, w.state().date], ['0.9.0', '2027-01-05T10:00:00Z'], 'the highest and the newest');
  w.offer({ version: '0.8.0' });
  w.at += DAY;
  assert.equal((await w.look()).why, 'replay');
  w.offer({ version: '0.9.1', by: stranger });
  w.at += DAY;
  assert.equal((await w.look()).why, 'bad_signature');
  assert.equal(w.state().floor, '0.9.0');
  saveState(w.base, readState(w.base), { refused: ['0.9.2'] });
  w.offer({ version: '0.9.2' });
  w.at += DAY;
  assert.equal((await w.look()).why, 'refused_version');
  assert.equal(w.next(), null);
});

world('U15 a state that cannot be saved stops the update before a request', async (w) => {
  if (WIN) w.put('update', 'a file is in the place of the folder'); else fs.symlinkSync('/nowhere/update', path.join(w.base, 'update')); // it reads as a first start
  assert.equal((await w.look()).result, 'failed');
  assert.deepEqual(w.paths(), []);
});

world('U15 the state keeps each key that this version does not know', async (w) => {
  saveState(w.base, readState(w.base), /** @type {any} */ ({ trial: 'ab12', returns: 2, reason: { a: 1 } }));
  assert.equal((await w.look()).result, 'ready');
  const s = w.state();
  assert.deepEqual([s.trial, s.returns, s.reason, s.phase], ['ab12', 2, { a: 1 }, 'ready']);
  const text = ['state', 'get'].map((n) => fs.readFileSync(new URL(`../src/selfupdate/${n}.mjs`, import.meta.url), 'utf8')).join('');
  assert.equal(text.match(/writeJson\(/g)?.length, 1, 'one place writes the state');
});

test('U12 a clock that jumped does not stop the looks', () => {
  const s = { v: 1, floor: null, date: null, refused: [], phase: 'none', lastLook: null, lastHint: null, failures: 0, nextTry: null };
  const now = 1e12;
  assert.equal(due(/** @type {any} */ (s), null, now), true);
  assert.equal(due(/** @type {any} */ ({ ...s, lastLook: now + 400 * DAY }), null, now), true);
  assert.equal(due(/** @type {any} */ ({ ...s, lastLook: now + 400 * DAY, nextTry: now + 400 * DAY }), null, now), true);
  assert.equal(due(/** @type {any} */ ({ ...s, lastLook: now - DAY, nextTry: now + DAY }), 'x', now), false);
});

test('U12 a latest that is no version is no hint', () => {
  for (const v of [undefined, null, 1, {}, [], ['0.9.0'], '', 'x', 'v0.9.0', '0.9', '0.9.0-beta', '0.9.0\n', '0.1.0', '0.0.9', '9'.repeat(1e6), { toString: () => '0.9.0' }]) assert.equal(hintOf(v, '0.1.0'), null, String(JSON.stringify(v)).slice(0, 40));
  assert.equal(hintOf('0.9.0', '0.1.0'), '0.9.0');
  assert.equal(hintOf('0.9.0', '0'), null, 'a program with no version');
});

test('U12 a bad latest costs no order, and the sync hands each latest to the look, but never with --once', { timeout: 120000 }, async () => {
  const was = { ...process.env };
  const f = await forge({ extraEnv: { FOREMAN_TEST_MACHINE: 'ab'.repeat(16) } });
  Object.assign(process.env, { FOREMAN_TEST_MACHINE: 'ab'.repeat(16), CLAUDE_CONFIG_DIR: f.env.CLAUDE_CONFIG_DIR });
  try {
    for (const latest of ['x', '', null, 7, {}, ['0.9.0'], '9'.repeat(1e5), '99.0.0', undefined]) {
      const id = crypto.randomUUID(); const stop = crypto.randomUUID();
      const start = { start_id: id, run_id: crypto.randomUUID(), task_id: crypto.randomUUID(), project_id: crypto.randomUUID(), agent: 'claude', folder: 'gone', kind: 'work' };
      const r = await cycle(newForeman({ machine: 'a'.repeat(32), folders: [], agents: [], accounts: null, token: () => 'x', sys: { platform: 'linux', uid: 501 }, syncer: () => ({ sync: async () => ({ start: [start], stop: [{ start_id: stop }], wait_s: 60, ...(latest === undefined ? {} : { latest }) }) }) }));
      const saved = (i) => JSON.parse(fs.readFileSync(journalFile(i), 'utf8'));
      assert.deepEqual([saved(id).state, saved(id).result, saved(stop).state], ['refused', 'no_folder', 'ended']);
      assert.deepEqual([r.error, r.latest, 'latest' in r], [undefined, latest, latest !== undefined]);
    }
    const { saveConnection, saveRunner, forgetRunner } = await import('../src/connection.mjs');
    const { prepareSync } = await import('../src/sync.mjs');
    const runnerToken = newToken();
    f.set({ runnerToken, sync: { answer: { start: [], stop: [], wait_s: 5, latest: '9.9.9' } } });
    saveConnection({ token: f.token, email: ME, machine: MACHINE, organizationId: '11111111-2222-4333-8444-555555555555' });
    saveRunner(runnerToken);
    /** @type {unknown[]} */ const heard = [];
    const o = { limit: { agent: null, folder: null }, quiet: true, save: () => {} };
    await (await prepareSync({ ...o, once: true, heard: (l) => { heard.push(l); } })).run();
    assert.deepEqual(heard, []);
    assert.equal(await (await prepareSync({ ...o, once: false, heard: (l) => { heard.push(l); forgetRunner(); } })).run(), 'aborted');
    assert.deepEqual(heard, ['9.9.9']);
    // The test switch closes the look of the real command, so this reads its lines.
    const text = fs.readFileSync(new URL('../src/watch.mjs', import.meta.url), 'utf8');
    assert.match(text, /heard: \(latest\) => update\?\.heard\(latest\)/);
    assert.ok(text.indexOf('watchUpdate(say)') > text.lastIndexOf('if (values.once'), 'after the last branch of --once');
    assert.match(text, /=== 'lock_lost'\) \{ update\.end\(\); return 1; \}/);
  } finally {
    await f.cleanup();
    for (const k of Object.keys(process.env)) if (!(k in was)) delete process.env[k];
    Object.assign(process.env, was);
  }
});

world('U12 only the watcher of the service looks. Another one says that a version is there, one time', async (w) => {
  const said = []; let asked = 0; let yes = false; let clock = 0;
  const make = (o = {}) => newLook({ base: w.base, say: (t) => said.push(t), service: async () => { asked += 1; return yes; }, mono: () => clock, keys: [main.hex], current: '0.1.0', platform: 'win32-x64', node: '22.4.1', now: () => w.at, ...o });
  const l = make();
  for (let n = 0; n < 3; n += 1) { l.heard('0.2.0'); await l.look(); }
  assert.deepEqual(w.paths(), []);
  assert.ok(!fs.existsSync(places(w.base).dir));
  assert.equal(asked, 1, 'the service manager gets one question in 10 minutes');
  assert.equal(said.length, 1); assert.match(said[0], /^Foreman 0\.2\.0 is there/);
  clock += 10 * MIN;
  await l.look();
  assert.deepEqual([asked, said.length], [2, 1]);
  const out = make({ base: null });
  out.heard('0.2.0'); await out.look();
  assert.deepEqual([w.paths(), said.length], [[], 2], 'a program that the install command did not make');
  const off = make({ base: null, keys: [] });
  off.heard('0.2.0'); await off.look();
  assert.equal(said.length, 2);
  yes = true;
  const s = make();
  s.heard('0.2.0'); s.heard('0.2.0'); await s.look();
  assert.deepEqual(w.paths(), [PATHS.file, PATHS.sig, PATHS.engine], 'one look, and never two at one time');
  assert.match(said.at(-1), /^Foreman 0\.2\.0 is here/);
  w.at += 2 * DAY;
  s.end(); await s.look();
  assert.deepEqual(w.paths(), [], 'a watcher that ended looks no more');
});

world('U12 the look runs beside its caller, and an error of it reaches nobody', async (w) => {
  const l = newLook({ base: w.base, say: () => { throw new Error('x'); }, service: async () => { throw new Error('x'); }, keys: [main.hex], current: '0.1.0' });
  assert.equal(l.heard('0.2.0'), undefined);
  assert.equal(await l.look(), undefined);
});

/** The answer of a service manager that names one process. */
const names = { linux: (pid) => `MainPID=${pid}\n`, darwin: (pid) => `gui/501/${LABEL} = {\n\tactive count = 1\n\tpid = ${pid}\n}\n` };
for (const platform of ['linux', 'darwin']) {
  world(`U12 ${platform}: the watcher is the one of the service only when the manager names its process`, async (w) => {
    /** @type {any[]} */ const calls = [];
    const ask = (answer, env = {}) => isServiceWatcher({ platform, home: w.home, uid: 501, env, run: (cmd, args, o) => { calls.push([cmd, args, o]); if (answer instanceof Error) throw answer; return answer; } });
    assert.equal(await ask({ status: 0, stdout: names[platform](process.pid) }), true);
    assert.deepEqual(calls[0].slice(0, 2), platform === 'linux' ? ['systemctl', ['--user', 'show', UNIT, '--property=MainPID']] : ['/bin/launchctl', ['print', `gui/501/${LABEL}`]]);
    assert.deepEqual([calls[0][2].shell, calls[0][2].timeout], [false, 20000]);
    const mark = { FOREMAN_SERVICE: '1', INVOCATION_ID: 'x', XPC_SERVICE_NAME: LABEL };
    for (const pid of [process.pid + 1, `${process.pid}1`, 0, '']) assert.equal(await ask({ status: 0, stdout: names[platform](pid) }, mark), false, String(pid));
    for (const a of [{ status: 1, stdout: names[platform](process.pid) }, { status: null, error: new Error('x'), stdout: '' }, { status: 0, stdout: '' }, null, new Error('x')]) assert.equal(await ask(a, mark), false);
  });
}

world('U12 Windows: the watcher is the one of the service only when its launcher is in the service folder and names its process', async (w) => {
  const dir = path.join(w.root, 'MetoriteForeman', 'service');
  const ask = (env = {}) => isServiceWatcher({ platform: 'win32', home: w.home, env: { LOCALAPPDATA: w.root, ...env }, run: () => assert.fail('no question') });
  const pid = path.join(dir, 'service-0a1b2c3d.pid'); const vbs = path.join(dir, 'service-0a1b2c3d.vbs');
  assert.equal(await ask({ FOREMAN_SERVICE: vbs }), false, 'a variable alone');
  fs.mkdirSync(dir, { recursive: true });
  fs.writeFileSync(pid, `${process.pid}\nwin32:1`);
  assert.equal(await ask({ FOREMAN_SERVICE: vbs }), false, 'no launcher');
  fs.writeFileSync(vbs, '');
  assert.equal(await ask(), true);
  for (const t of [`${process.pid + 1}\nwin32:1`, `${process.pid}1\n`, '', `x\n${process.pid}`]) { fs.writeFileSync(pid, t); assert.equal(await ask({ FOREMAN_SERVICE: vbs }), false, t); }
  fs.rmSync(pid);
  assert.equal(await ask(), false, 'the watcher did not say its process yet');
  const away = path.join(w.root, 'service-0a1b2c3d.vbs');
  fs.writeFileSync(away, ''); fs.writeFileSync(away.replace('.vbs', '.pid'), `${process.pid}\n`);
  assert.equal(await ask({ FOREMAN_SERVICE: away }), false, 'a launcher in another folder');
});

world('U14 U12 FOREMAN_TEST turns the look of foreman watch off, and each function needs its base folder', async (w) => {
  for (const base of [undefined, null, '', 'relative']) {
    const o = /** @type {any} */ ({ base, keys: [main.hex] });
    assert.throws(() => places(o.base), /needs the folder/);
    assert.throws(() => readState(o.base), /needs the folder/);
    assert.throws(() => saveState(o.base, /** @type {any} */ ({}), {}), /needs the folder/);
    assert.throws(() => updatesOn(o), /needs the folder/);
    await assert.rejects(getUpdate(o), /needs the folder/);
    if (base !== null) assert.throws(() => newLook({ ...o, say: () => {} }), /needs the folder/);
  }
  assert.throws(() => updatesOn({ base: /** @type {any} */ (undefined) }), /needs the folder/, 'also with no key');
  let timers = 0;
  const real = globalThis.setInterval;
  globalThis.setInterval = /** @type {any} */ (() => { timers += 1; return { unref() {} }; });
  try {
    const l = watchUpdate(() => assert.fail('it said something'));
    l.heard('9.9.9'); l.end();
    assert.equal(timers, 0);
    process.env.FOREMAN_TEST = '0';
    watchUpdate(() => {}).end();
    assert.equal(timers, 1, 'a real watcher has the timer');
  } finally { globalThis.setInterval = real; process.env.FOREMAN_TEST = '1'; }
  process.env.FOREMAN_TEST = '0'; // a real run: a key of the caller is no key
  try { assert.equal(updatesOn({ base: w.base, keys: [main.hex] }), null); } finally { process.env.FOREMAN_TEST = '1'; }
  assert.deepEqual(w.paths(), []);
});

world('U17 no agent works in the base folder of an installed Foreman, or beside its program', async (w) => {
  const sb = sandbox({ allow: false });
  try {
    const user = path.join(sb.root, 'user');
    const base = WIN ? path.join(user, 'MetoriteForeman') : path.join(user, '.local', 'share', 'metorite-foreman');
    const env = { LOCALAPPDATA: user, HOME: user };
    const allow = (f) => sb.run(['allow', f, '--json'], { env }).json;
    for (const d of ['app.new', 'update', 'other']) fs.mkdirSync(path.join(base, d), { recursive: true });
    for (const d of [base, path.join(base, 'app.new'), path.join(base, 'update'), path.join(base, 'other'), path.dirname(base)]) assert.match(allow(d).error ?? '', /Foreman and its updates live there/, d);
    const beside = path.join(path.dirname(base), 'project'); fs.mkdirSync(beside);
    assert.ok(allow(beside).allowed, 'a folder beside it is free');
    // The installed program knows its own base, whatever the environment says.
    fs.cpSync(path.join(path.dirname(FOREMAN), 'src'), path.join(base, 'app', 'src'), { recursive: true });
    for (const f of ['foreman.mjs', 'package.json']) fs.copyFileSync(path.join(path.dirname(FOREMAN), f), path.join(base, 'app', f));
    const { spawnSync } = await import('node:child_process');
    const r = spawnSync(process.execPath, [path.join(base, 'app', 'foreman.mjs'), 'allow', path.join(base, 'app.new'), '--json'], { env: { ...sb.env, LOCALAPPDATA: path.join(sb.root, 'x'), HOME: path.join(sb.root, 'x') }, encoding: 'utf8', timeout: 60000, windowsHide: true });
    assert.match(r.stdout, /Foreman and its updates live there/);
  } finally { sb.cleanup(); }
  assert.ok(w);
});

world('U17 uninstall also removes update, and nothing beside it', async (w) => {
  const local = path.join(w.root, 'local'); const base = path.join(local, 'MetoriteForeman');
  for (const n of ['app/foreman.mjs', 'app.new/foreman.mjs', 'update/state.json', 'mine.txt']) { const f = path.join(base, n); fs.mkdirSync(path.dirname(f), { recursive: true }); fs.writeFileSync(f, 'x'); }
  await uninstall({
    platform: 'win32', home: path.join(w.root, 'user'), uid: 501, node: process.execPath, program: path.join(base, 'app'), env: { LOCALAPPDATA: local, APPDATA: path.join(w.root, 'roaming'), SystemRoot: 'C:\\Windows', USERNAME: 'me' },
    stopScreen: async () => false, find: () => null, say: () => {}, run: (cmd, args) => (/powershell/i.test(cmd) ? { status: 0, stdout: 'False' } : { status: args.includes('/Query') ? 1 : 0, stdout: '' }),
  });
  assert.deepEqual(fs.readdirSync(base), ['mine.txt']);
});

test('the program holds the four files of an update at the addresses that agent_edge serves', () => {
  const text = fs.readFileSync(path.join(path.dirname(fileURLToPath(import.meta.url)), '..', '..', '..', 'services', 'agent_edge', 'agent_edge', 'foreman_update.py'), 'utf8');
  const of = (n) => new RegExp(`^${n} = "([^"]+)"$`, 'm').exec(text)?.[1];
  assert.deepEqual([ROUTES.updatefile, ROUTES.updatesig, ROUTES.updateengine, ROUTES.updateapp], ['MANIFEST_PATH', 'SIGNATURE_PATH', 'ENGINE_PATH', 'APP_WINDOWS_PATH'].map(of));
});
