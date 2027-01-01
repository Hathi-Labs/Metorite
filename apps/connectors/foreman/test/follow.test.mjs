// FORGE-APP (task 7337): the line between the Foreman app and this program, and the words of the tray.
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import http from 'node:http';
import net from 'node:net';
import path from 'node:path';
import { spawn } from 'node:child_process';
import { FOREMAN, sandbox, until } from './helpers.mjs';
import { TRAYS, trayOf } from '../src/screen/tray.mjs';

const base = {
  metorite: { connected: true }, watcher: { on: true, refused: null }, running: 0, setup: [{ id: 'watch', title: 'New agents can start here', done: true }],
  machines: { status: 'ok', view: { top: { asks: 0, asksText: 'No agent waits for your answer' }, groups: [] } },
};
const ask = { status: 'ok', view: { top: { asks: 1, asksText: '1 agent waits for your answer' }, groups: [] } };

test('the tray: a problem goes first, then a question, then a pause', () => {
  const t = (x) => { const r = trayOf({ ...base, ...x }); assert.ok(TRAYS.includes(r.tray)); return [r.tray, r.line]; };
  const off = { on: false, refused: null };
  const watchOpen = [{ id: 'watch', title: 'x', done: false }];
  assert.deepEqual(t({}), ['ready', 'No agent works here now']);
  assert.deepEqual(t({ running: 1 }), ['ready', '1 agent is on this PC']);
  assert.deepEqual(t({ running: 3 }), ['ready', '3 agents are on this PC']);
  assert.deepEqual(t({ machines: ask }), ['ask', '1 agent waits for your answer']);
  assert.deepEqual(t({ machines: { ...ask, status: 'old' } })[0], 'ask', 'a question in an old list still waits');
  assert.deepEqual(t({ watcher: off, setup: watchOpen, running: 2 }), ['paused', 'Paused. 2 agents are on this PC']);
  assert.deepEqual(t({ watcher: off, setup: watchOpen, machines: ask })[0], 'ask');
  assert.deepEqual(t({ setup: watchOpen })[0], 'problem');
  assert.deepEqual(t({ setup: [{ id: 'folder', title: 'Agents have a folder', done: false }] }), ['ask', 'Finish the set-up: Agents have a folder']);
  assert.deepEqual(t({ watcher: { on: true, refused: 'revoked' }, machines: ask })[0], 'problem');
  assert.equal(t({ metorite: { connected: false }, setup: [{ id: 'metorite', title: 'Connect', done: false }] })[0], 'ask', 'a new PC has no fault');
});

const freePort = () => new Promise((resolve) => { const s = net.createServer(); s.listen(0, '127.0.0.1', () => { const { port } = /** @type {any} */ (s.address()); s.close(() => resolve(port)); }); });

/** Start `foreman follow` as the app does, and read its lines. */
function app(sb, port) {
  const env = { ...sb.env, FOREMAN_SCREEN_PORT: String(port) };
  const ch = spawn(process.execPath, [FOREMAN, 'follow'], { env, stdio: ['pipe', 'pipe', 'pipe'], windowsHide: true });
  const lines = []; let rest = ''; let err = '';
  ch.stdout.on('data', (d) => { rest += d; const p = rest.split('\n'); rest = /** @type {string} */ (p.pop()); for (const l of p) lines.push(JSON.parse(l)); });
  ch.stderr.on('data', (d) => { err += d; });
  const gone = new Promise((r) => ch.on('exit', r));
  return { ch, lines, env, gone, send: (w) => ch.stdin.write(`${w}\n`), tray: () => lines.filter((l) => l.type === 'tray').at(-1), err: () => err };
}

