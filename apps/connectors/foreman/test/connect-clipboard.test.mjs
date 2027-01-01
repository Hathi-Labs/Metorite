// APP-3b (task 7339, metorite_forge.md §22.3, B17 to B22): `foreman connect --clipboard` of the Foreman app.
// The clipboard is a parameter here. No test of this file reads or empties the clipboard of the machine.
import test from 'node:test';
import assert from 'node:assert/strict';
import cp, { spawnSync } from 'node:child_process';
import crypto from 'node:crypto';
import fs from 'node:fs';
import { syncBuiltinESMExports } from 'node:module';
import path from 'node:path';
import { filesWith, MACHINE, ME, newToken, PERSON, world } from './forge-helpers.mjs';
import { WIN } from './helpers.mjs';
import { clipboardCommand, PS_CLEAR, PS_READ, windowsClipboard } from '../src/clipboard.mjs';
import { connectCode } from '../src/connect.mjs';
import { connectionFile, connectionInfo, loadRunner, loadToken, powershell, runnerFile, saveConnection, savedOrganization, savedProject, savePair } from '../src/connection.mjs';
import { allowFolder, jobsDir, saveBindings } from '../src/store.mjs';

// This process can run inside a coding agent, and a person runs the command in the tests that do not say so.
const MARKS = ['CLAUDECODE', 'CODEX_SANDBOX', 'CODEX_THREAD_ID', 'GEMINI_CLI'];
for (const k of MARKS) delete process.env[k];

const ORG = '11111111-2222-4333-8444-555555555555';
const ORG2 = '22222222-2222-4333-8444-555555555555';
const P1 = '0aaaaaaa-2222-4333-8444-555555555555';
const PRIVATE = 'PRIVATE-words-of-the-person';
const NO_CODE = 'Foreman found no setup code on the clipboard. In Metorite, press Copy beside the code, then try again. Nothing changed.';

/** A clipboard that counts, and that compares as the PowerShell text does. */
const clip = (text) => ({
  text, reads: 0, clears: [],
  read() { this.reads += 1; return this.text; },
  clear(code) { this.clears.push(code); if (this.text.trim() === code) this.text = ''; return true; },
});
const at = (name, body) => world(name, { connected: false }, async (f) => {
  const runner = newToken();
  f.set({ runnerToken: runner, who: { organization_id: ORG } });
  f.code = `${f.token}.${runner}.${P1}`; f.runner = runner;
  await body(f);
});
/** Run the command as `connect --json` does, and give its answer and all that it wrote. */
async function app(clipboard, ...words) { return appWith({ clipboard }, ...words); }
async function appWith(o, ...words) {
  const said = [];
  const was = [console.log, console.error];
  console.log = (...a) => said.push(a.join(' ')); console.error = console.log;
  let r = null; let error = null;
  try {
    await clipboardCommand(['connect', '--clipboard', ...words, '--json'], (data, text) => { r = data; said.push(JSON.stringify(data), text); }, { platform: 'win32', ...o });
  } catch (e) { error = e.message; said.push(String(e.stack), JSON.stringify(e)); } finally { [console.log, console.error] = was; }
  return { r, error, said: said.join('\n') };
}
const plan = (c) => app(c, '--plan');
const save = (c, check) => app(c, `--who=${check}`);
/** Each byte of the two files of the sign-in, to prove that nothing changed. */
const seat = () => [connectionFile(), runnerFile()].map((p) => (fs.existsSync(p) ? fs.readFileSync(p, 'utf8') : null));
const network = (f) => f.calls().filter((c) => c.method).length;
/** A job that works now, as the store holds it. */
const working = (id = 'aaaaaaa1') => { const d = path.join(jobsDir(), id); fs.mkdirSync(d, { recursive: true }); const now = new Date().toISOString(); fs.writeFileSync(path.join(d, 'job.json'), JSON.stringify({ id, agent: 'claude', status: 'running', turn: 1, startedAt: now, turnStartedAt: now })); fs.writeFileSync(path.join(d, 'heartbeat.1'), '{}'); return d; };
/** Do one thing at the moment when the last read of the plan goes out. */
async function during(act, body) {
  const real = globalThis.fetch; let done = false;
  globalThis.fetch = (/** @type {any} */ u, /** @type {any} */ o) => { if (!done && String(o?.body).includes('get_project')) { done = true; act(); } return real(u, o); };
  try { return await body(); } finally { globalThis.fetch = real; assert.ok(done, 'the moment came'); }
}

