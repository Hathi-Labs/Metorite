// FORGE-W2 (task 5945): `foreman connect`, the store of the token and the header helper.
// The token here is random text of the right shape. No live call.
import test from 'node:test';
import assert from 'node:assert/strict';
import { EventEmitter } from 'node:events';
import fs from 'node:fs';
import path from 'node:path';
import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { filesWith, forge, MACHINE, ME, newToken } from './forge-helpers.mjs';
import { FOREMAN, WIN } from './helpers.mjs';
import { connect, readHidden } from '../src/connect.mjs';
import { connectionFile, connectionInfo, forgetConnection, loadToken, mcpConfig, metoriteUrl, redact, saveConnection } from '../src/connection.mjs';

const HEADERS = path.join(path.dirname(fileURLToPath(import.meta.url)), '..', 'src', 'headers.mjs');
const REFUSED = { Authorization: 'Bearer box-token-helper-refused' };
const T = { timeout: 120000 };
const world = (name, body, options = { connected: false }) => test(name, T, async () => {
  const f = await forge(options);
  try { await body(f); } finally { await f.cleanup(); }
});
const give = (text) => ({ readSecret: async () => text });
const noFile = () => assert.ok(!fs.existsSync(connectionFile()), 'nothing is saved');

// ---- The sign-in ----

world('connect asks Metorite once who the token is, and saves it', async (f) => {
  assert.deepEqual(await connect(give(`  ${f.token}\n`)), { email: ME, machine: MACHINE });
  assert.equal(loadToken(), f.token);
  const { stamp, ...info } = connectionInfo();
  assert.deepEqual(info, { email: ME, machine: MACHINE });
  assert.ok(stamp);
  assert.deepEqual(f.calls().map((c) => c.tool).filter(Boolean), ['whoami']);
  assert.deepEqual(filesWith(f.root, f.token), WIN ? [] : [path.join('home', 'connection.json')]);
  const saved = JSON.parse(fs.readFileSync(connectionFile(), 'utf8'));
  assert.equal(saved.protection, WIN ? 'windows-user' : 'file-0600');
  if (!WIN) assert.equal(fs.statSync(connectionFile()).mode & 0o777, 0o600);
  const d = f.run(['disconnect', '--json']);
  assert.deepEqual(d.json, { connected: false, had: true });
  noFile();
  assert.throws(() => loadToken(), /not connected.*foreman connect/);
  assert.equal(f.run(['disconnect', '--json']).json.had, false);
});

world('a token of another shape is refused before any call, and no error repeats it', async (f) => {
  for (const bad of ['', 'abc', f.token.slice(0, -1), `${f.token}x`, f.token.replace('mbt_', 'mat_'), `Bearer ${f.token}`, `${f.token.slice(0, 20)} ${f.token.slice(21)}`, `${f.token.slice(0, -1)}é`]) {
    await assert.rejects(connect(give(bad)), (e) => /not a box token/.test(e.message) && (bad.length < 3 || !e.message.includes(bad)));
  }
  assert.equal(f.calls().length, 0);
  noFile();
});

world('a token that Metorite refuses is not saved, and a redirect is not followed', async (f) => {
  await assert.rejects(connect(give(newToken())), (e) => /did not accept/.test(e.message) && !e.message.includes('mbt_'));
  for (const status of [301, 302, 303, 307, 308]) {
    f.set({ status });
    await assert.rejects(connect(give(f.token)), /did not follow/);
  }
  assert.ok(f.calls().every((c) => c.path === '/mcp'));
  f.set({ status: 500 });
  await assert.rejects(connect(give(f.token)), /does not answer/);
  f.server.kill();
  await assert.rejects(connect(give(f.token)), (e) => /does not answer/.test(e.message) && !e.message.includes('mbt_'));
  noFile();
});

world('a machine with no name, or a token that may not work, is not saved', async (f) => {
  f.set({ who: { connection_name: null } });
  await assert.rejects(connect(give(f.token)), /gave no name for this machine/);
  f.set({ who: { connection_name: { untrusted_text: '  ' } } });
  await assert.rejects(connect(give(f.token)), /gave no name/);
  f.set({ who: { scopes: ['projects:read'] } });
  await assert.rejects(connect(give(f.token)), /may not read and change tasks/);
  f.set({ who: { scopes: ['box:runner'] } });
  await assert.rejects(connect(give(f.token)), /may not read and change tasks/);
  f.set({ who: { email: 'not an email' } });
  await assert.rejects(connect(give(f.token)), /did not say who/);
  noFile();
});

