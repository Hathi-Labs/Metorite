import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { findUnsafeArg, scrubEnv, requireAllowed, requirePlainValue } from '../src/safety.mjs';
import { ADAPTERS, sampleArgv, loadCustom, expand } from '../src/adapters.mjs';
import { ROUTES } from '../src/connection.mjs';
import { filesBelow, sandbox } from './helpers.mjs';

const here = path.dirname(fileURLToPath(import.meta.url));
const src = path.join(here, '..');

// ---- Rule 2: a flag that skips permissions ----

test('rule 2 fence: the scanner flags each known unsafe shape (it goes red when planted)', () => {
  const bad = [
    ['--dangerously-skip-permissions'], ['--dangerously-bypass-approvals-and-sandbox'], ['--yolo'], ['-y'], ['--full-auto'],
    ['--allow-all-tools'], ['--allow-all'], ['--approval-mode', 'yolo'], ['--approval-mode=yolo'], ['--permission-mode', 'bypassPermissions'],
    ['--sandbox', 'danger-full-access'], ['--sandbox=danger-full-access'], ['--bypass-approvals'], ['--always-proceed'],
    [{ if: 'model', args: ['--yolo'] }],
  ];
  for (const t of bad) assert.ok(findUnsafeArg(t), `should flag ${JSON.stringify(t)}`);
});

test('rule 2 fence: safe flags pass the scanner', () => {
  assert.equal(findUnsafeArg(['-p', '--permission-mode', 'acceptEdits', '--sandbox', 'workspace-write', '--approval-mode', 'auto_edit']), null);
});

test('rule 2 fence: no built-in adapter passes an unsafe flag, in start or resume', () => {
  for (const a of ADAPTERS) {
    for (const argv of sampleArgv(a)) assert.equal(findUnsafeArg(argv), null, `${a.id}: ${argv.join(' ')}`);
    assert.equal(findUnsafeArg(a.start.args), null, a.id);
  }
});

test('rule 2: a custom entry with an unsafe flag is refused, unless allowUnsafe is set', () => {
  const sb = sandbox({ allow: false });
  try {
    process.env.FOREMAN_HOME = sb.home;
    fs.writeFileSync(path.join(sb.home, 'agents.json'), JSON.stringify({ agents: {
      risky: { program: 'x', args: ['--yolo', '{job}'] },
      knowing: { program: 'x', args: ['--yolo', '{job}'], allowUnsafe: true },
    } }));
    const { adapters, problems } = loadCustom();
    assert.deepEqual(adapters.map((a) => a.id), ['knowing']);
    assert.match(problems[0], /risky.*--yolo.*allowUnsafe/);
  } finally { delete process.env.FOREMAN_HOME; sb.cleanup(); }
});

test('model and name values may not look like flags', () => {
  assert.throws(() => requirePlainValue('model', '--yolo'), /does not start with "-"/);
  assert.throws(() => requirePlainValue('name', 'a\nb'));
  requirePlainValue('model', 'haiku');
});

test('placeholders are whole arguments, and the job text is one argument', () => {
  const argv = expand(['-p', '{job}', { if: 'model', args: ['--model', '{model}'] }], { job: 'a b "c" --yolo; rm -rf /' });
  assert.deepEqual(argv, ['-p', 'Task:\na b "c" --yolo; rm -rf /']);
});

// ---- Rule 3: allowed folders ----

test('rule 3: a folder outside the allowed list is refused, and ".." cannot escape', () => {
  const root = fs.realpathSync.native(fs.mkdtempSync(path.join(os.tmpdir(), 'foreman-allow-')));
  try {
    const ok = path.join(root, 'ok'); const other = path.join(root, 'other');
    fs.mkdirSync(path.join(ok, 'sub'), { recursive: true }); fs.mkdirSync(other);
    assert.equal(requireAllowed(path.join(ok, 'sub'), [ok]), path.join(ok, 'sub'));
    assert.throws(() => requireAllowed(other, [ok]), /not allowed.*foreman allow/);
    assert.throws(() => requireAllowed(path.join(ok, '..', 'other'), [ok]), /not allowed/);
    assert.throws(() => requireAllowed(path.join(ok, 'missing'), [ok]), /does not exist/);
    // A sibling whose name starts with the allowed name is not inside it.
    fs.mkdirSync(path.join(root, 'ok2'));
    assert.throws(() => requireAllowed(path.join(root, 'ok2'), [ok]), /not allowed/);
  } finally { fs.rmSync(root, { recursive: true, force: true }); }
});

