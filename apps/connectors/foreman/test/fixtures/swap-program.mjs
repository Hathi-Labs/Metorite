// The `foreman.mjs` of a program in test/selfupdate-swap.test.mjs. It uses the real modules beside it, in a scratch folder.
// `watch` runs the real swap with a made-up sync: the file SWAP_CFG says how each version behaves. No network, no service.
import './src/selfupdate/first.mjs';
import fs from 'node:fs';
const cfg = JSON.parse(fs.readFileSync(process.env.SWAP_CFG, 'utf8'));
const version = JSON.parse(fs.readFileSync(new URL('./package.json', import.meta.url), 'utf8')).version;
const how = cfg[version] ?? {};
const log = (t) => fs.appendFileSync(cfg.log, `${version} ${process.pid} ${t}\n`);
const sleep = (ms) => new Promise((r) => { setTimeout(r, ms); });
const forever = () => new Promise(() => { setInterval(() => {}, 1000); });
const mode = process.argv[2];
if (mode === 'watch') {
  if (how.throws) { log('throws'); process.exit(1); }
  if (how.hang) { log('hangs'); await forever(); }
  const { newSwap } = await import('./src/selfupdate/swap.mjs');
  const s = newSwap({ say: (t) => log(`says ${t}`), keys: cfg.keys, service: async () => cfg.service ?? true, unit: () => (fs.existsSync(cfg.unit) ? cfg.unit : null), homes: () => [cfg.home], times: cfg.times, screen: async () => { log('screen'); return false; } });
  await s.begin();
  log('starts');
  if (how.silent) await forever();
  for (let n = 0; ; n++) {
    if (await s.before()) { log('ends'); process.exit(0); }
    const words = how.words ?? ['good'];
    const word = words[Math.min(n, words.length - 1)];
    s.result(word);
    log(`syncs ${word} trial ${s.trial()}`);
    if (how.after === n) process.exit(1);
    await sleep(how.gap ?? 150);
  }
} else if (mode === 'hold') { // takes the lock until its input ends
  const { lockUpdate } = await import('./src/selfupdate/lock.mjs');
  const r = lockUpdate(cfg.base);
  console.log(r ? 'held' : 'busy');
  process.stdin.on('end', () => { r?.(); process.exit(0); }).resume();
} else if (mode === 'swaps') { // the real swap up to its folders, again and again: `unit` is the first thing under the lock after the look for work
  const { newSwap } = await import('./src/selfupdate/swap.mjs');
  const { listJobIds } = await import('./src/store.mjs');
  let inside = 0; let bad = 0; let seen = 0;
  const s = newSwap({ say: () => {}, keys: cfg.keys, service: async () => true, homes: () => [cfg.home], times: { quiet: 0 },
    unit: () => { const a = listJobIds().length; Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, 30); const b = listJobIds().length; inside += 1; if (a !== b) bad += 1; seen = Math.max(seen, b); return null; } });
  let over = false;
  process.stdin.on('end', () => { over = true; }).resume();
  console.log('ready');
  while (!over) { s.result('good'); await s.before(); await sleep(Math.random() * (process.platform === 'win32' ? 3000 : 20)); } // Windows reads a start time in one second
  console.log(JSON.stringify({ inside, bad, seen }));
  process.exit(0);
} else if (mode === 'claims') { // a start that read no update lock before the swap took it, and writes its job after that
  const { withLock } = await import('./src/store.mjs');
  const { updateMoves } = await import('./src/selfupdate/lock.mjs');
  const wait = (ms) => Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, ms);
  withLock(() => {
    console.log('ready');
    while (!updateMoves(cfg.base)) wait(5);
    wait(400);
    const at = new Date().toISOString();
    fs.mkdirSync(`${cfg.home}/jobs/0a1b2c3d`, { recursive: true });
    fs.writeFileSync(`${cfg.home}/jobs/0a1b2c3d/job.json`, JSON.stringify({ id: '0a1b2c3d', agent: 'claude', status: 'running', turn: 1, startedAt: at, turnStartedAt: at }));
  });
} else if (mode === 'folders') { // the installer takes the folders, and no PowerShell is there
  process.env.SystemRoot = String(process.argv[3]);
  const { takeFolders } = await import('./src/selfupdate/lock.mjs');
  const { ownStart } = await import('./src/selfupdate/guard.mjs');
  if (ownStart() !== null) throw new Error('a start time');
  (await takeFolders(cfg.base, 'did nothing', 1000))();
} else if (mode === 'starts') { // N jobs. One that meets the lock waits and starts later. Its CLI is not there, so no process runs
  const { startJob } = await import('./src/jobs.mjs');
  let held = 0; let made = 0;
  for (let i = 0; i < Number(process.argv[3]); i++) {
    for (;;) {
      try { startJob({ agent: 'claude', folder: cfg.work, job: 'x' }); throw new Error('a job ran'); } catch (e) {
        if (e.code === 'updating') { held += 1; await sleep(5); continue; }
        if (!/is not installed/.test(e.message)) throw e;
        made += 1; break;
      }
    }
    await sleep(Math.random() * 20);
  }
  console.log(JSON.stringify({ made, held }));
} else if (mode === 'locks') { // many takers of one lock, with dead ones between them
  const { takeLock } = await import('./src/selfupdate/guard.mjs');
  const [file, mark, times, disk] = process.argv.slice(3);
  if (disk) fs.linkSync = () => { throw Object.assign(new Error('x'), { code: 'EPERM' }); };
  let got = 0;
  for (let i = 0; i < Number(times); i++) {
    const r = takeLock(file);
    if (!r) { await sleep(Math.random() * 5); continue; }
    fs.writeFileSync(mark, String(process.pid), { flag: 'wx' }); // it throws when another one is inside
    await sleep(Math.random() * 3);
    fs.unlinkSync(mark);
    got += 1;
    // A dead holder: the same text with the id of a process that is gone.
    if (i % 3 === 0) { r(); try { fs.writeFileSync(file, `999999\nlinux:${process.pid}.${i}\n`, { flag: 'wx' }); } catch { /* another one has it */ } } else r();
    await sleep(Math.random() * 3);
  }
  console.log(String(got));
}
