// @ts-check
/**
 * The guard of an update (APP-4c-2, metorite_forge.md §22.5, U22 to U24).
 *
 * The old program copies this ONE file to `update/` and starts it there, before it swaps the folders. It watches the new
 * program from outside. When that one gives no proof, it puts the old program back. So it uses only modules of Node, it
 * loads nothing later, and no file of `app` can change it. That is why it has its own start time of a process and its own
 * write of the state. The rest of the program takes both locks and the start time of an update from here.
 *
 * Usage: node guard.mjs <base folder> <Foreman home> <service file> <limit in ms>. None has a default.
 */
import crypto from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';

const WIN = process.platform === 'win32';
const BUSY = ['EPERM', 'EBUSY', 'EACCES'];
/** The parts of a trial, in seconds, for the usual limit of 180. A test gives a smaller limit, and then each part is smaller too. */
export const PARTS = Object.freeze({ trial: 180, still: 30, noResult: 600, rename: 600, end: 30 });
const DAY_MS = 24 * 3600 * 1000;
/** The wait of U18, as `waitMs` of state.mjs gives it. @param {number} failures */
export const nextWait = (failures) => Math.min(DAY_MS, 10 * 60000 * 2 ** Math.min(Math.max(0, failures - 1), 10));

const read = (/** @type {string} */ f) => { try { return fs.readFileSync(f, 'utf8'); } catch { return null; } };
const json = (/** @type {string} */ f) => { try { return JSON.parse(String(read(f))); } catch { return null; } };
export const there = (/** @type {string} */ p) => fs.lstatSync(p, { throwIfNoEntry: false }) !== undefined;
const block = (/** @type {number} */ ms) => Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, ms);
const sleep = (/** @type {number} */ ms) => new Promise((r) => { setTimeout(r, ms); });
/** The version of the program in a folder, or null. @param {string} dir @returns {string|null} */
export const versionIn = (dir) => { const v = json(path.join(dir, 'package.json'))?.version; return typeof v === 'string' ? v : null; };

/** A rename. A PC can hold a folder for a moment, so it tries again for `ms`. @param {string} from @param {string} to @param {number} ms */
export function move(from, to, ms) {
  for (const end = performance.now() + ms; ;) {
    try { fs.renameSync(from, to); return; } catch (e) {
      if (!BUSY.includes(/** @type {any} */ (e).code) || performance.now() >= end) throw e;
      block(100);
    }
  }
}
/** Give a folder of before a name of its own. Foreman deletes it later. @param {string} dir a folder beside `app` @param {string} base @param {number} ms */
export const aside = (dir, base, ms) => { if (there(dir)) move(dir, path.join(base, `app.gone-${crypto.randomBytes(4).toString('hex')}`), ms); };

/** A whole file at once: a temp file and a rename. @param {string} file @param {string} text */
function write(file, text) {
  const tmp = `${file}.${process.pid}.${crypto.randomBytes(3).toString('hex')}.tmp`;
  try { fs.writeFileSync(tmp, text, { mode: 0o600 }); move(tmp, file, 500); } catch (e) { fs.rmSync(tmp, { force: true }); throw e; }
}

/** A test ends this process at one step, one time: the file that it names holds the step. Only with FOREMAN_TEST=1. @param {string} name */
export function step(name) {
  const file = process.env.FOREMAN_TEST === '1' ? process.env.FOREMAN_TEST_CUT : undefined;
  if (!file || read(file) !== name) return;
  fs.rmSync(file);
  process.kill(process.pid, 'SIGKILL');
  block(10000);
}

// ---- The process facts. A process id alone is no proof, because a system uses it again. ----

