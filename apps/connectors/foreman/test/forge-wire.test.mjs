// The wire of the sync loop (FORGE-7) against its Python source (FORGE-4a,
// pull request 4436). The Foreman ships alone, so it holds a copy of each
// constant. This test reads the Python in the repository and compares. While
// FORGE-4a is not on the base, its file `routes/foreman_sync.py` is absent, and
// the test skips with a clear message. After the merge it binds, and a constant
// that it cannot read is a failure, never a skip.
// The process tests and the Windows and macOS branches by injection are here too.
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { CLI_KEY, JOB_REFUSALS, JOB_RESULTS, JOB_STATES, START_KEYS, STOP_KEYS, WIRE } from '../src/forge.mjs';
import { UPDATE_CLI_KEYS, UPDATE_ORDER_KEYS, UPDATE_WORDS } from '../src/cliorder.mjs';
import { ROUTES } from '../src/connection.mjs';
import { LOG_WIRE, STEP_KINDS, WAITING_MAX } from '../src/worklog.mjs';
import { NOT_YOUR_RUN_TEXT, RUNNER_TEXT } from '../src/metorite.mjs';
import { adminCheck, compareStart, endAfterExit, endTree, isAdmin, makeStopper, politeEnd, procStart } from '../src/tree.mjs';

const repo = path.join(path.dirname(fileURLToPath(import.meta.url)), '..', '..', '..', '..');
const OAUTH = path.join(repo, 'packages', 'acb_auth', 'acb_auth', 'agent_oauth.py');
const STARTS = path.join(repo, 'apps', 'services', 'gateway', 'gateway', 'routes', 'projects', 'agent_run_starts.py');
const CHECKS = path.join(repo, 'apps', 'services', 'gateway', 'gateway', 'routes', 'projects', 'forge_checks.py');

const SYNC = path.join(repo, 'apps', 'services', 'gateway', 'gateway', 'routes', 'foreman_sync.py');

const read = (f) => { try { return fs.readFileSync(f, 'utf8'); } catch { return null; } };
const oauth = read(OAUTH);
// The marker of FORGE-4a is its own new file. When it is there, each constant must read.
const ON_BASE = fs.existsSync(SYNC);
const SKIP = ON_BASE ? false : 'FORGE-4a (pull request 4436) is not on this base: routes/foreman_sync.py is absent. This pin binds after the merge.';