world('the token comes from a hidden prompt of a terminal only', async (f) => {
  const none = (r) => { assert.equal(r.code, 1); assert.ok(!(r.out + r.err).includes('mbt_')); noFile(); };
  for (const args of [[f.token], ['--token', f.token], [`--token=${f.token}`]]) {
    const r = f.run(['connect', ...args]);
    none(r);
    assert.match(r.err, /^Give nothing after "foreman connect"/);
  }
  const pipe = f.run(['connect'], { input: `${f.token}\n` });
  none(pipe);
  assert.match(pipe.err, /hidden prompt only\. Run this command in a terminal/);
  none(f.run(['connect'], { env: { METORITE_BOX_TOKEN: f.token, FOREMAN_TOKEN: f.token }, input: '' }));
  assert.equal(f.calls().length, 0);
});

/** A fake terminal. It records what happened, in order. */
function terminal() {
  const seen = [];
  const input = Object.assign(new EventEmitter(), {
    isTTY: true, setRawMode: (on) => seen.push(`raw ${on}`), resume: () => seen.push('resume'), pause: () => seen.push('pause'),
  });
  const output = { write: (s) => { seen.push(`show ${JSON.stringify(s)}`); } };
  return { seen, input, output };
}

test('the prompt hides the text before it asks, shows nothing, and gives the terminal back', async () => {
  const t = terminal();
  const p = readHidden('Token: ', t.input, t.output);
  for (const part of ['\u001b[200~sec', 'rex', '\u007f', 't\u001b[D', '\u001b[201~', '\r']) t.input.emit('data', Buffer.from(part));
  assert.equal(await p, 'secret');
  assert.deepEqual(t.seen, ['raw true', 'show "Token: "', 'resume', 'raw false', 'pause', 'show "\\n"']);
});

test('the prompt ends with Ctrl+C, and it refuses what is not a terminal', async () => {
  for (const end of ['\u0003', '\u0004']) {
    const t = terminal();
    const p = readHidden('Token: ', t.input, t.output);
    t.input.emit('data', Buffer.from(`abc${end}`));
    await assert.rejects(p, /You stopped the command/);
    assert.equal(t.seen.filter((s) => s === 'raw false').length, 1);
  }
  assert.throws(() => readHidden('x', new EventEmitter()), /in a terminal/);
  assert.throws(() => readHidden('x', Object.assign(terminal().input, { isTTY: false })), /in a terminal/);
});

/** Run `foreman connect` on a real terminal of Linux, through Python's pty module. */
const PTY = `
import os, pty, sys, time, select
node, foreman, token = sys.argv[1], sys.argv[2], sys.stdin.readline().strip()
pid, fd = pty.fork()
if pid == 0:
    os.execv(node, [node, foreman, 'connect'])
out = b''
sent = False
end = time.time() + 30
while time.time() < end:
    if select.select([fd], [], [], 0.2)[0]:
        try: part = os.read(fd, 4096)
        except OSError: break
        if not part: break
        out += part
    if not sent and b'press Enter' in out:
        os.write(fd, token.encode() + b'\\r')
        sent = True
sys.stdout.write(out.decode('utf-8', 'replace'))
sys.exit(os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1]))
`;
test('on a real terminal, connect shows who and where, and never the token', { ...T, skip: WIN || spawnSync('python3', ['-c', 'import pty, os; os.waitstatus_to_exitcode']).status !== 0 }, async () => {
  const f = await forge({ connected: false });
  try {
    const r = spawnSync('python3', ['-c', PTY, process.execPath, FOREMAN], { env: f.env, input: `${f.token}\n`, encoding: 'utf8', timeout: 60000 });
    assert.equal(r.status, 0, r.stdout + r.stderr);
    assert.match(r.stdout, /Connected as me@example\.invalid on My PC\.\r?\nTo let "Ask an agent" start work on this machine, run: foreman watch/);
    assert.ok(!r.stdout.includes(f.token), 'the terminal never showed the token');
    assert.equal(loadToken(), f.token);
  } finally { await f.cleanup(); }
});

// ---- The store ----

world('a saved token that this user did not save, or that is changed, does not open', async (f) => {
  saveConnection({ token: f.token, email: ME, machine: MACHINE });
  const good = fs.readFileSync(connectionFile(), 'utf8');
  const bad = (patch) => {
    fs.writeFileSync(connectionFile(), JSON.stringify({ ...JSON.parse(good), ...patch }));
    assert.throws(() => loadToken(), (e) => /not safe to use or does not open/.test(e.message) && !e.message.includes('mbt_'));
  };
  bad({ secret: 'x' }); bad({ secret: 'A'.repeat(200) }); bad({ secret: null }); bad({ secret: `${f.token} ` });
  fs.writeFileSync(connectionFile(), 'not json');
  assert.throws(() => loadToken(), /does not open/);
  if (WIN) bad({ secret: f.token }); // a plain token is not a protected one
  fs.writeFileSync(connectionFile(), good);
  assert.equal(loadToken(), f.token);
});