/** The start time of a process, with the same text as `procStart` of tree.mjs. @param {number} pid @returns {string|null} */
export function startOf(pid) {
  try {
    if (process.platform === 'linux') { const t = fs.readFileSync(`/proc/${pid}/stat`, 'utf8'); const n = t.slice(t.lastIndexOf(')') + 2).split(' ')[19]; return /^\d+$/.test(n) ? `linux:${n}` : null; }
    if (WIN) { const t = shell('[Console]::Out.Write((Get-Process -Id $n).StartTime.ToFileTimeUtc())', pid); return /^\d+$/.test(t) ? `win32:${t}` : null; }
    const r = spawnSync('/bin/ps', ['-o', 'lstart=', '-p', String(pid)], { encoding: 'utf8', timeout: 15000, stdio: ['ignore', 'pipe', 'ignore'] });
    const t = r.status === 0 ? r.stdout.trim().replace(/\s+/g, ' ') : '';
    return t ? `${process.platform}:${t}` : null;
  } catch { return null; }
}
/** One fixed script of Windows PowerShell. The number `$n` goes in on stdin. @param {string} script @param {number} n */
function shell(script, n) {
  const exe = path.win32.join(process.env.SystemRoot || 'C:\\Windows', 'System32', 'WindowsPowerShell', 'v1.0', 'powershell.exe');
  const r = spawnSync(exe, ['-NoLogo', '-NoProfile', '-NonInteractive', '-Command', `$ErrorActionPreference='Stop';$n=[int][Console]::In.ReadLine();${script}`], { input: `${n}\n`, encoding: 'utf8', windowsHide: true, timeout: 15000, stdio: ['pipe', 'pipe', 'ignore'] });
  return r.status === 0 ? String(r.stdout).trim() : '';
}
/** @type {string|null} */ let own = null;
/** The start time of this process. It never changes, so PowerShell gets one question. */
export const ownStart = () => { own ??= startOf(process.pid); return own; };
const lives = (/** @type {number} */ pid) => { try { process.kill(pid, 0); return true; } catch (e) { return /** @type {any} */ (e).code === 'EPERM'; } };

/**
 * Does the process of this text still live? The text holds the process id and the start time, one on each line.
 * `unknown` is a process that lives and whose start time does not read. It counts as living.
 * @param {string|null|undefined} text @returns {'same'|'different'|'unknown'}
 */
export function match(text) {
  const [pid, start] = String(text ?? '').split('\n');
  if (!/^[1-9]\d*$/.test(pid) || !lives(Number(pid))) return 'different';
  const now = Number(pid) === process.pid ? ownStart() : startOf(Number(pid));
  if (!start || !now) return 'unknown';
  // macOS gives whole seconds, so its times match inside one second.
  const [a, b] = [start, now].map((t) => (t.startsWith('darwin:') ? Date.parse(t.slice(7)) : NaN));
  return start === now || Math.abs(a - b) <= 1000 ? 'same' : 'different';
}
/** Does a process hold this file, or run as the guard that it names? A file that does not read counts as held. @param {string} file */
export function held(file) {
  try { return match(fs.readFileSync(file, 'utf8')) !== 'different'; } catch (e) { return /** @type {any} */ (e).code !== 'ENOENT'; }
}

// ---- update/lock ----

/** Make a file with its whole text in one step, only when it is not there. @param {string} file @param {string} text */
function put(file, text) {
  const tmp = `${file}.${crypto.randomBytes(6).toString('hex')}.tmp`;
  try { fs.writeFileSync(tmp, text, { flag: 'wx', mode: 0o600 }); fs.linkSync(tmp, file); return true; } catch (e) {
    if (['EEXIST', ...BUSY].includes(/** @type {any} */ (e).code)) return false;
    throw e;
  } finally { fs.rmSync(tmp, { force: true }); }
}
/**
 * Take a lock file, or null when another process holds it, or when our own start time does not read. Returns the release.
 * To remove the lock of a dead process, one needs a second lock whose name comes from the text of that dead lock. No text
 * comes two times, so nobody can remove the lock of the next holder. The same rule holds for the second lock.
 * @param {string} file @returns {(() => void)|null}
 */
export function takeLock(file) {
  const start = ownStart();
  if (!start) return null;
  const mine = `${process.pid}\n${start}\n${crypto.randomBytes(8).toString('hex')}\n`;
  const release = () => { try { if (read(file) === mine) fs.unlinkSync(file); } catch { /* gone */ } };
  if (put(file, mine)) return release;
  const was = read(file);
  if (was === null || match(was) !== 'different') return null;
  const second = takeLock(`${file}.${crypto.createHash('sha256').update(was).digest('hex').slice(0, 12)}`);
  if (!second) return null;
  try { if (read(file) === was) fs.unlinkSync(file); } catch { return null; } finally { second(); }
  return put(file, mine) ? release : null;
}

// ---- What the trial says (U23) ----

/** The results whose cause is outside the new version. `changed`: the sign-in. `token`: one did not open. `held`: another loop. */
const OUTSIDE = ['down', 'busy', 'redirect', 'signin', 'revoked', 'refused', 'changed', 'token', 'held'];
/**
 * The table of U23. `clock` is the time of the trial and `good` the time since the good answer of the newest process, in
 * seconds. Null: go on. @param {{proof:any,lives:boolean,clock:number,good:number}} o
 * @returns {null|{outcome:'proven'}|{outcome:'back',why:string,refuse:boolean}}
 */
