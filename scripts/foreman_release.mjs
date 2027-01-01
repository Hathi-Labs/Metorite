// @ts-check
/**
 * The release tool of Foreman (APP-5a, task 7455, metorite_forge.md §22.5, U27 to U29).
 *
 * It builds the files that the update door serves (`agent_edge/foreman_update.py`) from ONE commit and one built app.
 * It reads the program from the commit and not from the working tree: a checkout on Windows has other line ends.
 * The checks are those of a machine (`selfupdate/check.mjs` and `selfupdate/get.mjs`), so what passes here installs there.
 *
 * ⚠️ This module reads no key. A caller gives `signRelease` a key object, and until APP-5b only tests do that.
 * It reads no argument and no variable, and it uses no network.
 *
 * Fences: `apps/connectors/foreman/test/release.test.mjs`, `tests/unit/test_foreman_release.py` and
 * `tests/unit/test_foreman_update_door.py`.
 */
import { execFileSync } from 'node:child_process';
import crypto from 'node:crypto';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { checkFiles, checkUpdate, readKeys } from '../apps/connectors/foreman/src/selfupdate/check.mjs';
import { engineFiles, offerFor } from '../apps/connectors/foreman/src/selfupdate/get.mjs';
import { readForemanSources } from '../workbench/control_plane/src/lib/foremanInstallBuild.mjs';

const PROGRAM = 'apps/connectors/foreman';
/** The app in the folder of Foreman. Cargo builds it as `metorite-foreman.exe`, and the door serves it as `app-win32-x64.exe`. */
export const APP_FILE = 'foreman-app.exe';
/** The names in the folder of the door, in the order of U10a: the update file is the last one. */
export const SERVED = Object.freeze(/** @type {const} */ ([['engine', 'engine.json'], ['app', 'app-win32-x64.exe'], ['signature', 'update.json.sig'], ['manifest', 'update.json']]));

/** @typedef {{version:string,date:string,node:number,files:Record<string,string>,engine:Buffer}} Program */
/** @typedef {{version:string,manifest:Buffer,engine:Buffer,app:Buffer}} Release */
/** @typedef {Release & {signature:Buffer}} Signed */

const stop = (/** @type {string} */ why) => new Error(`foreman-release: ${why}`);
const git = (/** @type {string} */ repo, /** @type {string[]} */ args, /** @type {string} */ input = '') => execFileSync('git', ['-C', repo, ...args], { input, maxBuffer: 256 * 1024 * 1024, windowsHide: true, stdio: ['pipe', 'pipe', 'pipe'] });

/** The files of the program in a commit, byte for byte. Git changes no line end here. @param {string} repo @param {string} commit */
function blobs(repo, commit) {
  const rows = git(repo, ['ls-tree', '-r', '-z', '--full-tree', commit, '--', PROGRAM]).toString('utf8').split('\0').filter(Boolean).map((row) => {
    const [, mode, sha, name] = /^(\d+) \w+ ([0-9a-f]+)\t(.+)$/s.exec(row) ?? [];
    if (mode !== '100644' && mode !== '100755') throw stop(`"${name ?? row}" is a link or no plain file`);
    return { sha, name: name.slice(PROGRAM.length + 1) };
  });
  if (!rows.length) throw stop('the commit holds no Foreman');
  const all = git(repo, ['cat-file', '--batch'], rows.map((r) => `${r.sha}\n`).join(''));
  let at = 0;
  return new Map(rows.map(({ sha, name }) => {
    const end = all.indexOf(10, at);
    const size = Number(new RegExp(`^${sha} blob (\\d+)$`).exec(all.toString('latin1', at, end))?.[1] ?? NaN);
    if (!Number.isInteger(size)) throw stop(`git does not give "${name}"`);
    at = end + 1 + size + 1;
    return [name, all.subarray(end + 1, end + 1 + size)];
  }));
}

/** The program of one commit. @param {string} repo @param {string} commit The full name, because a short name or a branch can move. @returns {Program} */
export function readProgram(repo, commit) {
  if (!/^[0-9a-f]{40}$/.test(commit)) throw stop('give the full name of a commit');
  const seconds = Number(git(repo, ['show', '-s', '--format=%ct', `${commit}^{commit}`]).toString().trim());
  const from = blobs(repo, commit);
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'foreman-release-'));
  let files;
  try {
    for (const [name, bytes] of from) {
      const file = path.join(dir, ...name.split('/'));
      fs.mkdirSync(path.dirname(file), { recursive: true });
      fs.writeFileSync(file, bytes, { flag: 'wx' });
    }
    ({ files } = readForemanSources(dir));
  } finally { fs.rmSync(dir, { recursive: true, force: true, maxRetries: 10, retryDelay: 200 }); }
  for (const [name, text] of Object.entries(files)) if (!from.get(name)?.equals(Buffer.from(text, 'utf8'))) throw stop(`"${name}" is no UTF-8 text`);
  if (!Object.hasOwn(files, 'foreman.mjs')) throw stop('the program has no foreman.mjs');
  const said = JSON.parse(files['package.json']);
  const node = Number(/^>=(\d+)$/.exec(said.engines?.node)?.[1] ?? NaN);
  if (!Number.isInteger(node)) throw stop('package.json must name the Node version as >=N');
  return {
    version: said.version, node, files,
    date: new Date(seconds * 1000).toISOString().replace(/\.\d+Z$/, 'Z'),
    engine: Buffer.from(`${JSON.stringify({ files })}\n`, 'utf8'), // the form of the served bundle.json, for the version rule of §22.5
  };
}

