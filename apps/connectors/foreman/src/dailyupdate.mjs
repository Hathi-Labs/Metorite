// @ts-check
/**
 * The daily check of Claude Code (metorite_forge.md §20.7, CLI-2b). `foreman watch`
 * starts `foreman agents update claude` one time in 24 hours, and only while the person
 * of this machine has the setting `dailyCliUpdate` on. No order and no server answer
 * starts this check. An order of §20.6 uses only `runUpdateCommand`.
 *
 * The update runs as a process of its own, because it takes the signals of its process.
 * So Ctrl+C ends the watcher at once, and the update finishes its checks or its return.
 */
import crypto from 'node:crypto';
import path from 'node:path';
import { spawn } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { getAdapter } from './adapters.mjs';
import { cliFacts } from './clis.mjs';
import { findProgram } from './resolve.mjs';
import { withoutTokens } from './safety.mjs';
import { homeDir, readJson, settings, testNumber, updateRuns, withLock, writeJson } from './store.mjs';
import { adminCheck } from './tree.mjs';

const FOREMAN = path.join(path.dirname(fileURLToPath(import.meta.url)), '..', 'foreman.mjs');
/** The update command gets the id of its attempt here, so it saves its result for the watcher. */
export const ATTEMPT_ENV = 'FOREMAN_DAILY_ATTEMPT';
const dayMs = () => testNumber('FOREMAN_DAILY_MS') ?? 24 * 3600 * 1000;
const lookMs = () => testNumber('FOREMAN_DAILY_LOOK_MS') ?? 60000;
/** A new process needs a moment before it holds the lock of the update. */
const STARTING_MS = 10000;

const stampFile = () => path.join(homeDir(), 'daily-update.json');
const resultFile = () => path.join(homeDir(), 'daily-update-result.json');
/** The last attempt, or null. @returns {{at:number,id:string}|null} */
function lastTry() {
  const s = readJson(stampFile(), null);
  return s && Number.isFinite(s.at) && Math.abs(s.at) <= 8.64e15 && typeof s.id === 'string' ? { at: s.at, id: s.id } : null;
}

/** A stamp far in the future is of a wrong clock, so it does not count either. @param {number} now */
function due(now) {
  const last = lastTry();
  return !last || Math.abs(now - last.at) >= dayMs();
}

/**
 * Take the attempt of this day. It is on disk before anything starts, so two watchers or
 * a restart give one attempt. Returns its id, or null when the day has one.
 * @param {number} [now] @returns {string|null}
 */
export function claimDay(now = Date.now()) {
  if (!due(now)) return null; // most looks end here, with no lock
  return withLock(() => {
    if (!due(now)) return null;
    const id = crypto.randomBytes(4).toString('hex');
    writeJson(stampFile(), { at: now, id });
    return id;
  });
}

/**
 * Why this machine has no daily update, in one plain line, or null. It uses no attempt.
 * @param {{platform?:NodeJS.Platform,uid?:number}} [o] a test gives another system
 * @returns {string|null}
 */
export function whyNoUpdate(o = {}) {
  const no = (why) => `The daily check of Claude Code starts nothing: ${why}.`;
  if ((o.platform ?? process.platform) === 'win32') return no('Foreman cannot update Claude Code on Windows');
  if (adminCheck(o).admin) return no('Foreman runs as an administrator');
  const program = getAdapter('claude').programs.map((p) => findProgram(p)).find(Boolean);
  if (!program) return no('Claude Code is not installed');
  const { install } = cliFacts('claude', program);
  if (install === 'npm') return no('this Claude Code is from npm, so update it with npm');
  return install === 'native' ? null : no('Foreman does not know how this Claude Code was installed');
}

/** The words of a result, each with its sentence. No text of the vendor is in one. @type {Record<string,(b:string,a:string)=>string>} */
const WORDS = {
  updated: (b, a) => `Claude Code moved from ${b} to ${a}.`,
  unchanged: () => 'There was no newer version.',
  failed: () => 'The update failed, and Claude Code still starts.',
  returned: (b) => `The update failed, and Claude Code is back at ${b}.`,
  broken: () => 'The update failed, and so did the return. Run: foreman agents',
  busy: () => 'Another update ran at that time.',
  stopped: () => 'The update was stopped before its checks ended. Run: foreman agents',
  no_version: () => 'Foreman could not read the version of Claude Code. Run: claude --version',
  refused: () => 'Foreman refused the update. For the reason, run: foreman agents update claude',
  running: () => 'The update runs now.',
  none: () => 'The update ended with no result. Run: foreman agents',
};
const version = (v) => (typeof v === 'string' && /^\d{1,9}\.\d{1,9}\.\d{1,9}$/.test(v) ? v : 'an unknown version');