export function decide({ proof, lives: on, clock, good }) {
  const back = (/** @type {string} */ why, refuse = false) => ({ outcome: /** @type {const} */ ('back'), why, refuse });
  const word = proof?.result ?? null;
  if (word === 'bad_body') return back(word, true);
  if (word === 'good' && on) return good >= PARTS.still ? { outcome: 'proven' } : null;
  if (proof && on && word === null) return clock >= PARTS.noResult ? back('no_result') : null;
  if (clock < PARTS.trial) return null;
  if (!proof) return back('no_proof', true);
  if (word === null) return proof.good === true ? back('ended') : back('ended_early', true);
  if (word === 'good') return back('ended');
  return back(OUTSIDE.includes(word) ? word : 'local', !OUTSIDE.includes(word));
}

/** The process id of the watcher that the service manager runs now, with its start time, or null. @param {string} service @param {string|null} launcher */
function serviceProcess(service, launcher) {
  const ask = (/** @type {string} */ cmd, /** @type {string[]} */ args) => String(spawnSync(cmd, args, { encoding: 'utf8', timeout: 15000, stdio: ['ignore', 'pipe', 'ignore'] }).stdout ?? '');
  /** @type {string|undefined} */ let pid;
  if (process.platform === 'linux') pid = /^MainPID=([1-9]\d*)$/m.exec(ask('systemctl', ['--user', 'show', path.basename(service), '--property=MainPID']))?.[1];
  else if (process.platform === 'darwin') pid = /^\s*pid = ([1-9]\d*)$/m.exec(ask('/bin/launchctl', ['print', `gui/${process.getuid?.()}/${path.basename(service, '.plist')}`]))?.[1];
  else if (match(launcher) === 'same') pid = /^\d+/.exec(shell("[Console]::Out.Write((Get-CimInstance Win32_Process -Filter \"ParentProcessId=$n and Name='node.exe'\" | Sort-Object CreationDate -Descending | Select-Object -First 1).ProcessId)", Number(String(launcher).split('\n')[0])))?.[0];
  const start = pid ? startOf(Number(pid)) : null;
  // Windows keeps the id of a parent that is gone. A child is never older than its launcher.
  if (WIN && start && BigInt(start.slice(6)) < BigInt(String(launcher).split('\n')[1].slice(6))) return null;
  return start ? `${pid}\n${start}` : null;
}

