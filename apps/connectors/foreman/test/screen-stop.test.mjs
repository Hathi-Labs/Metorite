// FORGE-APP (task 7433, metorite_forge.md §22.4): no stop leaves a screen that began before it. A screen has no file while it starts.
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import net from 'node:net';
import path from 'node:path';
import { spawn } from 'node:child_process';
import { FOREMAN, WIN, sandbox, until } from './helpers.mjs';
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
const world = (name, body) => test(name, { timeout: 60000 }, () => run(body));
async function run(/** @type {(w:any)=>Promise<void>} */ body) {
  const s = net.createServer(); await new Promise((r) => { s.listen(0, '127.0.0.1', () => r(undefined)); });
  const port = /** @type {any} */ (s.address()).port; await new Promise((r) => { s.close(r); });
  const sb = sandbox({ extraEnv: { FOREMAN_SCREEN_PORT: String(port) } });
  const kids = [];
  const w = {
    sb, port, file: path.join(sb.home, 'screen.json'), mark: path.join(sb.home, 'screen-stopped.json'),
    screen(env = {}) { const ch = spawn(process.execPath, [FOREMAN, 'screen'], { env: { ...sb.env, ...env }, stdio: 'ignore', windowsHide: true }); kids.push(ch); return ch; },
    stop: () => sb.run(['screen', '--stop']).out.trim(),
    /** Run a text of a module with `fs`, `real` and `mark()`, a stop of another program. */
    async text(code, env = {}) {
      const at = (n) => JSON.stringify(new URL(`../src/screen/${n}.mjs`, import.meta.url).href);
      const ch = spawn(process.execPath, ['--input-type=module', '-e', `import fs from 'node:fs'; const real = { ...fs }; const [MARK, FILE] = ${JSON.stringify([w.mark, w.file])};
        const mark = () => real.writeFileSync(MARK, JSON.stringify({ at: 7 }));
        ${code.replace(/@(\w+)/g, (_, n) => at(n))}
        process.exit(0);`], { env: { ...sb.env, ...env }, windowsHide: true });
      kids.push(ch);
      let t = ''; ch.stdout.on('data', (d) => { t += d; }); ch.stderr.on('data', (d) => { t += d; });
      const code_ = await Promise.race([new Promise((r) => { ch.on('close', r); }), new Promise((r) => { setTimeout(r, 25000, 'it runs on').unref(); })]);
      return { code: code_, out: t.trim() };
    },
    saved: () => { try { return JSON.parse(fs.readFileSync(w.file, 'utf8')); } catch { return null; } },
    /** An add-on that holds the start of a screen: it does not listen yet, and it has no file. */
    hold() {
      const dir = path.join(sb.root, 'slow'); fs.mkdirSync(dir);
      const [at, go] = ['at', 'go'].map((n) => path.join(sb.root, n));
      fs.writeFileSync(path.join(dir, 'index.mjs'), `import fs from 'node:fs';\nfs.writeFileSync(${JSON.stringify(at)}, String(process.env.FOREMAN_SCREEN_BEFORE));\nwhile (!fs.existsSync(${JSON.stringify(go)})) await new Promise((r) => setTimeout(r, 20));\nexport default { id: 'slow', title: 'Slow', routes: {} };\n`);
      fs.writeFileSync(path.join(sb.home, 'addons.json'), JSON.stringify([{ id: 'slow', folder: dir }]));
      return { here: () => until(() => fs.existsSync(at) && fs.readFileSync(at, 'utf8'), 20000), go: () => fs.writeFileSync(go, '') };
    },
  };
  try { await body(w); } finally { for (const k of kids) { if (k.exitCode === null && k.signalCode === null) { k.kill('SIGKILL'); await new Promise((r) => { k.on('exit', r); }); } } if (w.saved()) w.stop(); sb.cleanup(); }
}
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

world('a stop between the last step before the file and the file counts: the screen looks for the mark after its file is there', async (w) => {
  // The stop finds no file yet, so only the screen can see it.
  const r = await w.text('fs.renameSync = (a, b) => { if (b === FILE) mark(); return real.renameSync(a, b); }; const { runScreen } = await import(@desktop); await runScreen();', { FOREMAN_SCREEN_BEFORE: '' });
  assert.deepEqual([r.code, w.saved()], [0, null], r.out);
});

/** No screen runs on this port after a moment: one that began before the stop ended itself. */
const none = async (w) => { await new Promise((r) => { setTimeout(r, 4000); }); assert.equal(w.saved(), null, 'the new screen knew an older stop, so it ended'); };

world('the new screen gets the stop that the asker knew, and not one that came after the last look', async (w) => {
  // The first read is the look of the asker. The second one is the last look before the start.
  const r = await w.text("let n = 0; fs.readFileSync = (f, ...o) => { try { return real.readFileSync(f, ...o); } finally { if (f === MARK && ++n === 2) mark(); } }; const { openCode } = await import(@desktop); console.log(await openCode().catch((e) => e.message));");
  assert.match(r.out, /The Foreman screen was stopped/);
  await none(w);
});

world('a program that stops a screen and starts a new one knows its own stop only', async (w) => {
  const code = (more) => `const { spawnScreen, stopScreen } = await import(@desktop); await stopScreen(); ${more} spawnScreen();`;
  assert.equal((await w.text(code('mark();'))).code, 0);
  await none(w);
  assert.equal((await w.text(code(''))).code, 0);
  await until(() => w.saved(), 20000);
  w.stop();
});

world('no program that a screen starts gets the stop of that screen', async (w) => {
  const h = w.hold();
  const ch = w.screen({ FOREMAN_SCREEN_BEFORE: '' });
  assert.equal(await h.here(), 'undefined');
  h.go(); await until(() => w.saved()?.pid === ch.pid, 20000);
});

test('an update ends the old screen that a press started during the copy, and starts the new one', { timeout: 90000, skip: WIN }, () => run(async (w) => {
    const npm = path.join(w.sb.root, 'npm'); const old = path.join(w.sb.root, 'old');
    // The install of the files. A person presses Open in it.
    fs.writeFileSync(npm, `#!/usr/bin/env node
const fs = require('fs'); const at = JSON.parse(fs.readFileSync(${JSON.stringify(w.mark)}, 'utf8')).at;
require('child_process').spawn(process.execPath, [${JSON.stringify(FOREMAN)}, 'screen'], { detached: true, stdio: 'ignore', env: { ...process.env, FOREMAN_SCREEN_BEFORE: String(at) } }).unref();
const t = setInterval(() => { try { fs.writeFileSync(${JSON.stringify(old)}, String(JSON.parse(fs.readFileSync(${JSON.stringify(w.file)}, 'utf8')).pid)); clearInterval(t); } catch {} }, 50);
`, { mode: 0o755 });
    const tgz = path.join(w.sb.root, 'new.tgz'); fs.writeFileSync(tgz, '');
    const r = await w.text(`const { updateCommand } = await import(@update); await updateCommand({ from: ${JSON.stringify(tgz)} }, (o) => console.log(JSON.stringify(o)));`, { FOREMAN_NPM: npm });
    assert.equal(JSON.parse(r.out).screenRestarted, true, r.out);
    const pid = Number(fs.readFileSync(old, 'utf8'));
    await until(() => w.saved() && w.saved().pid !== pid, 20000);
    await until(() => { try { process.kill(pid, 0); return false; } catch { return true; } }, 10000);
    w.stop();
}));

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
