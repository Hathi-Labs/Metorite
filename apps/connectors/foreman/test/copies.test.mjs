// FORGE-W2 round 1 (task 5945): one copy of the project for each task.
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import net from 'node:net';
import path from 'node:path';
import { until, WIN } from './helpers.mjs';
import { answered, asks, ended, forge, git, once, project, run, world } from './forge-helpers.mjs';
import { copyFor } from '../src/worktree.mjs';

const real = (p) => fs.realpathSync.native(p);

world('each task gets its own copy on its own branch, and the project of the person is not touched', { extraEnv: { FAKE_MODE: 'HANG' } }, async (f) => {
  const p = project(f);
  // A hook of the project must not run when Foreman makes the copy.
  fs.writeFileSync(path.join(p.repo, '.git', 'hooks', 'post-checkout'), `#!/bin/sh\necho ran > "${f.root.replaceAll('\\', '/')}/hook-ran"\n`, { mode: 0o755 });
  const a = f.add(run()); const b = f.add(run());
  assert.equal(once(f).json.started.length, 2, 'two tasks at one time');
  await until(() => f.records().length === 2, 30000);
  for (const r of [a, b]) {
    const id8 = r.task_id.slice(0, 8);
    const rec = f.records().find((x) => x.prompt.includes(r.id));
    assert.equal(real(rec.cwd), real(p.copy(r)));
    assert.ok(rec.prompt.includes(`You are in your own copy of the project, on branch agent/${id8}. `));
    assert.equal(git(p.copy(r), 'rev-parse', '--abbrev-ref', 'HEAD'), `agent/${id8}`);
    assert.equal(git(p.copy(r), 'rev-parse', 'HEAD'), p.started, 'it starts at the main branch of origin');
    assert.throws(() => git(p.copy(r), 'rev-parse', '--abbrev-ref', '@{upstream}'), 'a plain push has no branch to go to');
  }
  assert.equal(git(p.repo, 'rev-parse', '--abbrev-ref', 'HEAD'), 'mine');
  assert.equal(fs.readFileSync(path.join(p.repo, 'a.txt'), 'utf8'), 'not saved\n');
  assert.ok(!fs.existsSync(path.join(f.root, 'hook-ran')));
  assert.match(f.run(['watch', '--status']).out, /\nCopies of projects: 2\./);
  f.run(['stop', '--all']);
});

world('an answer goes on in the copy of the earlier session', {}, async (f) => {
  f.set({ noClaim: true });
  const p = project(f);
  const r = f.add(run());
  once(f); await ended(f);
  fs.writeFileSync(path.join(p.copy(r), 'work.txt'), 'half done');
  f.set({ runs: [{ ...answered(), id: r.id, task_id: r.task_id }] });
  assert.equal(once(f).json.started.length, 1);
  await until(() => f.records().length === 2, 30000);
  assert.equal(real(f.records()[1].cwd), real(p.copy(r)));
  assert.equal(fs.readFileSync(path.join(p.copy(r), 'work.txt'), 'utf8'), 'half done');
  assert.equal(git(p.repo, 'worktree', 'list').split('\n').length, 2);
});

world('a link or a strange folder in the place of a copy is refused', {}, async (f) => {
  const p = project(f);
  const outside = path.join(f.root, 'outside');
  fs.mkdirSync(outside);
  const base = path.join(f.root, 'code', 'proj-agents');
  const refused = (re) => {
    assert.deepEqual(once(f).json.started, []);
    assert.match(f.log(), re);
    assert.equal(asks(f).length, 0);
    assert.deepEqual(fs.readdirSync(outside), []);
  };
  const a = f.add(run());
  fs.symlinkSync(outside, base, 'junction'); // the folder of the copies is a link
  refused(/is a link or a file, and Foreman needs a folder there/);
  fs.unlinkSync(base); fs.mkdirSync(base);
  f.set({ runs: [] });
  const b = f.add(run());
  fs.symlinkSync(outside, p.copy(b), 'junction'); // the copy is a link
  refused(new RegExp(`Run ${b.id} did not start\\. .*is a link or a file`));
  f.set({ runs: [] });
  const c = f.add(run());
  fs.mkdirSync(p.copy(c)); // a folder that Foreman did not make
  refused(new RegExp(`Run ${c.id} did not start\\. Foreman did not make the folder`));
  f.set({ runs: [a] });
  assert.equal(once(f).json.started.length, 1, 'the press was free');
});

