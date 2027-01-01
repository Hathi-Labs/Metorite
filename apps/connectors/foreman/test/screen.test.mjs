// FORGE-W9 (task 6153): the Foreman screen. Loopback only, a guard on each call, one seam for add-ons, one install command.
import { fileURLToPath } from 'node:url';
import net from 'node:net';
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import http from 'node:http';
import os from 'node:os';
import path from 'node:path';
import { spawn, spawnSync } from 'node:child_process';
import { sandbox, until } from './helpers.mjs';
import { PERSON } from './forge-helpers.mjs';
import { refusal } from '../src/screen/guard.mjs';
import { setupSteps } from '../src/screen/steps.mjs';
import { launchCode, startScreen } from '../src/screen/server.mjs';
import { forgetAccount } from '../src/screen/account.mjs';
import { appStatus, hasScreen, installApp, plan, uninstallApp, widePath } from '../src/screen/desktop.mjs';

const P = 47821;
const req = (h, method = 'GET') => ({ method, headers: h, socket: { remoteAddress: '127.0.0.1' } });

test('the guard: Host and Origin, and a call that changes something needs its own origin and JSON', () => {
  const ok = { host: `127.0.0.1:${P}` };
  assert.equal(refusal(req(ok), P), null);
  assert.equal(refusal(req({ host: `localhost:${P}` }), P), null);
  assert.equal(refusal(req({ host: 'evil.example' }), P), 'bad host', 'a rebound name');
  assert.equal(refusal(req({ host: `127.0.0.1:${P + 1}` }), P), 'bad host');
  assert.equal(refusal(req({ ...ok, origin: 'http://evil.example' }), P), 'bad origin');
  assert.equal(refusal(req({ ...ok, origin: `http://127.0.0.1:${P}` }), P), null);
  assert.equal(refusal(req({ ...ok, 'sec-fetch-site': 'cross-site' }), P), 'cross site');
  assert.equal(refusal(req(ok, 'POST'), P), 'no origin');
  assert.equal(refusal(req({ ...ok, origin: `http://127.0.0.1:${P}`, 'content-type': 'text/plain' }, 'POST'), P), 'not json');
  assert.equal(refusal(req({ ...ok, origin: `http://127.0.0.1:${P}`, 'content-type': 'application/json' }, 'POST'), P), null);
  assert.equal(refusal({ method: 'GET', headers: ok, socket: { remoteAddress: '10.0.0.5' } }, P), 'not loopback');
});

/** Run the server in this process, with the sandbox home and the fake claude. */
async function withScreen(body, { addons } = {}) {
  const sb = sandbox();
  const keep = { ...process.env };
  Object.assign(process.env, sb.env);
  forgetAccount();
  const s = await startScreen({ port: 0, addons });
  const raw = (p, { method = 'GET', headers = {}, body: b } = {}) => new Promise((resolve, reject) => {
    const r = http.request({ host: '127.0.0.1', port: s.port, path: p, method, headers: { host: `127.0.0.1:${s.port}`, ...headers } }, (res) => {
      let t = ''; res.on('data', (d) => { t += d; }); res.on('end', () => resolve({ status: res.statusCode, headers: res.headers, text: t }));
    });
    r.on('error', reject); if (b) r.write(b); r.end();
  });
  // The person opens the page with a one-time code, and the cookie of that visit goes with each call.
  const hello = await raw(`/?c=${s.newCode()}`);
  const cookie = String(hello.headers['set-cookie'] || '').split(';')[0];
  const call = (p, o = {}) => raw(p, { ...o, headers: { cookie, ...(o.headers || {}) } });
  try { await body({ sb, s, call, raw }); } finally { await s.close(); for (const k of Object.keys(process.env)) if (!(k in keep)) delete process.env[k]; Object.assign(process.env, keep); forgetAccount(); sb.cleanup(); }
}

