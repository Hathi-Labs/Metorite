// FORGE-W2 (task 5945): `foreman connect`, the store of the token and the header helper.
// The token here is random text of the right shape. No live call.
import test from 'node:test';
import assert from 'node:assert/strict';
import { EventEmitter } from 'node:events';
import { PassThrough } from 'node:stream';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { filesWith, forge, MACHINE, ME, newToken } from './forge-helpers.mjs';
import { FOREMAN, WIN } from './helpers.mjs';
import { connect, connectCode, readCode, readHidden, readLine, Stopped } from '../src/connect.mjs';
import { askAtTerminal } from '../src/screen/offer.mjs';
import { connectionFile, connectionInfo, forgetConnection, hasRunner, loadRunner, loadToken, mcpConfig, metoriteUrl, redact, runnerFile, saveConnection, savePair, saveRunner } from '../src/connection.mjs';

const HEADERS = path.join(path.dirname(fileURLToPath(import.meta.url)), '..', 'src', 'headers.mjs');
const REFUSED = { Authorization: 'Bearer box-token-helper-refused' };
const T = { timeout: 120000 };
const world = (name, body, options = { connected: false }) => test(name, T, async () => {
  const f = await forge(options);
  try { await body(f); } finally { await f.cleanup(); }
});
const give = (text) => ({ readSecret: async () => text });
const noFile = () => assert.ok(!fs.existsSync(connectionFile()), 'nothing is saved');

// ---- The sign-in ----

test('the search for a token finds a planted one, at the top and deep below', (t) => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'foreman-search-'));
  try {
    const token = newToken();
    const deep = path.join('a', 'b', 'deep.json');
    fs.mkdirSync(path.join(root, 'a', 'b'), { recursive: true });
    assert.throws(() => filesWith(root, token), /found no file/, 'a search of nothing is no proof');
    fs.writeFileSync(path.join(root, 'a', 'clean.txt'), 'nothing');
    assert.deepEqual(filesWith(root, token), []);
    fs.writeFileSync(path.join(root, 'top.log'), `x ${token} y`);
    fs.writeFileSync(path.join(root, deep), token);
    assert.deepEqual(filesWith(root, token).sort(), [deep, 'top.log']);
    const real = fs.readFileSync;
    t.mock.method(fs, 'readFileSync', (/** @type {any} */ f, /** @type {any[]} */ ...a) => { if (String(f).endsWith('clean.txt')) throw Object.assign(new Error('closed'), { code: 'EACCES' }); return real(f, ...a); });
    assert.throws(() => filesWith(root, token), /closed/, 'a file that does not open is no clean file');
  } finally { fs.rmSync(root, { recursive: true, force: true }); }
});

world('connect asks Metorite once who the token is, and saves it', async (f) => {
  assert.deepEqual(await connect(give(`  ${f.token}\n`)), { email: ME, machine: MACHINE });
  assert.equal(loadToken(), f.token);
  const { stamp, ...info } = connectionInfo();
  assert.deepEqual(info, { email: ME, machine: MACHINE });
  assert.ok(stamp);
  assert.deepEqual(f.calls().map((c) => c.tool).filter(Boolean), ['whoami']);
  assert.deepEqual(filesWith(f.root, f.token), WIN ? [] : [path.join('home', 'connection.json')]);
  const saved = JSON.parse(fs.readFileSync(connectionFile(), 'utf8'));
  assert.equal(saved.protection, WIN ? 'windows-user' : 'file-0600');
  if (!WIN) assert.equal(fs.statSync(connectionFile()).mode & 0o777, 0o600);
  const d = f.run(['disconnect', '--json']);
  assert.deepEqual(d.json, { connected: false, had: true });
  noFile();
  assert.throws(() => loadToken(), /not connected.*foreman connect/);
  assert.equal(f.run(['disconnect', '--json']).json.had, false);
});

world('a token of another shape is refused before any call, and no error repeats it', async (f) => {
  for (const bad of ['', 'abc', f.token.slice(0, -1), `${f.token}x`, f.token.replace('mbt_', 'mat_'), `Bearer ${f.token}`, `${f.token.slice(0, 20)} ${f.token.slice(21)}`, `${f.token.slice(0, -1)}é`]) {
    await assert.rejects(connect(give(bad)), (e) => /not a box token/.test(e.message) && (bad.length < 3 || !e.message.includes(bad)));
  }
  assert.equal(f.calls().length, 0);
  noFile();
});

