// @ts-check
/**
 * The sessions of the background jobs of the watcher (FORGE-STEER, task 6524):
 * report how a person can reach each one, and close the old ones.
 * Every step is best effort: a failure here never stops a start.
 */
import path from 'node:path';
import { IDLE_KEEP_MS, bgState, closeWanted, failedStops, maskEmail, stopDue } from './bg.mjs';
import { getAdapter } from './adapters.mjs';
import { holdsSlot, listJobs, sessionClosed, stopSessionOf } from './jobs.mjs';
import { MetoriteError } from './metorite.mjs';
import { findProgram, runShortLater } from './resolve.mjs';
import { jobDir, readJson, writeJson } from './store.mjs';

/** After this many refusals, the report of a job stops. */
const MAX_REPORTS = 6;
/** The most that the tool takes as `name` (`AGENT_LABEL_MAX` of the edge). A longer one is refused whole. */
const NAME_MAX = 40;
const runFile = (id) => path.join(jobDir(id), 'run.json');

/**
 * Which run a background job is for. `org` is the organization of the run, and
 * `order` is the start order of the sync, if one made the job.
 * @param {string} job @param {{run:string,task:string,title:string,org:string|null,order?:string}} o
 */
export function rememberRun(job, o) {
  try { writeJson(runFile(job), { ...o, tries: 0, sent: null }); } catch { /* disk */ }
}

/** The background jobs of this machine that have a session. */
const sessions = () => listJobs({ all: true }).filter((j) => j.bgId && !sessionClosed(j.id));

/**
 * Refuse a new sign-in while a session of another organization is open, also an idle one: it reads the saved token at each
 * connect, so it would get the token of the new one. A session with no known organization counts as one of another.
 * It closes nothing, because a person can still use the session. @param {string|null} org the organization of the new sign-in
 */
export function noOtherSession(org) {
  const open = sessions().filter((j) => { const was = readJson(runFile(j.id), null)?.org ?? null; return was === null || was !== org; });
  if (open.length) throw new Error(`An agent session that is not of this organization is still open on this PC, so nothing changed. To close it, run: ${open.slice(0, 5).map((j) => `foreman stop ${j.id}`).join(', and: ')}. Then try again.`);
}

/** True when a person wrote to the session of a finished job, and it works again. @param {{status?:string,bgId?:string}} job */
export function sessionWorks(job) {
  if (job.status !== 'done' || !job.bgId) return false;
  const st = bgState(job.bgId);
  return st?.state === 'working' && Date.now() - (st.changedAt ?? 0) < IDLE_KEEP_MS;
}

/**
 * Close the open sessions of a task, before a new one starts for it. False when one
 * of them did not close: it can still write, so no second session may start.
 * @param {string} taskId
 */
export function closeSessionsOf(taskId) {
  let all = true;
  for (const j of sessions()) {
    if (j.task !== taskId) continue;
    try { stopSessionOf(j); } catch { /* the next start tries again */ }
    all = sessionClosed(j.id) && all;
  }
  return all;
}

/** The sessions that `claude stop` did not close, in one sentence each. @returns {{job:string,text:string}[]} */
export const stuckSessions = () => sessions().filter((j) => failedStops(jobDir(j.id)) > 0)
  .map((j) => ({ job: j.id, text: `The session ${j.bgId} of job ${j.id} did not close, and it can still work. Foreman tries again. To close it yourself, run: foreman stop ${j.id}` }));

/**
 * Close each session that nobody used for a long time, each session of a job that
 * is gone, and each one whose close failed before: at once for the first 5 failures,
 * and then each hour. @param {number} now
 */
export function closeIdle(now) {
  for (const j of sessions()) {
    const used = Math.max(Date.parse(j.endedAt || '') || 0, bgState(j.bgId)?.changedAt ?? 0);
    if (closeWanted(jobDir(j.id)) ? !stopDue(jobDir(j.id), now) : j.status !== 'gone' && (!j.endedAt || now - used < IDLE_KEEP_MS)) continue;
    try { stopSessionOf(j); } catch { /* the next tick tries again */ }
  }
}

/** Close each open session of the sync for one organization, when no turn works in it. @param {string|null} org */
export function closeOrders(org) {
  for (const j of sessions()) {
    const saved = readJson(runFile(j.id), null);
    if (!saved?.order || (saved.org ?? null) !== org || holdsSlot(j.status) || closeWanted(jobDir(j.id))) continue;
    try { stopSessionOf(j); } catch { /* the next tidy tries again */ }
  }
}

/** The account of the agent on this machine, masked. The full address stays here. @param {string|null} agent */
async function account(agent) {
  try {
    const a = getAdapter(String(agent));
    const program = a.programs.map((p) => findProgram(p)).find(Boolean);
    if (!program || !a.status) return null;
    return maskEmail(JSON.parse(await runShortLater(program, a.status.args)).email);
  } catch { return null; }
}

/** The newest run of a task which is not ended and is not the old one, or the old one. @param {any} reader @param {any} saved */
async function nextRun(reader, saved) {
  const list = await reader.read('list_agent_runs', { task_id: saved.task });
  return (Array.isArray(list.runs) ? list.runs : []).find((r) => r && r.id !== saved.run && !r.ended_at)?.id ?? saved.run;
}

/**
 * Report each session that has a link and no report yet. The run of the report
 * is the run of the start. It never throws.
 *
 * A start order (FORGE-7c) names its own run, and the report never goes to
 * another run. Before the agent claims the task, the run is of the runner token,
 * so Metorite says that it is not a run of this connection. That is no failure,
 * and it uses no try.
 *
 * A job of the read (`list`): an answered run can end when the new session claims
 * the task, so the second choice is the newest open run of that task.
 *
 * `org` is the organization of the token of `reader`. A session of another one, or
 * of one that is not known, gets no report.
 * @param {any} reader @param {string|null} org @param {{list?:boolean}} [o]
 */
export async function reportReach(reader, org, { list = true } = {}) {
  /** @type {Map<string|null,string|null>} */
  const accounts = new Map();
  for (const j of sessions()) {
    const saved = readJson(runFile(j.id), null);
    if (!saved || !j.link || saved.sent === j.link || saved.tries >= MAX_REPORTS || (saved.org ?? null) !== org) continue;
    if (!accounts.has(j.agent)) accounts.set(j.agent, await account(j.agent));
    if (sessionClosed(j.id)) continue; // while this waited
    const who = accounts.get(j.agent);
    const body = { session_id: j.bgId, url: j.link, ...(who ? { account: who } : {}), ...(saved.title ? { name: String(saved.title).slice(0, NAME_MAX).trim() } : {}) };
    const keep = (patch) => { try { writeJson(runFile(j.id), { ...saved, ...patch }); } catch { /* disk */ } };
    try {
      await reader.write('report_session_reach', { run_id: saved.run, ...body });
      keep({ sent: j.link });
    } catch (e) {
      if (!(e instanceof MetoriteError) || !e.answered) return; // Metorite does not answer: a later call tries again
      const own = Boolean(saved.order) || !list;
      if (own && e.notYours) continue;
      try {
        keep({ run: own ? saved.run : await nextRun(reader, saved), tries: saved.tries + 1 });
      } catch { return; }
    }
  }
}