test('the page and the state: account from the status command, a folder, no token', { timeout: 60000 }, () => withScreen(async ({ sb, call }) => {
  sb.run(['allow', sb.work]);
  const page = await call('/');
  assert.equal(page.status, 200);
  assert.match(page.text, /Metorite Foreman/);
  assert.match(page.headers['content-security-policy'], /frame-ancestors 'self'/);
  const st = JSON.parse((await call('/api/state')).text);
  assert.equal(st.account.signedIn, 'yes');
  assert.equal(st.account.name, 's...@example.invalid', 'no full address on the screen');
  assert.equal(st.account.usage, undefined, 'the customer Foreman has no use in percent');
  assert.deepEqual(st.folders.map((f) => f.folder), [sb.work]);
  assert.equal(st.metorite.connected, false);
  assert.doesNotMatch(JSON.stringify(st), /mbt_/);
}));

test('G2 the set-up list names the one next thing for each state, and done steps say no more', () => {
  const all = { claude: { found: true, signedIn: 'yes' }, connected: true, runner: true, folder: true, on: true, watching: true, agentsUrl: 'https://app.example/x' };
  const next = (x) => setupSteps({ ...all, ...x }).find((s) => !s.done);
  assert.equal(next({}), undefined);
  assert.equal(next({ claude: { found: true, signedIn: 'unknown' } }), undefined, 'not known is no fault to repair');
  assert.match(next({ claude: { found: false, signedIn: 'unknown' } }).note, /did not find Claude Code/);
  assert.equal(next({ claude: { found: true, signedIn: 'no' } }).command, 'claude');
  assert.deepEqual([next({ connected: false }).id, next({ connected: false }).link.url], ['metorite', all.agentsUrl]);
  assert.match(next({ folder: false }).command, /--project <project id> --label/);
  assert.equal(next({ folder: false, runner: false }).command, 'foreman allow "<folder>"');
  assert.equal(next({ watching: false }).command, 'foreman service install');
  assert.equal(next({ watching: false, runner: false }).command, 'foreman watch');
  assert.equal(next({ watching: false, on: false }).command, 'foreman watch --on');
  const refused = setupSteps({ ...all, refused: 'revoked' });
  assert.deepEqual(refused.filter((s) => !s.done).map((s) => s.id), ['metorite', 'watch'], 'a revoked machine is not ready');
  assert.equal(next({ refused: 'revoked' }).command, 'foreman connect --code');
  assert.equal(next({ refused: 'later' }).command, undefined, 'a refusal that can pass asks for no new code');
  assert.equal(next({ watching: false, command: '& "C:\\x\\foreman.cmd"' }).command, '& "C:\\x\\foreman.cmd" service install', 'the command that runs here');
  assert.match(next({ watching: false, platform: 'win32' }).note, /^Open PowerShell/);
  for (const s of setupSteps(all)) assert.deepEqual(Object.keys(s), ['id', 'title', 'done']);
});

test('G2 the state holds the list, the program and its commands, and the icon has the same guard', { timeout: 60000 }, () => withScreen(async ({ s, call, raw }) => {
  const st = JSON.parse((await call('/api/state')).text);
  assert.deepEqual(st.setup.map((s) => [s.id, s.done]), [['claude', true], ['metorite', false], ['folder', true], ['watch', false]]);
  assert.equal(st.program.installed, false);
  assert.match(st.program.update, /\/foreman\/install\.(sh|ps1)/);
  assert.equal(st.program.remove, 'foreman uninstall');
  const icon = await call('/icon.svg');
  assert.deepEqual([icon.status, icon.headers['content-type']], [200, 'image/svg+xml']);
  assert.equal((await raw('/icon.svg')).status, 403);
  // The screen reads and never changes this machine: a POST with every right header still finds no such route.
  const headers = { origin: `http://127.0.0.1:${s.port}`, 'content-type': 'application/json' };
  for (const p of ['/api/state', '/api/allow', '/api/setup']) assert.equal((await call(p, { method: 'POST', headers, body: '{}' })).status, 404, p);
}));