world('a token that Metorite refuses is not saved, and a redirect is not followed', async (f) => {
  await assert.rejects(connect(give(newToken())), (e) => /did not accept/.test(e.message) && !e.message.includes('mbt_'));
  for (const status of [301, 302, 303, 307, 308]) {
    f.set({ status });
    await assert.rejects(connect(give(f.token)), /did not follow/);
  }
  assert.ok(f.calls().every((c) => c.path === '/mcp'));
  f.set({ status: 500 });
  await assert.rejects(connect(give(f.token)), /does not answer/);
  f.server.kill();
  await assert.rejects(connect(give(f.token)), (e) => /does not answer/.test(e.message) && !e.message.includes('mbt_'));
  noFile();
});

world('a machine with no name, or a token that may not work, is not saved', async (f) => {
  f.set({ who: { connection_name: null } });
  await assert.rejects(connect(give(f.token)), /gave no name for this machine/);
  f.set({ who: { connection_name: { untrusted_text: '  ' } } });
  await assert.rejects(connect(give(f.token)), /gave no name/);
  f.set({ who: { scopes: ['projects:read'] } });
  await assert.rejects(connect(give(f.token)), /may not read and change tasks/);
  f.set({ who: { scopes: ['box:runner'] } });
  await assert.rejects(connect(give(f.token)), /may not read and change tasks/);
  f.set({ who: { email: 'not an email' } });
  await assert.rejects(connect(give(f.token)), /did not say who/);
  noFile();
});

world('the token comes from a hidden prompt of a terminal only', async (f) => {
  const none = (r) => { assert.equal(r.code, 1); assert.ok(!(r.out + r.err).includes('mbt_')); noFile(); };
  for (const args of [[f.token], ['--token', f.token], [`--token=${f.token}`]]) {
    const r = f.run(['connect', ...args]);
    none(r);
    assert.match(r.err, /^Give nothing after "foreman connect"/);
  }
  const pipe = f.run(['connect'], { input: `${f.token}\n` });
  none(pipe);
  assert.match(pipe.err, /hidden prompt only\. Run this command in a terminal/);
  none(f.run(['connect'], { env: { METORITE_BOX_TOKEN: f.token, FOREMAN_TOKEN: f.token }, input: '' }));
  assert.equal(f.calls().length, 0);
});

// ---- One paste with both tokens (FORGE-8f) ----

const PROJECT = '11111111-2222-4333-8444-55555555555a';

test('a setup code holds two tokens that differ and at most one project, and nothing else', () => {
  const [a, b] = [newToken(), newToken()];
  assert.deepEqual(readCode(`${a}.${b}.${PROJECT.toUpperCase()}`), { agent: a, runner: b, projectId: PROJECT });
  assert.deepEqual(readCode(`${a}.${b}`), { agent: a, runner: b, projectId: null });
  for (const bad of ['', '.', a, `${a}.`, `${a}.${a}`, `${a}.${b}.`, `${a}.${b}.x`, `${a}.${b}.${PROJECT}.`, `${a}.${b}.${PROJECT}.x`, `${a} ${b}`, `${a}.${b.slice(1)}`, `${a}.${b}.${PROJECT}\n-x`]) assert.equal(readCode(bad), null, bad.replace(/mbt_/g, ''));
});

world('one setup code saves both tokens, and no output holds one', async (f) => {
  const runner = newToken();
  f.set({ runnerToken: runner });
  const c = await connectCode(give(` ${f.token}.${runner}.${PROJECT}\n`));
  assert.deepEqual(c, { email: ME, machine: MACHINE, projectId: PROJECT });
  assert.deepEqual([loadToken(), loadRunner()], [f.token, runner]);
  assert.deepEqual(f.calls().map((x) => x.tool).filter(Boolean), ['whoami', 'whoami']);
});