test('the app starts it: a tray line, an address that works one time, pause, resume and quit', { timeout: 120000 }, async () => {
  const sb = sandbox();
  const port = await freePort();
  const off = path.join(sb.home, 'watch', 'off');
  const a = app(sb, port);
  try {
    await until(() => a.tray(), 20000);
    assert.equal(a.tray().tray, 'ask');
    assert.match(a.tray().line, /^Finish the set-up/);
    assert.ok(!('app' in a.tray()), 'a checkout never changes the app');
    a.send('open');
    await until(() => a.lines.some((l) => l.type === 'open'), 30000);
    const { url, screen } = a.lines.find((l) => l.type === 'open');
    assert.equal(screen, a.tray().screen, 'the app then leaves an open window of this screen alone');
    assert.match(url, new RegExp(`^http://127\\.0\\.0\\.1:${port}/\\?c=[A-Za-z0-9_-]+$`));
    const get = () => new Promise((r) => { http.get(url, { agent: false }, (res) => { res.resume(); r(res.statusCode); }); });
    assert.equal(await get(), 302);
    assert.equal(await get(), 403, 'the code works one time');
    const secret = JSON.parse(fs.readFileSync(path.join(sb.home, 'screen.json'), 'utf8')).secret;
    assert.ok(!JSON.stringify(a.lines).includes(secret), 'the app never gets the secret');

    a.send('pause'); await until(() => a.tray().paused === true, 30000);
    assert.equal(fs.readFileSync(off, 'utf8'), '');
    a.send('resume'); await until(() => a.tray().paused === false, 30000);
    assert.equal(fs.existsSync(off), false);
    a.send('nonsense');
    a.send('quit'); assert.equal(await a.gone, 0, a.err());
    assert.deepEqual(a.lines.at(-1), { type: 'quit' }, 'the app ends only after this line');
    assert.equal(fs.readFileSync(off, 'utf8'), 'quit', 'no new agent starts until the app opens again');

    const b = app(sb, port);
    await until(() => b.tray(), 20000);
    assert.equal(fs.existsSync(off), false, 'the app opened again');
    b.ch.stdin.end(); assert.equal(await b.gone, 0);
    assert.equal(fs.existsSync(off), false, 'a crash of the app pauses nothing');

    sb.run(['watch', '--off']);
    const c = app(sb, port);
    await until(() => c.tray(), 20000);
    assert.equal(c.tray().paused, true, 'a pause that a person chose stays');
    c.send('quit'); await c.gone;
    assert.equal(fs.readFileSync(off, 'utf8'), '');
  } finally { a.ch.kill(); sb.run(['screen', '--stop'], { env: { FOREMAN_SCREEN_PORT: String(port) } }); sb.cleanup(); }
});

test('a stopped screen stays stopped until the person opens it, and the app hears of the new one', { timeout: 60000 }, async () => {
  const sb = sandbox();
  const port = await freePort();
  const ch = spawn(process.execPath, ['--input-type=module', '-e', `const { follow } = await import(${JSON.stringify(new URL('../src/screen/follow.mjs', import.meta.url).href)}); await follow({ everyMs: 300 }); process.exit(0);`], { env: { ...sb.env, FOREMAN_SCREEN_PORT: String(port) }, stdio: ['pipe', 'pipe', 'inherit'], windowsHide: true });
  const lines = []; let rest = '';
  ch.stdout.on('data', (d) => { rest += d; const p = rest.split('\n'); rest = /** @type {string} */ (p.pop()); for (const l of p) lines.push(JSON.parse(l)); });
  const tray = () => lines.filter((l) => l.type === 'tray').at(-1);
  const stop = () => sb.run(['screen', '--stop'], { env: { FOREMAN_SCREEN_PORT: String(port) } });
  try {
    const one = await until(() => tray() && tray().screen, 20000);
    assert.equal(stop().code, 0);
    await until(() => tray().tray === 'problem', 20000);
    await new Promise((r) => setTimeout(r, 1500));
    assert.match(tray().line, /was stopped/, 'an update can be at work, so nothing starts the old files');
    ch.stdin.write('open\n');
    await until(() => lines.some((l) => l.type === 'open' && l.url), 20000);
    const two = await until(() => tray().tray !== 'problem' && tray().screen, 20000);
    assert.notEqual(two, one, 'the open window must get a new address');
  } finally { ch.stdin.end(); await new Promise((r) => { ch.on('exit', r); if (ch.exitCode !== null) r(0); }); stop(); sb.cleanup(); }
});