test('on Linux, a loose mode, a link and a second hard link are refused', { ...T, skip: WIN }, async () => {
  const f = await forge({ connected: false });
  try {
    const refused = () => assert.throws(() => loadToken(), /not safe to use/);
    saveConnection({ token: f.token, email: ME, machine: MACHINE });
    fs.chmodSync(connectionFile(), 0o640); refused();
    fs.chmodSync(connectionFile(), 0o600); assert.equal(loadToken(), f.token);
    const twin = path.join(f.root, 'twin');
    fs.linkSync(connectionFile(), twin); refused();
    fs.unlinkSync(twin); assert.equal(loadToken(), f.token);
    fs.renameSync(connectionFile(), twin); fs.symlinkSync(twin, connectionFile()); refused();
  } finally { await f.cleanup(); }
});

world('redact hides a token of any length', async () => {
  assert.equal(redact('a mbt_abc b MBT_x-y_z.'), 'a mbt_[redacted] b mbt_[redacted].');
});

// ---- The header helper and the MCP file ----

const helper = (args, env = {}) => spawnSync(process.execPath, [HEADERS, ...args], { cwd: process.env.FOREMAN_HOME, env: { ...process.env, ...env }, encoding: 'utf8', timeout: 30000, windowsHide: true });

world('the helper gives the token to Metorite only, and a refusal is no token', async (f) => {
  saveConnection({ token: f.token, email: ME, machine: MACHINE });
  const file = connectionFile();
  const good = helper([file], { CLAUDE_CODE_MCP_SERVER_URL: metoriteUrl() });
  assert.deepEqual([good.status, JSON.parse(good.stdout)], [0, { Authorization: `Bearer ${f.token}` }]);
  const refuse = (r) => { assert.deepEqual([r.status, JSON.parse(r.stdout)], [0, REFUSED]); assert.ok(!r.stderr.includes('mbt_')); };
  for (const url of ['https://evil.invalid/mcp', 'https://mcp.metorite.com.evil.invalid/mcp', `${metoriteUrl()}/`, '']) refuse(helper([file], { CLAUDE_CODE_MCP_SERVER_URL: url }));
  refuse(helper([file]));
  refuse(helper([], { CLAUDE_CODE_MCP_SERVER_URL: metoriteUrl() }));
  refuse(helper(['connection.json'], { CLAUDE_CODE_MCP_SERVER_URL: metoriteUrl() })); // not a full path
  // The environment cannot name another store.
  refuse(helper([], { CLAUDE_CODE_MCP_SERVER_URL: metoriteUrl(), FOREMAN_HOME: f.home }));
  forgetConnection();
  refuse(helper([file], { CLAUDE_CODE_MCP_SERVER_URL: metoriteUrl() }));
});

world('only a test can name another address, only on this computer, and a test never gets the real one', async () => {
  const keep = { ...process.env };
  const at = (url, testing = '1') => { process.env.FOREMAN_METORITE_URL = url; process.env.FOREMAN_TEST = testing; return metoriteUrl(); };
  try {
    assert.equal(at('http://127.0.0.1:80/mcp'), 'http://127.0.0.1:80/mcp');
    for (const url of ['http://127.0.0.1:80/mcp', 'https://evil.invalid/mcp', '']) assert.equal(at(url, ''), 'https://mcp.metorite.com/mcp', url);
    // A test that names no good address reaches nothing, and never the real server.
    for (const url of ['', 'https://mcp.metorite.com/mcp', 'https://evil.invalid/mcp', 'http://127.0.0.1:80@evil.invalid/mcp', 'http://127.0.0.1.evil.invalid:80/mcp', 'http://127.0.0.1:80/mcp\nx']) assert.equal(at(url), 'http://127.0.0.1:9/none', url);
  } finally { Object.assign(process.env, keep); }
});

world('the MCP file holds a command and no token, and a strange folder name is refused', async (f) => {
  saveConnection({ token: f.token, email: ME, machine: MACHINE });
  const c = mcpConfig().mcpServers.metorite;
  assert.deepEqual(Object.keys(c).sort(), ['headersHelper', 'type', 'url']);
  assert.ok(!JSON.stringify(c).includes('mbt_'));
  assert.equal(c.headersHelper, `"${process.execPath}" "${HEADERS}" "${path.resolve(connectionFile())}"`);
  const keep = process.env.FOREMAN_HOME;
  try {
    for (const name of WIN ? ['a%PATH%b', 'a$b', 'a!b', 'a`b'] : ['a"b', 'a$(x)b', 'a`b', 'a\\b']) {
      process.env.FOREMAN_HOME = path.join(f.root, name);
      assert.throws(() => mcpConfig(), /a character that the sign-in helper cannot use/, name);
    }
  } finally { process.env.FOREMAN_HOME = keep; }
});