world('a setup code that is wrong in any part changes nothing: both tokens or none', async (f) => {
  const runner = newToken();
  f.set({ runnerToken: runner });
  await connectCode(give(`${f.token}.${runner}`));
  const was = [loadToken(), loadRunner()];
  const other = newToken();
  const no = async (text, why) => {
    await assert.rejects(connectCode(give(text)), (e) => why.test(e.message) && !e.message.includes('mbt_'));
    assert.deepEqual([loadToken(), loadRunner()], was);
  };
  const calls = f.calls().length;
  await no(`${f.token}.${runner}.`, /not a complete setup code/);
  await no(`${f.token}.${runner.slice(0, -4)}`, /not a complete setup code/);
  assert.equal(f.calls().length, calls, 'a wrong shape makes no call');
  // A dead half never names `foreman connect`: that command takes no code, and with --runner it makes a mixed pair.
  const anew = /^Metorite did not accept what you pasted\. In Metorite, set up this machine again and copy the new code\. Foreman saved nothing\.$/;
  await no(`${other}.${runner}.${PROJECT}`, anew);
  await no(`${f.token}.${other}.${PROJECT}`, anew);
  await no(`${runner}.${f.token}.${PROJECT}`, /./); // the wrong order
  f.set({ who: { scopes: ['projects:read'] } });
  await no(`${f.token}.${runner}.${PROJECT}`, /may not read and change tasks/);
});

test('a write that fails or stops leaves no half pair that can start an agent', { ...T, skip: WIN }, async () => {
  const f = await forge({ connected: false });
  try {
    const pair = { token: f.token, runner: newToken(), email: ME, machine: MACHINE };
    const old = () => { saveConnection({ token: newToken(), email: ME, machine: MACHINE }); saveRunner(newToken()); };
    const files = [runnerFile(), connectionFile()];
    for (const bad of files) { // the write of one file fails: none stays
      old();
      const real = fs.renameSync;
      const at = [];
      fs.renameSync = (from, to) => { at.push([to, connectionInfo() !== null, hasRunner()]); if (to === bad) throw new Error('full'); return real(from, to); };
      try { assert.throws(() => savePair(pair), /full/); } finally { fs.renameSync = real; }
      assert.deepEqual([connectionInfo(), hasRunner()], [null, false]);
      assert.ok(at.every(([, signedIn]) => !signedIn), 'the sign-in is the last write, so a stop before it is "not connected"');
    }
    for (const bad of files) { // the delete of one old file fails: the old sign-in never stays alone
      old();
      const [unlink, rm] = [fs.unlinkSync, fs.rmSync];
      const stop = (real) => (file, ...more) => { if (file === bad) throw new Error('held'); return real(file, ...more); };
      Object.assign(fs, { unlinkSync: stop(unlink), rmSync: stop(rm) });
      try { assert.throws(() => savePair(pair), /held/); } finally { Object.assign(fs, { unlinkSync: unlink, rmSync: rm }); }
      const whole = bad === connectionFile();
      assert.deepEqual([connectionInfo() !== null, hasRunner()], [whole, true], 'the whole old pair, or no sign-in');
      forgetConnection();
    }
    old();
    const was = files.map((x) => fs.readFileSync(x, 'utf8'));
    assert.throws(() => savePair({ ...pair, token: 'bad' }));
    assert.deepEqual(files.map((x) => fs.readFileSync(x, 'utf8')), was, 'a token that cannot be sealed keeps the old pair');
  } finally { await f.cleanup(); }
});

world('a stop at the second prompt keeps the old pair whole', async (f) => {
  const runner = newToken();
  f.set({ runnerToken: runner });
  await connectCode(give(`${f.token}.${runner}`));
  const was = [connectionFile(), runnerFile()].map((x) => fs.readFileSync(x, 'utf8'));
  const left = [f.token];
  await assert.rejects(connectCode({ readSecret: async () => { if (!left.length) throw new Error('You stopped the command.'); return left.shift(); } }), /stopped/);
  assert.deepEqual([connectionFile(), runnerFile()].map((x) => fs.readFileSync(x, 'utf8')), was);
});

test('an Enter from before a visible question does not answer it', async () => {
  const seen = [];
  const output = new PassThrough().on('data', (d) => seen.push(`show ${d}`));
  let raws = 0;
  const input = Object.assign(new PassThrough(), { isTTY: true, setRawMode: (on) => { seen.push(`raw ${on}`); raws += 1; if (raws === 1) input.write('\r\r'); } });
  let done = false;
  const asked = readLine('Which? ', input, output).then((x) => { done = true; return x; });
  await new Promise((r) => { setTimeout(r, 300); });
  assert.equal(done, false);
  assert.ok(seen.join().includes('Which? '));
  input.write('~/app\r');
  assert.equal(await asked, '~/app');
});

