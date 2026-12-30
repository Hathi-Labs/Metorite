/**
 * Drive the real Windows app, with its own Foreman home and port. A person runs it on a PC with a screen:
 *   cargo build
 *   node test/drive.mjs <folder of the playwright package> [folder for captures]
 * It touches no setting of the person, and it stops only the programs that it started.
 */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import http from 'node:http';
import net from 'node:net';
import os from 'node:os';
import path from 'node:path';
import { execFileSync, spawn } from 'node:child_process';
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';

const here = path.dirname(fileURLToPath(import.meta.url));
const { chromium } = createRequire(import.meta.url)(process.argv[2]);
const shots = process.argv[3];
const exe = process.env.FOREMAN_APP || path.join(here, '..', 'target', 'debug', 'metorite-foreman.exe');
const program = path.join(here, '..', '..', 'foreman', 'foreman.mjs');
const home = fs.mkdtempSync(path.join(os.tmpdir(), 'foreman-drive-'));
const port = () => new Promise((r) => { const s = net.createServer(); s.listen(0, '127.0.0.1', () => { const p = s.address().port; s.close(() => r(p)); }); });
const [screen, debug, other] = [await port(), await port(), await port()];
const env = { ...process.env, FOREMAN_HOME: home, FOREMAN_PROGRAM: program, FOREMAN_NODE: process.execPath, FOREMAN_SCREEN_PORT: String(screen), WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS: `--remote-debugging-port=${debug}` };
const until = async (what, fn, ms = 25000) => { const end = Date.now() + ms; for (;;) { const v = await fn().catch(() => null); if (v) return v; if (Date.now() > end) throw new Error(`Not in time: ${what}`); await new Promise((r) => setTimeout(r, 150)); } };
const ps = (c) => execFileSync('powershell.exe', ['-NoProfile', '-NonInteractive', '-Command', c], { encoding: 'utf8', windowsHide: true }).trim();
const children = (pid) => JSON.parse(ps(`ConvertTo-Json -Compress @(Get-CimInstance Win32_Process -Filter "ParentProcessId=${pid}" | Select-Object ProcessId,Name,CommandLine)`) || '[]');
const kill = (pid) => { try { execFileSync('taskkill', ['/PID', String(pid), '/T', '/F'], { stdio: 'ignore' }); } catch { /* it ended */ } };
const say = (t) => console.log(`ok  ${t}`);

/** A page of another origin on this PC. It counts each visit. */
const visits = [];
const evil = http.createServer((q, r) => { visits.push(`${q.url} ${q.headers['sec-fetch-mode']} ${q.headers['sec-purpose'] || ''}`); r.end('other'); }).listen(other, '127.0.0.1');
const app = spawn(exe, [], { env, stdio: 'ignore' });
let ended = null; app.on('exit', (c) => { ended = c ?? -1; });
const attach = () => until('the window', async () => { const b = await chromium.connectOverCDP(`http://127.0.0.1:${debug}`); const p = b.contexts()[0].pages().find((x) => x.url() === `http://127.0.0.1:${screen}/`); if (!p) { await b.close(); return null; } return { b, p }; });
try {
  const t0 = Date.now();
  let { b, p } = await attach();
  await p.waitForLoadState();
  say(`the window shows the screen after ${Date.now() - t0} ms, and the address holds no code`);
  if (shots) await p.screenshot({ path: path.join(shots, 'app-window.png') });

  const calls = ['plugin:dialog|open', 'plugin:notification|notify', 'plugin:window|close', 'plugin:webview|create_webview_window', 'plugin:event|listen', 'plugin:tray|new', 'plugin:opener|open_url', 'plugin:app|version', 'anything'];
  const got = await p.evaluate(async (names) => {
    const i = window.__TAURI_INTERNALS__;
    if (!i) return 'none';
    const out = {};
    for (const n of names) out[n] = await Promise.race([i.invoke(n, {}).then(() => 'REACHED', (e) => `refused: ${e}`), new Promise((r) => setTimeout(() => r('no answer'), 1500))]);
    return out;
  }, calls);
  console.log(got);
  if (got !== 'none') for (const [n, r] of Object.entries(got)) assert.notEqual(r, 'REACHED', n);
  say('the page reaches no part of the app');

  await p.evaluate((u) => { location.href = u; }, `http://127.0.0.1:${other}/go`).catch(() => {});
  await p.evaluate((u) => { window.open(u); }, `http://127.0.0.1:${other}/open`).catch(() => {});
  await new Promise((r) => setTimeout(r, 1200));
  // WebView2 can send the request of a navigation that the app stops, so one GET can arrive. The window never shows its answer.
  assert.ok(!visits.some((v) => v.startsWith('/open')), 'a new window was opened');
  assert.equal(p.url(), `http://127.0.0.1:${screen}/`);
  assert.equal(b.contexts()[0].pages().length, 1);
  say('the window stays on the screen, and no second window opens');
  const stop = () => execFileSync(process.execPath, [program, 'screen', '--stop'], { env, stdio: 'ignore' });
  const cookie = async () => (await b.contexts()[0].cookies(`http://127.0.0.1:${screen}/`)).find((c) => c.name === 'foreman_screen')?.value;
  const before = await cookie();
  stop();
  execFileSync(process.execPath, [program, 'open'], { env: { ...env, FOREMAN_NO_BROWSER: '1' }, stdio: 'ignore' });
  await until('a new sign-in of the open window', async () => { const c = await cookie(); return c && c !== before; });
  await until('the state in the same window', () => p.evaluate(async () => (await fetch('/api/state')).status === 200));
  assert.equal(b.contexts()[0].pages().length, 1);
  say('a new screen started, and the open window signed in again by itself');
  await b.close();

  const close = () => ps(`(Get-Process -Id ${app.pid}).CloseMainWindow()`);
  const shown = () => ps(`(Get-Process -Id ${app.pid}).MainWindowTitle`);
  assert.equal(shown(), 'Foreman');
  close();
  await until('the closed window', async () => shown() !== 'Foreman');
  await new Promise((r) => setTimeout(r, 800));
  assert.equal(ended, null, 'the app ended with its window');
  assert.ok(children(app.pid).some((c) => c.Name === 'node.exe'), 'the engine line lives');
  assert.ok(!children(app.pid).some((c) => c.Name === 'msedgewebview2.exe'), 'no browser stays in memory');
  say('the X closes the window, and the app stays beside the clock with no browser in memory');

  const second = spawn(exe, [], { env, stdio: 'ignore' });
  assert.equal(await new Promise((r) => second.on('exit', r)), 0);
  ({ b, p } = await attach());
  await b.close();
  say('a second start ends, and the first app shows its window again');

  const engine = children(app.pid).find((c) => c.Name === 'node.exe');
  kill(engine.ProcessId);
  await until('a new engine line', async () => children(app.pid).some((c) => c.Name === 'node.exe' && c.ProcessId !== engine.ProcessId));
  assert.equal(ended, null);
  assert.ok(!fs.existsSync(path.join(home, 'watch', 'off')), 'a crash pauses nothing');
  say('the engine line ended, and the app started a new one');
} finally {
  kill(app.pid);
  evil.close();
  try { execFileSync(process.execPath, [program, 'screen', '--stop'], { env, stdio: 'ignore' }); } catch { /* none ran */ }
  await new Promise((r) => setTimeout(r, 800));
  fs.rmSync(home, { recursive: true, force: true, maxRetries: 10, retryDelay: 200 });
}
