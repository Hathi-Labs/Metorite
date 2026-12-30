// @ts-check
/**
 * The agents of this PC as ONE list (FORGE-APP, task 7338). Metorite names the sessions, and Foreman knows its own
 * running jobs. Nothing gives both the same id, so a job and a session pair by their task, and each one pairs one time.
 * This file is pure: it uses no file and no network.
 */
import { appTaskUrl } from '../connection.mjs';

const STATES = { starting: ['Starts now', 'ok'], 'not answering': ['Does not answer', 'bad'] };
const taskOf = (url) => /[?&]task=([0-9a-f-]{36})$/.exec(url || '')?.[1] ?? null;

/** One running job as a row of the list. Its keys are the keys of a session of `buildView`. @param {any} j a job of the screen state */
export function jobRow(j) {
  const task = j.task ? String(j.task).toLowerCase() : null;
  const number = task && /^\d{1,9}$/.test(task) ? Number(task) : null;
  const [state, tone] = STATES[j.status] || ['Working', 'ok'];
  return {
    id: `job-${j.id}`, task, title: j.name || j.agent || 'Agent', name: !task ? 'No task' : number !== null ? `Task ${number}` : 'Task in Metorite', number,
    role: null, orchestrator: false, person: null, taskUrl: appTaskUrl(task), state, tone, age: j.startedText || null, leads: null, ledBy: null, folder: j.folder || '',
  };
}

/**
 * Every job stays in the list, and it hides no more than itself.
 * First a job pairs with a session of the same task, and the session tells more. A session with no task at all can be a job
 * that Metorite holds as quiet. Such a job takes that place with its own words, so it does not count two times.
 * @param {any[]} sessions @param {any[]} jobs rows of `jobRow`
 */
export function mergeJobs(sessions, jobs) {
  const free = new Set(sessions.filter((s) => s.state !== 'Done'));
  const take = (test) => { for (const s of free) if (test(s)) { free.delete(s); return s; } return null; };
  /** @type {Map<any,any>} */ const at = new Map();
  /** @type {Set<any>} */ const paired = new Set();
  const pair = (/** @type {any} */ j, /** @type {boolean} */ asks) => {
    if (paired.has(j) || !j.task) return;
    const same = (x) => taskOf(x.taskUrl) === j.task || (j.number !== null && x.number === j.number);
    const s = take((x) => same(x) && !x._asks) || (asks && take(same));
    if (!s) return;
    // Only this PC sees a job that hangs. A question stays on the row, because a person must answer it.
    at.set(s, { ...s, ...(j.tone === 'bad' && !s._asks ? { state: j.state, tone: j.tone } : {}), _job: true });
    paired.add(j);
  };
  // A job that hangs goes first, to a session with no question. It takes one that asks only when no other job does,
  // because the question hides that it hangs.
  const [hang, rest] = [jobs.filter((j) => j.tone === 'bad'), jobs.filter((j) => j.tone !== 'bad')];
  for (const j of hang) pair(j, false);
  for (const j of [...rest, ...hang]) pair(j, true);
  const alone = jobs.filter((j) => !paired.has(j)).filter((j) => {
    const s = j.task && take((x) => !x.taskUrl && x.number === null && !x._asks);
    if (s) at.set(s, { ...s, title: j.title, number: j.number, taskUrl: j.taskUrl, state: j.state, tone: j.tone, age: j.age, folder: j.folder, _job: true }); // the name and the team stay
    return !s;
  });
  return [...sessions.map((s) => at.get(s) || s), ...alone.map((j) => ({ ...j, _job: true, _asks: false, _last: 0 }))];
}
