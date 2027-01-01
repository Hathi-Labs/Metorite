// APP-5a (task 7455, metorite_forge.md §22.5, U27 to U29): the release tool. Each key lives in this process only, and each
// folder is a temporary one. Nothing here starts a program of Foreman.
import test from 'node:test';
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import crypto from 'node:crypto';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { APP_FILE, SERVED, buildRelease, checkRelease, placeRelease, readProgram, signRelease } from '../../../../scripts/foreman_release.mjs';
import { buildForemanInstall, readForemanSources } from '../../../../workbench/control_plane/src/lib/foremanInstallBuild.mjs';
import { fakeApp, throwaway } from './release-helpers.mjs';

for (const k of Object.keys(process.env)) if (k.startsWith('GIT_')) delete process.env[k]; // a hook of git names another repository
const REPO = fileURLToPath(new URL('../../../..', import.meta.url));
const git = (dir, ...args) => execFileSync('git', ['-C', dir, '-c', 'user.name=T', '-c', 'user.email=t@example.com', '-c', 'commit.gpgsign=false', '-c', 'core.hooksPath=none', ...args], { encoding: 'utf8', windowsHide: true, stdio: ['ignore', 'pipe', 'ignore'], env: { ...process.env, GIT_AUTHOR_DATE: '2027-01-05T10:00:00+05:30', GIT_COMMITTER_DATE: '2027-01-05T10:00:00+05:30' } }).trim();
const root = fs.realpathSync.native(fs.mkdtempSync(path.join(os.tmpdir(), 'foreman-tool-')));
test.after(() => fs.rmSync(root, { recursive: true, force: true, maxRetries: 10, retryDelay: 100 }));
const sha = (b) => crypto.createHash('sha256').update(b).digest('hex');
const key = throwaway();
const SAID = { name: 'metorite-foreman', version: '0.2.0', files: ['foreman.mjs', 'src'], engines: { node: '>=20' } };

/** A small Foreman in a repository of its own. `change` edits its folder before the commit. */
let made = 0;
function small(change = () => {}) {
  const dir = path.join(root, `repo${++made}`);
  const at = path.join(dir, 'apps', 'connectors', 'foreman');
  const put = (name, text) => { const f = path.join(at, ...name.split('/')); fs.mkdirSync(path.dirname(f), { recursive: true }); fs.writeFileSync(f, text); };
  for (const n of ['install/install.sh', 'install/install.ps1', 'install/boot.mjs', 'test/a.test.mjs']) put(n, 'x\n');
  put('foreman.mjs', '// one\n// two — with a dash\n');
  put('src/a.mjs', 'export const a = 1;\n');
  put('package.json', `${JSON.stringify(SAID)}\n`);
  change(at, put, dir);
  git(root, 'init', '-q', dir); git(dir, 'config', 'core.autocrlf', 'false'); git(dir, 'add', '-A'); git(dir, 'commit', '-q', '-m', 'one');
  return { dir, at, commit: git(dir, 'rev-parse', 'HEAD') };
}
const program = small();
const app = fakeApp('0.2.0');
const release = buildRelease({ repo: program.dir, commit: program.commit, app });
const signed = signRelease(release, key.secret);