/** `NAME = ` or `NAME: <type> = `, at the start of a line. */
const head = (name) => `^${name}(?:[ \\t]*:[^=\\n]+)?[ \\t]*=[ \\t]*`;
/** The words of a Python tuple of strings. A constant that is not there fails. */
function tuple(text, name) {
  assert.ok(typeof text === 'string', `the Python source of ${name} is readable`);
  const m = new RegExp(`${head(name)}\\(([^)]*)\\)`, 'm').exec(text);
  assert.ok(m, `${name} is in the Python source`);
  return [...m[1].matchAll(/"([^"]*)"/g)].map((x) => x[1]);
}
/** A Python dict of string to a tuple of strings. Each entry must read, so a new shape fails. */
function tuples(text, name) {
  assert.ok(typeof text === 'string', `the Python source of ${name} is readable`);
  const m = new RegExp(`${head(name)}\\{\\n([^}]*)\\n\\}`, 'm').exec(text);
  assert.ok(m, `${name} is in the Python source`);
  const entry = /"([^"]*)": \(([^)]*)\),?/g;
  assert.equal(m[1].replace(entry, '').trim(), '', `each entry of ${name} reads`);
  return Object.fromEntries([...m[1].matchAll(entry)].map((x) => [x[1], [...x[2].matchAll(/"([^"]*)"/g)].map((y) => y[1])]));
}
/** The value of a plain or an annotated Python assignment: a string, a raw string or a whole number. */
function value(text, name) {
  assert.ok(typeof text === 'string', `the Python source of ${name} is readable`);
  const m = new RegExp(`${head(name)}(r?"[^"]*"|[0-9_]+)[ \\t]*(?:#.*)?$`, 'm').exec(text);
  assert.ok(m, `${name} is in the Python source`);
  const v = m[1];
  return v.startsWith('r"') ? v.slice(2, -1) : v.startsWith('"') ? v.slice(1, -1) : Number(v.replace(/_/g, ''));
}

test('the wire of the Foreman is the wire of FORGE-4a', { skip: SKIP }, () => {
  const starts = read(STARTS);
  assert.ok(starts, STARTS);
  assert.deepEqual(tuple(starts, 'START_KEYS'), [...START_KEYS]);
  assert.deepEqual(tuple(starts, 'STOP_KEYS'), [...STOP_KEYS]);
  assert.deepEqual(tuple(starts, 'JOB_STATES'), [...JOB_STATES]);
  assert.deepEqual(tuple(starts, 'JOB_RESULTS'), [...JOB_RESULTS]);
  assert.deepEqual(tuple(starts, 'JOB_REFUSALS'), [...JOB_REFUSALS]);
  assert.equal(value(oauth, 'FOREMAN_SYNC_ROUTE'), ROUTES.sync);
  for (const [py, js] of [['INSTANCE_PATTERN', 'INSTANCE_PATTERN'], ['MACHINE_PATTERN', 'MACHINE_PATTERN'], ['VERSION_MAX', 'VERSION_MAX'], ['AGENTS_MAX', 'AGENTS_MAX'],
    ['FOLDERS_MAX', 'FOLDERS_MAX'], ['FOLDER_LABEL_MAX', 'FOLDER_LABEL_MAX'], ['JOBS_MAX', 'JOBS_MAX'], ['ORDERS_MAX', 'ORDERS_MAX'], ['WAIT_S', 'WAIT_S']]) {
    assert.equal(value(oauth, `FOREMAN_${py}`), WIRE[js], py);
  }
  assert.equal(`/${value(read(CHECKS), 'CLI_KEY_PATTERN')}/`, String(CLI_KEY));
});

test('the wire of the work log is the wire of SRV-5a (§23.5 D)', () => {
  const log = read(path.join(repo, 'apps', 'services', 'gateway', 'gateway', 'routes', 'foreman_log.py'));
  assert.equal(value(oauth, 'FOREMAN_LOG_ROUTE'), ROUTES.log);
  for (const [name, n] of Object.entries(LOG_WIRE)) {
    const own = new RegExp(`^FOREMAN_LOG_${name}(?:[^=\n]*)= *([0-9_* ]+)`, 'm').exec(oauth);
    assert.ok(own, name);
    assert.equal(own[1].split('*').reduce((a, x) => a * Number(x.replace(/[_ ]/g, '')), 1), n, name);
  }
  const kinds = /^StepKind[^=]*= *Literal\[([^\]]*)\]/m.exec(log);
  assert.ok(kinds, 'StepKind is in foreman_log.py');
  assert.deepEqual([...kinds[1].matchAll(/"([^"]*)"/g)].map((x) => x[1]), [...STEP_KINDS]);
  assert.equal(value(log, 'ROWS_PER_START'), WAITING_MAX);
});

test('the wire of an update order is the wire of CLI-3b (§20.6)', () => {
  assert.deepEqual(tuple(oauth, 'UPDATE_CLI_KEYS'), [...UPDATE_CLI_KEYS]);
  assert.deepEqual(tuple(oauth, 'UPDATE_ORDER_KEYS'), [...UPDATE_ORDER_KEYS]);
  const words = tuples(read(path.join(repo, 'apps', 'services', 'gateway', 'gateway', 'routes', 'box_health.py')), 'CLI_UPDATE_WORDS');
  assert.deepEqual(words, Object.fromEntries(Object.entries(UPDATE_WORDS).map(([k, v]) => [k, [...v]])));
  assert.deepEqual(tuples('W: dict[str, tuple[str, ...]] = {\n    "a": (),\n    "b": ("x",\n          "y"),\n}\n', 'W'), { a: [], b: ['x', 'y'] });
  assert.throws(() => tuples('W = {\n    "a": ("x"), "b": OTHER,\n}\n', 'W'), /reads/);
  assert.throws(() => tuples('', 'W'), /is in the Python source/);
});

test('the answer to a runner token is the one of agent_edge (FORGE-7a)', () => {
  const tools = read(path.join(repo, 'apps', 'services', 'agent_edge', 'agent_edge', 'tools.py'));
  assert.ok(tools, 'tools.py is readable');
  const m = /^TEXT_BOX_RUNNER_ONLY = \(\n\s+"([^"]*)"/m.exec(tools);
  assert.ok(m, 'TEXT_BOX_RUNNER_ONLY is in tools.py');
  assert.ok(m[1].startsWith(RUNNER_TEXT));
  const n = /^TEXT_REACH_NOT_YOUR_RUN = \(\n\s+"([^"]*)"/m.exec(tools);
  assert.ok(n && n[1].startsWith(NOT_YOUR_RUN_TEXT), 'the refusal of a report before the claim');
});

