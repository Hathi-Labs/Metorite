import { test } from 'node:test';
import assert from 'node:assert/strict';
import path from 'node:path';
import { cliFacts } from '../src/clis.mjs';

const home = path.resolve('/home/x');
const versions = path.join(home, '.local', 'share', 'claude', 'versions');
const at = (v) => path.join(versions, v);

/** A machine that is only a table. `procs` maps a pid to [owner, exe or null]. */
const fake = (procs = {}, extra = {}) => ({
  platform: 'linux', home, uid: 1000,
  realpath: (p) => (p === path.join(home, '.local', 'bin', 'claude') ? at('2.1.357') : p.replace(/[\\/]$/, '')),
  mtime: () => new Date('2026-12-23T03:18:28Z'),
  readdir: () => [...Object.keys(procs), 'self', 'meminfo'],
  owner: (p) => procs[p.split('/')[2]][0],
  readlink: (p) => {
    const exe = procs[p.split('/')[2]][1];
    if (exe === null) throw new Error('ENOENT');
    return exe;
  },
  ...extra,
});
const link = path.join(home, '.local', 'bin', 'claude');

test('a native path reads native, a node_modules path reads npm, any other reads unknown', () => {
  assert.equal(cliFacts('claude', link, fake()).install, 'native');
  const npm = path.resolve('/usr/lib/node_modules/@openai/codex/bin/codex');
  assert.equal(cliFacts('codex', npm, fake()).install, 'npm');
  assert.equal(cliFacts('claude', path.resolve('/usr/bin/claude'), fake()).install, 'unknown');
  assert.equal(cliFacts('claude', link, fake({}, { platform: 'win32' })).install, 'unknown');
  // Only Claude Code has the native folder.
  assert.equal(cliFacts('other', at('2.1.357'), fake()).install, 'unknown');
});

test('the date is the day of the program file, and a lost file gives null', () => {
  assert.equal(cliFacts('claude', link, fake()).date, '2026-12-23');
  assert.equal(cliFacts('claude', link, fake({}, { mtime: () => { throw new Error('ENOENT'); } })).date, null);
});

test('live versions count the processes of each version and skip what went away', () => {
  const procs = {
    1: [1000, at('2.1.357')], 2: [1000, at('2.1.357')],
    3: [1000, `${at('2.1.355')} (deleted)`],
    4: [1000, null],
    5: [0, at('2.1.357')],
    6: [1000, path.resolve('/usr/bin/bash')],
  };
  assert.deepEqual(cliFacts('claude', link, fake(procs)).live, { '2.1.357': 2, '2.1.355': 1 });
});

test('only native Claude Code has live versions', () => {
  const procs = { 1: [1000, at('2.1.357')] };
  assert.ok(!('live' in cliFacts('claude', path.resolve('/usr/bin/claude'), fake(procs))));
  assert.ok(!('live' in cliFacts('codex', path.resolve('/x/node_modules/codex/bin'), fake(procs))));
});

test('with no /proc the field is absent', () => {
  const none = fake({}, { readdir: () => { throw new Error('ENOENT'); } });
  assert.deepEqual(cliFacts('claude', link, none), { install: 'native', date: '2026-12-23' });
  assert.ok(!('live' in cliFacts('claude', link, fake({}, { platform: 'darwin' }))));
});

test('the facts hold no path and no argument of a process', () => {
  const out = JSON.stringify(cliFacts('claude', link, fake({ 1: [1000, at('2.1.357')] })));
  assert.ok(!out.includes('/') && !out.includes('cmdline'), out);
});
