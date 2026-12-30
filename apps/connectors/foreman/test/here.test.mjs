// @ts-check
/** The agents of this PC as one list (here.mjs): each running job shows one time, on both pages. */
import assert from 'node:assert/strict';
import { test } from 'node:test';
import { jobRow, mergeJobs } from '../src/screen/here.mjs';
import { buildView } from '../src/screen/machines.mjs';
import { trayOf } from '../src/screen/tray.mjs';

const T1 = '7a000000-0000-4000-8000-000000000001';
const T2 = '7a000000-0000-4000-8000-000000000002';
const url = (t) => `https://app.metorite.com/projects?task=${t}`;
const job = (id, o = {}) => jobRow({ id, agent: 'claude', name: null, task: null, status: 'running', folder: '/w', startedText: '2 min', ...o });
const listed = (id, o = {}) => ({ id, name: 'lane', number: 5, title: 'Listed', taskUrl: url(T1), state: 'Working', tone: 'ok', _asks: false, _last: 1, ...o });
const ids = (l) => l.map((x) => x.id);

test('a job with no session, with no task, or with another task stays in the list', () => {
  assert.deepEqual(ids(mergeJobs([], [job('a'), job('b', { task: T1 })])), ['job-a', 'job-b']);
  assert.deepEqual(ids(mergeJobs([listed('s')], [job('a'), job('b', { task: T2 })])), ['s', 'job-a', 'job-b']);
  assert.deepEqual(ids(mergeJobs([listed('s')], [job('a', { task: '7' })])), ['s', 'job-a'], 'the start of an id is no match');
});

test('a job of a listed session shows one time, and one session never hides two jobs', () => {
  assert.deepEqual(ids(mergeJobs([listed('s')], [job('a', { task: T1 })])), ['s']);
  assert.deepEqual(ids(mergeJobs([listed('s')], [job('a', { task: T1.toUpperCase() })])), ['s']);
  assert.deepEqual(ids(mergeJobs([listed('s')], [job('a', { task: '5' })])), ['s']);
  assert.deepEqual(ids(mergeJobs([listed('s')], [job('a', { task: T1 }), job('b', { task: T1 })])), ['s', 'job-b']);
  assert.deepEqual(ids(mergeJobs([listed('s'), listed('t')], [job('a', { task: T1 }), job('b', { task: T1 })])), ['s', 't']);
});

test('a session that Metorite holds as quiet names no task, and the job gives it its words', () => {
  const [one, ...more] = mergeJobs([listed('s', { number: null, title: '', taskUrl: null })], [job('a', { task: T1, name: 'ask-1' })]);
  assert.deepEqual([more.length, one.id, one.title, one.taskUrl], [0, 's', 'ask-1', url(T1)]);
});

test('a paired row keeps the name and the team of the session, and says when the job hangs', () => {
  const quiet = listed('s', { name: 'lead', number: null, title: '', taskUrl: null, role: 'Orchestrator', leads: 'Leads 1 agent, on This PC' });
  const [q] = mergeJobs([quiet], [job('a', { task: T1, name: 'ask-1' })]);
  assert.deepEqual([q.name, q.role, q.leads, q.title], ['lead', 'Orchestrator', 'Leads 1 agent, on This PC', 'ask-1']);
  const [h] = mergeJobs([listed('s')], [job('a', { task: T1, status: 'not answering' })]);
  assert.deepEqual([h.title, h.state, h.tone], ['Listed', 'Does not answer', 'bad']);
});

test('a job that hangs never hides a question', () => {
  const asks = listed('q', { state: 'Asks you', tone: 'ask', _asks: true });
  const hangs = job('a', { task: T1, status: 'not answering' });
  const [one] = mergeJobs([asks], [hangs]);
  assert.deepEqual([one.state, one.tone, one._asks, one._job], ['Asks you', 'ask', true, true]);
  assert.deepEqual(mergeJobs([asks, listed('s')], [hangs]).map((x) => x.state), ['Asks you', 'Does not answer'], 'the hang goes to the session with no question');
  const runs = job('b', { task: T1 });
  for (const jobs of [[runs, hangs], [hangs, runs]]) assert.deepEqual(mergeJobs([asks, listed('s')], jobs).map((x) => x.state), ['Asks you', 'Does not answer'], 'in each order of the jobs');
  for (const jobs of [[runs, hangs], [hangs, runs]]) assert.deepEqual(mergeJobs([asks], jobs).map((x) => x.state), ['Asks you', 'Does not answer'], 'the job that works takes the only session, which asks');
});

test('the tray says the count of the page', () => {
  const s = (o) => ({ watcher: { on: true }, metorite: { connected: true }, setup: [], running: 1, machines: { status: 'ok', view: { top: { asks: 0 }, groups: [{ here: true, hidden: 5, sessions: [listed('s'), listed('t', { state: 'Done' })] }] } }, ...o });
  assert.equal(trayOf(s({})).line, '6 agents are on this PC');
  assert.equal(trayOf(s({ machines: { status: 'error', view: null } })).line, '1 agent is on this PC');
});

test('a session that ended or that asks never hides a job', () => {
  assert.deepEqual(ids(mergeJobs([listed('s', { state: 'Done' })], [job('a', { task: T1 })])), ['s', 'job-a']);
  assert.deepEqual(ids(mergeJobs([listed('s', { number: null, taskUrl: null, _asks: true })], [job('a', { task: T1 })])), ['s', 'job-a']);
});

test('a job that starts or gives no answer still holds its place', () => {
  assert.deepEqual(['starting', 'not answering', 'running'].map((status) => { const r = job('a', { status }); return [r.state, r.tone]; }), [['Starts now', 'ok'], ['Does not answer', 'bad'], ['Working', 'ok']]);
});

test('the machine list holds each running job of this PC, also past its limit of rows', () => {
  const at = '2026-12-30T12:00:00Z';
  const hex = (n) => n.toString(16).padStart(24, '0');
  const map = { sessions: Array.from({ length: 65 }, (_, n) => ({ id: hex(n + 1), name: `s${n}`, host: 'laptop', person: 'you', state: 'working', last_at: at })), runs: [], lines: [] };
  const local = (jobs) => ({ account: null, maxRunning: 4, running: jobs.length, jobs });
  const here = { machine: 'laptop', email: 'a@example.com' };
  const v = buildView({ map, machines: null }, here, local([job('a'), job('b')]), Date.parse(at));
  const g = v.groups[0];
  assert.deepEqual([ids(g.sessions).slice(0, 2), g.sessions.length + g.hidden], [['job-a', 'job-b'], 67]);
  const none = buildView({ map: { sessions: [], runs: [], lines: [] }, machines: null }, here, local([job('a')]), Date.parse(at));
  assert.deepEqual([ids(none.groups[0].sessions), none.top.asksText], [['job-a'], 'No agent waits for your answer']);
});