// ---- B17 ----

at('B17 the plan saves nothing, the yes saves both tokens, and no output and no other file holds the code', async (f) => {
  const c = clip(`\n ${f.code}\r\n`);
  const p = await plan(c);
  assert.deepEqual(seat(), [null, null]);
  assert.deepEqual(p.r, { email: ME, machine: MACHINE, project: { id: P1, name: 'Website' }, otherOrganization: false, check: crypto.createHash('sha256').update(JSON.stringify([ME, MACHINE, ORG, P1, crypto.createHash('sha256').update(f.code).digest('hex')])).digest('hex') });
  const s = await save(c, p.r.check);
  assert.deepEqual(s.r, { connected: true, email: ME, machine: MACHINE, project: { id: P1, name: 'Website' }, cleared: true });
  assert.deepEqual([loadToken(), loadRunner(), savedProject(), savedOrganization()], [f.token, f.runner, P1, ORG]);
  for (const secret of [f.code, f.token, f.runner]) assert.ok(!(p.said + s.said).includes(secret));
  assert.deepEqual(filesWith(f.root, f.code), []);
  assert.deepEqual([filesWith(f.root, f.token), filesWith(f.root, f.runner)], WIN ? [[], []] : [[path.join('home', 'connection.json')], [path.join('home', 'connection-runner.json')]]);
});

at('B17 no error repeats a word of the clipboard, also when its reader fails with those words', async (f) => {
  const all = [
    await plan(clip(PRIVATE)), await plan(clip(`${f.code} ${PRIVATE}`)), await save(clip(PRIVATE), 'a'.repeat(64)),
    await plan({ read() { throw new Error(`${PRIVATE} ${f.code}`); }, clear: () => true }),
    await app(clip(f.code), f.token), await app(clip(f.code), '--plan', f.code), await app(clip(f.code)), await app(clip(f.code), `--who=${f.code}`), await app(clip(f.code), '--who=abc'),
  ];
  for (const x of all) { assert.ok(x.error); for (const s of [PRIVATE, f.code, f.token, f.runner]) assert.ok(!x.said.includes(s), x.error); }
  for (const s of [PRIVATE, f.token]) assert.deepEqual(filesWith(f.root, s), []);
  assert.deepEqual(seat(), [null, null]);
});

test('B17 the code is in no argument and in no environment value of PowerShell, and it goes in on stdin', () => {
  const code = `${newToken()}.${newToken()}.${P1}`;
  const real = cp.spawnSync; const calls = [];
  cp.spawnSync = /** @type {any} */ ((exe, args, o) => { calls.push({ exe, args, o }); return { status: 0, stdout: args.at(-1) === PS_READ ? code : 'emptied' }; });
  syncBuiltinESMExports();
  let c;
  try { const w = windowsClipboard(powershell); c = [w.read(), w.clear(code)]; } finally { cp.spawnSync = real; syncBuiltinESMExports(); }
  assert.deepEqual(c, [code, true]);
  assert.deepEqual(calls.map((x) => [x.args.at(-1) === PS_READ || x.args.at(-1) === PS_CLEAR, x.o.input, x.o.stdio[2], x.o.windowsHide, x.o.timeout]), [[true, '\n', 'ignore', true, 10000], [true, `${code}\n`, 'ignore', true, 10000]]);
  for (const x of calls) { assert.match(x.exe, /powershell\.exe$/); assert.ok(!JSON.stringify([x.exe, x.args, x.o.env]).includes('mbt_' + code.slice(4, 20))); }
});

