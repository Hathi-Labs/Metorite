// Helpers for the tests of `connect` and `watch`: a fake Metorite in its own
// process, a saved connection, and the CLI started with no wait.
import crypto from 'node:crypto';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { execFileSync, spawn } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import test from 'node:test';
import { FOREMAN, installFake, plainFiles, sandbox, until } from './helpers.mjs';

const here = path.dirname(fileURLToPath(import.meta.url));
export const ME = 'me@example.invalid';
export const MACHINE = 'My PC';
export const newToken = () => `mbt_${crypto.randomBytes(32).toString('base64url')}`;
const lines = (file) => { try { return fs.readFileSync(file, 'utf8').trim().split('\n').filter(Boolean).map((l) => JSON.parse(l)); } catch { return []; } };

/** A run that waits, as list_agent_runs shows it. */
export function run(over = {}) {
  return {
    id: crypto.randomUUID(), task_id: crypto.randomUUID(), status: 'created', state: 'queued', needs_agent: 'queued', member: ME,
    box: { untrusted_text: MACHINE }, stranded: null, last_activity_at: new Date().toISOString(), agent_label: null, agent_host: null, ...over,
  };
}
export const answered = (over = {}) => run({ status: 'in_progress', state: 'answered', needs_agent: 'answered', last_activity_at: new Date(Date.now() - 10 * 60000).toISOString(), ...over });
export const press = (over = {}) => ({ id: crypto.randomUUID(), seq: 1, type: 'prompt', author: 'person', member: ME, steers: null, body: { untrusted_text: 'Please do it' }, in_reply_to: null, ...over });

/** The runs that must start nothing. Each one is a press, or an answer, with one thing wrong. */
export const REFUSED = {
  'a run of another member': () => run({ member: 'other@example.invalid' }),
  'a member that is not plain text': () => run({ member: { untrusted_text: ME } }),
  'a run that names another machine': () => run({ box: { untrusted_text: 'Other PC' } }),
  'a run whose machine differs in one letter': () => run({ box: { untrusted_text: 'My pc' } }),
  'a run that names no machine': () => run({ box: null }),
  'a run with an empty machine': () => run({ box: { untrusted_text: ' ' } }),
  'a run whose host, and not its machine, is this one': () => run({ box: null, agent_host: { untrusted_text: MACHINE }, agent_label: { untrusted_text: MACHINE } }),
  'a run that stops (state)': () => run({ state: 'stopping' }),
  'a run that stops (status)': () => run({ status: 'stopping' }),
  'a run that stops (needs_agent)': () => run({ needs_agent: 'stopping' }),
  'an answer on a run that stops': () => answered({ state: 'stopping' }),
  'a stranded press': () => run({ stranded: { reason: 'agent_quiet' } }),
  'an answer on a run whose agent went quiet': () => answered({ stranded: { reason: 'agent_quiet' } }),
  'a run whose agent went quiet': () => answered({ needs_agent: 'stranded', state: 'stale', stranded: { reason: 'agent_quiet', idle_minutes: 200, note: 'x' } }),
  'a stranded run with no reason': () => answered({ needs_agent: 'stranded', stranded: null }),
  'an unread answer that is one minute old': () => answered({ stranded: { reason: 'answer_unread' }, last_activity_at: new Date(Date.now() - 60000).toISOString() }),
  'a run that an agent wrote on': () => run({ status: 'in_progress', state: 'active' }),
  'a run that waits for nothing': () => run({ needs_agent: null }),
  'a run id that is a path': () => run({ id: '../../../evil' }),
  'a run id that is a flag': () => run({ id: '--yolo' }),
  'a run id with more text': () => run({ id: `${crypto.randomUUID()}\n--yolo` }),
  'a run id that is an object': () => run({ id: { untrusted_text: crypto.randomUUID() } }),
  'a task id that is not a UUID': () => run({ task_id: 'x; rm -rf /' }),
  'an answer that is one minute old': () => answered({ last_activity_at: new Date(Date.now() - 60000).toISOString() }),
  'an answer with no time': () => answered({ last_activity_at: null }),
};