test('the pin reads a plain and an annotated assignment, and fails on a missing one', () => {
  const py = 'A = 5\nB: int = 1_000\nC: Final[str] = r"[0-9a-f]{16}"\nD: str = "/x"  # a note\nT: tuple[str, ...] = (\n    "a", "b",\n)\nU = ("c",)\n';
  assert.equal(value(py, 'A'), 5);
  assert.equal(value(py, 'B'), 1000);
  assert.equal(value(py, 'C'), '[0-9a-f]{16}');
  assert.equal(value(py, 'D'), '/x');
  assert.deepEqual(tuple(py, 'T'), ['a', 'b']);
  assert.deepEqual(tuple(py, 'U'), ['c']);
  assert.throws(() => value(py, 'MISSING'), /is in the Python source/);
  assert.throws(() => tuple(null, 'T'), /readable/);
});

test('the copied wire has the shape of section 4.2', () => {
  assert.deepEqual([...START_KEYS], ['start_id', 'run_id', 'task_id', 'project_id', 'agent', 'folder', 'kind']);
  assert.deepEqual([...STOP_KEYS], ['start_id']);
  assert.equal(WIRE.ORDERS_MAX, 16);
  assert.equal(WIRE.JOBS_MAX, 64);
  assert.equal(ROUTES.sync, '/foreman/sync');
});

// ---- The process facts on each system, by injection ----

/** A runner that records each call and answers with `answer`. */
function recorder(answer = { status: 0, stdout: '' }) {
  const calls = [];
  return { calls, run: (cmd, args, opts) => { calls.push({ cmd, args, opts }); return answer; } };
}

test('Windows: the start time comes from PowerShell, with the pid on stdin and no shell', () => {
  const r = recorder({ status: 0, stdout: '133000000000000000' });
  assert.equal(procStart(4242, { platform: 'win32', run: r.run, env: { SystemRoot: 'C:\\Windows' } }), 'win32:133000000000000000');
  assert.equal(r.calls[0].cmd, 'C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\powershell.exe');
  assert.equal(r.calls[0].opts.input, '4242\n');
  assert.equal(r.calls[0].opts.shell, false);
  assert.ok(!r.calls[0].args.join(' ').includes('4242'), 'the pid is not in the script');
  assert.equal(procStart(4242, { platform: 'win32', run: recorder({ status: 1, stdout: '' }).run, env: {} }), null);
});

test('Windows: a polite end is taskkill /T, and the end of the tree is taskkill /T /F', () => {
  const r = recorder();
  politeEnd(77, { platform: 'win32', run: r.run, env: { SystemRoot: 'D:\\Win' } });
  endTree(77, { platform: 'win32', run: r.run, env: { SystemRoot: 'D:\\Win' } });
  assert.deepEqual(r.calls.map((c) => [c.cmd, c.args]), [
    ['D:\\Win\\System32\\taskkill.exe', ['/PID', '77', '/T']],
    ['D:\\Win\\System32\\taskkill.exe', ['/PID', '77', '/T', '/F']],
  ]);
  assert.ok(r.calls.every((c) => c.opts.shell === false));
});