/** @param {string} base @param {string} home @param {string} service @param {number} limitMs */
export async function guard(base, home, service, limitMs) {
  const at = (/** @type {string} */ n) => path.join(base, n);
  const [app, old, bad, state, proofFile] = [at('app'), at('app.old'), at('app.bad'), at('update/state.json'), at('update/proof.json')];
  const second = limitMs / 1000 / PARTS.trial; // 1 for the usual limit
  const log = (/** @type {string} */ text) => { try { fs.appendFileSync(path.join(home, 'forge', 'forge.log'), `${new Date().toISOString()} ${text}\n`, { mode: 0o600 }); } catch { /* disk */ } };
  const id = json(state)?.trial?.id;
  const start = ownStart();
  if (typeof id !== 'string' || !start) return; // nobody could end this process in a safe way
  write(at('update/guard'), `${process.pid}\n${start}\n${id}\n`);
  /** The trial that is open, or null when somebody closed it. A file that does not read now can read later. */
  let trial = json(state).trial;
  const open = () => { const s = json(state); if (s) trial = s.phase === 'trial' && s.trial?.id === id ? s.trial : null; return trial; };
  /** The write of the state, with each key that is there. @param {(s:any)=>any} change */
  const save = (change) => { const s = json(state); if (!s || s.trial?.id !== id) throw new Error('state'); write(state, `${JSON.stringify({ ...s, ...change(s) }, null, 2)}\n`); };
  /** The last act: the end of the trial (U18 gives the next try). @param {any} more @param {any} [keys] */
  const end = async (more, keys = {}) => {
    for (let i = 0; i < 20; i++) {
      try { save((s) => ({ phase: more.outcome === 'closed' && there(at('app.new')) ? 'ready' : 'none', failures: s.failures + 1, nextTry: Date.now() + nextWait(s.failures + 1), ...keys, trial: { ...s.trial, ...more } })); return; } catch { if (!open()) return; await sleep(second * 500); }
    }
  };
  /** Wait for the lock, for as long as the trial is open. @returns {Promise<(() => void)|null>} */
  const lock = async () => { for (;;) { if (!open()) return null; const r = takeLock(at('update/lock')); if (r) return r; await sleep(250); } };

  /** The return of U24. @param {{why:string,refuse:boolean,count:boolean}} o */
  const back = async ({ why, refuse, count }) => {
    const release = await lock();
    if (!release) return;
    try {
      /** A new program that hangs has no proof. Only before the return does the service manager name the new one. */
      const hung = versionIn(app) === trial.version ? serviceProcess(service, trial.launcher) : trial.hung ?? null;
      const result = { outcome: 'back', why, refuse, count, screen: true, hung };
      try { save((s) => ({ trial: { ...s.trial, ...result } })); } catch { /* it goes back all the same, and the last act saves it */ }
      log(`Foreman ${trial.version} gave no proof: ${why}. The version before comes back.`);
      step('outcome');
      for (const until = performance.now() + PARTS.rename * second * 1000; ;) {
        try {
          if (there(app) && there(old) && versionIn(app) !== trial.from) { aside(bad, base, 0); move(app, bad, 0); step('bad'); }
          if (!there(app)) try { move(old, app, 0); } catch (e) { if (there(bad)) move(bad, app, 5000); throw e; }
          break;
        } catch {
          if (!there(app) || performance.now() < until) { await sleep(second * 1000); continue; }
        }
        break;
      }
      if (versionIn(app) === trial.version) { log('The return failed, so the new version stays. Run the install command again.'); await end({ ...result, outcome: 'stays' }); return; }
      step('back');
      for (const until = performance.now() + PARTS.end * second * 1000; performance.now() < until; await sleep(200)) {
        const p = json(proofFile);
        // One process and never its tree, and only with the same start time.
        const left = [trial.hung, hung, p?.version === trial.version && `${p.pid}\n${p.start}`].filter((t) => t && match(t) === 'same');
        for (const t of left) try { process.kill(Number(t.split('\n')[0]), 'SIGKILL'); } catch { /* gone */ }
        if (!left.length) break;
      }
      step('ended');
      await end(result, refuse ? { refused: [...new Set([...json(state)?.refused ?? [], trial.version])] } : {});
    } finally { release(); }
  };

  let [clock, last, from, goodAt, oldGone] = [0, performance.now(), '', 0, false];
  for (;;) {
    if (!open()) return;
    if (trial.outcome === 'back') return back(trial);
    // Each step adds 2 seconds at most, so a PC that sleeps does not use up the time.
    clock += Math.min(2000, performance.now() - last) / 1000 / second;
    last = performance.now();
    if (!oldGone) {
      oldGone = match(trial.by) === 'different';
      if (!oldGone && clock >= PARTS.noResult) return; // the old watcher still works, and it closes its trial
      if (oldGone) clock = 0;
    } else if (!there(app)) return back({ why: 'cut', refuse: false, count: false });
    else if (!there(service)) return; // the trial goes on when a service is there again
    else if (![null, trial.version].includes(versionIn(app))) { log('The new version is not in its place, so nothing changed.'); return end({ outcome: 'closed' }); }
    else {
      const p = json(proofFile);
      const proof = p?.trial === id && p.version === trial.version ? p : null;
      const key = `${proof?.pid}\n${proof?.start}`;
      let on = proof !== null && lives(proof.pid);
      if (proof?.result !== 'good' || !on) from = ''; else if (from !== key) { from = key; goodAt = clock; }
      let d = decide({ proof, lives: on, clock, good: clock - goodAt });
      if (d && on) { on = match(key) !== 'different'; d = decide({ proof, lives: on, clock, good: clock - goodAt }); } // on Windows this asks PowerShell, so only now
      if (d?.outcome === 'proven') { log(`Foreman ${trial.version} is proven.`); return end({ outcome: 'proven', screen: true }, { failures: 0, nextTry: null, returns: null }); }
      if (d) return back({ ...d, count: !d.refuse });
    }
    await sleep(Math.min(1000, second * 500));
  }
}

const main = () => { try { return fs.realpathSync.native(process.argv[1]) === fs.realpathSync.native(fileURLToPath(import.meta.url)); } catch { return false; } };
if (main()) {
  const [base, home, service, limit] = process.argv.slice(2);
  if (process.argv.length !== 6 || ![base, home, service].every((p) => path.isAbsolute(p)) || !(Number(limit) > 0)) process.exit(2);
  guard(base, home, service, Number(limit)).then(() => process.exit(0), () => process.exit(1));
}
