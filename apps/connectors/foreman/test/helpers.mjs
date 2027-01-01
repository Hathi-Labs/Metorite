// Shared test helpers: a temp home, fake CLIs on PATH, and a runner for the real CLI.
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';

export const WIN = process.platform === 'win32';
const here = path.dirname(fileURLToPath(import.meta.url));
export const FOREMAN = path.join(here, '..', 'foreman.mjs');
export const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

/** Make a fake program `name` in `bin` from a fixture. Windows gets a npm-style .cmd shim. */
export function installFake(bin, name, fixture) {
  const src = path.join(here, 'fixtures', fixture);
  if (WIN) {
    fs.copyFileSync(src, path.join(bin, fixture));
    fs.writeFileSync(path.join(bin, `${name}.cmd`), `@ECHO off\r\nSETLOCAL\r\nSET dp0=%~dp0\r\n"%dp0%\\${fixture}" %*\r\n`);
  } else {
    fs.writeFileSync(path.join(bin, name), '#!/usr/bin/env node\n' + fs.readFileSync(src, 'utf8'));
    fs.chmodSync(path.join(bin, name), 0o755);
  }
}

/** A fresh sandbox: FOREMAN_HOME, a work folder (allowed) and a bin with fakes. */
export function sandbox({ allow = true, extraEnv = {} } = {}) {
  const root = fs.realpathSync.native(fs.mkdtempSync(path.join(os.tmpdir(), 'foreman-test-')));
  const home = path.join(root, 'home');
  const work = path.join(root, 'work');
  const bin = path.join(root, 'bin');
  for (const d of [home, work, bin]) fs.mkdirSync(d);
  installFake(bin, 'claude', 'fake-claude.cjs');
  installFake(bin, 'codex', 'fake-codex.cjs');
  const env = { ...process.env, FOREMAN_HOME: home, PATH: bin + path.delimiter + process.env.PATH, FAKE_RECORD: path.join(root, 'record.jsonl'), CLAUDE_CONFIG_DIR: path.join(root, 'claude'), FOREMAN_TEST: '1', FOREMAN_STALE_MS: '4000', ...extraEnv };
  if (WIN) env.Path = env.PATH;
  const sb = {
    root, home, work, bin, env,
    run(args, o = {}) {
      const r = spawnSync(process.execPath, [FOREMAN, ...args], { env: { ...env, ...(o.env || {}) }, input: o.input, encoding: 'utf8', timeout: o.timeout || 60000, windowsHide: true });
      let json = null;
      try { json = JSON.parse(r.stdout); } catch { /* text */ }
      return { code: r.status, out: r.stdout, err: r.stderr, json };
    },
    records() { try { return fs.readFileSync(env.FAKE_RECORD, 'utf8').trim().split('\n').filter(Boolean).map((l) => JSON.parse(l)); } catch { return []; } },
    cleanup() {
      try { sb.run(['stop', '--all', '--json']); } catch { /* ignore */ }
      try { fs.rmSync(root, { recursive: true, force: true, maxRetries: 5, retryDelay: 100 }); } catch { /* ignore */ }
    },
  };
  if (allow) sb.run(['allow', work, '--json']);
  return sb;
}

/** Wait until `fn` returns truthy, or the time is out. */
export async function until(fn, ms = 15000, step = 100) {
  const end = Date.now() + ms;
  for (;;) {
    const v = fn();
    if (v) return v;
    if (Date.now() > end) throw new Error('until: timed out');
    await sleep(step);
  }
}

/** The processes that still have `root`, the folder of one sandbox, in their environment. Linux only. @param {string} root @returns {number[]} */
export function leftIn(root) {
  if (process.platform !== 'linux') return [];
  return fs.readdirSync('/proc').filter((n) => /^\d+$/.test(n) && Number(n) !== process.pid).map(Number).filter((pid) => {
    try { return fs.readFileSync(`/proc/${pid}/environ`, 'utf8').includes(root); } catch { return false; }
  });
}

/** Prove that a sandbox left no process. One that stays is ended here, and the test fails. @param {string} root */
export async function noneLeft(root, ms = 20000) {
  let left = leftIn(root);
  for (const end = Date.now() + ms; left.length && Date.now() < end; left = leftIn(root)) await sleep(100);
  for (const pid of left) { try { process.kill(pid, 'SIGKILL'); } catch { /* gone */ } }
  fs.rmSync(root, { recursive: true, force: true, maxRetries: 5, retryDelay: 100 }); // one that ended late can make its home again
  if (left.length) throw new Error(`${left.length} processes of this test did not end.`);
}

export function alive(pid) {
  try { process.kill(pid, 0); return true; } catch (e) { return e.code === 'EPERM'; }
}

/** The files below a folder, sorted, with "/" in each name. Node 20.0 ignores `recursive` in a read of a folder. @param {string} dir @returns {string[]} */
export const filesBelow = (dir) => fs.readdirSync(dir, { withFileTypes: true }).flatMap((e) => (e.isDirectory() ? filesBelow(path.join(dir, e.name)).map((n) => `${e.name}/${n}`) : [e.name])).sort();
/** The same, with the names of this system, and with no link and no socket. @param {string} dir @returns {string[]} */
export const plainFiles = (dir) => filesBelow(dir).map((n) => path.normalize(n)).filter((n) => fs.lstatSync(path.join(dir, n), { throwIfNoEntry: false })?.isFile());
