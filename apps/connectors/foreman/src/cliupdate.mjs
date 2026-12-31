// @ts-check
/**
 * `foreman agents update claude` (metorite_forge.md §20.4, CLI-2): run the vendor's own
 * updater, check the new program, and go back to the version before when a check fails.
 * Only `foreman.mjs` imports this file. A person starts it, or the daily check (§20.7), or
 * an order of Metorite (§20.6). A person turns on each of the last two. No chat, job or
 * screen path reaches it. Foreman gets no program itself, and it stops no session.
 */
import fs from 'node:fs';
import path from 'node:path';
import crypto from 'node:crypto';
import { spawn } from 'node:child_process';
import { getAdapter } from './adapters.mjs';
import { cliFacts } from './clis.mjs';
import { redact } from './connection.mjs';
import { findProgram, launchable } from './resolve.mjs';
import { scrubEnv, withoutTokens } from './safety.mjs';
import { updateMoves } from './selfupdate/lock.mjs';
import { homeDir, testNumber, updateLockFile } from './store.mjs';
import { alive, endAfterExit, endTree, politeEnd, procStart, readHolder } from './tree.mjs';

/** The limit of `update` and of `install`. */
const longMs = () => testNumber('FOREMAN_UPDATE_MS') ?? 10 * 60000;
/** The limit of one check. A new program of 200 MB can start slowly the first time. */
const checkMs = () => testNumber('FOREMAN_UPDATE_MS') ?? 60000;
/** The time between the polite end and the hard end of a program that takes too long. */
const graceMs = () => testNumber('FOREMAN_UPDATE_GRACE_MS') ?? 5000;
const KEEP_CHARS = 64 * 1024;
const KEEP_LINES = 20;
const SETUP_PAGE = 'https://code.claude.com/docs/en/setup.md';

/**
 * @typedef {{code:number,timedOut:boolean,first:string,lines:string[]}} Ran
 * @typedef {{agent:string,result:'updated'|'unchanged'|'failed',returned:boolean|null,before:string,
 *   after:string|null,now:string|null,reason:string|null,note:string|null,repair:string|null,output:string[],live:Record<string,number>|null}} UpdateResult
 */

