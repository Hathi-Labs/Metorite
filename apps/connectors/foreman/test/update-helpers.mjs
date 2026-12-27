// The harness of the updates of Claude Code in `foreman watch` (CLI-2b and CLI-3c): a fake
// Metorite, a fake native Claude Code, and a HOME and a PATH of its own for each case, so no
// case can reach a real `claude`. Each case proves that it left no process.
import assert from 'node:assert/strict';
import crypto from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';
import { forge, ME, MACHINE, newToken, PERSON } from './forge-helpers.mjs';
import { WIN, noneLeft, until } from './helpers.mjs';
import { saveConnection, saveRunner } from '../src/connection.mjs';

const here = path.dirname(fileURLToPath(import.meta.url));
const FAKE = `#!${process.execPath}\n${fs.readFileSync(path.join(here, 'fixtures', 'fake-native-claude.cjs'), 'utf8')}`;
export const DAY = 24 * 3600 * 1000;
export const ORG = '11111111-2222-4333-8444-555555555555';
export const PROJECT = '0aaaaaaa-2222-4333-8444-555555555555';
/** Words and a short false token that only the fake vendor says. Foreman takes a value with a whole token out of the environment. */
export const SAID = 'zq-vendor-words mbt_zqshort';
export const order = (over = {}) => ({ start_id: crypto.randomUUID(), run_id: crypto.randomUUID(), task_id: crypto.randomUUID(), project_id: PROJECT, agent: 'claude', folder: 'Work', kind: 'work', ...over });

/**
 * One case with a fake world. `loop` is `read` or `sync`, `plan` is what the fake Claude Code
 * does, and `kind` is how it was installed. `on` is the daily check, and `agree` is the consent of §20.6.
 */
export const daily = (name, { loop = 'read', plan = {}, kind = 'native', on = true, agree = false, env = {} }, body) => test(name, { timeout: 180000, skip: WIN && 'Foreman updates nothing on Windows.' }, async () => {
  const f = await forge({ extraEnv: { FOREMAN_TEST_MACHINE: '0123456789abcdef0123456789abcdef', FOREMAN_DAILY_LOOK_MS: '200', FOREMAN_POLITE_MS: '1500', ...env } });
  const kept = { ...process.env };
  try {
    const home = path.join(f.root, 'user');
    const bin = path.join(home, 'bin');
    const at = { native: path.join(home, '.local', 'share', 'claude', 'versions', '2.1.0'), npm: path.join(home, 'node_modules', 'claude', 'cli'), unknown: path.join(home, 'opt', 'claude') }[kind];
    fs.mkdirSync(bin, { recursive: true });
    fs.mkdirSync(path.dirname(at), { recursive: true });
    fs.writeFileSync(at, FAKE, { mode: 0o755 });
    fs.symlinkSync(at, path.join(bin, 'claude'));
    const own = { HOME: home, PATH: bin, FAKE_PLAN: JSON.stringify({ said: SAID, ...plan }) };
    Object.assign(f.env, own);
    Object.assign(process.env, own);
    if (loop === 'sync') {
      const runner = newToken();
      f.set({ runnerToken: runner, who: { organization_id: ORG } });
      saveConnection({ token: f.token, email: ME, machine: MACHINE, organizationId: ORG });
      const r = f.run(['allow', f.work, '--project', PROJECT, '--label', 'Work'], { env: PERSON });
      assert.equal(r.code, 0, r.out + r.err);
      saveRunner(runner);
    }
    f.answer = (a = {}) => f.set({ sync: { answer: { start: [], stop: [], wait_s: 5, ...a } } });
    f.answer();
    f.looks = () => f.calls().filter((c) => (loop === 'sync' ? c.path === '/foreman/sync' : c.tool === 'list_agent_runs')).length;
    f.updates = () => f.records().filter((r) => r.args && r.args[0] === 'update');
    /** End each held update (`plan.hold`). */
    f.release = () => fs.writeFileSync(path.join(home, 'go'), '');
    f.jobRuns = () => f.records().filter((r) => r.args && r.args[0] === '-p');
    f.stamp = path.join(f.home, 'daily-update.json');
    f.state = () => f.run(['watch', '--status', '--json']).json.dailyUpdate;
    f.done = (word) => until(() => f.state().result === word, 30000).catch((e) => { throw new Error(`${e.message}: ${word}, ${JSON.stringify(f.state())} ${f.log()} ${f.calls().length} ${JSON.stringify(f.records().map((r) => r.args))}`); });
    /** Move the last attempt back or forward in time. */
    f.move = (ms) => fs.writeFileSync(f.stamp, JSON.stringify({ at: Date.now() + ms, id: 'aaaaaaaa' }));
    if (on) assert.equal(f.run(['config', 'dailyCliUpdate', 'on'], { env: PERSON }).code, 0);
    if (agree) assert.equal(f.run(['config', 'cliUpdates', 'on'], { env: PERSON }).code, 0);
    await body(f);
  } finally {
    f.release?.(); // a case that failed leaves no held update
    for (const k of Object.keys(process.env)) if (!(k in kept)) delete process.env[k];
    Object.assign(process.env, kept);
    await f.cleanup();
    await noneLeft(f.root);
  }
});
