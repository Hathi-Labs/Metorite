// FORGE-W2 round 1 (task 5945): `npm pack` and `npm install -g` give a working `foreman` in its own place.
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { findProgram, launchable } from '../src/resolve.mjs';

const WIN = process.platform === 'win32';
const root = path.join(path.dirname(fileURLToPath(import.meta.url)), '..');
const bin = path.dirname(process.execPath);
const npm = [path.join(bin, 'node_modules', 'npm', 'bin', 'npm-cli.js'), path.join(bin, '..', 'lib', 'node_modules', 'npm', 'bin', 'npm-cli.js'), '/usr/share/nodejs/npm/bin/npm-cli.js'].find((p) => fs.existsSync(p));

test('npm pack and npm install -g give a foreman that runs from its own place', { timeout: 120000, skip: !npm }, () => {
  const tmp = fs.realpathSync.native(fs.mkdtempSync(path.join(os.tmpdir(), 'foreman-pack-')));
  const prefix = path.join(tmp, 'prefix');
  const home = path.join(tmp, 'home');
  fs.mkdirSync(prefix); fs.mkdirSync(home);
  const env = Object.fromEntries(Object.entries(process.env).filter(([k]) => !/^npm_/i.test(k)));
  const run = (args) => spawnSync(process.execPath, [npm, ...args], { cwd: root, env: { ...env, npm_config_cache: path.join(tmp, 'cache'), npm_config_update_notifier: 'false' }, encoding: 'utf8', timeout: 60000, windowsHide: true });
  try {
    const packed = run(['pack', '--json', '--pack-destination', tmp]);
    assert.equal(packed.status, 0, packed.stderr);
    const [info] = JSON.parse(packed.stdout);
    const names = info.files.map((x) => x.path).sort();
    const walk = (d) => fs.readdirSync(path.join(root, d), { withFileTypes: true }).flatMap((e) => (e.isDirectory() ? walk(`${d}/${e.name}`) : [`${d}/${e.name}`]));
    const src = walk('src');
    assert.deepEqual(names, ['README.md', 'foreman.mjs', 'package.json', ...src].sort(), 'the program and no test');
    const put = run(['install', '-g', '--prefix', prefix, '--offline', '--no-audit', '--no-fund', path.join(tmp, info.filename)]);
    assert.equal(put.status, 0, put.stderr);

    // The command that a person gets on the PATH.
    const name = findProgram('foreman', { ...env, PATH: WIN ? prefix : path.join(prefix, 'bin'), Path: WIN ? prefix : '' });
    assert.ok(name, 'the command is there');
    const { command, prefix: first } = launchable(name);
    const foreman = (...args) => spawnSync(command, [...first, ...args], { env: { ...env, FOREMAN_HOME: home }, encoding: 'utf8', timeout: 30000, windowsHide: true });
    const help = foreman('help');
    assert.equal(help.status, 0, help.stderr);
    assert.match(help.stdout, /foreman watch \[--once\]/);
    assert.match(foreman('watch', '--status').stdout, /not connected to Metorite/);
    // It runs from its own place: that folder is not free for agents, and the folder of the source is not its program.
    assert.doesNotMatch(foreman('allow', root, '--json').stdout, /the program of Foreman/);
    assert.match(foreman('allow', prefix, '--json').stdout, /the program of Foreman runs from there/);
  } finally { fs.rmSync(tmp, { recursive: true, force: true, maxRetries: 5, retryDelay: 100 }); }
});