test('Ctrl+C stops at a visible question, also just before it shows', async () => {
  const tty = (key) => { let raws = 0; const input = Object.assign(new PassThrough(), { isTTY: true, setRawMode: (on) => { input.raw = on; raws += 1; if (raws === 1 && key) input.write(key); } }); return input; };
  const early = tty('\u0003');
  await assert.rejects(readLine('Which? ', early, new PassThrough()), Stopped);
  assert.equal(early.raw, false, 'the terminal is normal again');
  const late = tty('');
  const asked = readLine('Which? ', late, new PassThrough());
  setTimeout(() => late.write('\u0003'), 300);
  await assert.rejects(asked, Stopped);
  assert.equal(late.raw, false);
  assert.equal(await askAtTerminal('Which? ', tty('\u0003'), new PassThrough()), '', 'the offer of the desktop entry reads it as a no');
});

world('the code prompt takes the two tokens of an older dialog too', async (f) => {
  const runner = newToken();
  f.set({ runnerToken: runner });
  const left = [f.token, runner];
  const asked = [];
  const c = await connectCode({ readSecret: async (q) => { asked.push(q); return left.shift(); } });
  assert.deepEqual(c, { email: ME, machine: MACHINE, projectId: null });
  assert.deepEqual(asked.map((q) => q.split('.')[0]), ['Paste the setup code from Metorite', 'Paste the runner token of this machine']);
  assert.deepEqual([loadToken(), loadRunner()], [f.token, runner]);
  // A new first token with the old runner token would be a mixed pair, so the second prompt comes again.
  left.push(f.token, runner); asked.length = 0;
  await connectCode({ readSecret: async (q) => { asked.push(q); return left.shift(); } });
  assert.equal(asked.length, 2);
  assert.ok(hasRunner());
});

world('foreman connect --code takes no code as an argument and none from a pipe', async (f) => {
  const code = `${f.token}.${newToken()}.${PROJECT}`;
  const arg = f.run(['connect', '--code', code]);
  assert.match(arg.err, /^Give nothing after "foreman connect --code"/);
  const pipe = f.run(['connect', '--code'], { input: `${code}\n` });
  assert.match(pipe.err, /hidden prompt only/);
  for (const r of [arg, pipe]) assert.ok(!(r.out + r.err).includes('mbt_'));
  assert.equal(f.calls().length, 0);
  noFile();
});

test('a visible question gives the line, and null when the terminal closes', async () => {
  const io = () => ({ input: new PassThrough(), output: new PassThrough() });
  const a = io();
  const one = readLine('Which? ', a.input, a.output);
  a.input.write('~/my app\n');
  assert.equal(await one, '~/my app');
  const b = io();
  const two = readLine('Which? ', b.input, b.output);
  b.input.end();
  assert.equal(await two, null);
});

/** A fake terminal. It records what happened, in order. */
function terminal() {
  const seen = [];
  const input = Object.assign(new EventEmitter(), {
    isTTY: true, setRawMode: (on) => seen.push(`raw ${on}`), resume: () => seen.push('resume'), pause: () => seen.push('pause'),
  });
  const output = { write: (s) => { seen.push(`show ${JSON.stringify(s)}`); } };
  return { seen, input, output };
}

test('the prompt hides the text before it asks, shows nothing, and gives the terminal back', async () => {
  const t = terminal();
  const p = readHidden('Token: ', t.input, t.output);
  for (const part of ['\u001b[200~sec', 'rex', '\u007f', 't\u001b[D', '\u001b[201~', '\r']) t.input.emit('data', Buffer.from(part));
  assert.equal(await p, 'secret');
  assert.deepEqual(t.seen, ['raw true', 'show "Token: "', 'resume', 'show "\\n"', 'resume', 'pause', 'raw false']);
});

// On Windows, a terminal that leaves the raw mode while a read runs keeps a read of one line, and that read eats an
// answer (P2-1 of SRV-1a). This fake knows when a read runs, as Node does: it ends one turn after `pause`.
test('no question leaves the raw mode while a read runs, so each of seven answers in a row arrives', async () => {
  const input = /** @type {any} */ (new PassThrough());
  let reading = false; let raw = false; let bad = 0;
  const [resume, pause] = [input.resume.bind(input), input.pause.bind(input)];
  Object.assign(input, {
    isTTY: true,
    resume: () => { reading = true; return resume(); },
    pause: () => { pause(); process.nextTick(() => { if (!input.readableFlowing) reading = false; }); return input; },
    setRawMode: (/** @type {boolean} */ on) => { if (!on && raw && reading) bad += 1; raw = on; },
  });
  const got = [];
  for (const [i, ask] of [readHidden, readLine, readLine, readHidden, readLine, askAtTerminal, askAtTerminal].entries()) {
    let text = '';
    const output = new PassThrough().on('data', (d) => { if (!text && String(d).includes('Which? ')) { text = `answer ${i}`; setImmediate(() => input.write(`${text}\rrest of a paste\r`)); } });
    got.push(await ask('Which? ', input, output));
    assert.deepEqual([raw, reading], [false, false], 'the next program gets a normal terminal, and no read is left');
  }
  assert.deepEqual(got, ['answer 0', 'answer 1', 'answer 2', 'answer 3', 'answer 4', 'answer 5', 'answer 6']);
  assert.equal(bad, 0);
});