test('the release of this commit passes the checks of each machine, with its app and without it', () => {
  const commit = git(REPO, 'rev-parse', 'HEAD');
  const { version } = readProgram(REPO, commit);
  const real = signRelease(buildRelease({ repo: REPO, commit, app: fakeApp(version) }), key.secret);
  checkRelease(real, [key.hex]);
  const names = JSON.parse(real.manifest).files.map((f) => f.path);
  for (const n of ['foreman.mjs', 'package.json', 'src/selfupdate/guard.mjs', 'src/screen/web/index.html', APP_FILE]) assert.ok(names.includes(n), n);
  assert.deepEqual(names.filter((n) => /^(test|install)\//.test(n)), []);
});

test('the update file says what U2 wants, and it names the app as a machine has it', () => {
  const body = JSON.parse(release.manifest);
  assert.deepEqual(Object.keys(body), ['product', 'version', 'date', 'node', 'files']);
  assert.deepEqual([body.product, body.version, body.date, body.node], ['foreman', '0.2.0', '2027-01-05T04:30:00Z', 20]);
  assert.deepEqual(body.files.map((f) => `${f.platform} ${f.path}`), ['any foreman.mjs', 'any package.json', 'any src/a.mjs', 'win32-x64 foreman-app.exe']);
  assert.deepEqual(body.files.at(-1), { platform: 'win32-x64', path: 'foreman-app.exe', size: app.length, sha256: sha(app) });
  assert.ok(release.app.equals(app), 'the app leaves byte for byte');
});

test('the same commit gives the same bytes, with the line ends of Windows and with a changed working tree', () => {
  const two = path.join(root, 'windows');
  git(root, 'clone', '-q', '-c', 'core.autocrlf=true', program.dir, two);
  const at = path.join(two, 'apps', 'connectors', 'foreman');
  assert.match(fs.readFileSync(path.join(at, 'src', 'a.mjs'), 'utf8'), /\r\n/, 'the checkout has other bytes');
  fs.writeFileSync(path.join(at, 'foreman.mjs'), '// not in the commit');
  fs.writeFileSync(path.join(at, 'src', 'secret.mjs'), '// not in the commit');
  for (const repo of [two, program.dir]) {
    const again = buildRelease({ repo, commit: program.commit, app });
    for (const part of ['manifest', 'engine', 'app']) assert.ok(again[part].equals(release[part]), part);
  }
});

test('the engine has the bytes of the bundle of the install command, for the version rule', () => {
  const src = readForemanSources(program.at);
  const slots = { sh: '@@NODE@@ @@BOOT@@ @@URL@@ @@SHA256@@', ps1: '@@NODE@@ @@BOOT@@ @@URL@@ @@SHA256@@', boot: 'run()' };
  assert.equal(buildForemanInstall({ ...src, ...slots, appHost: 'app.example.com' })['bundle.json'], release.engine.toString('utf8'));
});

test('one changed byte of a part stops the tool, and so does another key', () => {
  checkRelease(signed, [throwaway().hex, key.hex]);
  for (const [part] of SERVED) for (const at of [0, signed[part].length >> 1, signed[part].length - 1]) {
    const bytes = Buffer.from(signed[part]); bytes[at] ^= 1;
    assert.throws(() => checkRelease({ ...signed, [part]: bytes }, [key.hex]), `${part} ${at}`);
  }
  assert.throws(() => checkRelease({ ...signed, version: '0.2.1' }, [key.hex]), /takes nothing/);
  assert.throws(() => checkRelease(signed, [throwaway().hex]), (e) => e.reason === 'bad_signature');
  assert.throws(() => checkRelease(signed, []), /no key is pinned/);
});

test('an app of another version, of another kind or of a debug build stops the tool', () => {
  const build = (bytes) => () => buildRelease({ repo: program.dir, commit: program.commit, app: bytes });
  assert.throws(build(fakeApp('0.1.0')), /the app has the version "0\.1\.0", and the program has "0\.2\.0"/);
  assert.throws(build(fakeApp('0.2.00')), /the app has the version/);
  assert.throws(build(fakeApp('0.2.0', { subsystem: 3 })), /debug build/);
  assert.throws(build(fakeApp('0.2.0', { machine: 0xaa64 })), /not for x64/);
  for (const blocks of [0, 2]) assert.throws(build(fakeApp('0.2.0', { blocks })), /no version, or more than one/);
  for (const none of [undefined, Buffer.alloc(0), Buffer.from('#!/bin/sh\n'.padEnd(200)), app.subarray(0, 100)]) assert.throws(build(none), /no Windows program/);
});

test('a missing or strange file of the commit stops the tool, and so does a name that can move', () => {
  const build = (r, commit = r.commit) => () => buildRelease({ repo: r.dir, commit, app });
  assert.throws(build(small((at, put) => put('package.json', JSON.stringify({ ...SAID, files: ['foreman.mjs', 'src', 'README.md'] })))), /README\.md/);
  assert.throws(build(small((at, put) => put('package.json', JSON.stringify({ ...SAID, files: ['src'] })))), /no foreman\.mjs/);
  assert.throws(build(small((at, put) => put('package.json', JSON.stringify({ ...SAID, engines: { node: '20' } })))), /Node version/);
  assert.throws(build(small((at, put) => put('src/raw.mjs', Buffer.from([0x2f, 0x2f, 0xff, 0x0a])))), /no UTF-8 text/);
  const linked = small();
  execFileSync('git', ['-C', linked.dir, 'update-index', '--add', '--cacheinfo', `120000,${git(linked.dir, 'rev-parse', 'HEAD:apps/connectors/foreman/src/a.mjs')},apps/connectors/foreman/src/link.mjs`], { windowsHide: true });
  git(linked.dir, 'commit', '-q', '-m', 'link');
  assert.throws(build(linked, git(linked.dir, 'rev-parse', 'HEAD')), /is a link/);
  for (const name of ['HEAD', program.commit.slice(0, 12), '--all', '']) assert.throws(build(program, name), /full name/);
  assert.throws(build(program, 'a'.repeat(40)));
});

test('a program that a machine refuses stops the check before a release', () => {
  for (const [change, why] of [
    [{ version: '0.2' }, 'bad_manifest'], [{ version: '0.0.0' }, null],
  ]) {
    const r = small((at, put) => put('package.json', JSON.stringify({ ...SAID, ...change })));
    const made = signRelease(buildRelease({ repo: r.dir, commit: r.commit, app: fakeApp(change.version) }), key.secret);
    assert.throws(() => checkRelease(made, [key.hex]), (e) => (why ? e.reason === why : /takes nothing/.test(e.message)));
  }
  const local = small((at, put) => { put('command.txt', 'x'); put('package.json', JSON.stringify({ ...SAID, files: [...SAID.files, 'command.txt'] })); });
  assert.throws(() => checkRelease(signRelease(buildRelease({ repo: local.dir, commit: local.commit, app }), key.secret), [key.hex]), /takes nothing/);
});

test('the signature is 64 raw bytes over the exact update file, and only a private key object signs', () => {
  assert.equal(signed.signature.length, 64);
  assert.ok(crypto.verify(null, signed.manifest, key.open, signed.signature));
  const pem = key.secret.export({ format: 'pem', type: 'pkcs8' });
  const other = crypto.generateKeyPairSync('ec', { namedCurve: 'P-256' }).privateKey;
  for (const no of [pem, Buffer.from(pem), { key: pem }, 'FOREMAN_UPDATE_KEY', key.open, other, undefined]) assert.throws(() => signRelease(release, /** @type {any} */ (no)), /private Ed25519 key object/);
});

/** A folder with an older release in it. */
const folder = (name) => { const d = path.join(root, name); fs.mkdirSync(d); for (const [, n] of SERVED) fs.writeFileSync(path.join(d, n), 'old'); return d; };
const inside = (d) => Object.fromEntries(fs.readdirSync(d).map((n) => [n, fs.lstatSync(path.join(d, n)).isFile() ? fs.readFileSync(path.join(d, n)) : 'folder']));

test('the placer writes the engine and the app, then the signature, then the update file', (t) => {
  const d = folder('place');
  const seen = [];
  const rename = fs.renameSync;
  t.mock.method(fs, 'renameSync', (from, to) => {
    if (!seen.length) assert.equal(fs.readdirSync(d).filter((n) => n.endsWith('.tmp')).length, 4, 'each file is there under a temporary name first');
    assert.equal(path.dirname(from), d);
    seen.push(path.basename(to));
    rename(from, to);
  });
  placeRelease(signed, d, [key.hex]);
  assert.deepEqual(seen, ['engine.json', 'app-win32-x64.exe', 'update.json.sig', 'update.json']);
  const now = inside(d);
  assert.deepEqual(Object.keys(now).sort(), ['app-win32-x64.exe', 'engine.json', 'update.json', 'update.json.sig']);
  for (const [part, name] of SERVED) assert.ok(now[name].equals(signed[part]), name);
  if (process.platform !== 'win32') for (const [, name] of SERVED) assert.equal(fs.statSync(path.join(d, name)).mode & 0o777, 0o644, 'the edge is another user');
});

test('a placer that stops half way keeps the old update file and no temporary file', () => {
  for (const [at, [, name]] of SERVED.entries()) {
    const d = folder(`half${at}`);
    fs.rmSync(path.join(d, name)); fs.mkdirSync(path.join(d, name)); // no rename can replace a folder
    assert.throws(() => placeRelease(signed, d, [key.hex]));
    const now = inside(d);
    assert.deepEqual(Object.keys(now).sort(), SERVED.map(([, n]) => n).sort());
    for (const [i, [part, n]] of SERVED.entries()) if (i !== at) assert.ok(now[n].equals(i < at ? signed[part] : Buffer.from('old')), `${name}: ${n}`);
  }
});

test('the placer writes nothing for a bad release or a folder that is not there', () => {
  const d = folder('refused');
  const before = inside(d);
  assert.throws(() => placeRelease({ ...signed, app: fakeApp('0.1.0') }, d, [key.hex]));
  assert.throws(() => placeRelease(signed, d, [throwaway().hex]));
  assert.throws(() => placeRelease(/** @type {any} */ (release), d, [key.hex]));
  assert.deepEqual(inside(d), before);
  assert.throws(() => placeRelease(signed, path.join(root, 'none'), [key.hex]));
  assert.throws(() => placeRelease(signed, path.join(d, 'update.json'), [key.hex]), /no folder/);
});
