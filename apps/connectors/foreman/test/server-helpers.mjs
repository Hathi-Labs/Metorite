// A fake `ssh` and the tools that the tests of `foreman server` share (SRV-1a and SRV-1b).
import test from 'node:test';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { gunzipSync } from 'node:zlib';
import { FOREMAN, WIN } from './helpers.mjs';
import { PERSON } from './forge-helpers.mjs';
import { serverCommand } from '../src/server.mjs';
import { pack, scripts } from '../src/serverscript.mjs';

process.env.FOREMAN_TEST = '1';
export const SRC = path.join(path.dirname(fileURLToPath(import.meta.url)), '..', 'src');
export const CODE = `mbt_${'A'.repeat(43)}.mbt_${'B'.repeat(43)}.11111111-2222-4333-8444-555555555555`;
export const ORG = '99999999-2222-4333-8444-555555555555';
export const REPO = 'https://example.com/team/app.git';
export const SCRIPTS = scripts();

// ---- The fake server ----

/** A right public line of a key that nobody has. */
export const PUBLIC = `ssh-ed25519 ${Buffer.concat([Buffer.from('0000000b7373682d6564323535313900000020', 'hex'), Buffer.alloc(32, 7)]).toString('base64')}`;
/** The fake `ssh`: it records its call, plays the script by name on state.json, and answers with the facts of a real one. */
const FAKE = String.raw`
const fs = require('fs'), path = require('path');
const root = process.env.FAKE_SSH;
const args = process.argv.slice(2);
const at = args.indexOf('--');
const m = /^exec bash -c '([^']*)' ([A-Za-z0-9+\/=]+)((?: [A-Za-z0-9_-]+)*)$/.exec(args[at + 2] || '');
const names = JSON.parse(fs.readFileSync(path.join(root, 'names.json'), 'utf8'));
const name = m ? names[m[2]] : null;
const words = m ? m[3].trim().split(' ').map((w) => Buffer.from(w, 'base64url').toString('utf8')) : [];
fs.appendFileSync(path.join(root, 'calls.jsonl'), JSON.stringify({ name, target: args[at + 1], args, words, env: process.env }) + '\n');
if (!name) process.exit(99);
const file = path.join(root, 'state.json');
const s = JSON.parse(fs.readFileSync(file, 'utf8'));
const save = () => fs.writeFileSync(file, JSON.stringify(s));
const say = (t) => fs.writeSync(1, t);
const fact = (k, v) => say('\nFM1 ' + k + ' ' + Buffer.from(String(v)).toString('base64') + '\r\n');
const lost = (when) => { if (s.lose === when + ' ' + name) { delete s.lose; save(); process.exit(255); } };
lost('before');
if (s.exit === name) { delete s.exit; save(); process.exit(3); }
if (s.noise) say(s.noise);
if (s.die && s.die[name]) { fact('os', 'ubuntu 24.04'); if (s.proxy) fact('proxy', 'yes'); fact(s.die[name].startsWith('u_') ? 'u_stop' : 'stop', s.die[name].replace(/^u_/, '')); process.exit(3); }
const [user, kind, value, repo] = words;
if (name === 'claude') { s.signedin = true; save(); }
if (name === 'install') {
  if (s.paste) fs.writeFileSync(path.join(root, 'pasted.txt'), fs.readFileSync(0, 'utf8'));
  s.installed = true; s.signin = true; s.starts = (s.starts || 0) + 1; save();
}
if (name === 'setup') { if (!s.user) { s.made = true; fact('made', 'yes'); } Object.assign(s, { user: true, home: '700', missing: '', node: 'v24.24.0', claude: true, linger: true }); if (kind === 'repo') s.clone = true; save(); }
if (s.later && s.later[name]) { fact(s.later[name].startsWith('u_') ? 'u_stop' : 'stop', s.later[name].replace(/^u_/, '')); process.exit(3); }
// With s.real, the part of the ordinary user runs in a real bash, in a home of the test.
if (s.real && ['key', 'contact', 'clone'].includes(name)) {
  const z = require('zlib');
  const text = z.gunzipSync(Buffer.from(/"\$BOOT" ([A-Za-z0-9+\/=]{100,})/.exec(z.gunzipSync(Buffer.from(m[2], 'base64')).toString())[1], 'base64')).toString();
  const r = require('child_process').spawnSync('bash', ['-c', text, 'x', ...m[3].trim().split(' ').slice(1)], { env: { HOME: s.real.home, PATH: s.real.bin + ':/usr/bin:/bin' }, stdio: ['ignore', 'inherit', 'inherit'] });
  if (name !== 'clone' || r.status !== 0) { lost('after'); process.exit(r.status); }
  s.clone = true; save();
}
if (name === 'key') { s.key = s.key || s.newkey; save(); fact('u_key', s.key); lost('after'); process.exit(0); }
if (name === 'contact') { s.trusted = true; save(); }
if (name === 'clone' && !s.real) { s.clone = true; save(); fact('u_push', s.readonly ? 'no' : 'yes'); if (s.readonly) fact('u_key', s.key); }
if (name === 'set') { s.settings = { ...s.settings, [words[1]]: words[2] }; save(); fact('u_setting', { on: 'true', off: 'false' }[words[2]] || words[2]); lost('after'); process.exit(0); }
if (name === 'allow') { const f = words[5]; if (!s.bound.includes(f)) s.bound.push(f); s.commands = words[6] === 'yes' ? [...new Set([...s.commands, f])] : s.commands.filter((x) => x !== f); if (words[7] !== 'keep') s.remote = words[7] === 'yes'; save(); }
if (!['claude', 'install', 'contact'].includes(name)) {
  fact('os', 'ubuntu 24.04'); fact('arch', 'x64');
  if (name === 'look' && s.sudo) { fact('sudo', 'password'); process.exit(0); }
  fact('sudo', 'ok'); fact('missing', s.missing + ' '); fact('user', s.user ? 'there' : 'new');
  if (s.user) {
    fact('home', s.home); if (s.linger) { fact('linger', 'yes'); fact('manager', 'yes'); }
    if (s.node) fact('u_node', s.node); if (s.claude) fact('u_claude', 'yes'); if (s.signedin) fact('u_signedin', 'yes');
    if (s.signin) { fact('u_signin', 'yes'); fact('u_email', s.email); fact('u_org', s.org); }
    if (s.installed) {
      fact('u_version', '0.1.0'); fact('u_remote', s.remote ? 'on' : 'off');
      fact('u_status', JSON.stringify({ connected: true, sync: true, on: true, watching: true, state: s.state, running: 1, maxRunning: 4 }));
      fact('u_service', JSON.stringify({ installed: true, running: true }));
      fact('u_allowed', JSON.stringify({ allowed: s.bound, commands: s.commands, bindings: s.bound.map((folder) => ({ folder, organizationId: s.org })) }));
    }
    if (kind === 'repo' && s.clone) fact('u_folder', '/home/' + user + '/code/' + repo);
    if (kind === 'folder') fact('u_folder', value);
  }
}
lost('after');
`;
export const NEW = { user: false, home: '', missing: 'git', node: '', claude: false, linger: false, signedin: false, signin: false, installed: false, bound: [], commands: [], email: 'me@example.com', org: ORG, state: 'All is well.', newkey: PUBLIC };
export const FULL = { ...NEW, user: true, home: '700', missing: '', node: 'v24.24.0', claude: true, linger: true, signedin: true, signin: true, installed: true, clone: true, bound: ['/home/agents/code/app'] };