test('G2 the page: a press on a tab reads the newest state, and a part that failed to draw is drawn again', () => {
  const js = fs.readFileSync(fileURLToPath(new URL('../src/screen/web/screen.js', import.meta.url)), 'utf8');
  assert.match(js, /b\.onclick = \(\) => show\(id\);/, 'the state of the first draw is old');
  assert.match(js, /\{ keep\(draw\); drawn\[name\] = sig; \}/);
});

test('G2 the entry: a name outside ASCII, a desktop in OneDrive, and the PATH of a start with no terminal', () => {
  const home = fs.mkdtempSync(path.join(os.tmpdir(), 'foreman-entry-'));
  try {
    const foreman = path.join(home, 'José', 'foreman.mjs');
    const c = /** @type {any} */ ({ platform: 'win32', home, env: { USERPROFILE: home, OneDrive: path.join(home, 'OneDrive') }, node: 'node', foreman, run: () => ({ status: 0 }) });
    const vbs = /** @type {Buffer} */ (plan(c).entry.files[0].text);
    assert.deepEqual([...vbs.subarray(0, 2)], [0xff, 0xfe], 'Windows reads UTF-16 on each code page');
    assert.ok(vbs.toString('utf16le').includes(foreman));
    const desk = () => plan(c).entry.check[1];
    assert.ok(desk().startsWith(path.join(home, 'Desktop')));
    fs.mkdirSync(path.join(home, 'OneDrive', 'Desktop'), { recursive: true });
    assert.ok(desk().startsWith(path.join(home, 'OneDrive', 'Desktop')));
    assert.ok(plan(c).remove.some((f) => f.startsWith(path.join(home, 'Desktop'))), 'the old place is removed too');
    c.env.OneDrive = path.join(os.tmpdir(), 'other', 'OneDrive');
    assert.ok(desk().startsWith(path.join(home, 'Desktop')), 'a folder outside the home does not count');
    const j = (/** @type {string[]} */ ...d) => d.join(path.delimiter);
    const local = path.join('/h', '.local', 'bin');
    assert.equal(widePath(j('/usr/bin', local), '/h', '/n/node'), j('/usr/bin', local, '/n', '/opt/homebrew/bin', '/usr/local/bin'));
  } finally { fs.rmSync(home, { recursive: true, force: true }); }
});

test('another user of the machine has no cookie: no data, and a code works one time', { timeout: 60000 }, () => withScreen(async ({ s, raw }) => {
  for (const p of ['/', '/api/state', '/screen.js']) assert.equal((await raw(p)).status, 403, p);
  assert.equal((await raw('/api/state', { headers: { cookie: 'foreman_screen=' + 'a'.repeat(32) } })).status, 403, 'a guessed cookie');
  assert.equal((await raw('/api/health')).text, '{"foreman":true}', 'the health call holds no pid');
  const code = s.newCode();
  assert.equal((await raw(`/?c=${code}`)).status, 302);
  assert.equal((await raw(`/?c=${code}`)).status, 403, 'a code works one time');
  assert.equal((await raw('/api/launch', { method: 'POST', headers: { origin: `http://127.0.0.1:${s.port}`, 'content-type': 'application/json', 'x-foreman-secret': 'x'.repeat(32) }, body: '{}' })).status, 403);
}));

test('a refused call gets 403 and no data', { timeout: 60000 }, () => withScreen(async ({ call }) => {
  for (const h of [{ origin: 'http://evil.example' }, { host: 'evil.example' }, { 'sec-fetch-site': 'cross-site' }]) {
    const r = await call('/api/state', { headers: h });
    assert.equal(r.status, 403); assert.equal(r.text, 'Refused.');
  }
  assert.equal((await call('/api/nothing')).status, 404);
}));

