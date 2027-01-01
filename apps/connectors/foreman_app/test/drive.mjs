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
/** Only processes that live: Windows can list one that ended for a while. */
const children = (pid) => JSON.parse(ps(`ConvertTo-Json -Compress @(Get-CimInstance Win32_Process -Filter "ParentProcessId=${pid}" | ? { $g=Get-Process -Id $_.ProcessId -EA SilentlyContinue; $g -and -not $g.HasExited } | Select-Object ProcessId,Name,CommandLine)`) || '[]');
const kill = (pid) => { try { execFileSync('taskkill', ['/PID', String(pid), '/T', '/F'], { stdio: 'ignore' }); } catch { /* it ended */ } };
/** The dialogs of the app, by name. Windows UI Automation reads and presses them, as a screen reader does. */
const UIA = `Add-Type -AssemblyName UIAutomationClient,UIAutomationTypes; $r=[Windows.Automation.AutomationElement]::RootElement; $T=[Windows.Automation.TreeScope]; $A=[Windows.Automation.AutomationElement]; function P($a,$b){New-Object Windows.Automation.PropertyCondition($a,$b)}; $mine=P $A::ProcessIdProperty APPPID; $dlg=New-Object Windows.Automation.AndCondition($mine,(P $A::ClassNameProperty '#32770')); $d=@($r.FindAll($T::Children,$dlg))+@($r.FindAll($T::Children,$mine)|%{$_.FindAll($T::Children,$dlg)});`;
const uia = (c) => ps(UIA.replace('APPPID', String(app.pid)) + c);
const dialogs = () => [...new Set(uia('$d|%{$_.Current.Name}').split(/\r?\n/).filter(Boolean))];
/** A message goes to the dialog by its handle, so it can never reach another program. */
const post = (msg, w) => uia(`Add-Type -Namespace N -Name K -MemberDefinition '[DllImport("user32.dll")] public static extern bool PostMessage(IntPtr h, uint m, IntPtr w, IntPtr l);'; $h=[IntPtr]$d[0].Current.NativeWindowHandle; if($h -eq 0){throw 'no handle'}; [void][N.K]::PostMessage($h,${msg},[IntPtr]${w},[IntPtr]0)`);
const key = (code) => post(0x100, code);
/** Click the second button: TDM_CLICK_BUTTON, with the id that `rfd` gives it. */
const pressAct = () => post(0x466, 1001);
/** An ask counts only from a window in front, as after a real press. */
const front = () => ps(`(New-Object -ComObject WScript.Shell).AppActivate(${app.pid})`);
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

  // The buttons (§22.3). This test never says yes to the sign-in question: that one writes to the profile of the person.
  const off = path.join(home, 'watch', 'off');
  fs.mkdirSync(path.dirname(off), { recursive: true }); fs.writeFileSync(off, '');
  const ask = (word) => p.evaluate((w) => { setTimeout(() => { location.href = `foreman-ask:${w}`; }, 0); }, word);
  assert.equal(await p.evaluate(() => navigator.userAgent), 'MetoriteForeman');
  /** Windows can refuse to bring a window to the front while a person works, so this tries again. */
  const shows = (what) => until(what, async () => { front(); await ask('resume'); await new Promise((r) => setTimeout(r, 700)); return dialogs().length === 1; }, 40000);
  await shows('the dialog');
  assert.deepEqual(dialogs(), ['Take new agents?']);
  await ask('service'); await ask('resume');
  await new Promise((r) => setTimeout(r, 1200));
  assert.deepEqual(dialogs(), ['Take new agents?'], 'one dialog at a time');
  const pressed = Date.now();
  key(13);
  await until('no dialog', async () => dialogs().length === 0);
  front(); await ask('resume');
  assert.ok(fs.existsSync(off), 'Enter presses Cancel');
  await until('the dialog after the rest, with no second press', async () => dialogs().length === 1, 8000);
  assert.ok(Date.now() - pressed >= 3000, 'a rest after a no');
  key(27);
  await until('no dialog', async () => dialogs().length === 0);
  await new Promise((r) => setTimeout(r, 3500));
  assert.ok(fs.existsSync(off), 'Escape changes nothing');
  await shows('the dialog a third time');
  pressAct();
  await until('new agents', async () => !fs.existsSync(off));
  for (const bad of ['resume?x', 'connect?x', 'folder%20']) await ask(bad);
  await new Promise((r) => setTimeout(r, 1200));
  assert.deepEqual(dialogs(), [], 'an unknown word does nothing');
  assert.equal(p.url(), `http://127.0.0.1:${screen}/`);
  say('a button only asks: Enter and Escape change nothing, and a press of the act does it');

  // Only the first question of `connect`, and only Cancel: a yes opens a browser, and the next steps read the clipboard.
  await until('the question to connect', async () => { front(); await ask('connect'); await new Promise((r) => setTimeout(r, 700)); return dialogs().length === 1; }, 40000);
  assert.deepEqual(dialogs(), ['Connect this PC to Metorite?']);
  key(13);
  await until('no dialog', async () => dialogs().length === 0);
  await new Promise((r) => setTimeout(r, 3500));
  assert.deepEqual(dialogs(), [], 'Enter presses Cancel, and no next question comes');
  assert.ok(!fs.existsSync(path.join(home, 'connection.json')));
  say('the question to connect has Cancel first, and it changes nothing');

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
  await until('no browser in memory', async () => !children(app.pid).some((c) => c.Name === 'msedgewebview2.exe'), 10000);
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
  // The window closes first: a browser that dies with its app can stay in Windows as a dead process that holds its folder.
  try { ps(`[void](Get-Process -Id ${app.pid}).CloseMainWindow(); Start-Sleep 2`); } catch { /* it ended */ }
  kill(app.pid);
  evil.close();
  try { execFileSync(process.execPath, [program, 'screen', '--stop'], { env, stdio: 'ignore' }); } catch { /* none ran */ }
  await new Promise((r) => setTimeout(r, 800));
  // The browser of a killed app can stay. Only one with the folder of this test in its command line ends here.
  ps(`Get-CimInstance Win32_Process -Filter "Name='msedgewebview2.exe'" | ? { $_.CommandLine -like '*${path.basename(home)}*' } | % { Stop-Process -Id $_.ProcessId -Force -EA SilentlyContinue }; Start-Sleep 1`);
  // A browser process can hold its folder a little longer. That must not hide the result of the test.
  try { fs.rmSync(home, { recursive: true, force: true, maxRetries: 10, retryDelay: 200 }); } catch { console.log(`Delete this folder of the test: ${home}`); }
}