/** A terminal that types `keys` when it sees the question. @param {(input: any) => void} keys */
const typed = (keys) => {
  const input = Object.assign(/** @type {any} */ (new PassThrough()), { isTTY: true, raw: false, setRawMode: (/** @type {boolean} */ on) => { input.raw = on; } });
  let seen = false;
  const output = new PassThrough().on('data', (d) => { if (!seen && String(d).includes('Which? ')) { seen = true; setImmediate(() => keys(input)); } });
  return { input, output };
};

test('Ctrl+Z at a question does nothing, so no shell gets a raw terminal', async (t) => {
  const kill = t.mock.method(process, 'kill', () => true);
  const real = /** @type {any} */ (Object.getOwnPropertyDescriptor(process, 'platform'));
  Object.defineProperty(process, 'platform', { ...real, value: 'linux' });
  try {
    for (const ask of [readHidden, readLine]) {
      const { input, output } = typed((i) => i.write('a\u001ab\r'));
      assert.equal(await ask('Which? ', input, output), 'ab');
      assert.equal(input.raw, false);
    }
    assert.equal(kill.mock.callCount(), 0, 'the process does not sleep');
  } finally { Object.defineProperty(process, 'platform', real); }
});

test('the rest of a slow paste is dropped too, and never without an end', async (t) => {
  let day = Date.now();
  t.mock.method(Date, 'now', () => { day -= 60000; return day; }); // the clock of the day goes back
  const slow = typed((i) => { i.write('answer\r'); let n = 0; const go = setInterval(() => { i.write('rest'); if ((n += 1) === 6) clearInterval(go); }, 40); });
  assert.equal(await readLine('Which? ', slow.input, slow.output), 'answer');
  await new Promise((r) => { setTimeout(r, 300); }); // the paste ends after 240 ms
  assert.equal(slow.input.read(), null, 'the shell gets nothing');
  /** @type {any} */ let held;
  const stuck = typed((i) => { i.write('answer\r'); held = setInterval(() => i.write('x'), 20); });
  try { assert.equal(await readLine('Which? ', stuck.input, stuck.output), 'answer', 'a key that is held down ends too'); } finally { clearInterval(held); }
});

test('a terminal that is closed before the question gives no answer, and nobody waits', async () => {
  const { input, output } = typed(() => {});
  input.end();
  input.resume();
  await new Promise((r) => { input.once('end', r); });
  assert.equal(await readLine('Which? ', input, output), null);
  await assert.rejects(readHidden('Which? ', input, output), /You stopped the command/);
  const gone = typed(() => {});
  gone.input.destroy();
  assert.equal(await readLine('Which? ', gone.input, gone.output), null, 'a terminal with a read error');
});