test('Windows: only a clean "False" means an ordinary user, and each other answer refuses', () => {
  const win = (answer) => isAdmin({ platform: 'win32', run: recorder(answer).run, env: { SystemRoot: 'C:\\Windows' } });
  assert.equal(win({ status: 0, stdout: 'False\r\n' }), false);
  assert.equal(win({ status: 0, stdout: 'True\r\n' }), true);
  assert.equal(win({ status: 1, stdout: 'False' }), true, 'another code');
  assert.equal(win({ status: null, stdout: '', error: Object.assign(new Error('x'), { code: 'ETIMEDOUT' }) }), true, 'a timeout');
  assert.equal(win({ status: null, stdout: '', error: Object.assign(new Error('x'), { code: 'ENOENT' }) }), true, 'no PowerShell');
  assert.equal(win({ status: 0, stdout: '' }), true, 'no answer');
  assert.equal(win({ status: 0, stdout: 'Cannot invoke method. Method invocation is supported only on core types in this language mode.' }), true, 'constrained language');
  assert.equal(isAdmin({ platform: 'win32', run: () => { throw new Error('blocked'); }, env: {} }), true, 'a runner that throws');
  const r = recorder({ status: 0, stdout: 'False' });
  isAdmin({ platform: 'win32', run: r.run, env: { SystemRoot: 'C:\\Windows' } });
  assert.equal(r.calls[0].cmd, 'C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\powershell.exe');
  assert.equal(r.calls[0].opts.shell, false);
});

test('Windows: after the child exited, nothing ends a tree by its pid', () => {
  const r = recorder();
  endAfterExit(77, { platform: 'win32', run: r.run, env: {} });
  assert.deepEqual(r.calls, [], 'no taskkill: the pid can belong to another process now');
  const sent = [];
  endAfterExit(77, { platform: 'linux', kill: (pid, sig) => { sent.push([pid, sig]); return true; } });
  assert.deepEqual(sent, [[-77, 'SIGKILL']], 'POSIX: the group id stays reserved while one member lives');
});

test('a start time that could not be read is unknown, never different; macOS matches inside 1 second', () => {
  assert.equal(compareStart(null, 'linux:5'), 'unknown');
  assert.equal(compareStart('linux:5', null), 'unknown');
  assert.equal(compareStart('linux:5', 'linux:5'), 'same');
  assert.equal(compareStart('linux:5', 'linux:6'), 'different');
  assert.equal(compareStart('darwin:Thu Dec 11 10:00:00 2026', 'darwin:Thu Dec 11 10:00:01 2026'), 'same');
  assert.equal(compareStart('darwin:Thu Dec 11 10:00:00 2026', 'darwin:Thu Dec 11 10:00:03 2026'), 'different');
  assert.equal(compareStart('win32:100', 'win32:101'), 'different');
});

test('POSIX: a polite end is SIGTERM to the group, the end of the tree is SIGKILL to the group', () => {
  const sent = [];
  const kill = (pid, sig) => { sent.push([pid, sig]); return true; };
  politeEnd(55, { platform: 'linux', kill });
  endTree(55, { platform: 'darwin', kill });
  assert.deepEqual(sent, [[-55, 'SIGTERM'], [-55, 'SIGKILL']]);
  politeEnd(0, { platform: 'linux', kill });
  endTree(-1, { platform: 'linux', kill });
  assert.equal(sent.length, 2, 'no signal to pid 0 or a negative pid, which name a whole group');
});

test('macOS: the start time comes from ps, and root is an administrator', () => {
  const r = recorder({ status: 0, stdout: 'Thu Dec 11 10:00:00 2026\n' });
  assert.equal(procStart(9, { platform: 'darwin', run: r.run }), 'darwin:Thu Dec 11 10:00:00 2026');
  assert.deepEqual([r.calls[0].cmd, r.calls[0].args], ['/bin/ps', ['-o', 'lstart=', '-p', '9']]);
  assert.equal(isAdmin({ platform: 'darwin', uid: 0 }), true);
  assert.equal(isAdmin({ platform: 'linux', uid: 1000 }), false);
});