world('a copy that a link replaced is no place for a job', {}, async (f) => {
  const p = project(f);
  const r = f.add(run());
  once(f); await ended(f);
  const job = asks(f)[0].id;
  const outside = path.join(f.root, 'outside');
  fs.mkdirSync(outside);
  fs.renameSync(p.copy(r), path.join(f.root, 'moved'));
  fs.symlinkSync(outside, p.copy(r), 'junction');
  assert.match(f.run(['tell', job, 'go on', '--json']).json.error, /not allowed/);
  fs.unlinkSync(p.copy(r));
});

world('a copy is the only place outside the list, and only while its project is allowed', {}, async (f) => {
  const p = project(f);
  const r = f.add(run());
  once(f); await ended(f);
  const start = (folder) => f.run(['start', '--agent', 'claude', '--folder', folder, '--job', 'hi', '--json']);
  assert.equal(start(p.copy(r)).code, 0);
  const other = path.join(f.root, 'code', 'proj-agents', '00000000');
  fs.mkdirSync(other);
  for (const bad of [other, path.dirname(other), path.join(f.root, 'code')]) assert.match(start(bad).json.error, /not allowed/);
  f.run(['disallow', p.repo]);
  assert.match(start(p.copy(r)).json.error, /not allowed/);
});

world('with no origin, the copy starts where the project is', {}, async (f) => {
  const p = project(f, { origin: false });
  const r = f.add(run());
  assert.equal(once(f).json.started.length, 1, f.log());
  assert.equal(git(p.copy(r), 'rev-parse', 'HEAD'), git(p.repo, 'rev-parse', 'mine'));
});

test('an origin that takes the call and never answers does not hold up a start', { timeout: 120000 }, async () => {
  // A port that takes a call. Nothing here ever answers it.
  const silent = net.createServer((s) => s.on('error', () => {})); // git ends in the middle of the call
  await new Promise((r) => silent.listen(0, '127.0.0.1', r));
  const f = await forge({ extraEnv: { FOREMAN_FETCH_MS: '2000' } });
  try {
    const p = project(f);
    git(p.repo, 'remote', 'set-url', 'origin', `http://127.0.0.1:${silent.address().port}/x.git`);
    const r = f.add(run());
    const at = Date.now();
    const w = f.start(['watch', '--once', '--json']);
    await w.ended;
    const ms = Date.now() - at;
    assert.equal(JSON.parse(w.out).started.length, 1, w.out + f.log());
    assert.ok(ms > 2000 && ms < 19000, `${ms} ms`);
    assert.equal(f.log().match(/Git got no answer from the origin of the project in time/g).length, 1);
    assert.equal(git(p.copy(r), 'rev-parse', 'HEAD'), p.started);
  } finally { await f.cleanup(); silent.close(); }
});

world('a folder below a git project is refused, and the answer names the project', {}, async (f) => {
  const p = project(f);
  const sub = path.join(p.repo, 'apps', 'x');
  fs.mkdirSync(sub, { recursive: true });
  const says = `Run foreman allow "${p.repo}", because "${sub}" is a part of that git project.`;
  assert.equal(f.run(['allow', sub, '--json']).json.error, says);
  f.add(run());
  // The project is allowed, and the watcher may not work in a part of it either.
  assert.equal(f.run(['watch', '--once', '--folder', sub, '--json']).json.error, says);
  // An older Foreman allowed the part.
  fs.writeFileSync(path.join(f.home, 'allowed.json'), JSON.stringify([sub]));
  assert.equal(once(f).json.error, says);
  assert.equal(asks(f).length, 0);
  // A git project inside another one is a project.
  git(sub, 'init', '-q', '-b', 'main');
  assert.equal(f.run(['allow', sub]).code, 0);
});