test('the seam: an add-on gives a tab, routes and account fields, and each route has the guard', { timeout: 60000 }, () => {
  const addon = {
    id: 'demo', title: 'Demo', tab: '/tab',
    routes: { 'GET /tab': () => ({ body: '<p>tab</p>' }), 'POST /do': ({ body }) => ({ json: { got: body } }) },
    account: async () => ({ usage: { fiveHour: { percent: 42, resetsAt: '2026-12-12T00:00:00Z' } }, addonProblem: 'Run the build.' }),
  };
  return withScreen(async ({ s, call }) => {
    const st = JSON.parse((await call('/api/state')).text);
    assert.deepEqual(st.tabs, [{ id: 'demo', title: 'Demo', src: '/addon/demo/tab' }]);
    assert.equal(st.account.usage.fiveHour.percent, 42);
    assert.equal(st.account.addonProblem, 'Run the build.', 'an add-on can say why it does not work');
    assert.equal((await call('/addon/demo/tab')).text, '<p>tab</p>');
    const origin = `http://127.0.0.1:${s.port}`;
    const hdr = { origin, 'content-type': 'application/json' };
    assert.equal((await call('/addon/demo/do', { method: 'POST', headers: { 'content-type': 'application/json' }, body: '{}' })).status, 403, 'no origin');
    assert.equal((await call('/addon/demo/do', { method: 'POST', headers: { ...hdr, origin: 'http://evil.example' }, body: '{}' })).status, 403);
    assert.deepEqual(JSON.parse((await call('/addon/demo/do', { method: 'POST', headers: hdr, body: '{"a":1}' })).text), { got: { a: 1 } });
    assert.equal((await call('/addon/demo/missing')).status, 404);
    assert.equal((await call('/addon/other/tab')).status, 404);
  }, { addons: [addon] });
});

test('an add-on of the list loads from its folder, and a broken one is named', { timeout: 60000 }, async () => {
  const sb = sandbox({ extraEnv: PERSON }); // an agent may not add one
  const dir = path.join(sb.root, 'addon');
  fs.mkdirSync(dir);
  fs.writeFileSync(path.join(dir, 'index.mjs'), "export default { id: 'demo', title: 'Demo', tab: '/tab', routes: { 'GET /tab': () => ({ body: 'x' }) } };\n");
  try {
    assert.match(sb.run(['addon', 'add', dir]).out, /Added the add-on "demo"/);
    assert.match(sb.run(['addon', 'list']).out, /demo/);
    fs.writeFileSync(path.join(dir, 'index.mjs'), 'export default { id: 3 };\n');
    assert.match(sb.run(['addon', 'add', dir]).err, /no valid id and title/);
    assert.match(sb.run(['addon', 'remove', 'demo']).out, /Removed/);
  } finally { sb.cleanup(); }
});

test('hasScreen: a PC with a display, and a server with none', () => {
  assert.equal(hasScreen({}, 'linux'), false);
  assert.equal(hasScreen({ DISPLAY: ':0' }, 'linux'), true);
  assert.equal(hasScreen({ DISPLAY: ':0', SSH_CONNECTION: 'x' }, 'linux'), false);
  assert.equal(hasScreen({}, 'win32'), true);
  assert.equal(hasScreen({ FOREMAN_SCREEN: '0' }, 'darwin'), false);
});

test('foreman with no word on a server stays headless: it prints the help', () => {
  const sb = sandbox({ extraEnv: { FOREMAN_SCREEN: '0' } });
  try { assert.match(sb.run([]).out, /foreman watch \[--once\]/); } finally { sb.cleanup(); }
});

