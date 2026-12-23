// @ts-check
/**
 * The sessions of the background jobs of the watcher (FORGE-STEER, task 6524):
 * report how a person can reach each one, and close the old ones.
 * Every step is best effort: a failure here never stops a start.
 */
import fs from 'node:fs';
import path from 'node:path';
import { IDLE_KEEP_MS, bgState, maskEmail } from './bg.mjs';
import { getAdapter } from './adapters.mjs';
import { listJobs, stopSessionOf } from './jobs.mjs';
import { findProgram, runShort } from './resolve.mjs';
import { jobDir, readJson, writeJson } from './store.mjs';

/** After this many refusals, the report of a job stops. */
const MAX_REPORTS = 6;
const runFile = (id) => path.join(jobDir(id), 'run.json');
const closedFile = (id) => path.join(jobDir(id), 'closed');

/** Which run a background job is for. @param {string} job @param {{run:string,task:string,title:string}} o */
export function rememberRun(job, o) {
  try { writeJson(runFile(job), { ...o, tries: 0, sent: null }); } catch { /* disk */ }
}

/** The background jobs of this machine that have a session. */
const sessions = () => listJobs({ all: true }).filter((j) => j.bgId && !fs.existsSync(closedFile(j.id)));

/** True when a person wrote to the session of a finished job, and it works again. @param {{status?:string,bgId?:string}} job */
export function sessionWorks(job) {
  if (job.status !== 'done' || !job.bgId) return false;
  const st = bgState(job.bgId);
  return st?.state === 'working' && Date.now() - (st.changedAt ?? 0) < IDLE_KEEP_MS;
}

/** Close one session. It stays in the list when `claude stop` fails and the session is still there. */
function close(job) {
  if (!stopSessionOf(job) && bgState(job.bgId)) return;
  try { fs.writeFileSync(closedFile(job.id), '', { mode: 0o600 }); } catch { /* disk */ }
}

/** Close the open sessions of a task, before a new one starts for it. @param {string} taskId */
export function closeSessionsOf(taskId) {
  for (const j of sessions()) if (j.task === taskId) { try { close(j); } catch { /* the next start tries again */ } }
}

/**
 * Close each session that nobody used for a long time, and each session of a
 * job that is gone. @param {number} now
 */
export function closeIdle(now) {
  for (const j of sessions()) {
    const used = Math.max(Date.parse(j.endedAt || '') || 0, bgState(j.bgId)?.changedAt ?? 0);
    if (j.status !== 'gone' && (!j.endedAt || now - used < IDLE_KEEP_MS)) continue;
    try { close(j); } catch { /* the next tick tries again */ }
  }
}

/** The account of the agent on this machine, masked. The full address stays here. @param {string|null} agent */
function account(agent) {
  try {
    const a = getAdapter(String(agent));
    const program = a.programs.map((p) => findProgram(p)).find(Boolean);
    if (!program || !a.status) return null;
    return maskEmail(JSON.parse(runShort(program, a.status.args).stdout).email);
  } catch { return null; }
}

/**
 * Report each session that has a link and no report yet.
 * The run of the report is the run of the start. An answered run can end when
 * the new session claims the task, so the second choice is the newest run of
 * that task which is not ended and is not the old one.
 * @param {any} reader
 */
export async function reportReach(reader) {
  for (const j of sessions()) {
    const saved = readJson(runFile(j.id), null);
    if (!saved || !j.link || saved.sent === j.link || saved.tries >= MAX_REPORTS) continue;
    const who = account(j.agent);
    const body = { session: j.bgId, url: j.link, ...(who ? { account: who } : {}), ...(saved.title ? { name: String(saved.title).slice(0, 80) } : {}) };
    let run = saved.run;
    try {
      await reader.write('report_session_reach', { run_id: run, ...body });
      writeJson(runFile(j.id), { ...saved, sent: j.link });
    } catch {
      try {
        const list = await reader.read('list_agent_runs', { task_id: saved.task });
        const open = (Array.isArray(list.runs) ? list.runs : []).find((r) => r && r.id !== run && !r.ended_at);
        if (open) run = open.id;
        writeJson(runFile(j.id), { ...saved, run, tries: saved.tries + 1 });
      } catch { /* Metorite does not answer: the next tick tries again */ }
    }
  }
}