// The service and the app can start the screen at the same moment, and a busy PC answers late. Each case is one such moment.
for (const [name, how] of Object.entries({
  'answers before it saves its file': { file: 2 },
  'gives no answer for some seconds': { file: 0, silent: 4000 },
  'needs some seconds for the code': { file: 0, code: 4500 },
  'took the port before our own start': { file: 3, refuse: 1 },
  'is of another person': { file: Infinity, error: /Another program answers/ },
  'an install stopped, and no old file starts': { file: Infinity, stop: true, error: /The Foreman screen was stopped, and an update can be at work/ },
})) test(`the app gets its address from a screen that ${name}`, { timeout: 60000 }, async () => {
  const sb = sandbox(); let asked = 0; let codes = 0; let from = 0; let port = 0;
  const save = () => fs.writeFileSync(path.join(sb.home, 'screen.json'), JSON.stringify({ pid: process.pid, port, secret: 'x' }));
  const server = http.createServer((q, res) => {
    const answer = (o, ms = 0) => { const t = setTimeout(() => res.end(JSON.stringify(o)), ms); res.on('close', () => clearTimeout(t)); };
    if (q.url === '/api/launch') { codes += 1; return answer({ code: 'c0de' }, how.code); }
    asked += 1; from ||= performance.now();
    if (asked <= (how.refuse ?? 0)) return q.socket.destroy();
    if (performance.now() - from < (how.silent ?? 0)) return undefined;
    if (asked === how.file) save();
    // As `stopScreen` does: it saves the time of the stop, and then the port is free.
    if (how.stop) { fs.writeFileSync(path.join(sb.home, 'screen-stopped.json'), JSON.stringify({ at: Date.now() })); server.close(); }
    return answer({ foreman: true });
  });
  await new Promise((r) => { server.listen(0, '127.0.0.1', () => r(undefined)); });
  port = /** @type {any} */ (server.address()).port;
  if (how.file === 0) save();
  const ch = spawn(process.execPath, ['--input-type=module', '-e', `const { openCode } = await import(${JSON.stringify(new URL('../src/screen/desktop.mjs', import.meta.url).href)}); console.log(await openCode().catch((e) => e.message)); process.exit(0);`], { env: { ...sb.env, FOREMAN_SCREEN_PORT: String(port) }, stdio: ['ignore', 'pipe', 'inherit'], windowsHide: true });
  try {
    let out = ''; ch.stdout.on('data', (d) => { out += d; });
    await new Promise((r) => { ch.on('close', r); });
    if (how.error) { assert.match(out, how.error); assert.equal(codes, 0, 'our secret never goes there'); } else assert.equal(out.trim(), 'c0de');
    if (how.stop) assert.equal(fs.existsSync(path.join(sb.home, 'screen.json')), false, 'no screen started');
  } finally {
    if (how.stop) sb.run(['screen', '--stop'], { env: { FOREMAN_SCREEN_PORT: String(port) } });
    ch.kill(); server.closeAllConnections(); server.close(); sb.cleanup(); }
});

/** The app starts while the screen answers and has no file yet. Then an install stops that screen, and `body` goes on. */
const stopped = (name, body) => test(name, { timeout: 90000 }, async () => {
  const sb = sandbox(); let asked = 0; const file = path.join(sb.home, 'screen.json');
  const server = http.createServer((q, res) => { asked += 1; res.end('{"foreman":true}'); });
  await new Promise((r) => { server.listen(0, '127.0.0.1', () => r(undefined)); });
  const { port } = /** @type {any} */ (server.address());
  const a = app(sb, port);
  const stop = async () => {
    await until(() => asked, 20000);
    fs.writeFileSync(path.join(sb.home, 'screen-stopped.json'), JSON.stringify({ at: Date.now() }));
    server.closeAllConnections(); await new Promise((r) => { server.close(r); });
  };
  const answer = async (n) => { await until(() => a.lines.filter((l) => l.type === 'open').length >= n, 40000); return a.lines.filter((l) => l.type === 'open')[n - 1]; };
  try { await body({ a, stop, answer, runs: () => fs.existsSync(file) }); } finally {
    a.ch.stdin.end(); await a.gone; server.close(); sb.run(['screen', '--stop'], { env: { FOREMAN_SCREEN_PORT: String(port) } }); sb.cleanup();
  }
});

