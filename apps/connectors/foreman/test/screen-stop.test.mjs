// FORGE-APP (task 7433, metorite_forge.md §22.4): no stop leaves a screen that began before it. A screen has no file while it starts.
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import net from 'node:net';
import path from 'node:path';
import { spawn } from 'node:child_process';
import { FOREMAN, sandbox, until } from './helpers.mjs';
import { screenRests, stoppedSince } from '../src/screen/server.mjs';

test('a stop counts for a screen that began before it, and a press after the stop does not', () => {
  assert.equal(stoppedSince(null, null), false);
  assert.equal(stoppedSince(5, 5, 9, 9), false, 'the starter knew this stop');
  assert.equal(stoppedSince(5, null, 9, 9), true, 'it came after the starter looked, also when the process began later');
  assert.equal(stoppedSince(5, 4, 9, 9), true);
  assert.equal(stoppedSince(8, undefined, 7, 9), true, 'a start at sign-in has only its own time');
  assert.equal(stoppedSince(6, undefined, 7, 9), false);
  assert.equal(stoppedSince(50, undefined, 7, 9), false, 'the clock went back, and that must not stop each screen');
});

/** One sandbox with a free port, and a stop of each screen at the end. */
const world = (name, body) => test(name, { timeout: 60000 }, async () => {
  const s = net.createServer(); await new Promise((r) => { s.listen(0, '127.0.0.1', () => r(undefined)); });
  const port = /** @type {any} */ (s.address()).port; await new Promise((r) => { s.close(r); });
  const sb = sandbox({ extraEnv: { FOREMAN_SCREEN_PORT: String(port) } });
  const kids = [];
  const w = {
    sb, port, file: path.join(sb.home, 'screen.json'), mark: path.join(sb.home, 'screen-stopped.json'),
    screen(env = {}) { const ch = spawn(process.execPath, [FOREMAN, 'screen'], { env: { ...sb.env, ...env }, stdio: 'ignore', windowsHide: true }); kids.push(ch); return ch; },
    stop: () => sb.run(['screen', '--stop']).out.trim(),
    saved: () => { try { return JSON.parse(fs.readFileSync(w.file, 'utf8')); } catch { return null; } },
    /** An add-on that holds the start of a screen: it does not listen yet, and it has no file. */
    hold() {
      const dir = path.join(sb.root, 'slow'); fs.mkdirSync(dir);
      const [at, go] = ['at', 'go'].map((n) => path.join(sb.root, n));
      fs.writeFileSync(path.join(dir, 'index.mjs'), `import fs from 'node:fs';\nfs.writeFileSync(${JSON.stringify(at)}, '');\nwhile (!fs.existsSync(${JSON.stringify(go)})) await new Promise((r) => setTimeout(r, 20));\nexport default { id: 'slow', title: 'Slow', routes: {} };\n`);
      fs.writeFileSync(path.join(sb.home, 'addons.json'), JSON.stringify([{ id: 'slow', folder: dir }]));
      return { here: () => until(() => fs.existsSync(at), 20000), go: () => fs.writeFileSync(go, '') };
    },
  };
  try { await body(w); } finally { for (const k of kids) { if (k.exitCode === null && k.signalCode === null) { k.kill('SIGKILL'); await new Promise((r) => { k.on('exit', r); }); } } sb.cleanup(); }
});
const ended = (ch) => until(() => ch.exitCode !== null, 15000).then(() => ch.exitCode);

for (const old of [false, true]) world(`a stop ends a screen that still starts${old ? ', also with the old file of a screen that crashed' : ''}`, async (w) => {
  const h = w.hold();
  // Windows and Linux use a number again: the pid of the old file is another program now.
  if (old) fs.writeFileSync(w.file, JSON.stringify({ pid: process.pid, port: w.port, secret: 'old' }));
  const ch = w.screen(); await h.here();
  assert.equal(w.stop(), 'No screen runs.');
  h.go();
  assert.equal(await ended(ch), 0);
  assert.equal(w.saved(), null, 'no screen of before the stop stays');
  const b = w.screen({ FOREMAN_SCREEN_BEFORE: String(JSON.parse(fs.readFileSync(w.mark, 'utf8')).at) });
  await until(() => w.saved()?.pid === b.pid, 20000);
});

world('a stop between the look of the starter and the first line of the new screen counts too', async (w) => {
  const at = Date.now() - 1000;
  fs.writeFileSync(w.mark, JSON.stringify({ at }));
  assert.equal(await ended(w.screen({ FOREMAN_SCREEN_BEFORE: '' })), 0);
  assert.equal(w.saved(), null);
  const ch = w.screen(); // a start at sign-in after the stop
  await until(() => w.saved()?.pid === ch.pid, 20000);
});

for (const old of [false, true]) world(`a stop that finds ${old ? 'an old file' : 'no file'} looks again after its mark`, async (w) => {
  const ch = w.screen(); await until(() => w.saved()?.pid === ch.pid, 20000);
  const aside = `${w.file}.aside`; fs.renameSync(w.file, aside);
  if (old) fs.writeFileSync(w.file, JSON.stringify({ pid: process.pid, port: w.port, secret: 'old' }));
  // The screen saves its file just before the mark of the stop, so it does not see that mark.
  const code = `import fs from 'node:fs'; const real = fs.renameSync; let n = 0;
    fs.renameSync = (a, b) => { if (b === ${JSON.stringify(w.mark)} && !n++) real(${JSON.stringify(aside)}, ${JSON.stringify(w.file)}); return real(a, b); };
    const { stopScreen } = await import(${JSON.stringify(new URL('../src/screen/desktop.mjs', import.meta.url).href)}); console.log(await stopScreen()); process.exit(0);`;
  const c = spawn(process.execPath, ['--input-type=module', '-e', code], { env: w.sb.env, windowsHide: true });
  let t = ''; c.stdout.on('data', (d) => { t += d; }); await new Promise((r) => { c.on('close', r); });
  assert.equal(t.trim(), 'true');
  await until(() => ch.exitCode !== null || ch.signalCode !== null, 10000);
});

world('a new screen ends the rest after a stop, so the app starts one again after a crash', async (w) => {
  const was = process.env.FOREMAN_HOME; process.env.FOREMAN_HOME = w.sb.home;
  try {
    w.stop(); assert.equal(screenRests(), true);
    const ch = w.screen({ FOREMAN_SCREEN_BEFORE: String(JSON.parse(fs.readFileSync(w.mark, 'utf8')).at) });
    await until(() => w.saved()?.pid === ch.pid, 20000);
    ch.kill('SIGKILL'); await until(() => ch.signalCode !== null || ch.exitCode !== null, 10000);
    assert.equal(screenRests(), false);
    w.stop(); assert.equal(screenRests(), true, 'and the next stop begins a new one');
  } finally { if (was === undefined) delete process.env.FOREMAN_HOME; else process.env.FOREMAN_HOME = was; }
});