/** Type into a REAL console window of Windows. The window is hidden, and it belongs to the test. */
const CONSOLE = String.raw`
Add-Type -TypeDefinition @'
using System; using System.IO; using System.Runtime.InteropServices; using System.Threading; using System.Diagnostics;
public static class C {
  [StructLayout(LayoutKind.Sequential, CharSet=CharSet.Unicode)] struct SI { public int cb; public IntPtr a, b, c; public int x, y, w, h, cx, cy, fill, flags; public short show, r2; public IntPtr r3, i, o, e; }
  [StructLayout(LayoutKind.Sequential)] struct PI { public IntPtr p, t; public int pid, tid; }
  [StructLayout(LayoutKind.Sequential, CharSet=CharSet.Unicode)] struct REC { public short type, pad; public int down; public short rep, vk, scan; public char ch; public int ctl; }
  [DllImport("kernel32", CharSet=CharSet.Unicode, SetLastError=true)] static extern bool CreateProcessW(string a, string cmd, IntPtr p, IntPtr t, bool inh, int fl, IntPtr env, string dir, ref SI si, out PI pi);
  [DllImport("kernel32")] static extern bool FreeConsole();
  [DllImport("kernel32", SetLastError=true)] static extern bool AttachConsole(int pid);
  [DllImport("kernel32", CharSet=CharSet.Unicode)] static extern IntPtr CreateFileW(string n, uint a, int s, IntPtr p, int d, int f, IntPtr t);
  [DllImport("kernel32", CharSet=CharSet.Unicode)] static extern bool WriteConsoleInputW(IntPtr h, REC[] r, int n, out int w);
  static string Log(string f) { try { using (var s = new StreamReader(new FileStream(f, FileMode.Open, FileAccess.Read, FileShare.ReadWrite))) return s.ReadToEnd(); } catch (IOException) { return ""; } }
  public static void Run(string cmd, string log, string[] keys) {
    var si = new SI(); si.cb = Marshal.SizeOf(typeof(SI)); si.flags = 1; PI pi;
    if (!CreateProcessW(null, cmd, IntPtr.Zero, IntPtr.Zero, false, 0x10, IntPtr.Zero, null, ref si, out pi)) throw new Exception("start " + Marshal.GetLastWin32Error());
    var p = Process.GetProcessById(pi.pid); var t = Stopwatch.StartNew(); var h = IntPtr.Zero;
    try {
      for (int i = 0; i < keys.Length; i++) {
        while (!Log(log).Contains("ask " + i + "\n") && !p.HasExited && t.ElapsedMilliseconds < 40000) Thread.Sleep(20);
        if (p.HasExited) break;
        Thread.Sleep(300);
        if (h == IntPtr.Zero) { FreeConsole(); if (!AttachConsole(pi.pid)) throw new Exception("attach " + Marshal.GetLastWin32Error()); h = CreateFileW("CONIN$", 0xC0000000, 3, IntPtr.Zero, 3, 0, IntPtr.Zero); }
        var s = keys[i].Replace("<enter>", "\r").Replace("<stop>", "\u0003"); var r = new REC[s.Length * 2];
        for (int k = 0; k < r.Length; k++) { var c = s[k / 2]; r[k].type = 1; r[k].down = 1 - k % 2; r[k].rep = 1; r[k].ch = c; r[k].vk = (short)(c == '\r' ? 13 : c == '\u0003' ? 67 : 0); r[k].ctl = c == '\u0003' ? 8 : 0; }
        int n; WriteConsoleInputW(h, r, r.Length, out n);
      }
      p.WaitForExit(8000);
    } finally { if (!p.HasExited) p.Kill(); }
  }
}
'@
[C]::Run($env:T_CMD, $env:T_LOG, $env:T_KEYS.Split('|'))
`;
test('in a real console of Windows, each of four answers arrives, also after a paste, and Ctrl+C stops', { timeout: 180000, skip: !WIN }, () => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'foreman-console-'));
  try {
    const [log, main] = ['log.txt', 'main.mjs'].map((n) => path.join(root, n));
    // `main` asks one question for each letter: h is hidden, v is visible.
    fs.writeFileSync(main, `import fs from 'node:fs';
      const { readHidden, readLine } = await import(${JSON.stringify(new URL('../src/connect.mjs', import.meta.url).href)});
      const say = (t) => fs.appendFileSync(${JSON.stringify(log)}, t + '\\n');
      const show = process.stderr.write.bind(process.stderr);
      let n = 0;
      process.stderr.write = (t, ...a) => { const r = show(t, ...a); if (String(t).includes('Which ' + n + '?')) say('ask ' + n); return r; };
      for (const k of process.argv[2]) {
        try { say('got ' + await (k === 'h' ? readHidden : readLine)('Which ' + n + '? ')); } catch (e) { say('stopped'); break; }
        n += 1;
      }`);
    const run = (/** @type {string} */ kinds, /** @type {string[]} */ keys) => {
      fs.rmSync(log, { force: true });
      const r = spawnSync('powershell.exe', ['-NoProfile', '-NonInteractive', '-Command', '-'], { input: `${CONSOLE}\n`, encoding: 'utf8', timeout: 60000, windowsHide: true, env: { ...process.env, T_CMD: `"${process.execPath}" "${main}" ${kinds}`, T_LOG: log, T_KEYS: keys.join('|') } });
      assert.equal(r.stderr, '');
      return fs.readFileSync(log, 'utf8').split('\n').filter((l) => /^(got|stopped)/.test(l)).join();
    };
    assert.equal(run('vvvv', ['a<enter>', 'b<enter>', 'c<enter>', 'd<enter>']), 'got a,got b,got c,got d');
    assert.equal(run('hvvv', ['a<enter>x<enter>y<enter>', 'b<enter>', 'c<enter>x<enter>', 'd<enter>']), 'got a,got b,got c,got d', 'the rest of a paste answers nothing');
    assert.equal(run('vvv', ['a<enter>', '<stop>', 'c<enter>']), 'got a,stopped');
  } finally { fs.rmSync(root, { recursive: true, force: true, maxRetries: 5, retryDelay: 100 }); }
});