/** One PC with its own Foreman home, and one fake server. @param {(w:any)=>any} body @param {any} [state] */
export async function world(body, state = NEW) {
  const root = fs.realpathSync.native(fs.mkdtempSync(path.join(os.tmpdir(), 'foreman-server-')));
  const [home, bin] = ['home', 'bin'].map((n) => path.join(root, n));
  for (const d of [home, bin]) fs.mkdirSync(d);
  fs.writeFileSync(path.join(root, 'names.json'), JSON.stringify(Object.fromEntries(Object.entries(SCRIPTS).map(([k, v]) => [pack(v), k]))));
  fs.writeFileSync(path.join(root, 'state.json'), JSON.stringify(state));
  if (WIN) {
    fs.writeFileSync(path.join(bin, 'fake-ssh.cjs'), FAKE);
    fs.writeFileSync(path.join(bin, 'ssh.cmd'), '@ECHO off\r\nSET dp0=%~dp0\r\n"%dp0%\\fake-ssh.cjs" %*\r\n');
  } else fs.writeFileSync(path.join(bin, 'ssh'), `#!${process.execPath}\n${FAKE}`, { mode: 0o755 });
  const { PATH: _a, Path: _b, CLAUDECODE: _c, CODEX_SANDBOX: _d, CODEX_THREAD_ID: _e, GEMINI_CLI: _f, ...rest } = process.env;
  const env = { ...rest, PATH: bin, FAKE_SSH: root, FOREMAN_HOME: home, FOREMAN_TEST: '1' };
  const before = process.env.FOREMAN_HOME;
  process.env.FOREMAN_HOME = home;
  const w = {
    root, home, bin, env, shown: '', asked: /** @type {string[]} */ ([]),
    state: () => JSON.parse(fs.readFileSync(path.join(root, 'state.json'), 'utf8')),
    set: (/** @type {any} */ o) => fs.writeFileSync(path.join(root, 'state.json'), JSON.stringify({ ...w.state(), ...o })),
    calls: () => { try { return fs.readFileSync(path.join(root, 'calls.jsonl'), 'utf8').trim().split('\n').map((l) => JSON.parse(l)); } catch { return []; } },
    names: () => w.calls().map((c) => c.name),
    /** One command. `answers` holds the text for each question that has one of these words. */
    async run(/** @type {string[]} */ rest, /** @type {any} */ values = {}, /** @type {any} */ { answers = {}, ...o } = {}) {
      let data = null;
      let text = '';
      const code = await serverCommand(rest, values, (d, t) => { data = d; text = t; }, {
        env, tty: true, waitS: 0, say: (t) => { w.shown += `${t}\n`; }, write: (t) => { w.shown += t; },
        line: async (q) => { w.asked.push(q); const k = Object.keys(answers).find((x) => q.includes(x)); const a = k ? answers[k] : ''; if (a instanceof Error) throw a; return a; }, ...o,
      });
      return { code, data, text };
    },
    add: (/** @type {any} */ values = { repo: REPO }, /** @type {any} */ o = {}) => w.run(['add', 'root@vps'], values, { answers: YES, ...o }),
  };
  try { return await body(w); } finally {
    if (before === undefined) delete process.env.FOREMAN_HOME; else process.env.FOREMAN_HOME = before;
    fs.rmSync(root, { recursive: true, force: true, maxRetries: 5, retryDelay: 100 });
  }
}
export const YES = { 'agree to all': 'y', 'other devices': 'y', 'run commands': 'y' };
export const each = (/** @type {string} */ name, /** @type {(w:any)=>any} */ body, /** @type {any} */ state) => test(name, { timeout: 120000 }, () => world(body, state));
export const cli = (/** @type {any} */ w, /** @type {string[]} */ args, /** @type {any} */ env = {}) => spawnSync(process.execPath, [FOREMAN, 'server', ...args], { env: { ...w.env, ...PERSON, ...env }, encoding: 'utf8', timeout: 60000, windowsHide: true, input: '' });