for (const platform of ['linux', 'darwin', 'win32']) {
  test(`one install command and one remove command on ${platform}`, () => {
    const home = fs.mkdtempSync(path.join(os.tmpdir(), 'foreman-app-'));
    fs.mkdirSync(path.join(home, 'Desktop'));
    const calls = [];
    const o = { platform, home, env: { APPDATA: path.join(home, 'AppData'), USERPROFILE: home }, node: '/opt/n ode/node', foreman: '/opt/f "x"/foreman.mjs', run: (cmd, args, env) => { calls.push({ cmd, args, env }); return { status: 0 }; } };
    try {
      assert.equal(appStatus(o).installed, false);
      const r = installApp(o);
      assert.ok(r.files.length >= 1);
      assert.equal(appStatus(o).installed, true);
      const all = r.files.map((f) => fs.readFileSync(f, f.endsWith('.vbs') ? 'utf16le' : 'utf8')).join('\n');
      if (platform === 'win32') {
        assert.match(all, /sh\.Run .* 0, False/, 'window style 0 hides the console');
        assert.equal(calls.length, 3, 'start menu, desktop, startup');
        assert.deepEqual(calls.map((c) => c.env.FM_ARG).sort(), ['open --app', 'open --app', 'screen']);
        assert.match(calls[0].args.join(' '), /-WindowStyle Hidden/);
      } else if (platform === 'linux') {
        assert.match(all, /Terminal=false/); assert.match(all, /Exec="\/opt\/n ode\/node" "\/opt\/f \\\\"x\\\\"\/foreman\.mjs" screen/);
      } else assert.match(all, /RunAtLoad/);
      // Start at sign-in runs the server with no page. The menu entry opens the page.
      assert.match(all, /screen/); assert.match(all, /open/);
      assert.ok(uninstallApp(o).removed.length >= 1);
      assert.equal(appStatus(o).installed, false);
    } finally { fs.rmSync(home, { recursive: true, force: true }); }
  });
}

test('the package: it holds the screen and no add-on, no login file, no switch', { timeout: 120000 }, () => {
  const root = path.join(path.dirname(fileURLToPath(import.meta.url)), '..');
  const bin = path.dirname(process.execPath);
  const npm = [path.join(bin, 'node_modules', 'npm', 'bin', 'npm-cli.js'), path.join(bin, '..', 'lib', 'node_modules', 'npm', 'bin', 'npm-cli.js'), '/usr/share/nodejs/npm/bin/npm-cli.js'].find((p) => fs.existsSync(p));
  if (!npm) return;
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'foreman-pk-'));
  try {
    const env = Object.fromEntries(Object.entries(process.env).filter(([k]) => !/^npm_/i.test(k)));
    const r = spawnSync(process.execPath, [npm, 'pack', '--json', '--pack-destination', tmp], { cwd: root, env: { ...env, npm_config_cache: path.join(tmp, 'c') }, encoding: 'utf8' });
    assert.equal(r.status, 0, r.stderr);
    const files = JSON.parse(r.stdout)[0].files.map((f) => f.path);
    assert.ok(files.includes('src/screen/server.mjs') && files.includes('src/screen/web/screen.js'));
    for (const f of files.filter((n) => /\.(mjs|js|html|css)$/.test(n))) {
      const t = fs.readFileSync(path.join(root, f), 'utf8');
      assert.doesNotMatch(f, /switch|claude-hub|fleet/i, f);
      assert.doesNotMatch(t, /claude-hub|\.credentials\.json|\.claude\.json|Claude Code-credentials|find-generic-password|account switch|switch the account/i, `${f} must not hold a login file or a switch`);
    }
  } finally { fs.rmSync(tmp, { recursive: true, force: true }); }
});