test('rule 3: a link out of an allowed folder is refused', () => {
  const root = fs.realpathSync.native(fs.mkdtempSync(path.join(os.tmpdir(), 'foreman-link-')));
  try {
    const ok = path.join(root, 'ok'); const outside = path.join(root, 'outside');
    fs.mkdirSync(ok); fs.mkdirSync(outside);
    const link = path.join(ok, 'escape');
    fs.symlinkSync(outside, link, 'junction'); // a junction needs no admin right on Windows
    assert.throws(() => requireAllowed(link, [ok]), /not allowed/);
  } finally { fs.rmSync(root, { recursive: true, force: true }); }
});

test('rule 3: start refuses a folder that is not allowed (CLI)', () => {
  const sb = sandbox({ allow: false });
  try {
    const r = sb.run(['start', '--agent', 'claude', '--folder', sb.work, '--job', 'hi', '--json']);
    assert.equal(r.code, 1);
    assert.match(r.json.error, /not allowed/);
    assert.equal(sb.run(['jobs', '--all', '--json']).json.jobs.length, 0);
  } finally { sb.cleanup(); }
});

// ---- Rule 5: environment ----

test('rule 5: the agent markers leave the child environment', () => {
  const env = scrubEnv({ CLAUDECODE: '1', CLAUDE_CODE_ENTRYPOINT: 'cli', KEEP: 'x' });
  assert.deepEqual(env, { KEEP: 'x' });
});

// ---- Rule 6: one file uses the network ----