world('a copy that a person removed comes back with the work of its branch', {}, async (f) => {
  const p = project(f);
  const r = f.add(run());
  once(f); await ended(f);
  fs.writeFileSync(path.join(p.copy(r), 'c.txt'), 'x');
  git(p.copy(r), 'add', '.'); git(p.copy(r), 'commit', '-q', '-m', 'work');
  const work = git(p.copy(r), 'rev-parse', 'HEAD');
  git(p.repo, 'worktree', 'remove', p.copy(r));
  f.set({ runs: [{ ...answered(), id: r.id, task_id: r.task_id }], activities: f.state.activities });
  assert.equal(once(f).json.started.length, 1, f.log());
  assert.equal(git(p.copy(r), 'rev-parse', 'HEAD'), work);
});

world('a copy with a live job is not used a second time', {}, async (f) => {
  const p = project(f);
  f.set({ noClaim: true });
  const r = f.add(run());
  once(f); await ended(f);
  const j = f.run(['start', '--agent', 'claude', '--folder', p.copy(r), '--job', 'hi', '--json'], { env: { FAKE_MODE: 'HANG' } });
  assert.equal(j.code, 0, j.out);
  f.set({ runs: [{ ...answered(), id: r.id, task_id: r.task_id }] });
  assert.deepEqual(once(f).json.started, []);
  f.run(['stop', '--all']);
  assert.equal(once(f).json.started.length, 1);
});

world('a setting moves the copies, and it may not point at the files of Foreman', {}, async (f) => {
  const p = project(f);
  const place = path.join(f.root, 'w');
  fs.mkdirSync(place);
  assert.equal(f.run(['config', 'agentsFolder', place]).code, 0);
  const r = f.add(run());
  assert.equal(once(f).json.started.length, 1);
  assert.ok(fs.existsSync(path.join(place, 'proj-agents', r.task_id.slice(0, 8), 'a.txt')));
  for (const bad of [f.home, f.root, path.join(f.root, 'no-such')]) assert.equal(f.run(['config', 'agentsFolder', bad]).code, 1);
  f.run(['config', 'agentsFolder', p.repo]); // inside the project itself
  f.add(run());
  assert.deepEqual(once(f).json.started, []);
  assert.match(f.log(), /need a folder outside it/);
  assert.equal(f.run(['config', 'agentsFolder', 'default']).code, 0);
  assert.match(f.run(['config']).out, /agentsFolder null/);
});

world('a folder that is no git project holds one job at a time', {}, async (f) => {
  const j = f.run(['start', '--agent', 'claude', '--folder', f.work, '--job', 'hi', '--json'], { env: { FAKE_MODE: 'HANG' } });
  f.add(run());
  assert.deepEqual(once(f).json.started, []);
  assert.match(f.log(), /the folder is no git project, so the next one waits/);
  f.run(['stop', j.json.id]);
  assert.equal(once(f).json.started.length, 1);
});

test('the path and the branch come from the id of the task only', async () => {
  for (const bad of ['', '../../../../../../../../../../x', '0123abcd', 'ZZZZZZZZ-0000-0000-0000-000000000000', '0123abcd-0000-0000-0000-000000000000\n--x']) {
    await assert.rejects(copyFor('/no/such', bad), /The task id is not valid/);
  }
});

test('Foreman never deletes a copy, and git gets no shell', () => {
  const src = fs.readFileSync(new URL('../src/worktree.mjs', import.meta.url), 'utf8');
  const args = src.match(/\[[^\]]*'worktree'[^\]]*\]/g);
  assert.ok(args.length >= 3);
  for (const a of args) assert.match(a, /^\['worktree', '(add|list)'/);
  assert.ok(!/rmSync|rmdir|unlink|'prune'|'remove'|'reset'|'clean'|--force|shell: true/.test(src));
  assert.ok(src.includes('shell: false'));
  assert.ok(WIN ? src.includes('core.longpaths=true') : true);
});