test('foreman open starts the screen once, and foreman screen --stop ends only that screen', { timeout: 60000 }, async () => {
  // Below the ports that a system gives to outgoing calls, so no other call holds it.
  const sb = sandbox({ extraEnv: { FOREMAN_NO_BROWSER: '1', FOREMAN_SCREEN_PORT: String(28100 + (process.pid % 500)) } });
  try {
    const a = sb.run(['open', '--json']);
    assert.equal(a.code, 0, a.out + a.err);
    const pid = JSON.parse(fs.readFileSync(path.join(sb.home, 'screen.json'), 'utf8')).pid;
    assert.equal(sb.run(['open', '--json']).json.pid, pid, 'the second open uses the same screen');
    // Windows has no such mode. There the home folder of the person keeps others out.
    if (process.platform !== 'win32') assert.equal(fs.statSync(path.join(sb.home, 'screen.json')).mode & 0o077, 0, 'only this person reads the secret');
    assert.match(sb.run(['screen', '--stop']).out, /stopped/);
    await until(() => { try { process.kill(pid, 0); return false; } catch { return true; } }, 5000);
    assert.match(sb.run(['screen', '--stop']).out, /No screen runs/);
  } finally { sb.run(['screen', '--stop']); sb.cleanup(); }
});

test('foreman screen --stop leaves a program alone that got the process id of an old screen', { timeout: 60000 }, async () => {
  const env = { FOREMAN_NO_BROWSER: '1', FOREMAN_SCREEN_PORT: String(28600 + (process.pid % 500)) };
  const [other, sb] = [sandbox({ extraEnv: env }), sandbox({ extraEnv: env })];
  const stranger = spawn(process.execPath, ['-e', 'setInterval(() => {}, 1000)'], { stdio: 'ignore', windowsHide: true });
  try {
    assert.equal(other.run(['open', '--json']).code, 0); // the screen of another person holds the port
    fs.writeFileSync(path.join(sb.home, 'screen.json'), JSON.stringify({ pid: stranger.pid, port: Number(env.FOREMAN_SCREEN_PORT), secret: 'old' }));
    assert.match(sb.run(['screen', '--stop']).out, /No screen runs/);
    await new Promise((r) => setTimeout(r, 300));
    assert.equal(stranger.signalCode, null, 'the other program still runs');
  } finally { stranger.kill(); other.run(['screen', '--stop']); other.cleanup(); sb.cleanup(); }
});

test('foreman screen --stop waits for a screen that is busy with a slow Claude Code', { timeout: 60000 }, async () => {
  const port = 29100 + (process.pid % 500);
  const sb = sandbox({ extraEnv: { FOREMAN_NO_BROWSER: '1', FOREMAN_SCREEN_PORT: String(port), FAKE_AUTH_MS: '7000' } });
  try {
    assert.equal(sb.run(['open', '--json']).code, 0);
    const f = JSON.parse(fs.readFileSync(path.join(sb.home, 'screen.json'), 'utf8'));
    const get = (p, headers = {}) => new Promise((resolve, reject) => { http.get({ host: '127.0.0.1', port, path: p, headers: { host: `127.0.0.1:${port}`, ...headers } }, (r) => { r.resume(); resolve(r); }).on('error', reject); });
    const cookie = String((await get(`/?c=${await launchCode(f)}`)).headers['set-cookie']).split(';')[0];
    let read = false;
    get('/api/state', { cookie }).then(() => { read = true; }, () => { read = true; });
    await new Promise((r) => setTimeout(r, 500));
    assert.equal(read, false, 'the read of the page still waits for Claude Code');
    const r = sb.run(['screen', '--stop']);
    assert.match(r.out, /The screen is stopped/, r.out + r.err);
    // `--stop` waits until the port is free, so a new screen can start. The process ends a moment later.
    await until(() => { try { process.kill(f.pid, 0); return false; } catch { return true; } }, 5000);
  } finally { sb.run(['screen', '--stop']); sb.cleanup(); }
});