test('B17 the two texts are fixed, with no cmdlet, and the comparison stands before the empty', () => {
  for (const t of [PS_READ, PS_CLEAR]) {
    assert.doesNotMatch(t.replace(/'\\A.*?\\z'/, ''), /\b[A-Za-z]+-[A-Za-z]+\b/, 'a cmdlet');
    assert.doesNotMatch(t, /"|\$env:|\$args|Start|IO\.File/);
    assert.match(t, /^\$ErrorActionPreference='Stop';/);
  }
  assert.ok(PS_READ.indexOf('IsMatch(') < PS_READ.indexOf('Out.Write('));
  assert.doesNotMatch(PS_READ, /Clear\(/);
  assert.ok(PS_CLEAR.indexOf('In.ReadLine()') < PS_CLEAR.indexOf('::Equals(') && PS_CLEAR.indexOf('::Equals(') < PS_CLEAR.indexOf('::Clear()'));
  assert.doesNotMatch(PS_CLEAR, /Write\(\$/, 'it gives no word of the clipboard');
  assert.match(PS_READ, /else\{\[Console\]::Out\.Write\('none'\)\}$/, 'a text that is no code has its own answer');
  assert.match(PS_CLEAR, /elseif\(\$c\.Length -gt 0\)\{\[Console\]::Out\.Write\('other'\)\}$/, 'an empty read is no answer');
});

test('B17 a test gets no real clipboard', () => {
  const was = process.env.FOREMAN_TEST; process.env.FOREMAN_TEST = '1';
  try { assert.throws(() => windowsClipboard(), /A test must give its own clipboard/); } finally { if (was === undefined) delete process.env.FOREMAN_TEST; else process.env.FOREMAN_TEST = was; }
});

/** The same PowerShell texts, with a class of ours in place of the clipboard of Windows. The text of it comes on the last line of stdin. */
test('B17 B19 Windows PowerShell reads a whole code only, and it empties only that code', { skip: !WIN, timeout: 120000 }, () => {
  const fake = [
    'class FakeClip {', 'static [string]$t=$null',
    "static [void]Load(){if([String]::IsNullOrEmpty([FakeClip]::t)){[FakeClip]::t=[Console]::In.ReadLine().Replace('~',[string][char]10)}}",
    'static [string]GetText([string]$k){[FakeClip]::Load();return [FakeClip]::t}', "static [void]Clear(){[FakeClip]::t='GONE'}", '}', '',
  ].join('\n');
  const run = (script, input) => {
    const text = fake + script.replaceAll('[Windows.Forms.Clipboard]', '[FakeClip]') + ";[Console]::Out.Write('|'+([FakeClip]::t -ceq 'GONE'))";
    assert.doesNotMatch(text, /Forms\.Clipboard|Windows\.Clipboard/, 'never the real one');
    const r = spawnSync(path.join(process.env.SystemRoot || 'C:\\Windows', 'System32', 'WindowsPowerShell', 'v1.0', 'powershell.exe'), ['-NoLogo', '-NoProfile', '-NonInteractive', '-Command', text], { input: `${input}\n`, encoding: 'utf8', windowsHide: true, timeout: 60000 });
    assert.equal(r.status, 0, r.stderr);
    return r.stdout;
  };
  const code = `${newToken()}.${newToken()}.${P1}`;
  assert.equal(run(PS_READ, `~ ${code} ~`), `${code}|False`);
  for (const bad of [PRIVATE, `${code}~${PRIVATE}`, `${PRIVATE} ${code}`, code.slice(0, 47), code.slice(0, 95), code.replaceAll('mbt_', 'MBT_')]) assert.equal(run(PS_READ, bad), 'none|False', 'another text never leaves PowerShell');
  assert.equal(run(PS_CLEAR, `${code}\n ${code}~`), 'emptied|True');
  const swapped = code.slice(0, 10) + [...code.slice(10, 47)].map((x) => (x === x.toLowerCase() ? x.toUpperCase() : x.toLowerCase())).join('') + code.slice(47);
  for (const other of [PRIVATE, `${code}x`, swapped]) assert.equal(run(PS_CLEAR, `${code}\n${other}`), 'other|False');
  assert.deepEqual([run(PS_READ, ' ~'), run(PS_CLEAR, `${code}\n ~`)], ['none|False', '|False']);
});

// ---- B18 ----

at('B18 an agent is refused before a read of the clipboard, at both calls, and so is another system', async (f) => {
  const c = clip(f.code);
  for (const k of MARKS) {
    process.env[k] = '1';
    try { for (const x of [await plan(c), await save(c, 'a'.repeat(64))]) assert.match(x.error, /A person must connect this PC/); } finally { delete process.env[k]; }
    assert.match(f.run(['connect', '--clipboard', '--plan', '--json'], { env: { ...PERSON, [k]: '1' } }).json.error, /A person must connect this PC/);
  }
  for (const platform of ['linux', 'darwin']) await assert.rejects(clipboardCommand(['connect', '--clipboard', '--plan'], () => {}, { clipboard: c, platform }), /on Windows only/);
  assert.equal(c.reads, 0);
  assert.equal(network(f), 0);
  // The real program in a test never gets the clipboard of this machine.
  assert.match(f.run(['connect', '--clipboard', '--plan', '--json'], { env: PERSON }).json.error, WIN ? /A test must give its own clipboard/ : /on Windows only/);
  assert.deepEqual(seat(), [null, null]);
});

at('B18 each text that is not one whole code gives the one sentence, and Metorite hears nothing', async (f) => {
  const two = `${f.token}.${f.runner}`;
  for (const bad of ['none', '', ' \n', PRIVATE, f.token, two, `${two}.`, `${two}.x`, `${f.code}\n${f.code}`, `${f.code}.${P1}`, `${f.code} x`, `"${f.code}"`, `${f.token}.${f.token}.${P1}`, f.code.replace('mbt_', 'MBT_')]) {
    const c = clip(bad);
    for (const x of [await plan(c), await save(c, 'a'.repeat(64))]) assert.equal(x.error, NO_CODE);
    assert.equal(c.clears.length, 0);
  }
  assert.equal(network(f), 0);
  assert.deepEqual(seat(), [null, null]);
});

at('B18 a clipboard that does not read has its own sentence', async (f) => {
  for (const read of [() => null, () => { throw new Error(f.code); }, windowsClipboard(() => null).read]) {
    for (const words of ['--plan', `--who=${'a'.repeat(64)}`]) assert.equal((await app({ read, clear: () => true }, words)).error, 'Foreman could not read the clipboard. Try again, or run: foreman connect --code');
  }
  assert.equal((await plan(windowsClipboard(() => 'none'))).error, NO_CODE);
  assert.equal(network(f), 0);
});

at('B18 an old code gives the sentence of connect --code, and each half counts', async (f) => {
  for (const code of [`${newToken()}.${f.runner}.${P1}`, `${f.token}.${newToken()}.${P1}`]) {
    const c = clip(code); const x = await plan(c);
    assert.match(x.error, /^Metorite did not accept what you pasted\..*copy the new code/);
    assert.deepEqual([c.text, c.clears], [code, []]);
  }
  assert.deepEqual(seat(), [null, null]);
});

// ---- B19 ----

at('B19 after a success the clipboard is empty, and a newer text of the person stays', async (f) => {
  const c = clip(` ${f.code}\n`);
  const p = (await plan(c)).r;
  assert.deepEqual([c.text, c.clears], [` ${f.code}\n`, []], 'a plan empties nothing, so a "no" leaves the clipboard');
  assert.equal((await save(c, p.check)).r.cleared, true);
  assert.deepEqual([c.text, c.clears], ['', [f.code]]);
});

at('B19 a text that came after the read stays', async (f) => {
  const c = clip(f.code); const p = (await plan(c)).r;
  await during(() => { c.text = PRIVATE; }, async () => { const s = await save(c, p.check); assert.ok(s.r.connected); });
  assert.equal(c.text, PRIVATE);
});

at('B19 after an error the clipboard stays, and a failed empty is an answer and no error', async (f) => {
  const c = clip(f.code);
  assert.ok((await save(c, 'a'.repeat(64))).error);
  assert.deepEqual([c.text, c.clears], [f.code, []]);
  const p = (await plan(c)).r;
  c.clear = () => false;
  const s = await save(c, p.check);
  assert.deepEqual([s.r.connected, s.r.cleared, loadToken()], [true, false, f.token]);
});

at('B19 an empty that throws does not hide that the connection is saved', async (f) => {
  const c = clip(f.code); const p = (await plan(c)).r;
  c.clear = () => { throw new Error(f.code); };
  const s = await save(c, p.check);
  assert.deepEqual([s.r.connected, s.r.cleared], [true, false]);
  assert.ok(!s.said.includes(f.code));
  for (const [out, want] of [['emptied', true], ['other', true], [null, false], ['x', false]]) assert.equal(windowsClipboard(() => out).clear(f.code), want);
});

// ---- B21 ----

at('B21 a live connection is never replaced, also by a code of another organization and also at the second call', async (f) => {
  const c = clip(f.code); const p = (await plan(c)).r;
  for (const organizationId of [ORG, ORG2]) {
    savePair({ token: f.token, runner: f.runner, email: ME, machine: 'Old name', organizationId });
    const was = seat();
    for (const x of [await plan(c), await save(c, p.check)]) assert.match(x.error, /connected to Metorite already.*foreman disconnect\. The setup code can still be on the clipboard/);
    assert.deepEqual(seat(), was);
  }
  assert.deepEqual(c.clears, []);
});

at('B21 a sign-in that Metorite refuses, or that does not open, gives its place to the new one', async (f) => {
  for (const break_ of [() => {}, () => fs.writeFileSync(connectionFile(), 'not json')]) {
    savePair({ token: newToken(), runner: newToken(), email: ME, machine: MACHINE, organizationId: ORG });
    break_();
    const c = clip(f.code); const p = await plan(c);
    assert.equal(p.r.otherOrganization, false);
    assert.ok((await save(c, p.r.check)).r.connected);
    assert.deepEqual([loadToken(), loadRunner()], [f.token, f.runner]);
  }
});

at('B21 a saved sign-in that Windows did not open in time stays, and one that does not open goes', async (f) => {
  savePair({ token: f.token, runner: f.runner, email: ME, machine: 'Old name', organizationId: ORG });
  const c = clip(f.code); const was = seat();
  const slow = () => { throw Object.assign(new Error('x'), { slow: true }); };
  for (const words of ['--plan', `--who=${'a'.repeat(64)}`]) assert.match((await appWith({ clipboard: c, open: slow }, words)).error, /did not open the saved sign-in of this PC in time, so nothing changed\. Try again/);
  assert.deepEqual(seat(), was);
  assert.ok((await appWith({ clipboard: c, open: () => { throw new Error('x'); } }, '--plan')).r.check);
});

/** Run with an answer of ours for each program that starts. @param {any} answer */
function withPrograms(answer, body) {
  const real = cp.spawnSync; cp.spawnSync = /** @type {any} */ (() => answer); syncBuiltinESMExports();
  try { return body(); } finally { cp.spawnSync = real; syncBuiltinESMExports(); }
}

test('B21 a time limit of PowerShell is no answer, and a failure of it is one', () => {
  const run = (answer) => withPrograms(answer, () => powershell('x', ''));
  assert.deepEqual([run({ status: null, error: new Error('ETIMEDOUT'), stdout: '' }), run({ status: null, signal: 'SIGTERM', stdout: 'half' }), run({ status: 1, stdout: '' }), run({ status: 0, stdout: 'x' })], [undefined, undefined, null, 'x']);
});

at('B21 the reader of the file keeps the two apart', async (f) => {
  saveConnection({ token: f.token, email: ME, machine: MACHINE, organizationId: ORG });
  const c = JSON.parse(fs.readFileSync(connectionFile(), 'utf8'));
  const open = (answer) => withPrograms(answer, () => { try { loadToken(); } catch (e) { return [e.slow === true, e.message]; } return null; });
  if (!WIN) { assert.equal(c.protection, 'file-0600'); return; } // only Windows starts a program here
  const [late, bad] = [open({ status: null, error: new Error('ETIMEDOUT') }), open({ status: 1, stdout: '' })];
  assert.deepEqual([late[0], bad[0], late[1]], [true, false, bad[1]]);
});

at('B21 each write of the two files stands inside the lock of the store, for both ways', async (f) => {
  const lock = path.join(f.home, 'lock'); const files = [connectionFile(), runnerFile()];
  const real = { renameSync: fs.renameSync, rmSync: fs.rmSync, unlinkSync: fs.unlinkSync }; let seen = [];
  const note = (p) => { if (files.includes(String(p))) seen.push(fs.existsSync(lock)); };
  fs.renameSync = (a, b) => { note(b); return real.renameSync(a, b); };
  fs.rmSync = (p, o) => { note(p); return real.rmSync(p, o); };
  fs.unlinkSync = (p) => { note(p); return real.unlinkSync(p); };
  try {
    const c = clip(f.code); const p = (await plan(c)).r;
    for (const way of [() => save(c, p.check), () => connectCode({ readSecret: async () => f.code })]) {
      seen = []; await way();
      assert.ok(seen.length >= 4, 'the old two go, and the new two come');
      assert.ok(seen.every(Boolean), 'a change with no lock');
    }
  } finally { Object.assign(fs, real); }
  assert.equal(loadToken(), f.token);
});

at('B21 a live sign-in with a revoked runner token gives its place, because the page shows the button then', async (f) => {
  savePair({ token: f.token, runner: newToken(), email: ME, machine: MACHINE, organizationId: ORG });
  const c = clip(f.code); const p = await plan(c);
  assert.ok((await save(c, p.r.check)).r.connected);
  assert.equal(loadRunner(), f.runner);
  assert.match((await plan(clip(f.code))).error, /connected to Metorite already/, 'both tokens are live now');
});

/** A job that ended, with its session still open and idle. `org` is undefined when nobody saved the run. */
const openSession = (id, org) => { const d = path.join(jobsDir(), id); fs.mkdirSync(d, { recursive: true }); fs.writeFileSync(path.join(d, 'job.json'), JSON.stringify({ id, agent: 'claude', status: 'done', turn: 1, bgId: 'bbbbbbb1', startedAt: new Date().toISOString() })); if (org !== undefined) fs.writeFileSync(path.join(d, 'run.json'), JSON.stringify({ run: P1, task: P1, org })); return d; };

at('B21 an idle open session of another organization, or of none that is known, stops both calls', async (f) => {
  const c = clip(f.code); const p = (await plan(c)).r;
  for (const org of [ORG2, null, undefined]) {
    const d = openSession('ccccccc1', org);
    for (const x of [await plan(c), await save(c, p.check)]) assert.match(x.error, /still open on this PC, so nothing changed\. To close it, run: foreman stop ccccccc1\./);
    assert.ok(!fs.existsSync(path.join(d, 'closed')), 'Foreman closes nothing here');
    fs.rmSync(d, { recursive: true });
  }
  await during(() => openSession('ccccccc2', ORG2), async () => assert.match((await save(c, p.check)).error, /foreman stop ccccccc2/));
  assert.deepEqual([seat(), c.text], [[null, null], f.code]);
  fs.writeFileSync(path.join(jobsDir(), 'ccccccc2', 'closed'), '');
  openSession('ccccccc3', ORG);
  assert.ok((await save(c, p.check)).r.connected, 'a closed one, and one of the same organization, stop nothing');
});

at('B21 connect --code refuses in the same way, and the old pair stays', async (f) => {
  savePair({ token: newToken(), runner: newToken(), email: ME, machine: MACHINE, organizationId: ORG2 });
  const was = seat(); const d = openSession('ccccccc1', ORG2);
  await assert.rejects(connectCode({ readSecret: async () => f.code }), /run: foreman stop ccccccc1\./);
  assert.deepEqual(seat(), was);
  fs.writeFileSync(path.join(d, 'closed'), '');
  await connectCode({ readSecret: async () => f.code });
  assert.equal(loadToken(), f.token);
});

at('B21 with no clear answer of Metorite nothing changes, and the sentence says to try later', async (f) => {
  const c = clip(f.code); const p = (await plan(c)).r;
  savePair({ token: newToken(), runner: newToken(), email: ME, machine: MACHINE, organizationId: ORG });
  const was = seat();
  for (const status of [500, 503, 429, 403, 302]) {
    f.set({ status });
    for (const x of [await plan(c), await save(c, p.check)]) assert.match(x.error, /nothing changed\. Try again in some minutes/, String(status));
  }
  assert.deepEqual([seat(), c.text], [was, f.code]);
});

at('B21 while an agent works nothing is read and nothing changes, also when it starts during the save', async (f) => {
  const c = clip(f.code); const p = (await plan(c)).r;
  const dir = working(); const [reads, calls] = [c.reads, network(f)];
  for (const x of [await plan(c), await save(c, p.check)]) assert.match(x.error, /An agent or an update still works/);
  assert.deepEqual([c.reads, network(f)], [reads, calls]);
  fs.rmSync(dir, { recursive: true });
  await during(() => working('aaaaaaa2'), async () => assert.match((await save(c, p.check)).error, /An agent or an update still works/));
  assert.deepEqual([seat(), c.text], [[null, null], f.code]);
});

at('B21 a connection that comes during the save stays', async (f) => {
  const c = clip(f.code); const p = (await plan(c)).r; const other = newToken();
  await during(() => saveConnection({ token: other, email: 'you@example.invalid', machine: 'X', organizationId: ORG2 }), async () => assert.match((await save(c, p.check)).error, /changed after the question/));
  assert.deepEqual([loadToken(), connectionInfo()?.email, c.text], [other, 'you@example.invalid', f.code]);
});

at('B21 the plan says when the organization is another one, also after a disconnect', async (f) => {
  const other = async () => (await plan(clip(f.code))).r.otherOrganization;
  const d = path.join(f.root, 'shop'); fs.mkdirSync(d); const real = allowFolder(d);
  assert.equal(await other(), false, 'a folder with no project is of no organization');
  const bind = (...orgs) => saveBindings(orgs.map((organizationId, i) => ({ folder: real, label: `a${i}`, projectId: P1, organizationId })));
  bind(ORG2); assert.equal(await other(), true, 'only the folder says so');
  bind(ORG); assert.equal(await other(), false);
  savePair({ token: newToken(), runner: newToken(), email: ME, machine: MACHINE, organizationId: ORG2 });
  assert.equal(await other(), true);
  savePair({ token: newToken(), runner: newToken(), email: ME, machine: MACHINE, organizationId: ORG });
  assert.equal(await other(), false);
});

// ---- B22 ----

at('B22 when the code stands for another person, machine, organization or project, nothing is saved', async (f) => {
  const c = clip(f.code); const p = (await plan(c)).r;
  const who = { organization_id: ORG };
  for (const patch of [{ ...who, email: 'you@example.invalid' }, { ...who, connection_name: { untrusted_text: 'Other PC' } }, { organization_id: ORG2 }]) {
    f.set({ who: patch });
    assert.match((await save(c, p.check)).error, /changed after the question, so Foreman saved nothing/);
  }
  f.set({ who });
  c.text = f.code.replace(P1, ORG2);
  assert.match((await save(c, p.check)).error, /saved nothing/);
  assert.deepEqual([seat(), c.clears], [[null, null], []]);
  const other = newToken(); // another live runner token, with the same agent half
  f.set({ runnerToken: other }); c.text = f.code.replace(f.runner, other);
  assert.match((await save(c, p.check)).error, /changed after the question/, 'one half of the code is another one');
  f.set({ runnerToken: f.runner }); c.text = f.code;
  assert.deepEqual([seat(), c.clears], [[null, null], []]);
  assert.ok((await save(c, p.check)).r.connected, 'the same code still counts');
});

at('B22 with no name of the project there is no question and no save', async (f) => {
  const c = clip(f.code); const p = (await plan(c)).r;
  f.set({ projectName: '' });
  for (const x of [await plan(c), await save(c, p.check)]) assert.match(x.error, /did not say the name of the project/);
  f.set({ projectName: 'Website', who: { organization_id: null } });
  assert.match((await plan(c)).error, /nothing changed/, 'with no organization there is no check');
  f.set({ who: { organization_id: ORG, connection_name: { untrusted_text: '\u200b\u202e' } } });
  assert.match((await plan(c)).error, /nothing changed/, 'a machine with no name to show');
  assert.deepEqual(seat(), [null, null]);
});

at('B22 a project that Metorite refuses has its own sentence, and a busy Metorite does not get it', async (f) => {
  const c = clip(f.code); const p = (await plan(c)).r;
  for (const words of ['--plan', `--who=${p.check}`]) {
    await during(() => f.set({ toolError: { code: 'x' } }), async () => assert.match((await app(c, words)).error, /does not let you open the project of this setup code, so nothing changed\. .*set up this machine again/));
    f.set({ toolError: undefined });
    await during(() => f.set({ status: 403 }), async () => assert.match((await app(c, words)).error, /does not let you open the project/));
    f.set({ status: undefined });
    for (const patch of [{ toolError: { retry_after: 5 } }, { status: 500 }]) {
      await during(() => f.set(patch), async () => assert.match((await app(c, words)).error, /Try again in some minutes/));
      f.set({ toolError: undefined, status: undefined });
    }
  }
  assert.deepEqual([seat(), c.text], [[null, null], f.code]);
});

at('B22 the question shows no hidden character, no row of spaces and no token', async (f) => {
  const planted = newToken();
  f.set({ projectName: `Web\u202esite\n${' '.repeat(40)}x ${planted}`, who: { organization_id: ORG, connection_name: { untrusted_text: `My\u2028PC\u00a0\u00a0\u00a0\u00a0${planted}` } } });
  const r = (await plan(clip(f.code))).r;
  for (const t of [r.email, r.machine, r.project.name]) assert.doesNotMatch(t, /[\p{C}\p{Zl}\p{Zp}]|\p{Zs}{3}/u);
  assert.ok(!JSON.stringify(r).includes(planted));
});
