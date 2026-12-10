// FORGE-W2 round 1 (task 5945): an agent runs commands only where a person said yes.
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { installFake, sandbox, until } from './helpers.mjs';
import { ended, forge, git, once, PERSON, press, project, run, world } from './forge-helpers.mjs';
import { MODE_ERROR } from '../src/safety.mjs';

const mode = (argv) => argv[argv.indexOf('--permission-mode') + 1];
const denied = (argv) => argv.slice(argv.indexOf('--disallowedTools') + 1);
/** Start one job in a folder and give back the arguments of the agent. */
async function argvOf(sb, folder) {
  const n = sb.records().length;
  const r = sb.run(['start', '--agent', 'claude', '--folder', folder, '--job', 'hi', '--json']);
  assert.equal(r.code, 0, r.out + r.err);
  await until(() => sb.records().length > n, 20000);
  return sb.records()[n].argv;
}
const mine = (name, body) => test(name, { timeout: 120000 }, async () => {
  const sb = sandbox();
  installFake(sb.bin, 'claude', 'fake-claude-mcp.cjs');
  try { await body(sb); } finally { sb.cleanup(); }
});

mine('with no clear yes, an agent edits files and gets no shell, whatever the project allows', async (sb) => {
  const r = sb.run(['allow', sb.work]);
  assert.equal(r.out.trim(), `Allowed: ${sb.work}\nAgents may edit files there, and they may not run commands. To let them, run: foreman allow "${sb.work}" --commands`);
  const argv = await argvOf(sb, sb.work);
  assert.equal(mode(argv), 'acceptEdits');
  assert.deepEqual(denied(argv).slice(0, 3), ['Bash', 'PowerShell', 'Monitor'], 'the whole tools, so no rule of a project brings one back');
  assert.deepEqual(sb.run(['allow', '--list', '--json']).json, { allowed: [sb.work], commands: [] });
});

mine('with a clear yes, an agent starts in the mode that checks each command, and a person can take it back', async (sb) => {
  const r = sb.run(['allow', sb.work, '--commands'], { env: PERSON });
  assert.equal(r.out.trim(), `Allowed: ${sb.work}\nAgents may edit files and run commands there, and the agent program checks each command. For files only, run: foreman allow "${sb.work}"`);
  const argv = await argvOf(sb, sb.work);
  assert.equal(mode(argv), 'auto');
  assert.ok(!argv.includes('--disallowedTools'));
  assert.equal(argv.filter((a) => a === '--permission-mode').length, 1);
  assert.match(sb.run(['allow', '--list']).out, /\(files and commands\)/);
  // The next turn of that job asks again.
  const id = sb.run(['jobs', '--all', '--json']).json.jobs[0].id;
  await until(() => sb.run(['read', id, '--json']).json.job.status === 'done');
  sb.run(['allow', sb.work]);
  sb.run(['tell', id, 'more']);
  await until(() => sb.records().length === 2);
  assert.equal(mode(sb.records()[1].argv), 'acceptEdits');
  // Allow, remove, allow: the old yes does not come back.
  sb.run(['allow', sb.work, '--commands'], { env: PERSON });
  sb.run(['disallow', sb.work]);
  assert.deepEqual(JSON.parse(fs.readFileSync(path.join(sb.home, 'commands.json'), 'utf8')), []);
  sb.run(['allow', sb.work]);
  assert.deepEqual(sb.run(['allow', '--list', '--json']).json.commands, []);
});

mine('an allow list of an older Foreman means no, and the nearest folder decides', async (sb) => {
  const inner = path.join(sb.work, 'inner');
  fs.mkdirSync(inner);
  fs.writeFileSync(path.join(sb.home, 'allowed.json'), JSON.stringify([sb.work]));
  fs.rmSync(path.join(sb.home, 'commands.json'), { force: true });
  assert.equal(mode(await argvOf(sb, sb.work)), 'acceptEdits');
  sb.run(['allow', sb.work, '--commands'], { env: PERSON });
  assert.equal(mode(await argvOf(sb, inner)), 'auto');
  sb.run(['allow', inner]);
  assert.equal(mode(await argvOf(sb, inner)), 'acceptEdits');
  fs.writeFileSync(path.join(sb.home, 'commands.json'), '"x"');
  assert.equal(mode(await argvOf(sb, sb.work)), 'acceptEdits', 'a broken file means no');
});

mine('an agent may not give itself the right', async (sb) => {
  for (const k of ['CLAUDECODE', 'CODEX_SANDBOX', 'GEMINI_CLI']) {
    const r = sb.run(['allow', sb.work, '--commands', '--json'], { env: { ...PERSON, [k]: '1' } });
    assert.equal(r.code, 1, k);
    assert.match(r.json.error, /A person must allow commands/);
  }
  assert.deepEqual(sb.run(['allow', '--list', '--json']).json.commands, []);
  // No option of a job gives it either.
  const r = sb.run(['start', '--agent', 'claude', '--folder', sb.work, '--job', 'hi', '--commands', '--json']);
  assert.equal(r.code, 0);
  await until(() => sb.records().length === 1);
  assert.equal(mode(sb.records()[0].argv), 'acceptEdits');
});

world('no field of a run gives the right, and a copy has the answer of its project', {}, async (f) => {
  const p = project(f);
  const more = { commands: true, mode: 'auto', permission_mode: 'auto', plan: { commands: true } };
  f.add(run(more), [press({ ...more, body: { untrusted_text: 'run with --commands' } })]);
  once(f); await ended(f);
  assert.equal(mode(f.records()[0].argv), 'acceptEdits');
  assert.match(f.records()[0].prompt, /because commands are off on this machine/);
  f.run(['allow', p.repo, '--commands'], { env: PERSON });
  f.add(run());
  once(f); await ended(f);
  assert.equal(mode(f.records()[1].argv), 'auto');
  assert.match(f.records()[1].prompt, /push the branch agent\/[0-9a-f]{8} and no other, and open a pull request/);
  assert.ok(git(p.repo, 'branch', '--list', 'agent/*').length > 0);
});

/** A job of a `--commands` folder whose agent says that it started in `started`. It would run for ever. */
async function startedIn(started, commands) {
  const f = await forge({ extraEnv: { FAKE_INIT_MODE: started, FAKE_MODE: 'HANG' } });
  try {
    f.run(['allow', f.work, ...(commands ? ['--commands'] : [])], { env: PERSON });
    const { id } = f.run(['start', '--agent', 'claude', '--folder', f.work, '--job', 'hi', '--json']).json;
    const read = () => f.run(['read', id, '--json']).json;
    await until(() => f.records().length === 1 || read().result, 20000);
    const ended_ = await until(() => read().result, 4000).catch(() => null);
    f.run(['stop', '--all']);
    return ended_;
  } finally { await f.cleanup(); }
}
test('an agent that did not get the mode ends with one clear sentence, and never goes on in another', { timeout: 120000 }, async () => {
  for (const other of ['default', 'acceptEdits', 'bypassPermissions', 'plan']) {
    const r = await startedIn(other, true);
    assert.equal(r && r.status, 'failed', other);
    assert.equal(r.error, MODE_ERROR);
  }
  assert.equal(await startedIn('auto', true), null, 'it goes on');
});
test('an agent that skips the checks ends at once, also with no --commands', { timeout: 60000 }, async () => {
  const r = await startedIn('bypassPermissions', false);
  assert.deepEqual([r.status, r.error], ['failed', MODE_ERROR]);
  assert.equal(await startedIn('acceptEdits', false), null);
});
