// FORGE-W2 (task 5945): no agent works where Foreman keeps its private files.
// The token of this machine is there, so a job must not be able to have it as its own folder.
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { sandbox, until, WIN } from './helpers.mjs';
import { asks, once, run, world } from './forge-helpers.mjs';
import { overlaps } from '../src/safety.mjs';

const REFUSED = /^Choose a project folder that does not hold ".*" and is not inside it, because Foreman keeps its private files there\.$/;

/** Each folder that overlaps the Foreman home of a sandbox. */
function overlapping(sb, outside) {
  fs.mkdirSync(path.join(sb.home, 'jobs'), { recursive: true });
  const link = (name, target) => { const l = path.join(outside, name); fs.symlinkSync(target, l, 'junction'); return l; };
  const out = {
    'the Foreman home': sb.home,
    'a parent of it': sb.root,
    'the root of the disk': path.parse(sb.root).root,
    'a folder inside it': path.join(sb.home, 'jobs'),
    'a path with ..': path.join(sb.work, '..', 'home'),
    'a link to it': link('to-home', sb.home),
    'a link to its parent': link('to-parent', sb.root),
    'a link to a folder inside it': link('to-jobs', path.join(sb.home, 'jobs')),
  };
  if (WIN) Object.assign(out, { 'its parent in capitals': sb.root.toUpperCase(), 'itself in small letters': sb.home.toLowerCase() });
  return out;
}
const withOutside = (fn) => {
  const sb = sandbox();
  const outside = fs.mkdtempSync(path.join(path.dirname(sb.root), 'foreman-out-'));
  try { return fn(sb, outside); } finally {
    for (const n of fs.readdirSync(outside)) { const p = path.join(outside, n); if (fs.lstatSync(p).isSymbolicLink()) fs.unlinkSync(p); }
    fs.rmSync(outside, { recursive: true, force: true });
    sb.cleanup();
  }
};
/** What an older Foreman could have saved. */
const allowedBefore = (sb, ...list) => fs.writeFileSync(path.join(sb.home, 'allowed.json'), JSON.stringify(list));
const start = (sb, folder) => sb.run(['start', '--agent', 'claude', '--folder', folder, '--job', 'hi', '--json']);

test('allow refuses each folder that holds the Foreman home or lies inside it', () => withOutside((sb, outside) => {
  for (const [name, folder] of Object.entries(overlapping(sb, outside))) {
    const r = sb.run(['allow', folder, '--json']);
    assert.equal(r.code, 1, name);
    assert.match(r.json.error, REFUSED, name);
  }
  assert.deepEqual(sb.run(['allow', '--list', '--json']).json.allowed, [sb.work], 'the list did not change');
}));

test('start refuses each of them too, when an older Foreman allowed it', () => withOutside((sb, outside) => {
  for (const [name, folder] of Object.entries(overlapping(sb, outside))) {
    allowedBefore(sb, fs.realpathSync.native(folder), path.parse(sb.root).root);
    const r = start(sb, folder);
    assert.equal(r.code, 1, name);
    assert.match(r.json.error, REFUSED, name);
  }
  assert.equal(sb.run(['jobs', '--all', '--json']).json.jobs.length, 0);
}));

test('no agent works in the folder of the program: allow, start and the copies refuse it', () => withOutside((sb, outside) => {
  const src = path.dirname(fileURLToPath(new URL('../src/watch.mjs', import.meta.url)));
  const program = path.dirname(src);
  const link = path.join(outside, 'to-program');
  fs.symlinkSync(program, link, 'junction');
  for (const folder of [program, src, path.dirname(program), path.dirname(path.dirname(program)), link]) {
    const said = /^Choose a project folder that does not hold ".*" and is not inside it, because the program of Foreman runs from there\. Its README says how to install it in its own place\.$/;
    assert.match(sb.run(['allow', folder, '--json']).json.error, said, folder);
    allowedBefore(sb, fs.realpathSync.native(folder), path.parse(program).root);
    assert.match(start(sb, folder).json.error, said, folder);
    assert.match(sb.run(['config', 'agentsFolder', folder, '--json']).json.error, said, folder);
  }
  // A project below a folder that an older Foreman allowed, which holds the program.
  const other = path.join(outside, 'other');
  fs.mkdirSync(other);
  allowedBefore(sb, path.parse(program).root);
  if (path.parse(other).root === path.parse(program).root) assert.match(start(sb, other).json.error, /^Run foreman disallow/);
}));

