// @ts-check
/**
 * Which CLIs of this machine are at the limit of their account (FORGE-READY,
 * metorite_forge.md §21.3). Pure reads of the job folders. There is no second
 * store, so the answer is the same after a restart of Foreman.
 */
import path from 'node:path';
import { listJobs } from './jobs.mjs';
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

/**
 * The keys of the CLIs whose account is at its limit now. The newest ended job that
 * says something of the account decides: a good end, or a limit. A job that a person
 * stopped, or that failed for another cause, says nothing.
 * @param {number} now @returns {Set<string>}
 */
export function fullAccounts(now) {
  /** @type {Map<string,{at:number,until:number}>} */
  const last = new Map();
  for (const job of listJobs({ all: true })) {
    if (!job.agent || (job.status !== 'done' && job.status !== 'failed')) continue;
    const at = Date.parse(job.endedAt);
    // A job of the future is of a clock that went back. It would block for as long as the clock is wrong.
    if (!Number.isFinite(at) || at - now > NO_RESET_MS || at <= (last.get(job.agent)?.at ?? -Infinity)) continue;
    if (job.status === 'done') { last.set(job.agent, { at, until: 0 }); continue; }
    const limit = limitOf(job.id);
    if (!limit) continue;
    // A sane reset time is after the start of the job and at most RESET_MAX_MS after its end.
    const reset = Number.isFinite(limit.reset) ? Number(limit.reset) : NaN;
    const sane = reset > Date.parse(job.turnStartedAt || job.startedAt) && reset <= at + RESET_MAX_MS;
    last.set(job.agent, { at, until: sane ? reset : at + NO_RESET_MS });
  }
  return new Set([...last].filter(([, l]) => now < l.until).map(([agent]) => agent));
}