// ---- The scripts, with a real bash ----

export const BASH = WIN ? ['C:\\Program Files\\Git\\usr\\bin\\bash.exe'].find((p) => fs.existsSync(p)) : 'bash';
export const noBash = BASH ? false : 'Git Bash is not on this PC';
/** Run a text with bash, and fake tools first on its PATH. @param {string} text @param {{dir?:string,home?:string}} [o] */
export function bash(text, { dir, home } = {}) {
  const front = dir ? `export PATH="$(${WIN ? `cygpath '${dir}'` : `echo '${dir}'`}):$PATH"; ` : '';
  const { BASH_ENV: _x, ...env } = process.env;
  return spawnSync(/** @type {string} */ (BASH), ['-c', front + text], { encoding: 'utf8', timeout: 60000, windowsHide: true, env: { ...env, PATH: WIN ? '/usr/bin' : '/usr/bin:/bin', ...(home ? { HOME: home.replace(/\\/g, '/') } : {}) } });
}
/** The folder of fake tools. @param {Record<string,string>} tools @param {(dir:string,root:string)=>void} body */
export function withTools(tools, body) {
  const root = fs.realpathSync.native(fs.mkdtempSync(path.join(os.tmpdir(), 'foreman-tools-')));
  try {
    const dir = path.join(root, 'bin');
    fs.mkdirSync(dir);
    for (const [n, t] of Object.entries(tools)) fs.writeFileSync(path.join(dir, n), `#!/bin/bash\n${t}\n`, { mode: 0o755 });
    body(dir, root);
  } finally { fs.rmSync(root, { recursive: true, force: true, maxRetries: 5, retryDelay: 100 }); }
}
export const facts = (/** @type {string} */ out) => Object.fromEntries([...out.matchAll(/^FM1 (\S+) (\S*)$/gm)].map((m) => [m[1], Buffer.from(m[2], 'base64').toString('utf8')]));
/** The texts inside a script that run as the ordinary user. */
export const inner = (/** @type {string} */ s) => [...s.matchAll(/"\$BOOT" ([A-Za-z0-9+/=]{100,})/g)].map((m) => gunzipSync(Buffer.from(m[1], 'base64')).toString('utf8'));