/** A sandbox with a fake Metorite, a fake claude that uses it, and (unless `connected` is false) a saved token. */
export async function forge({ connected = true, extraEnv = {} } = {}) {
  const far = fs.mkdtempSync(path.join(os.tmpdir(), 'foreman-server-')); // outside the sandbox, because it holds the token
  const stateFile = path.join(far, 'state.json');
  const callsFile = path.join(far, 'calls.jsonl');
  const token = newToken();
  const state = { token, runs: [], activities: {} };
  const set = (patch) => {
    Object.assign(state, patch);
    const tmp = `${stateFile}.tmp`;
    fs.writeFileSync(tmp, JSON.stringify(state));
    for (let i = 0; ; i++) { try { fs.renameSync(tmp, stateFile); return; } catch (e) { if (i > 40) throw e; Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, 25); } }
  };
  set({});
  const server = spawn(process.execPath, [path.join(here, 'fixtures', 'fake-metorite.mjs'), stateFile, callsFile], { stdio: ['pipe', 'pipe', 'inherit'], windowsHide: true });
  const port = await new Promise((resolve, reject) => { server.stdout.once('data', (d) => resolve(Number(d))); server.once('exit', () => reject(new Error('the fake server ended'))); });
  const env = { FOREMAN_METORITE_URL: `http://127.0.0.1:${port}/mcp`, FOREMAN_TEST_FREE_MB: '999999', FOREMAN_TICK_MS: '300', ...extraEnv };
  const sb = sandbox({ extraEnv: env });
  installFake(sb.bin, 'claude', 'fake-claude-mcp.cjs');
  // Modules that the test imports read the environment of this process.
  Object.assign(process.env, { FOREMAN_HOME: sb.home, FOREMAN_TEST: '1', FOREMAN_METORITE_URL: env.FOREMAN_METORITE_URL });
  const children = [];
  const f = {
    ...sb, token, state, set, port,
    /** Show one waiting run and its press. */
    add(r, activities = [press()]) { set({ runs: [...state.runs, r], activities: { ...state.activities, [r.id]: activities } }); return r; },
    calls: () => lines(callsFile),
    jobs: () => sb.run(['jobs', '--all', '--json']).json.jobs,
    /** Start the CLI and do not wait. `group` gives it a process group of its own, so a test can send Ctrl+C as a terminal does. */
    start(args, o = {}) {
      const c = spawn(process.execPath, [FOREMAN, ...args], { env: { ...sb.env, ...(o.env || {}) }, stdio: ['ignore', 'pipe', 'pipe'], windowsHide: true, detached: o.group === true });
      const p = { child: c, out: '', code: null, ended: null };
      c.stdout.on('data', (d) => { p.out += d; });
      c.stderr.on('data', (d) => { p.out += d; });
      p.ended = new Promise((r) => c.once('exit', (code) => { p.code = code; r(code); }));
      children.push(p);
      return p;
    },
    log: () => { try { return fs.readFileSync(path.join(sb.home, 'watch', 'watch.log'), 'utf8'); } catch { return ''; } },
    server,
    async cleanup() {
      for (const p of children) if (p.code === null) { p.child.kill(); await p.ended; }
      server.kill();
      sb.cleanup();
      fs.rmSync(far, { recursive: true, force: true, maxRetries: 5, retryDelay: 100 });
    },
  };
  if (connected) {
    const { saveConnection } = await import('../src/connection.mjs');
    saveConnection({ token, email: ME, machine: MACHINE });
  }
  return f;
}

/** Git for a test: no settings of this machine, and no question. @param {string} cwd @param {string[]} args */
export function git(cwd, ...args) {
  const env = Object.fromEntries(Object.entries(process.env).filter(([k]) => !/^GIT_/i.test(k)));
  return execFileSync('git', ['-c', 'user.name=T', '-c', 'user.email=t@example.invalid', '-c', 'commit.gpgsign=false', ...args], { cwd, env: { ...env, GIT_CONFIG_NOSYSTEM: '1' }, encoding: 'utf8', stdio: ['ignore', 'pipe', 'pipe'], windowsHide: true }).trim();
}

/** A git project with an `origin`, allowed in this sandbox as its only folder. The person has work in it that is not saved. */
export function project(f, { commands = false, origin = true } = {}) {
  const code = path.join(f.root, 'code');
  const repo = path.join(code, 'proj');
  fs.mkdirSync(repo, { recursive: true });
  git(repo, 'init', '-q', '-b', 'main');
  fs.writeFileSync(path.join(repo, 'a.txt'), 'one\n');
  git(repo, 'add', '.'); git(repo, 'commit', '-q', '-m', 'one');
  if (origin) {
    git(f.root, 'clone', '-q', '--bare', repo, path.join(f.root, 'origin.git'));
    git(repo, 'remote', 'add', 'origin', path.join(f.root, 'origin.git'));
    git(repo, 'fetch', '-q', 'origin'); git(repo, 'remote', 'set-head', 'origin', 'main');
  }
  const started = git(repo, 'rev-parse', 'HEAD');
  git(repo, 'switch', '-q', '-c', 'mine');
  fs.writeFileSync(path.join(repo, 'b.txt'), 'mine\n');
  git(repo, 'add', '.'); git(repo, 'commit', '-q', '-m', 'mine');
  fs.writeFileSync(path.join(repo, 'a.txt'), 'not saved\n');
  f.run(['disallow', f.work]);
  const r = f.run(['allow', repo, ...(commands ? ['--commands'] : [])], { env: PERSON });
  if (r.code !== 0) throw new Error(r.out + r.err);
  return { repo, started, copy: (run) => path.join(code, 'proj-agents', run.task_id.slice(0, 8)) };
}
/** The environment of a person's own terminal. */
export const PERSON = { CLAUDECODE: '', CODEX_SANDBOX: '', CODEX_THREAD_ID: '', GEMINI_CLI: '' };

/** Every file below a folder that holds `text`. An empty answer is a proof, so a search of nothing and a file that does not open are errors. */
export function filesWith(root, text) {
  const hits = [];
  let read = 0;
  for (const name of plainFiles(root)) {
    let buf;
    try { buf = fs.readFileSync(path.join(root, name)); } catch (e) { if (e.code === 'ENOENT') continue; throw e; } // it went away
    read += 1;
    if (buf.includes(text)) hits.push(name);
  }
  if (!read) throw new Error(`The search found no file below ${root}.`);
  return hits;
}

/** The jobs that a watcher started in a sandbox. */
export const asks = (f) => f.jobs().filter((j) => /^ask-/.test(j.name || ''));
/** Wait until each of them is done. */
export const ended = (f) => until(() => asks(f).every((j) => j.status === 'done'), 60000);
export const once = (f, o) => f.run(['watch', '--once', '--json'], o);
/** One test with one fake world. */
export const world = (name, options, body) => test(name, { timeout: 180000 }, async () => {
  const f = await forge(options);
  try { await body(f); } finally { await f.cleanup(); }
});