/** Return the network uses found in a source text. */
export function findNetwork(text) {
  const re = /(?:from\s*|import\s*\(?\s*|require\s*\(\s*|getBuiltinModule\s*\(\s*)['"`](?:node:)?(?:http|https|http2|net|tls|dgram|dns|dns\/promises|undici)['"`]|\bfetch\b|\bXMLHttpRequest\b|\bWebSocket\b|\bEventSource\b/g;
  return text.match(re) || [];
}

test('rule 6 fence: the network scanner flags each planted use', () => {
  for (const s of ["import http from 'node:http'", "import { x } from 'https'", "import 'node:net'", "const n = require('net')", "await import('node:tls')", 'await import(`http2`)', "import d from 'node:dgram'", "process.getBuiltinModule('https')", "import { request } from 'undici'", 'await fetch(url)', "globalThis['fetch'](url)", 'const f = fetch;', 'new WebSocket(u)', 'new EventSource(u)']) {
    assert.ok(findNetwork(s).length, s);
  }
  assert.deepEqual(findNetwork("import fs from 'node:fs'; const n = 'network'"), []);
});

/** The one file that may use the network (FORGE-W2), and the one way that it may. */
const NETWORK_FILE = 'metorite.mjs';

test('rule 6: only src/metorite.mjs uses the network, and only through fetch', () => {
  const files = [path.join(src, 'foreman.mjs'), ...fs.readdirSync(path.join(src, 'src'), { recursive: true }).map((f) => path.join(src, 'src', String(f))).filter((f) => fs.statSync(f).isFile())];
  assert.ok(files.length >= 10, 'the scan finds the files');
  for (const f of files) {
    const found = findNetwork(fs.readFileSync(f, 'utf8'));
    if (f === path.join(src, 'src', NETWORK_FILE)) assert.deepEqual(found, ['fetch'], `${f}: one fetch call and nothing else`);
    else if (f === path.join(src, 'src', 'worktree.mjs')) {
      // Git asks the `origin` of the project for news before a copy is made. That word is an argument of git.
      assert.deepEqual(found, ['fetch'], f);
      assert.ok(fs.readFileSync(f, 'utf8').includes("await git(repo, ['fetch', '--quiet', 'origin'], fetchMs());"), f);
    }
    else if (f.startsWith(path.join(src, 'src', 'screen', 'web') + path.sep)) {
      // FORGE-W9: browser files. They run in the page, never in Foreman. Their one fetch calls the own origin by a fixed relative path.
      assert.match(f, /\.(html|css|js|svg)$/, 'the folder of browser files holds no Node module');
      // FORGE-8g: the icon must name its format. That name is no address, and nothing else may be there.
      const raw = fs.readFileSync(f, 'utf8');
      const t = f.endsWith('.svg') ? raw.replace('xmlns="http://www.w3.org/2000/svg"', '') : raw;
      if (f.endsWith('.svg')) assert.doesNotMatch(t, /<script|\bon\w+=|href/i, f);
      assert.deepEqual([...t.matchAll(/fetch\(([^,)]*)/g)].map((m) => m[1]), f.endsWith('screen.js') ? ["'/api/state'"] : [], f);
      assert.doesNotMatch(t, /https?:\/\/|XMLHttpRequest|WebSocket|EventSource/, f);
    }
    else if (f === path.join(src, 'src', 'screen', 'server.mjs')) {
      // FORGE-W9: the screen is the one listening module. It imports node:http and nothing else, and it binds the loopback address of guard.mjs.
      assert.deepEqual(found, ["from 'node:http'"], f);
      assert.match(fs.readFileSync(f, 'utf8'), /server\.listen\(want, HOST,/);
      assert.match(fs.readFileSync(f, 'utf8'), /http\.get\(\{ host: HOST, port, path: '\/api\/health'/);
    }
    else assert.deepEqual(found.filter(() => !f.endsWith(path.join('screen', 'guard.mjs'))), [], f); // guard.mjs only names the header sec-fetch-site
  }
});

test('rule 6: guard.mjs holds no network call, only the name of a header', () => {
  const text = fs.readFileSync(path.join(src, 'src', 'screen', 'guard.mjs'), 'utf8');
  assert.deepEqual(findNetwork(text.replaceAll('sec-fetch-site', '')), []);
});

test('rule 6: the one call goes to a fixed address, with no redirect and with a time limit', () => {
  const text = fs.readFileSync(path.join(src, 'src', NETWORK_FILE), 'utf8');
  // Only the two calls of an agent and the work log (SRV-5b) are a POST. The map (FORGE-W12) and the files of an update (APP-4c) are a GET. The method comes from the route, never from input.
  assert.match(text, /fetch\(metoriteUrl\(route\), \{ method: route === 'mcp' \|\| route === 'sync' \|\| route === 'log' \? 'POST' : 'GET', redirect: 'manual', headers, body, signal \}\)/);
  assert.match(text, /async function send\(route, token, headers, body, signal = AbortSignal\.timeout\(TIMEOUT_MS\)\) \{/);
  // §22.5 U14: a token goes only to a route that is no update, and the one reader of an update has none and its own limits.
  assert.equal(text.match(/Authorization/g)?.length, 1);
  assert.match(text, /if \(!Object\.hasOwn\(UPDATE_LIMITS, route\)\) headers = \{ \.\.\.headers, Authorization: `Bearer \$\{token\}` \};/);
  assert.match(text, /export async function readUpdate\(route, end, most = Infinity\) \{\r?\n  const \{ ms, bytes \} = UPDATE_LIMITS\[route\];/);
  assert.equal(text.match(/send\(route, null, \{\}, undefined, c\.signal\)/g)?.length, 1);
  assert.match(text, /setTimeout\(stop, ms\)/);
  // Each other route is one of four fixed words (FORGE-7, FORGE-W12, SRV-5b): never an address from input.
  assert.deepEqual([...text.matchAll(/send\('([a-z]+)'/g)].map((m) => m[1]).sort(), ['log', 'map', 'mcp', 'sync']);
  const conn = fs.readFileSync(path.join(src, 'src', 'connection.mjs'), 'utf8');
  assert.match(conn, /export const ROUTES = Object\.freeze\(\{/);
  assert.deepEqual({ ...ROUTES }, { mcp: '/mcp', sync: '/foreman/sync', map: '/foreman/map', log: '/foreman/log', updatefile: '/foreman/update', updatesig: '/foreman/update.sig', updateengine: '/foreman/update/engine', updateapp: '/foreman/update/app-win32-x64' });
});

test('rule 6: the keys of an update come only from keys.mjs, and one file alone starts a look', () => {
  const all = filesBelow(path.join(src, 'src')).filter((f) => f.endsWith('.mjs')).map((f) => [f, fs.readFileSync(path.join(src, 'src', f), 'utf8')]);
  const who = (/** @type {RegExp} */ re) => all.filter(([, t]) => re.test(t)).map(([f]) => f).sort();
  assert.deepEqual(who(/UPDATE_KEYS\b/), ['selfupdate/get.mjs', 'selfupdate/keys.mjs']);
  assert.deepEqual(who(/readUpdate\(/), ['metorite.mjs', 'selfupdate/get.mjs']);
  assert.deepEqual(who(/getUpdate\(|newLook\(/), ['selfupdate/get.mjs']);
  assert.deepEqual(who(/watchUpdate\(/), ['selfupdate/get.mjs', 'watch.mjs']);
});

test('Node 20.0: no read of a folder uses `recursive`, because that version ignores it', () => {
  const deep = /(readdir|opendir)\w*\([^;]*?\brecursive\b/;
  for (const t of ['fs.readdirSync(dir, { recursive: true })', "await readdir(d, {\n  withFileTypes: true, recursive: true })", 'fs.opendirSync(d, { recursive: true })']) assert.match(t, deep);
  const all = ['foreman.mjs', ...filesBelow(path.join(src, 'src')).filter((f) => f.endsWith('.mjs')).map((f) => `src/${f}`)];
  assert.ok(all.includes('src/selfupdate/get.mjs'));
  for (const f of all) assert.doesNotMatch(fs.readFileSync(path.join(src, f), 'utf8'), deep, f);
});

test('rule 6: the sync loop and the process facts (FORGE-7) import no network module', () => {
  for (const f of ['forge.mjs', 'tree.mjs', 'bindings.mjs', 'machine.mjs', 'transcript.mjs', 'worklog.mjs', 'worklogmask.mjs']) {
    const text = fs.readFileSync(path.join(src, 'src', f), 'utf8');
    assert.deepEqual(findNetwork(text), [], f);
    const imports = [...text.matchAll(/from\s*['"]([^'"]+)['"]/g)].map((m) => m[1]);
    for (const i of imports) assert.match(i, /^(?:node:(?:crypto|fs|os|path|url|child_process)|\.\/[a-z]+\.mjs)$/, `${f} imports ${i}`);
  }
});

/** Return the shell uses found in a source text. */
export function findShell(text) {
  return text.match(/shell:\s*true|(?<![.\w])(?:exec|execSync)\s*\(/g) || [];
}

test('rule 1 fence: the shell scanner flags planted shell use', () => {
  for (const s of ['spawn(c, a, { shell: true })', "execSync('ls')", "exec('ls')"]) assert.ok(findShell(s).length, s);
  assert.deepEqual(findShell("/x/.exec(y); spawn(c, a, { shell: false })"), []);
});

test('rule 1: no shell is used anywhere', () => {
  for (const f of fs.readdirSync(path.join(src, 'src'), { recursive: true })) {
    if (!/\.mjs$/.test(String(f))) continue;
    assert.deepEqual(findShell(fs.readFileSync(path.join(src, 'src', String(f)), 'utf8')), [], String(f));
  }
});

test('rule 5: the CLI never prints an environment value or a status payload', () => {
  const sb = sandbox();
  try {
    const r = sb.run(['agents', '--json'], { env: { SECRET_TOKEN_X: 'topsecret-value-123' } });
    assert.equal(r.code, 0);
    assert.ok(!r.out.includes('topsecret-value-123'));
    assert.ok(!r.out.includes('secret@example.invalid'), 'the status output of a CLI is not echoed');
    const claude = r.json.agents.find((a) => a.id === 'claude');
    assert.equal(claude.found, true);
    assert.equal(claude.signedIn, 'yes');
    assert.match(claude.version, /Fake Claude/);
  } finally { sb.cleanup(); }
});

test('adapters: every entry names a source and a proof, and untested ones say so', () => {
  for (const a of ADAPTERS) {
    assert.ok(a.source.url && a.source.date, a.id);
    for (const k of ['start', 'resume', 'parse']) assert.match(a.proof[k], /^(live|docs|help|untested)$/, `${a.id}.${k}`);
  }
  const sb = sandbox();
  try {
    const r = sb.run(['agents']);
    assert.match(r.out, /opencode .*proof: start untested/);
  } finally { sb.cleanup(); }
});