stopped('a stop in the first look: the app that opens its window by itself after it starts no screen', async ({ a, stop, answer, runs }) => {
  await stop();
  await until(() => a.tray(), 40000);
  a.send('start');
  assert.match((await answer(1)).error ?? 'an address', /was stopped, and an update can be at work/);
  assert.equal(runs(), false);
});

stopped('a press of a person after the stop starts the screen', async ({ a, stop, answer, runs }) => {
  await stop();
  await until(() => a.tray(), 40000);
  a.send('open');
  assert.match((await answer(1)).url ?? '', /\?c=/);
  assert.equal(runs(), true);
});

stopped('the app asks in the stop, and then the person presses: each one gets its own answer, in order', async ({ a, stop, answer }) => {
  await stop();
  a.send('start'); a.send('open');
  assert.match((await answer(1)).error ?? 'an address', /was stopped, and an update can be at work/);
  assert.match((await answer(2)).url ?? '', /\?c=/, 'the app counts the answers, so the error of its own question hides no press');
});

stopped('a press of a person before the stop starts no screen, also when the look before it ends later', async ({ a, stop, answer, runs }) => {
  a.send('pause'); a.send('open'); await until(() => fs.existsSync(path.join(a.env.FOREMAN_HOME, 'watch', 'off')), 20000);
  await stop();
  assert.match((await answer(1)).error ?? 'an address', /was stopped, and an update can be at work/);
  assert.equal(runs(), false);
});

test('pause, resume and quit count at once, also while a look waits for a screen that gives no answer', { timeout: 60000 }, async () => {
  const sb = sandbox(); const off = path.join(sb.home, 'watch', 'off'); let asked = 0;
  const server = http.createServer(() => { asked += 1; }); // it takes each call and answers none
  await new Promise((r) => { server.listen(0, '127.0.0.1', () => r(undefined)); });
  const { port } = /** @type {any} */ (server.address());
  fs.mkdirSync(sb.home, { recursive: true });
  fs.writeFileSync(path.join(sb.home, 'screen.json'), JSON.stringify({ pid: process.pid, port, secret: 'x' }));
  const a = app(sb, port);
  try {
    await until(() => asked, 20000);
    const is = (text) => until(() => { try { return fs.readFileSync(off, 'utf8') === text; } catch { return text === null; } }, 10000);
    a.send('pause'); await is('');
    a.send('resume'); await is(null);
    a.send('open'); a.send('pause'); a.send('resume'); a.send('quit'); await is('quit');
    await until(() => a.lines.some((l) => l.type === 'quit'), 10000);
    assert.deepEqual(a.lines, [{ type: 'quit' }], 'the look and the open still wait');
  } finally { a.ch.kill(); await a.gone; server.closeAllConnections(); server.close(); sb.cleanup(); }
});

test('the tray question needs the cookie of a visit', { timeout: 60000 }, async () => {
  const { startScreen } = await import('../src/screen/server.mjs');
  const s = await startScreen({ port: 0, addons: [] });
  try {
    const status = await new Promise((r) => { http.get({ host: '127.0.0.1', port: s.port, path: '/api/tray', agent: false, headers: { host: `127.0.0.1:${s.port}` } }, (res) => { res.resume(); r(res.statusCode); }); });
    assert.equal(status, 403);
  } finally { await s.close(); }
});