/** The last lines of an output, with no terminal codes and no token. @param {string} text @param {boolean} cut */
function lastLines(text, cut) {
  // The start of a cut text can be the end of a token, so its first line goes.
  const whole = cut ? text.slice(text.search(/[\r\n]|$/)) : text;
  const plain = whole.replace(/\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|\x1b\[[0-?]*[ -/]*[@-~]/g, '').replace(/[^\P{Cc}\r\n\t]/gu, '');
  return redact(plain).split(/[\r\n]+/).map((l) => l.trimEnd().slice(0, 500)).filter((l) => l.trim()).slice(-KEEP_LINES);
}

/** The version in the answer of `--version`, only as `N.N.N`. @param {Ran} r @returns {string|null} */
function versionOf(r) {
  const m = r.code === 0 ? /^(\d{1,9}\.\d{1,9}\.\d{1,9})(?: |$)/.exec(r.first) : null;
  return m ? m[1] : null;
}

/** An error with a closed word, for §20.6 and §20.7. The sentence stays on this machine. @param {string} code @param {string} text */
const refuse = (code, text) => Object.assign(new Error(text), { code });
const busy = () => refuse('busy', 'Another update runs now. Wait until it ends, then run the command again.');

/** The program that the update runs now. Only the holder of the lock writes or reads it. */
const childFile = () => path.join(homeDir(), 'agents-update.child');
const forgetChild = () => { try { fs.unlinkSync(childFile()); } catch { /* gone */ } };

/**
 * End the program that an update command left behind when something killed it (§20.7 C8).
 * It ends only the process with the saved id AND the saved start time. When the id lives and
 * its start time is not known, nothing ends and this update is refused, so two updaters never
 * run together. The caller holds the lock.
 */
async function endOrphan() {
  const left = readHolder(childFile());
  if (left && left.match !== 'different') {
    if (left.match === 'unknown') throw busy();
    const gone = async (ms) => {
      for (const end = performance.now() + ms; alive(left.pid);) {
        if (performance.now() > end) return false;
        await new Promise((r) => { setTimeout(r, 50); });
      }
      return true;
    };
    politeEnd(left.pid);
    if (await gone(graceMs())) endAfterExit(left.pid);
    else { endTree(left.pid); if (!await gone(5000)) throw busy(); }
  }
  forgetChild();
}

/** Runs one program at a time, and ends it when a person or a signal stops Foreman. */
function makeRunner() {
  /** @type {null|(() => void)} */
  let endNow = null;
  let stopped = false;
  const onSignal = () => { stopped = true; if (endNow) endNow(); };
  const signals = /** @type {const} */ (['SIGINT', 'SIGTERM', 'SIGHUP']);
  for (const s of signals) process.on(s, onSignal);
  const wasStopped = () => { if (stopped) throw refuse('stopped', 'The update was stopped before its checks ended. Run: foreman agents'); };
  return {
    close() { for (const s of signals) process.off(s, onSignal); },
    /** @param {string} program @param {string[]} args @param {number} limit @returns {Promise<Ran>} */
    async run(program, args, limit) {
      wasStopped();
      const r = await new Promise((resolve) => {
        let out = '';
        let all = '';
        let cut = false;
        let timedOut = false;
        let child;
        /** @type {NodeJS.Timeout[]} */
        const timers = [];
        let over = false;
        const done = (code) => {
          if (over) return; // `close` can come after the short wait, when the next program runs
          over = true;
          endNow = null;
          forgetChild();
          for (const t of timers) clearTimeout(t);
          if (child) { child.stdout.destroy(); child.stderr.destroy(); }
          resolve({ code, timedOut, first: (out.split(/\r?\n/).find((l) => l.trim()) || '').trim(), lines: lastLines(all, cut) });
        };
        try {
          const { command, prefix } = launchable(program);
          // A process group of its own, so a limit ends the whole tree of the updater.
          child = spawn(command, [...prefix, ...args], { shell: false, windowsHide: true, detached: true, env: withoutTokens(scrubEnv(process.env)), stdio: ['ignore', 'pipe', 'pipe'] });
        } catch { done(-1); return; }
        // On disk at once, so the next update finds this program when something kills this command.
        if (child.pid) { try { fs.writeFileSync(childFile(), `${child.pid}\n${procStart(child.pid) ?? ''}\n`, { mode: 0o600 }); } catch { /* the disk is full: the update goes on */ } }
        const take = (text) => {
          all += text;
          if (all.length > KEEP_CHARS) { all = all.slice(-KEEP_CHARS); cut = true; }
        };
        child.stdout.setEncoding('utf8').on('data', (t) => { if (out.length < 4096) out += t; take(t); });
        child.stderr.setEncoding('utf8').on('data', take);
        let ending = false;
        const end = () => {
          if (ending || !child.pid) return;
          ending = true;
          politeEnd(child.pid);
          timers.push(setTimeout(() => endTree(child.pid), graceMs()));
        };
        endNow = end;
        timers.push(setTimeout(() => { timedOut = true; end(); }, limit));
        child.on('error', () => done(-1));
        child.on('exit', (code) => {
          if (ending) endAfterExit(child.pid);
          // A process that the updater leaves behind can keep the output open, so the wait is short.
          const finish = () => done(timedOut || code === null ? -1 : code);
          child.once('close', finish);
          timers.push(setTimeout(finish, 1000));
        });
      });
      wasStopped();
      return r;
    },
  };
}

/**
 * Take the lock of the update. It is a file of its own, because the lock of the store
 * goes stale in seconds and an update takes minutes. It holds the process id and the
 * start time of the process, so another process with the same id does not hold it.
 * `link` makes the file with its text in one step. @returns {() => void} the release
 */
function takeLock() {
  const file = updateLockFile();
  const mine = `${file}.${process.pid}.${crypto.randomBytes(4).toString('hex')}`;
  const text = `${process.pid}\n${procStart(process.pid) ?? ''}\n`;
  fs.writeFileSync(mine, text, { mode: 0o600 });
  try {
    for (let i = 0; i < 5; i++) {
      try {
        fs.linkSync(mine, file);
        return () => { try { if (fs.readFileSync(file, 'utf8') === text) fs.unlinkSync(file); } catch { /* gone */ } };
      } catch (e) { if (e.code !== 'EEXIST') throw e; }
      const lock = readHolder(file);
      if (!lock) continue;
      if (lock.match !== 'different') throw busy();
      // Two commands can see the same dead lock. The one that moves a live lock puts it back.
      const old = `${mine}.old`;
      try { fs.renameSync(file, old); } catch (e) { if (e.code === 'ENOENT') continue; throw e; }
      try {
        if ((readHolder(old)?.match ?? 'different') !== 'different') { try { fs.linkSync(old, file); } catch { /* another command took it */ } throw busy(); }
      } finally { fs.unlinkSync(old); }
    }
    throw busy();
  } finally { fs.unlinkSync(mine); }
}

/**
 * Update one CLI. A refusal throws one sentence, and then no program ran except,
 * at most, the read of the version.
 * @param {string|undefined} id @param {{say?:(text:string)=>void}} [o] @returns {Promise<UpdateResult>}
 */
export async function updateCli(id, { say = () => {} } = {}) {
  if (!id) throw refuse('bad_order', 'Give the agent. Run: foreman agents update claude');
  const adapter = getAdapter(id);
  if (id !== 'claude') throw refuse('bad_order', `Foreman updates only Claude Code. Update "${id}" with the tool of its vendor.`);
  const program = adapter.programs.map((p) => findProgram(p)).find(Boolean);
  if (!program) throw refuse('not_installed', 'Claude Code is not installed. Run: foreman agents');
  const { install } = cliFacts(id, program);
  if (install === 'npm') throw refuse('not_native', 'Foreman updates only the native install of Claude Code, and this one is from npm. Update it with npm.');
  if (install !== 'native') throw refuse('not_native', `Foreman updates only the native install of Claude Code, and it does not know how "${program}" was installed. Update it the way you installed it.`);

  const release = takeLock();
  const runner = makeRunner();
  try {
    if (updateMoves()) throw busy(); // read under our own lock, which the swap of Foreman looks for (§21.5 U19)
    await endOrphan();
    const before = versionOf(await runner.run(program, ['--version'], checkMs()));
    if (!before) throw refuse('no_version', 'Foreman could not read the version of Claude Code, so it did not start an update. Run: claude --version');
    // The program file of this version. The updater can move the launcher to a program that does not start.
    const oldProgram = fs.realpathSync(program);

    say('Running "claude update". It can take up to 10 minutes.');
    const update = await runner.run(program, ['update'], longMs());
    const check = async () => {
      const version = await runner.run(program, ['--version'], checkMs());
      const help = await runner.run(program, ['--help'], checkMs());
      const v = versionOf(version);
      const bad = !v ? 'claude --version' : help.code !== 0 ? 'claude --help' : null;
      return { version: v, bad, lines: !v ? version.lines : help.lines };
    };
    const c = await check();
    const why = update.timedOut ? '"claude update" took too long' : `"claude update" failed${update.code >= 0 ? ` with code ${update.code}` : ''}`;
    /** @type {UpdateResult} */
    const r = { agent: id, result: 'updated', returned: null, before, after: c.version, now: c.version, reason: null, note: null, repair: null, output: update.lines, live: null };
    if (c.bad) {
      r.result = 'failed';
      r.reason = `${update.code !== 0 ? `${why}, and ` : ''}the check "${c.bad}" failed`;
      say(`The check "${c.bad}" failed. Running "claude install ${before} --force". It can take up to 10 minutes.`);
      const kept = findProgram(oldProgram);
      // With no `--force`, a program that installs its own version says success and does not move the launcher.
      const back = await runner.run(kept ?? program, ['install', before, '--force'], longMs());
      r.now = versionOf(await runner.run(program, ['--version'], checkMs()));
      r.returned = r.now === before;
      // The launcher can be broken now, so the repair never names it.
      if (!r.returned) r.repair = findProgram(oldProgram) ? `Run it yourself: "${oldProgram}" install ${before} --force` : `Install Claude Code again with the installer of its vendor: ${SETUP_PAGE}`;
      r.output = [...update.lines, ...c.lines, ...back.lines].slice(-KEEP_LINES);
      r.note = 'The background updater of Claude Code can install the new version again.';
    } else if (update.code !== 0) {
      r.result = 'failed';
      r.reason = why;
    } else if (c.version === before) r.result = 'unchanged';
    r.live = cliFacts(id, program).live ?? null;
    return r;
  } finally {
    runner.close();
    release();
  }
}

/** The result in plain words. @param {UpdateResult} r @param {(live:Record<string,number>)=>string} liveText */
export function updateText(r, liveText) {
  const head = r.result === 'updated' ? `Claude Code moved from ${r.before} to ${r.after}. Both checks passed.`
    : r.result === 'unchanged' ? `Claude Code ${r.before}: no newer version.`
      : r.returned === null ? `The update failed: ${r.reason}. ${r.after === r.before ? `Claude Code is still ${r.before}` : `Claude Code moved from ${r.before} to ${r.after}`}, and both checks passed.`
        : r.returned ? `The update failed: ${r.reason}. Claude Code is back at ${r.before}${r.after && r.after !== r.before ? `, from ${r.after}` : ''}.`
          : `The update failed: ${r.reason}. The return to ${r.before} failed too, and the version is now ${r.now || 'unknown'}. ${r.repair}`;
  return [head, ...(r.note ? [r.note] : []), ...(r.live ? [`running: ${liveText(r.live)}. Foreman stopped no session.${r.result === 'updated' ? ' A session uses the new version at its next start.' : ''}`] : []),
    ...(r.output.length ? ['Claude Code said:', ...r.output.map((l) => `  ${l}`)] : [])].join('\n');
}