test('the prompt ends with Ctrl+C, and it refuses what is not a terminal', async () => {
  for (const end of ['\u0003', '\u0004']) {
    const t = terminal();
    const p = readHidden('Token: ', t.input, t.output);
    t.input.emit('data', Buffer.from(`abc${end}`));
    await assert.rejects(p, /You stopped the command/);
    assert.equal(t.seen.filter((s) => s === 'raw false').length, 1);
  }
  assert.throws(() => readHidden('x', new EventEmitter()), /in a terminal/);
  assert.throws(() => readHidden('x', Object.assign(terminal().input, { isTTY: false })), /in a terminal/);
});

/** Run `foreman connect` on a real terminal of Linux, through Python's pty module. */
const PTY = `
import os, pty, sys, time, select
node, foreman, token = sys.argv[1], sys.argv[2], sys.stdin.readline().strip()
pid, fd = pty.fork()
if pid == 0:
    os.execv(node, [node, foreman, 'connect'])
out = b''
sent = False
end = time.time() + 30
while time.time() < end:
    if select.select([fd], [], [], 0.2)[0]:
        try: part = os.read(fd, 4096)
        except OSError: break
        if not part: break
        out += part
    if not sent and b'press Enter' in out:
        os.write(fd, token.encode() + b'\\r')
        sent = True
sys.stdout.write(out.decode('utf-8', 'replace'))
sys.exit(os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1]))
`;
test('on a real terminal, connect shows who and where, and never the token', { ...T, skip: WIN || spawnSync('python3', ['-c', 'import pty, os; os.waitstatus_to_exitcode']).status !== 0 }, async () => {
  const f = await forge({ connected: false });
  try {
    const r = spawnSync('python3', ['-c', PTY, process.execPath, FOREMAN], { env: f.env, input: `${f.token}\n`, encoding: 'utf8', timeout: 60000 });
    assert.equal(r.status, 0, r.stdout + r.stderr);
    assert.match(r.stdout, /Connected as me@example\.invalid on My PC\.\r?\nTo let "Ask an agent" start work on this machine, run: foreman watch/);
    assert.ok(!r.stdout.includes(f.token), 'the terminal never showed the token');
    assert.equal(loadToken(), f.token);
  } finally { await f.cleanup(); }
});

// ---- The store ----

world('a saved token that this user did not save, or that is changed, does not open', async (f) => {
  saveConnection({ token: f.token, email: ME, machine: MACHINE });
  const good = fs.readFileSync(connectionFile(), 'utf8');
  const bad = (patch) => {
    fs.writeFileSync(connectionFile(), JSON.stringify({ ...JSON.parse(good), ...patch }));
    assert.throws(() => loadToken(), (e) => /not safe to use or does not open/.test(e.message) && !e.message.includes('mbt_'));
  };
  bad({ secret: 'x' }); bad({ secret: 'A'.repeat(200) }); bad({ secret: null }); bad({ secret: `${f.token} ` });
  fs.writeFileSync(connectionFile(), 'not json');
  assert.throws(() => loadToken(), /does not open/);
  if (WIN) bad({ secret: f.token }); // a plain token is not a protected one
  fs.writeFileSync(connectionFile(), good);
  assert.equal(loadToken(), f.token);
});