test('Linux: the start time is field 22 of /proc/<pid>/stat, also when the name holds spaces and brackets', () => {
  const fields = Array.from({ length: 50 }, (_, i) => String(i + 3));
  const stat = `123 (a (b) c) ${fields.join(' ')}`;
  assert.equal(procStart(123, { platform: 'linux', readFile: () => stat }), 'linux:22');
});

// ---- The stop of the supervisor, by injection (round 2) ----

test('Windows: the stop of a job asks with taskkill /T, ends the tree with /T /F after the polite time, and kills nothing after the exit', () => {
  const r = recorder();
  let now = 1000;
  const st = makeStopper({ politeMs: 20000, platform: 'win32', run: r.run, env: { SystemRoot: 'C:\\Windows' }, mono: () => now });
  assert.equal(st.step({ pid: 9, alive: true }), 'polite');
  now += 19999;
  assert.equal(st.step({ pid: 9, alive: true }), 'wait');
  now += 1;
  assert.equal(st.step({ pid: 9, alive: true }), 'hard');
  assert.equal(st.step({ pid: 9, alive: true }), 'wait', 'the tree ends once');
  st.afterExit({ pid: 9 });
  assert.deepEqual(r.calls.map((c) => c.args), [['/PID', '9', '/T'], ['/PID', '9', '/T', '/F']]);
  // A child that already exited at the deadline gets no taskkill.
  const r2 = recorder();
  let t = 0;
  const st2 = makeStopper({ politeMs: 10, platform: 'win32', run: r2.run, env: {}, mono: () => t });
  st2.step({ pid: 5, alive: true });
  t = 50;
  assert.equal(st2.step({ pid: 5, alive: false }), 'hard');
  assert.deepEqual(r2.calls.map((c) => c.args), [['/PID', '5', '/T']]);
  // A job with no polite time ends at once, as before.
  assert.equal(makeStopper({ politeMs: null }).step({ pid: 5, alive: true }), 'now');
});

test('a wall clock that jumps does not move the end of the polite time', async () => {
  const real = Date.now;
  const sent = [];
  const kill = (pid, sig) => { sent.push(sig); return true; };
  try {
    const st = makeStopper({ politeMs: 5000, platform: 'linux', kill });
    st.step({ pid: 7, alive: true });
    Date.now = () => real() + 10 * 3600 * 1000;
    assert.equal(st.step({ pid: 7, alive: true }), 'wait', 'a jump forward does not shorten it');
    const st2 = makeStopper({ politeMs: 150, platform: 'linux', kill });
    st2.step({ pid: 7, alive: true });
    Date.now = () => real() - 10 * 3600 * 1000;
    await new Promise((r) => setTimeout(r, 250));
    assert.equal(st2.step({ pid: 7, alive: true }), 'hard', 'a jump back does not lengthen it');
  } finally { Date.now = real; }
  assert.deepEqual(sent, ['SIGTERM', 'SIGTERM', 'SIGKILL']);
});

test('the check for an administrator names why it refused', () => {
  const err = (code) => ({ status: null, stdout: '', error: Object.assign(new Error('x'), { code }) });
  const win = (answer) => adminCheck({ platform: 'win32', run: recorder(answer).run, env: {} });
  assert.deepEqual(win({ status: 0, stdout: 'False' }), { admin: false, cause: null });
  assert.equal(win({ status: 0, stdout: 'True' }).cause, 'elevated');
  assert.match(win(err('ETIMEDOUT')).cause, /did not answer in 15 seconds/);
  assert.match(win(err('ENOENT')).cause, /not on this machine/);
  assert.match(win({ status: 0, stdout: 'x' }).cause, /constrained language/);
  assert.match(adminCheck({ platform: 'win32', run: () => { throw new Error('x'); }, env: {} }).cause, /could not start/);
  assert.deepEqual(adminCheck({ platform: 'linux', uid: 0 }), { admin: true, cause: 'root' });
});
