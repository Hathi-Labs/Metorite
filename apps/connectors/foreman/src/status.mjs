// @ts-check
/**
 * `foreman status`, `pause`, `resume` and `log`: one look at this machine and one switch, for a server with no screen
 * (FORGE-APP APP-6, task 7342, metorite_forge.md §22.7).
 *
 * Status reads the same state as the Foreman screen, so both name the same steps. It asks Metorite one question: which
 * agents wait for an answer of this person. It changes nothing.
 */
import path from 'node:path';
import { connectionInfo, NOT_CONNECTED } from './connection.mjs';
import { shown } from './connect.mjs';
import { tailLines } from './jobs.mjs';
import { MetoriteError } from './metorite.mjs';
import { homeDir } from './store.mjs';
import { buildView, defaultMapReader } from './screen/machines.mjs';
import { screenState } from './screen/state.mjs';
import { turnOff, turnOn, watchReport } from './watch.mjs';

/** One screen of a terminal: a longer list ends with its count. */
const MOST = 10;
/** @param {string[]} l */
const short = (l) => (l.length > MOST ? [...l.slice(0, MOST), `and ${l.length - MOST} more`] : l);

/** The agents that wait for an answer, or the reason why Foreman does not know. @param {any} s @param {()=>Promise<any>} read */
async function questions(s, read) {
  const c = connectionInfo();
  if (!c) return { asks: null, url: null, problem: null };
  try {
    const { top } = buildView(await read(), { machine: c.machine, email: c.email }, { account: s.account, maxRunning: s.maxRunning, running: s.running, jobs: s.here });
    return { asks: top.asks, text: top.asksText, url: top.answerUrl, problem: null };
  } catch (e) {
    return { asks: null, url: null, problem: e instanceof MetoriteError ? e.message : 'Foreman could not read the list of Metorite.' };
  }
}

/** One step of the set-up that is left, as one line. @param {import('./screen/steps.mjs').Step} t @param {boolean} refused */
const stepLine = (t, refused) => `Not done yet: ${t.title}. ${refused || !t.command ? t.note : `Run: ${t.command}`}${refused && t.command ? ` Run: ${t.command}` : ''}`;

/** @param {{read?:()=>Promise<any>}} [o] `read` replaces the one read of Metorite in a test */
export async function statusReport({ read = defaultMapReader() } = {}) {
  const s = await screenState([], { quiet: true });
  const w = watchReport();
  const q = await questions(s, read);
  const refused = s.watcher.refused;
  // A pause is a choice of a person, so it is no step that is left. Its own line says how to end it.
  const steps = s.setup.filter((t) => !t.done && !(t.id === 'watch' && !s.watcher.on));
  const needs = [
    ...(q.asks ? [`${q.text}.${q.url ? ` ${q.url}` : ''}`] : []),
    ...steps.map((t) => stepLine(t, t.id === 'metorite' && Boolean(refused))),
    ...w.needs,
  ];
  const c = connectionInfo();
  const link = !c ? NOT_CONNECTED
    : `${shown(c.email)} on ${shown(c.machine)}. ${refused ? 'Metorite does not accept this machine now.'
      : s.watcher.watching ? `The last check was ${s.watcher.lastLookSeconds} seconds ago. ${s.watcher.state ?? ''}`.trim()
        : 'Foreman does not look for new work now.'}`;
  const jobs = s.jobs.filter((j) => s.here.some((h) => h.id === `job-${j.id}`));
  const out = {
    metorite: { connected: Boolean(c), email: c ? c.email : null, machine: c ? c.machine : null, refused, watching: s.watcher.watching, lastLookSeconds: s.watcher.lastLookSeconds, state: s.watcher.state },
    on: s.watcher.on, running: s.running, maxRunning: s.maxRunning,
    jobs: jobs.map(({ id, agent, name, task, status, folder, startedAt }) => ({ id, agent, name, task, status, folder, startedAt })),
    questions: q.asks, questionsProblem: q.problem, needs,
  };
  const text = [
    `Metorite: ${link}`,
    s.watcher.on ? 'New agents: on.' : 'New agents: paused. To take them again, run: foreman resume',
    `Agents that run here: ${s.running} of ${s.maxRunning}.`,
    ...short(jobs.map((j) => `${j.id}  ${j.status}  ${j.agent}${j.name ? ` "${j.name}"` : ''}${j.task ? ` task ${j.task}` : ''}  ${j.folder}${j.startedText ? `  started ${j.startedText}` : ''}`)).map((l) => `  ${l}`),
    needs.length ? 'Needs a person:' : q.problem ? 'Nothing on this machine needs a person.' : 'Nothing needs a person.',
    ...short(needs).map((l) => `  ${l}`),
    ...(q.problem ? [`Foreman does not know if an agent waits for your answer. ${q.problem}`] : []),
  ].join('\n');
  return { out, text };
}

/** The last lines of the watcher, oldest first: of the sync, and of the watcher with no runner token. @param {number} n */
export function lastLines(n) {
  const files = [['forge', 'forge.log'], ['watch', 'watch.log']].map((p) => path.join(homeDir(), ...p));
  // A log that is full starts again, and the older half is beside it.
  return files.flatMap((f) => [...tailLines(`${f}.1`, n), ...tailLines(f, n)].slice(-n))
    .filter((l) => /^\d{4}-\d\d-\d\dT/.test(l)).sort((a, b) => a.slice(0, 24).localeCompare(b.slice(0, 24))).slice(-n);
}

/**
 * `foreman status | pause | resume | log`. Returns the exit code.
 * @param {string} cmd @param {any} values @param {string[]} rest @param {(data:any,text:string)=>void} out
 */
export async function statusCommand(cmd, values, rest, out) {
  if (rest.length) throw new Error(`foreman ${cmd} takes no other words. Run: foreman help`);
  if (cmd === 'status') { const r = await statusReport(); out(r.out, r.text); return 0; }
  if (cmd === 'pause') { turnOff(); out({ on: false }, 'Paused. No new agent starts here, and agents that run go on. To take new agents again, run: foreman resume'); return 0; }
  if (cmd === 'resume') { turnOn(); out({ on: true }, 'New agents are on again. To check this machine, run: foreman status'); return 0; }
  const n = values.tail === undefined ? 40 : Number(values.tail);
  if (!Number.isInteger(n) || n < 1) throw new Error('Give --tail a whole number above 0. Run: foreman log --tail 100');
  const lines = lastLines(n);
  out({ lines }, lines.length ? lines.join('\n') : 'The watcher wrote no line yet. Run: foreman status');
  return 0;
}