test('stopScreen uses a new connection for each call, because a busy screen closes an old one', { timeout: 60000 }, async () => {
  const sb = sandbox();
  // A screen that closes the connection of a second call, as Node does after its keep-alive time.
  const fake = spawn(process.execPath, ['-e', `const seen = new WeakSet(); const s = require('node:http').createServer((q, r) => { if (seen.has(q.socket)) return q.socket.destroy(); seen.add(q.socket); r.end(JSON.stringify({ foreman: true, code: 'c' })); }); s.listen(0, '127.0.0.1', () => console.log(s.address().port));`], { stdio: ['ignore', 'pipe', 'ignore'], windowsHide: true });
  try {
    const port = Number(await new Promise((r) => fake.stdout.once('data', (d) => r(String(d)))));
    fs.writeFileSync(path.join(sb.home, 'screen.json'), JSON.stringify({ pid: fake.pid, port, secret: 'x' }));
    const c = spawn(process.execPath, ['--input-type=module', '-e', `import { stopScreen } from ${JSON.stringify(new URL('../src/screen/desktop.mjs', import.meta.url).href)}; console.log(await stopScreen(3000)); process.exit(0);`], { env: { ...sb.env, FOREMAN_SCREEN_PORT: String(port) } });
    let t = ''; c.stdout.on('data', (d) => { t += d; });
    await new Promise((r) => c.on('close', r));
    assert.equal(t.trim(), 'true');
  } finally { fake.kill(); sb.cleanup(); }
});

test('stopScreen says that a screen with no answer did not stop, and it ends nothing', { timeout: 60000 }, async () => {
  const silent = net.createServer(() => {}); // it takes each call and never answers
  await new Promise((r) => silent.listen(0, '127.0.0.1', r));
  const port = silent.address().port;
  const sb = sandbox({ extraEnv: { FOREMAN_SCREEN_PORT: String(port) } });
  const old = spawn(process.execPath, ['-e', 'setInterval(() => {}, 1000)'], { stdio: 'ignore', windowsHide: true });
  try {
    fs.writeFileSync(path.join(sb.home, 'screen.json'), JSON.stringify({ pid: old.pid, port, secret: 'x' }));
    const stop = () => new Promise((resolve) => {
      const c = spawn(process.execPath, ['--input-type=module', '-e', `import { stopScreen } from ${JSON.stringify(new URL('../src/screen/desktop.mjs', import.meta.url).href)}; console.log(await stopScreen(500)); process.exit(0);`], { env: sb.env });
      let t = ''; c.stdout.on('data', (d) => { t += d; }); c.stderr.on('data', (d) => { t += d; }); c.on('close', () => resolve(t.trim()));
    });
    assert.equal(await stop(), 'null');
    silent.close(); silent.unref();
    assert.equal(old.signalCode, null);
    fs.writeFileSync(path.join(sb.home, 'screen.json'), JSON.stringify({ pid: old.pid, port: port, secret: 'x' }));
    assert.equal(await stop(), 'false', 'nothing listens there, so no screen runs');
    assert.equal(old.signalCode, null);
  } finally { old.kill(); silent.close(); sb.cleanup(); }
});

test('a screen that ends at once is reported without the long wait', { timeout: 60000 }, async () => {
  // Another program holds the port and closes each call, so the new screen cannot listen.
  const blocker = net.createServer((s) => s.destroy());
  await new Promise((r) => blocker.listen(0, '127.0.0.1', r));
  const sb = sandbox({ extraEnv: { FOREMAN_NO_BROWSER: '1', FOREMAN_SCREEN_PORT: String(blocker.address().port) } });
  try {
    const from = performance.now();
    // Not sb.run: it blocks this process, and then the blocker cannot close a call.
    const child = spawn(process.execPath, [fileURLToPath(new URL('../foreman.mjs', import.meta.url)), 'open'], { env: sb.env });
    let err = '';
    child.stderr.on('data', (d) => { err += d; });
    const code = await new Promise((r) => child.on('close', r));
    assert.notEqual(code, 0);
    assert.match(err, /The screen did not start/);
    assert.ok(performance.now() - from < 20000, 'the wait ends when the new process ends');
  } finally { blocker.close(); sb.cleanup(); }
});