test('on Linux, a loose mode, a link and a second hard link are refused', { ...T, skip: WIN }, async () => {
  const f = await forge({ connected: false });
  try {
    const refused = () => assert.throws(() => loadToken(), /not safe to use/);
    saveConnection({ token: f.token, email: ME, machine: MACHINE });
    fs.chmodSync(connectionFile(), 0o640); refused();
    fs.chmodSync(connectionFile(), 0o600); assert.equal(loadToken(), f.token);
    const twin = path.join(f.root, 'twin');
    fs.linkSync(connectionFile(), twin); refused();
    fs.unlinkSync(twin); assert.equal(loadToken(), f.token);
    fs.renameSync(connectionFile(), twin); fs.symlinkSync(twin, connectionFile()); refused();
  } finally { await f.cleanup(); }
});

world('redact hides a token of any length', async () => {
  assert.equal(redact('a mbt_abc b MBT_x-y_z.'), 'a mbt_[redacted] b mbt_[redacted].');
});

// ---- The header helper and the MCP file ----

const helper = (args, env = {}) => spawnSync(process.execPath, [HEADERS, ...args], { cwd: process.env.FOREMAN_HOME, env: { ...process.env, ...env }, encoding: 'utf8', timeout: 30000, windowsHide: true });

world('the helper gives the token to Metorite only, and a refusal is no token', async (f) => {
  saveConnection({ token: f.token, email: ME, machine: MACHINE });
  const file = connectionFile();
  const good = helper([file], { CLAUDE_CODE_MCP_SERVER_URL: metoriteUrl() });
  assert.deepEqual([good.status, JSON.parse(good.stdout)], [0, { Authorization: `Bearer ${f.token}` }]);
  const refuse = (r) => { assert.deepEqual([r.status, JSON.parse(r.stdout)], [0, REFUSED]); assert.ok(!r.stderr.includes('mbt_')); };
  for (const url of ['https://evil.invalid/mcp', 'https://mcp.metorite.com.evil.invalid/mcp', `${metoriteUrl()}/`, '']) refuse(helper([file], { CLAUDE_CODE_MCP_SERVER_URL: url }));
  refuse(helper([file]));
  refuse(helper([], { CLAUDE_CODE_MCP_SERVER_URL: metoriteUrl() }));
  refuse(helper(['connection.json'], { CLAUDE_CODE_MCP_SERVER_URL: metoriteUrl() })); // not a full path
  // The environment cannot name another store.
  refuse(helper([], { CLAUDE_CODE_MCP_SERVER_URL: metoriteUrl(), FOREMAN_HOME: f.home }));
  forgetConnection();
  refuse(helper([file], { CLAUDE_CODE_MCP_SERVER_URL: metoriteUrl() }));
});

world('only a test can name another address, only on this computer, and a test never gets the real one', async () => {
  const keep = { ...process.env };
  const at = (url, testing = '1') => { process.env.FOREMAN_METORITE_URL = url; process.env.FOREMAN_TEST = testing; return metoriteUrl(); };
  try {
    assert.equal(at('http://127.0.0.1:80/mcp'), 'http://127.0.0.1:80/mcp');
    for (const url of ['http://127.0.0.1:80/mcp', 'https://evil.invalid/mcp', '']) assert.equal(at(url, ''), 'https://mcp.metorite.com/mcp', url);
    // A test that names no good address reaches nothing, and never the real server.
    for (const url of ['', 'https://mcp.metorite.com/mcp', 'https://evil.invalid/mcp', 'http://127.0.0.1:80@evil.invalid/mcp', 'http://127.0.0.1.evil.invalid:80/mcp', 'http://127.0.0.1:80/mcp\nx']) assert.equal(at(url), 'http://127.0.0.1:9/none', url);
  } finally { Object.assign(process.env, keep); }
});

world('the MCP file holds a command and no token, and a strange folder name is refused', async (f) => {
  saveConnection({ token: f.token, email: ME, machine: MACHINE });
  const c = mcpConfig().mcpServers.metorite;
  assert.deepEqual(Object.keys(c).sort(), ['headersHelper', 'type', 'url']);
  assert.ok(!JSON.stringify(c).includes('mbt_'));
  assert.equal(c.headersHelper, `"${process.execPath}" "${HEADERS}" "${path.resolve(connectionFile())}"`);
  const keep = process.env.FOREMAN_HOME;
  try {
    for (const name of WIN ? ['a%PATH%b', 'a$b', 'a!b', 'a`b'] : ['a"b', 'a$(x)b', 'a`b', 'a\\b']) {
      process.env.FOREMAN_HOME = path.join(f.root, name);
      assert.throws(() => mcpConfig(), /a character that the sign-in helper cannot use/, name);
    }
  } finally { process.env.FOREMAN_HOME = keep; }
});
