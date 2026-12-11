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
import { ROUTES } from '../src/connection.mjs';
import { compareStart, endAfterExit, endTree, isAdmin, politeEnd, procStart } from '../src/tree.mjs';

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