const wide = (/** @type {string} */ text) => Buffer.from(`${text}\0`, 'utf16le');
/**
 * The app must be the release build for Windows x64 of this version. A debug build takes its engine from a variable, so
 * no person may get one. @param {Buffer} app @param {string} version
 */
function checkApp(app, version) {
  if (!Buffer.isBuffer(app) || app.length < 64 || app.toString('latin1', 0, 2) !== 'MZ') throw stop('the app is missing, or it is no Windows program');
  const pe = app.readUInt32LE(0x3c);
  if (pe + 94 > app.length || app.toString('latin1', pe, pe + 4) !== 'PE\0\0') throw stop('the app is no Windows program');
  if (app.readUInt16LE(pe + 4) !== 0x8664) throw stop('the app is not for x64');
  if (app.readUInt16LE(pe + 24 + 68) !== 2) throw stop('the app is a debug build');
  // The block starts with its length, and each text in it starts on 4 bytes from there.
  const key = app.indexOf(wide('VS_VERSION_INFO'));
  if (key < 6 || app.indexOf(wide('VS_VERSION_INFO'), key + 2) >= 0) throw stop('the app has no version, or more than one');
  const block = app.subarray(key - 6, key - 6 + app.readUInt16LE(key - 6));
  const name = block.indexOf(wide('ProductVersion'));
  const from = Math.ceil((name + wide('ProductVersion').length) / 4) * 4;
  const said = name < 0 ? '' : block.toString('utf16le', from, from + 64).split('\0')[0];
  if (said !== version) throw stop(`the app has the version "${said}", and the program has "${version}"`);
}

/**
 * The files of a release with no signature. The same commit and the same app give the same bytes.
 * @param {{repo:string,commit:string,app:Buffer}} o @returns {Release}
 */
export function buildRelease({ repo, commit, app }) {
  const { version, date, node, files, engine } = readProgram(repo, commit);
  checkApp(app, version);
  const entry = (/** @type {string} */ platform, /** @type {string} */ name, /** @type {Buffer} */ bytes) => ({ platform, path: name, size: bytes.length, sha256: crypto.createHash('sha256').update(bytes).digest('hex') });
  const list = [...Object.entries(files).map(([name, text]) => entry('any', name, Buffer.from(text, 'utf8'))), entry('win32-x64', APP_FILE, app)];
  return { version, engine, app, manifest: Buffer.from(`${JSON.stringify({ product: 'foreman', version, date, node, files: list })}\n`, 'utf8') };
}

/** Sign a release. @param {Release} release @param {crypto.KeyObject} key A private Ed25519 key that the caller holds. @returns {Signed} */
export function signRelease(release, key) {
  if (!(key instanceof crypto.KeyObject) || key.type !== 'private' || key.asymmetricKeyType !== 'ed25519') throw stop('give a private Ed25519 key object');
  return { ...release, signature: crypto.sign(null, release.manifest, key) };
}

/**
 * Check a release as each kind of machine does: with the app and without it. It throws when one of them takes nothing.
 * @param {Signed} release @param {readonly string[]} keys The public keys, in the form of `keys.mjs`.
 */
export function checkRelease({ version, manifest, signature, engine, app }, keys) {
  const pinned = readKeys(keys);
  if (!pinned) throw stop('no key is pinned');
  for (const [platform, hasApp] of /** @type {[string, boolean][]} */ ([['win32-x64', true], ['win32-x64', false], ['linux-x64', false], ['darwin-arm64', false]])) {
    const offer = checkUpdate(manifest, signature, { keys: pinned, current: '0.0.0', platform, node: '999999.0.0' });
    const mine = offer.why === null && offer.version === version ? offerFor(offer, platform, hasApp) : null;
    if (!mine) throw stop(`a machine of ${platform} takes nothing from this release`);
    const got = engineFiles(mine, engine);
    if (hasApp) got.set(APP_FILE, app);
    checkFiles(mine, got);
  }
  checkApp(app, version);
}

/**
 * Put a checked release in the folder of the update door, in the order of U10a. All four files are there under a
 * temporary name before the first rename. After an error, the old update file stays. Nothing calls this before APP-5c.
 * @param {Signed} release @param {string} dir A folder that is there. @param {readonly string[]} keys
 */
export function placeRelease(release, dir, keys) {
  checkRelease(release, keys);
  if (!fs.lstatSync(dir).isDirectory()) throw stop('the place is no folder');
  const mark = crypto.randomBytes(6).toString('hex');
  const steps = SERVED.map(([part, name]) => ({ bytes: release[part], to: path.join(dir, name), tmp: path.join(dir, `.${name}.${mark}.tmp`) }));
  try {
    for (const { bytes, tmp } of steps) {
      const fd = fs.openSync(tmp, 'wx', 0o644);
      try { fs.writeFileSync(fd, bytes); fs.fchmodSync(fd, 0o644); fs.fsyncSync(fd); } finally { fs.closeSync(fd); } // the edge is another user
    }
    for (const { tmp, to } of steps) fs.renameSync(tmp, to);
  } finally { for (const { tmp } of steps) fs.rmSync(tmp, { force: true }); }
}
