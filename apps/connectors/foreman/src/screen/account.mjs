// @ts-check
/**
 * The Claude account of this machine, as the coding program itself reports it.
 *
 * The Foreman that customers get NEVER opens a login file and never reads a token (spec §1, "Never").
 * It runs the status command of the adapter (`claude auth status`), and it keeps a short list of fields.
 * That output holds no use in percent, so this module gives the account name and the limit state only.
 * A private add-on may add the percentages through the seam (addons.mjs).
 */
import fs from 'node:fs';
import path from 'node:path';
import { getAdapter } from '../adapters.mjs';
import { findProgram, runShort } from '../resolve.mjs';
import { jobsDir, readJson } from '../store.mjs';

const CLEAN = /[\p{C}]/gu;
const text = (v, n = 120) => (typeof v === 'string' ? v.replace(CLEAN, ' ').trim().slice(0, n) : null);
const LIMIT_WINDOW_MS = 6 * 3600 * 1000;

/** @type {{at:number,value:any}|null} */
let cache = null;
export const forgetAccount = () => { cache = null; };

/** The newest limit that a job of the last hours hit, or null. Reads result files only. */
export function limitState(now = Date.now()) {
  let newest = null;
  let ids = [];
  try { ids = fs.readdirSync(jobsDir()); } catch { return null; }
  for (const id of ids) {
    const f = path.join(jobsDir(), id, 'result.json');
    try {
      const at = fs.statSync(f).mtimeMs;
      if (now - at > LIMIT_WINDOW_MS || (newest && newest.at >= at)) continue;
      const r = readJson(f, null);
      if (r && r.limit) newest = { at, text: text(r.limit, 200) };
    } catch { /* a job with no result yet */ }
  }
  return newest ? { reached: true, since: new Date(newest.at).toISOString(), text: newest.text } : { reached: false };
}

/**
 * @returns {{agent:string,found:boolean,signedIn:'yes'|'no'|'unknown',name:string|null,plan:string|null,method:string|null,limit:any}}
 */
export function claudeAccount({ maxAgeMs = 30000, now = Date.now() } = {}) {
  if (cache && now - cache.at < maxAgeMs) return cache.value;
  const a = getAdapter('claude');
  const program = findProgram('claude');
  /** @type {any} */
  const v = { agent: 'claude', found: Boolean(program), signedIn: 'unknown', name: null, plan: null, method: null, limit: limitState(now) };
  if (program && a.status) {
    const s = runShort(program, a.status.args);
    if (s.ok) {
      const r = a.status.loggedIn(s.stdout, s.code);
      v.signedIn = r === true ? 'yes' : r === false ? 'no' : 'unknown';
      let o = null;
      try { o = JSON.parse(s.stdout); } catch { /* not JSON: keep the yes or no only */ }
      if (o && typeof o === 'object' && v.signedIn === 'yes') {
        v.name = text(o.email) || text(o.account) || text(o.orgName);
        v.plan = text(o.subscriptionType, 40);
        v.method = text(o.authMethod, 40);
      }
    }
  }
  cache = { at: now, value: v };
  return v;
}