/**
 * The update command saves its result here, as one word and two versions.
 * Returns the line for the log.
 * @param {string} id the attempt @param {any} r the result of the update, or the error that it threw
 */
export function saveResult(id, r) {
  const word = r instanceof Error ? (['busy', 'stopped', 'no_version'].includes(/** @type {any} */ (r).code) ? /** @type {any} */ (r).code : 'refused')
    : r.result !== 'failed' ? r.result : r.returned === null ? 'failed' : r.returned ? 'returned' : 'broken';
  const saved = { id, result: word, before: version(r.before), after: version(r.after) };
  writeJson(resultFile(), saved);
  return `The daily update of Claude Code ended. ${WORDS[word](saved.before, saved.after)}`;
}

/** The result of one attempt, or null. A file that a person changed gives only known words. @param {string} id */
function resultOf(id) {
  const r = readJson(resultFile(), null);
  return r && r.id === id && typeof r.result === 'string' && Object.hasOwn(WORDS, r.result) ? { result: r.result, before: version(r.before), after: version(r.after) } : null;
}

/** The daily check for `foreman watch --status`: the facts, and the lines. @param {number} [now] */
export function dailyReport(now = Date.now()) {
  const on = settings().dailyCliUpdate;
  const last = lastTry();
  const r = last && (resultOf(last.id) ?? { result: updateRuns() || Math.abs(now - last.at) < STARTING_MS ? 'running' : 'none', before: '', after: '' });
  let no = null;
  try { no = on ? whyNoUpdate() : null; } catch { /* a bad agents.json: the status still shows */ }
  const at = last ? new Date(last.at).toISOString() : null;
  return {
    out: { on, lastAt: at, result: r ? r.result : null, ...(no ? { blocked: no } : {}) },
    lines: [
      on ? 'The daily check of Claude Code is on.' : 'The daily check of Claude Code is off.',
      ...(no ? [no] : []),
      ...(r ? [`Last daily update: ${at}. ${WORDS[r.result](r.before, r.after)}`] : on ? ['No daily update ran yet.'] : []),
    ],
  };
}

/**
 * Start `foreman agents update` as a process of its own, so it outlives this watcher. The
 * daily check and an order of Metorite (cliorder.mjs) both use it. It gets no token.
 * @param {string} agent @param {Record<string,string>} env the id that the command saves its result for @param {()=>void} onError
 */
export function runUpdateCommand(agent, env, onError) {
  const child = spawn(process.execPath, [FOREMAN, 'agents', 'update', agent, '--json'], {
    detached: true, windowsHide: true, shell: false, stdio: 'ignore', env: { ...withoutTokens(process.env), ...env },
  });
  child.on('error', onError);
  child.unref();
  return child;
}

/** Start the update command for one attempt, and do not wait for it. @param {string} id @param {(t:string)=>void} say */
function startUpdate(id, say) {
  const child = runUpdateCommand('claude', { [ATTEMPT_ENV]: id }, () => say('The daily update of Claude Code did not start.'));
  // The command writes its own result to the log, because it can outlive this watcher.
  child.on('exit', () => { if (!resultOf(id)) say(`The daily update of Claude Code ended. ${WORDS.none('', '')}`); });
  say('The daily update of Claude Code started. foreman watch --status shows its result.');
}

/**
 * Look now, and then once a minute, for as long as the watcher lives. The timer holds no
 * process open. A failure here ends nothing.
 * @param {(t:string)=>void} say @param {{platform?:NodeJS.Platform,uid?:number}} [o]
 */
export function watchDaily(say, o = {}) {
  let told = '';
  let was = false;
  const once = (text) => { if (told !== text) say(text); told = text; };
  const look = () => {
    try {
      const on = settings().dailyCliUpdate;
      if (on !== was) { was = on; told = ''; say(`The daily check of Claude Code is ${on ? 'on' : 'off'}.`); }
      if (!on || !due(Date.now())) return;
      const no = whyNoUpdate(o);
      if (no) { once(no); return; }
      const id = claimDay();
      if (id) { told = ''; startUpdate(id, say); }
    } catch { once('The daily check of Claude Code could not use a file of the Foreman home folder.'); }
  };
  look();
  const timer = setInterval(look, lookMs());
  timer.unref();
  return () => clearInterval(timer);
}
