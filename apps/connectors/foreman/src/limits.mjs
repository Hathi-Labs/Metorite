// @ts-check
/**
 * Which CLIs of this machine are at the limit of their account (FORGE-READY,
 * metorite_forge.md §21.3). Pure reads of the job folders. There is no second
 * store, so the answer is the same after a restart of Foreman.
 */
import path from 'node:path';
import { getAdapter } from './adapters.mjs';
import { listJobs } from './jobs.mjs';
import { compareLogin, loginOf } from './login.mjs';
import { jobDir, readJson } from './store.mjs';

/** A limit with no reset time blocks its CLI this long after the end of the job. */
export const NO_RESET_MS = 15 * 60 * 1000;
/** The longest window of a CLI is a week. A later reset time is a fault, and it counts as no time. */
export const RESET_MAX_MS = 8 * 24 * 3600 * 1000;

/** The limit that ended this failed job, or null. @param {string} id @returns {{reset:unknown}|null} */
export function limitOf(id) {
  const r = readJson(path.join(jobDir(id), 'result.json'), null);
  return r && r.limit ? { reset: r.limitReset } : null;
}

/** The login of a CLI in the environment of this Foreman. @param {string} agent */
const loginNow = (agent) => { try { return loginOf(getAdapter(agent)); } catch { return null; } };

/**
 * The keys of the CLIs whose account is at its limit now. A limit blocks its CLI only
 * while this Foreman uses the same settings folder and the same account (login.mjs).
 * With an account that is not known, it blocks NO_RESET_MS at most, whatever the reset.
 *
 * A good end clears a limit when its turn started after the job with the limit ended.
 * It must be of the same account too, or of one that is not known when that of the limit
 * is not known either. A job that a person stopped, that failed for another cause, or
 * that only waited for a person says nothing.
 * @param {number} now @param {(agent:string)=>import('./login.mjs').Login|null} [read] @returns {Set<string>}
 */
export function fullAccounts(now, read = loginNow) {
  const start = (j) => Date.parse(j.turnStartedAt || j.startedAt);
  // A job of the future is of a clock that went back. It neither blocks nor clears.
  const jobs = listJobs({ all: true }).filter((j) => j.agent && !(start(j) - now > NO_RESET_MS));
  const limits = [];
  for (const job of jobs) {
    if (job.status !== 'failed') continue;
    const at = Date.parse(job.endedAt);
    // Too old to block, so its result is not read. The clock can also go back while a job runs.
    if (!(now - at < RESET_MAX_MS) || at - now > NO_RESET_MS) continue;
    const limit = limitOf(job.id);
    if (!limit) continue;
    // A sane reset time is after the start of the job and at most RESET_MAX_MS after its end.
    const reset = Number.isFinite(limit.reset) ? Number(limit.reset) : NaN;
    const until = reset > start(job) && reset <= at + RESET_MAX_MS ? reset : at + NO_RESET_MS;
    if (now < until) limits.push({ agent: String(job.agent), at, login: job.login });
  }
  /** @type {Set<string>} */
  const full = new Set();
  /** The status command runs only for a CLI with a limit that can still block. @type {Map<string,any>} */
  const logins = new Map();
  for (const l of limits) {
    if (full.has(l.agent)) continue;
    if (!logins.has(l.agent)) logins.set(l.agent, read(l.agent));
    const mine = logins.get(l.agent);
    const match = compareLogin(l.login, mine);
    if (match === 'other' || (match === 'unknown' && now >= l.at + NO_RESET_MS)) continue;
    const cleared = jobs.some((j) => j.agent === l.agent && j.status === 'done' && !j.waited && start(j) > l.at
      && ['same', match].includes(compareLogin(j.login, mine)));
    if (!cleared) full.add(l.agent);
  }
  return full;
}