test('a normal project folder works, also one whose name starts like the Foreman home', () => withOutside((sb) => {
  const twin = path.join(sb.root, 'home2');
  fs.mkdirSync(twin);
  assert.equal(sb.run(['allow', twin, '--json']).code, 0);
  assert.equal(start(sb, twin).code, 0);
  assert.equal(start(sb, sb.work).code, 0);
}));

test('a project folder below a parent that an older Foreman allowed: start and tell say what to run', async () => {
  const sb = sandbox();
  try {
    const { id } = start(sb, sb.work).json;
    await until(() => sb.run(['read', id, '--json']).json.job.status === 'done');
    allowedBefore(sb, sb.root);
    const says = `Run foreman disallow "${sb.root}" and then foreman allow "${sb.work}", because "${sb.root}" holds the files of Foreman.`;
    assert.equal(start(sb, sb.work).json.error, says);
    assert.equal(sb.run(['tell', id, 'more', '--json']).json.error, says);
    allowedBefore(sb, sb.root, sb.work);
    assert.equal(start(sb, sb.work).code, 0, 'the good folder counts');
  } finally { sb.cleanup(); }
});

test('the compare works in both directions, and on Windows it ignores the case', () => {
  const p = (...x) => path.join(WIN ? 'C:\\' : '/', ...x);
  assert.equal(overlaps(p('a'), p('a', 'b')), true);
  assert.equal(overlaps(p('a', 'b'), p('a')), true);
  assert.equal(overlaps(p('a'), p('a')), true);
  assert.equal(overlaps(p('a'), p('ab')), false);
  assert.equal(overlaps(p('a', 'b'), p('a', 'c')), false);
  assert.equal(overlaps(p('A'), p('a', 'b')), WIN);
});

test('a Foreman home behind a link is found', () => withOutside((sb, outside) => {
  const link = path.join(outside, 'state');
  fs.symlinkSync(sb.home, link, 'junction');
  const env = { FOREMAN_HOME: link };
  assert.match(sb.run(['allow', sb.home, '--json'], { env }).json.error, REFUSED);
  assert.match(sb.run(['allow', sb.root, '--json'], { env }).json.error, REFUSED);
  fs.unlinkSync(link);
}));

world('the watcher refuses such a folder that was allowed before, and it goes on refusing while it runs', {}, async (f) => {
  f.add(run());
  for (const args of [[], ['--folder', f.root], ['--folder', f.home]]) {
    allowedBefore(f, f.root);
    const r = f.run(['watch', '--once', '--json', ...args]);
    assert.equal(r.code, 1);
    assert.match(r.json.error, REFUSED);
  }
  assert.match(f.run(['watch', '--once', '--json', '--folder', f.work]).json.error, /^Run foreman disallow/);
  assert.equal(asks(f).length, 0);
  assert.equal(f.calls().length, 0, 'it refused before it asked Metorite');
  // The list changes under a watcher that runs.
  allowedBefore(f, f.work);
  f.set({ runs: [] });
  const w = f.start(['watch']);
  await until(() => f.calls().some((c) => c.tool === 'list_agent_runs'), 30000);
  allowedBefore(f, f.root);
  f.add(run());
  await until(() => /did not start\. Run foreman disallow/.test(w.out), 30000);
  assert.equal(asks(f).length, 0);
  allowedBefore(f, f.work);
  assert.equal(once(f).json.started.length, 1);
});
